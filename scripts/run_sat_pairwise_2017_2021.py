"""Run the satellite-vs-satellite validation panel 1 needs, 2017-2021.

Panel 1 is blocked because the only satellite-vs-satellite result store
covers seven days (2017w01), and `check_correlation_noise.py` shows a
per-pixel correlation from seven points has a sampling sd of 0.50 -- the
map's texture is sampling noise. This produces the long window that
makes it interpretable: sampling sd falls to 0.023 at 1826 days.

**NSMC vs SMAP only.** The `validate/sat_pairwise_2017.json` preset also
carries FY-3B/FY-3C, and including them would roughly double the wall
clock. No panel in docs/intent/nsmc-paper-figures.md asks for a
satellite-vs-satellite FY-3 map, so paying twice for data nothing reads
is the wrong trade. The FY-3 stores are listed here for a follow-up run.

**Per year, not one run.** The inputs are yearly zarr stores
(`nsmc_2017.zarr`, `smap_qa_2017.zarr`, ...), so each year is its own
run. That also makes the job resumable: a year that already produced a
store is skipped, so killing this and restarting loses at most one year
rather than all five.

Usage:

    python scripts/run_sat_pairwise_2017_2021.py --dry-run
    python scripts/run_sat_pairwise_2017_2021.py

Progress goes to `logs/sat_pairwise_2017_2021.log` as well as stdout.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = Path(r"F:\DATA\zarr\results")
DATASET_CACHE = RESULTS / "datasets"
LOG = REPO / "logs" / "sat_pairwise_2017_2021.log"

YEARS = (2017, 2018, 2019, 2020, 2021)
NSMC = Path(r"F:\DATA\zarr")
SMAP_QA = Path(r"F:\DATA\smap_qa_stores")

# The five metrics the 2017w01 store carries. `nrmsd` would be the better
# choice for a map -- dimensionless, so wet and dry regions are directly
# comparable -- but the satellite stores do not carry it; only the
# 13-metric shape-2 point-reference stores do. Adding it is cheap relative
# to the run, so the question is whether the kernel supports it in scope
# "pairwise" at all.
METRICS = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]


def build_config(year: int, output: Path) -> dict:
    """One year's config. Paths are checked by the caller, not invented here."""
    nsmc = NSMC / f"nsmc_{year}.zarr"
    smap = SMAP_QA / f"smap_qa_{year}.zarr"
    for path in (nsmc, smap):
        if not path.is_dir():
            raise FileNotFoundError(f"input store missing: {path}")
    return {
        "version": 1,
        "reference": {
            "short_name": "nsmc",
            "dataset_zarr": str(nsmc).replace("\\", "/"),
            "variable": "sm",
        },
        "comparisons": [
            {
                "short_name": "smap",
                "dataset_zarr": str(smap).replace("\\", "/"),
                "variable": "sm_am",
                "window_hours": 24.0,
            }
        ],
        "metrics": {"scope": "pairwise", "pairwise": METRICS},
        "time_range": [f"{year}-01-01", f"{year}-12-31"],
        "output": str(output).replace("\\", "/"),
    }


def log(message: str) -> None:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%SZ")
    line = f"[{stamp}] {message}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run_year(year: int, *, dry_run: bool, overwrite: bool) -> tuple[bool, float]:
    output = RESULTS / f"sat_pairwise_{year}_qa.zarr"
    config_path = REPO / "logs" / f"sat_pairwise_{year}_qa.json"
    config = build_config(year, output)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    cmd = [
        sys.executable,
        "-m",
        "next_qa4raster",
        "validate",
        str(config_path),
        "--output",
        str(output),
        "--dataset-cache",
        str(DATASET_CACHE),
    ]
    # An either/or here has to be built as a branch, not as a conditional
    # expression inside the list: `"--dry-run" if dry_run else "--log-level", "INFO"`
    # appends `INFO` unconditionally, and the dry run fails on an
    # unrecognised argument -- which is exactly what it did, in 1 second,
    # rather than after four years of compute.
    if dry_run:
        cmd.append("--dry-run")
    else:
        cmd += ["--log-level", "INFO"]
    if overwrite:
        cmd.append("--overwrite")

    started = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=REPO,
        capture_output=not dry_run,
        text=True,
    )
    elapsed = time.monotonic() - started
    if proc.returncode != 0:
        stderr = getattr(proc, "stderr", "") or ""
        log(f"  {year} FAILED after {elapsed:.0f}s\n{stderr[-3000:]}")
        return False, elapsed
    if not dry_run and proc.stdout:
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(proc.stdout)
    return True, elapsed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dry-run", action="store_true", help="parse and plan every year, compute nothing"
    )
    ap.add_argument(
        "--overwrite", action="store_true", help="re-run align even if the pair-aligned zarrs exist"
    )
    ap.add_argument("--years", type=int, nargs="*", default=list(YEARS))
    args = ap.parse_args()

    log(f"=== sat_pairwise {args.years} ({'dry-run' if args.dry_run else 'compute'}) ===")

    todo = []
    for year in args.years:
        output = RESULTS / f"sat_pairwise_{year}_qa.zarr"
        if output.exists() and not args.overwrite and not args.dry_run:
            log(f"  {year}: store exists, skipping (pass --overwrite to redo)")
            continue
        todo.append(year)

    if not todo:
        log("nothing to do")
        return 0

    # Validate every config before spending days on the first one. A typo
    # in year 5's path should fail in seconds, not after four years of
    # compute.
    log(f"dry-run on {len(todo)} config(s)")
    for year in todo:
        ok, _ = run_year(year, dry_run=True, overwrite=args.overwrite)
        log(f"  {year} {'parses' if ok else 'FAILED'}")
        if not ok:
            return 1
    if args.dry_run:
        log("dry-run complete; nothing computed")
        return 0

    log(f"computing {len(todo)} year(s): {todo}")
    grand = 0.0
    for i, year in enumerate(todo, 1):
        log(f"[{i}/{len(todo)}] {year} starting")
        ok, elapsed = run_year(year, dry_run=False, overwrite=args.overwrite)
        grand += elapsed
        if ok:
            log(
                f"[{i}/{len(todo)}] {year} done in {elapsed / 60:.1f} min "
                f"(elapsed total {grand / 3600:.1f} h)"
            )
        else:
            log(
                f"[{i}/{len(todo)}] {year} FAILED; stopping so the failure "
                "is visible rather than buried under four more days of logs"
            )
            return 1

    log(f"all done in {grand / 3600:.1f} h")
    return 0


if __name__ == "__main__":
    sys.exit(main())
