"""Task 10 (pyo3-bindings scaffold) acceptance smoke test.

One test per public surface element declared in
``specs/SPEC-pyo3-bindings.md`` § Public Python Surface.

Per the spec's § Testing Strategy, this file is the entry point
called by pytest after ``maturin develop``. The Task 10 acceptance
criterion is "every public surface element is reachable from
Python" — this file asserts that one element at a time so a
regression points at the missing symbol directly.

Task 11 (pyo3-bindings config adapter) adds the deeper
behavioural tests in ``concurrency_smoke.py`` and
``error_mapping.py``; this file deliberately stops at the
surface-level reachability check.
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

    Task 11's `test_schema_equivalence.py` cross-checks this
    list against the Python `neo_qa4raster/io/schema.py` source.
    For Task 10 we just assert the method exists and returns 13
    members.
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


def test_validation_config_required_fields():
    """`ValidationConfig(reference, comparisons)` accepts the
    required fields and stores them.

    Note: the getters return clones (pyo3's auto-clone for
    `Clone` Rust types), so identity checks are not reliable.
    Use equality.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    comp = native.DatasetRef(path=Path("comp.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[comp])
    assert cfg.reference == ref
    assert list(cfg.comparisons) == [comp]


def test_validation_config_default_scope():
    """`ValidationConfig` defaults to `scope = "pairwise"`.
    The string form is the wire format; Task 11 narrows it to
    `MetricScope.PAIRWISE` via the type stub.
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[ref])
    assert cfg.scope == "pairwise"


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
    `CoreError::InvalidMetricSpec → PyValueError` mapping in
    `crates/pyo3-bindings/src/error.rs`).
    """
    ref = native.DatasetRef(path=Path("ref.zarr"), variable="soil_moisture")
    cfg = native.ValidationConfig(reference=ref, comparisons=[])
    with pytest.raises(ValueError, match="at least one comparison"):
        native.run(cfg, Path("out.zarr"))


# ---------------------------------------------------------------------------
# Concurrency scaffolding — Task 11 owns the full GIL-release test in
# `concurrency_smoke.py`. Here we assert only that the `run` function
# is wrapped such that it doesn't deadlock when called from a thread.
# ---------------------------------------------------------------------------


def test_run_is_callable_from_another_thread():
    """`run()` can be invoked from a non-main thread without
    deadlocking — a precondition for Task 11's GIL-release test.

    The scaffold's `run` is intentionally fast-failing
    (`InvalidMetricSpec`) so the test completes quickly; the
    *point* is that pyo3 accepts cross-thread invocation, not
    that it computes anything meaningful.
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
        except BaseException as exc:  # noqa: BLE001 — task 10 scaffold
            result["err"] = exc

    t = threading.Thread(target=call_run, daemon=True)
    t.start()
    t.join(timeout=5.0)
    assert not t.is_alive(), "run() hung when called from a thread"
    assert isinstance(result["err"], ValueError), f"expected ValueError, got {result['err']!r}"
