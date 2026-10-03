"""Campaign summary for shape 4: FY-3B / FY-3C / FY-3D against full ISMN.

Task 86 / 88. One table per satellite-year, then the three satellites
against each other, then the per-sensor breakdown -- which, unlike the
COSMOS case in Task 85, is informative here because full ISMN carries
180 sensor types rather than one.

Two guards run on every table this prints:

* **Station identity is asserted, not assumed.** A result store's
  ``gpi`` is a ``land_pixel_id``, and the correct join depends on
  whether the arrays came from the same store (see Task 85).
* **The composition gate is printed alongside the medians.** Networks
  reporting fall from 43 in 2018 to 22 in 2023 and SNOTEL's share
  rises from 19% to 29%, so a raw median trend across that span is not
  automatically a statement about the product. ``med_core`` -- the
  median over networks scorable in *every* year shown -- is the
  comparable one.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import zarr
from fy3_coverage import tag

ISMN = Path("F:/DATA/zarr/ismn_2010_2024.zarr")
RESULTS = Path("F:/DATA/zarr/results")
METRICS = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]
SATS = {"b": "FY-3B", "c": "FY-3C", "d": "FY-3D"}


def load_side() -> dict:
    side = json.loads((ISMN / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    ci = {c: i for i, c in enumerate(side["columns"])}
    rows = side["rows"]
    return {
        "gpi": np.asarray([r[ci["land_pixel_id"]] for r in rows]),
        "network": np.asarray([r[ci["network"]] for r in rows]),
        "sensor": np.asarray([r[ci["sensor_type"]] for r in rows]),
        "station": np.asarray([r[ci["station_id"]] for r in rows]),
    }


def load(sat: str, year: int, side_gpi: np.ndarray) -> dict | None:
    path = RESULTS / f"fy3{sat}_vs_ismn_{year}.zarr"
    if not path.exists():
        return None
    g = zarr.open_group(str(path), mode="r")
    gpi = np.asarray(g["gpi"][:])
    assert np.array_equal(gpi, side_gpi), (
        f"{path.name}: row order differs from the sidecar; positional join unsafe"
    )
    vals = {m: np.asarray(g[f"pairwise_cmp0_{m}"][:]) for m in METRICS}
    ok = np.isfinite(np.vstack(list(vals.values()))).any(axis=0)
    return {"ok": ok, "gpi": gpi, **vals}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sats", default="b,c,d")
    ap.add_argument("--sensors", type=int, default=15, help="top N sensors to list")
    args = ap.parse_args()

    side = load_side()
    data: dict[str, dict[int, dict]] = {}
    for s in args.sats.split(","):
        s = s.strip().lower()
        if not s:
            continue
        ys = sorted(int(p.stem.split("_")[-1]) for p in RESULTS.glob(f"fy3{s}_vs_ismn_20*.zarr"))
        per = {y: d for y in ys if (d := load(s, y, side["gpi"])) is not None}
        if per:
            data[s] = per

    if not data:
        print("no result stores found")
        return 1

    # ---- per satellite-year, with the composition gate ----------------
    for s, per in data.items():
        years = sorted(per)
        net = side["network"]
        common = set(net[per[years[0]]["ok"]])
        for y in years[1:]:
            common &= set(net[per[y]["ok"]])
        common_arr = np.isin(net, list(common)) if common else np.zeros(len(net), bool)

        print(f"\n=== {SATS[s]} vs full ISMN, {years[0]}-{years[-1]} ===")
        print(f"stable core: {len(common)} networks scorable in all {len(years)} years")
        hdr = (
            f"{'year':<6}{'scorable':>10}{'nets':>6}{'sensors':>9}{'core%':>7}"
            + "".join(f"{m:>12}" for m in METRICS)
            + f"{'med_core':>10}"
        )
        print(hdr)
        print("-" * len(hdr))
        for y in years:
            d = per[y]
            ok = d["ok"]
            cells = ""
            for m in METRICS:
                v = d[m][ok]
                v = v[np.isfinite(v)]
                cells += f"{np.median(v):>12.4f}" if v.size else f"{'--':>12}"
            # `ok` means *some* metric is finite. pearson_r specifically
            # can still be NaN (a pair with no temporal variation has
            # spearman but not pearson), so the core median for
            # pearson_r has to require pearson_r itself to be finite or
            # it silently becomes a median of NaN.
            core = ok & common_arr & np.isfinite(d["pearson_r"])
            mc = np.median(d["pearson_r"][core]) if core.any() else float("nan")
            print(
                f"{y:<6}{int(ok.sum()):>10}{len(set(net[ok])):>6}"
                f"{len(set(side['sensor'][ok])):>9}"
                f"{100.0 * (ok & common_arr).sum() / max(int(ok.sum()), 1):>6.0f}%"
                + cells
                + f"{mc:>10.4f}"
                + f"  {tag(s, y)}"
            )
        print(
            "\n  cov = calendar days with data / days in year"
            "  (''=full, '~'=gap year, '!'=archive edge)"
        )
        print(
            "  Only '' rows are comparable: a gap year scores from fewer"
            "\n  days, so its medians are not the same measurement."
        )
        print(
            "\n  core% is the share of scorable stations from the stable core;"
            "\n  med_core is the pearson_r median over that core. Prefer it for"
            "\n  any year-to-year reading: the full median moves with the mix."
        )

    # ---- per-sensor, the breakdown COSMOS could not give ---------------
    print(f"\n{'=' * 78}\nPER-SENSOR MEDIAN pearson_r (top {args.sensors} by station count)")
    print("Full ISMN carries 180 sensor types, so unlike the COSMOS case this")
    print("breakdown has content. Sensor names are as-recorded in ISMN.\n")
    counts: Counter = Counter()
    for per in data.values():
        for d in per.values():
            counts.update(side["sensor"][d["ok"]])
    top = [k for k, _ in counts.most_common(args.sensors)]

    cols = [(s, sorted(per)) for s, per in data.items()]
    labels = [f"{SATS[s][-1]}-{ys[0] % 100:02d}" for s, ys in cols]
    print(f"{'sensor':<34}{'n':>5}  " + "".join(f"{lb:>7}" for lb in labels))
    print("-" * (39 + 7 * len(cols)))
    for sensor in top:
        n = 0
        cells = ""
        for s, years in cols:
            for y in years:
                d = data[s][y]
                m = d["ok"] & (side["sensor"] == sensor)
                v = d["pearson_r"][m]
                v = v[np.isfinite(v)]
                if v.size:
                    n += v.size
                cells += f"{np.median(v):>7.3f}" if v.size else f"{'--':>7}"
        print(f"{str(sensor)[:34]:<34}{n:>5}  {cells}")
    print(
        "\n  n is the total station-years across the row; a year with no"
        " scorable\n  station for that sensor shows '--'."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
