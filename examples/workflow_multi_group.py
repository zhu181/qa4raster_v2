"""Multi-group workflow demo — reuse one convert+align set across multiple validate runs.

This script demonstrates the v1 workflow for cross-validating several
satellite datasets that all share the same 0.1° lat/lon grid:

  1. convert (one-time, per dataset) → per-dataset zarr
  2. align   (one-time, per ref/cmp pair) → pair-aligned zarr (cached)
  3. validate (per group) → result zarr
  4. ResultReader + xarray (post-run) → pixel subsetting + cross-group analysis

Key v1 limitations illustrated here:

  - align is pairwise. There is no "N-way align" in v1 — each
    (reference, comparison) pair is one aligned zarr. To use one
    reference across N comparisons, you call
    `reference_driven([AlignedPair, AlignedPair, ...])` once.
  - Both datasets must share the lat/lon grid AND the reference
    time axis must cover the comparison's timestamps. Cross-day
    multi-comparison validations (e.g. NSMC ref vs FY-3B+C+D
    where each satellite has a different day) require either
    (a) multiple validate runs, one per day, or (b) a wider
    NSMC zarr that covers all the days.
  - ResultReader + xarray is the documented path for
    pixel-subset selection after the run.

Run:

    .venv\\Scripts\\python.exe examples/workflow_multi_group.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

# Public Python surface — the same symbols the docs ship.
from next_qa4raster.pipeline import run_validation
from next_qa4raster.align import AlignedPair, reference_driven


# ---------------------------------------------------------------------------
# Paths — the four bbox-filtered zarrs from the previous convert run.
# These live in F:/DATA/zarr/ and are reused across both groups below.
# ---------------------------------------------------------------------------

F = Path("F:/DATA/zarr")
DATASETS = {
    "nsmc_20170628": F / "nsmc_20170628.zarr",     # T=2, N=15K, 0.1° grid, 2017-06-28..29
    "fy3c_20170628": F / "fy3c_mwri_20170628.zarr", # T=2, N=15K, 0.1° grid, 2017-06-28..29 (pass D)
    "nsmc_20101111": F / "nsmc_20101111.zarr",     # T=4, N=15K, 0.1° grid, 2010-11-10..13
    "fy3b_20101111": F / "fy3b_mwri_20101111_us.zarr", # T=3, N=15K, 0.1° grid, 2010-11-11..13 (pass A)
}

# Where the per-group result zarrs go.
RESULTS = F / "results"


# ---------------------------------------------------------------------------
# Group A — NSMC as reference, FY-3C as comparison (2017-06-28..29)
# Group B — NSMC as reference, FY-3B as comparison (2010-11-10..13)
#
# Each group is a single validate run. The convert + align steps are
# one-time per dataset / per (ref, cmp) pair and are cached on disk.
# ---------------------------------------------------------------------------


def make_config(
    *,
    reference_name: str,
    comparison_name: str,
    reference_zarr: Path,
    comparison_zarr: Path,
    variable: str,
    time_range: list[str],
) -> dict:
    """Build an in-memory validate config dict (no JSON round-trip needed)."""
    return {
        "version": 1,
        "reference": {
            "short_name": reference_name,
            "dataset_zarr": str(reference_zarr),
            "variable": variable,
        },
        "comparisons": [
            {
                "short_name": comparison_name,
                "dataset_zarr": str(comparison_zarr),
                "variable": variable,
                "window_hours": 24.0,
            }
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"],
            "tcol": False,
            "stability": False,
        },
        "bbox": {"south": 35.0, "west": -100.0, "north": 45.0, "east": -85.0},
        "time_range": time_range,
        "output": "__will_be_set_per_group__",
    }


def run_group(
    *,
    label: str,
    reference_name: str,
    comparison_name: str,
    reference_zarr: Path,
    comparison_zarr: Path,
    time_range: list[str],
    output_zarr: Path,
):
    """Drive the full convert-cache → align-cache → validate pipeline
    for one group. Reuses existing per-dataset zarrs and pair-aligned
    zarrs on disk; only the kernel re-runs. Returns the RunResult
    handle so callers can open the result zarr via .open() / ResultReader.
    """
    # The result zarr must not already exist — rust-core refuses to
    # overwrite (atomic runs). The pair-aligned zarrs under
    # `<output_zarr.stem>_aligned/` ARE overwritten-safe (align is
    # idempotent on the kernel side).
    import shutil

    if output_zarr.exists():
        shutil.rmtree(output_zarr)
    aligned_dir = RESULTS / f"{output_zarr.stem}_aligned"

    print(f"\n=== Group {label} ===")
    print(f"  ref:   {reference_name} = {reference_zarr}")
    print(f"  cmp:   {comparison_name} = {comparison_zarr}")
    print(f"  out:   {output_zarr}")

    # Step 1: align — skip-if-exists per pair (cache-friendly).
    pairs = [
        AlignedPair(
            reference=reference_zarr,
            comparison=comparison_zarr,
            output=aligned_dir / f"{reference_name}_vs_{comparison_name}.zarr",
            variable="sm",
            window_hours=24.0,
        ),
    ]
    written = reference_driven(pairs)
    for p in written:
        # The output already exists from the earlier smoke runs; reference_driven
        # will report skip-if-exists transparently.
        print(f"  align: {p}  (exists={p.exists()})")

    # Step 2: validate.
    cfg = make_config(
        reference_name=reference_name,
        comparison_name=comparison_name,
        reference_zarr=reference_zarr,
        comparison_zarr=comparison_zarr,
        variable="sm",
        time_range=time_range,
    )
    cfg["output"] = str(output_zarr)

    result = run_validation(cfg, output=output_zarr, overwrite=True)
    s = result.summary
    print(
        f"  run:   {s.run_id} — {s.ok_pixels}/{s.n_pixels} ok, "
        f"{s.error_pixels} errors, {s.duration_seconds:.1f}s"
    )
    return result


def main() -> None:
    # Group A: NSMC ref, FY-3C cmp, on 2017-06-28..29
    result_a = run_group(
        label="A",
        reference_name="nsmc",
        comparison_name="fy3c",
        reference_zarr=DATASETS["nsmc_20170628"],
        comparison_zarr=DATASETS["fy3c_20170628"],
        time_range=["2017-06-28", "2017-06-29"],
        output_zarr=RESULTS / "group_a_nsmc_vs_fy3c.zarr",
    )

    # Group B: NSMC ref, FY-3B cmp, on 2010-11-10..13
    result_b = run_group(
        label="B",
        reference_name="nsmc",
        comparison_name="fy3b",
        reference_zarr=DATASETS["nsmc_20101111"],
        comparison_zarr=DATASETS["fy3b_20101111"],
        time_range=["2010-11-10", "2010-11-13"],
        output_zarr=RESULTS / "group_b_nsmc_vs_fy3b.zarr",
    )

    # ------------------------------------------------------------------
    # Post-run analysis with ResultReader — the documented v1 path for
    # pixel-subset selection across groups. Each `result_X` here is a
    # (ok_pixels, error_pixels) tuple from `run_group`.
    # ------------------------------------------------------------------

    print("\n=== Post-run analysis: pixel-subset selection via ResultReader ===")

    # ADR-0050: reading a result store is a *separate distribution* now.
    # `next_qa4raster` produces the store; `next_qa4raster_analysis` reads
    # it. Neither depends on the other, so both must be installed to run
    # this example end to end:
    #
    #     pip install next_qa4raster next_qa4raster_analysis
    #
    # The two communicate only through the result zarr on disk. Note also
    # that `RunResult.open()` is gone — it was the pipeline reaching back
    # into the analysis surface, so you construct the reader yourself.
    from next_qa4raster_analysis import ResultReader

    reader_a = ResultReader(result_a.output_zarr, result_a.summary)
    reader_b = ResultReader(result_b.output_zarr, result_b.summary)

    ds_a = reader_a.as_xarray()
    ds_b = reader_b.as_xarray()

    print(f"\n  Group A dataset: dims={dict(ds_a.sizes)}  vars={list(ds_a.data_vars)}")
    print(f"  Group B dataset: dims={dict(ds_b.sizes)}  vars={list(ds_b.data_vars)}")

    # Pixel subset via xarray — `where` and `.sel` work directly on the
    # `lat` / `lon` auxiliary coords.
    print("\n  Subset: lat > 40°N, pearson_r > 0.5 (Group A only — B has no finite R):")
    pearson_a = ds_a["pairwise"].sel(combination=0, metric="pearson_r")
    bias_a_full = ds_a["pairwise"].sel(combination=0, metric="bias")
    rmsd_a_full = ds_a["pairwise"].sel(combination=0, metric="rmsd")
    mask = (ds_a.lat > 40.0) & (pearson_a > 0.5)
    print(f"    matching pixels: {int(mask.sum())}")
    if int(mask.sum()):
        bias_sub = float(bias_a_full.where(mask, drop=True).mean())
        rmsd_sub = float(rmsd_a_full.where(mask, drop=True).mean())
        print(f"    bias on those pixels: mean={bias_sub:.4f}")
        print(f"    rmsd on those pixels: mean={rmsd_sub:.4f}")

    # Cross-group sign-of-bias comparison.
    bias_a = ds_a["pairwise"].sel(combination=0, metric="bias")
    bias_b = ds_b["pairwise"].sel(combination=0, metric="bias")
    both_finite = np.isfinite(bias_a.values) & np.isfinite(bias_b.values)
    sign_a = np.sign(bias_a.values[both_finite])
    sign_b = np.sign(bias_b.values[both_finite])
    if sign_a.size:
        agree = (sign_a == sign_b).sum()
        print(
            f"\n  Cross-group bias-sign agreement: {int(agree)}/{sign_a.size} pixels agree "
            f"({100.0 * agree / sign_a.size:.1f}%)"
        )
    else:
        print("\n  Cross-group bias-sign agreement: no pixels with finite bias in both groups.")


if __name__ == "__main__":
    main()
