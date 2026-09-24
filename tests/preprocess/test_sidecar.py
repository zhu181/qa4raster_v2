"""Sidecar round-trip tests for ``.q4r/preprocess.json``.

Task 41 (preprocess CDF matching) — the sidecar schema is pinned in
SPEC-preprocess.md § Aligned Zarr Shape (after preprocess):

    {
      "version": 1,
      "aligned_zarr": "<abs path>",
      "transforms_applied": [ {type: cdf_match, ...}, ... ],
      "preprocess_warnings": [ {kind, reason, n_pixels, gpi_indices}, ... ]
    }

Plus ``.q4r/inherits-from/aligned.txt`` (human-readable provenance).

``rust-core`` does not read this file; the analysis layer and humans
do. The round-trip here verifies every field matches the schema.

Run: ``pytest tests/preprocess/test_sidecar.py``
"""

from __future__ import annotations

import pytest

from next_qa4raster.preprocess.sidecar import (
    read_preprocess_sidecar,
    write_preprocess_sidecar,
)

CDF_MATCH_ENTRY = {
    "type": "cdf_match",
    "training_period": ["2020-01-01T00:00:00Z", "2020-04-10T00:00:00Z"],
    "training_period_unix_ns": [1577836800000000000, 1586476800000000000],
    "n_bins": 100,
    "n_training_rows": 100,
    "method": "empirical_quantile_interp",
    "applied_at": "2025-01-15T12:14:02Z",
    "preprocessor_version": "next_qa4raster 0.1.0-dev",
}

ANOMALY_ENTRY = {
    "type": "sliding_window_anomaly",
    "window_size": 35,
    "mode": "centered",
    "applied_at": "2025-01-15T12:14:03Z",
    "preprocessor_version": "next_qa4raster 0.1.0-dev",
}


class TestWriteReadRoundTrip:
    def test_round_trip_records_every_schema_field(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)
        aligned = tmp_path / "aligned.zarr"

        write_preprocess_sidecar(
            output,
            aligned_zarr=aligned,
            transforms_applied=[CDF_MATCH_ENTRY],
            preprocess_warnings=[],
        )

        data = read_preprocess_sidecar(output)
        assert data["version"] == 1
        assert data["aligned_zarr"] == str(aligned.resolve())
        assert data["transforms_applied"] == [CDF_MATCH_ENTRY]
        assert data["preprocess_warnings"] == []

    def test_round_trip_both_transforms_and_warnings(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)
        aligned = tmp_path / "aligned.zarr"
        warnings = [
            {
                "kind": "cdf_match",
                "reason": "no_finite_reference_in_training_window",
                "n_pixels": 2,
                "gpi_indices": [3, 7],
            }
        ]

        write_preprocess_sidecar(
            output,
            aligned_zarr=aligned,
            transforms_applied=[CDF_MATCH_ENTRY, ANOMALY_ENTRY],
            preprocess_warnings=warnings,
        )

        data = read_preprocess_sidecar(output)
        assert data["transforms_applied"] == [CDF_MATCH_ENTRY, ANOMALY_ENTRY]
        assert data["preprocess_warnings"] == warnings

    def test_noop_run_records_empty_transforms(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)
        aligned = tmp_path / "aligned.zarr"

        write_preprocess_sidecar(
            output,
            aligned_zarr=aligned,
            transforms_applied=[],
        )

        data = read_preprocess_sidecar(output)
        # Per SPEC-preprocess.md: "When no transforms are applied,
        # transforms_applied is [] and the sidecar is still written."
        assert data["transforms_applied"] == []
        assert data["preprocess_warnings"] == []

    def test_inherits_from_aligned_txt_written(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)
        aligned = tmp_path / "aligned.zarr"

        write_preprocess_sidecar(
            output,
            aligned_zarr=aligned,
            transforms_applied=[],
        )

        inherited = output / ".q4r" / "inherits-from" / "aligned.txt"
        assert inherited.exists(), (
            "sidecar is missing .q4r/inherits-from/aligned.txt — "
            "SPEC-preprocess.md § Aligned Zarr Shape (after preprocess) "
            "requires the human-readable provenance pointer at the "
            "source aligned zarr."
        )
        assert inherited.read_text(encoding="utf-8") == str(aligned.resolve()) + "\n"

    def test_json_file_exists_at_expected_path(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)

        write_preprocess_sidecar(
            output,
            aligned_zarr=tmp_path / "aligned.zarr",
            transforms_applied=[],
        )

        assert (output / ".q4r" / "preprocess.json").exists()


class TestParseErrors:
    def test_read_missing_sidecar_raises(self, tmp_path):
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)
        with pytest.raises(FileNotFoundError):
            read_preprocess_sidecar(output)
