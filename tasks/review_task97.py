"""Task 97 review: are the claimed ISMN variable tokens real, and still there?

The task says `VARIABLE_CODES` is incomplete: the archive also holds
`sweq` (492 files), `tsf` (127), `su` (73). Those counts were taken at
filing time. Re-counting decides whether the task's premise still holds
and whether the numbers in it are still accurate.
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "tools" / "convert" / "src")
)
from next_qa4raster_convert.readers.schema_ismn import VARIABLE_CODES  # noqa: E402
from next_qa4raster_convert.readers.schema_ismn import (  # noqa: E402
    parse_sensor_filename,
)

ARCHIVE = Path(
    r"F:\DATA\Data_separate_files_header_19500101_20250801_12406_UABm_20250801"
)

print(f"VARIABLE_CODES as shipped: {sorted(VARIABLE_CODES)}")
print(f"count = {len(VARIABLE_CODES)}\n")

if not ARCHIVE.exists():
    print(f"archive missing: {ARCHIVE}")
    raise SystemExit(1)

# Use the repo's own parser. The first attempt split the filename on "_"
# and read field 3 as the variable, which returned station names -- the
# field order is not what it looks like, and guessing it produced 3 247
# bogus "missing tokens".
counts: Counter[str] = Counter()
unparsed = 0
total = 0
for f in ARCHIVE.rglob("*.stm"):
    total += 1
    sid = parse_sensor_filename(f)
    if sid is None:
        unparsed += 1
        continue
    counts[sid.variable.lower()] += 1

print(f"scanned {total:,} .stm files (parser rejected {unparsed:,})")
print(f"{'token':10s} {'files':>7s}  in VARIABLE_CODES")
print("-" * 40)
for tok, n in counts.most_common(40):
    mark = "yes" if tok in VARIABLE_CODES else "NO  <-- unmatched"
    print(f"{tok:10s} {n:>7d}  {mark}")

missing = {t: n for t, n in counts.items() if t not in VARIABLE_CODES}
print(f"\n{len(missing)} token(s) present in the archive but not in VARIABLE_CODES:")
for t, n in sorted(missing.items(), key=lambda kv: -kv[1]):
    print(f"  {t:10s} {n:>6d} files")

for t in ("sweq", "tsf", "su"):
    actual = counts.get(t, 0)
    print(f"\n  task claims {t!r}: actual {actual}")
