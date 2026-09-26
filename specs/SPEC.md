# Capability Map: next_qa4raster

> Approved by user. This is the index of every spec that exists for this
> initiative. Module ids are stable — do not rename mid-initiative. Specs
> are named `SPEC-<module-id>.md` and live in this directory.

| Module id       | Responsibility                                          | Depends on                |
|-----------------|---------------------------------------------------------|---------------------------|
| convert         | One-off Python tool that **vendors a subset of the format readers** (synthetic + csv_stations in v1; other formats are documented gaps per `docs/intent/deprecate-neo_qa4raster.md` § Success criteria 5) and writes **per-dataset** zarr on disk. Each output zarr is a self-contained, reusable asset with its own native time axis. Stays separate from the new lib; the lib never imports it. | —                         |
| align           | Python module that takes one reference zarr + one or more comparison zarr (both produced by `convert`) and produces pair-aligned zarr ready for `rust-core`. Aligns via the reference's time axis using pytesmo's closest-pair semantics within `window_hours`. Owns temporal matching — `convert` and `rust-core` do not. Also owns **spatial identity resolution** (rev C, per ADR-0036): when the two stores are sampled differently (an ISMN point set vs a satellite raster), it re-indexes the comparison onto the reference's N axis by exact `land_pixel_id` match, so one row per station can pair with one column per land pixel. It does not regrid or interpolate. Surface is a Python function; CLI comes later if needed. | convert (input zarr shape) |
| preprocess      | Python module that applies **optional, run-time-selected transforms** to a pair-aligned zarr (output of `align`) before metric computation: **CDF matching** (per-pixel empirical CDF transform against a reference climatology) and **sliding-window anomaly** (rolling baseline subtraction). Both off by default, opt-in via `ValidationConfig`. Output shape is `(T, N)` — same as `align` output; only values are transformed. `rust-core` is not taught a new shape. | align (input zarr shape) |
| rust-core       | The compiled library. Reads/writes zarr via `zarrs`, owns the streaming loop over chunks, implements the metric kernel (pairwise / tcol / stability / bootstrap CIs) per the schema in `specs/SCHEMA.md` (this repo's authoritative metric inventory). No knowledge of raw input formats, no temporal matching. Operates on pre-aligned `(T, N)` tensors. | —                         |
| pyo3-bindings   | The pyo3 + maturin packaging layer that exposes the Rust core to Python. Defines the Python-callable surface: load dataset, declare metric spec, run, get results. Owns the Arrow/numpy zero-copy buffer convention. | rust-core                 |
| analysis-reader | Python package that reads the output zarr (from Rust) as xarray / numpy and exposes it to downstream analysis / plotting code. Compatible with `qa4sm-reader` consumption patterns. | rust-core (output schema), convert (input schema must match), align (intermediate zarr) |
| ref-tests       | Test harness that pins Rust metric outputs to pytesmo's documented output (default) or to committed per-metric simpler-Python reference implementations (for documented divergences from pytesmo), within a documented tolerance. See `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`. Runs on every CI build. Must use a fixed seed corpus of synthetic + real-data fixtures. | rust-core, analysis-reader, align |
| dist            | maturin build config, Windows + Linux wheel publishing, dev-install instructions, environment-variable contract. | rust-core, pyo3-bindings   |

## Build order

```
convert          (no new code; vendors the exercised subset of format
                 readers — synthetic + csv_stations in v1 — per the
                 intent doc)
   │
   ▼
rust-core        builds first; unit-testable in isolation with hand-crafted
                 zarr fixtures before pyo3 exists
   │
   ▼
pyo3-bindings    exposes rust-core to Python; unblocks ref-tests + analysis-reader
   │
   ▼
align            consumes convert outputs, produces pair-aligned zarr
                 unblocks ref-tests on real (reference, comparison) pairs
   │
   ▼
preprocess       applies optional run-time transforms (CDF matching,
                 sliding-window anomaly) on aligned zarr; output shape
                 is unchanged (T, N); rust-core consumes unchanged
   │
   ▼
ref-tests        pins science; gates every merge
   │
   ▼
analysis-reader  downstream-consumable surface
   │
   ▼
dist             packaging, last
```

Note: `align` and `rust-core` could in principle be developed in
parallel because neither depends on the other at code-build time.
`align` consumes `convert`'s output shape (a contract that `convert`
and `rust-core` both need to know). In practice `rust-core` is
authored first because its on-disk contracts constrain everything
downstream.

## Dependency direction

One-way arrows only. No cycles.

- `convert` is a separate tool, not a runtime dependency. The new lib
  reads the zarr `convert` produces. No arrow back into the lib.
- `align` consumes `convert` outputs and produces zarr that
  `rust-core` consumes. `align` does not depend on `rust-core`; the
  two share a contract (the per-dataset zarr shape) owned by
  `convert`.
- `rust-core` has zero Python deps. Testable as a standalone Rust crate.
- `pyo3-bindings` is the only module that knows both Rust and Python.
- `analysis-reader` reads the *output* zarr from `rust-core`. It
  also reads `convert` and `align` outputs to set up the run, but
  it does not embed either.
- `ref-tests` is the only module that touches everything; it is the
  integration gate.

## Per-module spec locations

Each module's full spec (Objective / Tech Stack / Commands / Project
Structure / Code Style / Testing Strategy / Boundaries / Success
Criteria / Open Questions) is saved as `SPEC-<module-id>.md` in this
directory, one file per module. The map above is the index — do not
re-derive module boundaries by reading filenames.

## Per-module spec authoring order

Specs are written and approved in build order, not alphabetical order.
`convert` first (it owns the per-dataset zarr shape that everyone
else has to consume), then `rust-core` (its on-disk contracts shape
`align` and `analysis-reader`), then `pyo3-bindings`, then `align`,
then `analysis-reader` and `ref-tests`, then `dist`. Specs for
`analysis-reader` and `ref-tests` are written last because they have
the widest blast radius and depend on the most upstream contracts.

## Changelog

- v1: initial capability map, 6 modules.
- v2: added `align` module (build order 4/7). Re-opened OQ3 in
  `SPEC-rust-core.md` — temporal matching now lives in `align`,
  not in `convert` and not in `rust-core`. `convert` produces
  self-contained per-dataset zarr with native time axes; `align`
  produces pair-aligned zarr from one reference + N comparisons.
  `rust-core` and `convert` contracts are unchanged.
- v3 (per ADR-0031): added `preprocess` module (build order 5 of 8).
  Capability map grows from 7 to 8 modules. `preprocess` applies
  optional run-time transforms (CDF matching, sliding-window
  anomaly) to aligned zarr before metric computation; output
  shape is `(T, N)` — same as `align` output; `rust-core` is
  not taught a new shape. No on-disk contracts changed for
  existing modules.
