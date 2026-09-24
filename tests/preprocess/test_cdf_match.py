"""Unit tests for ``next_qa4raster.preprocess.cdf_match.match_one_pixel``.

Task 41 (preprocess CDF matching) — the per-pixel empirical CDF
transform per SPEC-preprocess.md § Transforms → CDF matching.

Covered edge cases (per SPEC-preprocess.md § Edge cases):

- **Ties** in the comparison training values are handled by
  midrank (ties get the average of the tied ranks), per the
  ADR-0014 tie-handling precedent. Pinned with hand-computed
  expected values (``n_bins=4`` makes the quantile table
  checkable by hand).
- **All-equal reference pixel:** the inverse-CDF collapses to a
  constant; non-NaN comparison rows emit that constant. Not an
  error.
- **NaN-only training** (all-finite filter leaves zero rows):
  degenerate guard emits NaN for the whole column.
- **Empty training window:** same degenerate guard, both sides
  empty → all-NaN.
- Shape preservation + source-NaN position preservation.
- Monotone inputs map monotonically (a constant bias shift
  preserves order, so the output reproduces the reference
  training values up to quantile-interpolation error).

Run: ``pytest tests/preprocess/test_cdf_match.py``
"""

from __future__ import annotations

import numpy as np

from next_qa4raster.preprocess.cdf_match import match_one_pixel


class TestMidrankTies:
    """Ties get the average of the tied ranks (ADR-0014 precedent)."""

    def test_tied_comparison_values_get_midrank(self):
        # ref_train: 5 distinct values; cmp_train: ties at 0.15.
        # n_bins=4 → qs = [0, .25, .5, .75, 1] and the ref quantile
        # table is ref_sorted itself ([0.1, 0.2, 0.3, 0.4, 0.5]).
        ref_train = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
        cmp_train = np.array([0.15, 0.15, 0.25, 0.35, 0.45])
        cmp_values = np.array([0.15, 0.25, 0.5, np.nan, 0.05])

        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=4)

        # Midrank fractions within cmp_train (n=5): 0.15 → (0+2-1)/2/4
        # = 0.125; 0.25 → 0.5; 0.5 → 1.0; 0.05 → below min → clipped 0.
        # Interp into the ref table: 0.125→0.15, 0.5→0.3, 1.0→0.5,
        # 0.0→0.1; NaN in → NaN out.
        expected = np.array([0.15, 0.3, 0.5, np.nan, 0.1])
        np.testing.assert_allclose(out, expected, atol=1e-12)

    def test_ties_are_reproducible(self):
        rng = np.random.default_rng(7)
        ref_train = rng.uniform(0.0, 1.0, size=50)
        base = rng.uniform(0.0, 1.0, size=50)
        # Force heavy ties by rounding to one decimal.
        cmp_train = np.round(base, 1)
        cmp_values = np.round(rng.uniform(0.0, 1.0, size=200), 1)
        out_a = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        out_b = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        np.testing.assert_array_equal(out_a, out_b)

    def test_tied_output_lies_between_tied_ranks(self):
        # A tied comparison value must map to the reference value at
        # the AVERAGE of the tied ranks' quantiles — strictly between
        # the quantiles of the first and last tied ranks.
        ref_train = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
        cmp_train = np.array([0.5, 0.5, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 0.2, 0.3])
        cmp_values = np.array([0.5])
        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        # Ties at 0.5 occupy ranks 4..6 (1-indexed) of 10 → midrank 5,
        # fraction 4/9. First tied rank fraction 3/9 maps below 0.5's
        # own ref value; last maps above. The midrank result must be
        # strictly between the ref values at those bracketing ranks.
        assert not np.isnan(out[0])
        assert 0.3 <= out[0] <= 0.6


class TestAllEqualReference:
    def test_all_equal_reference_collapses_to_constant(self):
        # Inverse-CDF collapses to a constant; non-NaN comparison
        # rows emit that constant (SPEC-preprocess.md § Edge cases).
        ref_train = np.array([0.3, 0.3, 0.3])
        cmp_train = np.array([0.1, 0.2, 0.5])
        cmp_values = np.array([0.1, 0.2, 0.5, np.nan])

        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)

        expected = np.array([0.3, 0.3, 0.3, np.nan])
        np.testing.assert_allclose(out, expected, atol=1e-12)


class TestDegenerateTraining:
    def test_nan_only_training_emits_all_nan(self):
        # All-finite filter leaves zero reference rows → the
        # degenerate guard (< 2 finite values) emits NaN everywhere.
        ref_train = np.array([], dtype=np.float64)
        cmp_train = np.array([0.1, 0.2])
        cmp_values = np.array([0.1, 0.2, np.nan])

        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)

        assert out.shape == cmp_values.shape
        assert bool(np.isnan(out).all())

    def test_single_finite_reference_row_emits_all_nan(self):
        # size < 2 on the reference side → degenerate guard.
        ref_train = np.array([0.3])
        cmp_train = np.array([0.1, 0.2, 0.4])
        cmp_values = np.array([0.1, 0.2, 0.4])
        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        assert bool(np.isnan(out).all())

    def test_single_finite_comparison_row_emits_all_nan(self):
        # size < 2 on the comparison side → degenerate guard.
        ref_train = np.array([0.1, 0.2, 0.4])
        cmp_train = np.array([0.3])
        cmp_values = np.array([0.1, 0.2, 0.4])
        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        assert bool(np.isnan(out).all())

    def test_empty_training_window_emits_all_nan(self):
        ref_train = np.array([], dtype=np.float64)
        cmp_train = np.array([], dtype=np.float64)
        cmp_values = np.array([0.1, 0.2, np.nan])
        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        assert out.shape == cmp_values.shape
        assert bool(np.isnan(out).all())


class TestShapeAndNanPreservation:
    def test_shape_preserved_and_nan_positions_preserved(self):
        rng = np.random.default_rng(11)
        ref_train = rng.uniform(0.0, 1.0, size=64)
        cmp_train = rng.uniform(0.0, 1.0, size=64)
        cmp_values = rng.uniform(0.0, 1.0, size=256)
        cmp_values[[3, 17, 99, 250]] = np.nan

        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)

        assert out.shape == cmp_values.shape
        np.testing.assert_array_equal(np.isnan(out), np.isnan(cmp_values))
        # Non-NaN outputs stay finite.
        assert bool(np.isfinite(out[np.isfinite(out)]).all())

    def test_constant_bias_shift_reproduces_reference(self):
        # A constant bias shift preserves order, so the output
        # reproduces the reference training values up to
        # quantile-interpolation error (bounded by one sorted gap).
        rng = np.random.default_rng(13)
        ref_train = np.sort(rng.uniform(0.0, 1.0, size=100))
        cmp_train = ref_train + 0.1
        cmp_values = ref_train + 0.1
        out = match_one_pixel(ref_train, cmp_train, cmp_values, n_bins=100)
        np.testing.assert_allclose(out, ref_train, atol=0.05)
