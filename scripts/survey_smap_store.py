"""Survey the raw SMAP store: coverage, naming, and structural drift.

Two phases, because they have very different costs:

1. **Filename scan (cheap, whole store).** Enumerates every granule,
   parses the date and the embedded product/version tokens, and
   reports coverage, gaps, duplicates and per-year counts. No file is
   opened.

2. **Structure check (sampled, opens files).** Opens a spread of
   granules across the archive and compares the full HDF5 node tree
   + per-dataset shape/dtype/attributes against a reference granule,
   so that a full-store dump can assume a stable schema -- or so the
   exceptions are known up front.

Usage::

    python scripts/survey_smap_store.py F:/DATA/smap
    python scripts/survey_smap_store.py F:/DATA/smap --sample 12
    python scripts/survey_smap_store.py F:/DATA/smap --sample 40 --ref 2017.07.01
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import h5py
import numpy as np

# SMAP_L3_SM_P_E_20170701_R19240_001.h5
NAME_RE = re.compile(
    r"^SMAP_(?P<short>L3_\w+?)_(?P<date>\d{8})_R(?P<release>\w+?)_(?P<seq>\d+)\.h5$"
)


# ---------------------------------------------------------------------------
# phase 1: filename scan
# ---------------------------------------------------------------------------
def scan(root: Path) -> tuple[list[tuple[date, Path, re.Match]], list[tuple[Path, str]]]:
    parsed: list[tuple[date, Path, re.Match]] = []
    problems: list[tuple[Path, str]] = []
    for day_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        files = sorted(day_dir.glob("*.h5"))
        if not files:
            problems.append((day_dir, "day dir has no .h5"))
            continue
        if len(files) > 1:
            problems.append((day_dir, f"{len(files)} granules in one day dir"))
        for f in files:
            m = NAME_RE.match(f.name)
            if not m:
                problems.append((f, "filename does not match the SPL3SMP_E pattern"))
                continue
            try:
                d = datetime.strptime(m["date"], "%Y%m%d").date()
            except ValueError:
                problems.append((f, f"unparseable date {m['date']!r}"))
                continue
            parsed.append((d, f, m))
    return parsed, problems


def report_names(parsed, problems) -> None:
    print("=" * 78)
    print("PHASE 1 — FILENAME SCAN")
    print("=" * 78)
    if not parsed:
        print("  no granules found")
        return

    dates = sorted(d for d, _, _ in parsed)
    print(f"  granules parsed       : {len(parsed)}")
    print(f"  first / last          : {dates[0]} .. {dates[-1]}")
    span_days = (dates[-1] - dates[0]).days + 1
    print(f"  span                  : {span_days} calendar days")
    print(f"  coverage              : {len(set(dates))} distinct days "
          f"({100.0 * len(set(dates)) / span_days:.1f}% of span)")

    dupes = [d for d, n in Counter(dates).items() if n > 1]
    if dupes:
        print(f"  days with >1 granule  : {len(dupes)} -> {sorted(dupes)[:10]}")

    by_year: dict[int, int] = Counter(d.year for d in dates)
    print("  per-year granule count:")
    for y in sorted(by_year):
        # a full year has 365/366 days; show the shortfall explicitly
        ndays = 366 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 365
        print(f"    {y}: {by_year[y]:>4}  (of {ndays} days, {by_year[y] / ndays:5.1%})")

    # Calendar gaps within each year, so a full-store dump knows which
    # timesteps will have no source granule at all.
    print("  missing days per year (a full-store dump must synthesise or skip these):")
    for y in sorted(by_year):
        have = {d for d in dates if d.year == y}
        start, end = min(have), max(have)
        missing = []
        cur = start
        while cur <= end:
            if cur not in have:
                missing.append(cur)
            cur += timedelta(days=1)
        if missing:
            # collapse to runs so a 40-day outage is one line
            runs: list[tuple[date, date]] = []
            for d in missing:
                if runs and d - runs[-1][1] == timedelta(days=1):
                    runs[-1] = (runs[-1][0], d)
                else:
                    runs.append((d, d))
            total = sum((b - a).days + 1 for a, b in runs)
            preview = ", ".join(
                f"{a}" if a == b else f"{a}..{b}" for a, b in runs[:6]
            )
            more = f" (+{len(runs) - 6} more)" if len(runs) > 6 else ""
            print(f"    {y}: {len(missing)} days in {len(runs)} run(s) [{total}d]  {preview}{more}")

    print("  product / release / seq tokens:")
    for field in ("short", "release", "seq"):
        c = Counter(m[field] for _, _, m in parsed)
        for val, n in c.most_common():
            print(f"    {field:<8} = {val:<16} x{n}")

    sizes = np.array([f.stat().st_size for _, f, _ in parsed], dtype="int64")
    print(f"  file size (bytes)     : min={sizes.min():,} "
          f"median={int(np.median(sizes)):,} max={sizes.max():,} "
          f"total={sizes.sum() / 1e12:.3f} TB")
    print(f"  mean size             : {sizes.mean() / 1e6:.1f} MB")

    if problems:
        print(f"  anomalies ({len(problems)}):")
        for p, why in problems[:40]:
            print(f"    {p.name or p}: {why}")
        if len(problems) > 40:
            print(f"    ... and {len(problems) - 40} more")


# ---------------------------------------------------------------------------
# phase 2: structure check
# ---------------------------------------------------------------------------
def _signature(path: Path) -> dict:
    """A comparable fingerprint of a granule's schema (no data reads)."""
    sig: dict = {"groups": {}, "datasets": {}}
    with h5py.File(path, "r") as fh:
        sig["root_attrs"] = sorted(fh.attrs.keys())

        def visit(name, node):
            if isinstance(node, h5py.Group):
                sig["groups"][name] = sorted(node.attrs.keys())
                for child in node:
                    visit(f"{name}/{child}", node[child])
                return

            a = node.attrs
            sig["datasets"][name] = {
                "shape": list(node.shape),
                "dtype": str(node.dtype),
                "attrs": sorted(a.keys()),
                "units": a["units"].decode() if "units" in a else None,
                "fill": float(a["_FillValue"]) if "_FillValue" in a else None,
                "vmin": float(a["valid_min"]) if "valid_min" in a else None,
                "vmax": float(a["valid_max"]) if "valid_max" in a else None,
                "long_name": (
                    a["long_name"].decode() if "long_name" in a else None
                ),
            }

        for name in fh:
            visit(name, fh[name])
    return sig


def report_structure(root: Path, parsed, n_sample: int, ref_day: str | None) -> None:
    print()
    print("=" * 78)
    print("PHASE 2 — STRUCTURE CHECK (sampled)")
    print("=" * 78)
    if not parsed:
        return

    by_date = {d: f for d, f, _ in parsed}
    ref = (Path(ref_day).resolve() if ref_day
           else sorted(by_date.values())[len(by_date) // 2])
    print(f"  reference granule     : {ref.name}")

    base = _signature(ref)
    print(f"  reference schema      : {len(base['groups'])} groups, "
          f"{len(base['datasets'])} datasets")

    # Spread the sample across the archive rather than clustering it.
    dates = sorted(by_date)
    if n_sample >= len(dates):
        picks = dates
    else:
        step = len(dates) / n_sample
        picks = [dates[int(i * step)] for i in range(n_sample)]

    print(f"  sampling {len(picks)} granules across {dates[0]}..{dates[-1]}")
    drift_groups: dict[str, set] = defaultdict(set)
    drift_datasets: dict[str, set] = defaultdict(set)
    for d in picks:
        sig = _signature(by_date[d])
        for key in ("groups", "datasets"):
            b, s = base[key], sig[key]
            for name in b.keys() - s.keys():
                drift_groups[name].add("MISSING")
            for name in s.keys() - b.keys():
                drift_groups[name].add("EXTRA")
            for name in b.keys() & s.keys():
                if b[name] != s[name]:
                    drift_datasets[name].add(
                        tuple(sorted(
                            f"{k}:{b[name][k]!r}->{s[name][k]!r}"
                            for k in b[name]
                            if b[name][k] != s[name][k]
                        ))
                    )
        mark = "." if (not drift_groups and not drift_datasets) else "!"
        print(f"    {d}  {by_date[d].name[:38]:<40} {mark}")

    print()
    if not drift_groups and not drift_datasets:
        print("  RESULT: schema is identical across all sampled granules.")
        print("          A full-store dump can assume one fixed schema.")
    else:
        print("  RESULT: schema DRIFT detected.")
        for name, states in sorted(drift_groups.items()):
            print(f"    group  {name}: {sorted(states)}")
        for name, states in sorted(drift_datasets.items()):
            for s in sorted(states)[:3]:
                print(f"    ds     {name}: {s}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path, help="raw SMAP store root (F:/DATA/smap)")
    ap.add_argument("--sample", type=int, default=10,
                    help="granules to open for the structure check (0 = skip)")
    ap.add_argument("--ref", type=str, default=None,
                    help="reference granule path for the structure check")
    args = ap.parse_args()

    if not args.root.is_dir():
        print(f"not a directory: {args.root}")
        return 2

    parsed, problems = scan(args.root)
    report_names(parsed, problems)
    if args.sample:
        report_structure(args.root, parsed, args.sample, args.ref)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
