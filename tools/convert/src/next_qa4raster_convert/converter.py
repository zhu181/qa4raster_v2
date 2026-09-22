"""High-level conversion: reader adapter + orientation + idempotency.

`convert` is deliberately thin: it builds a reader (from the
vendored `next_qa4raster_convert.readers` subset) for the configured
dataset, reads the requested bbox × time-range slice once, and hands
the arrays to the atomic zarr writer. No temporal matching happens
here (that is `align`'s job).

Per [`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5, `tools/convert/` vendors only the format
readers this repo's tests and example actually exercise (synthetic +
csv_stations in v1); other formats are documented as out-of-scope
gaps. This module imports nothing from the deprecated sibling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from next_qa4raster_convert import writer
from next_qa4raster_convert.config import ConvertConfig
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.registry import READER_REGISTRY, get_reader


@dataclass
class ConvertedData:
    """Oriented 1-D/2-D arrays ready for the zarr writer."""

    time_ns: np.ndarray  # (T,) int64 ns since Unix epoch
    lat: np.ndarray  # (N,) float64
    lon: np.ndarray  # (N,) float64
    gpi: np.ndarray  # (N,) int64
    values: dict[str, np.ndarray]  # name -> (T, N) float64
    flags: dict[str, np.ndarray] = field(default_factory=dict)  # name -> (T, N)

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


def convert(config: ConvertConfig) -> ConvertedData:
    """Run the full conversion for one dataset config.

    Applies mtime idempotency (no rewrite if the output is newer than
    every source file), reads the bbox subset over *time_range*, then
    atomically writes the per-dataset zarr v3 store and its sidecars.
    """
    output = Path(config.output)

    if (
        config.idempotency == "mtime"
        and output.exists()
        and _output_is_up_to_date(output, config.dataset.storage_path)
    ):
        return _read_back(output, config)

    reader = build_reader(config)
    gpis, lons, lats = select_gpis(reader, config.dataset.bbox)
    if not gpis:
        raise ConvertError(
            "no grid points in the requested bbox",
            context={"bbox": config.dataset.bbox, "reader": config.dataset.reader},
        )

    result = reader.read(gpis, lons, lats, config.time_range)
    if result.is_empty():
        raise ConvertError(
            "reader returned no observations in the requested time range",
            context={"time_range": config.time_range},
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

    data = ConvertedData(
        time_ns=time_ns,
        lat=lat_arr,
        lon=lon_arr,
        gpi=gpi_arr,
        values=values,
        flags=flags,
    )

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
    file (e.g. the `csv_stations` reader). Use the file itself when it
    is a file, else walk the tree.
    """
    src = Path(source_path)
    if not src.exists():
        return False
    newest_source = 0.0
    try:
        if src.is_file():
            newest_source = src.stat().st_mtime
        else:
            for p in src.rglob("*"):
                if p.is_file():
                    newest_source = max(newest_source, p.stat().st_mtime)
    except OSError:
        return False
    if newest_source == 0.0:
        return False
    return output.stat().st_mtime >= newest_source


def _read_back(output: Path, config: ConvertConfig) -> ConvertedData:
    """Re-open an existing, up-to-date store to report its dimensions.

    Used only on the idempotent no-op path so callers still receive a
    populated `ConvertedData` without rewriting anything.
    """
    import zarr

    p = Path(output)
    root = zarr.open_group(p, mode="r")
    time_ns = np.asarray(root["time"][:], dtype=np.int64)
    lat = np.asarray(root["lat"][:], dtype=np.float64)
    lon = np.asarray(root["lon"][:], dtype=np.float64)
    gpi = np.asarray(root["gpi"][:], dtype=np.int64)
    values = {
        name: np.asarray(root[name][...], dtype=np.float64)
        for name in root.array_keys()
        if not name.startswith("_flag")
    }
    flags = {
        name: np.asarray(root[name][...], dtype=np.uint8)
        for name in root.array_keys()
        if name.endswith("_flag")
    }
    return ConvertedData(time_ns=time_ns, lat=lat, lon=lon, gpi=gpi, values=values, flags=flags)
