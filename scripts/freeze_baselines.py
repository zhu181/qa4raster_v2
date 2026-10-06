"""Freeze the content of the pre-migration shape-2 result stores.

Run this BEFORE quarantining or deleting them. The 5 pre-migration stores are
the only surviving output of the retired ``F:/DATA/zarr/smap_spl3smpe_*``
pipeline, and they are the control for the migration audit. Two claims in
``docs/campaign-inventory.json`` are only checkable against them:

1. that 2018, 2019 and 2021 are **bit-identical** across the migration --
   which turned out to hold for all 35 shared arrays, not merely the 9 of 10
   pairwise rows the first audit reported;
2. that 2020's retired store was missing four days, so its SMAP comparison
   (``comparison_01``) and every tcol / stability array differ while the NSMC
   comparison (``comparison_00``) is untouched.

Delete the baselines without this file and both claims become unfalsifiable.
This records a SHA-256 per array so they stay checkable afterwards, and so
``quarantine_premigration.py`` can refuse to act on a store that has changed
since the freeze.

Usage::

    python scripts/freeze_baselines.py                     # read + write freeze
    python scripts/freeze_baselines.py --verify            # check, write nothing
    python scripts/freeze_baselines.py --from-quarantine    # after the move
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import zarr

REPO = Path(__file__).resolve().parent.parent
RESULTS = Path(r"F:\DATA\zarr\results")
QUARANTINE_REL = Path("_quarantine") / "pre-migration"
DEFAULT_OUT = REPO / "docs" / "pre-migration-baseline-freeze.json"
YEARS = [2017, 2018, 2019, 2020, 2021]

FAMILIES = (("pairwise_", "pairwise"), ("tcol_", "tcol"), ("stability_", "stability"))


def sha16(arr: np.ndarray) -> str:
    """Digest the array in its NATIVE dtype, with the dtype in the hash.

    Casting to float64 first is convenient and wrong for a record: `gpi` is
    int64, so a cast changes the digest for the one array whose values are
    integers, and the resulting "drift" is an artefact of the script version
    rather than a change on disk. A digest that moves when the code moves
    cannot be used to prove a store is unchanged, which is the only job this
    file has.
    """
    a = np.ascontiguousarray(arr)
    return hashlib.sha256(f"{a.dtype.str}|".encode() + a.tobytes()).hexdigest()[:16]


def families_of(names: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name in names:
        for prefix, label in FAMILIES:
            if name.startswith(prefix):
                out.setdefault(label, []).append(name)
                break
        else:
            out.setdefault("coords", []).append(name)
    return {k: sorted(v) for k, v in sorted(out.items())}


def stat_block(arr: np.ndarray) -> dict:
    """Per-array record. Float statistics only for floating arrays.

    A `median` of an int64 `gpi` is not a measurement, it is noise in a
    document people will read as measurements, so the coordinate arrays get
    their dtype, shape and digest and nothing else.
    """
    a = np.asarray(arr)
    out: dict = {"dtype": a.dtype.str, "shape": list(a.shape), "sha256_16": sha16(a)}
    if not np.issubdtype(a.dtype, np.floating):
        return out
    v = a.astype(np.float64, copy=False)
    f = v[np.isfinite(v)]
    out["n_finite"] = int(f.size)
    out["n_nan"] = int(v.size - f.size)
    if f.size:
        out["min"] = float(f.min())
        out["median"] = float(np.median(f))
        out["max"] = float(f.max())
    return out


def locate(root: Path, year: int, from_quarantine: bool) -> tuple[Path, Path]:
    name = f"ismn_vs_nsmc_smap_{year}.zarr"
    return (
        root / (QUARANTINE_REL if from_quarantine else Path(".")) / name,
        root / f"ismn_vs_nsmc_smap_{year}_qa.zarr",
    )


def describe(store: Path) -> dict:
    g = zarr.open_group(store, mode="r")
    names = sorted(g.array_keys())
    out = {"n_arrays": len(names), "by_family": families_of(names)}
    run_json = store / ".q4r" / "run.json"
    if run_json.is_file():
        with contextlib.suppress(json.JSONDecodeError):
            out["run"] = json.loads(run_json.read_text(encoding="utf-8"))
    out["values"] = {n: stat_block(g[n][:]) for n in names}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=RESULTS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument(
        "--from-quarantine",
        action="store_true",
        help="read the baselines from _quarantine/pre-migration (after the move)",
    )
    ap.add_argument("--verify", action="store_true", help="compare only; write nothing")
    args = ap.parse_args()

    prior = None
    if args.out.is_file():
        try:
            prior = json.loads(args.out.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prior = None

    record = {
        "purpose": (
            "Content freeze of the 5 pre-migration shape-2 result stores, taken "
            "before their removal. They are the only surviving output of the "
            "retired F:/DATA/zarr/smap_spl3smpe_* pipeline and the control for "
            "the migration audit, so deleting them without this record would "
            "make the audit's claims unfalsifiable."
        ),
        "source_root": str(args.root),
        "read_from": "quarantine" if args.from_quarantine else "results root",
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "per_year": {},
    }

    drift: list[str] = []
    for year in YEARS:
        base, qa = locate(args.root, year, args.from_quarantine)
        entry: dict = {"year": year, "baseline": str(base), "qa": str(qa)}
        if not base.is_dir():
            entry["error"] = f"baseline not found at {base}"
            record["per_year"][str(year)] = entry
            continue
        if not qa.is_dir():
            entry["error"] = f"qa store not found at {qa}"
            record["per_year"][str(year)] = entry
            continue

        b, q = describe(base), describe(qa)
        common = sorted(set(b["values"]) & set(q["values"]))
        identical = [
            n for n in common if b["values"][n]["sha256_16"] == q["values"][n]["sha256_16"]
        ]
        differing = [n for n in common if n not in identical]

        entry.update(
            {
                "baseline_scope": b["by_family"],
                "qa_scope": q["by_family"],
                "baseline_run": b.get("run"),
                "qa_run": q.get("run"),
                "n_shared": len(common),
                "n_identical": len(identical),
                "identical_arrays": identical,
                "differing_arrays": differing,
                "only_in_baseline": sorted(set(b["values"]) - set(q["values"])),
                "only_in_qa": sorted(set(q["values"]) - set(b["values"])),
                "values_baseline": b["values"],
                "values_qa": q["values"],
            }
        )
        record["per_year"][str(year)] = entry

        line = f"  {year}: {len(identical)}/{len(common)} bit-identical"
        if differing:
            line += f", {len(differing)} differ"
        if entry["only_in_qa"]:
            line += f", +{len(entry['only_in_qa'])} only in re-run"
        print(line)

        if prior:
            was = (prior.get("per_year", {}).get(str(year)) or {}).get("values_baseline")
            if was:
                changed = [
                    n
                    for n in was
                    if n in b["values"] and was[n].get("sha256_16") != b["values"][n]["sha256_16"]
                ]
                if changed:
                    drift.append(f"{year}: {len(changed)} array(s) changed since the last freeze")

    if drift:
        print("\nDRIFT against the previous freeze:")
        for d in drift:
            print(f"  {d}")

    if args.verify:
        print(f"\nverify only; {'DRIFT DETECTED' if drift else 'no drift'} against {args.out.name}")
        return 1 if drift else 0

    args.out.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\nwrote {args.out} ({args.out.stat().st_size / 1024:.1f} KB)")
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
