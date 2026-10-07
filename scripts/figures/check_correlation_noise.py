"""How much of a satellite-vs-satellite correlation map is sampling noise?

The default store is `sat_pairwise_2017_seasonal_jan`, covering
2017-01-01..07 -- seven days, chosen as a deliberate winter week. A
per-pixel Pearson r from 7 points has a sampling standard deviation of
1/sqrt(n-3) = 0.50, so the map's spread is dominated by how few days it
saw rather than by how the products behave. That has to be measured, not
asserted, because the map reads as a spatial data-quality signal.

**The default is not `sat_pairwise_2017w01`, and that is a correction.**
That store was used here for weeks under the belief that its
`pairwise_cmp0_*` was NSMC vs SMAP. It is not: the config
`examples/from_F_DATA/validate_sat_pairwise_2017w01.json` lists fy3c
first and smap second, so cmp0 is NSMC vs FY-3C and cmp1 is NSMC vs
SMAP. Every number this script previously reported for the "7-day
NSMC-vs-SMAP" case -- including the 0.92x noise ratio and the +0.350
median -- was NSMC vs FY-3C. The NSMC-vs-SMAP case is a different store
and a different result.

Method: simulate r for bivariate normals at known true correlation over
the same n, and find which true correlation reproduces the observed
quantiles. The map's *shape* is what is fitted, not its mean -- if one
true-r curve lines up with the observed quantiles across the whole range,
the spread is sampling noise around that r.

Re-run the same test on the full-year runs with:

    python scripts/figures/check_correlation_noise.py \
        --store sat_pairwise_2017_qa --days 365
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path(r"F:\DATA\zarr\results")
N_DRAWS = 400_000
QUANTILES = (1, 5, 10, 25, 50, 75, 90, 95, 99)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--store",
        default="sat_pairwise_2017_seasonal_jan",
        help="store stem under F:/DATA/zarr/results; the default is "
        "NSMC vs SMAP over 2017-01-01..07, NOT sat_pairwise_2017w01 "
        "whose cmp0 is NSMC vs FY-3C",
    )
    ap.add_argument("--days", type=int, default=7, help="days in the window the store covers")
    ap.add_argument(
        "--true-r", type=float, nargs="*", default=[0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    )
    args = ap.parse_args()

    g = zarr.open_group(RESULTS / f"{args.store}.zarr", mode="r")
    r_all = np.asarray(g["pairwise_cmp0_pearson_r"][:], dtype=np.float64)
    ubrmsd = np.asarray(g["pairwise_cmp0_ubrmsd"][:], dtype=np.float64)
    # Same scorable rule as panel 1: uRMSD must be defined, which is what
    # excludes the one-pair pixels whose correlation does not exist.
    scorable = np.isfinite(ubrmsd)
    n_land = int(scorable.sum())
    r_obs = r_all[scorable & np.isfinite(r_all)]
    print(f"store : {args.store}   window: {args.days} days")
    print(
        f"scorable pixels: {r_obs.size:,} of {n_land:,} "
        f"({100 * r_obs.size / max(n_land, 1):.1f}%)\n"
    )

    obs_q = np.percentile(r_obs, QUANTILES)
    print("observed quantiles:")
    print("  " + "  ".join(f"p{q}={v:+.3f}" for q, v in zip(QUANTILES, obs_q, strict=True)))
    print(f"\n  mean {r_obs.mean():+.4f}   sd {r_obs.std():.4f}")

    null_sd = 1 / np.sqrt(max(args.days - 3, 1))
    rng = np.random.default_rng(20261006)
    z0 = rng.standard_normal((N_DRAWS, args.days))

    print(f"\nsimulated r at n={args.days} (null sd = 1/sqrt(n-3) = {null_sd:.3f}):")
    print(f"  {'true r':>8}  " + "  ".join(f"p{q:02d}" for q in QUANTILES) + "   SSE vs obs")

    best = None
    for true_r in args.true_r:
        z1 = true_r * z0 + np.sqrt(max(1 - true_r**2, 0.0)) * rng.standard_normal(
            (N_DRAWS, args.days)
        )
        a, b = z0.std(axis=1), z1.std(axis=1)
        r_sim = ((z0 - z0.mean(1, keepdims=True)) * (z1 - z1.mean(1, keepdims=True))).sum(1) / (
            a * b * (args.days - 1)
        )
        sim_q = np.percentile(r_sim, QUANTILES)
        sse = float(np.sum((sim_q - obs_q) ** 2))
        if best is None or sse < best[0]:
            best = (sse, true_r)
        print(f"  {true_r:>+8.2f}  " + "  ".join(f"{v:+.3f}" for v in sim_q) + f"   {sse:.4f}")

    # The spread is sampling noise only when the observed dispersion is
    # about what 1/sqrt(n-3) alone would produce. Wider than that means
    # the true correlation genuinely varies from pixel to pixel -- which
    # is the *good* outcome at long windows and is exactly what makes the
    # map interpretable. Comparing the absolute standard deviations
    # instead of their ratio got this backwards at first.
    ratio = r_obs.std() / null_sd
    if ratio < 1.5:
        spread = "sampling noise — the map's texture is not real structure"
    elif ratio < 2.5:
        spread = "partly noise, partly real structure"
    else:
        spread = "real spatial structure — noise is no longer the story"
    print(f"\nbest-fitting single true correlation: r_true = {best[1]:+.2f}  (SSE {best[0]:.4f})")
    print(f"observed sd {r_obs.std():.4f} / null sd {null_sd:.4f} = {ratio:.2f}x")
    print(f"  -> {spread}")
    if ratio >= 2.5 and best[0] > 0.05:
        print(
            "  -> no single true correlation explains the quantiles, which is\n"
            "     itself the evidence that r_true varies across the globe."
        )

    print("\nsampling sd of r = 1/sqrt(n-3), for reference:")
    for n in (7, 30, 365, 1826):
        print(f"  n={n:5d} days -> sd {1 / np.sqrt(max(n - 3, 1)):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
