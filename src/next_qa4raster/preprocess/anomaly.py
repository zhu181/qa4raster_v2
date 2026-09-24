"""Per-pixel sliding-window anomaly (Task 42).

Implements SPEC-preprocess.md § Transforms → Sliding-window anomaly. The
normative algorithm is the spec's pseudocode:

    s = pd.Series(cmp_values)
    baseline = s.rolling(
        window=window_size,
        center=(mode == "centered"),
        min_periods=window_size,   # require the window to be full
    ).mean()
    return (s - baseline).to_numpy()

``pandas`` is the spec-chosen implementation for this transform
(SPEC-preprocess.md § Tech Stack: "Anomaly baseline |
``pandas.Series.rolling`` (centered or trailing) — window semantics are
well-defined, NaN-aware, and reproducible"). ``min_periods=window_size``
requires a full window, so the baseline is NaN at the edges and the
output "adds" NaNs there: the output's NaN pattern is a **superset** of
the input's, never identical to it.

Edge-NaN geometry produced by pandas (and therefore by this module):

- centered: the first ``window_size // 2`` rows and the last
  ``(window_size - 1) // 2`` rows have an incomplete window;
- trailing: the first ``window_size - 1`` rows have an incomplete
  window, and there is no tail band.

The prose parenthetical in SPEC-preprocess.md § Transforms →
Sliding-window anomaly describes the centered tail band as
``ceil(window_size / 2)`` rows; pandas' centered geometry is one row
shorter (``ceil(w / 2) - 1``) because a window of size ``w`` is centered
with offsets ``[-w // 2, ..., w - w // 2 - 1]``. The spec labels the
pseudocode as the algorithm, so the pseudocode governs and the tests pin
the pandas geometry. Flagged in the Task 42 report rather than silently
"fixed" in the spec.

Public surface: ``anomaly_one_pixel`` (SPEC-preprocess.md § Code Style).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = ["anomaly_one_pixel"]

#: The two supported window modes (SPEC-preprocess.md § Public Python
#: Surface, ``SlidingWindowAnomalySpec.mode``). The dataclass's
#: ``Literal`` type already constrains callers; the runtime check is
#: defence in depth for the internal surface.
_VALID_MODES = frozenset({"centered", "trailing"})


def anomaly_one_pixel(
    cmp_values: np.ndarray,
    window_size: int,
    mode: str,
) -> np.ndarray:
    """Return the comparison column with the rolling-baseline anomaly applied.

    Subtracts a full-window rolling mean of size ``window_size`` from the
    column. Shape-preserving: a ``(T,)`` input returns a ``(T,)`` float64
    array. Where the rolling baseline is NaN (the window-edge bands
    described in the module docstring) the result is NaN; where the source
    value is NaN the result is NaN regardless.

    Args:
        cmp_values: One pixel's comparison column, shape ``(T,)``.
            Consumed read-only.
        window_size: Rolling-window length in rows. Must be ``>= 1``;
            ``window_size == 1`` is the degenerate identity (the output is
            zeros for finite input — centered and trailing are then
            equivalent). A ``window_size`` larger than ``T`` makes every
            window incomplete, so the whole column is NaN.
        mode: ``"centered"`` (symmetric window around the current row) or
            ``"trailing"`` (causal: rows ``<= current_row`` only).

    Returns:
        A new ``(T,)`` float64 array. The NaN pattern is a superset of the
        input's (source NaNs plus the edge bands).

    Raises:
        ValueError: ``window_size < 1``, or ``mode`` is not one of
            ``"centered"`` / ``"trailing"``.

    Notes:
        The orchestrator validates ``window_size >= 1`` before calling
        (SPEC-preprocess.md § Transforms → Sliding-window anomaly,
        § Edge cases: "rejected at parameter validation with
        ``ValueError``"); the check is repeated here as defence in depth.
    """
    if window_size < 1:
        raise ValueError(f"window_size must be >= 1, got {window_size}")
    if mode not in _VALID_MODES:
        raise ValueError(f"mode must be one of {sorted(_VALID_MODES)}, got {mode!r}")

    values = np.asarray(cmp_values, dtype=np.float64)
    series = pd.Series(values)
    baseline = series.rolling(
        window=window_size,
        center=(mode == "centered"),
        min_periods=window_size,  # require the window to be full
    ).mean()
    return np.asarray((series - baseline).to_numpy(), dtype=np.float64)
