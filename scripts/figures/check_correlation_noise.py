"""How much of the panel-1 correlation map is sampling noise?

`sat_pairwise_2017w01` covers 2017-01-01..07 -- seven days, chosen as a
deliberate winter week. A per-pixel Pearson r from 7 points has a
sampling standard deviation of 1/sqrt(n-3) = 0.50, so the map's spread
is dominated by how few days it saw rather than by how the products
behave. That has to be measured, not asserted, because the map reads as
a spatial data-quality signal.

Method: simulate r for bivariate normals at known true correlation over
n=7, and find which true correlation reproduces the observed quantiles.
The map's *shape* is what is being fitted, not its mean -- if one true-r
curve lines up with the observed quantiles across the whole range, the
answer is that the spread is sampling noise around that r.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

N_DAYS = 7
N_DRAWS = 400_000
QUANTILES = (1, 5, 10, 25, 50, 75, 90, 95, 99)

g = zarr.open_group(Path(r"F:\DATA\zarr\results\sat_pairwise_2017w01.zarr"), mode="r")
r_obs = np.asarray(g["pairwise_cmp0_pearson_r"][:], dtype=np.float64)
scorable = np.isfinite(np.asarray(g["pairwise_cmp0_ubrmsd"][:], dtype=np.float64))
r_obs = r_obs[scorable & np.isfinite(r_obs)]
print(f"observed per-pixel r: n = {r_obs.size:,} scorable pixels, {N_DAYS} days\n")

obs_q = np.percentile(r_obs, QUANTILES)
print("observed quantiles:")
print("  " + "  ".join(f"p{q}={v:+.3f}" for q, v in zip(QUANTILES, obs_q, strict=True)))
print(f"\n  mean {r_obs.mean():+.4f}   sd {r_obs.std():.4f}")

rng = np.random.default_rng(20261006)
z0 = rng.standard_normal((N_DRAWS, N_DAYS))

print(f"\nsimulated r at n={N_DAYS} (null sd = 1/sqrt(n-3) = {1 / np.sqrt(N_DAYS - 3):.3f}):")
print(f"  {'true r':>8}  " + "  ".join(f"p{q:02d}" for q in QUANTILES) + "   SSE vs obs")

best = None
for true_r in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
    z1 = true_r * z0 + np.sqrt(1 - true_r**2) * rng.standard_normal((N_DRAWS, N_DAYS))
    a, b = z0.std(axis=1), z1.std(axis=1)
    r_sim = ((z0 - z0.mean(1, keepdims=True)) * (z1 - z1.mean(1, keepdims=True))).sum(1) / (
        a * b * (N_DAYS - 1)
    )
    sim_q = np.percentile(r_sim, QUANTILES)
    sse = float(np.sum((sim_q - obs_q) ** 2))
    if best is None or sse < best[0]:
        best = (sse, true_r)
    print(f"  {true_r:>+8.2f}  " + "  ".join(f"{v:+.3f}" for v in sim_q) + f"   {sse:.4f}")

print(f"\nbest-fitting true correlation: r_true = {best[1]:+.2f}  (SSE {best[0]:.4f})")

print("\nWhat a longer window buys (sampling sd of r = 1/sqrt(n-3)):")
for n in (7, 30, 365, 1826):
    print(
        f"  n={n:5d} days -> sd {1 / np.sqrt(max(n - 3, 1)):.4f}"
        f"   ({'current' if n == 7 else f'{n / 7:.0f}x more data'})"
    )
