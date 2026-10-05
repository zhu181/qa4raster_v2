"""Task 121 review: were the four mid-series gap years actually filled?

The acceptance criteria are all unticked. This checks the disk, which
is the only thing that decides it. The four in-scope years and their
expected day counts (from the task's own table):

    FY-3D 2021  363/365   missing 20211117-18
    FY-3C 2015  324/365   missing May 31 - Jul 10 (41 contiguous)
    FY-3C 2018  358/365   missing Mar 25-31 (7 contiguous)
    NSMC  2024  363/365   archive spans the year
"""

from pathlib import Path

import zarr

ZARR = Path(r"F:\DATA\zarr")
EXPECTED = {
    "fy3d_mwri_2021.zarr": 363,
    "fy3c_mwri_2015.zarr": 324,
    "fy3c_mwri_2018.zarr": 358,
    "nsmc_2024.zarr": 363,
}


def days(p: Path) -> int | None:
    if not p.exists():
        return None
    g = zarr.open_group(p, mode="r")
    try:
        return int(g["time"].shape[0])
    finally:
        g.store.close()


def main() -> int:
    print(f"{'store':26s} {'expect':>7s} {'got':>6s}  verdict")
    print("-" * 54)
    for name, want in EXPECTED.items():
        got = days(ZARR / name)
        if got is None:
            verdict = "NOT CONVERTED"
        elif got == want:
            verdict = "ok"
        else:
            verdict = f"day count {got} != {want}"
        print(f"{name:26s} {want:>7d} {str(got):>6s}  {verdict}")

    print("\nvalidated results present?")
    res = ZARR / "results"
    for stem in ("fy3d_vs_ismn_2021", "fy3c_vs_ismn_2015",
                 "fy3c_vs_ismn_2018", "nsmc_vs_ismn_2024"):
        hit = (res / f"{stem}.zarr").exists()
        print(f"  {stem:22s} {'yes' if hit else 'NO'}")

    print("\nfull FY-3 year inventory:")
    for sat in ("fy3b", "fy3c", "fy3d"):
        yrs = sorted(
            p.name for p in ZARR.glob(f"{sat}_mwri_*.zarr") if "q" not in p.name
            and "_w" not in p.name and "_s" not in p.name
        )
        print(f"  {sat}: {len(yrs)} stores")
        for y in yrs:
            n = days(ZARR / y)
            flag = "" if n and 360 <= n <= 366 else "  <-- partial/edge"
            print(f"      {y:26s} {n}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
