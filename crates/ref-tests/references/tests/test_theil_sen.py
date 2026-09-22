"""Algorithm-correctness tests for the Task-23 per-metric simpler-Python
reference (``theil_sen_per_decade``).

These tests pin the behaviour the Rust kernel intentionally matches per
[`ADR-0012`](../../docs/decisions/0012-handrolled-theil-sen-year-axis.md):

- Hand-rolled **Julian-year axis** via ``1970 + epoch_seconds / 31_557_600``
  (the Julian-year approximation matching the Rust kernel's
  ``DatasetStore::decode_years`` and the pytesmo convention).
- **Median of pairwise slopes** ``(y_j - y_i) / (x_j - x_i)`` — the
  textbook Theil-Sen estimator matching ``scipy.stats.theilslopes`` (with
  ``scipy`` used here only as a test-time cross-check, gated behind
  ``pytest.importorskip("scipy")`` so the package's runtime dependency
  list stays numpy-only per ADR-0029).
- Slope scaled by **10** (the "per-decade" convention documented by
  ``neo_qa4raster.indicators.stability.theil_sen_per_decade``).

These tests sit alongside ``test_skeleton.py`` (signature / behaviour
pins). The per-metric ref re-implements the algorithm in plain NumPy so
the ref itself is the contract; we cross-check against scipy where
available but the algorithm tests are hand-derived so they don't depend
on scipy being installed.

Per AGENTS.md "DRY" the year-axis conversion is centralised in one helper
``_one_year_ns`` so the 1-Julian-year in nanoseconds is documented once.
The Rust kernel defines ``SECONDS_PER_YEAR = 31_557_600.0`` and
``EPOCH_YEAR = 1970.0``; the per-metric ref mirrors both exactly.
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster_refs import theil_sen_per_decade


# ---------------------------------------------------------------------------
# Constants mirroring the Rust kernel's ``DatasetStore`` year-decoding.
# ---------------------------------------------------------------------------

#: One Julian year in nanoseconds. Matches
#: ``DatasetStore::SECONDS_PER_YEAR = 31_557_600.0`` (the 365.25-day
#: Julian year) times ``1e9`` ns/s.
_ONE_YEAR_NS = 31_557_600 * 1_000_000_000


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ts(*offsets_years: int) -> np.ndarray:
    """Build a 1-D ``int64`` ns timestamp array from offsets in (Julian) years.

    The base is **0 ns (Unix epoch)** plus ``offsets_years[i]`` Julian
    years of ns. Only the **relative** spacing matters — the year axis
    is ``[1970+k0, 1970+k1, ...]`` per the hand-rolled Julian-year
    formula, and Theil-Sen is invariant to a constant offset on the
    x-axis.

    Note on i64 range: the year-multiplied value (``2020 * 1_year_ns``)
    is ~6.4e19, larger than ``i64::MAX ≈ 9.2e18``. For tests that need
    specific absolute years (e.g. the Rust kernel's
    ``linear_trend_perfect_slope`` golden value uses years 2020..2024)
    use :func:`_ts_from_epoch` instead, which constructs a real
    epoch-second base that fits in i64.
    """
    return np.array([o * _ONE_YEAR_NS for o in offsets_years], dtype=np.int64)


def _ts_from_epoch(*absolute_years: int) -> np.ndarray:
    """Build a 1-D ``int64`` ns timestamp array from **absolute** years.

    The base timestamp is a real Unix-epoch second for 2020-01-01
    (``1_577_836_800 s``); each successive year adds one Julian year of
    nanoseconds. The resulting timestamps fit in ``i64`` (unlike
    ``year * 1_year_ns`` which would overflow for ``year > ~292``) and
    reproduce the exact year-axis values the Rust kernel sees for
    realistic 2020-vintage data.

    Use this for tests that need to align with a specific absolute
    year (e.g. matching the Rust unit-test golden values from
    ``crates/rust-core/src/metrics/stability.rs``); use :func:`_ts`
    when only relative spacing matters and a synthetic base is fine.
    """
    base_s = 1_577_836_800  # 2020-01-01T00:00:00Z in epoch seconds.
    base_ns = base_s * 1_000_000_000
    return np.array(
        [base_ns + (y - absolute_years[0]) * _ONE_YEAR_NS for y in absolute_years],
        dtype=np.int64,
    )


# ---------------------------------------------------------------------------
# Algorithm-correctness tests
# ---------------------------------------------------------------------------


class TestTheilSenPerDecade:
    """Hand-derived algorithm tests for ``theil_sen_per_decade.compute``.

    Each test reads as a specification: input → expected output → why.
    """

    def test_perfect_linear_trend_returns_one_per_decade(self):
        """``[0.1, 0.2, 0.3, 0.4]`` at one-year spacing → slope = 0.1/year,
        per-decade = 1.0.

        All 6 pairwise slopes are identical (0.1/1.0); the median is 0.1,
        multiplied by 10 → 1.0. This is the textbook sanity check.
        """
        values = np.array([0.1, 0.2, 0.3, 0.4])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(1.0, abs=1.0e-12)

    def test_constant_values_returns_zero(self):
        """Constant values → median of zero slopes = 0.0 (not NaN)."""
        values = np.array([0.5, 0.5, 0.5, 0.5])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == 0.0

    def test_short_input_two_points(self):
        """Two points → exactly one pairwise slope; the median is the slope
        itself (and ×10)."""
        values = np.array([0.1, 0.2])
        times_ns = _ts(0, 1)
        got = theil_sen_per_decade.compute(values, times_ns)
        # slope per year = 0.1; per-decade = 1.0.
        assert got == pytest.approx(1.0, abs=1.0e-12)

    def test_single_point_returns_nan(self):
        """One point → fewer than 2 valid pairs → NaN."""
        values = np.array([0.1])
        times_ns = np.array([0], dtype=np.int64)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert np.isnan(got)

    def test_julian_year_axis_at_epoch(self):
        """``times_ns[0] = 0`` (Unix epoch) → year axis starts at exactly
        ``1970.0`` Julian year; the difference to one Julian year later is
        exactly 1.0.
        """
        values = np.array([0.0, 1.0])
        # t0 = 0 ns (1970-01-01 epoch); t1 = 1 Julian year of ns.
        times_ns = np.array([0, _ONE_YEAR_NS], dtype=np.int64)
        got = theil_sen_per_decade.compute(values, times_ns)
        # slope per year = 1.0; per-decade = 10.0.
        assert got == pytest.approx(10.0, abs=1.0e-12)

    def test_year_axis_arbitrary_offset(self):
        """An arbitrary epoch offset cancels in the slope denominator.

        Using ``times_ns = [k * 1_year_ns, (k+1) * 1_year_ns,
        (k+2) * 1_year_ns]`` for ``k = 50`` still gives the same pairwise
        slopes (epoch offset cancels), confirming the Julian-year axis is
        linear and the offset doesn't perturb the slope.
        """
        values = np.array([0.1, 0.2, 0.3])
        times_ns = _ts(50, 51, 52)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(1.0, abs=1.0e-12)

    def test_robust_to_outlier(self):
        """Theil-Sen is robust to a single gross outlier where OLS would be
        badly pulled.

        With ``values = [0.1, 0.2, 0.3, 0.4, 100.0]`` at one-year spacing,
        OLS would yield a slope dominated by the outlier. Theil-Sen
        (median of 10 pairwise slopes) is dominated by the underlying
        0.1/year linear section.

        Computing by hand the 10 pairwise slopes (n=5, n*(n-1)/2 = 10):

        - i=0, j=1: (0.2-0.1)/1 = 0.1
        - i=0, j=2: (0.3-0.1)/2 = 0.1
        - i=0, j=3: (0.4-0.1)/3 = 0.1
        - i=0, j=4: (100.0-0.1)/4 = 24.975
        - i=1, j=2: (0.3-0.2)/1 = 0.1
        - i=1, j=3: (0.4-0.2)/2 = 0.1
        - i=1, j=4: (100.0-0.2)/3 = 33.266...
        - i=2, j=3: (0.4-0.3)/1 = 0.1
        - i=2, j=4: (100.0-0.3)/2 = 49.85
        - i=3, j=4: (100.0-0.4)/1 = 99.6

        Sorted: [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 24.975, 33.266..., 49.85, 99.6]
        Median (n=10, R-type-7) = average of 5th and 6th elements = 0.1.
        Per-decade = 0.1 * 10 = 1.0.
        """
        values = np.array([0.1, 0.2, 0.3, 0.4, 100.0])
        times_ns = _ts(0, 1, 2, 3, 4)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(1.0, abs=1.0e-9)

    def test_per_decade_scaling_factor_of_ten(self):
        """Per-decade convention: a slope of 0.05/year → 0.5/decade.

        Using a simple linear ramp where the per-year slope is exactly
        hand-computable: ``[0.5, 0.55, 0.60, 0.65]`` at one-year spacing
        gives slope = 0.05/year → 0.5/decade.
        """
        values = np.array([0.50, 0.55, 0.60, 0.65])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(0.5, abs=1.0e-12)

    def test_negative_slope(self):
        """``[0.4, 0.3, 0.2, 0.1]`` at one-year spacing → -0.1/year,
        per-decade = -1.0."""
        values = np.array([0.4, 0.3, 0.2, 0.1])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(-1.0, abs=1.0e-12)

    def test_handles_unsorted_times(self):
        """Unsorted ``times_ns`` still produces the correct slope — each
        pair is an unordered set so the slope is invariant under
        permutations of the time axis (as long as the (year, value)
        pairs move together). The Theil-Sen slope does not require
        monotonic time; only that the (x, y) pairs are consistent.
        """
        values_sorted = np.array([0.1, 0.2, 0.3, 0.4])
        times_ns_sorted = _ts(0, 1, 2, 3)
        # Reverse the order — same (year, value) pairs, just listed in
        # descending time order. Theil-Sen takes the median of all
        # pairwise slopes, which is permutation-invariant in (x, y)
        # jointly.
        values_rev = values_sorted[::-1]
        times_ns_rev = times_ns_sorted[::-1]
        got_sorted = theil_sen_per_decade.compute(values_sorted, times_ns_sorted)
        got_rev = theil_sen_per_decade.compute(values_rev, times_ns_rev)
        assert got_sorted == pytest.approx(got_rev, abs=1.0e-12)
        assert got_sorted == pytest.approx(1.0, abs=1.0e-12)

    def test_even_count_uses_interpolated_median(self):
        """``n=4`` → 6 pairwise slopes; the median is the average of the
        3rd and 4th sorted slopes (R-type-7), matching scipy/numpy.

        Using ``[0, 1, 2, 5]`` at one-year spacing:

        - (0,1): 1/1 = 1
        - (0,2): 2/2 = 1
        - (0,5): 5/3 ≈ 1.6667
        - (1,2): 1/1 = 1
        - (1,5): 4/2 = 2
        - (2,5): 3/1 = 3

        Sorted = [1, 1, 1, 1.6667, 2, 3]. R-type-7 median at index
        (q=0.5, n=6) is h=2.5 → interpolated between index 2 (=1) and
        index 3 (=5/3) at frac=0.5 → 1 + 0.5 * (5/3 - 1) = 1 + 0.5 * 2/3
        = 1 + 1/3 = 4/3 ≈ 1.3333. Per-decade = 4/3 * 10 = 40/3 ≈
        13.3333.
        """
        values = np.array([0.0, 1.0, 2.0, 5.0])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        expected = (4.0 / 3.0) * 10.0  # ≈ 13.3333...
        assert got == pytest.approx(expected, abs=1.0e-9)

    def test_nan_inputs_are_dropped(self):
        """NaN values are dropped before the slope computation (matches
        ``scipy.stats.theilslopes(nan_policy='omit')`` and the Rust
        kernel's NaN-drop in ``stats::theil_sen_per_decade``).

        With ``[0.1, NaN, 0.3, 0.4]`` at one-year spacing, only the
        three finite values contribute — same as
        ``[0.1, 0.3, 0.4]`` at times ``[t0, t2, t3]``. The pairwise
        slopes between the three remaining (year, value) pairs are:
        ``(0.3 - 0.1) / (1972 - 1970) = 0.2 / 2 = 0.1``;
        ``(0.4 - 0.1) / (1973 - 1970) = 0.3 / 3 = 0.1``;
        ``(0.4 - 0.3) / (1973 - 1972) = 0.1 / 1 = 0.1``.
        All three are 0.1/year; per-decade = 1.0.
        """
        values = np.array([0.1, np.nan, 0.3, 0.4])
        times_ns = _ts(0, 1, 2, 3)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(1.0, abs=1.0e-12)

    def test_mismatched_lengths_returns_nan(self):
        """``values.size != times_ns.size`` → NaN (defensive guard)."""
        values = np.array([0.1, 0.2, 0.3])
        times_ns = _ts(0, 1)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert np.isnan(got)

    def test_zero_median_slope_returns_zero_not_nan(self):
        """Symmetric pair around a centre value yields zero median slope.

        ``[0.0, 1.0, 2.0, 1.0, 0.0]`` at one-year spacing has 10
        pairwise slopes whose median is exactly 0.0. The function must
        return ``0.0`` (not NaN) — the Rust kernel returns ``0.0`` for
        this case.
        """
        values = np.array([0.0, 1.0, 2.0, 1.0, 0.0])
        times_ns = _ts(0, 1, 2, 3, 4)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == 0.0


# ---------------------------------------------------------------------------
# Cross-validation against scipy.stats.theilslopes (test-only, optional)
# ---------------------------------------------------------------------------


class TestCrossValidateScipy:
    """Cross-check the per-metric ref against ``scipy.stats.theilslopes``.

    These tests are gated behind ``pytest.importorskip("scipy")`` —
    scipy is **not** a runtime dependency of the per-metric ref package
    (per ``pyproject.toml`` and ADR-0029). It may be installed in the
    test environment for cross-validation; if it isn't, the tests are
    skipped silently.
    """

    def test_matches_scipy_theilslopes_per_decade(self):
        """The per-metric ref's per-decade slope equals
        ``scipy.stats.theilslopes(...).slope * 10`` on a non-trivial
        input (a noisy linear trend with one outlier)."""
        scipy_stats = pytest.importorskip("scipy.stats")
        # A noisy linear trend with a deliberate outlier at the end.
        values = np.array([0.1, 0.21, 0.29, 0.4, 0.51, 0.59, 1.2])
        times_ns = _ts(0, 1, 2, 3, 4, 5, 6)
        # Build the matching Julian-year axis the Rust kernel uses.
        years = 1970.0 + (times_ns.astype(np.float64) / 1.0e9) / 31_557_600.0
        scipy_result = scipy_stats.theilslopes(values, years)
        scipy_per_decade = float(scipy_result.slope) * 10.0
        got = theil_sen_per_decade.compute(values, times_ns)
        # scipy's theilslopes uses a different (unbiased) median variant
        # in edge cases; for n=7 with no x-ties both algorithms agree on
        # the median to within ~1e-9. Per-decade ×10 scales the
        # tolerance accordingly.
        assert got == pytest.approx(scipy_per_decade, abs=1.0e-9)


# ---------------------------------------------------------------------------
# Cross-validation against the Rust kernel's known golden values
# ---------------------------------------------------------------------------


class TestCrossValidateRustKernel:
    """Cross-check the per-metric ref against the Rust kernel's known
    test inputs from ``crates/rust-core/src/metrics/stability.rs``.

    The Rust unit tests ``linear_trend_perfect_slope`` and
    ``flat_series_zero_slope`` use the Theil-Sen kernel with integer
    years and a per-year slope of 1.0. Re-running the per-metric ref
    on the same (year, value) data must yield 10.0 and 0.0 within
    ``1e-9`` relative tolerance.
    """

    def test_matches_rust_linear_trend_perfect_slope(self):
        """``linear_trend_perfect_slope``: values increasing by 1 per
        year → per-decade slope = 10.0."""
        values = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        times_ns = _ts_from_epoch(2020, 2021, 2022, 2023, 2024)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(10.0, abs=1.0e-9)

    def test_matches_rust_flat_series_zero_slope(self):
        """``flat_series_zero_slope``: constant values → 0.0."""
        values = np.array([5.0, 5.0, 5.0, 5.0])
        times_ns = _ts_from_epoch(2020, 2021, 2022, 2023)
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == 0.0

    def test_matches_rust_multi_value_per_year_is_flattened(self):
        """``multi_value_per_year_is_flattened``: 2 values per year
        across 4 years — Theil-Sen over all 8 (year, value) pairs.

        In the Rust kernel, ``stability_slopes`` flattens the per-year
        vectors before calling ``theil_sen_per_decade``. With
        ``values = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5]`` at years
        ``[2020]*2, [2021]*2, [2022]*2, [2023]*2``, the underlying per-
        year slope is 1.0 (values 1..5 over years 2020..2023), so the
        per-decade slope is 10.0. The doubling of points per year
        doesn't change the slope — it just means each slope appears
        twice in the pairwise-slope list.
        """
        values = np.array([1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5])
        # Build [t_2020, t_2020, t_2021, t_2021, t_2022, t_2022, t_2023, t_2023].
        base = _ts_from_epoch(2020, 2021, 2022, 2023)
        times_ns = np.empty(base.size * 2, dtype=np.int64)
        times_ns[0::2] = base
        times_ns[1::2] = base
        got = theil_sen_per_decade.compute(values, times_ns)
        assert got == pytest.approx(10.0, abs=1.0e-9)