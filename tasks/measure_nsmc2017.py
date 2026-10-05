"""Measure the NSMC 2017 store so its years.csv row is measured, not guessed.

2017 is absent from years.csv because its store was built 2026-09-28 as a
campaign store, before the batch script existed. The raw source is now
retired, so `source_days` cannot be re-derived from `.img` files — the
row has to record what the store itself proves, and say so, rather than
imply it came from the same pipeline as the other 14.

Reads the repo's own store (not a guessed field layout) and reports:
  T, the first/last date, on-disk size, and the store's mtime.
"""

from datetime import datetime
from pathlib import Path

import zarr

STORE = Path(r"F:\DATA\zarr\nsmc_2017.zarr")


def main() -> None:
    g = zarr.open_group(STORE, mode="r")
    try:
        sm = g["sm"]
        t = g["time"][:]
        d = t.astype("int64").astype("datetime64[ns]").astype("datetime64[D]")
        n = len(d)
        size = sum(f.stat().st_size for f in STORE.rglob("*") if f.is_file())
        mtime = datetime.fromtimestamp(STORE.stat().st_mtime).isoformat(timespec="seconds")
        print(f"  store        : {STORE}")
        print(f"  T            : {n}")
        print(f"  first..last  : {d[0]} .. {d[-1]}")
        print(f"  sm shape     : {sm.shape} {sm.dtype}")
        print(f"  size         : {size / 2**30:.3f} GiB")
        print(f"  dir mtime    : {mtime}")
        gaps = (d[1:].astype("int64") - d[:-1].astype("int64"))
        ngap = int((gaps != 1).sum())
        print(f"  internal gaps: {ngap}")
    finally:
        g.store.close()


if __name__ == "__main__":
    main()
