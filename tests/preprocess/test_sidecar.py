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

import json

import pytest
import zarr

from next_qa4raster.preprocess.sidecar import (
    copy_land_mask_sidecar,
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


class TestLandMaskCarryForward:
    """rev C — the sparse→full-grid mapping survives preprocess.

    ``rust-core`` reads ``.q4r/land_mask.json`` from *its own input
    store*, which in the ``align → preprocess → run`` chain is the
    preprocessed zarr. So ``preprocess`` must carry the sidecar
    forward, exactly as ``align`` does for ``convert → align``
    (SPEC-preprocess.md § Aligned Zarr Shape (after preprocess),
    § Changelog rev C).
    """

    LAND_MASK = {
        "version": 1,
        "target_grid": "smap_9km_ease_grid_2",
        "n_full_pixels": 9634952,
        "n_land_pixels": 4,
        "land_pixel_ids": [7, 12, 40, 4096],
    }

    def _write_aligned_with_land_mask(self, tmp_path, payload):
        aligned = tmp_path / "aligned.zarr"
        q4r = aligned / ".q4r"
        q4r.mkdir(parents=True)
        (q4r / "land_mask.json").write_text(json.dumps(payload), encoding="utf-8")
        return aligned

    def test_land_mask_copied_when_aligned_input_carries_one(self, tmp_path):
        aligned = self._write_aligned_with_land_mask(tmp_path, self.LAND_MASK)
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)

        write_preprocess_sidecar(output, aligned_zarr=aligned, transforms_applied=[])

        copied = output / ".q4r" / "land_mask.json"
        assert copied.exists(), (
            "preprocessed store is missing .q4r/land_mask.json — "
            "SPEC-preprocess.md § Aligned Zarr Shape (after preprocess) "
            "rev C requires the sparse→full-grid mapping to be carried "
            "forward from the aligned input."
        )
        assert json.loads(copied.read_text(encoding="utf-8")) == self.LAND_MASK

    def test_copied_land_mask_is_verbatim(self, tmp_path):
        # Deliberately odd formatting/key order: the carry-forward must
        # be a byte-for-byte copy, not a re-serialization.
        raw = '{"land_pixel_ids": [7, 12],  "version": 1,\n "n_land_pixels": 2}'
        aligned = tmp_path / "aligned.zarr"
        (aligned / ".q4r").mkdir(parents=True)
        (aligned / ".q4r" / "land_mask.json").write_text(raw, encoding="utf-8")
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)

        write_preprocess_sidecar(output, aligned_zarr=aligned, transforms_applied=[])

        assert (output / ".q4r" / "land_mask.json").read_text(encoding="utf-8") == raw

    def test_absent_land_mask_stays_absent(self, tmp_path):
        aligned = tmp_path / "aligned.zarr"
        aligned.mkdir(parents=True)
        output = tmp_path / "out.zarr"
        output.mkdir(parents=True)

        write_preprocess_sidecar(output, aligned_zarr=aligned, transforms_applied=[])

        # Dense form: no sidecar in, no sidecar out — and not an error.
        assert not (output / ".q4r" / "land_mask.json").exists()

    def test_copy_helper_reports_whether_it_copied(self, tmp_path):
        aligned = self._write_aligned_with_land_mask(tmp_path, self.LAND_MASK)
        bare = tmp_path / "bare.zarr"
        bare.mkdir(parents=True)

        assert copy_land_mask_sidecar(tmp_path / "o1.zarr", aligned) is True
        assert copy_land_mask_sidecar(tmp_path / "o2.zarr", bare) is False
        assert (tmp_path / "o1.zarr" / ".q4r" / "land_mask.json").exists()
        assert not (tmp_path / "o2.zarr" / ".q4r" / "land_mask.json").exists()

    def test_land_mask_is_not_a_zarr_array(self, tmp_path):
        # The sidecar lives beside the arrays in `.q4r/`; copying it
        # must not create a zarr component.
        aligned = self._write_aligned_with_land_mask(tmp_path, self.LAND_MASK)
        output = tmp_path / "out.zarr"
        zarr.open_group(output, mode="w", zarr_format=3)

        write_preprocess_sidecar(output, aligned_zarr=aligned, transforms_applied=[])

        root = zarr.open_group(output, mode="r")
        assert "land_mask" not in set(root.array_keys())
