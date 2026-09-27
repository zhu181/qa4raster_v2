"""End-to-end pipeline: full pipeline on the committed fixture vs
the committed reference values.

Task 15 (``ref-tests metric + matching + schema equivalence``)
SPEC-ref-tests.md § "4. End-to-end pipeline (Python-side,
full-pipeline, one-bbox-one-year-real-data)".

Drives the documented end-user workflow from Python:

1. Read the committed pair-aligned fixture (the
   ``fixtures/tiny_synthetic.zarr/`` produced by the real
   ``align.reference_driven`` pipeline — Task 14) as the
   ground truth.
2. Split its arrays into three per-dataset convert-style zarrs
   (reference + two comparison sites) under a pytest tmp dir.
   The two comparison sites are the committed fixture's
   comparison and a time-rotated copy (``np.roll(cmp, 1, axis=0)``)
   — the same synthetic stand-in the committed tcol reference
   values use (``scripts/build_references.py``).
3. ``align.reference_driven([(ref, cmp), (ref, cmp_b)])`` —
   re-aligns the two pairs to produce two pair-aligned zarrs.
4. ``next_qa4raster._native.run(ValidationConfig(scope=ALL),
   output)`` — runs every metric in the schema (pairwise + tcol +
   stability) over the aligned triples.
5. Read the result zarr via ``zarr-python``, compare every metric
   array against the committed ``fixtures/expected/<name>.npy``
   reference values using the per-metric tolerance from
   ``crates/ref-tests/src/tolerance.rs`` (mirrored in
   ``_helpers.tolerance_for``).

Per SPEC-ref-tests.md § Acceptance criteria, the harness
"drives the full pipeline end-to-end on at least one real-data
fixture: synthetic reference + ISMN-derived comparison,
computed via convert → align → rust-core → analysis-reader".
Real SMAP/ISMN fixtures (``smap_one_year.zarr`` /
``ismn_one_year.zarr``) are deferred — no real data exists in
the workspace to seed them and AGENTS.md "Never" forbids
reading raw HDF5/ISMN outside ``convert``. The synthetic
fixture stands in until real data lands; the pipeline shape
(convert-style inputs → align → run → verify) is the same.

Acceptance items covered here (per SPEC-ref-tests.md §
Acceptance criteria for the pipeline test):

- Per-metric equivalence vs the committed reference values.
- Alignment produced every ref row matched
  (``n_matched_rows == T``, ``n_unmatched_rows == 0``).
- Run completed with ``ok_pixels == n_pixels`` (all metrics
  finite on the committed fixture).
- Pipeline runtime reported (the under-5-minutes verification
  item is observational, not asserted).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pytest
import zarr

from _helpers import (
    EXPECTED,
    FIXTURES,
    assert_close_or_both_nan,
    tolerance_for,
    write_zarr,
)
from next_qa4raster._native import (
    DatasetRef,
    MetricScope,
    PairwiseMetric,
    ValidationConfig,
    run as native_run,
)
from next_qa4raster.align import AlignedPair, reference_driven


# --- commit-time expectations -----------------------------------------


# 13 pairwise metrics in the documented schema order. Each
# maps to a ``fixtures/expected/<name>.npy`` reference file
# (1-D, shape ``(n_pixels,)``), except ``mse_decomposition``
# whose reference is the 4-tuple (mse, mse_corr, mse_bias, mse_var)
# per ADR-0033 and whose result-zarr scalar stores only the MSE
# component (SPEC-analysis-reader simplified v1).
_PAIRWISE_METRICS = (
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

# 3 tcol metrics; result arrays are shape (n_pixels, 3). The
# committed reference files are 1-D ``(n_pixels,)``: the per-metric
# ref emits the ``ref_ind = 0`` projection, so only the reference
# dataset's column is pinned (ADR-0030).
_TCOL_METRICS = ("tcol_snr", "tcol_err_std", "tcol_beta")

# Dataset slot the committed tcol references encode. The per-metric
# ref computes the triple for the reference series, which is dataset
# 0 of ``tcol(reference, cmp1, cmp2, ref_ind)``.
_TCOL_REF_IND = 0

# 3 stability metrics; result arrays are shape (n_pixels,)
# and match the committed 1-D reference files directly.
_STABILITY_METRICS = (
    "stability_bulk_slopeR",
    "stability_bulk_slopeBIAS",
    "stability_bulk_slopeurmsd",
)


def _load_npy(name: str) -> np.ndarray:
    """Load one committed reference ``.npy`` as a float64 ndarray."""
    return np.load(EXPECTED / f"{name}.npy").astype(np.float64, copy=False)


def test_full_pipeline_on_committed_fixture(tmp_path):
    """End-to-end: per-dataset zarrs → align → rust-core run →
    every metric agrees with the committed reference values
    within the documented per-metric tolerance."""
    t_start = time.monotonic()

    # 1. Read the committed pair-aligned fixture as ground truth.
    fixture_g = zarr.open_group(str(FIXTURES / "tiny_synthetic.zarr"), mode="r")
    ref_arr = np.asarray(fixture_g["reference"][:], dtype=np.float64)
    cmp_arr = np.asarray(fixture_g["comparison"][:], dtype=np.float64)
    time_ns = np.asarray(fixture_g["time"][:], dtype=np.int64)
    lat = np.asarray(fixture_g["lat"][:], dtype=np.float64)
    lon = np.asarray(fixture_g["lon"][:], dtype=np.float64)
    gpi = np.asarray(fixture_g["gpi"][:], dtype=np.int64)
    assert ref_arr.shape == cmp_arr.shape == (30, 4)
    assert np.isfinite(ref_arr).all() and np.isfinite(cmp_arr).all()

    # 2. Build the second comparison site (np.roll(axis=0, shift=1))
    # and write three convert-style input zarrs into tmp.
    cmp_b = np.roll(cmp_arr, 1, axis=0)
    ref_path = write_zarr(
        tmp_path / "ref.zarr",
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=ref_arr,
    )
    cmp_path = write_zarr(
        tmp_path / "cmp.zarr",
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_arr,
    )
    cmp_b_path = write_zarr(
        tmp_path / "cmp_b.zarr",
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_b,
    )

    # 3. Re-align the two pairs. With identical time axes and
    # a 12-hour window, every ref row matches exactly.
    aligned = reference_driven(
        [
            AlignedPair(
                reference=ref_path, comparison=cmp_path, output=tmp_path / "aligned_0.zarr"
            ),
            AlignedPair(
                reference=ref_path, comparison=cmp_b_path, output=tmp_path / "aligned_1.zarr"
            ),
        ]
    )
    assert len(aligned) == 2
    for p in aligned:
        sidecar = json.loads((Path(p) / ".q4r" / "alignment.json").read_text(encoding="utf-8"))
        assert sidecar["n_matched_rows"] + sidecar["n_unmatched_rows"] == 30
        assert sidecar["n_unmatched_rows"] == 0

    # 4. Run the full metric suite (pairwise + tcol + stability)
    # over the aligned triples. The result zarr is written under
    # the test's tmp dir.
    result_path = tmp_path / "result.zarr"
    summary = native_run(
        ValidationConfig(
            reference=DatasetRef(str(aligned[0]), "reference"),
            comparisons=[
                DatasetRef(str(aligned[0]), "comparison"),
                DatasetRef(str(aligned[1]), "comparison"),
            ],
            scope=MetricScope.ALL,
        ),
        result_path,
    )
    assert summary.n_pixels == 4
    assert summary.ok_pixels == 4, (
        f"expected all 4 pixels to produce finite metric values on the committed "
        f"fixture (per the committed reference values); got {summary.ok_pixels} "
        f"ok / {summary.error_pixels} error / {summary.n_pixels} total"
    )

    # 5. Read the result zarr and compare every metric against
    # the committed reference values within tolerance.
    result_g = zarr.open_group(str(result_path), mode="r")

    # --- pairwise metrics ---
    for name in _PAIRWISE_METRICS:
        result_name = f"pairwise_cmp0_{name}"
        ours = np.asarray(result_g[result_name][:], dtype=np.float64)
        expected = _load_npy(name)
        # mse_decomposition's committed reference is the 4-tuple
        # (mse, mse_corr, mse_bias, mse_var) — pytesmo's order, per
        # ADR-0033; the result zarr stores only the mse scalar
        # (SPEC-analysis-reader simplified v1 kernel), which is slot 0
        # under either convention.
        if name == "mse_decomposition":
            assert expected.ndim == 2 and expected.shape == (4, 4), expected.shape
            expected = expected[:, 0]  # the mse column
            metric_key = name  # tolerance table key
        else:
            assert expected.ndim == 1 and expected.shape == (4,), expected.shape
            metric_key = name
        assert ours.shape == expected.shape == (4,), (name, ours.shape, expected.shape)
        abs_tol, rel_tol = tolerance_for(metric_key)
        for i in range(4):
            assert_close_or_both_nan(metric_key, ours[i], expected[i])

    # --- tcol metrics ---
    for name in _TCOL_METRICS:
        # tcol result arrays are stored at the top level (per
        # SPEC-rust-core.md § Output Store), named "tcol_<metric>",
        # shape (N, 3) — one row per pixel, one column per dataset of
        # the triple.
        metric_key = name.removeprefix("tcol_")
        ours = np.asarray(result_g[name][:], dtype=np.float64)
        expected = _load_npy(name)
        # The committed reference is 1-D (N,): the per-metric ref
        # `tcol_compute` returns the `ref_ind = 0` projection, so the
        # golden covers only dataset slot `_TCOL_REF_IND`. See the
        # `TODO(regen-output-shape)` notes in scripts/build_references.py
        # and crates/rust-core/tests/generate_expected.py.
        assert expected.shape == (4,), (name, expected.shape)
        assert ours.shape == (4, 3), (name, ours.shape)
        abs_tol, rel_tol = tolerance_for(metric_key)
        for i in range(4):
            assert_close_or_both_nan(metric_key, ours[i, _TCOL_REF_IND], expected[i])

    # --- stability metrics ---
    for name in _STABILITY_METRICS:
        ours = np.asarray(result_g[name][:], dtype=np.float64)
        expected = _load_npy(name)
        assert ours.shape == expected.shape == (4,), (name, ours.shape, expected.shape)
        metric_key = name.removeprefix("stability_")
        for i in range(4):
            assert_close_or_both_nan(metric_key, ours[i], expected[i])

    duration = time.monotonic() - t_start
    # The under-5-minutes budget is a verification item checked
    # by observation (the spec's "Test tag v0.0.1-rc.1 successfully
    # publishes wheels to TestPyPI" / "Environment-variable contract
    # enforced by CI" style); we record the duration rather than
    # asserting it, so a slow CI machine doesn't flake the gate.
    print(f"ref-tests e2e pipeline: {duration:.2f}s")


def test_pairwise_is_available_case_end_to_end(tmp_path):
    """ADR-0039 integration pin: a pixel is scored on the timesteps where
    both products are present, and only if at least 5 of them survive.

    This is the test that distinguishes the two NaN policies, which every
    other ref-test fixture cannot do because they are NaN-free and the
    policies coincide there. Under the earlier propagate rule a single
    NaN anywhere made a pixel unscoreable; under available-case it is
    scored on whatever pairs exist.

    It also still pins the Task 68 regression: an all-NaN pixel must be
    NaN, never a manufactured `1.0`. The `spearman_r` defect ranked each
    NaN as its own singleton tie group, so an all-NaN column ranked to
    `[1, .., n]` on both operands and returned exactly `1.0`. Compaction
    makes that unreachable from the runner, and the metric's own guard
    makes it unreachable from a direct caller.

    Pixel layout (T = 30, 4 pixels):

    - pixel 0: all-NaN  -> below the floor, NaN
    - pixel 1: 6 valid pairs -> **scored**, value = metric on those 6
    - pixel 2: 4 valid pairs -> below the floor, NaN
    - pixel 3: complete -> scored
    """
    fixture_g = zarr.open_group(str(FIXTURES / "tiny_synthetic.zarr"), mode="r")
    ref_arr = np.asarray(fixture_g["reference"][:], dtype=np.float64)
    cmp_arr = np.asarray(fixture_g["comparison"][:], dtype=np.float64)
    time_ns = np.asarray(fixture_g["time"][:], dtype=np.int64)
    lat = np.asarray(fixture_g["lat"][:], dtype=np.float64)
    lon = np.asarray(fixture_g["lon"][:], dtype=np.float64)
    gpi = np.asarray(fixture_g["gpi"][:], dtype=np.int64)
    assert ref_arr.shape == (30, 4)

    ref_sparse = ref_arr.copy()
    cmp_sparse = cmp_arr.copy()
    # pixel 0: entirely missing on both sides.
    ref_sparse[:, 0] = np.nan
    cmp_sparse[:, 0] = np.nan
    # pixel 1: exactly 6 co-valid pairs (rows 0..5). Rows 6..9 are present
    # on the reference side and missing on the comparison side, so this
    # also exercises one-sided gaps rather than only rows missing on
    # both sides (rows 10..29).
    cmp_sparse[6:, 1] = np.nan
    ref_sparse[10:, 1] = np.nan
    # pixel 2: exactly 4 co-valid pairs (rows 0..3) — one short of the floor.
    ref_sparse[4:, 2] = np.nan
    cmp_sparse[4:, 2] = np.nan
    # pixel 3 is left complete.

    for px, expected_pairs in ((0, 0), (1, 6), (2, 4), (3, 30)):
        got = int(
            (
                np.isfinite(ref_sparse[:, px]) & np.isfinite(cmp_sparse[:, px])
            ).sum()
        )
        assert got == expected_pairs, f"fixture pixel {px}: {got} != {expected_pairs}"
    # Guard the two cases the assertions below depend on.
    assert (np.isfinite(ref_sparse[:, 1]) & np.isfinite(cmp_sparse[:, 1])).sum() >= 5
    assert (np.isfinite(ref_sparse[:, 2]) & np.isfinite(cmp_sparse[:, 2])).sum() < 5

    ref_path = write_zarr(
        tmp_path / "ref_nan.zarr",
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=ref_sparse,
    )
    cmp_path = write_zarr(
        tmp_path / "cmp_nan.zarr",
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=cmp_sparse,
    )

    aligned = reference_driven(
        [
            AlignedPair(
                reference=ref_path,
                comparison=cmp_path,
                output=tmp_path / "aligned_nan.zarr",
            )
        ]
    )
    assert len(aligned) == 1

    result_path = tmp_path / "result_nan.zarr"
    summary = native_run(
        ValidationConfig(
            reference=DatasetRef(str(aligned[0]), "reference"),
            comparisons=[DatasetRef(str(aligned[0]), "comparison")],
            scope=MetricScope.PAIRWISE,
            pairwise=[PairwiseMetric.PEARSON_R, PairwiseMetric.SPEARMAN_R],
        ),
        result_path,
    )

    result_g = zarr.open_group(str(result_path), mode="r")
    pear = np.asarray(result_g["pairwise_cmp0_pearson_r"][:], dtype=np.float64)
    spear = np.asarray(result_g["pairwise_cmp0_spearman_r"][:], dtype=np.float64)

    # The Task 68 regression: no manufactured correlation from no data.
    assert np.isnan(spear[0]), (
        "an all-NaN pixel must be NaN; got "
        f"{spear[0]!r} (1.0 here is the Task 68 defect)"
    )
    assert np.isnan(pear[0])

    # ADR-0039: 6 pairs is above the floor, so pixel 1 IS scored — this is
    # the assertion that fails if the policy regresses to propagate.
    assert np.isfinite(pear[1]), (
        "pixel 1 has 6 co-valid pairs and must be scored under "
        f"available-case; got {pear[1]!r} (NaN here means propagate is back)"
    )
    assert np.isfinite(spear[1])
    # And the value must be that of the metric on exactly those 6 pairs.
    m = np.isfinite(ref_sparse[:, 1]) & np.isfinite(cmp_sparse[:, 1])
    expected = np.corrcoef(ref_sparse[m, 1], cmp_sparse[m, 1])[0, 1]
    assert pear[1] == pytest.approx(expected, rel=1e-12), (
        "the score must come from the compacted pairs only; "
        f"got {pear[1]!r}, expected {expected!r}"
    )

    # One short of the floor: unscored.
    assert np.isnan(pear[2]), (
        "pixel 2 has only 4 co-valid pairs, one below MIN_VALID_TIMESTEPS"
    )
    assert np.isnan(spear[2])

    # A complete pixel is unaffected by the rule.
    assert np.isfinite(pear[3])
    assert np.isfinite(spear[3])

    # Task 69: ok/error partition `n_pixels`, and neither field alone
    # reveals whether the run was healthy — `n_pixels_with_any_metric` does.
    assert summary.n_pixels == 4
    assert summary.ok_pixels + summary.error_pixels == summary.n_pixels
    assert summary.ok_pixels == 2, (
        "pixels 1 and 3 are fully scorable; "
        f"got ok={summary.ok_pixels} error={summary.error_pixels}"
    )
    assert summary.error_pixels == 2

    run_json = json.loads((result_path / ".q4r" / "run.json").read_text(encoding="utf-8"))
    assert run_json["n_pixels_with_any_metric"] == 2, (
        "the sparse-but-healthy signal must report the 2 pixels that "
        f"produced a metric; got {run_json}"
    )
    assert run_json["ok_pixels"] + run_json["error_pixels"] == run_json["n_pixels"]


def _ns(dt: np.datetime64) -> int:
    """Nanoseconds since the Unix epoch, as the stores record time."""
    return int(np.datetime64(dt, "ns").astype(np.int64))


def test_time_range_end_bound_is_end_of_day_on_both_axis_types(tmp_path):
    """ADR-0040, pinned on a midnight-stamped **and** an hourly axis.

    A bare-date `time_range` end bound means the end of that day, so
    `["2017-01-01", "2017-01-07"]` covers all seven days. Before
    ADR-0040 the bare date parsed to midnight and the inclusive window
    admitted only the first instant of the 7th, which silently truncated
    a 7-day request on any sub-daily axis while leaving midnight-stamped
    axes untouched — which is exactly why the defect survived.

    The probe is `bias`, whose value is the mean over the selected rows.
    Each store is built so that the reference is `1.0` on days 1–6 and
    `0.0` on the 7th, with the comparison all `0.0`; `bias` is therefore
    the share of selected rows that fall on days 1–6, and the row count
    is readable straight off the value:

    - midnight axis (7 rows): 6/7 either way — **the ADR must not move
      this**, because every satellite store looks like this.
    - hourly axis (168 rows): 6/7 under the ADR, but 144/145 before it.
    """
    last_day = np.datetime64("2017-01-07T00:00:00")
    n_pixels = 2
    lat = np.array([10.0, 20.0])
    lon = np.array([30.0, 40.0])
    gpi = np.array([0, 1], dtype=np.int64)

    midnight_t = np.array(
        [_ns(np.datetime64("2017-01-01") + np.timedelta64(d, "D")) for d in range(7)],
        dtype=np.int64,
    )
    hourly_t = np.array(
        [
            _ns(np.datetime64("2017-01-01T00:00:00") + np.timedelta64(h, "h"))
            for h in range(7 * 24)
        ],
        dtype=np.int64,
    )
    assert midnight_t.size == 7
    assert hourly_t.size == 168

    def build(time_ns: np.ndarray, path: Path) -> Path:
        """reference 1.0 before the 7th, 0.0 on the 7th; comparison 0.0."""
        after = (time_ns >= _ns(last_day)).astype(np.float64)
        ref = np.tile(1.0 - after, (n_pixels, 1)).T
        cmp_ = np.zeros((time_ns.size, n_pixels), dtype=np.float64)
        write_zarr(path / "ref.zarr", time_ns=time_ns, lat=lat, lon=lon, gpi=gpi, values=ref)
        write_zarr(path / "cmp.zarr", time_ns=time_ns, lat=lat, lon=lon, gpi=gpi, values=cmp_)
        return path

    cases = {
        "midnight": (midnight_t, 6 / 7, "unchanged by ADR-0040"),
        # 144 rows on days 1-6 out of 168; the pre-ADR-0040 window kept
        # only 145 rows (144 + 2017-01-07T00:00), giving 144/145.
        "hourly": (hourly_t, 144 / 168, "must NOT be 144/145"),
    }

    for name, (time_ns, expected_bias, note) in cases.items():
        case_dir = tmp_path / name
        build(time_ns, case_dir)

        result_path = case_dir / "result.zarr"
        native_run(
            ValidationConfig(
                reference=DatasetRef(str(case_dir / "ref.zarr"), "soil_moisture"),
                comparisons=[DatasetRef(str(case_dir / "cmp.zarr"), "soil_moisture")],
                scope=MetricScope.PAIRWISE,
                pairwise=[PairwiseMetric.BIAS],
                time_range=("2017-01-01", "2017-01-07"),
            ),
            result_path,
        )

        g = zarr.open_group(str(result_path), mode="r")
        bias = np.asarray(g["pairwise_cmp0_bias"][:], dtype=np.float64)
        assert np.isfinite(bias).all(), f"{name}: bias must be finite, got {bias!r}"
        assert bias == pytest.approx(expected_bias, rel=1e-12), (
            f"{name} axis: the window must select every timestep through the "
            f"end of 2017-01-07 ({note}); expected bias {expected_bias!r}, "
            f"got {bias.tolist()!r}"
        )

    # Spell out the regression the ADR fixes, so a revert is unambiguous.
    hourly_expected = 144 / 168
    hourly_before_adr_0040 = 144 / 145
    assert hourly_expected != pytest.approx(hourly_before_adr_0040, rel=1e-12)
    assert hourly_expected == pytest.approx(6 / 7, rel=1e-12)


def test_time_range_end_bound_normalisation_reaches_the_binding(tmp_path):
    """A bare end date and an explicit midnight stamp must differ.

    This is the binding-level counterpart to the axis test above: the
    normalisation lives in `parse_time_range`, so it is visible as a
    difference in selected rows rather than only in a Rust unit test.
    Both runs use an hourly axis; `["2017-01-01", "2017-01-07"]` keeps
    all 168 rows while `["2017-01-01", "2017-01-07T00:00:00"]` keeps 145.
    """
    n_pixels = 1
    lat, lon, gpi = np.array([10.0]), np.array([30.0]), np.array([0], dtype=np.int64)
    hourly_t = np.array(
        [
            _ns(np.datetime64("2017-01-01T00:00:00") + np.timedelta64(h, "h"))
            for h in range(7 * 24)
        ],
        dtype=np.int64,
    )
    after = (hourly_t >= _ns(np.datetime64("2017-01-07T00:00:00"))).astype(np.float64)
    ref = (1.0 - after).reshape(-1, n_pixels)
    cmp_ = np.zeros((hourly_t.size, n_pixels), dtype=np.float64)
    write_zarr(tmp_path / "ref.zarr", time_ns=hourly_t, lat=lat, lon=lon, gpi=gpi, values=ref)
    write_zarr(tmp_path / "cmp.zarr", time_ns=hourly_t, lat=lat, lon=lon, gpi=gpi, values=cmp_)

    def bias_for(end: str) -> float:
        out = tmp_path / f"result_{end.replace(':', '')}.zarr"
        native_run(
            ValidationConfig(
                reference=DatasetRef(str(tmp_path / "ref.zarr"), "soil_moisture"),
                comparisons=[DatasetRef(str(tmp_path / "cmp.zarr"), "soil_moisture")],
                scope=MetricScope.PAIRWISE,
                pairwise=[PairwiseMetric.BIAS],
                time_range=("2017-01-01", end),
            ),
            out,
        )
        a = np.asarray(
            zarr.open_group(str(out), mode="r")["pairwise_cmp0_bias"][:], dtype=np.float64
        )
        assert np.isfinite(a).all()
        return float(a[0])

    bare = bias_for("2017-01-07")
    stamped = bias_for("2017-01-07T00:00:00")

    assert bare == pytest.approx(144 / 168, rel=1e-12), (
        f"a bare end date must cover the whole of the 7th; got bias {bare!r}"
    )
    assert stamped == pytest.approx(144 / 145, rel=1e-12), (
        "an explicit midnight timestamp must keep its exact-instant meaning; "
        f"got bias {stamped!r}"
    )
    assert bare < stamped, "the bare date must select strictly more rows"
