"""How did 2020-Q1 record the corrupt 2020-01-04 granule?

The rebuilt store reports T=90 - a full quarter - while 2020.01.04's
granule is a 29 %-complete download. The day must not be silently
present with all-NaN data (the degradation shape this project keeps
rejecting), and if it is absent the store must say so.

Checks the time axis, the observed-pixel count for that day, and the
manifest, rather than trusting the timestep count alone.
"""

import json
from pathlib import Path

import numpy as np
import zarr

STORE = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores\smap_qa_2020q1.zarr")
CORRUPT_DAY = np.datetime64("2020-01-04")

root = zarr.open_group(STORE, mode="r")
try:
    days = root["time"][:].astype("datetime64[ns]").astype("datetime64[D]")
    print(f"  timesteps {len(days)}  {days[0]}..{days[-1]}")

    # Compare as ISO strings. `datetime64[D].tolist()` yields
    # `datetime.date`, and a `np.datetime64` does not hash-equal one —
    # which made the first attempt report *every* January day as absent
    # on a store where 30 of them are present.
    have = {str(x) for x in days}
    want = {f"2020-01-{i:02d}" for i in range(1, 32)}
    missing = sorted(want - have)
    print(f"  January days absent from the store: {missing or 'none'}")

    if "2020-01-04" in have:
        i = int(np.where(days == np.datetime64("2020-01-04"))[0][0])
        row = root["sm_am"][i]
        obs = int(np.isfinite(row).sum())
        print(f"  2020-01-04 IS in the time axis, {obs:,} observed of {row.size:,}")
        print("  -> silent degradation if that count is 0")
    else:
        print("  2020-01-04 is ABSENT from the time axis (skipped, not synthesised)")

    src = json.loads((STORE / ".q4r" / "source.json").read_text(encoding="utf-8"))
    print(f"  manifest unreadable_files: {src.get('unreadable_files')}")
    print(f"  manifest source_file_hashes: {len(src.get('source_file_hashes', {}))}")
    print(f"  manifest n_timesteps: {src.get('n_timesteps')}")
    pm = STORE / ".q4r" / "product_metadata.json"
    if pm.exists():
        doc = json.loads(pm.read_text(encoding="utf-8"))
        rows = doc.get("per_timestep", {}).get("rows", [])
        print(f"  product_metadata rows: {len(rows)}")
        names = [r[2] for r in rows if len(r) > 2]
        print(f"  product_metadata mentions 20200104: "
              f"{any('20200104' in str(n) for n in names)}")
    else:
        print("  product_metadata.json: absent")
finally:
    root.store.close()
