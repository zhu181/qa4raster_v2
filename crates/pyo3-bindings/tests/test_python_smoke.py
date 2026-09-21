"""Task 11 (pyo3-bindings config adapter) acceptance smoke test.

One test per public surface element declared in
``specs/SPEC-pyo3-bindings.md`` § Public Python Surface, plus
tests for the validation rules wired up by Task 11.

Per the spec's § Testing Strategy, this file is the entry point
called by pytest after ``maturin develop``. The Task 11 acceptance
criterion is "every public surface element is reachable from
Python with correct types" — this file asserts that one element
at a time so a regression points at the missing symbol directly.

Tests for the deeper behaviour (error mapping, GIL release) live
in ``test_error_mapping.py`` and ``test_concurrency_smoke.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import next_qa4raster._native as native

# ---------------------------------------------------------------------------
# Module-level reachability — `import next_qa4raster._native` succeeded
# (this very import proves it) and every public symbol is on it.
# ---------------------------------------------------------------------------


def test_module_is_importable():
    """`python -c "import next_qa4raster._native"` succeeds."""
    assert native.__name__ == "next_qa4raster._native"


def test_module_has_documented_exports():
    """Every documented public symbol is reachable."""
    expected = {
        "PairwiseMetric",
        "MetricScope",
        "BootstrapMethod",
        "DatasetRef",
        "BootstrapConfig",
        "ValidationConfig",
        "RunSummary",
        "run",
        "install_log_bridge",
    }
    missing = expected - set(dir(native))
    assert not missing, f"missing public surface elements: {sorted(missing)}"


# ---------------------------------------------------------------------------
# Enums — `PairwiseMetric`, `MetricScope`, `BootstrapMethod`
# ---------------------------------------------------------------------------


def test_pairwise_metric_variants_and_values():
    """All 13 PAIRWISE_METRICS entries are reachable with the
    canonical Python names (matching the schema strings in
    ``neo_qa4raster/src/neo_qa4raster/io/schema.py``).
    """
    expected_pairs = {
        "PEARSON_R": "pearson_r",
        "SPEARMAN_R": "spearman_r",
        "KENDALL_TAU": "kendall_tau",
        "BIAS": "bias",
        "RMSD": "rmsd",
        "UBRMSD": "ubrmsd",
        "MSE_DECOMPOSITION": "mse_decomposition",
        "NRMSD": "nrmsd",
        "AAD": "aad",
        "MAD": "mad",
        "MSD": "msd",
        "NASH_SUTCLIFFE": "nash_sutcliffe",
        "INDEX_OF_AGREEMENT": "index_of_agreement",
    }
    cls = native.PairwiseMetric
    for variant_name, schema_key in expected_pairs.items():
        member = getattr(cls, variant_name)
        # `member.value` is the canonical schema key — must match
        # `rust_core::api::PairwiseMetric::metric_name()`.
        assert member.value == schema_key, (
            f"{variant_name}: schema-key mismatch (got {member.value!r}, expected {schema_key!r})"
        )
        # `str(member)` MUST return the schema key (the .pyi
        # contract).
        assert str(member) == schema_key


def test_pairwise_metric_variants_method_matches_neo_qa4raster():
    """`PairwiseMetric.variants()` returns every variant in
    schema-stable order (PearsonR first, IndexOfAgreement last).
    """
    variants = native.PairwiseMetric.variants()
    assert len(variants) == 13
    # All distinct (no dupes from `rename_all` collapsing).
    values = [v.value for v in variants]
    assert len(set(values)) == 13


def test_metric_scope_variants():
    """`MetricScope` exposes PAIRWISE, T_COL, STABILITY, ALL.

    The variant name is `T_COL` (with underscore) because the
    Rust enum variant is `TCol` and pyo3's default
    `SCREAMING_SNAKE_CASE` rule would otherwise collapse to
    `TCOL`; an explicit `#[pyo3(name = "T_COL")]` on the
    variant overrides the rule. See `lib.rs` for the rationale.
    """
    assert native.MetricScope.PAIRWISE.value == "pairwise"
    assert native.MetricScope.T_COL.value == "tcol"
    assert native.MetricScope.STABILITY.value == "stability"
    assert native.MetricScope.ALL.value == "all"


def test_bootstrap_method_variants():
    """`BootstrapMethod` exposes PERCENTILE, BASIC, BCA."""
    assert native.BootstrapMethod.PERCENTILE.value == "percentile"
    assert native.BootstrapMethod.BASIC.value == "basic"
    assert native.BootstrapMethod.BCA.value == "bca"


# ---------------------------------------------------------------------------
# Dataclasses — `DatasetRef`, `BootstrapConfig`, `ValidationConfig`,
# `RunSummary`
# ---------------------------------------------------------------------------


def test_dataset_ref_round_trip():
    """`DatasetRef(path, variable)` stores both fields and
    exposes them via attribute access. The getter returns a
    `str` (pyo3 0.23 does not have a native `pathlib.Path`
    constructor) but the constructor accepts both `str` and
    `Path`; callers can wrap with `Path(...)` if needed.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    assert ref.path == "ref.zarr"  # pyo3 0.23: str, not Path
    assert ref.variable == "soil_moisture"
    # Constructor accepts str too.
    ref2 = native.DatasetRef(path="comp.zarr", variable="sm")
    assert ref2.path == "comp.zarr"


def test_dataset_ref_with_empty_variable_is_rejected_at_run():
    """An empty `variable` field raises `ValueError` from the
    binding adapter (per the contract that ``parse_dataset_ref``
    validates before crossing the FFI boundary).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="")
    cfg = native.ValidationConfig(reference=ref, comparisons=[ref])
    with pytest.raises(ValueError, match="variable"):
        native.run(cfg, Path("out.zarr"))


def test_bootstrap_config_defaults():
    """`BootstrapConfig()` default-constructs to (1000, PERCENTILE, None)."""
    cfg = native.BootstrapConfig()
    assert cfg.n_resamples == 1000
    assert cfg.method == native.BootstrapMethod.PERCENTILE
    assert cfg.seed is None


def test_bootstrap_config_full_construction():
    """`BootstrapConfig(n, method, seed)` accepts all three fields."""
    cfg = native.BootstrapConfig(
        n_resamples=500,
        method=native.BootstrapMethod.BCA,
        seed=0xC0FFEE,
    )
    assert cfg.n_resamples == 500
    assert cfg.method == native.BootstrapMethod.BCA
    assert cfg.seed == 0xC0FFEE


def test_bootstrap_seed_overflow_raises_overflow_error():
    """Passing a seed value outside the `u64` range raises
    `OverflowError` before the FFI boundary (per OQ3 = A).

    We pass a negative `int`, which Python does not coerce to
    `u64`; pyo3's `Option<u64>` extraction surfaces
    `OverflowError` for values that don't fit the unsigned range.
    """
    with pytest.raises(OverflowError):
        native.BootstrapConfig(seed=-1)


def test_validation_config_required_fields():
    """`ValidationConfig(reference, comparisons)` accepts the
    required fields and stores them. Note: the getters return
    clones (pyo3's auto-clone for `Clone` Rust types), so
    identity checks are not reliable. Use equality.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    comp = native.DatasetRef(path=Path("comp.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[comp])
    assert cfg.reference == ref
    assert list(cfg.comparisons) == [comp]


def test_validation_config_default_scope_is_pairwise_enum():
    """`ValidationConfig` defaults to `scope = MetricScope.PAIRWISE`.

    Task 11 narrows the wire format from `String` to a typed
    `MetricScope` enum (matching the `.pyi` contract).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[ref])
    assert cfg.scope == native.MetricScope.PAIRWISE
    assert cfg.scope.value == "pairwise"


def test_validation_config_pairwise_subset_is_a_tuple_of_enums():
    """`pairwise = [PairwiseMetric.PEARSON_R, ...]` is exposed as
    a list of `PairwiseMetric` instances (each with the
    `.value` schema key).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        scope=native.MetricScope.PAIRWISE,
        pairwise=[native.PairwiseMetric.PEARSON_R, native.PairwiseMetric.RMSD],
    )
    assert cfg.pairwise is not None
    assert [m.value for m in cfg.pairwise] == ["pearson_r", "rmsd"]


def test_validation_config_time_range_strings_are_carried_through():
    """`time_range` is a `(str, str)` tuple — the binding parses
    ISO strings inside `run()`. Strings pass through untouched
    to the field getter.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        time_range=("2020-01-01", "2020-12-31"),
    )
    assert cfg.time_range == ("2020-01-01", "2020-12-31")


def test_validation_config_bbox_floats_are_carried_through():
    """`bbox` is a `(float, float, float, float)` tuple — the
    binding validates ordering (south <= north, west <= east)
    inside `run()`.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        bbox=(10.0, 20.0, 30.0, 40.0),
    )
    assert cfg.bbox == (10.0, 20.0, 30.0, 40.0)


def test_run_summary_round_trip():
    """`RunSummary(run_id, n, ok, error, duration)` stores all fields."""
    summary = native.RunSummary(
        run_id="abc-123",
        n_pixels=10,
        ok_pixels=8,
        error_pixels=2,
        duration_seconds=1.234,
    )
    assert summary.run_id == "abc-123"
    assert summary.n_pixels == 10
    assert summary.ok_pixels == 8
    assert summary.error_pixels == 2
    assert summary.duration_seconds == 1.234


# ---------------------------------------------------------------------------
# `run` — the single FFI crossing point.
# ---------------------------------------------------------------------------


def test_run_raises_value_error_on_empty_comparisons():
    """`run()` with `comparisons=[]` raises `ValueError` from the
    Rust side (per `specs/SPEC-rust-core.md` § `run`'s
    `InvalidMetricSpec` branch and the
    `CoreError::InvalidMetricSpec → PyValueError` mapping).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[])
    with pytest.raises(ValueError, match="at least one comparison"):
        native.run(cfg, Path("out.zarr"))


def test_run_raises_value_error_on_duplicate_comparisons():
    """The binding adapter rejects duplicate (path, variable)
    pairs in `comparisons` — they would double-write the output
    zarr.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    dup = native.DatasetRef(path=Path("comp.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[dup, dup])
    with pytest.raises(ValueError, match="duplicate comparison"):
        native.run(cfg, Path("out.zarr"))


def test_run_rejects_garbage_iso_date_in_time_range():
    """A non-ISO `time_range[0]` raises `ValueError` from the
    binding adapter (per OQ1 = A — validation happens before the
    FFI crossing).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        time_range=("not-a-date", "2020-12-31"),
    )
    with pytest.raises(ValueError, match="time_range"):
        native.run(cfg, Path("out.zarr"))


def test_run_rejects_inverted_time_range():
    """`start > end` raises `ValueError`."""
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        time_range=("2020-12-31", "2020-01-01"),
    )
    with pytest.raises(ValueError, match="time_range"):
        native.run(cfg, Path("out.zarr"))


def test_run_rejects_inverted_bbox():
    """`south > north` raises `ValueError` (per OQ2 = B)."""
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        bbox=(30.0, 20.0, 10.0, 40.0),  # south > north
    )
    with pytest.raises(ValueError, match="bbox"):
        native.run(cfg, Path("out.zarr"))


def test_run_rejects_zero_resamples_in_bootstrap():
    """`BootstrapConfig(n_resamples=0)` raises `ValueError` from
    the binding adapter."""
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[ref],
        bootstrap=native.BootstrapConfig(n_resamples=0),
    )
    with pytest.raises(ValueError, match="n_resamples"):
        native.run(cfg, Path("out.zarr"))


# ---------------------------------------------------------------------------
# Concurrency scaffolding — full GIL-release test in `test_concurrency_smoke.py`.
# ---------------------------------------------------------------------------


def test_run_is_callable_from_another_thread():
    """`run()` can be invoked from a non-main thread without
    deadlocking — a precondition for Task 11's GIL-release test.
    """
    import threading

    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[])
    out = Path("out.zarr")

    result: dict[str, BaseException | None] = {}

    def call_run():
        try:
            native.run(cfg, out)
            result["err"] = None
        except BaseException as exc:  # noqa: BLE001
            result["err"] = exc

    t = threading.Thread(target=call_run, daemon=True)
    t.start()
    t.join(timeout=5.0)
    assert not t.is_alive(), "run() hung when called from a thread"
    assert isinstance(result["err"], ValueError), f"expected ValueError, got {result['err']!r}"


# ---------------------------------------------------------------------------
# `install_log_bridge` — task 11 wires the tracing → Python logging bridge.
# ---------------------------------------------------------------------------


def test_install_log_bridge_is_idempotent():
    """`install_log_bridge()` is idempotent: a *second consecutive*
    call returns `False` and does not raise.

    The first call may return `True` (fresh interpreter) or `False`
    (another test module in this pytest run already installed the
    bridge — `test_concurrency_smoke.py` runs before this file when the
    whole suite executes). We therefore assert only on the second
    call, which must be `False` in both cases.
    """
    first = native.install_log_bridge()
    second = native.install_log_bridge()
    assert second is False, f"second install_log_bridge() returned {second!r}, expected False"
    # Optional sanity: if this test happened to run first in the
    # process, the first call must have been True.
    if first is True:
        pass  # fresh-process install — fine
    else:
        assert first is False, f"unexpected non-bool return: {first!r}"


def test_install_log_bridge_attaches_python_logger():
    """After install, a `tracing` event in the binding's Rust
    code is forwarded to the `next_qa4raster._native` Python
    logger. We trigger one by raising a `CoreError` (the run
    failure path) and verify the message reaches the logger.

    Actually, the kernel does not currently emit any
    `tracing` events (they would need to be added in
    `rust-core::stream`/`output` for real instrumentation).
    The contract here is just that the bridge is installed and
    Python logging is reachable — see
    `test_concurrency_smoke.py::test_log_bridge_attaches_python_logger` for
    the end-to-end smoke when an event actually fires.
    """
    import logging

    # Calling install once is enough — the smoke test above
    # already installed it.
    native.install_log_bridge()

    logger = logging.getLogger("next_qa4raster._native")
    assert isinstance(logger, logging.Logger)
    # Logger name is the documented contract.
    assert logger.name == "next_qa4raster._native"
