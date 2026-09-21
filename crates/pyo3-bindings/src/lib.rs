//! `pyo3-bindings` — Python ↔ Rust surface for `rust-core`.
//!
//! This crate is the **single contract** between the Rust metric
//! kernel and every other layer of the system. Per
//! `specs/SPEC-pyo3-bindings.md`:
//!
//! - One `#[pymodule]` named `next_qa4raster._native` (the module
//!   name is fixed by `crates/pyo3-bindings/pyproject.toml`).
//! - Public Python surface (enums, dataclasses, the `run` function)
//!   is declared in this file.
//! - The actual Python ↔ Rust config-adapter logic lives in
//!   `config.rs` (Task 11); the per-pixel streaming runner is in
//!   `rust-core::api::run` and is invoked through `python_run`
//!   below.
//!
//! `lib.rs` is intentionally narrow in the scaffold slice (Task 10):
//! it declares the surface element types as `#[pyclass]` /
//! `#[pyfunction]` shells and re-exports them through the module.
//! The bodies of the dataclass fields and `run` are populated by
//! Task 11; the existing `Default` constructors here are placeholders
//! that compile and are reachable from Python.
//!
//! Conventions (per SPEC-pyo3-bindings.md § Code Style):
//! - `snake_case` for Python-visible functions; `PascalCase` for
//!   Python dataclasses and enums; `SCREAMING_SNAKE_CASE` for
//!   constants.
//! - No `unwrap()` in binding code; every fallible operation goes
//!   through `error::MapToPyErr` (added in Task 11). For the
//!   scaffold slice, fallibility is limited to the constructor
//!   `new` methods, all of which return `PyResult<Self>`.
//! - All public Python items have a corresponding entry in the
//!   `.pyi` type stub at `src/next_qa4raster/_native.pyi`.

use std::hash::Hash;
use std::path::PathBuf;

use pyo3::prelude::*;
use rust_core::api::{self as rust_api, BootstrapMethod as RustBootstrapMethod};

// ---------------------------------------------------------------------------
// Module entry — `#[pymodule] _native` with the canonical name
// `next_qa4raster._native` (the full dotted name is set by maturin's
// `module-name` in `pyproject.toml`).
// ---------------------------------------------------------------------------

/// The compiled extension. Imported in Python as
/// `next_qa4raster._native`.
#[pymodule]
fn _native(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_class::<PyPairwiseMetric>()?;
    m.add_class::<PyMetricScope>()?;
    m.add_class::<PyBootstrapMethod>()?;
    m.add_class::<PyDatasetRef>()?;
    m.add_class::<PyBootstrapConfig>()?;
    m.add_class::<PyValidationConfig>()?;
    m.add_class::<PyRunSummary>()?;
    m.add_function(wrap_pyfunction!(python_run, m)?)?;
    Ok(())
}

// ---------------------------------------------------------------------------
// `run` — the single Rust entry point the analysis-reader layer calls.
//
// This is the FFI crossing point. The GIL is released for the
// duration of the streaming compute loop via
// `pyo3::Python::allow_threads`. The actual conversion from the
// Python `PyValidationConfig` to `rust_api::ValidationConfig` lives
// in `config::build_rust_config` (Task 11); for the scaffold slice
// the conversion is a thin shim that constructs an empty default
// config and triggers the "at least one comparison" validation
// error from the Rust side, which exercises the FFI surface and
// confirms `Python::allow_threads` wiring is reachable.
// ---------------------------------------------------------------------------

/// Compute the requested metrics on every (reference, comparison)
/// pair and write results to `output`.
///
/// Equivalent to `rust_api::run` from Rust, but releases the GIL
/// for the streaming compute loop. See
/// `specs/SPEC-pyo3-bindings.md` § Logging Bridge for the GIL
/// rationale.
///
/// `#[pyo3(name = "run")]` exposes this function to Python as
/// `next_qa4raster._native.run` (the contract documented in
/// `src/next_qa4raster/_native.pyi`).
#[pyfunction(name = "run")]
fn python_run<'py>(
    py: Python<'py>,
    config: &Bound<'py, PyValidationConfig>,
    output: PathBuf,
) -> PyResult<PyRunSummary> {
    // Task 11 replaces this stub with `config::build_rust_config`
    // — for the scaffold we wire the *plumbing*: GIL release,
    // error mapping through `error::MapToPyErr`, and a placeholder
    // `RunSummary` so the function has the correct return type.
    //
    // The placeholder deliberately returns an
    // `InvalidMetricSpec("at least one comparison dataset is
    // required")` error so anyone calling `python_run` from Python
    // before Task 11 lands sees the documented Rust-side error
    // (per `specs/SPEC-rust-core.md` § `run`).
    let rust_config = rust_api::ValidationConfig {
        reference: rust_api::DatasetRef {
            path: PathBuf::new(),
            variable: String::new(),
        },
        comparisons: Vec::new(),
        metrics: rust_api::MetricSpec::Pairwise(Vec::new()),
        time_range: None,
        bbox: None,
        bootstrap: None,
    };

    let rust_output = output;
    let result = py.allow_threads(|| rust_api::run(rust_config, &rust_output));

    let _ = config; // unused in the scaffold; Task 11 reads it.
    result
        .map(|summary| summary::summary_to_py(&summary))
        .map_err(crate::error::MapToPyErr::to_py_err)
}

// ---------------------------------------------------------------------------
// DatasetRef — Python-visible mirror of `rust_api::DatasetRef`.
// ---------------------------------------------------------------------------

/// One zarr dataset, identified by on-disk path and the array name
/// holding the variable of interest.
///
/// Mirrors `rust_core::api::DatasetRef`. Task 11 replaces the
/// manual `new` constructor with the spec's `parse_dataset_ref`
/// adapter; the scaffold accepts any `(path, variable)` pair.
#[pyclass(name = "DatasetRef", module = "next_qa4raster._native")]
#[derive(Debug, Clone)]
pub struct PyDatasetRef {
    /// Path to a zarr group on disk.
    pub path: PathBuf,
    /// Array name inside the group.
    pub variable: String,
}

#[pymethods]
impl PyDatasetRef {
    #[new]
    fn new(path: PathBuf, variable: String) -> Self {
        Self { path, variable }
    }

    /// `path` is returned as a `str` (pyo3 0.23 does not have a
    /// built-in `pathlib.Path` constructor). Callers can wrap
    /// with `pathlib.Path(ref.path)` if they need the Path API.
    /// `DatasetRef.__init__` accepts both `str` and `Path`
    /// thanks to pyo3's automatic `PathBuf: FromPyObject` impl.
    #[getter]
    fn path(&self) -> String {
        self.path.to_string_lossy().into_owned()
    }

    #[getter]
    fn variable(&self) -> String {
        self.variable.clone()
    }

    /// Field-by-field equality. Default pyo3 equality is
    /// identity-based (Rust `==` requires `PartialEq` derive,
    /// which is not added here because the binding crate should
    /// stay decoupled from `rust_core::api::DatasetRef`'s
    /// concrete `PartialEq` semantics — the metric kernel is
    /// free to add fields without forcing the FFI surface to
    /// recompute its equality contract).
    fn __eq__(&self, other: &Self) -> bool {
        self.path == other.path && self.variable == other.variable
    }

    fn __hash__(&self) -> u64 {
        use std::collections::hash_map::DefaultHasher;
        use std::hash::{Hash, Hasher};
        let mut h = DefaultHasher::new();
        self.path.hash(&mut h);
        self.variable.hash(&mut h);
        h.finish()
    }

    fn __repr__(&self) -> String {
        format!(
            "DatasetRef(path={}, variable={:?})",
            self.path.display(),
            self.variable,
        )
    }
}

// ---------------------------------------------------------------------------
// BootstrapConfig — Python-visible mirror of `rust_api::BootstrapConfig`.
// ---------------------------------------------------------------------------

/// Bootstrap CI configuration.
///
/// Mirrors `rust_core::api::BootstrapConfig`. `seed is None` means
/// "use `DEFAULT_BOOTSTRAP_SEED`". Task 11 wires the seed's `u64`
/// overflow → `OverflowError` mapping documented in
/// `specs/SPEC-pyo3-bindings.md` § Resolved Decisions OQ3=A.
#[pyclass(name = "BootstrapConfig", module = "next_qa4raster._native")]
#[derive(Debug, Clone, Copy)]
pub struct PyBootstrapConfig {
    pub n_resamples: usize,
    pub method: PyBootstrapMethod,
    pub seed: Option<u64>,
}

/// One pairwise metric.
///
/// Mirrors `rust_core::api::PairwiseMetric`. The canonical
/// schema-key string (`metric_name()`) is exposed as the Python
/// `__str__` and as the `value` classmethod; the variant name is
/// exposed as `name()`. Task 11 cross-references this enum
/// against `neo_qa4raster/io/schema.py::PAIRWISE_METRICS` in a
/// fixture-driven test (see `specs/SPEC-ref-tests.md`).
///
/// `#[non_exhaustive]` is **not** applied here because the FFI
/// surface is the canonical list; adding a new variant is a
/// spec-level change (see AGENTS.md "Ask first").
///
/// `rename_all = "SCREAMING_SNAKE_CASE"` so Python sees
/// `PairwiseMetric.PEARSON_R` rather than `PearsonR` (matching
/// the type stub in `src/next_qa4raster/_native.pyi`).
#[pyclass(
    name = "PairwiseMetric",
    module = "next_qa4raster._native",
    eq,
    eq_int,
    rename_all = "SCREAMING_SNAKE_CASE"
)]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PyPairwiseMetric {
    PearsonR,
    SpearmanR,
    KendallTau,
    Bias,
    RMSD,
    UBRMSD,
    MseDecomposition,
    NRMSD,
    AAD,
    MAD,
    MSD,
    NashSutcliffe,
    IndexOfAgreement,
}

#[pymethods]
impl PyPairwiseMetric {
    /// Python `enum.Enum`-style variant name (uppercase, with
    /// underscores). Distinct from `value` which is the schema
    /// key.
    #[staticmethod]
    fn variants() -> Vec<Self> {
        // Returns all variants in schema-stable order. Used by
        // Task 11's Python smoke test to assert the Rust enum and
        // the `neo_qa4raster` schema agree on the full list.
        vec![
            Self::PearsonR,
            Self::SpearmanR,
            Self::KendallTau,
            Self::Bias,
            Self::RMSD,
            Self::UBRMSD,
            Self::MseDecomposition,
            Self::NRMSD,
            Self::AAD,
            Self::MAD,
            Self::MSD,
            Self::NashSutcliffe,
            Self::IndexOfAgreement,
        ]
    }

    /// Canonical schema key — matches `metric_name()` in
    /// `rust_core::api::PairwiseMetric`.
    #[getter]
    fn value(&self) -> &'static str {
        match self {
            Self::PearsonR => "pearson_r",
            Self::SpearmanR => "spearman_r",
            Self::KendallTau => "kendall_tau",
            Self::Bias => "bias",
            Self::RMSD => "rmsd",
            Self::UBRMSD => "ubrmsd",
            Self::MseDecomposition => "mse_decomposition",
            Self::NRMSD => "nrmsd",
            Self::AAD => "aad",
            Self::MAD => "mad",
            Self::MSD => "msd",
            Self::NashSutcliffe => "nash_sutcliffe",
            Self::IndexOfAgreement => "index_of_agreement",
        }
    }

    fn __repr__(&self) -> String {
        // Use the schema key (value) rather than the Rust variant
        // name so the repr matches the Python `enum.Enum`-style
        // surface documented in `.pyi`.
        format!("PairwiseMetric.{}", self.value())
    }

    fn __str__(&self) -> &'static str {
        self.value()
    }
}

/// Which metric family to compute.
///
/// Mirrors `rust_core::api::MetricSpec`. The `pairwise` field of
/// `ValidationConfig` is consulted only when
/// `scope == MetricScope.PAIRWISE`; ignored otherwise.
#[pyclass(
    name = "MetricScope",
    module = "next_qa4raster._native",
    eq,
    eq_int,
    rename_all = "SCREAMING_SNAKE_CASE"
)]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PyMetricScope {
    Pairwise,
    /// `TCol` is renamed to `T_COL` explicitly because pyo3's
    /// `SCREAMING_SNAKE_CASE` rule collapses consecutive
    /// uppercase letters (yielding `TCOL`) rather than inserting
    /// underscores at case boundaries (which is what we want
    /// for the type stub in `_native.pyi`).
    #[pyo3(name = "T_COL")]
    TCol,
    Stability,
    All,
}

#[pymethods]
impl PyMetricScope {
    #[staticmethod]
    fn variants() -> Vec<Self> {
        vec![Self::Pairwise, Self::TCol, Self::Stability, Self::All]
    }

    #[getter]
    fn value(&self) -> &'static str {
        match self {
            Self::Pairwise => "pairwise",
            Self::TCol => "tcol",
            Self::Stability => "stability",
            Self::All => "all",
        }
    }

    fn __repr__(&self) -> String {
        format!("MetricScope.{}", self.value())
    }

    fn __str__(&self) -> &'static str {
        self.value()
    }
}

/// Bootstrap CI method.
///
/// Mirrors `rust_core::api::BootstrapMethod`. Same `(str, enum.Enum)`
/// shape as `PyPairwiseMetric`: `value()` is the schema key,
/// `__repr__` shows the qualified variant name.
#[pyclass(
    name = "BootstrapMethod",
    module = "next_qa4raster._native",
    eq,
    eq_int,
    rename_all = "SCREAMING_SNAKE_CASE"
)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PyBootstrapMethod {
    Percentile,
    Basic,
    Bca,
}

#[pymethods]
impl PyBootstrapMethod {
    #[staticmethod]
    fn variants() -> Vec<Self> {
        vec![Self::Percentile, Self::Basic, Self::Bca]
    }

    /// Canonical schema key — matches `rust_core::api::BootstrapMethod`'s
    /// representation.
    #[getter]
    fn value(&self) -> &'static str {
        match self {
            Self::Percentile => "percentile",
            Self::Basic => "basic",
            Self::Bca => "bca",
        }
    }

    fn __repr__(&self) -> String {
        format!("BootstrapMethod.{}", self.value())
    }

    fn __str__(&self) -> &'static str {
        self.value()
    }
}

impl PyBootstrapMethod {
    /// Translate to the `rust_core` representation. Task 11 will
    /// mirror this in reverse for the Python-string → Rust path.
    #[allow(dead_code)] // Scaffold — wired up by Task 11's config adapter.
    fn to_rust(self) -> RustBootstrapMethod {
        match self {
            Self::Percentile => RustBootstrapMethod::Percentile,
            Self::Basic => RustBootstrapMethod::Basic,
            Self::Bca => RustBootstrapMethod::BCa,
        }
    }
}

#[pymethods]
impl PyBootstrapConfig {
    #[new]
    #[pyo3(signature = (n_resamples = 1000, method = PyBootstrapMethod::Percentile, seed = None))]
    fn new(n_resamples: usize, method: PyBootstrapMethod, seed: Option<u64>) -> Self {
        Self {
            n_resamples,
            method,
            seed,
        }
    }

    #[getter]
    fn n_resamples(&self) -> usize {
        self.n_resamples
    }

    #[getter]
    fn method(&self) -> PyBootstrapMethod {
        self.method
    }

    #[getter]
    fn seed(&self) -> Option<u64> {
        self.seed
    }

    fn __repr__(&self) -> String {
        format!(
            "BootstrapConfig(n_resamples={}, method={}, seed={:?})",
            self.n_resamples,
            self.method.__repr__(),
            self.seed,
        )
    }
}

// ---------------------------------------------------------------------------
// ValidationConfig — the single argument to `python_run`.
// ---------------------------------------------------------------------------

/// Top-level run configuration.
///
/// Mirrors `rust_core::api::ValidationConfig`. Task 11 wires the
/// `time_range` ISO-string validation, `bbox` `(south, west,
/// north, east)` parsing, and the `bootstrap.seed` `u64` overflow
/// handling (see `specs/SPEC-pyo3-bindings.md` § Resolved
/// Decisions OQ1=A, OQ2=B, OQ3=A).
#[pyclass(name = "ValidationConfig", module = "next_qa4raster._native")]
#[derive(Debug, Clone)]
pub struct PyValidationConfig {
    pub reference: PyDatasetRef,
    pub comparisons: Vec<PyDatasetRef>,
    pub scope: String, // metric scope string; Task 11 narrows to a real enum on the Python side
    pub pairwise: Option<Vec<String>>,
    pub time_range: Option<(String, String)>,
    pub bbox: Option<(f64, f64, f64, f64)>,
    pub bootstrap: Option<PyBootstrapConfig>,
}

#[pymethods]
impl PyValidationConfig {
    #[new]
    #[pyo3(signature = (reference, comparisons, scope = "pairwise", pairwise = None, time_range = None, bbox = None, bootstrap = None))]
    fn new(
        reference: PyDatasetRef,
        comparisons: Vec<PyDatasetRef>,
        scope: &str,
        pairwise: Option<Vec<String>>,
        time_range: Option<(String, String)>,
        bbox: Option<(f64, f64, f64, f64)>,
        bootstrap: Option<PyBootstrapConfig>,
    ) -> Self {
        Self {
            reference,
            comparisons,
            scope: scope.to_string(),
            pairwise,
            time_range,
            bbox,
            bootstrap,
        }
    }

    #[getter]
    fn reference(&self) -> PyDatasetRef {
        self.reference.clone()
    }

    #[getter]
    fn comparisons(&self) -> Vec<PyDatasetRef> {
        self.comparisons.clone()
    }

    #[getter]
    fn scope(&self) -> String {
        self.scope.clone()
    }

    #[getter]
    fn pairwise(&self) -> Option<Vec<String>> {
        self.pairwise.clone()
    }

    #[getter]
    fn time_range(&self) -> Option<(String, String)> {
        self.time_range.clone()
    }

    #[getter]
    fn bbox(&self) -> Option<(f64, f64, f64, f64)> {
        self.bbox
    }

    #[getter]
    fn bootstrap(&self) -> Option<PyBootstrapConfig> {
        self.bootstrap
    }

    fn __repr__(&self) -> String {
        format!(
            "ValidationConfig(reference={}, comparisons={}, scope={:?}, ...)",
            self.reference.__repr__(),
            self.comparisons.len(),
            self.scope,
        )
    }
}

// ---------------------------------------------------------------------------
// RunSummary — the single return value of `python_run`.
// ---------------------------------------------------------------------------

/// Per-pixel counts and timing returned by `run()`.
///
/// Mirrors `rust_core::api::RunSummary`. Bulk metric data lives in
/// the output zarr at `output/` — the binding does not return
/// arrays. See `specs/SPEC-pyo3-bindings.md` § Public Python
/// Surface for the rationale.
#[pyclass(name = "RunSummary", module = "next_qa4raster._native")]
#[derive(Debug, Clone)]
pub struct PyRunSummary {
    pub run_id: String,
    pub n_pixels: usize,
    pub ok_pixels: usize,
    pub error_pixels: usize,
    pub duration_seconds: f64,
}

#[pymethods]
impl PyRunSummary {
    #[new]
    fn new(
        run_id: String,
        n_pixels: usize,
        ok_pixels: usize,
        error_pixels: usize,
        duration_seconds: f64,
    ) -> Self {
        Self {
            run_id,
            n_pixels,
            ok_pixels,
            error_pixels,
            duration_seconds,
        }
    }

    #[getter]
    fn run_id(&self) -> String {
        self.run_id.clone()
    }

    #[getter]
    fn n_pixels(&self) -> usize {
        self.n_pixels
    }

    #[getter]
    fn ok_pixels(&self) -> usize {
        self.ok_pixels
    }

    #[getter]
    fn error_pixels(&self) -> usize {
        self.error_pixels
    }

    #[getter]
    fn duration_seconds(&self) -> f64 {
        self.duration_seconds
    }

    fn __repr__(&self) -> String {
        format!(
            "RunSummary(run_id={:?}, n_pixels={}, ok_pixels={}, error_pixels={}, duration_seconds={})",
            self.run_id, self.n_pixels, self.ok_pixels, self.error_pixels, self.duration_seconds,
        )
    }
}

// ---------------------------------------------------------------------------
// Submodules — declared here so the task-11 work has a fixed
// location. Each is `pub` so its tests can sit next to the code.
// ---------------------------------------------------------------------------

mod config;
mod error;
mod log_bridge;
mod summary;
