"""Drop the stale 2020q1 record so the batch rebuilds that quarter.

`build_summary.json` remembers which quarters it has built, and
2020-Q1 was recorded "ok" from the run that *skipped* the corrupt
granule. Deleting the store without dropping the record leaves the
batch skipping a store that no longer exists.
"""

import json
from pathlib import Path

SUMMARY = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores\build_summary.json")

rows = json.loads(SUMMARY.read_text(encoding="utf-8"))
kept = [r for r in rows if r.get("quarter") != "2020q1"]
print(f"  {len(rows)} -> {len(kept)} records (dropped 2020q1)")
SUMMARY.write_text(json.dumps(kept, indent=2), encoding="utf-8")
