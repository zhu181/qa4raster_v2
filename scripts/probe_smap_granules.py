"""Probe individual SMAP granules for integrity and per-timestep content.

Answers the questions a full-store dump has to answer before it
starts, for whichever granules you point it at:

  * does the file open as valid HDF5, and is the schema complete
    (a truncated download opens lazily and only fails on read, so a
    plain ``h5py.File`` open is not a sufficient check -- we touch
    every dataset)
  * how much of the global grid actually carries retrievals
  * which of the four half-orbit groups (AM / PM / Polar-AM /
    Polar-PM) are populated for that day
  * the bit-level population of the retrieval quality flag, which is
    the gate the QA pipeline actually applies

Usage::

    python scripts/probe_smap_granules.py F:/DATA/smap/2017.07.01/*.h5
    python scripts/probe_smap_granules.py --from-list list.txt --flag-hist
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np

GROUPS = (
    "Soil_Moisture_Retrieval_Data_AM",
    "Soil_Moisture_Retrieval_Data_PM",
    "Soil_Moisture_Retrieval_Data_Polar_AM",
    "Soil_Moisture_Retrieval_Data_Polar_PM",
)

# Bit 0 of `retrieval_qual_flag` is `retrieval_processing_valid` in
# the SMAP flag convention. The convert filter pipeline uses exactly
# this single bit (FIL_BITMASK bits=1), so its population is the
# number of pixels the QA pipeline can score.
VALID_BIT = 0x1


def probe(path: Path, flag_hist: bool, ref_names: set[str] | None = None) -> bool:
    """Print a one-block report for one granule. Returns True if usable."""
    print("=" * 78)
    print(path)
    print("=" * 78)
    try:
        fh = h5py.File(path, "r")
    except OSError as exc:
        print(f"  OPEN FAILED: {type(exc).__name__}: {exc}")
        return False

    ok = True
    with fh:
        n_datasets = 0
        present: set[str] = set()
        unreadable: list[str] = []

        def count(name, node):
            nonlocal n_datasets
            if isinstance(node, h5py.Dataset):
                n_datasets += 1
                present.add(name)

        fh.visititems(count)
        print(f"  datasets declared     : {n_datasets}")

        # Schema diff. The dataset *set* is not constant across the
        # archive, so a dump that hard-codes 204 paths will KeyError
        # on some days; this makes the delta explicit.
        if ref_names is not None:
            missing = sorted(ref_names - present)
            extra = sorted(present - ref_names)
            if not missing and not extra:
                print(f"  schema vs reference   : identical ({len(present)} datasets)")
            else:
                print(f"  schema vs reference   : {len(missing)} MISSING, "
                      f"{len(extra)} EXTRA")
                for m in missing:
                    print(f"      - {m}")
                for e in extra:
                    print(f"      + {e}")

        # Touch every dataset: a truncated HDF5 file opens fine and
        # only raises here, so this is the real integrity check.
        for name in list(GROUPS):
            if name not in fh:
                unreadable.append(f"{name} (group missing)")
                continue
            g = fh[name]
            for key in g:
                try:
                    ds = g[key]
                    # read one chunk, not the whole plane
                    ds[0, 0]
                except Exception as exc:  # noqa: BLE001
                    unreadable.append(f"{name}/{key}: {type(exc).__name__}: {exc}")
        if unreadable:
            ok = False
            print(f"  INTEGRITY: FAILED — {len(unreadable)} unreadable:")
            for u in unreadable[:12]:
                print(f"      {u}")
            if len(unreadable) > 12:
                print(f"      ... and {len(unreadable) - 12} more")
            return False
        print("  integrity             : all datasets readable")

        print("  per-group retrieval population:")
        for name in GROUPS:
            g = fh[name]
            key = "soil_moisture" if "soil_moisture" in g else "soil_moisture_pm"
            sm = g[key]
            fill = sm.attrs["_FillValue"]
            qual_key = "retrieval_qual_flag" if "retrieval_qual_flag" in g \
                else "retrieval_qual_flag_pm"
            qual = g[qual_key]
            # Read row-chunk by row-chunk: one (1624, 3856) float32
            # plane is 25 MB, four of them plus the flag is fine, but
            # streaming keeps the peak bounded for the 2000x2000 grids.
            n_valid = 0
            n_total = 0
            flag_counts: dict[int, int] = {}
            for r0 in range(0, sm.shape[0], 256):
                r1 = min(r0 + 256, sm.shape[0])
                sm_blk = sm[r0:r1]
                q_blk = qual[r0:r1]
                n_total += sm_blk.size
                n_valid += int(np.count_nonzero(sm_blk != fill))
                if flag_hist:
                    vals, counts = np.unique(q_blk, return_counts=True)
                    for v, c in zip(vals.tolist(), counts.tolist(), strict=True):
                        flag_counts[v] = flag_counts.get(v, 0) + c
            pct = 100.0 * n_valid / n_total if n_total else 0.0
            gated = 0
            if flag_hist:
                gated = sum(c for v, c in flag_counts.items() if v & VALID_BIT)
            print(
                f"    {name:<38} grid={str(tuple(sm.shape)):<14}"
                f" valid={n_valid:>9,} / {n_total:>10,} ({pct:5.2f}%)"
                + (f"  flag-bit0={gated:,} ({100.0 * gated / n_total:5.2f}%)"
                   if flag_hist else "")
            )
            if flag_hist:
                top = sorted(flag_counts.items(), key=lambda kv: -kv[1])[:6]
                print("        flag values: " + ", ".join(
                    f"0x{v:04x}x{c:,}" for v, c in top))

        meta = fh.get("Metadata/DatasetIdentification")
        if meta is not None:
            print("  identification:")
            for k in ("shortName", "SMAPShortName", "CompositeReleaseID",
                      "ECSVersionID", "creationDate", "fileName", "UUID"):
                if k in meta.attrs:
                    v = meta.attrs[k]
                    print(f"      {k:<20} = "
                          f"{v.decode() if isinstance(v, bytes) else v}")
    return ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="*", type=Path, help="granule .h5 files")
    ap.add_argument("--from-list", type=Path,
                    help="text file with one granule path per line")
    ap.add_argument("--flag-hist", action="store_true",
                    help="also count retrieval_qual_flag bit-0 population")
    ap.add_argument("--ref", type=Path, default=None,
                    help="granule whose dataset set is the schema reference")
    args = ap.parse_args(argv)

    paths = list(args.paths)
    if args.from_list:
        paths += [
            Path(line.strip()) for line in
            args.from_list.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
    if not paths:
        ap.error("no granules given")

    ref_names: set[str] | None = None
    if args.ref:
        with h5py.File(args.ref, "r") as fh:
            acc: set[str] = set()
            fh.visititems(lambda n, o: acc.add(n) if isinstance(o, h5py.Dataset) else None)
            ref_names = acc
        print(f"schema reference: {args.ref.name} ({len(ref_names)} datasets)\n")

    results = []
    for p in paths:
        results.append((p, probe(p, args.flag_hist, ref_names)))

    bad = [p for p, ok in results if not ok]
    print()
    print("=" * 78)
    print(f"SUMMARY: {len(results) - len(bad)}/{len(results)} granules usable")
    for p in bad:
        print(f"  UNUSABLE: {p}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
