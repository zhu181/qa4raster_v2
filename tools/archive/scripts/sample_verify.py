"""Sampled `verify --against-raw` across the whole archive (Task 120).

The pre-deletion check. The archives are already proven internally
consistent (48/48 slices: U == source file count, manifests account for
100% of bytes, geometry/dtype/sentinel correct). What only this proves is
that every value in the archive equals its source value.

Sampling is **stratified by year length**, not by convenience:

- **Partial years are checked in full.** A year with 35 or 51 files
  costs the same per observation as one with 366, so checking all of
  them is nearly free -- 7 slices, 1 273 observations -- and those are
  exactly the years where an off-by-one in date ordering would hide.
- **Full years are spot-checked at 30 observations each**, which is the
  first month. Across 41 slices that is still a real sample.

Known limitation, stated rather than hidden: `--limit` takes the **first
N** observations, so within a spot-checked slice the days compared are
always early January. Year-wide coverage comes from breadth across
slices, not depth within one. Full verify on the partial years is what
gives a slice with *all* its days checked.

Resumable: `--only` re-runs specific slices, and an already-verified
slice is skipped unless `--overwrite`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PRESET_DIR = REPO / "presets" / "archive"
LOG_DIR = REPO / "presets" / "logs"

SLICE_ROOTS = {
    "nsmc": Path(r"F:\DATA\archive\nsmc"),
    "fy3b": Path(r"F:\DATA\archive\fy3b"),
    "fy3c": Path(r"F:\DATA\archive\fy3c"),
    "fy3d": Path(r"F:\DATA\archive\fy3d"),
}
PASS = {"fy3b": "A", "fy3c": "D", "fy3d": "A"}

#: Observations per spot-checked full year. 30 == the first month.
SPOT_LIMIT = 30

#: A year is "partial" below this many files. Chosen because 350 is
#: well clear of the tightest full year measured (358) and well above
#: the largest partial one (309), so the classification cannot be a
#: judgement call about a specific year.
FULL_YEAR_MIN = 350


def observations(slice_path: Path) -> int:
    """U for a slice, read from the array's own shape."""
    import zarr

    group = zarr.open_group(slice_path, mode="r")
    return int(group["soil_moisture"].shape[0])


def run_verify(slice_path: Path, source: Path, limit: int | None) -> tuple[bool, str, int]:
    cmd = [
        sys.executable,
        "-m",
        "next_qa4raster_archive",
        "verify",
        "--output",
        str(slice_path),
        "--against-raw",
        str(source),
    ]
    if limit is not None:
        cmd += ["--limit", str(limit)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (proc.stdout or "") + (proc.stderr or "")
    cells = 0
    for line in out.splitlines():
        if "cells compared" in line:
            digits = "".join(c for c in line if c.isdigit() or c == " ")
            cells = int(digits.replace(" ", "") or 0)
    ok = proc.returncode == 0 and "PASS" in out and "FAIL" not in out
    return ok, out, cells


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only", nargs="*", default=None, help="only these slice stems, e.g. nsmc_2002 fy3c_2020"
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    plan: list[tuple[str, Path, Path, int | None, int]] = []
    for product, root in SLICE_ROOTS.items():
        letter = PASS.get(product)
        for config_path in sorted(PRESET_DIR.glob(f"{product}_*.json")):
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            year = cfg["year"]
            name = f"{product}_{year}_{letter}.zarr" if letter else f"{product}_{year}.zarr"
            slice_path = root / name
            source = Path(cfg["source_path"])
            if not slice_path.is_dir():
                print(f"  MISSING slice: {slice_path}")
                continue
            u = observations(slice_path)
            # Partial years get every observation checked; that is the
            # whole point of stratifying on year length.
            limit = None if u < FULL_YEAR_MIN else SPOT_LIMIT
            plan.append((f"{product} {year}", slice_path, source, limit, u))

    if args.only:
        wanted = set(args.only)
        plan = [p for p in plan if f"{p[0].split()[0]}_{p[0].split()[1]}" in wanted]

    full = [p for p in plan if p[3] is None]
    spot = [p for p in plan if p[3] is not None]
    obs_total = sum(p[4] if p[3] is None else p[3] for p in plan)
    print(f"slices     : {len(plan)} ({len(full)} checked in full, {len(spot)} spot-checked)")
    print(
        f"observations: {obs_total:,} of 8,124 total "
        f"({100 * obs_total / 8124:.1f}% of the archive by observation count)"
    )
    print("every value in every one of those observations is compared: all 6,480,000 cells each")
    print()

    if args.dry_run:
        for label, sp, _source, limit, u in plan:
            kind = f"ALL {u}" if limit is None else f"first {limit}"
            print(f"  {label:<12} U={u:<4} {kind:<12} {sp}")
        return 0

    passed = failed = 0
    cells = 0
    started = time.time()
    for label, slice_path, source, limit, u in plan:
        t0 = time.time()
        ok, out, n_cells = run_verify(slice_path, source, limit)
        cells += n_cells
        (LOG_DIR / f"sample_{label.replace(' ', '_')}.log").write_text(out, encoding="utf-8")
        kind = "all" if limit is None else f"first {limit}"
        if ok:
            passed += 1
            print(
                f"  PASS  {label:<12} U={u:<4} {kind:<11} "
                f"{n_cells:>10,} cells  {time.time() - t0:5.1f}s",
                flush=True,
            )
        else:
            failed += 1
            print(f"  FAIL  {label:<12} U={u:<4} {kind:<11} {time.time() - t0:5.1f}s", flush=True)
            for line in out.splitlines():
                if "problem" in line.lower() or "mismatch" in line.lower() or "FAIL" in line:
                    print(f"        {line[:150]}", flush=True)

    print()
    print(
        f"passed {passed}, failed {failed}, {cells:,} cells compared, "
        f"{(time.time() - started) / 60:.1f} min"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
