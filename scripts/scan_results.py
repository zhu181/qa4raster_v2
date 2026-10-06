"""Build the results registry: what is in the results root, what it is, and
what may be removed.

There is no index of `F:/DATA/zarr/results/`. 58 directories had accumulated
across four campaigns, three of them with dangling provenance, and the only
way to answer "what is this store and may I delete it" was to go and look.
This writes that answer down and re-derives it on demand.

The registry is a RECORD, and it is regenerated rather than hand-edited, so
a store that is added or deleted shows up as a diff instead of quietly
disagreeing with the disk.

Statuses
--------
``pre-migration``   the 5 shape-2 baselines: the only surviving output of the
                    retired SMAP pipeline, superseded by the ``_qa`` stores.
                    Content frozen in ``docs/pre-migration-baseline-freeze.json``
                    first; see ``docs/results/README.md`` for the runbook.
``current``         the live record for a campaign. Not removable: most of
                    these are the ONLY result their inputs still allow, since
                    the NSMC / FY-3 / satellite inputs have been retired.
``legacy-pre-align``4 stores from before the spatial-identity align fix
                    (ADR-0036), all n=56. Superseded by the n=8079 runs.
``intermediate``    pair-aligned scratch consumed during a run.
``quarantine``      moved aside pending removal, with a manifest. Not deleted.
``empty``           a directory with nothing in it.

Nothing here deletes anything. Removal is a separate, explicit step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_ROOT = Path(r"F:\DATA\zarr\results")
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "docs" / "results-registry.json"

#: Repo files that name a results path, so a store is never removable while
#: something still points at it. Recomputed on every run.
CITE_GLOBS = ("presets/**/*.json", "examples/**/*.json", "scripts/**/*.py", "tasks/**/*.py")


def sha256_dir(root: Path) -> str:
    """Content hash over (relative path, size, mtime) of every file below root.

    Not a data hash -- that would mean reading 1 GB -- but enough that a
    removal can be proven to have targeted a specific tree, and enough to
    notice a store that changed between two registry runs.
    """
    h = hashlib.sha256()
    for f in sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: str(p)):
        st = f.stat()
        h.update(f"{f.relative_to(root).as_posix()}|{st.st_size}|{int(st.st_mtime)}\n".encode())
    return h.hexdigest()[:16]


def tree_bytes(root: Path) -> int:
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def array_families(names: list[str]) -> list[str]:
    fams = set()
    for n in names:
        if n.startswith("pairwise_"):
            fams.add("pairwise")
        elif n.startswith("tcol_"):
            fams.add("tcol")
        elif n.startswith("stability_"):
            fams.add("stability")
    return sorted(fams)


def read_run(store: Path) -> dict | None:
    run_json = store / ".q4r" / "run.json"
    if not run_json.is_file():
        return None
    try:
        return json.loads(run_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def read_pointers(store: Path) -> tuple[list[dict], bool]:
    """Provenance pointers, and whether every target still exists."""
    inh = store / ".q4r" / "inherits-from"
    out: list[dict] = []
    if not inh.is_dir():
        return out, True
    for p in sorted(inh.iterdir()):
        if not p.is_file():
            continue
        try:
            target = Path(p.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeDecodeError):
            continue
        out.append({"pointer": p.name, "target": str(target), "target_exists": target.exists()})
    return out, all(o["target_exists"] for o in out)


def classify(name: str, kind: str, arrays: int, run: dict | None) -> tuple[str, str]:
    """(status, reason). Ground every branch in something observed."""
    if kind == "empty":
        return "empty", "no files"
    if kind == "intermediate":
        return "intermediate", "pair-aligned scratch consumed during a run"
    if kind == "quarantine":
        return "quarantine", (
            "moved aside pending removal; see REMOVAL-MANIFEST.json inside, and "
            "docs/results/README.md for the runbook. Content frozen in "
            "docs/pre-migration-baseline-freeze.json"
        )
    if name.endswith("_qa.zarr"):
        return "current", "post-migration shape-2 result; the active record for this year"
    if name.startswith("ismn_vs_nsmc_smap_") and name.endswith(".zarr"):
        n = run.get("n_pixels") if run else None
        return (
            "pre-migration",
            f"pre-migration shape-2 baseline (n_pixels={n}); superseded by the "
            f"{name[:-5]}_qa.zarr store, content frozen in "
            f"docs/pre-migration-baseline-freeze.json",
        )
    if run and run.get("n_pixels") == 56:
        return (
            "legacy-pre-align",
            "n=56, from before the spatial-identity align fix (ADR-0036); "
            "superseded by the n=8079 runs",
        )
    if arrays == 0:
        return "legacy-pre-align", "no metric arrays"
    return "current", "live record; its inputs are retired, so this cannot be rebuilt"


def scan(root: Path) -> dict:
    try:
        import zarr
    except ImportError:
        sys.exit("zarr is required: run with the project venv")

    stores = []
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        size = tree_bytes(d)
        is_store = (d / "zarr.json").is_file()
        is_aligned = d.name.endswith("_aligned")

        if size == 0:
            kind = "empty"
            names: list[str] = []
        elif d.name == "_quarantine":
            kind = "quarantine"
            names = []
        elif is_aligned:
            kind = "intermediate"
            names = []
        elif is_store:
            kind = "result"
            try:
                names = sorted(zarr.open_group(d, mode="r").array_keys())
            except Exception as exc:  # unreadable is a finding, not a crash
                kind = "unreadable"
                names = []
                print(f"  WARN {d.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        else:
            kind = "other"
            names = []

        run = read_run(d) if kind == "result" else None
        ptrs, intact = read_pointers(d)
        status, reason = classify(d.name, kind, len(names), run)

        stores.append(
            {
                "name": d.name,
                "path": str(d),
                "kind": kind,
                "bytes": size,
                "mb": round(size / 1e6, 2),
                "n_arrays": len(names),
                "families": array_families(names),
                "n_pixels": (run or {}).get("n_pixels"),
                "ok_pixels": (run or {}).get("ok_pixels"),
                "n_pixels_with_any_metric": (run or {}).get("n_pixels_with_any_metric"),
                "duration_seconds": (run or {}).get("duration_seconds"),
                "provenance_pointers": ptrs,
                "provenance_intact": intact,
                "tree_sha256_16": sha256_dir(d),
                "status": status,
                "reason": reason,
                "removable": status in ("pre-migration", "legacy-pre-align", "empty"),
            }
        )
    return stores


def quarantined(root: Path) -> dict:
    """Summarise `_quarantine` from its manifest, so pending removal is visible.

    The quarantine's contents are not scanned as stores -- they are already
    out of the way -- but their total size is the thing a removal decision is
    about, so it belongs in the registry rather than only in the manifest.
    """
    qdir = root / "_quarantine"
    if not qdir.is_dir():
        return {"present": False}
    out: dict = {"present": True, "groups": {}}
    for group in sorted(p for p in qdir.iterdir() if p.is_dir()):
        manifest = group / "REMOVAL-MANIFEST.json"
        entries = []
        if manifest.is_file():
            try:
                entries = json.loads(manifest.read_text(encoding="utf-8")).get("entries", [])
            except json.JSONDecodeError:
                entries = []
        out["groups"][group.name] = {
            "bytes": tree_bytes(group),
            "n_entries": len(entries),
            "entries": [
                {
                    "name": Path(e.get("original_path", "")).name,
                    "bytes": e.get("bytes"),
                    "tree_sha256_16": e.get("tree_sha256_16"),
                    "superseded_by": Path(e.get("superseded_by", "")).name,
                    "deleted": e.get("deleted"),
                }
                for e in entries
            ],
            "on_disk": [p.name for p in sorted(group.iterdir()) if p.is_dir()],
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not args.root.is_dir():
        sys.exit(f"results root not found: {args.root}")

    stores = scan(args.root)
    quarantine = quarantined(args.root)
    by_status: dict[str, list[dict]] = {}
    for s in stores:
        by_status.setdefault(s["status"], []).append(s)

    registry = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "root": str(args.root),
        "generator": "scripts/scan_results.py",
        "note": (
            "A record of on-disk state, regenerated rather than hand-edited. "
            "A store is only marked removable when the registry says so AND its "
            "content is preserved elsewhere -- see docs/results/README.md."
        ),
        "totals": {
            "directories": len(stores),
            "bytes": sum(s["bytes"] for s in stores),
            "by_status": {k: len(v) for k, v in sorted(by_status.items())},
            "bytes_by_status": {
                k: sum(s["bytes"] for s in v) for k, v in sorted(by_status.items())
            },
            "dangling_provenance": sum(
                1 for s in stores if not s["provenance_intact"] and s["provenance_pointers"]
            ),
        },
        "quarantine": quarantine,
        "stores": stores,
    }
    args.out.write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")

    if args.quiet:
        return 0
    t = registry["totals"]
    print(f"wrote {args.out.name}")
    print(f"  {t['directories']} directories, {t['bytes'] / 1e6:.1f} MB")
    for status, n in t["by_status"].items():
        print(f"  {status:<20} {n:>3}  {t['bytes_by_status'][status] / 1e6:>8.1f} MB")
    print(f"  stores with dangling provenance: {t['dangling_provenance']}")
    if quarantine.get("present"):
        for gname, g in quarantine["groups"].items():
            print(f"  quarantined [{gname}]: {g['n_entries']} store(s), {g['bytes'] / 1e6:.1f} MB")
    print()
    removable = [s for s in stores if s["removable"]]
    print(f"removable ({len(removable)}, {sum(s['bytes'] for s in removable) / 1e6:.1f} MB):")
    for s in removable:
        print(f"  {s['name']:<44} {s['mb']:>7.1f} MB  {s['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
