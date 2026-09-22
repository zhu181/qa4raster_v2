"""Per-metric simpler-Python reference for ``kendall_tau``.

Implements the algorithm described in
[`ADR-0014`](../../docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md):

- Kendall's ``τ-b`` (``scipy.stats.kendalltau`` semantics).
- scipy-style **average ranks** for ties.

Encodes the divergence from pytesmo's documented behaviour (or, more
precisely, encodes the pytesmo behaviour the Rust kernel intentionally
matches per ADR-0014).

Task 21 creates this stub; Task 22 fills in the body.
"""

from __future__ import annotations

import numpy as np


def compute(x: np.ndarray, y: np.ndarray) -> float:
    """Kendall τ-b rank correlation, scipy-style averaged ranks on ties.

    Parameters
    ----------
    x, y : np.ndarray
        1-D arrays of equal length; the per-pixel reference and
        comparison series for one pairwise call.

    Returns
    -------
    float
        The Kendall ``τ-b`` between ``x`` and ``y``.
    """
    raise NotImplementedError("Task 22 will implement this")
