"""Task 131: build the remaining 2017-2021 quarterly stores.

Each quarter runs in its **own subprocess**. Within one process the
interpreter would not necessarily return 15 GiB to the OS between
quarters, so a sequential loop in a single process would peak on the
sum of whatever the allocator chose to keep — the one thing the sizing
runs were designed to rule out. A subprocess also isolates a failure:
one bad quarter does not abandon the other nineteen.

2017-Q1 is already built and verified; `--skip-built` leaves it alone.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores")
PRESET = Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")
SUMMARY = OUT / "build_summary.json"
PY = Path(sys.executable)

QUARTERS = [
    (y, q) for y in range(2017, 2022) for q in (1, 2, 3, 4)
]


def quarter_bounds(y: int, q: int) -> tuple[str, str]:
    """Calendar-correct quarter bounds.

    The first attempt used a hand-written days-in-month table, which had
    June at 31 and December at 30 and had no notion of leap years — so
    2017-Q2 asked convert for `2017-06-31` and the build refused. The
    last day of a month is `calendar.monthrange`'s job, not this file's.
    """
    import calendar

    start_month = 3 * (q - 1) + 1
    if q == 4:
        end_month = 12
    else:
        end_month = start_month + 2
    last = calendar.monthrange(y, end_month)[1]
    return f"{y}-{start_month:02d}-01", f"{y}-{end_month:02d}-{last:02d}"


def build_one(y: int, q: int) -> dict:
    start, end = quarter_bounds(y, q)
    tag = f"{y}q{q}"
    store = OUT / f"smap_qa_{tag}.zarr"
    cfg = OUT / f"{tag}.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)

    blob = json.loads(PRESET.read_text(encoding="utf-8"))
    blob.pop("_doc", None)
    blob["time_range"] = [start, end]
    blob["output"] = str(store)
    blob["idempotency"] = "off"
    cfg.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    t0 = time.time()
    proc = subprocess.run(
        [
            str(PY), "-c",
            "import json,sys\n"
            "from next_qa4raster_convert.config import load_config\n"
            "from next_qa4raster_convert.converter import convert\n"
            "d = convert(load_config(sys.argv[1]), dense=False)\n"
            "print('TIMESTEPS', d.n_timesteps, 'PIXELS', d.n_pixels)\n",
            str(cfg),
        ],
        cwd=str(Path(__file__).resolve().parents[1] / "tools" / "convert"),
        capture_output=True,
        text=True,
    )
    el = time.time() - t0
    tail = [ln for ln in proc.stdout.splitlines() if ln.startswith("TIMESTEPS")]
    ok = proc.returncode == 0 and bool(tail)
    steps = pixels = None
    if ok:
        _, steps, _, pixels = tail[-1].split()
        steps, pixels = int(steps), int(pixels)
    size = (
        sum(f.stat().st_size for f in store.rglob("*") if f.is_file()) / 1024**2
        if store.exists()
        else 0.0
    )
    rec = {
        "quarter": tag,
        "range": [start, end],
        "ok": ok,
        "timesteps": steps,
        "pixels": pixels,
        "size_mib": round(size, 1),
        "wall_s": round(el),
        "stderr_tail": proc.stderr.strip().splitlines()[-1:] if proc.returncode else [],
    }
    return rec


def main() -> int:
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted", flush=True)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    if SUMMARY.exists():
        results = json.loads(SUMMARY.read_text(encoding="utf-8"))
    done = {r["quarter"] for r in results if r["ok"]}

    print(f"building {len(QUARTERS)} quarters ({len(done)} already done)", flush=True)
    total_mib = 0.0
    for i, (y, q) in enumerate(QUARTERS, 1):
        tag = f"{y}q{q}"
        if tag in done:
            store = OUT / f"smap_qa_{tag}.zarr"
            sz = sum(f.stat().st_size for f in store.rglob("*") if f.is_file()) / 1024**2
            print(f"  [{i:2d}/{len(QUARTERS)}] {tag}  skip (already built, {sz:.0f} MiB)", flush=True)
            total_mib += sz
            continue
        rec = build_one(y, q)
        results.append(rec)
        SUMMARY.write_text(json.dumps(results, indent=2), encoding="utf-8")
        total_mib += rec["size_mib"]
        mark = "OK  " if rec["ok"] else "FAIL"
        print(
            f"  [{i:2d}/{len(QUARTERS)}] {mark} {tag}  T={rec['timesteps']} "
            f"N={rec['pixels']}  {rec['size_mib']:.0f} MiB  {rec['wall_s']}s"
            + (f"  {rec['stderr_tail']}" if not rec["ok"] else ""),
            flush=True,
        )

    ok_n = sum(1 for r in results if r["ok"])
    print(f"\n{ok_n}/{len(QUARTERS)} quarters built, {total_mib / 1024:.2f} GiB total", flush=True)
    if ok_n != len(QUARTERS):
        print("INCOMPLETE", flush=True)
        return 1
    print("ALL QUARTERS BUILT", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
