"""End-to-end tests for ``next_qa4raster.run_validation``.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
SPEC-analysis-reader.md § Acceptance criteria for the orchestration
function (per ``tasks/todo.md`` Task 17 AC 1 + 5):

- ``run_validation`` drives ``parse_config`` → ``align.reference_driven``
  → ``_native.run`` and returns a ``RunResult``.
- The ``RunResult`` carries the output zarr path, the
  ``RunSummary``, and a stable ``config_hash`` (SHA-256 of the
  parsed config — useful for cache keys).
- The legacy ``neo_qa4raster`` config shape produces equivalent
  output to the new canonical shape (Task 17 verification 4:
  "Legacy config path produces equivalent output to new config").
- ``run_validation`` raises ``ConfigError`` for an invalid
  config and ``PipelineError`` for a missing reference zarr.

The tests build their inputs inline with ``zarr-python`` so the
fixture shape is documented in the test file (the synthetic
result zarr in ``tests/analysis_reader/build_fixtures.py``
mirrors the kernel's output, but a real e2e needs actual
``convert``-style inputs that ``align`` accepts). The conftest
fixture ``synthetic_pair`` writes two convert-style stores under
the workspace-local test-output dir.

Notes:

- The kernel writes ``lat`` / ``lon`` / ``gpi`` aux arrays into
  the result store (Task 17's addition). The e2e tests assert
  these are present + verbatim from the reference, so the
  cross-spec contract (SPEC-analysis-reader § OQ3 = A ↔
  SPEC-rust-core.md § Changelog) is exercised here.
- Tests skip if ``_native`` isn't importable (no compiled
  extension in the venv); the docstring of every test names the
  gate so the skip reason is recorded.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster.analysis import ResultReader
from next_qa4raster.config import parse_config
from next_qa4raster.errors import ConfigError, PipelineError
from next_qa4raster.pipeline import RunResult, run_validation

# Day in nanoseconds — matches ``tests/align/build_fixtures.py``
# so this fixture's clock is aligned with the align fixture's.
DAY_NS = 86_400_000_000_000
EPOCH = 1_577_836_800_000_000_000  # 2020-01-01T00:00:00Z


def _has_native() -> bool:
    """``True`` iff the compiled ``_native`` extension is importable."""
    try:
        import next_qa4raster._native  # noqa: F401

        return True
    except ImportError:
        return False


# --- shared fixture builders --------------------------------------------


def _build_convert_style_zarr(
    path: Path,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    values: np.ndarray,
    variable: str = "soil_moisture",
) -> Path:
    """Write a convert-style zarr v3 group at ``path`` (matches
    what ``next_qa4raster_convert`` produces; see SPEC-convert.md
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
def synthetic_pair(tmp_path: Path):
    """Build a tiny (ref, cmp) convert-style pair sharing a 4-pixel
    grid and 30 daily timesteps.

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
    return ref_path, cmp_path, ref_values, cmp_values


def _new_shape_config(ref_path: Path, cmp_path: Path, output: Path) -> dict:
    """A minimal-but-complete new-shape config dict."""
    return {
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
        "output": str(output),
    }


def _legacy_shape_config(ref_path: Path, cmp_path: Path, output: Path) -> dict:
    """A legacy ``neo_qa4raster`` ``validation_run`` shape — same
    intent as ``_new_shape_config``, expressed in the deprecated
    keys (the deprecation adapter translates it)."""
    return {
        "validation_run": {
            "datasets": [
                {
                    "short_name": "ref",
                    "reader": "ignored-in-v1",
                    "storage_path": str(ref_path),
                },
                {
                    "short_name": "cmp",
                    "reader": "ignored-in-v1",
                    "storage_path": str(cmp_path),
                },
            ],
            "metrics": ["pearson_r", "bias", "rmsd"],
            "tcol": False,
            "temporal_matching": 12.0,
            "output_root": str(output.parent),
            "run_id": output.stem,
        }
    }


# --- happy path: new shape ---------------------------------------------


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_returns_run_result(synthetic_pair, tmp_path: Path):
    """``run_validation`` returns a ``RunResult`` with the
    documented fields."""
    ref_path, cmp_path, _ref_values, _cmp_values = synthetic_pair
    output = tmp_path / "result.zarr"
    cfg = _new_shape_config(ref_path, cmp_path, output)

    result = run_validation(cfg, output)

    assert isinstance(result, RunResult)
    assert Path(result.output_zarr) == output
    assert result.summary.run_id.startswith("run-") or result.summary.run_id
    assert result.summary.n_pixels == 4
    assert result.summary.ok_pixels == 4
    assert result.summary.error_pixels == 0
    # config_hash is a stable SHA-256 of the parsed config
    assert isinstance(result.config_hash, str)
    assert len(result.config_hash) == 64  # hex sha-256


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_writes_result_zarr_with_documented_schema(synthetic_pair, tmp_path: Path):
    """The result zarr carries the full schema: pairwise scalars
    per (combination, metric), tcol, stability, and the
    auxiliary ``lat`` / ``lon`` / ``gpi`` coords (Task 17's
    addition per SPEC-analysis-reader § OQ3 = A)."""
    ref_path, cmp_path, _r, _c = synthetic_pair
    output = tmp_path / "result.zarr"
    cfg = _new_shape_config(ref_path, cmp_path, output)
    run_validation(cfg, output)

    g = zarr.open_group(output, mode="r")
    names = set(g.array_keys())
    assert {"lat", "lon", "gpi"} <= names
    # 3 requested pairwise metrics × 1 comparison.
    assert {"pairwise_cmp0_pearson_r", "pairwise_cmp0_bias", "pairwise_cmp0_rmsd"} <= names
    # Aux coord values copied verbatim from the reference store.
    np.testing.assert_array_equal(g["lat"][:], np.array([10.0, 20.0, 30.0, 40.0]))
    np.testing.assert_array_equal(g["lon"][:], np.array([-10.0, 0.0, 10.0, 20.0]))
    np.testing.assert_array_equal(g["gpi"][:], np.arange(4, dtype=np.int64))
    # RunSummary sidecar parses.
    sidecar = json.loads((output / ".q4r" / "run.json").read_text())
    assert sidecar["n_pixels"] == 4
    assert sidecar["ok_pixels"] == 4


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_open_yields_a_working_reader(synthetic_pair, tmp_path: Path):
    """``RunResult.open()`` returns a ``ResultReader`` whose
    ``as_xarray`` and ``as_numpy`` work end-to-end against the
    output zarr — the documented handoff from the orchestrator
    to the analysis surface."""
    ref_path, cmp_path, _r, _c = synthetic_pair
    output = tmp_path / "result.zarr"
    cfg = _new_shape_config(ref_path, cmp_path, output)
    result = run_validation(cfg, output)

    reader = result.open()
    assert isinstance(reader, ResultReader)
    # The reader's as_numpy + as_xarray contracts hold.
    pearson = reader.as_numpy("pearson_r")
    assert pearson.shape == (4,)
    ds = reader.as_xarray()
    assert "pixel" in ds.sizes and "metric" in ds.sizes


# --- legacy → new equivalence ------------------------------------------


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_legacy_config_produces_equivalent_result_zarr(synthetic_pair, tmp_path: Path):
    """``Task 17 verification 4``: the legacy ``neo_qa4raster``
    ``validation_run`` shape (via the deprecation adapter) produces
    a result zarr with the same schema + same numeric content as
    the new canonical shape."""
    ref_path, cmp_path, _r, _c = synthetic_pair

    new_output = tmp_path / "new.zarr"
    legacy_output = tmp_path / "legacy.zarr"

    new_cfg = _new_shape_config(ref_path, cmp_path, new_output)
    legacy_cfg = _legacy_shape_config(ref_path, cmp_path, legacy_output)

    # Both routes must accept their respective input shapes without
    # raising ConfigError. The legacy shape emits DeprecationWarning
    # entries per field — suppress them in this test for clarity.
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        new_result = run_validation(new_cfg, new_output)
        legacy_result = run_validation(legacy_cfg, legacy_output)

    assert new_result.summary.ok_pixels == legacy_result.summary.ok_pixels
    assert new_result.summary.n_pixels == legacy_result.summary.n_pixels

    g_new = zarr.open_group(new_output, mode="r")
    g_legacy = zarr.open_group(legacy_output, mode="r")
    new_names = set(g_new.array_keys())
    legacy_names = set(g_legacy.array_keys())
    assert {"lat", "lon", "gpi"} <= new_names
    assert {"lat", "lon", "gpi"} <= legacy_names
    # Pairwise arrays match exactly: both configs requested the same 3
    # metrics against the same (ref, cmp) pair, so the underlying
    # ``_native.run`` produces identical numeric content.
    for name in ("pairwise_cmp0_pearson_r", "pairwise_cmp0_bias", "pairwise_cmp0_rmsd"):
        np.testing.assert_array_equal(g_new[name][:], g_legacy[name][:])


# --- error paths -------------------------------------------------------


def test_run_validation_raises_configerror_on_invalid_config(tmp_path: Path):
    """An invalid config (missing required ``comparisons``) raises
    ``ConfigError`` — never bare ``Exception``."""
    bad_cfg = {"version": 1}  # no reference, no comparisons
    with pytest.raises(ConfigError):
        run_validation(bad_cfg, tmp_path / "out.zarr")


def test_run_validation_raises_pipelineerror_on_missing_reference(synthetic_pair, tmp_path: Path):
    """A valid config whose ``reference.dataset_zarr`` doesn't
    exist on disk raises ``PipelineError`` (the documented
    failure mode for the orchestrator)."""
    _ref_path, cmp_path, _r, _c = synthetic_pair
    output = tmp_path / "out.zarr"
    bad_cfg = _new_shape_config(Path("Z:/nonexistent/path/ref.zarr"), cmp_path, output)
    with pytest.raises(PipelineError):
        run_validation(bad_cfg, output)


# --- config_hash reproducibility ----------------------------------------


def test_config_hash_is_stable_under_repeated_parse(tmp_path: Path):
    """``config_hash`` is a stable SHA-256 of the parsed
    ``ConfigDict`` — two ``parse_config`` calls on equivalent
    inputs produce the same hash, which is what cache keys need."""
    cfg = _new_shape_config(
        tmp_path / "ref.zarr",
        tmp_path / "cmp.zarr",
        tmp_path / "out.zarr",
    )
    parsed_a = parse_config(cfg)
    parsed_b = parse_config(cfg)
    h_a = hashlib.sha256(parsed_a.model_dump_json().encode("utf-8")).hexdigest()
    h_b = hashlib.sha256(parsed_b.model_dump_json().encode("utf-8")).hexdigest()
    assert h_a == h_b
