"""FY-3B vs FY-3C vs FY-3D against each other, at identical stations.

Shape ④. The per-year tables say how each satellite scores against
ISMN. They do not say whether FY-3B and FY-3C are measuring the same
thing, which is the question that matters if one of them is going to be
used where the other already is.

The advantage of the shared reference is that FY-3B and FY-3C ran
against the *same* ``ismn_2010_2024.zarr``, so for the years they
overlap the scorable sets are the same 2794 / 2993 / 2949 stations and
the comparison is like-for-like with no re-weighting. That identity is
verified here rather than assumed, because it is the whole basis of the
comparison.

Metrics are compared as *paired* differences (per station, then
median), not as a difference of medians. A difference of medians can
come from a different station mix even when every station agrees; the
paired difference cannot.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path("F:/DATA/zarr/results")
METRICS = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]


def load(sat: str, year: int) -> dict | None:
    path = RESULTS / f"fy3{sat}_vs_ismn_{year}.zarr"
    if not path.exists():
        return None
    g = zarr.open_group(str(path), mode="r")
    return {
        "gpi": np.asarray(g["gpi"][:]),
        **{m: np.asarray(g[f"pairwise_cmp0_{m}"][:]) for m in METRICS},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", default="b:c,c:d,b:d")
    args = ap.parse_args()

    for pair in args.pairs.split(","):
        a, b = pair.split(":")
        print(f"\n=== FY-3{a.upper()} vs FY-3{b.upper()} ===")
        years = sorted(
            {int(p.stem.split("_")[-1]) for p in RESULTS.glob(f"fy3{a}_vs_ismn_20*.zarr")}
            & {int(p.stem.split("_")[-1]) for p in RESULTS.glob(f"fy3{b}_vs_ismn_20*.zarr")}
        )
        if not years:
            print("  no shared years yet")
            continue

        hdr = f"{'year':<6}{'same px':>9}{'both ok':>9}  " + "".join(f"{m:>13}" for m in METRICS)
        print(hdr)
        print("-" * len(hdr))
        for y in years:
            da, db = load(a, y), load(b, y)
            if da is None or db is None:
                print(f"{y:<6}  missing store")
                continue
            same = np.array_equal(da["gpi"], db["gpi"])
            if not same:
                print(f"{y:<6}  WARNING: gpi arrays differ; not a like-for-like join")
                continue
            cells = ""
            n_both = 0
            for m in METRICS:
                fa, fb = da[m], db[m]
                both = np.isfinite(fa) & np.isfinite(fb)
                if m == METRICS[0]:
                    n_both = int(both.sum())
                d = fb[both] - fa[both]
                cells += f"{np.median(d):>+13.4f}" if d.size else f"{'--':>13}"
            print(f"{y:<6}{da['gpi'].size:>9}{n_both:>9}  {cells}")

        print(
            f"  paired median ({b} minus {a}) over stations scorable in both;"
            " identical station sets verified by gpi"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
