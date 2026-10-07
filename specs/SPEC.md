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
| **analysis-reader → `next_qa4raster_analysis`** | **EXTERNAL as of ADR-0050.** Was build order 7/8 and a module of this repository; it now ships as a **separate distribution** (`next_qa4raster_analysis`) with its own version and release life, at `D:/1_Sources/next_qa4raster_analysis`. Reads the output zarr as xarray / numpy; compatible with `qa4sm-reader` consumption patterns. It has **no compiled extension** — its only import of `_native` is under `if TYPE_CHECKING:` — which is what lets a reader install it without a Rust toolchain. It depends on this repository's *output*, not on its code. | was: rust-core (output schema), convert (input schema must match), align (intermediate zarr); **now: the result store on disk only** |
| ref-tests       | Test harness that pins Rust metric outputs to pytesmo's documented output (default) or to committed per-metric simpler-Python reference implementations (for documented divergences from pytesmo), within a documented tolerance. See `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`. Runs on every CI build. Must use a fixed seed corpus of synthetic + real-data fixtures. Since ADR-0050, `test_sparse_e2e.py` also gates the **cross-package seam** — it runs the pipeline, then `write_ismn_aggregates` from `next_qa4raster_analysis`, so "a pipeline-produced store is annotatable by the analysis package" is asserted somewhere. | rust-core, align, `next_qa4raster_analysis` (integration only, via `importorskip`) |
| dist            | maturin build config, Windows + Linux wheel publishing, dev-install instructions, environment-variable contract. | rust-core, pyo3-bindings   |
| archive         | **Values-faithful archive of the raw source data** (v4). Reads raw ENVI `.img`/`.hdr` (NSMC) and GeoTIFF (FY-3) and writes a **standalone zarr v3** store: **native grids** (both products measured at a regular global 0.1° / 3600 × 1800 grid), original dtypes, the source sentinel kept as zarr v3's native `fill_value`, quality flags raw and unscaled, one shared `(U, 1800, 3600)` layout for both products. No regrid, no compositing, no sparsification. Sliced per calendar year, one folder per satellite under `F:/DATA/archive/`. Owns a **versioned archive schema** and a **per-file manifest with checksums**. Vendors its own minimal decoders (~165 lines, measured in Task 109) and **shares no code** with `convert`. Not reversible: it does not expand back to ENVI/GeoTIFF. Per `docs/intent/next-qa4raster-archive.md`. | —                         |
| archive-reader  | The `convert`-side reader that opens an `archive` slice as a dataset source so the QA pipeline can run from the archive instead of the raw files. Registered in `convert`'s vendored reader registry; applies **convert's own** normalization (`fill → NaN`, regrid, composite) so the archive never makes a decision. Spec lives as a section of `SPEC-convert.md` (rev T), not a standalone file, because the reader is part of `convert`'s public surface. **Ask first** per `SPEC-convert.md` § Ask first. | archive (schema only — no code import) |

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
                   ▶ NOW EXTERNAL: next_qa4raster_analysis (ADR-0050) —
                     a separate distribution with no code dependency in
                     either direction; it consumes the result store on
                     disk, which is the only interface between the two
   │
   ▼
dist             packaging, last
```

**Post-v1 capability additions (v4).** `archive` and `archive-reader`
are a separate track from the v1 chain above. Neither is a dependency of
any v1 module, so their arrival does not disturb the v1 build order.

```
archive          (no dependencies; owns the versioned archive
                  schema + the per-file manifest)
   │              schema only — no Python import across the arrow
   ▼
archive-reader   a `convert` reader (SPEC-convert.md rev T); the QA
                 pipeline can then read the archive instead of raw
```

Note: `archive` reads **raw** source files, so it sits upstream of
`convert` in the data flow even though it has no code dependency on it.
`convert` writing QA zarr from raw files remains fully supported; the
archive is an alternative source, not a replacement.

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
- `archive` has no dependency on the library, on `convert`, or on
  `archive-reader`. It vendors its own decoders and shares no code with
  `convert`, so a converter refactor cannot break the archive.
- `archive-reader` depends on `archive`'s **published schema only**.
  It must not import `next_qa4raster_archive`; if it ever does, the
  arrow is inverted and needs an ADR. The `archive` → raw → `archive` →
  reader relationship is by *format*, not by code.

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
- v4: added `archive` and `archive-reader` (a post-v1 track, 2 of 10
  modules). `archive` builds a values-faithful zarr v3 copy of the raw
  NSMC/FY-3 source data — native grids, sentinel preserved as zarr v3
  `fill_value`, no regrid/composite/sparsify — and owns a versioned
  schema plus a per-file manifest. `archive-reader` is a `convert`
  reader that opens an archive slice (spec: `SPEC-convert.md` rev T;
  **Ask first**). Per `docs/intent/next-qa4raster-archive.md`. No
  existing on-disk contract changed; `convert` from raw files remains
  fully supported. The `archive-reader` → `archive` arrow is
  **schema-only, never a code import**.
