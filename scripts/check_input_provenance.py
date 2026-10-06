"""Report which input each shape-2 `_qa` result store actually consumed.

`docs/campaign-inventory.json` records `smap_input` for those rows but records
no NSMC provenance, so it was not possible to tell whether they were built
from the current archive or from the previous raw tree. This walks each
result store's `inherits-from` chain to the NSMN convert store and reports
that store's recorded `source_path`.

Shape-2 chain:

    ismn_vs_nsmc_smap_<Y>_qa.zarr
      -> hop 1  _qa_aligned/ismn_vs_nsmc_<Y>.zarr
          -> comparison.txt -> nsmc_<Y>.zarr      <-- the NSMN side
          -> reference.txt  -> ismn_2010_2024.zarr

Exit 0 if every year used the archive, 1 if any did not, 2 if mixed, and 3
if any year could not be resolved -- unresolved is never reported as fresh.

WHAT THIS DOES NOT DO
--------------------
It does **not** compare values. The archive slice and the converted store are
not shaped alike:

    archive  soil_moisture  (T, 1800, 3600)  float32   dense 0.1 deg, global
    old      sm             (T, 1608531)     float64   sparse, land pixels only

so no data array is comparable without performing the 0.1 deg -> 9 km regrid,
which is exactly the capability Task 137 records as missing for the archive
path. An earlier draft of this script silently compared only the shared
`time` arrays and reported "0 differing", which reads as "the values agree"
and is not evidence of anything. That pass is not reproduced here.

So this answers provenance only. Whether the archive would produce the same
numbers is a separate question that needs Task 137 to be answerable.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

RESULTS = Path(r"F:\DATA\zarr\results")
ARCHIVE_MARKERS = ("archive",)


def resolve_chain_nsmc_store(result: Path) -> tuple[Path | None, str]:
    """result -> hop 1 -> comparison.txt -> the NSMN convert store."""
    ref = result / ".q4r" / "inherits-from" / "reference.txt"
    if not ref.is_file():
        return None, f"no reference.txt under {result / '.q4r' / 'inherits-from'}"
    hop1 = Path(ref.read_text(encoding="utf-8").strip())
    if not hop1.is_dir():
        return None, f"hop 1 dangling: {hop1}"
    cmp_txt = hop1 / ".q4r" / "inherits-from" / "comparison.txt"
    if not cmp_txt.is_file():
        return None, f"hop 2 has no comparison.txt at {cmp_txt}"
    nsmc = Path(cmp_txt.read_text(encoding="utf-8").strip())
    if not nsmc.is_dir():
        return None, f"hop 2 dangling: {nsmc}"
    return nsmc, ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", type=Path, default=RESULTS)
    args = ap.parse_args()

    verdict: dict[int, str] = {}
    for year in range(2017, 2022):
        result = args.results / f"ismn_vs_nsmc_smap_{year}_qa.zarr"
        print(f"=== {result.name} ===")
        if not result.is_dir():
            print("  UNRESOLVED: no such result store")
            verdict[year] = "unresolved"
            print()
            continue
        nsmc, err = resolve_chain_nsmc_store(result)
        if nsmc is None:
            print(f"  UNRESOLVED: {err}")
            verdict[year] = "unresolved"
            print()
            continue
        src_json = nsmc / ".q4r" / "source.json"
        if not src_json.is_file():
            print(f"  NSMN store {nsmc} has no .q4r/source.json")
            verdict[year] = "unresolved"
            print()
            continue
        meta = json.loads(src_json.read_text(encoding="utf-8"))
        src = meta.get("source_path")
        print(f"  NSMN store : {nsmc}")
        print(f"  source_path: {src}")
        print(f"  converted  : {meta.get('converted_at')}")
        if src is None:
            print("  --> UNRESOLVED: source_path is absent, not merely non-archive")
            verdict[year] = "unresolved"
        else:
            fresh = any(m in str(src).replace("\\", "/").lower() for m in ARCHIVE_MARKERS)
            verdict[year] = "ARCHIVE" if fresh else "PRE-ARCHIVE"
            print(f"  --> {verdict[year]}")
        print()

    print("=" * 72)
    for year, v in verdict.items():
        print(f"  {year}: {v}")
    distinct = set(verdict.values())
    print()
    if "unresolved" in distinct:
        print("UNRESOLVED for at least one year -- treat as NOT fresh.")
        return 3
    if distinct == {"ARCHIVE"}:
        print("All years used the archive.")
        return 0
    if "ARCHIVE" in distinct:
        print("MIXED -- some years differ; do not treat the set as uniform.")
        return 2
    print("No year used the archive: these results predate the current inputs.")
    print("Renewal is required before any of them appears in the paper.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
