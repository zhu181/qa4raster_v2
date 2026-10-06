"""Unified single-file-per-timestep raster reader (vendored).

The reader is registered as ``geo_raster_file`` and is configured entirely
through ``Dataset.reader_options``. It supports three on-disk layouts out
of the box:

* ``envi_bsq`` – ENVI Standard files (``.img`` + ``.hdr`` companion). Used by
  the NSMC (National Satellite Meteorological Centre) SMC daily soil
  moisture product on disk as
  (``F:\\DATA\\数据集\\<year>\\SmC_MERG_Day_<YYYYMMDD>_Global.{hdr,img}``)
  — the path_template in the JSON config still matches this legacy
  filename prefix; the dataset's metadata (``short_name`` /
  ``pretty_name`` / ``version``) reports the data as NSMC SMC.
  Decoded directly from the BSQ layout — no third-party library required.
* ``geotiff_strip`` – single-band strip-based GeoTIFFs (FY3B/C/D MWRI soil
  moisture). The TIFF IFD is parsed in pure Python; float32 strips are
  decoded into a 2-D numpy array.
* ``hdf5_smap`` – NASA SMAP SPL3SMP_E HDF5 files
  (``F:\\DATA\\smap\\<YYYY.MM.DD>\\SMAP_L3_SM_P_E_<YYYYMMDD>_*.h5``). Uses the
  optional :mod:`h5py` package.

All three layouts share the same surface so they compose with the existing
filter pipeline and with parallel batching:

* ``grid`` – a static :class:`GridInfo` (lon/lat origin, dx/dy, n_cols/n_rows)
  with a deterministic integer ``gpi`` per pixel.
* ``read(gpis, lons, lats, period)`` – returns a :class:`ReadResult` whose
  ``data`` dict maps the configured variable ``short_name`` (and any
  ``extras`` like quality flags) to a ``np.ndarray`` of shape ``(T, N)``.

The reader also performs:

* **Parallel decoding** of multiple files per ``read`` call using a
  thread-pool (file I/O is the bottleneck; the math is trivial).
* **LRU file cache** so subsequent reads in the same worker process reuse
  the decoded numpy array instead of re-reading from disk.
* **Flag columns are kept, not filtered** – quality-flag variables appear
  under their declared name in ``data`` with their bits intact, so a
  downstream validator can apply whatever policy the research question
  calls for.

  ⚠ **There is no filter engine.** The vendored sibling shipped
  ``FIL_BITMASK`` / ``FIL_ALL_VALID_RANGE`` and a ``filters`` config key;
  this port carries neither. A config declaring ``dataset.filters`` is
  now a hard ``ConvertError`` (``SPEC-convert.md`` rev U #17) rather
  than a silent no-op — an earlier version of this docstring claimed
  those filters "work transparently", which was false, and a config
  written to it applied no filtering at all.

Provenance
----------

Vendored verbatim from
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/geo_raster.py``
(sibling license: MIT). Changes from the sibling, applied per the
existing ``tools/convert`` vendoring audit:

* Sibling imports of ``neo_qa4raster.core.models`` /
  ``neo_qa4raster.readers.base`` / ``neo_qa4raster.readers.registry`` are
  rewritten to ``next_qa4raster_convert.readers.models`` /
  ``next_qa4raster_convert.readers.base``. The local :mod:`.registry`
  builds ``READER_REGISTRY`` explicitly (no decorator), so the
  ``@register_reader(...)`` decorator is dropped and the class is wired
  up directly in :mod:`.registry`.
* ``from neo_qa4raster.utils.devices import tensor_from`` is removed;
  ``tensor_from(x)`` calls are replaced by
  ``np.asarray(x, dtype=np.float64)``. The sibling's ``tensor_from`` was
  a ``torch.as_tensor(..., dtype=torch.float64)`` wrapper; the local
  orchestrator (``converter._to_numpy``) is now a plain ``np.asarray``
  (Task 32 removed the ``hasattr(value, 'detach')`` branch), so plain
  numpy is correct.
* ``import torch`` is removed; the dense ``ReadResult`` paths now return
  ``np.ndarray`` per the vendored :class:`ReadResult` contract.
* ``SparseReadResult`` was never used by this reader (it only implements
  :meth:`read`); no code path drops are required.
* The optional ``_read_hdf5_smap`` branch keeps its ``h5py`` import
  guard. ``h5py`` lands in ``pyproject.toml`` in a separate commit per
  the spec; until then the SMAP live tests will skip with a clear
  error.

Configuration example (NSMC SMC daily SM)::

    {
      "short_name": "NSMC",
      "reader": "geo_raster_file",
      "storage_path": "F:/DATA/数据集",
      "variable": "sm",
      "reader_options": {
        "format": "envi_bsq",
        "grid": {"n_cols": 3600, "n_rows": 1800,
                 "lon_origin": -180.0, "lat_origin": 90.0,
                 "dx": 0.1, "dy": 0.1},
        "path_template": "{year}/SmC_MERG_Day_{date}_Global.img",
        "filename_glob": "*.img",
        "date_regex": "(20\\d{2})(\\d{2})(\\d{2})",
        "date_groups": {"year": 1, "month": 2, "day": 3},
        "date_format": "%Y%m%d",
        "fill_value": -9999.0
      }
    }

FY3B / FY3C / FY3D (same reader, different template_vars)::

    {
      "reader": "geo_raster_file",
      "reader_options": {
        "format": "geotiff_strip",
        "grid": {"n_cols": 3600, "n_rows": 1800, ...},
        "path_template": "{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
        "template_vars": {"sat": "B", "pass": "A"},
        "date_regex": "(20\\d{2})(\\d{2})(\\d{2})",
        "date_groups": {"year": 1, "month": 2, "day": 3},
        "fill_value": null
      }
    }

SMAP::

    {
      "reader": "geo_raster_file",
      "reader_options": {
        "format": "hdf5_smap",
        "grid": {"n_cols": 1624, "n_rows": 2436,
                 "lon_origin": -173.675, "lat_origin": 85.044,
                 "dx": 0.22125, "dy": 0.22125},
        "path_template": "{date}/SMAP_L3_SM_P_E_{date}_R19240_001.h5",
        "date_regex": "(20\\d{2})\\.(\\d{2})\\.(\\d{2})",
        "date_groups": {"year": 1, "month": 2, "day": 3},
        "date_format": "%Y.%m.%d",
        "extras": {
          "qual": {"path": "Soil_Moisture_Retrieval_Data/retrieval_qual_flag"}
        },
        "valid_range": [0.0, 1.0],
        "fill_value": -9999.0
      }
    }

**There is no filter pipeline.** The sibling's equivalent block read::

    "filters": [
      "FIL_ALL_VALID_RANGE",
      {"name": "FIL_BITMASK", "parameters": {"bits": 1, "column": "qual"}}
    ]

Neither filter is implemented here, and that block is now rejected
outright with a ``ConvertError``. Two things follow for a config that
wants to drop pixels by ``qual``:

- ``valid_range`` and ``fill_value`` in ``reader_options`` still work.
  They are *value* filters and remain in scope (#17).
- Deciding what a ``qual`` bit *means* is not ``convert``'s to do. Do
  it in validation, where the research question is known.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import struct
import threading
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from next_qa4raster_convert.grids.regrid import bilinear_regrid, temporal_composite
from next_qa4raster_convert.grids.smap_grid import SMAP_GRID_NAME
from next_qa4raster_convert.readers.base import BaseReader, ReaderError, ReadResult
from next_qa4raster_convert.readers.models import Dataset, GridInfo
from next_qa4raster_convert.timeaxis import to_time_ns

_LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# option dataclasses
# ---------------------------------------------------------------------------


@dataclass
class GridSpec:
    """Static geographic layout used to compute ``gpi <-> (row, col)``.

    ``dx`` and ``dy`` are **pixel sizes**, not signed steps. ``lons_lats``
    subtracts ``(rows + 0.5) * dy`` to walk north to south, so a negative
    ``dy`` walks the wrong way and mirrors every latitude while still
    producing a plausible-looking array. That is not hypothetical: both
    parity fixtures spelled it ``dy: -0.1``, copying the archive presets'
    ``dlat``, and neither noticed for as long as the tests existed --
    because both readers were handed one reader's coordinates, so the raw
    reader's own grid was never compared against the archive's.

    `__post_init__` therefore rejects a non-positive step. A caller who
    genuinely has a south-to-north source can express it by transposing
    the grid, which is visible, rather than by a sign that silently
    mirrors.
    """

    n_cols: int
    n_rows: int
    lon_origin: float  # x of the top-left pixel centre
    lat_origin: float  # y of the top-left pixel centre
    dx: float
    dy: float
    crs: str = "EPSG:4326"

    def __post_init__(self) -> None:
        for name, value in (("dx", self.dx), ("dy", self.dy)):
            if not value > 0:
                raise ValueError(
                    f"reader_options.grid.{name} must be a positive pixel size; "
                    f"got {value!r}. This reader walks north-to-south by "
                    f"subtracting (index + 0.5) * {name}, so a negative step "
                    f"mirrors the axis rather than erroring."
                )

    def gpi(self, row: int, col: int) -> int:
        return int(row) * int(self.n_cols) + int(col)

    def rowcol(self, gpi: int) -> tuple[int, int]:
        col = int(gpi) % int(self.n_cols)
        row = int(gpi) // int(self.n_cols)
        return row, col

    def lons_lats(self) -> tuple[list[float], list[float]]:
        """Pre-compute lon / lat for every pixel (column-major layout)."""
        rows = np.repeat(np.arange(self.n_rows), self.n_cols)
        cols = np.tile(np.arange(self.n_cols), self.n_rows)
        lons = (self.lon_origin + (cols + 0.5) * self.dx).astype(np.float64)
        lats = (self.lat_origin - (rows + 0.5) * self.dy).astype(np.float64)
        return lons.tolist(), lats.tolist()


@dataclass
class VarSpec:
    """How to extract one output variable from a single file.

    * ``path`` – HDF5 path (e.g. ``Soil_Moisture_Retrieval_Data/soil_moisture``).
      Required for ``hdf5_smap``, ignored for raster formats.
    * ``band`` – 1-based band index for multi-band raster products.
    * ``kind`` – ``"measurement"`` or ``"flag"``, and it decides which
      sanitiser runs. This is not cosmetic: `valid_range` is a
      physical-plausibility filter, so applying a moisture's
      ``[0.0, 1.0]`` to a bitfield NaNs every value that carries a bit
      (Task 133). A ``"measurement"`` takes `fill_value` **and**
      `valid_range` and is narrowed to float32; a ``"flag"`` takes
      `fill_value` only and keeps its source width.

      The default is ``"flag"``. That is the safe direction to be wrong
      in: a spec that omits ``kind`` loses a plausibility filter, which
      is visible in the data, rather than silently destroying flag bits,
      which is not. Declare ``"measurement"`` explicitly for every
      variable that is genuinely a number — including a pass-scoped
      moisture pair such as SMAP's `sm_am` / `sm_pm`.
    """

    path: str | None = None
    band: int = 1
    dtype: str | None = None
    kind: str = "flag"

    def __post_init__(self) -> None:
        if self.kind not in ("measurement", "flag"):
            raise ValueError(
                f"geo_raster_file: variable kind must be 'measurement' or 'flag', got {self.kind!r}"
            )


@dataclass
class ReaderOptions:
    """Parsed view of ``Dataset.reader_options``."""

    format: str
    grid: GridSpec
    path_template: str
    filename_glob: str = "*"
    date_regex: str = r"(20\d{2})(\d{2})(\d{2})"
    date_groups: dict[str, int] = field(default_factory=lambda: {"year": 1, "month": 2, "day": 3})
    date_format: str = "%Y%m%d"
    extras: dict[str, VarSpec] = field(default_factory=dict)
    fill_value: float | None = -9999.0
    valid_range: tuple[float, float] | None = None
    subsample: int = 1
    parallel_io: dict[str, Any] = field(default_factory=lambda: {"enabled": True, "max_workers": 4})
    cache_bytes: int = 1024 * 1024 * 1024
    template_vars: dict[str, str] = field(default_factory=dict)
    # Regrid-specific options (used by NSMC / FY-3 regrid formats)
    regrid_target_grid: str | None = None  # target grid identifier; None = no regrid
    composite_window_hours: float = 12.0  # FY-3 temporal compositing window half-width


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _coerce_grid(raw: dict[str, Any]) -> GridSpec:
    return GridSpec(
        n_cols=int(raw["n_cols"]),
        n_rows=int(raw["n_rows"]),
        lon_origin=float(raw["lon_origin"]),
        lat_origin=float(raw["lat_origin"]),
        dx=float(raw["dx"]),
        dy=float(raw["dy"]),
        crs=str(raw.get("crs", "EPSG:4326")),
    )


def _coerce_var(name: str, raw: dict[str, Any] | None) -> VarSpec:
    """Build a `VarSpec` from a config fragment.

    `kind` is only passed when the config actually mentions it, so
    `VarSpec`'s own default is the single source of truth. Restating the
    default here is what made a flipped default invisible to the tests:
    the field said one thing and the parser said another, and mutating
    the field changed nothing.
    """
    raw = raw or {}
    kwargs: dict[str, Any] = {
        "path": raw.get("path"),
        "band": int(raw.get("band", 1)),
        "dtype": raw.get("dtype"),
    }
    if "kind" in raw:
        kwargs["kind"] = raw["kind"]
    return VarSpec(**kwargs)


def _coerce_options(opts: dict[str, Any]) -> ReaderOptions:
    if "format" not in opts:
        raise ValueError("geo_raster_file: reader_options.format is required")
    if "grid" not in opts:
        raise ValueError("geo_raster_file: reader_options.grid is required")
    if "path_template" not in opts:
        raise ValueError("geo_raster_file: reader_options.path_template is required")
    extras: dict[str, VarSpec] = {}
    for key, val in (opts.get("extras") or {}).items():
        extras[key] = _coerce_var(key, val)
    valid_range_raw = opts.get("valid_range")
    valid_range: tuple[float, float] | None
    if valid_range_raw and len(valid_range_raw) == 2:
        valid_range = (float(valid_range_raw[0]), float(valid_range_raw[1]))
    else:
        valid_range = None
    date_groups_raw = opts.get("date_groups") or {"year": 1, "month": 2, "day": 3}
    date_groups = {k: int(v) for k, v in date_groups_raw.items()}
    has_fill = "fill_value" in opts
    fill_raw = opts.get("fill_value")
    if has_fill and fill_raw is None:
        fill_value: float | None = None
    elif has_fill:
        fill_value = float(fill_raw)
    else:
        fill_value = -9999.0  # dataclass default
    parallel = opts.get("parallel_io") or {"enabled": True, "max_workers": 4}
    if not isinstance(parallel, dict):
        raise ValueError("geo_raster_file: parallel_io must be a JSON object")
    template_vars = {k: str(v) for k, v in (opts.get("template_vars") or {}).items()}
    regrid_target_grid = opts.get("regrid_target_grid")
    if regrid_target_grid is not None:
        regrid_target_grid = str(regrid_target_grid)
    composite_window_hours = float(opts.get("composite_window_hours", 12.0))
    kwargs = dict(
        format=str(opts["format"]).lower(),
        grid=_coerce_grid(opts["grid"]),
        path_template=str(opts["path_template"]),
        filename_glob=str(opts.get("filename_glob", "*")),
        date_regex=str(opts.get("date_regex", r"(20\d{2})(\d{2})(\d{2})")),
        date_groups=date_groups,
        date_format=str(opts.get("date_format", "%Y%m%d")),
        extras=extras,
        valid_range=valid_range,
        subsample=max(1, int(opts.get("subsample", 1))),
        parallel_io=parallel,
        cache_bytes=int(opts.get("cache_bytes", 1024 * 1024 * 1024)),
        template_vars=template_vars,
        regrid_target_grid=regrid_target_grid,
        composite_window_hours=composite_window_hours,
    )
    if has_fill:
        kwargs["fill_value"] = fill_value
    return ReaderOptions(**kwargs)


# ---------------------------------------------------------------------------
# format-specific low-level readers
# ---------------------------------------------------------------------------


def _parse_envi_header(path: Path) -> dict[str, Any]:
    """Tiny ENVI header parser — returns the keys we care about."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    out: dict[str, Any] = {"header_offset": 0, "interleave": "bsq", "data_type": 4}
    if not text.lstrip().upper().startswith("ENVI"):
        raise ReaderError(f"envi_bsq: {path} does not start with 'ENVI'")
    for line in text.splitlines():
        s = line.strip()
        if not s or s.upper().startswith("ENVI") or s in ("{", "}"):
            continue
        if "=" not in s:
            continue
        key, _, val = s.partition("=")
        key = key.strip().lower()
        val = val.strip().rstrip(",")
        if key in ("samples", "lines", "bands", "data type", "header offset"):
            try:
                out[key.replace(" ", "_")] = int(val)
                continue
            except ValueError:
                pass
        if key == "interleave":
            out["interleave"] = val
        if key == "byte order":
            with contextlib.suppress(ValueError):
                out["byte_order"] = int(val)
    if "data_type" not in out:
        # NSMC SMC ships float32 (data type 4).
        out["data_type"] = 4
    return out


def _envi_dtype_to_numpy(code: int) -> np.dtype:
    return {
        1: np.dtype("uint8"),
        2: np.dtype("int16"),
        3: np.dtype("int32"),
        4: np.dtype("float32"),
        5: np.dtype("float64"),
        12: np.dtype("uint16"),
        13: np.dtype("uint32"),
    }.get(int(code), np.dtype("float32"))


def _read_envi_bsq(path: Path) -> np.ndarray:
    """Read an ENVI Standard file (BSQ) plus its .hdr companion.

    The header parser supports the subset used by NSMC SMC / FY3 datasets:
    ``samples``, ``lines``, ``bands``, ``data type`` (4 = float32),
    ``interleave = bsq``, ``map info`` (for georeferencing).

    This is the full-raster fallback. Prefer :func:`_read_envi_bsq_columns`
    when only a subset of columns is needed — the latter walks the file in
    row order without ever materialising the full 25 MB / 3600×1800 grid.
    """
    hdr = path.with_suffix(".hdr")
    if not hdr.exists():
        hdr_alt = path.with_suffix(".HDR")
        if hdr_alt.exists():
            hdr = hdr_alt
        else:
            raise FileNotFoundError(f"envi_bsq: header not found for {path}")
    meta = _parse_envi_header(hdr)
    if meta["interleave"].lower() != "bsq":
        raise ReaderError(f"envi_bsq: only BSQ interleave is supported; got {meta['interleave']!r}")
    dtype = _envi_dtype_to_numpy(meta["data_type"])
    samples = meta["samples"]
    lines = meta["lines"]
    bands = meta["bands"]
    header_offset = meta.get("header_offset", 0)
    expected = lines * samples * bands * dtype.itemsize
    actual = path.stat().st_size - header_offset
    if actual < expected:
        raise ReaderError(
            f"envi_bsq: file {path} is truncated ({actual} bytes, expected {expected})"
        )
    arr = np.fromfile(path, dtype=dtype, offset=header_offset, count=lines * samples * bands)
    arr = arr.reshape((bands, lines, samples) if bands > 1 else (lines, samples))
    return np.asarray(arr, dtype=np.float32)


def _read_envi_bsq_columns(
    path: Path,
    columns: Sequence[int],
) -> np.ndarray:
    """Read only the requested pixel ``columns`` from an ENVI BSQ file.

    ``columns`` is a list of *column indices within a row* (i.e.
    ``0 <= c < samples``), NOT absolute gpi values — the caller is
    responsible for translating row-major gpi to ``col = gpi % samples``
    before invoking this function.

    Returns a ``(lines, len(columns))`` ``float32`` array. The implementation
    walks the file row-by-row and seeks to each requested column, so the
    full 25 MB raster never lands in worker RAM. The header metadata is
    parsed first (small, always read).

    ``columns`` may contain duplicates; the output preserves the requested
    ordering so callers can map output columns back to the original
    column list. Indices outside ``[0, samples)`` yield ``NaN`` for that
    column across all rows.
    """
    cols_in = columns
    hdr = path.with_suffix(".hdr")
    if not hdr.exists():
        hdr_alt = path.with_suffix(".HDR")
        if hdr_alt.exists():
            hdr = hdr_alt
        else:
            raise FileNotFoundError(f"envi_bsq: header not found for {path}")
    meta = _parse_envi_header(hdr)
    if meta["interleave"].lower() != "bsq":
        raise ReaderError(f"envi_bsq: only BSQ interleave is supported; got {meta['interleave']!r}")
    dtype = _envi_dtype_to_numpy(meta["data_type"])
    samples = int(meta["samples"])
    lines = int(meta["lines"])
    bands = int(meta["bands"])
    header_offset = int(meta.get("header_offset", 0))
    if bands != 1:
        # Multi-band BSQ isn't on the supported path yet; fall back to the
        # full-raster reader. The orchestrator's call sites never request
        # multi-band products, so this branch is a safety net only.
        full = _read_envi_bsq(path)
        if full.ndim == 3:
            full = full[0]
        return full[:, list(cols_in)].astype(np.float32, copy=False)

    requested = [int(c) for c in cols_in]
    n_out = len(requested)
    if n_out == 0:
        return np.empty((lines, 0), dtype=np.float32)

    valid_mask = np.array([(0 <= c < samples) for c in requested], dtype=bool)
    unique_sorted = sorted({c for c, ok in zip(requested, valid_mask, strict=False) if ok})
    if not unique_sorted:
        return np.full((lines, n_out), np.nan, dtype=np.float32)

    row_bytes = samples * dtype.itemsize
    # One contiguous read per row, then numpy column-gather on the row.
    # This drops the bytes we don't need without per-element ``fp.seek``
    # round-trips.
    out = np.empty((lines, len(unique_sorted)), dtype=np.float32)
    col_idx_arr = np.asarray(unique_sorted, dtype=np.int64)
    with open(path, "rb") as fh:
        fh.seek(header_offset)
        for r in range(lines):
            chunk = fh.read(row_bytes)
            if len(chunk) != row_bytes:
                out[r] = np.nan
                continue
            row = np.frombuffer(chunk, dtype=dtype).reshape(samples)
            out[r] = row[col_idx_arr]

    if len(unique_sorted) == n_out and unique_sorted == requested:
        return out.astype(np.float32, copy=False)
    final = np.full((lines, n_out), np.nan, dtype=np.float32)
    col_to_unique = {c: 0 for c in unique_sorted}
    for j, (c, ok) in enumerate(zip(requested, valid_mask, strict=False)):
        if ok:
            final[:, j] = out[:, col_to_unique[c]]
            col_to_unique[c] += 1
    return final


def _parse_geotiff_ifd(path: Path) -> dict[str, Any]:
    """Parse the IFD of a single-band strip-based GeoTIFF.

    Returns a dict with the keys the reader cares about. Validates that
    the format is supported (1 band, no compression, planar config 1)
    and raises :class:`ReaderError` otherwise.
    """
    with open(path, "rb") as f:
        head = f.read(8)
    if len(head) < 8 or head[:2] not in (b"II", b"MM"):
        raise ReaderError(f"geotiff_strip: not a TIFF ({path})")
    little = head[:2] == b"II"
    endian = "<" if little else ">"
    magic = struct.unpack_from(f"{endian}H", head, 2)[0]
    if magic != 42:
        raise ReaderError(f"geotiff_strip: bad magic {magic} ({path})")
    ifd_off = struct.unpack_from(f"{endian}I", head, 4)[0]

    with open(path, "rb") as f:
        f.seek(ifd_off)
        ifd_buf = f.read(64 * 1024)
    n_entries = struct.unpack_from(f"{endian}H", ifd_buf, 0)[0]
    entries: list[tuple[int, int, int, int]] = []
    for i in range(n_entries):
        off = 2 + 12 * i
        if off + 12 > len(ifd_buf):
            break
        tag, type_, count = struct.unpack_from(f"{endian}HHI", ifd_buf, off)
        entries.append((tag, type_, count, off + 8))

    by_tag: dict[int, tuple[int, int, int]] = {
        tag: (type_, count, voff) for tag, type_, count, voff in entries
    }

    def _read_value(tag: int, default):
        if tag not in by_tag:
            return default
        type_, count, voff = by_tag[tag]
        raw = ifd_buf[voff : voff + 4]
        if type_ == 3 and count == 1:
            return struct.unpack_from(f"{endian}H", raw)[0]
        if type_ == 4 and count == 1:
            return struct.unpack_from(f"{endian}I", raw)[0]
        if type_ == 1 and count <= 4:
            return raw[: max(count, 1)]
        # array lives elsewhere — pointer is the value field itself.
        return struct.unpack_from(f"{endian}I", raw)[0]

    width = _read_value(256, 0)
    height = _read_value(257, 0)
    bits_per_sample = _read_value(258, 32)
    compression = _read_value(259, 1)
    samples_per_pixel = _read_value(277, 1)
    rows_per_strip = _read_value(278, height)
    planar_config = _read_value(284, 1)
    sample_format = _read_value(339, 1)
    so_off = _read_value(273, 0)
    sbc_off = _read_value(279, 0)

    if compression != 1:
        raise ReaderError(f"geotiff_strip: compression {compression} is not supported")
    if samples_per_pixel != 1:
        raise ReaderError(
            f"geotiff_strip: only 1-band images are supported (got {samples_per_pixel})"
        )
    if planar_config != 1:
        raise ReaderError(
            f"geotiff_strip: only chunky/contig planar config is supported (got {planar_config})"
        )

    if sample_format == 3 and bits_per_sample == 32:
        np_dtype = np.dtype("<f4")
    elif sample_format == 1 and bits_per_sample == 32:
        np_dtype = np.dtype("<u4")
    elif sample_format == 2 and bits_per_sample == 32:
        np_dtype = np.dtype("<i4")
    elif bits_per_sample == 16:
        np_dtype = np.dtype("<u2")
    elif bits_per_sample == 8:
        np_dtype = np.dtype("<u1")
    else:
        raise ReaderError(
            f"geotiff_strip: unsupported sample_format={sample_format} bits={bits_per_sample}"
        )

    n_strips = (height + rows_per_strip - 1) // rows_per_strip
    with open(path, "rb") as f:
        f.seek(so_off)
        so_bytes = f.read(n_strips * 4)
        f.seek(sbc_off)
        sbc_bytes = f.read(n_strips * 4)
    strip_offsets = np.frombuffer(so_bytes, dtype=f"{endian}u4")
    strip_byte_counts = np.frombuffer(sbc_bytes, dtype=f"{endian}u4")

    return {
        "width": int(width),
        "height": int(height),
        "np_dtype": np_dtype,
        "rows_per_strip": int(rows_per_strip),
        "strip_offsets": strip_offsets,
        "strip_byte_counts": strip_byte_counts,
    }


def _read_geotiff_strip(path: Path) -> np.ndarray:
    """Read a single-band strip-based GeoTIFF into a 2-D float32 array.

    Parses the IFD + strip-offset arrays from disk on demand; strips are
    loaded with ``np.fromfile`` per strip, so the file is never
    memory-mapped. Files bigger than a few hundred MB work because we
    never load the whole raster at once.
    """
    info = _parse_geotiff_ifd(path)
    width = info["width"]
    height = info["height"]
    np_dtype = info["np_dtype"]
    rows_per_strip = info["rows_per_strip"]
    strip_offsets = info["strip_offsets"]

    out = np.empty((height, width), dtype=np_dtype)
    file_size = path.stat().st_size
    n_strips = len(strip_offsets)
    for strip_idx in range(n_strips):
        off = int(strip_offsets[strip_idx])
        rows_this = min(rows_per_strip, height - strip_idx * rows_per_strip)
        wanted = rows_this * width * np_dtype.itemsize
        if off + wanted > file_size:
            # Truncated strip — likely due to a writer reporting 1799 rows
            # for 1800 declared strips. Fall back to zero-fill for safety.
            out[strip_idx * rows_per_strip : strip_idx * rows_per_strip + rows_this] = 0
            continue
        chunk = np.fromfile(path, dtype=np_dtype, count=rows_this * width, offset=off)
        chunk = chunk.reshape((rows_this, width))
        out[strip_idx * rows_per_strip : strip_idx * rows_per_strip + rows_this] = chunk
    return out.astype(np.float32, copy=False)


def _read_geotiff_strip_columns(
    path: Path,
    columns: Sequence[int],
) -> np.ndarray:
    """Read only the requested pixel ``columns`` from a single-band strip
    GeoTIFF.

    ``columns`` is a list of *column indices within a row* (i.e.
    ``0 <= c < width``), NOT absolute gpi values — the caller is
    responsible for translating row-major gpi to ``col = gpi % width``
    before invoking this function.

    Returns ``(height, len(columns))`` float32. The IFD is parsed once via
    :func:`_parse_geotiff_ifd`; for each strip the requested columns are
    sliced from a single ``np.fromfile`` call rather than materialising the
    full raster.
    """
    info = _parse_geotiff_ifd(path)
    width = info["width"]
    height = info["height"]
    np_dtype = info["np_dtype"]
    rows_per_strip = info["rows_per_strip"]
    strip_offsets = info["strip_offsets"]

    requested = [int(c) for c in columns]
    n_out = len(requested)
    if n_out == 0:
        return np.empty((height, 0), dtype=np.float32)
    valid_mask = np.array([(0 <= c < width) for c in requested], dtype=bool)
    unique_sorted = sorted({c for c, ok in zip(requested, valid_mask, strict=False) if ok})
    if not unique_sorted:
        return np.full((height, n_out), np.nan, dtype=np.float32)
    col_indices = np.asarray(unique_sorted, dtype=np.int64)

    out = np.empty((height, len(unique_sorted)), dtype=np.float32)
    n_strips = len(strip_offsets)
    for strip_idx in range(n_strips):
        rows_this = min(rows_per_strip, height - strip_idx * rows_per_strip)
        off = int(strip_offsets[strip_idx])
        chunk = np.fromfile(path, dtype=np_dtype, count=rows_this * width, offset=off).reshape(
            (rows_this, width)
        )
        out[strip_idx * rows_per_strip : strip_idx * rows_per_strip + rows_this] = chunk[
            :, col_indices
        ]

    if len(unique_sorted) == n_out and unique_sorted == requested:
        return out.astype(np.float32, copy=False)
    final = np.full((height, n_out), np.nan, dtype=np.float32)
    col_to_unique = {c: 0 for c in unique_sorted}
    for j, (c, ok) in enumerate(zip(requested, valid_mask, strict=False)):
        if ok:
            final[:, j] = out[:, col_to_unique[c]]
            col_to_unique[c] += 1
    return final


def _read_hdf5_smap(path: Path, var_spec: VarSpec) -> np.ndarray:
    try:
        import h5py
    except ImportError as exc:
        raise ImportError(
            "hdf5_smap requires h5py; install with "
            "`pip install 'next-qa4raster-convert[geo-raster-file]'`"
        ) from exc
    if not var_spec.path:
        raise ReaderError(f"hdf5_smap: variable.path is required for {path}")
    with h5py.File(path, "r") as f:
        node = f[var_spec.path]
        # The file's own dtype is preserved. This used to force
        # `float32`, which is the wrong shape of decision for a
        # bitfield: it converts the flag to float *before* sanitization
        # can decide anything, so `_sanitize_extras` never sees an
        # integer and cannot honour the source-width rule (#14).
        # A measurement is still narrowed to float32 by `_sanitize`.
        data = np.asarray(node[...])
    return data


# ---------------------------------------------------------------------------
# file discovery + cache
# ---------------------------------------------------------------------------


def _expand_template(template: str, ctx: dict[str, str]) -> str:
    """Resolve ``{name}`` markers; missing keys raise ValueError."""
    out = template
    for k, v in ctx.items():
        out = out.replace("{" + k + "}", v)
    leftover = re.findall(r"\{([^}]+)\}", out)
    if leftover:
        raise KeyError(
            f"geo_raster_file: path_template references missing keys {sorted(set(leftover))}"
        )
    return out


def _file_date(path: Path, regex: str, groups: dict[str, int]) -> datetime | None:
    """Date a file belongs to: its own name, else its directory's name.

    Mirrors the resolution order the caller applies when assigning a
    timestep, so a file returned by the rev S fallback is one the reader
    would have accepted anyway. A ``datetime`` is never falsy, so the
    ``or`` here is a "first non-None", not a truthiness test.
    """
    return _parse_date(path.name, regex, groups) or _parse_date(path.parent.name, regex, groups)


def _find_files(
    root: Path,
    ctx: dict[str, str],
    template: str,
    glob_pat: str,
    target_date: datetime | None = None,
    date_regex: str | None = None,
    date_groups: dict[str, int] | None = None,
) -> list[Path]:
    """Resolve ``template`` and glob ``glob_pat`` underneath the result.

    **rev S.** When the template resolves to a *file* that does not
    exist, fall back to the resolved path's parent directory and keep
    only the files belonging to ``target_date``. Without this a day
    whose sole file is a processing-level variant of the one the
    template names — ``_R19240_002.h5`` where the config says
    ``_R19240_001.h5`` — resolves to nothing at all: no candidate, no
    warning, no timesteps. SMAP 2020 lost 3 valid days this way.

    The date filter is **load-bearing, not defensive**. NSMC's template
    is ``{year}/SmC_MERG_Day_{date}_Global.img`` with
    ``filename_glob: *.img``, so its parent is the whole *year*
    directory: an unfiltered fallback would return every day of the year
    for every day requested.
    """
    resolved = _expand_template(template, ctx)
    candidate = root / resolved
    if candidate.is_file():
        return [candidate] if Path(resolved).match(glob_pat) else []
    if candidate.is_dir():
        return sorted(p for p in candidate.glob(glob_pat) if p.is_file())

    # rev S: the template named a file and that file is not there.
    parent = candidate.parent
    if not parent.is_dir():
        return []
    pool = sorted(p for p in parent.glob(glob_pat) if p.is_file())
    if not pool:
        return []

    if target_date is not None and date_regex and date_groups:
        hits = [p for p in pool if _file_date(p, date_regex, date_groups) == target_date]
        if hits:
            _LOGGER.info(
                "geo_raster_file: path_template resolved to %s, which does not "
                "exist; fell back to %d file(s) in %s for this day",
                resolved,
                len(hits),
                parent,
            )
            return hits

    # Nothing usable for this day. Name the files only when the parent
    # *is* the day directory; for a shared parent (a year of NSMC .img
    # files) listing every file would bury the message.
    if (
        date_regex
        and date_groups
        and _parse_date(parent.name, date_regex, date_groups) == target_date
    ):
        listed = ", ".join(p.name for p in pool[:10])
        if len(pool) > 10:
            listed += f", ... (+{len(pool) - 10} more)"
        _LOGGER.warning(
            "geo_raster_file: %s: path_template resolved to %s, which does not "
            "exist; this day directory holds %d file(s) the template did not "
            "match, none dated for this day: %s. The day is dropped.",
            parent,
            resolved,
            len(pool),
            listed,
        )
    else:
        _LOGGER.warning(
            "geo_raster_file: %s: path_template resolved to %s, which does not "
            "exist; no file in that directory is dated for this day "
            "(%d file(s) present). The day is dropped.",
            parent,
            resolved,
            len(pool),
        )
    return []


def _parse_date(name: str, regex: str, groups: dict[str, int]) -> datetime | None:
    m = re.search(regex, name)
    if not m:
        return None
    try:
        pieces = {k: m.group(int(v)) for k, v in groups.items()}
        return datetime(int(pieces["year"]), int(pieces["month"]), int(pieces["day"]))
    except (KeyError, ValueError, IndexError):
        return None


class _FileCache:
    """LRU cache keyed by ``Path`` with a soft byte budget.

    Reads from cache are numpy.ndarray; if the array size exceeds the
    configured budget the entry is dropped after use. The cache is bounded
    by a coarse ``max(8, cache_bytes // chunk_bytes)`` element count.

    Eviction order is true LRU: ``get`` promotes a hit to the most-recently
    used slot, ``put`` evicts the least-recently used entry when the budget
    is exceeded. ``OrderedDict`` gives us O(1) move-to-end and popitem
    semantics; the lock keeps the operations thread-safe so the parallel
    file decoder can hit the cache concurrently.
    """

    def __init__(self, byte_budget: int) -> None:
        self._byte_budget = max(0, byte_budget)
        self._items: OrderedDict[Path, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()
        # Cumulative counters surfaced via ``stats()`` for diagnostics.
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._current_bytes = 0

    def get(self, path: Path) -> np.ndarray | None:
        with self._lock:
            arr = self._items.get(path)
            if arr is not None:
                self._items.move_to_end(path)
                self._hits += 1
            else:
                self._misses += 1
            return arr

    def put(self, path: Path, arr: np.ndarray) -> None:
        new_size = int(arr.nbytes)
        with self._lock:
            if new_size > self._byte_budget and self._byte_budget > 0:
                # Too big to cache; return without storing.
                return
            existing = self._items.pop(path, None)
            if existing is not None:
                self._current_bytes -= int(existing.nbytes)
            while self._items and self._current_bytes + new_size > self._byte_budget:
                evicted_path, evicted_arr = self._items.popitem(last=False)
                self._current_bytes -= int(evicted_arr.nbytes)
                self._evictions += 1
            self._items[path] = arr
            self._current_bytes += new_size

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._current_bytes = 0

    def stats(self) -> dict:
        with self._lock:
            return {
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "entries": len(self._items),
                "current_bytes": self._current_bytes,
                "byte_budget": self._byte_budget,
            }


# ---------------------------------------------------------------------------
# the reader
# ---------------------------------------------------------------------------


def _mark_out_of_range(row: np.ndarray, in_range: np.ndarray) -> np.ndarray:
    """Mark pixels the request could not reach, respecting the row's dtype.

    A float row gets ``NaN``. An integer row gets **nothing**: it is a
    bitfield or an index, and ``row[~in_range] = np.nan`` raises
    `ValueError: cannot convert float NaN to integer` on it. Both regrid
    paths were float-only until a real ``surface_flag`` extra reached
    them — no fixture had one, because every fixture layer had been a
    measurement.

    Writing 0 would be worse than crashing. In a ``surface_flag``
    bitfield 0 reads as "no flag set", which is the one value a QA
    consumer cannot tell apart from a genuinely clean pixel, so it would
    convert a lookup error into plausible-looking clean data. Per
    ``_sanitize_extras``, a bit pattern is not missing data and the
    source value stands. Pixels a request could not reach belong in a
    mask — rev U #16 writes exactly that for the static form — not in a
    sentinel that lies.
    """
    row = np.asarray(row)
    if np.issubdtype(row.dtype, np.floating):
        row = row.astype(np.float64, copy=False)
        row[~in_range] = np.nan
    return row


class GeoRasterFileReader(BaseReader):
    """A single-file-per-timestep raster reader driven by ``reader_options``.

    See the module-level docstring for the supported layouts and the JSON
    schema. The reader:

    * caches the static :class:`GridInfo` so :meth:`grid` is constant-time;
    * keeps an in-process LRU cache of decoded files so back-to-back
      ``read()`` calls reuse already-loaded arrays;
    * decodes files concurrently using a :class:`ThreadPoolExecutor` so
      file I/O parallelism is independent from Dask's batch parallelism.

    The reader is *self-contained*: nothing except ``Dataset`` and the disk
    layout is required. Caches and the thread pool live in the worker's
    process and are not shared across Dask workers — that keeps the reader
    trivially picklable while still amortising disk I/O within a single
    worker's lifetime.
    """

    def __init__(self, dataset: Dataset) -> None:
        super().__init__(dataset)
        if not dataset.reader_options:
            raise ValueError(
                "geo_raster_file: dataset.reader_options is required; see "
                "next_qa4raster_convert.readers.geo_raster_file for the schema."
            )
        try:
            self._opts = _coerce_options(dataset.reader_options)
        except Exception as exc:
            raise ValueError(
                f"geo_raster_file: invalid reader_options for {dataset.short_name!r}: {exc}"
            ) from exc
        if self._opts.format not in ("envi_bsq", "geotiff_strip", "hdf5_smap"):
            raise ValueError(
                f"geo_raster_file: unknown format {self._opts.format!r}; "
                "expected 'envi_bsq' | 'geotiff_strip' | 'hdf5_smap'"
            )

        self._root = Path(dataset.storage_path) if dataset.storage_path else Path(".")
        if not self._root.exists():
            raise FileNotFoundError(f"geo_raster_file: storage_path not found: {self._root}")

        self._cache = _FileCache(self._opts.cache_bytes)

        # The primary variable is whatever the Dataset declared as its
        # variable.short_name. Additional variables (e.g. quality flags)
        # come from ``reader_options.extras`` and are stored under their
        # declared key in ``ReadResult.data`` so the filter pipeline can
        # target them directly.
        self._primary_name = dataset.variable.short_name or "value"
        self._extra_names: tuple[str, ...] = tuple(self._opts.extras.keys())

        # Thread pool (lazily created on first read so a no-I/O reader does
        # not have to spin up a worker pool).
        parallel = self._opts.parallel_io or {}
        self._parallel_enabled = bool(parallel.get("enabled", True))
        self._max_workers = int(parallel.get("max_workers", min(8, (os.cpu_count() or 1))))
        self._executor: ThreadPoolExecutor | None = None
        self._executor_lock = threading.Lock()

        # Pre-compute the static grid. When regridding to the SMAP grid is
        # armed, the *destination* grid is the shared land-pixel set — not
        # this dataset's native source grid — because `converter.select_gpis`
        # builds the read request from `reader.grid`, and the sparse output's
        # N axis must be identical across every dataset for `align`'s
        # grid-equality check to pass (SPEC-convert.md Resolved Decisions
        # #6/#7).
        if self._opts.regrid_target_grid == SMAP_GRID_NAME:
            from next_qa4raster_convert.grids.smap_grid import (
                land_pixel_ids as _land_ids,
            )
            from next_qa4raster_convert.grids.smap_grid import (
                land_pixel_lat_lon as _land_lat_lon,
            )

            dst_lat, dst_lon = _land_lat_lon()
            self._grid = GridInfo(
                gpis=_land_ids.tolist(),
                lons=dst_lon.tolist(),
                lats=dst_lat.tolist(),
            )
        else:
            lons, lats = self._opts.grid.lons_lats()
            gpis = [
                self._opts.grid.gpi(row, col)
                for row in range(self._opts.grid.n_rows)
                for col in range(self._opts.grid.n_cols)
            ]
            self._grid = GridInfo(gpis=gpis, lons=lons, lats=lats)

    # -- internal helpers --------------------------------------------------

    def _get_executor(self) -> ThreadPoolExecutor | None:
        if not self._parallel_enabled:
            return None
        if self._executor is not None:
            return self._executor
        with self._executor_lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, self._max_workers),
                    thread_name_prefix=f"geo-raster[{self.dataset.short_name}]",
                )
        return self._executor

    def _load_raster(self, path: Path, columns: Sequence[int] | None = None) -> np.ndarray | None:
        """Decode the primary 2-D raster from ``path`` (raster formats only).

        ``columns``: when supplied, only those pixel columns are loaded — the
        full 25 MB / 3600×1800 grid never lands in worker RAM. ``None``
        means "load everything" (kept for backwards-compatible call sites
        that still want a full raster for debugging).
        """
        cache_key = path if columns is None else (path, tuple(sorted(columns)))
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            if self._opts.format == "envi_bsq":
                if columns is None:
                    arr = _read_envi_bsq(path)
                else:
                    arr = _read_envi_bsq_columns(path, columns)
            elif self._opts.format == "geotiff_strip":
                if columns is None:
                    arr = _read_geotiff_strip(path)
                else:
                    arr = _read_geotiff_strip_columns(path, columns)
            else:
                return None  # hdf5_smap loads per-variable below
        except Exception as exc:
            _LOGGER.warning("geo_raster_file: failed to read %s: %s", path, exc)
            return None
        self._cache.put(cache_key, arr)
        return arr

    def _load_file(self, path: Path, columns: Sequence[int] | None = None) -> dict[str, np.ndarray]:
        """Decode one file into a dict of numpy arrays (one per variable).

        ``columns``: when supplied, only those pixel columns are loaded.
        The returned arrays are sliced to that column subset (in the order
        given). Extras share the same column subset.
        """
        out: dict[str, np.ndarray] = {}
        fmt = self._opts.format

        if fmt == "hdf5_smap":
            # HDF5: one read per variable path; nothing to share across vars.
            # h5py already exposes selective reading natively, so we keep
            # the existing full-grid path — SMAP tiles are ~4 MB so the
            # per-file cost is dwarfed by the ENVI/GeoTIFF case.
            for name in (self._primary_name, *self._extra_names):
                var_spec = (
                    self._opts.extras.get(name) if name in self._opts.extras else VarSpec(path=None)
                )
                if name == self._primary_name and name not in self._opts.extras:
                    # The unnamed primary is a measurement by definition:
                    # it is the variable the dataset exists to carry.
                    var_spec = VarSpec(path=None, kind="measurement")
                try:
                    arr = _read_hdf5_smap(path, var_spec)
                except Exception as exc:
                    _LOGGER.warning(
                        "geo_raster_file: variable %s read failed for %s: %s",
                        name,
                        path,
                        exc,
                    )
                    continue
                out[name] = self._sanitise_for_kind(arr, var_spec.kind)
            return out

        # Raster formats: read the raster once (with column subset if
        # supplied), then derive each variable from the same buffer.
        base = self._load_raster(path, columns=columns)
        if base is None:
            return out
        primary_spec = self._opts.extras.get(self._primary_name)
        primary = self._extract_band(base, 1 if primary_spec is None else primary_spec.band)
        primary_kind = "measurement" if primary_spec is None else primary_spec.kind
        out[self._primary_name] = self._sanitise_for_kind(primary, primary_kind)
        for name in self._extra_names:
            spec = self._opts.extras[name]
            arr = self._extract_band(base, spec.band)
            out[name] = self._sanitise_for_kind(arr, spec.kind)
        return out

    def _members_by_file(
        self, loaded: Sequence[tuple[datetime, Path, dict[str, np.ndarray]]]
    ) -> dict[str, list[str]] | None:
        """Map each opened file to the HDF5 members actually read from it.

        Returns ``None`` for any format whose structure the reader does
        not surface as members (ENVI, GeoTIFF). That is the honest
        answer: the whole file is then hashed, which is a stronger
        guarantee, and returning a partial member list instead would
        make the record claim to cover less than it is hashed over.

        Derived from the *successfully loaded* variables, not from the
        config, so a member whose read failed is not recorded as read.
        """
        if self._opts.format != "hdf5_smap":
            return None
        out: dict[str, list[str]] = {}
        for _date, path, arrs in loaded:
            members = [
                spec.path
                for name in arrs
                if (spec := self._opts.extras.get(name)) is not None and spec.path
            ]
            if members:
                out[path.resolve().as_posix()] = members
        return out or None

    def _extract_band(self, raster: np.ndarray, band: int) -> np.ndarray:
        if raster.ndim == 2:
            return raster
        idx = max(1, int(band)) - 1
        if idx >= raster.shape[0]:
            _LOGGER.warning(
                "geo_raster_file: band %s out of range (raster has %s bands)",
                band,
                raster.shape[0],
            )
            return raster[0]
        return raster[idx]

    def _sanitize(self, arr: np.ndarray, name: str) -> np.ndarray:
        """Apply ``fill_value`` + ``valid_range`` to a primary-style variable."""
        arr = np.asarray(arr, dtype=np.float32)
        if self._opts.fill_value is not None:
            arr = np.where(arr == self._opts.fill_value, np.nan, arr)
        if self._opts.valid_range is not None:
            lo, hi = self._opts.valid_range
            arr = np.where((arr >= lo) & (arr <= hi), arr, np.nan)
        return arr

    def _sanitise_for_kind(self, arr: np.ndarray, kind: str) -> np.ndarray:
        """Dispatch to the sanitiser a variable's ``kind`` calls for.

        One switch, used by both load branches, so the two cannot drift
        apart again. They did once, and the divergence was invisible:
        the HDF5 branch sent flags through `_sanitize` and NaNned every
        value above 1 (Task 133).
        """
        if kind == "measurement":
            return self._sanitize(arr, "")
        return self._sanitize_extras(arr)

    def _sanitize_extras(self, arr: np.ndarray) -> np.ndarray:
        """Map the configured ``fill_value``; never apply ``valid_range``.

        **``valid_range`` is a value filter and an extra is a bitfield.**
        A flag is not a measurement, so the moisture's physical range
        says nothing about it. Applying ``[0.0, 1.0]`` to a bitfield
        NaNs every value above 1 — which is every value that carries a
        bit. SMAP's ``surface_flag`` is 12-bit; ``retrieval_qual_flag``
        reaches 3.

        **An integer array is returned untouched.** A bit pattern is not
        missing data, and a sentinel has no meaning in one — the same
        rule `archive_reader._normalise` applies, and for the same
        reason. The cast to float is what would make this unavoidable:
        `np.where(x == fill, np.nan, x)` promotes an integer array to
        float, so mapping the fill on an integer is not possible without
        destroying the width. Returning it unchanged avoids the
        question and preserves the source width
        (`SPEC-convert.md` rev U #14).
        """
        arr = np.asarray(arr)
        if not np.issubdtype(arr.dtype, np.floating):
            return arr
        arr = arr.astype(np.float32, copy=False)
        if self._opts.fill_value is not None:
            arr = np.where(arr == self._opts.fill_value, np.nan, arr)
        return arr

    def _list_files_for_period(
        self, period: tuple[datetime, datetime]
    ) -> list[tuple[datetime, Path]]:
        """Return ``[(date, file_path), ...]`` that intersect ``period``.

        Discovery walks the calendar day-by-day and resolves the
        ``{date}`` (and friends) placeholders in ``path_template``. If the
        template does not reference a date placeholder, fall back to a
        single full-tree scan keyed off ``date_regex``.
        """
        start, end = sorted(period)
        ctx_base = dict(self._opts.template_vars)
        results: list[tuple[datetime, Path]] = []
        seen_paths: set[Path] = set()

        template = self._opts.path_template
        has_date_marker = ("{date}" in template) or ("{year}" in template)

        if has_date_marker:
            cursor = start
            one_day = timedelta(days=1)
            while cursor <= end:
                ctx = dict(ctx_base)
                ctx["date"] = cursor.strftime(self._opts.date_format)
                ctx["year"] = ctx.get("year", cursor.strftime("%Y"))
                ctx["month"] = ctx.get("month", cursor.strftime("%m"))
                ctx["day"] = ctx.get("day", cursor.strftime("%d"))
                try:
                    files = _find_files(
                        self._root,
                        ctx,
                        template,
                        self._opts.filename_glob,
                        target_date=cursor,
                        date_regex=self._opts.date_regex,
                        date_groups=self._opts.date_groups,
                    )
                except KeyError:
                    files = []
                for path in files:
                    if path in seen_paths:
                        continue
                    seen_paths.add(path)
                    parsed = _parse_date(path.name, self._opts.date_regex, self._opts.date_groups)
                    if parsed is None:
                        parsed = _parse_date(
                            path.parent.name,
                            self._opts.date_regex,
                            self._opts.date_groups,
                        )
                    if parsed is None:
                        parsed = cursor
                    if start <= parsed <= end:
                        results.append((parsed, path))
                cursor += one_day
        else:
            # No date placeholder — enumerate the whole tree once and pick
            # by filename/parent regex match.
            for path in self._root.rglob(self._opts.filename_glob):
                if not path.is_file() or path in seen_paths:
                    continue
                parsed = _parse_date(path.name, self._opts.date_regex, self._opts.date_groups)
                if parsed is None:
                    parsed = _parse_date(
                        path.parent.name,
                        self._opts.date_regex,
                        self._opts.date_groups,
                    )
                if parsed is None or not (start <= parsed <= end):
                    continue
                seen_paths.add(path)
                results.append((parsed, path))

        results.sort(key=lambda x: x[0])
        return results

    # -- public surface ----------------------------------------------------

    @property
    def grid(self) -> GridInfo:
        return self._grid

    def read(
        self,
        gpis,
        lons,
        lats,
        period,
    ) -> ReadResult:
        """Read data, optionally regridding to SMAP 9 km EASE-Grid 2.0.

        If ``reader_options.regrid_target_grid`` is
        ``"smap_9km_ease_grid_2"``, the data is loaded on the source
        grid and then regridded to SMAP land pixels using the
        appropriate transform (bilinear for NSMC, temporal composite
        for FY-3). The returned ReadResult has data on the SMAP
        land-pixel grid.

        Whether that regridding is possible is the caller's
        responsibility: ``_read_regrid`` falls back to a native read when
        the requested grid does not match the SMAP land-pixel grid.
        """
        # Dispatch to the regrid path if requested.
        if self._opts.regrid_target_grid == SMAP_GRID_NAME:
            return self._read_regrid(gpis, lons, lats, period)
        return self._read_native(gpis, lons, lats, period)

    def _read_native(
        self,
        gpis,
        lons,
        lats,
        period,
    ) -> ReadResult:
        """Read the requested pixels on the dataset's native grid.

        This is the no-regrid path. ``read`` reaches it directly when
        ``reader_options.regrid_target_grid`` is unset, and
        ``_read_regrid`` reaches it when the caller's grid does not match
        the SMAP land-pixel grid.

        It must never call ``read``: that would re-enter the regrid
        dispatch, which is still armed, and recurse until
        ``RecursionError``.
        """
        start, end = sorted(period)
        gpi_list = [int(g) for g in gpis]
        if not gpi_list:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        files = self._list_files_for_period((start, end))
        if not files:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        # Column subset for the column-slice reader path: each ENVI /
        # GeoTIFF row is laid out row-major with ``n_cols`` pixels, so a
        # gpi ``g`` maps to ``(row = g // n_cols, col = g % n_cols)``. The
        # column-slice decoder takes only the per-row column indices.
        n_cols = self._opts.grid.n_cols
        n_rows_total = self._opts.grid.n_rows
        n_pixels_total = n_rows_total * n_cols
        unique_cols = sorted({g % n_cols for g in gpi_list if 0 <= g < n_pixels_total})

        # Pre-fetch files in parallel — each worker only loads the
        # columns we asked for. The path rides along so provenance can
        # record which members each file actually yielded (rev Q): a
        # variable whose read failed was not read, and saying otherwise
        # would overstate what the digest covers.
        loaded: list[tuple[datetime, Path, dict[str, np.ndarray]]] = []
        executor = self._get_executor()
        if executor is not None and len(files) > 1:
            futures = {
                executor.submit(self._load_file, path, unique_cols): (date, path)
                for date, path in files
            }
            for fut in as_completed(futures):
                date, path = futures[fut]
                try:
                    arrs = fut.result()
                except Exception as exc:
                    _LOGGER.warning("geo_raster_file: %s load failed: %s", path, exc)
                    continue
                if arrs:
                    loaded.append((date, path, arrs))
        else:
            for date, path in files:
                arrs = self._load_file(path, unique_cols)
                if arrs:
                    loaded.append((date, path, arrs))

        loaded.sort(key=lambda x: x[0])
        times = pd.DatetimeIndex([d for d, _, _ in loaded])
        if times.size == 0:
            return ReadResult(times=times, data={}, files=[path for _, path in files])

        # Sub-sample if requested.
        if self._opts.subsample > 1:
            times = times[:: self._opts.subsample]
            loaded = loaded[:: self._opts.subsample]

        # Build (T, N) slices per variable. The per-file arrays are already
        # sliced down to ``unique_cols`` in the column dimension, so a
        # single ``reshape(-1)[col_indices]`` per time step replaces the
        # old Python double loop.
        col_to_unique_idx = {c: i for i, c in enumerate(unique_cols)}
        # For each requested gpi, figure out which (row, position) in the
        # sliced ``arr`` maps to it. ``-1`` means "out of range" → NaN.
        gpi_rows = np.asarray(
            [g // n_cols if 0 <= g < n_pixels_total else -1 for g in gpi_list],
            dtype=np.int64,
        )
        gpi_pos = np.asarray(
            [col_to_unique_idx.get(g % n_cols, -1) for g in gpi_list],
            dtype=np.int64,
        )
        n_gpis = len(gpi_list)
        var_arrays: dict[str, np.ndarray] = {}
        var_names = (self._primary_name, *self._extra_names)
        for var_name in var_names:
            # The matrix is allocated at the **variable's own** dtype,
            # not unconditionally float32. Allocating float widened a
            # `uint16` `surface_flag` to float before the writer could
            # preserve it, so a real QA store held its bitfields as
            # float32 — nothing lost numerically, but the store stopped
            # distinguishing a bitfield from a measurement, and #14's
            # source-width contract could not be honoured by a writer
            # that never saw an integer. No fixture caught it because
            # every fixture layer was a measurement.
            #
            # The dtype is therefore taken from the first file that
            # actually yielded this variable; a variable absent from
            # every file falls back to float32 and stays all-NaN.
            source_dtype = next(
                (arrs[var_name].dtype for _d, _p, arrs in loaded if arrs.get(var_name) is not None),
                None,
            )
            if source_dtype is not None and np.issubdtype(source_dtype, np.integer):
                # A bitfield or an index has no NaN, so the fill is the
                # source's own. Zero is a legitimate flag value, so it
                # cannot double as "absent" — consumers mask on the
                # product's documented fill instead (#14, #17).
                matrix = np.zeros((times.size, n_gpis), dtype=source_dtype)
            else:
                matrix = np.full((times.size, n_gpis), np.nan, dtype=np.float32)
            for t_idx, (_, _, arrs) in enumerate(loaded):
                arr = arrs.get(var_name)
                if arr is None:
                    continue
                if self._opts.format == "hdf5_smap":
                    # SMAP HDF5: ``arr`` is the full 2-D EASE grid
                    # (1624 x 3856) and ``gpi`` is the **row-major flat
                    # index into it** (``EASE_row_index * 3856 +
                    # EASE_column_index``).
                    #
                    # This branch must be selected by *format*, not by
                    # ``arr.ndim``: the SMAP array is 2-D too, so an
                    # ``ndim`` test sent it down the column-sliced path
                    # below and read ``arr[gpi // n_cols, gpi % n_cols]``
                    # with ``n_cols`` from the config's placeholder grid
                    # spec (1624). That misread every pixel and, because
                    # the placeholder's ``n_rows * n_cols`` is only
                    # 3 956 064, silently NaN'd every land pixel with a
                    # larger EASE index — 738 000 of the 849 000 valid
                    # pixels on the 2017-06-28 smoke day.
                    arr_flat = arr.reshape(-1)
                    gpi_arr_idx = np.asarray(gpi_list, dtype=np.int64)
                    in_range = (gpi_arr_idx >= 0) & (gpi_arr_idx < arr_flat.size)
                    safe = np.where(in_range, gpi_arr_idx, 0)
                    matrix[t_idx] = _mark_out_of_range(arr_flat[safe], in_range)
                else:
                    # ENVI / GeoTIFF column-sliced buffer: shape
                    # (lines, len(unique_cols)). Index by (row, position).
                    n_lines = arr.shape[0]
                    in_range = (gpi_rows >= 0) & (gpi_rows < n_lines) & (gpi_pos >= 0)
                    safe_rows = np.where(in_range, gpi_rows, 0)
                    safe_pos = np.where(in_range, gpi_pos, 0)
                    row = arr[safe_rows, safe_pos]
                    matrix[t_idx] = _mark_out_of_range(row, in_range)
            var_arrays[var_name] = matrix

        # Sibling used ``tensor_from(arr)`` (a torch wrapper); vendored
        # build returns plain ``np.ndarray`` per the local ``ReadResult``
        # contract. ``converter._to_numpy`` is a no-op on numpy values.
        #
        # NO dtype cast here (SPEC-convert.md rev U #13). A measurement's
        # matrix is built as float32 and casting it to float64 on the way
        # out was the widening this revision removed; a bitfield or index
        # layer keeps its source width instead (#14). Uniformity is
        # enforced in the writer for measurements, so that it happens
        # *after* every reader's own sentinel mapping has run.
        out_data: dict[str, np.ndarray] = dict(var_arrays)
        meta = {
            "gpi": np.asarray(gpi_list, dtype=np.int64),
            "lon": np.asarray([float(v) for v in lons], dtype=np.float64),
            "lat": np.asarray([float(v) for v in lats], dtype=np.float64),
        }
        return ReadResult(
            times=times,
            data=out_data,
            meta=meta,
            files=[path for _, path in files],
            members=self._members_by_file(loaded),
            unreadable=self._unreadable_by_file(files, loaded),
            # The config is authoritative about what is a measurement and
            # what is a bitfield; the converter should not have to infer
            # it from the output name.
            kinds={name: spec.kind for name, spec in self._opts.extras.items()} or None,
        )

    def _unreadable_by_file(
        self,
        files: Sequence[tuple[datetime, Path]],
        loaded: Sequence[tuple[datetime, Path, dict[str, np.ndarray]]],
    ) -> list[Path]:
        """Discovered files that yielded no usable data (rev R).

        A truncated HDF5 is the motivating case: the container opens,
        reports plausible metadata, and only fails when a member is
        actually decompressed. That is why this is derived from what
        ``loaded`` actually received rather than from a separate
        validation pass — the load is the test.
        """
        got = {path.resolve() for _, path, _ in loaded}
        return [path for _, path in files if path.resolve() not in got]

    # -- regrid read path --------------------------------------------------

    def _read_swath_var(
        self, path: Path, var_name: str
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Read one FY-3 swath file and return per-pixel ``(lat, lon, data)``.

        This is the ``reader_fn`` contract of
        :func:`next_qa4raster_convert.grids.regrid.temporal_composite`.
        It is a bound method rather than a closure over the caller's loop
        variable so that the variable name is captured explicitly by
        :func:`functools.partial` (B023).
        """
        arrs = self._load_file(path, None)
        arr = arrs.get(var_name)
        if arr is None:
            raise ReaderError(f"variable {var_name!r} missing in {path}")
        if arr.ndim == 3:
            arr = arr[0]  # first band
        # FY-3 grid is regular: construct per-pixel lat/lon from the
        # deterministic *source* grid definition. This must not read
        # ``self._grid``, which is the regrid *destination* grid when
        # ``regrid_target_grid`` is armed — reshaping those coordinates to
        # the swath shape is what made the composite silently skip every
        # file.
        src_h = self._opts.grid.n_rows
        src_w = self._opts.grid.n_cols
        if arr.shape != (src_h, src_w):
            raise ReaderError(
                f"swath {path} shape {arr.shape} != configured grid ({src_h}, {src_w})"
            )
        lat_axis = self._opts.grid.lat_origin - (np.arange(src_h) + 0.5) * self._opts.grid.dy
        lon_axis = self._opts.grid.lon_origin + (np.arange(src_w) + 0.5) * self._opts.grid.dx
        lat_2d = np.repeat(lat_axis.astype(np.float64)[:, None], src_w, axis=1)
        lon_2d = np.tile(lon_axis.astype(np.float64)[None, :], (src_h, 1))
        return lat_2d, lon_2d, arr

    def _read_regrid(
        self,
        gpis: list[int],
        lons: list[float],
        lats: list[float],
        period: tuple[datetime, datetime],
    ) -> ReadResult:
        """Read and regrid to SMAP 9 km EASE-Grid 2.0 land pixels.

        This path is used when ``reader_options.regrid_target_grid`` is
        ``"smap_9km_ease_grid_2"``. It loads the full source grid for each
        timestep and applies the appropriate regrid transform:

        * NSMC (envi_bsq, 0.25° grid) → bilinear interpolation
        * FY-3 (geotiff_strip, daily swath strips) → temporal compositing
        * SMAP (hdf5_smap) → identity (no regrid needed; handled by
          sparse writer filtering to land pixels)

        The returned ReadResult has data on the SMAP land-pixel grid
        (N = len(land_pixel_ids)), with gpi/lon/lat/meta matching
        the SMAP land pixels.
        """
        start, end = sorted(period)
        files = self._list_files_for_period((start, end))
        if not files:
            return ReadResult(times=pd.DatetimeIndex([]), data={}, meta={})

        # Destination grid: SMAP land pixels
        from next_qa4raster_convert.grids.smap_grid import land_pixel_ids as smap_land_ids

        dst_gpi = np.asarray(gpis, dtype=np.int64)

        # For regrid, the caller should pass the SMAP land pixel gpis/lons/lats.
        # We validate that the requested grid matches the SMAP land grid.
        if len(dst_gpi) != len(smap_land_ids):
            # Caller passed the wrong grid: degrade to a native read.
            # `_read_native`, not `read` — the regrid dispatch is still
            # armed, so going through `read` would recurse forever.
            _LOGGER.warning(
                "geo_raster_file: regrid requested but gpis (%d) != SMAP land pixels (%d); "
                "falling back to native read",
                len(dst_gpi),
                len(smap_land_ids),
            )
            return self._read_native(gpis, lons, lats, period)

        # Load full source grids for all timesteps. Each entry carries the
        # source **path** as well as the decoded arrays: the FY-3 branch
        # below has to hand ``temporal_composite`` a ``(time_ns, path)``
        # pair, and that path is not recoverable from the decoded dicts.
        loaded: list[tuple[datetime, Path, dict[str, np.ndarray]]] = []
        executor = self._get_executor()
        if executor is not None and len(files) > 1:
            futures = {
                executor.submit(self._load_file, path, None): (date, path) for date, path in files
            }
            for fut in as_completed(futures):
                date, path = futures[fut]
                try:
                    arrs = fut.result()
                except Exception as exc:
                    _LOGGER.warning("geo_raster_file: %s load failed: %s", path, exc)
                    continue
                if arrs:
                    loaded.append((date, path, arrs))
        else:
            for date, path in files:
                arrs = self._load_file(path, None)
                if arrs:
                    loaded.append((date, path, arrs))

        loaded.sort(key=lambda x: x[0])
        times = pd.DatetimeIndex([d for d, _, _ in loaded])
        if times.size == 0:
            return ReadResult(times=times, data={}, meta={})

        if self._opts.subsample > 1:
            times = times[:: self._opts.subsample]
            loaded = loaded[:: self._opts.subsample]

        # Get source grid dimensions
        src_h = self._opts.grid.n_rows
        src_w = self._opts.grid.n_cols
        # Source grid axes (regular): one lat per row, one lon per col.
        # Built directly from the grid spec — ``lat_origin - (rows+0.5)*dy``
        # gives descending lat (north→south) and ``lon_origin +
        # (cols+0.5)*dx`` gives ascending lon (west→east), exactly the
        # convention ``bilinear_regrid`` requires.
        src_lat_axis = (
            self._opts.grid.lat_origin - (np.arange(src_h) + 0.5) * self._opts.grid.dy
        ).astype(np.float64)  # (src_h,) descending
        src_lon_axis = (
            self._opts.grid.lon_origin + (np.arange(src_w) + 0.5) * self._opts.grid.dx
        ).astype(np.float64)  # (src_w,) ascending

        # Destination SMAP land pixel lat/lon (already passed in lats/lons)
        # lats/lons from caller should be SMAP land pixel centres
        dst_lat_arr = np.asarray(lats, dtype=np.float64)  # (n_land_pixels,)
        dst_lon_arr = np.asarray(lons, dtype=np.float64)  # (n_land_pixels,)

        n_target = len(times)
        var_names = (self._primary_name, *self._extra_names)
        var_arrays: dict[str, np.ndarray] = {}

        if self._opts.format == "envi_bsq":
            # NSMC: bilinear interpolation from 0.25° grid to SMAP land pixels
            for var_name in var_names:
                src_cube = np.empty((n_target, src_h, src_w), dtype=np.float32)
                for t_idx, (_, _, arrs) in enumerate(loaded):
                    arr = arrs.get(var_name)
                    if arr is None:
                        src_cube[t_idx] = np.nan
                        continue
                    if arr.ndim == 2 and arr.shape == (src_h, src_w):
                        src_cube[t_idx] = arr
                    else:
                        # Reshape if needed
                        src_cube[t_idx] = (
                            arr.reshape(src_h, src_w) if arr.size == src_h * src_w else np.nan
                        )

                # Apply bilinear regrid
                regridded = bilinear_regrid(
                    src_cube,
                    src_lat_axis,
                    src_lon_axis,
                    dst_lat_arr,
                    dst_lon_arr,
                )
                # No dtype cast (SPEC-convert.md rev U #13): the regrid
                # runs on a float32 source cube, so widening its output
                # here would reintroduce float64 data arrays. The
                # writer is the single normalisation point.
                var_arrays[var_name] = regridded

        elif self._opts.format == "geotiff_strip":
            # FY-3: temporal compositing from daily swath strips.
            # Per the regrid.py contract, ``temporal_composite`` takes
            # ``(obs_time_ns, path)`` tuples and a ``reader_fn`` that
            # reads a swath file and returns per-pixel ``(lat_2d,
            # lon_2d, data_2d)``. The FY-3 grid is a regular WGS-84
            # grid, so lat/lon are constructed from the grid spec.
            window_ns = int(self._opts.composite_window_hours * 3_600_000_000_000)
            # Both sides of the window comparison must be epoch
            # nanoseconds with naive timestamps read as UTC, which is
            # convert's time-axis contract (SPEC-convert.md § Resolved
            # Decisions OQ1 = A and rev E #6). They go through the shared
            # helper rather than `.asi8`, which reports in the index's own
            # resolution — `datetime64[us]` under pandas 3 — and made the
            # two sides a factor of 1000 apart.
            target_times_ns = to_time_ns(times)
            # ``loaded`` entries are ``(date, path, {var: array})``. The
            # swath-files contract wants ``(obs_time_ns, path)`` and
            # ``_read_swath_var`` decodes the path itself (an in-process
            # cache hit makes that cheap). Passing the *decoded dict* as
            # the "path" instead — which an earlier revision did — made
            # ``_read_swath_var`` raise on a mapping, `temporal_composite`
            # swallow the exception, and every FY-3 composite come back
            # entirely NaN.
            swath_entries = [
                (int(obs_ns), path)
                for obs_ns, (_date, path, _arrs) in zip(target_times_ns, loaded, strict=True)
            ]

            for var_name in var_names:
                regridded = temporal_composite(
                    swath_files=swath_entries,
                    dst_lat=dst_lat_arr,
                    dst_lon=dst_lon_arr,
                    window_ns=window_ns,
                    target_times_ns=target_times_ns,
                    reader_fn=partial(self._read_swath_var, var_name=var_name),
                )
                # No dtype cast (SPEC-convert.md rev U #13): the regrid
                # runs on a float32 source cube, so widening its output
                # here would reintroduce float64 data arrays. The
                # writer is the single normalisation point.
                var_arrays[var_name] = regridded

        else:
            # hdf5_smap or unknown: fall back to native read (identity).
            # `_read_native`, not `read` — see the grid-mismatch branch.
            _LOGGER.info(
                "geo_raster_file: format %s does not have a regrid path; using native read",
                self._opts.format,
            )
            return self._read_native(gpis, lons, lats, period)

        # Build meta for SMAP land pixels
        meta = {
            "gpi": dst_gpi,
            "lon": dst_lon_arr,
            "lat": dst_lat_arr,
        }
        return ReadResult(
            times=times,
            data=var_arrays,
            meta=meta,
            files=[path for _, path in files],
        )

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        """Release the thread pool and clear the in-memory cache."""
        with self._executor_lock:
            if self._executor is not None:
                self._executor.shutdown(wait=False, cancel_futures=True)
                self._executor = None
        self._cache.clear()

    def __del__(self) -> None:  # pragma: no cover - best-effort cleanup
        with contextlib.suppress(Exception):
            self.close()


__all__ = [
    "GeoRasterFileReader",
    "GridSpec",
    "ReaderOptions",
    "VarSpec",
]
