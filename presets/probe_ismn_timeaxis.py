"""Measure the ISMN in-window time resolution, to size the ``read()`` memory fix.

Task 90 made ``grid`` header-only. The remaining ``read()`` cost is that it
accumulates one Python dict per observation before pivoting (O(rows)).
The fix lands memory at ``T x N x 8``, so ``T`` (the union of in-window,
quality-accepted timestamps across every sensor) is the number that decides
whether that is affordable.

This samples ``.stm`` files across networks and reports the distinct
timestamp set, so ``T`` can be estimated without a multi-hour full read.
Run with the convert venv::

    tools\\convert\\.venv\\Scripts\\python.exe presets\\probe_ismn_timeaxis.py
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools" / "convert" / "src"))

from next_qa4raster_convert.readers.parser_ismn import (  # noqa: E402
    parse_stm_file,
)

SRC = Path("F:/DATA/Data_separate_files_header_19500101_20250801_12406_UABm_20250801")
START = datetime(2010, 1, 1)
END = datetime(2024, 12, 31)

# Files per network to sample. One per network is enough to see the
# resolution distribution; the point is ``T``, not a census.
PER_NETWORK = 1


def main() -> int:
    ts_union: set[datetime] = set()
    intervals: Counter[int] = Counter()
    sampled = 0
    rows_total = 0

    for net_dir in sorted(p for p in SRC.iterdir() if p.is_dir()):
        taken = 0
        for station_dir in sorted(p for p in net_dir.iterdir() if p.is_dir()):
            if taken >= PER_NETWORK:
                break
            for stm in sorted(station_dir.glob("*.stm"))[:PER_NETWORK]:
                if taken >= PER_NETWORK:
                    break
                taken += 1
                header, sensors = parse_stm_file(stm)
                if not header or not sensors:
                    continue
                good = [
                    ts for ts, _v, flag, _o in sensors[0].rows if START <= ts <= END and flag == "G"
                ]
                if not good:
                    continue
                sampled += 1
                rows_total += len(good)
                ts_union.update(good)
                gaps = sorted(b - a for a, b in zip(good, good[1:]))
                if gaps:
                    intervals[gaps[len(gaps) // 2].total_seconds() // 60] += 1

    span_days = (END - START).days
    print(f"files sampled          : {sampled}")
    print(f"in-window G rows       : {rows_total:,}")
    print(f"distinct timestamps    : {len(ts_union):,}")
    print(f"calendar span          : {span_days:,} days")
    if ts_union:
        span_h = (max(ts_union) - min(ts_union)).total_seconds() / 3600
        print(f"observed span          : {span_h:,.0f} h")
        print(f"mean step over span    : {span_h / max(len(ts_union), 1) * 60:.1f} min")
    print("median intra-file gap  :")
    for gap, count in intervals.most_common(8):
        print(f"  {gap:>6} min  x{count}")

    # Extrapolate the full-archive union: assume the finest resolution
    # observed anywhere is available across the whole span.
    finest = min(intervals) if intervals else 1440
    t_est = int(span_days * 24 * 60 / max(finest, 1))
    n_measured = 15_867  # grid points measured by Task 90's run
    print()
    print(f"extrapolated T (span/{finest} min) : {t_est:,}")
    print(f"dense T x N x 8 with N={n_measured:,} : {t_est * n_measured * 8 / 1e9:.1f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
