"""Shared fixtures: a synthetic convert config + one-shot convert helper.

Uses the vendored ``synthetic`` reader (5 gpis, daily signal) so the
smoke / idempotency / sidecar tests run with no I/O. The reader lives
in ``next_qa4raster_convert.readers`` — it is a verbatim port, not an
import from the deprecated ``neo_qa4raster`` sibling.

Sandbox note: the harness denies pytest's tmp-dir `rmtree`/scandir
cleanup, so ``tmp_path_retention_policy = "all"`` is set in
``pyproject.toml`` (test tmp dirs are left in place rather than
removed).
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from next_qa4raster_convert.config import parse_config


def pytest_configure(config):
    # The harness sandbox denies directory enumeration on pytest's
    # `\\?\`-prefixed basetemp roots, and skips its cosmetic dead-symlink
    # cleanup. Test-local `tmp_path` is redirected to plain
    # `Path.mkdir`-created dirs (see below), which sidestep that.
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    # pytest's built-in tmp_path uses extended-length `\\?\` paths that
    # the sandbox rejects for scandir/iterdir, and `tempfile.mkdtemp`
    # dirs are non-writable here. Create plain `Path.mkdir` dirs under
    # $TEMP instead, which the sandbox does allow writes into.
    base = Path(os.environ.get("TEMP")) / f"q4r_tmp_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


@pytest.fixture
def synthetic_config():
    return parse_config(
        {
            "dataset": {
                "short_name": "synthetic_demo",
                "reader": "synthetic",
                "storage_path": "synthetic://ignore",
                "variable": {"short_name": "soil_moisture"},
                "bbox": [-90.0, -180.0, 90.0, 180.0],
            },
            "time_range": ["2020-01-01", "2020-01-10"],
            "chunk_hint_pixels": 256,
            "idempotency": "mtime",
            "output": "output.zarr",
        }
    )


def make_synthetic_config(output, *, idempotency="mtime", n_days=10):
    """Programmatic synthetic config pointing at `output` (a Path or str)."""
    return parse_config(
        {
            "dataset": {
                "short_name": "synthetic_demo",
                "reader": "synthetic",
                "storage_path": "synthetic://ignore",
                "variable": {"short_name": "soil_moisture"},
                "bbox": [-90.0, -180.0, 90.0, 180.0],
            },
            "time_range": ["2020-01-01", f"2020-01-{n_days:02d}"],
            "chunk_hint_pixels": 64,
            "idempotency": idempotency,
            "output": str(output),
        }
    )
