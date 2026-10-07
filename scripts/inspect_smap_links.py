"""Report HDF5 link types and flag-layer bit definitions for a SMAP granule.

A dump that iterates ``for name in group`` will happily write the same
physical array several times if the product ships aliases -- SMAP L3
does, via soft links. This script makes the aliasing explicit so the
dump can either follow the links deliberately or resolve each to its
canonical target.

It also decodes the ``flag_masks`` / ``flag_meanings`` attributes of
the bitfield layers into named booleans, so a filter is written
against the documented bit names rather than a guessed integer.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py


def _s(v) -> str:
    return v.decode() if isinstance(v, bytes) else str(v)


def report_links(path: Path, group: str) -> None:
    with h5py.File(path, "r") as fh:
        if group not in fh:
            print(f"{group}: not present")
            return
        g = fh[group]
        print("=" * 78)
        print(f"LINK TYPES in /{group}")
        print("=" * 78)
        by_kind: dict[str, list[str]] = {}
        for name in g:
            lnk = g.get(name, getlink=True)
            by_kind.setdefault(type(lnk).__name__, []).append(name)
        for kind, names in sorted(by_kind.items()):
            print(f"  {kind}: {len(names)}")
            if kind != "HardLink":
                for n in sorted(names):
                    target = g.get(name=n, getclass=True, getlink=False)
                    print(f"      {n:<38} -> {type(target).__name__}")

        # Which hard-linked names share one underlying object id?
        # HDF5 hard links alias too, and g[name] cannot tell them apart.
        ids: dict[int, list[str]] = {}
        for name in g:
            try:
                oid = g[name].id
                key = oid.__hash__()
            except Exception:  # noqa: BLE001
                continue
            ids.setdefault(key, []).append(name)
        aliased = {k: v for k, v in ids.items() if len(v) > 1}
        if aliased:
            print(f"  hard-linked aliases: {len(aliased)} objects")
            for names in sorted(aliased.values(), key=len, reverse=True):
                print(f"      {', '.join(sorted(names))}")


def report_flags(path: Path, group: str, layers: list[str]) -> None:
    with h5py.File(path, "r") as fh:
        g = fh.get(group)
        if g is None:
            return
        for layer in layers:
            if layer not in g:
                print(f"  (no {layer})")
                continue
            ds = g[layer]
            print()
            print("=" * 78)
            print(f"FLAGS  /{group}/{layer}   dtype={ds.dtype} fill={ds.attrs.get('_FillValue')}")
            print("=" * 78)
            if "flag_masks" not in ds.attrs or "flag_meanings" not in ds.attrs:
                print("  (no flag_masks/flag_meanings)")
                continue
            # `flag_masks` is an HDF5 decimal-shift list ("1s, 2s, 4s,
            # 8s, ..."), comma-separated; `flag_meanings` is a plain
            # whitespace-separated list. Split on the right delimiters
            # and zip -- they are positional, one meaning per bit.
            masks = [m.strip() for m in _s(ds.attrs["flag_masks"]).split(",") if m.strip()]
            meanings = _s(ds.attrs["flag_meanings"]).split()
            if len(masks) != len(meanings):
                print(f"  WARNING: {len(masks)} masks vs {len(meanings)} meanings")
            width = max((len(m) for m in masks), default=1)
            for bit, (m, meaning) in enumerate(zip(masks, meanings, strict=False)):
                # "1s, 2s, 4s, 8s" are the bit *weights* 2**bit, so the
                # bit index is log2 of the weight, not the weight.
                digits = m.rstrip("s")
                weight = int(digits) if digits.isdigit() else 1 << bit
                derived = weight.bit_length() - 1
                assert derived == bit, f"mask {m} -> bit {derived}, listed at {bit}"
                print(f"    {m:>{width}}  bit {bit:<3} = {meaning}")
            n = len(masks)
            print(
                f"  ({n} documented bits in a {ds.dtype.itemsize * 8}-bit word; "
                f"{ds.dtype.itemsize * 8 - n} bits unassigned)"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("--group", default="Soil_Moisture_Retrieval_Data_AM")
    ap.add_argument(
        "--flags",
        nargs="*",
        default=[
            "retrieval_qual_flag",
            "surface_flag",
            "grid_surface_status",
            "tb_qual_flag_h",
            "tb_qual_flag_v",
            "tb_qual_flag_3",
            "tb_qual_flag_4",
        ],
    )
    args = ap.parse_args()

    report_links(args.path, args.group)
    report_flags(args.path, args.group, args.flags)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
