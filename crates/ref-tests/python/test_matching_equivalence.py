"""Matching equivalence: ``nearest_indices`` vs the ``neo_qa4raster`` reference.

Task 15 (``ref-tests metric + matching + schema equivalence``) —
SPEC-ref-tests.md § "2. Matching equivalence (Python-side,
per-case)": drive ``next_qa4raster.align.nearest_indices`` and
``neo_qa4raster.adjustments.temporal_match._nearest_indices`` from
Python and assert the outputs are **identical** (not
approximately — identical) on a battery of inputs.

This is the integration-gate version of the battery; the unit-level
battery lives in ``tests/align/test_nearest_indices.py`` (Task 12)
and the two must not drift — if anyone modifies the matching
algorithm without updating both ``align`` and ``neo_qa4raster``,
both suites fail.

Per SPEC-ref-tests.md § Tech Stack, ``neo_qa4raster`` is an
optional dependency of the ref-tests harness: the import is gated
by a skip when the package is not on ``sys.path`` (the reference
is path-installed in this workspace's main ``.venv``, so the
battery runs live here; CI installs it per SPEC-ref-tests.md
Resolved Decision 1).

Regenerating the battery is never needed — the cases are fixed
inputs pinned in this file (SPEC-ref-tests.md § Boundaries
"Always: tests are deterministic").
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster.align._nearest_indices import nearest_indices as ours

# Source-of-truth algorithm. The import is gated so a venv without
# ``neo_qa4raster`` still collects the file (the equivalence
# battery skips with a clear message instead of erroring).
try:
    from neo_qa4raster.adjustments.temporal_match import (
        _nearest_indices as theirs,
    )

    _HAS_NEO = True
except ImportError:  # pragma: no cover - exercised when neo_qa4raster not on PYTHONPATH
    _HAS_NEO = False

#: 1 hour in nanoseconds — the window unit ``AlignedPair.window_hours``
#: converts through (SPEC-align.md § Matching Algorithm).
HOUR_NS = 3_600_000_000_000


# --- self-contained contract (no neo_qa4raster needed) --------------


def test_empty_other_returns_all_minus_one():
    """Empty ``oth_ns`` → every ref row unmatched (-1)."""
    result = ours(
        np.array([1_000, 2_000, 3_000], dtype=np.int64),
        np.array([], dtype=np.int64),
        24 * HOUR_NS,
    )
    assert result.dtype == np.int64
    assert np.array_equal(result, np.array([-1, -1, -1], dtype=np.int64))


def test_output_dtype_is_int64():
    """The matching contract says ``np.int64``; downstream code does
    ``np.searchsorted(oth, best)`` which needs signed semantics."""
    result = ours(
        np.array([100], dtype=np.int64),
        np.array([100], dtype=np.int64),
        1_000,
    )
    assert result.dtype == np.int64


def test_window_zero_selects_exact_matches_only():
    """``window_hours = 0`` ⇒ only exact timestamp matches survive."""
    result = ours(
        np.array([100, 200, 300], dtype=np.int64),
        np.array([100, 201, 305], dtype=np.int64),
        0,
    )
    assert np.array_equal(result, np.array([0, -1, -1], dtype=np.int64))


# --- equivalence battery vs neo_qa4raster ----------------------------

EQUIVALENCE_CASES = [
    pytest.param(
        np.array([0], dtype=np.int64),
        np.array([], dtype=np.int64),
        12.0,
        id="empty-other",
    ),
    pytest.param(
        np.array([0, HOUR_NS, 2 * HOUR_NS], dtype=np.int64),
        np.array([10 * HOUR_NS], dtype=np.int64),
        1.0,
        id="all-out-of-window",
    ),
    pytest.param(
        np.array([100, 200, 300], dtype=np.int64),
        np.array([100, 200, 300], dtype=np.int64),
        12.0,
        id="exact-match-sorted",
    ),
    pytest.param(
        np.array([300, 100, 200], dtype=np.int64),
        np.array([100, 200, 300], dtype=np.int64),
        12.0,
        id="exact-match-unsorted-ref",
    ),
    pytest.param(
        np.array([100], dtype=np.int64),
        np.array([100, 100, 100], dtype=np.int64),
        12.0,
        id="exact-match-with-duplicate-candidates",
    ),
    pytest.param(
        np.array([100, 100], dtype=np.int64),
        np.array([100], dtype=np.int64),
        12.0,
        id="duplicate-ref-rows",
    ),
    pytest.param(
        np.array([100], dtype=np.int64),
        np.array([90, 110], dtype=np.int64),
        1_000,
        id="tie-at-boundary-prefers-lower-index",
    ),
    pytest.param(
        np.array([12 * HOUR_NS], dtype=np.int64),
        np.array([6 * HOUR_NS], dtype=np.int64),
        12.0,
        id="negative-drift-predecessor",
    ),
    pytest.param(
        np.array([0], dtype=np.int64),
        np.array([6 * HOUR_NS], dtype=np.int64),
        12.0,
        id="positive-drift-successor",
    ),
    pytest.param(
        np.array([100, 200, 300], dtype=np.int64),
        np.array([100, 201, 305], dtype=np.int64),
        0.0,
        id="zero-window-strict",
    ),
    pytest.param(
        np.array([0, 100, 200, 300, 400], dtype=np.int64),
        np.array([50, 150, 250, 350, 450], dtype=np.int64),
        12.0,
        id="alternating-drift",
    ),
    pytest.param(
        np.array([1 * HOUR_NS, 5 * HOUR_NS, 23 * HOUR_NS], dtype=np.int64),
        np.array([0, 5 * HOUR_NS, 25 * HOUR_NS], dtype=np.int64),
        12.0,
        id="mix-of-inside-and-edge",
    ),
]


@pytest.mark.skipif(
    not _HAS_NEO,
    reason="neo_qa4raster not on PYTHONPATH; the reference is path-installed "
    "in this workspace's main .venv and installed editable in CI "
    "(SPEC-ref-tests.md Resolved Decision 1)",
)
@pytest.mark.parametrize("ref_ns, oth_ns, win_hours", EQUIVALENCE_CASES)
def test_nearest_indices_matches_neo_qa4raster(ref_ns, oth_ns, win_hours):
    """Both implementations must produce identical output on every
    parametrized case (SPEC-ref-tests.md § "2. Matching
    equivalence": identical, not approximately)."""
    win_ns = int(win_hours * HOUR_NS)
    expected = theirs(ref_ns, oth_ns, win_ns)
    actual = ours(ref_ns, oth_ns, win_ns)

    assert actual.shape == expected.shape
    assert actual.dtype == expected.dtype
    assert np.array_equal(actual, expected), (
        f"align.nearest_indices disagrees with the neo_qa4raster reference on "
        f"ref={ref_ns.tolist()}, oth={oth_ns.tolist()}, win_hours={win_hours}"
    )
