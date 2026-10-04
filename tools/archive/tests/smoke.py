"""Smoke test: the package imports, the CLI is reachable, the schema is sane.

Named `smoke.py` (not `test_*.py`) per `specs/SPEC-archive.md`
§ Testing strategy, and listed in `pyproject.toml`'s `python_files` so
pytest collects it — the same convention `tools/convert` uses.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from next_qa4raster_archive import __version__
from next_qa4raster_archive.cli import build_parser
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.schema import (
    ARCHIVE_FORMAT_VERSION,
    ARCHIVE_FORMAT_VERSION_KEY,
    FY3_STRIP_BYTES,
    MANIFEST_NAME,
    N_LAT,
    N_LON,
    PRODUCTS,
    SIDECAR_DIR,
    TIME_ARRAY,
    is_supported_product,
)


def test_module_runs_and_prints_help() -> None:
    """`python -m next_qa4raster_archive --help` must work after install."""
    proc = subprocess.run(
        [sys.executable, "-m", "next_qa4raster_archive", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "preserve" in proc.stdout
    assert "verify" in proc.stdout


def test_version_flag_reports_format_version() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "next_qa4raster_archive", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert str(ARCHIVE_FORMAT_VERSION) in proc.stdout


def test_both_verbs_are_present_and_require_their_arguments() -> None:
    """The argument surface is the contract; pin it before it has a body."""
    parser = build_parser()

    preserve = parser.parse_args(["preserve", "--config", "c.json", "--output", "s.zarr"])
    assert preserve.command == "preserve"
    assert preserve.dry_run is False

    dry = parser.parse_args(["preserve", "--config", "c.json", "--output", "s.zarr", "--dry-run"])
    assert dry.dry_run is True

    verify = parser.parse_args(["verify", "--output", "s.zarr"])
    assert verify.against_raw is None

    against = parser.parse_args(["verify", "--output", "s.zarr", "--against-raw", "F:/DATA/x"])
    assert against.against_raw is not None
    assert against.limit is None

    limited = parser.parse_args(
        ["verify", "--output", "s.zarr", "--against-raw", "F:/DATA/x", "--limit", "8"]
    )
    assert limited.limit == 8


def test_verbs_are_implemented_and_fail_loudly_on_bad_input() -> None:
    """Both verbs exist, and neither accepts arguments and does nothing.

    They were scaffolds through Tasks 110-112. Now that they are
    wired, bad input must still produce a clear `ArchiveError` rather
    than a silent no-op — the property the scaffold was written to
    guarantee, now tested against the real commands.
    """
    from next_qa4raster_archive.cli import main

    with pytest.raises(ArchiveError, match="config file not found"):
        main(["preserve", "--config", "no-such-config.json", "--output", "x.zarr"])

    with pytest.raises(ArchiveError, match="archive not found"):
        main(["verify", "--output", "no-such-slice.zarr"])


def test_dry_run_fails_before_writing_when_sources_are_missing(tmp_path) -> None:
    """`--dry-run` is a real code path, not an ignored flag.

    Discovery runs before any write, so a config pointing at an empty
    directory fails with a clear message and leaves nothing behind.
    """
    from next_qa4raster_archive.cli import main

    cfg = tmp_path / "c.json"
    cfg.write_text(
        json.dumps(
            {
                "product": "nsmc",
                "year": 2017,
                "source_path": str(tmp_path),
                "grid": {
                    "kind": "regular_latlon",
                    "nlat": 4,
                    "nlon": 6,
                    "lat0": 90.0,
                    "lon0": -180.0,
                    "dlat": -0.1,
                    "dlon": 0.1,
                    "crs": "WGS-84",
                },
                "variables": [
                    {
                        "name": "soil_moisture",
                        "dtype": "float32",
                        "fill_value": "NaN",
                        "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ArchiveError, match="no source files"):
        main(["preserve", "--config", str(cfg), "--output", str(tmp_path / "x.zarr"), "--dry-run"])
    assert not (tmp_path / "x.zarr").exists()


def test_schema_constants_are_consistent() -> None:
    assert ARCHIVE_FORMAT_VERSION == 1
    assert ARCHIVE_FORMAT_VERSION_KEY == "archive_format_version"
    assert TIME_ARRAY == "time"
    assert MANIFEST_NAME == "manifest.json"
    assert SIDECAR_DIR == ".q4r"
    assert PRODUCTS == ("nsmc", "fy3b", "fy3c", "fy3d")
    assert (N_LAT, N_LON) == (1800, 3600)
    # Measured: every FY-3 strip is exactly one row of 3600 float32.
    assert FY3_STRIP_BYTES == 14_400
    assert is_supported_product("nsmc")
    assert not is_supported_product("smap")


def test_measured_geometry_is_recorded_not_hardcoded_elsewhere() -> None:
    """The 0.1-degree finding must live in one place.

    `presets/README.md` and `docs/performance-envelope.md` call this grid
    0.25 degrees. It is not. Anything that needs the grid reads it from
    `schema.py`, so the correction is made once.
    """
    from next_qa4raster_archive import schema

    assert schema.DLAT == -0.1
    assert schema.DLON == 0.1
    assert schema.LAT0 == 90.0
    assert schema.LON0 == -180.0
    assert __version__
