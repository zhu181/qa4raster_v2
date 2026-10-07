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

from next_qa4raster.config import parse_config
from next_qa4raster.errors import ConfigError, PipelineError
from next_qa4raster.pipeline import RunResult, run_validation

# ADR-0050: `ResultReader` lives in `next_qa4raster_analysis`, a separate
# distribution that does not depend on this one and is not depended on by
# it. This file is the cross-package integration test — "the store this
# pipeline writes is readable by the analysis package" — and it is the
# only place that claim can be checked, because either package alone
# cannot check it. `importorskip` rather than a hard dependency: the
# pipeline's own suite must stay green without the sibling installed, and
# a skipped integration test is honest about what it did not prove.
#
# The mirror-image gap is recorded on the analysis side: that
# `write_ismn_aggregates` accepts a *pipeline-produced* store, which no
# single-package test can assert. Filed in `tasks/todo.md`.
ResultReader = pytest.importorskip(
    "next_qa4raster_analysis", reason="ADR-0050: next_qa4raster_analysis not installed"
).ResultReader
write_ismn_aggregates = pytest.importorskip(
    "next_qa4raster_analysis", reason="ADR-0050: next_qa4raster_analysis not installed"
).write_ismn_aggregates


def _has_native() -> bool:
    """``True`` iff the compiled ``_native`` extension is importable."""
    try:
        import next_qa4raster._native  # noqa: F401

        return True
    except ImportError:
        return False


# The shared convert-style fixture builders (``synthetic_pair``,
# ``build_convert_style_zarr``) live in ``conftest.py`` so
# ``test_ismn_aggregates.py`` reuses the exact same non-ISMN pair.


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
    # Task 44 / ADR-0032: the result zarr records what the kernel
    # consumed, and a non-ISMN comparison gets no aggregates sidecar.
    inherits = output / ".q4r" / "inherits-from"
    assert (inherits / "reference.txt").is_file()
    assert (inherits / "comparison_00.txt").is_file()
    aligned = output.parent / f"{output.stem}_aligned" / "ref_vs_cmp.zarr"
    assert Path((inherits / "comparison_00.txt").read_text().strip()) == aligned.resolve()
    assert not (output / ".q4r" / "ismn_aggregates.json").exists()


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_output_is_readable_by_the_analysis_package(synthetic_pair, tmp_path):
    """A store the pipeline writes is readable by ``ResultReader``, whose
    ``as_xarray`` and ``as_numpy`` work end-to-end — the documented
    handoff from the orchestrator to the analysis surface.

    ADR-0050 renamed this from ``test_run_validation_open_yields_a_
    working_reader`` because ``RunResult.open()`` no longer exists: it was
    the pipeline reaching back into the analysis surface, which is the
    dependency the extraction removes. The handoff is now explicit —
    construct the reader from the run's own output path and summary —
    which is also the shape a real cross-package caller has.
    """
    ref_path, cmp_path, _r, _c = synthetic_pair
    output = tmp_path / "result.zarr"
    cfg = _new_shape_config(ref_path, cmp_path, output)
    result = run_validation(cfg, output)

    reader = ResultReader(result.output_zarr, result.summary)
    assert isinstance(reader, ResultReader)
    # The reader's as_numpy + as_xarray contracts hold.
    pearson = reader.as_numpy("pearson_r")
    assert pearson.shape == (4,)
    ds = reader.as_xarray()
    assert "pixel" in ds.sizes and "metric" in ds.sizes


# --- ISMN aggregate flow (Task 44, rev per ADR-0031 / ADR-0032) --------


def _ismn_shape_config(inputs: dict, output: Path, aggregate_by: list[str]) -> dict:
    """A new-shape config whose comparison is ISMN-derived (its
    ``dataset_zarr`` carries ``.q4r/ismn_stations.json``)."""
    return {
        "version": 1,
        "reference": {
            "short_name": "smap",
            "dataset_zarr": str(inputs["reference"]),
            "variable": "soil_moisture",
        },
        "comparisons": [
            {
                "short_name": "ismn_header",
                "dataset_zarr": str(inputs["comparison"]),
                "variable": "soil_moisture",
                "window_hours": 12.0,
            }
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "bias", "rmsd"],
            "tcol": False,
            "stability": False,
        },
        "ismn_aggregate_by": aggregate_by,
        "output": str(output),
    }


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_ismn_flow_writes_aggregates_and_reader_re_buckets(
    ismn_pipeline_inputs, tmp_path: Path
):
    """The full Task 44 vertical slice: a config with an ISMN-derived
    comparison runs end-to-end, writes the ``inherits-from`` pointers,
    and — via ``next_qa4raster_analysis.write_ismn_aggregates``, since
    ADR-0050 — annotates the store with
    ``.q4r/ismn_aggregates.json``, which the reader re-buckets through
    the same provenance chain via ``aggregate_by_*``.

    SPEC-analysis-reader.md § ISMN re-bucketing config; ADR-0032;
    ADR-0050 (producer moved out of ``run_validation``).
    """
    output = tmp_path / "ismn_e2e.zarr"
    cfg = _ismn_shape_config(ismn_pipeline_inputs, output, ["station", "network", "pixel"])

    result = run_validation(cfg, output)

    # The kernel saw the aligned zarr; the ISMN store has 6 entries.
    assert result.summary.n_pixels == 6
    assert result.summary.ok_pixels == 6

    # The pointers are the pipeline's job and it must still do it — they
    # are how the sidecar writer finds the station table two hops down.
    assert (output / ".q4r" / "inherits-from" / "comparison_00.txt").is_file()

    sidecar_path = write_ismn_aggregates(
        output, cfg["ismn_aggregate_by"], short_names={0: "ismn_header"}, summary=result.summary
    )
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert sidecar["version"] == 1
    assert sidecar["comparisons"][0]["short_name"] == "ismn_header"
    assert {m["metric"] for m in sidecar["comparisons"][0]["metrics"]} == {
        "pearson_r",
        "bias",
        "rmsd",
    }

    reader = ResultReader(result.output_zarr, result.summary)
    station = reader.aggregate_by_station("pearson_r")
    network = reader.aggregate_by_network("pearson_r")
    pixel = reader.aggregate_by_pixel("pearson_r")
    # All six (land_pixel_id, network, depth_from, depth_to,
    # sensor_type, station_id) tuples in the fixture are distinct — the
    # two rows sharing (3, COSMOS, 0.05, 0.05, ThetaProbe-ML2X) differ
    # in station_id, which is part of the station-level index — so the
    # station level yields 6 rows, while the network level collapses them
    # to 5 groups and the pixel level to 2 (land_pixel_id 3 and 7).
    assert len(station) == 6
    assert len(network) == 5
    assert len(pixel) == 2
    assert list(pixel.index) == [3, 7]
    assert pixel.loc[3, "n_sensors"] == 3
    assert pixel.loc[3, "n_networks"] == 2
    # The sidecar's pixel table is the reader's own table.
    records = sidecar["comparisons"][0]["metrics"][0]["aggregates"]["pixel"]["records"]
    assert [r["land_pixel_id"] for r in records] == [3, 7]


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_ismn_aggregate_by_config_selects_the_precomputed_kinds(
    ismn_pipeline_inputs, tmp_path: Path
):
    """``aggregate_by`` controls which aggregates
    ``write_ismn_aggregates`` pre-computes (SPEC § ISMN re-bucketing
    config). Before ADR-0050 this was ``run_validation`` reading
    ``ismn_aggregate_by`` off the config; the config field still records
    the request, but the computation is now an explicit call.
    """
    output = tmp_path / "ismn_pixel_only.zarr"
    cfg = _ismn_shape_config(ismn_pipeline_inputs, output, ["pixel"])
    result = run_validation(cfg, output)

    sidecar_path = write_ismn_aggregates(
        output, cfg["ismn_aggregate_by"], short_names={0: "ismn_header"}, summary=result.summary
    )
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    for entry in sidecar["comparisons"][0]["metrics"]:
        assert set(entry["aggregates"]) == {"pixel"}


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
