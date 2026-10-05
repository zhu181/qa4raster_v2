"""Which `Metadata/*` fields are actually constant across a window?

Task 129 classified fields into STORE_LEVEL and PER_TIMESTEP by reading
the attribute names. Two of them turned out to drift (Checkpoint C caught
it on real granules). This measures all of them over a scattered set of
dates rather than reasoning from the name again.
"""

from collections import defaultdict
from pathlib import Path

from next_qa4raster_convert.product_metadata import (
    PER_TIMESTEP_FIELDS,
    STORE_LEVEL_FIELDS,
    read_granule,
)

ROOT = Path(r"F:\DATA\smap")
# Scattered across years so a seasonal field cannot hide.
DATES = [
    "2017.01.01", "2017.06.28", "2017.12.31",
    "2018.03.15", "2019.07.04", "2020.05.20", "2021.12.31",
]


def find(date: str) -> Path | None:
    d = ROOT / date
    if not d.is_dir():
        return None
    for p in sorted(d.glob("*.h5")):
        return p
    return None


def resolve(g, group, attr):
    node = g
    if group:
        for part in group.split("/"):
            if part not in node:
                return None
            node = node[part]
    return node.attrs.get(attr)


def main() -> None:
    granules = [(d, find(d)) for d in DATES]
    seen = [(d, p) for d, p in granules if p]
    if len(seen) < 3:
        print(f"only {len(seen)} granules found; need at least 3")
        return
    print(f"measuring over {len(seen)} granules:")
    for d, p in seen:
        print(f"   {d}  {p.name}")

    opens = []
    try:
        import h5py

        for _d, p in seen:
            opens.append(h5py.File(p, "r"))

        # Read the attributes directly: `read_granule` returns a store dict
        # and a *positional* per-timestep list, which cannot be indexed by
        # name, so it cannot answer "did this one field drift".
        samples = []
        for d, p in seen:
            f = h5py.File(p, "r")
            meta = f["Metadata"] if "Metadata" in f else None
            row = {}
            for label, fields in (("STORE", STORE_LEVEL_FIELDS), ("PER-TS", PER_TIMESTEP_FIELDS)):
                for name, (grp, attr) in fields.items():
                    row[f"{label}:{name}"] = _resolve(meta, grp, attr)
            samples.append((d, row))

        buckets = defaultdict(set)
        for _d, row in samples:
            for k, v in row.items():
                buckets[k].add(repr(v))

        print(f"\n{'field':46s} {'distinct':>8s}  verdict")
        print("-" * 88)
        misfiled = []
        for k in sorted(buckets):
            n = len(buckets[k])
            varies = n > 1
            if k.startswith("STORE"):
                verdict = "VARIES   <-- misfiled" if varies else "constant"
                if varies:
                    misfiled.append(k)
            else:
                verdict = "varies (correct)" if varies else "CONSTANT  <-- misfiled"
                if not varies:
                    misfiled.append(k)
            print(f"{k:46s} {n:8d}  {verdict}")
        print(f"\nmisfiled: {misfiled or 'none'}")
    finally:
        for f in opens:
            f.close()


def _resolve(meta, group, attr):
    if meta is None:
        return None
    node = meta
    if group:
        for part in group.split("/"):
            if part not in node:
                return None
            node = node[part]
    return node.attrs.get(attr)


if __name__ == "__main__":
    main()
