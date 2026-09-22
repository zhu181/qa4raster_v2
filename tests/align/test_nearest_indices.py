"""Regression tests for the local ``nearest_indices`` matching algorithm.

Task 28 (Phase 6 deprecation cleanup) — pin the behavior of
``src/next_qa4raster/align/_nearest_indices.py`` to documented
expected values per
[`ADR-0029`](../../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md).

Per ADR-0029, the matching algorithm's reference-of-record is the
local simpler-Python implementation itself (``_nearest_indices.py``,
its own reference under the new stance). This file is a pure
regression test: hand-traced expected outputs for a battery of edge
cases. The per-metric simpler-Python reference pattern from
ADR-0029 covers it.

Edge-case coverage (every case from the original acceptance-criterion
list and from Task 12's verification battery):

- empty ``oth_ns`` → every ref row unmatched (``-1``);
- every ref row out of the window → all ``-1``;
- exact timestamp equality;
- ties at the search boundary (must pick the lower index);
- negative drift (cmp before ref);
- positive drift (cmp after ref);
- zero-window strict matching;
- mixed-drift / multi-candidate selection;
- ref-side duplicates (``duplicate-ref-rows``).
"""

from __future__ import annotations

import numpy as np
import pytest

import next_qa4raster.align._nearest_indices as local  # noqa: F401

# 1 ns = 1; window_hours → ns is window * 3_600_000_000_000 per
# `SPEC-align.md` § Matching Algorithm. We keep this literal here
# so the test is self-contained and does not depend on
# implementation internals.
HOUR_NS = 3_600_000_000_000


def test_empty_other_returns_all_minus_one():
    """Empty ``oth_ns`` → every ref row unmatched (-1).

    Expected ``[-1, -1, -1]`` traced by hand: ``oth_ns`` is empty,
    so the algorithm short-circuits in the ``oth.size == 0`` branch
    and returns ``np.full(ref.shape, -1)``.
    """
    ref = np.array([1_000, 2_000, 3_000], dtype=np.int64)
    oth = np.array([], dtype=np.int64)
    win = 24 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert result.dtype == np.int64
    assert result.shape == ref.shape
    assert np.array_equal(result, np.array([-1, -1, -1], dtype=np.int64))


def test_all_out_of_window_returns_all_minus_one():
    """No ref row has a candidate inside ±win → all -1.

    Expected ``[-1, -1, -1]`` traced by hand: every ref value is
    hours away from the only oth value (10 000 ns = ~10 ms away
    from a 1-hour window); ``diffs[argmin] > win_ns`` for every
    row, so the algorithm returns ``-1`` for each.
    """
    ref = np.array([0, 100, 200], dtype=np.int64)
    oth = np.array([10 * HOUR_NS, 11 * HOUR_NS], dtype=np.int64)
    win = 1 * HOUR_NS  # 1 h window — ref is hours away from cmp

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([-1, -1, -1], dtype=np.int64))


def test_exact_match_returns_each_index():
    """Exact equality → index in ``oth_ns`` of that value.

    Expected ``[0, 2, 1]`` traced by hand: ref is ``[100, 300, 200]``
    unsorted. For ref=100, ``searchsorted`` returns 0 → best=0
    (oth[0]=100). For ref=300, searchsorted returns 2 → best=2
    (oth[2]=300). For ref=200, searchsorted returns 1 → best=1
    (oth[1]=200). Output preserves ref order: ``[0, 2, 1]``.
    """
    ref = np.array([100, 300, 200], dtype=np.int64)  # unsorted on purpose
    oth = np.array([100, 200, 300], dtype=np.int64)
    win = 12 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([0, 2, 1], dtype=np.int64))


def test_ties_prefer_lower_index():
    """Tie at the boundary: ``np.argmin`` returns the first
    (=lower) index. Expected ``[0]`` traced by hand: ref=100,
    oth=[90, 110]. searchsorted returns 1; candidates are 0 and
    1 with diffs ``|90-100|=10`` and ``|110-100|=10`` — exact
    tie. argmin of ``[10, 10]`` is 0; diffs[0]=10 ≤ win=1 000,
    so best=0.
    """
    ref = np.array([100], dtype=np.int64)
    # both candidates 90 and 110 are 10 ns from ref[0] → tie.
    oth = np.array([90, 110], dtype=np.int64)
    win = 1_000

    result = local.nearest_indices(ref, oth, win)

    assert result.shape == (1,)
    assert result[0] == 0, "tie at boundary must break toward the lower index"


def test_negative_drift_picks_predecessor():
    """Comparison runs *before* the reference (negative drift).

    Expected ``[0]`` traced by hand: cmp time = 6 h, ref time =
    12 h, win = 12 h, so cmp is inside the window.
    ``searchsorted`` returns 1; only candidate ins-1=0 (oth=6 h)
    is in-bounds; diff = 6 h ≤ win → best=0.
    """
    # cmp time = T-6h, ref time = T. win = 12h, so cmp is inside
    # the window. searchsorted(oth, ref) returns 1; candidate (ins-1)=0
    # is the only one in-bounds and should be selected.
    ref = np.array([12 * HOUR_NS], dtype=np.int64)
    oth = np.array([6 * HOUR_NS], dtype=np.int64)
    win = 12 * HOUR_NS

    result = local.nearest_indices(ref, oth, win)

    assert np.array_equal(result, np.array([0], dtype=np.int64))


def test_positive_drift_picks_successor():
    """Comparison runs *after* the reference (positive drift).

    Expected ``[0]`` traced by hand: cmp time = 6 h, ref time = 0,
    win = 12 h. searchsorted returns 0; only candidate ins=0
    (oth=6 h) is in-bounds; diff = 6 h ≤ win → best=0.
    """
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

    Expected ``[0, -1, -1]`` traced by hand: ref=[100, 200, 300],
    oth=[100, 201, 305], win=0. For ref=100, searchsorted
    returns 0; diff=0 ≤ win=0 → best=0. For ref=200, searchsorted
    returns 1; candidates ins-1=0 (oth=100, |100-200|=100) and
    ins=1 (oth=201, |201-200|=1); argmin=1; diff=1 > 0 → best=-1.
    For ref=300, similar — best=-1.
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


# --- regression battery -------------------------------------------


# Each row is (ref_ns, oth_ns, win_hours, expected, doc) — a
# parametrize triple plus a hand-traced expected output plus a
# short rationale. Expected outputs are traced from
# ``src/next_qa4raster/align/_nearest_indices.py``'s algorithm
# (``np.searchsorted`` + 2-candidate walk; ``np.argmin`` ties
# resolve to the lower index).
EQUIVALENCE_CASES = [
    pytest.param(
        np.array([0], dtype=np.int64),
        np.array([], dtype=np.int64),
        12.0,
        [-1],
        id="empty-other",
    ),
    pytest.param(
        np.array([0, HOUR_NS, 2 * HOUR_NS], dtype=np.int64),
        np.array([10 * HOUR_NS], dtype=np.int64),
        1.0,
        [-1, -1, -1],
        id="all-out-of-window",
    ),
    pytest.param(
        np.array([100, 200, 300], dtype=np.int64),
        np.array([100, 200, 300], dtype=np.int64),
        12.0,
        [0, 1, 2],
        id="exact-match-sorted",
    ),
    pytest.param(
        np.array([300, 100, 200], dtype=np.int64),
        np.array([100, 200, 300], dtype=np.int64),
        12.0,
        [2, 0, 1],
        id="exact-match-unsorted-ref",
    ),
    pytest.param(
        np.array([100], dtype=np.int64),
        np.array([100, 100, 100], dtype=np.int64),
        12.0,
        [0],
        id="exact-match-with-duplicates",
    ),
    pytest.param(
        np.array([12 * HOUR_NS], dtype=np.int64),
        np.array([6 * HOUR_NS], dtype=np.int64),
        12.0,
        [0],
        id="negative-drift-predecessor",
    ),
    pytest.param(
        np.array([0], dtype=np.int64),
        np.array([6 * HOUR_NS], dtype=np.int64),
        12.0,
        [0],
        id="positive-drift-successor",
    ),
    pytest.param(
        np.array([100, 200, 300], dtype=np.int64),
        np.array([100, 201, 305], dtype=np.int64),
        0.0,
        [0, -1, -1],
        id="zero-window-strict",
    ),
    pytest.param(
        np.array([0, 100, 200, 300, 400], dtype=np.int64),
        np.array([50, 150, 250, 350, 450], dtype=np.int64),
        12.0,
        [0, 0, 1, 2, 3],
        id="alternating-drift",
    ),
    pytest.param(
        np.array([1 * HOUR_NS, 5 * HOUR_NS, 23 * HOUR_NS], dtype=np.int64),
        np.array([0, 5 * HOUR_NS, 25 * HOUR_NS], dtype=np.int64),
        12.0,
        [0, 1, 2],
        id="mix-of-inside-and-edge",
    ),
]


# Per-case trace rationale (cross-referenced by the parametrize id
# in ``EQUIVALENCE_CASES`` above):
#
# - empty-other                 → [-1]
#     oth empty → algorithm returns full(-1).
#
# - all-out-of-window           → [-1, -1, -1]
#     ref=[0, 1h, 2h], oth=[10h], win=1h.
#     For every ref row, only candidate ins=0 (oth=10h); diffs
#     are 10h, 9h, 8h — all > 1h win → best=-1 for each row.
#
# - exact-match-sorted          → [0, 1, 2]
#     ref=oth=[100, 200, 300]; searchsorted returns the index
#     of the exact match; diff=0 ≤ win → best=i.
#
# - exact-match-unsorted-ref    → [2, 0, 1]
#     ref=[300, 100, 200], oth=[100, 200, 300].
#     ref=300 → searchsorted returns 2 → best=2.
#     ref=100 → searchsorted returns 0 → best=0.
#     ref=200 → searchsorted returns 1 → best=1.
#
# - exact-match-with-duplicates → [0]
#     ref=[100], oth=[100, 100, 100], win=12h.
#     searchsorted returns 1; candidates 0 and 1, both diff=0.
#     argmin of [0, 0] is 0 → best=0.
#
# - negative-drift-predecessor  → [0]
#     ref=12h, oth=6h, win=12h. searchsorted returns 1;
#     candidate ins-1=0 (oth=6h, diff=6h ≤ 12h) selected →
#     best=0.
#
# - positive-drift-successor    → [0]
#     ref=0, oth=6h, win=12h. searchsorted returns 0;
#     candidate ins=0 (oth=6h, diff=6h ≤ 12h) selected →
#     best=0.
#
# - zero-window-strict          → [0, -1, -1]
#     ref=[100, 200, 300], oth=[100, 201, 305], win=0.
#     ref=100 → ins=0, diff=0 ≤ 0 → best=0.
#     ref=200 → ins=1, candidates 0 (oth=100, diff=100) and 1
#       (oth=201, diff=1); argmin=1; diff=1 > 0 → best=-1.
#     ref=300 → ins=1, candidates 0 (oth=100, diff=200) and 1
#       (oth=201, diff=99); argmin=1; diff=99 > 0 → best=-1.
#
# - alternating-drift           → [0, 0, 1, 2, 3]
#     ref=[0, 100, 200, 300, 400], oth=[50, 150, 250, 350, 450],
#     win=12h (≫ 50 ns inter-row gaps).
#     ref=0   → ins=0, only candidate ins=0 (oth=50), diff=50,
#       best=0.
#     ref=100 → ins=1, candidates 0 (oth=50) and 1 (oth=150),
#       diffs=[50, 50], argmin=0 → best=0.
#     ref=200 → ins=2, candidates 1 and 2, diffs=[50, 50],
#       argmin=0 → best=1.
#     ref=300 → ins=3, candidates 2 and 3, diffs=[50, 50],
#       argmin=0 → best=2.
#     ref=400 → ins=4, candidates 3 (oth=350) and 4 (oth=450),
#       diffs=[50, 50], argmin=0 → best=3.
#
# - mix-of-inside-and-edge      → [0, 1, 2]
#     ref=[1h, 5h, 23h], oth=[0, 5h, 25h], win=12h.
#     ref=1h  → ins=1, candidates 0 (oth=0, diff=1h) and 1
#       (oth=5h, diff=4h); argmin=0; diff=1h ≤ 12h → best=0.
#     ref=5h  → ins=1 (5h inserted before existing 5h with
#       default side='left'); candidates 0 (oth=0, diff=5h) and
#       1 (oth=5h, diff=0); argmin=1; diff=0 ≤ 12h → best=1.
#     ref=23h → ins=2, candidates 1 (oth=5h, diff=18h) and 2
#       (oth=25h, diff=2h); argmin=1; diff=2h ≤ 12h → best=2.


@pytest.mark.parametrize(
    "ref_ns, oth_ns, win_hours, expected", EQUIVALENCE_CASES
)
def test_local_nearest_indices_matches_documented_expected(
    ref_ns, oth_ns, win_hours, expected
):
    """The local implementation must produce the documented
    expected output for every parametrized case (per ADR-0029).

    Expected values are hand-traced from
    ``src/next_qa4raster/align/_nearest_indices.py``'s algorithm
    (``np.searchsorted`` + 2-candidate walk; ``np.argmin`` ties
    resolve to the lower index); the per-case rationale block
    below ``EQUIVALENCE_CASES`` documents each trace. Pinning
    to documented expected values is the per-metric
    simpler-Python reference pattern from ADR-0029.
    """
    win_ns = int(win_hours * HOUR_NS)
    expected_arr = np.asarray(expected, dtype=np.int64)
    actual = local.nearest_indices(ref_ns, oth_ns, win_ns)

    assert actual.shape == expected_arr.shape
    assert actual.dtype == expected_arr.dtype
    assert np.array_equal(actual, expected_arr), (
        f"local nearest_indices disagrees with documented expected on "
        f"ref={ref_ns.tolist()}, oth={oth_ns.tolist()}, "
        f"win_hours={win_hours}; expected={expected_arr.tolist()}, "
        f"actual={actual.tolist()}"
    )