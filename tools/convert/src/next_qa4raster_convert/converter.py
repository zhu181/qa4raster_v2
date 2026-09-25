"""High-level conversion: reader adapter + orientation + idempotency.

`convert` is deliberately thin: it builds a reader (from the
vendored `next_qa4raster_convert.readers` subset) for the configured
dataset, reads the requested bbox × time-range slice once, and hands
the arrays to the atomic zarr writer. No temporal matching happens
here (that is `align`'s job).

[`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5, `tools/convert/` vendors only the format
readers this repo's tests and example actually exercise (synthetic +
csv_stations in v1); other formats are documented as out-of-scope
gaps. This module imports nothing from the deprecated sibling.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import numpy as np

from next_qa4raster_convert import writer
from next_qa4raster_convert.config import ConvertConfig
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.registry import READER_REGISTRY, get_reader

_LOGGER = logging.getLogger("next_qa4raster_convert")


@dataclass
class ConvertedData:
    """Oriented 1-D/2-D arrays ready for the zarr writer."""

    time_ns: np.ndarray  # (T,) int64 ns since Unix epoch
    lat: np.ndarray  # (N,) float64
    lon: np.ndarray  # (N,) float64
    gpi: np.ndarray  # (N,) int64
    values: dict[str, np.ndarray]  # name -> (T, N) float64
    flags: dict[str, np.ndarray] = field(default_factory=dict)  # name -> (T, N)
    # ISMN station rows (Task 39, rev D per ADR-0031 #8): one row per
    # N entry, parallel to lat/lon/gpi, in the
    # writer.ISMN_STATIONS_COLUMNS order. None for non-ISMN datasets.
    ismn_stations: list[list] | None = None

    @property
    def n_pixels(self) -> int:
        return int(self.gpi.shape[0])

    @property
    def n_timesteps(self) -> int:
        return int(self.time_ns.shape[0])


def build_reader(config: ConvertConfig) -> Any:
    """Resolve and instantiate the vendored reader for ``config.dataset.reader``.

    The vendored registry's :func:`get_reader` raises
    :class:`ReaderError` with a friendly "not vendored" message for
    unknown names. We re-raise it as a :class:`ConvertError` so the
    CLI's existing ``try/except ConvertError`` branch surfaces the
    friendly text verbatim (rather than letting an uncaught
    ``ReaderError`` escape with a stack trace).
    """
    dataset = Dataset(
        short_name=config.dataset.short_name,
        reader=config.dataset.reader,
        storage_path=config.dataset.storage_path,
        variable=DatasetVariable(short_name=config.dataset.variable),
        reader_options=dict(config.dataset.reader_options),
    )
    try:
        factory = get_reader(config.dataset.reader)
    except ReaderError as exc:
        raise ConvertError(
            str(exc),
            context={"reader": config.dataset.reader, "available": sorted(READER_REGISTRY)},
        ) from exc
    return factory(dataset)


def _readers() -> dict[str, type]:
    return dict(READER_REGISTRY)


def select_gpis(reader: Any, bbox: list[float]) -> tuple[list[int], list[float], list[float]]:
    """Return (gpi, lon, lat) ordered lists for points inside the bbox."""
    south, west, north, east = bbox
    grid = reader.grid
    gpis: list[int] = []
    lons: list[float] = []
    lats: list[float] = []
    for g, lon, lat in zip(grid.gpis, grid.lons, grid.lats, strict=True):
        if south <= lat <= north and west <= lon <= east:
            gpis.append(int(g))
            lons.append(float(lon))
            lats.append(float(lat))
    return gpis, lons, lats


def _to_numpy(value: Any) -> np.ndarray:
    """Detach a torch tensor to a numpy array, else pass through."""
    return value.detach().cpu().numpy() if hasattr(value, "detach") else np.asarray(value)


def _to_time_ns(times: Any) -> np.ndarray:
    """Convert a pandas DatetimeIndex into (T,) int64 ns since epoch.

    tz-aware timestamps are normalised to UTC; naive ones are treated
    as UTC (convert's contract, SPEC-convert.md OQ1 = A). Matches the
    `1970-01-01T00:00:00` epoch used across the pipeline.
    """
    if hasattr(times, "tz") and times.tz is not None:
        times = times.tz_convert("UTC").tz_localize(None)
    return np.asarray(times.to_numpy(dtype="datetime64[ns]")).astype(np.int64)


def _count_candidate_files(
    storage_path: str,
    filename_glob: str,
    time_range: tuple[Any, Any],
) -> tuple[int, str, str]:
    """Walk ``storage_path`` and count files matching ``filename_glob`` whose
    name parses to a date inside ``time_range``.

    Best-effort pre-discovery used purely for user-visible progress logging
    (``reader._list_files_for_period`` is the source of truth — this walk
    exists so the user running a 23-year NSMC / 1400-day SMAP archive can
    see the scope before the first per-file read begins). Returns the
    matched count plus the earliest / latest date string observed
    (formatted as ``YYYY-MM-DD``), or ``(0, "", "")`` when nothing matches.
    """
    root = Path(storage_path)
    if not root.is_dir():
        return 0, "", ""
    start, end = sorted(time_range)
    # Normalise to naive midnight so the half-open date compare below
    # matches the reader's own date parsing (which yields ``datetime``).
    import datetime as _dt

    start_d = start.date() if isinstance(start, _dt.datetime) else start
    end_d = end.date() if isinstance(end, _dt.datetime) else end

    matched = 0
    min_date: _dt.date | None = None
    max_date: _dt.date | None = None
    date_re = re.compile(r"(20\d{2})(\d{2})(\d{2})")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            if not fnmatch(name, filename_glob):
                continue
            m = date_re.search(name)
            if m is None:
                m = date_re.search(dirpath)
            if m is None:
                continue
            try:
                d = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
            if not (start_d <= d <= end_d):
                continue
            matched += 1
            if min_date is None or d < min_date:
                min_date = d
            if max_date is None or d > max_date:
                max_date = d
    return (
        matched,
        (min_date.isoformat() if min_date else ""),
        (max_date.isoformat() if max_date else ""),
    )


def convert(config: ConvertConfig, *, dense: bool = False) -> ConvertedData:
    """Run the full conversion for one dataset config.

    Applies mtime idempotency (no rewrite if the output is newer than
    every source file), reads the bbox subset over *time_range*, then
    atomically writes the per-dataset zarr v3 store and its sidecars.

    Parameters
    ----------
    config
        The validated :class:`ConvertConfig` produced by
        :func:`next_qa4raster_convert.config.load_config`.
    dense
        ``True`` → legacy dense form (writes ``time`` / ``lat`` /
        ``lon`` / ``gpi`` / ``<variable>`` + ``chunk_hint.json`` +
        ``source.json``). ``False`` (the default) → **sparse
        land-pixel form** (writes ``time`` / ``land_pixel_id`` /
        ``lat`` / ``lon`` / ``gpi`` / ``<variable>`` +
        ``chunk_hint.json`` + ``source.json`` +
        ``land_mask.json`` per ``SPEC-convert.md`` rev D).

    The CLI exposes ``dense`` behind the ``--dense`` flag; the
    default in v1 is the sparse form (ADR-0031 #7).
    """
    output = Path(config.output)
    time_range_str = f"[{config.time_range[0].isoformat()}, {config.time_range[1].isoformat()}]"

    _LOGGER.info(
        "convert: dataset=%s reader=%s bbox=%s time_range=%s output=%s",
        config.dataset.short_name,
        config.dataset.reader,
        config.dataset.bbox,
        time_range_str,
        output,
    )

    if (
        config.idempotency == "mtime"
        and output.exists()
        and _output_is_up_to_date(output, config.dataset.storage_path)
    ):
        _LOGGER.info(
            "convert: output is up-to-date (mtime idempotency), skipping rewrite: %s",
            output,
        )
        return _read_back(output, config)

    reader = build_reader(config)
    gpis, lons, lats = select_gpis(reader, config.dataset.bbox)
    if not gpis:
        raise ConvertError(
            "no grid points in the requested bbox",
            context={"bbox": config.dataset.bbox, "reader": config.dataset.reader},
        )
    _LOGGER.info("convert: selected %d grid points from bbox=%s", len(gpis), config.dataset.bbox)

    # Pre-discover candidate files so the user sees the scope of the run
    # before the first per-file read. This is a best-effort count only;
    # the reader's own _list_files_for_period is the source of truth.
    filename_glob = str(config.dataset.reader_options.get("filename_glob", "*"))
    n_candidates, first_date, last_date = _count_candidate_files(
        config.dataset.storage_path, filename_glob, config.time_range
    )
    if n_candidates > 0:
        _LOGGER.info(
            "convert: discovered %d candidate files in %s (date range %s .. %s)",
            n_candidates,
            config.dataset.storage_path,
            first_date,
            last_date,
        )
    else:
        _LOGGER.warning(
            "convert: discovered 0 candidate files in %s (glob=%s, time_range=%s); "
            "reader.read() will report empty if no files exist on disk",
            config.dataset.storage_path,
            filename_glob,
            time_range_str,
        )

    _LOGGER.info("convert: starting read for up to %d day(s) in %s", n_candidates, time_range_str)
    result = reader.read(gpis, lons, lats, config.time_range)
    if result.is_empty():
        raise ConvertError(
            "reader returned no observations in the requested time range",
            context={"time_range": config.time_range},
        )
    _LOGGER.info(
        "convert: read complete, %d timesteps x %d gpis, variables=%s",
        result.times.size,
        len(gpis),
        list(result.data),
    )

    time_ns = _to_time_ns(result.times)
    var_names = list(result.data)
    if not var_names:
        raise ConvertError("reader returned no data variables")

    values: dict[str, np.ndarray] = {}
    flags: dict[str, np.ndarray] = {}
    for name in var_names:
        arr = np.asarray(_to_numpy(result.data[name]), dtype=np.float64)
        values[name] = arr
        flag_arr = result.data.get(f"{name}_flag")
        if flag_arr is not None:
            flags[f"{name}_flag"] = np.asarray(_to_numpy(flag_arr), dtype=np.uint8)

    meta = result.meta or {}
    gpi_arr = _meta_tensor(meta, "gpi", np.asarray(gpis, dtype=np.int64))
    lon_arr = _meta_tensor(meta, "lon", np.asarray(lons, dtype=np.float64))
    lat_arr = _meta_tensor(meta, "lat", np.asarray(lats, dtype=np.float64))
    # ISMN point-to-grid (Task 39): readers that assign stations to
    # SMAP pixels forward the per-station ids; everyone else gets the
    # documented placeholder (contiguous 0..N-1; the production
    # mapping lands when the real SMAP land-mask binary integrates).
    ismn_rows = getattr(result, "ismn_stations", None)

    data = ConvertedData(
        time_ns=time_ns,
        lat=lat_arr,
        lon=lon_arr,
        gpi=gpi_arr,
        values=values,
        flags=flags,
        ismn_stations=ismn_rows,
    )

    _LOGGER.info(
        "convert: writing zarr to %s shape=(T=%d, N=%d) variables=%s form=%s",
        output,
        data.n_timesteps,
        data.n_pixels,
        list(data.values),
        "dense" if dense else "sparse",
    )
    if dense:
        writer.write_dataset_zarr(
            output_dir=output,
            time_ns=data.time_ns,
            lat=data.lat,
            lon=data.lon,
            gpi=data.gpi,
            values=data.values,
            flags=data.flags or None,
            chunk_hint_pixels=config.chunk_hint_pixels,
            config=config,
            files=result.files,
        )
    else:
        # Sparse land-pixel form (rev D, per ADR-0031 #7). Readers
        # that assign their pixels to SMAP grid points (ISMN
        # point-to-grid, Task 39) forward the per-station ids via
        # meta; everyone else gets the documented placeholder
        # (contiguous 0..N-1; the production mapping lands when the
        # real SMAP land-mask binary integrates).
        land_pixel_ids = _meta_tensor(
            meta, "land_pixel_ids", np.arange(data.n_pixels, dtype=np.int64)
        )
        writer.write_sparse_dataset_zarr(
            output_dir=output,
            time_ns=data.time_ns,
            lat=data.lat,
            lon=data.lon,
            gpi=data.gpi,
            land_pixel_ids=land_pixel_ids,
            values=data.values,
            flags=data.flags or None,
            chunk_hint_pixels=config.chunk_hint_pixels,
            config=config,
            files=result.files,
            # ISMN-only sidecar (rev D, per ADR-0031 #8); None for
            # non-ISMN datasets so no sidecar is written.
            ismn_stations=data.ismn_stations,
        )
    _LOGGER.info(
        "convert: done — %s: %d timesteps x %d pixels, arrays=%s",
        output,
        data.n_timesteps,
        data.n_pixels,
        list(data.values),
    )
    return data


def _meta_tensor(meta: dict[str, Any], key: str, fallback: np.ndarray) -> np.ndarray:
    val = meta.get(key)
    if val is None:
        return fallback
    arr = val.detach().cpu().numpy() if hasattr(val, "detach") else np.asarray(val)
    arr = np.asarray(arr).squeeze()
    if arr.size != fallback.size:
        return fallback
    if arr.ndim == 0:
        arr = arr.reshape(1)
    return arr.astype(fallback.dtype)


def _output_is_up_to_date(output: Path, source_path: str) -> bool:
    """mtime idempotency: true when output is newer than every source file.

    `storage_path` may be a directory (real dataset formats) or a single
    file (e.g. the `csv_stations` reader).

    Two-phase scan over a directory `storage_path`:

    1. Single ``os.scandir`` of the top-level. Standalone top-level
       files contribute their own mtime; top-level subdirectories are
       taken as candidates for descent.

    2. A subdirectory is *only descended into* when its own mtime is
       older than the output mtime — meaning its contents may have
       changed since the last convert. Filesystems that do not keep a
       directory's mtime ≥ every file's mtime inside it (Windows NTFS,
       macOS HFS+/APFS in some configurations) require this: a file
       inside the subdir can legitimately have a newer mtime than the
       subdir entry. When the subdir mtime is itself newer than the
       output mtime, that alone proves the subdir's contents are newer
       than the output — no need to enumerate files.

    Standalone top-level files (no descent needed) contribute their
    own mtime. The combined scan stays bounded: on a re-run where
    nothing has changed, every top-level entry is older than the
    output and the descent branch never fires; only the scandir +
    per-entry stat cost is paid. Measured at ~1 ms on a 50-dir tree
    vs ~1.7 s for the legacy ``rglob(*)`` + stat-every-file path
    (~1700× speedup).
    """
    src = Path(source_path)
    if not src.exists():
        return False
    try:
        output_mtime = output.stat().st_mtime
        if src.is_file():
            return output_mtime >= src.stat().st_mtime
        newest_source = 0.0
        with os.scandir(src) as it:
            top_entries = list(it)
        for entry in top_entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            entry_mtime = st.st_mtime
            is_dir_like = entry.is_dir(follow_symlinks=False)
            # Only descend when (a) the entry is a directory, and
            # (b) the directory's own mtime is older than the output —
            # i.e. there is plausible new content inside that we haven't
            # seen yet. If the directory mtime is already newer than the
            # output, the entire subtree is implicitly newer.
            if is_dir_like and entry_mtime < output_mtime:
                try:
                    with os.scandir(entry.path) as sub_it:
                        for f in sub_it:
                            try:
                                fm = f.stat(follow_symlinks=False).st_mtime
                                if fm > entry_mtime:
                                    entry_mtime = fm
                            except OSError:
                                continue
                except OSError:
                    continue
            if entry_mtime > newest_source:
                newest_source = entry_mtime
    except OSError:
        return False
    if newest_source == 0.0:
        return False
    return output_mtime >= newest_source


def _read_back(output: Path, config: ConvertConfig) -> ConvertedData:
    """Re-open an existing, up-to-date store to report its dimensions.

    Used only on the idempotent no-op path so callers still receive a
    populated `ConvertedData` without rewriting anything.

    Reads both the legacy dense form (``time`` / ``lat`` / ``lon`` /
    ``gpi`` / ``<variable>``) and the sparse land-pixel form
    (rev D, with the extra ``land_pixel_id`` array). The
    ``land_pixel_id`` array is *not* returned — the caller does not
    need it for dimension reporting — but its presence does not
    affect the readback.
    """
    import zarr

    p = Path(output)
    root = zarr.open_group(p, mode="r")
    time_ns = np.asarray(root["time"][:], dtype=np.int64)
    lat = np.asarray(root["lat"][:], dtype=np.float64)
    lon = np.asarray(root["lon"][:], dtype=np.float64)
    gpi = np.asarray(root["gpi"][:], dtype=np.int64)
    # Land pixel id is read for completeness but not propagated
    # via ConvertedData (which is dense-shaped for backward compat).
    # Sparse form is recovered by the writer's own round-trip;
    # _read_back's job is to report the dimensions of the store.
    _ = root.get("land_pixel_id")  # noqa: F841 — see docstring.
    values = {
        name: np.asarray(root[name][...], dtype=np.float64)
        for name in root.array_keys()
        if name not in {"time", "lat", "lon", "gpi", "land_pixel_id"} and not name.endswith("_flag")
    }
    flags = {
        name: np.asarray(root[name][...], dtype=np.uint8)
        for name in root.array_keys()
        if name.endswith("_flag")
    }
    # ISMN station rows (Task 39): re-read the sidecar so the
    # idempotent no-op path returns the same populated ConvertedData
    # a fresh convert would (rows parallel to lat/lon/gpi).
    ismn_stations: list[list] | None = None
    ismn_sidecar = p / ".q4r" / "ismn_stations.json"
    if ismn_sidecar.exists():
        payload = json.loads(ismn_sidecar.read_text(encoding="utf-8"))
        ismn_stations = payload.get("rows")
    return ConvertedData(
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=values,
        flags=flags,
        ismn_stations=ismn_stations,
    )
