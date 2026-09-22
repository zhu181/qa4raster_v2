---
status: ACCEPTED
date: 2025-01-15
source-of-truth: docs/intent/next-qa4raster.md § Constraints, § Success
---

# ADR-0002: Rust kernel with a pyo3 surface

## Context

Layer 2 of the three-layer architecture needs a compiled
language that:

1. Owns the metric kernel without Python interpreter overhead.
2. Reads and writes zarr without a Python GIL handshake on
   every chunk.
3. Stays single-source-of-truth — no second-language kernels
   to drift apart.
4. Has a clean Python binding story for the Layer-3 analysis
   surface.

The intent doc lists Rust (recommended; user agreed to consider)
and C# (on the table only if a constraint not yet surfaced
changes the calculus). It also acknowledges "Tooling cost
acknowledged: pyo3 + maturin packaging for Windows + Linux
wheels is a known one-week-or-so cost at the start."

The compute budget on a typical SMAP×ISMN one-year every-other-day
validation run is dominated by the per-pixel metric kernel (the
pytesmo-snapshotted equivalents are O(N log N) for rank-based
metrics, O(N²) for Kendall's τ, O(N) for the linear regression
slopes). A pure-Python implementation spends most of its time
in Python interpreter overhead; a PyTorch implementation spends
most of its time on framework glue and dtype conversions.

## Decision

Layer 2 is implemented in Rust:

- The metric kernel lives in `crates/rust-core/`, uses `ndarray`
  + `rayon` for parallel compute, `zarrs` for zarr I/O.
- The Python-callable surface lives in `crates/pyo3-bindings/`,
  uses `pyo3` + `maturin` to produce an `abi3-py311` wheel.
- The GIL is released during the streaming compute loop via
  `pyo3::Python::allow_threads` so the kernel can use its own
  rayon thread pool.
- `unsafe` is not used in library code (see ADR-0009).

The compiled library is exposed to Python as the
`next_qa4raster._native` extension module. Layer 3 imports
strongly-typed Python objects (`ValidationConfig`, `DatasetRef`,
`MetricSpec`, `BootstrapConfig`, `RunSummary`, etc.) and never
sees JSON strings (see ADR-0006).

## Alternatives considered

### C# (with .NET bindings)

- Pros: better Windows-native tooling story; one-week packaging
  cost avoided.
- Cons: thin data-science ecosystem (no equivalent of `ndarray`,
  `rayon`, `zarrs`); cross-language drift risk if a C# kernel
  had to track a Python reference.
- Rejected: Rust's data-science ecosystem is the better fit;
  the user agreed.

### C++ with pybind11

- Pros: most mature zarr / matrix ecosystem; some libraries
  have C++-only APIs.
- Cons: manual memory management is a footgun; the user
  prefers Rust's memory safety story; pybind11's packaging
  story on Windows is rougher than maturin's.
- Rejected: same as C#.

### Pure Python with Cython / mypyc

- Pros: no new language; smoother packaging.
- Cons: the bottleneck is Python itself; Cython narrows but
  does not eliminate the gap; loses `unsafe`-free guarantee.
- Rejected: does not solve the bottleneck.

### GPU-first (CUDA / ROCm)

- Pros: 10–100× compute speedup on well-batched workloads.
- Cons: not a v1 requirement per the intent doc; increases
  build matrix; changes the deployment story (no GPU on the
  author's Windows dev box as a default).
- Rejected: deferred to v2+ per intent doc § Constraints and §
  Out of scope. The CPU path is the v1 deliverable.

## Consequences

- **Positive:** the metric kernel is a single source of truth
  — no second-language drift; pinning to `neo_qa4raster`
  semantics is straightforward (see ADR-0024 and the
  `ref-tests` module).
- **Positive:** bounded peak RSS via per-pixel batching on a
  rayon thread pool (see ADR-0010). The streaming kernel
  processes zarr chunks without materialising full `(T, N)`
  tensors in Python.
- **Positive:** Windows + Linux wheel packaging via maturin is
  the most-trodden path in the PyO3 ecosystem; CI runs the
  full matrix (see `SPEC-dist.md` § CI Workflows).
- **Negative:** one-week-or-so packaging cost at the start —
  acknowledged up front in the intent doc; paid down across
  Tasks 10–11 (`pyo3-bindings` scaffold + config adapter + GIL
  release + error mapping) and Task 18 (CI matrix).
- **Negative:** `pyo3-bindings`'s `cargo test --lib` is
  excluded from the local `cargo test --workspace` because the
  test binary loads the CPython runtime DLL at start-up and
  fails with `STATUS_DLL_NOT_FOUND` when no Python is on PATH
  (see Task 15 notes). End-to-end coverage of the pyo3
  surface goes through `maturin-develop` + `python-test` in CI.
- **Negative:** Rust MSRV is bumped as required by upstream
  crates (`zarrs` 0.23.x's declared `rust-version`). Pinned at
  1.91 in `rust-toolchain.toml`.

## Cross-references

- `docs/intent/next-qa4raster.md` § Constraints (Rust,
  recommended), § Tooling cost acknowledged, § Success
  (Performance, Memory).
- `specs/SPEC-rust-core.md` — Layer 2 Rust crate.
- `specs/SPEC-pyo3-bindings.md` — Python surface.
- `specs/SPEC-dist.md` — packaging + CI + release.
- `AGENTS.md` § "Never: use `unsafe` in Rust library code";
  § "Never: hold the GIL during the Rust streaming compute
  loop".