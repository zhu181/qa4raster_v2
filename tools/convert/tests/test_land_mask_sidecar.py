"""``.q4r/land_mask.json`` sidecar tests (Task 37).

The sidecar is the sparse→full-grid mapping per ``SPEC-convert.md``
§ ".q4r/land_mask.json (NEW, per ADR-0031 #7)" and is read by
``rust-core`` to populate ``DatasetStore.land_pixel_id`` for
sparse-form inputs. This module pins the on-disk shape at the
writer boundary so the contract is visible at the same layer the
data is produced.

Lives at ``tools/convert/tests/test_land_mask_sidecar.py`` per the
Task 37 brief.
"""

from __future__ import annotations

import json

import numpy as np

from next_qa4raster_convert import (
    SMAP_FULL_N_PIXELS,
    SMAP_GRID_NAME,
    SMAP_LAND_PIXELS,
    land_pixel_ids,
    smap_land_mask_summary,
)
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.writer import (
    LAND_MASK_FILENAME,
    write_sparse_dataset_zarr,
)

from .conftest import make_synthetic_config


def test_smap_grid_constants_match_spec():
    """The SMAP grid constants match the SPEC-convert.md example values."""
    assert SMAP_GRID_NAME == "smap_9km_ease_grid_2"
    assert SMAP_FULL_N_PIXELS == 9634952
    # The land count is the committed asset's length (derived once from real
    # SMAP L3 granules), not the old synthetic 2942681 placeholder.
    assert land_pixel_ids.size == SMAP_LAND_PIXELS
    assert SMAP_LAND_PIXELS > 0


def test_smap_grid_land_pixel_ids_is_the_frozen_asset():
    """``land_pixel_ids`` is the frozen data-derived set, ascending."""
    arr = land_pixel_ids
    assert arr.shape == (SMAP_LAND_PIXELS,)
    assert arr.dtype == np.int64
    # Monotonic ascending and unique — the sparse→full mapping contract.
    assert np.all(np.diff(arr) >= 1)
    # Real M09 indices (row-major over the 1624x3856 grid), not 0..N-1.
    assert int(arr.min()) > 0
    assert int(arr.max()) < 1624 * 3856
    assert not np.array_equal(arr, np.arange(SMAP_LAND_PIXELS))


def test_smap_land_mask_summary_matches_spec_schema():
    """``smap_land_mask_summary()`` produces the SPEC-convert.md schema verbatim."""
    summary = smap_land_mask_summary()
    assert set(summary.keys()) == {
        "version",
        "target_grid",
        "n_full_pixels",
        "n_land_pixels",
        "land_pixel_ids",
    }
    assert summary["version"] == 1
    assert summary["target_grid"] == SMAP_GRID_NAME
    assert summary["n_full_pixels"] == SMAP_FULL_N_PIXELS
    assert summary["n_land_pixels"] == SMAP_LAND_PIXELS
    # The land_pixel_ids field is a Python list (JSON-serialisable).
    assert isinstance(summary["land_pixel_ids"], list)
    assert len(summary["land_pixel_ids"]) == SMAP_LAND_PIXELS


def test_convert_default_writes_land_mask_json_sidecar(tmp_path):
    """``convert()`` writes ``.q4r/land_mask.json`` with the spec schema."""
    out = tmp_path / "syn_sidecar.zarr"
    convert(make_synthetic_config(out))

    sidecar_path = out / ".q4r" / LAND_MASK_FILENAME
    assert sidecar_path.exists(), (
        f"sparse convert did not write the sidecar at {sidecar_path} — "
        "SPEC-convert.md § '.q4r/land_mask.json (NEW, per ADR-0031 #7)' "
        "requires it on every per-dataset output."
    )

    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert payload["target_grid"] == SMAP_GRID_NAME
    assert payload["version"] == 1
    # n_full_pixels is the SMAP full-grid count (fixed), not the
    # per-run bbox count.
    assert payload["n_full_pixels"] == SMAP_FULL_N_PIXELS
    # n_land_pixels is the N axis length (= per-run bbox count for
    # this development placeholder).
    assert payload["n_land_pixels"] == 5
    assert isinstance(payload["land_pixel_ids"], list)
    assert len(payload["land_pixel_ids"]) == 5


def test_dense_convert_does_not_write_land_mask_json(tmp_path):
    """``convert(..., dense=True)`` does NOT write ``.q4r/land_mask.json``."""
    out = tmp_path / "syn_no_sidecar.zarr"
    convert(make_synthetic_config(out), dense=True)
    assert not (out / ".q4r" / LAND_MASK_FILENAME).exists()


def test_write_sparse_dataset_zarr_accepts_custom_payload(tmp_path):
    """The writer honours a custom ``land_mask_payload`` for tests.

    Real production callers let the writer build the payload from
    the SMAP grid constants; tests sometimes need a payload that
    matches a specific ref-tests fixture (e.g. the small 10×10
    bbox subset used by ``test_sparse_e2e.py``).
    """
    out = tmp_path / "custom_payload.zarr"
    n = 7
    custom = {
        "version": 1,
        "target_grid": SMAP_GRID_NAME,
        "n_full_pixels": 100,  # custom full-grid count
        "n_land_pixels": n,
        "land_pixel_ids": list(range(n)),
    }
    write_sparse_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(3, dtype=np.int64),
        lat=np.zeros(n, dtype=np.float64),
        lon=np.zeros(n, dtype=np.float64),
        gpi=np.arange(n, dtype=np.int64),
        land_pixel_ids=np.arange(n, dtype=np.int64),
        values={"soil_moisture": np.zeros((3, n), dtype=np.float64)},
        land_mask_payload=custom,
    )
    payload = json.loads((out / ".q4r" / LAND_MASK_FILENAME).read_text(encoding="utf-8"))
    # Custom payload is used verbatim — n_full_pixels is the
    # test's value (100), not the SMAP constant (9634952).
    assert payload["n_full_pixels"] == 100
    assert payload["n_land_pixels"] == n


def test_land_pixel_ids_array_is_int64():
    """The module-level ``land_pixel_ids`` is the documented dtype."""
    assert land_pixel_ids.dtype == np.int64
    assert land_pixel_ids.shape == (SMAP_LAND_PIXELS,)
