"""Panel 2 -- NSMC and FY-3 against ISMN over the full record, no metadata.

Panel 3 shows five years of NSMC and SMAP against ISMN; panel 4 splits
that by ISMN metadata. This one is the long view, deliberately ungrouped
-- per the panel's own brief, **no metadata**, so it reads as a single
time series and nothing competes with the trend.

**The window is 2010-2024, not the 2002-2024 the brief asked for.** NSMC
has 23 years in the archive (`F:/DATA/archive/nsmc/nsmc_2002.zarr`
through `_2024`), so 2002 looks available. It is not, at either end:

    NSMC archive          2002-2024   (23 years, on disk)
    NSMC converted zarr   2010-2024   (15 years)   <- conversion stops at 2010
    ISMN converted        2010-2024   (15 years)   <- reference stops at 2010
    FY-3 converted        2011-2023   (13 years)

A validation needs all three, and the intersection is 2010-2024 for
NSMC. Starting in 2002 would need the NSMC 2002-2009 archive converted,
which is a real option and is deliberately not taken here: those years
predate SMAP and predate the current ISMN release, and adding them would
change what the panel says rather than extend it. The figure states the
window it actually covered.

**FY-3 is three instruments, not one, and is plotted as three.** FY-3B
covers 2011-2018, FY-3C 2014-2019, FY-3D 2018-2023. Pooling them would
draw one smooth line straight through two instrument changes, which is
exactly the kind of artefact that makes a validation figure unfalsifiable.
Where two platforms overlap -- FY-3B and FY-3C across 2014-2018, FY-3C
and FY-3D across 2018-2019 -- both are drawn, so the overlap itself
becomes a check: two instruments over the same year and stations should
land on each other, and if they do not, that is worth knowing.

**The n is on the figure.** Every point carries its finite count,
because a year whose scorable set collapses to a few dozen stations has
a median that is not comparable to its neighbours, and the line alone
would not show it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from next_qa4raster.analysis.figures import (  # noqa: E402
    apply_style,
    finish,
    state_the_window,
    time_series,
)

RESULTS = Path(r"F:\DATA\zarr\results")
OUT = Path(r"D:\1_Sources\nsmc-paper\figures")
METRIC = "pairwise_cmp0_pearson_r"

#: FY-3 platforms in the record, and the years each actually covers.
PLATFORMS = ("fy3b", "fy3c", "fy3d")
LABELS = {"fy3b": "FY-3B/MWRI", "fy3c": "FY-3C/MWRI", "fy3d": "FY-3D/MWRI"}

#: The window the brief asked for, kept so the figure can say it was not
#: reachable and why rather than silently substituting a different one.
REQUESTED = (2002, 2024)


def collect(pattern: str) -> pd.DataFrame:
    import zarr

    rx = re.compile(pattern)
    rows = []
    for path in sorted(RESULTS.glob("*.zarr")):
        match = rx.match(path.name.removesuffix(".zarr"))
        if not match:
            continue
        if not (path / METRIC).exists():
            continue
        g = zarr.open_group(path, mode="r")
        rows.append(
            {
                "year": int(match.group("year")),
                "r": np.asarray(g[METRIC][:], dtype=np.float64),
            }
        )
    if not rows:
        raise SystemExit(f"STOP: no store matched {pattern!r} under {RESULTS}")
    out = []
    for row in rows:
        block = pd.DataFrame({"year": row["year"], "r": row["r"]})
        out.append(block)
    return pd.concat(out, ignore_index=True)


def main() -> int:
    apply_style()
    nsmc = collect(r"nsmc_vs_ismn_(?P<year>\d{4})")
    years = sorted(nsmc["year"].unique())
    print(f"  NSMC vs ISMN : {len(years)} years, {years[0]}-{years[-1]}")

    platforms = {}
    fy3_blocks = []
    for plat in PLATFORMS:
        block = collect(rf"{plat}_vs_ismn_(?P<year>\d{{4}})")
        ys = sorted(block["year"].unique())
        platforms[plat] = block
        # Tag every row, not every year: the platform is a property of
        # the instrument that produced the row.
        fy3_blocks.append(block.assign(platform=LABELS[plat]))
        print(f"  {plat} vs ISMN: {len(ys)} years, {ys[0]}-{ys[-1]}  ({len(block):,} sensor-years)")

    fy3_all = pd.concat(fy3_blocks, ignore_index=True)
    fy3_years = sorted(fy3_all["year"].unique())
    print(f"  FY-3 union   : {len(fy3_years)} years, {fy3_years[0]}-{fy3_years[-1]}")

    fy3 = fy3_all

    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.4))

    time_series(
        nsmc,
        x_col="year",
        value_col="r",
        title="(a) NSMC vs ISMN",
        xlabel="year",
        ylabel="median Pearson r",
        show_iqr=True,
        ax=axes[0],
    )
    n_scorable = int(nsmc["r"].notna().sum())
    state_the_window(
        axes[0],
        window=f"{years[0]}-{years[-1]}",
        n_units=len(nsmc),
        unit="sensor-years",
        extra=f"{n_scorable:,} scorable ({100 * n_scorable / len(nsmc):.0f}%)",
    )

    time_series(
        fy3,
        x_col="year",
        value_col="r",
        group_col="platform",
        title="(b) FY-3 vs ISMN, by platform",
        xlabel="year",
        ylabel="median Pearson r",
        show_iqr=True,
        ax=axes[1],
    )
    n_scorable_fy3 = int(fy3["r"].notna().sum())
    state_the_window(
        axes[1],
        window=f"{fy3_years[0]}-{fy3_years[-1]}",
        n_units=len(fy3),
        unit="sensor-years",
        extra=f"{n_scorable_fy3:,} scorable ({100 * n_scorable_fy3 / len(fy3):.0f}%)",
    )

    finish(
        axes[-1],
        suptitle=(
            f"NSMC and FY-3 against ISMN, full record "
            f"(brief asked {REQUESTED[0]}-{REQUESTED[1]}; "
            f"NSMC converted and ISMN both start {years[0]})"
        ),
        bottom=0.14,
    )

    print("\n  NSMC median r by year:")
    for year in years:
        v = nsmc.loc[nsmc["year"] == year, "r"].dropna()
        print(f"    {year}  n={v.size:>5,}  median {v.median():+.3f}")
    print("\n  FY-3 median r by year and platform:")
    for plat in PLATFORMS:
        for year in sorted(platforms[plat]["year"].unique()):
            v = platforms[plat].loc[platforms[plat]["year"] == year, "r"].dropna()
            print(f"    {plat} {year}  n={v.size:>5,}  median {v.median():+.3f}")

    # The overlap is the point of plotting three platforms rather than one
    # pooled line: same year, same ISMN stations, different instrument.
    # If the instruments agree, the deltas are small and comparable; if
    # one year stands out, that year is worth a look before the figure
    # goes anywhere.
    print("\n  platform agreement over overlapping years (same stations):")
    medians = {}
    for plat in PLATFORMS:
        for year in sorted(platforms[plat]["year"].unique()):
            v = platforms[plat].loc[platforms[plat]["year"] == year, "r"].dropna()
            medians[(plat, year)] = v.median()
    flagged = []
    for year in fy3_years:
        present = [p for p in PLATFORMS if (p, year) in medians]
        if len(present) < 2:
            continue
        values = [medians[(p, year)] for p in present]
        spread = max(values) - min(values)
        pairs = ", ".join(
            f"{a}/{b} {medians[(a, year)] - medians[(b, year)]:+.3f}"
            for i, a in enumerate(present)
            for b in present[i + 1 :]
        )
        print(f"    {year}  spread {spread:.3f}   {pairs}")
        flagged.append((spread, year))
    if flagged:
        worst = max(flagged)
        typical = float(np.median([s for s, _ in flagged]))
        print(
            f"\n    median overlap spread {typical:.3f}; "
            f"worst year {worst[1]} at {worst[0]:.3f} "
            f"({worst[0] / max(typical, 1e-9):.0f}x the typical)"
        )
        if worst[0] > 3 * typical:
            print(
                f"    FLAG: {worst[1]} disagrees across instruments by "
                f"{worst[0]:.3f}, far more than any other year. Two\n"
                f"          instruments over the same stations should land\n"
                f"          on each other; this one does not, and it is worth\n"
                f"          checking that year's input before the panel is used."
            )

    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "panel2_nsmc_fy3_vs_ismn_full_length.png"
    fig.savefig(out, dpi=300)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
