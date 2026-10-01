"""Survey the FY-3C and FY-3D archives before spending compute on them.

Task 86. This is the same read-level survey that decided Task 85's year
list for FY-3B: count distinct days per year per pass, and report
coverage, so partial archive years are dropped before any convert runs
rather than after.

FY-3 carries two passes (ascending / descending), so a year can be
"complete" in file count while missing a whole pass. The per-pass
breakdown is the check that catches that; a year-total does not.
"""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from pathlib import Path

ARCHIVE = Path("F:/DATA/验证数据/卫星数据")
# FY3{sat}_MWRI_{pass}_{date}.TIFF
NAME = re.compile(r"^FY3(?P<sat>[BCD])_MWRI_(?P<pass>[A-Z]+)_(?P<date>\d{8})\.TIFF$", re.I)


def days_in(year: int) -> int:
    return 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sats", default="C,D")
    args = ap.parse_args()

    for sat in [s.strip().upper() for s in args.sats.split(",") if s.strip()]:
        root = ARCHIVE / f"FY3{sat}"
        print(f"\n=== FY-3{sat}  ({root}) ===")
        if not root.exists():
            print("  archive root missing")
            continue

        by_year: dict[int, dict] = defaultdict(lambda: defaultdict(set))
        unmatched: list[str] = []
        total = 0
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            total += 1
            m = NAME.match(p.name)
            if not m:
                unmatched.append(p.name)
                continue
            y = int(m.group("date")[:4])
            by_year[y][m.group("pass").upper()].add(m.group("date"))

        print(f"files seen: {total}   filename-matched: {total - len(unmatched)}")
        if unmatched:
            print(f"  unmatched names ({len(unmatched)}): {unmatched[:5]}")

        passes = sorted({p for d in by_year.values() for p in d})
        print(f"passes present: {passes}")
        print(
            f"\n{'year':<6}{'days':>6}{'of':>6}  {'cov':>7}  " + "".join(f"{p:>8}" for p in passes)
        )
        print("-" * (28 + 8 * len(passes)))
        for y in sorted(by_year):
            all_days = set().union(*by_year[y].values())
            n = len(all_days)
            exp = days_in(y)
            cov = 100.0 * n / exp
            mark = "" if n == exp else "  <-- INCOMPLETE"
            per = "".join(f"{len(by_year[y].get(p, ())):>8}" for p in passes)
            print(f"{y:<6}{n:>6}{exp:>6}  {cov:>6.1f}%  {per}{mark}")
            if n != exp:
                # Name the gaps; a bare count does not say which days or
                # whether the gap is one pass or both.
                from datetime import date, timedelta

                have = {d for d in all_days}
                d0 = date(y, 1, 1)
                missing = []
                for i in range(exp):
                    dd = (d0 + timedelta(days=i)).strftime("%Y%m%d")
                    if dd not in have:
                        missing.append(dd)
                if len(missing) <= 8:
                    print(f"        missing: {', '.join(missing)}")
                else:
                    print(f"        missing {len(missing)} days: {missing[:4]} ... {missing[-2:]}")

        full = [y for y in sorted(by_year) if len(set().union(*by_year[y].values())) == days_in(y)]
        print(f"\nfull years: {full if full else '(none)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
