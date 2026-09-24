r"""Unit tests for the sliding-window anomaly transform (Task 42).

Pins ``next_qa4raster.preprocess.anomaly.anomaly_one_pixel`` against
SPEC-preprocess.md § Transforms → Sliding-window anomaly and the unit
cases enumerated in SPEC-preprocess.md § Testing Strategy: window
larger than T, all-NaN pixel, NaN runs, trailing-vs-centered, shape
preservation, ``window_size == 1``.

The normative algorithm is the spec's pseudocode —
``pd.Series(values).rolling(window=window_size,
center=(mode == "centered"), min_periods=window_size).mean()``
subtracted from the source column. The prose parenthetical that
describes the **centered** edge-NaN bands ("the first
``window_size // 2`` and last ``ceil(window_size / 2)`` rows are NaN")
overstates the trailing band by one row: pandas centers a window of
size ``w`` with offsets ``[-w // 2, ..., w - w // 2 - 1]``, so the
trailing band is ``ceil(w / 2) - 1 == (w - 1) // 2`` rows. The
pseudocode governs, so the band assertions here pin the pandas
geometry and call out the discrepancy where it matters.

Run: ``pytest tests/preprocess/test_anomaly.py``
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster.preprocess.anomaly import anomaly_one_pixel

#: Tiny deterministic column whose rolling means are hand-computable.
TINY = np.array([1.0, 2.0, 4.0, 8.0, 16.0], dtype=np.float64)

#: Mean of the whole TINY column.
TINY_MEAN = 6.2


class TestHandComputedExpectation:
    """Pin the transform exactly on a column small enough to compute by hand."""

    def test_centered_window_size_three_matches_hand_computation(self):
        out = anomaly_one_pixel(TINY, window_size=3, mode="centered")
        # baselines: [nan, (1+2+4)/3, (2+4+8)/3, (4+8+16)/3, nan]
        expected = np.array([np.nan, -1.0 / 3.0, -2.0 / 3.0, -4.0 / 3.0, np.nan])
        np.testing.assert_allclose(out, expected, rtol=0.0, atol=1e-15, equal_nan=True)

    def test_trailing_window_size_three_matches_hand_computation(self):
        out = anomaly_one_pixel(TINY, window_size=3, mode="trailing")
        # baselines: [nan, nan, (1+2+4)/3, (2+4+8)/3, (4+8+16)/3]
        expected = np.array([np.nan, np.nan, 5.0 / 3.0, 10.0 / 3.0, 20.0 / 3.0])
        np.testing.assert_allclose(out, expected, rtol=0.0, atol=1e-15, equal_nan=True)

    def test_centered_and_trailing_differ_on_the_same_column(self):
        centered = anomaly_one_pixel(TINY, window_size=3, mode="centered")
        trailing = anomaly_one_pixel(TINY, window_size=3, mode="trailing")
        # Same baseline values, shifted by one row.
        assert centered[1] != trailing[1]
        assert centered[2] != trailing[2]
        assert not np.array_equal(np.isnan(centered), np.isnan(trailing))


class TestShapePreservation:
    def test_shape_matches_input_for_several_windows(self):
        values = np.linspace(-3.0, 3.0, 17)
        for window_size in (1, 3, 7, 18):
            out = anomaly_one_pixel(values, window_size=window_size, mode="centered")
            assert out.shape == values.shape, window_size

    def test_dtype_is_float64(self):
        out = anomaly_one_pixel(TINY, window_size=3, mode="centered")
        assert out.dtype == np.float64

    def test_input_column_is_not_mutated(self):
        values = TINY.copy()
        anomaly_one_pixel(values, window_size=3, mode="trailing")
        np.testing.assert_array_equal(values, TINY)


class TestEdgeCases:
    def test_window_larger_than_t_emits_all_nan(self):
        for window_size in (len(TINY) + 1, len(TINY) * 4):
            for mode in ("centered", "trailing"):
                out = anomaly_one_pixel(TINY, window_size=window_size, mode=mode)
                assert np.all(np.isnan(out)), (window_size, mode)

    def test_window_size_equal_to_t_keeps_only_the_single_centered_window(self):
        # window_size == T: exactly one full window exists. Centered mode
        # places it at index window_size // 2 == 2; every other row is NaN.
        out = anomaly_one_pixel(TINY, window_size=len(TINY), mode="centered")
        assert np.all(np.isnan(out[[0, 1, 3, 4]]))
        np.testing.assert_allclose(out[2], 4.0 - TINY_MEAN, rtol=0.0, atol=1e-15)

    def test_window_size_equal_to_t_trailing_keeps_only_the_last_row(self):
        out = anomaly_one_pixel(TINY, window_size=len(TINY), mode="trailing")
        assert np.all(np.isnan(out[:4]))
        np.testing.assert_allclose(out[4], 16.0 - TINY_MEAN, rtol=0.0, atol=1e-15)

    def test_window_size_one_gives_zeros_on_finite_values(self):
        for mode in ("centered", "trailing"):
            out = anomaly_one_pixel(TINY, window_size=1, mode=mode)
            np.testing.assert_array_equal(out, np.zeros_like(TINY))

    def test_window_size_one_centered_and_trailing_are_identical(self):
        centered = anomaly_one_pixel(TINY, window_size=1, mode="centered")
        trailing = anomaly_one_pixel(TINY, window_size=1, mode="trailing")
        np.testing.assert_array_equal(centered, trailing)

    def test_window_size_one_preserves_input_nan_positions(self):
        values = np.array([1.0, np.nan, 3.0, np.nan, 5.0], dtype=np.float64)
        out = anomaly_one_pixel(values, window_size=1, mode="centered")
        np.testing.assert_array_equal(np.isnan(out), np.isnan(values))
        np.testing.assert_array_equal(out[~np.isnan(values)], np.zeros(3))

    def test_all_nan_pixel_stays_all_nan(self):
        values = np.full(8, np.nan, dtype=np.float64)
        for mode in ("centered", "trailing"):
            out = anomaly_one_pixel(values, window_size=3, mode=mode)
            assert np.all(np.isnan(out)), mode

    def test_source_nan_rows_emit_nan(self):
        values = TINY.copy()
        values[2] = np.nan
        for mode in ("centered", "trailing"):
            out = anomaly_one_pixel(values, window_size=3, mode=mode)
            assert np.isnan(out[2]), mode

    def test_output_nan_pattern_is_a_superset_of_the_input_nan_pattern(self):
        values = np.array([1.0, 2.0, np.nan, 4.0, 8.0, np.nan, 16.0, 32.0], dtype=np.float64)
        for window_size in (1, 3, 5):
            for mode in ("centered", "trailing"):
                out = anomaly_one_pixel(values, window_size=window_size, mode=mode)
                assert np.all(np.isnan(values) <= np.isnan(out)), (window_size, mode)

    def test_centered_edge_bands_are_nan(self):
        # window_size == 5 (odd): leading band = 5 // 2 == 2 rows, trailing
        # band = (5 - 1) // 2 == 2 rows (spec prose says ceil(5 / 2) == 3;
        # the pandas pseudocode wins — see the module docstring).
        values = np.arange(10, dtype=np.float64)
        out = anomaly_one_pixel(values, window_size=5, mode="centered")
        assert np.all(np.isnan(out[:2]))
        assert np.all(np.isnan(out[-2:]))
        assert np.all(np.isfinite(out[2:-2]))

    def test_centered_trailing_band_for_an_even_window_is_one_row_shorter(self):
        # window_size == 6 (even): leading 3 rows, trailing (6 - 1) // 2 == 2.
        values = np.arange(12, dtype=np.float64)
        out = anomaly_one_pixel(values, window_size=6, mode="centered")
        assert np.all(np.isnan(out[:3]))
        assert np.all(np.isfinite(out[3:10]))
        assert np.all(np.isnan(out[10:]))

    def test_trailing_leading_band_is_window_minus_one_rows_and_has_no_tail(self):
        values = np.arange(10, dtype=np.float64)
        out = anomaly_one_pixel(values, window_size=4, mode="trailing")
        assert np.all(np.isnan(out[:3]))
        assert np.all(np.isfinite(out[3:]))


class TestValidation:
    def test_window_size_zero_rejected(self):
        with pytest.raises(ValueError, match="window_size"):
            anomaly_one_pixel(TINY, window_size=0, mode="centered")

    def test_negative_window_size_rejected(self):
        with pytest.raises(ValueError, match="window_size"):
            anomaly_one_pixel(TINY, window_size=-7, mode="trailing")

    def test_unknown_mode_rejected(self):
        with pytest.raises(ValueError, match="mode"):
            anomaly_one_pixel(TINY, window_size=3, mode="leading")
