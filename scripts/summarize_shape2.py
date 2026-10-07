"""Summarise yearly pairwise validation results into one table.

Task 84 (shape 2) and Task 89. Reads the per-pixel metric maps that
``rust-core`` writes and reduces each to a median and an IQR over the
scorable pixels, per year and per comparison.

Why median and not mean
-----------------------
The per-pixel maps are heavily skewed: a handful of pixels sit next to
coastlines or land/water boundaries where the two products disagree
wildly, and those pixels own a mean. Every figure this campaign has
quoted so far is a median, so the summary stays a median and the IQR
is reported beside it rather than a spread that hides the tail.

Read through the public analysis surface
----------------------------------------
Uses ``ResultReader`` and ``analysis.selectors.pairwise_metric`` rather
than opening the zarr directly, per ``SPEC-analysis-reader.md``
§ Public Python Surface. The summary argument is unused by
``as_numpy`` -- it exists for the ``run_validation`` handle's
convenience -- so post-hoc analysis passes ``None``.

Usage
-----
    python scripts/summarize_shape2.py --years 2017 2018 2019 2020 2021
    python scripts/summarize_shape2.py --years 2017 --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

# comparison_idx -> label, in the order the shape 2 config lists them
COMPARISONS = {0: "nsmc", 1: "smap"}
METRICS = ("pearson_r", "spearman_r", "ubrmsd", "rmsd", "bias")


def _quantiles(values: np.ndarray) -> tuple[float, float, float, int]:
    """(median, q25, q75, n) over the finite values of ``values``."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return (float("nan"),) * 3 + (0,)
    q25, med, q75 = np.percentile(finite, [25, 50, 75])
    return float(med), float(q25), float(q75), int(finite.size)


def summarize_year(store: Path) -> dict:
    """Reduce one result zarr to per-comparison metric summaries."""
    # Imported here so --help works without zarr/xarray on the path.
    # ADR-0050: the reader is a separate distribution now — this script
    # reads a result store, so it needs `next_qa4raster_analysis`
    # installed, not `next_qa4raster`.
    from next_qa4raster_analysis import selectors
    from next_qa4raster_analysis.reader import ResultReader

    reader = ResultReader(store, None)  # type: ignore[arg-type]
    out: dict = {"store": store.name, "comparisons": {}}
    for idx, label in COMPARISONS.items():
        block: dict = {}
        for metric in METRICS:
            try:
                med, q25, q75, n = _quantiles(selectors.pairwise_metric(reader, metric, idx))
            except KeyError:
                continue
            block[metric] = {"median": med, "q25": q25, "q75": q75, "n": n}
        out["comparisons"][label] = block
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--years", type=int, nargs="+", required=True)
    ap.add_argument(
        "--results-root",
        type=Path,
        default=Path("F:/DATA/zarr/results"),
        help="directory holding ismn_vs_nsmc_smap_<year>.zarr",
    )
    ap.add_argument("--json", type=Path, help="also write the raw numbers here")
    args = ap.parse_args(argv)

    rows = []
    for year in args.years:
        store = args.results_root / f"ismn_vs_nsmc_smap_{year}.zarr"
        if not store.exists():
            print(f"!! missing {store}", file=sys.stderr)
            return 1
        rows.append(summarize_year(store))

    hdr = f"{'year':<6}{'product':<9}{'n':>7}"
    for m in METRICS:
        hdr += f"{m:>20}"
    print(hdr)
    print("-" * len(hdr))
    for row in rows:
        year = row["store"].split("_")[-1][:4]
        for label, block in row["comparisons"].items():
            if not block:
                continue
            cells = "".join(f"{block[m]['median']:>20.4f}" for m in METRICS if m in block)
            n = str(block["ubrmsd"]["n"]) if "ubrmsd" in block else ""
            print(f"{year:<6}{label:<9}{n:>7}{cells}")

    if args.json:
        args.json.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"\nraw -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
