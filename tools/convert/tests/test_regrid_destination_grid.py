"""The shared regrid destination grid: frozen M09 land pixels + coordinates.

Covers the surface ``convert`` needs to put every dataset on the one SMAP
9 km EASE-Grid 2.0 land-pixel grid per ``SPEC-convert.md`` § Resolved
Decisions #6 (regrid-to-SMAP-grid) and #7 (sparse land-pixel-only output):

* the committed land asset — :data:`land_pixel_ids` +
  :func:`land_pixel_lat_lon` — derived once from real SMAP L3 granules, so
  its ids are true M09 indices and its coordinates are SMAP's own;
* :class:`GeoRasterFileReader` with ``regrid_target_grid`` set — the reader
  must expose the **destination** grid (the land pixels) rather than its
  native source grid, because that is what the caller passes into the regrid
  transform and what the sparse writer records as N.
"""

from __future__ import annotations

import numpy as np

from next_qa4raster_convert.grids.smap_grid import (
    M09_N_ROWS,
    SMAP_GRID_NAME,
    SMAP_LAND_PIXELS,
    land_pixel_ids,
    land_pixel_lat_lon,
)
from next_qa4raster_convert.readers import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

M09_N_PIXELS = 1624 * 3856


def _grid_dataset(tmp_path, **reader_options):
    """A geo_raster_file dataset config; no files are read."""
    grid = {
        "n_cols": 16,
        "n_rows": 8,
        "lon_origin": -180.0,
        "lat_origin": 90.0,
        "dx": 0.1,
        "dy": 0.1,
    }
    opts = {
        "format": "geotiff_strip",
        "grid": grid,
        "filename_glob": "*.TIFF",
        "path_template": "{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
        "template_vars": {"sat": "D", "pass": "A"},
    }
    opts.update(reader_options)
    return Dataset(
        short_name="fy3_demo",
        reader="geo_raster_file",
        storage_path=str(tmp_path),
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options=opts,
    )


# ---------------------------------------------------------------------------
# The frozen land asset
# ---------------------------------------------------------------------------


def test_land_pixel_ids_is_the_frozen_smap_derived_asset():
    """``land_pixel_ids`` carries real M09 indices, not a placeholder.

    Derived once from SMAP L3 granules and committed, so every process and
    every convert run agrees on the same land set.
    """
    assert land_pixel_ids.shape == (SMAP_LAND_PIXELS,)
    assert land_pixel_ids.dtype == np.int64
    # Ascending and unique — the sparse→full mapping contract.
    assert np.all(np.diff(land_pixel_ids) >= 1)
    # Real M09 row-major indices, not 0..N-1.
    assert int(land_pixel_ids.min()) > 0
    assert int(land_pixel_ids.max()) < M09_N_PIXELS
    assert not np.array_equal(land_pixel_ids, np.arange(SMAP_LAND_PIXELS))


def test_land_pixel_lat_lon_is_the_frozen_asset_coordinates():
    """The destination coordinates come from the asset (SMAP's own grid)."""
    lat, lon = land_pixel_lat_lon()
    assert lat.shape == lon.shape == (SMAP_LAND_PIXELS,)
    assert lat.dtype == np.float64 and lon.dtype == np.float64
    assert np.isfinite(lat).all() and np.isfinite(lon).all()
    assert (lat >= -90.0).all() and (lat <= 90.0).all()
    assert (lon >= -180.0).all() and (lon <= 180.0).all()
    # Real SMAP land coverage does not reach the poles.
    assert -90.0 < lat.min() < -50.0
    assert 75.0 < lat.max() < 90.0


def test_asset_ids_and_coordinates_are_parallel_and_in_bounds():
    """Every id has exactly one coordinate, and both arrays stay in bounds."""
    lat, lon = land_pixel_lat_lon()
    assert lat.size == land_pixel_ids.size == SMAP_LAND_PIXELS
    assert int(land_pixel_ids.max()) // 3856 < M09_N_ROWS
    assert int(land_pixel_ids.max()) % 3856 < 3856


# ---------------------------------------------------------------------------
# Reader destination grid
# ---------------------------------------------------------------------------


def test_reader_grid_is_native_without_regrid(tmp_path):
    """Without ``regrid_target_grid`` the reader exposes its native grid."""
    reader = GeoRasterFileReader(_grid_dataset(tmp_path))
    grid = reader.grid
    assert len(grid.gpis) == 16 * 8


def test_reader_grid_is_m09_land_pixels_with_regrid(tmp_path):
    """With regrid armed, the reader's grid *is* the shared destination grid.

    ``converter.select_gpis`` builds the request from ``reader.grid``, so
    this is the single hook that makes every dataset land on the one
    SMAP grid (SPEC-convert.md § Resolved Decisions #6/#7).
    """
    reader = GeoRasterFileReader(_grid_dataset(tmp_path, regrid_target_grid=SMAP_GRID_NAME))
    grid = reader.grid
    assert len(grid.gpis) == SMAP_LAND_PIXELS
    assert np.array_equal(np.asarray(grid.gpis, dtype=np.int64), land_pixel_ids)
    exp_lat, exp_lon = land_pixel_lat_lon()
    assert np.array_equal(np.asarray(grid.lats, dtype=np.float64), exp_lat)
    assert np.array_equal(np.asarray(grid.lons, dtype=np.float64), exp_lon)
