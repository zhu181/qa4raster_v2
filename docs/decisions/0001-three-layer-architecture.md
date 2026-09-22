---
status: ACCEPTED
date: 2025-01-15
source-of-truth: docs/intent/next-qa4raster.md § Architecture
---

# ADR-0001: Three-layer architecture

## Context

We are building a soil-moisture cross-validation library, the
third-generation rewrite of two Python implementations
(`local_qa4sm`, a Dask-streaming pytesmo-based validator;
`neo_qa4raster`, a PyTorch-tensor rewrite). The remaining
bottlenecks are per-pixel metric kernel speed, zarr-streaming
memory pressure, and Windows/Dask orchestration pain.

The original Python implementations mix three concerns in one
process:

1. **Format conversion** — reading SMAP HDF5 / NSMC / ISMN /
   similar formats, writing zarr. Best done once per dataset,
   batched, with library-ecosystem support (e.g. `xarray`,
   `h5py`, `pandas`).
2. **Streaming metric compute** — the hot loop over chunked zarr
   data, pairwise / tcol / stability metric kernels. CPU-bound,
   embarrassingly parallel across pixels, the dominant cost on
   real workloads.
3. **Result analysis** — reading the result zarr as xarray /
   numpy, downstream stats, plotting, custom sweeps. Best done
   interactively with the Python data-science stack.

A single-process Python implementation cannot keep up with the
compute (conclusion of `neo_qa4raster/ARCHITECTURE.md` §2 and
§7); a compiled kernel that owns the data path is the next
step that actually moves the needle.

## Decision

The codebase is partitioned into three layers with one-way
dependencies:

```
┌────────────────────────────────────────────────────────────┐
│  Layer 1: One-off Python converter                         │
│           (next_qa4raster_convert — tools/convert/)        │
│           Reads HDF5 / NetCDF / ISMN → writes per-dataset  │
│           zarr on disk. Reuses neo_qa4raster readers.      │
└──────────────────────────┬─────────────────────────────────┘
                           │  zarr on disk
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Layer 2: Rust core (next_qa4raster — crates/rust-core)    │
│           zarrs for I/O; streaming loop over chunks;       │
│           metric kernel (pairwise / tcol / stability /     │
│           bootstrap CIs); pyo3 surface (pyo3-bindings).    │
└──────────────────────────┬─────────────────────────────────┘
                           │  zarr on disk (results)
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Layer 3: Python analysis surface                          │
│           (next_qa4raster — src/)                          │
│           reads result zarr as xarray / numpy; downstream  │
│           stats, plotting, custom sweeps.                  │
└────────────────────────────────────────────────────────────┘
```

The boundary contracts are zarr files on disk. Each layer
consumes the previous layer's zarr output and produces a zarr
output of its own. There is no in-process coupling between
layers in production — `convert` is a separate Python tool, the
Rust core consumes what `convert` produced and writes a result
zarr, the Python analysis reader consumes that result zarr.

## Alternatives considered

### Single Python implementation, drop pytesmo/Dask for a faster loop

- Pros: smallest change from `neo_qa4raster`; no new language.
- Cons: keeps the Python hot loop that is the bottleneck; no
  bounded-memory guarantee; no path off Dask on Windows.
- Rejected: the bottleneck is the Python compute path itself,
  not the surrounding framework.

### Rust end-to-end (re-implement reader plugins in Rust)

- Pros: single binary; one language everywhere.
- Cons: re-implementing the SMAP HDF5 / NSMC / ISMN readers
  in Rust is a multi-month scope add. The Python readers exist
  and work. The user explicitly does not want to rewrite them.
- Rejected: the intent doc captures this as out-of-scope
  ("Re-implementing SMAP / NSMC / ISMN readers in Rust"). The
  Python readers stay as the one-off converter.

### C# end-to-end

- Pros: one-language, lower pyo3/maturin packaging cost.
- Cons: C# data-science ecosystem is thin; the user expressed a
  preference for Rust and the ecosystem of `zarrs`, `ndarray`,
  `rayon`, `pyo3` is the better fit.
- Rejected: per intent doc, Rust wins on ecosystem fit. C#
  remains on the table only if a constraint not yet surfaced
  changes the calculus.

### Use a different compiled language (C++ + pybind11)

- Pros: more mature ecosystem than Rust for some zarr / matrix
  crates.
- Cons: more footguns (manual memory management); the user
  prefers Rust's memory-safety story.
- Rejected: same reasoning as C#.

## Consequences

- **Positive:** the bottleneck has a real home — Layer 2 — and
  the surrounding layers can use whatever language fits each
  one best. The on-disk zarr contracts are small, well-tested,
  and stable (see ADR-0005).
- **Positive:** the `convert` step is reusable across many
  validation runs. Once a SMAP×ISMN pair has been converted,
  running 50 different metric sweeps is cheap; the convert
  cost amortises.
- **Positive:** the Python analysis surface stays accessible to
  downstream users without them ever touching a compiled
  binary's source.
- **Negative:** three layers means three places where things
  can break. The integration tests in `ref-tests` (Layer 2 +
  Layer 3 end-to-end) and `crates/ref-tests/python/` are the
  integration gate that catches cross-layer breakage.
- **Negative:** the on-disk zarr contracts become a stable API
  surface; changing them is more expensive than changing
  in-process types. This is acceptable because the contracts
  are small (per-dataset input shape; result output shape) and
  shared with `qa4sm-reader` for plotting and downstream
  analysis.

## Cross-references

- `docs/intent/next-qa4raster.md` § Architecture, § Out of
  scope, § Replacement scope.
- `specs/SPEC.md` — capability map and per-module
  responsibilities.
- `tasks/plan.md` — dependency graph that mirrors the layer
  arrows.
- `AGENTS.md` § "Rules agents must follow" — "Never: Read raw
  HDF5 / NetCDF / ISMN files from the Rust core or the Python
  binding" enforces the layer boundary at the code level.