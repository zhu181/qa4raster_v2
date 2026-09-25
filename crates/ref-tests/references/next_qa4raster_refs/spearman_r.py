"""Per-metric simpler-Python reference for ``spearman_r``.

Implements the algorithm described in
[`ADR-0014`](../../docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md):

- scipy-style **average ranks** for ties (``scipy.stats.rankdata(method='average')``).
- Pearson correlation of the averaged ranks.

Encodes the divergence from pytesmo's documented behaviour (or, more
precisely, encodes the pytesmo behaviour the Rust kernel intentionally
matches per ADR-0014).

Task 21 creates this stub; Task 22 fills in the body.
"""

from __future__ import annotations

import numpy as np


def compute(x: np.ndarray, y: np.ndarray) -> float:
    """Spearman rank correlation, scipy-style averaged ranks on ties.

    Parameters
    ----------
    x, y : np.ndarray
        1-D arrays of equal length; the per-pixel reference and
        comparison series for one pairwise call.

    Returns
    -------
    float
        The Spearman ``ρ`` between ``x`` and ``y`` with averaged ranks.
        Returns ``NaN`` for empty / single-element inputs or when
        either averaged-rank vector has zero variance (the Pearson
        denominator collapses to zero).
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = x.size
    if n < 2 or n != y.size:
        return float("nan")
    rx = _average_ranks(x)
    ry = _average_ranks(y)
    return _pearson(rx, ry)


def _average_ranks(v: np.ndarray) -> np.ndarray:
    """scipy-style ``rankdata(v, method='average')`` in plain NumPy.

    For each unique value, every index that value occupies in the
    sorted order gets the **mean of those 1-based integer positions**.
    Tied values therefore all get the same (fractional) rank; unique
    values get the matching integer rank.

    Algorithm: stable sort by value (``kind='mergesort'`` matches
    scipy's stable order on ties), then walk the sorted array and
    collapse each run of equal values into one averaged rank.
    """
    order = np.argsort(v, kind="mergesort")  # stable on equal values
    sorted_v = v[order]
    ranks = np.empty(n := v.size, dtype=float)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_v[j + 1] == sorted_v[i]:
            j += 1
        # Positions i..j inclusive (0-based) → 1-based (i+1)..(j+1);
        # the mean of those integer ranks is (i + j) / 2 + 1.
        avg = (i + j) / 2.0 + 1.0
        ranks[order[i : j + 1]] = avg
        i = j + 1
    return ranks


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    """Population Pearson ``r`` (no ``ddof`` correction).

    Matches the Rust kernel's ``stats::pearson_r`` (population
    covariance divided by population stddev product). Returns
    ``NaN`` when either input has zero variance — which is what
    happens when an averaged-rank vector collapses to a constant
    (the whole input was tied).
    """
    n = x.size
    if n < 2:
        return float("nan")
    mx = x.mean()
    my = y.mean()
    dx = x - mx
    dy = y - my
    num = float((dx * dy).sum())
    sx2 = float((dx * dx).sum())
    sy2 = float((dy * dy).sum())
    denom = (sx2 * sy2) ** 0.5
    if denom == 0.0:
        return float("nan")
    r = num / denom
    # Match scipy/R: clamp to [-1, 1] to mop up floating-point drift
    # on perfectly correlated / anti-correlated inputs.
    return float(max(-1.0, min(1.0, r)))