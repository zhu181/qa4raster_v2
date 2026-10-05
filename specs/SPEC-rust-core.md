# Spec: rust-core

> Module id: `rust-core`
> Build order position: 1 of 6
> Parent capability map: `specs/SPEC.md`
> Status: approved (OQ1=C, OQ2=B; OQ3 revised v2: alignment lives in `align` module; Phase 3 added decisions #8 time-range wiring and #9 int64-ns time axis; rev per ADR-0031 adds decisions #10 land-pixel iteration and #11 uniform (T, N) shape; rev per ADR-0046 adds decision #12 — the dataset reader accepts `float32` and widens at the read boundary)

## Objective

Build the compiled library that owns the hot loop over chunked zarr
data for soil-moisture cross-validation. It reads dataset zarr stores
produced by the `convert` module, computes pairwise / tcol / stability
metrics with optional bootstrap confidence intervals, and writes
results back to zarr in the schema consumed by `analysis-reader` and
`qa4sm-reader`.

The science side is pinned: metric definitions and output shapes are
authored in `specs/SCHEMA.md` (this repo's authoritative metric
inventory, transcribed from the deprecated sibling's
`neo_qa4raster/io/schema.py` `PAIRWISE_METRICS` / `TCOL_METRICS` /
`STABILITY_METRICS` tables). The engineering side is free.


As of rev per ADR-0031, the kernel's per-pixel iteration is over
land pixels only (`N_land_pixels`), not the full SMAP grid.
`DatasetStore` (internal, not in the public API) gains an optional
`land_pixel_id: Vec<i64>` field (default empty for legacy
dense-form fixtures) that maps the N-axis index to the full-grid
SMAP pixel index. The kernel sees uniform `(T, N)` for every
comparison regardless of dataset — ISMN is flat 2-D with
per-station metadata in `.q4r/ismn_stations.json` (per
ADR-0031 #8), not multi-dimensional.

### Acceptance criteria

- A Rust crate that compiles on Windows (MSVC) and Linux (glibc) with
  a single `cargo build --release` invocation.
- Can open a dataset zarr store, iterate over **batched per-pixel
  columns** in a bounded-memory streaming loop, compute the requested
  metrics, and write results to an output zarr store — all without
  ever holding the full `(T_total, N_pixels)` tensor in memory.
- Produces metric values that agree with pytesmo's documented
  output (default) or with the per-metric simpler-Python reference
  implementation (for documented divergences from pytesmo) on a
  shared fixture set, within `1e-6` absolute or `1e-9` relative
  tolerance for floating-point metrics. The per-metric reference
  classification is recorded in `specs/SCHEMA.md`; per-metric
  tolerance relaxations (where pytesmo itself is wrong, documented
  per ADR-0014) live in `crates/ref-tests/src/tolerance.rs`. See
  `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`
  for the full stance.
- Exposes a stable Rust API for `pyo3-bindings` to wrap; this API is
  a separate `pub` surface from internal modules.

### Missing-data (NaN) policy

`convert` and `align` use `NaN` for "no observation at this timestep"
(see `SPEC-align.md` § Aligned Zarr Shape). The kernel's rule for what to
do with those gaps depends on the layer, and the two layers are
deliberately different:

- **The streaming runner is available-case for the pairwise family.**
  For each pixel and each comparison it first compacts the
  `(reference, comparison)` pair down to the timesteps where **both**
  sides are finite, then requires at least `MIN_VALID_TIMESTEPS = 5`
  surviving pairs. Fewer than 5, or a raw column that is not even long
  enough, and every pairwise metric for that pixel/comparison is `NaN`.
  The compaction happens **once per pixel × comparison**, and the same
  compacted pair is handed to both the metric and its bootstrap CI, so
  the two can never disagree about which observations exist.
- **The pairwise metric functions themselves propagate.** Handed a `NaN`,
  every function in `metrics::pairwise` returns `NaN`. This is now a
  *defensive* contract rather than the product policy: under the runner
  no NaN ever reaches them, but a direct caller (the ref-tests do this)
  must not be able to get a bogus finite value, and in particular the
  rank metrics must never rank a NaN. That is the Task 68 fix, and it
  stays load-bearing even though production input is now gap-free.
- **`tcol` is available-case inside the metric**, with
  `TCOL_MIN_SAMPLES = 4`. It is a covariance estimator over a sample and
  cannot be expressed as a runner-level pair compaction, so its drop and
  floor live in `metrics::tcol::tcol` (ADR-0038).

- **Window semantics.** `time_range` is inclusive at both ends
  (`start_ns <= t <= end_ns`), and the **end bound is normalised to the
  end of the day when it is a bare date** (ADR-0040). So
  `["2017-01-01", "2017-01-07"]` means the seven whole days
  `2017-01-01T00:00:00.000000000` through
  `2017-01-07T23:59:59.999999999`, which is what a date range is
  normally understood to mean. A bound that carries a time component
  (`..."T06:00:00"`) keeps its exact-instant meaning, so an explicit
  timestamp is still available when the boundary matters. The **start**
  bound is *not* expanded: midnight is already the beginning of the day.
  Before ADR-0040 a bare end date parsed to midnight and the range
  admitted only the first instant of the final day, so a 7-day request on
  an hourly axis silently selected 6 days plus one instant (145 ISMN rows
  instead of 168). Midnight-stamped satellite axes were never affected,
  which is why the defect survived as long as it did — every satellite ×
  satellite window selected exactly the rows intended.
- **Why available-case.** The aligned axis is a NaN-padded union of
  sources that sample at different rates. `align` is reference-driven and
  keeps the **whole** reference time axis, so on a satellite × ISMN run
  the axis is 77 593 rows (168 in-window) while the satellite contributes
  7 daily values, and ISMN reports roughly hourly. Requiring every
  timestep to be finite therefore cannot be satisfied by *any* station on
  *any* window, and lengthening the window makes it strictly worse. Under
  propagate, shape (c) produced 0 pixels from 874 co-valid pairs, with
  the best-covered station holding 107 of 168 valid rows — good data
  discarded entirely. On satellite × satellite it produced 2.6 % of land
  pixels. Available-case is also what pytesmo/pandas use for
  pairwise-complete statistics.
- **Why the floor is 5, not 2.** A correlation is *defined* at `n = 2`
  but has no inferential value; 5 is the smallest sample worth reporting
  as a metric. This is a judgement call, not an algebraic requirement
  (contrast `TCOL_MIN_SAMPLES = 4`, which is forced by the rank of a 3×3
  covariance). It is a constant, not a per-run option, so that two runs
  can never be silently incomparable.
- **Where the divergence from pytesmo lives.** `specs/SCHEMA.md` still
  names pytesmo as the reference target for the 10 metrics it always
  did. That stays true, because the metric functions are bit-exact to
  pytesmo/scipy **on the pairs they are given** — the divergence is in
  *which pairs the runner supplies*, which is data preparation, not
  metric semantics. Concretely: no pinned reference value moves, since
  every ref-test fixture is complete and the two rules coincide there.
- **Rank metrics must never rank NaN.** `NaN` compares neither equal nor
  ordered to anything, so a rank helper that detects ties with `==` or
  orders with `partial_cmp(..).unwrap_or(Equal)` will assign NaNs
  *distinct, arbitrary ranks* and manufacture a correlation from missing
  data. The guard must run **before** ranking. This defect is recorded as
  Task 68 and was live in `spearman_r`.
- **Stability is not covered by this section.** The stability family
  consumes the reference column and a year axis rather than
  `(reference, comparison)` pairs, so it is not addressed by the
  runner-level compaction, and its NaN behaviour has not been audited
  against this policy. Treat `scope: "stability"` on gappy data as
  unverified until that audit is done.

Because the rule is uniform across the pairwise family, every metric on a
pixel is computed from the **same** observation set, so the only thing
that can make one metric `NaN` while another is finite is a property of
the *data* or of the metric's own definition — never a difference in
which pairs were used. The one case that actually occurs is **degenerate
variance**: a correlation is `0/0` when either operand is constant over
the available pairs, while `bias` / `rmsd` / `ubrmsd` stay well defined.
On SMAP × ISMN that is exactly the gap observed — `pearson_r` /
`spearman_r` finite on 14 of 56 stations against `bias` / `rmsd` /
`ubrmsd` on 17 (24 vs 25 on FY-3B × ISMN), with every one of the extra
pixels having a constant comparison series. Per-metric counts on a
sparse store should therefore be read as equal *up to degeneracy*: a
difference not explained by a zero variance is the signature of a
NaN-handling defect, not of a better metric.

### Out of scope (for this module)

- Reading raw HDF5 / NetCDF / ISMN files. That belongs to `convert`.
- Python interop. That belongs to `pyo3-bindings`.
- Plotting, aggregation, or any analysis surface. That belongs to
  `analysis-reader`.
- GPU / SIMD intrinsics tuning beyond what `ndarray` / `rayon`
  provide out of the box. May be revisited after CPU path ships.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Rust (edition 2021, MSRV 1.91) | User decision; fits Windows + Linux + CPU-first + `zarrs` story. **MSRV was bumped 1.74 → 1.75 → 1.85 → 1.91 in Task 5** because (a) every `zarrs` release on crates.io (0.14 onward) requires Rust ≥ 1.75, (b) many of `zarrs`'s transitive deps moved to `edition = "2024"` (which Cargo only stabilises in 1.78 and most require ≥ 1.85 for), and (c) `zarrs 0.23.x` itself sets `rust-version = "1.91"`. Bumping straight to 1.91 lets us use the latest `zarrs` release with no transitive-dep pinning. The original 1.74 floor was an oversight — `zarr-rs` was never in the 1.74-compatible set. |
| zarr I/O | `zarrs` (latest stable, currently `0.23.x`; formerly published as `zarr-rs`) | Only actively-maintained pure-Rust zarr v2/v3 reader+writer. The crate was renamed `zarr-rs` → `zarrs` upstream; we track `zarrs`. |
| Numeric arrays | `ndarray` + `rayon` | Idiomatic for `(T, N)` tensors; rayon for parallel iterators over pixel chunks. |
| Parallelism | `rayon` thread pool, sized to physical cores | Predictable; no async runtime needed for compute-bound work. |
| Errors | `thiserror` for library errors, `anyhow` only in `main` / examples | Stable error surface across the FFI boundary. |
| Sidecar JSON | `serde_json` (1.0) | Parse the input zarr's `.q4r/land_mask.json` sidecar into `DatasetStore.land_pixel_id` — the sparse→full-grid pixel mapping per ADR-0031 #7 (Task 43). Already in `Cargo.lock` as a transitive dep, so it adds no new crate to the build. |
| Logging | `tracing` + `tracing-subscriber` | Structured logs that survive the FFI boundary; `convert` and downstream can correlate by run id. |
| Tests | Built-in `cargo test` + `proptest` for property-style invariants | No external test framework needed at this layer. |
| Build | `cargo` + a single `Cargo.toml` at the repo root | Keep the workspace flat; `pyo3-bindings` will be a separate crate in the same workspace. |

Workspace layout (proposed, see Project Structure below):

- `crates/rust-core/` — this module.
- `crates/pyo3-bindings/` — separate crate, spec in `specs/SPEC-pyo3-bindings.md`.
- `Cargo.toml` at repo root declares the workspace.

## Commands

Full executable commands. None of these run yet — they're the contract
for what `dist` will set up.

```bash
# Build (release)
cargo build --release -p rust-core

# Test
cargo test -p rust-core

# Lint
cargo clippy -p rust-core --all-targets -- -D warnings
cargo fmt -p rust-core --check

# Bench (optional, not required for v1)
cargo bench -p rust-core
```

## Project Structure

```
crates/rust-core/
├── Cargo.toml
├── src/
│   ├── lib.rs              # pub re-exports of the public API
│   ├── api.rs              # the stable surface pyo3-bindings consumes
│   ├── dataset/
│   │   ├── mod.rs          # DatasetStore: typed handle over a zarr group
│   │   │                   # (rev per ADR-0031: gains optional land_pixel_id: Vec<i64>)
│   │   ├── reader.rs       # zarrs read of a single dataset
│   │   └── schema.rs       # metric schema; source-of-truth is specs/SCHEMA.md
│   │                       # (this repo's authoritative metric inventory)
│   ├── metrics/
│   │   ├── mod.rs
│   │   ├── pairwise.rs     # 13 pairwise metrics per specs/SCHEMA.md
│   │   ├── tcol.rs         # triple collocation (snr / err_std / beta)
│   │   ├── stability.rs    # theilslopes-based stability metrics
│   │   └── bootstrap.rs    # percentile / basic / BCa confidence intervals
│   ├── stream/
│   │   ├── mod.rs          # the streaming runner: chunk in, metrics out
│   │   └── plan.rs         # job graph: which (dataset_pair, metric) tuples to compute
│   └── output/
│       ├── mod.rs          # ResultStore: write outputs to zarr
│       └── writer.rs       # the actual zarrs writes
└── tests/
    ├── fixtures/           # tiny hand-crafted zarr fixtures (committed)
    ├── pairwise_smoke.rs   # one test per pairwise metric against a fixture
    ├── tcol_smoke.rs
    ├── stability_smoke.rs
    ├── bootstrap_smoke.rs
    ├── streaming_smoke.rs  # bounded-memory property test
    └── schema_smoke.rs     # every metric lands at the expected output path
```

The `tests/fixtures/` directory holds small zarr stores generated by a
script (not hand-edited) and committed to the repo. Generator lives in
`tests/fixtures/build.py` and is run by CI to refresh fixtures when
the schema changes.

## Public Rust API (the contract for pyo3-bindings)

This is the single surface `pyo3-bindings` consumes. Anything not
listed here is internal and may change without notice.

```rust
// crates/rust-core/src/api.rs

pub struct ValidationConfig {
    pub reference: DatasetRef,
    pub comparisons: Vec<DatasetRef>,
    pub metrics: MetricSpec,
    pub time_range: Option<TimeRange>,
    pub bbox: Option<BBox>,
    pub bootstrap: Option<BootstrapConfig>,
}

pub struct DatasetRef {
    pub path: PathBuf,                  // zarr group on disk
    pub variable: String,               // e.g. "soil_moisture"
}

pub enum MetricSpec {
    Pairwise(Vec<PairwiseMetric>),      // names from PAIRWISE_METRICS keys
    TCol,
    Stability,
    All,
}

pub struct BootstrapConfig {
    pub n_resamples: usize,
    pub method: BootstrapMethod,        // Percentile | Basic | BCa
    pub seed: u64,
}

pub fn run(config: ValidationConfig, output: &Path) -> Result<RunSummary>;

/// Fixed default seed used when `BootstrapConfig.seed` is `None`.
/// Chosen for readability over cryptographic strength — ref-tests
/// rely on this being stable across releases.
pub const DEFAULT_BOOTSTRAP_SEED: u64 = 0xC0FFEE;

pub struct RunSummary {
    pub run_id: String,
    pub n_pixels: usize,
    pub ok_pixels: usize,
    pub error_pixels: usize,
    pub duration_seconds: f64,
}
```

This API is deliberately small: one entry point, one config struct,
one summary struct. Everything else (chunk sizing, parallel pool
size, log level) goes through environment variables or a separate
`tune()` function — not through `ValidationConfig`.


### Sparse land-pixel form (rev per ADR-0031)

The public API contract (`DatasetRef`, `ValidationConfig`,
`MetricSpec`) is **unchanged** — the kernel's input boundary still
sees `(T, N)` for every comparison. The difference between
sparse-form (the v1 default after `convert` rev D) and
dense-form (legacy fixtures) is captured internally in
`DatasetStore` only:

- For sparse-form datasets, `DatasetStore.land_pixel_id: Vec<i64>`
  is populated from the input zarr's `.q4r/land_mask.json` sidecar
  (length = N = N_land_pixels).
- For dense-form legacy fixtures (or when the sidecar is absent),
  `land_pixel_id` is an empty `Vec` and N is the full grid.

The kernel does **not** branch on which form is in use — it
always iterates N columns via the per-pixel-batch streaming model
(decision #4). The `land_pixel_id` field exists solely so the
result-store writer (`crates/rust-core/src/output/writer.rs`,
per ADR-0027) can emit the per-pixel full-grid coordinates in
its auxiliary arrays when the sidecar is present.

### Data-array dtype acceptance (rev per ADR-0046)

> **Ask first — satisfied.** The `pub` Rust surface is unchanged by
> this revision: `api.rs` gains nothing, and `DatasetStore` is internal.
> The gate is
> [`ADR-0046`](../docs/decisions/0046-convert-source-precision-and-rust-core-f32.md),
> **accepted 2026-09-26**. What *is* covered by the gate is the
> internal reader contract below.

`convert` writes data arrays as **`float32`** uniformly
(`SPEC-convert.md` rev U #13). The dataset reader therefore accepts
both `float32` and `float64` data arrays and widens `f32 → f64` **at the
read boundary only**. This is the entire change: every metric buffer
stays `Vec<f64>`, and the kernel is untouched.

**Why this cannot change a metric value.** Every IEEE-754 `binary32` is
exactly representable as `binary64`. The widening is exact, not
rounded, so a `float32` store and a `float64` store holding the same
numbers produce bit-identical metric output. This is stated as a claim
to be **verified by test**, not assumed — see § Testing strategy.

#### Contract

- **Accepted data dtypes: `float32` and `float64`.** Anything else —
  integer, `float16`, structured — is a `CoreError`, not a best-effort
  read and not a silent reinterpretation.
- **Coordinate and id arrays are unaffected.** `time` stays `int64`
  and `lat` / `lon` stay `float64`, because `align` requires them
  bit-identical and because they are not measurements.
- **Flag arrays are out of scope for this module.** `rust-core` reads
  no flag array, and this revision does not add one. A future reader
  for flag data is its own decision, and it should not assume the
  `FromBytes` machinery here is sufficient — a bit pattern is not a
  number and must not go through an `f64` conversion.
- **The dtype dispatch happens at the read primitive**, not in each
  caller. `DatasetStore::read_full` and `read_pixel_column` both
  allocate `f64` buffers and funnel through `copy_bytes`, so fixing the
  primitive fixes every caller. Callers must not grow their own dtype
  branches.
- **A dtype mismatch names the dtype.** The current failure
  (`CoreError::Internal("byte buffer too small: …")` from the length
  guard in `copy_bytes`) describes a buffer problem when the real cause
  is a 32-bit dtype, and sends a reader to debug the wrong thing. The
  error must state the expected dtype, the array's declared dtype, and
  the observed buffer size.

#### Implementation shape

`FromBytes` gains an `f32` impl alongside the existing `i64` / `f64`,
and the read entry point dispatches on the array's declared dtype
before copying. No `unsafe`: the existing stack-buffer approach carries
over, and `f32::from_ne_bytes` is the same safe conversion the `f64`
path already uses.

The length guard must be evaluated against **the declared dtype's**
item size, not `size_of::<T>()` for the output type. That is the
precise reason a `float32` array fails today: the guard compares a
`n * 4` buffer against `n * 8` and reports the mismatch as a size
error.

#### Why the fixtures keep writing `float64`

Deliberately settled, because it is the lower-risk option. The reader
accepts both dtypes, so the committed fixtures need not change — and
leaving them at `float64` means the pre-existing test suite keeps
testing the `float64` path with no rewrite. A dedicated `float32`
fixture is added **alongside**, not in place of, the existing ones.

The alternative — switching the fixtures to `float32` — would test the
new path more broadly but would rewrite the suite that currently pins
the pytesmo numerics, in the same change that touches the reader. That
is two variables moving at once in a correctness-pinned core. If the
`float32` fixtures turn out to be cheap to add for every case, that is
an improvement to make afterwards, not now.

#### Consequence for the pinned numerics

None, and the claim is load-bearing. `specs/SCHEMA.md`'s per-metric
reference targets, the pytesmo comparisons, and every tolerance in
§ Acceptance criteria are unaffected, because the widening is exact and
happens before any metric sees a value. **The adversarial test is what
makes this true rather than asserted** — see § Testing strategy.

## Code Style

Show, don't tell.

```rust
use ndarray::{Array1, Array2};
use rayon::prelude::*;

use crate::metrics::pairwise::{pearson_r, spearman_r};
use crate::stream::plan::PixelJob;

/// Compute the requested pairwise metrics for one pixel's worth of
/// (reference, comparison) data. The two arrays are guaranteed by
/// the caller to be aligned on the time axis and equal-length.
pub fn compute_pixel_pairwise(
    reference: &Array1<f64>,
    comparison: &Array1<f64>,
    metrics: &[PairwiseMetric],
) -> PixelMetricResult {
    let mut out = PixelMetricResult::with_capacity(metrics.len());
    for m in metrics {
        let v = match m {
            PairwiseMetric::PearsonR => Some(pearson_r(reference, comparison)),
            PairwiseMetric::SpearmanR => Some(spearman_r(reference, comparison)),
            // ...
        };
        out.push(*m, v);
    }
    out
}

/// Iterate pixel chunks in parallel and compute metrics. Chunk size
/// is chosen by the caller; this function does not materialise the
/// full (T, N) tensor.
pub fn stream_pixel_chunks(
    jobs: &[PixelJob],
    metrics: MetricSpec,
) -> impl ParallelIterator<Item = PixelMetricResult> {
    jobs.par_iter()
        .map(|job| job.compute(metrics))
        .with_min_len(64)
}
```

Conventions:

- `snake_case` for functions and variables, `PascalCase` for types,
  `SCREAMING_SNAKE_CASE` for consts. Standard Rust.
- Public API in `api.rs` re-exports only; concrete types live in
  submodules.
- Errors return `Result<T, CoreError>` from public functions. Use
  `thiserror` to define `CoreError`; never `unwrap()` in library
  code.
- No `unsafe` blocks. If we need SIMD later, use `std::simd` or a
  vetted crate (e.g. `wide`), not hand-rolled `unsafe`.
- No `#[allow(...)]` without an inline comment explaining why.
- Doc comments on every `pub` item in `api.rs`. Internal items may
  have doc comments but it's not required.
- Module-level `//!` doc comment on each `.rs` file with at least
  one sentence explaining what the file owns.

## Testing Strategy

Three test levels, mapped to test locations:

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Unit | One metric, one fixture pair | `tests/<scope>_smoke.rs` | `cargo test` |
| Property | Invariants (e.g. `pearson_r(a,a) == 1.0`, output zarr has expected shape) | `tests/streaming_smoke.rs`, `tests/schema_smoke.rs` | `cargo test` |
| Integration | End-to-end run on a multi-pixel fixture, compare against pytesmo (default) or per-metric simpler-Python reference (for documented divergences) | `crates/ref-tests/` (cross-crate) | CI |
| **dtype parity (rev per ADR-0046)** | The **load-bearing test of this revision.** A `float32` fixture and a `float64` fixture carrying *identical values* must produce **bit-identical** metric output, for every metric family. This is what makes "the widening is lossless, so the pinned numerics are unaffected" a measurement rather than a claim. Without it, that sentence is an assumption the whole correctness story rests on | `crates/rust-core/tests/dtype_parity.rs` | `cargo test` |
| **dtype rejection (rev per ADR-0046)** | An integer or `float16` data array is a `CoreError` whose message **names the dtype** — not "byte buffer too small". Negative control: the message must not be the old one, so a regression to a size-shaped error fails the test | `crates/rust-core/tests/dtype_parity.rs` | `cargo test` |

Coverage expectations for v1: every metric in `schema.rs` has at
least one smoke test. Streaming has a bounded-memory property test
(peak RSS stays below a documented threshold on a fixture that would
have OOMed the in-memory Python path).

Fixtures:

- Tiny: 1 pixel × 100 timesteps. One per metric family. Lives in
  `tests/fixtures/tiny/`.
- Standard: 100 pixels × 1000 timesteps. Generated by
  `tests/fixtures/build.py`. Used for streaming + integration tests.
- Real: a small SMAP×reference slice (one tile, one year). NOT
  committed. Downloaded or generated on demand for `ref-tests`.

The `ref-tests` cross-crate harness (see `specs/SPEC-ref-tests.md`) is
where metric correctness is enforced against pytesmo (default) and
the per-metric simpler-Python references (for documented divergences).
This module's own tests just need to prove the Rust code is internally
consistent and matches the documented schema.

## Boundaries

### Always

- Every `pub` item in `api.rs` has a doc comment and a smoke test.
- Every metric implementation matches the schema entry in
  `specs/SCHEMA.md` by name and shape.
- Errors propagate as `CoreError`, never panic, never silently
  swallow.
- Output zarr is written atomically (temp dir + rename) so a
  mid-write crash never leaves a half-written store.
- Logs go through `tracing`, not `println!` / `eprintln!`.
- Fixtures are generated by a script, not hand-edited.

### Ask first

- Adding a new dependency (especially anything with a transitive
  `unsafe` story or large binary impact).
- Changing the `pub` API in `api.rs` — every consumer
  (`pyo3-bindings`, `ref-tests`) will need to update.
- Adding a new metric or metric family — needs a matching entry in
  `specs/SCHEMA.md` (this repo's authoritative metric inventory)
  with a reference-of-record (pytesmo default, or per-metric
  simpler-Python ref for documented divergences from pytesmo, per
  ADR-0029).
- **Accepting a data-array dtype the reader does not currently accept**
  (rev per ADR-0046). **Gate discharged** for `float32` by ADR-0046
  (accepted 2026-09-26), and only for `float32`. `float16`, `bfloat16`,
  integer, and every other dtype need a fresh decision — each one is a
  claim about precision and losslessness, not a mechanical addition.
- **Reading a flag or bit-pattern array through the `FromBytes`
  machinery** (rev per ADR-0046). A bit pattern is not a number; the
  `f64` path would reinterpret it. This module reads no flag array and
  this revision does not add one.

### Never

- Use `unsafe` in library code.
- Panic in library code paths (tests may panic).
- Read raw HDF5 / NetCDF / ISMN files. That's `convert`'s job.
- Import from Python or any FFI binding from inside this crate.
  `pyo3-bindings` is the only place that crosses the language
  boundary.
- Hand-edit zarr fixtures. Regenerate them via
  `tests/fixtures/build.py`.

## Success Criteria

The module is "done for v1" when:

1. `cargo build --release` succeeds on Windows (MSVC) and Linux.
2. `cargo test` passes with zero warnings under `clippy -D warnings`.
3. Every metric in `specs/SCHEMA.md` (the pairwise, tcol, and
   stability tables) has at least one smoke test against a
   committed fixture, passing within tolerance.
4. The streaming runner holds peak RSS bounded by the **per-pixel
   column batch size** (default `num_cpus × (n_comparisons + 1)
   × T_total × 8` bytes) on the standard fixture, independent of
   `N_pixels`. Verified by the `streaming_smoke` property test.
5. The output zarr store, opened by `analysis-reader` (or directly
   via `zarrs` / `zarr-python`), contains arrays at the paths and
   shapes documented in `specs/SCHEMA.md`.
6. `ref-tests` passes the cross-crate equivalence checks against
   pytesmo (default) and the per-metric simpler-Python references
   (for documented divergences) on the standard fixture set.

## Resolved Decisions

The following were open questions at draft time and have been
resolved by user confirmation:

1. **Chunk-size policy: (c) sidecar hint.** `convert` writes a
   sidecar metadata file at `<dataset.zarr>/.q4r/chunk_hint.json`
   that declares the recommended pixel-chunk size for that
   dataset. `rust-core` reads the hint and uses it as the streaming
   chunk size. If the hint is absent, fall back to (b) — a fixed
   default of `256` pixels per chunk. The hint file format and
   fallback behavior are part of the contract between `convert`
   and `rust-core`, and will be re-stated in `specs/SPEC-convert.md`.

2. **Bootstrap default seed: (b) optional with fixed default.** The
   `BootstrapConfig.seed` field is `Option<u64>`. When `None`, the
   kernel uses a fixed default of `0xC0FFEE`. This makes `ref-tests`
   reproducible without forcing every caller to think about seeds.
   Users who want their own seed pass `Some(n)`. The default is
   documented in the API contract as `pub const DEFAULT_BOOTSTRAP_SEED: u64 = 0xC0FFEE;`.

3. **Time-axis handling: (C) alignment lives in a dedicated `align`
   module.** (Revised v2 of the capability map.) `convert`
   produces per-dataset zarr with each dataset's native time axis;
   these zarr are self-contained, reusable across different
   (reference, comparisons) configurations. `align` is a new
   Python module that takes one reference zarr + one or more
   comparison zarr and produces pair-aligned zarr with shape
   `(T_reference, N_pixels)`. `rust-core` consumes the aligned
   zarr and does **not** perform temporal matching. The contract
   at the `rust-core` input boundary is: **"input zarr from
   `align` is pair-aligned; `T` is the reference's time axis;
   `rust-core` does not perform temporal matching."** The
   `align` ↔ `rust-core` contract will be re-stated verbatim in
   `specs/SPEC-align.md`.

4. **Streaming aggregation model: per-pixel-column batches, not
   time-chunk iteration.** The runner processes pixels in
   `num_cpus`-sized batches: for each batch, it reads the full
   `T_total` time column from the reference and from every comparison
   for each pixel in the batch, then dispatches the metric kernels in
   parallel across the batch via rayon. This guarantees every metric
   sees the complete per-pixel time series (correct for rank-based
   metrics like Spearman, Kendall, Theil-Sen, NRMSD-range, AAD/MAD)
   while bounding peak RSS to `O(num_cpus × (n_comparisons + 1)
   × T_total × 8)` bytes — independent of `N_pixels`. The previous
   "one time-chunk in memory" model would only see the LAST chunk's
   rows on multi-chunk series and produce wrong values for those
   metrics. The chunk-hint sidecar (decision #1) still applies, but
   now governs the **pixel-batch size** (number of pixels per batch),
   not the per-pixel time slice. Default pixel-batch size when no
   hint is present: `rayon::current_num_threads()`. This decision
   supersedes the original "chunk-in" wording in the Objective.

5. **Year axis for Theil-Sen stability: hand-rolled from `time_ns`,
   not a new dep.** The stability block uses
   `DatasetStore::decode_years` to map the reference's nanosecond
   timestamps onto fractional calendar years via
   `1970 + epoch_seconds / 31_557_600`. The 365.25-day Julian-year
   approximation drifts by ±12 hours over any 50-year span, which
   is well within the metric's tolerance for slopes expressed per
   decade. This keeps `rust-core` free of `chrono` / `time` crates
   per AGENTS.md's "Ask first" rule on new deps and the earlier
   "Hand-roll everything" decision.

6. **Bootstrap CI output shape: tuple per metric.** When
   `config.bootstrap` is `Some`, every metric family gets a CI
   array with a trailing length-2 axis `(lower, upper)`:
   - `pairwise_<ci>_<metric>_ci` shape `(n_pixels, 2)`.
   - `tcol_<metric>_ci` shape `(n_pixels, 3, 2)`.
   - Stability CIs are intentionally **not** emitted in v1 (per
     user scoping at the Phase 2 checkpoint).
   When bootstrap is `None`, no `_ci` arrays are written. The
   `(lower, upper)` tuple convention was confirmed at the Phase 2
   checkpoint and supersedes the flat-pair alternative.

7. **Spearman / Kendall / MAD tie-handling: Rust averages ranks
   and uses R-type-7 quantile; this is the documented stance.**
   The committed fixtures clip to `[0, 1]`, so the reference column
   has multiple ties near the saturation limit, and most pairwise
   columns are even-length.
   - Rust `spearman_r` / `kendall_tau` use scipy-style average
     ranks (numerically correct; matches `pytesmo` semantics).
   - Rust `mad` uses `quantile(0.5)` (R type 7) which interpolates
     between the two middle values for even-sized inputs.
   - Per ADR-0014, the deprecated sibling's `spearman_r` /
     `tensor.median()` behaviour (no tie averaging, lower-middle
     median) was a known divergence from pytesmo that this repo
     does not inherit. ADR-0014 is the precedent that ADR-0029
     generalises to all metrics.
   - Per the Phase 2 checkpoint user decision, Rust keeps the
     scipy-style average ranks and R-type-7 median. Cross-language
     tests in `tests/ref_smoke.rs` use a relaxed `5e-2` absolute
     tolerance for Spearman, Kendall, and MAD regardless of
     tie-detection, and the `1e-6 / 1e-9` tolerance from §
     Acceptance criteria otherwise. These are documented
     exceptions to the default per-metric tolerance; they trace to
     ADR-0014.

8. **Time-range filter wiring: pass-through to the pixel-column
   reader, already correct on monotonic time axes.** The streaming
   runner previously read every pixel's full `T_total` column
   (`read_pixel_column(p, None)`) and ignored `config.time_range`.
   As of Phase 3, `stream::run` accepts `config.time_range:
   Option<(start_ns, end_ns)>` and forwards it (as
   `Option<(i64, i64)>`) into every `read_pixel_column` call for both
   the reference and each comparison. `DatasetStore::read_pixel_column`
   already computed the filtered row-index set from `time_ns` and
   read that contiguous run; because `convert`'s time axis is
   monotonically increasing, an inclusive `[start_ns, end_ns]` window
   always selects a contiguous low-to-high slice, which is exactly
   the subset the reader gathers — no gaps, no rewiring needed.
   `api::run` validates `start_ns <= end_ns` (a `CoreError::InvalidTimeRange`
   otherwise). Time filtering therefore applies **before** metric
   computation: rank-based and Theil-Sen metrics operate on the
   filtered series, matching the semantics of "restrict analysis to
   this window". If `time_range` is `None`, behaviour is unchanged.
   **Amended by ADR-0040:** the `end_ns` this decision receives is
   already end-of-day-normalised for a bare date, in the binding's ISO
   parser — the inclusive `[start_ns, end_ns]` contract here is
   unchanged and still operates on exact instants.
   This supersedes the earlier note in the `TimeRange` docstring that
   the filter was "parsed but not yet consumed" by the runner.

9. **Input time axis is `int64` ns since the Unix epoch.** Rust
   reads the `time` array as `DatasetStore.time_ns: Vec<i64>`
   (nanoseconds since epoch). This matches `SPEC-convert.md`
   OQ1 = A. `convert`'s zarr therefore stores `time` as a plain
   `int64` array with a `units` attribute; rust-core ignores
   attributes and consumes the raw `i64` dtype. Do not write zarr v3
   `datetime64[ns]` extension dtypes into the input stores — rust-core
   reads `int64`.

10. **Per-pixel iteration over land pixels only (per ADR-0031).**
    The kernel iterates over `N_land_pixels` columns for
    sparse-form datasets (the v1 default after `convert` rev D).
    For dense-form legacy fixtures (`land_pixel_id` empty), N is
    the full SMAP grid. The kernel does not branch on the form;
    it always iterates N columns. `DatasetStore.land_pixel_id:
    Vec<i64>` (default empty, internal only) carries the
    sparse→full mapping when present, populated from
    `.q4r/land_mask.json` on the input zarr. The result-store
    writer (per ADR-0027) emits the per-pixel full-grid
    coordinates in its auxiliary arrays when the sidecar is
    present.

11. **Uniform `(T, N)` shape across all comparisons (per
    ADR-0031 #8).** ISMN is flat 2-D `(T, N)`, not
    multi-dimensional. Per-station × network × depth identity is
    preserved as separate N entries in the kernel's uniform
    `(T, N)` shape; per-pixel / per-network aggregates are
    computed by the analysis layer (`SPEC-analysis-reader.md`) via
    re-bucketing on `.q4r/ismn_stations.json`. The kernel does
    not learn a new tensor rank and the public API
    (`ValidationConfig`, `DatasetRef`) is unchanged.

12. **NaN handling: (A) propagate at the metric, available-case at the
    runner.** *Amended 2026-09-26 by ADR-0039; the original text of this
    decision is preserved below because its reasoning is what the
    amendment answers.* The final rule is the one in § Missing-data (NaN)
    policy: the streaming runner compacts each `(reference, comparison)`
    pair to its finite timesteps and requires `MIN_VALID_TIMESTEPS = 5`,
    while the pairwise metric functions still return `NaN` when handed a
    `NaN` so that no direct caller can obtain a bogus finite value. `tcol`
    keeps its own in-metric drop with `TCOL_MIN_SAMPLES = 4`. This is
    appended rather than inserted so that the existing `decision #N`
    cross-references in this spec and in
    `crates/rust-core/src/stream/mod.rs` keep pointing at the same
    decisions — the numbering is effectively append-only.
    - **Amendment rationale.** Option (B) below was rejected on the
    grounds that omit "silently changes what a pixel means" and that the
    yield problem "is better addressed by improving window / compositing
    coverage in `convert`". Two further runs falsified both halves.
    *First*, availability is not a property `convert` can supply: on
    satellite × ISMN the aligned axis is 77 593 rows (168 in-window)
    against 7 daily satellite values, so requiring complete coverage
    cannot be met by **any** station on **any** window, and extending the
    window makes it strictly worse. Compositing therefore cannot rescue
    the rule — it can only help the satellite × satellite case.
    *Second*, "what a pixel means" under available-case is not vague: the
    runner compacts **once** per pixel × comparison and hands the same
    pairs to the metric and its bootstrap CI, so every metric on a pixel
    is computed from an identical, well-defined observation set, and the
    finite counts agree up to the one legitimate exception — a
    correlation is `0/0` on a constant series while the deviation
    metrics are not (measured: 14 vs 17 of 56 stations).
    The measured effect is decisive: shape (c) produced 0 pixels from 874
    co-valid pairs, with the best-covered station holding 107 of 168 valid
    rows; available-case yields 14 of 56 SMAP stations and 24 of 56 FY-3B
    stations. The point about the *metric* diverging from scipy (old reason
    (ii)) is also now moot, because the divergence sits in the runner's
    pair selection rather than in the metric functions — they stay
    bit-exact to pytesmo/scipy on the pairs they are given.
    - **(B) "omit" — drop NaN pairs, then require ≥2 — was rejected at the
    time, and is what the amendment above now adopts** in the modified
    form of a runner-level compaction with a floor of 5 (ADR-0039). The
    original rejection reasons are preserved here for the record: (i) it
    silently changes what a pixel *means*; (ii) it contradicts scipy's
    `'propagate'` default for `spearmanr` / `kendalltau`; (iii) it would
    have to be applied to `pearson_r` / `bias` / `rmsd` / `ubrmsd` as
    well, moving every metric's values and finite count in one step; and
    (iv) the yield problem is better addressed by improving window /
    compositing coverage in `convert`. Reasons (i), (ii) and (iv) are
    answered in the amendment; reason (iii) is the one that held — which
    is why the compaction is applied once, centrally, at the runner, to
    all 13 metrics together rather than per metric.
    - **Per-metric NaN policies were rejected outright.** Letting each
      metric decide produced the defect this decision resolves: four
      metrics propagated, one dropped NaN pairs, and one did neither.
      This rejection stands unchanged under the amendment — the
      compaction is explicitly *not* per-metric.

12. **The dataset reader accepts `float32` and `float64` data arrays,
    and widens at the read boundary (rev per
    [ADR-0046](../docs/decisions/0046-convert-source-precision-and-rust-core-f32.md),
    accepted 2026-09-26).** `convert` writes uniform `float32` data
    arrays (`SPEC-convert.md` rev U #13), so the reader must accept
    them. `FromBytes` gains an `f32` impl; the read entry point
    dispatches on the array's declared dtype; the length guard is
    evaluated against the declared dtype's item size.

    **The `pub` surface does not change.** `api.rs` gains nothing and
    `DatasetStore` is internal, which is why this was a gate on the
    internal contract rather than an API break.

    **No metric value changes, and that is the load-bearing claim.**
    Every `binary32` is exactly representable as `binary64`, so the
    widening is exact rather than rounded. The pinned pytesmo
    comparisons, the per-metric reference targets, and every tolerance
    in § Acceptance criteria are unaffected. This decision is only
    credible because `tests/dtype_parity.rs` measures it — a `float32`
    and a `float64` fixture with identical values must produce
    bit-identical metrics. **Without that test the argument is an
    assumption, and the assumption is doing all the work.**

    **The old error was actively misleading and that is a second,
    independent reason for this revision.** The length guard reports a
    dtype mismatch as `"byte buffer too small: 6_434_124 < 12_868_248"`,
    which sends a reader to debug buffer sizing when the cause is a
    32-bit dtype. The error must name the expected dtype, the declared
    dtype, and the observed size. The rejection test pins the *absence*
    of the old message, so a regression fails rather than passing
    quietly.

    **Fixing the primitive, not the callers.** `read_full` and
    `read_pixel_column` both allocate `f64` buffers through the same
    `copy_bytes`, so the change belongs there. Per-caller dtype
    branches are a regression risk, not a convenience.

    **Fixtures stay `float64` and the reader accepts both.** Leaving
    the committed fixtures alone keeps the suite that pins the pytesmo
    numerics testing the path it already tests, with no rewrite in the
    same change that touches the reader. A `float32` fixture is added
    *alongside*, not instead. Switching the suite over wholesale would
    move two variables at once in a correctness-pinned core; if it
    proves cheap afterwards, that is a follow-on, not this change.

    **Flag arrays remain unread here.** This module reads no flag
    array and this decision does not add one. A bit pattern is not a
    number, and routing one through the `f64` path would reinterpret
    it.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-pyo3-bindings.md` — wraps `api::run`.
- `specs/SPEC-analysis-reader.md` — consumes the output zarr schema.
- `specs/SPEC-ref-tests.md` — pins metric equivalence.
- `specs/SPEC-dist.md` — packages this crate into wheels.

- `specs/SPEC-convert.md` rev D — supplies sparse-form land-pixel-only zarr; `land_pixel_id` in `DatasetStore` is populated from the convert output's `.q4r/land_mask.json` sidecar.
- `specs/SPEC-align.md` rev B — supplies pair-aligned zarr whose N axis is `N_land_pixels` (sparse); the grid-equality check now passes trivially because convert already regridded.
- `specs/SPEC-analysis-reader.md` rev per ADR-0031 — re-buckets ISMN results on `.q4r/ismn_stations.json` for per-pixel / per-network / per-depth aggregates.
- `specs/SPEC-preprocess.md` (new) — the kernel still consumes uniform `(T, N)`; preprocess transforms values only, not shape.
After this spec is approved, the next step is to author the specs
for the modules that depend on this one's contract — `pyo3-bindings`
next, since it directly consumes the `api.rs` surface, then
`convert` (to nail down the sidecar hint format and the
pre-aligned-time-axis contract), then `analysis-reader` and
`ref-tests`, then `dist`. Task-level breakdown for each module
follows its own spec approval.

## Changelog

- rev per ADR-0046 (2026-09-26, accepted): **the dataset reader accepts
  `float32` and `float64` data arrays**, widening `f32 → f64` at the
  read boundary so `convert` can write uniform `float32` data arrays
  (`SPEC-convert.md` rev U #13). Adds Resolved Decision #12 and §
  Data-array dtype acceptance; `FromBytes` gains an `f32` impl, the
  read entry point dispatches on the array's declared dtype, and the
  length guard is evaluated against the declared dtype's item size —
  which is precisely why a `float32` array used to fail, comparing an
  `n * 4` buffer against `n * 8`.

  **No metric value changes.** The widening is exact (`binary32` is
  exactly representable as `binary64`), so the pinned pytesmo
  comparisons and every tolerance are unaffected — a claim made
  testable by `tests/dtype_parity.rs`, which requires `float32` and
  `float64` fixtures with identical values to produce bit-identical
  metrics. **The `pub` surface is unchanged**: `api.rs` gains nothing
  and `DatasetStore` is internal.

  Also fixes an independent defect: a dtype mismatch was reported as
  `"byte buffer too small"`, which sends a reader to debug buffer
  sizing when the cause is a 32-bit dtype. The error must now name the
  expected dtype, the declared dtype, and the observed size, and the
  rejection test pins the absence of the old message.

  Committed fixtures stay `float64` and the reader accepts both; a
  `float32` fixture is added alongside rather than replacing the suite
  that pins the numerics, so this change does not move two variables at
  once in a correctness-pinned core.
- v1 (initial, OQ1=C, OQ2=B): initial approved spec.
- v2 (OQ3 revised): temporal matching moved out of `rust-core`
  into the `align` module; `rust-core` operates on pre-aligned
  `(T, N)` tensors and no longer owns window semantics.
- Task 17 (2025): the output writer now emits auxiliary
  coordinate arrays — `lat` (N,) f64, `lon` (N,) f64, `gpi` (N,)
  int64 — copied from the reference dataset store into the result
  zarr. This implements the cross-spec contract asserted by
  `specs/SPEC-analysis-reader.md` § Resolved Decisions OQ3 = A
  ("The result zarr already carries `lat` and `lon` 1-D arrays of
  length N_pixels; the reader attaches them as auxiliary
  coords"): the analysis-reader cannot attach aux coords unless
  the kernel writes them, so `RunOutputs` now carries
  `lat` / `lon` / `gpi` and `output::writer::write` emits them
  alongside the metric arrays. No metric semantics changed; the
  result schema gains three additive 1-D arrays (the ref-tests
  schema-compatibility exact-set assertion was updated in the
  same change).
- rev per ADR-0031: Per-pixel iteration is over `N_land_pixels` for
  sparse-form datasets (the v1 default after `convert` rev D).
  `DatasetStore` gains optional `land_pixel_id: Vec<i64>` (default
  empty, internal only). Uniform `(T, N)` shape across all
  comparisons; ISMN is flat 2-D, not multi-dimensional. The kernel
  does not branch on dataset form. The public API (`ValidationConfig`,
  `DatasetRef`, `MetricSpec`) is unchanged. The per-pixel-batch
  streaming model (decision #4) and the metric catalog
  (`specs/SCHEMA.md` / ADR-0029) are unchanged.
- Task 72 (2026-09-26): **the pairwise runner is now available-case with
  `MIN_VALID_TIMESTEPS = 5`** (ADR-0039), amending Resolved Decision #12.
  Propagate demanded that both products be observed at *every* timestep,
  which the satellite × ISMN shape cannot satisfy by construction:
  `align` keeps the whole reference axis (77 593 rows, 168 in-window)
  while the satellite supplies 7 daily values and ISMN reports hourly, so
  no station on any window qualifies — the best-covered station held 84
  of 168 rows and the run produced 0 pixels from 874 co-valid pairs. The
  shape now yields 14 of 56 SMAP stations and 24 of 56 FY-3B stations. The
  compaction is applied **once per pixel × comparison** in the streaming
  runner, before the metric is dispatched, and the same compacted pair is
  reused for the bootstrap CI, so every metric on a pixel shares one
  observation set and their finite counts are equal by construction.
  Deliberately *not* implemented inside the metric functions: doing it
  there would diverge all 10 pytesmo-target metrics from pytesmo on
  NaN-bearing input and require 10 new per-metric references for a
  divergence that is about pair selection, not metric semantics. The
  metric functions keep their propagate guards as a defensive contract.
  No pinned reference value moves — every ref-test fixture is complete,
  where the two rules coincide. Yield on the satellite × satellite window
  rises from 42 430 pixels with any metric (and 0 fully scorable) to
  543 623 (4 043 fully scorable) — measured, not projected. The stability family is explicitly
  **not** covered and is left un-audited under this policy.
- Task 108 (2026-09-30): **`tcol` no longer emits a negative `snr` or a
  negative `err_std`; both become NaN.** Found on a real run
  (ISMN × SMAP × FY-3B, 2017-07-01..09-30): `tcol_err_std` reached
  **−0.166** and `tcol_snr` reached **−33.0**. Neither is
  physically meaningful, and widening the window 6.6× (14 → 92 days)
  did not move them, so it is a well-posedness problem rather than a
  sample-size one.

  The two causes are distinct and both are silent:

  1. **`err_std` is clamped, but `err_std_scaled` is not.**
     `err_std = sqrt(max(err_var, 0))` is already non-negative, but
     the emitted value is `err_std * beta` (ADR-0030), and `beta` is
     the unchecked OLS slope `cov[ref][partner] / cov[i][partner]`.
     A **negative `beta`** — an anti-correlated relationship between
     two products of the same variable — makes `err_std * beta`
     negative while every input to the estimate is finite. On the run
     above `beta[1]` reached **−24.68**, and 9 of 27 scorable pixels
     had `err_std` exactly 0.
  2. **`snr` is negative when the error variance fraction exceeds 1.**
     `snr[i] = 10·log10(1/|ratio − 1|)` goes negative whenever
     `|ratio − 1| > 1`, i.e. when the estimated *error* is larger than
     the whole *signal*. That is not a large SNR; it is the statement
     that **no valid three-way decomposition exists** for this triple
     at this pixel — the necessary correlation inequalities are
     violated, which happens readily when two products are very highly
     correlated over a short window.

  **Resolution: (A) — reject the not-well-posed per-dataset value to
  NaN.** A negative SNR and a negative scaled error standard deviation
  are both unpublishable, and Resolved Decision #12 already sets the
  precedent for the pairwise family: a metric must not hand a caller a
  bogus finite value. The rejection is **per dataset, not per pixel**,
  so a pixel where one member of the triple is degenerate still
  reports the other two — that is why the run above keeps 27 scorable
  stations while the bad values disappear.

  This is a **divergence from pytesmo**, which returns the arithmetic
  result unchanged. It is recorded here and in `specs/SCHEMA.md` in the
  same way ADR-0038 recorded the NaN-handling divergence, and the
  per-metric reference in
  `crates/ref-tests/references/next_qa4raster_refs/tcol.py` implements
  the same rule (ADR-0029 requires the two to agree).

  **Unchanged:** the `+inf` SNR branch for a genuinely *answered*
  degenerate input (identical or constant series) is pytesmo's
  documented 0/0 contract and stays. The public API (`ValidationConfig`,
  `DatasetRef`, `MetricSpec`, `run`) is unchanged; only metric *values*
  on not-well-posed input move, from unphysical to NaN.

  **Also open in this task:** `beta[0] == 1.0` exactly for every pixel
  is consistent with a convention that pins the reference's scale, and
  is now confirmed as such rather than assumed.
- Task 70 (2026-09-26): **`tcol` drops NaN triples and requires a
  minimum sample (`TCOL_MIN_SAMPLES = 4`).** Task 68's propagate policy
  was applied to `tcol` for uniformity and made it return NaN for every
  pixel on the real 2017-01-01..07 window: propagate demands that all
  three satellites be valid at all 7 timesteps, and the measured
  per-pixel triple co-valid count tops out at 6, so the yield was exactly
  zero. `tcol` is a covariance estimator, so omitting incomplete
  timesteps is its natural reading and the only one that produces output
  on sparse data. The floor of 4 is the minimum for a full-rank 3×3
  sample covariance with `ddof = 1` (rank `≤ m − 1`). This diverges from
  pytesmo, whose `tcol` propagates NaN via `np.cov`; the divergence is
  recorded in `specs/SCHEMA.md` and ADR-0038, and the per-metric
  simpler-Python reference in
  `crates/ref-tests/references/next_qa4raster_refs/tcol.py` implements the
  same rule. Note the `+inf` SNR branch for a genuinely *answered*
  degenerate input (constant series) is unchanged — that is pytesmo's
  documented 0/0 contract, not a NaN case.
- Task 68 (2026-09-26): **NaN policy pinned to "propagate" and a
  `spearman_r` correctness defect fixed.** § Missing-data (NaN) policy is
  new and Resolved Decision #12 records it (appended, not inserted, so
  existing `decision #N` references stay valid): every pairwise metric
  returns `NaN` if any element of either operand is NaN, and the guard
  runs *before* any ranking. Previously no policy was stated and the
  kernel was incoherent — `pearson_r` / `bias` / `rmsd` / `ubrmsd`
  propagated, `kendall_tau` explicitly dropped NaN pairs, and
  `spearman_r` did neither: `ranks()` detected ties with `==`, so each
  NaN became its own singleton rank group and an all-NaN column ranked to
  `[1, 2, …, n]` on both sides, making `pearson_r` on the ranks return
  exactly `1.0`. On the first real satellite × satellite run
  (`nsmc` × `fy3c`, 2017-01-01..07) that produced a spurious finite
  `spearman_r` for 1 604 274 of 1 608 531 pixels — 99.7 % — including
  287 409 all-NaN pixels reporting `1.0`. Changes:
  `pairwise::spearman_r` (and every other pairwise entry point) takes the
  shared propagate guard; `stats::kendall_tau`'s NaN-dropping filter is
  removed, since "scipy's default is `nan_policy='omit'`" was factually
  wrong — scipy defaults to `'propagate'` for both `spearmanr` and
  `kendalltau` (verified against scipy 1.17.1), so dropping NaNs was
  itself the divergence. The public API (`ValidationConfig`,
  `DatasetRef`, `MetricSpec`, `run`) is unchanged; only metric *values*
  on NaN-bearing input move, and the ref-test fixtures contain no NaN, so
  no existing pinned value changed.
- Task 69 (2026-09-26): `ok_pixels` / `error_pixels` documented
  accurately and the missing health signal added. The two fields are a
  **partition of `n_pixels`** — `ok` = "produced finite values for every
  requested metric", `error` = "not ok" — and the implementation was
  already consistent with that; the *documentation* was not. It claimed
  `error_pixels` counted pixels that "hit at least one
  `CoreError::Numerical`", but that variant is never constructed anywhere
  in the kernel, so the stated and actual meanings disagreed. On real
  gappy data `ok_pixels` is legitimately 0 (a pixel must be complete for
  *all* metrics and *all* comparisons) and `error_pixels` legitimately
  all of them, so `.q4r/run.json` for the satellite × satellite run read
  `ok_pixels: 0, error_pixels: 1608531` while 41 232 pixels held
  `pearson_r` / `rmsd` / `ubrmsd` values correct to 1e-16 — a successful
  run indistinguishable from a broken one, which is the defect this task
  resolves. Changes: `RunOutputs` gains
  `n_pixels_with_any_metric` (pixels where at least one requested metric
  came back finite), emitted as an additive field in `.q4r/run.json`;
  the `RunSummary` doc comments and `SPEC-pyo3-bindings.md`'s
  `CoreError::Numerical` row are corrected to describe the partition.
  `RunSummary` itself — the pyo3 surface — is **unchanged**, so no
  consumer breaks and the pinned `ok_pixels + error_pixels == n_pixels`
  invariant still holds.
- Task 43 (2025): `serde_json = "1.0"` added as a direct dependency
  (see § Tech Stack) to parse the `.q4r/land_mask.json` sidecar; it
  was already a transitive dep in `Cargo.lock`, so no new crate
  enters the build.
- Task 43 (2025): the dataset reader now populates
  `DatasetStore.land_pixel_id` from the input zarr's
  `.q4r/land_mask.json` sidecar — absent ⇒ empty `Vec` (legacy
  dense form, not an error), present but unparseable / missing
  `land_pixel_ids` / wrong element type / length ≠ N ⇒
  `CoreError::ZarrRead`. The result-store writer (per ADR-0027)
  emits the `land_pixel_id` full-grid values as the auxiliary
  `gpi` array when the sidecar is present; `lat` / `lon` stay the
  per-sparse-pixel coordinates of the same N entries (they are
  already the land pixels' own coordinates and the sidecar carries
  no full-grid lat/lon to expand them from). The public API
  (`ValidationConfig`, `DatasetRef`, `MetricSpec`, `run`) is
  unchanged and the kernel still does not branch on dataset form
  (decision #10).
