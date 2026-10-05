"""Task 102 review, part 2: store day count vs the real source file count.

Part 1 compared the store against what `years.csv` *claimed* the source
count was. That is a consistency check, not a correctness one -- both
numbers came from the same converter run. This counts the actual `.img`
files on disk, which is the thing the acceptance criterion names.
"""

from pathlib import Path

import zarr

ROOT = Path(r"F:\DATA\数据集")
STORE_DIR = Path(r"F:\DATA\zarr")


def main() -> int:
    if not ROOT.exists():
        print(f"  source root missing: {ROOT}")
        return 1

    print(f"{'year':6s} {'source .img':>11s} {'store T':>8s}  verdict")
    print("-" * 46)
    bad = []
    for year in range(2010, 2025):
        d = ROOT / str(year)
        if not d.is_dir():
            print(f"{year:<6d} {'(no dir)':>11s} {'-':>8s}  SKIP")
            continue
        n_src = sum(1 for _ in d.glob("*.img"))
        p = STORE_DIR / f"nsmc_{year}.zarr"
        if not p.exists():
            print(f"{year:<6d} {n_src:>11d} {'-':>8s}  NO STORE")
            bad.append(year)
            continue
        g = zarr.open_group(p, mode="r")
        try:
            t = int(g["time"].shape[0])
        finally:
            g.store.close()
        ok = t == n_src
        if not ok:
            bad.append(year)
        print(f"{year:<6d} {n_src:>11d} {t:>8d}  {'ok' if ok else 'MISMATCH'}")

    print(f"\n{len(bad)} mismatch(es): {bad if bad else 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
