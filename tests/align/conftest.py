r"""Shared pytest fixtures for the align module's tests.

Task 12 (align scaffold + matching algorithm) — provides:

- ``tmp_path`` override that sidesteps the harness sandbox's
  pytest ``tmp_path`` quirks (the sandbox denies cleanup of the
  ``\\?\``-prefixed basetemp and refuses rmtree/scandir on it).
  Plain ``Path.mkdir`` dirs under ``$TEMP`` are writable, so we
  mirror the workaround that ``tools/convert/tests/conftest.py``
  uses (SPEC-align.md § Testing Strategy references that same
  pattern).
- ``build_tiny_synthetic`` helper that materializes two
  convert-style zarr v3 stores (ref + cmp) sharing the same
  ``(lat, lon, gpi)`` grid but with distinct native time axes —
  the minimal input pair for ``align_one_pair``.
- ``target_dir`` that points at the workspace's ``target/``
  subdir for any zarr output that needs to survive across tests
  or be inspectable after a failure. ``target/`` is on the cargo
  build dir side of the sandbox boundary and is reliably writable.
"""

from __future__ import annotations

import json
import os
import uuid
from itertools import count
from pathlib import Path

import numpy as np
import pytest
import zarr

# ``target/test-output`` is a writable sibling the harness sandbox
# does not restrict; reused by the pyo3-bindings concurrency tests
# for the same reason. Per the AGENTS.md sandbox note about the
# cargo build dir being writable on Windows hosts.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TARGET_TEST_OUTPUT = REPO_ROOT / "target" / "test-output"


def pytest_configure(config):
    # The harness sandbox denies pytest's ``\\?\``-prefixed basetemp
    # cleanup; disable the cosmetic dead-symlink sweep that
    # triggers it. Mirrors the same hook in
    # ``tools/convert/tests/conftest.py``.
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


@pytest.fixture
def tmp_path():
    r"""A plain ``$TEMP/q4r_tmp_xxxxxxxx`` dir the sandbox will allow.

    Pytest's built-in ``tmp_path`` uses extended-length ``\\?\``
    paths that the harness sandbox blocks on rmtree/iterdir. We
    make a plain ``Path.mkdir`` dir under ``$TEMP`` instead,
    which is reliably writable in this sandbox.
    """
    base = Path(os.environ.get("TEMP")) / f"q4r_align_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


@pytest.fixture
def target_dir() -> Path:
    """Per-test scratch dir under ``target/test-output/align/``.

    Use this for any zarr output that needs to be inspectable
    after a failure (e.g. to look at shape / dtype / attrs) or that
    is shared across multiple assertions.
    """
    d = TARGET_TEST_OUTPUT / "align" / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=True)
    yield d


# --- fixture builders ------------------------------------------------


def _make_zarr(
    path: Path,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    values: np.ndarray,
    flags: np.ndarray | None = None,
    land_pixel_id: np.ndarray | None = None,
) -> Path:
    """Write a convert-style zarr v3 group at ``path``.

    Array layout matches what ``tools/convert`` produces (and what
    ``align_one_pair`` reads): ``time`` (int64 ns), ``lat`` /
    ``lon`` (float64 deg), ``gpi`` (int64), ``<variable>`` (the
    value array; here always named ``soil_moisture``), and an
    optional ``<variable>_flag`` (uint8). NaN fill for the value
    array so partial-missing observations round-trip safely.

    ``land_pixel_id`` is optional and mirrors the sparse form of
    ``SPEC-convert.md`` rev D: when supplied it is written as an int64
    array parallel to the N axis. The rev-C spatial tests need it on
    both sides (``SPEC-align.md`` rev C § Spatial identity
    resolution); the legacy grid-equality tests deliberately omit it so
    they keep exercising the retained ``ValueError`` path.
    """
    path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.create_array(
        "time",
        data=time_ns,
        chunks=(time_ns.shape[0],),
        attributes={
            "units": "nanoseconds since 1970-01-01T00:00:00Z",
        },
    )
    root.create_array("lat", data=lat, chunks=(lat.shape[0],))
    root.create_array("lon", data=lon, chunks=(lon.shape[0],))
    root.create_array("gpi", data=gpi, chunks=(gpi.shape[0],))
    if land_pixel_id is not None:
        lp = np.asarray(land_pixel_id, dtype=np.int64)
        root.create_array("land_pixel_id", data=lp, chunks=(lp.shape[0],))
    n_t, n_p = values.shape
    var_chunks = (min(n_t, 365), min(n_p, 256))
    root.create_array("soil_moisture", data=values, chunks=var_chunks)
    if flags is not None:
        root.create_array("soil_moisture_flag", data=flags, chunks=var_chunks)
    root.attrs["q4r_role"] = "test-fixture"
    return path


@pytest.fixture
def build_tiny_synthetic(tmp_path):
    """Factory that writes a (ref, cmp) zarr pair sharing a grid.

    Returns a callable ``(time_ref, time_cmp, *, window_hours=...)``
    that drops two zarr v3 stores under ``tmp_path`` and returns
    ``(ref_path, cmp_path, ref_values, cmp_values)`` for assertions.
    The two grids are identical (same lat / lon / gpi) so a
    ``ValueError`` for grid mismatch never fires; that's tested
    separately with a hand-built mismatch pair.
    """

    def _factory(
        time_ref_ns: np.ndarray,
        time_cmp_ns: np.ndarray,
        *,
        ref_values: np.ndarray | None = None,
        cmp_values: np.ndarray | None = None,
        cmp_flags: np.ndarray | None = None,
    ):
        ref_path = tmp_path / "ref.zarr"
        cmp_path = tmp_path / "cmp.zarr"
        lat = np.array([10.0, 20.0, 30.0], dtype=np.float64)
        lon = np.array([-10.0, 0.0, 10.0], dtype=np.float64)
        gpi = np.array([1, 2, 3], dtype=np.int64)
        if ref_values is None:
            ref_values = np.ones((time_ref_ns.shape[0], 3), dtype=np.float64)
        if cmp_values is None:
            cmp_values = np.full((time_cmp_ns.shape[0], 3), 2.0, dtype=np.float64)
        _make_zarr(
            ref_path,
            time_ns=time_ref_ns,
            lat=lat,
            lon=lon,
            gpi=gpi,
            values=ref_values,
        )
        _make_zarr(
            cmp_path,
            time_ns=time_cmp_ns,
            lat=lat,
            lon=lon,
            gpi=gpi,
            values=cmp_values,
            flags=cmp_flags,
        )
        return ref_path, cmp_path, ref_values, cmp_values

    return _factory


def read_alignment_json(out: Path) -> dict:
    """Read the ``.q4r/alignment.json`` sidecar from an aligned zarr.

    Shared between integration tests and partial-success tests.
    """
    return json.loads((out / ".q4r" / "alignment.json").read_text(encoding="utf-8"))


@pytest.fixture
def write_zarr(tmp_path):
    """Factory writing arbitrary convert-style zarr stores.

    Unlike ``build_tiny_synthetic`` (which pins one shared 3-pixel
    grid), this lets each side carry its **own** grid, its own
    ``land_pixel_id``, and its own value array — which is what the
    rev-C spatial tests need in order to build a point-vs-raster pair
    and the contradictory-id adversarial case.

    Usage::

        ref = write_zarr(time_ns=t, lat=lat_a, lon=lon_a, gpi=g_a,
                         values=v_a, land_pixel_id=ids_a)
        cmp = write_zarr(time_ns=t, lat=lat_b, lon=lon_b, gpi=g_b,
                         values=v_b, land_pixel_id=ids_b)

    Every call writes a fresh store, so a test can build several
    without name collisions.
    """
    counter = count()

    def _write(**kwargs) -> Path:
        return _make_zarr(tmp_path / f"store{next(counter)}.zarr", **kwargs)

    return _write


@pytest.fixture
def open_group():
    """Open a fixture store written by ``write_zarr`` for reading."""

    def _open(path: Path):
        return zarr.open_group(str(path), mode="r")

    return _open
