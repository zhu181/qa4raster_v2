"""Scan every SMAP granule on F: for truncation / corruption.

Found while building 2020-Q1: one granule is a partial download and the
build died on it. Checkpoint I gates retiring F:, and a store is only
worth as much as the granules behind it — so "is the source complete" is
not a formality, it is the question.

Opens each file and reads one dataset's *shape* only. That is the
metadata read, not the data, so this is far cheaper than hashing 1.2 TB
and still catches the truncated-file case, which fails at open.
"""

import glob
import os
import sys
import time
from pathlib import Path

import h5py

ROOT = Path(r"F:\DATA\smap")
OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores\integrity.json")
PROBE = "Soil_Moisture_Retrieval_Data_AM/soil_moisture"


def main() -> int:
    if not ROOT.exists():
        print("F: not mounted", flush=True)
        return 2
    files = sorted(glob.glob(str(ROOT / "*" / "*.h5")))
    print(f"scanning {len(files)} granules under {ROOT}", flush=True)
    bad, empty_days, ok = [], [], 0
    total_bytes = 0
    t0 = time.time()
    for i, f in enumerate(files, 1):
        try:
            size = os.path.getsize(f)
            total_bytes += size
        except OSError as e:
            bad.append({"file": f, "bytes": None, "error": f"stat: {e}"})
            continue
        day = Path(f).parent.name
        try:
            with h5py.File(f, "r") as h:
                if PROBE not in h:
                    bad.append({"file": f, "bytes": size, "error": f"missing {PROBE}"})
                    continue
                _ = h[PROBE].shape
            ok += 1
        except Exception as e:  # h5py raises OSError/RuntimeError/ValueError
            bad.append({"file": f, "bytes": size, "error": str(e)[:200]})
        days_seen = {Path(x["file"]).parent.name for x in bad}
        all_days = {Path(x).parent.name for x in files}
        if i % 200 == 0:
            print(
                f"  {i}/{len(files)}  ok={ok} bad={len(bad)}  "
                f"{time.time() - t0:.0f}s",
                flush=True,
            )

    summary = {
        "n_files": len(files),
        "n_ok": ok,
        "n_bad": len(bad),
        "total_bytes": total_bytes,
        "total_gib": round(total_bytes / 1024**3, 2),
        "bad": bad,
    }
    OUT.write_text(__import__("json").dumps(summary, indent=2), encoding="utf-8")
    print(f"\n{ok}/{len(files)} readable, {len(bad)} corrupt", flush=True)
    print(f"total on disk {total_bytes / 1024**3:.2f} GiB", flush=True)
    for b in bad:
        print(f"  BAD {b['file']}  {b['bytes']} B  {b['error'][:90]}", flush=True)
    print(f"INTEGRITY SCAN {'CLEAN' if not bad else 'FOUND CORRUPT GRANULES'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
