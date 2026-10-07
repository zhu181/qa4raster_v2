"""Condense an `inspect_smap_h5.py --json` dump into a compact table.

Prints, in order: root attributes, the group tree with member
counts and per-group attributes, and one line per dataset with
shape / dtype / chunking / fill value / units. This is the view used
to plan a full-store dump; the JSON keeps the long descriptions.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump", type=Path, help="JSON produced by inspect_smap_h5.py")
    ap.add_argument("--long-names", action="store_true", help="also print long_name")
    args = ap.parse_args()

    d = json.loads(args.dump.read_text(encoding="utf-8"))
    entries = d["entries"]

    print(f"FILE {d['file']}")
    print(f"     {d['size_bytes']:,} bytes on disk")
    print()
    print("=" * 78)
    print("ROOT ATTRIBUTES")
    print("=" * 78)
    for k, v in d["root_attrs"].items():
        val = v["value"]
        s = str(val)
        if len(s) > 200:
            s = s[:200] + " ...(truncated)"
        print(f"  @{k}")
        print(f"      {s}")

    by_group: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        if e["kind"] == "group":
            by_group[e["path"]] = []
        else:
            parent = e["path"].rsplit("/", 1)[0] if "/" in e["path"] else ""
            by_group[parent].append(e)

    groups = [e for e in entries if e["kind"] == "group"]
    datasets = [e for e in entries if e["kind"] == "dataset"]

    print()
    print("=" * 78)
    print(f"GROUPS ({len(groups)})   DATASETS ({len(datasets)})")
    print("=" * 78)
    for g in groups:
        members = by_group.get(g["path"], [])
        kinds = defaultdict(int)
        for m in members:
            kinds[m["kind"]] += 1
        size = sum(m["layout"]["storage_size_bytes"] for m in members)
        print(
            f"  {g['path']}   ({kinds['group']} subgroups, {kinds['dataset']} datasets, "
            f"{size / 1e6:.1f} MB on disk)"
        )
        for k, v in g["attrs"].items():
            s = str(v["value"])
            if len(s) > 160:
                s = s[:160] + " ...(truncated)"
            print(f"      @{k} = {s}")
    orphans = [d_ for d_ in datasets if "/" not in d_["path"]]
    if orphans:
        print(f"  <root-level datasets> ({len(orphans)})")

    print()
    print("=" * 78)
    print("DATASETS")
    print("=" * 78)
    cur = None
    total = 0
    for e in datasets:
        group = e["path"].rsplit("/", 1)[0] if "/" in e["path"] else "<root>"
        if group != cur:
            cur = group
            print(f"\n  [{group}]")
        lay = e["layout"]
        total += lay["storage_size_bytes"]
        a = e["attrs"]
        fill = a.get("_FillValue", {}).get("value", "-")
        units = a.get("units", {}).get("value", "-")
        vmin = a.get("valid_min", {}).get("value", "")
        vmax = a.get("valid_max", {}).get("value", "")
        bits = ""
        if "flag_masks" in a:
            bits = f"  [bitfield {len(a['flag_masks']['value'])} flags]"
        print(
            f"    {e['path'].split('/')[-1]:<42} {str(tuple(e['shape'])):<14}"
            f" {e['dtype']:<9} fill={str(fill):<9} units={str(units):<14}"
            f" valid=[{vmin}, {vmax}] {lay['storage_size_bytes'] / 1e6:6.2f} MB{bits}"
        )
        if args.long_names and "long_name" in a:
            print(f"        {a['long_name']['value']}")

    print()
    print("=" * 78)
    print(f"TOTAL on-disk payload (sum of dataset storage): {total / 1e9:.2f} GB")
    print(f"File size: {d['size_bytes'] / 1e9:.2f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
