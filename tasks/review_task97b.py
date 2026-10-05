"""Task 97 review, part 2: what are the 703 files the parser rejects?

Part 1 reported "0 unmatched tokens", which would mean the task's
premise is dead. But the parser rejected 703 files, and the task claims
492 + 127 + 73 = 692 files under tokens the schema does not know. A
parser that rejects the very tokens under investigation cannot be used
to count them -- this looks at the filenames directly instead.
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "tools" / "convert" / "src")
)
from next_qa4raster_convert.readers.schema_ismn import (  # noqa: E402
    VARIABLE_CODES,
    parse_sensor_filename,
)

ARCHIVE = Path(
    r"F:\DATA\Data_separate_files_header_19500101_20250801_12406_UABm_20250801"
)

rejected = []
for f in ARCHIVE.rglob("*.stm"):
    if parse_sensor_filename(f) is None:
        rejected.append(f)

print(f"{len(rejected):,} files the parser rejects\n")
print("sample filenames:")
for f in rejected[:10]:
    print(f"  {f.name}")

# The variable token is whatever field differs from the known-good shape.
known = set(VARIABLE_CODES)
tokens: Counter[str] = Counter()
for f in rejected:
    parts = f.stem.split("_")
    hits = [p.lower() for p in parts if p.lower() in known]
    if hits:
        tokens[f"<known:{hits[0]}>"] += 1
        continue
    # No known token: record the full token multiset so the odd field
    # is visible rather than guessed.
    tokens["|".join(p.lower() for p in parts[2:4])] += 1

print(f"\n{len(tokens)} distinct shapes among rejected files")
print(f"{'shape':40s} {'files':>7s}")
print("-" * 50)
for shape, n in tokens.most_common(25):
    print(f"{shape:40s} {n:>7d}")

print("\ntask claims vs direct filename search:")
for tok in ("sweq", "tsf", "su"):
    n = sum(1 for f in ARCHIVE.rglob(f"*_{tok}_*.stm"))
    print(f"  *_{tok}_*.stm  -> {n}")
