"""Smoke tests for the vendored ``geo_raster_file`` reader.

Covers the ENVI BSQ path end-to-end with synthetic on-disk fixtures
(NSMC-style layout), exercises the grid / read surface, and asserts the
fill_value -> NaN mapping for the SMAP fill sentinel. The HDF5 path is
not exercised here — the sibling's ``tests/test_geo_raster_reader.py``
gates live-data SMAP tests on ``F:\\DATA\\smap`` existing, and the
local build does not yet declare ``h5py`` (per the spec, that lands in
a separate commit).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers import (
    READER_REGISTRY,
    GeoRasterFileReader,
    GridInfo,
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
            result.data["sm"], np.array([[0.30, 0.30], [0.45, 0.45]], dtype=np.float64),
            atol=1e-6,
        )
    finally:
        reader.close()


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