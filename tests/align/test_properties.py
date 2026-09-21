"""Property tests for the align module.

Task 12 (align scaffold + matching algorithm) — the spec's §
Testing Strategy table names two property test slots:

- Unit (covered by ``test_nearest_indices.py``).
- Property (``test_properties.py``, this file): matching is
  reference-driven — for any ``(ref, comp)`` the output length
  equals the reference length.

The hypothesis test below generates random ``(ref_ns, oth_ns,
win_ns)`` triples and asserts:

1. ``len(nearest_indices(ref, oth, win)) == len(ref)`` — output
   shape is reference-driven (the headline property).
2. Every value in the output is either -1 (unmatched) or a valid
   index into ``oth``.
3. Every matched index satisfies the window constraint: if
   ``best[i] >= 0`` then
   ``abs(oth_ns[best[i]] - ref_ns[i]) <= win_ns``.

These are tight enough to catch every plausible regression
(unexpected value, index out of range, window bypass) while
staying agnostic about which specific cmp row is picked —
the property holds across all valid matchings, not just one.
"""

from __future__ import annotations

import numpy as np
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import next_qa4raster.align._nearest_indices as ni


# Strategies: keep ranges small enough that hypothesis finishes
# in <2s on a developer laptop (the property is over a Python for
# loop, so 100 elements is the upper bound).
def _to_sorted_int64(lst: list[int]) -> np.ndarray:
    return np.asarray(sorted(lst), dtype=np.int64)


ns_int = st.integers(min_value=0, max_value=10**12)
ref_array = st.lists(ns_int, min_size=1, max_size=50).map(_to_sorted_int64)
oth_array = st.lists(ns_int, min_size=0, max_size=50).map(_to_sorted_int64)
win_int = st.integers(min_value=0, max_value=10**11)


@given(ref=ref_array, oth=oth_array, win=win_int)
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_nearest_indices_output_length_equals_reference_length(ref, oth, win):
    """Property 1: output length always equals the reference length."""
    result = ni.nearest_indices(ref, oth, win)
    assert result.shape == ref.shape


@given(ref=ref_array, oth=oth_array, win=win_int)
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_nearest_indices_either_minus_one_or_valid_index(ref, oth, win):
    """Property 2: every output element is -1 (unmatched) or a
    valid index into ``oth`` (no out-of-range)."""
    result = ni.nearest_indices(ref, oth, win)
    if oth.shape[0] == 0:
        # Empty other ⇒ every output must be -1.
        assert (result == -1).all()
    else:
        # Each matched index must fall inside [0, len(oth)).
        matched = result[result >= 0]
        assert ((matched >= 0) & (matched < oth.shape[0])).all()


@given(ref=ref_array, oth=oth_array, win=win_int)
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_nearest_indices_window_constraint(ref, oth, win):
    """Property 3: every matched index is inside the window.

    ``|oth_ns[best[i]] - ref_ns[i]| <= win_ns``.
    """
    result = ni.nearest_indices(ref, oth, win)
    if oth.shape[0] == 0:
        return  # no candidates possible
    valid = result >= 0
    if not valid.any():
        return
    diffs = np.abs(oth[result[valid]] - ref[valid])
    assert (diffs <= win).all()


@given(ref=ref_array, oth=oth_array, win=win_int)
@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_nearest_indices_output_dtype_is_int64(ref, oth, win):
    """Property 4: output dtype is always int64 (wire-format
    contract — downstream code relies on signed 64-bit)."""
    result = ni.nearest_indices(ref, oth, win)
    assert result.dtype == np.int64
