"""Smoke test: convert the synthetic dataset and verify the resulting zarr.

This is the integration check that `convert` produces a valid zarr v3
store with the documented arrays, dtypes, shapes, and zarr.json marker
(SPEC-convert.md § On-Disk Layout).
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr

from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.sidecars import read_sidecar_json

from .conftest import make_synthetic_config


def test_convert_produces_expected_arrays(tmp_path):
    out = tmp_path / "syn.zarr"
    data = convert(make_synthetic_config(out))

    assert data.n_timesteps == 10
    assert data.n_pixels == 5
    assert set(data.values) == {"soil_moisture"}
    assert data.time_ns.dtype == np.int64
    assert data.time_ns.shape == (10,)

    g = zarr.open_group(out, mode="r")
    # Sparse land-pixel form is the v1 default (rev D, per ADR-0031
    # #7). The dense form is preserved behind `dense=True` on the
    # converter call and the CLI `--dense` flag.
    assert set(g.array_keys()) == {
        "time",
        "land_pixel_id",
        "lat",
        "lon",
        "gpi",
        "soil_moisture",
    }
    assert g["time"].dtype == np.int64
    assert g["land_pixel_id"].dtype == np.int64
    assert g["land_pixel_id"].shape == (5,)
    assert g["lat"].dtype == np.float64
    assert g["lon"].dtype == np.float64
    assert g["gpi"].dtype == np.int64
    # Data arrays are uniform float32 (SPEC-convert.md rev U #13 /
    # ADR-0046). This assertion was float64 before that decision and
    # every existing convert output predates it — "all convert output
    # is invalid under #13" is the reason the rule exists.
    assert g["soil_moisture"].dtype == np.float32
    assert g["soil_moisture"].shape == (10, 5)

    # time units attribute (SPEC OQ1 = A, int64-ns + units).
    assert g["time"].attrs["units"] == "nanoseconds since 1970-01-01T00:00:00Z"
    assert g["land_pixel_id"].attrs["units"] == "full_grid_pixel_index"

    # NaN is present where observations are missing -> synthetic is full.
    assert bool(np.isfinite(g["soil_moisture"][:]).all())

    # first timestep should decode near 2020-01-01.
    t0 = data.time_ns[0]
    assert 1_577_836_800_000_000_000 <= t0 <= 1_577_923_200_000_000_000


def test_convert_dense_legacy_form_still_supported(tmp_path):
    """``dense=True`` keeps the v1 dense form working.

    Per the Task 37 brief, the legacy ``write_dataset_zarr`` (dense)
    path is preserved behind the converter's ``dense=True`` flag and
    the CLI's ``--dense`` flag. The legacy form is what the Phase-2
    fixtures and the existing `cross_format_smoke` Rust test produce;
    we want the contract to remain intact for those callers.
    """
    out = tmp_path / "syn_dense.zarr"
    cfg = make_synthetic_config(out)
    data = convert(cfg, dense=True)
    assert data.n_pixels == 5

    g = zarr.open_group(out, mode="r")
    assert "land_pixel_id" not in g.array_keys()
    assert set(g.array_keys()) == {"time", "lat", "lon", "gpi", "soil_moisture"}
    # Dense form does NOT write `.q4r/land_mask.json`.
    assert not (out / ".q4r" / "land_mask.json").exists()


def test_convert_writes_sidecars(tmp_path):
    out = tmp_path / "syn_side.zarr"
    convert(make_synthetic_config(out))

    hint = read_sidecar_json(out, "chunk_hint.json")
    assert set(hint) == {"version", "pixels_per_chunk", "rationale", "overrides"}
    assert hint["version"] == 1
    assert hint["pixels_per_chunk"] == 64

    src = read_sidecar_json(out, "source.json")
    assert src["short_name"] == "synthetic_demo"
    assert src["reader"] == "synthetic"
    assert src["n_pixels"] == 5
    assert src["n_timesteps"] == 10
    assert src["bbox"] == [-90.0, -180.0, 90.0, 180.0]


def test_convert_rejects_empty_bbox(tmp_path):
    cfg = make_synthetic_config(tmp_path / "none.zarr")

    # bbox far from the synthetic grid (lats in [-60, 60]) selects 0 points.
    empty_cfg = parse_config(
        {
            "dataset": {
                "short_name": cfg.dataset.short_name,
                "reader": cfg.dataset.reader,
                "storage_path": cfg.dataset.storage_path,
                "variable": {"short_name": cfg.dataset.variable},
                "bbox": [80.0, -180.0, 90.0, 180.0],  # only polar latitudes
            },
            "time_range": ["2020-01-01", "2020-01-10"],
            "chunk_hint_pixels": 64,
            "idempotency": "mtime",
            "output": str(tmp_path / "none.zarr"),
        }
    )

    with pytest.raises(ConvertError):
        convert(empty_cfg)
