"""Is NSMC 2024's 271-day count a conversion gap or an archive edge?

The task calls 2024 a mid-series *gap*; the store has 271 days. Those
are different problems with different fixes, so the decision starts by
establishing which one it is: if the archive simply ends in September,
there is nothing to convert and the task's scope row is wrong. If the
archive holds October-December and the conversion dropped it, that is a
convert bug.
"""

from pathlib import Path

import zarr

PAIRS = [
    ("archive nsmc 2024", r"F:\DATA\archive\nsmc\nsmc_2024.zarr"),
    ("converted  nsmc 2024", r"F:\DATA\zarr\nsmc_2024.zarr"),
    ("archive nsmc 2023", r"F:\DATA\archive\nsmc\nsmc_2023.zarr"),
    ("converted  nsmc 2023", r"F:\DATA\zarr\nsmsc_2023.zarr"),
]


def span(p: str) -> tuple[int, str, str, int] | None:
    path = Path(p)
    if not path.exists():
        return None
    g = zarr.open_group(path, mode="r")
    try:
        t = g["time"][:]
        days = t.astype("int64").astype("datetime64[ns]").astype("datetime64[D]")
        return len(days), str(days[0]), str(days[-1]), int(t[-1] - t[0])
    finally:
        g.store.close()


for label, p in PAIRS:
    r = span(p)
    if r is None:
        print(f"  {label:22s} MISSING")
        continue
    n, first, last, ns = r
    print(f"  {label:22s} T={n:4d}  {first} .. {last}")

print("\n2024-09-27 to 2024-12-31 is", (__import__("numpy")
      .datetime64("2024-12-31") - __import__("numpy").datetime64("2024-09-27")).astype(int), "days")
