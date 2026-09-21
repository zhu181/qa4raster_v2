# Spec: pyo3-bindings

> Module id: `pyo3-bindings`
> Build order position: 2 of 6
> Parent capability map: `specs/SPEC.md`
> Depends on: `specs/SPEC-rust-core.md`
> Status: approved (open questions resolved: Q1=A, Q2=B, Q3=A; JSON parsing=A)
> Implementation: Task 10 (scaffold) done; Task 11 (config adapter +
> GIL release + error mapping) pending.

## Objective

Wrap the `rust-core` public API with a Python-callable surface using
`pyo3` + `maturin`, so that the Python analysis layer can invoke a
validation run without ever holding the metric kernel in-process as
Python. The crate ships as a Python-native extension module imported
as `next_qa4raster._native` (or a similarly-namespaced internal name);
the user-facing Python package is `next_qa4raster`, owned by
`analysis-reader`.

### Acceptance criteria

- `pip install` of the published wheel on Windows (Python 3.11+) and
  Linux (Python 3.11+, glibc) succeeds with no extra system
  dependencies beyond the bundled ones.
- `import next_qa4raster._native` exposes exactly the Python-visible
  surface documented below — no more, no less. Rust-internal modules
  are not reachable from Python.
- A `ValidationConfig` declared in Python can be passed to a single
  Rust entry point and a `RunSummary` comes back, with zero copies
  of bulk numeric data crossing the FFI boundary (string metadata
  and one `RunSummary` struct are the only crossings per run).
- The extension module does not hold the GIL during the streaming
  compute loop. Python threads calling into it must not block other
  Python threads doing non-compute work.

### Out of scope (for this module)

- Reading raw HDF5 / NetCDF / ISMN files. That's `convert`'s job.
- Plotting, aggregation, downstream analysis. That's
  `analysis-reader`'s job.
- Defining or registering new metrics at runtime. The metric set is
  fixed at `rust-core` build time for v1.
- CLI / argparse / config parsing. Python owns that surface in
  `analysis-reader` / a future CLI module.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| FFI | `pyo3` (latest stable, `abi3` for Python 3.11+) | Mature, well-supported on Windows + Linux, single wheel per platform. |
| Build | `maturin` | Standard pyo3 build backend; handles wheel production, sdist, editable installs. |
| Buffers | `pyo3-arrow` for Arrow <-> Rust zero-copy; fallback to `numpy` via `pyo3::types::PyArray1` / `PyArray2` for simple cases | Arrow is the long-term answer for chunked numeric data; numpy is fine for small return values like `RunSummary` numerics. |
| Workspace | Separate crate `crates/pyo3-bindings/` in the same Cargo workspace as `rust-core` | Clean module boundary; `rust-core` has no Python deps. |
| Logging bridge | `tracing` (Rust) → Python `logging` via a custom `tracing-subscriber` layer | One direction only: Rust logs into Python's logging hierarchy, not the reverse. |

Workspace declaration (preview; `dist` will finalise the exact
`Cargo.toml`):

```toml
# Cargo.toml at repo root
[workspace]
members = ["crates/rust-core", "crates/pyo3-bindings"]
resolver = "2"
```

## Commands

```bash
# Build the extension module into the active Python venv (editable).
# Run from the **repository root** so maturin picks up the root
# pyproject.toml's `[tool.maturin]` block (which declares the
# `python-source = "src"` mixed layout). The binding crate's own
# pyproject.toml is for standalone `maturin build` only.
maturin develop --release

# Standalone wheel build (CI); use the binding crate's own
# pyproject.toml via `--manifest-path`.
maturin build --release --strip --manifest-path crates/pyo3-bindings/Cargo.toml

# Test
cargo test -p pyo3-bindings
maturin develop --release && pytest tests/

# Lint
cargo clippy -p pyo3-bindings --all-targets -- -D warnings
cargo fmt -p pyo3-bindings --check
```

## Project Structure

```
crates/pyo3-bindings/
├── Cargo.toml
├── pyproject.toml          # maturin build config; see `specs/SPEC-dist.md` for the full one
├── src/
│   ├── lib.rs              # #[pymodule] entry; re-exports the public surface
│   ├── config.rs           # Python <-> Rust ValidationConfig adapter
│   ├── summary.rs          # RunSummary builder
│   ├── log_bridge.rs       # tracing -> Python logging adapter
│   └── error.rs            # CoreError -> PyErr mapping
└── tests/
    ├── python_smoke.py     # one test per public surface, called from pytest
    ├── concurrency_smoke.py# GIL-release test: a non-compute thread stays responsive
    └── error_mapping.py    # every documented CoreError variant maps to a documented Python exception
```

## Public Python Surface

This is the single contract `analysis-reader` consumes. Anything not
listed here is internal.

```python
# next_qa4raster/_native.pyi  (type stub; the binding is generated)
import enum
from dataclasses import dataclass
from datetime import date
from pathlib import Path

class PairwiseMetric(str, enum.Enum):
    PEARSON_R = "pearson_r"
    SPEARMAN_R = "spearman_r"
    # ... one per entry in neo_qa4raster's PAIRWISE_METRICS

class MetricScope(str, enum.Enum):
    PAIRWISE = "pairwise"
    TCOL = "tcol"
    STABILITY = "stability"
    ALL = "all"

class BootstrapMethod(str, enum.Enum):
    PERCENTILE = "percentile"
    BASIC = "basic"
    BCA = "bca"

@dataclass(frozen=True)
class DatasetRef:
    path: Path          # zarr group on disk, produced by `convert`
    variable: str       # e.g. "soil_moisture"

@dataclass(frozen=True)
class BootstrapConfig:
    n_resamples: int = 1000
    method: BootstrapMethod = BootstrapMethod.PERCENTILE
    seed: int | None = None  # None -> rust-core DEFAULT_BOOTSTRAP_SEED

@dataclass(frozen=True)
class ValidationConfig:
    reference: DatasetRef
    comparisons: list[DatasetRef]
    scope: MetricScope = MetricScope.PAIRWISE
    pairwise: tuple[PairwiseMetric, ...] | None = None  # None -> all
    time_range: tuple[date, date] | None = None        # parsed ISO strings; validated by binding
    bbox: tuple[float, float, float, float] | None = None  # (south, west, north, east)
    bootstrap: BootstrapConfig | None = None

@dataclass(frozen=True)
class RunSummary:
    run_id: str
    n_pixels: int
    ok_pixels: int
    error_pixels: int
    duration_seconds: float

def run(config: ValidationConfig, output: Path) -> RunSummary: ...
```

Notes on the surface:

- The `MetricScope` enum mirrors `rust-core`'s `MetricSpec`. The
  `pairwise` field lets the caller narrow to a subset when
  `scope == PAIRWISE`; ignored otherwise.
- `time_range` and `bbox` are ISO-string and `(south, west, north,
  east)` tuples respectively. The Python side does validation
  before crossing the FFI boundary; the Rust side trusts what it
  receives.
- `RunSummary` is the only return value. Bulk metric data lives in
  the output zarr at `output/` — the Python caller opens it via
  `analysis-reader` after `run` returns. The binding does not
  return arrays.

## Code Style

```rust
// crates/pyo3-bindings/src/config.rs

use pyo3::prelude::*;
use pyo3::types::{PyDateTime, PyTuple};
use rust_core::api::{BootstrapConfig as RustBcfg, DatasetRef as RustDsr, MetricSpec, ValidationConfig as RustCfg};

use crate::error::MapToPyErr;

/// Build a Rust `ValidationConfig` from a Python `ValidationConfig`
/// dataclass. Called once per `run()` invocation; not on the hot path.
pub(crate) fn build_rust_config(
    py_cfg: &PyAny,
) -> PyResult<RustCfg> {
    let reference = py_cfg.getattr("reference")?;
    let reference = parse_dataset_ref(&reference)?;

    let comparisons: Vec<RustDsr> = py_cfg
        .getattr("comparisons")?
        .iter()?
        .map(|c| parse_dataset_ref(&c?))
        .collect::<PyResult<_>>()?;

    let scope = py_cfg.getattr("scope")?;
    let metric_spec = parse_metric_spec(&scope, py_cfg.getattr("pairwise").ok())?;

    let bootstrap = match py_cfg.getattr("bootstrap")?.is_none() {
        true => None,
        false => Some(parse_bootstrap(py_cfg.getattr("bootstrap")?)?),
    };

    let time_range = match py_cfg.getattr("time_range")?.is_none() {
        true => None,
        false => {
            let tup: &PyTuple = py_cfg.getattr("time_range")?.downcast()?;
            Some((
                tup.get_item(0).extract::<String>()?,
                tup.get_item(1).extract::<String>()?,
            ))
        }
    };

    // ...

    Ok(RustCfg {
        reference,
        comparisons,
        metrics: metric_spec,
        time_range,
        bbox: None, // populated similarly
        bootstrap,
    })
}
```

Conventions:

- `snake_case` for Python-visible functions; `PascalCase` for Python
  dataclasses and enums; `SCREAMING_SNAKE_CASE` for constants.
- The crate re-exports *nothing* from `rust-core` to Python except
  what's declared in the surface above. Add `pub use rust_core::...`
  only inside `src/lib.rs`, gated by `#[pyclass]`.
- No `unwrap()` in binding code; every fallible operation goes
  through `MapToPyErr` so Python sees a documented exception type.
- All public Python items have a corresponding entry in the `.pyi`
  type stub. The stub is the contract; the binding is the
  implementation.
- Doc comments on every `#[pyclass]`, `#[pyfunction]`, and
  `#[pyenum]`. Internal items may omit them.

## Logging Bridge

Rust emits `tracing` events; the bridge layer (`log_bridge.rs`)
forwards them into the Python `logging` module under the
`next_qa4raster._native` logger. The layer reads the active Python
log level at construction time and filters accordingly.

Direction is one-way: Python logs do not enter Rust. This is
deliberate — `analysis-reader` owns its own logging; the binding
should not interfere.

Format follows whatever the root logger is configured for (text or
JSON). If the Python root logger has no handlers, the bridge
attaches a default `StreamHandler` to stderr at `WARNING` so the
user is never silently blind to Rust-side errors.

## Error Mapping

Every `CoreError` variant in `rust-core` maps to a documented Python
exception. The mapping table lives in `src/error.rs` and is tested
exhaustively in `tests/error_mapping.py`.

| `CoreError` variant | Python exception |
|---|---|
| `IoError` (path not found, etc.) | `FileNotFoundError` |
| `SchemaMismatch` | `ValueError` |
| `InvalidConfig` | `ValueError` |
| `ZarrError` | `RuntimeError` |
| `MetricFailed { gpi, cause }` | logged at WARNING; the run continues; the affected pixel is counted in `error_pixels` |
| `Panic` (should never happen) | wraps to `RuntimeError` with backtrace |

`MetricFailed` does not raise — it's part of the per-pixel error
budget. Per-pixel failures are normal (corrupt input, NaN slice,
etc.) and the run summary reflects them.

## Testing Strategy

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Unit (Rust) | One conversion function per Python -> Rust adapter | `crates/pyo3-bindings/src/<file>.rs` `#[cfg(test)] mod tests` | `cargo test -p pyo3-bindings` |
| Smoke (Python) | One test per public surface element | `tests/python_smoke.py` | `pytest tests/` after `maturin develop` |
| Concurrency | GIL is released during `run()` — a Python thread doing non-compute work stays responsive | `tests/concurrency_smoke.py` | `pytest tests/` |
| Error mapping | Every `CoreError` variant raises the documented Python exception | `tests/error_mapping.py` | `pytest tests/` |
| Cross-crate equivalence | Same fixture, same config, Rust path == `neo_qa4raster` reference | `crates/ref-tests/` (see `specs/SPEC-ref-tests.md`) | CI |

Fixtures: reuse `rust-core`'s committed fixtures via a shared path.
The binding never owns its own fixtures.

## Boundaries

### Always

- Public Python surface matches the type stub in
  `src/lib.rs` (and the `.pyi` generated from it) exactly.
- Every fallible operation returns a `PyResult`; no panics reach
  Python.
- Bulk numeric data never crosses the FFI boundary as Python objects.
  Strings and `RunSummary` fields only. Output arrays stay in zarr.
- The GIL is released for the duration of `run()`. Use
  `pyo3::Python::allow_threads`.
- One direction of logging: Rust → Python only.

### Ask first

- Adding a new public surface element (anything in the `.pyi`).
- Changing the FFI mechanism (e.g. switching from pyo3 to
  cppyy/ctypes/cffi). This is a large architectural change.
- Bumping the Python ABI floor (currently 3.11+ via `abi3-py311`).

### Never

- Re-export Rust internals to Python "just in case". The surface is
  the contract; widening it widens the test surface.
- Hold the GIL during streaming compute. The whole point of the
  Rust layer is parallel compute; holding the GIL serialises
  Python threads against Rust workers.
- Read raw HDF5 / NetCDF / ISMN files. Same rule as `rust-core`.
- Implement metric logic in the binding crate. All metric code
  lives in `rust-core`.

## Success Criteria

The module is "done for v1" when:

1. `maturin develop -p pyo3-bindings --release` succeeds on Windows
   (MSVC) and Linux (glibc) on Python 3.11.
2. `pytest tests/` passes for every public surface element with no
   skips and no xfails.
3. The GIL-release concurrency test passes: a Python thread
   spinning a counter increments continuously while `run()` is
   blocking the main thread.
4. `analysis-reader` can `from next_qa4raster._native import
   ValidationConfig, run, RunSummary` and call them with a real
   fixture. (Final integration check is in `ref-tests`.)
5. Building and publishing a wheel is reproducible from a clean
   checkout. (Detail in `specs/SPEC-dist.md`.)

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **`time_range` validation location: (A) binding validates.** The
   Python side parses ISO date strings into `datetime.date` objects
   and raises `ValueError` on parse failure before crossing the FFI
   boundary. The binding converts the validated dates to a
   `(start_unix_day, end_unix_day)` integer pair that `rust-core`
   consumes. This fails fast at the FFI boundary and gives Python
   callers the clearest error messages.

2. **`bbox` coordinate order: (B) `(south, west, north, east)`.**
   Matches the type stub already in this spec and the convention
   used by `neo_qa4raster` (`(min_lat, min_lon, max_lat, max_lon)`
   per `core/models.py:190`). No deviation from the ground-truth
   reference.

3. **`BootstrapConfig.seed` type: (A) `int | None`.** No special
   handling; let Python coerce. The Rust side receives a `u64` and
   raises `OverflowError` if the caller passes a value outside the
   `u64` range.

4. **JSON config parsing: (A) Python parses, hands typed
   `ValidationConfig` to Rust.** The binding never sees JSON; the
   `analysis-reader` Python package owns the JSON schema and the
   parser. Rust sees only the strongly-typed `ValidationConfig`
   struct documented in § "Public Python Surface". This keeps JSON
   parsing out of the Rust crate (where `serde_json` would be a
   real added dependency) and keeps the config schema in one
   language where the rest of the Python ecosystem already lives.
   The contract is: **`pyo3-bindings` does not read JSON;
   `analysis-reader` does.**

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-analysis-reader.md` — uses `ValidationConfig`, `run`,
  `RunSummary`. The first integration check lives there. Also
  reads `align`'s output to feed into `run`.
- `specs/SPEC-align.md` — produces the pair-aligned zarr that
  `run` consumes. Replaces the "convert aligns" assumption that
  was in v1 of this spec; see `SPEC-rust-core.md` § Resolved
  Decisions OQ3 v2.
- `specs/SPEC-ref-tests.md` — drives `run` from Python and compares
  output zarr to the `neo_qa4raster` reference.
- `specs/SPEC-dist.md` — owns the `pyproject.toml` and wheel
  configuration that this crate's `pyproject.toml` must align with.

## Changelog

- **Task 10 (pyo3-bindings scaffold) — 2025**: Corrected the
  `maturin develop -p pyo3-bindings --release` command in §
  Commands. Maturin's `develop` subcommand does not accept `-p`
  (it picks the project up from the cwd's `pyproject.toml`). The
  working invocation is either `maturin develop --release` from
  the repository root (which uses the root pyproject's
  `[tool.maturin]` block to drive the mixed-Python+Rust build)
  or `maturin develop --release --manifest-path
  crates/pyo3-bindings/Cargo.toml` from anywhere. The behavior
  was unchanged; only the command form needed correcting.
