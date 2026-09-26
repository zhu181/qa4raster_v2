"""Smoke tests for the vendored ``geo_raster_file`` reader.

Covers the ENVI BSQ path end-to-end with synthetic on-disk fixtures
(NSMC-style layout), exercises the grid / read surface, asserts the
fill_value -> NaN mapping for the SMAP fill sentinel, and drives the
FY-3 ``geotiff_strip`` regrid path with a stubbed file decoder. The
HDF5 path is not exercised here — the sibling's
``tests/test_geo_raster_reader.py`` gates live-data SMAP tests on
``F:\\DATA\\smap`` existing, and this suite has no SMAP fixture.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers import (
    READER_REGISTRY,
    GeoRasterFileReader,
    GridInfo,
    ReaderError,
    ReadResult,
)
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable


def _write_envi_bsq(path: Path, array: np.ndarray) -> None:
    """Write a 2-D float32 array as an ENVI BSQ file with a minimal .hdr."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(array, dtype=np.float32)
    arr.tofile(path)
    hdr = path.with_suffix(".hdr")
    hdr.write_text(
        "ENVI\n"
        "description = { synthetic smoke-test raster }\n"
        f"samples = {arr.shape[1]}\n"
        f"lines = {arr.shape[0]}\n"
        "bands = 1\n"
        "header offset = 0\n"
        "file type = ENVI Standard\n"
        "data type = 4\n"
        "interleave = bsq\n"
        "byte order = 0\n",
        encoding="utf-8",
    )


_BASE_OPTS = {
    "grid": {
        "n_cols": 4,
        "n_rows": 3,
        "lon_origin": -180.0,
        "lat_origin": 90.0,
        "dx": 90.0,
        "dy": 60.0,
    },
    "date_regex": "(20\\d{2})(\\d{2})(\\d{2})",
    "date_groups": {"year": 1, "month": 2, "day": 3},
    "date_format": "%Y%m%d",
    "parallel_io": {"enabled": False},
}


def _make_dataset(storage: Path, **extra) -> Dataset:
    options = {
        "format": "envi_bsq",
        "path_template": "{year}/SmC_MERG_{date}.img",
        **_BASE_OPTS,
        **extra,
    }
    return Dataset(
        short_name="NSMC",
        reader="geo_raster_file",
        storage_path=str(storage),
        variable=DatasetVariable(short_name="sm"),
        reader_options=options,
    )


def test_geo_raster_file_is_registered():
    """The vendored reader is reachable via the local READER_REGISTRY."""
    assert "geo_raster_file" in READER_REGISTRY
    assert READER_REGISTRY["geo_raster_file"] is GeoRasterFileReader


def test_grid_returns_grid_info(tmp_path):
    """grid() returns a GridInfo whose gpi count matches n_rows * n_cols."""
    ds = _make_dataset(tmp_path)
    reader = GeoRasterFileReader(ds)
    try:
        grid = reader.grid
        assert isinstance(grid, GridInfo)
        assert len(grid.gpis) == 3 * 4
        assert grid.lons[0] == pytest.approx(-180.0 + 0.5 * 90.0)
        assert grid.lats[0] == pytest.approx(90.0 - 0.5 * 60.0)
    finally:
        reader.close()


def test_read_returns_tn_array_with_primary_variable(tmp_path):
    """read() returns a (T, N) array for the configured primary variable."""
    arr1 = np.full((3, 4), 0.30, dtype=np.float32)
    arr2 = np.full((3, 4), 0.45, dtype=np.float32)
    _write_envi_bsq(tmp_path / "2017" / "SmC_MERG_20170101.img", arr1)
    _write_envi_bsq(tmp_path / "2017" / "SmC_MERG_20170102.img", arr2)
    ds = _make_dataset(tmp_path, fill_value=None, valid_range=None)
    reader = GeoRasterFileReader(ds)
    try:
        gpi_list = [0, 5]
        result = reader.read(
            gpi_list,
            [float(reader.grid.lons[g]) for g in gpi_list],
            [float(reader.grid.lats[g]) for g in gpi_list],
            (datetime(2017, 1, 1), datetime(2017, 1, 2)),
        )
        assert isinstance(result, ReadResult)
        assert "sm" in result.data
        assert result.data["sm"].shape == (2, 2)
        np.testing.assert_allclose(
            result.data["sm"],
            np.array([[0.30, 0.30], [0.45, 0.45]], dtype=np.float64),
            atol=1e-6,
        )
    finally:
        reader.close()


def test_hdf5_smap_gpi_is_the_flat_index_into_the_full_grid(tmp_path, monkeypatch):
    """SMAP ``gpi`` indexes the HDF5 array flat, not as ``(row, col)``.

    The SMAP L3 ``soil_moisture`` node is a 2-D EASE array (1624 x 3856)
    and ``gpi`` is its row-major flat index. An earlier implementation
    gated the flat-index branch on ``arr.ndim != 2``, so a 2-D SMAP
    array took the ENVI/GeoTIFF column-sliced path instead and read
    ``arr[gpi // n_cols, gpi % n_cols]`` with ``n_cols`` from the
    config's placeholder grid spec. That misread every pixel, and
    because the placeholder's ``n_rows * n_cols`` is far smaller than
    the real EASE grid it also NaN'd every pixel with a larger index.

    This pins the contract on a deliberately mismatched config grid: the
    placeholder says 4 cols, the array is 3 x 10, and the requested gpis
    include one past the placeholder's `n_rows * n_cols`.
    """
    # Config grid is a placeholder and must NOT drive the indexing.
    ds = _make_dataset(
        tmp_path,
        format="hdf5_smap",
        grid={
            "n_cols": 4,
            "n_rows": 2,
            "lon_origin": -180.0,
            "lat_origin": 90.0,
            "dx": 0.1,
            "dy": 0.1,
        },
        path_template="{year}/SMAP_{date}.h5",
        filename_glob="*.h5",
    )
    reader = GeoRasterFileReader(ds)

    # Distinct value per flat position so any misindexing is visible.
    full = np.arange(30, dtype=np.float64).reshape(3, 10) + 0.5
    h5_path = tmp_path / "2017" / "SMAP_20170101.h5"
    h5_path.parent.mkdir(parents=True, exist_ok=True)
    h5_path.write_bytes(b"stub: decoder monkeypatched out")
    monkeypatch.setattr(reader, "_load_file", lambda path, columns=None: {"sm": full})

    # Flat indices 0, 9 (end of row 0), 10 (start of row 1) and 29 (last).
    gpis = [0, 9, 10, 29]
    try:
        result = reader.read(
            gpis,
            [0.0] * len(gpis),
            [0.0] * len(gpis),
            (datetime(2017, 1, 1), datetime(2017, 1, 1)),
        )
    finally:
        reader.close()

    expected = full.reshape(-1)[gpis]
    np.testing.assert_allclose(result.data["sm"][0], expected, atol=1e-9)


def test_fill_value_mapped_to_nan(tmp_path):
    """Configured fill_value is replaced by NaN in the dense output."""
    arr = np.full((3, 4), -9999.0, dtype=np.float32)
    _write_envi_bsq(tmp_path / "2017" / "SmC_MERG_20170101.img", arr)
    ds = _make_dataset(tmp_path, fill_value=-9999.0)
    reader = GeoRasterFileReader(ds)
    try:
        result = reader.read(
            [0, 1],
            [float(reader.grid.lons[0]), float(reader.grid.lons[1])],
            [float(reader.grid.lats[0]), float(reader.grid.lats[1])],
            (datetime(2017, 1, 1), datetime(2017, 1, 1)),
        )
        assert np.isnan(result.data["sm"]).all()
    finally:
        reader.close()


def _make_fy3_dataset(storage: Path) -> Dataset:
    """A ``geotiff_strip`` dataset regridded onto a stand-in SMAP grid."""
    return _make_dataset(
        storage,
        format="geotiff_strip",
        # ~0.05° spacing, so the swath pixels land inside the 10 km
        # footprint radius that ``temporal_composite`` applies.
        grid={
            "n_cols": 4,
            "n_rows": 3,
            "lon_origin": -10.0,
            "lat_origin": 10.0,
            "dx": 0.05,
            "dy": 0.05,
        },
        regrid_target_grid="smap_9km_ease_grid_2",
        # ``composite_window_hours`` is left at its 12 h spec default so
        # this exercises the documented window.
    )


def test_read_swath_var_returns_swath_grid(tmp_path, monkeypatch):
    """``_read_swath_var`` pairs the data with the swath's *own* lat/lon.

    ``temporal_composite`` calls ``reader_fn(path)`` exactly once per
    swath file; this pins the contract that the returned coordinates are
    the swath's, not the destination grid's. The frozen M09 asset lookups
    are patched to the swath's own 3x4 grid so the shapes agree.
    """
    monkeypatch.setattr(
        "next_qa4raster_convert.grids.smap_grid.land_pixel_ids",
        np.arange(12, dtype=np.int64),
    )
    monkeypatch.setattr(
        "next_qa4raster_convert.grids.smap_grid.land_pixel_lat_lon",
        lambda: (
            np.repeat(np.array([9.975, 9.925, 9.875]), 4),
            np.tile(np.array([-9.975, -9.925, -9.875, -9.825]), 3),
        ),
    )
    ds = _make_fy3_dataset(tmp_path)
    reader = GeoRasterFileReader(ds)
    monkeypatch.setattr(
        reader,
        "_load_file",
        lambda path, columns=None: {"sm": np.full((3, 4), 0.40, dtype=np.float64)},
    )
    try:
        lat_2d, lon_2d, data = reader._read_swath_var(tmp_path / "swath.tif", "sm")
    finally:
        reader.close()

    assert data.shape == (3, 4)
    assert lat_2d.shape == data.shape
    assert lon_2d.shape == data.shape
    np.testing.assert_allclose(lat_2d[:, 0], [9.975, 9.925, 9.875], atol=1e-9)
    np.testing.assert_allclose(lon_2d[0], [-9.975, -9.925, -9.875, -9.825], atol=1e-9)
    np.testing.assert_allclose(data, 0.40)


def test_regrid_read_falls_back_to_native_once_on_grid_mismatch(tmp_path, caplog):
    """A non-SMAP grid degrades to a native read instead of recursing.

    ``_read_regrid`` used to fall back by calling ``read``, which
    dispatches straight back into ``_read_regrid`` because
    ``regrid_target_grid`` is still set — unbounded recursion ending in
    ``RecursionError``. The fallback now goes to ``_read_native``, and the
    warning must be emitted exactly once.
    """
    arr = np.full((3, 4), 0.30, dtype=np.float32)
    _write_envi_bsq(tmp_path / "2017" / "SmC_MERG_20170101.img", arr)
    ds = _make_dataset(
        tmp_path,
        fill_value=None,
        valid_range=None,
        regrid_target_grid="smap_9km_ease_grid_2",
    )
    reader = GeoRasterFileReader(ds)
    try:
        gpis = [0, 5]
        with caplog.at_level(logging.WARNING):
            result = reader.read(
                gpis,
                [float(reader.grid.lons[g]) for g in gpis],
                [float(reader.grid.lats[g]) for g in gpis],
                (datetime(2017, 1, 1), datetime(2017, 1, 1)),
            )
    finally:
        reader.close()

    # The native (ENVI BSQ) read ran, so the degradation returned real data.
    assert result.data["sm"].shape == (1, len(gpis))
    np.testing.assert_allclose(result.data["sm"], 0.30, atol=1e-6)
    fallbacks = [r for r in caplog.records if "falling back to native read" in r.getMessage()]
    assert len(fallbacks) == 1


def test_read_swath_var_raises_on_missing_variable(tmp_path, monkeypatch):
    """A swath file lacking the requested variable is a ``ReaderError``."""
    ds = _make_fy3_dataset(tmp_path)
    reader = GeoRasterFileReader(ds)
    monkeypatch.setattr(reader, "_load_file", lambda path, columns=None: {})
    try:
        with pytest.raises(ReaderError, match="variable 'sm' missing"):
            reader._read_swath_var(tmp_path / "swath.tif", "sm")
    finally:
        reader.close()


def test_fy3_regrid_read_composites_swath_files(tmp_path, monkeypatch):
    """The FY-3 ``geotiff_strip`` regrid path composites through ``reader_fn``.

    ``_read_regrid`` only regrids when the caller passes exactly the shared
    land-pixel grid, so the frozen M09 asset lookups — ``land_pixel_ids``
    and ``land_pixel_lat_lon``, which the reader uses to build its
    destination grid — are patched down to a two-pixel grid. File decoding
    is stubbed; the GeoTIFF decoder is a separate concern. What this pins is
    the regrid branch's wiring: the per-variable ``reader_fn`` is bound
    with :func:`functools.partial` (B023), and it supplies each swath's
    own lat/lon rather than the destination's.

    It also pins the timestamps: the swath file is inside the 12 h
    window, so a NaN result means the two sides of the comparison are no
    longer in the same unit (SPEC-convert.md rev E #6).

    And it pins that ``temporal_composite`` is handed a real **path**:
    the decode stub below is deliberately *path-insensitive*, so an
    earlier revision that passed the decoded data dict as the "path"
    still produced finite values here while every real FY-3 composite
    came back all-NaN. ``_read_swath_var`` is wrapped to record what it
    actually received.
    """
    swath_path = tmp_path / "2017" / "SmC_MERG_20170101.img"
    swath_path.parent.mkdir(parents=True, exist_ok=True)
    swath_path.write_bytes(b"stub: the decoder is monkeypatched out")
    monkeypatch.setattr(
        "next_qa4raster_convert.grids.smap_grid.land_pixel_ids",
        np.array([0, 1], dtype=np.int64),
    )
    monkeypatch.setattr(
        "next_qa4raster_convert.grids.smap_grid.land_pixel_lat_lon",
        lambda: (
            np.array([9.975, 9.925], dtype=np.float64),
            np.array([-9.975, -9.925], dtype=np.float64),
        ),
    )

    ds = _make_fy3_dataset(tmp_path)
    reader = GeoRasterFileReader(ds)
    monkeypatch.setattr(
        reader,
        "_load_file",
        lambda path, columns=None: {"sm": np.full((3, 4), 0.40, dtype=np.float64)},
    )
    # Record the argument ``_read_swath_var`` receives from
    # ``temporal_composite`` through the partial-bound ``reader_fn``.
    seen_paths: list[object] = []
    real_read_swath_var = reader._read_swath_var

    def _recording_read_swath_var(path, var_name):
        seen_paths.append(path)
        return real_read_swath_var(path, var_name)

    monkeypatch.setattr(reader, "_read_swath_var", _recording_read_swath_var)
    try:
        gpis = [0, 1]
        result = reader.read(
            gpis,
            [float(reader.grid.lons[g]) for g in gpis],
            [float(reader.grid.lats[g]) for g in gpis],
            (datetime(2017, 1, 1), datetime(2017, 1, 1)),
        )
    finally:
        reader.close()

    assert isinstance(result, ReadResult)
    assert result.data["sm"].shape == (1, len(gpis))
    assert np.isfinite(result.data["sm"]).all()
    np.testing.assert_allclose(result.data["sm"], 0.40, atol=1e-6)
    # Meta carries the destination (SMAP land-pixel) coordinates.
    np.testing.assert_allclose(result.meta["lat"], [9.975, 9.925], atol=1e-9)
    np.testing.assert_allclose(result.meta["lon"], [-9.975, -9.925], atol=1e-9)
    # ``reader_fn`` must get the swath *file path*, not the decoded dict.
    assert seen_paths, "temporal_composite never called the swath reader"
    for seen in seen_paths:
        assert isinstance(seen, (str, Path)), (
            f"reader_fn was handed {type(seen).__name__} instead of a path: {seen!r}"
        )
    assert Path(seen_paths[0]) == swath_path
