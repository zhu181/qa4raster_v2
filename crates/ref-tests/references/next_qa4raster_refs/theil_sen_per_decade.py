"""Per-metric simpler-Python reference for ``theil_sen_per_decade``.

Implements the algorithm described in
[`ADR-0012`](../../docs/decisions/0012-handrolled-theil-sen-year-axis.md):

- Hand-rolled **Julian-year axis** via ``1970 + epoch_seconds /
  31_557_600`` (the Julian-year approximation), so the per-metric ref
  reproduces the Rust kernel's year axis without depending on
  ``chrono`` or ``time``.
- **Median of pairwise slopes** ``(y_j - y_i) / (x_j - x_i)`` — the
  textbook Theil-Sen estimator matching ``scipy.stats.theilslopes``.
- Slope scaled by **10** (the "per-decade" convention documented by
  ``neo_qa4raster.indicators.stability.theil_sen_per_decade``).

Applies uniformly to all three stability metrics
(``bulk|slopeR``, ``bulk|slopeBIAS``, ``bulk|slopeurmsd``) because
they share the same kernel per
``docs/audits/per-metric-classification.md``.

Task 21 creates this stub; Task 23 fills in the body.
"""

from __future__ import annotations

import numpy as np


# ---------------------------------------------------------------------------
# Constants mirroring the Rust kernel's ``DatasetStore`` year-decoding.
# ---------------------------------------------------------------------------

#: Seconds in one Julian year (365.25 days). Matches
#: ``DatasetStore::SECONDS_PER_YEAR = 31_557_600.0`` in
#: ``crates/rust-core/src/dataset/mod.rs``.
_SECONDS_PER_YEAR: float = 31_557_600.0

#: Unix-epoch reference year for the year-decoding helper. Matches
#: ``DatasetStore::EPOCH_YEAR = 1970.0``.
_EPOCH_YEAR: float = 1970.0


def compute(values: np.ndarray, times_ns: np.ndarray) -> float:
    """Theil–Sen slope per decade on a Julian-year axis.

    Parameters
    ----------
    values : np.ndarray
        1-D array of per-pixel time-series values (one of ``R``,
        ``BIAS``, or ``urmsd`` — the kernel is the same for all three
        stability metrics).
    times_ns : np.ndarray
        1-D array of equal length holding timestamps in nanoseconds
        since the Unix epoch (``int64``). The per-metric ref
        reproduces the Rust kernel's hand-rolled Julian-year axis
        (``1970 + epoch_seconds / 31_557_600``) so the comparison is
        apples-to-apples.

    Returns
    -------
    float
        The median-of-pairwise-slopes slope, scaled by 10 (the
        "per-decade" convention). Returns ``NaN`` when fewer than 2
        valid pairs are available (singleton input, mismatched lengths,
        or all values/years are NaN) or when all pairwise slopes are
        undefined (every pair is tied on the time axis).
    """
    values = np.asarray(values, dtype=float)
    times_ns = np.asarray(times_ns, dtype=np.int64)
    n = values.size
    if n < 2 or n != times_ns.size:
        return float("nan")

    # Drop NaN pairs (matches ``scipy.stats.theilslopes`` with
    # ``nan_policy='omit'`` and the Rust kernel's
    # ``stats::theil_sen_per_decade`` filter).
    valid = ~(np.isnan(values) | np.isnan(times_ns.astype(np.float64)))
    if not valid.any():
        return float("nan")
    values = values[valid]
    times_ns = times_ns[valid]
    m = values.size
    if m < 2:
        return float("nan")

    # Hand-rolled Julian-year axis (ADR-0012): ``1970 + epoch_seconds /
    # 31_557_600``. The ±12-hour drift over any 50-year span is well
    # within the metric's tolerance for slopes expressed per decade.
    years = _EPOCH_YEAR + (times_ns.astype(np.float64) / 1.0e9) / _SECONDS_PER_YEAR

    # Pairwise slopes via the O(N^2) double loop. Fine for N ≈ 100
    # (the stability metric's per-pixel series size).
    slopes: list[float] = []
    for i in range(m):
        yi = years[i]
        vi = values[i]
        for j in range(i + 1, m):
            dy = years[j] - yi
            if dy == 0.0:
                # Time-axis tie — slope is infinite; skip the pair
                # (matches the Rust kernel's
                # ``if dx.abs() > 0.0`` guard).
                continue
            slopes.append((values[j] - vi) / dy)
    if not slopes:
        return float("nan")

    # Median (R-type-7, ``method='linear'``) — matches the Rust
    # kernel's hand-rolled ``stats::quantile(sorted_x, 0.5)`` and
    # ``numpy.median``'s default.
    median_slope = float(np.median(np.array(slopes)))

    # Per-decade scaling (the "per-decade" convention used by
    # ``neo_qa4raster.indicators.stability.theil_sen_per_decade``).
    return median_slope * 10.0
