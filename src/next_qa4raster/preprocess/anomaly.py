"""Sliding-window anomaly transform (stub — implemented in Task 42).

SPEC-preprocess.md § Transforms → Sliding-window anomaly pins the
per-pixel algorithm (rolling per-pixel mean of size ``window_size``,
``min_periods=window_size``, centered or trailing) and the pandas
pseudocode. Task 41 lands only the CDF-matching slice, so this
module exists as the import target the orchestrator's Code Style
(SPEC-preprocess.md § Code Style) requires while the real
implementation is scheduled as Task 42 in ``tasks/todo.md``.

The orchestrator only calls ``anomaly_one_pixel`` when
``SlidingWindowAnomalySpec.enabled`` is true, so a no-op / CDF-only
run never reaches the stub. An enabled-anomaly run fails loudly
rather than silently emitting untransformed data.
"""

from __future__ import annotations

import numpy as np

__all__ = ["anomaly_one_pixel"]


def anomaly_one_pixel(
    cmp_values: np.ndarray,
    window_size: int,
    mode: str,
) -> np.ndarray:
    """Return the comparison column with the rolling-baseline
    anomaly applied, shape-preserving.

    Raises:
        NotImplementedError: always, until Task 42 lands the pandas
            rolling-mean implementation pinned in SPEC-preprocess.md
            § Transforms → Sliding-window anomaly.
    """
    raise NotImplementedError(
        "Sliding-window anomaly is not implemented yet (Task 42 in "
        "tasks/todo.md); see SPEC-preprocess.md § Transforms → "
        "Sliding-window anomaly."
    )
