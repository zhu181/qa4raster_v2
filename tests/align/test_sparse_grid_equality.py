r"""Sparse-form grid-equality regression test (Task 40, align rev B).

Task 40 in ``tasks/todo.md`` (Phase 7, ADR-0031 implementation):
verify that ``align.reference_driven`` passes its grid-equality
check when both inputs are ``convert`` rev D sparse outputs, and
that the aligned zarr carries ``.q4r/land_mask.json`` per
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../../../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
(rev B, per ADR-0031).

Two contracts pinned here:

1. **Grid-equality passes trivially** (SPEC-align.md § "Note (rev
   B, per ADR-0031)"): after convert rev D, both inputs are on the
   SMAP 9 km EASE-Grid 2.0 sparse land-pixel grid, so the
   ``array_equal(lat)`` / ``array_equal(lon)`` check in
   ``align/writer.py:_check_grid`` passes — no ``ValueError``, no
   ``RuntimeError(partial_outputs=...)`` wrap.
2. **The aligned zarr carries ``.q4r/land_mask.json``** (SPEC-align.md
   § "Sparse land-pixel form (rev B, per ADR-0031)"): the sidecar is
   copied from the reference convert output so the analysis layer can
   map the sparse N axis back to full-grid coordinates. Today's
   ``align`` writer emits only ``alignment.json`` +
   ``inherits-from/``; the copy assertion fires RED until the copy
   lands in ``writer.py``.

The test drives the **real** ``next_qa4raster_convert convert`` CLI
(two invocations on identical synthetic-reader configs — the
``SyntheticReader`` is deterministic per seed, so both outputs share
the same 5-GPI grid and lat/lon arrays) and the **real**
``next_qa4raster.align.reference_driven``. No mocks, no stubs.

A third test pins the backward-compat case: a legacy dense
reference (no ``land_mask.json``) still aligns, and no sidecar is
copied (the copy is a no-op when the reference lacks the sidecar).

Run: ``pytest tests/align/test_sparse_grid_equality.py``
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from next_qa4raster.align import AlignedPair, reference_driven

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The convert CLI runs from the repo root so the relative
#: ``PYTHONPATH=tools/convert/src`` resolves (same pattern as the
#: ref-tests e2e suite, which invokes the CLI the same way).
_CONVERT_ENV = {**os.environ, "PYTHONPATH": "tools/convert/src"}


def _invoke_convert_cli(cfg_path: Path) -> subprocess.CompletedProcess:
    """Invoke the real ``next_qa4raster_convert convert`` CLI in a subprocess."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "next_qa4raster_convert",
            "convert",
            "--config",
            str(cfg_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO_ROOT),
        env=_CONVERT_ENV,
    )


def _write_smap_synthetic_convert_config(
    cfg_path: Path,
    output_path: Path,
    *,
    short_name: str = "smap_synthetic",
) -> None:
    """Write a synthetic-reader JSON config that mimics a SMAP convert invocation.

    The ``SyntheticReader`` is deterministic per seed (fixed
    ``seed=1234`` inside the vendored registry — not configurable via
    ``reader_options``), so two invocations of this config shape
    produce **identical** 5-GPI grids and lat/lon arrays. That is the
    "both inputs on the same grid" case the grid-equality check must
    accept trivially.
    """
    cfg = {
        "dataset": {
            "short_name": short_name,
            "reader": "synthetic",
            "storage_path": "synthetic://ignore",
            "variable": {"short_name": "soil_moisture"},
            # The synthetic reader's full default bbox so the
            # deterministic 5-GPI grid always produces non-empty input.
            "bbox": [-60.0, -180.0, 60.0, 180.0],
        },
        "time_range": ["2020-01-01", "2020-01-30"],
        "chunk_hint_pixels": 256,
        "idempotency": "off",
        "output": str(output_path),
    }
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _convert_two_sparse_outputs(tmp_path: Path) -> tuple[Path, Path]:
    """Run convert twice on identical synthetic configs; return both output paths.

    Both outputs are rev D sparse form on the same 5-GPI grid (same
    reader seed → same lat/lon), so ``_check_grid`` must accept the
    pair — the spec's "grid-equality passes trivially" case.
    """
    cfg_a = tmp_path / "smap_a.json"
    out_a = tmp_path / "smap_a.zarr"
    _write_smap_synthetic_convert_config(cfg_a, out_a, short_name="smap_a")
    proc_a = _invoke_convert_cli(cfg_a)
    assert proc_a.returncode == 0, (
        f"convert A failed (rc={proc_a.returncode}):\nstdout={proc_a.stdout}\nstderr={proc_a.stderr}"
    )

    cfg_b = tmp_path / "smap_b.json"
    out_b = tmp_path / "smap_b.zarr"
    _write_smap_synthetic_convert_config(cfg_b, out_b, short_name="smap_b")
    proc_b = _invoke_convert_cli(cfg_b)
    assert proc_b.returncode == 0, (
        f"convert B failed (rc={proc_b.returncode}):\nstdout={proc_b.stdout}\nstderr={proc_b.stderr}"
    )
    return out_a, out_b


def test_grid_equality_passes_on_two_convert_rev_d_outputs(tmp_path):
    """``reference_driven`` accepts two convert rev D sparse outputs.

    SPEC-align.md § "Note (rev B, per ADR-0031)": both inputs are on
    the SMAP sparse land-pixel grid, so the grid-equality check
    (``array_equal(lat)`` / ``array_equal(lon)``) passes trivially.
    The aligned output must also carry ``.q4r/land_mask.json``
    copied from the reference (§ "Sparse land-pixel form (rev B)").
    """
    out_a, out_b = _convert_two_sparse_outputs(tmp_path)

    aligned_path = tmp_path / "aligned_sparse.zarr"
    # No try/except: if align raises (ValueError for grid mismatch or
    # the RuntimeError partial-success wrap), the test fails with the
    # real error — that is the regression this test guards against.
    aligned = reference_driven(
        [
            AlignedPair(
                reference=out_a,
                comparison=out_b,
                output=aligned_path,
            ),
        ],
        overwrite=True,
    )

    assert len(aligned) == 1, aligned
    assert Path(aligned[0]) == aligned_path, aligned

    sidecar = aligned_path / ".q4r" / "land_mask.json"
    assert sidecar.exists(), (
        f"aligned zarr is missing .q4r/land_mask.json ({sidecar}) — "
        "SPEC-align.md § 'Sparse land-pixel form (rev B, per ADR-0031)' "
        "requires the aligned zarr to carry the land_mask sidecar copied "
        "from the reference convert output so the analysis layer can map "
        "the sparse N axis back to full-grid coordinates. Today's align "
        "writer emits only alignment.json + inherits-from/; the copy is "
        "the code change Task 40 lands in align/writer.py."
    )

    alignment = json.loads(
        (aligned_path / ".q4r" / "alignment.json").read_text(encoding="utf-8")
    )
    assert alignment["n_matched_rows"] + alignment["n_unmatched_rows"] == (
        alignment["n_reference_timesteps"]
    ), (
        "align invariant broken: n_matched_rows + n_unmatched_rows != "
        "n_reference_timesteps — SPEC-align.md § Aligned Zarr Shape."
    )


def test_aligned_land_mask_mirrors_reference(tmp_path):
    """The aligned ``.q4r/land_mask.json`` mirrors the reference's sidecar.

    SPEC-align.md § "Sparse land-pixel form (rev B)": the sidecar is
    "identical in shape to the convert sidecar" — it records
    ``n_full_pixels``, ``n_land_pixels``, and ``land_pixel_ids``.
    """
    out_a, out_b = _convert_two_sparse_outputs(tmp_path)

    aligned_path = tmp_path / "aligned_sparse.zarr"
    aligned = reference_driven(
        [
            AlignedPair(reference=out_a, comparison=out_b, output=aligned_path),
        ],
        overwrite=True,
    )
    assert len(aligned) == 1, aligned

    ref_mask = json.loads(
        (out_a / ".q4r" / "land_mask.json").read_text(encoding="utf-8")
    )
    aligned_mask = json.loads(
        (aligned_path / ".q4r" / "land_mask.json").read_text(encoding="utf-8")
    )
    assert {"n_full_pixels", "n_land_pixels", "land_pixel_ids"} <= set(aligned_mask), (
        f"aligned land_mask.json is missing required keys; got "
        f"{sorted(aligned_mask)}, expected at least "
        f"{{'n_full_pixels', 'n_land_pixels', 'land_pixel_ids'}} per "
        f"SPEC-align.md § 'Sparse land-pixel form (rev B)'"
    )
    assert aligned_mask["n_full_pixels"] == ref_mask["n_full_pixels"]
    assert aligned_mask["n_land_pixels"] == ref_mask["n_land_pixels"]
    assert aligned_mask["land_pixel_ids"] == ref_mask["land_pixel_ids"]


def test_dense_legacy_reference_still_aligns_without_land_mask(tmp_path):
    """A legacy dense reference (no ``land_mask.json``) still aligns.

    Backward compat for the ``--dense`` form (SPEC-convert.md rev D
    brief): the sidecar copy is a no-op when the reference lacks
    ``.q4r/land_mask.json`` — align must not crash on its absence,
    and the aligned output simply carries no land_mask sidecar.
    """
    cfg_a = tmp_path / "smap_dense.json"
    out_a = tmp_path / "smap_dense.zarr"
    _write_smap_synthetic_convert_config(cfg_a, out_a, short_name="smap_dense")
    proc_a = _invoke_convert_cli(cfg_a)
    assert proc_a.returncode == 0
    # Re-run the same config with --dense (legacy form): same grid,
    # no land_mask.json sidecar.
    dense_cfg = tmp_path / "smap_dense_flag.json"
    dense_out = tmp_path / "smap_dense_flag.zarr"
    _write_smap_synthetic_convert_config(dense_cfg, dense_out, short_name="smap_dense")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "next_qa4raster_convert",
            "convert",
            "--config",
            str(dense_cfg),
            "--dense",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO_ROOT),
        env=_CONVERT_ENV,
    )
    assert proc.returncode == 0, (
        f"dense convert failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    assert not (dense_out / ".q4r" / "land_mask.json").exists(), (
        "dense form unexpectedly wrote .q4r/land_mask.json — the legacy "
        "dense writer must stay sidecar-compatible with v1 "
        "(SPEC-convert.md rev D brief)."
    )

    aligned_path = tmp_path / "aligned_dense_ref.zarr"
    aligned = reference_driven(
        [
            AlignedPair(
                reference=dense_out,
                comparison=out_a,
                output=aligned_path,
            ),
        ],
        overwrite=True,
    )
    assert len(aligned) == 1, aligned
    assert not (aligned_path / ".q4r" / "land_mask.json").exists(), (
        "aligned output carries .q4r/land_mask.json even though the dense "
        "reference has none — the copy must be a no-op when the reference "
        "lacks the sidecar (backward compat)."
    )
