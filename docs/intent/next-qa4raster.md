# next_qa4raster — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2025-XX-XX.
> This document records **why** we're building this, not **how** —
> implementation details belong in the spec and architecture docs.

## Outcome

A third-generation library, `next_qa4raster`, that performs soil-moisture
cross-validation between SMAP, FY3, NSMC, ISMN, and similar raster datasets.
Rust owns the hot loop over chunked zarr data (zarr I/O + streaming +
metric kernel). Python owns everything around it: config, one-off dataset
conversion, and post-run analysis.

## User

The author, on a Windows development machine with `F:/DATA` as the primary
input store. Likely a small team or future-self consuming the Python
reader API. Not a public service.

## Why now

Two Python implementations already exist and ship working results:

- `local_qa4sm/` — Dask-streaming pytesmo-based validator, writes netCDF.
- `neo_qa4raster/` — newer rewrite using PyTorch tensors, writes zarr,
  ships `@register_reader` plugin pattern, PyTorch↔NumPy ground-truth
  tests pinned to pytesmo semantics.

The bottlenecks that remain in those implementations — per-pixel metric
kernel speed, zarr-streaming memory pressure, and Windows/Dask
orchestration pain (see `neo_qa4raster/ARCHITECTURE.md` §2 and §7) —
are not solvable in Python alone without writing more Dask
infrastructure. A compiled kernel that owns the data path is the next
step that actually moves the needle.

## Success

- **Numerical equivalence:** metric values match `neo_qa4raster` /
  `pytesmo` within numerical tolerance, pinned by automated tests. The
  `neo_qa4raster` test suite (`tests/test_metrics.py`) is the
  reference-of-truth for per-metric semantics.
- **Performance:** visibly faster wall-clock on the same SMAP×reference
  validation runs versus `neo_qa4raster` Dask path. Targets: lower
  single-job latency, larger datasets that previously OOMed now fit,
  parallel sweep throughput scales with cores.
- **Memory:** bounded peak RSS — the streaming kernel processes zarr
  chunks without materialising full `(T, N)` tensors in Python.
- **Ergonomics:** a Python reader interface that downstream analysis
  code can consume without knowing Rust exists.

## Constraints

- **Platform:** Windows-primary development, Linux-compatible
  deployment. No Windows-only APIs in the Rust core.
- **Compute:** CPU-first. GPU acceleration is **not** a v1 requirement
  and does not gate the initial design.
- **Compiled language:** Rust (recommended; user agreed to consider).
  C# remains on the table only if a constraint not yet surfaced
  changes the calculus.
- **Tooling cost acknowledged:** pyo3 + maturin packaging for Windows
  + Linux wheels is a known one-week-or-so cost at the start.

## Architecture (intent-level, not implementation)

Three-layer shape:

```
┌────────────────────────────────────────────────────────────┐
│  Layer 1: One-off Python converter                         │
│           Reuses neo_qa4raster's reader code unchanged.    │
│           Reads HDF5 / NetCDF / ISMN → writes zarr.        │
└──────────────────────────┬─────────────────────────────────┘
                           │  zarr on disk
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Layer 2: Rust core                                        │
│           - zarr-rs: read / write chunked arrays            │
│           - streaming loop: chunk in, metrics out          │
│           - pairwise / tcol / bootstrap CIs                │
│           - pyo3 bindings for the Python surface           │
└──────────────────────────┬─────────────────────────────────┘
                           │  pyo3 / arrow interop
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Layer 3: Python analysis surface                          │
│           - read result zarr as xarray / numpy             │
│           - downstream stats, plotting, custom sweeps      │
└────────────────────────────────────────────────────────────┘
```

## Out of scope

- **Re-implementing SMAP / NSMC / ISMN readers in Rust.** The
  Python readers in `neo_qa4raster` stay as the **one-off zarr
  converter**. The new library consumes zarr only.
- **Replacing `neo_qa4raster` outright.** It remains the
  bug-for-bug ground truth for metric semantics. The new lib's
  test suite cross-validates against its outputs.
- **A web service or multi-tenant scheduling layer.** This is a
  local compute tool with a Python analysis surface. No server,
  no auth, no job queue.
- **GPU acceleration as a first-class v1 requirement.** May be
  revisited after the CPU path is shipped and benchmarked. Not a
  blocker.

## Replacement scope

- **Science is stable:** metric values, output zarr schema (must
  remain consumable by `qa4sm-reader` for plotting and downstream
  analysis).
- **Engineering is free to change:** config format, reader API
  contract, internal architecture. We are explicitly **not**
  required to preserve `qa4sm` JSON config keys, `neo_qa4raster`
  reader registration decorator, or Dask streaming internals.

## Handoff

Downstream of this intent doc:

1. `spec-driven-development` → capability map and module boundaries
   (output zarr schema, reader API contract, metric kernel API,
   FFI packaging, test strategy).
2. `planning-and-task-breakdown` → ordered task list from the spec.
3. `incremental-implementation` → thin vertical slices from the
   task list.

The Rust-vs-C# decision is the only architectural choice that may
need to be revisited before spec-writing if a constraint surfaces
(e.g. existing .NET team, Windows-only deployment, prior Rust pain).
