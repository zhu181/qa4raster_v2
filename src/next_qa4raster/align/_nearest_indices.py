"""Temporal matching: closest-pair within a tolerance window.

Copied verbatim (modulo comments and location) from
``neo_qa4raster.adjustments.temporal_match._nearest_indices``.

The algorithm is the same ``np.searchsorted`` + 2-candidate walk
as the upstream implementation; it stays on NumPy because the time
indices are 1-D scalars (a few hundred bytes per side) — moving
them to torch would buy us nothing. The contract pinned by
``SPEC-align.md`` § Matching Algorithm requires that this
implementation produces identical output to the upstream
``neo_qa4raster`` implementation on every shared fixture. The
unit tests in ``tests/align/test_nearest_indices.py`` enforce
that contract.
"""

from __future__ import annotations

import numpy as np


def nearest_indices(
    ref_ns: np.ndarray,
    oth_ns: np.ndarray,
    win_ns: int,
) -> np.ndarray:
    """For each ``ref_ns`` value, return the index in ``oth_ns`` whose value
    is closest to it and within ±win_ns. Returns ``-1`` when no candidate
    falls inside the window.

    The implementation is the same ``np.searchsorted`` + 2-candidate walk as
    before; it stays on NumPy because the time indices are 1-D scalars
    (a few hundred bytes per side) — moving them to torch would buy us
    nothing.
    """
    if oth_ns.size == 0:
        return np.full(ref_ns.shape, -1, dtype=np.int64)
    ins = np.searchsorted(oth_ns, ref_ns)
    t_ref = ref_ns.shape[0]
    best = np.full(t_ref, -1, dtype=np.int64)
    for i in range(t_ref):
        candidates: list[int] = []
        if ins[i] - 1 >= 0:
            candidates.append(ins[i] - 1)
        if ins[i] < oth_ns.shape[0]:
            candidates.append(ins[i])
        if not candidates:
            continue
        diffs = np.abs(np.asarray([oth_ns[c] - ref_ns[i] for c in candidates]))
        argmin = int(np.argmin(diffs))
        if diffs[argmin] <= win_ns:
            best[i] = candidates[argmin]
    return best
