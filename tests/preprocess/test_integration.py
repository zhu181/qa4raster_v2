"""Integration tests for ``next_qa4raster.preprocess.apply_transforms``.

Task 41 (preprocess CDF matching) — no-op and CDF-only runs on a
tiny synthetic aligned zarr (T = 200, N = 8) per SPEC-preprocess.md
§ Testing Strategy. Checks output shape, byte-identical reference,
expected ``comparison`` diffs, and the sidecar contract.

The pipeline contract (SPEC-preprocess.md § Objective): the output
shape is ``(T, N)`` — identical to the input — so ``rust-core`` sees
the same shape and computes metrics identically; only ``comparison``'s
values are transformed.

Run: ``pytest tests/preprocess/test_integration.py``
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr

from next_qa4raster.preprocess import (
    CdfMatchSpec,
    PreprocessSpec,
    apply_transforms,
)
from next_qa4raster.preprocess.sidecar import read_preprocess_sidecar

# Daily rows from 2020-01-01; the CDF training period below selects
# the first 100 rows (half-open [start, stop)).
TRAINING_PERIOD = ("2020-01-01", "2020-04-10")
N_TRAINING_ROWS = 100


class TestNoopRun:
    def test_noop_writes_input_verbatim_plus_sidecar(self, build_aligned_zarr, tmp_path):
        zarr_path, _, reference, comparison = build_aligned_zarr(200, 8, with_flag=True)
        output = tmp_path / "noop.zarr"

        result = apply_transforms(zarr_path, output, PreprocessSpec())

        assert result == output
        assert output.exists()
        root = zarr.open_group(output, mode="r")
        np.testing.assert_array_equal(root["reference"][:], reference)
        np.testing.assert_array_equal(root["comparison"][:], comparison)
        sidecar = read_preprocess_sidecar(output)
        assert sidecar["transforms_applied"] == []
        assert sidecar["preprocess_warnings"] == []

    def test_noop_output_shape_identical_to_input(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8, with_flag=True)
        output = tmp_path / "noop.zarr"

        apply_transforms(zarr_path, output, PreprocessSpec())

        src = zarr.open_group(zarr_path, mode="r")
        dst = zarr.open_group(output, mode="r")
        for name in ("time", "lat", "lon", "gpi", "reference", "comparison"):
            assert dst[name].shape == src[name].shape, name


class TestCdfOnlyRun:
    def test_cdf_match_produces_valid_zarr_with_bias_removed(self, build_aligned_zarr, tmp_path):
        zarr_path, time_ns, reference, comparison = build_aligned_zarr(200, 8)
        output = tmp_path / "cdf.zarr"
        spec = PreprocessSpec(cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD))

        result = apply_transforms(zarr_path, output, spec)

        assert result == output
        root = zarr.open_group(output, mode="r")
        # Output shape (T, N) identical to input.
        assert root["comparison"].shape == comparison.shape
        # reference column byte-identical to input.
        np.testing.assert_array_equal(root["reference"][:], reference)
        # comparison_flag copied verbatim (absent here — input had none).
        assert "comparison_flag" not in root.array_keys()
        # The comparison HAD a systematic +0.1 bias; CDF matching puts
        # its training-period distribution onto the reference's, so the
        # training rows' mean bias is gone.
        train_slice = slice(0, N_TRAINING_ROWS)
        out_train = np.asarray(root["comparison"][train_slice, :], dtype=np.float64)
        ref_train = reference[train_slice, :]
        mean_bias_after = float(np.nanmean(out_train - ref_train))
        assert abs(mean_bias_after) < 0.02, (
            f"CDF matching did not remove the training-period bias: "
            f"mean(out - ref) over training rows = {mean_bias_after}"
        )
        # And the output genuinely differs from the raw comparison.
        assert not np.array_equal(out_train, comparison[train_slice, :])

    def test_cdf_match_sidecar_records_provenance(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "cdf.zarr"
        spec = PreprocessSpec(cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD))

        apply_transforms(zarr_path, output, spec)

        sidecar = read_preprocess_sidecar(output)
        applied = sidecar["transforms_applied"]
        assert len(applied) == 1, applied
        entry = applied[0]
        assert entry["type"] == "cdf_match"
        assert entry["n_bins"] == 100
        assert entry["n_training_rows"] == N_TRAINING_ROWS
        assert entry["method"] == "empirical_quantile_interp"
        assert "applied_at" in entry
        assert "preprocessor_version" in entry
        # training_period recorded both as ISO strings and unix ns.
        assert entry["training_period"][0].startswith("2020-01-01")
        assert isinstance(entry["training_period_unix_ns"][0], int)

    def test_cdf_match_preserves_nan_positions(self, build_aligned_zarr, tmp_path):
        zarr_path, _, reference, comparison = build_aligned_zarr(200, 8)
        # Punch NaN holes into the comparison.
        comparison = comparison.copy()
        comparison[5, 2] = np.nan
        comparison[42, 7] = np.nan
        comparison[199, 0] = np.nan
        src = zarr.open_group(zarr_path, mode="r+")
        src["comparison"][:] = comparison

        output = tmp_path / "cdf.zarr"
        spec = PreprocessSpec(cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD))
        apply_transforms(zarr_path, output, spec)

        root = zarr.open_group(output, mode="r")
        out = np.asarray(root["comparison"][:], dtype=np.float64)
        np.testing.assert_array_equal(np.isnan(out), np.isnan(comparison))


class TestParameterValidation:
    def test_empty_training_period_rejected(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "bad.zarr"
        spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=("2020-01-01", "2020-01-01"))
        )
        with pytest.raises(ValueError, match="training"):
            apply_transforms(zarr_path, output, spec)

    def test_training_period_selecting_no_rows_rejected(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "bad.zarr"
        spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=("2030-01-01", "2031-01-01"))
        )
        with pytest.raises(ValueError, match="training"):
            apply_transforms(zarr_path, output, spec)

    def test_n_bins_below_two_rejected(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "bad.zarr"
        spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD, n_bins=1)
        )
        with pytest.raises(ValueError, match="n_bins"):
            apply_transforms(zarr_path, output, spec)

    def test_anomaly_window_size_below_one_rejected(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "bad.zarr"
        from next_qa4raster.preprocess import SlidingWindowAnomalySpec

        spec = PreprocessSpec(anomaly=SlidingWindowAnomalySpec(enabled=True, window_size=0))
        with pytest.raises(ValueError, match="window_size"):
            apply_transforms(zarr_path, output, spec)

    def test_missing_aligned_zarr_raises_file_not_found(self, tmp_path):
        output = tmp_path / "out.zarr"
        with pytest.raises(FileNotFoundError):
            apply_transforms(tmp_path / "missing.zarr", output, PreprocessSpec())

    def test_existing_output_rejected_without_overwrite(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "out.zarr"
        apply_transforms(zarr_path, output, PreprocessSpec())
        with pytest.raises(FileExistsError):
            apply_transforms(zarr_path, output, PreprocessSpec())
        # overwrite=True re-runs cleanly.
        result = apply_transforms(zarr_path, output, PreprocessSpec(), overwrite=True)
        assert result == output
