"""Trace NSMC-vs-SMAP agreement through the year, to separate two effects.

The full-year median r of +0.864 and the 2017w01 value of +0.350 differ
for two reasons that this run has not separated:

1. Sampling noise. At 7 days the sampling sd of r is 0.50; at 365 days it
   is 0.053. Much of the January number was noise, and it has left.
2. Season. 2017-01-01..07 is snow and frozen soil, where a thermal-
   infrared retrieval behaves very differently from an active-microwave
   one. January may be a genuine worst case for NSMC specifically.

A 7-day window cannot separate them on its own -- every short window is
noisy. But it can be compared *against the year*, and a window in a
milder season should come in well above +0.350 even though it carries the
same sampling noise. If it does not, the January weakness is real and
seasonal. If it does, January was noise plus a genuinely bad week and the
two are partly the same thing.

Four 7-day windows, one per quarter boundary, against the same inputs.
Each costs ~15 minutes.

    python scripts/run_sat_pairwise_seasonal.py --dry-run
    python scripts/run_sat_pairwise_seasonal.py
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
LOG = REPO / "logs" / "sat_pairwise_seasonal.log"

#: Week-long windows at the start of each season. Deliberately not
#: mid-season: the point is to sample seasonal regimes, not to average
#: them, and the first week of a month is the closest the yearly stores
#: get to a season boundary without a separate monthly build.
WINDOWS = {
    "jan": ("2017-01-01", "2017-01-07"),
    "apr": ("2017-04-01", "2017-04-07"),
    "jul": ("2017-07-01", "2017-07-07"),
    "oct": ("2017-10-01", "2017-10-07"),
}

METRICS = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]


def log(message: str) -> None:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%SZ")
    line = f"[{stamp}] {message}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def build_config(label: str, window: tuple[str, str], output: Path) -> dict:
    return {
        "version": 1,
        "reference": {
            "short_name": "nsmc",
            "dataset_zarr": f"F:/DATA/zarr/nsmc_2017.zarr",
            "variable": "sm",
        },
        "comparisons": [
            {
                "short_name": "smap",
                "dataset_zarr": "F:/DATA/smap_qa_stores/smap_qa_2017.zarr",
                "variable": "sm_am",
                "window_hours": 24.0,
            }
        ],
        "metrics": {"scope": "pairwise", "pairwise": METRICS},
        "time_range": list(window),
        "output": str(output).replace("\\", "/"),
    }


def run_one(label: str, window: tuple[str, str], *, dry_run: bool) -> bool:
    output = RESULTS / f"sat_pairwise_2017_seasonal_{label}.zarr"
    config_path = REPO / "logs" / f"sat_pairwise_seasonal_{label}.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(build_config(label, window, output), indent=2), encoding="utf-8"
    )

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
    if dry_run:
        cmd.append("--dry-run")
    else:
        cmd += ["--log-level", "INFO"]

    started = time.monotonic()
    proc = subprocess.run(cmd, cwd=REPO, capture_output=not dry_run, text=True)
    if proc.returncode != 0:
        log(f"  {label} FAILED: {getattr(proc, 'stderr', '')[-1500:]}")
        return False
    log(f"  {label} {window[0]}..{window[1]} ok in {(time.monotonic() - started) / 60:.1f} min")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="*", default=list(WINDOWS))
    args = ap.parse_args()

    labels = [w for w in args.only if w in WINDOWS]
    log(f"=== seasonal trace {labels} ({'dry-run' if args.dry_run else 'compute'}) ===")

    todo = []
    for label in labels:
        output = RESULTS / f"sat_pairwise_2017_seasonal_{label}.zarr"
        if output.exists() and not args.dry_run:
            log(f"  {label}: exists, skipping")
            continue
        todo.append(label)
    if not todo:
        log("nothing to do")
        return 0

    for label in todo:
        if not run_one(label, WINDOWS[label], dry_run=True):
            return 1
    if args.dry_run:
        log("dry-run complete")
        return 0

    for i, label in enumerate(todo, 1):
        log(f"[{i}/{len(todo)}] {label}")
        if not run_one(label, WINDOWS[label], dry_run=False):
            return 1
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
