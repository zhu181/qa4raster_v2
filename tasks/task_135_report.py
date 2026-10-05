"""What the SMAP QA run actually produced.

A green run is not a result. This reads the metric arrays back and
reports the per-pass numbers, so "it validated" is backed by values.
"""

import json
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path(r"F:\DATA\zarr\results\smap_qa_2017w01.zarr")
ALIGNED = Path(r"F:\DATA\zarr\results\smap_qa_2017w01_aligned")


def read_pair(aligned: Path) -> None:
    doc = json.loads((aligned / ".q4r" / "alignment.json").read_text(encoding="utf-8"))
    print(f"\n{aligned.name}")
    print(f"  reference_variable  = {doc.get('reference_variable')}")
    print(f"  comparison_variable = {doc.get('comparison_variable')}")
    print(f"  spatial_mapping     = {doc.get('spatial_mapping')}")
    print(f"  n_matched_rows      = {doc.get('n_matched_rows')} "
          f"(unmatched {doc.get('n_unmatched_rows')})")
    print(f"  spatial matched/missing = {doc.get('n_spatial_matched')}/"
          f"{doc.get('n_spatial_missing')}")
    g = zarr.open_group(aligned, mode="r")
    try:
        for name in ("reference", "comparison"):
            a = np.asarray(g[name][:])
            fin = np.isfinite(a)
            if fin.any():
                print(f"  {name:11s} finite {int(fin.sum()):>10,} / {a.size:,}  "
                      f"mean {a[fin].mean():.4f}")
            else:
                print(f"  {name:11s} ALL NaN")
    finally:
        g.store.close()


def main() -> int:
    if not ALIGNED.exists():
        print(f"  missing {ALIGNED}")
        return 1
    for d in sorted(ALIGNED.iterdir()):
        if d.is_dir():
            read_pair(d)

    root = zarr.open_group(RESULTS, mode="r")
    try:
        print("\nmetric arrays")
        for k in sorted(root.array_keys()):
            a = root[k]
            if a.ndim == 1 or a.size < 200_000_000:
                v = np.asarray(a[:])
                if v.dtype.kind == "f":
                    fin = np.isfinite(v)
                    if fin.any():
                        print(f"  {k:34s} n={int(fin.sum()):>8,}  "
                              f"mean {v[fin].mean():+.4f}")
                    else:
                        print(f"  {k:34s} all NaN")
    finally:
        root.store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
