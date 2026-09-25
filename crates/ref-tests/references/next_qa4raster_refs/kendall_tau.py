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
        The Kendall ``τ-b`` between ``x`` and ``y``. Returns ``NaN``
        for empty / single-element inputs.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = x.size
    if n < 2 or n != y.size:
        return float("nan")
    # O(N^2) double loop — matches the audit's rationale that the
    # pairwise-metric pixel data is O(100) points and the formula is
    # clearer than the Knight (1966) merge-sort equivalent. Identical
    # to the Rust kernel's `stats::kendall_tau` helper
    # (`knight_count`'s `O(n^2)` comment notes the same tradeoff).
    concord = 0.0
    discord = 0.0
    for i in range(n):
        xi = x[i]
        yi = y[i]
        for j in range(i + 1, n):
            dx = x[j] - xi
            dy = y[j] - yi
            if dx == 0.0 or dy == 0.0:
                # Tie on either axis → neither concordant nor discordant
                # (τ-b tie semantics: a tied pair contributes 0 to both
                # counts, but the τ-b denominator accounts for the
                # total number of tied pairs via n1, n2 below).
                continue
            if (dx > 0) == (dy > 0):
                concord += 1.0
            else:
                discord += 1.0
    n0 = n * (n - 1) / 2.0
    if n0 == 0.0:
        return float("nan")
    n1 = _tie_count(x)
    n2 = _tie_count(y)
    denom = ((n0 - n1) * (n0 - n2)) ** 0.5
    if denom == 0.0:
        return float("nan")
    tau = (concord - discord) / denom
    return float(max(-1.0, min(1.0, tau)))


def _tie_count(v: np.ndarray) -> float:
    """Sum of ``t_i * (t_i - 1) / 2`` over each tie group of size ``t_i``.

    This is the ``n1`` / ``n2`` term in the τ-b denominator
    correction. Each tied pair is counted once.
    """
    if v.size < 2:
        return 0.0
    counts = np.unique(v, return_counts=True)[1]
    return float((counts * (counts - 1) / 2).sum())