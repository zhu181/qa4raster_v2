"""Tests for ``next_qa4raster.analysis.ResultReader``.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
SPEC-analysis-reader.md § Acceptance criteria for the reader
surface (per ``tasks/todo.md`` Task 17 AC 2..4).

Each test builds a fresh synthetic result zarr via the
``tiny_result`` fixture (the build-fixtures script mandated by
AGENTS.md "Never: Hand-edit zarr test fixtures. Always
regenerate via the fixture-build script for that module.") so
tests don't bleed into each other.

The synthetic store carries the documented ``rust-core`` output
shape — 13 pairwise scalars per comparison (2 comparisons),
3 tcol vec3 arrays, 3 stability scalars, plus the auxiliary
``lat`` / ``lon`` / ``gpi`` 1-D coords. The reader exercises
this shape directly (per SPEC-analysis-reader.md § Boundaries
"The reader never writes to the result zarr; it only reads.")
so it is the canonical unit-test target.

Coverage:

- ``summary`` accessor exposes the documented ``RunSummary``
  fields.
- ``as_numpy`` returns flat float64 arrays of the documented
  shape; routes bare keys (``"pearson_r"``, ``"snr"``,
  ``"bulk_slopeR"``) to the matching family and accepts the
  family-prefixed form (``"tcol_snr"``,
  ``"stability_bulk_slopeR"``) verbatim; raises ``KeyError``
  on a missing metric, ``ValueError`` on a negative
  ``combination_idx`` for a pairwise metric.
- ``as_xarray`` returns a ``xarray.Dataset`` with named
  dimensions ``pixel`` / ``combination`` / ``metric`` and
  auxiliary ``lat`` / ``lon`` coords on the ``pixel`` dim
  (SPEC-analysis-reader.md § Resolved Decisions OQ3 = A).
  ``ds.pairwise.sel(combination=0, metric="pearson_r")``
  returns the per-tuple float64 array documented in the SPEC
  § Public Python Surface.
- ``to_netcdf`` writes a netCDF4 file that round-trips through
  ``xarray.open_dataset`` and exposes the same dims / coords.
- FileNotFoundError on a missing result zarr.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import xarray as xr

from next_qa4raster.analysis import ResultReader, selectors

# The build-fixtures script writes 13 pairwise metrics per comparison
# (matches ``PAIRWISE_METRICS`` in
# ``neo_qa4raster/src/neo_qa4raster/io/schema.py`` and the Rust
# ``PairwiseMetric`` enum in
# ``crates/rust-core/src/dataset/schema.rs``).
PAIRWISE_KEYS = (
    "pearson_r",
    "spearman_r",
    "kendall_tau",
    "bias",
    "rmsd",
    "ubrmsd",
    "mse_decomposition",
    "nrmsd",
    "aad",
    "mad",
    "msd",
    "nash_sutcliffe",
    "index_of_agreement",
)
TCOL_KEYS = ("snr", "err_std", "beta")
STABILITY_KEYS = ("bulk_slopeR", "bulk_slopeBIAS", "bulk_slopeurmsd")


def _summary(n_pixels: int = 4) -> SimpleNamespace:
    """Synthetic ``RunSummary`` for the reader.

    The reader stores this on construction and surfaces it via
    ``.summary``; it does not read the RunSummary from the
    sidecar (the constructor receives it directly). Mirrors the
    documented ``RunSummary`` fields so attribute-style tests
    stay readable.
    """
    return SimpleNamespace(
        run_id="test-fixture-run-0001",
        n_pixels=n_pixels,
        ok_pixels=n_pixels,
        error_pixels=0,
        duration_seconds=0.01,
    )


def _reader(path: Path, n_pixels: int = 4) -> ResultReader:
    return ResultReader(path, _summary(n_pixels))


# --- summary --------------------------------------------------------------


def test_summary_exposes_documented_fields(tiny_result: Path):
    """``ResultReader.summary`` exposes the documented RunSummary
    fields (``run_id``, ``n_pixels``, ``ok_pixels``,
    ``error_pixels``, ``duration_seconds``)."""
    rr = _reader(tiny_result)
    s = rr.summary
    assert s.run_id == "test-fixture-run-0001"
    assert s.n_pixels == 4
    assert s.ok_pixels == 4
    assert s.error_pixels == 0
    assert s.duration_seconds == pytest.approx(0.01)


def test_output_zarr_returns_the_constructor_path(tiny_result: Path):
    """``ResultReader.output_zarr`` returns the path the reader
    was constructed with (the on-disk result zarr)."""
    rr = _reader(tiny_result)
    assert Path(rr.output_zarr) == tiny_result


# --- as_numpy: routing and shape ---------------------------------------


@pytest.mark.parametrize("metric_name", PAIRWISE_KEYS)
def test_as_numpy_returns_flat_pairwise_array(tiny_result: Path, metric_name: str):
    """Bare pairwise key → ``pairwise_cmp0_<metric>`` of shape ``(N_pixels,)``."""
    rr = _reader(tiny_result)
    arr = rr.as_numpy(metric_name)
    assert isinstance(arr, np.ndarray)
    assert arr.dtype == np.float64
    assert arr.shape == (4,)


def test_as_numpy_routes_to_paired_combination_index(tiny_result: Path):
    """``combination_idx=1`` selects the second comparison."""
    rr = _reader(tiny_result)
    arr0 = rr.as_numpy("pearson_r", combination_idx=0)
    arr1 = rr.as_numpy("pearson_r", combination_idx=1)
    # The build_fixtures script writes distinct per-comparison values.
    assert not np.array_equal(arr0, arr1)
    assert arr0.shape == arr1.shape == (4,)


def test_as_numpy_accepts_family_prefixed_pairwise_name(tiny_result: Path):
    """``pairwise_cmp0_pearson_r`` resolves verbatim — same array
    as the bare ``pearson_r`` key with ``combination_idx=0``."""
    rr = _reader(tiny_result)
    a = rr.as_numpy("pearson_r", combination_idx=0)
    b = rr.as_numpy("pairwise_cmp0_pearson_r")
    assert np.array_equal(a, b)


@pytest.mark.parametrize("metric_name", TCOL_KEYS)
def test_as_numpy_returns_tcol_array_of_shape_n_times_3(tiny_result: Path, metric_name: str):
    """Tcol metrics are shape ``(N_pixels, 3)`` — three datasets
    in the triple-collocation triple."""
    rr = _reader(tiny_result)
    arr = rr.as_numpy(metric_name)
    assert arr.shape == (4, 3)
    assert arr.dtype == np.float64


def test_as_numpy_accepts_family_prefixed_tcol_name(tiny_result: Path):
    """``tcol_snr`` resolves verbatim — same array as bare ``snr``."""
    rr = _reader(tiny_result)
    a = rr.as_numpy("snr")
    b = rr.as_numpy("tcol_snr")
    assert np.array_equal(a, b)


@pytest.mark.parametrize("key", STABILITY_KEYS)
def test_as_numpy_returns_stability_array(tiny_result: Path, key: str):
    """Stability metrics are shape ``(N_pixels,)``."""
    rr = _reader(tiny_result)
    arr = rr.as_numpy(key)
    assert arr.shape == (4,)
    assert arr.dtype == np.float64


def test_as_numpy_accepts_family_prefixed_stability_name(tiny_result: Path):
    """``stability_bulk_slopeR`` resolves verbatim — same array
    as bare ``bulk_slopeR``."""
    rr = _reader(tiny_result)
    a = rr.as_numpy("bulk_slopeR")
    b = rr.as_numpy("stability_bulk_slopeR")
    assert np.array_equal(a, b)


# --- as_numpy: error paths ---------------------------------------------


def test_as_numpy_raises_keyerror_on_unknown_metric(tiny_result: Path):
    """``KeyError`` on a metric the kernel didn't write — the
    reader never silently returns zeros."""
    rr = _reader(tiny_result)
    with pytest.raises(KeyError, match="not_a_real_metric"):
        rr.as_numpy("not_a_real_metric")


def test_as_numpy_raises_valueerror_on_negative_combination_idx_for_pairwise(
    tiny_result: Path,
):
    """Pairwise metrics require a non-negative combination index."""
    rr = _reader(tiny_result)
    with pytest.raises(ValueError, match="combination_idx"):
        rr.as_numpy("pearson_r", combination_idx=-1)


# --- as_xarray: shape and named dimensions -----------------------------


def test_as_xarray_returns_dataset_with_named_dims(tiny_result: Path):
    """The dataset exposes the SPEC § Public Python Surface's
    documented dimensions: ``pixel``, ``combination``, ``metric``
    (plus ``dataset_idx`` for tcol arrays)."""
    ds = _reader(tiny_result).as_xarray()
    assert isinstance(ds, xr.Dataset)
    assert set(ds.sizes).issuperset({"pixel", "combination", "metric"})
    # tcol adds dataset_idx; pairwise and stability ride along with
    # ``pixel`` as their only dim.
    assert "dataset_idx" in ds.sizes


def test_as_xarray_attaches_lat_lon_as_aux_coords_on_pixel(tiny_result: Path):
    """``lat`` and ``lon`` are attached as auxiliary coords on the
    ``pixel`` dim (SPEC-analysis-reader.md § Resolved Decisions
    OQ3 = A). ``gpi`` is the index coord."""
    ds = _reader(tiny_result).as_xarray()
    assert "lat" in ds.coords
    assert "lon" in ds.coords
    assert ds["lat"].dims == ("pixel",)
    assert ds["lon"].dims == ("pixel",)
    assert ds["pixel"].values.tolist() == [0, 1, 2, 3]


def test_as_xarray_pairwise_stacked_variable_has_documented_dims(tiny_result: Path):
    """The pairwise metrics are stacked into a single ``pairwise``
    variable with dims ``(combination, metric, pixel)`` so
    ``result.sel(combination=0, metric="pearson_r")`` returns the
    per-tuple float64 array the SPEC documents."""
    ds = _reader(tiny_result).as_xarray()
    assert "pairwise" in ds.data_vars
    pw = ds["pairwise"]
    assert pw.dims == ("combination", "metric", "pixel")
    # sel returns the per-tuple slice of shape (pixel,).
    sel = pw.sel(combination=0, metric="pearson_r")
    assert sel.shape == (4,)
    assert sel.dtype == np.float64


def test_as_xarray_carries_tcol_and_stability_variables(tiny_result: Path):
    """Tcol and stability metrics keep their per-family
    variables; the AC says tcol dimensions are
    ``(pixel, dataset_idx)`` for the per-metric variables."""
    ds = _reader(tiny_result).as_xarray()
    assert "tcol_snr" in ds.data_vars
    assert "tcol_err_std" in ds.data_vars
    assert "tcol_beta" in ds.data_vars
    assert "stability_bulk_slopeR" in ds.data_vars
    assert "stability_bulk_slopeBIAS" in ds.data_vars
    assert "stability_bulk_slopeurmsd" in ds.data_vars


# --- as_xarray: bootstrap CI arrays (SPEC Resolved Decision #7) -----------
#
# A tcol + bootstrap result carries rank-3 ``tcol_*_ci`` arrays. The
# ``tcol_`` branch used to pass them straight to ``xarray.DataArray``
# with 2 dims, so every such result raised
# ``ValueError: different number of dimensions on data and dims: 3 vs 2``.


def test_as_xarray_opens_a_result_carrying_bootstrap_ci_arrays(
    tiny_result_bootstrap: Path,
):
    """A tcol + bootstrap result opens instead of raising.

    This is the regression: with the ``_ci`` filter missing from the
    ``tcol_`` branch, this call raised ``ValueError`` on the rank-3
    ``(pixel, dataset_idx, 2)`` arrays.
    """
    ds = _reader(tiny_result_bootstrap).as_xarray()
    assert "tcol_snr" in ds.data_vars
    assert ds["tcol_snr"].dims == ("pixel", "dataset_idx")
    assert ds["tcol_snr"].shape == (4, 3)


def test_as_xarray_excludes_bootstrap_ci_arrays_from_the_dataset(
    tiny_result_bootstrap: Path,
):
    """``*_ci`` arrays are not part of the xarray view.

    They are rank-3 and belong to no dimension set in the view; the
    reader's own docstring and SPEC Resolved Decision #7 both say to
    reach them through ``as_numpy`` instead.
    """
    ds = _reader(tiny_result_bootstrap).as_xarray()
    leaked = sorted(n for n in ds.data_vars if n.endswith("_ci"))
    assert leaked == [], f"CI arrays leaked into the xarray view: {leaked}"


def test_as_numpy_reaches_a_tcol_ci_array_at_full_rank(
    tiny_result_bootstrap: Path,
):
    """The documented escape hatch still works: ``as_numpy`` returns
    the CI array at its true rank-3 shape."""
    rr = _reader(tiny_result_bootstrap)
    ci = rr.as_numpy("tcol_snr_ci")
    assert ci.shape == (4, 3, 2)
    assert ci.dtype == np.float64


def test_as_xarray_dataset_is_identical_with_and_without_ci_arrays(
    tiny_result: Path,
    tiny_result_bootstrap: Path,
):
    """Adding bootstrap CIs must not change the metric view.

    The CI arrays are additive on disk, so the ``as_xarray`` dataset
    over a bootstrapped run has to match the non-bootstrapped one
    variable-for-variable and value-for-value. This pins that the
    filter drops the CI arrays *silently* rather than perturbing the
    rest of the view.
    """
    plain = _reader(tiny_result).as_xarray()
    booted = _reader(tiny_result_bootstrap).as_xarray()

    assert sorted(plain.data_vars) == sorted(booted.data_vars)
    for name in sorted(plain.data_vars):
        np.testing.assert_allclose(plain[name].values, booted[name].values, err_msg=name)


# --- as_xarray: error paths --------------------------------------------


def test_as_xarray_raises_filenotfound_on_missing_result(tmp_path: Path):
    """``as_xarray`` raises ``FileNotFoundError`` when the result
    zarr does not exist on disk."""
    rr = _reader(tmp_path / "does_not_exist.zarr")
    with pytest.raises(FileNotFoundError):
        rr.as_xarray()


def test_as_numpy_raises_filenotfound_on_missing_result(tmp_path: Path):
    """``as_numpy`` mirrors the same boundary."""
    rr = _reader(tmp_path / "does_not_exist.zarr")
    with pytest.raises(FileNotFoundError):
        rr.as_numpy("pearson_r")


# --- to_netcdf ---------------------------------------------------------


def test_to_netcdf_writes_round_trippable_file(tiny_result: Path, tmp_path: Path):
    """``to_netcdf(path)`` writes a netCDF4 file that
    ``xarray.open_dataset`` can read back with the same dims and
    coords as ``as_xarray``."""
    out = tmp_path / "result.nc"
    _reader(tiny_result).to_netcdf(out)
    assert out.is_file()

    nc = xr.open_dataset(out)
    try:
        assert set(nc.sizes).issuperset({"pixel", "combination", "metric"})
        assert "lat" in nc.coords
        assert "lon" in nc.coords
        assert "pairwise" in nc.data_vars
        # Per-tuple slice round-trips.
        sel = nc["pairwise"].sel(combination=0, metric="pearson_r")
        assert sel.shape == (4,)
    finally:
        nc.close()


def test_to_netcdf_attaches_run_summary_as_attrs(tiny_result: Path, tmp_path: Path):
    """``to_netcdf`` writes the RunSummary fields as global attrs
    so downstream tools can read per-pixel counts without re-reading
    the sidecar JSON."""
    out = tmp_path / "result.nc"
    rr = _reader(tiny_result)
    rr.to_netcdf(out)
    nc = xr.open_dataset(out)
    try:
        assert nc.attrs["run_id"] == rr.summary.run_id
        assert int(nc.attrs["n_pixels"]) == rr.summary.n_pixels
        assert int(nc.attrs["ok_pixels"]) == rr.summary.ok_pixels
        assert int(nc.attrs["error_pixels"]) == rr.summary.error_pixels
        assert float(nc.attrs["duration_seconds"]) == pytest.approx(rr.summary.duration_seconds)
    finally:
        nc.close()


# --- selectors ---------------------------------------------------------


def test_selectors_pairwise_metric_routes_correctly(tiny_result: Path):
    """``selectors.pairwise_metric`` wraps ``as_numpy`` and routes
    bare pairwise keys with the ``comparison_idx`` argument."""
    rr = _reader(tiny_result)
    assert np.array_equal(
        selectors.pairwise_metric(rr, "pearson_r", 0),
        rr.as_numpy("pearson_r", combination_idx=0),
    )
    assert np.array_equal(
        selectors.pairwise_metric(rr, "bias", 1),
        rr.as_numpy("bias", combination_idx=1),
    )


def test_selectors_tcol_metric_routes_correctly(tiny_result: Path):
    """``selectors.tcol_metric`` accepts bare (``"snr"``) and
    family-prefixed (``"tcol_snr"``) keys and routes to the tcol
    family — the ``combination_idx`` is ignored."""
    rr = _reader(tiny_result)
    assert np.array_equal(selectors.tcol_metric(rr, "snr"), rr.as_numpy("snr"))
    assert np.array_equal(selectors.tcol_metric(rr, "tcol_snr"), rr.as_numpy("snr"))


def test_selectors_stability_metric_routes_correctly(tiny_result: Path):
    """``selectors.stability_metric`` accepts bare (``"bulk_slopeR"``)
    and family-prefixed (``"stability_bulk_slopeR"``) keys."""
    rr = _reader(tiny_result)
    assert np.array_equal(
        selectors.stability_metric(rr, "bulk_slopeR"),
        rr.as_numpy("bulk_slopeR"),
    )
    assert np.array_equal(
        selectors.stability_metric(rr, "stability_bulk_slopeR"),
        rr.as_numpy("bulk_slopeR"),
    )


# --- sidecar JSON (the .q4r/run.json kernel writes) -------------------


def test_sidecar_json_is_present_on_the_fixture(tiny_result: Path):
    """The build_fixtures script writes a sidecar JSON with the
    RunSummary fields; the kernel writes the same shape. Reading
    the sidecar parses as JSON and exposes the documented keys."""
    sidecar = json.loads((tiny_result / ".q4r" / "run.json").read_text())
    assert sidecar["run_id"] == "test-fixture-run-0001"
    assert sidecar["n_pixels"] == 4
    assert sidecar["ok_pixels"] == 4
    assert sidecar["error_pixels"] == 0
