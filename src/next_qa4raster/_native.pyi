# Type stub for `next_qa4raster._native`.
#
# This file is the **contract** between the Rust binding
# (`crates/pyo3-bindings/src/lib.rs`) and the Python analysis
# layer (`src/next_qa4raster/`). Per
# `specs/SPEC-pyo3-bindings.md` § Code Style:
#
#   > All public Python items have a corresponding entry in the
#   > `.pyi` type stub. The stub is the contract; the binding is
#   > the implementation.
#
# Every element below MUST exist on the Rust `#[pymodule]
# _native` declaration with the matching name and type. New
# public surface elements are added by updating both files in
# the same commit (see AGENTS.md "Ask first": adding a new
# public surface element requires spec review).
#
# Runtime semantics for the enum types:
#
# - `PairwiseMetric`, `MetricScope`, `BootstrapMethod` are Rust
#   `#[pyclass]` enums (not Python `enum.Enum` subclasses).
#   They expose the canonical schema key via the `.value`
#   attribute and as the result of `str(member)`. The `__repr__`
#   returns the qualified name (e.g. `PairwiseMetric.pearson_r`).
# - The `value` strings here MUST match
#   `rust_core::api::PairwiseMetric::metric_name()` (and
#   friends) byte-for-byte. A `tests/test_native_contract.py`
#   test (Task 11) cross-references them at test time.

from __future__ import annotations

from pathlib import Path  # noqa: F401  — used by callers; pyo3 0.23 exposes it as `str` on the wire

__all__ = [
    "PairwiseMetric",
    "MetricScope",
    "BootstrapMethod",
    "DatasetRef",
    "BootstrapConfig",
    "ValidationConfig",
    "RunSummary",
    "run",
]

class PairwiseMetric:
    """One pairwise metric, named to match the authoritative inventory
    in ``specs/SCHEMA.md`` § Pairwise metrics (mirrored by
    ``crates/rust-core/src/dataset/schema.rs``).
    """

    PEARSON_R: PairwiseMetric
    SPEARMAN_R: PairwiseMetric
    KENDALL_TAU: PairwiseMetric
    BIAS: PairwiseMetric
    RMSD: PairwiseMetric
    UBRMSD: PairwiseMetric
    MSE_DECOMPOSITION: PairwiseMetric
    NRMSD: PairwiseMetric
    AAD: PairwiseMetric
    MAD: PairwiseMetric
    MSD: PairwiseMetric
    NASH_SUTCLIFFE: PairwiseMetric
    INDEX_OF_AGREEMENT: PairwiseMetric

    @staticmethod
    def variants() -> list[PairwiseMetric]: ...
    @property
    def value(self) -> str: ...
    def __repr__(self) -> str: ...
    def __str__(self) -> str: ...

class MetricScope:
    """Which metric family to compute.

    Mirrors ``rust_core::api::MetricSpec``. The ``pairwise`` field
    of ``ValidationConfig`` is consulted only when
    ``scope == MetricScope.PAIRWISE``; ignored otherwise.
    """

    PAIRWISE: MetricScope
    T_COL: MetricScope
    STABILITY: MetricScope
    ALL: MetricScope

    @staticmethod
    def variants() -> list[MetricScope]: ...
    @property
    def value(self) -> str: ...
    def __repr__(self) -> str: ...
    def __str__(self) -> str: ...

class BootstrapMethod:
    """Bootstrap confidence-interval method.

    Mirrors ``rust_core::api::BootstrapMethod``.
    """

    PERCENTILE: BootstrapMethod
    BASIC: BootstrapMethod
    BCA: BootstrapMethod

    @staticmethod
    def variants() -> list[BootstrapMethod]: ...
    @property
    def value(self) -> str: ...
    def __repr__(self) -> str: ...
    def __str__(self) -> str: ...

class DatasetRef:
    """One zarr dataset, identified by on-disk path and the array
    name holding the variable of interest.

    The path is the root of a zarr group produced by ``convert``
    (see ``specs/SPEC-convert.md``); the variable is typically
    ``"soil_moisture"``.

    Note: the ``path`` getter returns a ``str`` rather than a
    ``pathlib.Path`` because pyo3 0.23 does not provide a native
    ``pathlib.Path`` constructor. The constructor accepts both
    ``str`` and ``Path``, so callers may wrap on read if the
    Path API is needed.
    """

    path: str
    variable: str

class BootstrapConfig:
    """Bootstrap CI configuration.

    ``seed is None`` means "use ``rust_core``'s
    ``DEFAULT_BOOTSTRAP_SEED``" — set here for reproducibility
    of the ``ref-tests`` battery.
    """

    n_resamples: int
    method: BootstrapMethod
    seed: int | None

class ValidationConfig:
    """Top-level run configuration. The single argument to ``run()``.

    The binding layer validates ``time_range`` (ISO date strings),
    ``bbox`` (south/west/north/east), and ``bootstrap.seed`` (must
    fit ``u64``) before crossing the FFI boundary. See
    ``specs/SPEC-pyo3-bindings.md`` § Resolved Decisions OQ1=A,
    OQ2=B, OQ3=A.
    """

    reference: DatasetRef
    comparisons: list[DatasetRef]
    scope: MetricScope
    pairwise: list[PairwiseMetric] | None
    time_range: tuple[str, str] | None
    bbox: tuple[float, float, float, float] | None
    bootstrap: BootstrapConfig | None

class RunSummary:
    """Per-pixel counts and timing returned by ``run()``.

    Bulk metric data lives in the output zarr at ``output/`` — the
    Python caller opens it via the analysis-reader layer after
    ``run`` returns. The binding does not return arrays.
    """

    run_id: str
    n_pixels: int
    ok_pixels: int
    error_pixels: int
    duration_seconds: float

def run(config: ValidationConfig, output: str) -> RunSummary:
    """Compute the requested metrics on every (reference, comparison)
    pair and write results to ``output`` (a zarr group path).

    The GIL is released for the duration of the streaming compute
    loop (see ``specs/SPEC-pyo3-bindings.md`` § Logging Bridge).
    """
    ...

def install_log_bridge() -> bool:
    """Install the ``tracing`` → Python ``logging`` bridge.

    Idempotent: returns ``True`` on the first call, ``False`` on
    subsequent calls. The bridge forwards ``tracing`` events
    emitted by the Rust kernel into the
    ``next_qa4raster._native`` Python logger (see
    ``specs/SPEC-pyo3-bindings.md`` § Logging Bridge).
    """
    ...
