"""The single place convert's time-axis convention is applied.

`convert` writes every output `time` array as **int64 nanoseconds since
the Unix epoch**, with naive timestamps read as UTC
(`specs/SPEC-convert.md` § Resolved Decisions OQ1 = A). That is also the
contract `rust-core`'s ``DatasetStore.time_ns: Vec<i64>`` reads.

Anything in this package that needs epoch nanoseconds — the writer, and
the FY-3 temporal-compositing window in
:mod:`next_qa4raster_convert.readers.geo_raster_file` — must come
through :func:`to_time_ns`. The alternative, ``DatetimeIndex.asi8``,
reports in the index's *own* resolution, which is not a stable unit:
pandas 3 builds a ``DatetimeIndex`` from naive ``datetime`` objects as
``datetime64[us]``, so an unqualified ``asi8`` yields microseconds and
comparisons against nanosecond values are silently a factor of 1000
wrong (see rev E of the spec).

This module is a leaf: it imports nothing from the rest of the package,
so both :mod:`~next_qa4raster_convert.converter` (which drives the
readers) and the reader modules can depend on it without a cycle.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np

__all__ = ["format_time_ns", "to_time_ns"]


def to_time_ns(times: Any) -> np.ndarray:
    """Convert a pandas ``DatetimeIndex`` into ``(T,)`` int64 ns since epoch.

    Timezone-aware timestamps are normalised to UTC; naive ones are
    treated as UTC (convert's contract, SPEC-convert.md OQ1 = A).
    Matches the ``1970-01-01T00:00:00`` epoch used across the pipeline.
    """
    if hasattr(times, "tz") and times.tz is not None:
        times = times.tz_convert("UTC").tz_localize(None)
    return np.asarray(times.to_numpy(dtype="datetime64[ns]")).astype(np.int64)


def format_time_ns(ns: int) -> str:
    """Format an int64-ns epoch timestamp as an ISO-8601 UTC string.

    The inverse of :func:`to_time_ns`, for the human-facing places a
    timestamp has to be rendered: `merge`'s provenance sidecar and its
    dry-run report. Microsecond precision — the same resolution
    ``datetime`` offers, and finer than any campaign product's cadence
    (daily or hourly).
    """
    seconds, remainder = divmod(int(ns), 1_000_000_000)
    moment = datetime.fromtimestamp(seconds, tz=UTC).replace(microsecond=remainder // 1_000)
    return moment.isoformat()
