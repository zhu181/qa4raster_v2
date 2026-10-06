"""The ``archive`` reader — a QA store built from an archive slice.

Reads a slice published by [`SPEC-archive.md`](../../../specs/SPEC-archive.md)
instead of raw ENVI / GeoTIFF files, so the pipeline can run from the
archive after the raw data is gone.

**This module does not import `next_qa4raster_archive`, and must never
come to.** The dependency is by *format*, one-way, with no code shared
— the `specs/SPEC.md` v4 arrow, governed by
[`ADR-0045`](../../../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md).
If the archiver's internals changed, slices already on disk would have
to be regenerated for the pipeline to keep working; that is the failure
mode the whole split exists to prevent. What is shared is the
**published schema** — a version number, a set of root attributes, and
three named arrays — and nothing else. `test_archive_reader.py` pins
the no-import rule, so the arrow cannot be quietly inverted.

**The reader makes no decisions.** It hands the archive's arrays and the
archive's declared ``fill_value`` to the same normalization the raw
readers use. The sentinel→NaN mapping, the regrid, and the FY-3
compositing all remain in `convert`, where they are recorded in the
config and reproducible. If this reader skipped them, the archive would
quietly become the decision-maker — precisely the property the archive
design exists to avoid.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import zarr

from next_qa4raster_convert.readers.base import BaseReader, ReaderError, ReadResult
from next_qa4raster_convert.readers.models import Dataset, GridInfo

#: Archive format versions this reader understands. An archive stamped
#: with anything else is refused rather than read on a best-effort
#: basis: a layout this code has never seen could silently produce
#: plausible values from the wrong array.
SUPPORTED_ARCHIVE_FORMAT_VERSIONS: frozenset[int] = frozenset({1})

#: Root attribute names, from SPEC-archive.md § On-disk layout.
_ATTR_VERSION = "archive_format_version"
_ATTR_GRID = "grid"
_ATTR_PRODUCT = "product"
_ATTR_YEAR = "year"
_ATTR_PASS = "pass"
_ATTR_SOURCE_PATH = "source_path"

#: The arrays every slice is required to carry.
TIME_ARRAY = "time"
OBS_ARRAY = "obs"
SIDECAR_DIR = ".q4r"
MANIFEST_NAME = "manifest.json"

#: The only regrid target this reader knows how to serve, matching
#: `geo_raster_file`. Spelled as a constant here so the two readers cannot
#: drift apart on a string literal.
SMAP_GRID_NAME = "smap_9km_ease_grid_2"

#: Grid kinds this reader can interpret. Anything else is a geometry
#: it does not understand, and guessing one would put the wrong pixels
#: at the wrong coordinates.
_SUPPORTED_GRID_KINDS = frozenset({"regular_latlon"})


@dataclass(frozen=True)
class _ArchiveGrid:
    nlat: int
    nlon: int
    lat0: float
    lon0: float
    dlat: float
    dlon: float
    crs: str

    @property
    def size(self) -> int:
        return self.nlat * self.nlon


def _optional_float(value: Any) -> float | None:
    """``None`` for absent *or null* — the two mean the same here.

    `geo_raster_file` distinguishes "key not present" (fall back to a
    default) from "key present and null" (no fill at all). For the archive
    there is no default worth inheriting, so both are no-op, and a preset
    that spells out `fill_value: null` gets what it asked for.
    """
    if value is None:
        return None
    return float(value)


def _optional_range(value: Any) -> tuple[float, float] | None:
    if not value or len(value) != 2:
        return None
    lo, hi = float(value[0]), float(value[1])
    return (lo, hi) if lo <= hi else (hi, lo)


def _regrid_target(value: Any) -> str | None:
    if value is None:
        return None
    name = str(value)
    if name != SMAP_GRID_NAME:
        # Silently ignoring an unknown target would produce a store on the
        # wrong grid that still looks like a successful convert.
        raise ReaderError(
            "archive reader: unsupported regrid_target_grid",
            detail=f"requested={name!r}; supported={SMAP_GRID_NAME!r}",
        )
    return name


def _index_range(lo: float, hi: float, origin: float, step: float, size: int) -> list[int]:
    """Indices ``i`` in ``[0, size)`` with ``lo <= origin + (i + 0.5)*step <= hi``.

    Works for either sign of ``step``: the two indices are solved and then
    ordered, rather than assuming the axis runs upward. An axis with a
    negative step is not hypothetical -- the archive's latitude axis is
    ``lat0 = 90``, ``dlat = -0.1`` -- and a ``min``/``max`` implementation
    over the endpoints inverts on it, yielding an empty selection that is
    indistinguishable from a genuinely empty bbox.

    The ``- 0.5`` is the pixel-centre offset :meth:`coordinates` applies:
    ``origin`` is the grid's edge, not the first centre. Without it every
    selected index is half a cell out, which is invisible in the returned
    indices and surfaces only as a wrong regrid.

    Bounds are inclusive at both ends, matching the filter this replaces.
    """
    if step == 0 or size <= 0:
        return []
    lo_i, hi_i = sorted(((lo - origin) / step - 0.5, (hi - origin) / step - 0.5))
    start = max(0, int(np.ceil(lo_i - 1e-9)))
    stop = min(size - 1, int(np.floor(hi_i + 1e-9)))
    return list(range(start, stop + 1))


def _fail(message: str, detail: str = "") -> ReaderError:
    """Build a `ReaderError` with the context folded into the message.

    `ReaderError` is a plain `RuntimeError` shared with the other
    vendored readers, and widening its signature would change a public
    surface for every existing caller. The context is worth having —
    an archive error that does not say *which slice* is nearly useless
    in a campaign touching dozens of them — so it goes in the message.
    """
    return ReaderError(f"{message} [{detail}]" if detail else message)


class ArchiveReader(BaseReader):
    """Read a published archive slice as if it were a raster dataset.

    Configured through ``Dataset.reader_options``:

    ``archive_path`` (required)
        Path to the slice directory. There is deliberately no search
        path and no auto-discovery: an archive is addressed explicitly,
        because guessing which slice is authoritative is how the wrong
        data gets validated.
    """

    def __init__(self, dataset: Dataset) -> None:
        super().__init__(dataset)
        options = dataset.reader_options or {}
        raw_path = options.get("archive_path")
        if not raw_path:
            raise ReaderError(
                "archive reader: reader_options.archive_path is required; it must "
                "point at a slice directory, e.g. F:/DATA/archive/nsmc/nsmc_2017.zarr"
            )
        self.archive_path = Path(str(raw_path))
        if not self.archive_path.is_dir():
            raise _fail(
                "archive reader: archive_path is not a directory",
                f"path={self.archive_path}",
            )

        self._group = self._open()
        self._grid = self._parse_grid(self._group.attrs.get(_ATTR_GRID))
        self._grid_info: GridInfo | None = None
        self._product = str(self._group.attrs.get(_ATTR_PRODUCT, ""))
        self._year = self._group.attrs.get(_ATTR_YEAR)
        self._pass = self._group.attrs.get(_ATTR_PASS)
        self._time_ns = self._read_time_axis()
        self._variables = self._discover_variables()

        # Parity options, mirroring `geo_raster_file`. Neither has a
        # default: the archive never makes a decision, so a preset that
        # does not ask for normalisation gets the slice's values untouched.
        self._fill_value = _optional_float(options.get("fill_value"))
        self._valid_range = _optional_range(options.get("valid_range"))
        self._regrid_target = _regrid_target(options.get("regrid_target_grid"))

    # -- opening -------------------------------------------------------------

    def _open(self) -> zarr.Group:
        try:
            group = zarr.open_group(self.archive_path, mode="r")
        except Exception as exc:  # noqa: BLE001 - surfaced as our own error type
            raise _fail(
                "archive reader: could not open the slice as a zarr group",
                f"path={self.archive_path}; {exc}",
            ) from exc

        version = group.attrs.get(_ATTR_VERSION)
        if version is None:
            raise _fail(
                "archive reader: the store carries no archive_format_version, so it "
                "is not an archive slice",
                f"path={self.archive_path}",
            )
        try:
            as_int = int(version)
        except (TypeError, ValueError) as exc:
            raise _fail(
                "archive reader: archive_format_version is not an integer",
                f"path={self.archive_path}; found={version!r}",
            ) from exc
        if as_int not in SUPPORTED_ARCHIVE_FORMAT_VERSIONS:
            raise _fail(
                "archive reader: unsupported archive format version",
                f"path={self.archive_path}; found={as_int}; "
                f"supported={sorted(SUPPORTED_ARCHIVE_FORMAT_VERSIONS)}",
            )
        return group

    def _parse_grid(self, raw: Any) -> _ArchiveGrid:
        if not isinstance(raw, dict):
            raise _fail(
                "archive reader: the slice declares no usable grid",
                f"path={self.archive_path}",
            )
        kind = raw.get("kind")
        if kind not in _SUPPORTED_GRID_KINDS:
            raise ReaderError(
                "archive reader: unsupported grid kind",
                detail=f"path={self.archive_path}; kind={kind!r}; "
                f"supported={sorted(_SUPPORTED_GRID_KINDS)}",
            )
        try:
            return _ArchiveGrid(
                nlat=int(raw["nlat"]),
                nlon=int(raw["nlon"]),
                lat0=float(raw["lat0"]),
                lon0=float(raw["lon0"]),
                dlat=float(raw["dlat"]),
                dlon=float(raw["dlon"]),
                crs=str(raw.get("crs", "")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise _fail(
                "archive reader: the slice's grid is incomplete",
                f"path={self.archive_path}; {exc}",
            ) from exc

    def _read_time_axis(self) -> np.ndarray:
        if TIME_ARRAY not in self._group:
            raise _fail(
                "archive reader: the slice has no time array",
                f"path={self.archive_path}",
            )
        times = np.asarray(self._group[TIME_ARRAY][...], dtype="int64")
        if times.size == 0:
            raise _fail(
                "archive reader: the slice has an empty time axis",
                f"path={self.archive_path}",
            )
        return times

    def _discover_variables(self) -> dict[str, str]:
        """Map ``dataset.variable.short_name`` to the slice's array name.

        The requested variable must exist in the slice. A typo must be a
        clear error, not an empty column of NaN that survives into the
        QA store and is discovered months later.
        """
        arrays = {name for name in self._group.array_keys() if name not in (TIME_ARRAY, OBS_ARRAY)}
        if not arrays:
            raise _fail(
                "archive reader: the slice carries no data arrays",
                f"path={self.archive_path}",
            )
        wanted = self.dataset.variable.short_name
        if wanted in arrays:
            return {wanted: wanted}
        if len(arrays) == 1 and not wanted:
            only = next(iter(arrays))
            return {only: only}
        raise _fail(
            "archive reader: the requested variable is not in the slice",
            f"path={self.archive_path}; wanted={wanted!r}; available={sorted(arrays)}",
        )

    # -- public surface ------------------------------------------------------

    @property
    def grid(self) -> GridInfo:
        """The slice's own grid, on the same row-major gpi convention the
        raw readers use: ``gpi = row * nlon + col``.

        Sharing that convention is what makes the archive and raw paths
        comparable at all — the parity test (Task 116) reads the same
        ``gpis`` from both and requires identical values back.

        **Built once and cached.** The full grid is 6 480 000 gpis for a
        real NSMC/FY-3 slice and takes about a fifth of a second to
        materialise. That is cheap once and ruinous per-gpi, and the
        natural way to write ``[reader.grid.lons[g] for g in gpis]``
        evaluates the property once per gpi — measured at 14 425 x 0.2 s,
        which is most of an hour. Prefer :meth:`coordinates` for a
        subset; this property is for callers that need every gpi.
        """
        if self._grid_info is None:
            self._grid_info = self._build_grid_info()
        return self._grid_info

    def select(self, bbox: list[float]) -> tuple[list[int], list[float], list[float]]:
        """``(gpis, lons, lats)`` for the grid points inside ``bbox``.

        **This is the method conversion uses.** :attr:`grid` answers "every
        grid point on the globe", which for a real NSMC/FY-3 slice is
        6 480 000 of them; `convert` wants the ~1.6 M inside a bbox, and
        for every shipped preset that bbox is the land mask. Deriving the
        index ranges arithmetically makes the cost proportional to what is
        selected rather than to the whole grid.

        Implemented in terms of :meth:`coordinates`, so the numbers come
        from the same place a subset read would get them.

        The sign of ``dlat`` is handled by solving the index range rather
        than assuming north-up: a grid built as ``min``/``max`` of the two
        endpoints would invert on ``dlat = -0.1`` -- which is what the
        archive uses -- and return nothing, presenting as an empty region
        rather than as a bug.

        **Only for the slice's own grid.** With a regrid armed, the
        reported grid is the 1 608 531 M09 land pixels, which is not a
        regular lat/lon lattice this arithmetic could index into -- and the
        cost is already proportional to the answer, so enumeration is both
        correct and cheap. The default in `BaseReader` does exactly that.
        """
        if self._regrid_target is not None:
            return super().select(bbox)

        south, west, north, east = (float(v) for v in bbox)
        g = self._grid

        rows = _index_range(south, north, g.lat0, g.dlat, g.nlat)
        cols = _index_range(west, east, g.lon0, g.dlon, g.nlon)
        if not rows or not cols:
            return [], [], []

        # Row-major, `gpi = row * nlon + col`, ascending -- the same order
        # `coordinates` and `read` expect.
        gpis = [r * g.nlon + c for r in rows for c in cols]
        lons, lats = self.coordinates(gpis)
        return gpis, lons, lats

    def coordinates(self, gpis: list[int]) -> tuple[list[float], list[float]]:
        """``(lons, lats)`` for ``gpis`` alone, without building the grid.

        The subset form of :attr:`grid`, and the single coordinate path:
        :meth:`select` is implemented on top of it, so a caller trading
        speed for a subset and a caller selecting a bbox cannot disagree.

        **Pixel centres, not edges.** The slice's ``lat0``/``lon0`` are
        the grid's outer bounds, so row ``i``'s centre is
        ``lat0 + (i + 0.5) * dlat``. ``geo_raster_file`` builds its source
        axis the same way (``lat_origin - (rows + 0.5) * dy``), and the two
        paths must agree to the cell or the archive regrid samples the
        wrong data and rev V's bit-identity promise is unreachable.

        The geometric check: 1800 rows at 0.1 deg spans 180 deg, so centres
        run 89.95 down to -89.95. Reading ``lat0`` as the first *centre*
        instead gives 90.0 down to -89.9 -- the north pole in, the south
        pole out, which no global grid can do.
        """
        g = self._grid
        return (
            [g.lon0 + ((int(i) % g.nlon) + 0.5) * g.dlon for i in gpis],
            [g.lat0 + ((int(i) // g.nlon) + 0.5) * g.dlat for i in gpis],
        )

    def _build_grid_info(self) -> GridInfo:
        """The grid this reader *reports*, which depends on the regrid.

        Unarmed, it is every point of the slice's own 0.1 deg grid, on the
        shared ``gpi = row * nlon + col`` order. The three sequences are
        index-aligned and equal-length, because `GridInfo` requires it and
        `select_gpis` zips them with ``strict=True``. They were not:
        ``gpis`` covered the full cross product while ``lons``/``lats`` were
        built over one axis each, which raised ``ValueError: zip() argument
        3 is shorter than arguments 1-2`` on every real slice (Task 137).

        Correcting it makes this expensive -- three lists of 6 480 000
        entries for a real slice -- which is exactly why conversion calls
        :meth:`select` instead. This property stays the honest answer to
        "every grid point" and is documented as the expensive path.

        **Armed, it is the destination instead**: the 1 608 531 M09 land
        pixels. That is not a convenience, it is what the converter's
        contract requires. ``converter.select_gpis`` asks the reader which
        points to convert, so a reader that regridded but still reported its
        source grid would hand back 6 480 000 source coordinates, the
        sparse store's N axis would be wrong, and `align`'s grid-equality
        check would fail against every other dataset. This mirrors
        `geo_raster_file` exactly.
        """
        if self._regrid_target == SMAP_GRID_NAME:
            from ..grids.smap_grid import land_pixel_ids, land_pixel_lat_lon

            dst_lat, dst_lon = land_pixel_lat_lon()
            return GridInfo(
                gpis=land_pixel_ids.tolist(),
                lons=dst_lon.tolist(),
                lats=dst_lat.tolist(),
            )

        grid = self._grid
        lats_axis = grid.lat0 + (np.arange(grid.nlat, dtype=np.float64) + 0.5) * grid.dlat
        lons_axis = grid.lon0 + (np.arange(grid.nlon, dtype=np.float64) + 0.5) * grid.dlon
        # Row-major: row 0's whole axis of lons, then row 1's, and so on.
        lons = np.tile(lons_axis, grid.nlat).tolist()
        lats = np.repeat(lats_axis, grid.nlon).tolist()
        rows = np.arange(grid.nlat, dtype=np.int64)
        cols = np.arange(grid.nlon, dtype=np.int64)
        gpis = (rows[:, None] * grid.nlon + cols[None, :]).reshape(-1).tolist()
        return GridInfo(gpis=gpis, lons=lons, lats=lats)

    def _source_axes(self) -> tuple[np.ndarray, np.ndarray]:
        """``(src_lat, src_lon)`` for :func:`bilinear_regrid`, as centres.

        ``bilinear_regrid`` derives its pixel spacing from
        ``src_lat[0] - src_lat[1]`` and needs north-to-south lat, which is
        what ``dlat = -0.1`` gives. The ``+ 0.5`` is the same pixel-centre
        convention :meth:`coordinates` uses (defect 3): these must be
        centres or the regrid samples half a cell off, which shows up only
        as a small systematic bias rather than as a failure.
        """
        g = self._grid
        lat = g.lat0 + (np.arange(g.nlat, dtype=np.float64) + 0.5) * g.dlat
        lon = g.lon0 + (np.arange(g.nlon, dtype=np.float64) + 0.5) * g.dlon
        return lat, lon

    def read(
        self,
        gpis: list[int],
        lons: list[float],
        lats: list[float],
        period: tuple[datetime, datetime],
    ) -> ReadResult:
        """Read the requested pixels over ``period``, on the slice's grid.

        The returned ``data`` is ``(T, N)`` in the archive's own dtype
        and values, with the archive's declared ``fill_value`` mapped to
        ``NaN`` exactly as ``geo_raster_file`` does for a raw source.
        That mapping is the one decision this reader *does* apply, and
        it is the same one: the archive never reinterprets a sentinel,
        so its job survives the move here.
        """
        if self._regrid_target is not None:
            return self._read_regrid(gpis, lons, lats, period)

        gpi_list = [int(g) for g in gpis]
        if not gpi_list:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        start, end = sorted(period)
        rows_index = self._select_rows(start, end)
        if rows_index.size == 0:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        rows, cols = self._split_gpis(gpi_list)
        self._lons = [float(v) for v in lons]
        self._lats = [float(v) for v in lats]
        result: dict[str, np.ndarray] = {}
        for short_name, array_name in self._variables.items():
            matrix = self._read_matrix(array_name, rows_index, rows, cols)
            result[short_name] = self._normalise(array_name, matrix)

        times = pd.DatetimeIndex(np.asarray(self._time_ns[rows_index], dtype="datetime64[ns]"))
        return ReadResult(
            times=times,
            data=result,
            meta=self._meta(gpi_list),
            files=[self.archive_path],
            members={self.archive_path.as_posix(): sorted(self._variables.values())},
        )

    # -- internals -----------------------------------------------------------

    def _read_regrid(
        self,
        gpis: list[int],
        lons: list[float],
        lats: list[float],
        period: tuple[datetime, datetime],
    ) -> ReadResult:
        """Regrid the slice's 0.1 deg cube onto the requested destinations.

        The same interpolation `geo_raster_file` uses, on the same axes,
        over the same float32 source cube -- `bilinear_regrid` is shared
        rather than reimplemented, because a second copy is a second set of
        numbers to keep in step, and parity is the whole point.

        The ``lons``/``lats`` handed in are the *destination* coordinates:
        the M09 land pixels that :meth:`grid` reported, not points of the
        slice. That is the contract `converter.select_gpis` works to, and
        it is why the source ``gpis`` are not used here.

        Normalisation runs per source day, before the cube is assembled, so
        a sentinel can never be interpolated into a neighbouring cell and
        come out looking like data. Doing it after would dilute one bad
        pixel across four good ones.
        """
        from ..grids.regrid import bilinear_regrid

        start, end = sorted(period)
        rows_index = self._select_rows(start, end)
        if rows_index.size == 0 or not lons:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        g = self._grid
        src_lat, src_lon = self._source_axes()
        dst_lat = np.asarray(lats, dtype=np.float64)
        dst_lon = np.asarray(lons, dtype=np.float64)

        result: dict[str, np.ndarray] = {}
        for short_name, array_name in self._variables.items():
            arr = self._group[array_name]
            source = arr.dtype
            cube = np.empty((rows_index.size, g.nlat, g.nlon), dtype=source)
            for t_idx, row in enumerate(rows_index):
                cube[t_idx] = self._normalise(array_name, np.asarray(arr[row, :, :]))
            regridded = bilinear_regrid(
                np.asarray(cube, dtype=np.float32),
                src_lat,
                src_lon,
                dst_lat,
                dst_lon,
            )
            # No dtype cast (rev U #13): the regrid runs on a float32 source
            # cube, so widening its output here would reintroduce float64
            # data arrays. The writer is the single normalisation point.
            result[short_name] = regridded

        self._lons = [float(v) for v in lons]
        self._lats = [float(v) for v in lats]
        times = pd.DatetimeIndex(np.asarray(self._time_ns[rows_index], dtype="datetime64[ns]"))
        return ReadResult(
            times=times,
            data=result,
            meta=self._meta([int(gp) for gp in gpis]),
            files=[self.archive_path],
            members={self.archive_path.as_posix(): sorted(self._variables.values())},
        )

    def _select_rows(self, start: datetime, end: datetime) -> np.ndarray:
        """Indices of the time-axis entries inside ``[start, end]``.

        The archive's time axis is already sorted and already has gaps
        preserved as gaps. Nothing is interpolated, filled, or
        re-derived: an absent day stays absent, which is the property
        that makes an archive faithful rather than convenient.
        """
        start_ns = int(np.datetime64(pd.Timestamp(start).tz_localize(None), "ns").astype("int64"))
        end_ns = int(np.datetime64(pd.Timestamp(end).tz_localize(None), "ns").astype("int64"))
        return np.nonzero((self._time_ns >= start_ns) & (self._time_ns <= end_ns))[0]

    def _split_gpis(self, gpi_list: list[int]) -> tuple[np.ndarray, np.ndarray]:
        grid = self._grid
        rows = np.asarray(gpi_list, dtype=np.int64) // grid.nlon
        cols = np.asarray(gpi_list, dtype=np.int64) % grid.nlon
        if rows.size and (rows.min() < 0 or rows.max() >= grid.nlat):
            raise _fail(
                "archive reader: a requested gpi is outside the slice's grid",
                f"path={self.archive_path}; grid={grid.nlat}x{grid.nlon}",
            )
        return rows, cols

    def _read_matrix(
        self,
        array_name: str,
        rows_index: np.ndarray,
        rows: np.ndarray,
        cols: np.ndarray,
    ) -> np.ndarray:
        """Pull ``(T, N)`` for the selected time entries and pixels.

        Cost note, stated rather than hidden: the archive's chunk shape
        is ``(1, nlat, nlon)``, so selecting a handful of columns still
        decompresses a whole day's raster. That is the deliberate
        trade for compressing each observation independently, which is
        what lets a reader touch one day without inflating the rest.
        """
        array = self._group[array_name]
        expected = (self._grid.nlat, self._grid.nlon)
        if tuple(array.shape[1:]) != expected:
            raise _fail(
                "archive reader: the slice's array does not match its declared grid",
                f"path={self.archive_path}; array={array_name}; "
                f"shape={tuple(array.shape)}; grid={expected}",
            )
        block = array[rows_index, :, :]
        return np.asarray(block[:, rows, cols])

    def _normalise(self, array_name: str, matrix: np.ndarray) -> np.ndarray:
        """Map the archive's declared ``fill_value`` to NaN, then apply the
        preset's ``fill_value`` and ``valid_range``.

        Two independent things, in this order, and the order matters: a
        sentinel that happens to fall *inside* the valid range would
        otherwise survive the range filter and land in the store as data.

        The first is the slice's own declared sentinel. It is read from
        **this** array, not from whichever variable happened to be first: a
        slice with a float variable and a uint16 flag array has two
        different declared sentinels, and using one for both would corrupt
        whichever did not match.

        The second is what makes this reader comparable to `geo_raster_file`,
        which applies `fill_value` **and** `valid_range` to a measurement
        (`_apply_fill`). Without it the two paths cannot produce the same
        store: on `nsmc_2018.zarr`, 1 486 of 6 333 157 finite values
        (0.023 %) fall outside `[0.0, 0.7]`, with a maximum of 0.890438
        m3/m3 -- far above any soil porosity, so they are retrieval
        failures that would otherwise contaminate a data-quality study.

        Both are opt-in. The archive never makes a decision, so a preset
        that sets neither gets the slice's values untouched.

        Two cases deliberately do nothing:

        - **A NaN sentinel.** A float array whose fill value is NaN
          already needs no mapping, and comparing NaN for equality
          would rewrite every genuine observation as missing — the
          exact failure the archive design exists to prevent. Both
          NSMC and FY-3 are in this case.
        - **An integer array.** A flag bit pattern is not missing data
          and has no valid range. `geo_raster_file._apply_extras_fill`
          treats extras as fill-only, and the two paths must agree or
          parity is unprovable in the other direction.
        """
        if not np.issubdtype(matrix.dtype, np.floating):
            return matrix
        sentinel = self._group[array_name].fill_value
        if sentinel is not None:
            value = float(np.asarray(sentinel).reshape(-1)[0])
            if value == value:  # not NaN; comparing NaN would mask all data
                matrix = np.where(matrix == value, np.nan, matrix)

        if self._fill_value is not None:
            matrix = np.where(matrix == self._fill_value, np.nan, matrix)

        if self._valid_range is not None:
            lo, hi = self._valid_range
            matrix = np.where((matrix >= lo) & (matrix <= hi), matrix, np.nan)

        return matrix

    def _meta(self, gpi_list: list[int]) -> dict[str, np.ndarray]:
        """Static per-gpi metadata, in the shape the other readers use.

        The request's own ``lons``/``lats`` are echoed rather than
        recomputed from the slice's grid. They came *from* the slice's
        grid in the first place, and recomputing them here would mean
        a rounding difference between what the caller asked for and what
        the store records — a small, permanent inconsistency in the
        provenance of every pixel.
        """
        return {
            "gpi": np.asarray(gpi_list, dtype=np.int64),
            "lon": np.asarray([float(v) for v in self._lons], dtype=np.float64),
            "lat": np.asarray([float(v) for v in self._lats], dtype=np.float64),
        }

    # -- provenance ----------------------------------------------------------

    def manifest(self) -> dict[str, Any] | None:
        """The slice's ``.q4r/manifest.json``, if it has one.

        Read here only so `convert` can record which archive produced a
        QA store (Task 117). The archiver is not imported to do it —
        the file is the published record, and reading it is reading the
        format.
        """
        path = self.archive_path / SIDECAR_DIR / MANIFEST_NAME
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # A missing or unreadable manifest does not stop a read; the
            # values are the values. Provenance degrades, fidelity does not.
            return None

    @property
    def archive_format_version(self) -> int:
        return int(self._group.attrs[_ATTR_VERSION])

    @property
    def product(self) -> str:
        return self._product

    @property
    def year(self) -> Any:
        return self._year

    @property
    def pass_letter(self) -> Any:
        return self._pass

    @property
    def source_path(self) -> str:
        return str(self._group.attrs.get(_ATTR_SOURCE_PATH, ""))
