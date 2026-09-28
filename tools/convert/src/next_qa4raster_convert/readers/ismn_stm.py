"""ISMN STM-direct reader per ADR-0034.

Reads ISMN ``data_separate_files_header`` exports directly from disk — no
parquet intermediate, no pyarrow dependency.

Layout discovered on disk::

    <root>/<Network>/<Station>/<NETWORK>_<NETWORK>_<STATION>_<var>_<from>_<to>_<instr>_<start_YYYYMMDD>_<end_YYYYMMDD>.stm

Per ``.stm`` file: a one-line static header followed by one record per
line of the form ``YYYY/MM/DD HH:MM <value> <ISMN_flag> <provider_flag>``.
Values are volumetric m³/m³ for ``sm`` (soil moisture); see the ISMN
data dictionaries for the other variables.

Dataset config::

    Dataset(
        short_name="ISMN",
        reader="ismn_stm",
        storage_path=<root>,                      # the ISMN export root
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options={
            "bbox": [south, west, north, east],   # optional, filter stations
            "min_depth_m": float,                 # optional, filter by depth_from
            "max_depth_m": float,                 # optional, filter by depth_to
            "variable_filter": "sm",              # optional, override variable
            "network_filter": ["COSMOS", ...],   # optional, restrict networks
            "quality_flags": ["G"],               # optional, default ("G",)
        },
    )

Register as ``"ismn_stm"`` in ``READER_REGISTRY``.

Implementation notes:

* The vendored :mod:`.parser_ismn` handles each ``.stm`` file end-to-end
  (header + value rows). The vendored :mod:`.schema_ismn` provides the
  filename-shape parser and the FNV-1a 64-bit ``stable_gpi(path)``.
* :meth:`grid` walks the root and parses each file's header — it does
  NOT load values. This is the cheap discovery path.
* :meth:`read` parses only the requested ``.stm`` files, filters by
  period and by **ISMN quality flag**, pivots the long format into
  the dense ``(T, N)`` shape that :class:`BaseReader` advertises.
  The ISMN sentinel ``-9999.0`` is mapped to ``NaN`` so downstream
  math (mean, RMSE, ...) treats it as missing.
* Quality-flag filtering (rev H, per ADR-0042): only observations
  whose ISMN flag is in ``reader_options.quality_flags`` are kept,
  and the default is ``("G",)`` — the field's "good" class.
  Non-accepted rows are dropped *before* the pivot, so they reach
  neither ``time`` nor the values array. A ``"quality_flags": null``
  in ``reader_options`` accepts every flag.
* Per-gpi meta (``lat``, ``lon``, ``gpi``) is forwarded as numpy
  ``int64`` / ``float64`` arrays in :attr:`ReadResult.meta` to match
  the contract documented in :class:`base.ReadResult`.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from next_qa4raster_convert.readers.base import BaseReader, ReaderError, ReadResult
from next_qa4raster_convert.readers.models import Dataset, GridInfo
from next_qa4raster_convert.readers.parser_ismn import (
    TIMESTAMP_KEY_FORMAT,
    iter_timestamp_keys,
    parse_stm_file,
    parse_stm_header,
)
from next_qa4raster_convert.readers.schema_ismn import (
    SensorId,
    parse_sensor_filename,
    stable_gpi,
)

_LOGGER = logging.getLogger(__name__)

#: Sentinel value used by ISMN to flag missing data. Per the ISMN data
#: dictionaries, both volumetric soil moisture (sm) and the other
#: variables use this value; the alternative ``NaN`` literal is also
#: possible in some exports, which :meth:`IsmnStmReader.read` likewise
#: surfaces.
_ISMN_FILL_VALUE: float = -9999.0


class IsmnStmReader(BaseReader):
    """ISMN ``data_separate_files_header`` STM-direct reader.

    See module docstring for the on-disk layout and the Dataset
    configuration knobs.
    """

    def __init__(self, dataset: Dataset) -> None:
        super().__init__(dataset)
        root = Path(dataset.storage_path)
        if not root.is_dir():
            raise ReaderError(f"ISMN root not found: {root}")
        self._root = root

        # Pull reader_options (defaults match the
        # ISMN data_separate_files_header layout — i.e. accept everything
        # that looks like a valid .stm file).
        ro = dataset.reader_options or {}
        self._bbox = tuple(ro["bbox"]) if ro.get("bbox") is not None else None
        # Normalise bbox to (south, west, north, east) irrespective of the
        # caller's ordering. The on-disk convention in this repo is
        # [south, west, north, east] (matches converter.py's bbox schema),
        # but accept [west, south, east, north] defensively by detecting
        # whether the first coordinate is lat or lon via magnitude.
        self._min_depth = ro.get("min_depth_m")
        self._max_depth = ro.get("max_depth_m")
        self._variable_filter = ro.get("variable_filter") or dataset.variable.short_name
        # Map the canonical short_name ("soil_moisture") back to the
        # raw filename token ("sm") when possible, so the filter applies
        # to the SensorId.variable field.
        self._variable_token_filter: str | None = _short_name_to_token(self._variable_filter)
        self._network_filter: list[str] | None = ro.get("network_filter")
        # ISMN quality flags to keep (rev H, per ADR-0042). ``G`` is the
        # "good" class the field validates against, and a G-only convert
        # is the library *default*: a preset opts out with an explicit
        # ``"quality_flags": null`` rather than opting in. ``None`` on
        # ``self._quality_flags`` means "accept every flag"; a frozenset
        # means "accept exactly these", compared case-insensitively.
        # Adding the key at all (even as ``null``) is what opts out.
        if "quality_flags" in ro:
            raw_quality = ro["quality_flags"]
            self._quality_flags: frozenset[str] | None = (
                None if raw_quality is None else _normalise_flags(raw_quality)
            )
        else:
            self._quality_flags = frozenset({"G"})
        _LOGGER.info(
            "ismn_stm: quality-flag filter %s",
            "off (accepting every flag)"
            if self._quality_flags is None
            else f"keeping {sorted(self._quality_flags)}",
        )
        # Snap radius for placing a station on the frozen M09 land set
        # (rev F). Default 25 km — a little under three 9 km pixel widths,
        # which tolerates the coastal / retrieval-gap holes in the sampled
        # land union. Overridable because deliberately synthetic fixtures
        # (crates/ref-tests/python/test_sparse_e2e.py) place stations in
        # open ocean and only care about the sidecar's shape; real
        # conversions should leave it at the default.
        self._land_snap_radius_km = float(ro.get("land_snap_radius_km", 25.0))

    # -- grid ----------------------------------------------------------------

    @property
    def grid(self) -> GridInfo:
        """Discover all (network, station, variable, depth) tuples.

        Walks ``<root>/<Network>/<Station>/*.stm``, parses each **header
        only**, and returns a :class:`GridInfo` with one entry per
        matching ``.stm`` file. The bbox / depth / variable / network
        filters from ``reader_options`` are applied here.

        **Header-only (Task 85).** Discovery needs the sensor identity
        and ``lat`` / ``lon``; it never needs the value rows. It
        therefore calls :func:`parse_stm_header` rather than
        :func:`parse_stm_file`, which on the all-networks archive was
        parsing tens of GB of data rows twice (once here, once in
        :meth:`read`) purely to count files. Progress is logged about
        every 10% of the walk, so a multi-minute discovery is observable
        rather than silent.
        """
        gpis: list[int] = []
        lons: list[float] = []
        lats: list[float] = []

        total = self._count_stm_files()
        step = max(1, total // 10) if total else 1
        scanned = 0
        for stm_path in self._iter_stm_files():
            scanned += 1
            header, sensor_id = parse_stm_header(stm_path)
            if header is None or sensor_id is None:
                # Malformed file or filename that didn't match ISMN convention.
                continue
            if not self._passes_filters(header, sensor_id):
                continue
            gpis.append(stable_gpi(stm_path))
            lons.append(header.lon)
            lats.append(header.lat)
            if scanned % step == 0:
                _LOGGER.info(
                    "ismn_stm: grid discovery %d/%d files scanned, %d grid point(s) so far",
                    scanned,
                    total,
                    len(gpis),
                )
        _LOGGER.info(
            "ismn_stm: grid discovery complete: %d/%d files scanned, %d grid point(s)",
            scanned,
            total,
            len(gpis),
        )
        return GridInfo(gpis=gpis, lons=lons, lats=lats)

    # -- reading -------------------------------------------------------------

    def read(
        self,
        gpis: list[int],
        lons: list[float],
        lats: list[float],
        period: tuple[datetime, datetime],
    ) -> ReadResult:
        """Read .stm data for the requested ``gpis``.

        ``gpis`` is a subset of :attr:`grid.gpis`. The corresponding
        ``.stm`` files are parsed, the value rows are filtered to
        ``[period[0], period[1]]``, filtered again by ISMN quality
        flag (see below), and the long format is pivoted into the dense
        ``(T, N)`` shape.

        **Quality-flag filter (rev H, per ADR-0042).** Only observations
        whose ISMN flag is accepted by
        ``reader_options.quality_flags`` reach the pivot, and the default
        accepted set is ``("G",)`` — the field's "good" class. A rejected
        row is *dropped*, so it contributes neither a value nor a
        timestamp; a station whose entire period is rejected keeps its
        column (all-NaN) and its station row with
        ``original_timestamp_index = -1``. ``"quality_flags": null``
        accepts every flag.

        Per-timestamp missing values (the ISMN ``-9999.0`` sentinel or
        a literal ``NaN``) are surfaced as ``NaN`` in the output. The
        output's ``times`` axis is the union of all sensors' timestamps
        in the requested period, sorted ascending.

        Point-to-grid (Task 39, per ``SPEC-convert.md`` § Resolved
        Decisions #6/#8; rev F snapping): every station is assigned to
        the **nearest pixel of the frozen SMAP-derived land set** via
        :func:`next_qa4raster_convert.grids.smap_grid.nearest_land_pixel`.
        The ids go out two ways — ``meta["land_pixel_ids"]`` (the
        1-D ``int64`` array the sparse zarr root carries) and the
        ``ismn_stations`` row table (parallel to the N axis). Multiple
        stations in the same SMAP pixel keep distinct N entries (no
        mean, no collapse). Stations with no observation in the period
        still get a parallel row with ``original_timestamp_index = -1``
        so the sidecar rows stay 1:1 with ``lat``/``lon``/``gpi``.
        """
        from next_qa4raster_convert.grids.smap_grid import nearest_land_pixel

        def _snap(lat: float, lon: float):
            """Snap onto the shared land set with this reader's radius."""
            return nearest_land_pixel(lat, lon, max_km=self._land_snap_radius_km)

        # Build (gpi -> path) reverse map. We restrict to the
        # discovery subset the user asked about, so out-of-grid gpis
        # silently drop rather than raising.
        gpi_to_path = self._build_gpi_to_path_map()
        requested_gpis = [int(g) for g in gpis]
        requested_paths = [gpi_to_path[g] for g in requested_gpis if g in gpi_to_path]
        # Preserve the caller's gpi ordering; rebuild the per-call meta
        # arrays aligned to the (filtered) request set.
        aligned_gpis: list[int] = []
        aligned_lons: list[float] = []
        aligned_lats: list[float] = []
        for g, lon, lat in zip(requested_gpis, lons, lats, strict=True):
            if g in gpi_to_path:
                aligned_gpis.append(g)
                aligned_lons.append(float(lon))
                aligned_lats.append(float(lat))

        start, end = period
        var_short = self.dataset.variable.short_name

        # No overlap with the discovered grid — return an empty result.
        if not requested_paths:
            return ReadResult(
                times=pd.DatetimeIndex([], tz=None),
                data={var_short: np.empty((0, 0), dtype=np.float64)},
                meta={
                    "gpi": np.asarray([], dtype=np.int64),
                    "lon": np.asarray([], dtype=np.float64),
                    "lat": np.asarray([], dtype=np.float64),
                },
                ismn_stations=[],
            )

        # Pass 1 (Task 91): collect the in-window timestamp union. The
        # output array is (T, N) with T = |union|, so T has to be known
        # before any value can be placed. ``iter_timestamp_keys`` yields
        # the raw "YYYY/MM/DD HH:MM" string, which sorts
        # lexicographically in chronological order, so the period filter
        # is two string compares and no ``strptime`` runs per row.
        t_keys = self._scan_timestamps(requested_paths, period)
        # NB: no early return when ``t_keys`` is empty. An empty time axis
        # still needs ``station_meta``, which only pass 2 collects — a
        # period with no accepted observation must keep a parallel
        # station row (``original_timestamp_index = -1``), per rev D #8 /
        # rev H. The pass-2 loop below places nothing when ``t_index`` is
        # empty and costs one header parse per file.
        sorted_keys = sorted(t_keys)
        t_index = {key: i for i, key in enumerate(sorted_keys)}
        n_index = {g: j for j, g in enumerate(aligned_gpis)}
        n_cols = len(aligned_gpis)
        _LOGGER.info(
            "ismn_stm: time axis is %d distinct timestamp(s) x %d sensor(s) (= %.2f GB dense)",
            len(sorted_keys),
            n_cols,
            len(sorted_keys) * n_cols * 8 / 1e9,
        )
        # The single dense (T, N) float64 buffer. This is the *output*
        # shape, so it is irreducible for this reader's contract -- but
        # it is O(T x N), NOT O(observations). Pre-rev-J the reader built
        # a Python dict per observation first (~300 B each), which made
        # an all-networks convert project to ~200 GB regardless of how
        # small the final store is. See rev K in the changelog.
        values = np.full((len(sorted_keys), n_cols), np.nan, dtype=np.float64)
        # Per-station metadata captured during the parse loop: gpi ->
        # ``(network, depth_from, depth_to, sensor_type, station_id)``.
        # ``sensor_type`` mirrors ``SensorId.instrument`` so the sidecar
        # and the code share one vocabulary (rev I #12, ADR-0044).
        # Captured for every station that passes the filters —
        # independent of whether it has rows in the period — so the
        # station rows stay parallel to the N axis even for no-data
        # stations.
        station_meta: dict[int, tuple[str, float, float, str, str]] = {}
        # gpi -> first observation timestamp index in the period (a
        # recorded row counts even when the value is the -9999 sentinel;
        # the sentinel -> NaN conversion below doesn't affect this). A
        # row rejected by the quality-flag filter never gets here, so it
        # cannot become a station's first observation.
        first_seen: dict[int, int] = {}
        n_read = len(requested_paths)
        read_step = max(1, n_read // 10) if n_read else 1
        read_done = 0
        n_written = 0
        for stm_path in requested_paths:
            read_done += 1
            header, sensors = parse_stm_file(stm_path)
            if header is None or not sensors:
                continue
            sensor_id = sensors[0].sensor
            if not self._passes_filters(header, sensor_id):
                # The grid accepted this file but a stricter filter
                # applied later (e.g. depth) could still drop it; skip.
                continue
            gpi = stable_gpi(stm_path)
            station_meta[gpi] = (
                sensor_id.network,
                float(header.depth_from),
                float(header.depth_to),
                sensor_id.instrument,
                sensor_id.station,
            )
            col = n_index[gpi]
            for ts, value, ismn_flag, _orig_flag in sensors[0].rows:
                key = ts.strftime(TIMESTAMP_KEY_FORMAT)
                if key not in t_index:
                    # Outside the pass-1 union: either out of period or
                    # rejected by the quality filter. Both are dropped
                    # before the output, so neither can appear.
                    continue
                if not self._accepts_flag(ismn_flag):
                    continue
                t = t_index[key]
                if gpi not in first_seen or t < first_seen[gpi]:
                    # A recorded row counts even when the value is the
                    # -9999 sentinel; the sentinel -> NaN mapping below
                    # does not affect this.
                    first_seen[gpi] = t
                # ``pivot_table(aggfunc="first")`` semantics this
                # replaces: a real value always wins over a NaN, and
                # among real values the first wins. ``gpi`` is unique
                # per file, so the (t, gpi) cell is written at most once
                # per file and this guard only matters for a repeated
                # timestamp inside one file.
                cell = values[t, col]
                if not np.isnan(cell):
                    continue
                values[t, col] = np.nan if value == _ISMN_FILL_VALUE else value
                n_written += 1
            if read_done % read_step == 0:
                _LOGGER.info(
                    "ismn_stm: read %d/%d sensor file(s), %d observation(s) placed",
                    read_done,
                    n_read,
                    n_written,
                )
        _LOGGER.info(
            "ismn_stm: read complete: %d/%d sensor file(s), %d observation(s) placed",
            read_done,
            n_read,
            n_written,
        )
        # Materialise the time axis from the pass-1 keys. ``strptime``
        # runs once per distinct timestamp (thousands), not once per
        # observation (hundreds of millions).
        times = pd.DatetimeIndex(
            [
                datetime.strptime(key, TIMESTAMP_KEY_FORMAT)  # noqa: DTZ007
                for key in sorted_keys
            ]
        )
        _LOGGER.info("ismn_stm: filled %d of %d output cell(s) in memory", n_written, values.size)

        station_rows = self._station_rows(
            aligned_gpis,
            aligned_lons,
            aligned_lats,
            station_meta,
            first_seen,
            _snap,
        )
        land_pixel_ids = np.asarray([row[0] for row in station_rows], dtype=np.int64)

        return ReadResult(
            times=times,
            data={var_short: values},
            meta={
                "gpi": np.asarray(aligned_gpis, dtype=np.int64),
                "lon": np.asarray(aligned_lons, dtype=np.float64),
                "lat": np.asarray(aligned_lats, dtype=np.float64),
                "land_pixel_ids": land_pixel_ids,
            },
            ismn_stations=station_rows,
        )

    # -- internals -----------------------------------------------------------

    def _accepts_flag(self, flag: str) -> bool:
        """Whether an observation carrying ``flag`` is kept.

        ``True`` when the reader was configured to accept every flag
        (``reader_options.quality_flags: null``). Otherwise the flag is
        matched case-insensitively and whitespace-stripped against the
        accepted set (rev H, per ADR-0042). Note that a row whose flag
        column is absent or empty parses as ``""``
        (:func:`parser_ismn.iter_value_rows`) and is *not* ``G``, so it
        is dropped by the default filter.
        """
        if self._quality_flags is None:
            return True
        return flag.strip().upper() in self._quality_flags

    def _scan_timestamps(self, requested_paths: list[Path], period) -> set[str]:
        """Pass 1: the in-window, quality-accepted timestamp union.

        Returns the set of raw ``"YYYY/MM/DD HH:MM"`` keys across every
        accepted row of every requested file. That set's size is the
        output's ``T``, which :meth:`read` needs before it can allocate
        anything.

        **Why this is a separate pass (rev K).** The pre-rev-K reader
        appended one Python ``dict`` per observation and pivoted at the
        end, so peak memory was ``O(observations)`` — ~300 B per row,
        measured at 21 GB after 10% of the all-networks archive and
        projecting to ~200 GB. That is not a fixable constant; it is the
        wrong complexity. Filling a preallocated ``(T, N)`` array makes
        memory ``O(T x N)``, the output's own size, and ``T`` is what
        this pass computes.

        **Why it is cheap.** It uses
        :func:`parser_ismn.iter_timestamp_keys`, which builds no
        ``datetime`` and no ``float`` per row, so a whole pass over the
        archive costs a ``split`` and a set insert per line rather than a
        ``strptime``. The period filter is two string comparisons,
        valid because the key components are fixed-width and
        zero-padded, so lexicographic order is chronological order.
        """
        start, end = period
        # ``period`` arrives as whatever the caller built it from: a
        # ``datetime`` tuple from the CLI, but a ``numpy.datetime64``
        # pair from the alignment path. Normalise, because
        # ``datetime.strftime`` does not exist on ``datetime64``.
        start = pd.Timestamp(start).to_pydatetime()
        end = pd.Timestamp(end).to_pydatetime()
        start_key = start.strftime(TIMESTAMP_KEY_FORMAT)
        end_key = end.strftime(TIMESTAMP_KEY_FORMAT)
        keys: set[str] = set()
        n = len(requested_paths)
        step = max(1, n // 10) if n else 1
        for i, stm_path in enumerate(requested_paths, start=1):
            header, sensor_id = parse_stm_header(stm_path)
            if header is None or sensor_id is None:
                continue
            if not self._passes_filters(header, sensor_id):
                continue
            try:
                with stm_path.open("r", encoding="utf-8", errors="replace") as fh:
                    fh.readline()  # skip the header
                    for key, flag in iter_timestamp_keys(fh):
                        if not (start_key <= key <= end_key):
                            continue
                        if not self._accepts_flag(flag):
                            continue
                        keys.add(key)
            except OSError as exc:
                _LOGGER.warning("Could not read %s: %s", stm_path, exc)
                continue
            if i % step == 0:
                _LOGGER.info(
                    "ismn_stm: timestamp scan %d/%d file(s), %d distinct timestamp(s) so far",
                    i,
                    n,
                    len(keys),
                )
        _LOGGER.info(
            "ismn_stm: timestamp scan complete: %d file(s), %d distinct timestamp(s)",
            n,
            len(keys),
        )
        return keys

    def _station_rows(
        self,
        aligned_gpis: list[int],
        aligned_lons: list[float],
        aligned_lats: list[float],
        station_meta: dict[int, tuple[str, float, float, str, str]],
        first_seen: dict[int, int],
        nearest_land_pixel_fn,
    ) -> list[list]:
        """Build the ISMN station rows parallel to the N axis.

        One row per aligned sensor, in the
        ``writer.ISMN_STATIONS_COLUMNS`` order:
        ``[land_pixel_id, network, depth_from, depth_to, sensor_type,
        station_id, lat, lon, original_timestamp_index]`` (rev I #12,
        ADR-0044 — sensor-level). The N axis has always been per-``grid``
        entry — ``grid()`` assigns one ``stable_gpi`` per ``.stm`` file —
        so two same-band sensors of one station become two distinct
        rows here, and frequently share a ``land_pixel_id``, which
        ``align`` handles by design (``SPEC-align.md`` rev C).

        ``depth_from`` is the top of the measured layer;
        ``depth_to`` the bottom (``depth_from == depth_to`` for point
        sensors); ``sensor_type`` mirrors ``SensorId.instrument``.
        ``original_timestamp_index`` is the position in the output
        ``time`` axis of the station's first observation, or ``-1``
        when the station has no observation in the period (so the rows
        stay 1:1 with ``lat``/``lon``/``gpi`` even for no-data
        stations).

        ``nearest_land_pixel_fn`` is injected (defaults to the real
        :func:`next_qa4raster_convert.grids.smap_grid.nearest_land_pixel`
        at the call sites) so tests can aim the assignment at a
        synthetic grid.

        A station whose nearest shared-land pixel is farther than the
        snap radius raises :class:`ReaderError`: silently inventing a
        pixel id would put a station on a pixel no other dataset has,
        and the failure would only surface much later as an ``align``
        grid mismatch. The snapped pixel's own coordinates are written
        into the row (not the station's), so the row stays consistent
        with ``land_pixel_id``.
        """
        from next_qa4raster_convert.writer import ISMN_STATIONS_COLUMNS

        if len(ISMN_STATIONS_COLUMNS) != 9:  # pragma: no cover — layout guard
            raise ReaderError(f"ISMN station row layout changed: {ISMN_STATIONS_COLUMNS}")

        station_rows: list[list] = []
        for g, lon_val, lat_val in zip(aligned_gpis, aligned_lons, aligned_lats, strict=True):
            meta5 = station_meta.get(g)
            if meta5 is None:
                # Defensive: the file changed between grid() and read()
                # (mtime race). Emit a parallel row with unknown station
                # metadata so the rows stay 1:1 with lat/lon/gpi.
                (
                    network_name,
                    depth_from,
                    depth_to,
                    sensor_type,
                    station_name,
                ) = (None, None, None, None, None)
            else:
                (
                    network_name,
                    depth_from,
                    depth_to,
                    sensor_type,
                    station_name,
                ) = meta5
            # ``first_seen`` already holds a position in the output time
            # axis (rev K), so no ``ts_pos`` lookup is needed. ``-1``
            # means "no accepted observation in the period".
            first_idx = first_seen.get(g, -1)
            snapped = nearest_land_pixel_fn(float(lat_val), float(lon_val))
            if snapped is None:
                raise ReaderError(
                    f"ISMN station {station_name or g!r} at ({lat_val:.4f}, "
                    f"{lon_val:.4f}) is not within the snap radius of any pixel "
                    "in the shared SMAP-derived land set; it cannot be placed on "
                    "the common grid (SPEC-convert.md rev F)"
                )
            _index, pid, _dist_km = snapped
            station_rows.append(
                [
                    int(pid),
                    network_name,
                    depth_from,
                    depth_to,
                    sensor_type,
                    station_name,
                    float(lat_val),
                    float(lon_val),
                    int(first_idx),
                ]
            )
        return station_rows

    def _iter_stm_files(self):
        """Walk ``<root>/<Network>/<Station>/*.stm`` and yield the .stm files.

        Network, station, and ``.stm`` extension are positional matches
        against the ISMN export convention. Files whose stem doesn't
        parse as an ISMN sensor filename are still yielded (the parser
        will report ``header is None``); we let :meth:`grid` filter on
        the parsed result rather than re-implementing the filename
        check here.
        """
        for network_dir in sorted(self._root.iterdir()):
            if not network_dir.is_dir():
                continue
            if self._network_filter and network_dir.name not in self._network_filter:
                continue
            for station_dir in sorted(network_dir.iterdir()):
                if not station_dir.is_dir():
                    continue
                yield from sorted(station_dir.glob("*.stm"))

    def _count_stm_files(self) -> int:
        """Count the ``.stm`` files :meth:`_iter_stm_files` would yield.

        A second directory walk with no file opens, so it costs a
        directory listing rather than a parse. It exists only so
        :meth:`grid` can report a real percentage in its progress log —
        on the all-networks archive a silent multi-minute walk is
        indistinguishable from a hang.
        """
        n = 0
        for network_dir in sorted(self._root.iterdir()):
            if not network_dir.is_dir():
                continue
            if self._network_filter and network_dir.name not in self._network_filter:
                continue
            for station_dir in sorted(network_dir.iterdir()):
                if not station_dir.is_dir():
                    continue
                n += sum(1 for _ in station_dir.glob("*.stm"))
        return n

    def _build_gpi_to_path_map(self) -> dict[int, Path]:
        return {stable_gpi(p): p for p in self._iter_stm_files()}

    def _passes_filters(self, header, sensor_id: SensorId) -> bool:
        """Apply bbox / depth / variable filters from ``reader_options``."""
        if self._bbox is not None:
            south, west, north, east = self._bbox
            if not (south <= header.lat <= north and west <= header.lon <= east):
                return False
        if self._min_depth is not None and sensor_id.depth_from < float(self._min_depth):
            return False
        if self._max_depth is not None and sensor_id.depth_to > float(self._max_depth):
            return False
        # The canonical variable comes from the filename's 4th token
        # ("sm", "ts", ...); short_name ("soil_moisture") is the
        # human-friendly form. Match either side so users can pass
        # whichever is more convenient.
        return not (
            self._variable_token_filter is not None
            and sensor_id.variable != self._variable_token_filter
            and sensor_id.variable_short_name != self._variable_filter
        )


def _normalise_flags(raw: object) -> frozenset[str]:
    """Normalise ``reader_options.quality_flags`` into a comparable set.

    Accepts a list/tuple/set of flag strings (a bare string is treated as
    a one-flag list). Flags are upper-cased and stripped so a config that
    writes ``["g"]`` behaves like ``["G"]``. ``None`` is handled by the
    caller before this is reached — it means "accept every flag".
    """
    if isinstance(raw, str):
        raw = [raw]
    try:
        return frozenset(str(f).strip().upper() for f in raw)  # type: ignore[union-attr]
    except TypeError as exc:
        raise ReaderError(
            "reader_options.quality_flags must be a list of ISMN quality "
            f"flags or null (accept all); got {raw!r}"
        ) from exc


def _short_name_to_token(short_name: str | None) -> str | None:
    """Map a canonical ISMN variable short name to its filename token.

    The vendored :data:`schema_ismn.VARIABLE_CODES` maps ``"sm"`` →
    ``"soil_moisture"``; we invert it. Returns ``None`` for unknown /
    empty inputs (the caller then treats the filter as "no filter",
    matching the historical sibling behaviour).
    """
    if not short_name:
        return None
    from next_qa4raster_convert.readers.schema_ismn import VARIABLE_CODES

    inverted = {v: k for k, v in VARIABLE_CODES.items()}
    return inverted.get(short_name)


# Re-export the parser-side symbol so callers can do
# ``from next_qa4raster_convert.readers.ismn_stm import parse_sensor_filename``
# if they need to inspect the filename schema from outside the reader.
__all__ = ["IsmnStmReader", "parse_sensor_filename"]
