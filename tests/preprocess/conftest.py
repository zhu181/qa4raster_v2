r"""Shared pytest fixtures for the preprocess module's tests.

Task 41 (preprocess CDF matching) — provides:

- ``tmp_path`` override that sidesteps the harness sandbox's
  pytest ``tmp_path`` quirks (the sandbox denies cleanup of the
  ``\\?\``-prefixed basetemp and refuses rmtree/scandir on it).
  Mirrors the workaround that ``tests/align/conftest.py`` and
  ``tools/convert/tests/conftest.py`` use.
- ``build_aligned_zarr`` factory that materializes a tiny
  pair-aligned zarr (per ``SPEC-align.md`` § Aligned Zarr Shape) —
  the input shape ``apply_transforms`` consumes.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import numpy as np
import pytest
import zarr

TARGET_TEST_OUTPUT = Path(__file__).resolve().parent.parent.parent / "target" / "test-output"


def pytest_configure(config):
    # The harness sandbox denies pytest's ``\\?\``-prefixed basetemp
    # cleanup; disable the cosmetic dead-symlink sweep that triggers
    # it. Mirrors the same hook in tests/align/conftest.py.
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    r"""A plain ``$TEMP/q4r_pp_xxxxxxxx`` dir the sandbox will allow."""
    base = Path(os.environ.get("TEMP")) / f"q4r_pp_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


def write_aligned_zarr(
    path: Path,
    *,
    time_ns: np.ndarray,
    reference: np.ndarray,
    comparison: np.ndarray,
    comparison_flag: np.ndarray | None = None,
) -> Path:
    """Write a pair-aligned zarr v3 group at ``path``.

    Array layout matches what ``align.write_aligned_pair`` produces
    (and what ``apply_transforms`` reads): ``time`` (int64 ns),
    ``lat`` / ``lon`` (float64 deg), ``gpi`` (int64), ``reference``
    and ``comparison`` (2-D float64 ``(T, N)``), optional
    ``comparison_flag`` (2-D uint8).
    """
    path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(path, mode="w", zarr_format=3)
    n_t, n_p = reference.shape
    root.create_array(
        "time",
        data=time_ns,
        chunks=(n_t,),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array("lat", data=np.full(n_p, 10.0), chunks=(n_p,))
    root.create_array("lon", data=np.full(n_p, 110.0), chunks=(n_p,))
    root.create_array("gpi", data=np.arange(n_p, dtype=np.int64), chunks=(n_p,))
    var_chunks = (min(n_t, 365), min(n_p, 256))
    root.create_array("reference", data=reference, chunks=var_chunks)
    root.create_array("comparison", data=comparison, chunks=var_chunks)
    if comparison_flag is not None:
        root.create_array("comparison_flag", data=comparison_flag, chunks=var_chunks)
    root.attrs["q4r_role"] = "align-pair"
    root.attrs["q4r_n_timesteps"] = n_t
    root.attrs["q4r_n_pixels"] = n_p
    return path


@pytest.fixture
def build_aligned_zarr(tmp_path):
    """Factory for a tiny aligned zarr with deterministic synthetic values.

    Returns a callable ``(n_timesteps, n_pixels, *, bias=0.1,
    with_flag=False)`` that writes the store under ``tmp_path`` and
    returns ``(zarr_path, time_ns, reference, comparison)``. The
    comparison is the reference + a constant per-pixel bias so a CDF
    matching run has a known systematic bias to remove.
    """

    def _factory(
        n_timesteps: int = 200,
        n_pixels: int = 8,
        *,
        bias: float = 0.1,
        with_flag: bool = False,
        seed: int = 1729,
    ):
        rng = np.random.default_rng(seed)
        t = np.linspace(0, 4 * np.pi, n_timesteps, dtype=np.float64)
        phase = rng.uniform(0.0, 2 * np.pi, size=n_pixels)
        amp = rng.uniform(0.1, 0.3, size=n_pixels)
        base = 0.25 + np.sin(np.add.outer(t, phase)) * amp
        noise = rng.normal(scale=0.005, size=(n_timesteps, n_pixels))
        reference = base + noise
        comparison = reference + bias
        flag = np.zeros((n_timesteps, n_pixels), dtype=np.uint8) if with_flag else None
        base_ns = np.datetime64("2020-01-01T00:00:00", "ns").astype(np.int64)
        time_ns = base_ns + np.arange(n_timesteps, dtype=np.int64) * 86_400_000_000_000
        zarr_path = tmp_path / "aligned.zarr"
        write_aligned_zarr(
            zarr_path,
            time_ns=time_ns,
            reference=reference,
            comparison=comparison,
            comparison_flag=flag,
        )
        return zarr_path, time_ns, reference, comparison

    return _factory
