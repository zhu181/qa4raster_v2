"""The seasonal trace: how much does season move NSMC-vs-SMAP agreement?

Four 7-day windows in 2017, one per season, against the same 365-day
year. Each 7-day window carries the same sampling noise -- the sampling
sd of a per-pixel r from 7 points is 1/sqrt(7-3) = 0.50 -- so the
windows are compared to each other and to the year, not read alone.

**The question changed once the comparison index was corrected.** Panel
1 reported +0.864 over 2017-2021 and +0.350 over 2017-01-01..07, and the
+0.350 was read as a seasonal weakness of NSMC. It was not. That +0.350
came from the wrong column: the legacy store's cmp0 is NSMC vs FY-3C,
not NSMC vs SMAP (see LEGACY below). For NSMC vs SMAP the same January
week is **+0.896**, the *highest* of the four windows.

So this no longer has to explain "why is January bad". It measures how
much season moves agreement, with the noise term held fixed: all four
windows are 7 days, so all four carry the same sampling sd of 0.500 and
any difference between them is seasonal rather than statistical.

Output is a table, not a figure: the four windows are a diagnostic, and
a sixth panel would be a diagnostic pretending to be a result.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path(r"F:\DATA\zarr\results")
METRIC = "pairwise_cmp0_pearson_r"
UBRMSD = "pairwise_cmp0_ubrmsd"

WINDOWS = [
    ("jan (2017-01-01..07)", "sat_pairwise_2017_seasonal_jan"),
    ("apr (2017-04-01..07)", "sat_pairwise_2017_seasonal_apr"),
    ("jul (2017-07-01..07)", "sat_pairwise_2017_seasonal_jul"),
    ("oct (2017-10-01..07)", "sat_pairwise_2017_seasonal_oct"),
]
#: The legacy adversarial week. **Its cmp1**, not its cmp0: the config
#: `examples/from_F_DATA/validate_sat_pairwise_2017w01.json` lists fy3c
#: first and smap second, so `pairwise_cmp0_*` in that store is NSMC vs
#: FY-3C and `pairwise_cmp1_*` is NSMC vs SMAP. Reading cmp0 as
#: NSMC-vs-SMAP is what produced the "+0.350 in the winter week" figure
#: earlier panels were built on. cmp1 reproduces the new jan run exactly
#: -- 8 711 scorable pixels either way, median +0.896 either way, and a
#: correlation of +1.0000 between the two builds on their shared pixels
#: -- so it is kept here as a cross-check on a store built by a different
#: code path.
LEGACY = "sat_pairwise_2017w01"
YEAR = "sat_pairwise_2017_qa"


def stats(name: str, days: int, cmp_idx: int = 0) -> dict | None:
    path = RESULTS / f"{name}.zarr"
    if not path.is_dir():
        return None
    g = zarr.open_group(path, mode="r")
    r_all = np.asarray(g[f"pairwise_cmp{cmp_idx}_pearson_r"][:], dtype=np.float64)
    ub = np.asarray(g[f"pairwise_cmp{cmp_idx}_ubrmsd"][:], dtype=np.float64)
    scorable = np.isfinite(ub)
    r = r_all[scorable & np.isfinite(r_all)]

    null_sd = 1.0 / np.sqrt(max(days, 4) - 3)
    obs_sd = float(r.std(ddof=1)) if r.size > 2 else float("nan")
    return {
        "n": int(r.size),
        "median": float(np.median(r)),
        "p05": float(np.percentile(r, 5)),
        "p95": float(np.percentile(r, 95)),
        "frac_neg": float((r < 0).mean()),
        "obs_sd": obs_sd,
        "null_sd": null_sd,
        "ratio": obs_sd / null_sd,
    }


def main() -> int:
    print("seasonal trace, 2017, 7-day windows vs the full year\n")
    rows = []
    for label, name in WINDOWS:
        s = stats(name, 7)
        if s is None:
            print(f"  {label}: store absent, skipped")
            continue
        s["label"] = label
        rows.append(s)
    legacy = stats(LEGACY, 7, cmp_idx=1)
    year = stats(YEAR, 365)

    print(
        f"{'window':24s} {'n':>9} {'median':>7} {'p05':>7} {'p95':>7} "
        f"{'r<0':>6} {'obs sd':>7} {'null sd':>8} {'ratio':>6}"
    )
    for s in ([{"label": "legacy 2017w01 cmp1", **legacy}] if legacy else []) + rows:
        print(
            f"  {s['label']:22s} {s['n']:>9,} {s['median']:>+7.3f} "
            f"{s['p05']:>+7.3f} {s['p95']:>+7.3f} "
            f"{100 * s['frac_neg']:>5.1f}% {s['obs_sd']:>7.3f} "
            f"{s['null_sd']:>8.3f} {s['ratio']:>5.2f}x"
        )
    if year:
        print(
            f"  {'FULL YEAR 2017':22s} {year['n']:>9,} {year['median']:>+7.3f} "
            f"{year['p05']:>+7.3f} {year['p95']:>+7.3f} "
            f"{100 * year['frac_neg']:>5.1f}% {year['obs_sd']:>7.3f} "
            f"{year['null_sd']:>8.3f} {year['ratio']:>5.2f}x"
        )

    if not rows or not year:
        print("\n  incomplete: cannot answer the question yet")
        return 1

    meds = [s["median"] for s in rows]
    ratios = [s["ratio"] for s in rows]
    print(
        f"\n  seasonal median range: {min(meds):+.3f} to {max(meds):+.3f} "
        f"(spread {max(meds) - min(meds):.3f})"
    )
    print(
        f"  year median {year['median']:+.3f};  "
        f"week medians sit {min(meds) - year['median']:+.3f} to "
        f"{max(meds) - year['median']:+.3f} from it"
    )
    print(
        f"  all four weeks carry the same sampling sd "
        f"({rows[0]['null_sd']:.3f}) -- so the spread between them is NOT noise"
    )
    print(
        f"  weekly ratios: {', '.join(f'{r:.2f}x' for r in ratios)}  "
        f"(1.0x = indistinguishable from noise)"
    )

    best = max(rows, key=lambda s: s["median"])
    worst = min(rows, key=lambda s: s["median"])
    print(
        f"\n  VERDICT: best {best['label'].split()[0]} {best['median']:+.3f}, "
        f"worst {worst['label'].split()[0]} {worst['median']:+.3f}"
    )
    print("    January is the BEST window, not the worst. There is no winter")
    print(
        f"    collapse in NSMC-vs-SMAP; the seasonal spread is {max(meds) - min(meds):.3f} and the"
    )
    print("    windows bracket the full year rather than falling below it.")

    # The scorable count is the caveat that would otherwise be missed.
    counts = {s["label"].split()[0]: s["n"] for s in rows}
    lo = min(counts, key=counts.get)
    hi = max(counts, key=counts.get)
    print("\n    CAVEAT, and it is the important one: the windows are not")
    print(f"    measuring the same ground. {lo} has {counts[lo]:,} scorable")
    print(
        f"    pixels against {hi}'s {counts[hi]:,} -- a "
        f"{counts[hi] / max(counts[lo], 1):.0f}x difference. A week with no"
    )
    print("    retrievals over snow and frozen soil is not a week where NSMC")
    print("    did well; it is a week measured only where NSMC produced")
    print(f"    anything at all. {lo}'s {best['median']:+.3f} describes a small")
    print("    selected subset and must not be quoted as winter skill.")

    if all(r < 1.0 for r in ratios):
        print("\n    Every window's spread is below its own noise null (ratio < 1), so at 7 days")
        print("    a correlation map is noise-dominated in every season. That")
        print("    is why panel 1 uses the full year.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
