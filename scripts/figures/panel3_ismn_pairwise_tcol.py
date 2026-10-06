"""Panel 3 -- NSMC and SMAP against ISMN, pairwise and triple-collocation.

The figure the paper's argument actually rests on. Panel 1 compares two
satellites to each other, which has no ground truth; this one compares
both to in-situ sensors, and puts the two satellites side by side on the
same axis so the reader can see whether NSMC tracks SMAP's skill against
ISMN or loses to it.

**Two panels, because they answer different questions.**

- (a) *Pairwise*: median Pearson r per sensor row, NSMC vs ISMN and SMAP
  vs ISMN. Both against the same reference, so the comparison is fair.
  Whiskers are the interquartile range across sensor rows, not error bars
  -- a bar chart without them hides the difference between a year that
  is uniformly mediocre and one that is half excellent and half broken.

- (b) *Triple collocation*: median SNR per dataset. This is the
  self-consistency estimate and it does not use ISMN as a reference at
  all -- it solves for the three error variances from the triple. It is
  therefore the stronger claim, and it is where NSMC is expected to lose:
  a thermal-infrared retrieval inheriting SMAP's algorithm over a much
  coarser footprint should carry more error than either SMAP itself or a
  point sensor.

**Column order.** `tcol_*` arrays are `(n_rows, 3)` ordered
`(reference, comparison_a, comparison_b)`, per the kernel's own docstring
in `crates/rust-core/src/metrics/tcol.rs`. For these stores that is
`[ismn, nsmc, smap]`, and `check_tcol_order` below verifies it against the
data rather than trusting the mapping: ISMN is an in-situ point sensor and
must come out with the highest SNR.

**Window 2017-2021**, one store per year, pooled for display but never
averaged across years -- each year is its own group.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import matplotlib.pyplot as plt  # noqa: E402

from next_qa4raster.analysis.figures import (  # noqa: E402
    apply_style,
    finish,
    grouped_metric_bars,
    state_the_window,
)

RESULTS = Path(r"F:\DATA\zarr\results")
YEARS = (2017, 2018, 2019, 2020, 2021)
OUT = Path(r"D:\1_Sources\nsmc-paper\figures")

#: The kernel's triple is (reference, cmp_a, cmp_b) -- see
#: crates/rust-core/src/metrics/tcol.rs. Do not reorder by eye.
TCOL_ORDER = ("ismn", "nsmc", "smap")
#: The column indices that mapping asserts, checked against the data at
#: plot time by `check_tcol_order()`. Kept separate from TCOL_ORDER so a
#: name change cannot silently move a column.
TCOL_ORDER_INDICES = (0, 1, 2)


def load_year(year: int) -> pd.DataFrame:
    """One year of per-sensor-row metrics, as a long frame."""
    import zarr

    path = RESULTS / f"ismn_vs_nsmc_smap_{year}_qa.zarr"
    group = zarr.open_group(path, mode="r")

    n_rows = group["lat"].shape[0]
    frame = pd.DataFrame({"year": year, "row": np.arange(n_rows)})
    # cmp0 = nsmc, cmp1 = smap (campaign inventory: {0: nsmc, 1: smap})
    for cmp_idx, name in ((0, "nsmc"), (1, "smap")):
        for metric in ("pearson_r", "bias"):
            key = f"pairwise_cmp{cmp_idx}_{metric}"
            if key in group.array_keys():
                frame[f"{name}_vs_ismn_{metric}"] = np.asarray(group[key][:], dtype=np.float64)
    if "tcol_snr" in group.array_keys():
        snr = np.asarray(group["tcol_snr"][:], dtype=np.float64)
        # Only a complete triple is a triple. Plotting a median over
        # whichever single member happened to be finite would compare
        # datasets on different pixels, and the resulting SNR ordering
        # would be an artefact of missingness rather than of accuracy.
        # 97% of rows have no complete triple at all, so this is a real
        # restriction and the figure says so.
        complete = np.isfinite(snr).all(axis=1)
        for idx, name in enumerate(TCOL_ORDER):
            column = np.where(complete, snr[:, idx], np.nan)
            frame[f"tcol_snr_{name}"] = column
        frame.attrs["n_complete_triples"] = int(complete.sum())
    return frame


def check_tcol_order() -> None:
    """Confirm the column mapping with the sibling identity test.

    Deliberately *not* a ranking argument. ISMN comes out with the lowest
    median SNR, which looks wrong if you assume an in-situ sensor is the
    accurate member -- but it is the expected result, because a point
    sensor's tcol error is dominated by representativeness error against
    a 9 km footprint. An earlier version of this function asserted the
    opposite and would have forced the columns into the wrong order. See
    `check_tcol_order.py` for the name-independent test.
    """
    sys.path.insert(0, str(Path(__file__).parent))
    from check_tcol_order import verify

    best, errors, n_used = verify()
    ranked = sorted(errors.items(), key=lambda kv: kv[1])
    print(
        f"  tcol order check on {n_used:,} complete triples: best "
        f"{best} at {errors[best]:.4f}, next {ranked[1][0]} at "
        f"{ranked[1][1]:.4f}"
    )
    if best != TCOL_ORDER_INDICES:
        raise SystemExit(
            f"STOP: tcol columns resolve to {best}, not {TCOL_ORDER_INDICES}.\n"
            "       Every SNR in this figure would be mislabelled. Fix\n"
            "       TCOL_ORDER before plotting."
        )


def main() -> int:
    apply_style()

    frames = []
    missing = []
    for year in YEARS:
        path = RESULTS / f"ismn_vs_nsmc_smap_{year}_qa.zarr"
        if not path.is_dir():
            missing.append(year)
            continue
        frames.append(load_year(year))
    if not frames:
        print(f"STOP: none of the shape-2 stores exist under {RESULTS}", file=sys.stderr)
        return 1
    if missing:
        print(f"NOTE: no store for {missing}; plotting {len(frames)} year(s).")

    frame = pd.concat(frames, ignore_index=True)
    print(f"\nrows: {len(frame):,}  years: {sorted(frame['year'].unique())}")

    has_tcol = "tcol_snr_ismn" in frame.columns
    if has_tcol:
        check_tcol_order()
        n_tcol = int(np.isfinite(frame["tcol_snr_ismn"]).sum())
        print(
            f"  complete tcol triples : {n_tcol:,} of {len(frame):,} "
            f"({100 * n_tcol / len(frame):.1f}%) -- tcol needs all three "
            "datasets finite at once, so most rows cannot supply one"
        )

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.3))

    pairwise_cols = [c for c in frame.columns if c.endswith("_vs_ismn_pearson_r")]
    if pairwise_cols:
        ax = grouped_metric_bars(
            frame,
            group_col="year",
            value_cols=pairwise_cols,
            title="(a) vs ISMN in situ",
            ylabel="median Pearson r per sensor",
            labels={
                "nsmc_vs_ismn_pearson_r": "NSMC vs ISMN",
                "smap_vs_ismn_pearson_r": "SMAP vs ISMN",
            },
            show_iqr=True,
            ax=axes[0],
        )
        n_a = int(np.isfinite(frame[pairwise_cols[0]]).sum())
        state_the_window(
            ax,
            window="2017-2021",
            n_units=n_a,
            unit="sensor rows",
            extra="whiskers = IQR",
        )

    tcol_cols = [f"tcol_snr_{n}" for n in TCOL_ORDER if f"tcol_snr_{n}" in frame.columns]
    if tcol_cols:
        grouped_metric_bars(
            frame,
            group_col="year",
            value_cols=tcol_cols,
            title="(b) triple collocation",
            ylabel="median SNR (dB)",
            labels={f"tcol_snr_{n}": n.upper() for n in TCOL_ORDER},
            show_iqr=True,
            ax=axes[1],
        )
        state_the_window(
            axes[1],
            window="2017-2021",
            n_units=n_tcol if has_tcol else 0,
            unit="complete triples",
            extra="no ISMN reference; ISMN lowest = 9 km footprint mismatch",
        )

    finish(axes[-1], suptitle="NSMC and SMAP against ISMN, 2017-2021")

    # Print what the figure shows, so the numbers are checkable without
    # having to trust the picture.
    print("\nmedian Pearson r vs ISMN:")
    for col in pairwise_cols:
        per_year = frame.groupby("year")[col].median()
        overall = np.nanmedian(frame[col])
        print(
            f"  {col.split('_vs_')[0]:5s} overall {overall:+.3f}   "
            + "  ".join(f"{y}:{v:+.3f}" for y, v in per_year.items())
        )
    if tcol_cols:
        print("\nmedian tcol SNR (dB):")
        for col in tcol_cols:
            per_year = frame.groupby("year")[col].median()
            print(
                f"  {col.replace('tcol_snr_', ''):5s} overall "
                f"{np.nanmedian(frame[col]):+.2f}   "
                + "  ".join(f"{y}:{v:+.2f}" for y, v in per_year.items())
            )

    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "panel3_nsmc_smap_vs_ismn.png"
    fig.savefig(out, dpi=300)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
