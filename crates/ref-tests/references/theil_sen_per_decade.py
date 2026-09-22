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
        "per-decade" convention).
    """
    raise NotImplementedError("Task 23 will implement this")
