"""Tests for the ``python -m next_qa4raster validate`` CLI.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
SPEC-analysis-reader.md § Public Python Surface — the CLI's
documented exit codes (per the SPEC and ``__main__.py``):

- ``0`` — success.
- ``2`` — ``ConfigError`` (config parse / validation failure).
- ``3`` — ``PipelineError`` (runtime failure: align / ``_native.run``).
- ``130`` — interrupted (``KeyboardInterrupt``).
- ``1`` — internal / unexpected error (catch-all).

Each test drives the CLI as a subprocess (``python -m
next_qa4raster validate``) and asserts the exit code + a substring
of the stderr / stdout so the failure mode is unambiguous.

The tests skip when the compiled ``_native`` extension is not
importable — the CLI's success / pipeline paths need it. The
exit-code-2 (config error) and exit-code-1 paths do not.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _has_native() -> bool:
    try:
        import next_qa4raster._native  # noqa: F401

        return True
    except ImportError:
        return False


def _run_cli(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run the CLI as a subprocess, returning the ``CompletedProcess``.

    ``-W error::DeprecationWarning`` is dropped so the deprecation
    adapter's warnings don't escalate to errors under ``-W default``.
    """
    cmd = [sys.executable, "-m", "next_qa4raster", *args]
    return subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


# --- exit code 0: success ----------------------------------------------


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_validate_subcommand_exits_zero_on_success(
    synthetic_config_files: tuple[Path, Path, Path], tmp_path: Path
):
    """A valid config drives the full pipeline; the CLI prints
    the documented success message and exits 0.

    ``synthetic_config_files`` provides ``(config_path,
    ref_zarr_path, cmp_zarr_path)`` built by the sibling fixture
    in ``conftest.py`` (Task 17; the convert-style inputs +
    matching JSON config).
    """
    config_path, _ref_path, _cmp_path = synthetic_config_files
    output = tmp_path / "out.zarr"

    result = _run_cli(
        "validate", str(config_path), "--output", str(output), "--log-level", "WARNING"
    )

    assert result.returncode == 0, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "complete" in result.stdout, result.stdout
    assert str(output) in result.stdout
    # The kernel wrote the result zarr.
    assert (output / ".q4r" / "run.json").is_file()


# --- exit code 2: ConfigError ------------------------------------------


def test_validate_subcommand_exits_two_on_invalid_config(tmp_path: Path):
    """A JSON config that fails pydantic validation exits with
    code 2 (the documented ``ConfigError`` exit code) and prints
    the error to stderr."""
    bad_config = tmp_path / "bad.json"
    bad_config.write_text("{}", encoding="utf-8")  # missing reference/comparisons

    result = _run_cli("validate", str(bad_config), "--output", str(tmp_path / "out.zarr"))

    assert result.returncode == 2, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "Config error" in result.stderr, result.stderr


def test_validate_subcommand_exits_two_on_missing_config_file(tmp_path: Path):
    """A path that doesn't point to a JSON file exits 2."""
    result = _run_cli(
        "validate", str(tmp_path / "does_not_exist.json"), "--output", str(tmp_path / "out.zarr")
    )

    assert result.returncode == 2, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "Config error" in result.stderr


# --- exit code 3: PipelineError ----------------------------------------


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_validate_subcommand_exits_three_on_missing_reference(
    synthetic_config_files: tuple[Path, Path, Path], tmp_path: Path
):
    """A valid config whose reference dataset doesn't exist exits
    3 (the documented ``PipelineError`` exit code). The
    orchestrator raises ``PipelineError`` with ``partial_state``
    listing the missing path."""
    config_path, ref_path, _cmp_path = synthetic_config_files
    # Remove the entire reference zarr so the path no longer exists
    # (``shutil.rmtree`` removes the directory + every nested file).
    shutil.rmtree(ref_path)
    output = tmp_path / "out.zarr"

    result = _run_cli(
        "validate", str(config_path), "--output", str(output), "--log-level", "WARNING"
    )

    assert result.returncode == 3, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "Pipeline error" in result.stderr


# --- --dry-run --------------------------------------------------------


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_validate_subcommand_dry_run_exits_zero_when_inputs_exist(
    synthetic_config_files: tuple[Path, Path, Path], tmp_path: Path
):
    """``--dry-run`` parses + verifies the per-dataset zarrs exist,
    no compute. Returns 0 on success."""
    config_path, _ref, _cmp = synthetic_config_files
    output = tmp_path / "out.zarr"

    result = _run_cli("validate", str(config_path), "--output", str(output), "--dry-run")

    assert result.returncode == 0, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "Dry-run ok" in result.stdout
    # Dry-run never wrote the output zarr.
    assert not output.exists()


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_validate_subcommand_dry_run_exits_three_when_input_missing(
    synthetic_config_files: tuple[Path, Path, Path], tmp_path: Path
):
    """``--dry-run`` with a missing per-dataset zarr exits 3."""
    config_path, ref_path, _cmp_path = synthetic_config_files
    shutil.rmtree(ref_path)
    output = tmp_path / "out.zarr"

    result = _run_cli("validate", str(config_path), "--output", str(output), "--dry-run")

    assert result.returncode == 3, (
        f"CLI exited {result.returncode}: stderr={result.stderr!r} stdout={result.stdout!r}"
    )
    assert "Dry-run: missing" in result.stderr


# --- argparse surface --------------------------------------------------


def test_top_level_help_lists_validate_subcommand():
    """``python -m next_qa4raster --help`` lists ``validate`` as a
    subcommand."""
    result = _run_cli("--help")

    assert result.returncode == 0
    assert "validate" in result.stdout


def test_validate_help_describes_arguments():
    """``python -m next_qa4raster validate --help`` documents the
    CLI args (positional config + --output + --dataset-cache +
    --overwrite + --dry-run + --log-level)."""
    result = _run_cli("validate", "--help")

    assert result.returncode == 0
    assert "--output" in result.stdout
    assert "--dataset-cache" in result.stdout
    assert "--overwrite" in result.stdout
    assert "--dry-run" in result.stdout
    assert "--log-level" in result.stdout
    assert "{DEBUG,INFO,WARNING,ERROR,CRITICAL}" in result.stdout


# --- shared fixture ----------------------------------------------------


@pytest.fixture
def synthetic_config_files(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Build a tiny (config.json, ref.zarr, cmp.zarr) triplet on
    disk for the CLI subprocess tests.

    The synthetic data uses per-pixel sinusoids (non-zero variance)
    so the run produces finite metrics and ``ok_pixels == n_pixels``
    — the success-path assertions hold.

    Returns ``(config_path, ref_zarr_path, cmp_zarr_path)``.
    """
    from tests.analysis_reader.test_e2e import (
        DAY_NS,
        EPOCH,
        _build_convert_style_zarr,
    )

    time_ref = np.arange(EPOCH, EPOCH + 30 * DAY_NS, DAY_NS, dtype=np.int64)
    time_cmp = time_ref + (6 * 3_600_000_000_000)
    lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)
    lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)
    gpi = np.arange(4, dtype=np.int64)
    n_t = time_ref.shape[0]
    n_p = lat.shape[0]
    t = np.arange(n_t, dtype=np.float64)
    ref_values = np.zeros((n_t, n_p), dtype=np.float64)
    cmp_values = np.zeros((n_t, n_p), dtype=np.float64)
    for p in range(n_p):
        ref_values[:, p] = np.sin(2 * np.pi * (t + p) / 10) + 1.0
        cmp_values[:, p] = ref_values[:, p] + 0.1

    ref_path = _build_convert_style_zarr(
        tmp_path / "ref.zarr",
        time_ns=time_ref,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=ref_values,
    )
    cmp_path = _build_convert_style_zarr(
        tmp_path / "cmp.zarr",
        time_ns=time_cmp,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_values,
    )

    config = {
        "version": 1,
        "reference": {
            "short_name": "ref",
            "dataset_zarr": str(ref_path),
            "variable": "soil_moisture",
        },
        "comparisons": [
            {
                "short_name": "cmp",
                "dataset_zarr": str(cmp_path),
                "variable": "soil_moisture",
                "window_hours": 12.0,
            },
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "bias", "rmsd"],
            "tcol": False,
            "stability": False,
        },
        "output": str(tmp_path / "out.zarr"),
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return config_path, ref_path, cmp_path
