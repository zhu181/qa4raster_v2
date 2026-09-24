"""Per-pixel empirical CDF matching (Task 41).

Implements SPEC-preprocess.md § Transforms → CDF matching. The
reference-of-record algorithm is the per-pixel inverse-CDF lookup
pinned in the spec; this module implements the *midrank* variant
explicitly referenced there:

    The implementation may use ``scipy.stats.rankdata(...,
    method="average")`` (per the ADR-0014 tie-handling precedent)
    and a more careful interpolation; the algorithm above is the
    reference-of-record pinned by ``ref-tests``.

The spec's illustrative use of :func:`numpy.interp` over
``cmp_sorted`` assigns the *leftmost* of a tied value's ranks
(``np.interp`` returns the first matching ``y``), which contradicts
both the pinned hand-computed expectation in
``tests/preprocess/test_cdf_match.py`` and ADR-0014's midrank
convention. We therefore compute the fractional rank directly with
two :func:`numpy.searchsorted` calls — ``(left + right - 1) / 2 /
(n - 1)`` — which equals ``np.interp`` for distinct values and the
ADR-0014 midrank for ties. No ``scipy`` dependency is introduced
(AGENTS.md "Ask first": new dependency), so this stayed inside the
approved stack.

Public surface: ``match_one_pixel`` (SPEC-preprocess.md § Code
Style).
"""

from __future__ import annotations

import numpy as np

__all__ = ["match_one_pixel"]


def match_one_pixel(
    ref_train: np.ndarray,
    cmp_train: np.ndarray,
    cmp_values: np.ndarray,
    n_bins: int,
) -> np.ndarray:
    """Apply empirical CDF matching to one pixel's comparison column.

    Args:
        ref_train: Finite reference values at the training rows.
            Filtered to finite by the caller (NaN contributes zero
            density, per SPEC-preprocess.md § Edge cases).
        cmp_train: Finite comparison values at the training rows.
        cmp_values: Comparison values at **all** rows, shape ``(T,)``.
        n_bins: Number of quantile bins used to discretize the
            reference's empirical inverse-CDF. Validated ``>= 2``
            by the orchestrator.

    Returns:
        A new ``(T,)`` float array, shape-identical to
        ``cmp_values``. NaN comparison rows emit NaN. Degenerate
        training windows (fewer than two finite values on either
        side) emit NaN for the whole column — the caller records
        that as a ``preprocess_warnings`` entry.

    Notes:
        The inverse-CDF table is ``ref_sorted[floor(q * (n - 1))]``
        for ``q`` in ``linspace(0, 1, n_bins + 1)`` — the spec's
        discrete climatology. Out-of-window comparison values still
        map cleanly: the ranks are clipped to ``[0, 1]`` and the
        table lookup is defined at both endpoints.
    """
    out = np.zeros(np.shape(cmp_values), dtype=np.float64)
    out[:] = np.nan
    if ref_train.size < 2 or cmp_train.size < 2:
        # Degenerate training window: no usable climatology.
        return out

    ref_sorted = np.sort(ref_train)
    cmp_sorted = np.sort(cmp_train)

    qs = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(
        (qs * (ref_sorted.size - 1)).astype(np.int64),
        0,
        ref_sorted.size - 1,
    )
    ref_quantile_table = ref_sorted[idx]

    # Fractional rank (midrank on ties, per ADR-0014).
    left = np.searchsorted(cmp_sorted, cmp_values, side="left")
    right = np.searchsorted(cmp_sorted, cmp_values, side="right")
    ranks = (left + right - 1) / 2.0 / (cmp_sorted.size - 1)
    ranks = np.clip(ranks, 0.0, 1.0)

    new_vals = np.interp(ranks, qs, ref_quantile_table)
    out[:] = new_vals
    out[np.isnan(cmp_values)] = np.nan
    return out
