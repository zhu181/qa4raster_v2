"""Build the canonical SMAP L3 layer inventory for a full-store dump.

Answers the last question the conversion has to settle before it can
be written: *what exactly is a column?*

The four half-orbit groups each expose 51 names, but 5 of them are
HDF5 hard-link aliases of another name in the same group, so the real
layer count is 46 per group (184 distinct arrays per granule). This
script:

  * collapses the aliases to a canonical name per physical array,
    recording the alias as an alternate spelling
  * verifies all four groups expose the same canonical layer set
  * classifies each layer: science / quality-bitfield / coordinate /
    index / ancillary, with dtype, fill, units and valid range
  * writes a JSON catalogue that a converter can drive from

Usage::

    python scripts/smap_layer_inventory.py <granule.h5> -o inventory.json
    python scripts/smap_layer_inventory.py <granule.h5> --all-granules
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import h5py
import numpy as np

GROUPS = (
    "Soil_Moisture_Retrieval_Data_AM",
    "Soil_Moisture_Retrieval_Data_PM",
    "Soil_Moisture_Retrieval_Data_Polar_AM",
    "Soil_Moisture_Retrieval_Data_Polar_PM",
)

# Layer-name -> role. Roles drive the dump's dtype policy and what
# gets carried into the output as a first-class column vs a sidecar.
COORD = {"latitude", "longitude", "latitude_centroid", "longitude_centroid",
         "latitude_pm", "longitude_pm", "latitude_centroid_pm",
         "longitude_centroid_pm"}
INDEX = {"EASE_row_index", "EASE_column_index",
         "EASE_row_index_pm", "EASE_column_index_pm"}


def classify(name: str) -> str:
    if name in COORD:
        return "coordinate"
    if name in INDEX:
        return "index"
    if "flag" in name or name in ("surface_flag", "surface_flag_pm",
                                  "grid_surface_status", "grid_surface_status_pm"):
        return "quality_flag"
    if name.startswith("soil_moisture"):
        return "science"
    if name.startswith("tb_"):
        return "brightness_temperature"
    return "ancillary"


def _decode(v):
    return v.decode() if isinstance(v, bytes) else (
        v.item() if isinstance(v, np.generic) else v)


def _canonical_name(names: list[str]) -> str:
    """Pick the canonical spelling among names that alias one array.

    SMAP ships each DCA (dual-channel algorithm) layer twice: once
    under the plain name and once with a ``_dca`` infix, hard-linked to
    the same object. The *plain* name is the documented default and is
    what every downstream consumer cites, so it wins. Falling back to
    alphabetical keeps the choice deterministic for any future alias
    pair that does not follow this pattern.
    """
    return sorted(names, key=lambda n: ("_dca" in n, n))[0]


def layer_records(grp: h5py.Group) -> list[dict]:
    # Collapse hard-link aliases: two names reaching the same HDF5
    # object id are one physical array.
    by_object: dict[int, list[str]] = {}
    for name in grp:
        by_object.setdefault(hash(grp[name].id), []).append(name)

    records: list[dict] = []
    for names in by_object.values():
        names = sorted(names)
        canonical = _canonical_name(names)
        ds = grp[canonical]
        a = ds.attrs
        rec: dict = {
            "canonical": canonical,
            "aliases": names[1:],
            "role": classify(canonical),
            "dtype": str(ds.dtype),
            "shape": list(ds.shape),
            "nbytes_raw": int(np.prod(ds.shape, dtype=np.int64)) * ds.dtype.itemsize,
            "has_fill": "_FillValue" in a,
            "fill": _decode(a["_FillValue"]) if "_FillValue" in a else None,
            "units": _decode(a["units"]) if "units" in a else None,
            "valid_min": _decode(a["valid_min"]) if "valid_min" in a else None,
            "valid_max": _decode(a["valid_max"]) if "valid_max" in a else None,
            "long_name": _decode(a["long_name"]) if "long_name" in a else None,
        }
        if "flag_masks" in a:
            rec["flag_masks"] = [int(m.strip().rstrip("s"))
                                 for m in _decode(a["flag_masks"]).split(",") if m.strip()]
            rec["flag_meanings"] = _decode(a["flag_meanings"]).split()
        records.append(rec)
    return sorted(records, key=lambda r: r["canonical"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=None,
                    help="write the catalogue as JSON")
    ap.add_argument("--all-granules", action="store_true",
                    help="print the per-group table too")
    args = ap.parse_args()

    catalogue: dict = {"source": str(args.path), "groups": {}}
    canonical_sets: dict[str, set[str]] = {}

    with h5py.File(args.path, "r") as fh:
        named_per_group = {g: len(fh[g]) for g in GROUPS}
        for g in GROUPS:
            recs = layer_records(fh[g])
            catalogue["groups"][g] = recs
            canonical_sets[g] = {r["canonical"] for r in recs}

    base = canonical_sets[GROUPS[0]]
    # The four groups carry the SAME 46 layers; the PM groups just spell
    # every name with a "_pm" suffix. Compare on the suffix-stripped
    # names, or the equality check reports a 46-vs-46 naming diff as if
    # it were a schema difference.
    def unpm(name: str) -> str:
        return name[:-3] if name.endswith("_pm") else name

    base_norm = {unpm(n) for n in base}
    identical = all({unpm(n) for n in canonical_sets[g]} == base_norm
                    for g in GROUPS[1:])
    catalogue["canonical_layer_count"] = len(base)
    catalogue["all_groups_identical_modulo_pm_suffix"] = identical
    catalogue["canonical_layers"] = sorted(base)

    n_alias = sum(len(r["aliases"]) for r in catalogue["groups"][GROUPS[0]])
    print("=" * 78)
    print("CANONICAL SMAP L3 LAYER INVENTORY")
    print("=" * 78)
    print(f"  named datasets per group   : {named_per_group[GROUPS[0]]}")
    print(f"  hard-link aliases collapsed: {n_alias}")
    print(f"  CANONICAL LAYERS PER GROUP  : {len(base)}")
    print(f"  distinct arrays per granule: {len(base) * 4}  "
          f"({len(base)} x 4 half-orbit grids)")
    print(f"  all 4 groups same 46 layers: {identical}"
          "   (PM groups spell every name with a '_pm' suffix)")
    if not identical:
        for g in GROUPS[1:]:
            here = {unpm(n) for n in canonical_sets[g]}
            miss = base_norm - here
            extra = here - base_norm
            if miss or extra:
                print(f"      {g}: -{sorted(miss)} +{sorted(extra)}")

    roles: dict[str, int] = {}
    raw_bytes = 0
    for r in catalogue["groups"][GROUPS[0]]:
        roles[r["role"]] = roles.get(r["role"], 0) + 1
        raw_bytes += r["nbytes_raw"]
    print()
    print("  roles: " + ", ".join(f"{k}={v}" for k, v in sorted(roles.items())))
    print(f"  uncompressed bytes per group plane: {raw_bytes / 1e6:.0f} MB")
    print(f"  uncompressed per granule (x4)     : {raw_bytes * 4 / 1e9:.2f} GB")
    print(f"  full store (1793 granules)        : "
          f"{raw_bytes * 4 * 1793 / 1e12:.2f} TB uncompressed")

    if args.all_granules:
        for g in GROUPS:
            print()
            print("=" * 78)
            print(f"  {g}")
            print("=" * 78)
            for r in catalogue["groups"][g]:
                alias = (f"  (+{', '.join(r['aliases'])})"
                         if r["aliases"] else "")
                fill = r["fill"] if r["has_fill"] else "none"
                units = r["units"] or "-"
                flags = ""
                if "flag_meanings" in r:
                    flags = "  bits=" + ",".join(
                        m for m, w in zip(r["flag_meanings"], r["flag_masks"],
                                          strict=False) if w == 1)
                print(f"    {r['canonical']:<36} {r['dtype']:<8} "
                      f"fill={str(fill):<9} units={units:<14} {r['role']}{alias}{flags}")

    if args.out:
        args.out.write_text(json.dumps(catalogue, indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
