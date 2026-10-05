"""Where do the SMAP QA stores live, and is there a second copy?

ADR-0047 made the SMAP stores a terminal derived artefact. Retiring the
raw is therefore the point where "derived" becomes "sole copy". Before
1 114 GiB is deleted, the only questions that matter are:

  1. Which disk holds the stores, and is that disk the same one the raw
     is being deleted from?
  2. Does any second copy exist anywhere on this machine?

If (1) says the stores sit on the same physical volume as the raw and
(2) says no, then retiring the raw trades a redundant 1 114 GiB for a
single un-backed-up 8 GiB, which is a downgrade in recoverability, not
an upgrade.
"""

import os
import shutil
from pathlib import Path

CANDIDATE_ROOTS = [
    Path(r"F:\DATA\zarr"),
    Path(r"F:\DATA\smap_qa"),
    Path(r"F:\DATA"),
    Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores"),
]

STORE_HINTS = ("smap_qa", "smap_static")


def dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def find_stores() -> list[tuple[Path, int]]:
    seen: dict[Path, int] = {}
    for root in CANDIDATE_ROOTS:
        if not root.exists():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if any(h in child.name for h in STORE_HINTS):
                if child not in seen:
                    seen[child] = dir_size(child)
    return list(seen.items())


def same_volume(a: Path, b: Path) -> bool:
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def disk_usage(path: Path) -> tuple[int, int]:
    u = shutil.disk_usage(path)
    return u.total, u.free


if __name__ == "__main__":
    stores = find_stores()
    total = sum(s for _, s in stores)

    print(f"SMAP QA stores found: {len(stores)}")
    for p, s in sorted(stores, key=lambda t: str(t[0])):
        print(f"  {str(p):64s} {s / 2**30:7.2f} GiB")
    print(f"  {'TOTAL':64s} {total / 2**30:7.2f} GiB")

    raw = Path(r"F:\DATA\smap")
    if raw.exists():
        raw_size = dir_size(raw)
        total_b, free_b = disk_usage(raw)
        print(f"\nraw: {raw}  {raw_size / 2**30:,.1f} GiB")
        print(f"  volume: {total_b / 2**30:,.0f} GiB total, {free_b / 2**30:,.0f} GiB free")
        if stores:
            host = stores[0][0]
            print(f"  stores host: {host}")
            print(f"  same volume as raw? {same_volume(raw, host)}")
    else:
        print("\nraw F:\\DATA\\smap: NOT PRESENT")
