r"""pytest fixtures + configuration for the analysis-reader tests.

Task 16 — sandbox-safe ``tmp_path`` override plus the
``pytest_configure`` hook that disables the ``\\?\``-prefixed
basetemp cleanup sweep (the harness sandbox denies
``os.scandir`` on the long-path basetemp and the sweep would
fail every test that uses ``tmp_path``). Mirrors the workaround
in ``tests/align/conftest.py`` and ``tools/convert/tests/conftest.py``.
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
