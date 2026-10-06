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

import numpy as np
import pytest
import zarr

# ``tests/analysis_reader/conftest.py`` → repo root is three
# parents up (analysis_reader → tests → workspace root).
REPO_ROOT = Path(__file__).resolve().parents[2]

# Day in nanoseconds — matches ``tests/align/build_fixtures.py`` so
# the fixtures' clocks line up.
DAY_NS = 86_400_000_000_000
EPOCH = 1_577_836_800_000_000_000  # 2020-01-01T00:00:00Z


def pytest_configure(config):
    import _pytest.tmpdir as pypd

    pypd.cleanup_dead_symlinks = lambda _root: None


def build_convert_style_zarr(
    path: Path,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    values: np.ndarray,
    variable: str = "soil_moisture",
) -> Path:
    """Write a convert-style zarr v3 group at ``path`` (the shape
    ``next_qa4raster_convert`` produces; see SPEC-convert.md
    § On-Disk Layout)."""
    path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.create_array(
        "time",
        data=time_ns,
        chunks=(time_ns.shape[0],),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array("lat", data=lat, chunks=(lat.shape[0],))
    root.create_array("lon", data=lon, chunks=(lon.shape[0],))
    root.create_array("gpi", data=gpi, chunks=(gpi.shape[0],))
    var_chunks = (min(time_ns.shape[0], 30), min(lat.shape[0], 4))
    root.create_array(variable, data=values, chunks=var_chunks)
    root.attrs["q4r_role"] = "test-fixture-convert"
    return path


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


@pytest.fixture
def tiny_result_bootstrap():
    """Build a per-test synthetic result zarr that also carries the
    bootstrap CI arrays, and yield its on-disk path.

    Same generator as ``tiny_result`` but through
    ``build_tiny_result_with_bootstrap``, which adds the
    rank-2 ``pairwise_*_ci`` and rank-3 ``tcol_*_ci`` arrays the
    kernel writes when ``metrics.bootstrap`` is set (SPEC
    Resolved Decision #7). Without these, the ``tcol_`` branch of
    ``ResultReader.as_xarray`` was never exercised against a
    rank-3 array.
    """
    from tests.analysis_reader.build_fixtures import build_tiny_result_with_bootstrap

    out = (
        REPO_ROOT
        / "target"
        / "test-output"
        / "analysis_reader"
        / f"tiny_ci_{uuid.uuid4().hex}.zarr"
    )
    build_tiny_result_with_bootstrap(out, force=True)
    yield out


@pytest.fixture
def ismn_result():
    """Build the ISMN ``inherits-from`` chain (Task 44, ADR-0032)
    and yield the **result** zarr path.

    The chain is ``result → aligned → convert``; the ``convert``
    store carries ``.q4r/ismn_stations.json`` and
    ``.q4r/land_mask.json``. Generator script:
    ``tests.analysis_reader.build_fixtures.build_ismn_reader_chain``.
    """
    from tests.analysis_reader.build_fixtures import build_ismn_reader_chain

    root = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"ismn_{uuid.uuid4().hex}"
    yield build_ismn_reader_chain(root, force=True)


@pytest.fixture
def ismn_chain_without_station_table():
    """Same chain as ``ismn_result`` but with no station table
    anywhere — the ``KeyError`` paths per ADR-0032."""
    from tests.analysis_reader.build_fixtures import build_ismn_reader_chain

    root = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"ismn_ni_{uuid.uuid4().hex}"
    yield build_ismn_reader_chain(root, with_ismn=False, force=True)


@pytest.fixture
def ismn_reference_side_table():
    """The production shape: ISMN is the **reference**, so the station
    table hangs off the hop-1 store's ``reference.txt``.

    Every other ISMN fixture here puts the table where
    ``comparison.txt`` points, which is the shape ``nsmc_vs_ismn_*`` runs
    have (ISMN as the comparison). Shape 2 — ``ismn_vs_nsmc_smap_*``, the
    whole 5-year campaign — has ISMN as the reference, so the table is on
    the other pointer. A resolver that walks only ``comparison.txt``
    passes all of them and still fails on every real store.
    """
    from tests.analysis_reader.build_fixtures import build_ismn_reader_chain

    root = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"ismn_ref_{uuid.uuid4().hex}"
    yield build_ismn_reader_chain(root, table_on="reference", force=True)


@pytest.fixture
def ismn_same_band_chain():
    """Same-band AC-5 regression fixture (rev per ADR-0044).

    Two sensors of one station, one depth band, differing only in
    ``sensor_type``. The test that consumes this fixture pins the
    "no mean, no collapse" guarantee: under the pre-ADR-0044
    ``(depth_m,)`` key the two rows would have collapsed into one
    row and one of the two sensor values would be silently lost.
    """
    from tests.analysis_reader.build_fixtures import (
        ISMN_SAME_BAND_METRIC_VALUES,
        ISMN_SAME_BAND_N_ENTRIES,
        ISMN_SAME_BAND_STATION_ROWS,
        build_ismn_reader_chain,
    )

    root = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"ismn_sb_{uuid.uuid4().hex}"
    yield build_ismn_reader_chain(
        root,
        force=True,
        station_rows=list(ISMN_SAME_BAND_STATION_ROWS),
        metric_values=dict(ISMN_SAME_BAND_METRIC_VALUES),
        n_entries=ISMN_SAME_BAND_N_ENTRIES,
    )


@pytest.fixture
def ismn_pipeline_inputs():
    """Convert-style (reference, ISMN comparison) stores for the
    end-to-end ``run_validation`` ISMN aggregate flow.

    Yields the dict returned by
    ``build_fixtures.build_ismn_pipeline_inputs``: the two zarr
    paths, the comparison's ``.q4r/ismn_stations.json`` path, the
    shared time axis / grid, and the per-store value arrays.
    """
    from tests.analysis_reader.build_fixtures import build_ismn_pipeline_inputs

    root = REPO_ROOT / "target" / "test-output" / "analysis_reader" / f"ismn_pl_{uuid.uuid4().hex}"
    yield build_ismn_pipeline_inputs(root, force=True)


@pytest.fixture
def synthetic_pair(tmp_path: Path):
    """Build a tiny non-ISMN (ref, cmp) convert-style pair sharing a
    4-pixel grid and 30 daily timesteps.

    Per-pixel time series are deterministic sin/cos functions so
    every per-pixel column has non-zero variance (avoids the
    zero-variance NaN path in the Pearson kernel). Yields
    ``(ref_path, cmp_path, ref_values, cmp_values)`` so tests can
    assert against the input arrays.
    """
    time_ref = np.arange(EPOCH, EPOCH + 30 * DAY_NS, DAY_NS, dtype=np.int64)
    time_cmp = time_ref + (6 * 3_600_000_000_000)  # +6 h drift
    lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)
    lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)
    gpi = np.arange(4, dtype=np.int64)
    n_t = time_ref.shape[0]
    n_p = lat.shape[0]
    # Per-pixel sinusoids so each column has variance. Pixel index
    # p adds a frequency offset; the comparison is the reference
    # with a +0.1 bias so Pearson R is finite and ~0.99.
    t = np.arange(n_t, dtype=np.float64)
    ref_values = np.zeros((n_t, n_p), dtype=np.float64)
    cmp_values = np.zeros((n_t, n_p), dtype=np.float64)
    for p in range(n_p):
        ref_values[:, p] = np.sin(2 * np.pi * (t + p) / 10) + 1.0
        cmp_values[:, p] = ref_values[:, p] + 0.1
    ref_path = build_convert_style_zarr(
        tmp_path / "ref.zarr",
        time_ns=time_ref,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=ref_values,
    )
    cmp_path = build_convert_style_zarr(
        tmp_path / "cmp.zarr",
        time_ns=time_cmp,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_values,
    )
    return ref_path, cmp_path, ref_values, cmp_values
