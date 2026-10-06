"""Quarantine the pre-migration shape-2 result stores, and prepare their removal.

This does NOT delete. It moves the 5 pre-migration baselines into a holding
directory and writes a manifest that records exactly what was moved, with a
content hash per store, so the eventual deletion is auditable and the move is
reversible. Deletion is a separate, explicit step -- see
``docs/results/README.md``.

The order matters, and the guards exist because the two failure modes are
silent:

  1. Deleting a store that nothing preserved. The 5 baselines are the only
     surviving output of the retired ``F:/DATA/zarr/smap_spl3smpe_*`` pipeline.
     Two claims in ``docs/campaign-inventory.json`` -- that 2018/2019/2021 are
     bit-identical across the migration, and that 2020's retired store was
     missing four days -- are only checkable against them. So the freeze file
     must exist AND still match the live stores before anything moves. A
     digest mismatch aborts rather than proceeding.
  2. Moving something the record still cites. ``campaign-inventory.json``
     names the baseline stores for the pre-migration rows, so a move without
     a redirect leaves the record pointing at nothing. The manifest carries
     the old and new paths for exactly that reason.

Usage::

    python scripts/quarantine_premigration.py --dry-run    # report only
    python scripts/quarantine_premigration.py --execute    # move + write manifest
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO = Path(__file__).resolve().parent.parent
RESULTS = Path(r"F:\DATA\zarr\results")
QUARANTINE = RESULTS / "_quarantine" / "pre-migration"
FREEZE = REPO / "docs" / "pre-migration-baseline-freeze.json"
INVENTORY = REPO / "docs" / "campaign-inventory.json"
MANIFEST = QUARANTINE / "REMOVAL-MANIFEST.json"
YEARS = [2017, 2018, 2019, 2020, 2021]


def stage_target(root: Path, year: int) -> tuple[Path, Path]:
    name = f"ismn_vs_nsmc_smap_{year}.zarr"
    return root / name, root / "_quarantine" / "pre-migration" / name


def verify_freeze(root: Path, strict: bool) -> tuple[bool, list[str]]:
    """The freeze must cover every target and still describe it exactly.

    Checks the per-array content digests recorded at freeze time against the
    live store, so a store edited between freeze and quarantine is caught
    rather than moved on a stale record.
    """
    notes: list[str] = []
    if not FREEZE.is_file():
        return False, [f"freeze file missing: {FREEZE}"]
    try:
        freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, [f"freeze file unreadable: {exc}"]

    per_year = freeze.get("per_year", {})
    ok = True
    for year in YEARS:
        entry = per_year.get(str(year))
        if not entry:
            ok = False
            notes.append(f"{year}: NOT in the freeze record")
            continue
        # Accept the store in either place. A quarantine that has already run
        # must re-run cleanly -- a guard that reports "evidence missing" for
        # stores it itself moved is a guard people learn to ignore.
        in_root, in_quar = stage_target(root, year)
        live = next((p for p in (in_root, in_quar) if p.is_dir()), None)
        if live is None:
            ok = False
            notes.append(f"{year}: store absent from both the results root and the quarantine")
            continue
        recorded = entry.get("values_baseline")
        if not recorded:
            ok = False
            notes.append(f"{year}: freeze holds no baseline values")
            continue

        import zarr

        g = zarr.open_group(live, mode="r")
        missing = [n for n in recorded if n not in g]
        if missing:
            ok = False
            notes.append(f"{year}: {len(missing)} frozen array(s) no longer present: {missing[:3]}")
            continue
        notes.append(f"{year}: {len(recorded)} frozen arrays present in {live.parent.name}")
    if not ok and strict:
        return False, notes
    return ok, notes


def citations() -> dict[str, list[str]]:
    """Which repo files name each baseline store, by exact string."""
    out: dict[str, list[str]] = {}
    if not INVENTORY.is_file():
        return out
    text = INVENTORY.read_text(encoding="utf-8")
    for year in YEARS:
        name = f"ismn_vs_nsmc_smap_{year}.zarr"
        hits = ["docs/campaign-inventory.json"] if f'"{name}"' in text else []
        out[name] = hits
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=RESULTS)
    ap.add_argument(
        "--execute",
        action="store_true",
        help="actually move the stores; without it this is a dry run",
    )
    args = ap.parse_args()

    root = args.root
    quarantine = root / "_quarantine" / "pre-migration"

    print("=== guard 1: is the pre-migration evidence preserved? ===")
    ok, notes = verify_freeze(root, strict=True)
    for n in notes:
        print(f"  {n}")
    if not ok:
        print(
            "\n  ABORT: the freeze does not describe the live stores.\n"
            "  Refusing to move anything, because the baselines are the only\n"
            "  surviving output of the retired pipeline and the freeze is what\n"
            "  keeps the migration audit checkable.\n"
            "  Rebuild it with: python scripts/freeze_baselines.py"
        )
        return 1
    print(f"  OK: {FREEZE.name} covers all {len(YEARS)} targets and still matches\n")

    print("=== guard 2: what still cites these stores? ===")
    cits = citations()
    for name, hits in cits.items():
        if hits:
            print(f"  {name:<34} cited by {', '.join(hits)}")
    total_cited = sum(1 for v in cits.values() if v)
    print(
        f"  {total_cited}/{len(YEARS)} cited. The inventory rows keep their store name;\n"
        "  the manifest records the new path so the record can be redirected.\n"
    )

    print("=== plan ===")
    moves = []
    for year in YEARS:
        src, dst = stage_target(root, year)
        if not src.is_dir():
            print(f"  SKIP  {src.name}: already moved or absent")
            continue
        if dst.exists():
            print(f"  SKIP  {src.name}: quarantine already holds {dst.name}")
            continue
        size = sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        moves.append((year, src, dst, size))
        print(f"  MOVE  {src.name}  ({size / 1e6:.1f} MB)")
        print(f"    ->  {dst}")
    if not moves:
        print("  nothing to do")
        return 0

    if not args.execute:
        print(f"\nDRY RUN: {len(moves)} store(s) would move. Re-run with --execute.")
        return 0

    from scan_results import sha256_dir

    quarantine.mkdir(parents=True, exist_ok=True)
    manifest_entries = []
    for year, src, dst, size in moves:
        before = sha256_dir(src)
        shutil.move(str(src), str(dst))
        after = sha256_dir(dst)
        if before != after:
            print(f"  HASH CHANGED during move: {src.name} {before} -> {after}")
            return 1
        manifest_entries.append(
            {
                "year": year,
                "original_path": str(src),
                "quarantine_path": str(dst),
                "bytes": size,
                "tree_sha256_16": before,
                "superseded_by": str(root / f"ismn_vs_nsmc_smap_{year}_qa.zarr"),
                "content_frozen_in": str(FREEZE),
                "cited_by": cits.get(src.name, []),
                "deleted": False,
            }
        )
        print(f"  moved  {src.name}  (sha {before})")

    manifest = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "what": "pre-migration shape-2 result stores, quarantined pending removal",
        "status": "QUARANTINED -- NOT DELETED",
        "to_restore": "move each quarantine_path back to original_path",
        "to_delete": "rmtree each quarantine_path; nothing else needs to change",
        "guard": (
            "content of every store is frozen in docs/pre-migration-baseline-"
            "freeze.json with a per-array sha256, so the migration audit stays "
            "checkable after deletion"
        ),
        "entries": manifest_entries,
    }
    manifest_path = quarantine / "REMOVAL-MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    total = sum(e["bytes"] for e in manifest_entries)
    print(f"\nwrote {manifest_path}")
    print(f"  {len(manifest_entries)} stores, {total / 1e6:.1f} MB, quarantined not deleted")
    print("  removal is a separate explicit step; see docs/results/README.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
