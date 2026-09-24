r"""Hypothesis property tests for the sliding-window anomaly transform.

Task 42 — SPEC-preprocess.md § Testing Strategy ("Property: for any
seedable random ``cmp_values``, the post-transform array has the same
shape and preserves source-NaN positions"). The properties pinned here:

1. shape is always preserved — ``(T,)`` in, ``(T,)`` out;
2. the output's NaN pattern is a **superset** of the input's (the
   transform adds a NaN band at the window edges, so equality would be
   wrong — see SPEC-preprocess.md § Transforms → Sliding-window
   anomaly);
3. ``window_size == 1`` is the identity on finite values (exact zeros);
4. the transform is deterministic;
5. a window larger than ``T`` emits an all-NaN column (§ Edge cases).

Strategies stay small (``T <= 50``) so the suite stays fast, and
``deadline=None`` avoids hypothesis' per-example wall-clock deadline
flaking on a loaded machine.

Run: ``pytest tests/preprocess/test_properties.py``
"""

from __future__ import annotations

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from next_qa4raster.preprocess.anomaly import anomaly_one_pixel

#: Small-batch settings: fast suite, no deadline flakes.
FAST = settings(deadline=None, max_examples=75)

_MODES = st.sampled_from(["centered", "trailing"])
_WINDOWS = st.integers(min_value=1, max_value=60)

_ANY_VALUES = st.lists(
    st.floats(allow_nan=True, allow_infinity=False, width=32),
    min_size=1,
    max_size=50,
).map(lambda xs: np.asarray(xs, dtype=np.float64))

_FINITE_VALUES = st.lists(
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    min_size=1,
    max_size=50,
).map(lambda xs: np.asarray(xs, dtype=np.float64))


@FAST
@given(values=_ANY_VALUES, window_size=_WINDOWS, mode=_MODES)
def test_shape_is_always_preserved(values, window_size, mode):
    out = anomaly_one_pixel(values, window_size=window_size, mode=mode)
    assert out.shape == values.shape


@FAST
@given(values=_ANY_VALUES, window_size=_WINDOWS, mode=_MODES)
def test_output_nan_pattern_is_superset_of_input_nan_pattern(values, window_size, mode):
    out = anomaly_one_pixel(values, window_size=window_size, mode=mode)
    assert bool(np.all(np.isnan(values) <= np.isnan(out)))


@FAST
@given(values=_FINITE_VALUES, mode=_MODES)
def test_window_size_one_gives_exact_zeros_on_finite_input(values, mode):
    out = anomaly_one_pixel(values, window_size=1, mode=mode)
    assert bool(np.all(out == 0.0))


@FAST
@given(values=_ANY_VALUES, window_size=_WINDOWS, mode=_MODES)
def test_transform_is_deterministic(values, window_size, mode):
    first = anomaly_one_pixel(values, window_size=window_size, mode=mode)
    second = anomaly_one_pixel(values, window_size=window_size, mode=mode)
    np.testing.assert_array_equal(first, second)


@FAST
@given(values=_ANY_VALUES, extra=st.integers(min_value=1, max_value=20), mode=_MODES)
def test_window_larger_than_t_emits_all_nan(values, extra, mode):
    out = anomaly_one_pixel(values, window_size=values.size + extra, mode=mode)
    assert bool(np.all(np.isnan(out)))
