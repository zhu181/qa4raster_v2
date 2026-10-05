"""Task 102 review: does each NSMC store's day count match its source?

The open acceptance criterion is "each store's day count matches the
source `.img` count for that year ... rather than pad". `years.csv`
records what the *converter* believed the source count was; the store
records what it actually wrote. Comparing them is the check.
"""

import csv
from pathlib import Path

import zarr

STORE_DIR = Path(r"F:\DATA\zarr")
CSV = Path(r"D:\1_Sources\next_qa4raster\presets\convert\nsmc\years.csv")
SOURCE_ROOT = Path(r"F:\DATA\nsmc")


def store_days(year: int) -> int | None:
    p = STORE_DIR / f"nsmc_{year}.zarr"
    if not p.exists():
        return None
    g = zarr.open_group(p, mode="r")
    try:
        return int(g["time"].shape[0])
    finally:
        g.store.close()


def source_days(year: int) -> int | None:
    """Count source rasters for the year, if the archive is reachable."""
    if not SOURCE_ROOT.exists():
        return None
    hits = [
        f
        for f in SOURCE_ROOT.rglob("*")
        if f.is_file() and str(year) in f.name and f.suffix.lower() in {".img", ".hdf", ".h5"}
    ]
    return len(hits) or None


def main() -> int:
    rows = list(csv.DictReader(CSV.open(encoding="utf-8")))
    by_year: dict[int, list[dict]] = {}
    for r in rows:
        by_year.setdefault(int(r["year"]), []).append(r)

    print(f"{'year':6s} {'csv last':>9s} {'store T':>8s} {'source':>7s}  verdict")
    print("-" * 52)
    bad = []
    for year in range(2010, 2025):
        t = store_days(year)
        recs = by_year.get(year)
        last = int(recs[-1]["source_days"]) if recs else None
        src = source_days(year)
        if t is None:
            verdict = "NO STORE"
            bad.append((year, verdict))
        elif last is None:
            verdict = "not in years.csv"
            bad.append((year, verdict))
        elif t != last:
            verdict = f"MISMATCH (store {t} != csv {last})"
            bad.append((year, verdict))
        elif src is not None and t != src:
            verdict = f"MISMATCH vs source ({t} != {src})"
            bad.append((year, verdict))
        else:
            verdict = "ok"
        shown_src = src if src is not None else "-"
        print(f"{year:<6d} {str(last):>9s} {str(t):>8s} {str(shown_src):>7s}  {verdict}")

    print()
    for r in rows:
        if r["exit"] != "0":
            print(f"  non-zero exit in years.csv: {r['year']} exit={r['exit']} "
                  f"wall={r['wall_s']}s at {r['at']}")
    print(f"\n{len(bad)} year(s) needing attention")
    for y, v in bad:
        print(f"  {y}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
