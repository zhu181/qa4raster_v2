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
    DAY_KEY_FORMAT,
    DAY_KEY_LENGTH,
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
        if self._variable_filter and self._variable_token_filter is None:
            # A filter that cannot be resolved must not quietly become
            # "no filter" -- that is what let the whole archive through
            # (rev O). Warn loudly enough to find in a log, and name the
            # variables we do know so the fix is obvious.
            from next_qa4raster_convert.readers.schema_ismn import VARIABLE_CODES

            _LOGGER.warning(
                "ismn_stm: variable_filter=%r matches no known ISMN variable, so it will "
                "NOT filter by variable -- every variable in the archive will be read. "
                "Known variables: %s",
                self._variable_filter,
                ", ".join(sorted(VARIABLE_CODES)),
            )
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
        # What to do about a station that cannot be placed on the frozen
        # M09 land set within ``land_snap_radius_km`` (rev L). "error" is
        # rev F's original contract and stays the default. "skip" drops
        # such sensors from the N axis and logs them by name, which is
        # what an all-networks run needs: measured on the full archive,
        # 297 of 15 873 sensors across 6 of 86 networks sit on open water
        # and cannot be placed at ANY defensible radius (257 remain
        # unplaceable even at 500 km), so a hard error makes that
        # configuration unconvertible.
        mode = str(ro.get("land_snap", "error")).lower()
        if mode not in ("error", "skip"):
            raise ReaderError(f"reader_options.land_snap must be 'error' or 'skip', got {mode!r}")
        self._land_snap_mode = mode
        # Temporal cadence of the output (rev M). "hourly" is the default
        # and is unchanged; "daily" collapses each UTC calendar day to one
        # mean of its accepted observations. Every satellite product in the
        # campaign (NSMC, SMAP, FY-3) is already daily, so "daily" is what
        # puts the ISMN reference on the same cadence.
        aggregation = str(ro.get("time_aggregation", "hourly")).lower()
        if aggregation not in ("hourly", "daily"):
            raise ReaderError(
                f"reader_options.time_aggregation must be 'hourly' or 'daily', got {aggregation!r}"
            )
        self._time_aggregation = aggregation
        self._daily = aggregation == "daily"
        # Lazily built gpi -> (network, station) map; only the land-snap
        # error/skip path needs it. See _identify_gpi.
        self._gpi_ident_cache: dict[int, tuple[str, str]] | None = None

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

        # Resolve every station's land pixel ONCE, up front (rev L).
        #
        # Doing this before the read is what makes ``land_snap: "skip"``
        # affordable: dropping a sensor means dropping a *column*, and
        # the array is allocated in ``read``. It also moves rev F's
        # hard error from 2 h 53 m into the convert to the first second,
        # because the failure no longer waits for the data to be read.
        land_by_gpi, dropped = self._resolve_land_pixels(aligned_gpis, aligned_lats, aligned_lons)
        if dropped:
            _LOGGER.warning(
                "ismn_stm: land_snap=skip: dropping %d sensor(s) of %d that cannot be "
                "placed on the M09 land set within %.0f km",
                len(dropped),
                len(aligned_gpis),
                self._land_snap_radius_km,
            )
            for network, station, lat, lon, _gpi in dropped[:20]:
                _LOGGER.warning(
                    "ismn_stm:   dropped %s station %s at (%.4f, %.4f)",
                    network,
                    station,
                    lat,
                    lon,
                )
            if len(dropped) > 20:
                _LOGGER.warning("ismn_stm:   ... and %d more", len(dropped) - 20)
            # Drop the whole column for an unplaceable sensor: the gpi,
            # its lon, and its lat must stay parallel.
            keep = [
                (g, lon, lat)
                for g, lon, lat in zip(aligned_gpis, aligned_lons, aligned_lats, strict=True)
                if g in land_by_gpi
            ]
            aligned_gpis = [g for g, _lon, _lat in keep]
            aligned_lons = [lon for _g, lon, _lat in keep]
            aligned_lats = [lat for _g, _lon, lat in keep]
            land_by_gpi = {g: land_by_gpi[g] for g in aligned_gpis}
        if not aligned_gpis:
            _LOGGER.warning("ismn_stm: no sensor survived the land-snap filter")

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
        n_index = {g: j for j, g in enumerate(aligned_gpis)}
        n_cols = len(aligned_gpis)
        daily = self._daily
        if daily:
            # Key the index on ``datetime.date`` so the fill pass can look
            # up with ``ts.date()`` -- a C-level call -- instead of a
            # per-row ``strftime`` over hundreds of millions of rows. The
            # conversion happens once per *day* (5 478), not per row.
            day_index = {
                datetime.strptime(key, DAY_KEY_FORMAT).date(): i  # noqa: DTZ007
                for i, key in enumerate(sorted_keys)
            }
            t_index = day_index
        else:
            t_index = {key: i for i, key in enumerate(sorted_keys)}
        unit = "day" if daily else "timestamp"
        _LOGGER.info(
            "ismn_stm: time axis is %d distinct %s(s) x %d sensor(s) (= %.2f GB dense)",
            len(sorted_keys),
            unit,
            n_cols,
            len(sorted_keys) * n_cols * 8 / 1e9,
        )
        # The single dense (T, N) float64 buffer. This is the *output*
        # shape, so it is irreducible for this reader's contract -- but
        # it is O(T x N), NOT O(observations). Pre-rev-J the reader built
        # a Python dict per observation first (~300 B each), which made
        # an all-networks convert project to ~200 GB regardless of how
        # small the final store is. See rev K in the changelog.
        #
        # Daily mode (rev M) needs a running sum and count rather than a
        # direct assignment, so it allocates those two and divides in
        # place afterwards. ``uint16`` counts are ample: a day holds at
        # most 48 half-hourly observations.
        n_times = len(sorted_keys)
        if daily:
            sums = np.zeros((n_times, n_cols), dtype=np.float64)
            counts = np.zeros((n_times, n_cols), dtype=np.uint16)
            values = None
        else:
            sums = counts = None
            values = np.full((n_times, n_cols), np.nan, dtype=np.float64)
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
            gpi = stable_gpi(stm_path)
            col = n_index.get(gpi)
            if col is None:
                # Dropped by the land-snap filter (rev L), or the file
                # changed under us since grid(). Its column is not part
                # of the output, so its rows have nowhere to go.
                continue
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
            for ts, value, ismn_flag, _orig_flag in sensors[0].rows:
                # Explicit quality check, not implied by union membership
                # (rev M). In hourly mode the union key carries the hour,
                # so a non-G row sharing a timestamp with a G row was
                # already an edge case; in daily mode the key is the whole
                # day, so *every* non-G row of an accepted day would
                # otherwise be averaged in.
                if not self._accepts_flag(ismn_flag):
                    continue
                if daily:
                    t = t_index.get(ts.date())
                else:
                    t = t_index.get(ts.strftime(TIMESTAMP_KEY_FORMAT))
                if t is None:
                    # Outside the pass-1 union: out of period, or a day no
                    # accepted observation defined. Dropped either way.
                    continue
                if gpi not in first_seen or t < first_seen[gpi]:
                    # A recorded row counts even when the value is the
                    # -9999 sentinel; the sentinel handling below does not
                    # affect this.
                    first_seen[gpi] = t
                if daily:
                    if value != _ISMN_FILL_VALUE:
                        sums[t, col] += value
                        counts[t, col] += 1
                        n_written += 1
                    continue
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
        # runs once per distinct key (thousands), not once per
        # observation (hundreds of millions).
        if daily:
            # Midnight UTC of each day, matching convert's naive-as-UTC
            # contract (rev E, OQ1 = A).
            times = pd.DatetimeIndex(
                [datetime.strptime(key, DAY_KEY_FORMAT) for key in sorted_keys]  # noqa: DTZ007
            )
            # sum / count in place; a day with no accepted observation
            # (count == 0) becomes NaN. No coverage floor by decision --
            # a day with one accepted observation takes that value.
            values = np.divide(sums, counts, out=sums, where=counts > 0, casting="unsafe")
            values[counts == 0] = np.nan
            n_cells = int(np.count_nonzero(counts))
            _LOGGER.info(
                "ismn_stm: daily means over %d observation(s) into %d non-empty day-cell(s)",
                n_written,
                n_cells,
            )
            del sums, counts
        else:
            times = pd.DatetimeIndex(
                [
                    datetime.strptime(key, TIMESTAMP_KEY_FORMAT)  # noqa: DTZ007
                    for key in sorted_keys
                ]
            )
            _LOGGER.info(
                "ismn_stm: filled %d of %d output cell(s) in memory", n_written, values.size
            )

        station_rows = self._station_rows(
            aligned_gpis,
            aligned_lons,
            aligned_lats,
            station_meta,
            first_seen,
            land_by_gpi,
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

        **Daily mode (rev M).** The key is ``"YYYY/MM/DD HH:MM"``; the
        UTC calendar day is its first 10 characters, so collapsing to
        days is a string slice — no extra parsing, and the period filter
        still compares against the full hourly key so a day straddling
        the window's edge is handled exactly as in hourly mode.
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
        daily = self._daily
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
                        keys.add(key[:DAY_KEY_LENGTH] if daily else key)
            except OSError as exc:
                _LOGGER.warning("Could not read %s: %s", stm_path, exc)
                continue
            if i % step == 0:
                _LOGGER.info(
                    "ismn_stm: timestamp scan %d/%d file(s), %d distinct %s(s) so far",
                    i,
                    n,
                    len(keys),
                    "day" if daily else "timestamp",
                )
        _LOGGER.info(
            "ismn_stm: timestamp scan complete: %d file(s), %d distinct %s(s)",
            n,
            len(keys),
            "day" if daily else "timestamp",
        )
        return keys

    def _resolve_land_pixels(
        self,
        aligned_gpis: list[int],
        aligned_lats: list[float],
        aligned_lons: list[float],
    ) -> tuple[dict[int, int], list[tuple]]:
        """Map every requested sensor to its M09 land pixel (rev L).

        Returns ``(land_by_gpi, dropped)`` where ``land_by_gpi`` holds a
        land pixel id for every placeable sensor and ``dropped`` lists
        ``(network, station, lat, lon, gpi)`` for the ones that are not.

        In ``land_snap: "error"`` mode the first unplaceable sensor raises
        :class:`ReaderError`, which is rev F's unchanged contract. In
        ``land_snap: "skip"`` mode the sensor is simply omitted from
        ``land_by_gpi`` and the caller drops its column.

        Resolved up front rather than inside :meth:`_station_rows` for
        two reasons: the N axis has to be known before ``read``
        allocates its ``(T, N)`` buffer, and hoisting it turns a 2 h 53 m
        late failure into an immediate one.
        """
        from next_qa4raster_convert.grids.smap_grid import nearest_land_pixel

        land_by_gpi: dict[int, int] = {}
        dropped: list[tuple] = []
        for gpi, lat, lon in zip(aligned_gpis, aligned_lats, aligned_lons, strict=True):
            pixel = nearest_land_pixel(float(lat), float(lon), max_km=self._land_snap_radius_km)
            if pixel is not None:
                # Returns ``(row_col_index, pixel_id, distance_km)``; the
                # sidecar stores the pixel id, not the tuple.
                land_by_gpi[gpi] = int(pixel[1])
                continue
            # Identify the sensor for the log/error without a second
            # parse: the gpi is the file's stable hash, so walk the
            # header we can cheaply re-read.
            ident = self._identify_gpi(gpi)
            if self._land_snap_mode == "error":
                raise ReaderError(
                    f"ISMN station {ident[1] or gpi!r} at ({lat:.4f}, {lon:.4f}) is not "
                    f"within the snap radius of any pixel in the shared SMAP-derived land "
                    f"set; it cannot be placed on the common grid (SPEC-convert.md rev F). "
                    f'Set reader_options.land_snap to "skip" to drop such sensors instead.'
                )
            dropped.append((ident[0], ident[1], float(lat), float(lon), gpi))
        return land_by_gpi, dropped

    def _identify_gpi(self, gpi: int) -> tuple[str, str]:
        """``(network, station)`` for a gpi, via a cached header-only map.

        Used only on the error/skip path. The map is built on first call
        by walking the archive once and reading one line per file (the
        Task 90 fast path), then cached for the remaining lookups.

        A per-lookup walk instead would be ``O(unplaceable x files)`` --
        297 x 34 823 on the all-networks archive, which is why this is
        built once and memoised.
        """
        if self._gpi_ident_cache is None:
            cache: dict[int, tuple[str, str]] = {}
            for stm_path in self._iter_stm_files():
                _header, sensor_id = parse_stm_header(stm_path)
                if sensor_id is not None:
                    cache[stable_gpi(stm_path)] = (sensor_id.network, sensor_id.station)
            self._gpi_ident_cache = cache
            _LOGGER.info("ismn_stm: built sensor-identity map for %d file(s)", len(cache))
        return self._gpi_ident_cache.get(gpi, ("", ""))

    def _station_rows(
        self,
        aligned_gpis: list[int],
        aligned_lons: list[float],
        aligned_lats: list[float],
        station_meta: dict[int, tuple[str, float, float, str, str]],
        first_seen: dict[int, int],
        land_by_gpi: dict[int, int],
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

        ``land_by_gpi`` maps every aligned gpi to its resolved M09 land
        pixel, computed once by :meth:`_resolve_land_pixels` before the
        data is read. Injecting it (rather than a snap function) is what
        lets rev L's ``land_snap: "skip"`` drop a sensor's whole column:
        the N axis must be known before :meth:`read` allocates.

        A station with no resolved pixel raises :class:`ReaderError`:
        silently inventing a pixel id would put a station on a pixel no
        other dataset has, and the failure would only surface much later
        as an ``align`` grid mismatch. In ``land_snap: "skip"`` mode such
        stations are removed before this point instead. The row's
        coordinates are the *station's*, and its ``land_pixel_id`` is the
        resolved pixel's.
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
            # Resolved up front by _resolve_land_pixels (rev L). A sensor
            # that was unplaceable never reaches here in "skip" mode; the
            # guard below is defensive, for a gpi that somehow arrived
            # without a resolved pixel.
            pid = land_by_gpi.get(g)
            if pid is None:
                raise ReaderError(
                    f"ISMN station {station_name or g!r} at ({lat_val:.4f}, "
                    f"{lon_val:.4f}) has no resolved land pixel; it cannot be placed "
                    "on the common grid (SPEC-convert.md rev F)"
                )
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
    """Map a canonical ISMN variable name to its filename token.

    Accepts **either** spelling:

    * the long form (``"soil_moisture"``), which is what
      :data:`schema_ismn.VARIABLE_CODES` keys on, and
    * the filename token itself (``"sm"``), which is what a config
      written ``"variable": "sm"`` supplies — and what the campaign
      presets actually use.

    Pre-rev-O this inverted ``VARIABLE_CODES`` and therefore only
    understood the long form, returning ``None`` for the token form.
    ``None`` then disabled the variable filter entirely (see
    :meth:`IsmnStmReader._passes_filters`), so a config naming the
    obvious ``"sm"`` silently ingested **every** variable in the
    archive. Returns ``None`` only for a name that is neither — the
    caller warns rather than treating it as "no filter".
    """
    if not short_name:
        return None
    from next_qa4raster_convert.readers.schema_ismn import VARIABLE_CODES

    if short_name in VARIABLE_CODES:
        # Already a filename token: "sm" -> "sm".
        return short_name
    inverted = {v: k for k, v in VARIABLE_CODES.items()}
    return inverted.get(short_name)


# Re-export the parser-side symbol so callers can do
# ``from next_qa4raster_convert.readers.ismn_stm import parse_sensor_filename``
# if they need to inspect the filename schema from outside the reader.
__all__ = ["IsmnStmReader", "parse_sensor_filename"]
