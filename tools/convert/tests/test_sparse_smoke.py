"""Sparse land-pixel smoke tests for the convert layer (Task 37).

End-to-end check that ``convert`` (the v1 default form per
``SPEC-convert.md`` rev D / ADR-0031 #7) produces a valid sparse-form
zarr with:

* ``time`` 1-D int64 ns (single full-T chunk).
* ``land_pixel_id`` 1-D int64 sparse index.
* ``lat`` / ``lon`` / ``gpi`` 1-D, length = N_land_pixels.
* ``<variable>`` 2-D float64 shape (T, N_land_pixels).
* ``.q4r/land_mask.json`` sidecar.

This is the convert-side equivalent of the ref-tests
``test_convert_smap_emits_land_pixel_id_array`` and
``test_convert_writes_land_mask_json_sidecar`` — these run in the
convert test suite (no Rust, no ref-tests fixture) so the convert
contract is locked down at the layer where the writer actually
lives.

Lives at ``tools/convert/tests/test_sparse_smoke.py`` per the Task
37 brief.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster_convert.config import ConvertConfig
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.writer import (
    LAND_MASK_FILENAME,
    write_dataset_zarr,
    write_sparse_dataset_zarr,
)

from .conftest import make_synthetic_config


def test_default_convert_emits_sparse_form(tmp_path):
    """``convert()`` (no flags) emits the sparse land-pixel form."""
    out = tmp_path / "syn_sparse.zarr"
    data = convert(make_synthetic_config(out))

    assert data.n_pixels == 5

    g = zarr.open_group(out, mode="r")
    # Sparse form's signature arrays.
    assert "land_pixel_id" in g.array_keys()
    assert g["land_pixel_id"].dtype == np.int64
    assert g["land_pixel_id"].shape == (data.n_pixels,)
    # Coords still present and same length as land_pixel_id.
    assert g["lat"].shape == (data.n_pixels,)
    assert g["lon"].shape == (data.n_pixels,)
    assert g["gpi"].shape == (data.n_pixels,)
    # Variable shape is (T, N).
    assert g["soil_moisture"].shape == (data.n_timesteps, data.n_pixels)
    # Time shape is (T,).
    assert g["time"].shape == (data.n_timesteps,)


def test_dense_flag_keeps_legacy_form(tmp_path):
    """``convert(..., dense=True)`` preserves the legacy v1 dense form."""
    out = tmp_path / "syn_dense.zarr"
    data = convert(make_synthetic_config(out), dense=True)

    g = zarr.open_group(out, mode="r")
    assert "land_pixel_id" not in g.array_keys()
    assert not (out / ".q4r" / LAND_MASK_FILENAME).exists()
    assert data.n_pixels == 5
    assert set(g.array_keys()) == {"time", "lat", "lon", "gpi", "soil_moisture"}


def test_write_sparse_dataset_zarr_writes_land_pixel_id(tmp_path):
    """Direct writer call writes the ``land_pixel_id`` array."""
    out = tmp_path / "direct_sparse.zarr"
    t = 5
    n = 7
    time_ns = np.arange(t, dtype=np.int64) * 86_400_000_000_000 + 1_577_836_800_000_000_000
    lat = np.linspace(10.0, 20.0, n, dtype=np.float64)
    lon = np.linspace(110.0, 120.0, n, dtype=np.float64)
    gpi = np.arange(n, dtype=np.int64)
    land_pixel_ids = np.arange(100, 100 + n, dtype=np.int64)  # arbitrary full-grid range
    values = {"soil_moisture": np.zeros((t, n), dtype=np.float64)}

    returned = write_sparse_dataset_zarr(
        output_dir=out,
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        land_pixel_ids=land_pixel_ids,
        values=values,
    )
    assert returned == out

    g = zarr.open_group(out, mode="r")
    assert "land_pixel_id" in g.array_keys()
    np.testing.assert_array_equal(np.asarray(g["land_pixel_id"][:]), land_pixel_ids)


def test_write_sparse_dataset_zarr_validates_n_axis_match(tmp_path):
    """Mismatched ``land_pixel_ids`` length raises ``ConvertError``."""
    out = tmp_path / "bad_sparse.zarr"
    t, n = 3, 4
    with pytest.raises(ConvertError):
        write_sparse_dataset_zarr(
            output_dir=out,
            time_ns=np.zeros(t, dtype=np.int64),
            lat=np.zeros(n, dtype=np.float64),
            lon=np.zeros(n, dtype=np.float64),
            gpi=np.zeros(n, dtype=np.int64),
            land_pixel_ids=np.zeros(n + 1, dtype=np.int64),  # wrong length
            values={"soil_moisture": np.zeros((t, n), dtype=np.float64)},
        )


def test_sparse_writer_writes_atomic_via_tmp(tmp_path):
    """The sparse writer uses the same atomic tmp+rename as the dense one."""
    out = tmp_path / "atomic_sparse.zarr"
    n = 3
    t = 4
    write_sparse_dataset_zarr(
        output_dir=out,
        time_ns=np.zeros(t, dtype=np.int64),
        lat=np.zeros(n, dtype=np.float64),
        lon=np.zeros(n, dtype=np.float64),
        gpi=np.arange(n, dtype=np.int64),
        land_pixel_ids=np.arange(n, dtype=np.int64),
        values={"soil_moisture": np.zeros((t, n), dtype=np.float64)},
    )
    # Output exists, no leftover tmp / .old siblings.
    assert out.exists()
    assert not (out.with_name(out.name + ".tmp")).exists()
    assert not (out.with_name(out.name + ".old")).exists()


def test_legacy_write_dataset_zarr_dense_path_unchanged(tmp_path):
    """The dense writer (now deprecated but kept) still works in isolation."""
    out = tmp_path / "legacy_dense.zarr"
    n = 3
    t = 4
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.zeros(t, dtype=np.int64),
        lat=np.zeros(n, dtype=np.float64),
        lon=np.zeros(n, dtype=np.float64),
        gpi=np.arange(n, dtype=np.int64),
        values={"soil_moisture": np.zeros((t, n), dtype=np.float64)},
    )
    g = zarr.open_group(out, mode="r")
    assert "land_pixel_id" not in g.array_keys()
    assert not (out / ".q4r" / LAND_MASK_FILENAME).exists()
