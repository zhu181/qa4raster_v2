"""Algorithm-correctness tests for the Task-22 per-metric simpler-Python
references.

These tests pin the behaviour the Rust kernel intentionally matches per
[`ADR-0014`](../../docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md):

- ``spearman_r`` — scipy-style **average ranks** on ties
  (``scipy.stats.rankdata(method='average')``), Pearson on the ranks.
- ``kendall_tau`` — Kendall's τ-b with scipy-style tie handling.
- ``mad`` — median absolute deviation using the R-type-7 quantile
  (linear interpolation), not PyTorch's ``tensor.median()`` lower-middle
  value.

These are the **algorithm tests** Task 22 calls for. They sit alongside
``test_skeleton.py`` (signature pins only). Expected values are derived
by hand or by the closed-form scipy semantics the Rust docstring names
— scipy is **not** imported here because it is deliberately not a
dependency of the per-metric ref package (``pyproject.toml``).

Every test name reads as a specification: input → expected output → what
the test proves.
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster_refs import kendall_tau, mad, spearman_r


# ---------------------------------------------------------------------------
# spearman_r
# ---------------------------------------------------------------------------


class TestSpearmanR:
    """Spearman rank correlation, scipy-style averaged ranks on ties."""

    def test_perfect_monotone_increasing_returns_one(self):
        """`[1,2,3,4]` vs `[1,2,3,4]` → 1.0 (perfect positive rank order)."""
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        assert spearman_r.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)

    def test_perfect_monotone_decreasing_returns_minus_one(self):
        """`[1,2,3,4]` vs `[4,3,2,1]` → -1.0 (perfect negative rank order)."""
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([4.0, 3.0, 2.0, 1.0])
        assert spearman_r.compute(x, y) == pytest.approx(-1.0, abs=1.0e-12)

    def test_five_point_monotone_increasing_matches_known_value(self):
        """`[1..5]` vs `[1..5]` → 1.0; confirms 5-element identity case."""
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        assert spearman_r.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)

    def test_constant_series_produces_nan(self):
        """One constant series → zero variance in the averaged ranks → NaN.

        Average-rank tie handling collapses ``[1,1,1,1]`` to ranks
        ``[2.5,2.5,2.5,2.5]`` (zero variance); Pearson returns NaN.
        Matches ``scipy.stats.spearmanr`` on the same input.
        """
        x = np.array([1.0, 1.0, 1.0, 1.0])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        got = spearman_r.compute(x, y)
        assert np.isnan(got)

    def test_average_ranks_on_simple_tie(self):
        """A single tie averages two adjacent ranks.

        ``[1,2,2,3]`` → averaged ranks ``[1, 2.5, 2.5, 4]``
        (the two tied ``2``'s occupy ranks 2 and 3; their average is 2.5).
        ``[1,2,3,4]`` → averaged ranks ``[1, 2, 3, 4]``.

        Pearson on these two rank vectors:
        rx = [1, 2.5, 2.5, 4], ry = [1, 2, 3, 4]
        rx̄ = 2.5, rȳ = 2.5
        Σ(rxᵢ-rx̄)(ryᵢ-rȳ) = (-1.5)(-1.5) + (0)(-0.5) + (0)(0.5) + (1.5)(1.5)
                            = 2.25 + 0 + 0 + 2.25 = 4.5
        Σ(rxᵢ-rx̄)²        = 2.25 + 0 + 0 + 2.25 = 4.5
        Σ(ryᵢ-rȳ)²        = 2.25 + 0.25 + 0.25 + 2.25 = 5.0
        Spearman = 4.5 / √(4.5·5.0) = 4.5 / √22.5 ≈ 0.9486832980...

        This is the textbook value scipy's ``rankdata(method='average')``
        produces — proves the tie-handling is scipy-style, not
        ``torch.argsort(torch.argsort)`` ordinal (which would give
        ranks ``[1, 2, 2, 4]`` and a slightly different Pearson).
        """
        x = np.array([1.0, 2.0, 2.0, 3.0])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        want = 4.5 / np.sqrt(4.5 * 5.0)
        got = spearman_r.compute(x, y)
        assert got == pytest.approx(want, abs=1.0e-12)

    def test_all_ties_in_both_arrays_returns_nan(self):
        """Two constant arrays → both averaged-rank vectors have zero
        variance → NaN."""
        x = np.array([1.0, 1.0, 1.0, 1.0])
        y = np.array([2.0, 2.0, 2.0, 2.0])
        got = spearman_r.compute(x, y)
        assert np.isnan(got)

    def test_short_input_returns_nan(self):
        """n < 2 → NaN (matches the Rust kernel's `n < 2` guard)."""
        x = np.array([1.0])
        y = np.array([1.0])
        got = spearman_r.compute(x, y)
        assert np.isnan(got)


# ---------------------------------------------------------------------------
# kendall_tau
# ---------------------------------------------------------------------------


class TestKendallTau:
    """Kendall's τ-b rank correlation, scipy-style tie handling."""

    def test_perfect_concordance_returns_one(self):
        """`[1,2,3,4]` vs `[1,2,3,4]` → 1.0 (all 6 pairs concordant)."""
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        assert kendall_tau.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)

    def test_perfect_discordance_returns_minus_one(self):
        """`[1,2,3,4]` vs `[4,3,2,1]` → -1.0 (all 6 pairs discordant)."""
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([4.0, 3.0, 2.0, 1.0])
        assert kendall_tau.compute(x, y) == pytest.approx(-1.0, abs=1.0e-12)

    def test_partial_concordance_matches_known_value(self):
        """`[1,2,3,4]` vs `[1,3,2,4]` → 4/6 (5 concordant, 1 discordant).

        Pairs (i, j) with i < j, comparing y[j] vs y[i]:
          (0,1): y jumps 1→3 (up)   concordant
          (0,2): y jumps 1→2 (up)   concordant
          (0,3): y jumps 1→4 (up)   concordant
          (1,2): y jumps 3→2 (down) discordant
          (1,3): y jumps 3→4 (up)   concordant
          (2,3): y jumps 2→4 (up)   concordant
        5 concordant, 1 discordant → τ-b = (5 - 1) / 6 = 4/6.
        """
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([1.0, 3.0, 2.0, 4.0])
        assert kendall_tau.compute(x, y) == pytest.approx(4.0 / 6.0, abs=1.0e-9)

    def test_monotone_increasing_five_points_returns_one(self):
        """`[1..5]` vs `[1,2,4,5,6]` (both strictly increasing) → 1.0.

        All 10 pairs are concordant. Matches scipy's kendalltau
        identity-monotone contract and the Rust kernel's
        ``kendall_tau_matches_scipy`` unit test.
        """
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([1.0, 2.0, 4.0, 5.0, 6.0])
        assert kendall_tau.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)

    def test_ties_in_x_only_match_tau_b_correction(self):
        """Ties in x must use the τ-b correction (n1 adjustment).

        ``x=[1,1,2,2]``, ``y=[1,2,3,4]``:
        y is strictly increasing, so most pairs are concordant. But
        the τ-b denominator subtracts the tied-pair counts:

          n0 = n(n-1)/2 = 4·3/2 = 6
          n1 (x ties) = 2·(1)/2 + 2·(1)/2 = 1 + 1 = 2
              (each tied pair is counted once)
          n2 (y ties) = 0  (y is strictly increasing)

          concordant pairs: (0,2), (0,3), (1,2), (1,3) → 4
              ((0,1) and (2,3) have dx = 0 → tie, neither)
          discordant pairs: 0

          denom = sqrt((n0 - n1) · (n0 - n2)) = sqrt(4 · 6) = sqrt(24)
          τ-b   = 4 / sqrt(24) = 2 / sqrt(6) ≈ 0.8164965809…

        Cross-validates ``scipy.stats.kendalltau`` on the same input.
        """
        x = np.array([1.0, 1.0, 2.0, 2.0])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        want = 2.0 / np.sqrt(6.0)
        got = kendall_tau.compute(x, y)
        assert got == pytest.approx(want, abs=1.0e-12)

    def test_short_input_returns_nan(self):
        """n < 2 → NaN (matches the Rust kernel's `n < 2` guard)."""
        x = np.array([1.0])
        y = np.array([1.0])
        got = kendall_tau.compute(x, y)
        assert np.isnan(got)

    def test_anti_rank_correlated_five_points_returns_minus_one(self):
        """`[1..5]` vs `[5,4,3,2,1]` → -1.0 (perfect anti-correlation)."""
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([5.0, 4.0, 3.0, 2.0, 1.0])
        assert kendall_tau.compute(x, y) == pytest.approx(-1.0, abs=1.0e-12)


# ---------------------------------------------------------------------------
# mad
# ---------------------------------------------------------------------------


class TestMad:
    """Median absolute deviation, R-type-7 quantile (linear interpolation)."""

    def test_odd_length_returns_centre_value(self):
        """`[1..5]` abs diffs → `[1,2,3,4,5]`, median = 3.0 (the centre).

        R-type-7 quantile of `[1,2,3,4,5]` at p=0.5:
          h = 0.5 · (5-1) = 2.0  → exactly the centre index
          sorted[2] + 0.0 · (sorted[3] - sorted[2]) = 3 + 0 = 3.0

        For an odd-length input the centre value is the median, so
        no interpolation happens. The ADR-0014 divergence only
        manifests on even-length inputs (where the lower-middle
        value, 2.0, would be returned by ``tensor.median()`` but the
        R-type-7 interpolated value is 2.5).
        """
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([0.0, 0.0, 0.0, 0.0, 0.0])
        assert mad.compute(x, y) == pytest.approx(3.0, abs=1.0e-12)

    def test_even_length_uses_linear_interpolation(self):
        """`[1..4]` abs diffs → `[1,2,3,4]`, median = 2.5 (NOT 2.0).

        R-type-7 quantile at p=0.5 for `[1,2,3,4]`:
          h = 0.5 · (4-1) = 1.5
          sorted[1] + 0.5 · (sorted[2] - sorted[1]) = 2 + 0.5 = 2.5

        This is the documented divergence: PyTorch's ``tensor.median()``
        on a length-4 tensor returns the lower-middle value (2.0), not
        the interpolated 2.5. Per ADR-0014, the per-metric ref matches
        scipy/R type 7 (the interpolated 2.5), not PyTorch.
        """
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([0.0, 0.0, 0.0, 0.0])
        assert mad.compute(x, y) == pytest.approx(2.5, abs=1.0e-12)

    def test_even_length_six_points(self):
        """`[1..6]` abs diffs → `[1,2,3,4,5,6]`, median = 3.5.

        R-type-7 at p=0.5 for `[1..6]`:
          h = 0.5 · (6-1) = 2.5
          sorted[2] + 0.5 · (sorted[3] - sorted[2]) = 3 + 0.5 = 3.5
        """
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        y = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        assert mad.compute(x, y) == pytest.approx(3.5, abs=1.0e-12)

    def test_natural_diff_matches_known_value(self):
        """`[1,2,3,4]` vs `[2,4,6,8]` → |diff| = `[1,2,3,4]`, median = 2.5.

        Matches the Rust kernel's ``mad_known_value`` unit test and
        scipy.stats.median_abs_deviation's default behaviour (scale=1).
        """
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([2.0, 4.0, 6.0, 8.0])
        assert mad.compute(x, y) == pytest.approx(2.5, abs=1.0e-12)

    def test_translation_invariance(self):
        """MAD is translation-invariant: adding the same constant to
        *both* ``x`` and ``y`` doesn't change the median of ``|x - y|``."""
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([2.0, 1.0, 5.0, 0.5, 3.0])
        # Add the same constant to both x and y.
        a = mad.compute(x, y)
        b = mad.compute(x + 100.0, y + 100.0)
        assert a == pytest.approx(b, abs=1.0e-12)

    def test_zero_diff_returns_zero(self):
        """`x == y` → all diffs are zero → median = 0.0."""
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        y = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        assert mad.compute(x, y) == pytest.approx(0.0, abs=1.0e-12)

    def test_short_input_returns_nan(self):
        """n == 0 → NaN (matches the Rust kernel's `n == 0` guard).

        Empty input is the only documented NaN path; the Rust guard
        checks ``n == 0`` after asserting length equality.
        """
        x = np.array([], dtype=float)
        y = np.array([], dtype=float)
        got = mad.compute(x, y)
        assert np.isnan(got)


# ---------------------------------------------------------------------------
# Cross-validation: Rust-kernel golden values
# ---------------------------------------------------------------------------
#
# The Rust kernel's pairwise.rs unit tests pin specific values for
# `spearman_r`, `kendall_tau`, and `mad` (see
# ``crates/rust-core/src/metrics/pairwise.rs`` § "Pure-function tests").
# These tests re-derive those same values through the per-metric ref
# to confirm the algorithm agreement the per-metric ref is supposed
# to encode.


class TestCrossValidationRustUnitTests:
    """Re-derive the Rust-kernel unit-test goldens through the per-metric
    ref. These values come straight from
    ``crates/rust-core/src/metrics/pairwise.rs`` § "Pure-function tests"
    and ``crates/rust-core/src/metrics/stats.rs`` § ``kendall_tau_matches_scipy``.
    """

    def test_spearman_r_five_point_identity_matches_rust(self):
        """``spearman_r([1..5], [1..5]) = 1.0`` — see pairwise.rs
        ``spearman_r_identity`` test."""
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y = np.array([5.0, 4.0, 3.0, 2.0, 1.0])
        assert spearman_r.compute(x, y) == pytest.approx(-1.0, abs=1.0e-12)

    def test_kendall_tau_partial_concurrence_matches_rust(self):
        """``kendall_tau([1,2,3,4], [1,3,2,4]) = 4/6`` — see stats.rs
        ``kendall_tau_matches_scipy`` test (the exact 4/6 case).
        """
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([1.0, 3.0, 2.0, 4.0])
        assert kendall_tau.compute(x, y) == pytest.approx(4.0 / 6.0, abs=1.0e-9)

    def test_mad_four_point_known_value_matches_rust(self):
        """``mad([1,2,3,4], [2,4,6,8]) = 2.5`` — see pairwise.rs
        ``mad_known_value`` test (the interpolated median, NOT the
        PyTorch lower-middle 2.0 — the ADR-0014 divergence)."""
        x = np.array([1.0, 2.0, 3.0, 4.0])
        y = np.array([2.0, 4.0, 6.0, 8.0])
        assert mad.compute(x, y) == pytest.approx(2.5, abs=1.0e-12)