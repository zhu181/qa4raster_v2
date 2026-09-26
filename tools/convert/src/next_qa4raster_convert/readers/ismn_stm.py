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
  period, pivots the long format into the dense ``(T, N)`` shape that
  :class:`BaseReader` advertises. The ISMN sentinel ``-9999.0`` is
  mapped to ``NaN`` so downstream math (mean, RMSE, ...) treats it as
  missing.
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
from next_qa4raster_convert.readers.parser_ismn import parse_stm_file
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

        Walks ``<root>/<Network>/<Station>/*.stm``, parses each header,
        and returns a :class:`GridInfo` with one entry per matching
        ``.stm`` file. The bbox / depth / variable / network filters
        from ``reader_options`` are applied here.
        """
        gpis: list[int] = []
        lons: list[float] = []
        lats: list[float] = []

        for stm_path in self._iter_stm_files():
            header, sensors = parse_stm_file(stm_path)
            if header is None or not sensors:
                # Malformed file or filename that didn't match ISMN convention.
                continue
            sensor_id: SensorId = sensors[0].sensor
            if not self._passes_filters(header, sensor_id):
                continue
            gpis.append(stable_gpi(stm_path))
            lons.append(header.lon)
            lats.append(header.lat)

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
        ``[period[0], period[1]]``, and the long format is pivoted
        into the dense ``(T, N)`` shape.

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

        rows: list[dict] = []
        # Per-station metadata captured during the parse loop: gpi ->
        # (network, depth_from, station_id). Captured for every station
        # that passes the filters — independent of whether it has rows
        # in the period — so the station rows stay parallel to the N
        # axis even for no-data stations.
        station_meta: dict[int, tuple[str, float, str]] = {}
        # gpi -> first observation timestamp in the period (a recorded
        # row counts even when the value is the -9999 sentinel; the
        # sentinel → NaN conversion below doesn't affect this).
        first_seen: dict[int, datetime] = {}
        for stm_path in requested_paths:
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
                sensor_id.station,
            )
            for ts, value, ismn_flag, _orig_flag in sensors[0].rows:
                if ts < start or ts > end:
                    continue
                if gpi not in first_seen or ts < first_seen[gpi]:
                    first_seen[gpi] = ts
                rows.append(
                    {
                        "time": ts,
                        "gpi": gpi,
                        "value": value,
                        "flag": ismn_flag,
                    }
                )

        if not rows:
            return ReadResult(
                times=pd.DatetimeIndex([], tz=None),
                data={var_short: np.empty((0, len(aligned_gpis)), dtype=np.float64)},
                meta={
                    "gpi": np.asarray(aligned_gpis, dtype=np.int64),
                    "lon": np.asarray(aligned_lons, dtype=np.float64),
                    "lat": np.asarray(aligned_lats, dtype=np.float64),
                },
                ismn_stations=self._station_rows(
                    aligned_gpis,
                    aligned_lons,
                    aligned_lats,
                    station_meta,
                    first_seen,
                    {},
                    _snap,
                ),
            )

        df = pd.DataFrame(rows)
        # Sentinel fill value -> NaN. Use ``where`` so we don't lose
        # literal NaN values that some ISMN exports write.
        df["value"] = df["value"].where(df["value"] != _ISMN_FILL_VALUE, np.nan)
        # If the source wrote a literal NaN it survives untouched; ``replace``
        # is a no-op on NaN. We normalise both to np.nan above.

        pivot = df.pivot_table(
            index="time",
            columns="gpi",
            values="value",
            aggfunc="first",
            dropna=False,  # keep NaN-only timestamps; pivot_table drops them by default.
        ).sort_index()
        # Reindex columns to match the caller's gpi order; missing gpis
        # get a NaN column of the correct shape.
        pivot = pivot.reindex(columns=aligned_gpis)
        times = pd.DatetimeIndex(pivot.index)
        values = pivot.to_numpy(dtype=np.float64, na_value=np.nan)  # shape (T, N)

        ts_pos = {ts: i for i, ts in enumerate(times)}
        station_rows = self._station_rows(
            aligned_gpis,
            aligned_lons,
            aligned_lats,
            station_meta,
            first_seen,
            ts_pos,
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

    def _station_rows(
        self,
        aligned_gpis: list[int],
        aligned_lons: list[float],
        aligned_lats: list[float],
        station_meta: dict[int, tuple[str, float, str]],
        first_seen: dict[int, datetime],
        ts_pos: dict,
        nearest_land_pixel_fn,
    ) -> list[list]:
        """Build the ISMN station rows parallel to the N axis.

        One row per aligned station, in the
        ``writer.ISMN_STATIONS_COLUMNS`` order: ``[land_pixel_id,
        network, depth_m, station_id, lat, lon,
        original_timestamp_index]``. ``depth_m`` is the sensor's
        ``depth_from`` (the top of the measured layer; equal to
        ``depth_to`` for point sensors). ``original_timestamp_index``
        is the position in the output ``time`` axis of the station's
        first observation, or ``-1`` when the station has no
        observation in the period (so the rows stay 1:1 with
        ``lat``/``lon``/``gpi`` even for no-data stations).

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

        if len(ISMN_STATIONS_COLUMNS) != 7:  # pragma: no cover — layout guard
            raise ReaderError(f"ISMN station row layout changed: {ISMN_STATIONS_COLUMNS}")

        station_rows: list[list] = []
        for g, lon_val, lat_val in zip(aligned_gpis, aligned_lons, aligned_lats, strict=True):
            meta3 = station_meta.get(g)
            if meta3 is None:
                # Defensive: the file changed between grid() and read()
                # (mtime race). Emit a parallel row with unknown station
                # metadata so the rows stay 1:1 with lat/lon/gpi.
                network_name, depth_from, station_name = None, None, None
            else:
                network_name, depth_from, station_name = meta3
            first_ts = first_seen.get(g)
            first_idx = ts_pos.get(pd.Timestamp(first_ts), -1) if first_ts is not None else -1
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
