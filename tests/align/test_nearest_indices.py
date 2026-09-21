"""Unit tests for the ported ``nearest_indices`` matching algorithm.

Task 12 (align scaffold + matching algorithm) — Acceptance
criterion: ``_nearest_indices.py`` is byte-equivalent (modulo
comments and the file location) to
``neo_qa4raster.adjustments.temporal_match._nearest_indices``.

These tests pin that contract by:

- covering every edge case in the acceptance criterion list
  (empty other, all out-of-window, exact match, ties, negative
  drift, positive drift);
- parametrizing a battery of (ref, cmp) cases and asserting the
  local implementation agrees with the upstream
  ``neo_qa4raster`` implementation (Task 12 verification: "The
  new ``nearest_indices`` produces identical output to the
  ``neo_qa4raster`` original on every parametrized case").

The upstream comparison is the one place the local module is
allowed to import ``neo_qa4raster`` (SPEC-align.md § Boundaries:
"ref-tests is the one place that compares; it imports both").
We do it here too because Task 12's verification depends on it.
"""

from __future__ import annotations

import numpy as np
import pytest

# Sanity-check that the local port exists when this test file is
# collected. The actual import lives inside each test so that a
# missing module gives a clear ImportError with the local module
# name, not a confusing "fixture not found" stack trace.
import next_qa4raster.align._nearest_indices as local  # noqa: F401

# Source-of-truth algorithm, imported only in the equivalence
# test below. SPEC-align.md § Boundaries: "Import from
# neo_qa4raster at runtime" is forbidden, so the import lives
# under a conditional skip if the package is not installed in
# the active venv (which is the case in this project's main
# venv — neo_qa4raster is path-installed in tools/convert's
# venv, not the root).
try:
    from neo_qa4raster.adjustments.temporal_match import (
        _nearest_indices as upstream,
    )

    _HAS_NEO = True
except ImportError:  # pragma: no cover - exercised when neo_qa4raster not on PYTHONPATH
    _HAS_NEO = False


# Helper: 1 ns = 1; window_hours → ns is window * 3_600_000_000_000
# per `SPEC-align.md` § Matching Algorithm. We keep this literal
# here so the test is self-contained and does not depend on
# implementation internals.
HOUR_NS = 3_600_000_000_000


def test_empty_other_returns_all_minus_one():
    """Empty ``oth_ns`` → every ref row unmatched (-1)."""
    ref = np.array([1_000, 2_000, 3_000], dtype=np.int64)
    oth = np.array([], dtype=np.int64)
    win = 24 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert result.dtype == np.int64
    assert result.shape == ref.shape
    assert np.array_equal(result, np.array([-1, -1, -1], dtype=np.int64))


def test_all_out_of_window_returns_all_minus_one():
    """No ref row has a candidate inside ±win → all -1."""
    ref = np.array([0, 100, 200], dtype=np.int64)
    oth = np.array([10 * HOUR_NS, 11 * HOUR_NS], dtype=np.int64)
    win = 1 * HOUR_NS  # 1 h window — ref is hours away from cmp

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([-1, -1, -1], dtype=np.int64))


def test_exact_match_returns_each_index():
    """Exact equality → index in ``oth_ns`` of that value."""
    ref = np.array([100, 300, 200], dtype=np.int64)  # unsorted on purpose
    oth = np.array([100, 200, 300], dtype=np.int64)
    win = 12 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    # 100 → 0, 300 → 2, 200 → 1
    assert np.array_equal(result, np.array([0, 2, 1], dtype=np.int64))


def test_ties_prefer_lower_index():
    """Tie at the boundary: np.argmin returns the first (=lower)
    index. The neo_qa4raster algorithm relies on this; pin it so a
    future change to ``np.argmin`` semantics (e.g. via a custom
    argmin in a JIT) trips the test."""
    ref = np.array([100], dtype=np.int64)
    # both candidates 90 and 110 are 10 ns from ref[0] → tie.
    oth = np.array([90, 110], dtype=np.int64)
    win = 1_000

    result = local.nearest_indices(ref, oth, win)

    assert result.shape == (1,)
    assert result[0] == 0, "tie at boundary must break toward the lower index"


def test_negative_drift_picks_predecessor():
    """Comparison runs *before* the reference (negative drift)."""
    # cmp time = T-6h, ref time = T. win = 12h, so cmp is inside
    # the window. searchsorted(oth, ref) returns 1; candidate (ins-1)=0
    # is the only one in-bounds and should be selected.
    ref = np.array([12 * HOUR_NS], dtype=np.int64)
    oth = np.array([6 * HOUR_NS], dtype=np.int64)
    win = 12 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([0], dtype=np.int64))


def test_positive_drift_picks_successor():
    """Comparison runs *after* the reference (positive drift)."""
    # cmp time = T+6h, ref time = T. win = 12h, so cmp is inside
    # the window. searchsorted returns 0; only the successor (ins=0)
    # is a candidate and should be selected.
    ref = np.array([0], dtype=np.int64)
    oth = np.array([6 * HOUR_NS], dtype=np.int64)
    win = 12 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([0], dtype=np.int64))


def test_window_zero_is_allowed_and_strict():
    """``window_hours = 0`` ⇒ only exact timestamp matches.

    Per SPEC-align.md Resolved Decisions OQ2: ``window_hours=0`` is
    allowed. With ``win_ns = 0`` the only candidates that satisfy
    ``diffs[argmin] <= win_ns`` are exact matches; everything else
    falls out and the result is -1.
    """
    ref = np.array([100, 200, 300], dtype=np.int64)
    oth = np.array([100, 201, 305], dtype=np.int64)
    win = 0

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([0, -1, -1], dtype=np.int64))


def test_output_dtype_is_int64():
    """The contract says ``np.int64``; downstream code does
    ``np.searchsorted(oth, best)`` and friends which require
    signed integer semantics."""
    ref = np.array([100], dtype=np.int64)
    oth = np.array([100], dtype=np.int64)

    result = local.nearest_indices(ref, oth, 1_000)

    assert result.dtype == np.int64


# --- equivalence battery -------------------------------------------


# Cases chosen so they exercise all six edge cases plus some
# mixed reality. Each row is (ref_ns, oth_ns, win_hours) →
# expected best-index array.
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
        id="exact-match-with-duplicates",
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


@pytest.mark.parametrize("ref_ns, oth_ns, win_hours", EQUIVALENCE_CASES)
def test_matches_neo_qa4raster_reference(ref_ns, oth_ns, win_hours):
    """The local implementation must produce identical output to
    ``neo_qa4raster.adjustments.temporal_match._nearest_indices``
    on every parametrized case.

    Skipped (with a clear message) if ``neo_qa4raster`` is not on
    the active ``sys.path`` — which is the case in this project's
    main venv. ``tools/convert`` ships its own venv with
    ``neo_qa4raster`` path-installed; running this test from the
    convert venv keeps the equivalence coverage honest without
    changing the main venv's dep set.
    """
    if not _HAS_NEO:
        pytest.skip(
            "neo_qa4raster not on PYTHONPATH; run from tools/convert's venv "
            "or install it to enable equivalence coverage"
        )

    win_ns = int(win_hours * HOUR_NS)
    expected = upstream(ref_ns, oth_ns, win_ns)
    actual = local.nearest_indices(ref_ns, oth_ns, win_ns)

    assert actual.shape == expected.shape
    assert actual.dtype == expected.dtype
    assert np.array_equal(actual, expected), (
        f"local nearest_indices disagrees with neo_qa4raster reference on "
        f"ref={ref_ns.tolist()}, oth={oth_ns.tolist()}, win_hours={win_hours}"
    )
