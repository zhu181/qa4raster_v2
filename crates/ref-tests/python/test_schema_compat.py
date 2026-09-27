"""Schema compatibility: every output zarr opens in ``zarr-python``.

Task 15 (``ref-tests metric + matching + schema equivalence``) —
SPEC-ref-tests.md § "3. Schema compatibility (Rust + Python,
per-output)". This file is the ``zarr-python`` half of the
contract; the ``zarrs`` half lives in
``crates/ref-tests/tests/schema_compatibility.rs`` and opens the
same three store kinds (per SPEC-ref-tests.md § Testing Strategy:
"schema compatibility … + Python counterpart … both").

The three output kinds (per SPEC-ref-tests.md § Acceptance
criteria):

1. ``convert`` per-dataset output — the committed
   ``fixtures/convert_synthetic.zarr/`` (a real output of the
   ``next_qa4raster_convert`` CLI; regenerate via that CLI when
   the writer changes — see the todo notes).
2. ``align`` pair-aligned output — the committed
   ``fixtures/tiny_synthetic.zarr/`` (produced via the real
   ``align.reference_driven`` pipeline, Task 14).
3. ``rust-core`` result — produced at test time via
   ``next_qa4raster._native.run`` (the pyo3 surface over
   ``rust_core::api::run``) into a pytest tmp dir.

Known harmless warning: opening a store that carries the
non-zarr ``.q4r/`` sidecar dir emits one ``ZarrUserWarning`` per
store ("not recognized as a component of a Zarr hierarchy") —
the same warning ``tools/convert/tests/`` has emitted since
Task 9. The point of these tests is that the warning is
*harmless*: every array still opens with the documented dtype.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import zarr

from _helpers import FIXTURES, write_zarr
from next_qa4raster._native import (
    DatasetRef,
    MetricScope,
    RunSummary,
    ValidationConfig,
    run as native_run,
)

# --- committed convert per-dataset output ----------------------------


def test_convert_fixture_opens_in_zarr_python():
    """A real ``convert`` output opens in zarr-python with the
    documented arrays, dtypes, and shapes (SPEC-convert.md §
    On-Disk Layout)."""
    g = zarr.open_group(str(FIXTURES / "convert_synthetic.zarr"), mode="r")
    assert set(g.array_keys()) == {"time", "lat", "lon", "gpi", "soil_moisture"}
    assert g["time"].dtype == np.int64
    assert g["lat"].dtype == np.float64
    assert g["lon"].dtype == np.float64
    assert g["gpi"].dtype == np.int64
    assert g["soil_moisture"].dtype == np.float64
    assert g["time"].shape == (10,)
    assert g["lat"].shape == (5,)
    assert g["soil_moisture"].shape == (10, 5)
    assert g["time"].attrs["units"] == "nanoseconds since 1970-01-01T00:00:00Z"
    assert bool(np.isfinite(g["soil_moisture"][:]).all())


# --- committed align pair-aligned output ------------------------------


def test_align_fixture_opens_in_zarr_python():
    """The committed ``align`` pair-aligned output opens in
    zarr-python with the documented aligned zarr shape
    (SPEC-align.md § Aligned Zarr Shape)."""
    g = zarr.open_group(str(FIXTURES / "tiny_synthetic.zarr"), mode="r")
    assert set(g.array_keys()) == {"time", "lat", "lon", "gpi", "reference", "comparison"}
    assert g["time"].dtype == np.int64
    assert g["lat"].dtype == np.float64
    assert g["lon"].dtype == np.float64
    assert g["gpi"].dtype == np.int64
    assert g["reference"].dtype == np.float64
    assert g["comparison"].dtype == np.float64
    assert g["time"].shape == (30,)
    assert g["lat"].shape == (4,)
    assert g["reference"].shape == (30, 4)
    assert g["comparison"].shape == (30, 4)
    # The provenance sidecar is readable next to the arrays.
    sidecar = json.loads(
        (Path(g.store.root) / ".q4r" / "alignment.json").read_text(encoding="utf-8")
    )
    assert sidecar["n_matched_rows"] + sidecar["n_unmatched_rows"] == 30


# --- rust-core result (produced at test time via _native.run) ---------


def test_rust_core_result_opens_in_zarr_python(tmp_path):
    """A ``rust-core`` result store produced via ``_native.run``
    opens in zarr-python with the full documented result schema.

    The second comparison is a rotated copy of the committed
    fixture's comparison written to a fresh convert-style store
    in the test's tmp dir — the pyo3 config adapter rejects
    duplicate comparison datasets, so the two libraries'
    surfaces must see a genuinely distinct second dataset.
    This is the same stand-in the committed tcol reference
    values use (``scripts/build_references.py``).
    """
    fixture_g = zarr.open_group(str(FIXTURES / "tiny_synthetic.zarr"), mode="r")
    cmp_arr = np.asarray(fixture_g["comparison"][:], dtype=np.float64)
    time_ns = np.asarray(fixture_g["time"][:], dtype=np.int64)
    lat = np.asarray(fixture_g["lat"][:], dtype=np.float64)
    lon = np.asarray(fixture_g["lon"][:], dtype=np.float64)
    gpi = np.asarray(fixture_g["gpi"][:], dtype=np.int64)

    # Rotated-by-one comparison: new[t] = old[t-1] (wraparound),
    # i.e. np.roll(cmp, 1, axis=0) per column. Same stand-in
    # the committed tcol reference values use.
    cmp_b = np.roll(cmp_arr, 1, axis=0)

    cmp_b_path = tmp_path / "cmp_b.zarr"
    write_zarr(
        cmp_b_path,
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_b,
    )

    fixture_path = FIXTURES / "tiny_synthetic.zarr"
    cfg = ValidationConfig(
        reference=DatasetRef(str(fixture_path), "reference"),
        comparisons=[
            DatasetRef(str(fixture_path), "comparison"),
            DatasetRef(str(cmp_b_path), "soil_moisture"),
        ],
        scope=MetricScope.ALL,
    )
    out = tmp_path / "result.zarr"

    summary = native_run(cfg, out)
    assert isinstance(summary, RunSummary)
    assert summary.n_pixels == 4

    g = zarr.open_group(out, mode="r")
    pairwise_names = {f"pairwise_cmp{ci}_{m}" for ci in (0, 1) for m in (
        "pearson_r", "spearman_r", "kendall_tau", "bias", "rmsd", "ubrmsd",
        "mse_decomposition", "nrmsd", "aad", "mad", "msd", "nash_sutcliffe",
        "index_of_agreement",
    )}
    tcol_names = {"tcol_snr", "tcol_err_std", "tcol_beta"}
    stability_names = {"stability_bulk_slopeR", "stability_bulk_slopeBIAS", "stability_bulk_slopeurmsd"}
    # Task 17 — the writer copies the reference grid's auxiliary
    # coordinate arrays into the result store so the analysis-reader
    # can attach them as xarray coords (SPEC-analysis-reader.md §
    # Resolved Decisions OQ3 = A).
    aux_names = {"lat", "lon", "gpi"}
    assert set(g.array_keys()) == pairwise_names | tcol_names | stability_names | aux_names

    for name in pairwise_names | stability_names:
        assert g[name].dtype == np.float64, name
        assert g[name].shape == (4,), name
    for name in tcol_names:
        assert g[name].dtype == np.float64, name
        assert g[name].shape == (4, 3), name
    # Aux coordinates: lat/lon (N,) f64, gpi (N,) int64 — copied
    # verbatim from the reference store.
    assert g["lat"].dtype == np.float64, "lat"
    assert g["lon"].dtype == np.float64, "lon"
    assert g["gpi"].dtype == np.int64, "gpi"
    assert g["lat"].shape == (4,), "lat"
    assert g["lon"].shape == (4,), "lon"
    assert g["gpi"].shape == (4,), "gpi"
    # The aux values match the committed fixture's reference grid.
    assert bool(np.array_equal(g["lat"][:], lat)), "lat values copied verbatim"
    assert bool(np.array_equal(g["lon"][:], lon)), "lon values copied verbatim"
    assert bool(np.array_equal(g["gpi"][:], gpi)), "gpi values copied verbatim"

    # The run sidecar parses and carries the summary counts.
    run_json = json.loads((Path(g.store.root) / ".q4r" / "run.json").read_text(encoding="utf-8"))
    assert run_json["n_pixels"] == 4
    assert run_json["ok_pixels"] + run_json["error_pixels"] == 4
    # Task 69: additive health signal. The committed fixture is fully
    # finite, so every pixel produced a metric.
    assert run_json["n_pixels_with_any_metric"] == 4
