"""Resumable, one-year-at-a-time archive sweep (Tasks 118 / 119).

Builds one slice per product-year, then verifies each one before moving
on. Designed to be **killed and restarted freely**: every completed year
is a self-contained slice on disk, and a year is skipped when its slice
already exists and passes `verify`. An interrupted run costs at most the
year it was in the middle of.

    python scripts/sweep.py --product nsmc
    python scripts/sweep.py --product nsmc --years 2002 2003 --overwrite
    python scripts/sweep.py --product nsmc --dry-run

**One year at a time, on purpose.** The archiver's peak memory is one
decoded raster (1800 x 3600 float32 = 25.9 MB) plus the compressor's
buffers, independent of the year's length. Running a whole product's
years concurrently would multiply that for no throughput gain on a
single disk, and it would make a crash lose several hours instead of
one. Throughput is I/O-bound on `F:` anyway.

Exit code 0 only if every requested year ends verified.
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

#: product -> (slice root on F:, expected filename template)
SLICE_ROOTS = {
    "nsmc": "F:/DATA/archive/nsmc",
    "fy3b": "F:/DATA/archive/fy3b",
    "fy3c": "F:/DATA/archive/fy3c",
    "fy3d": "F:/DATA/archive/fy3d",
}

#: FY-3 slices carry the pass letter; NSMC does not.
PASS_LETTER = {"fy3b": "A", "fy3c": "D", "fy3d": "A"}


def slice_name(product: str, year: int) -> str:
    letter = PASS_LETTER.get(product)
    return f"{product}_{year}_{letter}.zarr" if letter else f"{product}_{year}.zarr"


def source_bytes(config_path: Path) -> int:
    """Total bytes the manifest should account for, from the source files."""
    blob = json.loads(config_path.read_text(encoding="utf-8"))
    root = Path(blob["source_path"])
    pattern = blob["variables"][0]["source"]["pattern"]
    return sum(p.stat().st_size for p in root.glob(pattern))


def dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, choices=sorted(SLICE_ROOTS))
    parser.add_argument("--years", type=int, nargs="*", default=None)
    parser.add_argument(
        "--overwrite", action="store_true", help="rebuild slices that already exist"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="report what would be built; write nothing"
    )
    args = parser.parse_args(argv)

    configs = sorted(PRESET_DIR.glob(f"{args.product}_*.json"))
    if not configs:
        print(f"no configs for {args.product} in {PRESET_DIR}", file=sys.stderr)
        return 2
    if args.years:
        wanted = {f"{args.product}_{y}.json" for y in args.years}
        configs = [c for c in configs if c.name in wanted]
        if not configs:
            print("none of the requested years have a config", file=sys.stderr)
            return 2

    root = Path(SLICE_ROOTS[args.product])
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    print(f"product   : {args.product}")
    print(f"config dir: {PRESET_DIR}")
    print(f"slice root: {root}")
    print(f"years     : {len(configs)}")
    print()

    built = skipped = failed = 0
    ratios: list[tuple[str, float]] = []
    started = time.time()

    for config_path in configs:
        year = int(config_path.stem.rsplit("_", 1)[1])
        name = slice_name(args.product, year)
        out = root / name
        label = f"{args.product} {year}"

        if out.is_dir() and not args.overwrite:
            code, text = run(
                [sys.executable, "-m", "next_qa4raster_archive", "verify", "--output", str(out)]
            )
            if code == 0:
                print(f"  skip   {label}  (exists, verify OK)")
                skipped += 1
                ratios.append((label, ratio_for(config_path, out)))
                continue
            print(f"  rebuild {label}  (exists but verify failed)")
            print("    " + text.strip().splitlines()[-1][:160])

        if args.dry_run:
            print(f"  would build {label} -> {out}")
            continue

        root.mkdir(parents=True, exist_ok=True)
        log = LOG_DIR / f"archive_{args.product}_{year}.log"
        t0 = time.time()
        code, text = run(
            [
                sys.executable,
                "-m",
                "next_qa4raster_archive",
                "preserve",
                "--config",
                str(config_path),
                "--output",
                str(out),
            ]
        )
        elapsed = time.time() - t0
        log.write_text(text, encoding="utf-8")

        if code != 0:
            print(f"  FAIL   {label}  build failed after {elapsed / 60:.1f} min")
            print("    " + text.strip().splitlines()[-1][:160] if text.strip() else "")
            print(f"    log: {log}")
            failed += 1
            continue

        code, vtext = run(
            [sys.executable, "-m", "next_qa4raster_archive", "verify", "--output", str(out)]
        )
        if code != 0:
            print(f"  FAIL   {label}  verify failed")
            print("    " + vtext.strip().splitlines()[-1][:160])
            failed += 1
            continue

        r = ratio_for(config_path, out)
        ratios.append((label, r))
        built += 1
        print(f"  ok     {label}  {elapsed / 60:5.1f} min  ratio {r:.4f}x")

    if ratios and not args.dry_run:
        print()
        print("compression ratio (archive / source):")
        for label, r in ratios:
            print(f"  {label:<16} {r:.4f}x")
        total_src = total_dst = 0
        for config_path in configs:
            year = int(config_path.stem.rsplit("_", 1)[1])
            out = root / slice_name(args.product, year)
            if out.is_dir():
                total_dst += dir_bytes(out)
                total_src += source_bytes(config_path)
        if total_src:
            print(
                f"  {'TOTAL':<16} {total_dst / total_src:.4f}x  "
                f"({total_src / 1e9:.1f} GB -> {total_dst / 1e9:.1f} GB)"
            )

    print()
    print(
        f"built {built}, skipped {skipped}, failed {failed}, "
        f"{(time.time() - started) / 60:.1f} min elapsed"
    )
    return 0 if failed == 0 else 1


def ratio_for(config_path: Path, out: Path) -> float:
    src = source_bytes(config_path)
    return (dir_bytes(out) / src) if src else float("nan")


if __name__ == "__main__":
    raise SystemExit(main())
