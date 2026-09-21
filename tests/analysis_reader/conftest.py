r"""pytest fixtures + configuration for the analysis-reader tests.

Task 16 — sandbox-safe ``tmp_path`` override plus the
``pytest_configure`` hook that disables the ``\\?\``-prefixed
basetemp cleanup sweep (the harness sandbox denies
``os.scandir`` on the long-path basetemp and the sweep would
fail every test that uses ``tmp_path``). Mirrors the workaround
in ``tests/align/conftest.py`` and ``tools/convert/tests/conftest.py``.

Task 17 — adds the ``tiny_result`` fixture that builds a fresh
synthetic result zarr per test via
``tests.analysis_reader.build_fixtures.build_tiny_result`` (the
fixture-build script mandated by AGENTS.md "Never: Hand-edit
zarr test fixtures. Always regenerate via the fixture-build
script for that module."). The fixture writes the store under
``target/test-output/analysis_reader/`` rather than pytest's
``tmp_path`` because the sandbox denies pytest's extended-length
basetemp cleanup.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

# ``tests/analysis_reader/conftest.py`` → repo root is three
# parents up (analysis_reader → tests → workspace root).
REPO_ROOT = Path(__file__).resolve().parents[2]


def pytest_configure(config):
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    r"""A plain ``$TEMP/q4r_analysis_xxxxxxxx`` dir the sandbox will allow."""
    base = Path(os.environ.get("TEMP", ".")) / f"q4r_analysis_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


@pytest.fixture
def tiny_result():
    """Build a per-test synthetic result zarr (force=True so tests
    don't bleed) and yield its on-disk path.

    The build is sandbox-friendly because the harness reliably
    allows writes into ``target/`` (the cargo build dir). Tests
    that need a fresh ``RunSummary`` for the reader can construct
    one from the sidecar JSON.
    """
    from tests.analysis_reader.build_fixtures import build_tiny_result

    out = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"tiny_{uuid.uuid4().hex}.zarr"
    build_tiny_result(out, force=True)
    yield out
