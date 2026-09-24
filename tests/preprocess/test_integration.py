"""Integration tests for ``next_qa4raster.preprocess.apply_transforms``.

Task 41 (preprocess CDF matching) — no-op and CDF-only runs on a
tiny synthetic aligned zarr (T = 200, N = 8) per SPEC-preprocess.md
§ Testing Strategy. Checks output shape, byte-identical reference,
expected ``comparison`` diffs, and the sidecar contract.

Task 42 extends this with anomaly-only and both-transforms runs. The
both-transforms run pins the spec's **execution order** (SPEC-preprocess.md
§ Code Style step 1 then step 2): CDF matching first, then the
sliding-window anomaly on the CDF-matched comparison values. The
ordering is observable because applying the anomaly to the raw
comparison gives a different column.

The pipeline contract (SPEC-preprocess.md § Objective): the output
shape is ``(T, N)`` — identical to the input — so ``rust-core`` sees
the same shape and computes metrics identically; only ``comparison``'s
values are transformed.

Run: ``pytest tests/preprocess/test_integration.py``
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
import zarr

from next_qa4raster import __version__ as _PKG_VERSION
from next_qa4raster.preprocess import (
    CdfMatchSpec,
    PreprocessSpec,
    SlidingWindowAnomalySpec,
    apply_transforms,
)
from next_qa4raster.preprocess.sidecar import read_preprocess_sidecar

# Daily rows from 2020-01-01; the CDF training period below selects
# the first 100 rows (half-open [start, stop)).
TRAINING_PERIOD = ("2020-01-01", "2020-04-10")
N_TRAINING_ROWS = 100

#: Anomaly window used by the Task 42 integration runs.
ANOMALY_WINDOW = 5


def _pandas_anomaly(column: np.ndarray, window_size: int, mode: str) -> np.ndarray:
    """Independent re-implementation of the spec's anomaly pseudocode.

    Used to prove the orchestrator applied the anomaly to the
    CDF-matched values: it is the same pandas expression the module
    documents (SPEC-preprocess.md § Transforms → Sliding-window anomaly),
    evaluated in the test on the CDF-only output.
    """
    series = pd.Series(column)
    baseline = series.rolling(
        window=window_size,
        center=(mode == "centered"),
        min_periods=window_size,
    ).mean()
    return (series - baseline).to_numpy()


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


class TestAnomalyOnlyRun:
    """Task 42 — sliding-window anomaly as the only enabled transform."""

    def test_anomaly_only_produces_valid_zarr(self, build_aligned_zarr, tmp_path):
        zarr_path, _, reference, comparison = build_aligned_zarr(200, 8)
        output = tmp_path / "anom.zarr"
        spec = PreprocessSpec(
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="trailing"
            )
        )

        result = apply_transforms(zarr_path, output, spec)

        assert result == output
        root = zarr.open_group(output, mode="r")
        out = np.asarray(root["comparison"][:], dtype=np.float64)
        # Output shape (T, N) identical to input.
        assert out.shape == comparison.shape == (200, 8)
        # reference column byte-identical to input.
        np.testing.assert_array_equal(root["reference"][:], reference)
        # Trailing mode: the first window_size - 1 rows are NaN.
        assert np.all(np.isnan(out[: ANOMALY_WINDOW - 1, :]))
        # Interior rows are finite and genuinely de-trended.
        assert np.all(np.isfinite(out[ANOMALY_WINDOW - 1 :, :]))
        assert not np.array_equal(out[ANOMALY_WINDOW - 1 :, :], comparison[ANOMALY_WINDOW - 1 :, :])

    def test_anomaly_only_sidecar_records_provenance(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "anom.zarr"
        spec = PreprocessSpec(
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="centered"
            )
        )

        apply_transforms(zarr_path, output, spec)

        sidecar = read_preprocess_sidecar(output)
        applied = sidecar["transforms_applied"]
        assert len(applied) == 1, applied
        entry = applied[0]
        assert entry["type"] == "sliding_window_anomaly"
        assert entry["window_size"] == ANOMALY_WINDOW
        assert entry["mode"] == "centered"
        assert entry["applied_at"].endswith("Z")
        assert entry["preprocessor_version"] == f"next_qa4raster {_PKG_VERSION}"
        # No degenerate pixels for a full-length window.
        assert sidecar["preprocess_warnings"] == []

    def test_anomaly_window_exceeding_timesteps_warns(self, build_aligned_zarr, tmp_path):
        zarr_path, _, reference, _ = build_aligned_zarr(10, 4)
        output = tmp_path / "short.zarr"
        spec = PreprocessSpec(
            anomaly=SlidingWindowAnomalySpec(enabled=True, window_size=20, mode="centered")
        )

        apply_transforms(zarr_path, output, spec)

        root = zarr.open_group(output, mode="r")
        out = np.asarray(root["comparison"][:], dtype=np.float64)
        # window_size (20) > T (10): every pixel is all-NaN.
        assert out.shape == (10, 4)
        assert np.all(np.isnan(out))
        np.testing.assert_array_equal(root["reference"][:], reference)

        sidecar = read_preprocess_sidecar(output)
        # The transform is still provenance-recorded ...
        assert sidecar["transforms_applied"][-1]["type"] == "sliding_window_anomaly"
        # ... and exactly one warning records the degenerate window.
        warnings = sidecar["preprocess_warnings"]
        assert len(warnings) == 1, warnings
        warning = warnings[0]
        assert warning["kind"] == "sliding_window_anomaly"
        assert warning["reason"] == "window_size_exceeds_timesteps"
        assert warning["n_pixels"] == 4
        assert warning["gpi_indices"] == [0, 1, 2, 3]


class TestBothTransformsRun:
    """Task 42 — CDF matching then anomaly, in that order."""

    def test_both_transforms_preserve_shape_and_reference(self, build_aligned_zarr, tmp_path):
        zarr_path, _, reference, _ = build_aligned_zarr(200, 8, with_flag=True)
        output = tmp_path / "both.zarr"
        spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD),
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="centered"
            ),
        )

        apply_transforms(zarr_path, output, spec)

        root = zarr.open_group(output, mode="r")
        src = zarr.open_group(zarr_path, mode="r")
        assert root["comparison"].shape == (200, 8)
        for name in ("time", "lat", "lon", "gpi", "reference", "comparison"):
            assert root[name].shape == src[name].shape, name
        # reference byte-identical; comparison_flag copied verbatim.
        np.testing.assert_array_equal(root["reference"][:], reference)
        np.testing.assert_array_equal(
            root["comparison_flag"][:], np.zeros((200, 8), dtype=np.uint8)
        )

    def test_both_transforms_sidecar_records_both_in_application_order(
        self, build_aligned_zarr, tmp_path
    ):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "both.zarr"
        spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD),
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="centered"
            ),
        )

        apply_transforms(zarr_path, output, spec)

        sidecar = read_preprocess_sidecar(output)
        applied = sidecar["transforms_applied"]
        assert [entry["type"] for entry in applied] == [
            "cdf_match",
            "sliding_window_anomaly",
        ], applied
        anomaly_entry = applied[1]
        assert anomaly_entry["window_size"] == ANOMALY_WINDOW
        assert anomaly_entry["mode"] == "centered"
        assert anomaly_entry["applied_at"].endswith("Z")
        assert anomaly_entry["preprocessor_version"] == f"next_qa4raster {_PKG_VERSION}"
        # CDF provenance is untouched by the anomaly addition.
        assert applied[0]["n_training_rows"] == N_TRAINING_ROWS

    def test_both_transforms_apply_cdf_then_anomaly(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        cdf_only = tmp_path / "cdf.zarr"
        anomaly_only = tmp_path / "anom.zarr"
        both = tmp_path / "both.zarr"
        cdf_spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD)
        )
        anomaly_spec = PreprocessSpec(
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="centered"
            )
        )
        both_spec = PreprocessSpec(
            cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD),
            anomaly=SlidingWindowAnomalySpec(
                enabled=True, window_size=ANOMALY_WINDOW, mode="centered"
            ),
        )

        apply_transforms(zarr_path, cdf_only, cdf_spec)
        apply_transforms(zarr_path, anomaly_only, anomaly_spec)
        apply_transforms(zarr_path, both, both_spec)

        cdf_vals = np.asarray(
            zarr.open_group(cdf_only, mode="r")["comparison"][:], dtype=np.float64
        )
        anomaly_vals = np.asarray(
            zarr.open_group(anomaly_only, mode="r")["comparison"][:], dtype=np.float64
        )
        both_vals = np.asarray(zarr.open_group(both, mode="r")["comparison"][:], dtype=np.float64)

        # Ordering is observable: anomaly-on-raw-comparison (what the
        # reverse order would produce) is NOT the both-run output ...
        assert not np.allclose(both_vals, anomaly_vals, rtol=1e-12, atol=1e-12, equal_nan=True)
        # ... and the both-run output equals the spec's anomaly expression
        # evaluated on the CDF-only output, i.e. CDF ran first.
        expected = np.empty_like(cdf_vals)
        for p in range(cdf_vals.shape[1]):
            expected[:, p] = _pandas_anomaly(cdf_vals[:, p], ANOMALY_WINDOW, "centered")
        np.testing.assert_array_equal(np.isnan(both_vals), np.isnan(expected))
        finite = ~np.isnan(expected)
        np.testing.assert_allclose(both_vals[finite], expected[finite], rtol=1e-12, atol=1e-12)


class TestLandMaskCarryForward:
    """rev C — ``apply_transforms`` keeps the sparse→full-grid mapping.

    ``rust-core`` opens the *preprocessed* zarr and reads
    ``.q4r/land_mask.json`` from it, so the sidecar must survive this
    stage (SPEC-preprocess.md § Aligned Zarr Shape (after preprocess),
    § Changelog rev C). Caught by the Task 45 sparse-e2e gate, which
    found the result zarr's auxiliary coordinates silently reverting
    to sparse positions whenever a transform was enabled.
    """

    LAND_MASK_IDS = [7, 12, 40, 4096, 51, 3, 88, 900]

    @staticmethod
    def _attach_land_mask(zarr_path, ids):
        payload = {
            "version": 1,
            "target_grid": "smap_9km_ease_grid_2",
            "n_full_pixels": 9634952,
            "n_land_pixels": len(ids),
            "land_pixel_ids": list(ids),
        }
        path = zarr_path / ".q4r" / "land_mask.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
        return payload

    def test_full_run_carries_land_mask_forward(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        payload = self._attach_land_mask(zarr_path, self.LAND_MASK_IDS)
        output = tmp_path / "out.zarr"

        apply_transforms(
            zarr_path,
            output,
            PreprocessSpec(cdf_match=CdfMatchSpec(enabled=True, training_period=TRAINING_PERIOD)),
        )

        copied = output / ".q4r" / "land_mask.json"
        assert copied.exists(), (
            "preprocess dropped .q4r/land_mask.json — rust-core reads the "
            "sidecar from the preprocessed store, so the result zarr would "
            "lose its full-grid auxiliary coordinates (ADR-0027/ADR-0031)."
        )
        assert json.loads(copied.read_text(encoding="utf-8")) == payload

    def test_noop_run_carries_land_mask_forward(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        payload = self._attach_land_mask(zarr_path, self.LAND_MASK_IDS)
        output = tmp_path / "out.zarr"

        apply_transforms(zarr_path, output, PreprocessSpec())

        copied = output / ".q4r" / "land_mask.json"
        assert copied.exists()
        assert json.loads(copied.read_text(encoding="utf-8")) == payload

    def test_dense_input_produces_no_land_mask(self, build_aligned_zarr, tmp_path):
        zarr_path, _, _, _ = build_aligned_zarr(200, 8)
        output = tmp_path / "out.zarr"

        apply_transforms(zarr_path, output, PreprocessSpec())

        assert not (output / ".q4r" / "land_mask.json").exists()
