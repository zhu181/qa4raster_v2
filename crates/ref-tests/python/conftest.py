r"""pytest fixtures + configuration for the ref-tests Python suite.

Task 15 — only the pytest-specific bits (hooks, ``tmp_path``
override, scratch directory). The shared importable helpers
(``FIXTURES``, ``write_zarr``, the tolerance mirror, the
NaN-aware assert) live in ``_helpers.py`` because pytest loads
this file via its conftest mechanism and the project also has
``tests/align/conftest.py`` — importing the bare name
``conftest`` from any ref-tests module would collide with that
unrelated conftest during a full ``pytest`` collection.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

# ``crates/ref-tests/python/conftest.py`` → repo root is four
# parents up (python → ref-tests → crates → workspace root).
REPO_ROOT = Path(__file__).resolve().parents[3]
TARGET_TEST_OUTPUT = REPO_ROOT / "target" / "test-output"


def pytest_configure(config):
    # The harness sandbox denies pytest's ``\\?\``-prefixed basetemp
    # cleanup; disable the cosmetic dead-symlink sweep that
    # triggers it. Same hook as ``tests/align/conftest.py`` and
    # ``tools/convert/tests/conftest.py``.
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    r"""A plain ``$TEMP/q4r_ref_xxxxxxxx`` dir the sandbox will allow."""
    base = Path(os.environ.get("TEMP", ".")) / f"q4r_ref_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


@pytest.fixture
def target_dir() -> Path:
    """Per-test scratch dir under ``target/test-output/ref-tests/``."""
    d = TARGET_TEST_OUTPUT / "ref-tests" / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=True)
    yield d