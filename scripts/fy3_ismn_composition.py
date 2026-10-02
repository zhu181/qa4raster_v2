"""Is the scorable set comparable year to year, or is the median moving?

Gate on any trend claim for the shape-4 campaign.

Task 84 established the principle: a median over a different mix of
networks is not the same statistic, and the summary medians are only
comparable if the mix is stable. Switching the campaign's reference
from COSMOS (1 network, 1 sensor) to full ISMN (82 networks, 180
sensors) makes that check load-bearing rather than academic, because
the network mix drifts across the 2011-2023 span: 40 networks reporting
in 2011 against 22 in 2023.

This reports, per year:
  * how many stations are scorable,
  * how many distinct networks and sensor types they belong to,
  * the share of scorable stations from networks present in *every*
    year -- the "stable core" whose median is comparable by construction,
  * Jaccard overlap of consecutive years' network sets, so a single
    large network entering or leaving is visible.

The stable-core share is the number that matters. If it stays high, a
year-to-year median trend is about the product. If it collapses, the
trend is about the sampling and the headline medians must not be
compared directly.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import zarr

ISMN = Path("F:/DATA/zarr/ismn_2010_2024.zarr")
RESULTS = Path("F:/DATA/zarr/results")
SAT = "fy3b"
METRIC = "pearson_r"


def years_with_results(sat: str) -> list[int]:
    """Years this satellite actually has result stores for.

    Derived from the filesystem rather than hardcoded: the first version
    hardcoded 2011-2018, which silently reduced FY-3D's five years to the
    single overlapping 2018 and then reported a "stable core" across
    1 year as if it were a composition check.
    """
    out = []
    for p in RESULTS.glob(f"{sat}_vs_ismn_20*.zarr"):
        try:
            out.append(int(p.stem.split("_")[-1]))
        except ValueError:
            continue
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sat", default=SAT)
    ap.add_argument("--metric", default=METRIC)
    args = ap.parse_args()

    side = json.loads((ISMN / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    ci = {c: i for i, c in enumerate(side["columns"])}
    rows = side["rows"]
    gpi_side = np.asarray([r[ci["land_pixel_id"]] for r in rows])
    network = np.asarray([r[ci["network"]] for r in rows])
    sensor = np.asarray([r[ci["sensor_type"]] for r in rows])

    per_year: dict[int, dict] = {}
    for y in years_with_results(args.sat):
        path = RESULTS / f"{args.sat}_vs_ismn_{y}.zarr"
        if not path.exists():
            continue
        g = zarr.open_group(str(path), mode="r")
        gpi = np.asarray(g["gpi"][:])
        assert np.array_equal(gpi, gpi_side), f"{path.name}: row order differs from the sidecar"
        v = np.asarray(g[f"pairwise_cmp0_{args.metric}"][:])
        ok = np.isfinite(v)
        per_year[y] = {
            "ok": ok,
            "val": v,
            "net": network[ok],
            "sen": sensor[ok],
        }

    if not per_year:
        print("no result stores found")
        return 1

    years = sorted(per_year)
    # Networks with at least one scorable station in *every* year.
    common = set(per_year[years[0]]["net"])
    for y in years[1:]:
        common &= set(per_year[y]["net"])
    print(f"reference: {ISMN.name}")
    print(f"metric:    {args.metric}")
    print(f"years:     {', '.join(str(y) for y in years)}")
    if len(years) < 3:
        print(
            f"\nWARNING: only {len(years)} year(s) of result. A 'stable core' over "
            f"1-2 years is vacuous -- every network present is trivially in "
            f"the core -- so this is a per-year report, not a composition check."
        )
    print(f"stable core: {len(common)} networks present and scorable in all {len(years)} years")
    if len(common) <= 12:
        print(f"            {', '.join(sorted(common))}")
    print()

    hdr = (
        f"{'year':<6}{'scorable':>10}{'nets':>6}{'sensors':>9}"
        f"{'core%':>8}{'med_all':>10}{'med_core':>10}"
    )
    print(hdr)
    print("-" * len(hdr))
    for y in years:
        d = per_year[y]
        n = int(d["ok"].sum())
        # Full-length mask: `d["val"]` is indexed by station, not by
        # scorable station, so the core mask has to be too.
        core = d["ok"] & np.isin(network, list(common))
        med_all = np.median(d["val"][d["ok"]])
        med_core = np.median(d["val"][core]) if core.any() else float("nan")
        print(
            f"{y:<6}{n:>10}{len(set(d['net'])):>6}{len(set(d['sen'])):>9}"
            f"{100.0 * core.sum() / max(n, 1):>7.0f}%{med_all:>10.4f}{med_core:>10.4f}"
        )

    print("\nconsecutive-year network Jaccard overlap (1.0 = identical set):")
    for a, b in zip(years, years[1:], strict=False):
        sa, sb = set(per_year[a]["net"]), set(per_year[b]["net"])
        inter = len(sa & sb)
        print(f"  {a} -> {b}  {inter}/{len(sa | sb)} = {inter / len(sa | sb):.2f}")

    print("\nsingle largest network per year, and its share of scorable stations:")
    for y in years:
        c = Counter(per_year[y]["net"])
        net, k = c.most_common(1)[0]
        print(f"  {y}  {net:<24} {k:>5} ({100.0 * k / sum(c.values()):.0f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
