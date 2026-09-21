r"""Sandbox-safe pytest fixtures for tests under tests/scripts/.

Mirrors the workaround in tests/align/conftest.py and
tests/analysis_reader/conftest.py: the harness sandbox denies
pytest's default ``\\?\``-prefixed basetemp cleanup, so we override
``tmp_path`` with a plain ``Path.mkdir`` dir under ``$TEMP`` that
the sandbox allows to be rmtree'd. Also disables pytest's
cosmetic dead-symlink sweep via the same hook as the other
conftests.

Phase 5 Task 18 — added when `check_env_contract.py` got its
tests; without this conftest, ``TemporaryDirectory`` cleanup on
the sandboxed Windows host hits ``WinError 5: 拒绝访问`` and the
two file-copy tests fail despite the assertions being correct.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest


def pytest_configure(config):
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    base = Path(os.environ.get("TEMP", ".")) / f"q4r_scripts_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base
