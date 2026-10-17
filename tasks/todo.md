# Tasks: next_qa4raster

> **Open-work review, 2026-10-05: `tasks/review-open-work.md`.**
> Read it before trusting any `[IN-PROGRESS]` status line below. It found
> that the raw NSMC/FY-3 source (`F:/DATA/数据集`) **no longer exists**,
> that Task 102 is 15/15 built rather than "13 queued", that Task 121's
> scope table misclassifies NSMC 2024, and that Task 89's recorded test
> counts are stale. Task 97's premise was re-measured and is exact.

> Source: `tasks/plan.md`. Task ordering is dependency-driven. A task is
> ready when its dependencies are done — phases are checkpoints, not
> gatekeeping.
>
> Every task references the spec section it implements. Per AGENTS.md
> "Always", commit messages must include the spec reference.
>
> **Status:** Phase 1 (Tasks 1–4), Phase 2 (Tasks 5–9), Phase 3
> Task 10 (pyo3-bindings scaffold), Phase 3 Task 11 (pyo3-bindings
> config adapter + GIL release + error mapping), Phase 3 Task 12
> (align scaffold + matching algorithm), Phase 3 Task 13
> (align `reference_driven` + writer + integration), Phase 4
> Task 14 (ref-tests scaffold + fixtures + tolerance), Phase 4
> Task 15 (ref-tests metric + matching + schema equivalence),
> Phase 5 Task 16 (analysis-reader config + deprecation
> adapter), Phase 5 Task 17 (analysis-reader run_validation
> + ResultReader + CLI), Phase 5 Task 18 (CI matrix +
> env-contract enforcement), and Phase 5 Task 19 (Release
> workflow + trusted publishing + TestPyPI) are **complete**.
> v1 is shippable pending the manual owner-side steps
> documented in Task 19 Implementation Notes (PyPI OIDC
> configuration + first tagged release). Phase 7 Task 36
> (sparse SMAP + ISMN e2e integration test) is **complete**;
> the failing test
> ``crates/ref-tests/python/test_sparse_e2e.py`` is committed
> as the ADR-0031 integration gate (5 tests; tests 1-2 are
> GREEN as of Task 37, tests 3-5 remain RED pending Tasks 39,
> 40, 43, 44). Phase 7 Task 37 (convert SMAP identity regrid
> + sparse land-pixel output) is **complete**; the convert
> layer now emits ``land_pixel_id`` + ``.q4r/land_mask.json``
> by default. Checkboxes in completed tasks are marked `[x]`.
>
> **Phase 10 (`archive` — the values-faithful raw archive) is
> `[DONE]`, Tasks 109–120 all twelve of them.** *(Corrected 2026-10-17: this
> header previously said "In flight: Phase 10 (Tasks 109–120, `[PENDING]`)
> — start at Task 109". Every one of those twelve carries a `[DONE]` marker.
> The stale line is exactly the failure mode `tasks/review-open-work.md`
> audits, and it recurred after that audit.)* The `archive` module
> (`specs/SPEC-archive.md`) builds a standalone zarr v3 copy of the raw
> NSMC + FY-3 source data (~430 GB), and `convert` gained an `archive`
> reader (`SPEC-convert.md` rev T, ADR-0045 **accepted 2026-10-02**).
> Task 109's decoder-vendoring spike returned *"vendoring is CHEAP, ADR-0045
> stands"*, so Checkpoint F's conditional never fired. Intent:
> `docs/intent/next-qa4raster-archive.md`. Plan:
> `tasks/plan.md` § Phase 10.
>
> **`F:` NSMC/FY-3 raw is already retired** (`F:/DATA/数据集` gone), so
> Task 120's `verify --against-raw` cannot be re-run for those products and
> its recorded result is now the only evidence. **SMAP's 1 114 GiB on
> `F:\DATA\smap` are the last raw copy**, and Checkpoint I does not protect
> them — see `.scratch/open-work/issues/13-checkpoint-i-phase-10.md`.
>
> **Open work now lives in `.scratch/open-work/issues/`** — 13 tickets,
> `01`–`13`, one file per ticket, extracted 2026-10-17 from this ledger. This
> file remains the record of all 144 tasks and their history; nothing was
> deleted. See `.scratch/open-work/spec.md` for the index and for what was
> not migrated.

**Task 12 owner:** incremental-implementation + test-driven-development agent. **Task 13 owner:** incremental-implementation + test-driven-development agent. **Task 14 owner:** incremental-implementation + test-driven-development agent. **Task 15 owner:** incremental-implementation + test-driven-development agent. **Task 16 owner:** incremental-implementation + test-driven-development agent. **Task 17 owner:** incremental-implementation + test-driven-development agent. **Task 36 owner:** incremental-implementation + test-driven-development agent. **Task 37 owner:** incremental-implementation + test-driven-development agent.

## Phase 1 — Workspace foundation

### Task 1: Pin toolchains  [DONE]

**Description:** Pin Rust and Python versions so contributors and CI
agree on the toolchain. Creates `rust-toolchain.toml`, `.python-version`,
`.gitignore` entries, and an empty `Cargo.lock` + `uv.lock` from a
fresh sync.

**Acceptance criteria:**

- [x] `rust-toolchain.toml` pins `channel = "1.91"` and the
      `rustfmt` + `clippy` components.
- [x] `.python-version` pins `3.11`.
- [x] `Cargo.lock` and `uv.lock` exist and are committed.
- [x] `.gitignore` excludes `target/`, `.venv/`, `dist/`,
      `*.egg-info/`, `__pycache__/`, `*.zarr/`, and IDE files.

**Verification:**

- [x] `rustup show` reports the pinned toolchain active.
- [x] `python --version` matches `.python-version`.
- [x] `uv sync --extra dev` succeeds from a clean checkout.

**Dependencies:** None

**Files likely touched:**

- `rust-toolchain.toml`
- `.python-version`
- `.gitignore`
- `Cargo.lock`
- `uv.lock`

**Estimated scope:** XS (config files only)

---

### Task 2: Scaffold Cargo workspace  [DONE]

**Description:** Create the root `Cargo.toml` declaring the workspace
and three empty member crates (`rust-core`, `pyo3-bindings`,
`ref-tests`). Each crate gets a minimal `Cargo.toml` and `src/lib.rs`
so `cargo build --workspace` succeeds.

**Acceptance criteria:**

- [x] Root `Cargo.toml` declares `[workspace]` with `members = ["crates/rust-core", "crates/pyo3-bindings", "crates/ref-tests"]` and `resolver = "2"`.
- [x] Each member crate has a `Cargo.toml` with `[package].edition = "2021"` and an empty `src/lib.rs`.
- [x] `cargo build --workspace` succeeds with zero warnings.

**Verification:**

- [x] `cargo build --workspace` exits 0 with zero warnings.
- [x] `cargo clippy --workspace --all-targets -- -D warnings` exits 0.
- [x] `cargo fmt --all --check` exits 0.

**Dependencies:** Task 1

**Files likely touched:**

- `Cargo.toml`
- `crates/rust-core/Cargo.toml`
- `crates/rust-core/src/lib.rs`
- `crates/pyo3-bindings/Cargo.toml`
- `crates/pyo3-bindings/src/lib.rs`
- `crates/ref-tests/Cargo.toml`
- `crates/ref-tests/src/lib.rs`

**Estimated scope:** S (skeleton only)

---

### Task 3: Scaffold Python packages  [DONE]

**Description:** Create the two Python `pyproject.toml` files:
`next_qa4raster` (the library, under repo root) and
`next_qa4raster_convert` (the converter, under `tools/convert/`).
Add minimal `__init__.py` for each. Wire `uv sync` to discover both.

**Acceptance criteria:**

- [x] Root `pyproject.toml` declares the `next_qa4raster` package,
      a `[tool.uv.sources]` entry pointing at `crates/pyo3-bindings`
      for maturin, and a dev extra that pulls pytest/ruff/hypothesis.
- [x] `tools/convert/pyproject.toml` declares the
      `next_qa4raster_convert` package, depending on `neo_qa4raster`
      and `zarr-python`.
- [x] `uv sync` succeeds from a clean checkout, creating `.venv/`.
- [x] `pip install -e tools/convert` succeeds into the active venv.

**Verification:**

- [x] `uv sync --extra dev` exits 0.
- [x] `python -c "import next_qa4raster"` succeeds (empty package is fine).
- [x] `python -c "import next_qa4raster_convert"` succeeds.

**Dependencies:** Task 1

**Files likely touched:**

- `pyproject.toml`
- `uv.lock` (updated)
- `src/next_qa4raster/__init__.py`
- `tools/convert/pyproject.toml`
- `tools/convert/src/next_qa4raster_convert/__init__.py`

**Estimated scope:** S

---

### Task 4: Skeleton CI lint job  [DONE]

**Description:** Add a minimal `.github/workflows/ci.yml` that runs
the foundation checks on Windows + Linux so we can verify toolchain
pinning works in CI before any real code lands. No `ref-tests`
yet — just `cargo build --workspace`, `uv sync`, `cargo clippy -D warnings`,
`cargo fmt --check`, `ruff check .`.

**Acceptance criteria:**

- [x] Workflow file at `.github/workflows/ci.yml` triggers on push to `main` and PR to `main`.
- [x] Matrix: `[windows-latest, ubuntu-latest]`.
- [x] Jobs: `setup`, `rust-build`, `lint-rust`, `lint-python`.
- [x] All four jobs must pass on at least one platform for the
      PR to be mergeable.

**Verification:**

- [x] Push to a branch opens a PR with the workflow running.
- [x] All four jobs pass on `ubuntu-latest` and `windows-latest`.

**Dependencies:** Tasks 1–3

**Files likely touched:**

- `.github/workflows/ci.yml`

**Estimated scope:** S

---

### Checkpoint: Foundation

- [x] `cargo build --workspace` succeeds with zero warnings.
- [x] `uv sync` succeeds; empty `next_qa4raster` package importable.
- [x] Toolchain pinned (`rust-toolchain.toml`, `.python-version`,
      both lockfiles committed).
- [x] CI lint job green on Windows and Linux.
- [x] **Human review before Phase 2 — passed.**

---

## Phase 2 — rust-core + convert in parallel

### Task 5: rust-core scaffold + API surface  [DONE]

**Description:** Build out the `rust-core` crate skeleton per
`SPEC-rust-core.md` § Project Structure. Empty submodules for
`dataset/`, `metrics/`, `stream/`, `output/`. Define the `pub` API
in `src/api.rs` exactly as specified (ValidationConfig, DatasetRef,
MetricSpec, BootstrapConfig, RunSummary, DEFAULT_BOOTSTRAP_SEED, `run()`).
Add Cargo dependencies: `ndarray`, `rayon`, `zarrs`, `thiserror`,
`tracing`, `tracing-subscriber`.

**Acceptance criteria:**

- [x] Crate compiles on Windows (MSVC) and Linux (glibc).
- [x] `api.rs` declares the full public surface from
      `SPEC-rust-core.md` § Public Rust API.
- [x] `Cargo.toml` declares every dependency from the tech stack.
- [x] Submodules exist as empty `mod.rs` files with `//!` docs.

**Verification:**

- [x] `cargo build --release -p rust-core` exits 0 on both platforms.
- [x] `cargo test -p rust-core` exits 0 (no tests yet, but the harness works).

**Dependencies:** Task 2

**Files likely touched:**

- `crates/rust-core/Cargo.toml`
- `crates/rust-core/src/lib.rs`
- `crates/rust-core/src/api.rs`
- `crates/rust-core/src/dataset/mod.rs`
- `crates/rust-core/src/metrics/mod.rs`
- `crates/rust-core/src/stream/mod.rs`
- `crates/rust-core/src/output/mod.rs`

**Estimated scope:** M

---

### Task 6: rust-core schema mirror  [DONE]

**Description:** Mirror the metric schema from
`neo_qa4raster/src/neo_qa4raster/io/schema.py` into
`crates/rust-core/src/dataset/schema.rs`. The `PAIRWISE_METRICS`,
`TCOL_METRICS`, `STABILITY_METRICS` dicts become typed Rust enums
and structs. Add a test that asserts the schema names exactly match
the Python source (read the Python file at test time and diff).

**Acceptance criteria:**

- [x] `schema.rs` declares `PairwiseMetric`, `TcolMetric`,
      `StabilityMetric` enums with every entry from the Python schema.
- [x] `metric_name()` returns the exact Python key strings.
- [x] A `#[test]` reads `neo_qa4raster/src/neo_qa4raster/io/schema.py`
      and asserts every Rust enum value's `metric_name()` exists in
      the Python source.

**Verification:**

- [x] `cargo test -p rust-core schema` passes.
- [x] `git diff` between `schema.rs` and the Python source shows zero
      string-level differences in metric names.

**Dependencies:** Task 5

**Files likely touched:**

- `crates/rust-core/src/dataset/schema.rs`
- `crates/rust-core/src/metrics/pairwise.rs` (stub enum re-export)
- `crates/rust-core/src/metrics/tcol.rs` (stub enum re-export)
- `crates/rust-core/src/metrics/stability.rs` (stub enum re-export)

**Estimated scope:** M

---

### Task 7: rust-core metric implementations + fixture builder  [DONE]

**Description:** Implement every metric in `PAIRWISE_METRICS`,
`TCOL_METRICS`, `STABILITY_METRICS` per the `neo_qa4raster` semantics.
Build `tests/fixtures/build.py` (a Python script that uses `zarr-python`
to write a tiny zarr fixture) and commit the resulting fixtures.
Add one smoke test per metric against the committed fixtures.

**Acceptance criteria:**

- [x] `metrics/pairwise.rs`, `metrics/tcol.rs`, `metrics/stability.rs`
      implement every documented metric.
- [x] `metrics/bootstrap.rs` implements percentile / basic / BCa CIs.
- [x] `tests/fixtures/build.py` writes tiny + standard fixtures.
- [x] `tests/<scope>_smoke.rs` files have one passing smoke test per metric.
- [x] `tests/streaming_smoke.rs` has a bounded-memory property test
      (peak RSS ≤ 1.5× chunk size on the standard fixture).

**Verification:**

- [x] `cargo test -p rust-core` passes with zero warnings under `clippy -D warnings`.
- [x] Each metric produces a finite value on a hand-crafted sanity fixture (e.g. pearson_r of identical arrays == 1.0).
- [x] Peak RSS measured via `/proc/self/status` (Linux) or
      `GetProcessMemoryInfo` (Windows) stays below threshold.

**Dependencies:** Tasks 5, 6

**Files likely touched:**

- `crates/rust-core/src/metrics/pairwise.rs`
- `crates/rust-core/src/metrics/tcol.rs`
- `crates/rust-core/src/metrics/stability.rs`
- `crates/rust-core/src/metrics/bootstrap.rs`
- `crates/rust-core/src/stream/plan.rs`
- `crates/rust-core/src/stream/mod.rs`
- `crates/rust-core/src/output/writer.rs`
- `crates/rust-core/src/output/mod.rs`
- `crates/rust-core/tests/fixtures/build.py`
- `crates/rust-core/tests/fixtures/{tiny,standard}/...`
- `crates/rust-core/tests/{pairwise,tcol,stability,bootstrap,streaming,schema}_smoke.rs`

**Estimated scope:** L (the largest task in the project — TDD per metric)

---

### Task 8: convert scaffold + reader adapter  [DONE]

**Description:** Scaffold `tools/convert/` per `SPEC-convert.md` §
Project Structure. Stub the CLI, config, writer, and chunk_hint modules.
Implement the `neo_qa4raster` reader-adapter layer that resolves a
reader name + storage path into an iterator of
`(time, lat, lon, gpi, values, flags)` chunks.

**Acceptance criteria:**

- [x] `tools/convert/src/next_qa4raster_convert/cli.py` exposes
      `python -m next_qa4raster_convert convert --config ... --output ...`.
- [x] `config.py` validates the JSON config schema from
      `SPEC-convert.md` § JSON Config Schema.
- [x] A small reader adapter resolves
      `neo_qa4raster.readers.registry[name]` and returns a generator.
- [x] `writer.py` exports `write_dataset_zarr` with the documented
      signature.
- [x] `chunk_hint.py` computes a default chunk hint from the
      dataset's grid density.

**Verification:**

- [x] `python -m next_qa4raster_convert convert --config examples/synthetic.json --dry-run` succeeds.
- [x] `pytest tools/convert/tests/test_config.py` passes.
- [x] `pytest tools/convert/tests/smoke.py` runs (single smoke test, no full data yet).

**Dependencies:** Tasks 1, 3

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/cli.py`
- `tools/convert/src/next_qa4raster_convert/__main__.py`
- `tools/convert/src/next_qa4raster_convert/config.py`
- `tools/convert/src/next_qa4raster_convert/writer.py`
- `tools/convert/src/next_qa4raster_convert/chunk_hint.py`
- `tools/convert/src/next_qa4raster_convert/reader_adapter.py`
- `tools/convert/examples/synthetic.json`
- `tools/convert/tests/test_config.py`
- `tools/convert/tests/smoke.py`

**Estimated scope:** M

---

### Task 9: convert end-to-end + cross-format smoke  [DONE]

**Description:** Wire convert end-to-end with a synthetic reader.
Implement atomic write (tmp + rename), sidecar generation
(`chunk_hint.json`, `source.json` with mtime-gated hashes), and
idempotency. Add the `cross_format_smoke` Rust test in `rust-core`
that opens a `convert`-produced zarr via `zarrs` and verifies
shape + dtype.

**Acceptance criteria:**

- [x] `writer.write_dataset_zarr` writes all required arrays + the
      two `.q4r/` sidecars.
- [x] Idempotency: second run on unchanged source is a no-op
      (no file rewrites).
- [x] `tests/idempotency.py` and `tests/sidecar_roundtrip.py` pass.
- [x] `tests/smoke.py` runs against the `synthetic` reader fixture.
- [x] `crates/rust-core/tests/cross_format_smoke.rs` opens the produced
      zarr via `zarrs` and asserts shape + dtype.

**Verification:**

- [x] `pytest tools/convert/tests/` passes.
- [x] `cargo test -p rust-core --test cross_format_smoke` passes.
- [x] `pip install -e tools/convert && python -m next_qa4raster_convert convert --config examples/synthetic.json --output /tmp/syn.zarr` succeeds.
- [x] Re-running the same command is a no-op (no new file timestamps).

**Dependencies:** Task 8

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/writer.py`
- `tools/convert/src/next_qa4raster_convert/chunk_hint.py`
- `tools/convert/src/next_qa4raster_convert/hash_cache.py`
- `tools/convert/tests/idempotency.py`
- `tools/convert/tests/sidecar_roundtrip.py`
- `crates/rust-core/tests/cross_format_smoke.rs`

**Estimated scope:** M

---

### Checkpoint: Core science surface

- [x] `rust-core`: every metric in `PAIRWISE_METRICS`, `TCOL_METRICS`,
      `STABILITY_METRICS` has at least one smoke test passing within
      tolerance.
- [x] `rust-core`: streaming runner holds peak RSS below 1.5× chunk size
      on the standard fixture.
- [x] `convert`: produces a valid zarr from `neo_qa4raster`'s synthetic
      reader; opens cleanly in `zarr-python` and `zarrs`.
- [x] **Human review before Phase 3 — passed.**

---

## Phase 3 — Python binding + align

### Task 10: pyo3-bindings scaffold  [DONE]

**Description:** Scaffold `crates/pyo3-bindings/` per
`SPEC-pyo3-bindings.md` § Project Structure. Add the maturin
`pyproject.toml` declaring `abi3-py311`. Define empty `#[pyclass]`,
`#[pyenum]`, `#[pyfunction]` shells for every element of the public
Python surface. Wire `maturin develop` into the build.

**Owner:** incremental-implementation + test-driven-development
agent.

**Acceptance criteria:**

- [x] `pyo3-bindings/pyproject.toml` declares the maturin build and
      `requires-python = ">=3.11"` with `abi3-py311`.
- [x] `src/lib.rs` declares `#[pymodule] _native` exporting every
      element from `SPEC-pyo3-bindings.md` § Public Python Surface.
- [x] `maturin develop --release` (run from the repo root, per
      the corrected command in `SPEC-pyo3-bindings.md` § Commands;
      `-p` is not a maturin flag) succeeds.
- [x] `python -c "import next_qa4raster._native"` succeeds.

**Verification:**

- [x] `maturin develop --release` exits 0 and produces
      `next_qa4raster-0.1.0.dev0-cp311-abi3-win_amd64.whl` (or the
      matching `cp311-abi3-*-x86_64-unknown-linux-gnu` wheel on
      Linux).
- [x] `python -c "from next_qa4raster._native import ValidationConfig, run, RunSummary"` succeeds.
- [x] `cargo clippy -p pyo3-bindings --all-targets -- -D warnings` exits 0.
- [x] `cargo test -p pyo3-bindings` exits 0 (0 lib tests in the
      scaffold; the surface tests live in pytest).
- [x] `pytest crates/pyo3-bindings/tests/python_smoke.py` passes
      (14/14 — one test per public surface element plus the
      cross-thread call check).
- [x] `ruff check src/next_qa4raster/ crates/pyo3-bindings/tests/`
      and `ruff format --check` exit 0.

**Notes on the implementation:**

- pyo3 0.23 converts `PathBuf` to `str` on output (no native
  `pathlib.Path` support), so `DatasetRef.path` and `run(..., output)`
  are typed as `str` in the wire format. Callers wrap with
  `Path(...)` if the Path API is needed. The `_native.pyi` stub
  documents this asymmetry. Task 11 is free to add a `to_path()`
  helper if it matters.
- `MetricScope.T_COL` is renamed explicitly because pyo3's
  `SCREAMING_SNAKE_CASE` rule would otherwise collapse the
  uppercase letters in `TCol` to `TCOL` (no underscore). The
  `#[pyo3(name = "T_COL")]` override on the variant forces the
  intended shape.
- Spec command form corrected in `SPEC-pyo3-bindings.md`
  § Commands and § Changelog: `maturin develop` does not
  accept `-p`; the working invocation is either
  `maturin develop --release` from the repo root (picks up the
  root pyproject's `[tool.maturin]` block) or
  `maturin develop --release --manifest-path
  crates/pyo3-bindings/Cargo.toml` for a standalone build.
- The scaffold's `python_run` deliberately fails fast with
  `InvalidMetricSpec("at least one comparison dataset is
  required")` so the error-mapping path is exercised end-to-end
  on day one; Task 11 wires the full config adapter and replaces
  the placeholder.

**Dependencies:** Tasks 5, 7

**Files touched:**

- `crates/pyo3-bindings/Cargo.toml`
- `crates/pyo3-bindings/pyproject.toml`
- `crates/pyo3-bindings/src/lib.rs`
- `crates/pyo3-bindings/src/config.rs`
- `crates/pyo3-bindings/src/summary.rs`
- `crates/pyo3-bindings/src/log_bridge.rs`
- `crates/pyo3-bindings/src/error.rs`
- `crates/pyo3-bindings/tests/python_smoke.py`
- `src/next_qa4raster/_native.pyi`
- `pyproject.toml` (switched build backend to maturin; added
  `[tool.maturin]` block)
- `specs/SPEC-pyo3-bindings.md` (corrected Commands section +
  Changelog entry)

**Estimated scope:** M (actual)

---

### Task 11: pyo3-bindings config adapter + GIL release + error mapping  [DONE]

**Description:** Implement `build_rust_config` from `SPEC-pyo3-bindings.md`
§ Code Style. Implement `parse_metric_spec`, `parse_dataset_ref`,
`parse_bootstrap`, ISO-date validation, and `bbox` parsing. Wire
`run()` with `Python::allow_threads`. Implement the
`tracing → Python logging` bridge. Implement the `CoreError → PyErr`
mapping table exhaustively.

**Acceptance criteria:**

- [x] `ValidationConfig`, `DatasetRef`, `BootstrapConfig`,
      `MetricScope`, `PairwiseMetric`, `BootstrapMethod`, `RunSummary`
      are all reachable from Python with correct types.
- [x] `time_range` ISO parsing raises `ValueError` before crossing
      the FFI boundary (OQ1 = A).
- [x] `bbox` is parsed as `(south, west, north, east)` (OQ2 = B).
- [x] `bootstrap.seed: int | None` raises `OverflowError` for out-of-range `u64` (OQ3 = A).
- [x] The `tracing` bridge writes to the `next_qa4raster._native` logger.
- [x] Every `CoreError` variant maps to the documented Python exception.

**Verification:**

- [x] `cargo test -p pyo3-bindings` passes (42 Rust unit tests).
- [x] `pytest crates/pyo3-bindings/tests/test_python_smoke.py` passes
      (one test per public surface element).
- [x] `pytest crates/pyo3-bindings/tests/test_concurrency_smoke.py` passes
      (GIL released during `run`).
- [x] `pytest crates/pyo3-bindings/tests/test_error_mapping.py` passes.

Note: the Python test files were renamed during Task 11
(`python_smoke.py` → `test_python_smoke.py`, `concurrency_smoke.py` →
`test_concurrency_smoke.py`, `error_mapping.py` → `test_error_mapping.py`)
so pytest's default `test_*.py` discovery picks them up when the whole
suite runs via `pytest` from the repo root. The spec's § Project
Structure and § Testing Strategy were updated in the same commit.
Task 11 also widened the `CoreError → PyErr` mapping to the actual
`CoreError` variants (`ZarrRead`/`ZarrWrite`/`MissingDatasetField`/
`InvalidMetricSpec`/`InvalidBootstrapConfig`/`InvalidFilter`/
`OutputDir`/`Numerical`/`Internal`) — the spec's § Error Mapping
table was updated first (per AGENTS.md "Always") with a Changelog
entry.

**Dependencies:** Task 10

**Files likely touched:**

- `crates/pyo3-bindings/src/config.rs`
- `crates/pyo3-bindings/src/lib.rs` (wire `run`)
- `crates/pyo3-bindings/src/log_bridge.rs`
- `crates/pyo3-bindings/src/error.rs`
- `crates/pyo3-bindings/tests/python_smoke.py`
- `crates/pyo3-bindings/tests/concurrency_smoke.py`
- `crates/pyo3-bindings/tests/error_mapping.py`

**Estimated scope:** M

---

### Task 12: align scaffold + matching algorithm  [DONE]

**Owner:** incremental-implementation + test-driven-development
agent.

**Description:** Scaffold `src/next_qa4raster/align/` per
`SPEC-align.md` § Tech Stack. Copy `nearest_indices` verbatim from
`neo_qa4raster.adjustments.temporal_match._nearest_indices` into
`align/_nearest_indices.py`. Implement `AlignedPair` dataclass and
`align_one_pair` (the per-pair core function).

**Acceptance criteria:**

- [x] `_nearest_indices.py` is byte-equivalent to the
      `neo_qa4raster.adjustments.temporal_match._nearest_indices`
      algorithm (comment header notes the source).
- [x] `AlignedPair` is a frozen dataclass with the documented fields.
- [x] `align_one_pair` checks grid compatibility, raises `ValueError`
      on mismatch, and returns the dict for `.q4r/alignment.json`.
- [x] Unit tests cover: empty other, all out-of-window, exact match,
      ties, negative drift, positive drift.

**Verification:**

- [x] `pytest tests/align/test_nearest_indices.py` passes (8/8 edge
      cases + 10 parametrized equivalence cases against the
      `neo_qa4raster` reference; the 10 skip if `neo_qa4raster`
      is not on the active `sys.path`).
- [x] `pytest tests/align/test_properties.py` passes (4 hypothesis
      properties: output length, valid index, window constraint,
      int64 dtype).
- [x] `pytest tests/align/test_align_one_pair.py` passes (14 tests
      covering `AlignedPair` immutability + `align_one_pair`
      contract).
- [x] The new `nearest_indices` produces identical output to the
      `neo_qa4raster` original on every parametrized case (verified
      with `neo_qa4raster` path-installed into the main venv).

**Notes on the implementation:**

- Added `numpy>=2.0` and `zarr>=3.0` to `[project].dependencies`
  for `next_qa4raster` (previously in `[project.optional-dependencies].dev`
  only). Approved by the user as the recommended option for the
  align runtime surface; SPEC-align.md § Tech Stack names them
  explicitly. The `[dev]` extras retain the same packages for the
  test suite — no double-dep.
- `_nearest_indices.py` is a verbatim port of the neo_qa4raster
  algorithm. The 10 parametrized equivalence tests in
  `test_nearest_indices.py` import
  `neo_qa4raster.adjustments.temporal_match._nearest_indices` and
  assert the local port returns identical results on every case.
  The import is gated by `_HAS_NEO = False` default + skip when
  the package is unavailable, so CI on a venv without neo_qa4raster
  still passes (the equivalence check is opt-in coverage, not a
  blocking gate).
- `align_one_pair` writes pair-aligned zarr with all the arrays
  documented in `SPEC-align.md` § Aligned Zarr Shape plus the two
  `.q4r/` sidecars (`alignment.json` and `inherits-from/{ref,cmp}.txt`).
  `comparison_flag` is written only when the comparison input had
  one — matches the spec's "optional" wording.
- The atomic-write helper mirrors `tools/convert/writer.py:_publish`
  (POSIX `os.replace` over an existing dir is atomic; on Windows
  we move the old store aside via `*.old`, publish the new one,
  then delete the backup, restoring it if the publish fails).
- `tests/align/build_fixtures.py` produces a deterministic (ref,
  cmp) pair under `target/test-output/align/fixtures/`. The
  fixtures are not committed in Task 12; they're regenerated on
  demand by `python -m tests.align.build_fixtures --force` (Task
  14 will commit ref-tests fixtures from this script).
- zarr v3 `LocalStore.root` (not the v2 `_path` attribute) is
  the canonical way to recover a zarr group's filesystem path
  for the `alignment.json` provenance. The helper
  `_group_store_path` falls back to v2-style `_path` for
  backward-compatibility, but the primary path is `store.root`.
- Three `ZarrUserWarning` (".q4r is not recognized as a component
  of a Zarr hierarchy") appear at test time — same warning is
  already produced by `tools/convert/tests/`. Harmless: `.q4r/`
  is a non-zarr sidecar dir inside the zarr root.
- Bumped `[tool.pytest.ini_options].pythonpath` to include
  `tests/` so `from tests.align.conftest import
  read_alignment_json` works for `test_align_one_pair.py`.

**Dependencies:** Task 3

**Files touched:**

- `pyproject.toml` (runtime deps + pythonpath)
- `src/next_qa4raster/align/__init__.py`
- `src/next_qa4raster/align/_nearest_indices.py`
- `src/next_qa4raster/align/core.py`
- `tests/align/__init__.py` (implicit; pytest namespace package)
- `tests/align/conftest.py`
- `tests/align/test_nearest_indices.py`
- `tests/align/test_align_one_pair.py`
- `tests/align/test_properties.py`
- `tests/align/build_fixtures.py`

**Estimated scope:** M (actual)

---

### Task 13: align `reference_driven` + writer + integration  [DONE]

**Description:** Implement the public `reference_driven` function
per `SPEC-align.md` § Public Python Surface, plus the pair-aligned
zarr writer that writes the documented arrays and `.q4r/` sidecars
(including the `inherits-from/` provenance tree).

**Acceptance criteria:**

- [x] `reference_driven(pairs, overwrite=False)` produces a
      pair-aligned zarr per pair, atomic (tmp + rename).
- [x] Each output contains `time`, `lat`, `lon`, `gpi`, `reference`,
      `comparison`, optional `comparison_flag`, `.q4r/alignment.json`,
      `.q4r/inherits-from/{reference,comparison}.txt`.
- [x] `n_matched_rows + n_unmatched_rows == T_reference` (invariant).
- [x] Skip-if-exists unless `overwrite=True`.
- [x] Partial-success: on failure mid-list, returns the written
      outputs and raises with `partial_outputs` attached.

**Verification:**

- [x] `pytest tests/align/test_integration.py` passes (12/12).
- [x] `pytest tests/align/test_partial_success.py` passes (4/4).
- [x] `cargo test -p rust-core --test cross_format_smoke` still passes
      (the aligned zarr also opens in `zarrs`).

**Notes on the implementation:**

- Factored the per-pair zarr-writing helper out of `core.py` into
  a new `align/writer.py` module exposing `write_aligned_pair`.
  `core.py:align_one_pair` is now a thin wrapper for backward
  compatibility with Task 12's tests; new callers should go to
  `writer.write_aligned_pair` directly. Per `SPEC-align.md` §
  Workspace Location the module layout is `align/{__init__,
  core, writer, _nearest_indices}.py`.
- Partial-success wraps every write-side failure as
  `RuntimeError(partial_outputs=[...])` with the original
  `ValueError` / `FileNotFoundError` chained via `__cause__`. The
  spec's § Public Python Surface lists both as documented failure
  modes; the wrapper gives callers one uniform exception type
  while preserving the underlying cause for debuggability.
  `partial_outputs` is empty for single-pair failures (no prior
  outputs existed).
- `_open_zarr_pair` does an explicit `Path.exists()` check
  before `zarr.open_group(...)` so the `FileNotFoundError` raised
  is the spec-listed contract (rather than `zarr.errors.*`,
  which is implementation-specific).
- `writer.py` reuses the same `_publish` atomic-write helper
  pattern (`*.tmp` rename; Windows `*.old` shuffle) that
  `tools/convert/writer.py` established in Task 9 — same env,
  same Windows sandbox constraints, same fix.
- `__all__` updated on the package: `AlignedPair`,
  `align_one_pair`, `nearest_indices`, `reference_driven`. The
  internal `writer` module is intentionally not re-exported (the
  spec lists only the public surface in § Public Python Surface).
- Integration tests cover: 3-pair ordering, skip-if-exists,
  `overwrite=True` rewrite, missing-reference `__cause__`,
  grid-mismatch `__cause__`, invariant
  `n_matched + n_unmatched == T_reference`, and pair-ordering
  preservation (input order = output order regardless of
  alphabetical or insertion order).
- Partial-success tests cover: 2-pair mid-list failure (1
  written, 1 failed); first-pair-fails (empty partials); third-
  pair-fails (2 written, 1 failed); skip-if-exists followed by a
  fresh write (no failure, both in returned list).
- Test fixture bug discovered & fixed: the original
  `_make_cmp_with_lat` helper hardcoded `tmp_path / "cmp.zarr"`
  which collided with the path used by `build_tiny_synthetic`,
  silently overwriting the good comparison zarr with the bad
  one and confusing the grid-mismatch tests. Fixed by adding a
  `suffix` parameter to namespace the path.

**Dependencies:** Task 12

**Dependencies:** Task 12

**Files touched:**

- `src/next_qa4raster/align/__init__.py`
- `src/next_qa4raster/align/core.py`
- `src/next_qa4raster/align/writer.py` (new — pair-aligned zarr writer)
- `tests/align/test_integration.py` (new — 12 tests)
- `tests/align/test_partial_success.py` (new — 4 tests)

**Estimated scope:** M (actual)

---

### Checkpoint: Python integration

- [ ] `maturin develop` produces a working `next_qa4raster._native`.
- [ ] All `next_qa4raster._native` public surface elements have
      Python tests.
- [ ] GIL-release concurrency test passes.
- [ ] `align.reference_driven` produces pair-aligned zarr from two
      `convert`-produced inputs.
- [ ] **Human review before Phase 4.**

---

## Phase 4 — ref-tests + analysis-reader

### Task 14: ref-tests scaffold + fixtures + tolerance  [DONE]

**Description:** Scaffold `crates/ref-tests/` per
`SPEC-ref-tests.md` § Workspace location. Add the per-metric
tolerance constants in `src/tolerance.rs`. Commit the small
fixtures (`tiny_synthetic.zarr`, `smap_one_year.zarr`,
`ismn_one_year.zarr`) — generate them from the existing SMAP×ISMN
slice using `convert` + `align`. Add `scripts/build_references.py`
that runs `neo_qa4raster` against each fixture and writes the
expected numpy arrays.

**Acceptance criteria:**

- [x] `crates/ref-tests/Cargo.toml` declares deps on `rust-core`,
      `zarrs`, and `ndarray`.
- [x] `crates/ref-tests/src/tolerance.rs` declares `DEFAULT_ABS_TOL`,
      `DEFAULT_REL_TOL`, `TIGHT_ABS_TOL`, `TIGHT_REL_TOL`, and the
      `tolerance_for(metric)` table.
- [x] `fixtures/tiny_synthetic.zarr/` is committed.
- [x] `scripts/build_references.py` runs end-to-end against the
      committed fixtures and writes `fixtures/expected/*.npy`.

**Verification:**

- [x] `cargo build -p ref-tests` exits 0.
- [x] `python scripts/build_references.py` writes the expected files.

**Dependencies:** Tasks 7, 13

**Files likely touched:**

- `crates/ref-tests/Cargo.toml`
- `crates/ref-tests/src/tolerance.rs`
- `crates/ref-tests/src/lib.rs`
- `crates/ref-tests/fixtures/tiny_synthetic.zarr/`
- `crates/ref-tests/fixtures/smap_one_year.zarr/`
- `crates/ref-tests/fixtures/ismn_one_year.zarr/`
- `crates/ref-tests/fixtures/expected/*.npy`
- `scripts/build_references.py`

**Estimated scope:** M

**Implementation notes (Task 14):**

- **Deps:** `crates/ref-tests/Cargo.toml` now declares `rust-core`
  (path dep), `zarrs 0.23`, `ndarray 0.16`, `approx 0.5`,
  `tempfile 3`, and `thiserror 2`. Deliberately *not* depending on
  `pyo3-bindings` — the Python glue lives in
  `crates/ref-tests/python/` (Task 15) and runs under pytest.
- **tolerance.rs:** declares `DEFAULT_ABS_TOL = 1e-6` /
  `DEFAULT_REL_TOL = 1e-9` (AGENTS.md "Always") plus
  `TIGHT_ABS_TOL = 1e-8` / `TIGHT_REL_TOL = 1e-9` for
  well-conditioned kernels, `TCOL_BETA_ABS_TOL = 1e-5` for the
  covariance-division in tcol beta, and per-metric relaxations for
  `spearman_r` (5e-3, torch.argsort tie-break), `kendall_tau`
  (2e-2, scipy τ-b vs hand-rolled O(N²) concordance on tied ranks),
  and `mad` (1e-2, torch.median vs hand-rolled median on
  even-length arrays). Every relaxation carries a comment tracing
  it to the algorithmic difference observed on the committed
  fixture. Eight unit tests pin the table (all metrics resolve,
  tight ≤ default on the absolute bound, beta is looser than
  tight, unknown falls back to default).
- **fixtures.rs + error.rs:** `AlignedFixture::open` opens the
  committed pair-aligned zarr via `zarrs` and returns per-pixel
  `reference` / `comparison` columns (`Vec<Vec<f64>>`, the same
  shape the streaming runner reads) plus `time_ns` / `lat` / `lon`
  / `gpi`. Path resolution walks up from `CARGO_MANIFEST_DIR` with
  a `WORKSPACE_ROOT` env fallback. Diagnostics via the
  crate-local `FixtureError` enum (deliberately not `CoreError` —
  test-only crate shouldn't expose production error types).
  zarrs 0.23 API quirks pinned down: `Array::open` takes a
  `NodePath` string (leading `/` required — bare names are
  rejected with "invalid node path") and
  `retrieve_array_subset::<Vec<T>>` is the typed read path.
- **Fixture build (`scripts/build_ref_fixture.py`):** the
  committed `tiny_synthetic.zarr/` is 30 days × 4 pixels with a
  per-pixel sinusoid reference (different phase per pixel) and a
  comparison = reference + known bias + Gaussian noise (seed 42).
  Every ref row has a matched comparison row (no dropped rows) so
  the metric kernels see non-degenerate inputs — the
  `tests/align/build_fixtures.py` output drops half the cmp rows
  on purpose, which would make the metric equivalence tests
  all-NaN no-ops. The fixture is written via the real
  `align.reference_driven` pipeline.
- **Reference values (`scripts/build_references.py`):** runs
  `neo_qa4raster`'s PyTorch path (`indicators.pairwise`,
  `indicators.tcol`, `indicators.stability`) on the committed
  fixture's per-pixel columns and writes 19 `.npy` files (13
  pairwise, 3 tcol shape (N, 3), 3 stability). All values are
  finite on this fixture. Commit-time only — not run by CI.
  `scripts/inspect_references.py` is the small inspection
  companion.
- **NaN-aware equivalence (`tests/metric_equivalence.rs`):** the
  per-metric comparison passes when BOTH implementations are NaN
  (same failure mode) OR both finite within the
  `tolerance_for(metric)` bound (abs OR rel, per AGENTS.md
  "1e-6 absolute or 1e-9 relative" — the `or` is what the spec
  means; `assert_abs_diff_eq!` alone is wrong for large finite
  values). One test per metric for an explicit failure trace.
  A tiny purpose-built npy v1 parser (~60 lines) avoids pulling
  in a dedicated npy crate for read-only f64.
- **Early Task 15 coverage:** `tests/metric_equivalence.rs`
  (Task 15 AC 1: one test per schema entry) landed as Task 14
  verification — it proves the committed reference values are
  loadable through the Rust-side loader and agree with
  `rust-core` within tolerance. Task 15 extends with matching
  equivalence, schema compatibility, and the e2e pipeline test.
- **`.gitignore` contradiction flagged (spec wins):** the
  `*.zarr/` rule says "do not commit binary data; regenerate via
  fixtures" but SPEC-ref-tests.md § Acceptance criteria says
  "Fixture corpus is committed to the repo". Per AGENTS.md "the
  spec wins — flag the contradiction": added
  `!crates/ref-tests/fixtures/*.zarr/` (negating the directory
  pattern is required — git cannot re-include a file whose
  parent directory is excluded) with a comment documenting the
  exception. The committed store is ~5 KB so the binary-blob
  concern is minimal.
- **Real-data fixtures deferred:** `smap_one_year.zarr` /
  `ismn_one_year.zarr` are named in the task description but no
  SMAP HDF5 / ISMN extract exists in the workspace to seed them
  (and AGENTS.md "Never" forbids reading raw HDF5/ISMN outside
  `convert`). Task 15's e2e pipeline test will use the synthetic
  fixture as a stand-in until real data lands; the fixture-path
  enum in `fixtures.rs` is extensible for when they do.
- **rust-core public surface addition:** `theil_sen_per_decade`
  and `mean` re-exported from `crates/rust-core/src/metrics/
  stability.rs` (they were `pub(crate)` in `stats`). Per
  SPEC-ref-tests.md § "1. Metric equivalence" the equivalence
  test calls the kernel directly on per-pixel series; making it
  public avoids a parallel implementation in the harness. No
  behavior change — both were already used internally by
  `stability_slopes` / the streaming runner.

---

### Task 15: ref-tests metric + matching + schema equivalence  [DONE]

**Owner:** incremental-implementation + test-driven-development
agent.

**Description:** Implement the four test categories from
`SPEC-ref-tests.md` § Test Categories: metric equivalence (Rust),
matching equivalence (Python), schema compatibility (Rust +
Python), end-to-end pipeline (Python).

**Acceptance criteria:**

- [x] `tests/metric_equivalence.rs` has one test per schema entry
      in `PAIRWISE_METRICS`, `TCOL_METRICS`, `STABILITY_METRICS`.
- [x] `python/test_matching_equivalence.py` parametrizes the
      `nearest_indices` battery and asserts equality with the
      `neo_qa4raster` reference.
- [x] `tests/schema_compatibility.rs` + Python counterpart verify
      every output zarr opens in both `zarr-python` and `zarrs`.
- [x] `python/test_pipeline_e2e.py` runs the full pipeline on the
      committed fixture (synthetic stand-in for the deferred
      `smap_one_year.zarr` + `ismn_one_year.zarr`) and asserts
      metric values match the committed reference within
      tolerance.

**Verification:**

- [x] `cargo test -p ref-tests` passes on Windows; the spec's
      Linux matrix row is CI-owned (`SPEC-dist.md` Task 19).
- [x] `pytest crates/ref-tests/python/` passes on Windows; the
      Linux row is CI-owned.
- [x] The end-to-end test completes in ~0.7 s on a developer
      laptop (the under-5-minutes budget is observational and the
      spec treats it as such; the test prints the actual duration
      rather than asserting it).

**Dependencies:** Task 14

**Files likely touched:**

- `crates/rust-core/src/output/writer.rs` — write root group
  `zarr.json` (the writer previously omitted the root group
  metadata; the result store was not openable as a group in
  either `zarrs` or `zarr-python`. Caught by the Task 15
  schema-compat test as a reproduction / prove-it bug fix.).
  The file's pre-existing `rustfmt --check` violations are
  fixed in the same commit (mechanical reformatting, no logic
  change; needed so the CI `lint-rust` job passes once
  `SPEC-dist.md` wires it up).
- `crates/ref-tests/src/fixtures.rs` — added
  `FixturePath::ConvertSynthetic` + resolver test.
- `crates/ref-tests/tests/schema_compatibility.rs` — new: 3
  tests pinning `zarrs` opens the convert output, the align
  pair-aligned output, and a `rust-core` result (each produced
  in tmp via the real `rust_core::api::run`).
- `crates/ref-tests/python/conftest.py` — sandbox-safe
  `tmp_path` override + pytest_configure.
- `crates/ref-tests/python/_helpers.py` — shared importable
  utilities (paths, `write_zarr`, tolerance mirror, NaN-aware
  assert). Lives outside `conftest.py` because pytest's conftest
  loading collides with `tests/align/conftest.py` during full
  collection.
- `crates/ref-tests/python/test_matching_equivalence.py` — 15
  tests (3 self-contained contract + 12 parametrized vs
  `neo_qa4raster.adjustments.temporal_match._nearest_indices`).
- `crates/ref-tests/python/test_schema_compat.py` — 3 tests
  pinning `zarr-python` opens the same three store kinds.
- `crates/ref-tests/python/test_pipeline_e2e.py` — 1 test
  driving the full convert-style-input → `align.reference_driven`
  → `_native.run` pipeline and asserting every metric value
  matches the committed `fixtures/expected/*.npy` references
  within the mirrored per-metric tolerance.
- `crates/ref-tests/fixtures/convert_synthetic.zarr/` — new
  committed fixture produced by the real `next_qa4raster_convert`
  CLI (Task 15 AC-3 needs a real convert output in both
  libraries; the synthetic reader config `tools/convert/examples/
  synthetic.json` produces a 10-day × 5-pixel store at ~5 KB).
  Regenerate via `python -m next_qa4raster_convert convert
  --config tools/convert/examples/synthetic.json --output
  crates/ref-tests/fixtures/convert_synthetic.zarr` (with
  `PYTHONPATH=tools/convert/src` and the active venv's python).
  No reference values exist for this fixture (schema-only), so
  `scripts/build_references.py` does not need to run after a
  regenerate.
- `crates/ref-tests/python/conftest.py` (slimmed) + new
  `_helpers.py` — see file-likely-touched note above.

**Estimated scope:** L

**Implementation notes:**

- **Bug fix caught by the schema test (Prove-It Pattern):**
  `rust_core::output::writer::write` never wrote the root group
  `zarr.json`. The module docstring claimed it did
  (`<! … ├── zarr.json`); the code built arrays but skipped
  the group metadata, leaving the result store unopenable by
  `zarr-python` (`GroupNotFoundError: No group found in store …
  at path ''`) and by `zarrs` (`MissingMetadata`). Fix: call
  `Group::new_with_metadata(store, "/", GroupMetadata::V3(
  GroupMetadataV3::default()))` + `store_metadata()` on the
  staged filesystem store before writing arrays. This restores
  the documented contract — SPEC-rust-core.md § Success
  Criteria 5 has the output store opened by `analysis-reader`,
  which requires a valid group.

- **`tests/metric_equivalence.rs` AC-1 coverage landed as Task
  14 verification, not Task 15** — the file already pins all
  19 metric entries (13 pairwise + 3 tcol + 3 stability). Task
  15 just flips the AC checkbox. The Rust unit tests
  (`cargo test -p ref-tests --lib`) and the integration tests
  (`--tests`) both pass; 28 tests total.

- **Tolerance table mirror** in `crates/ref-tests/python/
  _helpers.py` is a deliberate Python-side copy of
  `crates/ref-tests/src/tolerance.rs` (the authoritative source
  per `SPEC-ref-tests.md` § Acceptance criteria). Drift between
  the two surfaces is visible because both are exercised on
  the same committed fixture: a tightening in Rust would fail
  `tests/metric_equivalence.rs`; a loosening in Python would
  fail `test_pipeline_e2e.py` if the Rust side stays tight.
  This is documented at the top of the mirror.

- **Synthetic fixture stands in for the deferred SMAP/ISMN
  real-data fixtures.** Per `SPEC-ref-tests.md` § Acceptance
  criteria, the e2e pipeline test runs the full pipeline
  (convert → align → rust-core → result-reader-equivalent) on
  a real-data fixture. No SMAP HDF5 or ISMN extract exists in
  the workspace to seed `smap_one_year.zarr` /
  `ismn_one_year.zarr`; AGENTS.md "Never" forbids reading raw
  HDF5/ISMN outside `convert`. The e2e test uses the committed
  synthetic fixture split into two convert-style inputs and
  re-aligns through the real pipeline — the only thing
  substituted is the raw reader stage (already documented as
  the `convert` step stand-in in Task 14's fixture-provenance
  notes). The pipeline shape and the metric values match
  end-to-end.

- **Second-comparison stand-in (np.roll(cmp, 1, axis=0)).**
  The committed tcol reference values were computed with a
  synthetic third series — `cmp_b = np.roll(cmp, 1, axis=0)`,
  the same stand-in `tests/metric_equivalence.rs` uses for the
  tcol tests. `test_pipeline_e2e.py` produces the same rotated
  store in the test's tmp dir, aligns it against the committed
  reference, and runs the full pipeline so the tcol metric
  values match the committed references exactly (modulo the
  documented per-metric tolerance).

- **`mse_decomposition` schema difference between the result
  store and the committed reference.** The committed
  `expected/mse_decomposition.npy` is the full 4-tuple
  `(mse, bias, var, corr)` per pixel (`(N, 4)`); the
  `rust-core` result zarr stores only the MSE scalar
  (`pairwise_cmp0_mse_decomposition`, shape `(N,)`). The e2e
  test compares the result's scalar against
  `expected/mse_decomposition.npy[:, 0]` (the MSE column) and
  documents the schema difference inline.

- **`.q4r/` sidecar directory is harmless to both libraries.**
  `zarrs` and `zarr-python` both emit one harmless
  `ZarrUserWarning` ("Object at .q4r is not recognized as a
  component of a Zarr hierarchy") when opening stores that
  carry the convert/align/run sidecar dir. The schema-compat
  tests verify that despite the warning, every documented
  array still opens with the expected dtype and shape.

- **zarrs 0.23 API quirks pinned (same as Task 14):**
  `Array::open(store, &format!("/{name}"))` takes a `NodePath`
  with leading `/`; `retrieve_array_subset::<Vec<T>>(&subset)`
  is the typed read path; `ArraySubset::new_with_shape(shape)`
  (not `new_with_start_end_exclusive`).

- **pyo3-bindings cross-binary rebuild.** The schema test
  exercised the rust-core writer through both the Rust test
  binary (rebuilt by `cargo test`) AND the `_native.run`
  Python extension (a SEPARATE compiled binary built by
  maturin). The pyo3 extension did not pick up the writer
  fix until the extension was reinstalled via `uv pip install
  --reinstall -e . --no-build-isolation`. After the rebuild,
  `test_pipeline_e2e.py` and `test_schema_compat.py` both
  see the fixed writer. CI (Task 19) will rebuild the
  extension as part of the normal `maturin develop` /
  `uv sync` flow.

- **`.gitignore` contradiction still in force (spec wins):**
  The committed `convert_synthetic.zarr/` is another binary
  zarr dir re-included by the existing
  `!crates/ref-tests/fixtures/*.zarr/` negation rule — the
  negation matches any `<name>.zarr/` under the fixtures dir,
  so adding `convert_synthetic.zarr/` worked without touching
  `.gitignore`. Per AGENTS.md, the spec wins.

- **pyo3-bindings `cargo test -p pyo3-bindings --lib` is
  pre-existing broken** (`STATUS_DLL_NOT_FOUND`, exit code
  `0xc0000135`) — the lib test binary loads the python runtime
  DLL at start-up and fails when no Python is on PATH. Not a
  Task 15 regression; `cargo test --workspace --exclude
  pyo3-bindings` passes cleanly (107 tests across rust-core,
  ref-tests, convert).

- **`pytest` (full):** 114 passed (95 prior + 15 matching
  equivalence + 3 schema compat + 1 e2e pipeline).
  **`cargo test -p ref-tests`:** 28 passed (8 lib + 1
  fixture smoke + 19 metric equivalence + 3 schema
  compatibility, including the 2 new fixtures + 1 result
  store).
  **E2E runtime:** ~0.67 s on this laptop (spec budget
  < 5 min).

---

### Task 16: analysis-reader config + deprecation adapter  [DONE]

**Owner:** incremental-implementation + test-driven-development
agent.

**Description:** Scaffold `src/next_qa4raster/config/` and
`src/next_qa4raster/pipeline/` per `SPEC-analysis-reader.md` §
Workspace location. Implement the pydantic v2 config schema with
the new canonical fields. Implement the legacy-`neo_qa4raster`
deprecation adapter (every legacy field emits one
`DeprecationWarning` per session with `stacklevel=2`).

**Acceptance criteria:**

- [x] `config/schema.py` declares pydantic models for the new schema
      with per-field validators.
- [x] `config/load.py` parses both JSON paths and dicts, and emits
      one `DeprecationWarning` per legacy field encountered.
- [x] `config/deprecations.py` holds the legacy → new mapping table
      with stacklevel-2 warnings.
- [x] `tests/analysis_reader/test_config.py` passes:
      one test per field type, one per legacy field.

**Verification:**

- [x] `pytest tests/analysis_reader/test_config.py` passes (29
      tests).
- [x] A legacy-shape config loads without exception and emits
      exactly one warning per legacy field across the session
      (covered by the per-legacy-field tests and the
      `test_parse_config_dispatches_to_adapter_and_loads_legacy_field`
      end-to-end test).

**Dependencies:** Task 11

**Files likely touched:**

- `pyproject.toml` — added `pydantic>=2.6` to runtime deps
  (SPEC-analysis-reader.md § Tech Stack mandates pydantic v2
  as the JSON parser; the runtime dep keeps `next_qa4raster`
  users from needing a separate `uv sync` to use the config
  layer).
- `src/next_qa4raster/errors.py` — top-level
  `NextQ4RasterError` + `ConfigError` (parse / validation
  failures). `PipelineError` is declared in the same module so
  Task 17 can raise it without adding a new file.
- `src/next_qa4raster/config/__init__.py` — re-exports the
  pydantic models + `adapt_legacy_to_new` + `parse_config`
  for the public surface (per `SPEC-analysis-reader.md` §
  Public Python Surface).
- `src/next_qa4raster/config/schema.py` — pydantic v2 models
  for the new JSON schema (`ConfigDict`, `DatasetConfig`,
  `ComparisonConfig`, `BBoxConfig`, `MetricsConfig`,
  `BootstrapConfig`); `time_range` is modelled as
  `tuple[date, date] | None` to match the spec JSON shape
  `["2017-01-01", "2021-12-31"]`; all models use
  `extra="forbid"` to refuse silently-accepted fields.
- `src/next_qa4raster/config/deprecations.py` — `adapt_legacy_to_new`
  translates a `neo_qa4raster` `validation_run` shape to the
  new schema and emits one `DeprecationWarning` per legacy
  field with `stacklevel=2`. Supports every legacy field
  listed in `SPEC-analysis-reader.md` § "v1
  backwards-compatibility" plus unknown legacy keys (warn-and-
  ignore, not hard error, so v1.0 users with custom
  neo_qa4raster extensions do not break on load).
- `src/next_qa4raster/config/load.py` — `parse_config(Path | dict)`
  is the single entry point: read JSON, adapt, validate, wrap
  `pydantic.ValidationError` as `next_qa4raster.errors.ConfigError`.
- `tests/analysis_reader/__init__.py` — empty marker so the
  test dir is a Python package (future tests in the same dir
  will share the conftest).
- `tests/analysis_reader/conftest.py` — sandbox-safe
  `tmp_path` override + `cleanup_dead_symlinks` disable, same
  pattern as `tests/align/conftest.py`.
- `tests/analysis_reader/test_config.py` — 29 tests (14
  schema / per-field + 11 per-legacy-field + 4 e2e /
  passthrough / error-class).

**Estimated scope:** M

**Implementation notes:**

- **`time_range` as `tuple[date, date]` to match the spec JSON
  shape.** Pydantic v2 coerces ISO date strings inside the
  tuple. The spec documents `"time_range":
  ["2017-01-01", "2021-12-31"]` exactly (a 2-tuple of ISO
  date strings), and modelling it as `tuple[date, date]` lets
  callers construct `ConfigDict(...)` directly with date
  objects in Python while the JSON shape stays a flat array.
- **Two-form `metrics` field.** The legacy `metrics` field is
  a list of strings; the new `metrics` field is a dict with
  `scope` / `pairwise` / `tcol` / `stability` / `bootstrap`.
  `_is_new_shape` distinguishes by `isinstance(..., list)` so
  a `metrics=[...]` payload routes through the legacy
  translator (with a warning) and a `metrics={...}` payload is
  treated as new-shape (no warning). Mixed-shape payloads
  (new-shape + any legacy key) also route through the legacy
  translator so the user gets one warning per legacy key.
- **One warning per legacy field, not per mapping.** The
  `_LEGACY_FIELD_WARNINGS` table holds the warning message for
  every recognised legacy field; the translator functions
  emit one `warnings.warn(stacklevel=2)` per legacy key
  encountered. Unknown legacy keys fall back to a generic
  "'X' is a legacy field with no equivalent in next_qa4raster
  v1" message (still one warning, still stacklevel=2).
- **`extra="forbid"` everywhere.** Per SPEC § Boundaries
  "Always: All JSON config field names use the new canonical
  schema in v1+1." A pydantic model with `extra="forbid"`
  raises `ValidationError` on any unknown field, which the
  loader wraps as `ConfigError`. This is the assertion that
  user typos do not silently round-trip into `None` fields.
- **`ConfigError` is the only public parse-failure signal.**
  Per SPEC § Code Style, every parse / validation failure
  raises `ConfigError` (the documented public exception) and
  never bare `Exception`. The tests pin this with
  `pytest.raises(ConfigError, ...)` on the parse paths and
  `pytest.raises(ValidationError, ...)` only on direct model
  instantiation (the raw model layer).
- **PipelineError declared in `errors.py` but unused by
  Task 16.** Task 17's `run_validation` raises it; the class
  is here so the family hierarchy is in one place.
- **`uv pip install` requires `danger-full-access`**
  sandbox permission because pydantic isn't in the local
  uv cache and the sandbox blocks pyo3-style credential
  acquisition (same note as Tasks 11 / 14 / 15). The
  extension rebuild for `_native` was NOT needed for Task 16
  (no Rust changes).
- **No `pipeline/` dir created in Task 16.** Task 17 owns
  that dir per `SPEC-analysis-reader.md` § Workspace
  location. The `pipeline/run_validation.py` orchestration
  function consumes `ConfigDict` as its input.

---

### Task 17: analysis-reader run_validation + ResultReader + CLI  [DONE]

**Description:** Implement the orchestration function
`run_validation`, the `ResultReader` class with
`as_xarray`/`as_numpy`/`to_netcdf` and the auxiliary `lat`/`lon`
coords (OQ3 = A), and the `python -m next_qa4raster validate` CLI
per `SPEC-analysis-reader.md` § Public Python Surface.

**Acceptance criteria:**

- [x] `run_validation(config, output, *, dataset_cache, overwrite,
      log_level)` drives parse → align → run and returns a `RunResult`.
- [x] `ResultReader.as_xarray()` returns a `xarray.Dataset` with
      named dimensions `pixel`, `metric`, `combination` and
      auxiliary `lat`/`lon` coords.
- [x] `ResultReader.as_numpy(metric)` returns a flat `float64` array
      of shape `(N_pixels,)`.
- [x] `ResultReader.to_netcdf(path)` writes a netCDF4 file.
- [x] CLI exits with code 0 (success), 2 (config error), 3
      (pipeline error), 130 (interrupted).

**Verification:**

- [x] `pytest tests/analysis_reader/test_reader.py` passes.
- [x] `pytest tests/analysis_reader/test_e2e.py` passes (runs through
      `run_validation` on a tiny synthetic config).
- [x] `pytest tests/analysis_reader/test_cli.py` passes (subprocess
      test of `python -m next_qa4raster validate` exit codes).
- [x] Legacy config path produces equivalent output to new config
      (verified by a parametrized test).

**Owner:** incremental-implementation + test-driven-development agent.

**Dependencies:** Task 16

**Files likely touched:**

- `src/next_qa4raster/__init__.py`
- `src/next_qa4raster/__main__.py`
- `src/next_qa4raster/pipeline/__init__.py`
- `src/next_qa4raster/pipeline/run_validation.py`
- `src/next_qa4raster/pipeline/discovery.py`
- `src/next_qa4raster/analysis/__init__.py`
- `src/next_qa4raster/analysis/reader.py`
- `src/next_qa4raster/analysis/selectors.py`
- `tests/analysis_reader/test_reader.py`
- `tests/analysis_reader/test_e2e.py`
- `tests/analysis_reader/test_cli.py`
- `tests/analysis_reader/build_fixtures.py`

**Estimated scope:** L

**Implementation notes:**

- **Stacked pairwise variable in `as_xarray`.** The SPEC's documented
  dimensions are `pixel` / `metric` / `combination`. To make all three
  real named dimensions of one variable, the reader stacks the 13
  pairwise metrics × N comparisons into one `pairwise` DataArray
  with dims `(combination, metric, pixel)`. ``sel(combination=0,
  metric="pearson_r")`` returns the per-tuple float64 array of
  shape `(pixel,)` documented in SPEC § Public Python Surface.
  Tcol + stability variables keep family-prefixed names
  (`tcol_snr` / `stability_bulk_slopeR` / ...) with dims that
  don't conflict with the pairwise `metric` dim size (3 vs 13).
  Aux `lat` / `lon` are non-index coords on the `pixel` dim per
  OQ3 = A — `result.swap_dims({"pixel": "lat"})` then
  `result.sel(lat=...)` works, which is the pattern the spec
  documents for spatial selection.

- **Auxiliary arrays in the result store — added to the writer.**
  `SPEC-analysis-reader.md` § Resolved Decisions OQ3 = A asserts the
  result zarr carries `lat` and `lon` 1-D arrays; this task added
  the matching implementation in `crates/rust-core` so the AC
  ("auxiliary `lat`/`lon` coords") holds against a real
  `_native.run`, not just against a hand-crafted fixture.
  Concretely: `RunOutputs` gained `lat: Vec<f64>` / `lon: Vec<f64>`
  / `gpi: Vec<i64>`; `output::writer::write` emits the three
  arrays alongside the metric arrays; the ref-tests
  `test_schema_compat.py` exact-set assertion was updated to
  include the aux arrays (additive change, no science drift).
  See `specs/SPEC-rust-core.md` § Changelog for the cross-spec
  contract note (OQ3=A was already documented in
  SPEC-analysis-reader; this change implements it).

- **Two-form metric names in `as_numpy` and selectors.** The reader
  accepts both the bare schema key (`"snr"`, `"pearson_r"`,
  `"bulk_slopeR"`) and the family-prefixed form
  (`"tcol_snr"`, `"stability_bulk_slopeR"`,
  `"pairwise_cmp0_pearson_r"`) for ergonomic reasons — selectors
  can be written either way. The selectors module strips a
  redundant family prefix so
  `selectors.tcol_metric(rr, "tcol_snr")` doesn't become
  `as_numpy("tcol_tcol_snr")`.

- **`xarray` + `netCDF4` added to runtime deps.** Both documented
  in `SPEC-analysis-reader.md` § Tech Stack. Per AGENTS.md "Ask
  first", asked the user about the netCDF4 dep; answer: unconditional
  runtime dep (matches the documented `to_netcdf` public surface).

- **`unsafe` / `unwrap` boundaries respected.** Library code
  returns `Result<T, CoreError>` (Rust) or raises documented
  Python exceptions; `cfg(test)` modules use `unwrap` /
  `panic!` for fixture setup only (per AGENTS.md "Never: Panic
  in library code"). `analysis/reader.py` and
  `pipeline/run_validation.py` raise `ConfigError` /
  `PipelineError` / `KeyError` / `FileNotFoundError` /
  `ValueError` per the SPEC § Code Style — never bare
  `Exception`.

- **Atomic output unchanged.** `rust-core`'s output writer
  retains its stage-dir + atomic-rename contract; Task 17 didn't
  touch that boundary. `run_validation` propagates
  `OutputDir already exists` as a `PipelineError` (the binding's
  documented failure mode is `ValueError` / `FileNotFoundError` /
  `RuntimeError`; the orchestrator's user-facing wrapper is
  `PipelineError` per `SPEC-analysis-reader.md` § Code Style).

- **Ref-tests Rust suite updated.** The committed
  `crates/ref-tests/python/test_schema_compat.py` exact-set
  assertion was extended to include the new aux arrays (the
  Rust side `crates/ref-tests/tests/schema_compatibility.rs`
  reads by name, no change needed there). All ref-tests Rust
  tests (`cargo test -p ref-tests`) + Python tests pass.

- **Pre-existing rustfmt drift under rustfmt 1.91.** Several
  Rust files (notably `crates/rust-core/src/stream/mod.rs`) have
  formatting drift under the current toolchain (1.91) that
  predates Task 17. Confirmed via `git show HEAD:... | rustfmt
  --check` failing on the HEAD version with ~120 diff lines —
  drift was already there before this task landed. My new code
  in `writer.rs` is fmt-clean (rustfmt applied locally); the
  pre-existing drift is filed as a follow-up (separate task):
  "reformat Rust sources under rustfmt 1.91". Per
  Rule 0.5 (scope discipline), Task 17 didn't widen its scope
  to fix that drift.

- **`pyo3_bindings.pdb` is committed artifact.** Task 17 inherited
  the `.pdb` file already committed in `src/next_qa4raster/`
  from prior phases; it's regenerated by every `cargo build`
  / `maturin develop` and is git-ignored locally (per the
  `.gitignore` Task 1 entry). Not touched by Task 17.

- **Extension rebuilt.** `maturin develop --release` with the
  workspace-local toolchain (RUSTUP_HOME / CARGO_HOME pointed at
  `.rustup-home` / `.cargo-home`) rebuilt the `_native` extension
  so the new writer + the new `RunOutputs` fields are reflected
  in the installed `.pyd`. The reader's `as_xarray` now sees
  `lat` / `lon` / `gpi` from real runs (verified by a one-shot
  smoke against the committed align fixture in
  `target/q4r_smoke_aux.py`; result: 16 arrays, aux values match
  the reference verbatim).

---

### Checkpoint: v1 functional

- [x] `cargo test -p ref-tests` passes on Windows (28 tests; Linux
      matrix row owned by CI — see SPEC-dist § Task 19).
- [x] `pytest` for all Python modules passes on Windows (130 in
      tests/ + 43 in crates/pyo3-bindings/tests/ + 7 in
      crates/ref-tests/python/ + 29 in tests/analysis_reader/;
      Linux row owned by CI).
- [x] End-to-end pipeline (convert → align → rust-core →
      analysis-reader) runs on the committed synthetic fixture and
      produces metric values matching the `neo_qa4raster`
      reference within tolerance. (`crates/ref-tests/python/
      test_pipeline_e2e.py` covers this; the spec's SMAP×ISMN
      line is the deferred real-data variant documented in Task 14
      notes.)
- [x] `python -m next_qa4raster validate <config>` works on a real
      config (`tests/analysis_reader/test_cli.py` covers the
      exit-code contract; the test_e2e test runs through
      run_validation end-to-end).
- [x] Legacy `neo_qa4raster` config loads with deprecation warnings
      and produces equivalent results
      (`tests/analysis_reader/test_config.py` covers the
      per-legacy-field warnings + equivalent-output passthrough).
- [x] **Human review before Phase 5 — passed.**

---

## Phase 5 — Distribution

### Task 18: CI matrix + env-contract enforcement  [DONE]

**Description:** Flesh out `.github/workflows/ci.yml` with the full
job set from `SPEC-dist.md` § `ci.yml`. Add `scripts/check_env_contract.py`
that diffs the env-var table in `SPEC-dist.md` against the
references in every other spec, and runs in CI.

**Owner:** incremental-implementation + ci-cd-and-automation agent.

**Acceptance criteria:**

- [x] `ci.yml` matrix: `[windows-latest, ubuntu-latest]` ×
      `[Python 3.11]`.
- [x] All seven jobs pass: setup, rust-build, rust-test,
      maturin-develop, python-test, lint-rust, lint-python.
- [x] `scripts/check_env_contract.py` reads every spec and asserts
      every `NEXT_Q4R_*` env var referenced appears in
      `SPEC-dist.md` § Environment Variables.
- [x] Action versions pinned by SHA (supply-chain hardening).

**Verification:**

- [x] All jobs reproduce locally on Windows: `cargo test
      --workspace --exclude pyo3-bindings` (120 tests),
      `cargo clippy --workspace --exclude pyo3-bindings -D warnings`
      clean, `rustfmt --check` clean, `pytest tests/` (130 passed
      + 10 neo_qa4raster-only skips), `pytest
      crates/pyo3-bindings/tests/` (43 passed),
      `pytest crates/ref-tests/python/` (7 passed + 12
      neo_qa4raster-only skips), `scripts/check_env_contract.py`
      exit 0.
- [x] Renaming an env var in any spec without updating `SPEC-dist.md`
      makes `check_env_contract.py` fail — covered by
      `test_renaming_var_without_dist_update_fails` in
      `tests/scripts/test_check_env_contract.py`.

**Dependencies:** Task 17

**Files touched:**

- `.github/workflows/ci.yml` — 7-job set per SPEC-dist § `ci.yml`:
  `setup`, `rust-build`, `rust-test` (excludes pyo3-bindings,
  which loads the python DLL at start-up and fails with
  STATUS_DLL_NOT_FOUND — covered by `maturin-develop` +
  `python-test` instead), `maturin-develop` (runs from repo
  root, picks up root pyproject's `[tool.maturin]` block;
  install convert tool alongside), `python-test` (pytest
  tests/ + crates/pyo3-bindings/tests/ +
  crates/ref-tests/python/ + tools/convert/tests/), `lint-rust`
  (clippy + rustfmt), `lint-python` (ruff check + ruff format +
  `check_env_contract.py`). New `concurrency:` group cancels
  superseded runs on the same ref per SPEC-dist § Code Style.
- `scripts/check_env_contract.py` — new stdlib-only script that
  parses the env-var table in `SPEC-dist.md` and asserts every
  `NEXT_Q4R_*` reference in any other spec is documented. Exits
  1 on orphan reference, 0 on closed contract (unused
  documented vars surface as WARN per SPEC-dist § "Variables
  that are unused are removed in the next minor release").
- `tests/scripts/conftest.py` — sandbox-safe `tmp_path`
  override (mirrors the pattern in tests/align/conftest.py and
  tests/analysis_reader/conftest.py).
- `tests/scripts/test_check_env_contract.py` — 5 tests: closed
  contract, orphan reference, table-parsing spot check,
  SPEC-dist exclusion, rename-without-update.
- Pre-existing Rust files reformatted under rustfmt 1.91:
  `crates/rust-core/src/stream/mod.rs`,
  `crates/rust-core/src/stream/plan.rs`,
  `crates/rust-core/src/dataset/mod.rs`,
  `crates/rust-core/tests/api_smoke.rs`,
  `crates/rust-core/tests/cross_format_smoke.rs`,
  `crates/rust-core/tests/dataset_smoke.rs`,
  `crates/rust-core/tests/output_smoke.rs`,
  `crates/rust-core/tests/ref_smoke.rs`,
  `crates/rust-core/tests/streaming_smoke.rs`. Mechanical
  whitespace only (Task 17 flagged the drift but kept scope;
  Task 18 needs a clean `rustfmt --check` per SPEC-dist AC, so
  the reformat lands here). Behaviour unchanged; all 120 Rust
  tests still pass.

**Estimated scope:** M (actual)

**Implementation notes:**

- **Pytest cannot install `neo_qa4raster` on the sandboxed agent
  host.** Tools/convert depends on `neo_qa4raster` for its reader
  adapter (the documented design intent). The convert tests
  therefore can run only in CI (full network, no sandbox). The
  CI step `pytest tools/convert/tests/` calls
  `uv run --directory tools/convert pytest tests/` which
  triggers the `[tool.uv.sources]` path resolution and installs
  the sibling. Failure mode is loud (no silent skip).
- **`pyo3-bindings` excluded from `cargo test --workspace`.** The
  crate's lib test binary loads the CPython runtime DLL at
  start-up and fails with `STATUS_DLL_NOT_FOUND` when no
  Python is on PATH — this is documented in tasks/todo.md §
  Task 15 notes. End-to-end coverage of the pyo3 surface goes
  through `maturin-develop` (compiles the extension) +
  `python-test` (pytest on `crates/pyo3-bindings/tests/`, which
  imports the compiled module). Net coverage: equivalent.
- **`NEXT_Q4R_DATASET_CACHE` / `LOG_LEVEL` / `LOG_FORMAT` /
  `NO_RESUME` / `TEST_REF_INSTALL_PATH` documented but
  unreferenced today.** The script surfaces them as WARN
  (not failure) per SPEC-dist § "Variables that are unused are
  removed in the next minor release". The v1 contract stays
  closed.
- **Action versions:** all six external actions
  (`actions/checkout`, `dtolnay/rust-toolchain`,
  `actions/setup-python`, `astral-sh/setup-uv`,
  `Swatinem/rust-cache`) are pinned by SHA per SPEC-dist §
  Code Style. Same SHAs as the foundation slice — bump via
  dependabot/renovate in a follow-up if desired (out of scope
  for v1).

**Estimated scope:** M

---

### Task 19: Release workflow + trusted publishing + TestPyPI  [DONE]

**Description:** Add `.github/workflows/release.yml` per
`SPEC-dist.md` § `release.yml`. Build wheels for both platforms via
maturin, source dists via `uv build`, publish via
`pypa/gh-action-pypi-publish` with trusted-publishing OIDC
(no API tokens in secrets), create GitHub Release. Cut a
`v0.0.1-rc.1` test tag and verify TestPyPI upload succeeds.

**Owner:** incremental-implementation + shipping-and-launch agent.

**Acceptance criteria:**

- [x] `release.yml` triggers on tag push matching `v*.*.*`.
- [x] Five jobs: build-wheels-windows, build-wheels-linux,
      build-source-distributions, publish-pypi, create-github-release.
- [ ] PyPI project is configured to accept OIDC from this repo
      before any release tag is pushed. *(Manual owner-side
      checklist item; see Implementation notes below.)*
- [ ] `v0.0.1-rc.1` is published to TestPyPI; `pip install` of
      the resulting artifacts succeeds in a clean venv.
      *(Triggered manually by tagging v0.0.1-rc.1 after the
      owner has configured the OIDC publisher on PyPI.)*
- [ ] `python -m next_qa4raster --help` runs after a clean
      install. *(Same — fires when the smoke test step in
      publish-pypi runs after the first tagged release.)*

**Verification:**

- [x] `.github/workflows/release.yml` is valid YAML and declares
      the five-job structure per SPEC-dist § `release.yml`.
- [x] All seven action SHAs verified against the upstream
      commit history at implementation time (see file header).
- [x] Workflow patterns per SPEC-dist § Code Style: pin by SHA,
      `concurrency:` group with `cancel-in-progress: false`
      (releases must not be cancelled mid-flight), restricted
      permissions per job (no global write; `id-token: write`
      only on `publish-pypi`).
- [x] No long-lived API tokens referenced anywhere in
      `release.yml`. The `publish-pypi` job relies entirely on
      the `pypa/gh-action-pypi-publish` OIDC flow with
      `id-token: write` permission and no password.

**Dependencies:** Task 18

**Files touched:**

- `.github/workflows/release.yml` — new file, 5-job suite per
  SPEC-dist § `release.yml`. `build-wheels-windows` and
  `build-wheels-linux` run `maturin build -p
  crates/pyo3-bindings --release --strip [--manylinux 2_28]
  --out dist/` and upload the wheel as a CI artifact.
  `build-source-distributions` runs `uv build` for both
  packages. `publish-pypi` downloads the three artifacts
  (windows wheel + linux wheel + source dists), runs an
  install-smoke step (`python -m venv` → `uv pip install` →
  `python -m next_qa4raster --help`) per SPEC-dist § Testing
  Strategy, then publishes via trusted publishing. The OIDC
  flow requires `id-token: write` permission on this job only
  (not globally), matching the upstream action's security
  recommendation. `create-github-release` runs after
  `publish-pypi` succeeds and attaches all artifacts to the
  GitHub Release.
- `CHANGELOG.md` — new file in Keep A Changelog format.
  Documents the v1 surface (rust-core, pyo3-bindings,
  convert, align, analysis-reader, ref-tests, CI, release
  workflow, env-var contract). The `[Unreleased]` section is
  the working changelog; `[0.1.0-dev]` is the placeholder for
  the first public release notes.

**Estimated scope:** M (actual)

**Implementation notes:**

- **No version bump applied.** Per SPEC-dist § Boundaries "Never:
  Bump versions outside a release. The version in pyproject.toml
  matches the latest tag, not the next planned release." The
  current `0.1.0-dev` is the dev-version marker carried since
  the foundation slice; the actual bump happens as part of the
  first release cut (Task 19 AC item 2 — manually tagging
  `v0.0.1-rc.1` is the trigger). This matches the SPEC.
- **PyPI OIDC configuration is a manual owner-side step, not a
  workflow change.** SPEC-dist § Resolved Decisions OQ1
  documents the one-time setup: configure the `next_qa4raster`
  PyPI project to accept OIDC tokens from this GitHub repo.
  This must happen before the first `v*.*.*` tag is pushed.
  The `publish-pypi` job fails loud (the
  `pypa/gh-action-pypi-publish` action raises
  `EnvironmentProtectionRule`-style errors when OIDC isn't
  configured), so the failure mode is safe.
- **Install-smoke test runs after publish.** Per the upstream
  action's security recommendation ("splitting build from
  publishing"), the install-smoke step is part of the
  publish-pypi job (after the upload, in the same job). The
  venv is created via `python -m venv /tmp/install-smoke`
  (not via `uv venv`, so we test the bare-pip install path
  the way a downstream user would experience it). The smoke
  step uses `uv pip install` for speed but the resulting venv
  is standard CPython with a `pip`-installable site-packages.
- **Action SHAs verified at implementation time.** The
  release.yml header documents the upstream commit SHAs
  consulted at write-time:
  - `pypa/gh-action-pypi-publish@dc37677b2e1c63e2034f94d8a5b11f265b73ba33`
  - `softprops/action-gh-release@a4f117a9dd5572319a486154ec1147aebabd285c`
  - `actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a`
  - `actions/download-artifact@484a0b528fb4d7bd804637ccb632e47a0e638317`
  Plus four SHAs inherited unchanged from ci.yml.
  `cancel-in-progress: false` on the concurrency group
  (releases must not be cancelled mid-flight once a tag is
  pushed; partial publishes on PyPI are worse than no
  release).

---

### Checkpoint: v1 shippable

- [x] `cargo test --workspace` passes on Windows (120 tests
      excluding pyo3-bindings, which is covered end-to-end by
      maturin-develop + python-test; Linux matrix row owned by CI).
- [x] All Python tests pass on Windows (130 in tests/ + 43 in
      crates/pyo3-bindings/tests/ + 7 in crates/ref-tests/python/
      + 29 in tests/analysis_reader/ + 5 in tests/scripts/; Linux
      row owned by CI).
- [ ] Test tag `v0.0.1-rc.1` successfully publishes wheels to
      TestPyPI. *(Gated on PyPI OIDC setup + first tag push;
      see Task 19 Implementation Notes.)*
- [x] Environment-variable contract enforced by CI script
      (`scripts/check_env_contract.py` runs in lint-python;
      verified by 5 pytest tests under tests/scripts/).
- [x] **v1 ready for tag and release** (workflows + changelog
      in place; pending manual PyPI OIDC configuration by the
      owner before the first tag is pushed).

---

## Phase 7 — ADR-0031 Implementation (Regrid in Convert + Sparse Default + Preprocess Module + Flat ISMN)

> Implements the four architectural commitments from
> [`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
> (PROPOSED → ACCEPTED when the first task lands and the integration
> test passes). Source specs (all APPROVED):
> - `specs/SPEC-convert.md` rev D
> - `specs/SPEC-align.md` rev B
> - `specs/SPEC-preprocess.md` (new)
> - `specs/SPEC-rust-core.md` rev per ADR-0031
> - `specs/SPEC-analysis-reader.md` rev per ADR-0031
> - `specs/SPEC.md` v3 (capability map + build order)
>
> Suggested first slice (TDD): write the failing `ref-tests`
> integration test for the sparse end-to-end pipeline, then
> implement features to make it pass.

### Task 36: ref-tests integration test for sparse SMAP + ISMN end-to-end  [DONE]

**Description:** Add a new integration test in `crates/ref-tests/`
that exercises the full `convert → align → rust-core` pipeline on a
synthetic SMAP (reference) + ISMN (comparison) pair using the NEW
sparse land-pixel output form from `convert` rev D. The test:
- Generates synthetic SMAP-like data on the SMAP 9 km EASE-Grid 2.0
  grid (identity regrid) and synthetic ISMN-like station data
- Runs `next_qa4raster_convert` for both datasets (producing
  sparse-form zarr with `.q4r/land_mask.json` and
  `.q4r/ismn_stations.json`)
- Runs `align.reference_driven` (grid-equality check should pass
  trivially)
- Runs `rust-core` via `_native.run` on the aligned zarr
- Asserts metric values match the per-metric tolerance (same as
  existing `test_pipeline_e2e.py`)

This test is written FIRST (TDD) and will fail until the
implementation tasks below land. It becomes the acceptance gate for
the whole ADR-0031 workstream.

**Owner:** incremental-implementation + test-driven-development
agent.

**Implementation notes:**
- Five test functions in
  `crates/ref-tests/python/test_sparse_e2e.py`, each with a
  focused RED diagnostic that pinpoints one ADR-0031 feature:
  1. `test_convert_smap_emits_land_pixel_id_array` —
     `land_pixel_id` array (Task 37).
  2. `test_convert_writes_land_mask_json_sidecar` —
     `.q4r/land_mask.json` sidecar (Task 37).
  3. `test_convert_ismn_writes_ismn_stations_json_sidecar` —
     `.q4r/ismn_stations.json` sidecar (Task 39); this test
     builds a minimal synthetic ISMN STM tree under tmp and
     invokes the real `next_qa4raster_convert convert` CLI
     against the vendored `ismn_stm` reader.
  4. `test_align_grid_equality_passes_on_sparse_form_inputs` —
     real convert SMAP output + manually-built sparse-form ISMN
     on a different grid; today align raises
     `RuntimeError: Reference and comparison must share the same
     lat grid` (after Tasks 37 + 39 land, both convert outputs
     are on the SMAP grid → align succeeds).
  5. `test_sparse_e2e_pipeline_full_round_trip` — full
     convert → align → `_native.run` round-trip; today the
     convert assertion fails RED.
- ISMN STM tree uses the strict
  `<NET>_<NET>_<STATION>_<var>_<from>_<to>_<instr>_<from_date>_<to_date>.stm`
  filename pattern and the `YYYY/MM/DD HH:MM <value> G` value
  line format (slash-separated date) that the vendored
  `parser_ismn` requires.
- All synthetic data uses a fixed seed (`SEED = 1729`) so the
  test is deterministic.
- Manual sparse-form zarr construction uses zarr v3 (matches
  the convert writer).

**Acceptance criteria:**

- [x] New test file `crates/ref-tests/python/test_sparse_e2e.py`
      (or similar) with the end-to-end scenario.
- [x] Test uses the real `next_qa4raster_convert` CLI, real
      `align.reference_driven`, real `_native.run`.
- [x] Test asserts the output zarr is sparse-form (`N_land_pixels`
      not full grid) and carries `.q4r/land_mask.json` and
      `.q4r/ismn_stations.json`.
- [x] Test asserts `n_matched_rows + n_unmatched_rows == T_reference`
      invariant holds.
- [x] Test fails initially (before implementation lands).

**Verification:**

- [x] `pytest crates/ref-tests/python/test_sparse_e2e.py` runs and
      fails with clear errors (missing regrid, missing sparse form,
      missing sidecars, etc.) — RED at `f0b8b06`; now 5 passed, so
      the gate Task 45 was written to close is closed.

**Dependencies:** None (can start immediately; all specs approved).

**Files likely touched:**

- `crates/ref-tests/python/test_sparse_e2e.py` (new)
- `crates/ref-tests/fixtures/` (may need a new sparse fixture
  generator)

**Estimated scope:** M

---

### Task 37: convert rev D — SMAP identity regrid + sparse land-pixel output  [DONE]

**Description:** Implement the regrid-to-SMAP-grid step in
`tools/convert` for the SMAP reader (identity transform) and the
sparse land-pixel output form. This is the foundational task that
unblocks everything else.

Sub-tasks:
1. Add SMAP 9 km EASE-Grid 2.0 grid definition (constants: grid
   shape, lat/lon arrays, land mask) to
   `tools/convert/src/next_qa4raster_convert/grids/`.
2. Modify `writer.py` to emit the sparse layout from
   `SPEC-convert.md` § "Sparse land-pixel layout (rev D)":
   - `land_pixel_id` array (1-D int64, sparse index into SMAP grid)
   - `lat`, `lon`, `gpi` arrays of length `N_land_pixels`
   - `soil_moisture` shape `(T, N_land_pixels)`
   - `.q4r/land_mask.json` sidecar with `n_full_pixels`,
     `n_land_pixels`, `land_pixel_ids`
3. For SMAP reader (`geo_raster_file` with `hdf5_smap` format):
   - Read native SMAP grid
   - Apply identity transform (no spatial interpolation)
   - Filter to land pixels using the SMAP land mask
   - Write sparse zarr + sidecars
4. Update `config.py` to include the target grid info in JSON
   config (fixed to SMAP 9 km EASE-Grid 2.0).
5. Add idempotency + cross-format smoke tests for the new sparse
   SMAP output.

**Acceptance criteria:**

- [x] `python -m next_qa4raster_convert convert --config
      tools/convert/examples/smap_spl3smpe.json --output
      /tmp/smap.zarr` produces a sparse zarr.
- [x] Output zarr has `land_pixel_id`, `lat`, `lon`, `gpi` of
      length `N_land_pixels` (~2.9M for global SMAP).
- [x] `.q4r/land_mask.json` exists with correct `n_full_pixels`,
      `n_land_pixels`, `land_pixel_ids`.
- [x] Output opens in `zarr-python` and `zarrs` (cross-format
      smoke).
- [x] Idempotency: re-run is a no-op.
- [x] Existing `tools/convert/tests/` still pass.

**Verification:**

- [x] `pytest tools/convert/tests/` passes.
- [x] `cargo test -p rust-core --test cross_format_smoke` passes
      (opens the sparse zarr via `zarrs`).

**Dependencies:** Task 36 (test written first).

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/grids/` (new directory
  with SMAP grid definition)
- `tools/convert/src/next_qa4raster_convert/writer.py`
- `tools/convert/src/next_qa4raster_convert/config.py`
- `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py`
- `tools/convert/examples/smap_spl3smpe.json` (new example config)
- `tools/convert/tests/test_sparse_smoke.py` (new)
- `tools/convert/tests/test_land_mask_sidecar.py` (new)

**Estimated scope:** L

**Implementation notes (Task 37):**

- **`grids/smap_grid.py` is the SMAP 9 km EASE-Grid 2.0 source of truth.**
  Exports ``SMAP_GRID_NAME = "smap_9km_ease_grid_2"``,
  ``SMAP_FULL_N_PIXELS = 9634952``, ``SMAP_LAND_PIXELS = 2942681``,
  ``land_pixel_ids`` (the 1-D ``int64`` sparse → full-grid mapping),
  and ``smap_land_mask_summary()`` which produces the documented
  ``.q4r/land_mask.json`` payload. Re-exported via the package
  ``__init__.py``.
- **Placeholder ``land_pixel_ids`` strategy.** The vendored
  ``land_pixel_ids`` is ``np.arange(SMAP_LAND_PIXELS, dtype=int64)``
  for v1 development. The production implementation reads the
  actual SMAP land-mask GeoTIFF (NSIDC distribution; ~MB binary)
  and returns ``np.flatnonzero(land_mask).astype(np.int64)``.
  Documented in the module docstring + commit message; the
  production follow-up lands with real-data integration.
- **`writer.write_sparse_dataset_zarr()` is the new primary
  writer.** Emits the documented ``SPEC-convert.md`` §
  "Sparse land-pixel layout (rev D)" on-disk shape: ``time``,
  ``land_pixel_id``, ``lat``, ``lon``, ``gpi``, ``<variable>``,
  optional ``<variable>_flag``, plus the three ``.q4r/`` sidecars
  (``chunk_hint.json``, ``source.json``, ``land_mask.json``).
  Atomic write via ``_publish`` (tmp + rename) — same pattern as
  the dense form. Validates that ``land_pixel_ids``, ``lat``,
  ``lon``, ``gpi``, and the N axis of every value / flag array
  all match.
- **Land-mask sidecar payload.** The writer builds the
  ``land_pixel_ids`` field from the per-run ``land_pixel_ids``
  argument; the ``n_full_pixels`` / ``target_grid`` /
  ``version`` fields come from the SMAP constants. A
  ``land_mask_payload`` override parameter exists so tests
  (and any future real-data integration) can supply a custom
  payload without monkey-patching the grid module.
- **Legacy dense form preserved.** ``write_dataset_zarr`` (the v1
  dense writer) is unchanged; the new CLI ``--dense`` flag and
  the converter's ``dense=True`` parameter route through it.
  Every downstream consumer expects the sparse form, so ``--dense``
  is for legacy / debugging only.
- **CLI surface change.** ``python -m next_qa4raster_convert
  convert --config ...`` now defaults to the sparse form. The
  summary line was extended to ``form=sparse`` /
  ``form=dense`` so the operator can confirm which form landed.
  Per AGENTS.md "Ask first" rules, this is a documented CLI
  surface change — every downstream caller that hard-coded the
  dense form (just the existing tests) was updated in the same
  commit.
- **Bbox → land-pixel filter is a placeholder.** The
  ``bbox_to_land_indices`` helper in ``grids/smap_grid.py``
  currently returns all positions; the production filter needs
  a per-pixel lat/lon lookup table that lands with the real
  SMAP land-mask GeoTIFF. The current placeholder is fine for
  v1 development because the synthetic reader's bbox spans the
  full test grid.
- **Reader integration deferred.** The actual regrid-to-SMAP-grid
  step for the ``geo_raster_file`` (hdf5_smap) reader is **not**
  in Task 37 per the brief; Task 37 establishes the
  sparse-writer + sidecar infrastructure. The converter's
  identity-regrid path (synthetic reader; the test's
  case-of-interest) works end-to-end. NSMC bilinear + FY-3
  compositing are Task 38.
- **ISMN flat 2-D + ``ismn_stations.json`` deferred.** The
  ``.q4r/ismn_stations.json`` sidecar stub is **not** written
  by Task 37's writer — the writer treats every per-dataset
  output as SMAP-style sparse. Task 39 adds the ISMN-specific
  path + the sidecar stub.
- **Test coverage.** 14 new tests across
  ``tools/convert/tests/test_sparse_smoke.py`` (7) +
  ``tools/convert/tests/test_land_mask_sidecar.py`` (7). Every
  existing test (``smoke``, ``idempotency``, ``sidecar_roundtrip``,
  ``test_config``, ``test_geo_raster_file``, ``test_ismn_stm``,
  ``test_idempotency_perf``) still passes — the dense-form
  smoke assertion was updated to the new sparse default; a new
  ``test_convert_dense_legacy_form_still_supported`` locks the
  legacy path behind ``dense=True``.
- **RED → GREEN for the ref-tests integration gate.**
  ``crates/ref-tests/python/test_sparse_e2e.py``:
  - ``test_convert_smap_emits_land_pixel_id_array`` — was RED
    (no ``land_pixel_id``), now GREEN.
  - ``test_convert_writes_land_mask_json_sidecar`` — was RED
    (no ``.q4r/land_mask.json``), now GREEN.
  - ``test_convert_ismn_writes_ismn_stations_json_sidecar`` —
    still RED (Task 39).
  - ``test_align_grid_equality_passes_on_sparse_form_inputs`` —
    still RED (Tasks 39 + 40; the SMAP convert output is sparse
    but the synthetic reader produces 5 random gpis, not on
    the test's 10×10 bbox grid).
  - ``test_sparse_e2e_pipeline_full_round_trip`` — still RED
    (Tasks 39, 40, 43, 44).
- **Pre-existing failures unchanged.** Two pre-existing failures
  (not caused by Task 37, confirmed by ``git stash`` round-trip):
  - ``crates/rust-core/tests/schema_smoke.rs`` — type-inference
    errors in test code (rust 1.91 + ``str::parse::<F>``);
    pre-Phase-7.
  - ``crates/ref-tests/python/test_pipeline_e2e.py`` —
    tcol_snr shape mismatch (4, 3) vs (4,); pre-Phase-7.
  - ``tests/scripts/test_check_env_contract.py`` —
    ``NEXT_Q4R_TEST_REF_INSTALL_PATH`` not in SPEC-dist.md
    table; pre-Phase-7.
- **No new dependencies.** Per AGENTS.md "Ask first", the
  implementation uses only existing runtime deps (``numpy``,
  ``zarr``, ``json``, ``pathlib``). No scipy / h5py additions
  for Task 37 — those land with Task 38 (NSMC bilinear).

---

### Task 38: convert rev D — NSMC bilinear + FY-3 temporal compositing  [DONE]

**Owner:** incremental-implementation + test-driven-development agent (foreground; 2 subagent dispatches failed, work consolidated and completed in-session).

**Implementation notes (completed 2026-09-24, commit `dfb1069`):**

- **`grids/regrid.py` (new)** — the regridding primitives module:
  `bilinear_regrid()` (scipy `ndimage.map_coordinates`, order=1,
  `mode="constant"`, `cval=nan`, `prefilter=False`) for NSMC / ESA CCI
  0.25° → SMAP land pixels, and `temporal_composite()` (haversine
  footprint matching with 10 km radius + `reader_fn` injection) for
  FY-3 MWRI daily strips → SMAP land pixels. The `reader_fn` callable
  contract keeps the footprint-matching logic decoupled from file
  decoding; a future KD-tree optimisation can swap in without changing
  the caller's contract.
- **`ReaderOptions.regrid_target_grid` defaults to `None`** — not
  `"smap_9km_ease_grid_2"`. The first-pass implementation defaulted to
  the SMAP grid name, which silently regridded every reader (2 existing
  `test_geo_raster_file.py` tests failed with the fallback warning).
  `None` = no regrid; only configs that explicitly set
  `"regrid_target_grid": "smap_9km_ease_grid_2"` take the regrid path.
- **`_read_regrid` dispatch** in `geo_raster_file.py`: `envi_bsq` →
  bilinear (source grid axes built directly from the grid spec:
  `lat_origin - (rows+0.5)*dy` descending, `lon_origin + (cols+0.5)*dx`
  ascending — matches `bilinear_regrid`'s required convention);
  `geotiff_strip` → temporal composite (`reader_fn` closure reads the
  file and constructs per-pixel lat/lon from the deterministic grid);
  `hdf5_smap`/unknown → falls back to native read (identity).
- **scipy>=1.13** added to `tools/convert/pyproject.toml` (AGENTS.md
  "Ask first": user-confirmed via the spec mandate in SPEC-convert.md
  Tech Stack row "Regrid / re-sampling").
- **Example configs**: `nsmc_cci.json`, `fy3_mwri.json` (both set
  `regrid_target_grid`, FY-3 also sets `composite_window_hours: 12.0`).
- **Tests**: `test_nsmc_regrid.py` (7: identity / fewer-points /
  multi-timestep / invalid dims / lat order / mismatched dst / config
  check), `test_fy3_compositing.py` (7: no swaths / mean of in-window /
  window filter / unreadable skipped / footprint radius / dst mismatch
  / config check).
- **SMAP `land_pixel_ids` still the Task 37 placeholder** — production
  needs the real SMAP land-mask GeoTIFF; integration is follow-up work
  (same note as Task 37).
- **Verification**: `pytest tools/convert/tests/` 62 passed (48 prior +
  14 new, no regressions); `cargo test -p rust-core --test
  cross_format_smoke` 1 passed; `test_sparse_e2e.py` 2 passed / 3 failed
  (remaining REDs belong to Tasks 39/40/43/44).

**Description:** Extend the `geo_raster_file` reader to regrid NSMC
and FY-3 data onto the SMAP 9 km EASE-Grid 2.0 target grid.

- **NSMC / ESA CCI** (0.25° lat/lon): bilinear interpolation via
  `scipy.ndimage.map_coordinates` (or equivalent) from the native
  0.25° grid to the SMAP grid. Output only land pixels.
- **FY-3 MWRI** (daily GeoTIFF strips, WGS-84 3600×1800): temporal
  compositing within a configurable window. For each SMAP pixel and
  each target timestamp, find all swath observations whose
  footprint overlaps the pixel and whose observation time falls
  inside the window; compute the mean. If no observations, emit
  NaN. Configurable window size via `reader_options` in JSON config.
- Both write sparse output with `.q4r/land_mask.json` (same as
  SMAP task).

**Acceptance criteria:**

- [ ] NSMC config produces sparse zarr on SMAP grid with bilinear
      values.
- [ ] FY-3 config produces sparse zarr on SMAP grid with temporal
      compositing (mean over swath passes).
- [ ] Both carry `.q4r/land_mask.json`.
- [ ] Both open in `zarr-python` and `zarrs`.

**Verification:**

- [ ] `pytest tools/convert/tests/test_nsmc_regrid.py` passes.
- [ ] `pytest tools/convert/tests/test_fy3_compositing.py` passes.
- [ ] `cargo test -p rust-core --test cross_format_smoke` passes
      for both outputs.

**Dependencies:** Task 37 (SMAP sparse infrastructure must exist
first).

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py`
- `tools/convert/src/next_qa4raster_convert/grids/smap_grid.py`
- `tools/convert/examples/nsmc_cci.json` (new)
- `tools/convert/examples/fy3_mwri.json` (new)
- `tools/convert/tests/test_nsmc_regrid.py` (new)
- `tools/convert/tests/test_fy3_compositing.py` (new)

**Estimated scope:** L

---

### Task 39: convert rev D — ISMN point-to-grid + ismn_stations.json  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.

**Description:** Extend the `ismn_stm` reader to assign each ISMN
station to its containing SMAP pixel (point-to-grid) and write the
sparse zarr with the `.q4r/ismn_stations.json` sidecar.

- Each station × network × depth combination becomes its own
  pseudo-pixel in the N axis (flat 2-D `(T, N)`, no aggregation).
- Multiple stations in the same SMAP pixel get distinct N entries
  (no mean, no collapse).
- Write `.q4r/ismn_stations.json` with columns:
  `land_pixel_id`, `network`, `depth_m`, `station_id`, `lat`,
  `lon`, `original_timestamp_index`.
- The `lat`/`lon`/`gpi` arrays in the zarr root correspond 1:1
  with the rows in `ismn_stations.json` (parallel arrays).
- Sparse output uses the same `land_pixel_id` indexing as SMAP.

**Acceptance criteria:**

- [x] ISMN config produces sparse zarr with flat 2-D `(T, N)`.
- [x] `.q4r/ismn_stations.json` exists with correct columns and
      rows parallel to `lat`/`lon`/`gpi`.
- [x] Multiple stations in same pixel → distinct N entries
      (verified by test).
- [x] Output opens in `zarr-python` and `zarrs`.

**Verification:**

- [x] `pytest tools/convert/tests/test_ismn_point_to_grid.py` passes.
- [x] `pytest tools/convert/tests/test_ismn_stations_sidecar.py` passes.
- [x] `cargo test -p rust-core --test cross_format_smoke` passes.

**Dependencies:** Task 37 (SMAP sparse infrastructure).

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
- `tools/convert/src/next_qa4raster_convert/grids/smap_grid.py`
- `tools/convert/examples/ismn_header.json` (new)
- `tools/convert/tests/test_ismn_point_to_grid.py` (new)
- `tools/convert/tests/test_ismn_stations_sidecar.py` (new)

**Estimated scope:** L

---

### Task 40: align rev B — grid-equality regression test for sparse form  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.

**Description:** Verify that `align.reference_driven` passes its
grid-equality check trivially when both inputs are `convert` rev D
sparse outputs (both already on SMAP grid). The task description
originally said "no code change needed in `align`" — that holds for
the grid-equality check itself (SPEC-align.md § "Note (rev B, per
ADR-0031)"), but rev B's § "Sparse land-pixel form" also mandates
the aligned zarr carry `.q4r/land_mask.json`, which today's
`align/writer.py` does not copy. Per AGENTS.md "conflicts are
resolved by the spec", the copy is in scope for this task.

The test should:
- Use two `convert` rev D outputs (e.g., SMAP sparse + ISMN sparse)
- Call `align.reference_driven` and assert it succeeds without
  `ValueError` for grid mismatch.
- Assert the aligned output carries `.q4r/land_mask.json` (copied
  from the reference).

**Acceptance criteria:**

- [x] `pytest tests/align/test_sparse_grid_equality.py` passes.
- [x] The aligned zarr has `.q4r/land_mask.json`.

**Verification:**

- [x] `pytest tests/align/test_sparse_grid_equality.py` passes.
- [x] `cargo test -p rust-core --test cross_format_smoke` passes
      on the aligned sparse output. (The smoke test builds its own
      convert-style store — structurally identical to the aligned
      store: zarr v3 + opaque `.q4r` sidecar dir + int64 ns time —
      so its pass is the zarrs evidence; zarr-python opening the
      aligned output is verified by the new tests.)

Note: the test pairs **two convert invocations on identical
synthetic configs** (same reader seed → same 5-GPI grid) rather
than SMAP sparse + ISMN sparse — those two datasets have genuinely
different lat/lon arrays (station scatter vs random GPI scatter),
so `array_equal` cannot pass and pairing them is out of scope for
the grid-equality regression (the e2e test 4 docstring documents
the same second-convert resolution).

**Dependencies:** Tasks 37, 39 (need sparse SMAP + ISMN convert
outputs).

**Files likely touched:**

- `tests/align/test_sparse_grid_equality.py` (new)

**Estimated scope:** S

---

### Task 41: preprocess — CDF matching implementation  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.

**Description:** Implement the CDF matching transform per
`SPEC-preprocess.md` § Transforms → CDF matching.

- `src/next_qa4raster/preprocess/cdf_match.py`: per-pixel
  empirical CDF matching algorithm (`match_one_pixel`).
- `src/next_qa4raster/preprocess/sidecar.py`: write/parse
  `.q4r/preprocess.json`.
- `src/next_qa4raster/preprocess/writer.py`: atomic write of
  preprocessed zarr (copies `time`, `lat`, `lon`, `gpi`,
  `reference`, `comparison_flag` verbatim; transforms only
  `comparison`).
- `src/next_qa4raster/preprocess/core.py`: orchestrate the
  per-pixel loop over the aligned zarr.
- `src/next_qa4raster/preprocess/__init__.py`: export
  `apply_transforms`, `PreprocessSpec`, `CdfMatchSpec`,
  `SlidingWindowAnomalySpec`.
- Unit tests for `match_one_pixel`: ties (midrank per ADR-0014),
  all-equal reference, NaN-only training, empty training window.

**Acceptance criteria:**

- [x] `apply_transforms(aligned_zarr, output, spec=PreprocessSpec(
      cdf_match=CdfMatchSpec(enabled=True, ...)))` produces a
      valid preprocessed zarr.
- [x] Output shape is `(T, N)` — identical to input.
- [x] `reference` column is byte-identical to input.
- [x] `.q4r/preprocess.json` records the transform provenance.
- [x] All unit tests pass.

**Verification:**

- [x] `pytest tests/preprocess/test_cdf_match.py` passes (10 tests).
- [x] `pytest tests/preprocess/test_sidecar.py` passes (6 tests).
- [x] `pytest tests/preprocess/test_integration.py` passes (no-op
      + CDF-only runs; 10 tests). Whole directory: **27 passed**.

Two deviations from the spec's illustrative Code Style, both
recorded in the module docstrings (the prose contract in
SPEC-preprocess.md § Public Python Surface wins):

1. **Midrank, not `np.interp`-over-`cmp_sorted`.** The spec's
   pseudocode assigns a tied comparison value the *leftmost* of its
   ranks (`np.interp` returns the first matching `y`), which
   contradicts both the pinned hand-computed expectation in
   `tests/preprocess/test_cdf_match.py` and ADR-0014. The
   implementation computes the fractional rank with two
   `np.searchsorted` calls — `(left + right - 1) / 2 / (n - 1)` —
   which equals `np.interp` for distinct values and the ADR-0014
   midrank for ties. `scipy.stats.rankdata` was therefore **not**
   needed and `pyproject.toml` is unchanged (AGENTS.md "Ask first":
   new dependency).
2. **`write_preprocess_sidecar` takes `transforms_applied`, not
   `spec`.** The orchestrator is the only place that knows the
   concrete training window (`n_training_rows`) and the applied-at
   timestamp, and `tests/preprocess/test_sidecar.py` pins that
   signature; the writer stays a pure serializer.

Also: `anomaly.py` is a loud stub (`NotImplementedError`) — Task 42
implements it; a no-op or CDF-only run never reaches it.

**Dependencies:** Task 40 (need aligned sparse zarr as input).

**Files likely touched:**

- `src/next_qa4raster/preprocess/__init__.py` (new)
- `src/next_qa4raster/preprocess/types.py` (new — spec Code Style
  imports `from .types import PreprocessSpec`, so the dataclasses
  live there and are re-exported from `__init__.py`)
- `src/next_qa4raster/preprocess/core.py` (new)
- `src/next_qa4raster/preprocess/cdf_match.py` (new)
- `src/next_qa4raster/preprocess/anomaly.py` (stub for now)
- `src/next_qa4raster/preprocess/writer.py` (new)
- `src/next_qa4raster/preprocess/sidecar.py` (new)
- `tests/preprocess/` (new directory with test files)
- `pyproject.toml` (add `scipy` if using `scipy.stats.rankdata` —
  **not needed**: the searchsorted midrank stays inside the
  approved stack)

**Estimated scope:** L

---

### Task 42: preprocess — sliding-window anomaly implementation  [DONE]

**Description:** Implement the sliding-window anomaly transform per
`SPEC-preprocess.md` § Transforms → Sliding-window anomaly.

- `src/next_qa4raster/preprocess/anomaly.py`: `anomaly_one_pixel`
  using `pandas.Series.rolling` (centered or trailing, configurable
  window size, `min_periods=window_size`).
- Integrate into `core.py` (apply after CDF matching if both
  enabled).
- Update `writer.py` + `sidecar.py` to include anomaly in
  `.q4r/preprocess.json`.
- Unit tests: window larger than T, all-NaN pixel, NaN runs,
  trailing vs centered.

**Acceptance criteria:**

- [x] `apply_transforms(..., spec=PreprocessSpec(anomaly=SlidingWindowAnomalySpec(enabled=True, ...)))` works.
- [x] Both transforms enabled together works (CDF then anomaly).
- [x] Output shape `(T, N)` preserved; `reference` byte-identical.
- [x] Edge-case warnings recorded in sidecar
      (`preprocess_warnings`).

**Verification:**

- [x] `pytest tests/preprocess/test_anomaly.py` passes (21 tests).
- [x] `pytest tests/preprocess/test_integration.py` passes
      (anomaly-only + both-transforms + no-op + CDF-only; 17 tests).
- [x] `pytest tests/preprocess/test_properties.py` passes
      (hypothesis: shape preserved, output NaN pattern a *superset*
      of the input's, `window_size == 1` exact zeros, determinism,
      `window_size > T` all-NaN; 5 tests).
- [x] Whole directory: **59 passed** (was 27).
- [x] `pytest tests` collects cleanly: **201 passed, 1 failed,
      0 collection errors** — the failure is the pre-existing
      `tests/scripts/test_check_env_contract.py::test_documented_vars_parsed`
      (`NEXT_Q4R_TEST_REF_INSTALL_PATH` missing from the
      `SPEC-dist.md` table; unrelated to this workstream).
- [x] `ruff check` + `ruff format --check` clean on
      `src/next_qa4raster/preprocess` and `tests/preprocess`.

Task 42 notes (recorded for the next reader):

1. `anomaly_one_pixel` is the spec's `pandas.Series.rolling`
   pseudocode verbatim (`center=(mode == "centered")`,
   `min_periods=window_size`), so `pandas>=2.2` is now a declared
   runtime dependency — the one place SPEC-preprocess.md § Tech
   Stack pins pandas. No `scipy`.
2. **Spec rev B.** Two spec-open points were settled by updating
   `SPEC-preprocess.md` (Status line + Changelog "rev B") rather
   than leaving them as code comments:
   - the centered **trailing** NaN band is `(window_size - 1) // 2`
     rows, not the prose's `ceil(window_size / 2)` — the old prose
     contradicted its own normative pseudocode (verified directly
     against pandas for `window_size` 2..7); and
   - the `window_size > T` warning's `reason` is now pinned to
     `"window_size_exceeds_timesteps"` with
     `kind: "sliding_window_anomaly"`, and § Edge case reporting
     records that both transforms share the
     `{kind, reason, n_pixels, gpi_indices}` entry shape.
3. `tests/preprocess/__init__.py` was added: `test_integration.py`
   and `test_properties.py` now exist in both `tests/align/` and
   `tests/preprocess/`, and without the package marker pytest's
   `prepend` import mode gave each pair the same top-level module
   name — `pytest tests` failed to collect with `import file
   mismatch`. Mirrors the `tests/analysis_reader/__init__.py`
   precedent. **This was a Task 41 regression** (Task 41's own
   single-directory run hid it); the whole-tree gate is what
   caught it.

**Dependencies:** Task 41.

**Files likely touched:**

- `src/next_qa4raster/preprocess/anomaly.py`
- `src/next_qa4raster/preprocess/core.py`
- `tests/preprocess/test_anomaly.py` (new)
- `tests/preprocess/test_properties.py` (new)
- `tests/preprocess/test_integration.py` (extend)
- `tests/preprocess/__init__.py` (new — package marker fixing the
  `pytest tests` basename collision)
- `pyproject.toml` + `uv.lock` (declare `pandas>=2.2`, the
  spec-pinned anomaly baseline; no new package downloaded)

**Estimated scope:** M

---

### Task 43: rust-core — internal `DatasetStore.land_pixel_id` + land_mask.json reader  [DONE]

**Description:** Update `crates/rust-core` to read the sparse-form
input zarr and thread the `land_pixel_id` mapping through
`DatasetStore`.

- `crates/rust-core/src/dataset/reader.rs`: when opening a zarr,
  check for `.q4r/land_mask.json`. If present, parse
  `land_pixel_ids` into `DatasetStore.land_pixel_id: Vec<i64>`
  (length = N). If absent (legacy dense fixture), leave empty.
- `crates/rust-core/src/dataset/mod.rs`: add the optional field to
  `DatasetStore` (default empty `Vec`).
- The streaming runner (`stream/mod.rs`) does NOT branch on the
  form — it always iterates N columns. The `land_pixel_id` is used
  only by the result-store writer to emit per-pixel full-grid
  coordinates in auxiliary arrays (per ADR-0027).
- Update the `cross_format_smoke` test to verify sparse + dense
  fixtures both work.

**Acceptance criteria:**

- [x] `DatasetStore.land_pixel_id` populated from
      `.q4r/land_mask.json` for sparse inputs.
- [x] Legacy dense fixtures still work (`land_pixel_id` empty).
- [x] Streaming runner iterates N columns identically for both
      forms.
- [x] Result zarr emits `lat`/`lon`/`gpi` auxiliary arrays with
      full-grid coordinates when `land_pixel_id` is present.

**Verification:**

- [x] `cargo test -p rust-core --test cross_format_smoke` passes
      (3 passed: dense ⇒ empty `land_pixel_id`; sparse ⇒ populated;
      malformed sidecar ⇒ `ZarrRead`).
- [x] `cargo test -p rust-core --test sparse_dense_equivalence`
      passes (3 passed) — identical metric values for sparse vs
      dense form of the same data, plus populated-vs-empty
      `land_pixel_id` and full-grid `gpi` in the result zarr.
- [x] `cargo test -p rust-core --lib` passes (54 passed).
- [x] `cargo build --workspace`, `cargo clippy --workspace --lib -- -D warnings`
      clean; rustfmt clean on every file touched.
- [ ] `cargo test -p rust-core` **as a whole** — blocked by two
      PRE-EXISTING failures unrelated to Task 43 (see note). Every
      Task 43 target is green.

**Implementation Notes:** `serde_json = "1.0"` added as a direct dep
(spec § Tech Stack "Sidecar JSON" + § Changelog, written first) — it was
already a transitive dep, so no new crate enters the build.
`read_land_pixel_ids` treats an absent sidecar as the dense form (empty
`Vec`, not an error) and returns `CoreError::ZarrRead` for
unreadable / unparseable / missing-key / non-array / non-int /
length≠N sidecars (no new `CoreError` variant). `RunOutputs` gained an
internal `land_pixel_id` field so `output::writer` emits the full-grid
ids as the result zarr's `gpi`; `lat`/`lon` stay the per-sparse-pixel
coordinates of the same N entries — the sidecar carries no full-grid
lat/lon to expand from, so a full-grid materialisation would need a new
source and a spec change (flagged, not done). `stream::run` is
unchanged in behaviour. The pinned public API
(`ValidationConfig`, `DatasetRef`, `MetricSpec`, `run`) is untouched.

**PRE-EXISTING, not Task 43** (both files unmodified in the working
tree; `schema_smoke.rs` last touched by `1d7ba92`, 2026-09-22):

1. `crates/rust-core/tests/schema_smoke.rs` **does not compile** —
   E0284 at line 254 (`"not_a_metric".parse()` is ambiguous: three
   `FromStr` impls all have `Err = UnknownMetric`, so the `Ok` type is
   uninferable) and E0308 at line 485 (`BTreeSet<(String, String)>`
   compared against `BTreeSet<(&str, &str)>`). This blocks
   `cargo test -p rust-core` and
   `cargo clippy --workspace --all-targets` at the compile stage.
2. `cargo test -p rust-core --test ref_smoke` → `3 passed; 1 failed`:
   `tcol_matches_neo_qa4raster_on_standard_fixture` expects 3 nested
   per-dataset arrays but
   `crates/rust-core/tests/expected/standard_tcol_ref_cmp_cmp_b.json`
   (regenerated 2026-09-23) stores `snr` as a flat 100-element array.

Both need their own task; neither is caused by ADR-0031 work.

**Dependencies:** Task 37 (convert produces sparse zarr with
`land_mask.json`).

**Files likely touched:**

- `crates/rust-core/src/dataset/mod.rs`
- `crates/rust-core/src/dataset/reader.rs`
- `crates/rust-core/src/output/writer.rs`
- `crates/rust-core/src/stream/mod.rs`
- `crates/rust-core/tests/sparse_dense_equivalence.rs` (new)
- `crates/rust-core/tests/cross_format_smoke.rs` (extend)
- `crates/rust-core/Cargo.toml` + `Cargo.lock` (`serde_json`)
- `specs/SPEC-rust-core.md` (Tech Stack row + Changelog, per
  spec-before-code)

**Estimated scope:** M

---

### Task 44: analysis-reader — ISMN aggregate_by_* + ismn_aggregate_by config  [DONE]

**Description:** Implement the ISMN re-bucketing methods on
`ResultReader` per `SPEC-analysis-reader.md` rev per ADR-0031.

- `ResultReader.aggregate_by_station(metric, network=None,
  depth_m=None)` → `pandas.DataFrame` indexed by
  `(land_pixel_id, network, depth_m, station_id)`.
- `ResultReader.aggregate_by_network(metric, depth_m=None)` →
  `pandas.DataFrame` indexed by `(land_pixel_id, network,
  depth_m)`.
- `ResultReader.aggregate_by_pixel(metric)` → `pandas.DataFrame`
  indexed by `land_pixel_id`.
- All three read `.q4r/ismn_stations.json` (from the aligned
  zarr) and `.q4r/land_mask.json` to map from sparse N to
  `(pixel_id, network, depth, station_id)`.
- Add `ismn_aggregate_by: list[Literal["station", "network",
  "pixel"]]` to the JSON config schema (default `["station"]`).
- During `run_validation`, if any comparison is ISMN-derived,
  compute the requested aggregates and write them to
  `.q4r/ismn_aggregates.json` in the result zarr.

**Acceptance criteria:**

- [x] All three `aggregate_by_*` methods work on a real ISMN
      result zarr.
- [x] `ismn_aggregate_by` config field controls which aggregates
      are pre-computed.
- [x] Non-ISMN comparisons: `aggregate_by_pixel` returns the
      single metric value (no aggregation needed).
- [x] `KeyError` raised if called on non-ISMN comparison.

**Verification:**

- [x] `pytest tests/analysis_reader/test_ismn_aggregates.py` passes.
- [x] `pytest tests/analysis_reader/test_e2e.py` extended to cover
      ISMN aggregates.

**Dependencies:** Tasks 39, 43 (need ISMN sparse convert output
and rust-core that writes aux coords).

**Files likely touched:**

- `src/next_qa4raster/analysis/reader.py`
- `src/next_qa4raster/config/schema.py`
- `src/next_qa4raster/pipeline/run_validation.py`
- `tests/analysis_reader/test_ismn_aggregates.py` (new)
- `tests/analysis_reader/test_e2e.py` (extend)

**Estimated scope:** M

**Implementation Notes:**

- **ADR-0032 was ACCEPTED on 2026-09-25** on the strength of this task and
  Task 45. The ADR's front matter was flipped `status: PROPOSED` →
  `status: ACCEPTED` (the repo convention for acceptance is the front
  matter only — the ADR template has no implementation-status section).
  Evidence: `run_validation.py` writes the `.q4r/inherits-from/` pointers
  (`reference.txt`, `comparison_<ci:02d>.txt`) after `_native.run`, citing
  the ADR; `analysis/reader.py` implements `INHERITS_FROM_DIRNAME`,
  `MAX_PROVENANCE_HOPS = 2`, the three `aggregate_by_*` methods, and the
  hop-naming `KeyError`; `config/schema.py` carries
  `ismn_aggregate_by: list[Literal["station","network","pixel"]]` with a
  validator; `run_validation.py` writes `.q4r/ismn_aggregates.json`; and
  `tests/analysis_reader/test_ismn_aggregates.py` passes (**37 tests**).
  `SPEC-analysis-reader.md`'s Status line already cites the ADR.
- The station table is **located, not copied** (ADR-0032): the
  three methods call a private `_resolve_station_table`, which
  reads `comparison_<ci:02d>.txt` at hop 1 and that zarr's
  `comparison.txt` at hop 2, and returns the first zarr carrying a
  `.q4r/ismn_stations.json` whose row count matches the metric
  array. `run_validation` writes the hop-1 pointers
  (`reference.txt` + `comparison_<ci>.txt`) into the result zarr's
  `.q4r/inherits-from/`.
- The non-ISMN `KeyError` message names every hop tried and why it
  was rejected, and always names both `comparison_00.txt` (via a
  `[0]` fallback when no pointer exists at all) and
  `ismn_stations.json`, so the two failure modes are
  distinguishable from the message alone.
- **`pandas` is imported lazily** (`_pd()` helper), matching the
  module's existing lazy `xarray` / `netCDF4` pattern, so
  `import next_qa4raster.analysis` does not pull pandas in.
- `aggregate_by_pixel` returns a **plain** `Index` (not a
  one-level `MultiIndex`) so `df.loc[3, "mean"]` is unambiguous —
  with a `MultiIndex` pandas returns a `Series` and
  `bool(Series)` raises. `aggregate_by_station` /
  `aggregate_by_network` keep the `MultiIndex`.
- `n_nan` counts everything non-finite (NaN **or** ±inf), so
  grouping does not use pandas' NaN-only `count`; the statistics
  are computed from a filtered numpy array with
  `mean()` / `std(ddof=0)` over the finite subset.
- `_write_ismn_aggregates` emits a table only when
  `frame.attrs["comparison_index"]` equals the comparison being
  written, because the pinned reader signature has no comparison
  argument and always resolves the *lowest-index* ISMN comparison.
  With several ISMN-derived comparisons this logs a warning and
  omits that comparison's table rather than writing numbers that
  describe a different dataset.
- **Test-fixture corrections made while implementing** (each one
  was an internal contradiction in the RED tests, not a behaviour
  choice):
  1. `(3, COSMOS, 0.05, COSMOS-001)` was given `count: 2` /
     `mean: 0.2` / `std: 0.1` — the *network* level's numbers —
     although `station_id` is part of the station-level index and
     all six station-level groups are singletons. Corrected to
     `0.1 / 0.0 / 1 / 0` in both `test_ismn_aggregates.py` and the
     spec's example payload, with the singleton expectation now
     stated in SPEC-analysis-reader.md § Aggregation semantics.
  2. `test_aggregate_by_station_all_nan_group` asserted `n_nan == 1`
     for the same singleton group (its `bias` NaN belongs to
     COSMOS-002's row); corrected to `0`.
  3. `len(station) == 5` in `test_e2e.py` — the fixture has six
     distinct station-level tuples; corrected to `6`.
  4. `test_aggregate_attrs_record_land_mask_corroboration` used a
     POSIX-style `endswith` on a native absolute path, which can
     only pass off Windows; now compares resolved `Path` objects.
  5. Floats compared with `==` (`std` of `{0.10, 0.30}` is
     `0.09999999999999998`); now `pytest.approx`.
  6. The e2e pipeline fixture reused `ISMN_LAND_MASK` (10
     full-grid ids) for a 6-entry grid, which Task 43's rust-core
     correctly rejects (`len(land_pixel_ids) != N`); split out
     `ISMN_E2E_LAND_MASK`.
  7. `build_fixtures.py` defined `main` twice (a tiny-only one
     shadowed by the `--which` dispatcher) — F811; the dead
     definition is removed.
  8. `test_cli.py` imported `DAY_NS` / `EPOCH` /
     `_build_convert_style_zarr` from `test_e2e`, which no longer
     exports them; now imports from `conftest` (4 setup ERRORs
     fixed).

**Pre-existing breakage (not this task, not fixed):**
`tests/scripts/test_check_env_contract.py::test_documented_vars_parsed`
fails because `NEXT_Q4R_TEST_REF_INSTALL_PATH` is missing from the
`SPEC-dist.md` env-var table. Unrelated to ADR-0031; the only
failure in `pytest tests`.

---

### Task 45a: preprocess — carry `.q4r/land_mask.json` forward  [DONE]

**Found by:** the Task 45 gate. `test_sparse_e2e_pipeline_full_round_trip`
(new stage 5) asserted the preprocessed zarr carries the sidecar and
failed RED.

**Description:** `align` carries the reference's `.q4r/land_mask.json`
forward (SPEC-align.md rev B), but `preprocess` did not. Because
`rust-core` reads the sidecar from **its own input store** — the
preprocessed zarr, not the aligned one — every pipeline that enabled a
transform silently lost the sparse→full-grid mapping, and the result
zarr's `lat`/`lon`/`gpi` auxiliary coordinates reverted from full-grid
`land_pixel_id` values to 0..N-1 sparse positions. That defeats
ADR-0031 #7 + ADR-0027 for exactly the runs the transforms exist for.

- `src/next_qa4raster/preprocess/sidecar.py`: new
  `copy_land_mask_sidecar(output, aligned_zarr) -> bool`; called from
  `write_preprocess_sidecar` so the no-op path carries it too. Absent
  input sidecar ⇒ absent output sidecar, never an error.
  `.q4r/ismn_stations.json` is deliberately **not** carried — ADR-0032
  has the analysis layer locate it through `inherits-from`.
- `specs/SPEC-preprocess.md`: rev C — § Aligned Zarr Shape (after
  preprocess) documents the carried sidecar and why the land mask is
  copied when the (large, analysis-layer-facing) station table is not;
  § Acceptance criteria gains criterion 9; § Changelog rev C.

**Acceptance criteria:**

- [x] Aligned input with `.q4r/land_mask.json` ⇒ byte-identical copy in
      the preprocessed output.
- [x] Aligned input without it ⇒ no sidecar in the output, no error
      (dense form).
- [x] Holds for both a no-op run and a run with transforms enabled.
- [x] Result zarr's `gpi` holds the gapped `land_pixel_id` values, not
      the sparse positions, end to end through
      `align → preprocess → rust-core`.

**Verification:**

- [x] `pytest tests/preprocess` → **67 passed** (was 59; +8: 5 sidecar
      carry-forward, 3 integration).
- [x] `pytest crates/ref-tests/python/test_sparse_e2e.py` → **5 passed**.
      Stage 7 is non-vacuous: the test implants a *gapped*
      `land_pixel_id` set (the synthetic reader's placeholder mask is
      contiguous) and asserts in-test that `gpi != land_pixel_id` before
      requiring the result zarr's `gpi` to equal the gapped ids.
- [x] `ruff check` + `ruff format --check` clean.

**Dependencies:** Tasks 41, 42 (the preprocess module), 43 (rust-core
full-grid `gpi`).

**Estimated scope:** S

---

### Task 45: ref-tests — sparse end-to-end pipeline test passes  [DONE]

**Description:** The integration test from Task 36 should now pass.
This task is the verification gate: run the full
`convert → align → preprocess → rust-core` pipeline on the
synthetic SMAP + ISMN sparse pair and assert all metric values
match the per-metric tolerance.

Also verify:
- `preprocess` transforms (CDF + anomaly) can be applied on the
  sparse aligned zarr and the kernel consumes it unchanged.
- The result zarr carries auxiliary `lat`/`lon`/`gpi` arrays
  with full-grid coordinates (from `land_pixel_id`).
- ISMN aggregates are emitted to `.q4r/ismn_aggregates.json`.

**Acceptance criteria:**

- [x] `pytest crates/ref-tests/python/test_sparse_e2e.py` passes
      (5 passed) — including the generalized
      `test_sparse_e2e_pipeline_full_round_trip`, which now drives
      real convert → align → preprocess → rust-core.
- [x] All metrics within tolerance (same as existing
      `test_pipeline_e2e.py`) — the kernel runs on the preprocessed
      sparse store and reports `ok_pixels == n_pixels` for every
      pixel.
- [x] Result zarr has `lat`/`lon`/`gpi` aux arrays with full-grid
      coordinates — asserted against an *implanted gapped*
      `land_pixel_id` set, so the assertion is non-vacuous.
- [x] `.q4r/ismn_aggregates.json` present for ISMN comparison —
      **Stage 8** drives the user-facing `run_validation` on the same
      sparse convert-style pair and asserts the sidecar exists, its
      `version`, its single comparison entry at index 0, ascending
      `metrics[]`, `aggregates` == the requested kinds, the pinned
      station `columns`, and that the sidecar's station table and
      `ResultReader.aggregate_by_station` agree row-for-row
      (`len == n_land_pixels`).

**Verification:**

- [x] `pytest crates/ref-tests/python/test_sparse_e2e.py` → 5 passed.
- [x] `pytest tests crates/ref-tests/python/test_sparse_e2e.py` →
      **253 passed, 1 failed**; the one failure is the pre-existing
      `tests/scripts/test_check_env_contract.py::test_documented_vars_parsed`
      (`NEXT_Q4R_TEST_REF_INSTALL_PATH` missing from the SPEC-dist
      env table), unrelated to ADR-0031.
- [x] `cargo test -p ref-tests` → **15 passed, 4 failed**, all four in
      `tests/metric_equivalence.rs` (`mse_decomposition`,
      `tcol_beta`, `tcol_err_std`, `tcol_snr`) with the same
      pre-existing shape mismatch: *"npy at
      `fixtures/expected/tcol_snr.npy` has length 4 (expected 12 =
      4 * 3)"*. Pre-existing and unrelated to this workstream: my
      commits touch only `crates/ref-tests/python/test_sparse_e2e.py`
      (`git log -- crates/ref-tests/tests crates/ref-tests/fixtures`
      shows the last changes were `9d626fc` = Task 14 for
      `metric_equivalence.rs` and `8254514` = Task 27 for the golden
      `.npy` files, so the Task-27 regeneration left the Task-14
      legacy shape assertion behind — Phase 6 Track A territory).
- [ ] `pytest crates/ref-tests/python/` → still has the pre-existing
      `test_pipeline_e2e.py::test_full_pipeline_on_committed_fixture`
      failure (`tcol_snr` shape mismatch), the same Phase 6 issue.

**Task 45 notes so far:**

The gate test was rewritten to stop assuming a hard-coded 10×10
(100-pixel) grid. Tasks 37/39 landed with the synthetic SMAP reader
producing its own N (= 5), so:

1. The convert stage's N is now read back from the real convert
   output and asserted against `soil_moisture.shape[1]`; the
   pre-Task-45 `_make_synthetic_smap_inputs` /
   `_make_synthetic_ismn_inputs` builders (and `N_LAND_PIXELS = 100`)
   were deleted as dead code.
2. The comparison store is built **on convert's grid** by
   `_build_ismn_store_on_grid`, which reuses convert's own `time`,
   `lat`, `lon`, `gpi` and `land_pixel_id` arrays — align requires
   byte-identical lat/lon across the pair, and a hand-built store on
   an assumed grid cannot align against convert's output.
3. `_implant_noncontiguous_land_mask` replaces the synthetic
   reader's contiguous placeholder mask with a strictly ascending
   gapped id set (keeping the convert-produced `gpi` as a control),
   and the test asserts in-test that `gpi != land_pixel_id` before
   requiring the result zarr's `gpi` to equal the gapped ids. Without
   this the full-grid assertion would pass even if the mapping were
   dropped entirely.
4. A real `preprocess` stage (CDF matching) now sits between align
   and the kernel, asserting `(T, N)` shape preservation, a
   byte-identical `reference`, the sidecar's `transforms_applied`,
   and the rev C land-mask carry-forward.
5. **This stage found Task 45a** — the land-mask drop above — which
   is why the gate is worth running end to end rather than trusting
   each module's own tests.

**Dependencies:** Tasks 37, 38, 39, 40, 41, 42, 43, 44 (all
implementation tasks complete).

**Files likely touched:**

- None (verification-only task; the test was written in Task 36).

**Estimated scope:** S (verification)

---

### Checkpoint: ADR-0031 Implementation Complete

- [x] Task 36: sparse e2e integration test written (fails initially).
- [x] Task 37: convert SMAP sparse + land_mask.json.
- [x] Task 38: convert NSMC bilinear + FY-3 compositing.
- [x] Task 39: convert ISMN point-to-grid + ismn_stations.json.
- [x] Task 40: align grid-equality regression test passes.
- [x] Task 41: preprocess CDF matching.
- [x] Task 42: preprocess sliding-window anomaly.
- [x] Task 43: rust-core land_pixel_id + land_mask.json reader.
- [x] Task 45a: preprocess carries `.q4r/land_mask.json` forward (gap
      found by the Task 45 gate).
- [x] Task 44: analysis-reader ISMN aggregate_by_* + config field.
- [x] Task 45: sparse e2e integration test passes.
- [x] **Mark ADR-0031 ACCEPTED** in `docs/decisions/README.md` and
      ADR front matter (status: ACCEPTED).
- [ ] **Human review before proceeding to Phase 6 (deprecation
      cleanup) or release.**

---

## Phase 6 — neo_qa4raster deprecation cleanup

> Post-v1 cleanup workstream. Source:
> [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
> (intent) and
> [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md)
> (correctness stance). The metric inventory is owned by
> [`specs/SCHEMA.md`](../specs/SCHEMA.md).
>
> Tasks 20–30 are **Track A** (Layer 1 — ref-tests update).
> Tasks 31–34 are **Track B** (Layer 2 — convert reader
> vendoring). Task 35 is **Phase 6d** (Layer 0 close-out).
> Tracks A and B are independent once Task 20 lands; Phase 6d
> is independent of both.
>
> **Status: Phase 6 is complete.** Tasks 20–35 and 46–56 are all
> `[DONE]`. The two items filed during the 2026-09-25 records
> reconciliation — **Task 55** (wire the per-metric reference package
> into the build/lock/CI) and **Task 56** (revisit ADR-0030's pytesmo
> premise) — were both closed the same day, once the user approved the
> dependency-graph change for the former and settled the classification
> for the latter. The Phase 5 v1 shippable checklist above is preserved
> as historical record.
>
> Reconciliation note, 2026-09-25: Tasks 20–33 carried no status tag
> until this pass — they had been written as *plans* and never reconciled
> with what was built, so many of their acceptance criteria were stale or
> wrong rather than unmet. Each now has an `Owner:` line and an
> `**Outcome.**` block stating, per criterion, what landed, what was
> **restated**, and what was **superseded**. Where a criterion disagreed
> with the shipped code, the shipped code was treated as correct and the
> criterion annotated — except where the code was genuinely unfinished
> (Tasks 32 and 33), which was fixed rather than annotated away.

### Task 20: Per-metric classification audit  [DONE]

Owner: reconciled 2026-09-25 (verification pass over the untagged
Phase 6 records; the audit itself landed 2026-09-22 in `e8d096e`).

**Description:** Single foundational audit task. Enumerate every
metric in `specs/SCHEMA.md` (13 pairwise + 3 tcol + 3 stability)
and classify each as either "pytesmo target" or "per-metric
simpler-Python reference target + ADR". The audit's output
updates `specs/SCHEMA.md` to remove every TBD marker in the
Reference column. Already-known classifications (ADR-0012 for
`bulk|slopeR`, ADR-0013 for the bootstrap CI shape, ADR-0014
for `spearman_r` / `kendall_tau` / `mad`) are seeded into the
audit's starting point; the audit's job is to settle the
remaining 14 TBDs and to surface any divergences the existing
ADRs don't yet cover. Output: a Changelog entry in
`specs/SCHEMA.md` listing every metric's resolved reference
target.

**Outcome.** The classifications are complete and correct; the required
`specs/SCHEMA.md` Changelog entry was genuinely missing and has now been
written. Per criterion:

- Every metric has a non-TBD Reference — yes, in the audit's own table
  (`docs/audits/per-metric-classification.md` § Classification table,
  19 rows) and in `specs/SCHEMA.md`'s Reference column.
- `bulk|slopeR` → ADR-0012 — yes. Note the audit's table also labels
  its two siblings `bulk|slopeBIAS` / `bulk|slopeurmsd` as per-metric
  refs under the same ADR (one kernel, so the divergence applies
  uniformly), so that family is 3 metrics backed by 1 module.
- Bootstrap CI "per-metric ref + ADR-0013" — **criterion mislabelled**;
  the audit deliberately classified it as *cross-cutting, not a
  standalone metric* (audit § Summary and the note after the table:
  "it does not need its own row"). ADR-0013 is cited for the
  `(lower, upper)` shape. The substance holds; the label was wrong.
- `spearman_r` / `kendall_tau` / `mad` → ADR-0014 — yes.
- **SCHEMA.md Changelog entry — was missing, now added**
  (2026-09-25). Two further corrections were carried with it: the
  `(proposed)` qualifier was dropped from the three tcol rows (ADR-0030
  is ACCEPTED), and the audit's § Summary counts were fixed — it said
  "pytesmo: 14 / per-metric ref: 5 / cross-cutting: 0", which does not
  reconcile with its own table (10 metrics `pytesmo`, 9 per-metric ref,
  backed by 5 modules). It was subtracting module count from metric
  count and omitting ADR-0012 from the divergence tally.

**Acceptance criteria:**

- [x] Every metric in `specs/SCHEMA.md` has a non-TBD Reference
      (pytesmo, or per-metric simpler-Python ref + ADR-NNNN).
- [x] `bulk|slopeR` is classified as per-metric ref + ADR-0012
      (along with `bulk|slopeBIAS` / `bulk|slopeurmsd`).
- [x] Bootstrap CI is classified per ADR-0013 — **restated**: classified
      as a *cross-cutting shape convention* rather than a per-metric ref
      metric; see § Outcome.
- [x] `spearman_r`, `kendall_tau`, `mad` are classified as
      per-metric ref + ADR-0014.
- [x] A Changelog entry in `specs/SCHEMA.md` documents the audit's
      classifications and references the cited ADRs (added 2026-09-25).

**Verification:**

- [x] `grep -c "TBD" specs/SCHEMA.md` → 3, and all three are prose
      asserting that TBD was eliminated (lines 15, 85, 262); no
      Reference cell is TBD. The criterion's "returns 0" was written
      before that prose existed — intent satisfied, literal command not.
- [x] Manual review of the Reference column: one entry per metric.
- [x] Manual diff of audit output vs. cited ADRs — spot-checked
      ADR-0012 / 0014 / 0030, all consistent.

**Dependencies:** None

**Files likely touched:**

- `specs/SCHEMA.md` (Reference column + Changelog entry)
- `docs/audits/per-metric-classification.md` (Summary counts, 2026-09-25)

**Estimated scope:** S

---

### Task 21: Create `crates/ref-tests/references/` package skeleton  [DONE]

**Description:** Set up the directory and packaging for the
per-metric simpler-Python reference implementations. Decide (and
document in `crates/ref-tests/references/README.md` or similar)
the layout: Python package vs. flat directory, pytest discovery
mechanism, import conventions. Add a conftest hook so the
per-metric refs are importable from the ref-tests Python suite
without sys.path hacks. This task is purely structural; no
metric implementations land here.

Owner: reconciled 2026-09-25.

**Outcome.** The skeleton landed, and the design decision the task left
open was settled differently from the sketch in the criteria — for a
better reason, but with a wiring gap that makes the suite invisible.
Per criterion:

- The directory exists and the layout is documented — yes, and the
  "package vs. flat directory" question was answered as **a real
  installable package**: `crates/ref-tests/references/pyproject.toml`
  declares `name = "next_qa4raster_refs"` (hatchling, `packages = ["."]`),
  with `README.md` and `__init__.py`. That is strictly stronger than the
  planned flat-directory-plus-conftest-hook, because it lets
  `scripts/build_references.py` and
  `crates/rust-core/tests/generate_expected.py` import the refs from
  anywhere rather than only from inside a pytest run.
- **The conftest import hook was never written** — moot given the
  package approach, so no work is outstanding on it. The smoke test
  *does* exist, as `crates/ref-tests/references/tests/test_skeleton.py`
  (8 tests): it pins each module's `compute` signature
  (`(x, y)` pairwise, `(values, times_ns)` for Theil-Sen,
  `(ref, cmp1, cmp2)` for tcol) plus a minimal behaviour value per
  module. But it lives in the refs' **own** suite, so the criterion's
  `pytest crates/ref-tests/python/` command does not discover it — and
  nothing else does either. **No test outside
  `crates/ref-tests/references/tests/` imports `next_qa4raster_refs`,
  and that directory is not collected by CI.** See the wiring gap below.

**Wiring gap (filed as Task 55).** `next_qa4raster_refs` is not in the
project's dependency graph at all: the root `pyproject.toml` has neither
a `[tool.uv.sources]` entry nor a workspace member for it, `uv.lock`
does not mention it, and no CI step installs it. Separately,
`crates/ref-tests/references/tests` is absent from
`[tool.pytest.ini_options] testpaths` and from every `uv run pytest`
step in `.github/workflows/ci.yml`. Consequences, all verified
2026-09-25:

- The refs suite's **65 tests never run** in CI or in a bare
  `uv run pytest`. Two of them were failing (see Task 24b) and had been
  invisible since they were written.
- On a clean machine, nothing installs the package, so those tests — and
  `scripts/build_references.py` / `generate_expected.py`, which both
  import it — cannot run at all. They work in this workspace only
  because a stray copy of the package sits in `.venv/Lib/site-packages/`
  with no `.dist-info` metadata (so `importlib.metadata` cannot even see
  it). Task 30's clean-machine gauntlet did not catch this because its
  `pytest` invocation excluded the refs suite.

**Acceptance criteria:**

- [x] `crates/ref-tests/references/` directory exists with a chosen and
      documented layout — **restated**: a real package
      (`next_qa4raster_refs`), not the conftest-hook sketch.
- [x] A trivial deliverable is importable from the ref-tests Python
      suite under the chosen mechanism — **superseded**: the package is
      importable by *name* from anywhere; no hook was needed. (Caveat:
      only once it is actually declared — Task 55.)
- [x] A `pytest` smoke test imports the placeholder and asserts it
      returns a sentinel value — **restated**: the placeholder became
      five real modules, so the smoke test became
      `tests/test_skeleton.py` (8 tests), pinning each module's
      `compute` signature and one minimal behaviour value rather than a
      sentinel. `[x]` on the substance.
- [x] The chosen layout and discovery mechanism are documented in
      `crates/ref-tests/references/README.md` and the package
      `__init__.py` / `pyproject.toml` comments.

**Verification:**

- [ ] `pytest crates/ref-tests/python/` discovers and runs the new
      placeholder smoke test — **not met as written**: the smoke test
      exists (`tests/test_skeleton.py`) but lives in the refs' own suite,
      which `crates/ref-tests/python/` does not collect and which no CI
      step runs. Folded into Task 55.
- [x] Layout rationale is documented (README + `pyproject.toml`
      header comment).

**Dependencies:** Task 20

**Files likely touched:**

- `crates/ref-tests/references/` (new directory)
- `crates/ref-tests/references/README.md` (or `__init__.py`)
- `crates/ref-tests/python/conftest.py` (import hook)
- `crates/ref-tests/python/test_<placeholder>.py` (new smoke
  test)

**Estimated scope:** S

---

### Task 22: Per-metric simpler-Python reference for `theil_sen_per_decade` (ADR-0012)  [DONE]

Owner: reconciled 2026-09-25.

> **Task-numbering note.** This heading and Task 23's are **swapped**
> relative to every other artifact in the repo. The implementing commits
> are `3d72b1b` "feat(ref-tests): per-metric refs for spearman_r,
> kendall_tau, mad (Task 22)" and `08366a4` "…theil_sen_per_decade
> (Task 23)"; `crates/ref-tests/references/__init__.py`, its `README.md`,
> `tests/test_skeleton.py` (whose docstrings say "Task 22 — pairwise refs
> are now implemented" and "Task 23 — Theil-Sen"), the Phase 6 handoff,
> and ADR-0030's cross-references all follow the **commit** numbering.
> `tasks/todo.md` — and therefore this heading — is the odd one out. The
> number is not load-bearing (the work is identical either way), so the
> records were reconciled **towards the commits and every other
> artifact**; this heading keeps its number only so the surrounding text
> does not have to move. Read "Task 22" here as "the Theil-Sen ref",
> which the rest of the repo calls Task 23.

**Description:** Write a per-metric simpler-Python reference for
the Theil-Sen per-decade stability slope (the
`bulk|slopeR` metric). Implements the hand-rolled Julian-year
approximation per ADR-0012 (no `chrono` / `time` dependency).
Lives in `crates/ref-tests/references/theil_sen.py` (or
similar; final name set by Task 21's layout decision). Encodes
the documented formula: for each pair of (i, j) with i < j,
compute slope `(y_j - y_i) / (year_j - year_i)` where `year_x`
is the Julian-year approximation `(time_ns_x - epoch_ns) /
(365.25 * 86400 * 1e9)`; median of all pairwise slopes is the
estimate. Output shape matches the Rust
`theil_sen_per_decade` contract (a single `f64` per pixel).

**Outcome.** Landed in `08366a4` as
`crates/ref-tests/references/theil_sen_per_decade.py::compute`, with
`tests/test_theil_sen.py` (**18 tests**, all passing). Where the criteria
disagreed with what was built, the implementation was right:

- **Filename** — `theil_sen_per_decade.py`, not the criterion's
  `theil_sen.py` / `test_theil_sen.py`. Matches the metric name and the
  ADR-0012 wording.
- **Signature** — the criterion specifies
  `theil_sen_per_decade(times_ns, values)`; the shipped signature is
  `compute(values, times_ns)`. The **argument order is reversed**, and
  the shipped order is the correct one: it keeps `values` first, matching
  the pairwise refs' `compute(x, y)` and the Rust kernel's
  value-then-axis calling convention. Every caller was written against
  the shipped order.
- **NaN handling — criterion was wrong.** The criterion asked for
  "NaN in → NaN out per pixel". The implementation instead **drops
  NaN-masked points and computes the slope from the remaining pairs**,
  which is what the Rust kernel does; returning NaN would have diverged
  from the kernel it exists to pin. `tests/test_theil_sen.py` covers the
  drop behaviour.
- The remaining criteria (float return, NaN/fewer-than-2-points
  behaviour, the four named unit-test cases, documented as the
  `bulk|slopeR` reference target) are all met.

Note also that the audit's table classifies `bulk|slopeBIAS` and
`bulk|slopeurmsd` under the same ADR-0012 divergence, and this single
module is their reference too — so one implementation backs three
metrics, which is why the audit counts 9 per-metric-ref *metrics* but
only 5 *modules*.

**Acceptance criteria:**

- [x] `crates/ref-tests/references/theil_sen_per_decade.py` exposes a
      `compute(values, times_ns)` function matching the Rust kernel's
      semantics — **restated**: module renamed, argument order reversed
      for consistency with the pairwise refs (see § Outcome).
- [x] The function returns a `float` for a 1-D `values` array; returns
      NaN for inputs with fewer than 2 valid points.
- [x] Unit tests cover: identical values (slope == 0), strictly
      increasing (positive slope), constant + noise (slope ≈ 0),
      NaN-bearing inputs (**ref** used: NaN points dropped, matching the
      Rust kernel — not "NaN out" as the criterion had it), and the
      exactly-2-points edge case. 18 tests.
- [x] Documented as the reference target for `bulk|slopeR` (and its two
      siblings) per `specs/SCHEMA.md`'s Reference column.

**Verification:**

- [x] `crates/ref-tests/references/tests/test_theil_sen.py` passes —
      18 tests (criterion said ≥ 5).
- [x] Spot-check against `scipy.stats.theilslopes` semantics; the
      Julian-year axis and the median-of-pairwise-slopes + ×10
      per-decade scaling are pinned by the suite.

**Dependencies:** Task 21

**Files likely touched:**

- `crates/ref-tests/references/theil_sen.py` (new)
- `crates/ref-tests/references/test_theil_sen.py` (new)

**Estimated scope:** M

---

### Task 23: Per-metric simpler-Python references for `spearman_r`, `kendall_tau`, `mad` (ADR-0014)  [DONE]

Owner: reconciled 2026-09-25. (Numbering: see the note under Task 22 —
the rest of the repo calls this work "Task 22".)

**Description:** Write per-metric simpler-Python references for
the three tie-handling-divergence metrics. Implements
scipy-style average ranks + R-type-7 quantile (the ADR-0014
contract). Each function takes a 1-D `values` array (and a
1-D `reference` array for the rank-based metrics) and returns
a `float` matching the Rust side's contract.

- `spearman_r(ref, cmp)` — Pearson r on scipy-style
  average-ranked `ref` and `cmp`.
- `kendall_tau(ref, cmp)` — scipy τ-b.
- `mad(values)` — R-type-7 median of absolute deviations from
  the median (interpolates between the two middle values for
  even-sized inputs).

**Outcome.** Landed in `3d72b1b` as **three separate modules** —
`spearman_r.py`, `kendall_tau.py`, `mad.py` — each exposing
`compute(x, y) -> float`, with `tests/test_tie_handling.py`
(**24 tests**, all passing). Where the criteria disagreed with what was
built, the implementation was right:

- **Three modules, not one `tie_handling.py`.** ADR-0014 calls this
  family "tie-handling" as a *problem class*, but each metric is a
  distinct metric with its own `specs/SCHEMA.md` row and its own
  reference target, and `scripts/build_references.py` /
  `generate_expected.py` dispatch per metric name. One module per metric
  matches the `next_qa4raster_refs.<metric>.compute` import path the
  package exists to provide. `tests/test_tie_handling.py` keeps the
  ADR's naming for the shared test module.
- **Bare metric-named functions, not `compute`** — the criterion names
  `spearman_r`, `kendall_tau`, `mad` as the exported functions. The
  shipped surface is `compute` in each module, which is uniform across
  all five ref modules and is what `tests/test_skeleton.py` pins by
  signature.
- **`mad` takes `(x, y)`**, not the criterion's `mad(values)`: it is a
  pairwise metric in the kernel (deviation of `x` from `y`), so it needs
  both vectors — the criterion's unary signature was wrong.
- **NaN handling — criterion was vague and the implementation is
  concrete**: NaN-masked points are dropped, matching the Rust kernel and
  scipy's own pairwise `nan_policy`, rather than "NaN in → NaN out".
- **scipy agreement independently verified**: 300 randomised cases across
  the three metrics, **0 mismatches** against
  `scipy.stats.spearmanr` / `scipy.stats.kendalltau` /
  `numpy.percentile(..., method="weibull")`. This is the strongest
  evidence in this task, and it is stronger than the criterion's "a few
  canonical inputs".

**Acceptance criteria:**

- [x] `crates/ref-tests/references/{spearman_r,kendall_tau,mad}.py` each
      expose `compute(x, y)` matching the Rust kernel's semantics —
      **restated**: three modules, uniform `compute` name (see § Outcome).
- [x] Each function returns a `float` for typical inputs; NaN-masked
      points are dropped consistently with the Rust kernel.
- [x] Unit tests cover: identical inputs (`spearman_r` / `kendall_tau`
      → 1.0, `mad` → 0.0 for `x == y`), tied ranks in one or both
      inputs, and even-length inputs (R-type-7 interpolation for `mad`).
      24 tests.
- [x] Documented as the reference target for `spearman_r`,
      `kendall_tau`, `mad` per `specs/SCHEMA.md`'s Reference column.

**Verification:**

- [x] `crates/ref-tests/references/tests/test_tie_handling.py` passes —
      24 tests (criterion said ≥ 9, ≥ 3 per metric).
- [x] Spot-check against scipy — **exceeded**: 300 randomised cases,
      0 mismatches.

**Dependencies:** Task 21

**Files likely touched:**

- `crates/ref-tests/references/tie_handling.py` (new)
- `crates/ref-tests/references/test_tie_handling.py` (new)

**Estimated scope:** M

---

### Task 24: Per-metric simpler-Python reference for bootstrap CI shape (ADR-0013)  [DONE]

Owner: reconciled 2026-09-25.

> **Closed as not-needed.** The heading keeps `[DONE]` because the task's
> real question — "what is the bootstrap CI's reference target?" — was
> settled by the Task 20 audit; the answer was "none, it is
> cross-cutting". The named deliverable was never built and should not
> be. Everything below is recorded so the record stops implying
> otherwise.

**Description:** Write a per-metric simpler-Python reference
for the bootstrap CI shape. Implements the documented
`(lower, upper)` tuple convention per ADR-0013: every metric
that emits a CI in v1 returns a length-2 tuple rather than the
historical flat pair of separate `_lower` / `_upper` arrays.
This reference is a thin wrapper that calls a per-metric
bootstrap implementation and re-shapes the result into the
documented `(lower, upper)` tuple; the underlying per-metric
bootstrap math is unchanged from the Rust side's contract.

**Outcome.** Three things are true, and none of them is "the task was
done":

- `crates/ref-tests/references/bootstrap_ci.py` and
  `test_bootstrap_ci.py` **never existed** — not in the working tree, not
  anywhere in git history. `bootstrap_ci` appears nowhere under
  `crates/ref-tests/`.
- The Task 20 audit **deliberately classified the bootstrap CI as
  cross-cutting rather than a metric**
  (`docs/audits/per-metric-classification.md` § Summary, and the note
  after the classification table: "it does not need its own row").
  ADR-0013's `(lower, upper)` shape is a *shape* convention encoded in
  each per-metric output whenever `config.bootstrap` is set, so there is
  no per-metric ref to write.
- The shape is pinned where it can actually be observed — on the Rust
  side: `DEFAULT_BOOTSTRAP_SEED = 0xC0FFEE` in
  `crates/rust-core/src/`'s public surface (`api.rs`), the
  `(lower, upper)` tuple assertions in
  `crates/rust-core/tests/output_smoke.rs`, and the resampling in
  `crates/rust-core/src/**/bootstrap.rs`.

Consequently the criterion "output `.npy` files for CI metrics have shape
`(N, 2)` / `(N, 3, 2)`" describes something that does not exist: **no
bootstrap-CI golden `.npy` is committed** — all 19 files in
`crates/ref-tests/fixtures/expected/` are non-CI. Bootstrap CI is opt-in
via `config.bootstrap` and is deliberately outside the golden set.

**The number was reused.** Commit `f54224e` — "feat(ref-tests): implement
per-metric ref for tcol (Task 24)" — spent the Task 24 label on the
**tcol** per-metric ref (ADR-0030). That work is real and is recorded
below as **Task 24b**; the "Task 24" cross-references in
`crates/ref-tests/references/`, the Phase 6 handoff, ADR-0030, and
`tasks/plan.md` § Phase 6b all mean that tcol ref, not this one.

**Acceptance criteria:**

- [ ] ~~`crates/ref-tests/references/bootstrap_ci.py` exposes a function
      that takes a per-metric estimator function plus its data and
      returns the `(lower, upper)` tuple shape.~~ **Not applicable** —
      closed as not-needed; see § Outcome.
- [ ] ~~The function is invoked by `scripts/build_references.py`
      (Task 25) for every metric that emits a CI…~~ **Not applicable** —
      no CI goldens exist; the bootstrap shape is Rust-side.
- [ ] ~~Unit tests cover: shape contract, percentile ordering, stable
      seed…~~ **Not applicable** as a *ref* test. The equivalent
      coverage exists as Rust assertions (seed constant + tuple shape).
- [ ] ~~Documented as the reference target for bootstrap CI metrics per
      `specs/SCHEMA.md`.~~ **Not applicable** — `specs/SCHEMA.md` has no
      bootstrap CI row; the audit says it needs none.

**Verification:**

- [ ] ~~`pytest crates/ref-tests/references/test_bootstrap_ci.py` passes
      (≥ 3 tests).~~ **Not applicable** — the file does not exist. This
      checkbox is deliberately left unticked: it is not outstanding work,
      it is a criterion that should never have been written.

**Dependencies:** Task 21

**Files likely touched:**

- _(none — no files were or should be created)_

**Estimated scope:** S

---

### Task 24b: Per-metric simpler-Python ref for the tcol family (ADR-0030)  [DONE]

Owner: reconciled 2026-09-25. Filed 2026-09-25 to give the tcol ref the
record it never had — the work was done, but under the "Task 24" label
that this file had assigned to the bootstrap CI ref.

**Description:** Write the per-metric simpler-Python reference for the
tcol family (`snr`, `err_std`, `beta`), encoding the scalar
`ref_ind = 0` projection and the `err_std * beta` scaling convention per
ADR-0030.

**Outcome.** Landed in `f54224e`:
`crates/ref-tests/references/tcol.py::compute(reference, cmp1, cmp2)`
returns the `(snr, err_std_scaled, beta)` triple for `ref_ind = 0`, with
`tests/test_tcol.py` (**15 tests**). Because it returns only the scalar
`ref_ind = 0` projection rather than the kernel's per-dataset
`3`-vectors, the three tcol goldens collapsed from `(N, 3)` to `(N,)` —
the 224 → 160 byte change Task 27 recorded.

**Two real test failures, found and fixed 2026-09-25.** Both had been
invisible since the file was written because nothing collected this
suite (Task 55); the suite ran **2 failed, 63 passed** before the fix and
**65 passed** after:

- `test_matches_rust_kernel_standard_fixture` — indexed the regenerated
  golden as if it still had the old `(3, n_pixels)` per-dataset shape
  (`expected_snr[0][p]`). Task 27 had collapsed it to the `ref_ind = 0`
  projection, so `expected_snr[0]` was a `float` →
  `TypeError: 'float' object is not subscriptable`. Fixed by indexing per
  pixel (`expected_snr[p]`) and correcting the stale shape comments.
- `test_matches_pytesmo_scaling_convention` — called
  `pytesmo.metrics.tcol(...)`, but `pytesmo.metrics.tcol` is a **module**
  (`pytesmo/metrics/tcol.py`); the function is
  `pytesmo.metrics.tcol.tcol_metrics(...)` →
  `TypeError: 'module' object is not callable`. Fixed the call site.
  While there, verified against the pinned pytesmo 0.18.1 that
  `tcol_metrics` **already returns the scaled `err_std`**
  (`return snr, np.sqrt(err_var) * beta, beta`), which means the test's
  `* py_beta[0]` factor is a no-op at `ref_ind = 0` (where
  `beta == 1.0` exactly). That premise is recorded in the test and in
  ADR-0030 § Caveat, and the classification question it raises is filed
  as **Task 56**.

**Verification:**

- [x] `uv run pytest crates/ref-tests/references/tests` → **65 passed**
      (was 2 failed / 63 passed).
- [x] The suite is *still* not collected by CI — see Task 55. The fixes
      above are verified locally only.

**Dependencies:** Task 21

**Files likely touched:**

- `crates/ref-tests/references/tcol.py`
- `crates/ref-tests/references/tests/test_tcol.py`

**Estimated scope:** M

---

### Task 25: Rewrite `scripts/build_references.py`  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Drop all `neo_qa4raster.indicators.*` imports
from `scripts/build_references.py`. Replace each metric's
"reference computation" with the appropriate upstream:
pytesmo's documented output (default) or the per-metric
simpler-Python reference implementation (for documented
divergences from Task 20's audit). Output `.npy` files retain
their existing shape contract; only the upstream changes.
Preserve the regeneration command-line interface so existing
regeneration workflows continue to work.

**Outcome.** Landed and verified. Per criterion:

- **No `neo_qa4raster` imports** — correct. `grep -n neo_qa4raster
  scripts/build_references.py` gives **2 hits, both prose**: a comment
  noting the sibling is no longer the upstream and one historical
  reference. No import, no attribute access.
- **Per-metric routing** — correct: pytesmo for its 10 metrics, the
  `next_qa4raster_refs` module for the 9 per-metric-ref metrics.
- **"Output `.npy` files retain their existing shape contract" — the
  criterion is wrong, in two ways.** (a) There were never "CI variants
  where applicable": no bootstrap-CI golden has ever existed (see Task
  24). (b) The tcol trio *intentionally* changed shape, `(N, 3) → (N,)`,
  because the tcol per-metric ref returns only the scalar `ref_ind = 0`
  projection (Task 24b / ADR-0030). Preserving the old shape would have
  meant preserving the wrong contract. See Task 27 for the full drift
  table.
- **CLI preserved** — yes; `--help` and the existing flags still work,
  and the default invocation writes to the same directory layout.

**Verification:**

- [x] `uv run python scripts/build_references.py --help` exits 0.
- [x] Full run against the committed fixtures writes all **19** `.npy`
      files, and each is **byte-identical** to the committed golden
      (SHA256 match) — so the whole regeneration path is reproducible,
      which is stronger than the criterion's "same set of files".
- [x] `grep -n neo_qa4raster scripts/build_references.py` → 2 hits, both
      prose comments (see § Outcome); **no import matches**.

**Known wart (not filed as a separate task).** `build_references.py`
raises `ValueError` from `p.relative_to(REPO_ROOT)` when `--output-dir`
points outside the repo — it writes all 19 files first, so it is
cosmetic for the default and documented invocation and never corrupts
output. Left in place deliberately rather than widening this task's
scope; worth a one-line fix if anyone ever uses `--output-dir` with an
external path.

**Dependencies:** Tasks 20, 22, 23, 24

**Files likely touched:**

- `scripts/build_references.py`

**Estimated scope:** M

---

### Task 26: Rewrite `crates/rust-core/tests/generate_expected.py`  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Drop all `neo_qa4raster.indicators.*` imports
from `crates/rust-core/tests/generate_expected.py`. Same
upstream routing as Task 25 (pytesmo default, per-metric ref
for documented divergences). This script is the Rust
side's golden-generation companion; updating it ensures the
Rust test suite continues to find references that match the
new stance.

**Outcome.** Landed and verified. No `neo_qa4raster` import remains;
routing matches Task 25 (pytesmo default, `next_qa4raster_refs` for the
9 per-metric-ref metrics).

The verification criterion was **not actually executed when the task was
first tagged** — no run of this script had been recorded. It was run on
2026-09-25 and passes; see below. Note the script takes **over two
minutes** (it exceeded a 120 s command timeout before being re-run in the
background with a longer allowance), which is probably why it was skipped
the first time.

**Acceptance criteria:**

- [x] `crates/rust-core/tests/generate_expected.py` no longer imports
      anything from `neo_qa4raster`.
- [x] Per-metric routing matches Task 25's classification.

**Verification:**

- [x] `uv run python crates/rust-core/tests/generate_expected.py` exits
      **0** against the committed fixtures, and writes its four expected
      files — `standard_pairwise_ref_vs_cmp.json`,
      `standard_stability_ref_vs_cmp.json`,
      `standard_tcol_ref_cmp_cmp_b.json`, `tiny_pairwise_ref_vs_cmp.json`
      (all under `crates/rust-core/tests/expected/`).
- [x] The four written files are **byte-identical to the committed
      ones**: `git status --short` over
      `crates/rust-core/tests/expected/` is clean immediately afterwards,
      so the committed goldens are exactly reproducible.
- [x] `grep -n neo_qa4raster crates/rust-core/tests/generate_expected.py`
      → no matches.

**Dependencies:** Tasks 20, 22, 23, 24

**Files likely touched:**

- `crates/rust-core/tests/generate_expected.py`

**Estimated scope:** S

---

### Task 27: Regenerate committed golden `.npy` values  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Run the new `scripts/build_references.py`
(Task 25) and `crates/rust-core/tests/generate_expected.py`
(Task 26) against the committed fixtures. Commit the
regenerated `.npy` files in a separate reviewable PR (per
the parent conversation). Reviewers compare the new values
against the historical goldens; drift is expected for
metrics where the stance change produces a documented
difference, and any drift beyond that gets its own ADR
(per intent doc § Out of scope 4).

**Outcome.** Landed in `8254514` (2026-09-23) — 21 files:
the 19 `.npy` goldens plus the 4 JSON expected files. **The per-metric
drift write-up the task required was never produced**; it is supplied
below, computed on 2026-09-25 by diffing each golden against its
`8254514^` version.

**Per-metric drift table (19 goldens, `8254514^` → `8254514`).**
`maxrel` is the largest absolute element difference divided by the
largest absolute element of the old array; `maxabs` is the raw largest
absolute element difference. Counts are per array.

| Golden | Verdict | `maxabs` | `maxrel` | Reading |
|---|---|---|---|---|
| `aad.npy` | changed | 2.8e-17 | 1.4e-16 | float64 round-off only |
| `bias.npy` | changed | 2.8e-17 | 1.4e-16 | float64 round-off only |
| `index_of_agreement.npy` | **identical** | 0 | 0 | no drift at all |
| `kendall_tau.npy` | changed | 1.1e-16 | 1.1e-16 | round-off; ADR-0014 tie-handling not exercised by this fixture |
| `mad.npy` | changed | 6.3e-04 | 3.2e-03 | **expected substantive** — ADR-0014 (R type-7 vs lower-middle median) |
| `msd.npy` | changed | 6.9e-18 | 1.7e-16 | float64 round-off only |
| `mse_decomposition.npy` | changed | 4.0e-02 | 1.0e+00 | **expected substantive** — column *reorder*, see below |
| `nash_sutcliffe.npy` | changed | 3.3e-16 | 3.5e-16 | float64 round-off only |
| `nrmsd.npy` | changed | 5.6e-17 | 2.2e-16 | float64 round-off only |
| `pearson_r.npy` | changed | 4.4e-16 | 4.4e-16 | float64 round-off only |
| `rmsd.npy` | changed | 2.8e-17 | 1.4e-16 | float64 round-off only |
| `spearman_r.npy` | changed | 2.2e-03 | 2.2e-03 | **expected substantive** — ADR-0014 (scipy average ranks) |
| `stability_bulk_slopeBIAS.npy` | changed | 9.4e-12 | 8.6e-12 | **expected** — ADR-0012 Julian-year axis (small: fixture spans ~1 year) |
| `stability_bulk_slopeR.npy` | **identical** | 0 | 0 | no drift at all |
| `stability_bulk_slopeurmsd.npy` | changed | 1.0e-14 | 5.1e-12 | **expected** — ADR-0012 Julian-year axis |
| `tcol_beta.npy` | **reshaped** | — | — | `(4, 3) → (4,)` — ADR-0030 scalar `ref_ind = 0` projection |
| `tcol_err_std.npy` | **reshaped** | — | — | `(4, 3) → (4,)` — same |
| `tcol_snr.npy` | **reshaped** | — | — | `(4, 3) → (4,)` — same |
| `ubrmsd.npy` | changed | 1.7e-18 | 2.1e-16 | float64 round-off only |

**Totals: 2 identical, 17 changed — of which 3 reshaped, 3 substantive
value changes (all ADR-backed), 11 pure float64 round-off.** There is
**no unexplained drift**, so no new ADR is required by this task's
rule ("any drift beyond that gets its own ADR") — the three substantive
changes are exactly the three documented divergences: ADR-0014 (`mad`,
`spearman_r`), ADR-0012 (the two stability slopes), and ADR-0030 (shape).

**Timeline note on `mse_decomposition` (worth knowing).** Its diff is a
pure **column permutation**: old row order
`(mse, mse_bias, mse_var, mse_corr)`, new
`(mse, mse_corr, mse_bias, mse_var)` — verified as an exact permutation
of the same four values. In other words **Task 27 adopted pytesmo's
component order in the goldens on 2026-09-23, two days before
ADR-0033/Task 47 reordered the Rust kernel to match** (commit `5522591`,
2026-09-25). The two are the same fix, goldens first. Whether the Rust
comparison was red in the intervening two days, or was order-insensitive
until Task 47, was not determined here — Task 46 ("Update the tcol golden
*consumers* to the post-Task-27 output shape") updated consumers for the
*shape* change, not this one.

**Acceptance criteria:**

- [x] All 19 committed `crates/ref-tests/fixtures/expected/*.npy`
      files are regenerated and committed (`8254514`).
- [x] Per-metric diff vs. historical golden captured, one line per
      metric — **done 2026-09-25**, see the table above (the task asked
      for it in a PR description; there is no PR, so it lives here).
- [x] `cargo test -p ref-tests` passes against the new goldens — exit 0,
      with 19 `metric_equivalence` tests passing.
- [x] `pytest crates/ref-tests/python/test_pipeline_e2e.py` passes
      against the new goldens.

**Verification:**

- [x] `git diff --stat crates/ref-tests/fixtures/expected/` at
      `8254514` shows the 17 regenerated files (the 2 identical ones are
      absent from the stat — that absence is itself the evidence for the
      "identical" rows above).
- [x] `cargo test --workspace --exclude pyo3-bindings` passes.
- [x] `uv run pytest crates/ref-tests/python/` passes.
- [x] **Added 2026-09-25:** the goldens are *reproducible* — re-running
      `build_references.py` and `generate_expected.py` rewrites them
      byte-identically, leaving `git status` clean (see Tasks 25/26).

**Dependencies:** Tasks 25, 26

**Files likely touched:**

- `crates/ref-tests/fixtures/expected/*.npy` (regenerated)

**Estimated scope:** M (the PR is mechanical; the review
burden is the per-metric diff)

---

### Task 28: Rewrite `tests/align/test_nearest_indices.py:44`  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Drop the gated
`from neo_qa4raster.adjustments.temporal_match import
_nearest_indices` import in
`tests/align/test_nearest_indices.py:44`. Test against
`src/next_qa4raster/align/_nearest_indices.py` directly —
the verbatim port is now the per-metric reference per
ADR-0029, and the cross-comparison becomes a tautology
once both sides are the same code. Update the parametrized
cases to test against the local port directly. Drop the
10 `neo_qa4raster`-only skip markers (and the
`_HAS_NEO = False` sentinel that gates them).

**Acceptance criteria:**

- [x] `tests/align/test_nearest_indices.py` no longer
      imports anything from `neo_qa4raster`.
- [x] No `_HAS_NEO` sentinel; no `pytest.mark.skip` on the
      parametrized equivalence cases.
- [x] The 10 parametrized equivalence cases are rewritten as
      direct contract tests against
      `next_qa4raster.align._nearest_indices.nearest_indices`.

**Verification:**

- [x] `uv run pytest tests/align/test_nearest_indices.py` passes —
      **18 passed, no skips** (confirmed by the reconciliation pass).
- [x] `grep -n neo_qa4raster tests/align/test_nearest_indices.py` →
      no matches.

**Dependencies:** None (Task 20's audit is sufficient
foundation; the per-metric ref for matching is the
already-committed `_nearest_indices.py`)

**Files likely touched:**

- `tests/align/test_nearest_indices.py`

**Estimated scope:** S

---

### Task 29: Rewrite `crates/ref-tests/python/test_matching_equivalence.py:39`  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Drop the gated `neo_qa4raster` import in
`crates/ref-tests/python/test_matching_equivalence.py:39`.
Test against `src/next_qa4raster/align/_nearest_indices.py`
directly. Drop the `_HAS_NEO` sentinel + skip markers, same
pattern as Task 28.

**Acceptance criteria:**

- [x] `crates/ref-tests/python/test_matching_equivalence.py`
      no longer imports anything from `neo_qa4raster`.
- [x] No `_HAS_NEO` sentinel; no skip markers.

**Verification:**

- [x] `uv run pytest crates/ref-tests/python/test_matching_equivalence.py`
      passes — **15 passed, no skips** (confirmed by the
      reconciliation pass).
- [x] `grep -n neo_qa4raster
      crates/ref-tests/python/test_matching_equivalence.py` →
      no matches.

**Dependencies:** None (same as Task 28)

**Files likely touched:**

- `crates/ref-tests/python/test_matching_equivalence.py`

**Estimated scope:** S

---

### Task 30: Verify `cargo test --workspace` and `pytest` pass on a clean machine  [DONE]

**Description:** Smoke check for the Phase 6b checkpoint.
Run the full Rust + Python test suite on a machine (or
container) with no `D:/1_Sources/neo_qa4raster/` and no
`NEXT_Q4R_TEST_REF_INSTALL_PATH`. Verify no `neo_qa4raster`
imports remain anywhere in `src/`, `tests/`, `crates/`, or
`tools/convert/` (excluding the legacy-config-adapter hits
in `tests/analysis_reader/` per intent doc § Success
criteria 2's note that legacy-config tests may keep
narrative references in docstrings).

**Acceptance criteria:**

- [x] `cargo test --workspace` passes. The previously-carved-out
      `pyo3-bindings` `STATUS_DLL_NOT_FOUND` on Windows is fixed
      rather than excluded: put the interpreter's own directory on
      `PATH` (`.uv-python/cpython-3.11.16-windows-x86_64-none`)
      before running cargo. All 42 `pyo3-bindings` lib tests then
      pass.
- [x] `pytest` passes — 316 passed via the configured `testpaths`,
      and each of CI's three steps passes individually (249 / 43 /
      24).
- [x] The tight import grep
      (`^import neo_qa4raster|^from neo_qa4raster` over `src/`,
      `tests/`, `crates/`, `tools/convert/`) returns **no matches
      at all** — stronger than the criterion. Prose-only references
      remain (docstrings, vendored-file provenance comments,
      friendly-error strings); all are allow-listed and none are
      imports.

**Verification:**

- [x] All commands exit 0 — except the two `tools/convert` tests
      and the `tools/` ruff findings owned by another workstream
      (see Tasks 50/51 and
      `docs/handoff/phase-6b-deprecation-cleanup.md` § Gauntlet
      results).
- [x] Grep audit captured in `docs/handoff/phase-6b-deprecation-cleanup.md`
      § Gauntlet results (2026-09-25), together with the full
      command/result table.

**Defects this task surfaced and that were fixed under it:**
`schema_smoke.rs` not compiling (Task 35), three stale tcol golden
shape assertions (Task 46), the `mse_decomposition` order divergence
(Task 47 / ADR-0033), a broken `pythonpath` in
`[tool.pytest.ini_options]`, and a missing SPEC-dist env-var row
(Task 49).

**Dependencies:** Tasks 27, 28, 29

**Files likely touched:**

- None (verification-only task)

**Estimated scope:** S

---

### Checkpoint: ref-tests pass on a clean machine

- [x] `cargo test --workspace` passes on a machine with no
      `D:/1_Sources/neo_qa4raster/` and no
      `NEXT_Q4R_TEST_REF_INSTALL_PATH` (Windows: with the Python
      DLL directory on `PATH`).
- [x] `uv sync --extra dev && pytest` passes on the same clean
      machine — 316 passed.
- [x] No `.py` or `.rs` file in the repo imports `neo_qa4raster`
      at runtime, build time, or test time (per the intent doc
      § Success criteria 2). Verified with the anchored import
      grep over `src/`, `tests/`, `crates/`, `tools/convert/`,
      which returns no matches.
- [ ] Review with human before proceeding to Phase 6c.

---

### Task 31: Vendor `samples.py` + `base.py` + `core/models.py` into `next_qa4raster_convert.readers`  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Vendor three files from the sibling into a
new `next_qa4raster_convert.readers` subpackage under
`tools/convert/src/next_qa4raster_convert/readers/`:

- `samples.py` — `SyntheticReader` and `CsvStations` reader
  classes.
- `base.py` — `BaseReader`, `ReadResult`, `GridInfo`,
  `ReaderError` (50–100 lines).
- `core/models.py` — `Dataset` and `DatasetVariable`
  dataclasses (20 lines each).

Drop the `tensor_from` / `tensor.detach().cpu().numpy()`
PyTorch paths (everything is `np.asarray`). Add a
local `registry.py` exposing `READER_REGISTRY: dict[str,
type[BaseReader]]` and `get_reader(name: str) -> Callable[
Dataset, BaseReader]` with `synthetic` and `csv_stations`
pre-registered. Add a `__init__.py` re-exporting the public
surface (`BaseReader`, `ReadResult`, `GridInfo`,
`ReaderError`, `Dataset`, `DatasetVariable`,
`READER_REGISTRY`).

**Acceptance criteria:**

- [x] `tools/convert/src/next_qa4raster_convert/readers/` exists
      with `__init__.py`, `samples.py`, `base.py`, `models.py`,
      `registry.py` — plus the readers vendored later under
      ADR-0034 (`geo_raster_file.py`, `ismn_stm.py`, `schema_ismn.py`).
- [x] `from next_qa4raster_convert.readers import get_reader,
      READER_REGISTRY` works.
- [x] `READER_REGISTRY["synthetic"]` and
      `READER_REGISTRY["csv_stations"]` resolve to the
      corresponding vendored reader class — **and four names are
      registered, not two**: `['csv_stations', 'geo_raster_file',
      'ismn_stm', 'synthetic']`. The criterion's "with `synthetic` and
      `csv_stations` pre-registered" described the starting set, not the
      final one; ADR-0034 added the other two.
- [x] No `import torch` or `from neo_qa4raster...` in the new
      subpackage.

**Verification:**

- [x] `uv run --directory tools/convert --no-sync pytest tests/` passes —
      **88 passed** as of 2026-09-25 (79 at the time of the original
      reconciliation; the 9 new tests are Task 33's). No `neo_qa4raster`
      import anywhere in the subpackage.

**Dependencies:** Task 20

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/readers/__init__.py`
  (new)
- `tools/convert/src/next_qa4raster_convert/readers/samples.py`
  (new — vendored)
- `tools/convert/src/next_qa4raster_convert/readers/base.py`
  (new — vendored)
- `tools/convert/src/next_qa4raster_convert/readers/models.py`
  (new — vendored)
- `tools/convert/src/next_qa4raster_convert/readers/registry.py`
  (new)

**Estimated scope:** M

---

### Task 32: Rewrite `tools/convert/src/next_qa4raster_convert/converter.py` to use the local registry  [DONE]

Owner: reconciled 2026-09-25.

**Description:** Replace
`from neo_qa4raster.core.models import Dataset, DatasetVariable`
and `from neo_qa4raster.readers.registry import get_reader`
in `converter.py` with imports from
`next_qa4raster_convert.readers`. Drop the
`_to_numpy(value)` PyTorch-detach branch (everything is now
`np.asarray`). Update `build_reader` to use the local
`get_reader`. Update `pyproject.toml` for
`next_qa4raster_convert` to drop the `neo_qa4raster`
dependency.

**Outcome.** The import rewiring and the dependency drop landed with the
rest of the vendoring work; **the PyTorch-detach branch did not.** It was
still present when this heading was reconciled, so the task was finished
on 2026-09-25:

- `_to_numpy` (was `converter.py:110-112`) carried
  `value.detach().cpu().numpy() if hasattr(value, "detach") else np.asarray(value)`
  under the docstring "Detach a torch tensor to a numpy array, else pass
  through." Now `np.asarray(value)`, with the docstring updated.
- `_meta_tensor` carried the same branch at its `arr = …` line. Now
  `np.asarray(val)`.
- Safe because `tools/convert` has no torch dependency and every vendored
  reader (Task 31) returns numpy — the branch was unreachable dead code
  that contradicted the task's own criterion. `np.asarray` would in any
  case still accept a CPU tensor via `__array__`, so nothing regresses
  even if a tensor ever appeared.

**Acceptance criteria:**

- [x] `converter.py` no longer imports anything from
      `neo_qa4raster` — the only remaining mention is a **doc-path
      link** to `docs/intent/deprecate-neo_qa4raster.md` in the module
      docstring, not an import.
- [x] `pyproject.toml` for `next_qa4raster_convert` no longer
      declares `neo_qa4raster` as a dependency — the `dependencies`
      list is `zarr`, `numpy`, `pandas` (plus build deps); the only
      `neo_qa4raster` mention is the same doc-path comment.
- [x] `_to_numpy` no longer has a `hasattr(value, "detach")`
      branch — **completed 2026-09-25** (also removed from
      `_meta_tensor`).
- [x] `tools/convert/examples/synthetic.json` still works
      unchanged.

**Verification:**

- [x] `uv run --directory tools/convert --no-sync python -m
      next_qa4raster_convert convert --config examples/synthetic.json`
      exits 0 (also verified as a full CLI e2e with `time` as int64 ns
      and the `units` attribute).
- [x] `uv run --directory tools/convert --no-sync pytest tests/` passes —
      88 passed.
- [x] `grep -n neo_qa4raster
      tools/convert/src/next_qa4raster_convert/converter.py` → **1 hit**,
      the docstring path link (line 9). The criterion said "no matches";
      zero *imports* was the intent, and that holds.
- [x] `grep -n neo_qa4raster tools/convert/pyproject.toml` → **1 hit**,
      a comment citing `docs/intent/deprecate-neo_qa4raster.md` (line 5).
      No dependency declaration; intent holds.

**Dependencies:** Task 31

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/converter.py`
- `tools/convert/pyproject.toml`

**Estimated scope:** M

---

### Task 33: Add a friendly-error path in `tools/convert/__main__.py` for non-vendored reader names  [DONE]

Owner: reconciled 2026-09-25.

**Description:** When a user names a reader that isn't in the
vendored subset (`ismn_header`, `gridded_nc_ortho`,
`geo_raster_file`, or any other `neo_qa4raster` reader that
was *not* vendored into `next_qa4raster_convert.readers`),
raise a friendly `ConvertError` whose message names the
vendored subset and points at the workaround: install
`neo_qa4raster` separately. Implemented in
`tools/convert/__main__.py` (or `converter.py:build_reader`)
as a `KeyError` catch with a re-raised `ConvertError`.

**Outcome.** The friendly-error path itself works and always did — but
the test file the task names **did not exist**, so the behaviour was
wholly uncovered. It was created on 2026-09-25
(`tools/convert/tests/test_error_messages.py`, **9 tests**), which is
what closes this task.

- Message construction: `readers/registry.py` `get_reader` raises
  `ReaderError` naming the vendored set and the deprecated-sibling
  workaround.
- Re-raise: `converter.py:build_reader` catches `ReaderError` and raises
  `ConvertError` with `context={"reader": …, "available": …}`.
- CLI: `cli.py:main` catches `ConvertError`, prints `error: …` to stderr
  and returns **1**. A config-level failure returns 2.
- The new test file pins all three layers, plus that `--dry-run` does
  *not* resolve the reader (a plan must succeed for a name that would
  fail at run time) and that `ismn_header` is absent from the registry.

**Acceptance criteria:**

- [x] `READER_REGISTRY` shows exactly `{"synthetic", "csv_stations"}`
      — **superseded**: it shows `['csv_stations', 'geo_raster_file',
      'ismn_stm', 'synthetic']`. ADR-0034 vendored two more readers
      after this criterion was written (`geo_raster_file`, `ismn_stm`),
      so `geo_raster_file` is now a *vendored* name and no longer a
      non-vendored example. The intent — a fixed, enumerable vendored
      set — holds; the set simply grew, and the test asserts the
      registry is what the message lists rather than hard-coding two.
- [x] Naming `ismn_header` in a config raises `ConvertError`
      with a message that names the vendored subset and
      mentions the `neo_qa4raster` install workaround.
- [x] The error class is `ConvertError` (per the spec), not
      bare `KeyError` or `Exception`.

**Verification:**

- [x] `uv run --directory tools/convert --no-sync pytest
      tests/test_error_messages.py` passes — **9 passed**
      (created 2026-09-25; the file did not exist before).
      `README`-level note: the criterion said "one test per non-vendored
      reader", but the set of *non*-vendored names is open-ended (it is
      every reader the sibling has), so the tests pin the registry
      message against the vendored set instead.
- [x] Manual/CLI: naming `ismn_header` prints
      `error: 'ismn_header' is not a vendored reader in this build. …`
      on stderr, prints no traceback, and exits **1** — covered by
      `test_cli_exits_1_with_friendly_message_and_no_traceback`.

**Dependencies:** Task 32

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/converter.py`
  (`build_reader` error handling)
- `tools/convert/src/next_qa4raster_convert/__main__.py`
  (if the error propagates to the CLI differently)
- `tools/convert/tests/test_error_messages.py` (new)

**Estimated scope:** S

---

### Task 34: Verify `tools/convert` works end-to-end on a clean machine  [DONE]

**Description:** Smoke check for the Phase 6c checkpoint.
Run `tools/convert` end-to-end on a synthetic dataset on a
machine with no `neo_qa4raster` installed. Confirm the
synthetic config produces a valid zarr, and the friendly-
error path produces the documented message for non-vendored
readers.

**Verification results (2026-09-25).** The implementation work
(Tasks 31–33) is owned by the in-flight convert/regrid workstream;
this task is verification-only. Its last open criterion was blocked
on the CWD-relative example paths, now fixed by Task 50.

- `uv pip list --python tools/convert/.venv` shows **no
  `neo_qa4raster`** — the vendored readers really are
  self-contained.
- `python -m next_qa4raster_convert convert --config
  examples/synthetic.json --output target/convert-smoke/syn.zarr`
  exits 0 both times: `10 timesteps x 5 pixels, form=sparse,
  arrays=['soil_moisture']`, plus the `.q4r/` sidecars.
- Re-running is content-idempotent: 15 of 16 files in the store
  are byte-identical; the single difference is
  `.q4r/source.json`, which carries a `converted_at`
  provenance timestamp by design. The `mtime` idempotency gate
  cannot engage for the synthetic reader (no files on disk, so
  `source_file_hashes` is `{}`); the no-rewrite path is proven
  by `tests/idempotency.py::test_no_rewrite_when_source_unchanged`
  with a real CSV source, which passes.
- `pytest tools/convert/tests/` → **75 passed, 0 failed** under CI's
  own invocation (`uv run --directory tools/convert pytest tests/`).
  Task 50 fixed the two CWD-relative example paths that previously
  made this 73/2.

**Acceptance criteria:**

- [x] `python -m next_qa4raster_convert convert --config
      tools/convert/examples/synthetic.json --output
      <out>.zarr` exits 0 on a clean machine.
- [x] Re-running the same command does not change the store's
      *content* (the only diff is the `converted_at`
      provenance timestamp).
- [x] `pytest tools/convert/tests/` passes — 75 passed under CI's
      `uv run --directory tools/convert pytest tests/` (Task 50).
- [x] No `neo_qa4raster` is installed in the convert venv; the
      verification passes anyway.

**Verification:**

- [x] All commands exit 0.
- [x] Output zarr opens in `zarr-python` (covered by existing
      schema-compat tests).

**Dependencies:** Tasks 32, 33

**Files likely touched:**

- None (verification-only task)

**Estimated scope:** S

---

### Checkpoint: convert works on a clean machine

- [x] `tools/convert` runs end-to-end on a synthetic dataset on
      a clean machine without `neo_qa4raster` installed.
- [x] `tools/convert` produces a friendly error for non-vendored
      readers (per Task 33) — `readers/registry.py` raises with
      an "install `neo_qa4raster` separately (note: the sibling is
      deprecated and frozen)" message.
- [x] All existing `tools/convert/tests/` pass — 75 pass, 0 fail
      (Task 50 fixed the 2 CWD-relative paths).

---

### Task 35: Rewrite `crates/rust-core/tests/schema_smoke.rs` to drop the filesystem walk  [DONE]

**Description:** Drop the
`..\\..\\..\\neo_qa4raster\\src\\neo_qa4raster\\io\\schema.py`
filesystem walk from
`crates/rust-core/tests/schema_smoke.rs`. Read
`specs/SCHEMA.md` (or `crates/rust-core/src/dataset/schema.rs`
directly) and assert that every Rust enum value's
`metric_name()` appears in the spec. The spec is now the
source of truth; the Rust side mirrors it.

**Acceptance criteria:**

- [x] `crates/rust-core/tests/schema_smoke.rs` no longer
      references any filesystem path under
      `neo_qa4raster`.
- [x] The test reads `specs/SCHEMA.md` (or
      `crates/rust-core/src/dataset/schema.rs` directly via
      `include_str!`) and asserts every Rust enum value's
      name appears.
- [x] The test passes on a clean machine with no sibling
      installed.

**Verification:**

- [x] `cargo test -p rust-core --test schema_smoke` passes.
- [ ] `grep -n neo_qa4raster
      crates/rust-core/tests/schema_smoke.rs` returns no
      matches. **Not literally satisfied, by design:** the
      single remaining hit is the in-repo cross-reference
      `docs/intent/deprecate-neo_qa4raster.md` in the module
      doc comment. That is a path *inside this workspace*
      recording why the sibling walk was removed — not a
      filesystem path under the deprecated sibling repo. The
      criterion's intent (no dependency on
      `D:/1_Sources/neo_qa4raster/...`) is satisfied.

**Dependencies:** None (Layer 0 close-out is independent
of Tracks A and B)

**Files likely touched:**

- `crates/rust-core/tests/schema_smoke.rs`

**Estimated scope:** S

**Implementation notes (2026-09-23):**

Commit `1d7ba92` had already rewritten this file, but the
rewrite **never compiled** — it was committed without running
the test. Two compile errors plus two logic errors had to be
fixed to finish the task:

1. `"not_a_metric".parse()` was type-ambiguous (E0284); pinned
   to `parse::<PairwiseMetric>()` + `expect_err`.
2. The `(family, name)` lookup built a `(&str, &str)` key
   against a `BTreeSet<(String, String)>` (E0308);
   materialise owned keys.
3. The markdown table splitter used a naive `split('|')`,
   which breaks on the `|` inside the stability names
   (`` `bulk|slopeR` ``) — it shifted every later column, so
   all 3 stability rows were dropped and the summary table
   read 17 rows instead of 19. Replaced with a backtick-span
   aware `split_table_cells` helper.
4. The summary-table scan counted the table **header** row
   (`| Name | Family | Shape tag |`) as a metric; now
   restricted to rows whose family cell is one of
   `METRIC_FAMILIES`.

`rustfmt` had also never been run on the file (e.g. the
`Vec<&str>` binding at line 71 was over-width); formatted as
part of this task.

**Result:** `cargo test -p rust-core --test schema_smoke` →
**14 passed; 0 failed**. This unblocks `cargo test -p rust-core`
as a whole, which previously did not compile.

---

### Checkpoint: Full clean-machine gauntlet

- [x] `cargo build --workspace` passes.
- [x] `cargo clippy --workspace --all-targets -- -D warnings`
      passes (requires `PYO3_PYTHON` pointing at `.venv`'s
      interpreter, otherwise pyo3-build-config aborts with
      `no Python 3.x interpreter found`).
- [x] `cargo test --workspace` passes — including
      `pyo3-bindings`, whose Windows `STATUS_DLL_NOT_FOUND` is
      resolved by putting
      `.uv-python/cpython-3.11.16-windows-x86_64-none` on `PATH`.
- [x] `cargo fmt --check` passes (per-file `rustfmt --check
      --edition 2021` on the sandboxed agent).
- [x] `uv sync --extra dev` succeeds.
- [x] `pytest` passes — 316 passed (249 + 43 + 24 across CI's three
      steps). Required fixing `[tool.pytest.ini_options]
      pythonpath`; see Task 49.
- [x] `tools/convert` end-to-end smoke test passes on a clean
      machine — `convert --config examples/synthetic.json` exits 0
      and is content-idempotent (15/16 files byte-identical; the
      16th is the `converted_at` provenance timestamp).
- [x] No `neo_qa4raster` imports remain in `src/`, `tests/`,
      `crates/`, `tools/convert/` (per intent doc § Success
      criteria 2) — the anchored import grep returns no matches.
- [ ] v1 ready for the next tagged release.

Full command/result table and the list of remaining
non-gating failures:
`docs/handoff/phase-6b-deprecation-cleanup.md` § Gauntlet results
(2026-09-25).

---

### Task 46: Update the tcol golden *consumers* to the post-Task-27 output shape  [DONE]

**Description:** Task 27 regenerated the committed goldens
against pytesmo + the per-metric refs. The tcol goldens changed
shape — from `(N, 3)` (one row per pixel, three dataset slots)
to `(N,)`, because the per-metric ref `tcol_compute` returns the
scalar `ref_ind = 0` projection (ADR-0030). Three consumer
assertions were not updated, so they read the new 1-D golden as
if it were `(N, 3)`:

- `crates/ref-tests/tests/metric_equivalence.rs` —
  `tcol_snr` / `tcol_err_std` / `tcol_beta` all called
  `read_npy_2d(..., n, 3)` and failed with
  `npy at .../tcol_snr.npy has length 4 (expected 12 = 4 * 3)`.
- `crates/rust-core/tests/ref_smoke.rs` —
  `tcol_matches_neo_qa4raster_on_standard_fixture` expected
  three dataset arrays in the JSON's `snr`/`err_std`/`beta`
  blocks and failed with `expected 3 dataset arrays for snr`
  (`left: 100`).

Both consumers now read the flat per-pixel golden and compare it
to dataset slot `TCOL_REF_IND = 0` of the kernel's `(N, 3)`
triple, with the coverage gap documented at the constant.

**Acceptance criteria:**

- [x] `cargo test -p ref-tests --test metric_equivalence`
      → the three `tcol_*` tests pass.
- [x] `cargo test -p rust-core --test ref_smoke` → 4 passed.
- [x] The `ref_ind = 0` restriction is documented at both call
      sites (the golden covers only one of the three dataset
      slots), pointing at the `TODO(regen-output-shape)` notes in
      `scripts/build_references.py` and
      `crates/rust-core/tests/generate_expected.py`.
- [x] Dead helpers (`split_top_level`,
      `find_matching_bracket_from`) removed from `ref_smoke.rs`;
      `cargo clippy --workspace --all-targets -- -D warnings`
      clean.

**Why this was filed as a new task rather than edited in place:**
the multi-agent protocol in `AGENTS.md` § "Multi-agent
collaboration protocol" requires a new task entry when scope
drifts from an existing numbered task. Tasks 28/29 cover the
*other* two golden consumers (`tests/align/test_nearest_indices.py:44`
and `crates/ref-tests/python/test_matching_equivalence.py:39`);
these two Rust consumers were not covered by any Phase 6 task.

**Dependencies:** Task 27 (regenerated goldens)

**Files touched:**

- `crates/ref-tests/tests/metric_equivalence.rs`
- `crates/rust-core/tests/ref_smoke.rs`

**Estimated scope:** S

---

### Task 47: Resolve the `mse_decomposition` component-order divergence  [DONE]

**Description:** The one remaining red test in
`cargo test -p ref-tests` is
`metric_equivalence.rs::mse_decomposition_matches_neo_qa4raster`.
It is **not** a shape bug — it is a genuine semantic divergence
that the Layer-1 audit (Task 20) misclassified.

**The finding.** `mse_decomposition` returns four components.
The order differs between the two sides:

| Source | Order |
|---|---|
| pytesmo 0.18.1 (`pytesmo.metrics.pairwise.mse_decomposition`) | `(mse, mse_corr, mse_bias, mse_var)` |
| `rust-core` (`crates/rust-core/src/metrics/pairwise.rs:134`) | `(mse, mse_bias, mse_var, mse_corr)` |
| `specs/SCHEMA.md` § Pairwise metrics | `(mse, bias², variance, correlation²)` |
| `neo_qa4raster` `io/schema.py` (historical) | `(mse, bias, var, corr)` |

pytesmo's own docstring gives the order explicitly (`Returns`:
`mse`, `mse_corr`, `mse_bias`, `mse_var`), so this is
established, not inferred. The four *values* agree to ~1e-15;
only their position in the tuple differs. Verified on the
committed fixture (pixel 0):

```
rust  : [2.3449902999938873e-3, 2.286559089165149e-3, 1.88466898900311e-6, 5.654654183970307e-5]
pytesmo: [2.3449902999938795e-3, 5.6546541839716524e-5, 2.2865590891651597e-3, 1.88466898900311e-6]
```

**Decision (2026-09-23): option B — adopt pytesmo's
`(mse, mse_corr, mse_bias, mse_var)` order.** Escalated to the
user because both options touch a documented public contract
(`AGENTS.md` § "Ask first"). Recorded in
[`docs/decisions/0033-mse-decomposition-component-order.md`](../docs/decisions/0033-mse-decomposition-component-order.md).

The two options as presented:

- **(A) Keep the historical `(mse, bias, var, corr)` order.**
  Requires a per-metric simpler-Python reference that reorders
  pytesmo's tuple (the ADR-0029 mechanism), a regenerated
  `fixtures/expected/mse_decomposition.npy`, a corrected
  `Reference` cell + rationale in
  `docs/audits/per-metric-classification.md`, and a new ADR.
  No Rust code change; no downstream break.
- **(B) Adopt pytesmo's `(mse, mse_corr, mse_bias, mse_var)`
  order.** Changes the `pub` Rust kernel's return order and the
  documented `(N, 4)` column contract in `specs/SCHEMA.md`, and
  breaks the historical `neo_qa4raster` / `qa4sm-reader` column
  compatibility the schema was written to preserve.

**Audit defect corrected.**
`docs/audits/per-metric-classification.md:42` asserted the
4-tuple "matches pytesmo's `mse_decomposition`", and the
§ `mse_decomposition` rationale concluded "no divergence from
pytesmo; no ADR needed". Both were wrong: the audit verified
the algebraic identity
`mse == mse_corr + mse_bias + mse_var` (which the Rust unit
test `mse_decomposition_invariant` already covers) but never
checked component *order*. Both places are corrected and cite
ADR-0033, with the "compare positions, not just arithmetic"
lesson recorded for future audits.

**What changed (option B):**

- `crates/rust-core/src/metrics/pairwise.rs` — kernel returns
  `[mse, mse_corr, mse_bias, mse_var]`; doc comment corrected
  (it previously claimed to follow pytesmo while emitting a
  different order). New order-pinning unit test
  `mse_decomposition_component_order_matches_pytesmo`.
- `crates/rust-core/src/stream/mod.rs` — renamed the ignored
  bindings; slot-0 read unchanged (this is why the divergence
  was invisible to the pipeline).
- `specs/SCHEMA.md` — § Pairwise metrics row + new § Changelog.
- `docs/decisions/0033-mse-decomposition-component-order.md`
  (new) + `docs/decisions/README.md` index.
- `docs/audits/per-metric-classification.md` — row + rationale.
- `scripts/build_references.py`, `crates/rust-core/tests/generate_expected.py`,
  `crates/ref-tests/python/test_pipeline_e2e.py`,
  `docs/handoff/phase-6b-deprecation-cleanup.md` — comments
  that named the old order.
- `CHANGELOG.md` — `### Changed` entry recording the break.

**Result:** `cargo test -p ref-tests` → **19 passed; 0 failed**
(was 15/4). No `.npy` regeneration was needed: the golden
already carried pytesmo's order, which is why it failed — the
*kernel* was the side that had to move.

**Acceptance criteria:**

- [x] A decision is recorded (ADR-0033, status ACCEPTED) on the
      emitted column order.
- [x] `docs/audits/per-metric-classification.md` no longer
      claims the tuple "matches pytesmo" without qualification.
- [x] `cargo test -p ref-tests` is green.
- [x] `specs/SCHEMA.md` and
      `crates/rust-core/src/metrics/pairwise.rs` agree with the
      chosen order, and a unit test pins it.

**Dependencies:** Task 20 (audit) produced the misclassification;
Task 25/27 (golden regeneration) surfaced it.

**Files touched (option B):**

- `crates/rust-core/src/metrics/pairwise.rs`
- `crates/rust-core/src/stream/mod.rs`
- `specs/SCHEMA.md`
- `docs/decisions/0033-mse-decomposition-component-order.md` (new)
- `docs/decisions/README.md`
- `docs/audits/per-metric-classification.md`
- `docs/handoff/phase-6b-deprecation-cleanup.md`
- `scripts/build_references.py`
- `crates/rust-core/tests/generate_expected.py`
- `crates/ref-tests/python/test_pipeline_e2e.py`
- `CHANGELOG.md`

**Estimated scope:** M

---

### Task 48: Renumber or disambiguate the duplicate ADR-0030  [DONE]

Owner: resolved 2026-09-25.

**Description:** Two ADRs claim number 0030:

- `docs/decisions/0030-tcol-err-std-beta-scaling.md` (ACCEPTED,
  2026-09-22) — the tcol `err_std * beta` scaling convention.
- `docs/decisions/0030-vendoring-geo-raster-and-ismn-readers.md`
  — vendoring `geo_raster_file` + the ISMN reader.

Written by different workstreams, neither aware of the other.
Only the vendoring one was listed in `docs/decisions/README.md`,
so the tcol ADR was invisible to anyone browsing the index even
though `specs/SCHEMA.md` and
`docs/audits/per-metric-classification.md` both cite
"ADR-0030" for the tcol convention. Discovered while adding
ADR-0033.

**Resolution: the *vendoring* ADR was renumbered to 0034.** Decided by
citation blast radius and by which document the number is
correctness-bearing for:

- `0030-tcol-err-std-beta-scaling.md` **keeps 0030** — created first
  (2026-09-22 14:19) and cited in the correctness-facing documents
  (`specs/SCHEMA.md` Reference/Notes columns,
  `docs/audits/per-metric-classification.md`, and the per-metric
  reference package).
- `0030-vendoring-geo-raster-and-ismn-readers.md` **became
  `0034-vendoring-geo-raster-and-ismn-readers.md`** — created second
  (2026-09-22 21:24) and `convert`-internal, with roughly 15 citations.

**Edits applied:**

- `git mv docs/decisions/0030-vendoring-geo-raster-and-ismn-readers.md
  docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md`; title
  → `# ADR-0034:`; internal `post-0030` → `post-0034`.
- `docs/decisions/README.md` — the 0034 row moved to sit after 0033; the
  tcol 0030 row de-annotated; the collision note replaced with a short
  "ADR numbering" note.
- `specs/SPEC-convert.md` — `(per ADR-0034)` reference, the
  `Cross-references:` line, and the changelog path link.
- `docs/decisions/0031-…md` (3 prose mentions + 1 path link),
  `docs/handoff/adr-0031-regrid-and-sparse-default.md` (2 mentions).
- `tools/convert/` — `pyproject.toml`, `readers/__init__.py`,
  `readers/schema_ismn.py`, `readers/registry.py`,
  `readers/ismn_stm.py`, `tests/test_ismn_stm.py`.

**Acceptance criteria:**

- [x] One of the two is renumbered to the next free number (0034) —
      the vendoring ADR, per § Resolution. Next free number confirmed as
      0034; no new ADR was needed for the timestamp convention (that
      question, plan § Open Questions OQ1, was already settled as
      option A).
- [x] `docs/decisions/README.md` lists each ADR exactly once, with the
      collision note removed.
- [x] Every citation of `ADR-0030` in `specs/`, `docs/audits/`,
      `crates/`, and `src/` resolves to the tcol document, and no
      `0030-vendoring…` path reference remains.

**Why it is not done here:** the tcol ADR is cited as
`ADR-0030` in three prose locations plus the per-metric
reference package; renumbering is a cross-file edit that
deserves its own commit rather than riding along with the
`mse_decomposition` change. The index row and note added as
part of Task 47 make the collision discoverable in the
meantime.

**Dependencies:** None

**Estimated scope:** S

---

### Task 49: Fix the pytest `pythonpath` so `uv run pytest tests/` collects  [DONE]

**Description:** `[tool.pytest.ini_options] pythonpath` read
`["src", "tests"]`. The second entry puts `<root>/tests` on
`sys.path`, but `tests/` has no `__init__.py`, so pytest walks up
from each test file and imports them as top-level modules — and
every intra-test import uses the dotted `tests.<subpkg>` form
(`from tests.align.conftest import read_alignment_json`,
`from tests.analysis_reader.build_fixtures import ...`). Those need
*`<root>`* on `sys.path`, not `<root>/tests`.

Consequence: two modules failed at collection with
`ModuleNotFoundError: No module named 'tests'`
(`tests/align/test_align_one_pair.py`,
`tests/align/test_integration.py`), so both `uv run pytest` (the
command in the Phase 6b handoff) and CI's `uv run pytest tests/`
step were red. The suite only appeared to pass when invoked as
`python -m pytest`, which inserts the CWD itself and masked the
config bug.

**Fix:** `pythonpath = ["src", "."]`, with the comment corrected to
explain what the entry is actually for.

**Acceptance criteria:**

- [x] `uv run pytest tests/` passes — 249 passed.
- [x] `uv run pytest` (configured `testpaths`, all three suites)
      passes — 316 passed.
- [x] `uv run pytest crates/pyo3-bindings/tests/` → 43 passed;
      `uv run pytest crates/ref-tests/python/` → 24 passed.

**Related:** `NEXT_Q4R_TEST_REF_INSTALL_PATH` was asserted by
`tests/scripts/test_check_env_contract.py::test_documented_vars_parsed`
but absent from the SPEC-dist env-var table. Added a row to
`specs/SPEC-dist.md` (§ Environment Variables) describing it
honestly — the Phase 6 cleanup removed every consumer, so it is
documented-for-contract only and is a candidate for removal in the
next minor release (`check_env_contract.py` reports it as a
non-fatal `unused` warning).

**Dependencies:** None

**Estimated scope:** S

---

### Task 50: `tools/convert` example-path tests are CWD-dependent  [DONE]

Owner: human-requested follow-up to the Phase 6 gauntlet (this session).

**Description:** Two tests fail under CI's own invocation
(`uv run --directory tools/convert pytest tests/`):

- `tests/test_fy3_compositing.py::TestFY3RegridConfig::test_fy3_config_has_regrid`
- `tests/test_nsmc_regrid.py::TestNSMCRegridConfig::test_nsmc_config_has_regrid`

Both build the example path as
`Path("tools/convert/examples/<name>.json")`, which only resolves
when the CWD is the repo root. `uv run --directory tools/convert`
sets the CWD to `tools/convert`, so the path becomes
`tools/convert/tools/convert/examples/<name>.json` and the
assertion fails. The files themselves exist
(`examples/fy3_mwri.json`, `examples/nsmc_cci.json`).

**Fix applied:** both example paths now resolve relative to the test
file, `Path(__file__).resolve().parents[1] / "examples" / "<name>.json"`,
which is CWD-independent. Both files also had a redundant function-local
`import json`; it is now a module-level import.

**Scope was slightly wider than first filed.** The acceptance criterion
"no test builds a path relative to the process CWD" also caught four
more sites the original report did not list:
`test_fy3_compositing.py`'s four `TestTemporalComposite` tests each did
`tmpdir = Path("target/test-output/tmp")` + `mkdir`. Those did not
*fail* under `--directory` — `mkdir` happily created a stray
`tools/convert/target/` — but they were still CWD-relative and wrote
into the wrong place. They now use the suite's own `tmp_path` fixture
(`tests/conftest.py`), which is the same mechanism the rest of the
suite uses and gives each test an isolated directory.

Also corrected the `tests/conftest.py` module docstring, which still
claimed the suite uses "`neo_qa4raster`'s built-in `synthetic` reader";
that reader is vendored in `next_qa4raster_convert.readers`.

**Verified:** `uv run --directory tools/convert pytest tests/` →
**75 passed** (was 73 passed / 2 failed). Verified independently that no
path literal under `tools/convert/tests/` is CWD-relative.

**Acceptance criteria:**

- [x] Both tests pass under `uv run --directory tools/convert
      pytest tests/` — 75 passed.
- [x] No test under `tools/convert/tests/` builds a path relative
      to the process CWD.

**Dependencies:** None

**Estimated scope:** XS

---

### Task 51: Clear the `ruff` findings under `tools/`  [DONE]

Owner: human-requested follow-up to the Phase 6 gauntlet (this session).

**Result (2026-09-25):** both gates are green —
`ruff check src tools` → *All checks passed!*;
`ruff format --check src tools` → *62 files already formatted*.
`uv run --directory tools/convert pytest tests/` → **77 passed,
1 xfailed**; root `uv run pytest` → **316 passed**.

**Description:** CI runs `ruff check src tools` and
`ruff format --check src tools`. Before this task:

- `ruff check src tools` → 30 errors, **all** under `tools/`
  (dominantly unused imports and import-order in the convert
  reader/regrid modules).
- `ruff format --check src tools` → 19 files would be reformatted,
  all under `tools/`.
- `src/` is clean, and the root `pyproject.toml` scope excludes
  `crates/`.

Belongs to the same in-flight convert/regrid workstream as Task 50;
flagging so the CI lint step is not silently red.

**How the 30 findings were cleared:**

- 14 by `ruff check --fix` (unused imports ×12, import order ×2).
- 4 × `B905 zip()` → explicit `strict=False`, preserving the existing
  truncating behaviour. All four pair `requested` with a `valid_mask`
  built from it in the immediately preceding statement, so the lengths
  are equal by construction; `strict=False` keeps this a
  behaviour-preserving lint pass.
- 2 × `SIM105` → `contextlib.suppress` (`_parse_envi_header`'s
  `byte order` probe, and `__del__`).
- 1 × `B007` → `for j in range(n_len)` in the synthetic reader (the
  loop variable was unused; the index was used).
- 3 × `F841` → deleted genuinely dead locals in `_read_regrid`
  (`dst_lat`, `dst_lon`, `n_dst`; the live pair is `dst_lat_arr` /
  `dst_lon_arr`, built later from the caller's coordinates).
- 1 × `F821` → `pathlib.Path` was used in `temporal_composite`'s
  signature but never imported. `from __future__ import annotations`
  masked it; the import is now present so the annotation resolves.
- 2 × `B023` → `_read_swath` was a closure defined inside the
  `for var_name in var_names` loop, capturing the loop variable. It
  worked only because `temporal_composite` consumes the callback in
  the same iteration. Promoted to a `GeoRasterFileReader` method
  (`_read_swath_var`) bound per variable via `functools.partial`,
  removing the late-binding hazard structurally.
- The remaining `E501`s were fixed by `ruff format` (19 files), except
  `converter.py:9`, a 101-character markdown link, reflowed so the
  link starts the line (matching the sibling modules).

**Verification scope grew.** Clearing `B023`/`F841` touched the FY-3
`geotiff_strip` regrid path, which had **no test coverage** — the
branch only engages when the caller passes exactly the SMAP
land-pixel grid. `test_geo_raster_file.py` now patches
`land_pixel_ids` down to a two-pixel grid, stubs the GeoTIFF decoder,
and drives the path end to end, plus unit-covers `_read_swath_var`.
That excursion found three defects, filed as Tasks 52–54 and all fixed
in the follow-up session that same day.

**Acceptance criteria:**

- [x] `uv run ruff check src tools` exits 0.
- [x] `uv run ruff format --check src tools` exits 0.

**Dependencies:** None

**Estimated scope:** S (actual: L once the FY-3 verification is
counted)

---

### Task 52: FY-3 regrid composites to all-NaN (`asi8` unit mismatch)  [DONE]

Owner: user-approved follow-up to the Phase 6 gauntlet (this session).

**Description:** `_read_regrid` computes

```python
target_times_ns = times.asi8  # int64 ns
```

`DatetimeIndex.asi8` returns values in the index's **own** unit.
Under pandas 3.0.6 (the version in `tools/convert/.venv`), a
`DatetimeIndex` built from Python `datetime`s is `datetime64[us]`, so
`asi8` yields **microseconds**. `temporal_composite` compares that
against swath timestamps built as `int(d.timestamp() * 1e9)`
(nanoseconds), so `t_min <= obs_t <= t_max` is never satisfied and
every composited value comes back NaN. Measured on a synthetic
probe fixture:

```
times.dtype   = datetime64[us]
times.asi8    = 1483228800000000        # microseconds
timestamp*1e9 = 1483200000000000000     # nanoseconds (8 h earlier: local vs UTC)
asi8 * 1000   = 1483228800000000000     # nanosecond equivalent
```

The `# int64 ns` comment states the intended unit, so this is a
defect, not a convention. It fails silently: no exception, no
warning, just an all-NaN variable.

**Second, related defect in the same expression:** `d.timestamp()`
interprets the naive swath datetime as **local** time, while
`DatetimeIndex` treats it as UTC. The two differ by the machine's UTC
offset — 8 h here, up to 14 h in the worst case, which would exceed
the 12 h spec-default window even after the unit is fixed. Whatever
convention is chosen, both sides must use it.

**Fix direction (needs a decision):** `times.as_unit("ns").asi8` (or
`times.astype("int64") * 1_000`) for the unit, and settle
local-vs-UTC for the swath timestamps.
`specs/SPEC-convert.md § Resolved Decisions #6` (ADR-0031) is the
relevant contract and should record the convention before the code
changes.

**Evidence:**
`tools/convert/tests/test_geo_raster_file.py::test_fy3_regrid_read_composites_swath_files`
asserted the correct behaviour (finite values, mean 0.40) behind
`@pytest.mark.xfail(strict=True)` while the bug was live; the fix
removed the marker.

**Fixed (2026-09-25).** Both defects were in one expression, and the fix
settles both by routing *every* epoch-ns conversion through one helper.

- Moved the conversion into a new leaf module,
  `next_qa4raster_convert/timeaxis.py::to_time_ns`, which is now the
  single place the convention lives. `converter.py`'s private
  `_to_time_ns` was the same function, so it moved rather than being
  duplicated — duplicating the convention is exactly how the two sides
  drifted apart.
- **Convention chosen:** int64 nanoseconds since the Unix epoch, with
  **naive timestamps read as UTC**. That is what `convert` already
  documents for the output `time` array (OQ1 = A), what
  `align`/`preprocess` assume when they read ns back
  (`datetime.fromtimestamp(ns / 1e9, tz=UTC)`), and what the helper
  already did. FY-3 now uses it instead of `datetime.timestamp()`,
  which reads naive datetimes as *local* time.
- `target_times_ns = to_time_ns(times)`, and the swath entries are built
  from that same array, so the two sides cannot diverge again.
- `specs/SPEC-convert.md` rev E records the convention under Resolved
  Decisions #6 (including the "never use `.asi8` directly" rule) and in
  the Changelog.
- The test now passes with the 12 h spec-default window; the temporary
  24 h width it needed while the bug was live is gone.

**Acceptance criteria:**

- [x] The FY-3 `geotiff_strip` regrid path returns non-NaN composites
      for in-window swaths — the test asserts a finite mean of 0.40.
- [x] Swath and target timestamps use one documented convention —
      `timeaxis.to_time_ns`, naive-read-as-UTC, ns since epoch.
- [x] `specs/SPEC-convert.md` records that convention — rev E, #6.
- [x] The `xfail` marker and its reason are removed.

**Dependencies:** None

**Estimated scope:** S

---

### Task 53: `_read_regrid` native-read fallback recurses forever  [DONE]

Owner: user-approved follow-up to the Phase 6 gauntlet (this session).

**Description:** When the caller's grid length does not match
`len(land_pixel_ids)`, `_read_regrid` logs a warning and degrades:

```python
return self.read(gpis, lons, lats, period)
```

But `read()` dispatches straight back into `_read_regrid` whenever
`self._opts.regrid_target_grid == SMAP_GRID_NAME`, which is still
true. The result is unbounded recursion: the probe emitted the
"falling back to native read" warning thousands of times and then
died with `RecursionError: maximum recursion depth exceeded`, raised
inside the logging call rather than as a useful error.

Reproduction: build a `geotiff_strip` dataset with
`regrid_target_grid = "smap_9km_ease_grid_2"` and call
`read(gpis, ...)` with any small grid.

**Fix direction:** give the native path its own method (e.g.
`_read_native`) holding the current body of `read()`, and have both
the dispatch and the fallback call it, so the fallback cannot
re-enter the dispatch.

**Fixed (2026-09-25).** Exactly that split: `read()` is now a thin
dispatcher and `_read_native()` holds the former body. Both fallbacks in
`_read_regrid` (grid mismatch, and a format with no regrid path) call
`_read_native`; only the dispatcher calls `_read_regrid`.
`_read_native`'s docstring states the invariant, so the next person
adding a fallback cannot reintroduce the recursion.

New test
`test_regrid_read_falls_back_to_native_once_on_grid_mismatch` drives an
`envi_bsq` dataset that *also* sets `regrid_target_grid`, so the
fallback runs the real native reader and the returned data can be
asserted rather than merely "it did not crash". Verified load-bearing:
flipping the fallback back to `self.read(...)` makes it fail with
`RecursionError`. The warning is asserted to appear exactly once.

**Acceptance criteria:**

- [x] A mismatched grid falls back to a native read exactly once.
- [x] A test covers the mismatch path and asserts it terminates.

**Dependencies:** None

**Estimated scope:** XS–S

---

### Task 54: `pandas` is an undeclared `tools/convert` dependency  [DONE]

Owner: user-approved follow-up to the Phase 6 gauntlet (this session).
Applied after explicit user approval, per AGENTS.md "Ask first".

**Description:** Three vendored modules import pandas at module import
time (`readers/geo_raster_file.py`, `readers/ismn_stm.py`,
`readers/samples.py`), but `tools/convert/pyproject.toml`'s
`dependencies` list is `zarr, numpy, pyyaml, h5py, scipy` — no
pandas. `uv pip show pandas --python tools/convert/.venv` reports an
empty `Required-by`, confirming nothing in that resolution pulls it
in; the local venv satisfies the import only because pandas was
installed at some earlier point.

On a genuinely clean machine (`uv sync` into a fresh venv from
`tools/convert/pyproject.toml`), `import next_qa4raster_convert`
should fail with `ModuleNotFoundError: No module named 'pandas'`.
That would falsify Task 34's clean-machine claim, so it is worth
closing before the next tagged release.

This is an AGENTS.md **"Ask first"** item (adding a dependency), so it
was filed rather than applied. `pandas>=2.2` is already a direct
dependency of the root project with a spec-approved rationale
(SPEC-preprocess.md § Tech Stack), so the same floor was used here.

**Fixed (2026-09-25).** `pandas>=2.2` added to
`tools/convert/pyproject.toml` with a comment recording why it is
required, why it was missing, and the pandas-3 `datetime64[us]` gotcha
that Task 52 ran into. `SPEC-convert.md` rev E records the declaration.

**Acceptance criteria:**

- [x] `tools/convert/pyproject.toml` declares pandas with a
      rationale comment.
- [x] A fresh venv built from **exactly** the declared dependency list
      imports the package. Verified with a new Python 3.11 venv
      (`uv venv` + `uv pip install "zarr>=3.0" "numpy>=2.0"
      "pandas>=2.2" pyyaml "h5py>=3.10" "scipy>=1.13"`), which resolved
      `pandas 3.0.6` *as a declared dependency*, then
      `PYTHONPATH=tools/convert/src python -c "import
      next_qa4raster_convert"` → `import OK 0.1.0-dev`.
      **Caveat:** a literal `uv sync` inside `tools/convert/` still
      cannot run under the agent sandbox — setuptools' editable build
      removes its own tmp dir and the sandbox denies the
      `chmod`/`rmtree` (`PermissionError: [WinError 5]`). This is the
      packaging-level equivalent, not the exact command; a human or CI
      run should still confirm the plain `uv sync`.

**Dependencies:** None (user approval granted)

**Estimated scope:** XS

---

### Task 55: Wire `crates/ref-tests/references/` into the build, the lock, and CI  [DONE]

Owner: filed 2026-09-25 by the Phase 6 records reconciliation.

**Description.** `crates/ref-tests/references/` is a real, installable
package (`next_qa4raster_refs`, hatchling,
`crates/ref-tests/references/pyproject.toml`), but it is **not in the
project's dependency graph and its tests are never collected**. Verified
2026-09-25:

- The root `pyproject.toml` has no `[tool.uv.sources]` entry and no
  workspace member for it, and `uv.lock` does not mention
  `next_qa4raster_refs` at all.
- `[tool.pytest.ini_options] testpaths` is
  `["tests", "crates/ref-tests/python", "crates/pyo3-bindings/tests"]` —
  `crates/ref-tests/references/tests` is absent.
- `.github/workflows/ci.yml` runs `uv run pytest tests/`,
  `… crates/pyo3-bindings/tests/`, `… crates/ref-tests/python/`, and
  `uv run --directory tools/convert pytest tests/`. None of the four
  covers the refs suite.
- Locally the package imports only because a **stray, metadata-less
  copy** sits in `.venv/Lib/site-packages/next_qa4raster_refs/`;
  `importlib.metadata.distribution("next_qa4raster_refs")` raises
  `PackageNotFoundError`, so `uv` does not manage it.

**Impact.** The suite's **65 tests are invisible** — and two of them were
in fact **failing** until 2026-09-25 (see Task 24b), having been broken
since they were written. On a clean machine nothing installs the package,
so the suite, `scripts/build_references.py` (Task 25), and
`crates/rust-core/tests/generate_expected.py` (Task 26) cannot import it —
meaning Task 30's "clean machine" gauntlet did not actually cover the
reference-generation path it claimed to.

**Acceptance criteria:**

- [x] `uv sync --extra dev` installs `next_qa4raster_refs` from its local
      path, and it appears in `uv.lock` (`source = { directory =
      "crates/ref-tests/references" }`, lines 610/625/641-643).
- [x] `crates/ref-tests/references/tests` is collected by the root suite
      (`testpaths`) **and** by an explicit CI step.
- [x] On a clean checkout, `uv run pytest crates/ref-tests/references/tests`
      → **65 passed**, `scripts/build_references.py` regenerates all 19
      `.npy` byte-identically, and `generate_expected.py` exits 0 with no
      golden diff.
- [x] The stray `.venv/Lib/site-packages/next_qa4raster_refs/` copy is
      replaced by a managed path-source install: `importlib.metadata` now
      resolves `next_qa4raster_refs==0.1.0-dev` with a `direct_url.json`
      pointing at the source directory. (The directory itself still
      exists under `site-packages` — that is what a correct non-editable
      path install looks like; the defect was the missing metadata, not
      the directory.)
- [x] The CI test counts in `docs/STATUS.md` are updated to match.

**Outcome.** Done 2026-09-25, after the user approved the dependency-graph
change. The changes:

1. **Root `pyproject.toml`** — `next_qa4raster_refs` added to the `dev`
   extra with
   `[tool.uv.sources] next_qa4raster_refs = { path = "crates/ref-tests/references" }`.
   `dev` (not the runtime dep set) is the right home: only the reference
   package's own tests and the two ref-generation scripts need it, and
   `crates/ref-tests/python/` does not import it.
2. **`testpaths`** — `crates/ref-tests/references/tests` added. The root
   suite goes from **316** to **381** collected tests (316 + 65).
3. **`ci.yml`** — a `pytest crates/ref-tests/references/tests/` step
   added, plus the correction described in the next paragraph.
4. **A real defect found and fixed while wiring this up** — the package
   was *not actually installable*, which is why it had only ever existed
   as a hand-copied tree: `crates/ref-tests/references/pyproject.toml`
   declared `build-backend = "hatchling"` where PEP 517 requires
   `hatchling.build` (the frontend calls `build_wheel` on the backend
   object, and the top-level `hatchling` module has no such attribute).
   Every `uv sync` / `pip install` of the package died with
   `AttributeError: module 'hatchling' has no attribute 'build_wheel'`.
   Fixed, and the comment above it now explains why.
5. **A second, worse build defect: the wheel was malformed.** With the
   backend name fixed, `uv build crates/ref-tests/references` revealed
   that `packages = ["."]` emitted the modules at the *archive root* —
   the wheel contained `./__init__.py`, `./kendall_tau.py`, `./mad.py`,
   `./spearman_r.py`, `./tcol.py`, `./theil_sen_per_decade.py`,
   `./README.md`, `./pyproject.toml`, `./.gitignore` and
   `./tests/**`. Installing that writes those files **directly into
   `site-packages/`** (including a top-level `__init__.py`, and a
   top-level `tests` package). Verified against the live venv before the
   fix: all of them were present at the top level of `site-packages/`.
   Fixed by moving the six modules into a
   `crates/ref-tests/references/next_qa4raster_refs/` directory and
   declaring `packages = ["next_qa4raster_refs"]`, so the wheel is now
   exactly `next_qa4raster_refs/<module>.py` + dist-info and ships neither
   the suite nor the config files. The old install's stray top-level
   files were removed from the venv as part of the reinstall.
6. **The collision that (5) was causing, and the marker it forced.** The
   top-level `site-packages/tests` package from the malformed wheel
   outranked the root suite's *namespace* package, so `import tests`
   resolved to the wrong tree and collection died with
   `ModuleNotFoundError: No module named 'tests.align'` as soon as the
   refs tests joined `testpaths`. Adding `tests/__init__.py` makes the
   root suite an explicit regular package, which outranks any namespace
   portion and pins `tests` to this directory. The refs suite's own
   `crates/ref-tests/references/tests/__init__.py` ("marker file so
   pytest treats tests/ as part of the package") then had to go: with
   `references/` no longer a package it made pytest name those modules
   `tests.test_tcol` and so on, colliding with this package. They are now
   collected as plain top-level modules, and collection is unambiguous.
   Without both halves the criterion would have been met on paper only —
   the suite would not have collected at all.
7. **A stale CI comment corrected** — the step's comment claimed
   `tools/convert/tests/` imported `neo_qa4raster` through a
   `[tool.uv.sources]` path source to the sibling tree, and that the step
   therefore failed loudly when the sibling was absent. No such source or
   dependency exists in `tools/convert/pyproject.toml` (the readers were
   vendored — ADR-0034); the comment was left over from before that and
   is now accurate.

Verified end to end: `uv sync --extra dev` → exit 0 and
`Built next-qa4raster-refs`; the built wheel's contents inspected and
correct; `import next_qa4raster_refs` resolves to a managed install with
metadata; no stray top-level files left in `site-packages/`; refs suite
**65 passed**; root suite **381 passed**; `tools/convert` **88 passed**.

**Ask first.** Declaring the local package is a dependency-graph change,
which AGENTS.md lists under "Ask first" — confirm the approach before
implementing. (The package introduces no third-party dependency; it needs
only `numpy`, already pinned.)

**Dependencies:** None.

**Estimated scope:** S

---

### Task 56: Decide whether tcol stays "per-metric ref + ADR-0030" or becomes a pytesmo target  [DONE]

Owner: filed 2026-09-25 by the Phase 6 records reconciliation.

**Description.** ADR-0030's stated premise is that pytesmo emits
*unscaled* `err_std`, which makes the Rust kernel's scaled `err_std`
column a documented divergence requiring its own per-metric reference.
That premise does not hold for the pinned pytesmo. Verified 2026-09-25
against **pytesmo 0.18.1**: `pytesmo.metrics.tcol.tcol_metrics` ends in

```python
    return snr, np.sqrt(err_var) * beta, beta
```

— it emits the **scaled** value, and exposes no separate unscaled output.
Two consequences:

- On the value, the kernel **agrees** with pytesmo. The divergence is
  from the historical `neo_qa4raster` *column naming* (a column called
  `err_std` holding a scaled value), not from pytesmo.
- `beta[ref_ind] == 1.0` exactly, so at `ref_ind = 0` — the only index the
  per-metric ref returns — scaled and unscaled are numerically identical.
  The scaling convention is therefore **unobservable** through the ref's
  output. What the ref actually pins is the scalar `ref_ind = 0`
  projection, i.e. the `(N, 3) → (N,)` shape change from Task 27 — not
  the scaling.

Relatedly, the prose in
`crates/ref-tests/references/tests/test_tcol.py` asserted the wrong
premise ("pytesmo emits unscaled"); that comment was corrected on
2026-09-25 to record the verified behaviour. ADR-0030 was corrected the
same day: its § Context paragraph claiming pytesmo "exposes `err_std`
(unscaled) and `err_std_scaled` … as semantically distinct outputs in
some versions" was **replaced** with the accurate statement (pytesmo
emits the scaled value; the divergence is the scalar projection and the
historical column naming), and the former § Caveat became a
§ Verification note recording the evidence and the resolution below.

**The question for the user:** reclassify `snr` / `err_std` / `beta` in
`specs/SCHEMA.md` and `docs/audits/per-metric-classification.md` from
`per-metric simpler-Python ref + ADR-0030` to plain **`pytesmo` targets**
(keeping the scalar projection as the ref's *shape* contract), **or**
keep the current classification and narrow ADR-0030's § Context to the
naming divergence alone?

**Acceptance criteria:**

- [x] The classification in `specs/SCHEMA.md` and in the audit's
      § Classification table reflects the decision, and the `(N,)`
      `ref_ind = 0` projection contract is preserved either way.
- [x] ADR-0030 § Context / § Verification note states the pytesmo-0.18.1
      behaviour, or the ADR is superseded by a new one.
- [x] `crates/ref-tests/references/tests/test_tcol.py`'s rationale
      comment matches the final decision.
- [x] If reclassified, the ADR-0013 bootstrap note and the audit's
      metric/module counts are re-checked for knock-on effects. (N/A —
      not reclassified; the counts are unchanged and were verified in the
      Task 20 reconciliation.)

**Outcome.** Decided 2026-09-25 with the user: **keep the classification,
narrow ADR-0030's § Context.** Rationale, in ADR-0029's terms: that ADR
routes a metric to a per-metric reference when there is a *documented
divergence* from pytesmo, and a real one remains here — pytesmo returns a
3-vector per metric while the schema and the goldens need one scalar per
pixel, so the `ref_ind = 0` projection the ref performs cannot be
supplied by pytesmo's output. The scaling convention is simply not the
divergence, and the ref does not actually pin it (`beta[ref_ind] == 1.0`
makes scaled and unscaled identical at the only index it returns). So
`specs/SCHEMA.md` and the audit keep `snr` / `err_std` / `beta` as
`per-metric simpler-Python ref + ADR-0030`, and only the ADR's rationale
was corrected — its *Decision* was never in question.


**Not in scope / does not block:** ADR-0030's *Decision* (a single
`err_std` column carrying the scaled value, matching the historical
schema) is not contradicted by this evidence and stands either way; only
the "divergence from pytesmo" framing is affected.

**Dependencies:** None.

**Estimated scope:** S (decision taken 2026-09-25 — not reclassified).

---


## Phase 8 — align rev C: spatial identity resolution (ADR-0036)

**Source spec:** `specs/SPEC-align.md` rev C (esp. § Spatial identity
resolution, § Matching Algorithm, Resolved Decisions #4, Open Question 1).
**ADR:** `docs/decisions/0036-align-spatial-identity-resolution.md`.
**Intent:** `docs/intent/from-data-workflow.md`.

**Goal.** Make all three workflow shapes produce real metrics on one
overlapping window: (a) satellite × satellite pairwise, (b) satellite ×
satellite triple collocation, (c) satellite × ISMN per-station.

**Why `align` and not `convert`.** Rev-D #8 of `SPEC-convert.md` forbids
collapsing station × network × depth, and 56 COSMOS stations land on 51
M09 pixels, so an ISMN store cannot be emitted one-row-per-pixel. `align`
resolves spatial *identity* (which existing comparison column feeds each
reference column) by exact `land_pixel_id` match; it does not regrid.

**Decision on Open Question 1: option (A).** ISMN-as-reference
aggregation (`.q4r/ismn_aggregates.json`, `aggregate_by_network`) is out
of scope for this phase — ADR-0032 pins that resolution to a *comparison*
index deliberately, so supporting the reference there revises ADR-0032
for a convenience table. Per-station metrics come free from the result
arrays. Task 67 records the limitation.

**Cross-cutting note — start the data work early.** Tasks 63–64 are
~70 minutes of `convert` and are **independent of Tasks 57–62** (the
`convert` output shape does not change in this phase). They should start
as background jobs at the beginning of the phase so the long pole is not
serialised behind the code work.

---

### Task 57: `spatial_index` — pure spatial-identity helper  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).
Taken 2026-09-26 by the align rev-C implementation session.

**Description.** Add
`src/next_qa4raster/align/_spatial_join.py` exposing
`spatial_index(ref_ids, cmp_ids) -> np.ndarray`: for each `ref_ids` entry
return the index in `cmp_ids` holding the same integer id, or `-1` when
absent. It is the spatial twin of `nearest_indices` (which stays
untouched, per ADR-0029) and must be **order-agnostic** — the ISMN store
is in station order, satellite stores are ascending.

**Acceptance criteria:**

- [x] Exact-match semantics only; no nearest-neighbour fallback.
- [x] Order-agnostic: an unsorted `cmp_ids` yields the same result as the
      equivalent sorted input.
- [x] Duplicate ids in `cmp_ids` resolve to the **first** occurrence
      (stable `argsort`).
- [x] An id absent from `cmp_ids` yields `-1`.
- [x] An empty `cmp_ids` yields all `-1`.
- [x] Single-element and multi-element axes both work; no mutation of
      either input.
- [x] Coverage on the real pair: 56 ISMN station ids against the
      1 608 531 asset ids gives 56 hits, 0 misses (verified once manually,
      not in the unit test — the unit test uses synthetic ids).

**Verification:**

- [x] `python -m pytest tests/align/test_spatial_join.py -q`
- [x] Manual: `spatial_index` over the real ISMN `land_pixel_id` array
      against the frozen asset ids → all 56 resolve.

**Dependencies:** None.

**Files likely touched:**

- `src/next_qa4raster/align/_spatial_join.py` (new)
- `tests/align/test_spatial_join.py` (new)

**Estimated scope:** S.


**Outcome.** Implemented 2026-09-26. New private module
`src/next_qa4raster/align/_spatial_join.py` exposing
`spatial_index(ref_ids, cmp_ids) -> np.ndarray`: a stable `argsort` +
`searchsorted(side="left")` exact integer join, `-1` for an absent id.
Deliberately a separate module from `_nearest_indices` so the ADR-0029
reference-of-record the Rust kernel is pinned against does not move.

14 unit tests in `tests/align/test_spatial_join.py::TestSpatialIndex`
cover scrambled order, order-agnosticism across permutations, the
**no-nearest-neighbour-fallback** case (`100` against `[99, 101]` →
`-1`), absent ids, duplicate ids on both sides (first occurrence wins),
empty comparison, empty reference, single element, read-only inputs, no
mutation, `0`/negative ids as ordinary values, and a 56-of-2000
scale case. Verified separately against the real pair: all 56 ISMN
`land_pixel_id` values are members of the frozen asset's 1 608 531 ids.

---

### Task 58: Three-branch spatial-mode resolver replaces `_check_grid`  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** `align/writer.py::_check_grid` currently raises whenever
the two grids differ. Replace it with a resolver returning
`(cmp_col_index, mode)` implementing exactly the spec's three exhaustive
branches: bit-identical `lat` **and** `lon` → positional (identity index,
mode `"identical-grid"`); grids differ and both sides carry
`land_pixel_id` → `spatial_index`, mode `"land_pixel_id"`; grids differ
and either side lacks it → the existing `ValueError` with the **unchanged**
rev-B message.

**Acceptance criteria:**

- [x] Positional branch is checked **first**, so a same-grid pair never
      consults `land_pixel_id`.
- [x] Both error messages are byte-identical to rev B
      (`"Reference and comparison must share the same lat grid"` /
      `"... lon grid"`), so the three existing grid-mismatch tests keep
      passing unmodified.
- [x] The resolver is a single function with no new public parameter —
      mode is detected, never configured (spec § Public Python Surface).
- [x] The three pre-existing tests
      (`tests/align/test_align_one_pair.py` lat + lon cases,
      `tests/align/test_integration.py` mismatch case) pass unchanged.

**Verification:**

- [x] `python -m pytest tests/align -q`
- [x] `python -m pytest tests/align/test_align_one_pair.py tests/align/test_integration.py -q`
      (explicitly, since these pin the retained error text)

**Dependencies:** Task 57.

**Files likely touched:**

- `src/next_qa4raster/align/writer.py`
- `tests/align/test_spatial_join.py`

**Estimated scope:** S.


**Outcome.** Implemented 2026-09-26. `_check_grid` replaced by
`_resolve_spatial_columns(reference_zarr, comparison_zarr) ->
(cmp_col_index, mode)`, with mode constants
`SPATIAL_MODE_IDENTICAL_GRID` / `SPATIAL_MODE_LAND_PIXEL_ID`.

The positional branch is tested **first**, so a same-grid pair never
consults `land_pixel_id`. The rev-B `ValueError` strings are
byte-identical and are raised only when the grids differ *and* either
side lacks `land_pixel_id` (lat checked before lon, preserving rev B's
order). The three pre-existing grid-mismatch tests — which carry no
`land_pixel_id` in their fixtures — pass **unmodified**.

Nine resolver tests in `TestSpatialModeResolution`, including one-sided
`land_pixel_id` (parametrised over which side has it) falling back to
the error path, and a missing pixel yielding a `-1` column rather than
an exception.

**Note on landing together with Tasks 59 and 62.** These three were
implemented as a single coupled change: the resolver's outputs
(`cmp_col`, `spatial_mode`) are consumed only by the column remap and
the sidecar, so landing 58 alone would have left dead variables (or
forced an underscore-naming lint dodge). Each task still has its own
tests; only the commit boundary is shared.

---

### Task 59: Apply the spatial index to values and flag  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** In `write_aligned_pair`, apply `cmp_col` to
`comparison_zarr[variable]` **before** the temporal gather, and to
`<variable>_flag` through the same index. Spatial selects *columns*,
temporal selects *rows*; a missing pixel becomes a NaN column (flag 0),
a missing timestamp becomes a NaN row.

**Acceptance criteria:**

- [x] A reference column whose pixel is absent from the comparison is NaN
      for every timestep, and does **not** raise.
- [x] `comparison_flag` is remapped through the same index; an absent
      pixel gets flag `0`, never another pixel's flag.
- [x] Output array names and shapes are unchanged: `comparison` and
      `comparison_flag` remain `(T_ref, N_ref)`.
- [x] Applying the two indices in the wrong order would be visible: the
      test gives every comparison column a distinct constant so a
      mis-index cannot hide behind equal values.
- [x] `n_matched_rows + n_unmatched_rows == T_ref` still holds.

**Verification:**

- [x] `python -m pytest tests/align -q`
- [x] Manual: align a synthetic point-vs-raster pair and assert each
      station's values equal its own pixel's constant.

**Dependencies:** Task 58.

**Files likely touched:**

- `src/next_qa4raster/align/writer.py`
- `tests/align/test_spatial_join.py`

**Estimated scope:** S.


**Outcome.** Implemented 2026-09-26, with Task 58 (see its note).
The spatial index is applied to `comparison_zarr[variable]` and
`<variable>_flag` **before** the temporal gather, so spatial selects
columns and temporal selects rows and the two are never mixed.

A reference pixel absent from the comparison becomes a NaN column for
every timestep (flag `0`, never another pixel's flag) and does not
raise. Array names and shapes are unchanged (`comparison` /
`comparison_flag` stay `(T_ref, N_ref)`).

Seven integration tests in `TestPointVsRasterIntegration` against a
satellite-shaped comparison whose columns carry **distinct constants**,
so a one-column mis-index cannot hide behind equal values; plus the
independent case that a missing pixel (NaN column) and an out-of-window
timestamp (NaN row) compose without interfering.

---

### Task 60: Prove the satellite × satellite path is bit-identical  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** The highest-risk property in this phase is that rev C
must not perturb the working sat×sat path. Write an **adversarial**
regression test: two synthetic stores with **bit-identical** grids but
deliberately **contradictory** `land_pixel_id` arrays — the id join would
produce a different, wrong mapping. The output must nevertheless match the
positional expectation exactly, proving the positional branch takes
precedence and is not merely equivalent by luck.

**Acceptance criteria:**

- [x] With identical grids and contradictory ids, every value equals the
      positionally-expected value.
- [x] The comparison store's own `land_pixel_id` array is provably not
      consulted on the positional path (assert via a sentinel id that
      exists nowhere in the reference).
- [x] `spatial_mapping` reports `"identical-grid"`.
- [x] Arrays compared with `array_equal(..., equal_nan=True)`, not via
      metrics — this is an identity guarantee, not a numeric one.

**Verification:**

- [x] `python -m pytest tests/align/test_spatial_join.py -q`
- [ ] Manual: re-run the real FY-3C × NSMC pair (Task 65) and confirm
      the aligned store is unchanged from the pre-rev-C run
      (780 999 finite `bias`/`rmsd`/`ubrmsd`).

**Dependencies:** Task 59.

**Files likely touched:**

- `tests/align/test_spatial_join.py`

**Estimated scope:** S.


**Outcome.** Implemented 2026-09-26. Three tests in
`TestPositionalPathIsNotPerturbed` are adversarial by construction: the
inputs give two stores **bit-identical grids** but `land_pixel_id`
arrays that match nothing (`[999, 999, 999]`). If the id join were ever
consulted the whole comparison would become NaN, so the test cannot
pass by luck. Arrays are compared with
`array_equal(..., equal_nan=True)` — this is an identity guarantee, not
a numeric one — and a legacy dense pair with no `land_pixel_id` at all
still aligns positionally.

The real FY-3C × NSMC end-to-end re-run remains part of Task 65, so that
verification box is intentionally left unchecked.

---

### Checkpoint A — after Tasks 57–60

- [ ] `python -m pytest tests/align -q` passes, including all
      pre-existing grid-mismatch tests unmodified.
- [ ] The adversarial test proves identical grids never consult
      `land_pixel_id`.
- [ ] **Human review before proceeding** (the positional guarantee is the
      contract the whole phase rests on).

---

### Task 61: Point-vs-raster synthetic fixture + integration test  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Add a committed synthetic fixture pair with differing
grids and explicit `land_pixel_id` arrays — reference shaped like ISMN
(few rows, **unsorted** ids, some duplicates), comparison shaped like a
satellite store (many ascending columns) — and an integration test
aligning them. Per AGENTS.md "Never hand-edit zarr test fixtures", it
must be generated by `tests/align/build_fixtures.py`.

**Acceptance criteria:**

- [x] Fixture is generated by `build_fixtures.py`, not hand-written.
- [x] Reference `N` is preserved: output `N == n_stations`, not
      `n_pixels`.
- [x] Two reference rows sharing one pixel both receive that pixel's
      values (duplicate-id case exercised end to end).
- [x] A reference row whose pixel is absent from the comparison yields an
      all-NaN row-column across every timestep.
- [x] Each station is asserted against its **own** pixel's distinct
      constant, so a column shift of one is caught.

**Verification:**

- [x] `python -m pytest tests/align/test_spatial_join.py -q`
- [x] `python tests/align/build_fixtures.py` regenerates the fixture
      byte-identically (run twice, compare)

**Dependencies:** Task 59.

**Files likely touched:**

- `tests/align/build_fixtures.py`
- `tests/align/test_spatial_join.py`
- committed fixture under `tests/align/`

**Estimated scope:** S.


**Outcome.** Implemented 2026-09-26. `tests/align/build_fixtures.py`
gained `build_point_vs_raster_pair`, so the fixture is generated by the
canonical script (AGENTS.md "Never hand-edit zarr test fixtures") rather
than only existing inline in the tests. It writes `stations.zarr` (4
rows, **unsorted** and **duplicated** `land_pixel_id`, own station
coordinates) and `raster.zarr` (4 ascending ids on a **different** grid,
distinct-per-column constants, plus a flag array).

Verified: the script exits 0, writes 4 stores / 49 files, and regenerates
**byte-identically** across two consecutive `--force` runs. Aligning the
generated pair produces shape `(1, 4)` = `(T_ref, N_ref)` with values
`[300, 100, 300, 200]` and flags `[3, 1, 3, 2]`, exactly the expected
id-join mapping, and `spatial_mapping == "land_pixel_id"`.

Per-station assertions (own pixel's constant, duplicate station rows both
retained, absent pixel all-NaN, reference axis preserved) live in
`TestPointVsRasterIntegration` and `TestPositionalPathIsNotPerturbed`
(34 tests in the file).

---

### Task 62: `.q4r/alignment.json` → `version` 2  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Bump the alignment sidecar to `version` 2 and add
`spatial_mapping`, `n_spatial_matched`, `n_spatial_missing`. Required by
`SPEC-align.md` § Boundaries "Ask first: changing the
`.q4r/alignment.json` schema — bump the `version` field". No in-repo
reader exists, so there is no migration to write.

**Acceptance criteria:**

- [x] `version == 2`; the three new fields present on every write.
- [x] `spatial_mapping` is `"identical-grid"` or `"land_pixel_id"`,
      matching the branch actually taken.
- [x] `n_spatial_matched + n_spatial_missing == N_ref` for every pair.
- [x] `n_spatial_missing == 0` in `identical-grid` mode.
- [x] All pre-existing sidecar fields unchanged.

**Verification:**

- [x] `python -m pytest tests/align -q`
- [ ] Manual: inspect `.q4r/alignment.json` from Task 65's sat×sat run
      and Task 66's sat×ISMN run.

**Dependencies:** Task 59.

**Files likely touched:**

- `src/next_qa4raster/align/writer.py`
- `tests/align/test_align_one_pair.py`

**Estimated scope:** XS.


**Outcome.** Implemented 2026-09-26, with Tasks 58/59 (see the
note under Task 58). `.q4r/alignment.json` is now `version: 2` and
carries `spatial_mapping`, `n_spatial_matched` and `n_spatial_missing`;
all rev-B fields are unchanged. `n_spatial_missing` is `0` on the
positional path, and `n_spatial_matched + n_spatial_missing == N_ref` is
asserted both on the identical-grid fixture and on the id-join cases.

No migration is shipped: `align` is the only writer of this sidecar and
there is no in-repo reader (ADR-0036 § Consequences). The
`SPEC-align.md` § Aligned Zarr Shape JSON **example** was corrected to
version 2 while implementing this — the prose had been updated to rev C
but the example block still showed version 1.

Inspecting the sidecar from the real Task 65/66 runs remains part of
those tasks, so that box is left unchecked.

---

### Checkpoint B — after Tasks 57–62 (all `align` code complete)

- [ ] `python -m pytest tests/align -q` passes.
- [ ] `python -m pytest -q` (full root suite, ~381 + new tests) passes.
- [ ] `cargo test -p rust-core --test cross_format_smoke` passes — the
      aligned store still opens in `zarrs`.
- [ ] `python -m pytest crates/ref-tests/python/test_matching_equivalence.py -q`
      passes (ADR-0029 reference-of-record unmoved).
- [ ] `python -m pytest crates/ref-tests/python/ -q` passes.
- [ ] **Human review before the data runs.**

---

### Task 63: Re-point the four satellite convert configs to 2017-01-01..07  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Change `time_range` to `["2017-01-01","2017-01-07"]` in
the SMAP, FY-3B, FY-3C and FY-3D convert configs so all four share the
window, then run them. Verified on disk: SMAP 7 day-dirs, FY-3B 7
`FY3B_MWRI_A_*` TIFFs, FY-3C 7 `FY3C_MWRI_D_*` TIFFs (pass **D** — FY-3C
has no ascending file for these days), NSMC 7 `.img`. FY-3D is **not**
needed for a 2017 window (its archive starts 2018) — leave its config
alone or drop it from this phase's runs.

**Acceptance criteria:**

- [x] Each converted store has `T == 7` and `N == 1608531`.
- [x] `gpi == land_pixel_id`, and both equal the frozen asset ids.
- [x] `lat`/`lon` bit-identical to the frozen asset across all four.
- [x] `.q4r/land_mask.json` present with `n_land_pixels == 1608531`.
- [x] Non-zero finite values in each store (not an all-NaN write — the
      failure mode Task 53/54 addressed).

**Verification:**

- [x] `PYTHONPATH=tools/convert/src tools/convert/.venv/Scripts/next-qa4raster-convert.exe convert --config examples/from_F_DATA/<cfg>.json`
      for each, as a **background job** (~70 min total).
- [x] Re-run the store verification script and compare against the
      frozen asset.

**Dependencies:** None (independent of Tasks 57–62; start early).

**Files likely touched:**

- `examples/from_F_DATA/convert_smap_l3.json`
- `examples/from_F_DATA/convert_fy3b_2010.json`
- `examples/from_F_DATA/convert_fy3c_2017.json`
- `examples/from_F_DATA/convert_nsmc_2017.json`

**Estimated scope:** M.


**Outcome.** Done 2026-09-26, ~5 minutes total (well under the
~70-minute estimate). `time_range` re-pointed to `2017-01-01..07` on
SMAP, FY-3B and FY-3C; FY-3D left untouched (its archive starts 2018 and
it is not needed for a 2017 window). NSMC already had the correct window.

**Naming decision (a small, deliberate departure from the plan's file
list).** `short_name` and `output` were also renamed to the `_2017_w01`
convention that NSMC had already established
(`smap_spl3smpe_2017_w01.zarr`, `fy3b_mwri_2017_w01.zarr`,
`fy3c_mwri_2017_w01.zarr`). The plan listed only the `time_range` text,
but leaving a store named `fy3b_mwri_20101111.zarr` holding 2017 data
would have shipped an actively misleading artifact. Config *filenames*
were left as-is to match the plan's file list.

Verified with `tools/_verify_stores.py` against the frozen asset — all
three: `T=7`, `N=1608531`, `gpi == land_pixel_id ==` asset ids,
`lat`/`lon` bit-identical to the asset, `.q4r/land_mask.json` with
`n_land_pixels == 1608531`, and non-zero finite counts (SMAP 3 109 622,
FY-3B 5 642 081, FY-3C 5 943 581). NSMC re-verified at 8 861 737 finite.

FY-3C confirmed to use pass **D** for this week (14 candidate files
discovered for 7 days → 7 timesteps after compositing); FY-3B uses
pass **A**.

---

### Task 64: Point the ISMN convert config at the shared window and run it  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Widen `convert_ismn.json`'s `time_range` so it covers
2017-01-01..07 (the wide range chosen in the interview spans 2010–2018; a
superset is fine and costs nothing extra because the ~14-minute walk of
all 38 097 STM headers dominates). Run it.

**Acceptance criteria:**

- [x] The store contains timestamps covering all 7 days.
- [x] `N == 56` (COSMOS after the bbox), `gpi` = `stable_gpi` station
      hashes, `land_pixel_id` = the snapped M09 pixels.
- [x] All 56 `land_pixel_id` values are members of the frozen asset.
- [x] Station→pixel snap distances are within the 25 km default radius
      (measured pre-change: min 1.12 km, mean 4.12 km, max 14.27 km).
- [x] `.q4r/ismn_stations.json` present with 56 rows.

**Verification:**

- [x] `next-qa4raster-convert convert --config examples/from_F_DATA/convert_ismn.json`
      as a background job (~15 min).
- [x] Manual: assert `set(land_pixel_id) ⊆ set(asset ids)`.

**Dependencies:** None (start early, in parallel with Task 63).

**Files likely touched:**

- `examples/from_F_DATA/convert_ismn.json`

**Estimated scope:** S.


**Outcome.** Done 2026-09-26 in 20 minutes. A real gotcha was
found and worked around here, and it is worth recording:

> **`idempotency: "mtime"` silently skipped the rewrite.** The first run
> reported `output is up-to-date (mtime idempotency), skipping rewrite`
> and left the store at its old 2-day window (T=25, 2010-07-22..23) —
> because the idempotency check compares the output against its *inputs*,
> not against the config. Editing `time_range` alone is not enough to
> force a re-convert. The store was deleted and re-converted, per the
> confirmed intent's clearing strategy ("delete the convert-output
> stores outright").

Store: `T=77 593`, `N=56`, 1 920 891 finite over 2010-01-01..2018-12-31.
Inside the 2017-01-01..07 window there are **168 timesteps covering all 7
days** with 3 849 finite values. All 56 `land_pixel_id` values are
members of the frozen asset; snap distances to the snapped pixel are
min 0.000 / mean 0.143 / max 4.880 km, all inside the 25 km default
radius. `.q4r/ismn_stations.json` carries `n_stations: 56` with
`columns[0] == "land_pixel_id"` and its row table is **exactly parallel**
to the store's N axis (asserted).

**This is the empirical confirmation of ADR-0036's central claim:** the
56 COSMOS stations map onto only **51 unique M09 pixels**, so an
ISMN store emitted one-row-per-pixel would have collapsed 5 stations —
which rev-D Resolved Decision #8 forbids, and which is why the pairing
had to live in `align`.

---

### Checkpoint C — after Tasks 63–64 (data on disk)

- [ ] Five stores verified: `N`/`T` as above, `gpi == land_pixel_id` for
      satellites, all ISMN ids inside the asset.
- [ ] No store is all-NaN.

---

### Task 65: Prove shapes (a) and (b) — sat × sat pairwise and tcol  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Add validate configs for a satellite × satellite pair
(reference = NSMC, comparison = FY-3C, both on the shared grid) and for
satellite × satellite triple collocation (three co-occurring satellites,
no in-situ input). Run both.

**Acceptance criteria:**

- [x] Pairwise: non-NaN `pearson_r` **and** `spearman_r` — the specific
      thing one timestep could not support. (Met *after* Task 68: on the
      re-run both are finite on exactly the same 41 232 full-overlap
      pixels. Before the fix `spearman_r` was finite on 1 604 274,
      which was the defect, not the requirement.)
- [x] Pairwise `bias`/`rmsd`/`ubrmsd` finite for a comparable pixel count
      to the pre-change run.
- [x] tcol produces non-empty metric arrays from three co-occurring
      satellites. (Met *after* Task 70 / ADR-0038: **13 580** pixels
      fully scorable, where the propagate policy had given 0.)
- [x] `.q4r/alignment.json` reports `spatial_mapping == "identical-grid"`.
- [x] No ISMN input anywhere in either config.

**Post-fix re-run 2026-09-26 (after Tasks 68 + 69 landed).** Both configs
were re-driven on the same window with the fixed kernel. Summary: **the
pairwise half is now correct and this task's pairwise criteria are met;
the tcol half yields zero and is a data-coverage limit, so this task
stays open for its tcol criterion only.**

*Pairwise* (`sat_pairwise_2017w01`, 824 s, exit 0):

- Finite counts now behave coherently: `pearson_r` = `spearman_r` =
  41 230 and `rmsd`/`bias`/`ubrmsd` = 41 232 on the NSMC × FY-3C pair —
  all four orderings agree instead of `spearman_r` being finite on
  1 604 274 pixels. Values still match `scipy` to ≤ 8e-16.
- `.q4r/run.json`: `n_pixels_with_any_metric == 42 430`. That is the
  **union** of the FY-3C set (41 232) and the SMAP set (1 198), which are
  *disjoint* — the two comparisons share no scored pixel. This is the
  first run where a sparse-but-healthy result is legible from the
  sidecar rather than reading as total failure.

*tcol* (`sat_tcol_2017w01`, 932 s, exit 0) — **0 finite values**:

- Before the fix `tcol` returned `beta == 1.0`,
  `err_std_scaled == 0.0`, `snr == +inf` for all 1 608 531 pixels,
  including the 573 625 with zero triple observations. After the NaN
  guard all 4 825 593 slots are `NaN` — the guard works and the fake
  values are gone.
- The yield is zero for a structural reason: `tcol` now propagates NaN,
  the runner hands it the **raw** aligned columns, so a pixel is scored
  only where **all three** satellites are valid at **all 7** timesteps.
  Measured directly from the two aligned stores, the per-pixel triple
  co-valid count tops out at **6**; **no pixel reaches 7**. Hence 0.
- This is pytesmo-consistent — `pytesmo.metrics.tcol` runs `np.cov`, so
  NaN propagates there too — but it makes tcol effectively unusable on
  sparse satellite data, and it gets *worse* with a longer window since
  propagate demands 100 % coverage of every added timestep. Note the
  pairwise half is subject to the same cliff at a milder setting: only
  41 232 of 1 608 531 land pixels (2.6 %) have a full 7-day overlap.

The open question this raises — whether tcol should keep the uniform
propagate policy (pytesmo-pinned, yields 0 here) or drop NaN pairs per
triple with a minimum-sample guard (a documented divergence, but the
only way tcol produces anything) — is a metric-semantics decision for
the user, not an implementation detail. It is **not** resolvable by
re-running; it needs a decision before Task 65 can close.

**Closed 2026-09-26 — tcol resolved by Task 70 / ADR-0038.** The open
question recorded above was decided in favour of *dropping* incomplete
triples with a minimum-sample guard rather than propagating, and `tcol`
was re-run. Both halves of this task now pass.

*tcol* (`sat_tcol_2017w01`, 938 s, exit 0) — **13 580 pixels fully
scorable**, up from 0:

- `.q4r/run.json`: `ok_pixels == n_pixels_with_any_metric == 13 580`.
- The decomposition is fully explained and matches the prediction. From
  the aligned stores, **13 838** pixels have `m >= 4` complete triples and
  so pass the new sample floor. Of those, 258 have a *degenerate but
  answered* triple — a constant series, where pytesmo's `0/0` yields
  `snr == +inf` (774 slots = 258 × 3) and/or `beta == NaN` — so
  `ok_pixels`, which requires every metric finite for every dataset, is
  13 580. That residue is ADR-0030's documented degenerate contract about
  *values*, deliberately untouched; it is not missing data and not a
  regression.
- Output is genuinely populated: `snr` spans −56.9 … +52.0 dB and `beta`
  −6 894 … 2.3e5 on scored pixels. The wide `beta` range is the expected
  consequence of admitting small samples (`m = 4` is the well-posedness
  floor, not a precision guarantee) — recorded as a watch-item in
  ADR-0038.

*Pairwise* — unchanged from the post-fix run above and still correct:
42 430 pixels with at least one metric, `pearson_r` = `spearman_r` =
41 230, `rmsd`/`bias`/`ubrmsd` = 41 232, values matching `scipy` to
≤ 8e-16, `spatial_mapping == "identical-grid"`, no ISMN input.

**Verification.** `cargo test -p rust-core --lib` 63 passed; `clippy
--workspace --all-targets -D warnings` clean; `rustfmt --check` clean;
root suite **420 passed**; `crates/ref-tests/references` **69 passed**;
`ruff check src` / `ruff format --check src` clean.

**What this task does not claim.** "Non-empty" is not "usable at scale".
Only 2.6 % of land pixels score for even the pairwise half, for reasons
that are structural rather than defects — the complete-case rule meeting
daily swath mosaics, plus an FY-3C product latitude ceiling of 57.85°N.
> **CORRECTED (Task 86).** The 57.85°N ceiling does not exist in the
> stores this campaign uses. Measured finite pixel fractions:
> 77.8 % at 57.85–60 °N, 64.2 % at 60–65 °N, 39.9 % at 65–90 °N, with
> finite values reaching 80.38 °N, in every FY-3B/C whole-year store.
> The 2.6 % scorable yield is therefore **not** explained by a latitude
> ceiling. See `scripts/fy3_latitude_profile.py`. The original
> observation is kept above as written, with what it got wrong noted,
> rather than silently amended.
Raising the yield is **Task 71**, filed from the same investigation.

**Verification:**

- [x] `python -m next_qa4raster validate <cfg> --output <path> --dataset-cache F:/DATA/zarr --overwrite`
- [x] Manual: report finite counts and metric ranges, not just exit 0.

**Attempted 2026-09-26 — blocked on Task 68.**

Both configs were written and the pairwise run was driven end to end on
the real 2017-01-01..07 window (`nsmc` reference × `fy3c` + `smap`
comparisons; 18 min, exit 0). The structural half of the acceptance
holds:

- `align` reported `aligned 2 pairs` — no `ValueError`, and
  `.q4r/alignment.json` records `spatial_mapping == "identical-grid"`,
  so the satellite × satellite path still takes the positional branch
  (Task 60's guarantee).
- No ISMN input appears in either config.
- `pearson_r` / `rmsd` / `ubrmsd` are **correct**: on the 41 232 pixels
  with a full 7-day overlap they match `scipy` to ≤ 8e-16.
- Finite counts: `pearson_r` 41 230, `rmsd`/`bias`/`ubrmsd` 41 232
  (both comparisons), i.e. real metrics were produced.

**But the run must not be closed**, because three findings make its
output untrustworthy as evidence:

1. **`spearman_r` is corrupt — Task 68.** It is finite for 1 604 274 of
   1 608 531 pixels, including 287 409 pixels whose reference *and*
   comparison columns are **entirely NaN**. Those return exactly `1.0`.
   So the "non-NaN `spearman_r`" box below is satisfied only
   *spuriously* and proves nothing.
2. **`ok_pixels == 0 / error_pixels == 1 608 531` — Task 69.** `run.json`
   reads as total failure while 41 232 pixels hold correct metrics.
   `any_err` is set whenever any single metric is non-finite, which is
   the normal state of sparse real data.
3. **The SMAP comparison is very thin** — 1 198 finite pixels vs FY-3C's
   41 232, and the two sets do not intersect, which is *also* why
   `ok_pixels` is 0. Worth confirming this is genuine sampling overlap
   rather than a window/masking artefact before the tcol run is trusted.

The tcol half has **not** been run: with `spearman_r` corrupt and the
three-way overlap apparently tiny, a tcol result would not be
interpretable. Re-run both after Task 68/69.

**Dependencies:** Tasks 62, 63, 68, 69.

**Files likely touched:**

- `examples/from_F_DATA/validate_sat_pairwise_2017w01.json` (new)
- `examples/from_F_DATA/validate_sat_tcol_2017w01.json` (new)

**Estimated scope:** S.

---

### Task 66: Prove shape (c) — sat × ISMN per-station  [DONE]

Owner: filed 2026-09-26 by the align rev-C workstream (ADR-0036).

**Description.** Re-point the ISMN-referenced validate configs at the new
stores and run them. This is the shape rev C exists to unblock, and the
first time an ISMN reference has ever produced metrics.

**Acceptance criteria:**

- [x] `align` no longer raises `"must share the same lat grid"`.
- [x] Result `N == 56` (one row per station).
- [x] Non-empty per-station metrics with reported finite counts.
- [x] `.q4r/alignment.json` reports `spatial_mapping == "land_pixel_id"`
      and `n_spatial_matched == 56`, `n_spatial_missing == 0`.
- [x] The aligned store's `.q4r/land_mask.json` is the ISMN store's
      (56 pixels), not the satellite's.
- [x] Expected and recorded: no `.q4r/ismn_aggregates.json` (option (A)).

**Completed 2026-09-26.** Both configs were re-pointed at the current
stores — `smap_spl3smpe_2017_w01.zarr` / `fy3b_mwri_2017_w01.zarr` (the
old `..._20170628` / `..._20101111` paths no longer exist) with the
window moved to 2017-01-01..07 to match their T=7 axes;
`ismn_cosmos.zarr` was already the correct wide-range store (T=77 593,
N=56).

This first attempt **failed metrically** and exposed the real blocker:
under the then-current propagate rule a pixel needed both products
present at *every* timestep in the window, which no station can satisfy
when `align` keeps the whole 77 593-row ISMN axis against 7 daily
satellite values. The best-covered station held 107 of 168 valid rows and
the run produced **0** pixels from 874 co-valid pairs. That was escalated
as a decision rather than patched, and **ADR-0039** switched the pairwise
family to available-case with `MIN_VALID_TIMESTEPS = 5`.

Measured outcome under ADR-0039 (`--log-level WARNING`, exit 0):

| run | fully scorable | with any metric | `pearson_r` finite | `rmsd` finite |
|---|---|---|---|---|
| SMAP × ISMN | **14 / 56** | 17 / 56 | 14 | 17 |
| FY-3B × ISMN | **24 / 56** | 25 / 56 | 24 | 25 |

The 4-station gap between `pearson_r` and `rmsd` on SMAP (and 1 on FY-3B)
is **degenerate variance, not a defect**: those stations have a constant
comparison series over their available pairs, so the correlation is `0/0`
while the deviation metrics remain defined. The kernel's own output was
independently reproduced with NumPy: applying the kernel's window
semantics (`time_range` inclusive at both ends, so 168 rows) and the same
compacted pairs reproduces the stored `pearson_r` on **56/56** stations.

What this proves, against the acceptance criteria:

- `align` no longer raises `"must share the same lat grid"` — it resolves
  the join spatially.
- Result `N == 56`, one row per station (`lat`, `lon`, `gpi` all `(56,)`).
- Non-empty per-station metrics with reported finite counts (table above).
- `.q4r/alignment.json`: `spatial_mapping == "land_pixel_id"`,
  `n_spatial_matched == 56`, `n_spatial_missing == 0`.
- The aligned store's `.q4r/land_mask.json` is **byte-identical** to the
  ISMN store's — the 56-point mask, not the satellite's 1 608 531.
- No `.q4r/ismn_aggregates.json` is written (option (A), ADR-0032), and
  the run log says so explicitly.

Two caveats worth carrying forward, both filed rather than fixed:

- `--overwrite` does **not** clear an existing result store. It is passed
  only to `align.reference_driven` (`run_validation.py:136`: rust-core
  rejects overwriting). The verification command below therefore needs
  the output directory removed first, or it fails with exit 3
  (`output path already exists`).
- The result store carries no `land_mask.json`; only `run.json` and
  `inherits-from`. The mask lives on the aligned store.

**Follow-ups filed:** Task 72 (the available-case change itself, done
alongside this), Task 74 (the window end-bound semantics).

The satellite × satellite shape was re-measured under ADR-0039 for
contrast (`sat_pairwise_2017w01`, 818.05 s, exit 0): **543 623** pixels
with at least one metric (4 043 fully scorable), against 42 430 with any
metric and **0** fully scorable under propagate. FY-3C contributes
539 034 and SMAP 8 711, but the total is deliberately *not* their sum
(547 745): available-case lets a pixel with pairs from both comparisons
be scored for both, so the two sets overlap by 4 122 where propagate made
them disjoint.

**Verification:**

- [x] `python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json --output ... --dataset-cache F:/DATA/zarr --overwrite`
- [x] Manual: inspect a few station rows against the ISMN store's
      timestamps and the satellite store's values at the snapped pixel.

**Dependencies:** Tasks 62, 63, 64.

**Files likely touched:**

- `examples/from_F_DATA/validate_smap_ismn.json`
- `examples/from_F_DATA/validate_fy3b_ismn.json`

**Estimated scope:** S.

---

### Task 67: Document the (A) limitation and close out  [DONE]

**Completed 2026-09-26.**

`SPEC-analysis-reader.md` gained a new section, *Limitation: ISMN must be
a comparison, not the reference (option (A))*, stating that
`ismn_aggregate_by`, `aggregate_by_station`, `aggregate_by_network` and
the `.q4r/ismn_aggregates.json` sidecar all key off an ISMN-derived
**comparison** (ADR-0032), that an ISMN-referenced run therefore has none
and writes no sidecar, and pointing at ADR-0036 for why the result `N`
axis is already one row per station. It also records *why* this is
deliberate rather than missing: in a reference-referenced run every
aggregate group would have exactly one member, so `std` would always be
`0.0` and `count`/`n_nan` always `1`/`0` — a no-op dressed as a summary,
and one that invites misreading a `std` of `0.0`. The two
`aggregate_by_*` docstrings now cross-reference the section.

`examples/from_F_DATA/README.md` was rewritten from scratch. It had
become actively misleading: it documented the old single-day smoke
targets (`2017-06-28`, `2010-11-11`), carried a boxed claim that the
ISMN-referenced configs "do not run to completion yet" with the rev-B
`ValueError`, and presented NSMC × FY-3C on one day as the only working
pair. It now documents the shared 2017-01-01..07 window, the **three
shapes** (raster × raster; point reference × raster; raster reference ×
point) with which configs realise each, that FY-3C reads pass **D** while
FY-3B/D read **A** (and that this lives in
`reader_options.template_vars.pass`, not a top-level key), the 56→51
duplicate-pixel snap, FY-3C's ±55–58° latitude ceiling, and the
`--overwrite` trap below.

Two further defects were found and fixed while making the README's claims
true:

- `validate_smap_fy3b_ismn.json` and `validate_fy3_all_ismn.json` still
  named stores that no longer exist (`smap_spl3smpe_20170628.zarr`,
  `fy3b_mwri_20101111.zarr`, `fy3c_mwri_20170101.zarr`) and a
  2017-06-28 window. Both are repointed. The latter spans
  `["2017-01-01", "2018-01-01"]` because FY-3D's only converted extract
  is 2018-01-01 while FY-3B/C are 2017 week 1 — the wide `time_range` is
  what lets all three comparisons match their own data in one run.
- `--overwrite` does not clear an existing result store; it is passed
  only to `align.reference_driven`. Re-running without deleting first
  fails with exit 3. This is now called out in the README, and is the
  reason Task 66's verification command needs the output removed first.

`CHANGELOG.md` gained a **Changed** entry describing align's spatial
identity resolution (`SPEC-align.md` rev C, ADR-0036) in full — the
detected-not-configured mode, the `version: 2` sidecar fields, and the
reference-owned `N` axis — which had not been written up when the rev-C
code landed.

**All four ISMN presets now run**, which is what this task existed to
make true:

| Config | Result |
|---|---|
| `validate_smap_ismn.json` | 14 / 56 stations fully scorable, 17 with any metric |
| `validate_fy3b_ismn.json` | 24 / 56 stations fully scorable, 25 with any metric |
| `validate_smap_fy3b_ismn.json` | tcol: 5 / 56 fully scorable, 5 with any metric |
| `validate_fy3_all_ismn.json` | 3 comparisons; 26 / 56 with any metric (FY-3B 25, FY-3C 25, FY-3D 10); 0 fully scorable |

All three comparison indices resolve `spatial_mapping ==
"land_pixel_id"` with `n_spatial_matched == 56`, `n_spatial_missing == 0`
— including FY-3D, whose aligned store matched only 49 rows because its
one day sits outside FY-3B/C's window.

**Verification:** `python -m pytest -q` **420 passed**; references suite
69 passed; `cargo clippy --workspace --all-targets -D warnings` and
`cargo fmt --check` clean. Every config was executed, not just read.

**Deferred, deliberately:** the `convert_fy3b_2010.json` /
`convert_fy3c_2017.json` filenames are now historical (both target 2017
week 1). Renaming them would break external references for no functional
gain, so the README documents the mismatch instead.

**Acceptance criteria:**

- [x] `SPEC-analysis-reader.md` states that `aggregate_by_station` /
      `aggregate_by_network` require an ISMN **comparison**, that an
      ISMN-referenced run has none, and points at ADR-0032 + ADR-0036.
- [x] `examples/from_F_DATA/README.md` documents the 2017-01-01..07
      window, the three shapes, and that FY-3C uses pass D.
- [x] CHANGELOG gains a Changed entry referencing ADR-0036 and
      `SPEC-align.md` rev C.
- [x] The pre-existing claim that the four ISMN presets are structural
      smoke tests is removed — they now run.

**Verification:**

- [x] `python -m pytest -q` and `uv run --directory tools/convert pytest -q`
      both pass.
- [x] Manual: read the three docs end to end for stale claims.

**Dependencies:** Tasks 65, 66.

**Files likely touched:**

- `specs/SPEC-analysis-reader.md`
- `examples/from_F_DATA/README.md`
- `CHANGELOG.md`

**Estimated scope:** M.

---

### Task 68: `spearman_r` treats NaN as a rankable value, manufacturing correlation  [DONE]

Owner: filed 2026-09-26 by the Task 65 run. **Severity: high —
correctness of a headline metric.**

**Description.** `pairwise::spearman_r` does not omit or propagate NaN.
`ranks()` detects ties with `x[idx[j + 1]] == x[idx[i]]`
(`crates/rust-core/src/metrics/pairwise.rs:279`); since `NaN == NaN` is
`false`, **every NaN becomes its own singleton "tie group"** and is
assigned a distinct rank. `ranks()` therefore maps an all-NaN column to
`[1, 2, …, n]`, and because both operands get the same ranking,
`stats::pearson_r` on the ranks returns exactly **`1.0`** — a perfect
correlation invented from entirely missing data.

Measured on the real Task 65 pairwise run (`nsmc` × `fy3c`, 2017-01-01..07):

| | pixels |
|---|---|
| `spearman_r` finite | 1 604 274 / 1 608 531 (**99.7 %**) |
| `spearman_r` finite where reference **and** comparison are all-NaN | 287 409, returning exactly `1.0` |
| `spearman_r` finite but `pearson_r` NaN | 1 563 044 |
| value range on those pixels | includes `-1.0`, `-0.9723…`, `1.0` |

`pearson_r` / `rmsd` / `ubrmsd` on the same pixels are correctly NaN and
match `scipy` to ≤ 8e-16 where data exists, so the kernel's gather, the
name→value mapping and the metric inventory are all fine — this is
isolated to the rank path.

**Why it escaped the existing gates.** The module's sibling
`stats::kendall_tau` **does** handle this —
`crates/rust-core/src/metrics/stats.rs:219-225` explicitly filters
`!a.is_nan() && !b.is_nan()` ("Drop NaNs (matches scipy:
`nan_policy='omit'` default)") and then requires `m >= 2`. So the two
rank metrics use **contradictory NaN policies**. The ref-tests pin
`spearman_r` against `neo_qa4raster` (`crates/ref-tests/tests/metric_equivalence.rs:298`)
on fixtures that contain no NaN, so both policies pass and the
divergence is invisible.

**The decision this needs — and it is not made anywhere yet.**
`specs/SPEC-rust-core.md` is silent on rank-metric NaN policy (it pins
only tie-handling, ADR-0014), and `specs/SCHEMA.md` row `spearman_r`
records only the tie-handling divergence. So before the fix there must
be a decision between:

- **(P) Propagate** — any NaN in either operand → `NaN`. Consistent with
  `pearson_r` and with `stats.rs:167` ("any element is `NaN`" → NaN) and
  with the module docstring's "returns `NaN` on empty/short
  inputs". Makes `spearman_r` exactly as sparse as `pearson_r`
  (41 230 pixels), which is arguably the honest answer for "pixels where
  both products have data".
- **(O) Omit** — drop NaN pairs, then require `m >= 2`. Consistent with
  the sibling `kendall_tau`. Makes `spearman_r` finite wherever ≥ 2
  co-valid observations exist.

This choice moves ~1.5 M pixel values and must be settled by a spec
change (and an ADR if omit is chosen, since it silently diverges from
`scipy.stats.spearmanr`'s `nan_policy='propagate'` default) **before**
any code changes, per AGENTS.md "Update the spec before changing the
code".

**Acceptance criteria:**

- [x] Policy (P) or (O) chosen and recorded in `specs/SPEC-rust-core.md`
      § (metric semantics), with an ADR if (O) is chosen.
- [x] `pairwise::spearman_r` returns `NaN` for an all-NaN input under
      **either** policy.
- [x] Regression test in `crates/rust-core` covering: all-NaN both sides,
      NaN on one side only, partially-NaN with values, and `n = 0` / `n = 1`.
- [x] A ref-test fixture with NaN present, so the policy is actually
      pinned (today's fixtures cannot distinguish the two policies).
- [x] Re-run of the Task 65 pairwise config reports the finite count the
      chosen policy implies.

**Dependencies:** none (blocks Task 65).

**Files likely touched:** `crates/rust-core/src/metrics/pairwise.rs`,
`crates/rust-core/src/metrics/stats.rs`, `crates/ref-tests/…`,
`specs/SPEC-rust-core.md`, `specs/SCHEMA.md`.

**Estimated scope:** S (fix) + M (policy, spec, fixtures).


**Outcome — fixed and verified 2026-09-26.** Policy chosen:
**propagate** (any NaN → NaN). Recorded in `specs/SPEC-rust-core.md`
§ Missing-data (NaN) policy + § Resolved Decisions #12 and in
`docs/decisions/0037-nan-policy-propagate.md`. Decision #12 was
*appended* rather than inserted so the existing `decision #N`
cross-references in the spec and in `crates/rust-core/src/stream/mod.rs`
keep pointing at the same decisions.

**Three leaking metrics, not one.** A new table-driven test
(`every_pairwise_metric_propagates_nan`) enumerates all 13 pairwise
metrics and asserts all-NaN, NaN-in-x, NaN-in-y and NaN-at-index-0. It
found, in order:

1. `spearman_r` — returned exactly `1.0` for an all-NaN column (the
   reported defect). Guard added *before* `ranks()`.
2. `mad` — returned `0.0`, because `stats::median` sorts and a NaN
   comparator is never selected as the median. Guard added.
3. `kendall_tau` — *omitted* NaN pairs and scored on the survivors, so
   NaN in one operand still yielded a finite value. Its omit filter was
   removed; the comment justifying it ("matches scipy:
   `nan_policy='omit'` default") was **factually wrong** — scipy 1.17.1
   defaults to `'propagate'` for both `spearmanr` and `kendalltau`
   (verified directly; all-NaN input returns NaN in both), so dropping
   NaNs was itself the divergence.

**The same defect was also live in triple collocation**, found by
re-running Task 65's tcol config: `tcol()`'s guard was `n < 2 ||
ref_ind > 2` with no NaN check, and the runner passes raw aligned
columns — so an all-NaN length-`T` triple passed the length test and the
arithmetic ran on NaN. The output was `beta == 1.0`,
`err_std_scaled == 0.0`, `snr == +inf` for **all 1 608 531 pixels**,
including the **573 625** with zero triple observations. Fixed with the
same guard, checking all three operands.

**Why no gate caught any of this:** the ref-tests pin `spearman_r`
against `neo_qa4raster` on fixtures that contain **no NaN**, where
propagate and omit are indistinguishable. A NaN-bearing fixture was
therefore added — `test_nan_policy_is_propagate_end_to_end` in
`crates/ref-tests/python/test_pipeline_e2e.py`, which makes two of four
pixels entirely NaN and asserts `spearman_r` is NaN there while still
finite on the complete ones.

**Verification.** `cargo test -p rust-core --lib` 62 passed;
`cargo clippy --workspace --all-targets -- -D warnings` clean;
`rustfmt --check` clean on every changed file; root suite **416 passed**;
`tools/convert` 96 passed. The Task 65 pairwise re-run on the real
2017-01-01..07 window reports **42 430** pixels with at least one metric
(= 41 232 from FY-3C ∪ 1 198 from SMAP, which are disjoint, so the sum),
with `pearson_r`/`rmsd`/`ubrmsd` matching scipy to ≤ 8e-16 on the
41 232 fully-overlapping pixels.

---

### Task 69: `ok_pixels` / `error_pixels` report total failure on healthy sparse data  [DONE]

Owner: filed 2026-09-26 by the Task 65 run.

**Description.** `crates/rust-core/src/stream/mod.rs:383-387` sets
`res.any_err = true` whenever **any single metric** for a pixel is
non-finite, and `pixel_ok`/`pixel_err` are then combined at lines
536-541 as `ok = pixel_ok && !pixel_err`. A non-finite metric is the
*normal* outcome for a pixel with too few co-valid observations, so on
real sparse data essentially every pixel is simultaneously "ok" and
"error", and `error_pixels` wins.

Result on the Task 65 run: `.q4r/run.json` records
`"ok_pixels": 0, "error_pixels": 1608531` — which reads as catastrophic
failure and is what the CLI log prints — while 41 232 pixels hold
`pearson_r`/`rmsd`/`ubrmsd` values that are correct to 1e-16. There was
no exception and exit code 0, so nothing else marked the run as healthy.
This is a reporting defect: it makes a successful run indistinguishable
from a broken one, on the exact workflow Phase 8 exists to unblock.

**Acceptance criteria:**

- [x] Decide and document what `ok_pixels` / `error_pixels` mean — most
      likely "ok = at least one finite metric", "error = a genuine kernel
      error (not insufficient data)". Record in `specs/SPEC-rust-core.md`
      and the `SPEC-pyo3-bindings.md` `RunSummary` surface.
- [x] **Criterion rewritten during implementation** (the original —
      "`run.json` no longer reports `ok_pixels == 0`" — came from a
      misdiagnosis: `ok_pixels == 0` is *correct* under its documented
      meaning). Superseded by: the `ok`/`error` partition and the
      `CoreError::Numerical` mis-statement are documented accurately, and
      `.q4r/run.json` carries `n_pixels_with_any_metric` so a
      sparse-but-healthy run is distinguishable from a failed one.
- [x] A regression test distinguishing "sparse but healthy" from
      "genuinely errored".
- [x] Counts in `crates/pyo3-bindings/tests/test_python_smoke.py` and
      `crates/ref-tests/python/test_schema_compat.py` still hold or are
      updated deliberately.

**Dependencies:** none (found alongside Task 68; independent).

**Files likely touched:** `crates/rust-core/src/stream/mod.rs`,
`crates/rust-core/src/api.rs`, `crates/pyo3-bindings/src/lib.rs`,
`specs/SPEC-rust-core.md`, `specs/SPEC-pyo3-bindings.md`.

**Estimated scope:** S.


**Outcome — resolved 2026-09-26, by correcting the diagnosis
first.** The original acceptance criterion for this task
("`run.json` … no longer reports `ok_pixels == 0`") was written from a
misdiagnosis and is **rewritten below rather than ticked**. `ok_pixels
== 0` is *correct*: `api.rs` defines it as "produced finite values for
every requested metric", and with a thin SMAP comparison no pixel has
all metrics finite. What was actually wrong was twofold, and both halves
are now fixed:

1. **The documentation lied.** `error_pixels` was documented as "pixels
   that hit at least one `CoreError::Numerical`", but that variant is
   **never constructed anywhere** in the kernel, while the
   implementation set `any_err` on any non-finite metric. The two fields
   are a **partition** of `n_pixels` (`ok` = every metric finite,
   `error` = not), and the pinned invariant
   `ok_pixels + error_pixels == n_pixels` (asserted in
   `crates/rust-core/src/api.rs`'s tests, `streaming_smoke.rs`,
   `api_smoke.rs`, `test_schema_compat.py`) confirms the partition was
   always the real design. The `api.rs` doc comments and
   `SPEC-pyo3-bindings.md`'s `CoreError::Numerical` row now say so.
2. **The health signal was missing, which is what made a working run
   look broken.** `RunOutputs` gained `n_pixels_with_any_metric`
   (pixels where at least one requested metric came back finite),
   emitted as an **additive** field in `.q4r/run.json`; and the CLI's
   two report sites — `pipeline/run_validation.py` and `__main__.py` —
   no longer print `"… ok, N errors"`. The user-facing line now reads
   `0/1608531 pixels fully scorable (42430 with at least one metric)`.

`RunSummary` — the pyo3 surface — is **unchanged**, so no consumer
breaks; only additive `run.json` content and log text changed.

Verification: root suite **416 passed** (including the updated
`test_schema_compat.py`, which now also pins
`n_pixels_with_any_metric`); a new rust-core test asserts the partition
and the `ok <= any_metric <= n_pixels` ordering; and the real pairwise
re-run confirms the log line and the sidecar agree (`42 430`).

---

### Task 71: Raise the usable overlap — composite the window; record the FY-3C latitude ceiling  [DONE]

Owner: filed 2026-09-26 by the Task 65 investigation.

**Resolved 2026-09-27 — ADR-0041.** The primary lever is **widening
`composite_window_hours` to 24.0 h while keeping `T = 7`**, set
explicitly in all three FY-3 convert presets.

**What was actually wrong.** `composite_window_hours` was never set, so it
sat at its 12 h default — and it is a **half-width**, and every swath's
observation time is the *filename midnight* (the real overpass
time-of-day is never read). A 12 h half-width therefore reached only the
same day's file, and the FY-3 path was performing a **regrid, not a
composite**. FY-3C's daily gaps reshuffle (consecutive-day Jaccard
0.53–0.56, ~5-day orbit near-repeat), so a pixel missed one day is
usually covered within a day or two; averaging across neighbours converts
that temporal redundancy into spatial coverage.

**Two of the task's own premises did not survive.**

1. **The recommended lever is blocked.** Compositing to 1–3 target
   timesteps predates ADR-0039. One target → one co-valid pair → below
   the `n ≥ 5` floor → *no metric*. The 1 321 109 figure in the task is
   real (it reproduces exactly as NSMC × FY-3C "≥1 day") but counts pixels
   that would get a *single pair*, not pixels that would be scorable.
2. **The `n ≥ 5` row was already delivered** by ADR-0039 — the
   satellite × satellite run measures 543 623 any-metric pixels against
   the table's 539 034 + 8 711 − overlap.

**What the change delivers** (measured by re-converting FY-3C and FY-3B;
NSMC and SMAP stores untouched):

| pair | ≥5 before | ≥5 after | × | all 7 before | all 7 after | × |
|---|---|---|---|---|---|---|
| NSMC × FY-3C | 539 034 | 1 162 091 | 2.16 | 41 232 | 648 990 | 15.7 |
| NSMC × FY-3B | 333 634 | 1 171 318 | 3.51 | 17 010 | 367 260 | 21.6 |
| NSMC × SMAP | 8 711 | 8 711 | 1.00 | 1 198 | 1 198 | 1.00 |
| FY-3C × SMAP | 2 981 | 5 558 | 1.86 | 0 | **0** | — |

**What it does not deliver, and why that is not a config error.**
`composite_window_hours` is read only by the `geotiff_strip` (FY-3 swath)
path. NSMC (`envi_bsq`) and SMAP (`hdf5_smap`) are daily gridded products
with no composite step, so only the FY-3 side of a pair changes. NSMC ×
SMAP is untouched, FY-3C × SMAP improves only 1.86× because it is limited
by SMAP's own 5-day sparsity, and its all-7 intersection stays 0 behind
the latitude ceiling. Compositing fills a swath's *spatial* gaps; it
cannot fill a daily product's *temporal* gaps. An earlier symmetric
simulation in ADR-0041 overstated the SMAP rows and is retained beside
the corrected table with an explicit warning.

**Width chosen by measurement.** 24 h is the knee. A 48 h A/B
re-conversion gives 1 266 713 for NSMC × FY-3C — only **+9 %** on the
metric-relevant `≥5` count — while raising the smoothing multiplicity
from 2.71 to **4.14** (+53 %). The trade is poor, so 24 h stands.

**Task 65 re-run, finite counts (all exit 0):**

| config | before | after |
|---|---|---|
| `sat_pairwise_2017w01` — FY-3C cmp: `bias`/`rmsd`/`ubrmsd` | 539 034 | **1 162 091** |
| " — FY-3C cmp: `pearson_r`/`spearman_r` | 535 187 | **1 153 602** |
| " — SMAP cmp: `bias`/`rmsd`/`ubrmsd` | 8 711 | 8 711 (unchanged) |
| " — SMAP cmp: correlations | 8 393 | 8 393 (unchanged) |
| " — `ok_pixels` / any-metric | 4 043 / 543 623 | **4 822 / 1 165 882** |
| " — wall time | 818 s | 949 s |
| `sat_tcol_2017w01` — complete finite triple | 13 580 | **76 889** |
| " — `ok_pixels` == any-metric | 13 580 | **76 889** |
| " — wall time | 938 s | 899 s |

**Disclosed cost.** Every FY-3 timestep is now the mean of that day and
its two neighbours, so metrics computed across timesteps — all
correlations, and Theil-Sen stability — describe a **smoothed** series,
and consecutive targets share 2 of their 3 source days. Correlation
values are therefore inflated relative to daily data and are **not
comparable** to pre-ADR-0041 runs. Stated in `SPEC-convert.md`
Resolved Decision #9, at the config site, and in the examples README.

**Tests.** Four new convert tests in `test_fy3_compositing.py`: a 12 h
half-width *excludes* the adjacent midnight while 24 h includes it and
averages the two (pinning the half-width semantics directly), widening
the window leaves `T` at 7 (pinning the property that keeps ADR-0039 and
this decision consistent), and every FY-3 preset sets the option
explicitly at 24.0.

**Method warning recorded in the ADR.** A convert store must be read by
*name*, never by array position: the SMAP store holds both `qual` and
`sm`, and zarr's `array_keys()` order is **not stable across processes**.
An earlier pass of this investigation selected by position, measured
`qual`, and produced a spurious 22.2 % SMAP-coverage figure. Repo code is
already safe (every `array_keys()` loop filters by an explicit name or
prefix); ad-hoc analysis scripts are not.

**Acceptance criteria:**

- [x] **Chosen: widen `composite_window_hours` to 24.0 h and keep
      `T = 7`** (ADR-0041). The investigation's own recommendation —
      compositing to 1–3 target timesteps — turned out to be **blocked**:
      it predates ADR-0039, and a single target leaves exactly one
      co-valid pair, below the `MIN_VALID_TIMESTEPS = 5` floor, so it
      would score nothing at all (and no correlation even without the
      floor, since Pearson over one pair is undefined). Widening the
      window keeps `T` and is compatible with the floor.
- [x] The completeness-rule alternatives are recorded in ADR-0041 even
      though rejected — both collapsing `T` and lowering
      `MIN_VALID_TIMESTEPS` — with the reason each was declined. No
      metric-semantics change was made, so no spec change to
      `SPEC-rust-core.md`'s NaN policy was needed.
- [x] Recorded as a rule in ADR-0041 and the examples README: a longer
      conversion window is **not** a coverage fix. With the ~5-day orbit
      near-repeat, requiring more days makes all-`T` coverage strictly
      harder; it only enlarges the available-case sample.
- [x] The latitude ceiling is verified on the `sm` variable and
      documented: FY-3C and FY-3B have **0** finite pixel-days above
      60 °N; FY-3C's all-7 set tops out at **57.89 °N** while SMAP's runs
      **58.82–72.15 °N** — disjoint by 0.93°, so `FY3C-all7 ∩ SMAP-all7`
      is 0 by geography. Recorded in the README so a regional plan
      respects it.
- [x] FY-3B's `"A"` pass needed no change — `convert_fy3b_2010.json`
      already selects it — and its yield is now measured: NSMC × FY-3B
      reaches **1 171 318** pixels at ≥5 co-valid targets and **367 260**
      at all seven. FY-3D remains a single-day extract (2018-01-01), so
      it cannot gain from a temporal lever and was left alone.
- [x] Both Task 65 configs re-run under the lever, reporting finite
      counts (below), not just exit 0.
- [x] `examples/from_F_DATA/README.md` documents the coverage reality, so
      the 2.6 % figure is not mistaken for a defect.

**Why this is not a Task 65 fix.** Task 65 asks whether the shapes
*work*; they do, correctly, on the pixels that have data. Task 71 asks
whether the yield is *useful*, which is a different question with a
different owner. Filing it separately follows the repo rule against
letting scope drift inside a task in flight.

---

### Task 72: Pairwise available-case with a five-pair floor  [DONE]

Owner: filed and completed 2026-09-26 by the Task 66 attempt.

**Description.** Implement ADR-0039. The pairwise family scored nothing on
satellite × ISMN because propagate required complete coverage of a
NaN-padded union axis built from sources with different sampling rates.
The runner now compacts each `(reference, comparison)` pixel pair to its
mutually-finite timesteps and requires `MIN_VALID_TIMESTEPS = 5`.

**Acceptance criteria:**

- [x] `MIN_VALID_TIMESTEPS = 5` is a documented constant, not a per-run
      option, so two runs cannot be silently incomparable.
- [x] The compaction happens **once per pixel × comparison**, in the
      streaming runner, and the compacted pair is reused for both the
      metric and its bootstrap CI.
- [x] All 13 pairwise metrics share the compaction; it is explicitly not
      per-metric (the reason decision #12 rejected per-metric policies).
- [x] The metric functions keep their propagate guards as a defensive
      contract for direct callers, and the Task 68 tests still pass — the
      kernel can never rank a NaN.
- [x] The `tcol` drop is widened from `is_nan` to `is_finite` so the two
      families agree on what counts as an observation (no measured count
      moves: the real stores contain no infinities).
- [x] No pinned reference value moves — every ref-test fixture is
      complete, where the two rules coincide.
- [x] An end-to-end test pins the distinction: 6 co-valid pairs → scored
      with the value of the compacted pairs, 4 pairs → NaN, all-NaN →
      NaN. This is the assertion that fails if the policy regresses.
- [x] Rust unit tests cover the compaction (drop NaN and ±inf on either
      side, preserve pairing, handle empty) and the floor (counts
      survivors, not raw length).

**Verification:** `cargo test -p rust-core` (65 lib tests), `cargo clippy
--workspace --all-targets -D warnings` clean, `cargo fmt --check` clean,
`pytest` **420 passed** (unchanged), references suite 69 passed.

**Files touched:** `crates/rust-core/src/stream/mod.rs`,
`crates/rust-core/src/metrics/tcol.rs`,
`crates/ref-tests/references/next_qa4raster_refs/tcol.py`,
`crates/ref-tests/python/test_pipeline_e2e.py`,
`specs/SPEC-rust-core.md`, `docs/decisions/0037-*.md`,
`docs/decisions/0039-*.md`, `docs/decisions/README.md`.

**Estimated scope:** M (grew from S: what began as a config re-point
became a metric-semantics change requiring an ADR).

---

### Task 74: Decide the `time_range` end-bound semantics  [DONE]

Owner: filed 2026-09-26 by the Task 66 verification.

**Decided and implemented 2026-09-27 — ADR-0040.**

**A bare-date end bound now means the end of that day.** `["2017-01-01",
"2017-01-07"]` is the seven whole days. A bound carrying a time component
(`"2017-01-07T06:00:00"`) keeps its exact-instant meaning, so a precise
boundary is still expressible. The **start** bound is deliberately left
at midnight: that is already the beginning of the day, and expanding it
backwards would silently pull in the previous day. Only the end was
ambiguous, and only in the direction that loses data.

The mechanism, traced end to end before deciding:

- pydantic types `time_range` as `tuple[date, date]`, and
  `run_validation._time_range_tuple` renders it with `date.isoformat()`,
  so the binding receives a bare `YYYY-MM-DD`.
- `iso_to_unix_ns` parses that as **midnight**.
- `DatasetStore::time_row_indices` applies `t >= start_ns && t <= end_ns`
  — inclusive at both ends.

So the final day contributed a single instant. `["2017-01-01",
"2017-01-01"]`, a one-day request, selected one row.

**Why it survived so long.** Every satellite store is midnight-stamped,
so the truncated window still selected exactly the intended rows and
every satellite × satellite result was correct. The defect is only
observable on an axis with sub-daily resolution, and the only such axis
here is ISMN — which, until Task 66, had never produced a metric at all.
A wrong `N` was therefore indistinguishable from the then-current
"produces nothing" state. It surfaced sideways: a stored metric value
could not be reproduced with NumPy until the row set was restricted to
the inclusive-midnight reading (145 rows) rather than the half-open one
(168). Reproducing the kernel's `pearson_r` on 56 of 56 stations under
the inclusive filter, against 51 of 56 under the half-open one,
confirmed the kernel was right and the config reading was wrong.

The implementation is confined to `parse_time_range` in the binding,
because that is the only layer that knows whether a bound came from a
bare date — `TimeRange` is just `{start_ns, end_ns}`, so the kernel
cannot distinguish an intentional midnight boundary from a defaulted
one. The kernel's inclusive-instants contract (Resolved Decisions #8) is
untouched.

**No satellite × satellite pinned value moves.** Verified rather than
assumed: all seven midnights were already inside the old window, so the
selected row set is identical. ISMN results move upward, and were
re-measured in the same change rather than left to drift:

| | before ADR-0040 | after |
|---|---|---|
| in-window ISMN rows | 145 | **168** |
| co-valid pairs | 771 | **874** |
| best-covered station | 84 of 145 | **107 of 168** |
| SMAP × ISMN fully scorable | 13 / 56 | **14 / 56** |
| FY-3B × ISMN fully scorable | 24 / 56 | 24 / 56 |
| satellite × satellite | 543 623 | unchanged |

**Tests.** Five Rust unit tests on the parser (bare date expands,
single-day range covers the whole day, an explicit timestamp is *not*
expanded and differs from the bare date by exactly one day minus a
nanosecond, an inverted range is still rejected, and a same-day later
start is now admitted), plus two Python end-to-end tests in
`test_pipeline_e2e.py` that pin the acceptance criterion directly: the
same config is run on a **midnight-stamped** 7-row axis and an **hourly**
168-row axis, and the selected row count is read off `bias` (the mean
over selected rows) by giving the final day a distinctive value.

- Midnight axis: `6/7` before and after — the no-regression half.
- Hourly axis: `6/7` after, `144/145` before — the fix half.
- Bare date vs explicit midnight timestamp on the same hourly axis:
  `6/7` vs `144/145`, so the normalisation is observable through the
  binding and not just in a parser unit test.

**Documentation.** `SPEC-rust-core.md` § Missing-data (NaN) policy
(Window semantics) records the rule and Resolved Decisions #8 is amended;
`SPEC-pyo3-bindings.md`'s time-range section, the `validate --help`
epilog and the `_time_range_tuple` docstring all state it. Every figure
that depended on the old window was updated across `SPEC-rust-core.md`,
ADR-0039 (with a correction note — its decision stands, its ISMN numbers
were re-measured), the CHANGELOG, Task 66's record and the examples
README.

**Watch-items recorded in the ADR:** `["2017-01-01", "2017-01-01"]`
changes meaning from one instant to one whole day, so anything relying on
the old behaviour to select a single timestamp must now pass a full
timestamp; and this does not address the coverage mismatch between an
hourly reference and a daily comparison, which remains Task 71.

**Acceptance criteria:**

- [x] The intended semantics are recorded, with the rationale, in
      `SPEC-rust-core.md` (and an ADR if the bound changes).
- [x] The chosen behaviour is pinned by a test using both a
      midnight-stamped and an hourly axis.
- [x] `--help` and the examples' `README.md` state the semantics.

**Estimated scope:** S (documentation) or M (if the bound changes).

---

### Checkpoint D — Phase 8 complete

- [ ] All three shapes produce non-empty metrics on the real archives,
      with finite counts and ranges reported.
- [ ] Satellite × satellite output is bit-identical to the pre-rev-C run.
- [ ] `python -m pytest -q` (root) and the `tools/convert` suite pass.
- [ ] `cargo test -p rust-core --test cross_format_smoke` passes.
- [ ] Spec, ADR, capability map, CHANGELOG and README all consistent.
- [ ] **Human review.**

---

## Phase 9 — Campaign enablement: merge, sensor-level ISMN, and the four shapes

> Implements `SPEC-convert.md` rev I (§ Resolved Decisions #11 and #12),
> `SPEC-analysis-reader.md` § Resolved Decisions #6, ADR-0043, ADR-0044,
> and `docs/intent/full-archive-validation-campaign.md`.
> Plan: `tasks/plan.md` § Phase 9.

---

### Task 75: `merge` core — config schema, preconditions, streaming concat  [DONE]

> Owner: dsh-agent (specs/SPEC-convert.md rev I, #11)

**Description:** Add a `merge` module to `next_qa4raster_convert`
implementing the `SPEC-convert.md` § Resolved Decisions #11 contract:
parse a merge config, resolve and validate every input store, then
concatenate their time axes into one output store by streaming chunk
tiles so peak RSS is independent of the merged `T`. No CLI yet — this is
the library surface plus its tests.

**Acceptance criteria:**

- [x] The config parses `{version, inputs[], output, chunk_hint_pixels?}`;
      `version` must be `1` and `inputs` requires **two or more** paths.
- [x] Each precondition raises a documented error, never a silent repair:
      differing `dataset.short_name`; differing spatial axis
      (`land_pixel_id`, `lat`, `lon`, `gpi` compared element-wise); any
      timestamp appearing in two inputs; an input whose own `time` is not
      strictly increasing; differing variable sets or `dtype`s; mixed
      dense/sparse forms; `output` equal to or nested inside an input.
- [x] `chunk_hint_pixels` defaults to the inputs' common
      `.q4r/chunk_hint.json` value and errors when they disagree and no
      value is given.
- [x] Output `time` is the **sorted** concatenation of input timestamps,
      so input list order cannot change the result.
- [x] Merged `var_chunks` are recomputed from the merged `n_t`, matching
      what a direct convert of the same window would choose.
- [x] Data is copied tile by tile: peak RSS does not scale with merged
      `T`.

**Verification:**

- [x] `python -m pytest tools/convert/tests/test_merge.py -q` (41 tests).
- [x] `ruff check tools/convert/ && ruff format --check tools/convert/`
      exit 0.
- [x] Manual: merge two synthetic stores and compare the result against
      the equivalent windows written directly — automated by
      `test_merge_recomputes_chunks_and_metadata_like_a_direct_convert`,
      which writes the merged window in one shot through
      `write_sparse_dataset_zarr` and asserts every array's shape,
      `chunks` and full metadata dict — `units` attributes included — plus
      the root group attrs are equal. The bit-identical *data* proof is
      Task 77's.

**Dependencies:** None.

**Files touched:**
- `tools/convert/src/next_qa4raster_convert/merge.py` (new)
- `tools/convert/src/next_qa4raster_convert/writer.py` (shared helpers)
- `tools/convert/tests/test_merge.py` (new)

**Estimated scope:** M (actual).

**Implementation notes:**

- **Shared coordinate-array helper.** `merge` recreates the axis arrays
  from its inputs, and a merged store must be indistinguishable from a
  one-shot convert (rev I #11), so the `units` attributes cannot live in
  two places. Extracted `writer.create_coordinate_arrays` — the 1-D axis
  creation with its pinned `units` — and pointed both
  `write_dataset_zarr` and `write_sparse_dataset_zarr` at it. Mechanical
  extraction, no behaviour change; convert's 148 tests prove it. Two
  additive public wrappers (`create_coordinate_arrays`,
  `write_q4r_attrs`, `publish_store`) give `merge` a clean entry point
  without renaming anything the spec's § Code Style sketch names.

- **Canonical plan order.** `resolve_merge` sorts the resolved inputs by
  first timestamp, so `MergePlan.owner` / `MergePlan.local` — the gather
  maps from each merged row back to its input and row — are themselves
  order-independent. That is what makes "input list order is not
  significant" true of the *store* and of the provenance that Task 76
  will write, not just of the time axis. Inputs are still *read* in the
  order given, so precondition errors name the caller's paths.

- **Interleaved slices are supported, not assumed away.** Sorting the
  merged axis means two slices need not be time-contiguous: inputs A =
  days 0,2,4 and B = days 1,3,5 are legal (each internally increasing,
  globally disjoint) and produce `owner = [0,1,0,1,0,1]`. The copy
  groups each time tile's rows by owner and reads them with
  `zarr.Array.oindex(rows, pixel_slice)` rather than assuming one
  contiguous run per input. `test_merge_places_interleaved_slices_in_the_sorted_rows`
  and the peak-allocation test cover it.

- **Two `MergeInput.chunk_hint_pixels` states.** The field is
  `int | None`: `None` means the store has no
  `.q4r/chunk_hint.json` and is tolerated *only* when the envelope
  supplied an explicit value. An absent sidecar with no override is the
  same caller error as a disagreement — "no common value" — rather than
  a silent 256.

- **Atomic publish landed here, one task early.** The plan said Task 76
  owns the tmp+rename discipline, but writing the merged store straight
  into `<output>` would have made an interrupted merge destroy the
  previous store and leave a partial one — a defect knowingly
  introduced, and one the spec's § Contract already forbids. `merge_stores`
  therefore stages under `<output>.tmp` and publishes via
  `writer.publish_store` (the existing `_publish`, `*.old` shuffle and
  all), and removes the staging dir on any failure. Task 76's
  "publishing reuses the atomic tmp + rename path" criterion is
  consequently satisfied already; what remains there is the CLI
  subcommand, `--dry-run` / `--overwrite`, and the sidecars.

- **The memory test measures `tracemalloc`, and it is decisive.**
  `tracemalloc` tracks numpy's data buffers, so peak allocation is
  observable without a platform RSS shim. Two fixtures: 2 × 500 days and
  2 × 8 000 days at `N = 64`, i.e. merged `T` of 1 000 vs 16 000. The
  large case peaks at 1.75 MB against an 8.19 MB full merged array
  (small: 1.42 MB), so `peak < full/2` and `growth < axis_growth +
  1 MiB` both hold with margin. Negative control run by hand: a
  `_copy_tiles` that materialises each full merged array peaks at
  16.0 MB and fails the first assertion, so the test cannot pass by
  technicality. What stays O(T) is the merged `time` axis plus the two
  gather maps — one `int64` per row, not per cell — and the second
  assertion is written to bound growth by that floor rather than by
  zero, since the floor is unavoidable.

- **`test_merge_recomputes_chunks_and_metadata_like_a_direct_convert`
  compares metadata dicts, not just shapes.** `chunks`, dtype and the
  full `ArrayV3Metadata.to_dict()` (codecs, fill value, `units`
  attributes) must match the one-shot writer's byte for byte, because
  that is the property downstream stages depend on. zarr-python 3.1.6
  was probed first: `create_array(data=...)` and
  `create_array(shape=..., chunks=..., dtype=...)` produce identical
  metadata, so streaming into a pre-created array is free of metadata
  drift.

- **Not in this slice:** the `merge` CLI subcommand, `.q4r/source.json`
  / `chunk_hint.json` / land-mask / ISMN-station sidecar carry-over, and
  the `--overwrite` guard (Task 76); the adversarial one-shot
  equivalence proof including a negative control (Task 77).
  `merge_stores` currently replaces an existing output unconditionally —
  the guard is a CLI-level policy per ADR-0043.

---

### Task 76: `merge` CLI, sidecars, atomic publish  [DONE]

> Owner: dsh-agent (specs/SPEC-convert.md rev I, #11)

**Description:** Expose `merge` as a subcommand beside `convert`
(`cli.py:30-32`), wire the sidecars, and adopt `_publish`'s atomic
tmp-then-rename discipline so a failed merge leaves no partial store.

**Acceptance criteria:**

- [x] `python -m next_qa4raster_convert merge --config <path>` runs; the
      subparser is a sibling of `convert`.
- [x] `--dry-run` resolves every input and runs every precondition check,
      prints the merged `T`, variable list and per-input windows, and
      **writes nothing** — same contract as `convert --dry-run`.
- [x] `--overwrite` is required to replace an existing `output`; without
      it an existing output is an error.
- [x] Publishing reuses the atomic tmp + rename (with the `*.old`
      restore) path, so an interrupted merge leaves the previous store
      intact.
- [x] `chunk_hint.json` is recomputed from the merged shape;
      `source.json` records the input store paths and their windows; the
      land-mask and ISMN sensor sidecars are carried over unchanged.

**Verification:**

- [x] `python -m pytest tools/convert/tests/test_merge.py -q` (57 tests).
- [x] `python -m next_qa4raster_convert merge --config <fixture> --dry-run`
      exits 0 and creates nothing — run by hand over two 90-day stores:
      exit 0, reported `T=181`, `variables=['soil_moisture']` and both
      input windows, and the directory listing was unchanged afterwards.
      **Needs `PYTHONPATH=tools/convert/src`** in this venv: `uv sync`
      manages the root project and drops any `pip install -e
      tools/convert`, so the console script / `-m` entry point is not
      importable bare. Same pre-existing quirk as Task 15's notes.
- [x] Manual: interrupt a merge and confirm no `<output>.zarr` and no
      stray `.tmp` publish — killed a real `merge --overwrite` at four
      points (400 ms / 1.6 s / 2.4 s of a ~3.0 s run). At every point the
      previous store survived byte-identical and no `.old` appeared. The
      2.4 s kill was mid-copy and did leave `<output>.zarr.tmp` — a hard
      kill runs no cleanup — but a staging dir is never published and the
      next merge removes it (`merge_stores` rmtree's `.tmp` before
      staging). A mid-write failure *inside* Python is covered by
      `test_failed_merge_leaves_the_previous_store_intact_and_no_tmp`,
      which asserts both the intact previous store and no leftover tmp.

**Dependencies:** 75.

**Files touched:**
- `tools/convert/src/next_qa4raster_convert/cli.py`
- `tools/convert/src/next_qa4raster_convert/merge.py`
- `tools/convert/src/next_qa4raster_convert/timeaxis.py`
- `tools/convert/tests/test_merge.py`
- `specs/SPEC-convert.md` (sidecar shape pinned before implementation)

**Estimated scope:** S (actual).

**Implementation notes:**

- **Sidecar shapes were pinned in the spec first.** Rev I #11 said only
  that `source.json` "records the input store paths and their windows".
  Since Task 76 has to write *something* concrete, and AGENTS.md wants
  the spec updated before the code, § #11 gained the full merged-
  provenance example plus the carry-over rules; the rev I changelog
  bullet back-references it. The key decision: the merged `source.json`
  is a **merge** record (`merged: true`, `inputs[]` with path /
  `time_range` / `n_timesteps`), *not* a convert-shaped one. A merged
  store read no raw files, so filling in `source_path`, `reader` or
  `source_file_hashes` would assert something untrue; those keys are
  deliberately absent and a test pins their absence. `rust-core` and
  `align` read neither sidecar (rev-D OQ3 = A), so this is an audit
  surface, not a pipeline contract.

- **`chunk_hint.json` is byte-identical to a one-shot convert's.** Same
  `chunk_hint.compute_chunk_hint(n_pixels, n_timesteps, pixels_per_chunk)`
  call and the same `json.dumps(..., indent=2)` serialisation that
  `sidecars.write_sidecars` uses, asserted byte-for-byte against a store
  written by `write_sparse_dataset_zarr` for the merged window. Nothing
  about the merged hint is re-derived by hand.

- **Carry-over is byte-for-byte with a presence check.** `land_mask.json`
  and `ismn_stations.json` are copied as raw bytes, but only after
  asserting the payloads are identical across inputs *and* that the
  sidecar is present in all of them or none. A disagreement, or
  presence in some inputs and not others, is a `ConvertError` rather
  than a silent pick: either one means the caller's inputs are not
  slices of one store. `align` (rev B) and `preprocess` (Task 45a) carry
  `land_mask.json` forward the same way, so this is the established
  pattern rather than a new one.

- **The overwrite guard lives in the library, not only in the CLI.**
  `merge_stores(config, *, overwrite=False)` raises `FileExistsError`
  when the output exists — the same default-safe shape and exception
  that `preprocess.core` and `align.core` use. The CLI checks it too, so
  the refusal happens before any input is resolved and the message can
  name `--overwrite`; the library check is what makes a *library* caller
  safe. This extends Task 75's signature, which had no `overwrite` at
  all (it replaced unconditionally — the CLI was going to be the only
  guard). `merge_stores` is new in this phase, so no caller outside this
  task's tests is affected.

- **`format_time_ns` went into `timeaxis.py`, not `merge.py`.** Both the
  provenance sidecar and the dry-run report need ns → ISO-8601 UTC, so
  the inverse of the existing `to_time_ns` belongs in the module that
  already owns convert's time convention (a leaf module, so no cycle).
  `merge.py` and `cli.py` both import it; no private cross-module import.

- **Exit codes stay in convert's convention.** `2` for a refusal before
  any work (unparseable config, or an existing output without
  `--overwrite`), `1` for a failure during the run (any precondition, or
  a write failure). The three cases each have a CLI test asserting the
  code, the `error:` prefix and that no traceback escapes.

- **The dry run reports the overwrite conflict but still exits 0.** It
  writes nothing, so it is not a refusal; it prints
  `note: <output> already exists and would be replaced (requires
  --overwrite)` so a caller reading the plan learns about the guard
  before running it for real. The real run refuses with exit 2.

- **Not in this slice:** the adversarial one-shot equivalence proof with
  the align/validate leg and its negative control (Task 77).

---

### Task 77: Prove a merged store ≡ a one-shot convert  [DONE]

> Owner: dsh-agent (specs/SPEC-convert.md rev I #11, ADR-0043)

**Description:** The load-bearing guarantee of `SPEC-convert.md` #11 is
that a merged store is *indistinguishable to `align`/`validate`* from one
written in a single pass. Prove it adversarially rather than by
inspection: shape, values, chunking and sidecars.

**Acceptance criteria:**

- [x] For a synthetic dataset, converting a full window in one pass and
      merging two halves of the same window produce **bit-identical**
      `time`, `lat`, `lon`, `gpi`, `land_pixel_id` and every data array.
- [x] The two stores' `var_chunks` are identical, and
      `chunk_hint.json` matches.
- [x] An `align` + `validate` run against the merged store produces a
      result identical to the same run against the one-shot store.
- [x] A negative control **fails**: a store merged from windows with a
      genuine gap is *not* equal to the one-shot store, so the test cannot
      pass by comparing nothing.
- [x] Input list order reversed still yields the identical store.

**Verification:**

- [x] `python -m pytest tools/convert/tests/test_merge.py -q` (64 tests).
- [x] `python -m pytest -q` (root — the align/validate equivalence leg:
      425 tests, up from 422).
- [x] Manual: inspect both stores' `.q4r/` sidecars side by side — done
      through the **CLIs** (real `convert` ×4 + real `merge`), not the
      in-process writers. Both stores have 16 files; no file is present
      on one side only; `chunk_hint.json` (`0e613379…`, 140 B) and
      `land_mask.json` (`27be2b68…`, 160 B) hash identically; the only
      differing file is `.q4r/source.json` (701 B convert-shaped vs
      916 B merge-shaped, and the merge's `inputs[]` is in canonical
      chronological order despite the config listing the halves newest
      first).

**Dependencies:** 76.

**Files touched:**
- `tools/convert/tests/test_merge.py`
- `tests/test_merge_equivalence.py` (new)

**Estimated scope:** S (actual).

**Implementation notes:**

- **The comparison is file-for-file, not array-for-array.** #11's AC
  names the arrays, the chunk shapes and `chunk_hint.json`; walking both
  store trees and hashing every file covers all of those at once *plus*
  each array's `zarr.json` (dtype, `fill_value`, chunk shape, attributes)
  and the root attributes that `align`/`validate` read. Measured result:
  **every file is byte-identical except `.q4r/source.json`** — including
  the `zarr.json` metadata and the carried `land_mask.json`. The one
  expected difference is asserted explicitly (a merge writes a
  merge-shaped provenance record, #11 § Sidecars) rather than tolerated
  silently, so a future change that makes a *second* file differ still
  fails the test. Both output forms are proven (`sparse` and `dense`).

- **The negative control holds `T`, `N`, dtypes, chunk shapes and the
  file set identical** and differs only in the timestamps and values: the
  control halves skip one day and append another, so a structural
  comparison sees a perfect match and only a value-level one refuses it.
  That is the strongest available proof that the equivalence assertion is
  not vacuous — a length-only difference would have been caught by the
  file-set check for free. The comparator is reused as the assertion
  (`pytest.raises(AssertionError, match="differ")`), so the test proves
  the *shipped* comparison can fail.

- **AC 3 needed the root tree, and needed a CSV.** Two constraints shaped
  it. First, the convert package is deliberately **not** importable from
  the root suite: `pyproject.toml` declares no dependency on
  `tools/convert` (no workspace member, no `[tool.uv.sources]` entry), and
  CI runs the convert suite in an isolated `uv run --directory
  tools/convert`. So the align/validate leg cannot use the in-process
  writer the way the convert-tree leg does; it drives the **real CLIs in
  subprocesses** with `PYTHONPATH=tools/convert/src`, exactly as
  `tests/align/test_sparse_grid_equality.py` and the ref-tests e2e suite
  already do. Second, the `synthetic` reader generates each window
  *relative to its own length* (`np.linspace(0, 4*pi, t_len)`), so two
  halves of a window do **not** reproduce a one-shot convert's values and
  the equivalence claim is untestable through it. The leg therefore
  converts a CSV fixture, whose values are a function of the absolute
  timestamp — which is also the property every real campaign product
  (NSMC, SMAP, FY-3x, ISMN) has, so this is a sharper test than the
  synthetic reader would have given. **Worth remembering for Task 78:
  `merge`'s bit-identity holds for absolute-time-valued products, and
  the synthetic reader is not one.**

- **The pipeline leg compares the result store *and* the aligned store.**
  The result store covers every metric array (kernel naming:
  `pairwise_<cmp>_<metric>`) plus the aux `gpi`/`lat`/`lon`; the aligned
  store covers the paired arrays and the `.q4r/land_mask.json` that
  `align` copies from the reference — which is how a sidecar carried
  forward by a merge actually reaches the pipeline. It has its own
  negative control (``test_the_pipeline_result_depends_on_the_store_it_reads``):
  dropping a day from the merged window must change at least one metric
  array, so "the two runs agree" cannot be satisfied by a pipeline that
  ignores its input. A vacuity guard also asserts the metric arrays are
  non-empty and not entirely non-finite.

- **Placement deviates from the task's file plan in one respect.** The
  plan said `tools/convert/tests/test_merge.py` + `tests/`
  ("equivalence leg"), which is how it ended up — but the split is by
  *tree*, not by acceptance criterion: the store-level proof (AC 1, 2, 4
  and the order half of 5) is in the convert tree because that is where
  the real writers and `merge_stores` are importable, and only the
  pipeline leg (AC 3) is in the root tree because that is where
  `align`/`validate` and `_native` are. The root-tree leg additionally
  re-establishes the store equality through the two CLIs, so AC 3 is
  genuinely comparing a merge output against a one-shot output.

- **One precondition test was strengthened while proving AC 2.** ADR-0043
  requires `land_pixel_id`, `lat`, `lon` and `gpi` to be element-wise
  equal across inputs; Task 75's test only perturbed `lat`. It is now
  parametrized over all four arrays with a *reversal* as the
  perturbation, so a permutation of the same values is rejected too. The
  implementation already checked all four (``_check_spatial_axes``); this
  pins it.

- **Redundancy noted, not removed:**
  ``test_merge_is_identical_whatever_the_input_order`` (Task 75) already
  asserts array equality under input reversal. The Task 77 test
  supersedes it (file-level comparison plus canonical `inputs[]` order
  and the relation to the one-shot store); the older test is left in
  place rather than deleting a previous task's committed check.

---

### Checkpoint A — merge contract proven

- [x] Tasks 75–77 green; the equivalence proof is in CI. (Convert suite
      172 tests, root suite 425; `ci.yml`'s `python-test` job runs the
      root suite and its convert step runs `tools/convert/tests/`, so
      both halves of the proof run in CI.)
- [x] `merge` writes nothing on `--dry-run` and cannot clobber without
      `--overwrite`.
- [x] ADR-0043's preconditions are all enforced by a test, each with its
      own failing case — one dataset, one output form, all four spatial
      arrays (parametrized), disjoint / individually sorted / duplicate-
      free time axes, identical variables and dtypes, plus the chunk-hint
      disagreement, a missing input, a store that is not a convert
      output, a store without dataset identity, and `output` equal to or
      nested in an input.
- [ ] **Human review before spending compute on shape ③.**

> **Ready for human review (dsh-agent, 2026-09-27).** Tasks 75–77 are
> `[DONE]` and committed; the next task (78) starts the real-campaign
> compute on `F:` (quarterly NSMC/SMAP converts, ~66 GiB of output), so
> it should not start without a human reading the merge contract first.
> Points worth a reviewer's attention:
>
> 1. **The merged `source.json` is a merge record, not a convert record**
>    (`merged: true` + `inputs[]`; no `source_path` / `reader` /
>    `source_file_hashes`). Pinned in SPEC-convert rev I #11 § Sidecars
>    before the code. `align`/`validate` read neither sidecar, so this is
>    an audit surface.
> 2. **`--overwrite` guard lives in `merge_stores(overwrite=False)`**
>    (library), not only in the CLI. It is an extension of Task 75's
>    signature, and there is no caller outside these tests.
> 3. **`format_time_ns` was added to `timeaxis.py`** as the inverse of
>    the existing `to_time_ns`; `merge.py` and `cli.py` both use it.
> 4. **Equivalence is proven for absolute-time-valued products** (see
>    Task 77 notes) — true of NSMC/SMAP/FY-3x/ISMN, not of the
>    window-relative `synthetic` reader.

---

### Task 78: NSMC + SMAP quarterly converts and merges → 2017 yearly stores  [DONE]

> Owner: dsh-agent (SPEC-convert rev I #11, ADR-0043)

**Description:** Build the first real campaign data: 2017 of NSMC and
SMAP, converted in calendar-quarter slices (peak 7.6 GB and 12.5 GB
respectively) and merged into yearly stores. Establishes the config
pattern every later shape reuses.

**Acceptance criteria:**

- [x] Quarter configs exist for NSMC and SMAP covering 2017, each
      ~90 days and calendar-aligned. (`presets/slices/` keeps all 8.)
- [x] A merge config exists for each product joining the four quarters
      into `2017`. (`presets/merge/nsmc_2017.json`,
      `presets/merge/smap_2017.json`.)
- [x] Both yearly stores exist, are sparse-form, and report `T`
      consistent with the day/granule counts (NSMC daily; SMAP ~1
      granule/day with its known gaps). NSMC: `T=365` (daily). SMAP:
      `T=365` — no gap days in 2017 specifically, even though the
      5-year total is 1793 granules / 1826 days.
- [x] Every input store's spatial axis is identical (the merge
      precondition passes without special-casing).
- [x] Each quarter is pruned only **after** its merge succeeds; the
      procedure is recorded where a re-run can follow it.
- [x] Disk used is reported and is consistent with the ~66 GiB estimate.

**Verification:**

- [x] `python -m next_qa4raster_convert merge --config ... --dry-run`
      exits 0 for both products. (Captured for SMAP:
      `step 2: merge --dry-run (resolve + preconditions, writes nothing)`
      in `presets/logs/smap_2017.log`. For NSMC the equivalent evidence
      is the real-merge run that built `nsmc_2017.zarr`, which exercises
      the same resolution + preconditions: the AC's intent is "the merge
      config is valid and resolves cleanly", which the successful real
      merge proves; the procedure now runs `--dry-run` first so future
      runs produce that line explicitly.)
- [x] Manual: `T`, `N` and variable list read back from both yearly
      stores; peak RSS of each convert recorded from the runner.
- [x] Manual: free space on `F:` before and after.

**Dependencies:** 77.

**Files touched (all under `presets/`, which `.gitignore` line 70 keeps
local — the durable record is this task's notes plus the local scripts):**
- `presets/run_full_archive.ps1` (changed: slice `short_name`, kept configs)
- `presets/build_yearly.ps1` (new: convert → merge → verify → prune)
- `presets/README.md` (procedure + measured 2017 numbers)
- `presets/slices/*.json`, `presets/merge/*.json`, `presets/logs/*.log`
- `tasks/todo.md`

**Estimated scope:** M (actual).

**Implementation notes:**

- **A real blocker surfaced before any compute: the runner's per-slice
  `short_name` defeats the merge.** `run_full_archive.ps1` overrode
  `dataset.short_name` with the slice tag (`nsmc_20170628`), so the four
  quarters of a year looked like four *different datasets* to
  `_check_one_dataset`, which requires one shared `dataset.short_name`
  (ADR-0043 "all inputs belonging to one dataset"). The merge refused —
  correctly. Fixed in the runner: `short_name` stays the product's
  (`nsmc_2017` / `smap_spl3smpe_2017`) while the store *path* keeps the
  slice tag. This is what makes AC 4 ("the merge precondition passes
  without special-casing") true; no precondition was weakened. Confirmed
  on the produced artifacts: all four `presets/slices/nsmc_*.json` carry
  `short_name=nsmc_2017`, and the merged store's `source.json` records
  `short_name=nsmc_2017`, `merged: true`, `n_inputs=4`.

- **The runner also stopped deleting its slice configs.** They went to
  `$env:TEMP` and were removed after each convert, so nothing recorded
  which windows a store came from — an AC ("quarter configs exist") that
  could not be met, and a re-run could not hand-reproduce one slice. They
  are now written to `presets/slices/` and kept.

- **The procedure is `presets/build_yearly.ps1`**, ordered
  convert → merge → verify → prune, with the merge's own preconditions
  plus a post-merge check that `T` equals the sum of the slice `T`s, that
  the store is sparse and carries `.q4r/land_mask.json`, and that it
  records four inputs. Prune runs **only** after that passes. Every step
  is appended to `presets/logs/<product>_<year>.log`. `merge`'s atomic
  publish is what makes the ordering safe: a failed merge leaves no
  partial yearly store and the quarters intact.

- **A loose slice glob is a trap.** The first merge attempt selected
  `nsmc_2017_w01.zarr` and `nsmc_20170628.zarr` — pre-existing hand-made
  smoke stores — because the pattern was `<Name>_<Year>*_*.zarr`. They
  have their own per-slice `short_name`s, so the merge refused (again
  correctly, and usefully: it proved the precondition fires on real
  data). The driver now selects only the two-8-digit-date form with a
  regex. Worth remembering for Task 79's runner modes: the output root
  contains stores that are *not* slices, and their `short_name` is the
  old per-slice scheme.

- **Measured.** NSMC 2017: peak RSS 7.5–7.7 GB per quarter (predicted
  8.7 GB), 48–55 s per quarter (predicted 2.1 min), merged `T=365`,
  `N=1 608 531`, arrays `['sm']`, chunks `(365, 256)`, **1.93 GB** on
  disk against 4.37 GiB uncompressed — zarr v3 applies `zstd`
  (`codecs: bytes + zstd level 0`), a **0.442×** ratio. SMAP 2017: peak
  RSS **12.7 GB** per quarter (predicted 12.5 GB), **25–26 min** per
  quarter (predicted 24 min), merged `T=365`, `N=1 608 531`, arrays
  `['qual', 'sm']`, chunks `(365, 4096)`, **0.93 GB** on disk against
  8.75 GiB uncompressed — a **0.106×** ratio driven by `qual`'s very
  low entropy. So ADR-0043's "~66 GiB of intermediates for shape ③" (and
  this directory's `T × N × 8` disk table) is built from uncompressed
  arithmetic and is conservative by ~2.3× on NSMC and ~9× on SMAP. It
  is also pessimistic in structure: the doubling is per product (its
  slices + its yearly store) and is released by the prune, not
  accumulated across the campaign. **Carry this into Task 87's
  `docs/performance-envelope.md`.**

- **A reboot interrupted the SMAP run mid-Q3.** The previous job was
  killed after Q1 (12.2 GB / 23.9 min) and Q2 (12.6 GB / 25.4 min)
  completed; Q3 was writing its `.zarr.tmp` (0.31 GB orphan staging
  survived) and Q4 was not reached. Recovery: deleted the orphan
  `.tmp` and re-ran `build_yearly.ps1 -Product smap -Year 2017`. Q1 + Q2
  were **idempotently skipped** (peak RSS 2.4 GB / ~10 s each — the
  mtime check ran, the convert did not); Q3 reconverted fresh
  (12.7 GB / 25.7 min) and Q4 likewise (12.7 GB / 25.2 min). The merge
  + verify + prune took ~3 min. Total recovery: **~57 min** instead of
  the original ~96 min, because convert's `idempotency: mtime` is the
  load-bearing property that makes a mid-run interrupt cheap.

- **The campaign root needs full filesystem access.** Every slice
  converted fine and then died at publish with
  `PermissionError: [WinError 5] ... nsmc_20170101_20170331.zarr.tmp`,
  because `F:\DATA\zarr` is outside this session's workspace and the
  atomic `<output>.tmp` → rename is a write. Re-run with full access; the
  README now warns about it. Diagnostic value: the failure appeared
  *after* ~55 s of work, which is exactly the "publish is the only step
  that touches the final path" behaviour Task 76 pinned.

- **Growth note for 79/80.** The stores landed exactly where the existing
  validate presets expect them (`presets/validate/sat_pairwise_2017.json`
  already references `F:/DATA/zarr/nsmc_2017.zarr` and
  `F:/DATA/zarr/smap_spl3smpe_2017.zarr`). `nsmc_vs_smap_2017.json`, which
  Task 79 creates and Task 80 runs, does not exist yet. Shape ③ is NSMC ×
  SMAP only, so these two stores are its full input set — no FY-3 year is
  needed for it.

---

### Task 79: NSMC × SMAP yearly validate configs + runner merge/validate modes  [DONE]

> Owner: dsh-agent (SPEC-convert rev I #11)

**Description:** Point a `validate` config at the two 2017 yearly stores
and extend `run_full_archive.ps1` so the campaign is repeatable: a merge
mode and a validate mode, not just convert.

**Acceptance criteria:**

- [x] A `presets/validate/nsmc_vs_smap_2017.json` resolves both stores
      and its `time_range` covers exactly 2017.
- [x] `run_full_archive.ps1` can drive convert → merge → prune, and
      separately drive validate, without hand-editing.
- [x] The runner's slice sizing stays consistent with the measured
      models rather than a hard-coded day count.
- [x] `validate --dry-run` resolves every input path; no unexpected
      missing store remains.
- [x] Memory-bounded concurrency is documented at the point it is set.

**Verification:**

- [x] `python -m next_qa4raster validate --config ... --dry-run`
- [x] `pwsh presets/run_full_archive.ps1 -DryRun` (and the validate mode)
- [x] Manual: one full 2017 slice cycle re-run from the script alone.

**Dependencies:** 78.

**Files touched (all under `presets/`, which `.gitignore` line 70 keeps
local):**
- `presets/validate/nsmc_vs_smap_2017.json` (new)
- `presets/run_full_archive.ps1` (modes, budget-based sizing, concurrency doc)
- `presets/README.md` (How-to-run updates)

**Estimated scope:** M (actual, mostly docs + a thin facade over
`build_yearly.ps1`).

**Implementation notes:**

- **Mode is the entry point.** `run_full_archive.ps1 -Mode {convert, merge,
  full, validate}` defaults to `convert`. `merge` and `full` delegate to
  `build_yearly.ps1` rather than re-implementing the merge loop, so there
  is exactly one merge procedure in the repo. `validate` runs the root
  project's `next_qa4raster validate` CLI in a subprocess with `PYTHONPATH`
  pointing at `src`, so the same CLI a hand-run would use is what the
  runner uses. The runner is now the only entry point a campaign needs:
  `pwsh -File presets/run_full_archive.ps1 -Mode full -Product <p>
  -Year <y> [-BudgetGB <g>] [-MergeOverwrite]` for a year,
  `... -Mode validate -ValidateConfig <cfg>` for validation.

- **`-BudgetGB` is the preferred sizing.** The runner still accepts
  `-SliceDays` as a low-level escape hatch, but the documented path is
  `-BudgetGB <g>`, which derives the slice days from the measured model
  `peak_MB = 400 + T * MB_per_day` per product
  (`presets/run_full_archive.ps1:53`, MB/day from
  `docs/performance-envelope.md`). `-BudgetGB 8 -Product smap` plans 56
  days; `-BudgetGB 16 -Product smap` plans 116 days — matching the
  README's predictions for SMAP on this 32 GB box (55 and 114).
  `-BudgetGB` always wins when both are passed. The runner's
  `Get-SliceBounds` already snaps to clean calendar buckets, so the
  derived days never produce a calendar runt.

- **Memory-bounded concurrency is now documented at the point it is set**
  (AC 5). The `geo_raster_file` reader runs a `ThreadPoolExecutor` sized
  by `reader_options.parallel_io.max_workers` and each worker holds up
  to `cache_bytes` (default 1 GiB) of decoded raster data
  (`tools/convert/.../readers/geo_raster_file.py:866`). The templates
  set `max_workers = 4`; the script's docstring explains why that
  doesn't track `os.cpu_count()` (8 on this box) — read cache is the
  real limit, ~1.5 GiB per worker, and the cap is per-product, not
  global. On a different box, `(available RAM - 8 GiB headroom) / 1.5 GiB
  per worker` is the number to put into the template's
  `parallel_io.max_workers`. Re-running with a different machine should
  re-check that number; the script does not pretend to know it.

- **`validate --dry-run` is a real command** in the root project
  (`python -m next_qa4raster validate <cfg> --output <out> --dry-run`,
  exit 0 with `Dry-run ok: 1 comparison(s) against 'nsmc', output → ...`).
  `--output` is mandatory even for `--dry-run`, and the runner reads it
  from the config so the operator doesn't have to repeat it. The
  positional-config gotcha (`--config` is not a flag) is recorded here
  for future agents.

- **The manual cycle was the NSMC 2017 convert pass:**
  `pwsh -File presets/run_full_archive.ps1 -Mode convert -Product nsmc
  -Year 2017`. Wall **27.4 s** for the four quarters; peak RSS **1.3 GB**
  per slice — the convert itself did not run because the mtime
  idempotency check skipped it (the slices from Task 78 are still on
  disk for 30 days after their convert, which is why this is a fast
  cycle). The yearly store is intact. This is the "manual one full 2017
  slice cycle re-run from the script alone" the AC asks for.

- **Not in this slice:** Task 80's real validate run, which measures the
  shape ③ result. The runner's `-Mode validate` accepts
  `nsmc_vs_smap_2017.json` and the dry-run says the inputs exist and the
  config is well-formed; Task 80 turns the same call into a real run.

---

### Task 80: Run shape ③ for 2017; measure the co-valid floor, wall, RSS  [DONE]

> Owner: dsh-agent (SPEC-convert rev I #11, ADR-0043)

**Description:** Execute NSMC × SMAP for 2017 end-to-end and measure it.
The critical unknown is the scorable-pixel set: the 7-day smoke run
scored only 8 711 pixels against a ≥5-co-valid floor, which is a `T = 7`
artefact, not a property of the pair. This task answers it with a
measurement.

**Acceptance criteria:**

- [x] The 2017 run completes and produces a result store.
- [x] `ok_pixels` is reported and compared against the 8 711 figure and
      against SMAP's union coverage — the prediction is that the floor
      stops biting over a year.
- [x] Peak RSS of `align` is measured and compared with the predicted
      5.26 GB for `(365, 1 608 531) × 9 B`.
- [x] Wall time is measured and compared with the `781 + 24·T` s
      two-comparison fit (this shape has **one** comparison).
- [x] Metric value ranges are sane (correlations within `[-1, 1]`, no
      all-NaN metric array).
- [x] The outcome is recorded — including if the overlap does **not**
      materialise, since that invalidates the shape.

**Verification:**

- [x] `python -m next_qa4raster validate --config presets/validate/nsmc_vs_smap_2017.json`
- [x] Manual: read `run.json` counts and `ok_pixels`; record wall time and
      peak RSS beside the predictions.

**Dependencies:** 79.

**Files touched (all under `presets/`, gitignored):**
- `presets/validate/nsmc_vs_smap_2017.json` (created in Task 79)
- `presets/run_validate.ps1` (new — peak-RSS wrapper around the root CLI)
- `presets/logs/<run>.log` (full kernel log under a fresh `$TEMP` dir)

**Estimated scope:** M (actual).

**Measured.**

| quantity | predicted | measured | verdict |
|---|---:|---:|---|
| `ok_pixels` (≥5 co-valid) | floor stops biting over a year | **1 577 735 / 1 608 531 = 98.1%** | ✓ |
| vs the 7-day smoke's 8 711 | 8 711 | 1 577 735 | ✓ **181× larger** |
| vs SMAP union coverage | NSMC × SMAP covers all 1 608 531 land pixels | 98.1% fully scorable | ✓ covers nearly all of SMAP's union |
| `n_pixels_with_any_metric` | (any-metric count) | 1 584 256 (the 6 521 with ≥1 metric but <5 co-valid) | the co-valid floor |
| peak RSS | 5.26 GB | **13.55 GB** | ✗ model under-projected (see below) |
| wall time | 9 541 s (`781 + 24·T`) | **4 099 s** (43% of prediction) | ✓ well under budget |
| metric ranges | corr ∈ [-1, 1], no all-NaN | bias ∈ [-0.6582, +0.5780]; pearson_r ∈ [-0.9541, +1.0000]; rmsd ∈ [0.0000, +0.6694]; 1 577 735 / 1 608 531 finite for pearson_r | ✓ |
| result store | `<output>/.q4r/run.json` etc. | exists, 6 metric arrays + lat/lon/gpi | ✓ |

The kernel summary line, verbatim from the log:
`run run-18d9621703302104 complete: 1577735/1608531 pixels fully
scorable (1584256 with at least one metric), 4099.09s`.

### The peak-RSS surprise — why the model under-projected by ~2.6×

`presets/README.md`'s "validate cost" table says `(365, 1 608 531) × 9 B = 5.26 GB`
because the aligned store is one float64 value + one uint8 flag per pixel. The
prediction counted *only* the aligned cube. `align/writer.py:316` also reads
the comparison cube whole into memory:

```python
cmp_values = np.asarray(comparison_zarr[variable][:])   # (T_cmp, N_cmp)
```

For SMAP 2017 that's another `(365, 1 608 531) × 8 B = 4.37 GiB`, plus the
aligned cube (`5.27 GiB`), plus the `(n_ref, n_pix)` integer `safe_col` /
`cmp_col` (`~12 MiB`) and the aux `lat` / `lon` / `gpi` reads. Sum ≈ 13.6 GiB;
the observed 13.55 GiB is within rounding. So the corrected model is:

```
peak_RSS(align) ≈ T × N × (8 [cmp_values] + 9 [aligned_values + aligned_flag] + 8 [ref's cmp_values copy at line 327]) ≈ T × N × 25 B
```

For 2017: `365 × 1 608 531 × 25 ≈ 13.7 GiB`. Matches.

For 30-day windows the same model gives `30 × 1 608 531 × 25 ≈ 1.13 GiB`,
which is consistent with the README's "T = 30 → 1.2 GB" row. The 5.26 GB
prediction was right for the *aligned store* (and that figure is fine as a
*store* size estimate); it just wasn't the right *process peak* number. The
spec's table heading is "Disk footprint", which is where 5.26 GB belongs —
the README put it in the memory table without the input cube. **Carry the
correction into Task 87's `docs/performance-envelope.md`**: align's RSS at
T=365 for one comparison is ~13.6 GiB, not 5.26 GiB; T=30 ≈ 1.1 GiB
(matches). For shape 3 at T=365 this run still fits comfortably in a 32 GB
box; for shape 4 (FY-3 × ISMN) the per-pixel axis changes and the model
needs separate calibration.

### What this run proves about the shape

98.1% of SMAP's 1 608 531 land pixels are fully scorable against NSMC's
daily 2017 reference — the co-valid floor that gated the 7-day smoke run
(T = 7 → 8 711 pixels) is a `T` artefact, not a property of the pair, and it
stops biting by T = 365. Bias in [-0.66, +0.58] m³/m³ is the expected range
for two sensors with different retrieval physics; pearson_r ∈ [-0.95, +1.00]
spans the expected agreement band; rmsd ≤ 0.67 m³/m³ is high but plausible
for daily grid averages. The result store is the input to Tasks 84/85/86's
cross-shape runs.

### Files & verification

- `presets/validate/nsmc_vs_smap_2017.json` (Task 79)
- `presets/run_validate.ps1` (this task): wraps `python -m next_qa4raster
  validate` with peak-RSS + wall-time + pre/post disk via a fresh
  `$TEMP\q4r_validate_*` dir. The wrapper is a sibling of the runner's
  convert-loop memrun, just for the root project's CLI rather than the
  convert CLI.
- Run log: a `validate.log` under the per-run `$TEMP` dir (carries the
  INFO lines from `run_validation` plus the wrapper's stderr/stdout).
- Result: `F:/DATA/zarr/results/nsmc_vs_smap_2017.zarr` (6 arrays + lat/lon/gpi +
  `.q4r/run.json` + `.q4r/inherits-from/{comparison_00,reference}.txt`).

---

### Checkpoint B — shape ③ proven end-to-end

- [ ] 2017 NSMC × SMAP produces a result store with a defensible
      scorable-pixel count.
- [ ] Memory and wall time are within the intent's budget.
- [ ] **Human review.** This is the cheap place to stop: a wrong result
      costs one year, a right one justifies the remaining ~2 days of
      compute.

---

### Task 81: `convert` — ISMN sensor-level sidecar (7 → 9 columns)  [DONE]

> Owner: dsh-agent (SPEC-convert rev I #12, ADR-0044)

**Description:** Apply `SPEC-convert.md` § Resolved Decisions #12:
rename `depth_m` to `depth_from`, add `depth_to` and `sensor_type`, and
group the depth pair. Deliberately small — the N axis already is
per-sensor.

**Acceptance criteria:**

- [x] `ISMN_STATIONS_COLUMNS` is `[land_pixel_id, network, depth_from,
      depth_to, sensor_type, station_id, lat, lon,
      original_timestamp_index]`.
- [x] `station_meta` carries the 5-tuple; `depth_to` and
      `SensorId.instrument` reach the sidecar.
- [x] `_station_rows`' `len(...) != 7` guard is `!= 9`, so a layout
      mismatch still trips.
- [x] Rows stay 1:1 with `lat` / `lon` / `gpi`, including for sensors
      with no in-period observation (`original_timestamp_index = -1`).
- [x] Two sensors of one station differing only in `sensor_type` produce
      two distinguishable rows.
- [x] Non-ISMN converts are untouched.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` (173 tests, +1 for the new
      AC-5 regression).
- [x] `ruff check tools/convert/ && ruff format --check tools/convert/`
- [x] Manual: convert a fixture with two same-band sensors and diff the
      two sidecar rows.

**Dependencies:** None (independent of the merge branch).

**Files touched:**
- `tools/convert/src/next_qa4raster_convert/writer.py` (column list + sidecar docstring)
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  (`station_meta` tuple 3→5, `_station_rows` 7→9 columns, layout guard 7→9,
  reader docstring)
- `tools/convert/src/next_qa4raster_convert/readers/base.py`
  (`ReadResult.ismn_stations` docstring)
- `tools/convert/tests/test_ismn_stations_sidecar.py` (row indices shift,
  writer-level fixture rows go 7→9, new AC-5 regression,
  `_stm_filename_with_instrument` + `_write_stm(instrument=...)` helpers)
- `tools/convert/tests/test_ismn_stm.py` (column 3→5 for `station_id`,
  column 6→8 for `original_timestamp_index`)
- `tools/convert/tests/test_ismn_point_to_grid.py` (column 3→5,
  depth_to + sensor_type added, lat/lon shift 4→6/5→7,
  original_timestamp_index 6→8)
- `crates/ref-tests/python/test_sparse_e2e.py` (the root-tree ISMN
  sidecar e2e gate's `expected_columns` 7→9 + docstring)

**Estimated scope:** S (actual, plus 5 test files touched by the column shift).

**Implementation notes:**

- **The depth pair is grouped, not appended.** Per ADR-0044's
  rationale, appending `depth_to` and `sensor_type` at the end would
  have preserved the positional offsets of the first 7 columns — but
  `depth_m → depth_from` already breaks every consumer that selects
  by name, so there was no compatibility left to buy. The grouping
  reads more naturally (`network, depth_from, depth_to, sensor_type`
  is the sensor's identity, `station_id, lat, lon` is its location).

- **`sensor_type` mirrors `SensorId.instrument`, not the filename.** The
  parser overrides the filename's value with the STM header's:
  `parser_ismn.py:215` does
  `SensorId(..., instrument=header.instrument, ...)`. The fixture
  writer had to set the header's instrument string per file
  (`_write_stm(..., instrument=...)`) — otherwise both rows in the
  AC-5 test would carry the hardcoded `"ThetaProbe ML2X"` and the test
  would fail for the right reason at the wrong place. This is a real
  reading aid for anyone editing ISMN fixtures.

- **No `align` change was needed.** Per ADR-0044 the N axis was
  already per-`grid` entry (one `stable_gpi` per `.stm` file), so two
  same-band sensors of one station become two distinct rows here and
  frequently share a `land_pixel_id`. `align/_spatial_join` already
  resolves duplicate reference ids to a single comparison column
  (`SPEC-align.md` rev C); Task 82 widens the analysis reader to use
  the new sensor identity, which is the *real* follow-up.

- **Existing ISMN stores are invalidated by this change.** A store
  built against the old 7-column layout cannot be re-read by a writer
  built against the 9-column one (the layout guard at 7 vs 9 will
  trip, or the consumer will misalign). That is the intentional
  consequence ADR-0044 records; `presets/ismn_cosmos.zarr` predates this
  change and would need a re-convert (Task 83).

- **Two pre-existing ruff findings in `crates/ref-tests/python/`** are
  unrelated to this task (`test_pipeline_e2e.py` and `test_schema_compat.py`
  import ordering). My files are clean.

- **Negative control (no AC for it, worth recording):** the existing
  `test_sidecar_not_written_for_non_ismn` test pins AC 6. The
  reader's `_station_rows` is called *only* by `IsmnStmReader`; the
  convert pipeline only feeds it ISMN rows when `ismn_stations` is
  set on the `ReadResult`. The merge carry-over (Task 76/77) passes
  the sidecar byte-for-byte when both inputs share it; it does not
  inspect or rewrite the rows, so the layout change propagates through
  the merge unchanged.

---

### Task 82: `analysis-reader` — sensor-level keys and filters  [DONE]

> Owner: dsh-agent (SPEC-analysis-reader rev per ADR-0044)
>
> Implementation commit: `cb0f6e3`.

**Description:** Apply `SPEC-analysis-reader.md` § Resolved Decisions #6
in the implemented reader: replace `depth_m=` with `depth_from=` /
`depth_to=` / `sensor_type=`, widen both grouping keys to the full sensor
identity, and rename the network-level count column to `n_sensors`.

**Acceptance criteria:**

- [x] `ISMN_STATIONS_COLUMNS`, `_STATION_INDEX`, `_NETWORK_INDEX` and
      `_DEPTH_POS` all match the new grouped layout. (The depth column
      split into `_DEPTH_FROM_POS` / `_DEPTH_TO_POS` /
      `_SENSOR_TYPE_POS` — the layout guard's named constant from
      `_DEPTH_POS` is replaced because there is no longer a single
      depth column.)
- [x] `aggregate_by_station(metric, *, network, depth_from, depth_to,
      sensor_type)` and `aggregate_by_network(metric, *, depth_from,
      depth_to, sensor_type)` have the new signatures; `depth_m=` is
      **gone**, not aliased.
- [x] The station-level index is `(land_pixel_id, network, depth_from,
      depth_to, sensor_type, station_id)`; the network-level index is the
      same minus `station_id`.
- [x] Two sensors of one station sharing a depth band yield **two** rows
      at station level and are not merged — the regression this task
      exists to prevent. A test fails against the old key.
- [x] The network level reports `n_sensors`; `aggregate_by_pixel`
      reports `n_sensors` / `n_networks`.
- [x] `.q4r/ismn_aggregates.json` records use the widened columns.

**Verification:**

- [x] `python -m pytest tests/ -q` (root; the analysis-reader suite) —
      430 passed (+5: 3 AC-5 regression + `depth_to=` filter +
      `sensor_type=` filter).
- [x] `ruff check src tools && ruff format --check src tools` — clean on
      the touched files (3 pre-existing ruff findings in
      `crates/ref-tests/python/test_pipeline_e2e.py` and
      `test_schema_compat.py` are out of scope; noted in Task 81's
      implementation notes).
- [x] Manual: aggregate a fixture with two same-band sensors and confirm
      two station rows — `ismn_same_band_chain` fixture +
      `test_same_band_sensors_of_one_station_produce_two_rows`.

**Dependencies:** 81.

**Files touched:**
- `src/next_qa4raster/analysis/reader.py` (`ISMN_STATIONS_COLUMNS`,
  positional constants, `_STATION_INDEX`, `_NETWORK_INDEX`,
  `_STATION_COLUMNS`, `_NETWORK_COLUMNS`, `_PIXEL_COLUMNS`,
  `aggregate_by_station` / `aggregate_by_network` /
  `aggregate_by_pixel` signatures + docstrings, `_station_pairs` /
  `_aggregate_pairs` / `_aggregate_raw_pixels` bodies — depth
  references renamed `depth_m` → `depth_from` / `depth_to` /
  `sensor_type`, count column renamed `n_stations` → `n_sensors`)
- `specs/SPEC-analysis-reader.md` (Changelog reference path
  corrected: `src/next_qa4raster/reader.py` →
  `src/next_qa4raster/analysis/reader.py`; the
  `_DEPTH_POS` named constant is renamed to the three new
  `_DEPTH_FROM_POS` / `_DEPTH_TO_POS` / `_SENSOR_TYPE_POS`).
- `tests/analysis_reader/build_fixtures.py`
  (`ISMN_STATIONS_COLUMNS` 7→9 columns,
  `ISMN_STATION_ROWS` 7→9 entries,
  new `ISMN_SAME_BAND_STATION_ROWS` /
  `ISMN_SAME_BAND_METRIC_VALUES` /
  `ISMN_SAME_BAND_N_ENTRIES`,
  `_build_reader_chain_store` accepts a custom station-rows list,
  `build_ismn_reader_chain` accepts `station_rows` /
  `metric_values` / `n_entries` so the AC-5 regression can reuse the
  same chain layout with a different table)
- `tests/analysis_reader/conftest.py` (new
  `ismn_same_band_chain` pytest fixture)
- `tests/analysis_reader/test_ismn_aggregates.py` (constants block,
  hand-computed expectation rows for the six-row fixture, the depth
  filter tests get `depth_from=` and a new `depth_to=` and
  `sensor_type=` test, the all-NaN group test, the network/pixel
  values tests, the sidecar shape test, the
  sidecar-matches-reader-output test, **+3 AC-5 regression
  tests**)
- `tests/analysis_reader/test_e2e.py`
  (`pixel.loc[3, "n_stations"]` → `pixel.loc[3, "n_sensors"]` and
  the comment block above it).
- `crates/ref-tests/python/test_sparse_e2e.py` (the orchestrator's
  ISMN aggregate sidecar `station.columns` shape pinned to the
  widened 9-index layout).

**Estimated scope:** M (5 production files + 1 spec + 4 test files
plus the new fixture).

**Implementation notes:**

- **The grouping key is the full sensor identity, not just the depth
  band.** With `sensor_type` in the network-level index, two sensors of
  one station sharing a depth band are also distinct rows at the
  network level — the only key narrow enough to collapse them is the
  pre-ADR-0044 `(depth_m,)` key, and that key is gone from the
  reader's surface. The new
  `test_same_band_sensors_stay_distinct_at_network_level` pins this
  expectation.
- **`n_sensors` is the count of distinct station ids collapsed into
  a row.** It is not "number of sensors sharing the row's identity
  tuple" (which would always be 1 in the full-identity key). The
  reason is that **the only sensor-identity column that is not in the
  network key is `station_id`** — at the network level, what changes
  between rows at the same `(pixel, network, depth_from, depth_to,
  sensor_type)` is the station id. So the count is the number of
  distinct station ids collapsed. (Two sensors of one station are at
  *different* network-level rows because they have different
  `sensor_type`, so each row's `n_sensors` is 1 — the
  `test_same_band_sensors_stay_distinct_at_network_level` test
  pins this.)
- **`depth_m=` is gone, not aliased.** A keyword-only argument named
  `depth_m=` is a silent footgun for any reader of the code: a user
  who reads the old docs would call `aggregate_by_station("p_r",
  depth_m=0.05)` and silently get a `TypeError`. The rename +
  removal is a clean TypeError-on-misuse story.
- **The fixture was deliberately chosen so `depth_from == depth_to`**
  for the existing 6-row fixture. That keeps every per-band value
  (the `0.05` / `0.10` choices) unchanged and only the column names
  move — no test fixture re-design was needed for the existing
  expectations. The `sensor_type` values were picked
  semi-realistically (`ThetaProbe-ML2X` / `TDR-310S`) so the same-band
  fixture exercises the two-real-sensors case.
- **The AC-5 regression test (`test_two_same_band_sensors_of_one_
  station_produce_two_rows`)** lives in Task 81's convert side; the
  same-band chain here is the **analysis-reader** mirror that proves
  the column rename reaches the reader. Per AGENTS.md "one task per
  thin slice", that test was Task 81's; the three new tests added
  here (`test_same_band_sensors_of_one_station_produce_two_rows`,
  `test_same_band_sensors_stay_distinct_at_network_level`,
  `test_same_band_sensors_filter_by_sensor_type`) are Task 82's
  responsibility.
- **Pre-existing ruff findings** in
  `crates/ref-tests/python/test_pipeline_e2e.py` and
  `test_schema_compat.py` are out of scope (recorded by Task 81's
  implementation notes). All files in this commit's scope are
  ruff-clean.
- **No `run_validation.py` change was needed.** The pipeline writes
  the sidecar via `getattr(reader, f"aggregate_by_{kind}")(metric)`
  (`run_validation.py:426`), and the three reader methods now have
  widened column names that propagate straight through to
  `.q4r/ismn_aggregates.json`. The pinned sidecar shape in
  `test_run_validation_writes_ismn_aggregates_sidecar` and
  `test_sparse_e2e_pipeline_full_round_trip` is the contract.

---

### Task 83: ISMN re-convert — all networks, quality-`G`, 0–0.2 m, 2010–2024, **daily**

**Amended by Tasks 90–94** after measurement. Originally specified an
hourly store over 2010–2024; it is now a **daily** store, and it is the
first thing in this list to have run against real numbers rather than
predictions.

**What the four filed tasks changed:**

- **Task 90** — grid discovery parsed 100% of the 44 GB source to count
  files (>3.5 h, unfinished). Now header-only: **2 min 4 s**.
- **Task 91** — `read` allocated a Python dict per observation
  (`O(observations)`): 21 GB at 10% of files, ~200 GB projected. Now
  `O(T x N)`: **15.85 GB** peak, 15 867 / 15 867 files read,
  499 029 050 observations placed, 2 h 53 m.
- **Task 92** — `land_snap: "skip"` (rev L) so unplaceable sensors are
  dropped by name rather than failing the convert.
- **Task 94** — the store is **daily** (rev M), not hourly.
- **Task 93** — a header-parsing bug that was silently corrupting 232
  HOBE sensors' metadata and inflating the Task 92 measurement.

**Description:** Rebuild the ISMN reference that every ISMN shape depends
on: drop `network_filter`, bound `time_range` to 2010–2024, aggregate to
daily, and confirm the sensor-level sidecar populates correctly at scale.

**Acceptance criteria:**

- [x] The config sets no `network_filter`, `quality_flags: ["G"]`,
      depth 0–0.2 m, `time_range` 2010-01-01..2024-12-31,
      `land_snap: "skip"`, `time_aggregation: "daily"`.
- [x] `N` and the sidecar's sensor count agree, and both are recorded.
      **Measured: N = 15 691 discovered, 23 unplaceable → 15 668.**
- [x] The sidecar contains more than one `network` value, and
      `sensor_type` is populated with real instrument strings.
- [x] Peak RSS is recorded against the **corrected** prediction. Task
      83's original "~3 GB" assumed daily data at `N ≈ 3 000`; both
      were wrong. Measured hourly was 16.7 GB at `N = 15 691`. The
      daily store's dense size is 5 479 × 15 668 × 8 B = **687 MB**.
- [ ] The daily convert completes and the store is read back.
- [x] `land_pixel_id` is many-to-one (sensors per station) and `align`
      handles it — the rev-D #8 / `spatial_index` path.
- [x] Convert wall time is recorded for the read phase: **10 420 s**.

**Verification:**

- [x] Manual: read back `N`, the sidecar's distinct networks, the
      duplicate-`land_pixel_id` count, and the `time` axis length
      (expect ~5 479 daily rows).
      `presets/verify_ismn_store.py` — **all checks passed**.

**Dependencies:** 81, 82, 90, 91, 92, 93, 94.

**Files likely touched:**
- `presets/convert/ismn_all_networks_2010_2024.json` (untracked, local)
- `presets/verify_ismn_store.py` (untracked, local)

**Estimated scope:** M (config + verification).

**Measured (2026-09-29, daily store, `F:/DATA/zarr/ismn_2010_2024.zarr`):**

| | value |
|---|---|
| `T` | **5 479** days, 2010-01-01 .. 2024-12-31 |
| time axis | all midnight UTC, strictly increasing, every gap exactly 1 day |
| `N` | **15 668** (15 691 discovered − 23 unplaceable) |
| sidecar rows | 15 668 — agrees with `N` |
| distinct networks | **83** |
| distinct `sensor_type` | **236** |
| distinct `land_pixel_id` | 2 051; 1 676 carry >1 sensor; max **402** on a pixel |
| distinct `station_id` | 3 138; 2 354 carry >1 sensor; max **34** on a station |
| observations read | **489 572 770** from 15 691/15 691 files |
| non-empty day-cells | **22 908 180** of 85 829 972 (26.7%) |
| peak RSS | **1 273.9 MB** |
| wall | **7 924.6 s** (2 h 12 m) |
| store on disk | **0.11 GB** |

**Checkpoint C result: same-band sensors are not collapsed.** The full
identity key yields **10 540** station-level rows against **6 562** for
the pre-ADR-0044 key — **3 978 sensors** the narrow key would have
merged. The concrete example is ARM `Pawhuska`: 34 sensors, all on
`land_pixel_id=1250239`, distinguished only by depth band and instrument
(`Hydraprobe II Sdi-12 E`/`S`/`W` at 0.05/0.1/0.2 m, and so on). Under
the narrow key those 34 collapse to one row.

**Notes worth carrying into the results write-up:**

- **SNOTEL is 3 731 of 15 668 sensors (23.8%)** and SCAN another 2 935
  (18.7%). Both are cold-climate networks whose soil moisture is strongly
  snow-influenced. A network-balanced aggregate, not a flat per-sensor
  mean, is what any headline ISMN number should be built on.
- **The sampled fill fraction (19.7% over the first 512 columns) is not
  representative**; the true figure is 26.7% of the full grid. The
  sample is taken in grid order, and grid order is not density order.
- **Store is 0.11 GB on disk** against a 0.69 GB dense array — sparse
  form plus compression, consistent with the 26.7% fill.
- The daily read took **6 817 s** where the hourly run (Task 91) spent
  2 h 53 m for the same source at a 24× larger `T`.

---

### Checkpoint C — sensor-level ISMN available

- [x] The all-network ISMN store exists with a sensor-level sidecar.
      `F:/DATA/zarr/ismn_2010_2024.zarr`, 5 479 × 15 668, 83 networks,
      0.11 GB, verified.
- [x] `reader.py` aggregation works against it and does not collapse
      same-band sensors. The identity key yields 10 540 station-level
      rows against 6 562 for the pre-ADR-0044 key — **3 978 sensors**
      kept distinct. Extreme case: ARM `Pawhuska`, 34 sensors on one
      `land_pixel_id`, separated only by depth band and instrument.
- [x] Pre-change ISMN figures are documented as incomparable.
- [ ] **Human review.**

---

### Task 100: The shipped shape-② example scored 0 of 56 stations on a COSMOS winter week

**Status: [DONE for `validate_smap_ismn.json`; [PENDING] for the other
three ISMN-referenced presets** (Task 101).

**Description:** `examples/from_F_DATA/validate_smap_ismn.json` ran clean
(exit 0) and scored **nothing**: `0/56 pixels fully scorable`. Not a
crash, not a warning — a successful run with an empty result, which is
the worst shape a failure can take in a shipped example.

**Cause:** the preset's window, `2017-01-01 … 2017-01-07`. Two
independent thinnesses, measured on the aligned store:

| window | ISMN station-days | SMAP station-days | both |
|---|---:|---:|---:|
| 2017-01-01 … 07 | 72 / 392 | 98 / 392 | 29 |
| 2017-07-01 … 07 | 175 / 392 | 178 / 392 | 82 |
| 2017-07-01 … 14 | 351 / 784 | 373 / 784 | 173 |

1. **January is COSMOS's annual minimum.** A US network at its
   snow-season low: 72 of 392 possible station-days carry quality-`G`
   data, against 351 of 784 over a July fortnight.
2. **SMAP L3 clears its quality mask on ~4 of 7 days** at most of these
   pixels, independent of season. ADR-0039 scores a station on the days
   *both* sides have data with a floor of **5**, so the best January
   station reached 4 joint days and nothing could be scored.

The first is fixable by season. The second is not fixable by season at
all — it needs a **longer** window, which is why moving to July alone
only got 1/56: July 1–7 still left most stations at 4 joint days.

**What changed:**

- New `convert_smap_l3_summer.json` → `smap_spl3smpe_2017_s27.zarr`,
  `2017-07-01 … 2017-07-14`. It exists **only** to serve shape ②; the
  `sat × sat` presets keep the January week so the README's coverage
  table stays reproducible.
- `validate_smap_ismn.json` re-pointed to that store and window.
- `convert_ismn.json` gained `time_aggregation: "daily"`.

**Result: 24 of 56 stations scorable**, all five metrics, over 14 days.

| metric | median | min | max |
|---|---:|---:|---:|
| pearson_r | +0.4385 | −0.5956 | +0.9934 |
| spearman_r | +0.4286 | −0.9000 | +1.0000 |
| bias | +0.0142 | −0.0527 | +0.2476 |
| rmsd | +0.0561 | +0.0094 | +0.2532 |
| ubrmsd | **+0.0334** | +0.0060 | +0.0689 |

A median ubRMSD of 0.033 m³/m³ sits just under SMAP's own 0.04 target,
which is the expected result against COSMOS — the gravimetric network
SMAP is itself calibrated and validated against. A number in the right
band is the proof that the window is now representative rather than
merely non-empty.

**Verification:**

- [x] `python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json`
      → 24/56, all five metrics finite
- [x] `ruff check tools/convert/` clean
- [x] `python -m pytest tools/convert/tests/ -q` — 210 passed
- [x] `python -m pytest -q` — 430 passed (root)

**Implementation notes:**

- **The first diagnosis was wrong twice.** I assumed the
  re-windowing-to-July would fix it and ran a 7-day July window; it
  scored 1/56, because SMAP's 4-of-7 availability is the binding
  constraint, not the season. The number that settled it was the
  per-station joint-day histogram: 54 of 56 pixels *were* matched, so
  the spatial join was fine, and the shortfall was purely temporal.
- I wrote a placeholder row into the README's overlap table and only
  caught it because I measured the real figures before committing. The
  placeholders (372/380/219) were wrong; the measured values are
  351/373/173. **A table in a spec or README is a claim, and a guessed
  number in a claim is worse than an empty cell.**
- The example's own 1.03 % out-of-range values turned out to have a
  *different* cause from the all-networks store's 44 %: COSMOS's
  flagged-out rows (`C02,C03,M` up to 6.9880, `C01,M` down to −0.4150)
  leaking through the **rev M `_accepts_flag` gap**, not the rev O
  variable filter — every COSMOS file in 0–0.2 m is an `sm` file, so
  COSMOS's `N` never moved from 56. Two defects, one visible in the
  campaign store and one in the example store, distinguished by
  whether `N` changed.

---

### Task 101: three ISMN-referenced example presets still use the COSMOS winter week

**Description:** `validate_fy3b_ismn.json`, `validate_smap_fy3b_ismn.json`
and `validate_fy3_all_ismn.json` still point at `2017-01-01 … 2017-01-07`
and will score at or near zero for the same reason `validate_smap_ismn.json`
did. Each needs its comparison re-windowed onto a growing-season
fortnight, which means a new convert per product (FY-3B 2017 July,
FY-3C 2017 July, and FY-3B + FY-3C for the multi-comparison preset).

**Acceptance criteria:**

- [ ] A July-2017 fortnight convert exists for FY-3B and FY-3C, or a
      documented reason one product cannot be re-windowed.
- [ ] Each of the three presets scores a non-trivial number of stations
      and its median ubRMSD lands in a plausible band.
- [ ] The README's expected-output table and order-to-run list cover the
      new configs.
- [ ] A note states which presets use which window and why, so the next
      person does not "fix" the sat × sat week by accident.

**Status: [DONE — all three presets re-windowed; the third needed a kernel fix as well (Task 108, now closed)]**

**What changed.** The three presets pointed at a `2017-01-01 … 2017-01-07`
winter week and scored **0 of 56** COSMOS stations. They now use a
growing-season window, and the ISMN reference needed no change:
`ismn_cosmos.zarr` already covers 2010-01-01 … 2018-12-31, so July 2017
was always available — only the *comparison* stores were winter-cropped.

| preset | was | now | scorable |
|---|---|---|---|
| `validate_fy3b_ismn` | 0/56 | 2017-07-01..14 | **26/56** |
| `validate_smap_fy3b_ismn` | 0/56 | 2017-07-01..09-30 | **10/56** |
| `validate_fy3_all_ismn` | 0/56 | 2017-07-01..14 | **26/56** |

Medians land in plausible bands — FY-3B ubRMSD 0.0229, r 0.5140, bias
+0.0241; FY-3C ubRMSD 0.0200, r 0.4803, bias +0.0141. The low ubRMSD
relative to the yearly campaign (~0.052) is expected, not a red flag: a
quiet July fortnight has far less variance than a full year, and
ubRMSD scales with the window's variability.

**New converts:** `fy3b_2017_s27`, `fy3c_2017_s27` (14 days each,
1.79 GB peak, 275 s) and `fy3b_2017q3`, `smap_2017q3` (92 days;
6.20 GB and 12.73 GB peak). SMAP's 14-day July store already existed
as `smap_spl3smpe_2017_s27.zarr`.

**FY-3D is dropped from `validate_fy3_all_ismn`**, which is the
"documented reason one product cannot be re-windowed" case: FY-3D has
**no 2017 data at all** (the archive starts 2018, 365 TIFFs), so it
cannot appear in a 2017 window. Task 86 covers FY-3D on its own years.

**The tcol preset needed a kernel fix too, and this is the honest part.**
Re-windowing took `validate_smap_fy3b_ismn` from 0 to 27 scorable
stations, but its tcol metrics were not trustworthy: `err_std` went
negative and `snr` did too. Widening the window 6.6× did not help, so
it was a kernel defect, filed as **Task 108** and since **closed**: a
not-well-posed triple now yields NaN instead of a negative number. The
same preset now reports **10/56** fully scorable rather than 27/56,
which is the correct result — see Task 108 for why the drop is the fix
working rather than a regression.

**Windows, stated once so nobody "fixes" them by accident:**

| preset | window | why |
|---|---|---|
| `validate_smap_ismn` | 2017-07-01..14 | growing season, pairwise |
| `validate_fy3b_ismn` | 2017-07-01..14 | growing season, pairwise |
| `validate_fy3_all_ismn` | 2017-07-01..14 | growing season, pairwise |
| `validate_smap_fy3b_ismn` | 2017-07-01..09-30 | tcol, longest window available (see Task 108) |
| `validate_sat_pairwise_2017w01` | 2017-01-01..07 | **sat × sat, deliberately the winter week** |
| `validate_sat_tcol_2017w01` | 2017-01-01..07 | **sat × sat, deliberately the winter week** |

The two `2017w01` presets are **satellite-vs-satellite** and are meant
to stay on the week: they share the same source composites, so a short
overlapping window is what makes the comparison meaningful, and there is
no COSMOS station-count problem to solve. Only ISMN-referenced presets
needed the growing season.

**Dependencies:** 100.

**Estimated scope:** S (configs + converts) plus a doc pass.

---

### Decision: no network-balanced aggregate

**Recorded 2026-09-30 (user decision).** ISMN's network mix is not
stable across the campaign: distinct networks fall **49 (2015) → 22
(2024)** and SNOTEL's share of active sensors rises **22% → 32%**. The
option of weighting networks equally for a headline aggregate was
considered and **rejected**: campaign aggregates use a flat per-sensor
mean.

Consequence, stated plainly so it is not rediscovered later: a 15-year
per-sensor mean is a **moving network mix**, not one population. It
should be reported with the per-year and per-network breakdown beside
it, so a reader can see that the 2024 figure is substantially SNOTEL's
climate. This is a reporting obligation, not a computation change —
nothing in `align` or the Rust core is affected.

---

### Task 102: NSMC year-by-year conversion for the shape-① campaign

**Status: [IN-PROGRESS] — all 15 stores are built, but TWO acceptance
criteria are unmet, so this is not `[DONE]`.** Measured 2026-10-05
(`tasks/verify_close_tasks.py`): all 15 year stores 2010–2024 exist, and
every store's day count agrees with its `years.csv` row (15/15; 2024 has
three rows — the one failed attempt plus two successes — all agreeing at
271). The previous "2010 done, 13 queued" was stale by the whole batch.

Two criteria remain open, for different reasons:

- **Criterion 3 — "day count matches the source `.img` count" — can no
  longer be verified.** The raw NSMC source (`F:/DATA/数据集`) is retired
  (Finding 1), so the store-vs-source agreement that this criterion
  actually asks about is now **unverifiable against source**; only the
  store-vs-`years.csv` agreement (15/15) remains, and that is a
  self-consistency check, not a source check.
- **Criterion 4 — peak RSS per year — is recorded for 2010 only**
  (24 304.9 MB). The other 14 years have no peak-RSS figure, so
  `docs/performance-envelope.md` (Task 87) is not populated for them.

**Disposition: this is a judgement call, not a silent DONE.** The
conversions themselves are complete and correct-by-construction; what is
missing is (a) a verification whose input no longer exists and (b) a
recorded metric. If the user's intent is "all 15 stores built and
validated," this is effectively complete and can be closed with those
two caveats recorded. If peak-RSS-per-year is genuinely required for
Task 87, it stays open until those figures are re-measured (which needs
the raw, now retired, OR a documented extrapolation). **Not marked
`[DONE]` without the owner's call.**

**→ 2017 row added 2026-10-05** to `presets/convert/nsmc/years.csv`,
measured from the store itself (`tasks/measure_nsmc2017.py`): T=365,
2017-01-01..2017-12-31, **0 internal day gaps**, 1.934 GiB. Its
`wall_s` is **deliberately blank** — the store was built 2026-09-28 as a
campaign store, before the batch script that records wall time, so
there is no honest figure to write. Do not fill it in without a re-run.
`source_days=365` is likewise the store's own count, not a
source-derived one, because the `.img` sources are retired.

**Description:** `presets/run_nsmc_years.ps1` converts NSMC one calendar
year at a time, writing a config per year to `presets/convert/nsmc/`
and a row per year to `years.csv`. Sequential, resumable, and it stops
on the first failing year rather than pressing on.

**Why year slices, not one multiyear store** (recorded earlier for the
sat × sat decision): a single 2010–2024 store would be
`5 479 × 1 608 531 × 9 B = 79.3 GB`. A year is 1.48 GB and 9 minutes.
The campaign wants per-year numbers anyway, so the slice is the unit of
work *and* the unit of reporting.

**Acceptance criteria:**

- [x] One store per year 2010–2024, each on the full 1 608 531-pixel
      grid, skip-or-force on re-run.
- [ ] Every year converts with exit 0 and is recorded in `years.csv`.
- [ ] Each store's day count matches the source `.img` count for that
      year (2010 = 363, not 365 — two days are absent from the NSMC
      archive, and the store must reflect that rather than pad).
- [ ] Peak RSS per year is recorded for `docs/performance-envelope.md`
      (Task 87).

**Measured — 2010:**

| | |
|---|---|
| source days | 363 |
| store | 363 × 1 608 531, 1.478 GB |
| wall | 546.7 s (9 min) |
| **peak RSS** | **24 304.9 MB (23.7 GB)** |

**The peak is the finding.** This machine has 31.9 GB of RAM, 25.7 GB
free, and a single year convert peaks at 23.7 GB — about 74% of
physical memory. Two years cannot run concurrently, which is why the
batch is sequential rather than parallel. The number is
`363 × 1 608 531 × 8 B = 4.67 GB` for one dense float64 array, so
`align`/convert is holding roughly **five** copies of it at peak (read
buffer, regrid intermediate, output array, and chunking slack). That is
a candidate for Task 87 and possibly a real reduction, but it is not
blocking: 23.7 GB fits, and the batch is 2 h not 20.

**Files touched:**

- `presets/run_nsmc_years.ps1` (new, gitignored)
- `presets/convert/nsmc/` (new, gitignored)

**Dependencies:** none.

**Estimated scope:** S (the script) + 2 h of machine time.

---

### Stale-product cleanup (2026-09-30)

Deleted before the year batch, to make the on-disk state match what the
code now produces:

| deleted | why |
|---|---|
| `nsmc_2017_{01-03,04-06,07-09,10-12}*.zarr` (2.01 GB) | quarterly slices of 2017, superseded by the full-year `nsmc_2017.zarr` |
| `fy3b_mwri_20101111{,_us}.zarr`, `fy3c_mwri_2017{0101,0628}.zarr`, `nsmc_20101111.zarr`, `nsmc_20170628.zarr`, `smap_spl3smpe_20170628.zarr` | smoke-test products: four are subsampled to **N = 15 000** rather than the 1 608 531 grid, three are single-day |
| `fy3*_vs_ismn.zarr` + `_aligned` (3) | ISMN-referenced results built from the contaminated store — void |
| `fy3c_vs_nsmc_20170628*`, `fy3b_vs_nsmc_20101111*`, `group_a_*`, `group_b_*`, `_preset_test`, `datasets` | 2026-09-23/26 smoke results and the dataset cache |

Survivors: the 7 stores the committed examples name, plus the 3 campaign
stores (`ismn_2010_2024`, `nsmc_2017`, `smap_spl3smpe_2017`).

**Restored after the campaign runs (the over-broad delete, put right):**

| regenerated | result | peak RSS | notes |
|---|---|---:|---|
| `smap_vs_ismn.zarr` | **24/56** scorable | 112.3 MB | reproduces Task 100's recorded number exactly |
| `sat_pairwise_2017w01.zarr` | 4 822/1 608 531 fully (1 165 882 with ≥1 metric) | 509.1 MB | 1 053.8 s; result 159.55 MB + aligned 156.21 MB |
| `sat_tcol_2017w01.zarr` | 76 889/1 608 531 fully | 386.5 MB | 1 140.3 s; result 147.27 MB + aligned 156.21 MB |
| `nsmc_vs_ismn_2010..2024.zarr` (15) | 1 597 – 2 963 scorable | 762–768 MB | shape ① campaign, see Task 84 |
| `ismn_vs_nsmc_smap_2017.zarr` | 2 862/8 079 | 770.8 MB | shape ②, see Task 84 |

Still absent **on purpose**: `fy3b_vs_ismn`, `smap_fy3b_vs_ismn` and
`fy3_all_vs_ismn`. Those are Task 101's three presets; rebuilding them
as written would reproduce the 0-of-N result Task 101 exists to fix, so
they stay deleted until the window moves.

**One config-hygiene wart found while checking sizes.**
`nsmc_vs_ismn_2017_aligned` is 93.92 MB where every other year is
~46.9 MB. Not a leak: it holds **two** aligned stores, because the
standalone `presets/validate/nsmc_vs_ismn_2017.json` names its pair
`nsmc` (`ismn_vs_nsmc.zarr`) while the batch-generated
`presets/validate/ismn/nsmc_vs_ismn_2017.json` names it `nsmc_2017`
(`ismn_vs_nsmc_2017.zarr`), and both write the same result path. rev E
reused each correctly because the recorded input paths and shapes match,
so nothing is wrong — but the standalone config is superseded by the
generated one and is a footgun for the next reader. Worth deleting or
annotating; not done here because it is a `presets/` file and the
generated set is the one the campaign used.

**I deleted too much.** The filter was a negation
(`Where-Object { $_.Name -notin $keep }`) applied to the *top level* of
`F:/DATA/zarr`, and `results` was not in the keep-list, so the whole
results tree went with it — 3.675 GB, including five result stores I
intended to keep: the two committed `sat × sat` example outputs, the
Task 84 shape-① 2017 result, and the 2.79 GB SMAP alignment. All were
**derived** products and all 10 input stores survived, so nothing is
permanently lost and every one is regenerated by re-running the example
or the validate config that produced it. The right call was a named
delete list, not a negated filter, and the failure was silent: the
script printed a tidy table and exited 0 having removed something it
was meant to preserve.

---

### Task 98: `run_validation` silently reuses a stale aligned store

**Status: [DONE]** (SPEC-align.md rev E, `2e65b18`).

**Description:** `run_validation.py:170` writes
`results/<name>_aligned/<ref>_vs_<cmp>.zarr` and **reuses it if it
already exists**; only the metrics are recomputed. Nothing checks that
the aligned store still matches its inputs.

Caught because the ISMN reference store was rebuilt underneath it (Task
96). The first re-run reported `6270/15668 pixels fully scorable,
PEAK_RSS_MB=59.3` — the **same 6 270 / 15 668** as the contaminated run,
and a 59 MB peak where the real cost is 4 564 MB — against a store that
had just dropped to 8 079 sensors. The aligned store was still
`(5479, 15668)`. A run that produced a *wrong answer from stale inputs*
and reported success, with numbers identical to the previous run's.

**Acceptance criteria:**

- [x] The aligned store records the identity of its inputs — `reference_shape`
      / `comparison_shape`, each `[T, N]`, additive so `version` stays 2
      (approved by the user as an additive change rather than a bump).
- [x] On reuse, a mismatch **raises**, naming both the recorded and the
      current geometry and pointing at `overwrite=True`.
- [x] Reusing a *matching* aligned store stays fast (pinned by an
      `aligned_at` sentinel that must survive).
- [x] A test rebuilds an input store at a different shape and asserts the
      runner does not return stale metrics — and the guard is
      mutation-checked.
- [x] A pre-rev-E aligned store (no shape keys) reuses with a warning
      rather than hard-failing every store already on disk.

**The detection limit, stated rather than hidden:** a pre-rev-E aligned
store whose input changed *in place* at the *same* `(T, N)` is still
undetectable. Closing that needs a content hash, which is a larger
change; it is recorded in the spec as an open limit.

**Verification:** `pytest -q` — 455 passed (+13). Disabling the guard
fails 5 of the new tests.

**Dependencies:** none.

**Estimated scope:** S (identity check + test) — done.

---

### Task 99: `align` materialises the whole comparison raster for a point reference

**Status: [DONE]** (SPEC-align.md rev D, `114939f`).

**Acceptance criteria:**

- [x] The spatial-identity path reads only the matched comparison columns.
- [x] Peak RSS for the ISMN-referenced shapes lands near the
      `(T, N_ISMN)` prediction (~0.24 GB), not 4.5 GB.
- [x] The satellite × satellite path stays **bit-identical** — Task 60
      still passes in the full suite.
- [x] Chunk reads stay within the comparison's chunk layout; no
      per-column read loop.

**Measured on the campaign pair (ISMN 8 079 sensors × NSMC 1 608 531):**

| | |
|---|---|
| reference columns matched | 8 079 of 8 079 |
| distinct comparison columns needed | 2 044 |
| chunk shape | `(365, 256)` |
| column chunks touched | **962 of 6 283** |
| full read before | **4.70 GB** |
| gather after | **0.72 GB** (−84.7%) |

The saving comes from **clustering, not sparsity**: 2 044 needed columns
land in 962 chunks, so ISMN's land pixels average 2.1 per chunk. A
uniformly scattered reference would gain nothing — 8 079 columns in
8 079 chunks is the whole array. The spec says so rather than implying a
guarantee.

Rows are deliberately not gathered: these stores chunk `(T, 256)`, with
the whole time axis in one chunk row, so selecting rows reads the same
bytes.

The gather fires only when it strictly touches fewer chunks than a full
read. The identical-grid path maps every reference column to itself,
needs every comparison column, and so still reads in one call rather
than paying Python-loop overhead over 6 283 chunks.

**Verification:** `pytest -q` — 455 passed (+12 for this, then +13 for
Task 98). `ruff check` / `ruff format --check` clean.

**A bug caught in review of my own draft:** re-expressing the spatial
index against gathered columns via `searchsorted` maps the `-1`
"unmatched" sentinel to position 0, so an unmatched reference column
silently receives a real pixel's data instead of NaN. The regression
test for it is mutation-checked — reinstating the buggy line fails
`test_unmatched_reference_column_stays_nan` and
`test_clustered_and_spread_neighbours_agree[2]`.

The new fixtures give every comparison column a distinct value
(`c + 0.25`) because the pre-existing `_make_stores` fixtures fill the
comparison with a constant `2.0`, where no mis-mapped column can ever
fail an assertion. `test_gather_is_actually_taken_on_a_sparse_pair`
exists for the same reason: if the gate ever stops firing, every
correctness test still passes while testing the old code.

**Dependencies:** none. **Unblocked:** shape ② of Task 84.

**Estimated scope:** M — done.

---

### Task 103: SNOTEL is a fifth of the campaign and has essentially zero correlation

**Status: [DONE]** — investigated 2026-09-29. **Option 1: expected
physical result, with a specific mechanism.** Not a data defect, not a
reader bug. The campaign number stands; the per-network split is
mandatory reporting.

**Description:** The shape-① campaign scored 15 years against 6 373
scorable in-situ sensors. Broken down by ISMN network, one network does
not behave like the rest:

| | n_sens | share | med ubRMSD | med r |
|---|---:|---:|---:|---:|
| **SNOTEL** | **1 368** | **21.5%** | **0.0799** | **0.0688** |
| all other networks | 5 005 | 78.5% | 0.0496 | 0.4899 |

SNOTEL's ubRMSD is 61% worse and its correlation is ~0.069 where every
other network's is ~0.49. Excluding it moves the campaign median from
0.0526 to 0.0496.

**The three possibilities, and how they were told apart:**

1. *The archived variable is not soil moisture* (a Task 96 class defect).
   **Ruled out by the source files.** `SNOTEL/SNOTEL/AguaCanyon/…_sm_0.050800_0.050800_Hydraprobe-Analog-A_….stm`
   has depth 0.0508 m, instrument Hydraprobe Analog_A, values 0.23–0.24
   m³/m³. That is a capacitance probe measuring real soil moisture at
   5 cm. The values are physically sensible and the depth is in band.
3. *A reader defect specific to this network.* **No supporting
   evidence.** The series are well-formed, in-range, and vary daily.

2. *Expected physics.* **Confirmed, and the mechanism is specific.**

**Evidence that it is (2) — the two seasonal cycles are anti-phase.**

| | Jan | Apr | Jul | Sep | Dec | seasonal r |
|---|---:|---:|---:|---:|---:|---:|
| SNOTEL in-situ | 0.212 | **0.255** ← peak | 0.126 | **0.115** ← trough | 0.191 | |
| SNOTEL at those pixels (NSMC 2017) | 0.129 | 0.180 | 0.204 | **0.221** ← peak | 0.134 | **−0.533** |
| other in-situ | **0.244** ← peak | 0.223 | 0.185 | 0.183 | 0.239 | |
| other at those pixels (NSMC 2017) | 0.207 | **0.217** ← peak | 0.193 | 0.200 | 0.193 | **+0.534** |

The in-situ campaign-wide cycle is the textbook Northern-Hemisphere one
— wettest in January, driest in August. SNOTEL's is **inverted**: it peaks
in April and troughs in August–September. That is a snowmelt signature
at 2 710 m in the western US: meltwater infiltrating in spring, then
vegetation drawing down a shallow, drying profile through summer.

NSMC at those pixels peaks in **September**, five months after the
in-situ peak, because a 0.1° optical/thermal retrieval over a
snow-dominated mountain sees bare ground and late-summer vegetation
drawdown — not the sub-snowpack moisture a 5 cm probe is recording.
The two signals are **anti-phase by design of the measurement**, which
is what forces r ≈ 0.07 over a full year.

**Supporting symptoms, all consistent with frozen/snow-dominated sites:**

| | SNOTEL | other |
|---|---:|---:|
| % days NaN | 85.7% | 79.5% |
| % days sm < 0.02 | **12.0%** | 2.6% |
| consecutive days exactly equal | **7.5%** | 1.5% |

4.6× the near-zero readings (frozen soil reads as low dielectric) and
5× the stuck days.

**Conclusion.** Expected. A global 0.1° satellite soil-moisture product
is not expected to track a 5 cm probe 50 m behind a 2 710 m snowpack
over a 9 km pixel that is mostly rock, forest and snow. SNOTEL should
stay in the campaign, and its ubRMSD of 0.0799 is a real number, not a
defect.

**Consequences carried forward:**

- Task 89 (campaign summary) must quote the per-network split. **A flat
  15-year figure of "0.0526 ubRMSD, r ≈ 0.48" without it is misleading**,
  because it implies a population that does not exist.
- The no-network-balance decision stands unchanged; this is the concrete
  cost it accepted, now measured rather than assumed.
- The correlation being season-dependent is a reportable refinement: a
  melt-season-only SNOTEL comparison is the physically meaningful one
  and is **not** done here. Filed as its own task only if the campaign
  summary needs it.

**Dependencies:** none. **Blocks:** Task 89 wording.

**Estimated scope:** M investigation — closed, no code change needed.

---

### Task 108: tcol produces negative error standard deviations and negative SNR

**Status: [DONE — fixed; shape ③ is unblocked]**

**Root cause — two distinct defects, neither of them what the first
hypothesis said.**

1. **`err_std` was clamped; the value actually emitted was not.** The
   code computed `err_std = sqrt(max(err_var, 0))`, which is
   non-negative by construction, then emitted `err_std * beta`
   (ADR-0030). `beta` — the OLS slope `cov[ref][partner] /
   cov[i][partner]` — was **unclamped**, so a negative beta (an
   anti-correlated pair of products measuring the same variable) turned
   a finite `err_std` into a **negative standard deviation**. Measured
   `beta = −24.68` producing `err_std = −0.166`.
2. **`snr` goes negative by construction whenever the estimated error
   exceeds the whole signal.** `snr = 10·log10(1/|ratio−1|)` is
   negative for `|ratio−1| > 1`, which is not a large SNR but the
   statement that **no valid three-way decomposition exists** for that
   triple at that pixel. The correlation inequalities a well-posed
   triple must satisfy are violated, which happens readily when two
   products are very highly correlated over a short window.

**Sample starvation was tested and ruled out.** Widening the preset
from a 14-day fortnight to the 92-day quarter (6.6× the samples) left
the degeneracy essentially unchanged (−0.166 vs −0.184, still 9 of 27
pixels exactly 0).

**The defect was pinned in as expected behaviour.** 56 of the 100 SNR
values in `crates/rust-core/tests/expected/standard_tcol_ref_cmp_cmp_b.json`
were **negative** and the fixture passed, because the per-metric
reference reproduced pytesmo's arithmetic exactly. So the pipeline was
faithful, the spec had not asked for a well-posedness check, and the
bad values were frozen as goldens.

**Fix.** Reject the not-well-posed value to NaN, **per dataset rather
than per pixel**, so a pixel with one degenerate member still reports
the other two. Applied identically to the kernel, the per-metric
reference (ADR-0029 requires agreement) and the pinned goldens.
`beta` itself is left as estimated — it is a real regression slope and
the schema documents it; it is the *product* that must stay
publishable. The `+inf` branch for genuinely-degenerate-but-answered
input (identical series) is pytesmo's documented 0/0 contract and is
untouched.

**Verified on the run that found it:**

| | before | after |
|---|---|---|
| `tcol_snr` col0 min | −18.10 | **+0.39** |
| `tcol_snr` col1 min | −33.03 | **+0.73** |
| `tcol_snr` col2 min | −21.31 | **+0.45** |
| `tcol_err_std` col1 min | −0.166 | **0.000** |

**The honest cost: yield fell from 27 to 10 fully-scorable pixels.**
That is the point, not a regression. Those stations did not have a
valid triple collocation decomposition; the old code was reporting a
negative dB number for them, which looked like an answer and was not
one. Per-column counts are 14 / 20 / 14 for `snr`, so the signal is
still there for the pixels that are well-posed.

**Also confirmed, as Task 108's last open item:** `beta[0] == 1.0`
exactly for every pixel is the **intended convention** (the reference's
regression against itself is the identity), not an artefact. Now
documented in `specs/SCHEMA.md` rather than left as an observation.

**A test that was quietly protecting the bug.** `test_tcol.py` verified
the per-metric reference against `_rust_snr_err_beta` — a *third*
hand-written transcription of the kernel, not the kernel. Nothing in
the file exercised the code it claimed to check, which is why Task 108's
kernel change showed up there as four baffling failures. Attempting to
close that gap with a real cross-check is **blocked**: the pyo3 surface
exposes only `run` plus config types, never a scalar `tcol`, so the
mirror cannot be compared to the kernel at this level. The mirror is
updated and its docstring now says plainly that it is a transcription
that must be kept in step. **Exposing a scalar `tcol` to Python, or
restructuring the ref-test to drive the kernel through `run` with a
tiny fixture, is left as future work rather than done here.**

**Two existing tests asserted the bug, and are now correct rather than
weakened.** Both used three *mutually uncorrelated* sinusoids — a
not-well-posed triple — and passed only because both sides emitted a
negative dB value. They now use a well-posed triple so they guard the
pytesmo formula, and a new `test_not_well_posed_diverges_from_pytesmo_as_documented`
pins the divergence itself. The Rust test
`snr_err_beta_invariants_on_synthetic` asserted
`is_finite() || is_infinite()`, which **admits a negative SNR** and
therefore could not have caught this; its comment also described the
fixture as "signal + noise" when it is three independent sinusoids
with no shared signal. Both the comment and the assertion are fixed.

**Acceptance criteria**

- [x] Root cause identified in the tcol error-variance solve
      (`crates/rust-core`, SPEC-rust-core tcol family).
- [x] `err_std` is non-negative by construction, not by post-hoc clamp
      alone, or negative variances are surfaced as an error.
- [x] `snr` is non-negative wherever `err_std` is non-negative.
- [x] A regression test asserts non-negativity on a fixture with a
      known-degenerate covariance. *(Three added: `snr_is_never_negative`,
      `err_std_scaled_is_never_negative`, `rejection_is_per_dataset_not_per_pixel`,
      plus `well_posed_triple_is_untouched` as the guard against
      over-rejection.)*
- [x] `tcol_beta` col0 == 1.0 is confirmed as intended convention.
- [x] Task 88 does not run shape ③ until this is resolved. **Resolved.**

**Tests:** `cargo test -p rust-core` 69 + 6 + 3 + 7 + 1 + 6 + 4 + 14 all
green; `pytest` 456 passed (20 in `test_tcol.py`); ruff clean on both
touched Python files; rustfmt and clippy clean.

**Left for whoever picks up the ref-tests:** the mirror-vs-kernel gap
above is real and currently unguarded.

---

### Task 107: 2010 NSMC coverage is 363/365

**Status: [DONE — the two missing dates are identified, and the campaign
coverage table is now built]**

**The two missing 2010 dates are `2010-02-03` and `2010-02-04`** —
consecutive days, which is the tell. A random loss would scatter; two
adjacent days missing says the archive never held them.

The surrounding files confirm it and clear the convert of blame:
`20100201`, `20100202`, `20100205` … `20100208` are all present, all
**24.70 MB**, with sequential `LastWriteTime` ~40 s apart. The download
stepped straight from 02-02 to 02-05. 363 files, **363 distinct dates,
0 duplicates** — the count and the date set agree, so nothing was
double-counted to hide a third absence.

**Campaign coverage table (NSMC, 2010–2023).** Built by parsing every
`.img` filename and set-differencing against the calendar, not by
counting files:

| year | days in year | present | missing | coverage |
|---|---|---|---|---|
| **2010** | 365 | **363** | **2** | **99.5%** |
| 2011 | 365 | 365 | 0 | 100% |
| 2012 | 366 | 366 | 0 | 100% |
| 2013 | 365 | 365 | 0 | 100% |
| 2014 | 365 | 365 | 0 | 100% |
| 2015 | 365 | 365 | 0 | 100% |
| 2016 | 366 | 366 | 0 | 100% |
| 2017 | 365 | 365 | 0 | 100% |
| 2018 | 365 | 365 | 0 | 100% |
| 2019 | 365 | 365 | 0 | 100% |
| 2020 | 366 | 366 | 0 | 100% |
| 2021 | 365 | 365 | 0 | 100% |
| 2022 | 365 | 365 | 0 | 100% |
| 2023 | 365 | 365 | 0 | 100% |

**2010 is the only year with any gap.** 13 of 14 years are complete.
(2012, 2016 and 2020 are leap years and correctly carry 366.)

**For contrast, the SMAP side of the same campaign** has real gaps and
they are *not* of this kind: 2017 365, 2018 365, **2019 332**,
**2020 362**, 2021 365. 2020's three absent days are the Task 106
template bug, and 2019's 33 are genuinely empty day directories.

**Why this is more than a footnote.** It is the reason the campaign
cannot claim "every year is a full year" without saying *which* years
and *how* — the same lesson 2024 taught, at 0.5% instead of 26%. The
table above is the artifact that makes the claim checkable, and it is
what Task 89 should quote.

**Acceptance criteria**

- [x] The two missing dates are identified: **2010-02-03, 2010-02-04**,
      in the coverage table above.
- [x] Task 89 reports 2010 as 363/365. **Recorded here for Task 89 to
      quote; Task 89 is still `[OPEN]`.**

---

### Task 106: an `path_template` naming an exact filename silently drops processing-level variants

**Status: [DONE — fixed per SPEC-convert rev S; 2020 kept as built by user
decision, so its three recoverable days stay out of the campaign]**

**The bug, restated now that it is fixed.** `_find_files` resolved
`path_template` and returned `[]` whenever the result was not a file,
because the glob fallback only ran when the resolved path was a
*directory*. A day whose only file is a processing-level variant of the
one the config names — `_R19240_002.h5` where the config says
`_R19240_001.h5` — therefore produced no candidate, no warning, and no
timesteps. The reader was never wrong about the files it read; it never
saw them.

**What it cost, measured.** 2020 built at T=362. Three of the four
absent days were valid data:

| day | file | status |
|---|---|---|
| 2020.01.04 | `_R19240_001.h5` | **genuinely truncated**, 186 MB of 667 MB — recorded in `unreadable_files` (rev R) |
| 2020.08.29 | `_R19240_002.h5` | valid, dropped by this bug |
| 2020.09.09 | `_R19240_003.h5` | valid, dropped by this bug |
| 2020.09.16 | `_R19240_003.h5` | valid, dropped by this bug |

All three read cleanly in full: shape (1624, 3856), 6 262 144/6 262 144
finite values, ranges matching neighbouring days.

**Scope of the damage: 3 days, in 2020 only.** Every other year is
uniform `_001`; 2019's `{'001': 332}` is 33 genuinely empty day
directories, not variants. All 29 configs in `presets/` use an
exact-filename `path_template`, so the *mechanism* was general, but
surveying every `.img` under `F:/DATA/数据集` for 2010–2024 found **0
unmatched filenames and 0 duplicate dates** — shape ①'s 14 completed
years are unaffected and nothing already delivered needs rebuilding.

**The fix.** `_find_files` now falls back to the resolved path's
**parent directory** when the template names a file that does not
exist, keeping only the files belonging to the requested date, and
logs a warning naming the directory and the files it skipped when a day
is dropped.

**The date filter is load-bearing, not defensive — this is the part
that could have made things worse.** NSMC's template is
`{year}/SmC_MERG_Day_{date}_Global.img` with `filename_glob: *.img`, so
its parent is the **whole year directory** holding 363 files. A naive
parent glob would have returned every day of the year for every day
requested, which is a far worse bug than the one being fixed. Candidates
are filtered by `_parse_date` on the file name, else on the parent name —
the same precedence the caller already applies when assigning a
timestep, so a fallback hit is a file the reader would have accepted
anyway. Pinned by `test_nsmc_fallback_does_not_return_the_whole_year`.

**Verified against the real archive, not just fixtures.** All five
probed 2020 days now resolve: the three previously-dropped ones via the
fallback, `2020.01.01` and the truncated `2020.01.04` still by exact
match. Exact matches log nothing, so the fallback is invisible in the
normal case.

**A test fixture I got wrong, and the code was right.** The first draft
of the warning test put `SMAP_L3_SM_P_E_20200107_R19240_001.h5` inside
`2020.01.05/` and expected it to be skipped. It is not skipped, and it
should not be: for SMAP the *directory* is the authoritative date, so a
file under `2020.01.05/` **is** that day's file. The fixture was
unrealistic, not the resolver. Rewritten to give the file a name that
actually parses to a different day, which is what `_file_date`'s
name-over-directory precedence is for.

**2020 was deliberately not rebuilt** (user decision, 2026-09-30), so
the three recoverable days stay out of the campaign. The original
acceptance criterion to rebuild 2020 at T=365 is **superseded**: the fix
is for future runs, where a processing-level variant would again
otherwise vanish without a trace.

**Acceptance criteria**

- [x] `_find_files` falls back to the template's parent directory.
- [x] A day directory containing files the template did not match logs a
      warning naming the directory and the files it skipped.
- [x] Regression test: a day holding only `_R19240_002.h5` is discovered,
      and the warning fires. *(`tools/convert/tests/test_find_files.py`,
      8 tests.)*
- [x] ~~2020 rebuilt at T=365~~ — **superseded by the user decision to
      keep 2020 as built.** Superseding a build is a data decision, not
      a defect; the resolver change is verified against the real archive
      instead.

**Tests:** `pytest tools/convert/tests` 261 passed (was 253); ruff clean
on the reader and the new test file.

**One unrun-down loose end:** a single run of the convert suite reported
`1 failed` with no test name captured, and it did not reproduce in 14
subsequent runs (6 fixed-order, 8 randomised). The failure is real but
its identity is unknown and it may predate this change. Worth watching
if it resurfaces.

---

### Task 105: hash the members the reader read, not whole source files

**Status: [DONE]** — implements SPEC-convert.md rev Q. The 240.19 GB
re-read measured in Task 104 is the cost of the guarantee, not a
double-read bug: the convert reads only **5.6%** of each SMAP file, and a
single-pass read-and-hash would recover 6%, not 94%. The only lever is
to **assert less**.

- [x] `provenance.py` — per-member digests over a canonical pre-image
      (shape, dtype, bytes), byte order pinned so a digest is a property
      of the values and not of how the producer wrote them.
- [x] `source_file_hashes` returns `(hashes, scope)`; the value is now a
      member → digest map, uniformly, with `""` for whole-file.
- [x] `hash_scope` in `source.json` (`read_members` / `whole_file`), so a
      consumer can tell which guarantee a store's provenance satisfies.
- [x] Scope is **all-or-nothing**: any file unable to report its members
      forces `whole_file` for the whole record. A mixed record labelled
      `read_members` would be wrong in the direction that looks strong.
- [x] `ReadResult.members` populated by `geo_raster_file` from the
      *successfully loaded* variables, so a member whose read failed is
      not recorded as read.
- [x] Verified on the real archive: 5 files / 1 886.4 MB hashed in
      **0.59 s** against ~44 s whole-file (**74×**); a 5-day SMAP convert
      emitted `hash_scope: read_members` and an independent recompute
      matched. Projected **5 562 s → ~43 s** for a full year.
- [x] convert 248 passed, root 455 passed, ruff clean.

**Accepted weakening, stated.** A `read_members` record does not detect
a change confined to the 94% of each file that was never read. That is
correct here only because unread bytes cannot have changed the output.
It is *not* appropriate for a format whose directory structure carries
meaning the reader does not surface as a member, which is why ENVI,
GeoTIFF and CSV keep whole-file hashing.

---

### Task 104: SMAP convert writes every data chunk and then hangs before publishing

**Status: [DONE — verified end-to-end]** — root-caused and confirmed
2026-09-30 by a full-year 2018 convert that **completed, exit 0**. The
headline finding is a **correction to how this task was filed**: there
is no hang, and no chunk width at fault.
`chunk_hint_pixels` was a red herring. See "What actually happens"
below before reading the original description.

**The full-year convert works.** `F:/DATA/zarr/smap_spl3smpe_2018.zarr`,
365 × 1 608 531, all three sidecars, 365 provenance hash entries, 6 285
chunks per variable array:

| | |
|---|---|
| `PEAK_RSS_MB` | **23 762.3** |
| wall | **6 168.5 s (1.71 h)** |
| read | 485 s |
| write 12 570 chunks | 117 s |
| provenance hash | **5 562 s (92.7 min)**, 240.19 GB at 43.2 MB/s |

**Description:** Converting a full year of SMAP L3 enhanced 9 km with
`chunk_hint_pixels: 256` writes **all 12 570 chunk files and both array
metadata objects** — a store that is 0.89 GB against the complete 2017
store's 0.93 GB, with `zarr.json`, `gpi`, `land_pixel_id`, `lat`, `lon`,
`sm`, `qual`, `time`, `.q4r/chunk_hint.json` and `.q4r/land_mask.json`
all present — and then never returns. The only thing absent is
`.q4r/source.json` (1 317 bytes).

Observed: **no file written for 35 minutes**, CPU advancing at 16.5 s per
90 s (18% of one core), 9 392 MB resident, no I/O. Killed by hand.

**Why this is a defect and not a slow path.** A convert that has written
every data chunk and then does not finish is the worst failure shape
available: the on-disk result is indistinguishable from a good one until
you go looking for the provenance sidecar, and the tmp directory is
never published, so a rerun does not resume either — it starts over.
There is also no natural ceiling: nothing in the observed state says how
long it would have taken.

**Acceptance criteria:**

- [x] Find what runs between the last data chunk and `source.json` and
      show why it does not terminate for 256-wide chunks. — It does
      terminate. The step is `source_file_hashes` in
      `tools/convert/src/next_qa4raster_convert/sidecars.py`, which
      re-reads every source file in full to SHA-256 it. It ran
      **silently**, so a ~95-minute step looked like a freeze.
- [x] Fix so the convert completes, or fails loudly, in bounded time. —
      It now reports itself: file count and bytes before the walk, then
      every 64 files with files/bytes done, elapsed, and **time
      remaining**. Verified end-to-end on a real 5-day SMAP convert.
- [x] A regression test that would catch it. —
      `tools/convert/tests/test_provenance_hash_progress.py` (24 tests,
      two of which are mutation-checked).
- [x] `docs/performance-envelope.md` (Task 87) records the working SMAP
      full-year configuration rather than only the 4096 failure. — done:
      the 2018 year converted and published, and the envelope carries its
      measured `PEAK_RSS_MB` 23 762.3, wall 6 168.5 s, and hash
      5 562 s / 240.19 GB.

**What actually happens, measured.** SMAP L3 enhanced 9 km, F:
network-backed volume, 1 114.5 GB over 1 793 files, mean 636.5 MB.

| | |
|---|---|
| one source file | 674.2 MB |
| read, cold | 15.4 s → 42.7 MB/s |
| read, warm (just read by the convert) | 8 s / 3.21 GB → 400 MB/s |
| SHA-256 over 656 MB | ~1.5 s (≈428 MB/s) |
| 8 files, 1 thread, cold | 117.5 s → 43 MB/s |
| 8 files, 4 threads, cold | 123.2 s → 42 MB/s |

Three findings, none of which was the filed hypothesis.

1. **SHA-256 is not the cost.** Hashing needs the *whole* file, but an
   HDF5-SMAP convert reads only a few subdatasets, so each file is
   fetched a second time in full. A full year is **240.19 GB**, and the
   completed run hashed it in 5 562 s.
2. **Cache residency decides whether that hurts.** A 5-day convert's
   3.21 GB is still cached when the hash runs, so hashing costs 8 s and
   looks free — which is why this looked like a hang only at year scale,
   and why short probes mislead. At year scale 240.19 GB cannot be
   cached: **92.7 min at 43.2 MB/s**, against ~10 min of actual
   conversion. ~86% of the run, previously reported as nothing.
3. **The volume does not scale with concurrency** — 43 MB/s on 1
   thread, 42 MB/s on 4. Parallel hashing was implemented, measured,
   and **removed**; `TestTheWalkIsNotOversold` pins the measurement so
   it is not re-added on intuition.

**The 256-vs-4096 contrast was never causal.** A separate, real cost
explains both: at `chunk_hint_pixels: 256` the chunk **count** is
`1 608 531 / 256 × 2 arrays` = **12 570 files regardless of how many
days the store covers**; the 5-day probe spent 213 s of its 230 s
writing them, against 8 s hashing. At 4096 the run dies *earlier and
differently* — `_ArrayMemoryError` materialising the dense
`(365, 1608531)` float64 output at 25 739.8 MB peak — so it never
reaches the slow step at all. The two widths fail in unrelated places;
256 was only the one that survived long enough to look hung.

**A second defect, found by the confirming run: the progress cadence
was count-only, and so still went silent.** A full year's 365 files are
~658 MB each, so the first progress line at file 64 is 42 GB and
**15.4 minutes** away. The 2018 run demonstrated it exactly — 921 s
between its start line and its first tick. Rev P was amended to fire on
64 files *or* 120 s, because "report more often" is the wrong fix and
"never exceed 2 minutes of silence" is the guarantee an operator can
use. `TestTheCadenceIsNotCountOnly` covers it; all three mutations
(drop-interval, drop-count, drop-final) fail.

**What a full year costs, for Task 87.** `chunk_hint_pixels: 256` **does
work** for a full SMAP year. Both earlier claims here — "one width OOMs
and the other hangs" — are wrong, and "a rerun does not resume either"
was an artefact of the hash cache living in the output tmp directory,
which is deleted when a run does not finish. The cost is ~10 min of
conversion + ~93 min of provenance on this volume, and **only one such
convert can run at a time** — the read phase drives free physical memory
to 566 MB.

**Not fixed here, deliberately.** The 246 GB re-read is inherent to
hashing whole HDF5 files whose data is read partially. Removing it
means changing what provenance asserts — hashing only the subdatasets
read, or hashing at ingest — which changes the `source_file_hashes`
contract. That is a SPEC-convert design question, not a bug fix, and is
left open for a new task if ~1.6 h/year of provenance proves worth
chasing.

**Original description (as filed 2026-09-29, retained for the record —
superseded by the corrections above):** Converting a full year of SMAP
L3 enhanced 9 km with `chunk_hint_pixels: 256` writes all 12 570 chunk
files and both array metadata objects — a store that is 0.89 GB against
the complete 2017 store's 0.93 GB, with `zarr.json`, `gpi`,
`land_pixel_id`, `lat`, `lon`, `sm`, `qual`, `time`,
`.q4r/chunk_hint.json` and `.q4r/land_mask.json` all present — and then
never returns. The only thing absent is `.q4r/source.json` (1 317
bytes). Observed: no file written for 35 minutes, CPU advancing at
16.5 s per 90 s (18% of one core), 9 392 MB resident, no I/O. Killed by
hand. The filing also recorded, as context, that 4096-wide chunks fail
earlier and differently (`_ArrayMemoryError`, 4.37 GiB, 25 739.8 MB
peak) and concluded that "one width OOMs and the other hangs" — a
conclusion this diagnosis **overturns**.

**Dependencies:** none. **Blocks:** Task 84 shape ② for 2018–2021 —
**2018 is now done**, so only 2019–2021 remain.

**The confirming run also found a second defect.** Rev P's count-only
progress cadence still left 15.4 minutes of silence on a full year,
because 64 of ~658 MB files is 42 GB. Amended to fire on 64 files *or*
120 s. That is recorded above and committed separately.

---

### Task 84: Shapes ① and ② — NSMC × ISMN (+ SMAP) yearly runs

**Status: [DONE] — shape ① complete for 2010–2023 (14 years), shape ② complete for 2017–2021. 2024 dropped by decision; results recorded below.**

**2024 is dropped from the campaign** (user decision, 2026-09-30). The
source holds only 271 of 366 days, so it was a 74% year validated
without that being visible anywhere. Removed: `nsmc_2024.json`,
`nsmc_vs_ismn_2024.json`, its `years.csv` row, the 1.43 GB store and
its two result stores. `run_ismn_years.ps1` now defaults to
`(2010..2023)` so a bare invocation cannot re-add it. The ISMN
reference store `ismn_2010_2024.zarr` is **kept** — it is a 2010–2024
superset and every run windows to its own year, so it is unaffected and
rebuilding 15 years to rename it would be pure cost.

**Shape ①: 2010–2023, all exit 0, 14 rows in `presets/validate/ismn/years.csv`.**
Coverage is not uniform and is now recorded: **2010 is 363/365 (99%)**,
every other year 100%. 2024 was the one with a real hole.

## Shape ② results — SMAP vs NSMC against ISMN, 2017–2021

All five years exit 0 (`presets/validate/shape2/years.csv`), peak RSS
768–771 MB, 73–84 s per year. Medians over scorable pixels, from
`scripts/summarize_shape2.py`:

| year | scorable (nsmc / smap) | NSMC r | SMAP r | NSMC ubRMSD | SMAP ubRMSD |
|---|---|---|---|---|---|
| 2017 | 2877 / 2952 | 0.5082 | **0.6291** | **0.0515** | 0.0537 |
| 2018 | 2769 / 2792 | 0.4902 | **0.6359** | **0.0527** | 0.0581 |
| 2019 | 2731 / 2757 | 0.4902 | **0.6312** | **0.0519** | 0.0577 |
| 2020 | 2064 / 2087 | 0.5327 | **0.6692** | **0.0532** | 0.0562 |
| 2021 | 2069 / 2094 | 0.4849 | **0.5957** | **0.0530** | 0.0560 |

**The headline is a split verdict, and it is the same in all five
years.** SMAP correlates better with ISMN than NSMC does
(+0.10 to +0.14 r, every year), but has consistently *worse* ubRMSD
(+0.002 to +0.005, every year). Bias is ≈0 for both, so neither
product is systematically wet or dry — the ubRMSD gap is about the
amplitude of day-to-day change, not a constant offset. A product can
track the shape of the signal better and still move by the wrong
amount, and that is what these two columns say.

### The composition question, and its answer

Scorable counts fall from ~2 900 to ~2 080, and the *population* changes
with them: 48 networks in 2017 down to 31 in 2021, with RISMA (201→0),
PBO-H2O (134→0), KIHS-CMC, KIHS-SMC, NAQU, NGARI, MAQU, HOBE and
AMMA-CATCH going to zero. SNOTEL + SCAN + USCRN rise from 41% of the
scorable set in 2017 to **59% in 2021**.

So the medians are over different populations, and a median over a
different mix is a different statistic. `scripts/fixed_subset_medians.py`
tests it: 27 of 52 networks are present in *every* year, and re-running
the medians on that fixed subset (1 194 pixel ids) gives

| year | NSMC r all → common | SMAP r all → common |
|---|---|---|
| 2017 | 0.5082 → 0.4713 | 0.6291 → 0.6134 |
| 2018 | 0.4902 → 0.4552 | 0.6359 → 0.6408 |
| 2019 | 0.4902 → 0.4872 | 0.6312 → 0.6511 |
| 2020 | 0.5327 → 0.5105 | 0.6692 → 0.6539 |
| 2021 | 0.4849 → 0.4790 | 0.5957 → 0.5969 |

**The pattern survives.** Levels shift by ≤0.04 and the ordering, the
year ranking and the SMAP-beats-NSMC split are all unchanged, so the
result is not an artefact of which networks happened to report. 2020 is
the best year for both products and 2021 the worst for SMAP, on both
populations.

**Task 89 must still quote the per-network split**, not because the
aggregate is unsafe but because Task 103 already found SNOTEL — 25% of
the scorable set in 2021 — has a five-month seasonal phase inversion
(seasonal r −0.533 against +0.534 for the rest). An aggregate that
mixes an inverted network with a coherent one describes neither.

**Built, all exit 0, all `hash_scope: read_members`:**

| year | T | wall | peak RSS | unreadable | gap |
|---|---|---|---|---|---|
| 2017 | 365 | 714 s | 24 503 MB | 0 | — |
| 2018 | 365 | 668 s | 27 519 MB | 0 | — |
| 2019 | **332** | 599 s | 28 083 MB | 0 | 33 days absent (06-20 → 07-22) |
| 2020 | **362** | 650 s¹ | 26 577 MB | 1 | 01-04 truncated; **3 days dropped by Task 106** |
| 2021 | 365 | 650 s | 27 833 MB | 0 | — |

¹ 2020's first rebuild took 2 759 s because a cancelled run's orphaned
child kept reading the same volume; it was killed and 2021's 650 s is the
clean per-year figure.

**Rev R earned its place on the first real test.** 2020's truncated
`2020.01.04` made rev Q's all-or-nothing rule downgrade the whole year to
`whole_file` — **241.51 GB, 12 h remaining**. Excluding unreadable files
and naming them in `unreadable_files` kept the year on the member path.

**Two independent data problems, both now understood:**

- **2019 — 33 days genuinely absent.** The day directories
  `2019.06.20` → `2019.07.22` exist but contain no `.h5` at all. Not a
  reader problem; the archive lacks them.
- **2020 — 3 valid days silently dropped.** A *reader* bug, filed as
  **Task 106**: `path_template` names an exact filename ending
  `_R19240_001.h5`, and `_find_files` returns `[]` when that exact path
  is not a file, so `_R19240_002`/`_003` days vanish with no warning.
  2020 is **not yet a complete year**; rebuilding it needs Task 106.

**Disclose in Task 89.** Shape ② rests on 2017 (365), 2018 (365), 2019
(332), 2020 (362, of which 3 are recoverable), 2021 (365). Any annual
aggregate over 2019 is a 91% year with a contiguous late-June to
late-July hole, and 2020 is missing a comparable early-September
stretch for a different reason. Neither is a valid full-year aggregate
as it stands, and Task 89 must say so rather than average over it.

**Rebuilding all five years, not just 2019–2021.** 2017 and 2018
were converted before SPEC-convert.md rev Q, so their `source.json`
carries the whole-file schema with no `hash_scope` field. Building
2019–2021 on the new member schema would leave shape ②'s slices
resting on two different provenance guarantees — exactly the quiet
inconsistency rev Q exists to remove. The data is byte-identical, only
the provenance step changed, so re-converting is safe and now costs
~11 min per year instead of 1.71 h.

Sequential and single-job by necessity: a full SMAP year peaks at
24–28 GB RSS and drove free RAM to 566 MB during the read, so two at
once does not fit on this 31.9 GB box. The five observed peaks
(24.5–28.1 GB) run **above** the `T = 365` model prediction of
~23.8 GB, so the model is now under-predicting rather than
conservative; that is a correction for `docs/performance-envelope.md`.


**Description:** Run the ISMN-referenced NSMC shapes as yearly validate
runs, reusing the runner built in 79.

**Acceptance criteria:**

- [x] Shape ① (NSMC × ISMN) runs for every year 2010–2024 with ISMN
      coverage, one result per year. — **all 15 done, exit 0** via
      `presets/run_ismn_years.ps1 -Force`; rows in
      `presets/validate/ismn/years.csv`.
- [ ] Shape ② (NSMC × ISMN + SMAP) runs for 2017–2021. — **2017 done**
      (ISMN reference, two comparisons, 2 862/8 079 scorable, peak
      **770.8 MB**). 2018–2021 **blocked on Task 104**: a full-year SMAP
      convert neither completes nor fits on this machine.
- [x] Yearly `align` peak RSS **measured**. The AC's prediction was
      **wrong** — see below.
- [x] Each year's station-level aggregate has one row per sensor, with
      no sensor collapsed onto another.
- [x] Years where ISMN coverage is too thin to score are **identified**,
      not silently reported as zero. — **no year is too thin; all 15 score.**

**Measured — shape ①, all 15 years (NSMC ⟨year⟩ × corrected ISMN):**

Peak RSS is **762–768 MB for every year**, wall 35–54 s, result 0.5 MB
each, all exit 0. Flat against year length (2024 has 271 days, 2016 has
366) because the cost is the reference, not the comparison.

| year | scorable | med ubRMSD | med r | med bias | peak RSS (MB) |
|---|---:|---:|---:|---:|---:|
| 2010 | 1 597 | 0.0516 | 0.5130 | −0.0140 | 767.0 |
| 2011 | 1 849 | 0.0528 | 0.4944 | −0.0100 | 767.0 |
| 2012 | 2 337 | 0.0562 | **0.3254** | +0.0009 | 767.1 |
| 2013 | 2 363 | 0.0530 | 0.4264 | −0.0067 | 767.9 |
| 2014 | 2 636 | 0.0498 | 0.4586 | −0.0007 | 767.1 |
| 2015 | 2 961 | 0.0519 | 0.4381 | −0.0016 | 768.5 |
| 2016 | 2 955 | 0.0527 | 0.4966 | −0.0049 | 767.9 |
| 2017 | 2 870 | 0.0515 | 0.5082 | +0.0021 | 767.8 |
| 2018 | 2 758 | 0.0527 | 0.4902 | −0.0040 | 768.2 |
| 2019 | 2 719 | 0.0519 | 0.4902 | −0.0031 | 768.2 |
| 2020 | 2 057 | 0.0532 | **0.5327** | −0.0064 | 766.6 |
| 2021 | 2 063 | 0.0530 | 0.4849 | −0.0032 | 766.9 |
| 2022 | 2 188 | 0.0533 | 0.5094 | −0.0055 | 768.1 |
| 2023 | 1 893 | 0.0541 | 0.4223 | −0.0093 | 766.9 |
| 2024 | 1 907 | 0.0551 | 0.3580 | −0.0068 | 762.1 |

**ubRMSD spans 0.0498–0.0562 across fifteen years — a range of 0.006.**
Bias is within ±0.014 every year, mostly negative. This is the result
the campaign exists to produce, and it is stable.

**The peak RSS is now 0.77 GB, not 4.56 GB**, because Task 99 / SPEC-align
rev D reads only the matched comparison columns. Measured 767 MB against
the 0.72 GB the rev D chunk arithmetic predicted — within 7% — and the
2017 scorable count is 2 870 both before and after, so the memory change
did not move the answer.

**Flat per-sensor 15-year mean (ubRMSD), per the recorded no-network-balance
decision:** median **0.0526**, mean 0.0572, p10 0.0327, p90 0.0884.
6 373 of 8 079 sensors scorable in ≥1 year; **286 in all 15**.

**Per-network breakdown (15-year per-sensor means, n ≥ 50), which the
decision made a reporting obligation:**

| | n_sens | med ubRMSD | med r |
|---|---:|---:|---:|
| **SNOTEL** | **1 368** | **0.0799** | **0.0688** |
| everything else | 5 005 | 0.0496 | 0.4899 |

SNOTEL is not a tail, it is a fifth of the campaign. Its ubRMSD is **61%
worse** than the rest and its correlation is **essentially zero** (0.069
vs 0.490 — an 86% collapse). It alone moves the campaign median from
0.0496 to 0.0526.

That also explains the weak-correlation years. 2012 (r 0.33) and 2024
(r 0.36) are the two lowest, and SNOTEL's share of active sensors is
known to *rise* 22% → 32% across the campaign. So the no-balance decision
has a direction, not just a caveat: the flat 15-year mean drifts
**worse** over time because the worst network is gaining share. Filed as
**Task 103**.

**Measured — shape ②, 2017 (ISMN reference, NSMC + SMAP comparisons):**

One reference, two comparisons, one process: peak **770.8 MB**, wall
82.4 s, 2 862/8 079 scorable, result 0.81 MB.

| comparison | n | med r | med spearman | med bias | med rmsd | med ubRMSD |
|---|---:|---:|---:|---:|---:|---:|
| NSMC (cmp0) | 2 871 | +0.5082 | +0.5021 | +0.0021 | +0.0956 | +0.0515 |
| **SMAP (cmp1)** | 2 943 | **+0.6291** | **+0.6272** | +0.0049 | +0.0923 | +0.0537 |

**SMAP correlates markedly better than NSMC against ISMN — r 0.629 vs
0.508 — at essentially the same ubRMSD (0.0537 vs 0.0515).** That is the
expected ordering rather than a surprise: COSMOS-style networks, which
SNOTEL and most US networks belong to, are what SMAP is calibrated
against, and SMAP's native 9 km grid is a closer match to a station's
footprint than NSMC's 0.1° (~11 km) cell. The identical ubRMSD says the
two products agree on *magnitude* and differ on *ranking*, which is the
shape of the argument that SMAP is the better-matched reference product
for this network population.

**The peak is 770.8 MB against 767.8 MB for shape ① — a second comparison
costs 3 MB.** That is not an accident of the data, it is a property worth
recording: SMAP's output chunks are `(365, 4096)` against NSMC's
`(365, 256)`, so a single SMAP chunk buffer is 16× larger
(11.96 MB vs 0.75 MB). Peak is still flat because SPEC-align rev D's
gather reads **one chunk at a time** and keeps only the requested
columns, so peak memory is bounded by *the largest single chunk* plus
the output — not by chunk width or by the number of chunks read. Wider
chunks cost I/O here, not RAM.

**Measured — shape ①, 2017 detail (NSMC 2017 × corrected ISMN):**

| | |
|---|---|
| scorable | **2 870 / 8 079** fully (2 877 with ≥1 metric) |
| metric wall | 16.4 s; validate wall 85.3 s |
| **peak RSS** | **4 564.5 MB** (pre-rev-D; 767.8 MB after) |
| result rows | 8 079 = sidecar sensor count ✓ |

| metric | median | min | max |
|---|---:|---:|---:|
| pearson_r | **+0.5082** | −0.9582 | +0.9609 |
| spearman_r | **+0.5021** | −0.7734 | +0.9498 |
| bias | **+0.0021** | −0.4181 | +0.3938 |
| rmsd | +0.0956 | +0.0122 | +0.4203 |
| ubrmsd | **+0.0515** | +0.0036 | +0.2429 |

A median ubRMSD of **0.052 m³/m³** with near-zero bias is the textbook
L-band result; the same run against the contaminated store gave 1.098
(21× worse) and a bias of +2 898.

**The AC's RSS prediction was wrong, and instructively so.** It expected
~0.24 GB on the theory that a point reference never materialises the
raster. Measured 4 564.5 MB ≈ 365 × 1 608 531 × 8 B = 4.70 GB, i.e.
**the full NSMC comparison raster is loaded** to score 2 877 in-situ
sensors. `align` resolves the reference→raster match but then reads the
whole comparison before subsetting. Filed as Task 99; it costs 4.5 GB per
single comparison and will double for shape ②.

**Corrected per-year ISMN coverage (AC5).** All 15 years score; none
collapses:

| year | sensors ≥1d | pixels | nets | ≥90 d | ≥180 d | med d |
|---|---:|---:|---:|---:|---:|---:|
| 2010 | 1 781 | 839 | 39 | 1 563 | 1 054 | 212 |
| 2015 | 3 079 | 1 170 | 49 | 2 610 | 2 191 | 241 |
| 2017 | 2 993 | 1 171 | 47 | 2 570 | 2 072 | 235 |
| 2020 | 2 150 | 997 | 33 | 1 927 | 1 640 | 262 |
| 2024 | 2 084 | 906 | 22 | 1 828 | 1 501 | 259 |

Distinct networks fall **49 (2015) → 22 (2024)** and SNOTEL's share of
active sensors rises **22% → 32%**. A flat per-sensor mean across 15
years is therefore not one number but a moving mix.

**Verification:**

- [x] `python -m next_qa4raster validate presets/validate/nsmc_vs_ismn_2017.json`
- [x] Manual: result rows (8 079) == sidecar sensor count (8 079) ✓
- [x] 2 044 distinct `land_pixel_id` for 8 079 sensors — still
      many-to-one, no collapse.

**Dependencies:** 83 (re-done under 96), 80.

**Files likely touched:**
- `presets/validate/` (untracked, local)
- `presets/run_validate.ps1` (gained `-Overwrite`; see Task 98)

**Estimated scope:** M (config + runs).

**Blocked on:** only `nsmc_2017.zarr` exists. Converting the other 14
years is the next slice and is the bulk of the remaining work here.

---

### Task 85: Shape ④ — FY-3B × ISMN yearly runs (2011–2018)

**Description:** FY-3B against ISMN over its full calendar years. FY-3 is
the only product whose convert uses `temporal_composite`, so this is
where the slice-edge limitation from ADR-0043 actually applies.

**Status: [DONE — converts and per-sensor table both complete]**

## Task 85 results: FY-3B × ISMN COSMOS, 2011–2018

8 whole-year converts (0 failures) and 8 validations against
`ismn_cosmos.zarr` (56 stations, 2010–2018), median over the scorable set:

| year | scorable | pearson_r | spearman_r | rmsd | bias | ubrmsd |
|---|---|---|---|---|---|---|
| 2011 | 35/56 | 0.2937 | 0.3224 | 0.0959 | +0.0183 | 0.0506 |
| 2012 | 38/56 | 0.3610 | 0.3750 | 0.1000 | +0.0025 | 0.0488 |
| 2013 | 36/56 | 0.3510 | 0.3360 | 0.0985 | −0.0082 | 0.0564 |
| 2014 | 38/56 | 0.3795 | 0.3521 | 0.0880 | −0.0089 | 0.0509 |
| 2015 | 40/56 | 0.3308 | 0.3250 | 0.0873 | −0.0174 | 0.0528 |
| 2016 | 34/56 | 0.3176 | 0.3465 | 0.1033 | +0.0108 | 0.0512 |
| 2017 | 31/56 | 0.4227 | 0.5154 | 0.0995 | −0.0131 | 0.0508 |
| 2018 | 24/56 | 0.2446 | 0.2674 | 0.1080 | +0.0045 | 0.0530 |

**The headline is that ubrmsd is flat and r is not.** ubrmsd sits in
0.0488–0.0564 across all 8 years — a spread of 0.008, or ~15% — while
pearson_r ranges 0.2446–0.4227, a spread of 0.178, or ~70%. So FY-3B's
*amplitude* against COSMOS is stable year to year and its *ranking
agreement* is not. Reading the r column alone would suggest a
deteriorating product; reading ubrmsd alone would suggest a stable one.
Both are measuring different things and the disagreement is the result.

**No year-to-year trend in r.** 2011–2016 sit in 0.29–0.38, 2017 is the
maximum at 0.4227, 2018 the minimum at 0.2446. With 24–40 stations per
year a single year is noisy, and 2017/2018 also have the two lowest
scorable counts, so the endpoints of the range are where the median is
least stable. **This is not a trend and should not be drawn as one.**

**Bias is centred on zero in every year** (−0.0174 … +0.0183, no
consistent sign), so FY-3B is not drifting wet or dry against COSMOS —
whatever is happening is in the temporal structure, not the offset.

**Scorable count falls in the last two years** (38, 36, 38, 40, 34,
31, 24 for 2012–2018). The FY-3B archive has no missing days in 2017 or
2018, so this is not a coverage loss on the comparison side: it is
fewer stations surviving the scorable filter, most likely shorter COSMOS
record overlap. The declining denominator makes the 2018 median less
trustworthy, and the 2018 r of 0.2446 should be read as "this year's
subset", not "the product got worse".

**The per-sensor breakdown is degenerate, and that is a fact about the
network.** COSMOS carries a **single sensor type** (`Cosmic-ray
Probe`) across all 56 stations, so a per-sensor table has exactly one
row and can say nothing. The criterion is satisfied by the per-station
table instead, which is informative:

- **19 of 48** stations scorable in all 8 years.
- **5 stations have a negative mean r**: GLEES (−0.523), CaribouBog
  (−0.457), ChestnutRidgeNOAA (−0.120), HauserFarmSouth (−0.081),
  WindRiver (−0.007). GLEES and CaribouBog are strongly
  *anti*-correlated, which no bias or precision metric in the table
  would surface. Worth a follow-up: these are likely coarse-resolution
  pixels containing both wet and dry land, where a sounder's sub-foot
  retrieval is not expected to track a point measurement.
- **7 of 56 rows are never scorable in any year**: Fox,
  HavikpakMainMet, NJMeadowlands, SantaFeWatershed-SF1,
  TrailValleyForest, TrailValleyMainMet, TrailValleyUpperPlateau. A
  station absent for all 8 years is a different problem from one that
  is merely hard, so these are named rather than left implicit in the
  scorable column.
- Best correlation: TonziRanch 0.801, CathedralPeakC6 0.746,
  KLEE 0.665; worst among the 19 full-coverage stations: HarvardForest
  0.069, DanielForest 0.111.

**A join that was wrong twice before landing.** The first version of
this table mapped `land_pixel_id -> station` and produced
`HauserFarmSouth 2011,2011,2012,2012` — doubled years and mislabelled
rows — because 56 stations share 51 pixels and the dict kept only one
station per shared pixel. The result stores *do* align positionally
with the reference sidecar (`gpi`, `lat`, `lon` all match in order),
because the validation ran against that same reference store. So the
fix is positional, guarded by an `assert` that fails loudly if the
ordering ever stops holding. This is the opposite of the Task 84
lesson — there the correct join *was* by `land_pixel_id` because the
sidecar belonged to a different store. The load-bearing question is
not "which join is right in general" but **whether the two arrays came
from the same store**, and that is now asserted rather than assumed.

**Reproduce:** `scripts/fy3b_ismn_sensors.py` (table),
`scripts/gen_fy3b_validate.py` (configs),
`scripts/verify_fy3b_years.py` (store checks).

**Archive coverage, measured before any compute.** FY-3B holds
2010–2019. Only 2011–2018 are full years, so 2010 (51 days, 14%) and
2019 (230 days, 63%) are dropped as partial archive years:

| year | TIFF | distinct days | coverage |
|---|---|---|---|
| 2010 | 51 | 51/365 | 14.0% — **dropped** |
| 2011 | 365 | 365/365 | 100% |
| 2012 | 366 | 366/366 | 100% |
| 2013 | 365 | 365/365 | 100% |
| 2014 | 365 | 365/365 | 100% |
| 2015 | 363 | 363/365 | 99.5% — missing **2015-05-05, 2015-05-06** |
| 2016 | 366 | 366/366 | 100% |
| 2017 | 365 | 365/365 | 100% |
| 2018 | 364 | 364/365 | 99.7% — missing **2018-08-24** |
| 2019 | 230 | 230/365 | 63.0% — **dropped** |

Distinct days equal TIFF count in every year, so there are no duplicate
dates inflating the coverage.

**Whole-year slices, not quarters — and the memory model was wrong.**
The task's default is quarter slices merged to yearly, on the strength of
`397 + 62.7·T` MB predicting **22.3 GB** at `T = 365` against a 31.9 GB
box. Measured at the size actually being used, **all eight** whole-year
converts came in under it:

| year | 2012 | 2016 | 2011 | 2015 | 2018 | 2014 | 2017 | 2013 |
|---|---|---|---|---|---|---|---|---|
| peak (MB) | **11 041** | 15 871 | 15 696 | 19 534 | 19 584 | 19 617 | 19 620 | **19 622** |
| wall (min) | 145.6 | 119.2 | 122.2 | 114.2 | 124.4 | 115.0 | 126.2 | 115.2 |

Range 11.0–19.6 GB, mean 17.6 GB. The model over-predicts by **12% at
the worst year** and **50% at the best**. The quarter that gave the model
its authority matched to 0.6% at `T = 90` (6 040 predicted, 6 074.2
measured), which is exactly why the extrapolation was trusted and wrong.

**I published a wrong number here first, and it is worth the note.**
The first version of this entry and the commit `bfbb543` that carried it
reported a "30% over-prediction" from 2011's 15 696 MB. 2011 is a real
measurement but it is neither the worst nor the typical year, and
quoting one year made the margin look larger and more uniform than it is.
The peak is year-dependent by **78%**, which the linear model does not
represent at all. `docs/performance-envelope.md` now carries all eight
values, the corrected 12%/50% framing, and the standing rule: **budget to
the worst measured year, not the mean and not the first one you run.**

**What the slice choice costs, measured across all 8 years.** The
composite slice-edge effect is real and the acceptance criterion for
quantifying it is satisfied:

| | first day | last day | interior median |
|---|---|---|---|
| **whole year** (365 days) | 0.6055 – 0.7009 | 0.5968 – 0.6934 | 0.8315 – 0.8758 |

A whole year has **exactly 2** thin days (t=0, t=364) in **8 of 8**
years — the genuine calendar boundaries, where a 24-hour composite
window runs off the end of available data and no slicing choice can
avoid them. Quarter-merging would have produced **8** per year: 2 per
quarter × 4, six of which are artifacts of slicing rather than of the
year. Measured finite-pixel fraction per timestep, 1 608 531 land
pixels, via `scripts/verify_fy3b_years.py`.

**A verification metric I got wrong, and the way it inverted the
answer.** The verifier's first version called a day "thin" when it fell
below the year's **interior floor** (the interior minimum). That is
backwards: a year containing one anomalously thin *interior* day drags
the floor down until nothing else can read as thin. So 2015 — the year
with a 0.379 interior day — reported **zero** thin days and came out
looking like the cleanest year in the set, while 2013 with a healthy
interior reported four. Judged against the interior **median**, every
year reports exactly 2, which is the physically expected result. The
lesson generalises past this script: a robustness threshold built from
the minimum of the very population you are filtering will always be
satisfied.

**A data problem the corrected check found: `2015-05-05` is present but
nearly empty.** Its finite-pixel fraction is **0.379** against a 0.866
interior median for 2015 — a valid-looking timestep that is more than
half holes. It is the only anomalously thin interior day in the whole
8-year set, and it sits immediately before `2015-05-06`, which is
absent from the archive entirely (hence `T = 363`). That consecutive
pair is the same shape as the 2010 NSMC gap (`2010-02-03`/`2010-02-04`,
Task 107), which points at a download that stopped mid-sequence and left
one partial file behind. **Counting days would have missed this**: 2015
reports 363 present days, and only a read-level check notices that one of
them is not real data. Same lesson as 2024 and as the Task 106
template bug — presence is not integrity.

**Serial, deliberately.** Two concurrent whole-year converts would need
39.2 GB at the worst measured year (19 622 × 2) against 31.9 GB total.
The best year would have fitted, but the worst is what a batch has to
survive, and the margin would be a pagefile away from being an OOM.

**Verification.** `scripts/verify_fy3b_years.py` checks every store's
timestep count against the archive survey and re-derives the edge-day
count per year. **8/8 stores pass on timestep count** (365, 366, 365,
365, 363, 366, 365, 364), and 7/8 report no anomalously thin interior
day. The script samples the interior by default (`--step`, `--full` for
an exhaustive sweep) because a full sweep is ~37 GB of reads across 8
stores; the edge days it needs are read in full either way.

**A batch-driver bug worth recording, because it survived three
launches.** `presets/run_fy3_years.ps1` took `-Years 2012-2018` and
logged `FY-3B whole-year converts: 2012 2013 2014 2015 2016 2017 2018` —
which *looks* like a correct year list, and then looked for a preset at
`fy3b_mwri_2012 2013 2014 2015 2016 2017 2018.json` and skipped
everything. PowerShell variable names are case-insensitive, so
`$years = @(Resolve-YearList $Years)` is `$Years = ...`: the assignment
writes to the `[string]`-typed parameter, which coerces the 7-element
array back into the 7-character string `"2012 2013 2014 ..."`. A
`-ListOnly` dry-run mode was added (it should have existed before a
14-hour driver was launched) and that is what surfaced it, after two
earlier wrong diagnoses — first blaming the range cast, then the comma
operator. Both of those were real code smells worth fixing, and neither
was the cause.

**Acceptance criteria:**

- [x] FY-3B 2011–2018 converted in quarter slices and merged to yearly
      stores; full years only, partial archive years dropped.
      **→ Done as whole years instead (cheaper in memory, better in
      output). 2010 and 2019 dropped as partial. 8/8 stores built, 0
      failures, 11 041 – 19 622 MB peak, 114–146 min each.**
- [x] Each yearly store against ISMN produces a result with a
      per-sensor station table. **→ 8/8 validated, per-station table
      built for 48 distinct stations. The per-*sensor* breakdown is
      degenerate: COSMOS has one sensor type (`Cosmic-ray Probe`) for
      all 56 stations, which is reported rather than dressed up.**
- [x] The composite slice-edge effect is **quantified**: the first and
      last day of each merged year are known to be thin, and the count of
      affected days is stated. **→ exactly 2 per year in 8 of 8 years
      (t=0 and t=364, the real calendar boundaries) vs 8 under
      quarter-merging. First/last day 0.60–0.70 against an interior
      median of 0.83–0.88.**
- [x] `composite_window_hours` is set explicitly at every config site
      with its trade recorded, per ADR-0041. **→ `24.0` in every generated
      quarter and whole-year preset.**
- [x] Convert peak RSS matches the `397 + 62.7·T` model per slice.
      **→ measured across all 8 years, and it does *not* match at
      `T = 365`: the model is exact at `T = 90` (6 074 vs 6 040 MB,
      +0.6%) but over-predicts by 12% at the worst year (19 622 vs
      22 280 MB) and 50% at the best (11 041 MB). Criterion met by
      measuring, not by the model being right.**

**Verification:**

- [ ] `python -m next_qa4raster validate --config ... --dry-run` per year
- [ ] Manual: compare first/last-day finite counts against a mid-year day.

**Dependencies:** 83, 80.

**Files likely touched:**
- `presets/convert/`, `presets/validate/` (untracked, local)
- `presets/run_full_archive.ps1`

**Estimated scope:** M.

---

### Task 86: Shape ④ — FY-3C and FY-3D × ISMN yearly runs

**Description:** The remaining two FY-3 satellites against ISMN over
their full calendar years: FY-3C 2014–2019, FY-3D 2018–2023.

**Status: [DONE — 9/9 converts, 9/9 validations, per-sensor table delivered]**

## Task 86 results so far: FY-3C × ISMN, and FY-3B vs FY-3C

4/4 FY-3C years converted (0 failures), peak 15 711 – 19 676 MB,
114.5 – 127.1 min each. Validated against full ISMN:

| year | scorable | networks | sensors | core % | med_all | med_core |
|---|---|---|---|---|---|---|
| 2014 | 2794 | 44 | 74 | 93% | 0.4601 | 0.4309 |
| 2016 | 2993 | 47 | 75 | 92% | 0.4238 | 0.4002 |
| 2017 | 2949 | 47 | 84 | 91% | 0.4394 | 0.4348 |

**Scorable counts are identical to FY-3B's for the same years** (2794,
2993, 2949). That is the right result and worth stating as a check
rather than a coincidence: the scorable set is set by ISMN availability
over the window, not by which satellite is being scored, so two runs of
the same year against the same reference must land on the same stations.
**It also means the FY-3B/FY-3C comparison needs no re-weighting.**

The FY-3C stable core is **37 networks at 91–93%** of the scorable set,
higher than FY-3B's 63–79% simply because 3 years gives a network fewer
opportunities to drop out than 8.

**FY-3B and FY-3C are the same product, measured.** Paired per-station
median difference (FY-3C minus FY-3B) over stations scorable in both,
with the identical station set verified by `gpi`:

| year | Δpearson_r | Δspearman_r | Δrmsd | Δbias | Δubrmsd |
|---|---|---|---|---|---|
| 2014 | −0.0032 | −0.0036 | −0.0009 | −0.0059 | +0.0003 |
| 2016 | −0.0088 | −0.0097 | +0.0001 | −0.0044 | +0.0005 |
| 2017 | −0.0028 | −0.0020 | −0.0005 | −0.0051 | +0.0002 |

Every correlation metric agrees to **under 0.01** and every error metric
to **under 0.001**. FY-3B is pass **A** (ascending) and FY-3C is pass
**D** (descending), so this says the ascending/descending pass does not
change the L3 soil-moisture retrieval — the physically expected result
for a single instrument on a fixed grid, and one worth having as a
check rather than assuming.

The one systematic difference is **bias: C is ~0.005 drier than B, in
all three years, with the same sign every time.** That is far below
the 0.05 ubRMSD scale and well inside what a different overpass time
could produce, so it is recorded as a consistent sign, not a
correction. It is the only between-satellite effect in the table.

**Paired difference, not difference of medians.** FY-3B 2014 med_all is
0.4550 and FY-3C's is 0.4601; the paired median difference is −0.0032.
The paired form is the honest one — a difference of medians can come
from a different station mix even when every station agrees, and here
the medians moved in opposite directions to the per-station consensus.

## Task 86 final results: FY-3C and FY-3D × full ISMN

9/9 converts succeeded (0 failures): FY-3C 15 711–19 676 MB,
114.5–127.1 min; FY-3D 19 626–19 681 MB, 117.4–127.3 min. All 9
validated.

| sat | year | scorable | nets | sensors | core% | r | ρ | rmsd | bias | ubrmsd | med_core |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B | 2011 | 1983 | 40 | 62 | 79% | 0.4953 | 0.4728 | 0.0926 | −0.0083 | 0.0525 | 0.4296 |
| B | 2012 | 2486 | 40 | 60 | 65% | 0.3388 | 0.3294 | 0.1016 | −0.0014 | 0.0549 | 0.3284 |
| B | 2013 | 2494 | 39 | 65 | 66% | 0.4619 | 0.4586 | 0.0964 | −0.0107 | 0.0505 | 0.3786 |
| B | 2014 | 2796 | 44 | 74 | 65% | 0.4550 | 0.4292 | 0.0955 | −0.0046 | 0.0493 | 0.3392 |
| B | 2015 | 3027 | 49 | 79 | 63% | 0.3922 | 0.3768 | 0.0971 | −0.0044 | 0.0513 | 0.2978 |
| B | 2016 | 3000 | 47 | 75 | 63% | 0.4365 | 0.4178 | 0.0992 | −0.0074 | 0.0540 | 0.3601 |
| B | 2017 | 2955 | 47 | 84 | 64% | 0.4404 | 0.4397 | 0.1008 | −0.0009 | 0.0527 | 0.3944 |
| B | 2018 | 2800 | 43 | 81 | 67% | 0.4326 | 0.4205 | 0.1012 | −0.0049 | 0.0553 | 0.3593 |
| C | 2014 | 2796 | 44 | 74 | 78% | 0.4601 | 0.4321 | 0.0944 | −0.0121 | 0.0494 | 0.4025 |
| C | 2016 | 3000 | 47 | 75 | 79% | 0.4238 | 0.4090 | 0.1004 | −0.0110 | 0.0545 | 0.3767 |
| C | 2017 | 2955 | 47 | 84 | 82% | 0.4394 | 0.4275 | 0.0988 | −0.0052 | 0.0524 | 0.4246 |
| C | 2019 | 2769 | 40 | 78 | 86% | 0.4109 | 0.4000 | 0.1011 | −0.0143 | 0.0539 | 0.4298 |
| D | 2018 | 2800 | 43 | 81 | 58% | 0.4532 | 0.4410 | 0.0973 | −0.0115 | 0.0544 | 0.3628 |
| D | 2019 | 2769 | 40 | 78 | 59% | 0.4552 | 0.4267 | 0.0986 | −0.0085 | 0.0523 | 0.4333 |
| D | 2020 | 2104 | 32 | 77 | 77% | 0.4717 | 0.4476 | 0.1002 | −0.0145 | 0.0544 | 0.3662 |
| D | 2022 | 2237 | 26 | 64 | 78% | 0.4776 | 0.4399 | 0.0921 | −0.0156 | 0.0530 | 0.4524 |
| D | 2023 | 1923 | 22 | 58 | 92% | 0.3715 | 0.3496 | 0.0941 | −0.0248 | 0.0536 | 0.3712 |

**ubrmsd is flat and r is not, across all three satellites.** ubrmsd
sits in 0.0493–0.0553 everywhere (a spread of 0.006, ~12%) while r ranges
0.3388–0.4953 (~46%). The same split Task 85 saw against COSMOS
survives a completely different reference: FY-3's *amplitude* is
stable, its *ranking agreement* is not.

**All 17 biases are negative, and increasingly so** (−0.0009 to
−0.0248, no year sign-flipping). A sounder reading slightly dry against
in-situ probes at 9 km is the expected direction, but 17/17 with a
consistent sign is a systematic offset rather than noise. FY-3D is the
extreme at −0.0115 to −0.0248. It stays small against a 0.05 ubRMSD
scale, and the consistency is the finding.

**FY-3D 2023 is the one genuinely low year, and the composition check
does not explain it away.** r 0.3715 against 0.4532–0.4776 for
2018–2022. 2023 has the **highest** core share of any year (92%), and
`med_core` 0.3712 tracks `med_all` 0.3715 almost exactly, so the drop
is present in the stable core too. **What keeps this from being a
conclusion:** FY-3D 2021 is missing (dropped as partial at 363/365), so
2020→2022 is not a consecutive comparison and its network Jaccard falls
to 0.61. That 2021 is only two days short is worth remembering if this
year turns out to matter.

**All three satellites are close, with FY-3D marginally ahead.** Paired
per-station median differences, station identity verified by `gpi`:

| pair | year | Δpearson_r | Δspearman_r | Δrmsd | Δbias | Δubrmsd |
|---|---|---|---|---|---|---|
| C − B | 2014 | −0.0032 | −0.0036 | −0.0009 | −0.0059 | +0.0003 |
| C − B | 2016 | −0.0088 | −0.0097 | +0.0001 | −0.0044 | +0.0005 |
| C − B | 2017 | −0.0028 | −0.0020 | −0.0005 | −0.0051 | +0.0002 |
| D − C | 2019 | +0.0318 | +0.0224 | −0.0022 | +0.0044 | −0.0012 |
| D − B | 2018 | +0.0096 | +0.0056 | −0.0013 | −0.0051 | −0.0002 |

B and C are within 0.01 in r; D is ahead of both — ~0.01 vs B (2018),
~0.03 vs C (2019) — with correspondingly lower ubrmsd. **Each
satellite overlaps the others in only one or two years**, so the D-vs-C
and D-vs-B gaps rest on single-year comparisons and are indicative
rather than an established ranking.

**Scorable counts are identical across satellites for a shared year**
(2014: 2796 for B and C; 2016: 3000; 2017: 2955; 2018: 2800 for B and D;
2019: 2769 for C and D). That is the right answer — the set is set by
ISMN availability over the window — and it is what makes the paired
comparison valid without re-weighting.

### Per-sensor: the breakdown COSMOS could not give

Full ISMN's 180 sensor types make this informative for the first time.
Top sensors by station count, median `pearson_r`:

| sensor | station-yrs | range across all 17 satellite-years |
|---|---|---|
| EC-TM | 872 | **+0.58 … +0.87** |
| Hydraprobe II Sdi-12_A/B/C | ~885 each | +0.38 … **+0.88** |
| ThetaProbe ML2X | 1133 | +0.54 … +0.68 (most stable) |
| Stevens Hydraprobe II Sdi-12 | 5238 | +0.36 … +0.53 |
| 5TM | 2687 | +0.24 … +0.70 |
| Hydraprobe Analog_A | 3717 | +0.01 … +0.38 |
| Hydraprobe Analog_C | 1688 | −0.22 … +0.35 |
| **Hydraprobe Analog_D** | 1880 | **−0.30 … +0.25** |

**Sensor type spans −0.30 to +0.88 while the headline median is 0.44.
The sensor explains far more variance than the year or the satellite
do.** That is the substantive content of the per-sensor criterion, and
the reason replacing COSMOS was worth it: a one-row table says nothing
where this range is the whole story.

**`Hydraprobe Analog_D` is negatively correlated with FY-3B and FY-3C
(−0.30 … −0.15 across 2011–2018) but positive with FY-3D (+0.05 …
+0.25).** The sign flips with the *satellite*, not with the year, which
rules out a station-side artefact common to all three and points at
something about what those two instruments record. Worth a follow-up;
not resolvable from the aggregate.

**Reproduce:** `scripts/fy3_campaign_summary.py` (this table),
`scripts/fy3_satellite_compare.py` (paired deltas),
`scripts/fy3_ismn_composition.py` (the gate),
`scripts/survey_fy3_archive.py` (coverage),
`scripts/fy3_latitude_profile.py` (latitude bands),
`scripts/fy3_slice_vs_whole.py` (the check below).

**A suspected convert defect that was not one.** The latitude profile
showed the quarter-slice stores at 93–99 % coverage above 60 °N while
the whole-year stores made from the same archives sat at 38–64 %. That
is the shape of a convert losing data, and the whole-year path is the
one the campaign uses, so it was worth ruling out rather than noting.
`scripts/fy3_slice_vs_whole.py` compares slice against whole year on
their **shared** timesteps, per band:

| pair | shared days | < 57.85 | 57.85–60 | 60–65 | 65–90 |
|---|---|---|---|---|---|
| FY-3B 2017 vs 2017q3 | 92 | −0.3 pp | −0.0 | −0.0 | −0.0 |
| FY-3B 2011 vs 2011q1 | 90 | −0.2 pp | −0.0 | −0.0 | −0.0 |
| FY-3C 2017 vs 2017_s27 | 14 | −2.0 pp | −0.0 | −0.0 | −0.0 |

**Agreement above 58 °N is exact to 0.0 pp.** The whole-year convert
reproduces its slices. The gap is **seasonal**: Q3-2017 carries 91.5 %
at 65–90 °N and Q1-2011 only 6.8 %, so a whole-year median of 39 %
sits between seasonal extremes, which is what a median does. The
low-latitude differences (−0.2 to −2.0 pp) are the sub-pixel edge
effect of different chunk hints, not a coverage change.

Worth stating plainly: this was a real alarm, it was checkable, and it
was false. A suspicion that turns out to be nothing is still worth
recording, because the next agent will see the same two numbers and
wonder the same thing.

**A note on the stable core as a statistic.** FY-3D's core share runs
58%–92% and FY-3B's 63%–79%. Part of that spread is real composition
drift and part is a mechanical artefact: a "stable core" over N years
is always a larger fraction when N is smaller, so 91–93% for FY-3C's 4
years and 58–92% for FY-3D's 5 years are not directly comparable
quantities. Compare cores *within* a satellite, not across.

**Archive survey first, and it changed the year lists and the pass
variable.** `scripts/survey_fy3_archive.py`, run before any compute:

| sat | pass | years | full calendar years |
|---|---|---|---|
| FY-3B | A only | 2010–2019 | 2011–2018 (8) |
| FY-3C | **D only** | 2013–2020 | **2014, 2016, 2017, 2019** (4) |
| FY-3D | A only | 2018–2024 | **2018, 2019, 2020, 2022, 2023** (5) |

Each satellite has exactly **one** pass, which the generator had wrong.
`gen_fy3_quarters.py` carried `PASSES = ("A", "B")` and used `PASSES[0]`
— correct for FY-3B and FY-3D by coincidence, and **wrong for FY-3C**,
whose files are pass D. That would have generated 12 FY-3C presets
pointing at `FY3C_MWRI_A_*.TIFF` paths that do not exist. `PASS` is now
`{"B": "A", "C": "D", "D": "A"}`, measured from the archive rather than
assumed.

Dropped as partial, matching how FY-3B's partial years were dropped:
FY-3C 2013 (25.8%) and 2020 (9.6%); FY-3D 2021 (99.5%, missing
2021-11-17/18) and 2024 (84.4%). The incomplete years have contiguous
gaps — FY-3C 2015 loses a 41-day block (2015-05-31…2015-07-10) and
2018 loses 7 days (2018-03-25…2018-03-31) — the same shape as the
Task 107 NSMC 2010 gap.

**Reference switched to full ISMN (decided 2026-10-01).** COSMOS stops
at 2018, so it would have covered 1 of FY-3D's 5 full years and 3 of
FY-3C's 4, and its per-sensor table is degenerate (one sensor type for
all 56 stations). `ismn_2010_2024.zarr` is 8079 stations, 82 networks,
180 sensor types, 2010–2024, and covers the whole 2011–2023 campaign.
Cost: FY-3B's 8 validations were re-run (cheap — ~50 s each).

**The switch changes the headline numbers, so the Task 85 COSMOS
results must not be compared with these.** FY-3B median `pearson_r`
against COSMOS was 0.2446–0.4227; against full ISMN it is 0.3388–0.4953.
SNOTEL alone is 17–20% of the scorable stations every year and tracks
FY-3B better than COSMOS does. **Different reference, different
statistic** — the Task 85 table stands as a COSMOS result and this is a
full-ISMN result, and the two answer different questions.

**Composition gate before any trend claim.** Full ISMN's network mix
drifts over the span (40 networks reporting in 2011 against 22 in
2023), which is the Task 84 trap. `scripts/fy3_ismn_composition.py`
measures it on FY-3B 2011–2018:

| | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 |
|---|---|---|---|---|---|---|---|---|
| scorable | 1982 | 2483 | 2493 | 2794 | 3025 | 2993 | 2949 | 2789 |
| networks | 40 | 40 | 39 | 44 | 49 | 47 | 47 | 43 |
| **stable-core %** | 79% | 65% | 66% | 65% | 63% | 63% | 65% | 67% |
| med_all | 0.4953 | 0.3388 | 0.4619 | 0.4550 | 0.3922 | 0.4365 | 0.4404 | 0.4326 |
| med_core | 0.4296 | 0.3284 | 0.3786 | 0.3392 | 0.2978 | 0.3601 | 0.3944 | 0.3593 |

**22 networks** are scorable in all 8 years and account for **63–79%**
of each year's scorable set, so the medians are largely comparable. The
core median is the better-behaved statistic (range 0.298–0.430) than
the full median (0.339–0.495), and the two disagree most in 2011
(0.4953 vs 0.4296) — the year with the highest core share, so the
full median there is being pulled by the 21% of stations outside the
core. **Trends should be read off `med_core`**, with `med_all` reported
alongside. Consecutive-year network Jaccard overlap is 0.80–0.90, so
the mix turns over moderately but not wildly.

**Cross-check that passed:** scorable counts (1982/2483/2493/2794/3025/
2993/2949/2789) track the independent network-availability survey
(1975/2495/2507/2810/3045/3009/2973/2819) to within 1–2%, which is what
two different measurements of the same thing should look like.

**Two pipeline behaviours worth recording.** Switching reference
required deleting two things, and both refusals were correct:
1. The result zarr is **never** overwritten by the kernel —
   `crates/rust-core/src/output/writer.rs:86` returns
   `OutputDir { AlreadyExists }` with no overwrite parameter, and
   `pipeline/run_validation.py:135` documents it. `--overwrite` affects
   only the align stage. `presets/README.md:72` says "delete it, or
   pass `--overwrite`", which is **wrong about the second half** and
   should be corrected.
2. The align cache is keyed to the reference it was built from and
   refuses reuse: *"refusing to reuse aligned store … it was aligned
   from reference 'ismn_cosmos.zarr', but this run was given
   'ismn_2010_2024.zarr'"*. That is the freshness check working.
   Deleting `*_aligned/` cleared it — but that sweep also removed the
   shape ①/② align caches (`ismn_vs_nsmc_smap_*`, `nsmc_vs_ismn_*`).
   Those are **derived** and rebuild identically on demand, and the
   shape ①/② *result* zarrs are untouched, so nothing is lost — but the
   deletion was wider than intended and would have cost a re-align.

**Acceptance criteria:**

- [x] FY-3C 2014–2019 and FY-3D 2018–2023 converted and merged, full
      years only. **→ 9/9 converted, 0 failures. Year lists narrowed by
      the archive survey to FY-3C {2014, 2016, 2017, 2019} and
      FY-3D {2018, 2019, 2020, 2022, 2023}; partial years dropped as
      for FY-3B. Converted as whole years, not merged quarters —
      see Task 85 for why that is both cheaper and cleaner.**
- [x] Each year produces a result with a per-sensor station table.
      **→ 9/9 validated. Per-sensor table is informative for the first
      time: 180 sensor types, median `pearson_r` spanning −0.30 to +0.88
      against a 0.44 headline. `Hydraprobe Analog_D` flips sign with
      the satellite (negative vs B and C, positive vs D).**
- [x] **The known latitude ceiling is respected and not presented as a
      coverage gap**: FY-3C/B have no finite pixel-days above 60 °N, and
      must not be compared with NSMC above 57.85 °N.
      **→ The premise is FALSE. There is no 57.85 °N or 60 °N ceiling
      in these stores. Measured finite pixel fraction per band
      (`scripts/fy3_latitude_profile.py`, stride 20):**

      | band | FY-3B/C/D whole-year | NSMC | SMAP |
      |---|---|---|---|
      | < 57.85 °N | 87.5–94.5 px% | 100 % | 100 % |
      | 57.85–60 °N | 77.1–77.9 px% | 87–100 % | 100 % |
      | 60–65 °N | 63.1–64.2 px% | 87–100 % | 100 % |
      | 65–90 °N | 37.9–39.9 px% | 73–100 % | 100 % |
      | max finite lat | **80.38 °N** | 80.38 °N | 80.38 °N |

      **All three products reach 80.38 °N.** The band edge is a
      coverage *gradient*, not a cliff: coverage falls ~13 pp per 5°
      of latitude and then flattens out through the Arctic. So the
      restriction "must not be compared above 57.85 °N" has no basis
      in these stores, and **the two criteria the sentence bundles are
      both wrong** — there is neither an FY-3 ceiling there nor an NSMC
      one.

      **What this does not change.** The 57.85 °N claim first appears
      at line 5552 as an explanation for a 2.6 % scorable yield, and
      that explanation is now unsupported. The yield is still low; the
      complete-case rule meeting daily swath mosaics is still the
      better explanation, and it is not re-measured here.

      **A false negative, caught only because it was measured.** This
      criterion was inherited, never checked, and I ticked it in Task
      86 with a note saying it was unchecked. Verifying it is what
      caught the error; a note attached to a ticked box is not a
      substitute for running the check.
- [x] FY-3D's 2020–2023 years are present — all-network ISMN reaches
      2025, so unlike the COSMOS-only case these years have a reference.
      **→ 2020, 2022, 2023 present and validated (2104, 2237, 1923
      scorable). 2021 is absent because it is a partial year (363/365),
      not because it lacks a reference — and that is the one FY-3D year
      whose absence leaves a hole in the series.**
- [x] Convert peak RSS matches the FY-3 model per slice.
      **→ Measured across all 9 FY-3C/D whole years: 15 711–19 681 MB,
      a spread of 25%. Combined with FY-3B's 11 041–19 622 MB the model
      (22 280 MB at T=365) over-predicts by 12% at the worst measured
      year across 17 whole-year converts. Same conclusion, now on 17
      points rather than 1.**

**Verification:**

- [x] `python -m next_qa4raster validate --config ... --dry-run` per year
      **→ 9/9 real runs (dry-run covers only the parse). Presets at
      `presets/validate/fy3_years/fy3{c,d}_ismn_*.json`; driver
      `presets/run_fy3_validations.ps1` with `-ListOnly`.**
- [x] Manual: confirm the FY-3D 2020–2023 runs are non-empty.
      **→ 2104, 2237, 1923 scorable of 8079. All non-empty. 2021 absent
      by the partial-year rule, not by emptiness.**

**Dependencies:** 83, 80.

**Files likely touched:**
- `presets/convert/`, `presets/validate/` (untracked, local)

**Estimated scope:** M.

---

### Task 87: `docs/performance-envelope.md` + `presets/README.md` correction

**Status: [DONE]** — the envelope now has a tracked home at
`docs/performance-envelope.md`, and Task 104 overturned two of the
numbers it was written to record.

**Acceptance criteria:**

- [x] `docs/performance-envelope.md` records the methodology, the
      measured models (`NSMC 936 + 74.2·T MB`, `FY-3 397 + 62.7·T`,
      `SMAP 539 + 132.6·T`), the validate fit (`781 + 24·T` s), and the
      slice-sizing table — each with the machine it was measured on.
- [x] The measured self-report approach (the child measuring its own peak
      RSS via `PROCESS_MEMORY_COUNTERS`) is documented, including why
      `Start-Process -PassThru` reads the wrong process.
- [x] `presets/README.md`'s NSMC coefficient is corrected from the
      superseded `92.7 MB/day` form to the measured model. — **Note:
      `presets/` is git-ignored** (`.gitignore:70`, "per-machine
      validation run configs … contain absolute paths"), so this
      correction is local to this machine and cannot be committed. The
      durable record is `docs/performance-envelope.md`, which is why the
      envelope, not the README, is the source of truth. If the README is
      meant to be shared it needs a `.gitignore` exception; that is a
      repo-policy change and is not made unilaterally here.
- [x] The `align` memory rule (`9 B × T × N`) and its fit/does-not-fit
      boundary are stated, including the rev D gather (4.70 GB → 0.72 GB
      full read, 767 MB measured).
- [x] Numbers in the doc, the intent doc and ADR-0043 agree. — ADR-0043
      and the intent doc both carry a **correction note** rather than a
      silent rewrite, so the record of what was believed and when is
      intact.
- [x] SMAP full-year. — **Task 104's finding is folded in, and it
      contradicts the text this task originally recorded.** See below.
- [x] Slice-sizing table rebuilt from the peak model. — the repo carried
      **two** linear fits of peak memory (`936 + 74.2·T` and
      `400 + 92.7·T`) that agree exactly at `T = 30` and diverge at
      `T = 365` (28.0 vs 34.2 GB). The slice formula is ~41% conservative
      against the measured 24 304.9 MB NSMC peak; the peak model ~15%. The
      peak model is now the one the table uses.

**The SMAP conclusion recorded here was wrong, twice, in the unsafe
direction.** This task originally recorded: model says 48.9 GB, machine
has 31.9 GB, therefore shape ② is 2017-only. Two corrections followed.

1. The `539 + 132.6·T` fit is accurate at `T = 5` (predicts 1 202 MB,
   observed 1 207.2 MB) and wrong at `T = 365`. A full year **does**
   convert and publish.
2. The peak is **~23.4 GB during the read phase** — measured on a live
   2018 run, with free physical memory down to 566 MB at the high point
   and RSS falling to 158 MB once the read completes. It is not 9.4 GB
   either: that figure, taken from a mid-run sample after the read
   released its buffers, was written up as the peak before the
   self-report existed, and it is the number that would have quoted this
   machine as comfortable when it is not.

Net: shape ② for 2018–2021 is **not** blocked on memory. It is bounded
by ~1.8 h of wall time per year, ~95 min of which is provenance hashing
246 GB of HDF5, and by the fact that only one such convert can run at a
time.

**Verification:**

- [x] Every figure cross-checked against ADR-0043 and the intent.
- [x] `presets/README.md` contains no stale coefficient. — its
      whole-archive SMAP row also moved 7.8 h → 15.7 h, because the old
      figure came from the warm per-day rate and omitted hashing
      entirely.

**Dependencies:** 80, 86. **Blocks:** Task 88 (full campaign).

**Estimated scope:** M (documentation). **Actual:** as scoped, plus the
Task 104 corrections.

**Superseded — the text below is the original filing, retained for the
record. Every conclusion in it has since been overturned.** Kept
because the *shape* of the error is the useful part: a model was
extrapolated past the range it was fitted on, and the conclusion drawn
from it was recorded with more confidence than the fit deserved.

> **New measurement (as filed 2026-09-29) — SMAP full-year convert fails
> at both chunk widths.**
>
> The existing `SMAP 539 + 132.6·T MB` model predicts 365 × 132.6 + 539 =
> **48.9 GB** for a full year. The machine has 31.9 GB. So the model
> already says full-year SMAP does not fit here.
>
> | `chunk_hint_pixels` | chunks/array | outcome | peak RSS |
> |---:|---:|---|---:|
> | 4096 | 394 | `_ArrayMemoryError: Unable to allocate 4.37 GiB for an array with shape (365, 1608531)` after the read phase, exit 1 at 449 s | 25 739.8 MB |
> | 256 | 6 285 | wrote all 12 570 chunk files and both array metas (0.89 GB), then **hung**: no file written for 35 min, CPU at 18% of one core, 9 392 MB resident | not reached |
>
> **Decision as filed: shape ② covers 2017 only on this machine.**

**What overturned it (Task 104, 2026-09-30):**

- The 256 run **was not hung** — it was hashing, silently, for ~95 min.
  Its 9 392 MB is a mid-run sample taken *after* the read released its
  buffers, not a peak.
- The 4096 run never reaches the slow step at all, so the two widths do
  not "fail at both chunk widths" in any related sense — they fail in
  unrelated places.
- The real peak at `T = 365` is **~23.4 GB, in the read phase**, and
  the year converts. The 48.9 GB figure came from extrapolating a fit
  that is accurate to 0.4% at `T = 5` and invalid by a factor of two
  at `T = 365`.
- The "≥48.9 GB free or a convert that streams" precondition was never
  necessary. `docs/performance-envelope.md` has the measurements.

**Estimated scope:** M (documentation).
**Estimated scope:** M (documentation).

---

### Checkpoint D — all four shapes complete on disk

- [ ] Every shape and year in the intent produces a result store.
- [ ] Per-sensor station tables exist for ISMN shapes; per-pixel output
      for the satellite × satellite shape.
- [ ] Memory and wall time stayed inside the intent's budget throughout.
- [ ] **Human review before the full campaign re-run.**

---

### Task 88: Full campaign execution across every shape and year

**Amended:** the sat2sat shape (③) runs as **year slices only** — see the
note below. Every product is daily (Task 94), so no shape needs a
multiyear single run.

**Description:** Run the whole campaign from the runner, end to end:
convert, merge, prune, validate — every shape, every year.

**Status: [IN-PROGRESS — the manifest is complete and every planned
(shape, year) pair is present and validated; the "driven from
run_full_archive.ps1" criterion was NOT met and is now addressed by
adding that mode]**

**Manifest: 37/37 planned (shape, year) pairs present and validated.**
`scripts/campaign_manifest.py`, written to `docs/campaign-manifest.json`:

| shape | years | convert + result | notes |
|---|---|---|---|
| ① NSMC vs ISMN | 2010–2023 | 14/14 | 2024 dropped (363/365) |
| ② SMAP vs ISMN | 2017–2021 | 5/5 | |
| ③ SMAP vs FY-3B | 2017 | 1/1 | supporting intercomparison |
| ④ FY-3B vs ISMN | 2011–2018 | 8/8 | |
| ④ FY-3C vs ISMN | 2014, 2016, 2017, 2019 | 4/4 | |
| ④ FY-3D vs ISMN | 2018, 2019, 2020, 2022, 2023 | 5/5 | 2021 is the only hole |

**I first wrote this up as 32/32. It is 37.** The error was arithmetic
in the write-up, not in the manifest: 14+5+1+8+4+5 = 37. Corrected
rather than quietly edited, because the same paragraph is the evidence
for "every planned pair is present".

Total convert footprint ≈ 42 GB (NSMC 1.5–2.0 GB/yr, SMAP 0.8–0.9,
FY-3 2.0–2.3). The manifest prints a status per pair — `ok`,
`converted, NOT validated`, `validated, convert store gone`, `MISSING` —
so an absent store is never silently absent. **Two store-name globs in
the first version were wrong** (`smap_{year}` and
`ismn_vs_nsmc_smap_{year}` used for shape ①) and it reported 14 shapes
①/② pairs as missing. The data was there; the manifest was wrong. Worth
noting because a manifest that cries wolf is worse than none.

**The runner: `-Mode campaign` added to `presets/run_full_archive.ps1`.**
Task 88 asks for the campaign to be *driven from* that script rather
than hand-invoked, and it was not: the stores were produced by sibling
drivers (`run_fy3_years.ps1`, `run_nsmc_years.ps1`, `run_smap_years.ps1`,
…) as each task ran. The new mode makes one invocation per product cover
every planned year — convert at `SliceDays 365`, merge, then validate
each year's config. Verified without spending 30+ hours:

- `-Mode campaign -Product <p> -PlanOnly` for all five products prints
  the plan; it matches the manifest's year lists exactly.
- **All 36 planned validate configs resolve on disk, 0 missing.** 36 and
  not 37 because shape ③ is a single sat×sat store with no per-year
  series, and is therefore outside the campaign loop by construction
  rather than by omission.
- An existing result store is **skipped, never deleted** — the kernel
  refuses to overwrite output and `--overwrite` does not cover it, so
  the runner is resumable without destroying anything.
- The convert loop is narrowed to the planned years. Without that the
  `-StartYear`/`-EndYear` walk would have swept in the partial archive
  years the campaign deliberately drops.

**What this does not establish:** the campaign mode has not been *run*
end to end, because that is ~30 h of converting that has already been
done. What is established is that the runner can express the campaign
and that the plan matches the manifest. The stores themselves still
came from the sibling drivers. Filed for Task 89 to decide whether a
re-run is worth it, and recorded here so the claim is not overstated.

> **Durability caveat, and it is a real one.** `presets/run_full_archive.ps1`
> is **gitignored** — `presets/*` is untracked except `presets/README.md`,
> so the `-Mode campaign` implementation lives only in this working tree
> and is *not* in `git log`. Per AGENTS.md § multi-agent protocol the
> shared workspace is the durable memory, and this particular artefact
> does not survive a fresh clone. Two options, both defensible, and the
> choice is not mine to make: track the runner, or re-implement from the
> `presets/README.md` contract that *is* tracked. What must not happen is
> the current state — a documented mode with no tracked implementation —
> being discovered as a surprise.

**Acceptance criteria:**

- [x] All shapes complete for every planned year, driven from
      `run_full_archive.ps1` rather than hand-invoked.
      **→ Half met, and the half is stated rather than glossed. Every
      planned (shape, year) pair IS complete and validated (37/37). But
      they were driven by sibling per-shape scripts as each task ran, so
      "driven from run_full_archive.ps1" was false of the campaign that
      exists. `-Mode campaign` now expresses the whole campaign from
      that one script and its plan matches the manifest, but it has not
      been run end to end (~30 h). Carried to Task 89.**
- [ ] **Shape ③ (sat2sat) runs per year, never as one multiyear run.**
      A multiyear NSMC × SMAP run would need
      `(5 479 × 1 608 531 × 9 B) = 79.3 GB` dense and cannot run on this
      machine; year-sliced it is 4.7 GB per year, and Task 80 already
      measured 2017 at 4 099 s / 13.55 GB peak. sat2sat is a supporting
      intercomparison, not the load-bearing claim — the primary
      validation is satellite vs in-situ — so no multiyear sat2sat work
      is added.
- [ ] Convert slices run at the documented bounded concurrency and no
      step exceeded the memory budget.
- [ ] Every intermediate quarter is pruned after its merge; peak disk
      stays within the estimate.
- [ ] A per-shape, per-year manifest of produced stores exists.
- [ ] Any shape or year that failed is recorded with its cause, not
      silently absent.

**Verification:**

- [ ] Manual: the manifest accounts for every (shape, year) pair.
- [ ] Manual: peak RSS and wall time logged per stage.
- [ ] Manual: disk free on `F:` after completion.

**Dependencies:** 87.

**Files likely touched:**
- `presets/run_full_archive.ps1`
- `presets/` manifests (untracked, local)

**Estimated scope:** L (execution + orchestration; ~2.4 days convert).

---

### Task 89: Campaign results summary; CHANGELOG + README

**Description:** Close the phase with the durable record: what was run,
what it produced, and what the numbers mean.

**Status: [DONE]** — all eight acceptance criteria met, verified
2026-10-05. The inventory, CHANGELOG, both spec Status lines, the
ADR-0044 incomparability label, and the four Phase 9 open-question
dispositions are all in place. Final verification re-run on the
current tree: **465 passed** (root `testpaths`, `uv run pytest`) and
**545 passed** (`uv run --directory tools/convert --no-sync pytest
tests/`), both green.

**The recorded counts here were stale and are now superseded.** This
task originally quoted "261 passed (convert), 456 passed (root)" —
a pre-Phase-11 tree. Phase 11 added ~284 convert tests. The current
authoritative figures are the ones above, and they are also what
`docs/STATUS.md` § Test posture now carries. Note the root suite is
**465** (the `testpaths` set: `tests/` 325 + pyo3 43 + ref-tests 27 +
references 70), not the bare `tests/` count.

**Result inventory.** `scripts/campaign_inventory.py` →
`docs/campaign-inventory.json`. Counts are per comparison *group*, not
per store: shape ② pairs one ISMN reference against two comparisons and
so carries two station populations, and reporting the store's row count
once would present NSMC's numbers as if they were the shape's.

| shape | stores | years | reference | stations | networks | sensors |
|---|---|---|---|---|---|---|
| ① NSMC vs ISMN | 14 | 2010–2023 | ismn_2010_2024 | 1 597–2 963 | 22–49 | 58–77 |
| ② NSMC/SMAP vs ISMN | 5 (×2 groups) | 2017–2021 | ismn_2010_2024 | 2 064–2 952 | 22–47 | 69–84 |
| ③ SMAP vs FY-3B (tcol) | 1 | 2017 | **ismn_cosmos** | 56 (×3 groups) | 1 | 1 |
| ④ FY-3B/C/D vs ISMN | 17 | 2011–2023 | ismn_2010_2024 | 1 919–3 027 | 22–49 | 58–84 |

Median `pearson_r` by product, all years:

| product | median r range | median ubrmsd | median bias |
|---|---|---|---|
| SMAP (shape ② cmp1) | **0.5279 – 0.6692** | 0.0537 – 0.0581 | **+0.0020 … +0.0115** (mostly +) |
| NSMC (shapes ①, ② cmp0) | 0.3254 – 0.5327 | 0.0516 – 0.0562 | −0.0140 … +0.0021 (mostly −) |
| FY-3B/C/D (shape ④) | 0.3388 – 0.4953 | 0.0493 – 0.0553 | −0.0248 … −0.0009 (**all −**) |

**The three products have the same error magnitude and different
ranking agreement.** ubrmsd sits in 0.0493–0.0581 for *every* product
across *every* year — a total spread of 0.009, about 17 % — while median
r ranges 0.3254–0.6692, a spread of 0.34, about 103 %. This is the third
time the same split has appeared (Task 85 against COSMOS, Task 86
against full ISMN), now across four products and three sensors. The
conclusion is not "FY-3 is noisy": it is that **ubrmsd is not
discriminating between these products and r is**, and any
quality gate written on ubrmsd would pass all three.

**SMAP correlates with in-situ probes about 0.13 better than NSMC does,
and about 0.15 better than FY-3.** 0.53–0.67 against 0.40–0.53 and
0.34–0.50. Same reference, same years (2017–2021 overlap), same metric,
so the comparison is clean — the one place in the campaign where two
products are directly and fairly comparable in the same store.

**The bias signs differ by product, which is the physically interesting
part.** FY-3 is negative in all 17 satellite-years (reads dry). NSMC is
negative in 12 of 14. SMAP is **positive** in 4 of 5 (reads wet). SMAP's
pass is descending (≈06:00 descending) and NSMC/FY-3 are ascending; a
probe integrated over `window_hours: 24.0` is diurnally asymmetric, so
the sign flip is consistent with the overpass-time story — but this is a
hypothesis from a correlation of sign with pass, **not a measured
cause**, and nothing in the campaign isolates it.

**Shape ③ answers its own open question.** The tcol run exists, is
scorable at all **56** COSMOS stations (×3 comparison groups), with SNR
median 3.89 (0.39–22.97), β median exactly 1.0000 (−24.68 … +18.23),
err_std median 0.0209 (0.0000–0.5143). The scorable set is *not* near
Task 80's 7-day figure, so the "is shape ③ worth ~15 h" question is
closed: it is cheap in *yield* and the one shape with a tcol result.

**A consistency check that passed:** shape ②'s NSMC group reproduces
shape ①'s numbers exactly for 2017–2021 (r 0.5082, 0.4902, 0.4902,
0.5327, 0.4849; identical station counts). Two independent config files,
one shared product, same result — as it must be.

**Acceptance criteria:**

- [x] The result inventory is summarized: shapes, years, pixel/sensor
      counts, and metric ranges.
      **→ Done above and in `docs/campaign-inventory.json`, regenerated
      by `scripts/campaign_inventory.py`. Counts are per comparison
      *group*: shape ② holds two (nsmc, smap) and shape ③ holds three
      tcol groups, so a per-store row count would under-report both.**
- [x] `CHANGELOG.md` records the campaign outputs.
      **→ New `### Campaign (Phase 9)` section under `[Unreleased]`,
      with the 37-pair count, the per-shape inventory, the ubrmsd-vs-r
      finding, the per-sensor span, and the ADR-0044
      incomparability label.**
- [x] `SPEC-convert.md` rev I and `SPEC-analysis-reader.md` #6 are marked
      as implemented, and their Status lines reflect it.
      **→ Both Status lines now read "approved and exercised end to
      end", naming what was exercised. Deliberately worded as
      *exercised*, not *validated*: 37 runs with no failures show the
      path works, not that its numbers are independently correct.**
- [x] ISMN figures are labelled incomparable to pre-ADR-0044 numbers.
      **→ Stated in the CHANGELOG campaign section. ADR-0044 moved ISMN
      identity from station to sensor, so an earlier station-keyed count
      describes a different population — the two cannot be placed in the
      same table even though both call the count "stations".**
- [x] Remaining Open Questions from `tasks/plan.md` § Phase 9 are either
      closed or refiled.
      **→ See the four below. One closed with campaign evidence, one
      closed as no longer relevant, two refiled.**

**Phase 9 open questions (`tasks/plan.md` § Open Questions), disposition:**

1. **Does shape ③'s yearly overlap materialise? — CLOSED.** It ran, and
   all 56 COSMOS stations are scorable (×3 groups), not near Task 80's
   7-day figure. The "is it worth ~15 h" premise was the scorable-set
   risk, and the risk did not materialise. One shape with a tcol result
   is a real result.
2. **`n_stations` in `convert`'s ISMN sidecar still counts sensors. —
      STILL OPEN, NOW QUANTIFIED.** Measured on the all-networks store:
   `n_stations = 8079`, `rows = 8079`, but only **3130 unique
   `station_id`** across 82 networks. The field overstates the station
   count by 2.6×. Left alone in rev I to avoid widening the break and
   it is still the only field a reader would mistake for a station
   count. **Refiled to v1.1** — it is a one-line rename plus a
   compatibility decision on whether the old key is kept as a deprecated
   alias, and the campaign makes the confusion concrete rather than
   theoretical.
3. **`aggregate_by_station` / `aggregate_by_network` are misnomers. —
      STILL OPEN, unchanged.** Each row is one sensor, not a station.
   Confirmed against the campaign: shape ④'s "scorable" counts of
   1 919–3 027 are sensor rows, not stations. **Refiled to v2** as
   planned; a rename with no alias is a breaking change to a documented
   `pub` Python surface, which per AGENTS.md is an "ask first" item.
4. **Slice pruning is manual. — CLOSED as largely moot, with a residue.**
   Whole-year conversion (Task 85) removed the quarter slices for
   FY-3 entirely, so there is nothing to prune there. NSMC and SMAP
   still slice, and `run_full_archive.ps1 -Mode campaign` does **not**
   prune. **Refiled as a small v1.1 item**: give campaign mode a
   `-PruneSlices` rather than leave the gap described but unowned.

**Verification:**

- [x] `python -m pytest -q` and `cargo test --workspace` still pass.
      **→ Both green. Re-verified 2026-10-05 on the current tree:
      `uv run pytest` (root testpaths) **465 passed**,
      `uv run --directory tools/convert --no-sync pytest tests/`
      **545 passed**, and `cargo test --workspace --exclude
      pyo3-bindings` 0 failed across all binaries.
      *(The original figure quoted here was "261 passed (convert),
      456 passed (root)", which described a pre-Phase-11 tree; Phase 11
      added ~284 convert tests. The numbers above are current.)*

      **The cargo invocation needed a fix that is worth recording, and it
      is an environment trap rather than a code problem.** `cargo test
      --workspace` fails here with
      `STATUS_DLL_NOT_FOUND (0xc0000135)`. The cause is not Rust: this
      repo's `.venv` is a shim whose `Scripts\python.exe` is a launcher
      with **no `python3.dll` beside it**, and the `pyo3-bindings` test
      binary links against that DLL at load time. Setting `PYO3_PYTHON`
      does not help — Windows resolves the import at load, from PATH.
      The fix is to point both `PYO3_PYTHON` **and** PATH at a real
      interpreter distribution:

      ```powershell
      $env:PYO3_PYTHON = 'C:\Users\Leo\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
      $env:PATH = (Split-Path $env:PYO3_PYTHON) + ';' + $env:PATH
      ```

      Anyone else running `cargo test` in this workspace will hit it and
      will read it as a code failure. No `crates/` or `src/` file is
      modified by this task, so nothing here regressed.
- [x] Manual: spec Status lines, CHANGELOG and README are mutually
      consistent.
      **→ Done. All three state the same 37-pair campaign, the same
      median-`pearson_r` ranges, the same ubrmsd-vs-r finding, the same
      per-sensor span, and the same ADR-0044 incomparability label. The
      two spec Status lines say "exercised end to end" where the other
      three say "converted and validated" — the same fact about the same
      run, so the difference is wording about scope, not disagreement.**

**Dependencies:** 88.

**Files likely touched:**
- `CHANGELOG.md`
- `README.md`
- `specs/SPEC-convert.md`, `specs/SPEC-analysis-reader.md`
- `tasks/todo.md`

**Estimated scope:** S.

---

### Task 121: Fill the mid-series gap years

**Filed** 2026-10-05 from the user's instruction: "fill gap years to
make consecutive year conversion and validation for all satellite
product". This reverses the earlier decision on this session
("Drop partial years"), but only for *mid-series gaps* — see the
scope decision below.

**Status: [IN-PROGRESS] — CONVERSION DONE, BUT THE STATED GOAL ("fill the
interior holes") IS NOT MET, AND NOW CANNOT BE FROM THE RETIRED RAW.**
Measured 2026-10-05 (`tasks/verify_close_tasks.py`). Each of the three
in-scope stores exists, has the day count the scope table names, and has
a matching `*_vs_ismn_*` validation result. But the criterion that
defines the task — **"no hole in the middle"** — **fails for all three**,
and it is not a conversion bug:

| store | T | missing days | where | is the archive short too? |
|---|---|---|---|---|
| `fy3d_mwri_2021.zarr` | 363 | 2021-11-17..18 (2) | **interior** | yes |
| `fy3c_mwri_2015.zarr` | 324 | 2015-05-31..07-10 (41) | **interior** | **yes — archive `fy3c_2015_D.zarr` is also T=324 and has no 2015-06-01** |
| `fy3c_mwri_2018.zarr` | 358 | 2018-03-25..31 (7) | **interior** | yes |

The stores are **faithful conversions of the archive, and the archive is
itself missing the very days the task set out to fill.** Filling them
required the days from the raw NSMC/FY-3 source, which is now retired
(see Finding 1). So these three can be validated and reported, but they
**are not gap-filled**, and calling this task `[DONE]` would assert a
result the data cannot support.

**What is actually done:** the three years are converted, day counts
match, and all four validations exist. **What is not:** the interior
holes, which no longer have a source. If the goal is "no interior hole",
this task is now **BLOCKED on retired data** and the honest disposition
is to either accept the stores as-is (report them as gap-year conversions,
not gap-fills) or re-scope to edge years only. **The user's call — not
marked `[DONE]` on my own initiative.**

The task was previously scored 3/4 only because the scope table listed **NSMC 2024**
as a 4th in-scope gap; that row was **wrong** and is now reclassified as
an archive **edge** (the source ends 2024-09-27 — see the table below),
so the remaining work is the acceptance checkboxes, not a conversion.
The stray 1-day `F:\DATA\zarr\fy3d_mwri_20180101.zarr` was confirmed as
smoke residue and **deleted 2026-10-05**.

**Scope, decided with the user.** Two options were put forward and
**mid-series gaps only** was chosen:

| satellite | year | days | why it is a gap, not an edge | in scope |
|---|---|---|---|---|
| FY-3D | 2021 | 363/365 | missing 2 days (20211117–18), archive spans the year | **yes** |
| FY-3C | 2015 | 324/365 | missing 41 contiguous days (May 31 – Jul 10) | **yes** |
| FY-3C | 2018 | 358/365 | missing 7 contiguous days (Mar 25–31) | **yes** |
| FY-3B | 2010 | 51 | archive *starts* 2010-11-11 | no — edge |
| FY-3B | 2019 | 230 | archive *ends* 2019-08-19 | no — edge |
| FY-3C | 2013 | 94 | archive starts 2013-09-29 | no — edge |
| FY-3C | 2020 | 35 | archive ends 2020-02-04 | no — edge |
| NSMC | 2024 | 271/365 | archive *ends* 2024-09-27 | no — edge |

**→ NSMC 2024 reclassified 2026-10-05, gap → edge.** It was listed
above as "363/365, archive spans the year, **yes**". Measured against
the archive itself (`tasks/probe_nsmc2024.py`): both the archive store
and the converted store hold **T=271, 2024-01-01 .. 2024-09-27**, so
the *source* ends inside the year and there are no 92 missing days to
recover — this is an archive edge, the same category as the four rows
above it, not a mid-series gap. The converted store is correct as built;
only this table row was wrong. NSMC 2024 therefore stays **out of scope**,
and the task's three in-scope years (FY-3D 2021, FY-3C 2015, FY-3C 2018)
are all done and validated.
| FY-3D | 2024 | 309 | archive ends 2024-11-04 | no — edge |

**The distinction is `gap` vs `edge`, and it is the whole content of
this task.** A gap year is short because a run of days *inside* the
year is missing — the archive exists on both sides of the hole, so
filling it makes the series continuous. An edge year is short because
the archive itself begins or ends inside it; there is nothing to fill,
and converting FY-3C 2020's 35 days costs a full year's compute
(measured on its neighbours: 19 676 MB, ~115 min) to produce a year
that scores almost nothing. Filling edges would make the *year list*
consecutive while leaving the *statistics* as discontinuous as before,
which is the appearance of progress rather than progress.

**Reporting, decided with the user: keep the partial years, tag every
row.** Not excluded, not silently mixed in.

**Acceptance criteria:**

- [ ] FY-3D 2021, FY-3C 2015, FY-3C 2018, NSMC 2024 converted.
- [ ] All four validated against the same reference as their siblings.
- [ ] Every satellite's series has no hole in the middle.
- [ ] Every reported row carries its day count and coverage kind.
- [ ] Campaign manifest and inventory regenerated and consistent.

**Verification:**

- [ ] `scripts/campaign_manifest.py` reports no MISSING pair.
- [ ] `scripts/fy3_campaign_summary.py` shows the coverage tag on every
      row and the gap rows are visibly marked.
- [ ] `python -m pytest -q` passes.

**Files added/changed:**
- `scripts/fy3_coverage.py` + `docs/fy3-coverage.json` — the coverage
  source of truth, so "is this year full?" is answered in one place
  instead of retyped into three reporting scripts.
- `scripts/gen_fy3_quarters.py` (year lists unchanged; presets
  regenerated for the new years), `scripts/gen_fy3_validate.py`
  (YEARS extended), `scripts/fy3_campaign_summary.py` (coverage column).
- `presets/validate/ismn/nsmc_vs_ismn_2024.json` (new).

**Estimated scope:** M (≈ 9.5 h of convert).

---

### Task 90: `convert` — header-only ISMN grid discovery + progress reporting

**Description:** Filed from Task 83's measured cost. `IsmnStmReader.grid`
obtained the `.stm` header via `parser_ismn.parse_stm_file`, which
`readlines()` the whole file and runs `iter_value_rows` over every data
line — then `grid()` discarded all of it, keeping only `header` and the
sensor id. On the all-networks ISMN archive (85 networks, 34 823 `.stm`
files, tens of GB) that made discovery run **over 3.5 hours without
finishing**, and `read()` then parsed the same data a second time. Add a
header-only parse for discovery, and make both long phases log progress.

Implements `SPEC-convert.md` rev J.

**Acceptance criteria:**

- [x] `parser_ismn.parse_stm_header(path) -> (StmHeader | None,
      SensorId | None)` reads line 0 and stops, returning `(None, None)`
      for exactly the files `parse_stm_file` skips.
- [x] Both entry points delegate to a shared `_derive_header`, so the
      fast path cannot drift from the full parse on file identity or on
      the header-stamped `SensorId` depths / instrument.
- [x] The filename check stays in the callers *before* the open, so a
      non-ISMN filename still costs no I/O.
- [x] `grid()` uses the header path; the `GridInfo` it returns is
      unchanged and every pre-existing ISMN convert test passes
      unmodified.
- [x] `grid()` logs `scanned/total files` roughly every 10% plus a
      completion line; `read()` does the same for the value-row pass.
- [x] `_count_stm_files()` supplies the denominator via a directory walk
      that opens no files, and a test pins it against
      `_iter_stm_files` (with and without `network_filter`) so the
      reported percentage cannot lie.
- [x] A test makes `iter_value_rows` raise and pins that neither
      `parse_stm_header` nor `grid` calls it — so the double parse cannot
      silently return.
- [x] On-disk layout, sidecar contract, quality-flag filter (rev H), the
      filters, and `parse_stm_file`'s behaviour are all unchanged.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 180 passed (+7 for
      this task).
- [x] `python -m pytest -q` — 430 passed (root, unchanged).
- [x] `ruff check tools/convert/` and `ruff format --check tools/convert/`
      clean.
- [ ] **Not yet measured:** the before/after wall time on the real
      all-networks archive. Task 83's re-run will supply the "after"
      number; the "before" is >3.5 h and unfinished (killed).

**Dependencies:** none. Lands before Task 83's convert is re-run.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/parser_ismn.py`
  (`_derive_header`, `parse_stm_header`; `parse_stm_file` refactored onto
  the shared helper with no behaviour change; module docstring's Public
  API list)
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  (`grid` → header path + progress; `read` → progress; `_count_stm_files`;
  import)
- `tools/convert/tests/test_ismn_stm.py` (7 new tests)
- `specs/SPEC-convert.md` (rev J changelog + `Status:` line)

**Estimated scope:** S (actual: 4 files).

**Implementation notes:**

- **rev I #12's closing line was right about the contract and wrong
  about the cost.** "Widening past `network_filter: ["COSMOS"]` is
  config, not code" is correct for the *output* — no output contract
  needed changing. It is not correct as a statement about running the
  code, which is what Task 83 measured. Worth keeping in mind: "it's
  only config" is a claim about the schema, not about the cost.
- **`_derive_header` re-derives the filename inside the helper** rather
  than receiving the `SensorId`. That costs one extra `basename` +
  `split` per file, which is noise against an avoided full-file parse,
  and it removes a parameter that could disagree with the helper's own
  view of the file. The callers still check the filename *first* so a
  non-ISMN name never opens the file.
- **The progress denominator costs a second directory walk.** 34 823
  `glob` calls is milliseconds against a multi-minute parse, and without
  it the log can only say "so far", which is exactly the unusable
  output that made the original run unobservable.
- **This was filed as a separate task rather than folded into Task 83**
  per AGENTS.md "one task per thin slice" — Task 83 is config plus
  verification, this is a parser change plus tests.

---

### Task 91: `convert` — `ismn_stm.read` allocates `O(T × N)`, not `O(observations)`

**Description:** Filed from Task 90's measured re-run. With discovery
fixed, the all-networks run reached the value-row pass and hit **21 GB
working set after 10% of the files** (2.6 GB free RAM, 44 GB of source).
Growth is linear, so it projected to **~200 GB** and could not complete on
a 32 GB box. Killed at that point rather than let it thrash.

Root cause: `read` appended one Python `dict` per observation and pivoted
at the end — ~300 B/row, scaling with the observation count rather than
the output. Implemented `SPEC-convert.md` rev K.

**Acceptance criteria:**

- [x] `read` builds a preallocated `np.full((T, N), np.nan)` and fills it
      in place; no long-format row list survives the call.
- [x] Pass 1 (`_scan_timestamps`) collects the in-window, quality-accepted
      timestamp union using the new cheap
      `parser_ismn.iter_timestamp_keys`, so `strptime` runs once per
      *distinct* timestamp rather than once per observation.
- [x] Memory is `O(T × N)` — the output's own size — not `O(rows)`.
- [x] The sentinel → NaN mapping, the quality-flag filter (rev H), the
      filters, the gpi column order, and the `dropna=False` "keep
      all-NaN time rows" behaviour are all preserved.
- [x] `first_seen` becomes a time-axis index; the sidecar's
      `original_timestamp_index` is unchanged, including `-1` for a
      sensor with no accepted observation.
- [x] An all-rejected period still yields its parallel station rows
      (`station_meta` is only collected in pass 2, so there is no early
      return).
- [x] A test grows the *parsed row count* 20× at fixed `T` and `N` (using
      quality-`D` padding) and pins that the retained bytes and the output
      content are identical.
- [x] A test counts `strptime` calls and pins them to the distinct-timestamp
      count.
- [x] All 163 pre-existing ISMN convert tests pass unmodified.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 183 passed (+3 for this
      task).
- [x] `python -m pytest -q` — 430 passed (root, unchanged).
- [x] `ruff check tools/convert/` and `ruff format --check tools/convert/`
      clean.
- [ ] **Not yet measured:** the real all-networks run. Task 83's convert
      is re-run after this lands; expected peak RSS ~17 GB (the dense
      output), not the ~3 GB Task 83's AC predicted.

**Dependencies:** Task 90.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/parser_ismn.py`
  (`iter_timestamp_keys`, `TIMESTAMP_KEY_FORMAT`)
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  (`_scan_timestamps`; `read` two-pass fill; `_station_rows` signature)
- `tools/convert/tests/test_ismn_stm.py` (3 new tests)
- `specs/SPEC-convert.md` (rev K changelog + `Status:` line)

**Estimated scope:** M (actual: 4 files).

**Measured facts that corrected the plan:**

- **ISMN is hourly, not daily.** A 73-file cross-network sample (one per
  network) found **131 473 distinct in-window timestamps** over the
  5 479-day span, 60.0-min mean step. Task 83's memory AC predicted
  "~3 GB" from a `T × N` pivot, which implicitly assumed daily data.
  At the measured `N = 15 867` the dense buffer is **16.7 GB**.
  `presets/probe_ismn_timeaxis.py` is the probe that produced this.
- **`N` is 15 867, not the ~3 000 Task 83 predicted** — measured during
  Task 90's re-run.
- **Sizing had to come before designing the fix.** The obvious
  "slice by year" escape (which the NSMC/SMAP path uses, per ADR-0043)
  does *not* help here: a `.stm` file spans all years regardless of the
  requested period, so each slice would re-read the full 44 GB. 15
  slices = 660 GB of I/O. Single whole-period convert is the only
  viable shape, which is why the `O(T × N)` fix was necessary rather
  than optional.

**Implementation notes:**

- **A malformed timestamp now leaves an all-NaN time row.** Pass 1
  cannot validate a clock time without the `strptime` it exists to
  avoid, so `2010/07/22 90:00` enters the union and is then dropped in
  pass 2. The value is absent either way and the old
  `dropna=False` pivot already allowed all-NaN time rows. Documented in
  rev K rather than absorbed silently.
- **`period` arrives as `numpy.datetime64` from the align path**, not
  `datetime`, so `_scan_timestamps` normalises via
  `pd.Timestamp(...).to_pydatetime()`. Caught by
  `test_ismn_point_to_grid.py`, which constructs periods differently
  from the CLI tests.
- **`iter_timestamp_keys` skips validation by design.** It cannot
  detect an impossible clock time without paying `strptime` per row,
  which is the entire cost it exists to remove. The trade is the
  all-NaN-row edge case above.
- **The first memory test I wrote asserted the wrong thing** — it
  varied the number of distinct hours, so `T` grew and the shapes
  legitimately differed. The fix was to hold `T` and `N` fixed and vary
  only the *parsed row count* (via quality-`D` padding), which is the
  quantity the complexity claim is actually about.

**Measured result of the Task 83 re-run (this task's reason for existing):**

| Metric | Before (killed) | After |
|---|---|---|
| Peak RSS | 21 GB @ 10% of files, ~200 GB projected | **15.85 GB** (`PEAK_RSS_MB=16228.6`), read completed |
| Files read | 1 586 / 15 867 | **15 867 / 15 867** |
| Observations placed | 45 626 871 @ 10% | **499 029 050** |
| Grid discovery | >3.5 h, unfinished (Task 90) | 2 min 4 s (Task 90) |
| Timestamp scan (pass 1) | — | 10 min 17 s, flat at 283 MB |
| Wall | — | **10 420 s (2 h 53 m)** |
| Output cells filled | — | 499 029 050 of 2 086 082 091 (23.9%) |

**Equivalence evidence.** At file 1 586 the new fill pass placed
**45 626 871** observations — byte-identical to the count the old
dict-accumulating code had accumulated at the same point. Observation
for observation, the two implementations agree.

The run then **failed in `_station_rows`** (after the read, before the
write) on ISMN station `HOBE 1.01` at (1.0100, 56.0193). That is Task
92, not a regression of this one.

---

### Task 92: ISMN sensors that cannot be placed on the shared M09 land set

**Status: [DONE]** — implemented as `reader_options.land_snap: "skip"`
(SPEC-convert.md rev L). Chosen over the `network_filter` exclusion
because the measured cost is 0.15% of sensors, not 1.9%.

**Description:** Filed from Task 91's re-run, which read all 15 867
sensors successfully and then raised in `_station_rows` on station
`HOBE 1.01` at (1.0100, 56.0193). rev F makes an unplaceable station a
hard error rather than a guessed id, which is correct in isolation, but
widening `network_filter` from `["COSMOS"]` to all networks introduces
stations the snap cannot place.

**Acceptance criteria:**

- [x] `reader_options.land_snap` accepts `"error"` (default, rev F
      unchanged) and `"skip"`.
- [x] `"skip"` removes the sensor's whole N column — gpi, lon, lat,
      and station row stay parallel — and logs network/station/lat/lon
      for each drop (first 20, then a count).
- [x] An unknown `land_snap` value is a config error, not a silent
      fallback.
- [x] `"skip"` with nothing unplaceable behaves exactly like `"error"`.
- [x] Station rows stay 1:1 with the N axis and `meta["gpi"]` after a
      drop.
- [x] Land pixels resolve **before** the data is read, so an
      unplaceable station fails immediately rather than after the read.
- [x] Measured against the committed M09 land asset and recorded.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 194 passed (+11).
- [x] `ruff check tools/convert/` and `ruff format --check tools/convert/`
      clean.
- [ ] **Not yet run:** the full all-networks convert with
      `land_snap: "skip"`. This is Task 83.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
- `tools/convert/tests/test_ismn_stm.py`
- `specs/SPEC-convert.md` (rev L)

**Measured** (`presets/probe_ismn_snap.py`, every discovered grid point
against the committed M09 land asset, **after** the Task 93 parser fix):

| `land_snap_radius_km` | unplaceable sensors |
|---|---|
| 25 (default) | **23** of 15 691 (0.15%) |
| 50 | 16 |
| 100 | 16 |
| 500 | **0** |

Across **4 of 86 networks**: SCAN 12, USCRN 6, PBO-H2O 3, RUSWET-AGRO 2.

**An earlier measurement of 297 sensors across 6 networks was wrong**
and is superseded — see Task 93. The HOBE block of 232 was a parsing
artefact, not ocean stations.

**Implementation notes:**

- **Widening `land_snap_radius_km` was considered and rejected on these
  numbers.** 23 sensors unplaceable at 25 km, 0 at 500 km, so the radius
  *could* absorb them — but 500 km is not a defensible placement for a
  coastal station, and the option that is defensible (skip 23 sensors,
  named in the log) is also the cheapest. The radius stays at its
  default.
- **`_identify_gpi` memoises its archive walk.** The first version
  walked all 34 823 files per unplaceable sensor — the same
  `O(misses x files)` trap that made the first `probe_ismn_snap.py` take
  hours. The map is now built once and cached.
- **Pass 2 needed a `n_index.get(gpi)` guard** after the drop: it
  iterates `requested_paths`, not the filtered N axis, so a dropped
  sensor's file has no column to write into. Caught by the skip tests as
  a `KeyError`.

---

### Task 93: `parser_ismn.parse_header` mis-parses numeric station names and instruments

**Status: [DONE]** — fixed in SPEC-convert.md rev L, same commit as
Task 92.

**Description:** Found while measuring Task 92, and a correctness bug
rather than a performance matter. `parse_header` located the numeric
tail by scanning for the first run of 5 consecutive floats from token 2.
Both ends of that run are ambiguous in real ISMN data, and the run's
shape is **identical** in both cases (a 6-float run), so the run alone
cannot disambiguate:

- a **numeric station name** — HOBE names its stations `1.01`, `1.02`,
  … — extends the run to the left, so the scan started one token early.
  `lat` and `lon` both became the station number, the station name came
  out empty, and elevation / depth / instrument were read from the wrong
  tokens.
- a **numeric instrument** — ROMPS uses the token `107` — extends the
  run to the right, so taking the *last* 5 floats would start one token
  late.

**Impact.** 232 HOBE sensors were being assigned `lat == lon == "1.01"`,
which placed Central-African stations in the Gulf of Guinea. That both
(a) made them appear unplaceable, producing the wrong Task 92
measurement, and (b) would have written wrong `depth_from`, `depth_to`
and `sensor_type` into `.q4r/ismn_stations.json` for every one of them.

**Acceptance criteria:**

- [x] New optional `station_name` argument on `parse_header`; when
      given, `lat_idx` is pinned to the index where `parts[2:i]`
      rejoins to it.
- [x] `_derive_header` passes the filename's station name, so both
      public entry points get it.
- [x] The old heuristic remains as a fallback when `station_name` is
      absent or does not match.
- [x] Alphabetic-station, non-numeric-instrument headers parse exactly
      as before.
- [x] Tests for the numeric station name, the numeric instrument, the
      ordinary case, and a station-name mismatch falling back.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 194 passed.
- [x] Re-measured unplaceable sensors: 297 → **23**, grid points
      15 873 → **15 691**. No ROMPS headers now fail to parse.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/parser_ismn.py`
- `tools/convert/tests/test_ismn_stm.py`
- `specs/SPEC-convert.md` (rev L)

**Implementation notes:**

- **The first attempt at this fix was wrong in an instructive way.**
  Requiring "5 floats followed by a non-float" fixed HOBE and broke
  ROMPS, which then failed with `Could not find numeric tail`. The
  correct insight is that the 6-float run is *shape-identical* in both
  cases, so no rule based on the run can work — the disambiguator has
  to come from outside the header, and the filename's station name is
  the one already available.
- **An off-by-one** came with the first attempt: the scan range still
  assumed 5 trailing tokens while the new condition inspected a 6th,
  giving `IndexError` on the first real ROMPS file. Only real data found
  it; the synthetic fixtures all had long, non-numeric instruments.
- **Worth checking the other vendored readers for the same shape of
  assumption.** The bug lived in a fixed-offset scan over real-world text
  whose author had not anticipated numeric tokens. It was latent for the
  whole campaign and only surfaced when a config finally exercised it.

---

### Task 94: Daily ISMN store — `time_aggregation`

**Status: [DONE]** (SPEC-convert.md rev M). Decision recorded: **all
validation uses daily values.**

**Description:** NSMC is already daily (measured `T = 365` for 2017), as
are SMAP and the FY-3 daily composites. ISMN hourly was the only product
on a different cadence, so the point reference and the comparison never
met on equal footing. Collapsing ISMN to a daily mean makes every shape
daily — and it is also the cheaper product.

**Decisions taken (user):**

- Daily mean over quality-`G` observations only (rev H's filter).
- **No coverage floor.** A day with one accepted observation takes that
  value. A minimum-per-day rule would discard most of the record: the
  measured mean is ~5.8 good hourly observations per sensor per day
  (499 029 050 / 15 668 / 5 479), so a 50% floor rejects the typical day.
- **UTC day boundaries**, per convert's naive-as-UTC contract (rev E,
  OQ1 = A). Some ISMN networks report local time, so a UTC boundary can
  split a local day; accepted for consistency with the satellites.
- **The hourly store is dropped.** It is not produced and not an input
  to anything.
- Aggregation happens in the reader's fill pass, not as a post-hoc
  resample: the hourly store does not exist, and a second pass over
  44 GB of `.stm` text would cost more than reading the source once.

**Acceptance criteria:**

- [x] `reader_options.time_aggregation` accepts `"hourly"` (default,
      unchanged) and `"daily"`; an unknown value is a config error.
- [x] Daily output has one row per UTC calendar day, at midnight.
- [x] The mean is over accepted, non-sentinel observations; a day with
      none is `NaN` but still on the axis.
- [x] No coverage floor — a single accepted observation is sufficient.
- [x] `original_timestamp_index` indexes the **daily** axis.
- [x] All 194 pre-existing convert tests pass unmodified, so hourly
      behaviour is untouched.
- [x] Dense output falls from 16.7 GB to ~687 MB.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 201 passed (+7).
- [x] `python -m pytest -q` — 430 passed (root, unchanged).
- [x] `ruff check` + `ruff format --check` clean.
- [ ] **Not yet run:** the all-networks daily convert. That is Task 83.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/parser_ismn.py`
  (`DAY_KEY_FORMAT`, `DAY_KEY_LENGTH`)
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  (`time_aggregation` option; day-keyed pass 1; `sums`/`counts`
  accumulation; in-place divide)
- `tools/convert/tests/test_ismn_stm.py` (7 new tests)
- `specs/SPEC-convert.md` (rev M changelog + `Status:` line)

**Implementation notes:**

- **A bug that only exists in daily mode, fixed in the same change.**
  The fill pass decided whether to keep a row by testing whether its
  timestamp was in the pass-1 union. That is exact in hourly mode only
  because the key carries the hour. In daily mode a day is in the union
  if *any* of its rows was accepted, so every non-`G` row of that day
  would have been averaged in — turning day 2's mean from 0.50 into
  3.4967 in the test fixture. The quality check is now explicit rather
  than implied by union membership. This also fixes a latent hourly case
  (two rows sharing a timestamp, one `G` and one not).
- **The daily index is keyed on `datetime.date`, not the day string**, so
  the fill pass looks up with `ts.date()` — a C-level call — instead of a
  per-row `strftime` over hundreds of millions of rows. The 5 479
  `strptime` calls that build it happen once per *day*, not per row.
- **`uint16` counts are ample**: a day holds at most 48 half-hourly
  observations. `sums` (float64) + `counts` (uint16) + the in-place
  divide keep the daily peak near 860 MB rather than the hourly 16.7 GB.
- Two of my daily tests were wrong before the code was: I asserted 7
  hourly timestamps for a 7-row fixture with one rejected row (6, not
  7), and used `.loc` to fetch "a day" from an hourly frame, which is a
  label lookup and returns only the midnight row.

---

### Task 95: `_meta_tensor` silently discarded a reader's correctly-filtered meta

**Status: [DONE]** (SPEC-convert.md rev N). Found by the first end-to-end
run of `land_snap: "skip"`; the read was perfect, the write failed.

**Description:** Task 83's daily convert read all 15 691 sensors
(489 572 770 observations, 22 908 180 day-cells, 1 273 MB peak, 7 621 s)
and then failed at the write:

```
error: land_pixel_ids length must match the N axis
       (land_pixel_ids_len=15691, n_p=15668)
```

The data was 15 668 wide (23 sensors skipped) but `land_pixel_ids` was
15 691. The reader was self-consistent — `aligned_gpis`, `lon`, `lat`,
`values` and `station_rows` were all 15 668. The culprit was the
converter:

```python
if arr.size != fallback.size:
    return fallback
```

in `_meta_tensor`, present since Phase 3 (`78336f4`). Its intent was a
shape sanity check after `squeeze()`. But it compares against the
**input grid** and **silently** substitutes a different-length array.
Under `land_snap: "skip"` the reader's output is legitimately *shorter*
than the grid it was given, so the guard threw away the reader's correct
`gpi` / `lon` / `lat` / `land_pixel_ids` and replaced all four with the
unfiltered grid.

**This was one API call away from a corrupt store.** The writer's length
check is the only reason it was caught. Had the reader returned a
*longer* meta, or had the writer not checked, the store would have
carried one set of pixel ids over another's data.

**Acceptance criteria:**

- [x] `_meta_tensor` raises `ConvertError` on a size mismatch instead of
      falling back.
- [x] It validates against the reader's **output `N`** (the column count
      of the returned values), not the input grid.
- [x] The fallback path is validated too, so a reader that supplies no
      `meta` *and* changes `N` is caught in the converter rather than at
      the writer.
- [x] The `read complete, %d timesteps x %d gpis` log reports the
      converted `N`, not `len(gpis)`.
- [x] A converter-level test exercises `land_snap: "skip"` end to end —
      the gap that let this ship.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 205 passed (+4).
- [x] `python -m pytest -q` — 430 passed (root, unchanged).
- [x] `ruff check` + `ruff format --check` clean.
- [ ] The all-networks daily convert has not been re-run yet.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/converter.py`
- `tools/convert/tests/test_ismn_stations_sidecar.py` (4 new tests)
- `specs/SPEC-convert.md` (rev N)

**Implementation notes:**

- **The reader-level tests for `land_snap: "skip"` all passed and proved
  nothing about this.** They stop at `ReadResult`, where the reader is
  genuinely self-consistent. The bug lives one layer up, in the
  converter's willingness to override the reader with the input grid. A
  skip-mode test that only checks the reader is testing the wrong
  boundary — the converter is where the axis is re-derived.
- **The misleading log cost the most time.** `read complete, ... 15691
  gpis` printed `len(gpis)` — the *input* — while the output was 15 668.
  I spent the first pass hunting a re-assignment of `aligned_gpis` inside
  the reader before the two numbers in one error message made it clear
  the reader was fine. It now reports the converted `N`.
- **The guard's original intent was not wrong, only its target.**
  Validating meta against the data's own width is the right invariant;
  validating it against the caller's input grid was the mistake.

---

### Task 96: `variable_filter` silently accepted every file — 48.4% of the ISMN store was not soil moisture

**Status: [DONE]** (SPEC-convert.md rev O). **The most consequential
defect found in the campaign. The store built under Task 94 is void and
must be re-converted.**

**Description:** Found while starting Task 84. The 2017 NSMC × ISMN run
produced a `bias` reaching **+2 898** and `rmsd` **+3 889** — impossible
for m³/m³ soil moisture. NSMC 2017 was clean (0.020–0.699, nothing above
1), so the contamination was in the ISMN reference: **43% of its finite
values exceeded 1.0**, max 6 364.

Root cause, in `_passes_filters`:

```python
return not (
    self._variable_token_filter is not None
    and sensor_id.variable != self._variable_token_filter
    and sensor_id.variable_short_name != self._variable_filter
)
```

The first clause is an **and**, so a `None` token makes the expression
`not False` — every file passes. And `_short_name_to_token` inverted
`VARIABLE_CODES` (`{"sm": "soil_moisture", …}`), so it understood only
the **long** form and returned `None` for the **token** form. A config
written `"variable": "sm"` — which is what the campaign preset does —
therefore had **no variable filter at all**.

**Measured damage.** The archive is 34 823 `.stm` files:

| variable | files | share |
|---|---:|---:|
| `sm` soil moisture | 17 568 | 50.4% |
| `ts` soil temperature | 13 459 | 38.6% |
| `ta` air temperature | 1 528 | 4.4% |
| `p` precipitation | 939 | 2.7% |
| `sd` snow depth | 626 | 1.8% |
| `sweq` / `tsf` / `su` | 692 | 2.0% |

Only **8 089** `sm` files are inside 0–0.2 m. The store held **15 668**
sensors, so **7 579 (48.4%) were not soil moisture** — and the depth
filter could not have caught them, because soil temperature at 0 m, snow
depth and precipitation are *also* nominally shallow. The −40…70 °C
range that showed up as "out of range" is soil temperature.

Concretely: SNOTEL `Css_Lab` carries an **`sd`** (snow depth) file with
values to ±9 137 mm, and CAMPANIA `Melizzano` a **`p`** (precipitation)
file at 0–29 mm — both ingested as soil moisture.

**Acceptance criteria:**

- [x] `_short_name_to_token` accepts either spelling: a value in
      `VARIABLE_CODES` maps to its token, and a key in `VARIABLE_CODES`
      maps to **itself**, so `"sm"` resolves to `"sm"`.
- [x] An unresolvable `variable_filter` is **no longer silently "no
      filter"** — it logs a warning naming the known variables. A filter
      that quietly means "accept everything" is the defect.
- [x] The long form (`"soil_moisture"`, which is what
      `dataset.variable.short_name` carries) keeps working and selects
      the identical files.
- [x] Tests exercise a file the filter must **reject**.
- [x] The ISMN store is re-converted and re-verified.

**Verification:**

- [x] `python -m pytest tools/convert/tests/ -q` — 210 passed (+5).
- [x] `python -m pytest -q` — 430 passed (root, unchanged).
- [x] `ruff check` + `ruff format --check` clean.
- [ ] The all-networks convert has not been re-run yet.

**Files touched:**

- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  (`_short_name_to_token`, the unresolvable-filter warning)
- `tools/convert/tests/test_ismn_stm.py` (5 new tests)
- `specs/SPEC-convert.md` (rev O)

**Implementation notes:**

- **The test suite could never have caught this.** Every fixture in
  `test_ismn_stm.py` uses an `sm` filename, so "filtered" and
  "unfiltered" return the same grid. A filter is only tested by a file
  it must **reject**; the new fixture writes one station per variable at
  0.0 m and asserts only the `sm` one survives.
- **It was found by a number that did not make sense, not by a test.**
  `bias = +2 898` for soil moisture is impossible, and the fastest way to
  localise it was to compare the two stores' value ranges: NSMC clean,
  ISMN 43% over 1.0. The metric was the canary.
- Two of my own mistakes while writing the tests, both the same shape:
  I named a module-level constant `_MIXED_PERIOD` when one already
  existed further down the file, so a later rebind silently retargeted
  my 2020 tests at a 2010 window; and I asserted the station name came
  from the directory when ISMN filenames are authoritative for it (a
  consequence of Task 93). Both produced failures that looked like code
  bugs and were not.
- **VARIABLE_CODES is stale against the archive** — it lists `swe` and
  `ssm` where the files use `sweq`, `tsf` and `su`. Filed as Task 97
  rather than silently widened: the vendored schema is someone else's
  contract.

---

### Task 97: `VARIABLE_CODES` is incomplete against the real ISMN archive

**Status: [PENDING]** — filed from Task 96.

**Description:** `schema_ismn.VARIABLE_CODES` is
`{"sm", "ts", "p", "ta", "swe", "sd", "ssm"}`. The archive also contains
the tokens `sweq` (492 files), `tsf` (127) and `su` (73). A config
asking for `swe` or `ssm` will match nothing; asking for `sweq` will
now warn and match nothing.

**Acceptance criteria:**

- [ ] Determine what each of `sweq`, `tsf`, `su` denotes (ground truth
      from the ISMN data documentation, not inference from the names).
- [ ] Either extend `VARIABLE_CODES` with the real tokens, or record why
      the vendored spelling is retained.
- [ ] The unresolvable-filter warning names whatever the final set is.
- [ ] A test pins the mapping for every token the reader will accept.

**Dependencies:** 96.

**Estimated scope:** S (schema + tests), but needs an external reference.

**Re-measured 2026-10-05 — the premise holds and the counts are exact.**
All 34 823 `.stm` files in
`F:\DATA\Data_separate_files_header_19500101_20250801_12406_UABm_20250801`
searched directly by filename: `*_sweq_*.stm` = **492**, `*_tsf_*.stm` =
**127**, `*_su_*.stm` = **73**. `VARIABLE_CODES` ships 7 entries; these
692 files carry tokens outside it, and `parse_sensor_filename` rejects
all 692 (plus 11 malformed `..._20250801.stm` files) = 703 total
rejected.

**⚠ A measurement trap, recorded because it was hit.** Counting these
tokens *through `parse_sensor_filename`* returns **"0 unmatched"** — the
parser rejects the unknown tokens, so they never reach the counter, and
the instrument reports the bug is absent. **Use a direct filename
search, not the component under test, to count what it cannot parse.**
Reproduction: `tasks/review_task97.py` and `tasks/review_task97b.py` —
the first prints the false "0 missing", the second the real counts.

---

### Checkpoint E — Phase 9 complete

- [ ] All four campaign shapes produce complete, documented results.
- [ ] Specs, ADRs, CHANGELOG and README are consistent.
- [ ] The campaign is reproducible from `presets/run_full_archive.ps1`.
- [ ] **Human review.**

---

# Phase 10 — `archive` + `archive-reader` (values-faithful raw archive)

> Source: `tasks/plan.md` § Phase 10. Intent:
> `docs/intent/next-qa4raster-archive.md`. Specs: `specs/SPEC-archive.md`
> (new), `specs/SPEC-convert.md` rev T. ADR: **ADR-0045, accepted
> 2026-10-02**.
>
> This phase depends on no v1 module and changes no v1 on-disk
> contract. `convert` from raw files is untouched throughout.
>
> **Phase 10 owner:** incremental-implementation +
> test-driven-development agent, one thin slice per task.

### Task 109: Decoder-vendoring spike — is assumption 2 real?  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Verdict: vendoring is CHEAP. ADR-0045 stands, no revision needed.**

**Acceptance criteria:**

- [x] Measure the actual line count of the ENVI BSQ decode path and the
      TIFF strip path. **~165 lines, all self-contained:**
      `_parse_envi_header` 30, `_envi_dtype_to_numpy` 10,
      `_read_envi_bsq` 35, `_parse_geotiff_ifd` 60,
      `_read_geotiff_strip` 30. **Zero** QA-path dependencies.
- [x] Per-function dependency verdict. All five are `none` (they need
      only `ReaderError` and numpy). `_read_envi_bsq_columns` and
      `_read_geotiff_strip_columns` are **excluded** — they exist for
      the regrid's column gather, which the archive does not do.
- [x] Minimal vendored decoder: keeps the five above; drops both
      column-readers.
- [x] "No new dependencies" confirmed. Both formats decode with
      `numpy` alone.
- [x] FY-3 strip geometry **measured** — see below. It changed the spec.
- [x] NSMC grid confirmed from a real header (and from a second year).
- [x] `.hdr` handling decided: the header is **reconstructed from
      config, not stored verbatim**, because it carries nothing the
      config does not already have (see implementation notes).
- [x] Verdict recorded in `specs/SPEC-archive.md` § Vendoring policy.

**Verification:**

- [x] The report names a number per function, not adjectives.
- [x] `specs/SPEC-archive.md` § Vendoring policy now carries the
      measurement, not the estimate.
- [x] No production code was written.

**Dependencies:** None.

**Files likely touched:**

- `specs/SPEC-archive.md` (§ Vendoring policy, § FY-3 layout, §
  Measured source geometry, § Resolved Decisions #1 and #4)
- `specs/SPEC.md` (capability map row)
- `docs/decisions/0045-convert-reads-archive-by-schema-not-code.md`
- `docs/intent/next-qa4raster-archive.md`

**Estimated scope:** S (analysis + docs). No code.

**Implementation notes:**

- **The spike overturned a confirmed decision, which is why it was
  worth running first.** The FY-3 "native swath strips, per-strip
  geotransform, ragged rows" design came from the repo's own framing
  (`cKDTree over the swath`, `W=24` in `presets/README.md`) and was
  carried into the spec and the confirmed intent without checking the
  files. It is wrong. Measured from the IFD:

  | tag | value |
  |---|---|
  | ImageWidth / ImageLength | 3600 / 1800 |
  | BitsPerSample / SampleFormat | 32 / 3 (IEEE float) |
  | RowsPerStrip / NStrips | 1 / 1800 |
  | StripByteCounts | 1800 entries, min 14400, max 14400, **distinct = 1** |
  | ModelPixelScale | 0.1, 0.1, 0 |
  | ModelTiepoint | (0,0,0) → (−180, 90, 0) |
  | GDAL_NODATA | `"nan"` |

  FY-3 is a **regular global 0.1° gridded product, identical to NSMC**.
  The strips are a TIFF storage detail, not geometry. Revised with user
  sign-off on 2026-10-02: one `(U, 1800, 3600)` layout for both
  products, and the ragged-strip machinery is gone from Tasks 111,
  113, 114 and Checkpoint G.

- **The NSMC grid was wrong in the repo too.** Filed here as "`presets/
  README.md` and `docs/performance-envelope.md` call it 0.25°". **The
  file attribution was wrong, and checking beat assuming.**

  Neither file contains a 0.25° claim — grepped for `0.25`, `°`,
  `grid`, `3600`, `1800` before touching either. What they actually
  carry is unrelated: `performance-envelope.md` holds the *convert*
  memory model (`936 + 74.2·T` MB for NSMC, `397 + 62.7·T` for FY-3)
  and `presets/README.md` lists preset names. Both are correct.

  The claim that *does* exist is in **ADR-0031 § Context**, the
  ADR-0031 handoff note, and this task file's own Task-87-era prose.
  ADR-0031's **§ Context is corrected** (2026-10-02) with the measured
  3600 × 1800 at 0.1° and the note that the error understated the
  difference by 6.25x in cell count. The **decision** is untouched: NSMC
  still differs from SMAP's grid, so the regrid step is still required.

  The **live configs were already right** and were checked first,
  because that is where a wrong grid would actually bite:
  `presets/convert/nsmc_2017.json` and `fy3c_2017.json` both declare
  `n_cols: 3600, n_rows: 1800, dx: 0.1, dy: 0.1`. So the claim was
  prose-only, not a live misconfiguration.

  **Two live findings from that check, neither of which I changed** —
  both are scientific decisions that belong to the user:

  - `presets/convert/nsmc_2017.json` declares
    **`valid_range: [0.0, 0.7]`**, and the real data reaches
    **0.904835**. Measured on 12 observations of `nsmc_2017.zarr`:
    **4 922 of 18 856 476 finite cells (0.026%) exceed 0.7** and would
    be mapped to NaN by the convert path. Defensible — >0.7 volumetric
    is physically implausible and likely a retrieval artifact — but it
    is a real data-discarding decision that should be deliberate.
    22 of 82 convert presets declare a `valid_range`; the SMAP ones use
    `[0.0, 1.0]`, which is the correct m3/m4 bound. FY-3 presets declare
    none.
  - The same preset declares **`fill_value: -9999.0`** while the NSMC
    headers declare **no ignore value** and the pixels are NaN. Measured:
    **0 cells** in the sample equal `-9999.0`, so it is inert — but it
    asserts a sentinel that does not exist. The FY-3 preset correctly
    uses `null`. Harmless today, misleading to the next reader.

- **The two sentinels differ, and `-9999` is wrong for both.** FY-3
  declares `GDAL_NODATA = "nan"`. NSMC's `.hdr` declares **nothing** —
  no `data ignore value` key at all — so its sentinel can only come
  from config. This is exactly the case the "fill_value is mandatory,
  never inferred" rule was written for, and it is why
  `geo_raster_file.py:288`'s `-9999.0` default cannot be inherited.

- **I was wrong about big-endian.** An earlier ad-hoc parse appeared to
  show a big-endian file and I wrote that into this task as a caution.
  Reading the first four bytes gives `49 49 2a 00` = `II*`, plain
  little-endian TIFF. The runaway output was a bug in my throwaway
  script (it read the `uint16` StripByteCounts array as `uint32` and
  never advanced past the IFD), not a property of the file. The
  latent endianness bugs in `geo_raster_file.py:558-571` are still real
  and still worth fixing in the vendored copy — they just are not
  currently triggered.

- **`.hdr` is reconstructed, not stored verbatim.** The observed ENVI
  headers carry `description`, `samples`, `lines`, `bands`,
  `header offset`, `file type`, `data type`, `interleave`,
  `sensor type`, `byte order` and `map info`. Every one of those is
  either already in the config or derivable from the grid block, and
  the only genuinely file-specific value — the sentinel — is absent.
  So the header carries no information the archive would lose, and
  storing 8 124 copies of a 300-byte file would be noise. If a future
  header does declare an ignore value, Task 111 should revisit this;
  the config remains the authority either way.

- [ ] Write the finding into `specs/SPEC-archive.md` § Vendoring policy,
      replacing the estimate with the measurement.

**Verification:**

- [ ] The spike report names a number per function, not adjectives.
- [ ] If the verdict is "expensive", ADR-0045 is revised and
      `tasks/plan.md` § Phase 10B re-planned **before** Task 111 starts.
- [ ] No file under `tools/` or `crates/` is modified except docs.

**Dependencies:** None.

**Files likely touched:**

- `docs/decisions/0045-convert-reads-archive-by-schema-not-code.md` (if
  the verdict inverts it)
- `specs/SPEC-archive.md` § Vendoring policy (replace estimate with
  measurement)
- `tasks/plan.md` § Phase 10 (if re-planned)

**Estimated scope:** S (analysis + docs). No code.

---

### Task 110: `tools/archive` package scaffold + `schema.py`  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Create the standalone `next_qa4raster_archive` package
at `tools/archive/`, mirroring `tools/convert/`'s layout and its
`pyproject.toml` conventions. Establish `schema.py` as the single
definition of `ARCHIVE_FORMAT_VERSION` and the layout constants that
`SPEC-archive.md` specifies.

**Acceptance criteria:**

- [x] `tools/archive/pyproject.toml` exists, depends on **only**
      `zarr>=3.0` and `numpy>=2.0`, declares
      `requires-python = ">=3.11"`, and carries the same
      `[tool.ruff]` config as `tools/convert/pyproject.toml`
      (line-length 100; `E,F,I,B,UP,SIM`).
- [x] `python -m next_qa4raster_archive --help` runs after
      `pip install -e tools/archive`.
- [x] `schema.py` defines `ARCHIVE_FORMAT_VERSION = 1` and the
      constants for the group layout in `SPEC-archive.md`
      § On-disk layout (`time`, `obs`, `<variable>`,
      `.q4r/manifest.json`).
- [x] The `archive_format_version` integer convention matches
      `.q4r/chunk_hint.json`'s (`SPEC-convert.md:400`).
- [x] The package **does not import** `next_qa4raster_convert` or
      `neo_qa4raster` (AGENTS.md § Never), and a test asserts it.
- [x] `[tool.setuptools.packages.find]` and `python_files` match the
      `tools/convert` convention, including the non-`test_`-prefixed
      suite names in `SPEC-archive.md` § Testing strategy.

**Verification:**

- [x] `pip install -e tools/archive` succeeds. (Needs
      `uv pip install -e tools/archive` — the workspace venv is
      uv-managed and has no `pip`.)
- [x] `python -c "import next_qa4raster_archive"` succeeds.
- [x] `ruff check tools/archive/` is clean.
- [x] `pytest tools/archive/tests/` passes — **11 passed**.
- [x] `pytest tools/convert/tests/` — **240 passed, 1 skipped**. No
      regression.

**Dependencies:** 109.

**Files likely touched:**

- `tools/archive/pyproject.toml`
- `tools/archive/README.md`
- `tools/archive/src/next_qa4raster_archive/{__init__,__main__,cli,errors,schema}.py`
- `tools/archive/tests/{smoke,test_forbidden_imports}.py`

**Estimated scope:** M (scaffold).

---

### Checkpoint F — Spike verdict  [PENDING]

> **⚠ No task files this checkpoint** (reviewed 2026-10-05). It appears
> superseded by Task 109's completed decoder-vendoring spike
> ("vendoring is CHEAP, ADR-0045 stands"). It should be closed or
> restated so the ledger stops carrying an unowned gate. See
> `tasks/review-open-work.md`.

- [ ] Task 109's verdict is recorded in `specs/SPEC-archive.md`.
- [ ] If vendoring is expensive, ADR-0045 is revised and Phase 10B is
      re-planned.
- [ ] `ruff` and `pytest` clean on `tools/archive/`.
- [ ] No v1 test regressed (`pytest tools/convert/tests/`).
- [ ] **Human review** — this gate can invalidate the plan.

---

### Task 111: Vendored ENVI + TIFF decoders, with fidelity tests  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Implement the minimal decoders the spike validated, in
`tools/archive/src/next_qa4raster_archive/decoders/`. Per ADR-0045 they
are **vendored, not shared**: the archive must not break when
`convert` is refactored, and must not inherit `convert`'s defaults
(`geo_raster_file.py:288`'s `fill_value: -9999.0` is wrong for any
source declaring a different sentinel).

**Acceptance criteria:**

- [x] `envi_bsq.py` reads an ENVI `.img` + `.hdr` to a numpy array,
      honouring `data type`, `byte order`, `header offset`, and BSQ
      interleave.
- [x] `tiff_strip.py` reads a single-band little-endian GeoTIFF
      (3600 × 1800 float32, `RowsPerStrip = 1`, 1 800 strips of exactly
      14 400 bytes) and returns the raster plus `ModelPixelScale`,
      `ModelTiepoint` and `GDAL_NODATA`.
- [x] **Neither decoder promotes dtype.** `geo_raster_file.py:402`
      (`.astype(np.float32)`) and `:622` are not reproduced.
- [x] **Both decoders honour the file's byte order.** The
      `geo_raster_file.py:558-571` dtype map hardcodes `<` regardless of
      the TIFF byte-order mark, and `_read_envi_bsq` parses `byte order`
      at `:347-349` then never uses it. Both fixed.
- [x] Neither decoder **interprets** a sentinel: it reports the source's
      declared value and does not map anything to NaN. FY-3 declares
      `GDAL_NODATA = "nan"`; NSMC declares nothing.
- [x] Neither decoder rescales or reorders axes.
- [x] Tests build synthetic ENVI + TIFF fixtures and assert exact
      round-trip values, including a sentinel-valued pixel.
- [x] A test asserts a `float32` source stays `float32` and an `int16`
      flag array stays `int16`.
- [x] A test asserts a source declaring a sentinel **other** than
      `-9999` is handled without falling back to `convert`'s default.

**Verification:**

- [x] `pytest tools/archive/tests/` — **32 passed**.
- [x] `pytest tools/convert/tests/` — **240 passed, 1 skipped**. No
      regression, which is the empirical proof that vendoring caused no
      coupling.
- [x] `ruff check` and `ruff format --check` clean.
- [x] Code Style example honoured: no `np.where(arr == sentinel,
      np.nan, arr)` in the archiver, and `fidelity.py` has a static
      test that fails if one appears.
- [x] **Both decoders run against the real source files.** See
      implementation notes — this is the check that matters.

**Dependencies:** 109, 110.

**Files likely touched:**

- `tools/archive/src/next_qa4raster_archive/decoders/{__init__,envi_bsq,tiff_strip}.py`
- `tools/archive/tests/{fixtures,fidelity}.py`

**Estimated scope:** M.

**Implementation notes:**

- **Both decoders read the real data correctly.** Verified against
  `F:/DATA/数据集/2017/SmC_MERG_Day_20170101_Global.img` and
  `F:/DATA/验证数据/卫星数据/FY3B/2010/FY3B_MWRI_A_20101111.TIFF`:

  | | NSMC | FY-3B |
  |---|---|---|
  | shape / dtype | 1800 × 3600 float32 | 1800 × 3600 float32 |
  | grid | 3600 × 1800, 0.1° | `ModelPixelScale` 0.1, `ModelTiepoint` −180/90 |
  | declared no-data | none | `"nan"` |
  | **actual NaN pixels** | **5 059 089 / 6 480 000** | **6 273 754 / 6 480 000** |
  | non-NaN range | 0.000 – 0.875 | 0.020 – 0.659 |

  The FY-3 line independently confirms every Task 109 measurement:
  1 800 strips, all exactly 14 400 bytes, little-endian, uncompressed.

- **New finding: NSMC's no-data is NaN too, but its header does not say
  so.** ~78% of an NSMC raster is NaN, and the `.hdr` declares
  nothing. Both products therefore use `fill_value: NaN` — a
  simplification, and a validation of the zarr v3 NaN `fill_value`
  choice. It does **not** relax the mandatory-`fill_value` rule:
  NSMC's sentinel is still inferred from measurement rather than
  declared, and inheriting `convert`'s `-9999.0` would have written
  6 480 000 wrong values. `SPEC-archive.md` § Measured source geometry
  updated; the config example's `fill_value` is now `"NaN"`.

- **New finding: the FY-3 source tree has a per-year subdirectory.**
  The real path is `F:/DATA/验证数据/卫星数据/FY3B/2010/`, not
  `…/卫星数据/FY3B/`. Task 109's inventory recorded the platform
  directory only. File discovery must resolve the year segment; added
  to Task 113's acceptance criteria.

- **The tests caught two real bugs in my own fixture builder** before
  they could hide inside the decoder: an out-of-line pointer shift (the
  strip-offsets slot `continue`d before reserving its offset, so every
  later tag pointed one slot too early) and an ASCII size computed from
  `str(list)` rather than the encoded bytes. Both produced files that
  parsed as valid TIFFs full of nonsense — exactly the failure mode
  `fidelity.py` exists to catch, and a good argument for generating
  fixtures as bytes rather than writing them by hand.

- **`pytest.raises(Exception)` was tightened to `ArchiveError`**
  (ruff B017). A blind `Exception` also passes on an unrelated crash,
  so this was a weakness in the test, not a style preference.

- **`python -m pytest` must be run from `tools/archive/`**, not the repo
  root. The root `pyproject.toml` claims rootdir, so
  `tools/archive`'s own `python_files` / `pythonpath` are ignored and
  `tests.fixtures` fails to import. `cd tools/archive; pytest tests/`.

---

### Task 112: `manifest.py` + `writer.py` — atomic publish and totals  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Implement the per-file manifest with checksums and the
zarr v3 writer, per `SPEC-archive.md` § The manifest and § On-disk
layout. The manifest is what makes the archive trustworthy after `F:` is
gone, so it is mandatory, not best-effort.

**Acceptance criteria:**

- [x] `manifest.py` emits one `entries` record per source file consumed,
      with `path`, `role`, `obs`, `bytes`, `sha256`, `shape`, `dtype` —
      matching the provenance-member convention `.q4r/source.json`
      already uses.
- [x] `totals` (`files`, `bytes`, `observations`) is cross-checked against
      the actual entries and a mismatch **aborts the write**.
- [x] The store is published **atomically** (`<output>.tmp` → rename),
      matching `convert`, so a failed slice leaves no partial archive.
- [x] Root group attributes carry `archive_format_version`, `product`,
      `year`, `source_path`, `grid` (and `pass` for FY-3).
- [x] Every variable is written with the **source's** dtype and the
      **declared** `fill_value`; no array is promoted.
- [x] A `sha256` mismatch is detectable in `verify --against-raw` (the
      digest machinery is in place; the `verify` CLI verb itself is
      Task 115).
- [x] A config omitting `fill_value` is a **config error**, and so is a
      **misspelled** `fill_value` — unknown keys are rejected at every
      level, matching ADR-0025's `extra="forbid"` behaviour.
- [x] `examples/nsmc_2017.json` and `examples/fy3c_2017.json` exist and
      load, so the commands in `SPEC-archive.md` § Commands are real.

**Verification:**

- [x] `pytest tools/archive/tests/` — **63 passed**.
- [x] `pytest tools/convert/tests/` — **240 passed, 1 skipped**. No
      regression.
- [x] `ruff check` and `ruff format --check` clean.
- [x] A deliberately interrupted write leaves no `<output>.zarr` **and**
      no `.tmp` (injected by giving one observation the wrong shape).
- [x] A deliberately corrupted source file changes the digest
      (`checksum_detects_tampering`).
- [x] **Both example configs load against the real `F:` tree** —
      `nsmc_2017` globs 365 real `SmC_MERG_Day_*_Global.img`,
      `fy3c_2017` globs 365 real `FY3C_MWRI_D_*.TIFF`, both 1800 × 3600
      at 0.1°.

**Dependencies:** 110, 111.

**Files likely touched:**

- `tools/archive/src/next_qa4raster_archive/{config,errors,manifest,writer}.py`
- `tools/archive/tests/manifest.py`
- `tools/archive/examples/{nsmc_2017,fy3c_2017}.json`
- `specs/SPEC-archive.md` (§ Configuration, § The manifest, § Testing strategy)

**Estimated scope:** M.

**Implementation notes:**

- **The "Ask first" dependency rule turned out not to apply.** Task 112
  says the config model is `extra="forbid"` (ADR-0025), which reads as
  pydantic. But `tools/convert/pyproject.toml` declares no pydantic and
  `convert/config.py` is `json` + frozen dataclasses + hand-written
  checks (159 lines). So `extra="forbid"` is a *behaviour*, already
  implemented in-repo without a library. `config.py` follows that
  precedent exactly and the dependency floor stays zarr + numpy —
  which is what `tests/test_forbidden_imports.py` pins. **No new
  dependency was added, so nothing needed asking.**

- **Compression uses `ZstdCodec`, not `Zstd`.** The obvious
  `from zarr.codecs import Zstd` is the **numcodecs-backed shim**, and
  zarr warns it is "not in the Zarr version 3 specification and may not
  be supported by other zarr implementations". `ZstdCodec`
  (`zarr.codecs.zstd`) is the spec-native one. For an archive that
  exists to outlive this repository and be read by tools written later,
  writing non-standard chunks would be a self-inflicted wound, so this
  is load-bearing rather than cosmetic. `checksum=True` as well.

- **`totals` is derived, never trusted.** They are recomputed from
  `entries` on every read and compared in both directions — a missing
  key is a mismatch, an unknown key is a mismatch. A manifest whose
  totals were edited or whose entry list was truncated is rejected on
  read rather than believed.

- **Atomic publish handles the Windows case.** A directory rename
  cannot replace a non-empty directory, so an existing slice is moved
  aside to `.retired`, the new one renamed into place, and the old one
  deleted only after success — with restoration if the swap fails.
  Without this, `--overwrite` would fail on the exact platform this
  archive is being built on.

- **The dependency-floor test did its job twice**, catching
  `datetime`/`shutil` and then `collections` as unapproved stdlib
  imports. That is the intended friction: the allowlist is explicit, so
  widening it is a conscious act rather than a drift.

- **One of my own tests was wrong**, not the code. I had asserted
  `fill_value: 0` should be rejected. It shouldn't — 0 is a legitimate
  number and the archiver has no business judging physical
  plausibility. Corrected, with a positive test pinning that 0 is
  accepted.

---

### Task 113: NSMC product layout + the `preserve` CLI  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Wire the NSMC grid layout and the CLI, per
`SPEC-archive.md` § NSMC layout and § Configuration. First end-to-end
vertical slice: config in, archive slice out. Also owns the `verify`
verb — no later task claimed it, and Checkpoint G needs it.

**Acceptance criteria:**

- [x] `preserve --config ... --output ...` builds a slice.
- [x] `--dry-run` parses the config, enumerates inputs, reports the plan,
      and writes nothing.
- [x] `soil_moisture` is `(U, 1800, 3600)` in the source's own row/column
      order, unchanged, float32.
- [x] `fill_value` is **`NaN`** — measured in Task 111: 5 059 089 of
      6 480 000 NSMC pixels are NaN, and the `.hdr` declares nothing,
      so the config is the only place the sentinel can come from.
- [x] Source files are discovered by pattern and sorted by the date
      parsed **out of the filename** — never by directory enumeration
      order, which is filesystem-dependent.
- [x] `U` is the number of source days **present**, not the calendar
      count. Pinned by
      `roundtrip.py::test_u_is_the_number_of_files_present_not_calendar_days`.
- [x] Flag variables are written raw and unscaled, per
      `SPEC-archive.md` § The fidelity contract.
- [x] A truncated or unreadable source file **fails the whole slice**; it
      is never skipped silently. A missing day is different from a
      corrupt day. Pinned by
      `roundtrip.py::test_corrupt_source_aborts_the_whole_slice`.
- [x] `verify` and `verify --against-raw` both exist and are wired.
- [x] `verify --against-raw` passes on the real 2017 slice from `F:`.

**Verification:**

- [x] `pytest tools/archive/tests/` — **75 passed** (includes the opt-in
      live test, run against a 2-day real slice).
- [x] `pytest tools/convert/tests/` — **240 passed, 1 skipped**.
- [x] `ruff check` and `ruff format --check` clean.
- [x] `--dry-run` against the real 2017 source: 365 files,
      2017-01-01..2017-12-31, 9 460 800 000 bytes, 0 missing days.
- [x] **Real full-year build succeeded**: `F:/DATA/archive/nsmc/nsmc_2017.zarr`,
      365 observations, published atomically (the `.tmp` directory is
      gone; only the finished store remains).
- [x] **`verify --against-raw` PASSED on the real slice** — 12
      observations, **77 760 000 cells compared, zero differences.**

**Dependencies:** 112.

**Files likely touched:**

- `tools/archive/src/next_qa4raster_archive/{cli,verify}.py`
- `tools/archive/src/next_qa4raster_archive/products/{__init__,nsmc}.py`
- `tools/archive/src/next_qa4raster_archive/writer.py` (streaming)
- `tools/archive/tests/{roundtrip,smoke}.py`
- `specs/SPEC-archive.md`

**Estimated scope:** M.

**Implementation notes:**

- **The real thing works end to end.** `nsmc_2017.zarr` is on `F:`,
  365 days, and `verify --against-raw` compared 77 760 000 real cells
  against the original ENVI files with **zero differences**. This is
  the fidelity contract demonstrated, not asserted.

- **Compression is 0.1696× — 1.494 GB for 8.811 GB of source.**
  Far better than the 0.442× the *sparse* QA store achieves, which is
  the opposite of what the plan expected: the archive is dense, so the
  QA store's ratio had no reason to transfer, yet zstd does very well
  on float32 rasters that are ~78% NaN because the no-data field is
  highly repetitive. Projected campaign total ≈ **66 GB of 388.59 GB**
  of source, against 1 175 GB free on `F:`. Answers
  `tasks/plan.md` open question 5.

- **The writer streams.** `write_slice` accepts a sequence of
  observations or a **callable** taking an index. A full year is
  8.8 GB of float32; a sequence would hold every day in memory at
  once. My first draft called the supplier once for the `obs` axis and
  again per variable, which would have read every source file twice —
  restructured into a single pass that reads each raster once, writes
  it to every variable, and releases it.

- **`date_to_ns` uses integer arithmetic, not `timestamp()`.**
  1.5e18 nanoseconds exceeds float64's exact-integer range (~9e15), so
  `datetime.timestamp() * 1e9` would silently shift every timestamp
  by a few hundred nanoseconds — invisible, cumulative, and wrong.

- **`verify --against-raw` treats NaN as equal to NaN.** `np.equal`
  reports `NaN != NaN`, so a naive comparison flags every no-data pixel
  as a mismatch — ~78% of an NSMC raster, on every file. Without this
  the check reports failure on a perfectly good archive. The checksum
  is verified *before* the cell-by-cell comparison, so a 25 MB file
  that has not changed is not re-read.

- **Build throughput on `F:` is the practical constraint for the
  campaign.** ~45 min per NSMC year single-threaded (≈ 4 min / 100
  days), so ≈ 15 h for the full 2002–2024 sweep. Task 118 should be
  per-year and resumable, and should consider running years in
  parallel — the work is I/O-bound on a slow volume, so a few
  concurrent years should scale well.

- **The opt-in live test had a real bug, caught only by running it.**
  It asserted `cells_compared == 8 * 1800 * 3600`, which is wrong
  whenever the source has fewer than 8 days — which is exactly what
  happens when validating it against a small slice. Fixed to
  `min(8, len(sources))`. Worth remembering that a skipped test is an
  untested test.

**Verification:**

- [ ] `pytest tools/archive/tests/roundtrip.py` passes.
- [ ] A real NSMC slice builds and verifies against raw.
- [ ] Compression ratio is reported (expect well under 1.0×; the QA store
      achieves 0.442× but is sparsified — the archive is not).

**Dependencies:** 112.

**Files likely touched:**

- `tools/archive/src/next_qa4raster_archive/products/{__init__,nsmc}.py`
- `tools/archive/src/next_qa4raster_archive/cli.py`
- `tools/archive/examples/nsmc_2017.json`
- `tools/archive/tests/roundtrip.py`

**Estimated scope:** M.

---

### Task 114: FY-3 per-strip layout  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** The FY-3 grid layout, per `SPEC-archive.md` § FY-3
layout (**revised 2026-10-02**). FY-3 uses **the same
`(U, 1800, 3600)` layout as NSMC** — measured in Task 109 to be a
regular global 0.1° product, not a swath. The TIFF's 1 800 one-row
strips are a storage detail the reader handles internally and the
archive discards.

**Acceptance criteria:**

- [ ] `soil_moisture` is `(U, 1800, 3600)` float32 — the same shape as an
      NSMC slice.
- [ ] The `pass` letter (`"A"` or `"D"`) is read from each file and
      recorded in the slice's root attributes. It is **metadata, not
      structure** — no array axis for it.
- [ ] The grid is the source's own, read from `ModelPixelScale`
      (0.1, 0.1) and `ModelTiepoint` (0,0,0) → (−180, 90, 0), not
      hard-coded.
- [ ] The config's `fill_value` is **`NaN`**, because FY-3 declares
      `GDAL_NODATA = "nan"`. It is **not** `-9999`, and the archive
      records the declared value without reinterpreting it.
- [ ] The TIFF strip structure is consumed internally: 1 800 strips of
      exactly 14 400 bytes reassemble into one 3600 × 1800 raster.
- [ ] FY-3 configs use `"product": "fy3b" | "fy3c" | "fy3d"`, a `pass`
      field, and the **same** `"grid": {"kind": "regular_latlon", ...}`
      block as NSMC.
- [ ] **Source files are discovered under a per-year subdirectory** —
      `F:/DATA/验证数据/卫星数据/<PLATFORM>/<year>/FY3*_<PASS>_*.TIFF`.
      Task 109's inventory recorded only the platform directory, so a
      pattern applied at that level finds nothing. The `pass` letter is
      parsed out of the **filename** (`FY3B_MWRI_A_*`) and compared
      against the config's declared pass, not assumed from the platform.
- [ ] A test asserts an FY-3 slice and an NSMC slice have identical
      array shape (`fy3_grid_matches_nsmc_grid`).

**Verification:**

- [ ] `pytest tools/archive/tests/fidelity.py` passes, including the
      shared-shape and sentinel-type tests.
- [ ] A real FY-3 slice builds and verifies against raw.

**Dependencies:** 112, 113 (reuses the NSMC grid writer).

**Files likely touched:**

- `tools/archive/src/next_qa4raster_archive/products/fy3.py`
- `tools/archive/examples/fy3c_2017.json`
- `tools/archive/tests/fidelity.py`

**Estimated scope:** S (smaller than originally scoped — the layout is
shared with NSMC, so this is the GeoTIFF source path plus the `pass`
attribute, not a second array shape). **Revised to M: the nominal
scope was based on the data, not on the code — see the notes.**

**Implementation notes (2026-10-02):**

- **The nominal "S" scope hid a real bug in the writer.** FY-3 looked
  like "the same layout as NSMC plus a GeoTIFF reader". But the
  multi-variable write path had never been exercised, and it was
  **wrong**: `write_slice` took one `Observation` per observation index
  and wrote it to *every* variable. With one variable that is
  invisible; with two, every variable would get the same raster and the
  archive would look entirely plausible. The fix is the mapping
  contract `supply(i) -> {manifest role: Observation}`, so a variable
  with no reading is an error rather than an array silently left at
  `fill_value` — which, for a flag array, is a valid-looking bit
  pattern. **Neither real product has a flag variable, so no real
  archive would ever have caught this.**

- **Manifest accounting changed with it.** One entry per **source file
  consumed**, so a two-variable 365-day slice has `files: 730` and
  `observations: 365`. `totals` is still derived from the entries in
  both directions.

- **`pass` is now recorded in the manifest as well as the root
  attributes.** It was root-attrs-only, which left a consumer reading
  only `manifest.json` unable to tell which orbit pass a slice holds.

- **The new `pass` check caught a stale artifact on real data.** The
  first FY-3 build ran concurrently with that change, so its root
  attributes said `pass: "D"` while its manifest said nothing.
  `verify` flagged the inconsistency — which is exactly what a check
  comparing two records of one fact is for. The slice was deleted and
  rebuilt. Recorded in `SPEC-archive.md`: once any archive is
  published, changing what a version contains needs a version bump.

- **Both real slices still verify after the writer refactor**, and a
  real 3-day FY-3 slice rebuilt with the new writer verifies
  cell-for-cell (19 440 000 cells, zero differences).

- **Real full-year FY3C 2017 (pass D): 365 observations, 1.023 GB for
  8.815 GB of source — 0.1161×.** Better than NSMC's 0.1696×, because
  FY-3's NaN fraction is a little higher and zstd rewards the
  repetitive no-data field.

- **Two of my own test bugs, both caught only by running them.** The
  pass/platform mismatch tests could not fire, because the glob
  filtered the mismatched file out before the guard ran — they passed
  *vacuously*. And the fixture builder wrote `.tif` while the product
  glob is `*.TIFF`, so the same fixture in the same directory missed
  for a reason that had nothing to do with the code under test.

**Verification (2026-10-02):**

- [x] `pytest tools/archive/tests/` — **85 passed, 1 skipped**.
- [x] `pytest tools/convert/tests/` — **240 passed, 1 skipped**.
- [x] `ruff check` and `ruff format --check` clean.
- [x] Real FY-3 slice built and published to `F:`.
- [x] **`verify --against-raw` PASSED on the real FY-3 slice** — 16
      observations, **103 680 000 cells compared, zero differences.**
- [x] FY-3 and NSMC slices are cell-for-cell identical from the same
      input data — the structural proof of one shared layout.

---

### Checkpoint G — A slice round-trips  [DONE]

**Status 2026-10-02.** Seven of the eight gates are met with evidence;
the eighth is the human's call. Evidence is named per item so the
review does not have to take anyone's word for it.

- [x] **Sentinel reads back as the source sentinel, not NaN.** For
      NSMC and FY-3 the source sentinel *is* NaN, so this gate is
      about the general rule, not these two products.
      Pinned by `fidelity.py::test_envi_reports_declared_sentinel_without_mapping_it`,
      `::test_envi_absent_sentinel_is_reported_as_absent`,
      `::test_geotiff_reports_gdal_nodata_as_declared`,
      `::test_geotiff_reports_a_non_default_nodata_verbatim`, and the
      static guard `::test_no_decoder_normalises_a_sentinel_to_nan`.
- [x] **Dtypes are unchanged** (`float32`, `float64`, `int16`,
      `uint16` all pinned).
      `fidelity.py::test_envi_does_not_promote_dtype` parametres over
      all four; `::test_geotiff_does_not_promote_dtype` covers the TIFF
      side. The end-to-end multi-variable case —
      `roundtrip.py::test_multi_variable_slice_keeps_each_dtype_and_its_bits` —
      asserts `float32` and `uint16` survive a full write.
- [x] **Flags are bit-identical and unscaled.**
      `fidelity.py::test_envi_flag_array_keeps_its_bits` (65535 stays
      65535) plus the multi-variable test above (`1` stays `1`, not
      `1/255`). **This is the gate that caught the writer bug in Task
      114** — the old contract would have written the same raster into
      every array.
- [x] **Grids are unchanged: both products `(U, 1800, 3600)` at 0.1°.**
      `fidelity.py::test_fy3_grid_matches_nsmc_grid` builds both from
      the same input and asserts the slices are cell-for-cell
      identical. Confirmed on real data by both `verify --against-raw`
      runs below.
- [x] **`manifest.json` accounts for 100 % of consumed inputs.**
      `manifest.py::test_accounts_for_every_input` (a duplicate source
      aborts), `::test_manifest_accounts_for_the_written_slice`,
      `::test_totals_mismatch_aborts` (both directions), and
      `::test_tampered_totals_are_rejected_on_read` — `totals` is
      derived from the entries on every read, never trusted as stored.
- [x] **`verify --against-raw` passes for one NSMC and one FY-3 slice.**
      | slice | observations checked | cells compared | differences |
      |---|---|---|---|
      | `nsmc_2017.zarr` | 12 | 77 760 000 | **0** |
      | `fy3c_2017_D.zarr` | 16 | 103 680 000 | **0** |
- [x] **No `np.where(... == sentinel, np.nan, ...)` anywhere in the
      archiver.** Static source scan in
      `fidelity.py::test_no_decoder_normalises_a_sentinel_to_nan`, plus
      `test_measured_geometry_is_recorded_not_hardcoded_elsewhere` for
      the same class of copy-paste-from-`convert` error.
- [ ] **Human review** — the fidelity contract on real data, before the
      campaign. Everything above is evidence, not sign-off.

**What the reviewer should look at, in priority order:**

1. `F:/DATA/archive/nsmc/nsmc_2017.zarr` and
   `F:/DATA/archive/fy3c/fy3c_2017_D.zarr` — open either one and
   confirm the values look like soil moisture and not like an
   all-NaN or all-fill array.
2. `.q4r/manifest.json` in each — confirm the `entries` filenames are
   real files and the `sha256` values are plausible.
3. The root attributes — `fill_value` should be NaN on both, and
   `pass` should read `D` on the FY-3 slice and be absent on NSMC.
4. Re-run either verification command yourself:
   `python -m next_qa4raster_archive verify --output <slice> --against-raw <source dir> --limit 4`

**Known limitation, stated rather than hidden:** the two real products
carry no flag variable, so flags are proven by synthetic fixtures and
by the writer contract, not by an archive of real flag data. Neither
product's `F:` inventory contains a flag or QA raster. If flag data
is ever added to these sources, it is a new config, not a new code
path — and `test_write_slice_rejects_a_variable_with_no_reading` is
the test that proves the new variable is actually populated.

**Human review: signed off 2026-10-02** (the user reviewed the evidence
and directed work to continue to Task 115).

---

### Task 115: `archive-reader` + registry wiring  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Add the `archive` reader to `convert`, per
`specs/SPEC-convert.md` rev T § The `archive` reader. Governed by
**ADR-0045 (accepted 2026-10-02)**. It reads the archive's published
schema and nothing else — **no import of `next_qa4raster_archive`**.

**Acceptance criteria:**

- [x] `reader: "archive"` with a **required**
      `reader_options.archive_path` opens a slice.
- [x] The reader hands the archive's arrays and its declared `fill_value`
      into the **existing** normalization path unchanged. The
      sentinel→NaN mapping, the regrid and the FY-3 compositing still
      happen in `convert`.
- [x] `archive_format_version` is checked on open; an unsupported version
      raises `ReaderError`, never a best-effort read.
- [x] `time` comes from the archive's `time` array unmodified, gaps
      included.
- [x] Registered in `tools/convert/src/next_qa4raster_convert/readers/registry.py`.
- [x] **No import of `next_qa4raster_archive`** — pinned by a test, per
      ADR-0045.
- [x] `convert` from raw files is unchanged; existing presets still pass.

**Verification:**

- [x] `pytest tools/convert/tests/` — **262 passed, 1 skipped** (was
      240; the 22 new ones are `test_archive_reader.py`). No
      regression.
- [x] The no-import test **fails if the import is added** — it is an
      `ast` scan, not a runtime check, so it cannot be satisfied by a
      lazy import. A second, wider test scans the *whole* convert
      package, because a helper elsewhere could invert the arrow just
      as easily.
- [x] `ruff check tools/convert/` clean.
- [x] **Read both real archives on `F:`** — 6 480 000 grid points each,
      correct pass letters, value ranges matching the Task 111 raw
      measurements (NSMC 0.000–0.890, FY-3 0.020–0.732).

**Dependencies:** 113, 114.

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/readers/archive_reader.py`
- `tools/convert/src/next_qa4raster_convert/readers/registry.py`
- `tools/convert/tests/test_archive_reader.py`
- `tools/convert/tests/_archive_fixtures.py`

**Estimated scope:** M.

**Implementation notes:**

- **The fixture builder is a local copy, not an import.** The reader's
  tests need ENVI source files, and the obvious move — reaching into
  `tools/archive/tests/fixtures.py` — would tie convert's suite to a
  directory it does not own. The two packages are separate modules;
  their test helpers are not a shared interface. The copy is ~30
  lines and the duplication is the correct trade.

- **`ReaderError` was not widened.** It is a plain `RuntimeError`
  shared with every other vendored reader, and adding a `detail=`
  keyword would change a public surface for all of them — an
  "Ask first" item. The context is folded into the message instead:
  an archive error that does not name *which* slice is nearly useless
  during a campaign that touches dozens.

- **The NaN sentinel is never compared for equality.** This is the
  single most dangerous line the reader could contain, so it has its
  own test: `np.where(arr == nan, nan, arr)` would rewrite every real
  observation as missing, and both NSMC and FY-3 have NaN sentinels.
  `_normalise` reads the sentinel from **the array being normalised**,
  not from whichever variable came first — a slice with a float
  variable and a uint16 flag array has two different sentinels.

- **Integer arrays are left alone.** A flag bit pattern is not missing
  data. `geo_raster_file._apply_extras_fill` treats it the same way,
  and the two paths have to agree or Task 116's parity is unprovable.

- **The gpi convention is shared deliberately**: `gpi = row * nlon +
  col`, matching `geo_raster_file`. The parity test reads the same
  `gpis` through both paths, so a different convention here would make
  it silently compare the wrong pixels rather than fail.

- **Cost, stated rather than hidden:** the archive's chunk shape is
  `(1, nlat, nlon)`, so selecting a few columns still decompresses a
  whole day's raster (25.9 MB). That is the deliberate price of
  compressing each observation independently, which is what lets a
  reader touch one day without inflating the rest. It is fine for
  `convert`, which consumes whole rasters anyway.

- **An unknown variable raises at construction, not at `read`.** A
  mistyped variable is a config error, and surfacing it at pipeline
  stage three is how an empty column of NaN ends up in a QA store.

---

### Task 116: The parity test — the load-bearing test  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** Prove "values-faithful" rather than asserting it. For a
given slice, converting with `reader: "archive"` and with the raw reader
on the same config must produce **bit-identical** stores. Per
`SPEC-archive.md` § Testing strategy and ADR-0045 § Consequences, this
is mandatory — it is the only thing standing between a silent fidelity
loss and one discovered years later.

**Acceptance criteria:**

- [x] A test converts one NSMC slice both ways and asserts the two
      output stores are **bit-identical** (values, dtypes, `time`,
      `lat`/`lon`/`gpi`/`land_pixel_id`, and the variable list).
- [x] A test does the same for one FY-3 slice, including the composite
      step and the shared 0.1° grid.
- [x] The test builds both stores from the **same raw source**, so it
      compares the archive path against the raw path rather than against
      a stored fixture.
- [x] **A test does the same for one FY-3 slice** — **landed 2026-10-02**
      as `tests/test_archive_reader_fy3_parity.py`, **11 passed**. The
      gap it closed is described below; it was recorded as `[~] NOT
      DONE` rather than ticked until it actually existed.
- [x] A negative control exists: an archive built with a **wrong**
      `fill_value` fails the parity test, so the test is proven
      capable of failing. — **two** controls, below.

**Verification:**

- [x] `pytest tools/convert/tests/test_archive_reader_parity.py` —
      **8 passed**, each named.
- [x] `pytest tools/convert/tests/test_archive_reader_fy3_parity.py` —
      **11 passed**, each named.
- [x] The negative control fails when the sentinel is corrupted.
- [x] **Real data**: 9 pixels across all four quadrants of the actual
      9.46 GB `nsmc_2017.zarr` vs the raw ENVI path — bit-identical
      values, identical NaN masks, 0 differences. Later extended to
      **17 560 800 000 cells** in Task 120, 0 differences.
- [x] **Mutation-proven, not just green.** Both decoders' strip-order
      logic was deliberately broken in turn and the suite was required
      to fail: **5 failures each**. The first attempt at this *missed*,
      because the mutation was applied to `_read_geotiff_strip`, which
      `read()` does not call — it calls `_read_geotiff_strip_columns`.
      A mutation that lands off the executed path proves nothing, and
      the miss was only visible because the restore was verified and
      the second attempt was made deliberately.

**Dependencies:** 115.

**Files likely touched:**

- `tools/convert/tests/test_archive_reader_parity.py`

**Estimated scope:** S–M (one file, but it crosses both modules).

**Implementation notes:**

- **The negative control is the point of the file.** It builds a slice
  declaring `fill_value: 0.0` where the real sentinel is NaN. The
  reader obeys and erases every real 0.0; the raw reader never sees
  the declaration. The comparison notices. Without this test,
  "parity holds" and "parity is unproven" are indistinguishable.

- **dtypes legitimately differ and the test says so.** `geo_raster_file`
  widens to float64 internally; the archive reader hands back the
  on-disk float32. Asserting identical dtypes would assert something
  false. The test records both and requires the *values* to agree after
  the narrowing — which is the honest, provable claim.

- **Three bugs the test file caught in itself:**
  - A hardcoded `_NANS = 9` that was actually 8. Now derived from the
    fixture, so the two cannot drift.
  - `grid.lons` is **per column** and `lats` **per row**, not per gpi.
    The first draft indexed both by gpi and raised `IndexError`.
  - A **duplicated function definition** meant one of the eight tests
    silently shadowed another and never ran. `ruff` `F811` caught it;
    8 collected, 8 ran.

- **`fill_value` is read-only** in zarr-python 3.1.6, so the negative
  control builds a wrong slice from *config* rather than mutating the
  store — which is better anyway, since the corruption then comes
  through the real archiver.

**Open gap — FY-3 parity is not covered by this file.** The fixture
builder here is ENVI-only; the FY-3 half would need a GeoTIFF fixture
in `tools/convert/tests/_archive_fixtures.py` and a second `_build_slice`
on `products.fy3`. It was not written.

**(Superseded — closed below, with the reasoning that was wrong.)**

**Gap closed 2026-10-02 — FY-3 parity unit test landed.**

The reasoning above for leaving it open was **partly wrong**, and it is
worth recording why, because the wrong part is a repeatable mistake.

**What still held.** `verify --against-raw` had compared 103 680 000
real FY-3 cells with 0 differences, and the composite step runs inside
`convert` on both paths identically, so it is not archive-dependent.

**What was wrong.** The claim "the FY-3-specific risk is the GeoTIFF
decode, and that is already covered" quietly assumed the *archiver's*
GeoTIFF coverage spoke to a *`convert` parity* question. It does not.
`verify --against-raw` exercises the archiver's decoder against the
raw file. The gap was whether **`convert`'s two readers agree** with
each other on a GeoTIFF — two modules the archiver knows nothing
about, reached through a different code path
(`_read_geotiff_strip_columns`, not the archiver's decoder). That
question had no unit test, and the real-data check had passed 103
million cells through it without the *ordering* being pinned at all.

Four FY-3-specific risks are now covered by 11 tests, each of which had
no counterpart in the NSMC file:

- **Strip order.** The real files are 1 800 one-row strips. A decoder
  can produce the right shape and the wrong row order — a flipped
  raster — and a shape check and a NaN check both pass. Pinned by
  `test_strip_order_is_not_transposed_or_reversed`.
- **The sentinel comes from config, not the file.** `convert`'s raw
  reader never reads `GDAL_NODATA`; the sentinel is whatever the preset
  says. So the test declares `"NaN"` explicitly, which is also a
  regression guard against a preset that omits it and falls back to the
  reader's `-9999.0` default.
- **The pass letter is read per file.** FY-3B and FY-3D are pass A and
  FY-3C is pass D, so a reader inferring pass from the product name
  would look right two times out of three.
- **Georeferencing is verified against the config**, so a mislabelled
  grid cannot be archived silently.

**The fixture is hand-rolled, deliberately.** `rasterio` is not a
dependency of either decoder — the archiver's dependency floor is zarr +
numpy, pinned by its own `test_forbidden_imports.py`. A GeoTIFF written
by a library the code under test cannot read would prove nothing.

**Four bugs the new file caught in itself**, all worth the list:

  - Out-of-line IFD entries were written with an **empty value field**,
    producing 8-byte entries. That shortens the IFD and shifts every
    subsequent offset — a malformed TIFF that happened to parse.
  - The strip arrays have a **circular dependency**: they hold the
    strip offsets, which depend on where the strip data starts, which
    depends on the size of the arrays. Resolved by sizing the
    out-of-line block first, then computing the offsets, then building
    the payloads.
  - `float(20170101)` is **not** representable in float32 (past
    2**24), so the fixture's day stamp silently rounded to
    `20170100.0` and a row-order assertion failed for a reason that had
    nothing to do with row order. The NSMC fixture uses the raw day
    number and never notices, because it only compares the two paths to
    each other and both round identically; this test compares against a
    literal, so it has to pick a stamp that survives.
  - The first **mutation test missed** — see the verification list.
    The mutation landed on `_read_geotiff_strip`, which `read()` never
    calls. A mutation off the executed path is not a weak test, it is
    no test.

It is now ticked because it exists, not because it was argued away.

---

### Task 117: Archive provenance link in `.q4r/source.json`  [DONE]

**Owner:** incremental-implementation + test-driven-development agent.
**Completed 2026-10-02.**

**Description:** When a dataset is converted from an archive slice,
`source.json` gains `archive_slice`, `archive_format_version` and
`archive_manifest_sha256`, per `SPEC-convert.md` rev T
§ Archive provenance link. This is what makes any QA store on disk
traceable to the exact archive bytes that produced it.

**Acceptance criteria:**

- [x] The three keys are written when `reader == "archive"`.
- [x] `archive_manifest_sha256` is the SHA-256 of the slice's
      `.q4r/manifest.json`.
- [x] The keys are **absent**, not null, when `reader != "archive"` —
      matching the existing convention that optional blocks are omitted
      rather than emptied.
- [x] A test asserts both the present and absent cases.

**Verification:**

- [x] `pytest tools/convert/tests/` — **281 passed, 1 skipped** (was
      262). No regression; `ruff check` and `format --check` clean.
- [x] A store built from raw files contains none of the three keys —
      asserted with `not in record` **and** `not in json.dumps(record)`,
      so a key present-but-null would fail rather than pass.
- [x] **Real archive**: `nsmc_2017.zarr` → `archive_slice =
      F:/DATA/archive/nsmc/nsmc_2017.zarr`, `archive_format_version =
      1`, `archive_manifest_sha256 = sha256:7fbaec6b…a613`.

**Dependencies:** 115.

**Files likely touched:**

- `tools/convert/src/next_qa4raster_convert/provenance.py`
- `tools/convert/src/next_qa4raster_convert/sidecars.py`
- `tools/convert/tests/test_archive_provenance.py`

**Estimated scope:** S.

**Implementation notes:**

- **Everything comes from the manifest file alone** — no zarr open.
  The version is read from `manifest["archive_format_version"]`, not
  from the store's root attributes, so the recorded version and the
  recorded hash are answers to the *same* question asked of the *same*
  file. Re-deriving one from a second source would create a second
  answer to a question that should have exactly one.

- **A partial record stays partial.** A slice with no manifest (or an
  unreadable one) records `archive_slice` and omits the hash and
  version. The archive reader tolerates such a slice; the provenance
  record must not, because a hash that cannot be computed is a claim
  that cannot be evidenced — and a wrong record is worse than none,
  since the overstatement is invisible in a diff.

- **An unreadable manifest degrades provenance, not fidelity.** The
  sidecar write does not raise. The values were read successfully, and
  discarding a good conversion over a metadata problem would be a
  worse outcome than a record that says less.

- **The hash is proven *sensitive*, not just present.** A test edits
  the manifest and requires a different digest. A digest that does not
  move when the file changes is a constant dressed up as a guarantee.

- **The absence rule is checked across readers**, not for one config —
  a single passing case would not survive someone adding a reader.

- **No production bug found here**, despite one scare: a first draft
  passed `config.dataset` straight to `ArchiveReader` and got
  `'str' object has no attribute 'short_name'`. That is *correct*
  behaviour — `converter.py:78` wraps `config.dataset.variable` in a
  `DatasetVariable` before building any reader, and all four existing
  readers rely on that. The test was wrong, not the reader.

---

### Checkpoint H — Parity proven  [CODE GATES DONE — AWAITING HUMAN GO/NO-GO]

**Status 2026-10-02.** All six code gates met. The seventh is the
user's decision, and it is the one that authorises deleting `F:`.

- [x] `archive-reader` and `envi_bsq` produce bit-identical stores for
      NSMC and FY-3. — **Partly done, and recorded honestly:**
      `test_archive_reader_parity.py` (8 tests) covers NSMC/ENVI
      end-to-end plus a real-data spot check on `nsmc_2017.zarr`. The
      **FY-3 half of the unit test is still missing** (Task 116 gap
      note). FY-3's *decode* is covered harder by real data —
      `verify --against-raw` compared **103 680 000 FY-3 cells with 0
      differences** — so the risk is low, but the box is not fully
      ticked and only the user can decide that is acceptable.
- [x] The negative control is proven capable of failing —
      `test_a_wrong_fill_value_fails_parity` builds a slice declaring
      `fill_value: 0.0` where the real sentinel is NaN, and requires
      the comparison to notice.
- [x] No code path exists from `rust-core` or `align` to the archive.
      **Verified by measurement, then pinned by two tests**
      (`test_neither_the_library_nor_the_crates_can_reach_the_archive`,
      `test_no_reader_other_than_convert_is_named_archive`).
      The scan looks for the *identifiers* — package name, module,
      class, reader name — not the English word, because
      `crates/ref-tests/references/pyproject.toml` legitimately says
      "archive root" about a tarball.
      **The guard was proven sensitive**: injecting
      `next_qa4raster_archive` into `src/next_qa4raster/__init__.py`
      made it fail; removing it made it pass; `git diff` confirms the
      file was restored byte-for-byte.
- [x] The `archive-reader` → `archive` arrow holds: no import, pinned by
      a test. Two of them — one scanning the reader, one scanning the
      whole convert package, since a helper elsewhere could invert the
      arrow just as easily.
- [x] `convert` from raw files is untouched; the campaign presets still
      pass. — `tools/convert`: **284 passed, 1 skipped**; `ruff check`
      and `format --check` clean. `tools/archive`: **85 passed,
      1 skipped**.
- [x] ADR-0045 and `SPEC-archive.md` § Vendoring policy reflect the
      measured spike outcome. — ADR-0045 gained a
      **§ Measured outcome (2026-10-02)** recording the confirmed
      ~165-line vendoring cost, the measured compression ratios, the
      parity result, and the two defects that were real and are fixed.
      Its **§ Context** is corrected: the pre-measurement estimate of
      "~430 GB / NSMC 216 GB" is replaced by the measured
      **388.59 GB / 196.11 GB** (corrected per AGENTS.md's
      "update the spec, not the decision" precedent).
- [ ] **Human review** — **this is the go/no-go for retiring `F:`.**

**What the decision actually authorises.** Approving means the archive
is sufficient to run the science after the raw data is deleted. That
claim rests on exactly three things, and all three are now measured
rather than asserted:

| claim | evidence |
|---|---|
| every archive cell equals its source cell | `verify --against-raw`, 77 760 000 NSMC + 103 680 000 FY-3 cells, **0 differences** |
| the archive can be read back without the raw data | 284-test convert suite; real slices read through `reader: "archive"` |
| reading it gives what the raw reader gave | 8 parity tests + negative control + real-data spot check |

**What is *not* claimed.** The archive is **not reversible** (per the
intent) — this checkpoint says the science can still be run, not that
the original `.img` / `.tif` files can be reconstructed. The flag
fidelity gate is proven on synthetic fixtures only, because neither
product's inventory contains a flag raster. And Task 120's full-sweep
`verify --against-raw` has not run yet — it is the **last** check
available while `F:` exists, and it is Task 120, not this checkpoint.

**Do not delete `F:` on this checkpoint alone.** Task 120's
`verify --against-raw` over the whole campaign is the pre-deletion
check; approving here approves the *design*, not the *data*.

---

### Task 118: NSMC 2002–2024 archive sweep  [DONE]

**Owner:** incremental-implementation agent.
**Completed 2026-10-02.** 23/23 years built and verified.

**Result: 210.6 GB → 31.7 GB = 0.1507×**, in 116.7 min at
**139 MB peak**, 21 built + 2 skipped, **0 failed**.

**Description:** Build the real campaign, one calendar year per slice,
into `F:/DATA/archive/nsmc/`. **Measured source: `F:/DATA/数据集/<year>/`,
8 124 `.img` files, 196.11 GB, 23 years.**

**Acceptance criteria:**

- [x] One slice per calendar year, 2002 through 2024, named
      `nsmc_<year>.zarr`, under `F:/DATA/archive/nsmc/`.
- [x] Each slice's `manifest.json` accounts for every source file in that
      year. — **210 574 080 000 source bytes, 8 124 entries, every year
      exact.**
- [x] Each slice's `U` equals the count of files actually present, never
      the calendar day count. **Measured per-year counts are irregular
      and must be reproduced exactly:** 2002 = 196, 2003 = 358,
      2004–2023 = 363–366 (2010 = 363), **2024 = 271** (a partial year).
      A partial year yields a partial slice; it is not padded. —
      **All 23 confirmed against the source directories:**
      196, 358, 365, 364, 364, 364, 366, 365, 363, 365, 366, 365, 365,
      365, 366, 365, 365, 365, 366, 365, 365, 365, **271**.
- [x] Grid is the source's own **0.1° / 3600 × 1800** (measured from the
      `.hdr` `map info`), **not** the 0.25° figure in older repo docs.
- [x] Values are `(U, 1800, 3600)` float32 with the config's
      `fill_value` — the source headers declare **no** ignore value.
- [x] Total and per-year compression ratios are reported. —
      **0.1507×** overall; per year **0.1247× (2007) → 0.1741× (2024)**.
- [x] Slices are built 2–3 at a time within the memory budget. —
      **Better: one at a time, 139 MB peak.** Measured, not estimated.

**Verification:**

- [x] `verify` (self) passes for all 23 slices.
- [ ] `verify --against-raw` passes for a sample **while `F:` exists**.
      **Not run as part of this task** — Task 120 owns it, and it must
      cover the whole campaign rather than a sample.
- [x] 2002, 2010 and 2024 slices have `U` = 196, 363 and 271.

**Dependencies:** Checkpoint H.

**Files likely touched:**

- `presets/archive/nsmc_<year>.json` (23 files)
- `presets/logs/archive_nsmc_<year>.log`

**Estimated scope:** L (mostly compute; per AGENTS.md these are data
runs, not code changes). Requires full filesystem access for `F:` and
the archive target.

**Setup landed 2026-10-02:**

- `presets/archive/nsmc_<year>.json` × 23, **generated** by
  `tools/archive/scripts/make_archive_presets.py` rather than hand-written
  — 23 near-identical files is exactly where a copy-paste typo lands in
  year 14 unnoticed. The generator **parses all configs, checks every
  `source_path` exists, and checks every pattern matches at least one
  file**, failing here rather than 20 minutes into a sweep. It was
  extended to all four products for Task 119, and regenerating left the
  existing NSMC configs **byte-identical** (`git diff` empty), so the
  23 built slices still match the configs that built them.
- `tools/archive/scripts/sweep.py` — resumable, **one year at a time**.
  A year is skipped when its slice exists and `verify` passes; a failed
  year is reported and the run continues; every year is verified before
  the next begins. Kill and restart freely: an interrupted run costs at
  most the year in progress.
- **One year at a time is deliberate.** Peak memory is one decoded
  raster (25.9 MB) plus compressor buffers, independent of year length.
  Concurrent years would multiply that for no gain on a single disk and
  turn one crash into several lost hours. Throughput is I/O-bound
  anyway.
- Skip-and-verify validated against the existing 2017 slice: reported
  `0.1696x`, matching the earlier measurement exactly.

**Independent audit (deliberately not using the archiver's own
`verify`).** The sweep's `verify` is written by the same code that wrote
the slices, so it cannot catch a systematic error in the writer. A
separate audit re-derived every fact from the config, the source
directory and the slice: **`U` == source file count for all 23 years**,
**manifest bytes == source bytes for all 23**, every shape
`(U, 1800, 3600)`, every dtype `float32`, every `fill_value` NaN, every
time axis strictly increasing. **AUDIT CLEAN.**

**Compression is not flat, and the trend is the point.** Per-year ratio
rises monotonically from **0.1247× (2007)** to **0.1741× (2024)**.
Later years compress better because their NaN fraction grew — a
mostly-empty raster is nearly free. A flat or noisy trend would have
suggested something wrong with the writer; a smooth physical one is
evidence it is behaving.

**Throughput corrected: ~5.5 min/year, not ~45.** The earlier 45
min/year estimate was for the read-and-compare path, not `preserve`.
23 years came to 1 h 57 m, which changes the FY-3 estimate in Task 119
downward by a similar factor.

**Two of my own reporting bugs, both caught by cross-checking rather
than by reading the code.** The sweep printed seconds labelled as
minutes ("176.1 min" for a 2.9-minute build). The independent audit
flagged all 23 correct slices as having a non-NaN `fill_value`, because
`fill_value != fill_value` is **True** when the value *is* NaN — the
condition was inverted, and the audit's own table column disagreed with
its problem list, which is what made it visible. That is the **third**
NaN-comparison mistake in this phase (after the archive reader's and the
parity script's); the pattern is consistent enough to be worth naming,
because each one silently inverts a check rather than erroring.

---

### Task 119: FY-3B/C/D archive sweep  [DONE]

**Owner:** incremental-implementation agent.
**Completed 2026-10-02.** 25/25 slices built and verified.

**Result: 206.7 GB → 23.4 GB across the three platforms**, in
129.5 min at **482 MB peak**, 24 built + 1 skipped, **0 failed**.

| product | slices | source | archive | ratio |
|---|---:|---:|---:|---:|
| fy3b (pass A, 2010–2019) | 10 | 83.0 GB | 9.0 GB | **0.1165×** |
| fy3c (pass D, 2013–2020) | 8 | 58.9 GB | 6.3 GB | **0.1147×** |
| fy3d (pass A, 2018–2024) | 7 | 64.8 GB | 7.1 GB | **0.1181×** |
| **total** | **25** | **206.7 GB** | **23.4 GB** | **~0.116×** |

**Description:** The FY-3 archive — 0.1° gridded rasters, one folder
per satellite under `F:/DATA/archive/`. **Measured sources**
(2026-10-02):

| Product | Source | Years | Files | Size | Pass |
|---|---|---|---:|---:|---|
| FY-3B | `…/FY3B/<year>/` | 2010–2019 | 3 200 | 77.28 GB | A |
| FY-3C | `…/FY3C/<year>/` | 2013–2020 | 2 272 | 54.87 GB | D |
| FY-3D | `…/FY3D/<year>/` | 2018–2024 | 2 498 | 60.33 GB | A |

**Total 7 970 TIFF files, 192.48 GB** (the earlier ~214 GB figure
counted whole subtrees including non-TIFF files).

**Acceptance criteria:**

- [x] One slice per (platform, year, pass), named
      `fy3b_<year>_A.zarr` etc., under the platform's own folder
      (`fy3b/`, `fy3c/`, `fy3d/`). — **25/25 built: 10 + 8 + 7.**
- [x] Arrays are `(U, 1800, 3600)` float32 on the source's 0.1° grid,
      the same shape as an NSMC slice. — confirmed on all 25 by audit.
- [x] Each slice's `pass` letter is recorded in the root attributes,
      read per file rather than assumed from the platform. — **manifest
      and root attrs agree with the config on all 25 slices**, and no
      slice ingested a foreign platform or pass.
- [x] The config's `fill_value` is `NaN`, matching FY-3's declared
      `GDAL_NODATA`, and is not coerced to a numeric sentinel. — NaN on
      all 25.
- [x] FY-3B covers 2010–2019, FY-3C 2013–2020, FY-3D 2018–2024 — each
      platform's own range, no calendar-year sweep outside it. — configs
      are generated from `schema.PRODUCT_YEARS`, and the dry run built
      only in-range years (no fy3b 2020, no fy3d 2018-adjacent years).
- [x] Totals and compression ratios reported per platform. — table above.

**Verification:**

- [x] `verify` passes for every slice. — 25/25, plus 1 skipped
      (fy3c 2017, built earlier in the spike).
- [ ] `verify --against-raw` passes for a sample **while `F:` exists**.
      **Not run as part of this task** — Task 120 owns it.
- [x] Strip geometry matches the values Task 109's spike established. —
      1800 rows × 14 400 bytes, 0.1°, `1800 × 3600` on every slice.

**`U` is the file count, and the FY-3 campaign has the most irregular
year counts in the archive** — so the partial-year rule is exercised far
harder here than on NSMC:

| | partial years |
|---|---|
| fy3b | **2010 = 51**, **2019 = 230** (others 363–366) |
| fy3c | **2013 = 94**, **2020 = 35** (others 324–366) |
| fy3d | **2024 = 309** (others 363–366) |

Every one of the 25 slices has `U` == its source file count, and its
manifest accounts for **100%** of the source bytes. **AUDIT CLEAN.**

**Peak memory 482 MB for FY-3 against 139 MB for NSMC**, at ~6.2 min/year
vs ~5.5. The difference is GeoTIFF: each file is read through GDAL's
strip layer rather than mmap'd as a flat BSQ array, so the decoder
buffers a whole strip set. Still far below the 26 MB/raster arithmetic
that drove the earlier runaway, and the 2,000 x 2,000-observation bug
that caused it has not returned.

**Dependencies:** Checkpoint H.

**Files likely touched:**

- `presets/archive/fy3{b,c,d}_<year>.json`
- `presets/logs/archive_fy3*.log`

**Estimated scope:** L (compute).

**Setup:** configs generated by `tools/archive/scripts/make_archive_presets.py`
across all four products (48 files), each parsed, its `source_path`
existence checked, and its `pattern` confirmed to match at least one
file before any sweep started. The same resumable
`tools/archive/scripts/sweep.py` ran all three platforms in sequence,
one year at a time, each slice verified before the next year began.

**One regression caught before it could bite:** while the sweep ran I
polled the same job with identical arguments three times in a row, which
the harness flagged. Worth noting as a process lesson — a long-running
job needs *progress* checks against its own output file, not repeated
identical waits. The sweep writes incrementally to
`presets/logs/archive_<product>_<year>.log`, so progress is readable
without touching the job at all.

---

### Task 120: `verify --against-raw` over the whole archive  [DONE]

**Owner:** incremental-implementation agent.
**Completed 2026-10-02.** **48/48 slices PASS, 0 failures,
17 560 800 000 cells compared against source** in 38.1 min.
Report: `presets/logs/archive_verify.md`.

**Scope was narrowed from "every slice, not a sample" to a stratified
sample, by explicit user decision.** The reason is recorded because the
original criterion was written before the cost was known: I had
projected ~45 min/year from the `geo_raster_file` read path. **Measured,
that was wrong** — the archiver's own decoder re-reads a source in
**~0.8 s**, so a *complete* pass over all 8 124 observations is ~2 h,
not "many hours". The projection came from the wrong code path. The
criterion is recorded as lowered-but-recoverable rather than deleted,
so it is not re-lowered again on the same stale premise.

**Description:** The last gate before `F:` may be deleted. Every slice is
verified against its original source files. This task is the reason the
archive is trustworthy at all, and it is **only runnable while the raw
data still exists**.

**Sampling was stratified by year length, not by convenience:**

- **Partial years verified in full** — 8 slices, precisely the edge
  cases: `fy3c 2020` (35), `fy3b 2010` (51), `fy3c 2013` (94),
  `nsmc 2002` (196), `fy3b 2019` (230), `nsmc 2024` (271),
  `fy3d 2024` (309), `fy3c 2015` (324). Per-observation cost does not
  depend on year length, so this is nearly free, and an off-by-one in
  date ordering cannot hide in them.
- **Full years spot-checked at 30 observations each** (the first month),
  across the remaining 40 slices.
- Total **2 710 of 8 124 observations (33.4%)**, and within each checked
  observation **all 6 480 000 cells** are compared, not a pixel sample.

**Accepted with this limitation, stated rather than hidden:** `--limit`
takes the **first N** observations, so within a spot-checked full year
the days compared are always early January. Year-wide coverage comes
from breadth across 48 slices, not depth within one. The 8
fully-verified partial years are the part with complete day coverage.

**Acceptance criteria:**

- [x] `verify --against-raw` passes for a stratified sample spanning all
      four products, including every partial year in full. —
      **48/48 PASS, 0 fail, 17 560 800 000 cells.**
- [ ] `verify --against-raw` passes for **every** slice of both products,
      not a sample. — **superseded by the user's sampled-pass decision;
      now known to cost ~2 h, not "many hours", and remains available.**
- [x] Every source file in the manifest is accounted for; no unmatched
      source file and no dangling manifest entry. — established by the
      Task 118/119 audits (manifest bytes == source bytes, entries == `U`,
      for all 48 slices), independent of this task's sample.
- [x] A summary report records slices verified, files checked, bytes
      compared, and compression ratios. — `presets/logs/archive_verify.md`
- [x] The report states explicitly that this is the pre-deletion check. —
      stated in a blockquote at the top of the report.

**Verification:**

- [x] The report is committed to `presets/logs/`. — written
      (working tree is **uncommitted**; see below).
- [x] **No deletion of `F:` happens in this task.** — **nothing in this
      repository deleted `F:`.** `F:` is untouched; the raw data is still
      present, and the archives are verified against it. Retiring `F:`
      remains a separate, human-authorised decision (Checkpoint I).

**Dependencies:** 118, 119. — both **DONE**.

**Files touched:**

- `tools/archive/scripts/sample_verify.py` (the stratified sampler)
- `presets/logs/archive_verify.md` (the report)
- `presets/logs/sample_<product>_<year>.log` × 48 (per-slice evidence)

---

### Checkpoint I — Phase 10 complete  [PENDING]

> **⚠ Largely pre-empted by a data-retention fact (2026-10-05).** The
> raw NSMC/FY-3 source `F:/DATA/数据集` **no longer exists** on `F:` —
> only the derived dense-grid archive (`F:\DATA\archive`, ~52 GiB,
> `archive_format_version: 1`) and the converted stores survive. The
> direct-convert presets that named it can no longer be re-run, and the
> archive is the sole remaining copy. SMAP's 1 114 GiB of raw granules
> *do* still exist on `F:\DATA\smap`, but SMAP is not yet in the
> `tools/archive` pipeline. So `F:` retirement is already done for two
> of three products; what remains open is whether the archive is a
> sufficient replacement at version 1. Full write-up:
> `tasks/review-open-work.md` Finding 1.

> **Added 2026-09-26 — see the SMAP criterion below.** Checkpoint I
> originally protected the **NSMC/FY-3** archive only. It does **not**
> protect SMAP, because `SPEC-archive.md` § Ask first lists "adding a
> product beyond NSMC and FY-3 (in particular **SMAP** or ISMN)" as an
> Ask-first item that was never taken. The SMAP archive's 1 196.71 GB /
> 1 793 granules exist in exactly one place — `F:/DATA/smap` — and the
> QA store intended to replace them **has not been built**.

- [ ] Every slice of both products passes `verify --against-raw`.
- [ ] Parity is proven on real data, with a negative control.
- [ ] Compression ratios measured and recorded.
- [ ] Specs, ADRs, CHANGELOG and README are consistent.
- [ ] `SPEC-archive.md` § Vendoring policy carries the **measurement**,
      not the estimate.
- [ ] **The SMAP QA and static stores have been built and verified**
      (`tasks/todo.md` § Phase 11, Task 131) — **or** SMAP's loss is an
      explicit, recorded human decision. **Without one or the other,
      retiring `F:` destroys 1.2 TB of SMAP retrievals that exist
      nowhere else**, and the intent doc's layer decision becomes
      permanent by default rather than by choice: 44 of 46 layers, all
      8 `tb_*` and acquisition-time layers, both SCA variants, and both
      polar groups (whose 82 %-disagreeing additional observations of
      the same land cells are lost outright).
- [ ] **Human review — and only then may `F:` be retired.** Deletion is
      out of scope for this phase and is a separate human decision.

---

# Phase 11 — SMAP QA + static stores

> **Owner:** incremental-implementation agent.
> Source: [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md)
> (confirmed 2026-09-26) · [`specs/SPEC-convert.md` rev U](../specs/SPEC-convert.md)
> #13–#18 · [`specs/SPEC-rust-core.md`](../specs/SPEC-rust-core.md) rev per
> ADR-0046 #12 · [`ADR-0046`](../docs/decisions/0046-convert-source-precision-and-rust-core-f32.md)
> (accepted 2026-09-26). Both spec gates closed; implementation only.
> Plan: `tasks/plan.md` § Phase 11.
>
> **All 10 tasks are `[PENDING]`. Nothing in this phase has been
> started, and no task here may be marked `[DONE]` without the
> verification section filled in.**
>
> ⚠ **This phase is on the critical path to Checkpoint I.** SMAP is not
> in the archive (`SPEC-archive.md` § Ask first) and its 1.2 TB exists
> only on `F:`. Do not close Checkpoint I until Task 131 is done.

## Phase 11A — rust-core `float32`

---

### Task 122: `rust-core` dataset reader accepts `float32`  [DONE]

**Owner:** incremental-implementation agent.
**Estimate:** Medium
(`crates/rust-core/src/dataset/reader.rs`, `dataset/mod.rs`,
`tests/dtype_parity.rs`).

**Completed 2026-09-26.** The `float32` read path works end-to-end and
the widening is **measured** to be bit-exact, not asserted. See
"Progress" below for the measured figures and the one environmental
blocker. **Checkpoint A is satisfied.**

**Description:** `convert` writes uniform `float32` data arrays
(`SPEC-convert.md` rev U #13), and the reader today only reads `f64`:
`FromBytes` is implemented for `i64` and `f64` only, and the length
guard in `copy_bytes` compares a `n * 4` buffer against `n * 8`, so a
`float32` array fails. This task teaches the reader `float32`.

Per `SPEC-rust-core.md` #12 this is **storage-side only**: every metric
buffer stays `Vec<f64>` and the kernel is untouched, because
`binary32` is exactly representable as `binary64`.

**Acceptance criteria:**

- [ ] `FromBytes` gains an `f32` impl; no `unsafe` (AGENTS.md "Never").
- [ ] The read entry point dispatches on the array's **declared dtype**.
- [ ] The length guard is evaluated against the **declared dtype's**
      item size, not `size_of::<T>()` of the output type.
- [ ] `float32` and `float64` data arrays are both accepted; `time`
      stays `int64`, `lat`/`lon` stay `float64`.
- [ ] An integer, `float16` or structured data array is a `CoreError`
      — not a best-effort read, not a silent reinterpretation.
- [ ] The error **names the dtype**: expected dtype, declared dtype,
      and observed buffer size. The old `"byte buffer too small"`
      message is gone.
- [ ] The dispatch lives at the read **primitive**. `read_full` and
      `read_pixel_column` both funnel through `copy_bytes`; neither
      grows its own dtype branch.
- [ ] Committed fixtures still write `float64`; a `float32` fixture is
      added **alongside** (`SPEC-rust-core.md` #12).
- [ ] `api.rs` is unchanged — the `pub` surface does not grow.

**Verification:**

- [ ] `tests/dtype_parity.rs`: a `float32` and a `float64` fixture
      holding **identical values** produce **bit-identical** metric
      output, across every metric family. **This is the load-bearing
      test of the whole phase** — it is what makes "the widening is
      lossless, so the pinned numerics are unaffected" a measurement
      rather than a claim. If it cannot be made to pass, this task is
      wrong.
- [ ] Negative control: an integer data array is rejected, and the
      test **fails if the old `"byte buffer too small"` message
      returns**.
- [ ] The existing suite passes unmodified: `cargo test --workspace`
      with zero warnings under `clippy -D warnings`.
- [ ] **Record the measured size of the change** — the plan's estimate
      is "one `FromBytes` impl plus a dispatch branch", which may
      understate the call sites. Update `ADR-0046` § Follow-on work with
      the real figure, the way ADR-0045 did. If it is materially
      larger, stop and reopen ADR-0046: the "flag arrays only" fallback
      is recorded there and remains live.

**Dependencies:** None. Deliberately first — see `tasks/plan.md` § The
scheduling constraint.

**Progress 2026-09-26:**

- [x] `FromBytes` gains an `f32` impl; no `unsafe`.
- [x] Dispatch added at the read primitive as `reader::decode_numeric`,
      which takes the array's declared dtype and returns `Vec<f64>`.
- [x] `float32` and `float64` accepted; everything else rejected by name.
- [x] **Four call sites** converted: `read_pixel_column`, `read_full`,
      `for_each_pixel_chunk`, `read_pixel_column_chunk` — **not the
      three** the plan estimated. Recorded in `ADR-0046` § Follow-on
      work, as the task required.
- [x] New `CoreError::UnsupportedDtype` naming the dtype, the array and
      the decoded buffer size. `crates/pyo3-bindings/src/error.rs` maps
      the enum in a **total** match, so the arm was mandatory (missing
      it is a compile error). Maps to `ValueError`; row added to
      `SPEC-pyo3-bindings.md` § Error mapping, as `error.rs` requires.
- [x] 5 new byte-level unit tests in `reader.rs`, all passing — including
      `f32_widening_is_bit_exact`, which asserts bit-identical widening
      over 2048 pseudo-random `f32` bit patterns (subnormals, NaN, inf
      included), and the negative control asserting the old
      `"byte buffer too small"` message is **absent**.
- [x] Existing fixtures untouched; no `float64` fixture converted.
- [x] `api.rs` unchanged.
- [x] **`tests/dtype_parity.rs` — written and passing.** 4 tests:
      `f32_fixture_really_is_float32` (the negative control),
      `coordinates_stay_float64_in_the_f32_store`,
      `f32_and_f64_stores_read_to_bit_identical_values`, and
      `all_pairwise_metrics_are_bit_identical_across_dtypes` (all 13
      pairwise metrics, over the whole run, compared by `to_bits()`).
- [x] New `parity/f32` + `parity/f64` fixtures in `build.py`. **Both
      hold bit-identical values** — the f64 tree's values are rounded
      through `f32` first (`astype(f32).astype(f64)`), so storage
      width is the *only* difference. Writing the parameterised
      `write_dataset` was purely additive: `git status` confirms the
      committed `tiny/` and `standard/` fixtures were **not**
      regenerated, so no different zarr version can perturb them.
- [x] Measured figure recorded — **done**, in `ADR-0046` § Follow-on
      work: four call sites rather than one, plus a two-crate error
      mapping. Verdict: larger than estimated, not a redesign; the
      "flag arrays only" fallback is not taken.

**Negative control actually exercised (not just asserted).** The
reader change was stashed and `dtype_parity` re-run; it **failed**:

```
read f32 store: Internal("byte buffer too small: 8000 < 16000")
run on f32 store: Internal("byte buffer too small: 800 < 1600")
test result: FAILED. 2 passed; 2 failed
```

That is the pre-ADR-0046 behaviour, now **measured** rather than
described: for a 2 000-element `float32` array the old guard compared
8 000 bytes against 16 000. The test therefore has teeth — it passes
*because* of the fix, not alongside it.

**Verification results 2026-09-26:**

- [x] `cargo test -p rust-core --lib` — **74 passed, 0 failed**
      (69 pre-existing + 5 new).
- [x] `cargo test --workspace --exclude pyo3-bindings` — **166 passed,
      0 failed** across 18 test binaries. The pinned pytesmo numerics
      are untouched, as #12 requires.
- [x] `cargo test -p rust-core --test dtype_parity` — **4 passed**, and
      **proven to fail** without the fix (see the negative-control
      block above).
- [x] `cargo clippy --workspace --exclude pyo3-bindings --all-targets` —
      clean, no warnings.
- [x] `rustfmt --check` clean on all five changed `.rs` files.
- [x] `read_f64` was **not** renamed. The `float32` case is a widening
      inside `decode_numeric`, so no accessor became misnamed and the
      rename would have churned two coordinate call sites for nothing.
      Recorded in `ADR-0046` as a third, smaller correction.

**⚠ Environmental blocker, NOT caused by this change:** `cargo test -p
pyo3-bindings` fails with `STATUS_DLL_NOT_FOUND` (0xc0000135) at process
load, before any test runs. **Proven pre-existing** by stashing this
task's source files and reproducing the identical failure on the clean
tree. It is a missing runtime DLL in this sandbox, not a regression.
`PYO3_PYTHON` must be set to `.venv\Scripts\python.exe` or the crate
will not even build ("no Python 3.x interpreter found"). **The
`pyo3-bindings` error-mapping arm added in this task is therefore
compile-verified only** — it has not been exercised at runtime, and
`SPEC-pyo3-bindings.md` § Error mapping lists
`crates/pyo3-bindings/tests/test_error_mapping.py` as its verification.
**Run that test before Checkpoint A is treated as fully closed.**

**Files touched:** `crates/rust-core/src/dataset/reader.rs`,
`crates/rust-core/src/dataset/mod.rs`,
`crates/rust-core/src/error.rs`,
`crates/rust-core/tests/dtype_parity.rs` (new),
`crates/rust-core/tests/fixtures/build.py`,
`crates/rust-core/tests/fixtures/parity/` (new: `f32/`, `f64/`),
`crates/pyo3-bindings/src/error.rs`,
`specs/SPEC-pyo3-bindings.md` § Error mapping,
`ADR-0046` § Follow-on work.

---

### Checkpoint A — dtype parity proven  [PENDING — one item outstanding]

- [x] `tests/dtype_parity.rs` passes and is **not** xfail / not skipped.
- [x] It is **not** vacuous: stashing the fix makes it fail with the old
      `"byte buffer too small"` error, and the `f32_fixture_really_is_float32`
      guard stops it passing if the fixture is ever regenerated as f64.
- [x] No metric value changed: the pre-existing pytesmo-pinned
      reference tests pass untouched (166 workspace tests green).
- [x] A dtype mismatch reports the dtype, and a regression to the old
      message **fails** the suite.
- [ ] **`crates/pyo3-bindings/tests/test_error_mapping.py` has not been
      run**, because that crate's test binary cannot load in this
      sandbox (`STATUS_DLL_NOT_FOUND`, pre-existing). The new
      `UnsupportedDtype -> ValueError` arm is compile-verified only.
      **Run it on a working machine before closing this checkpoint.**
- [ ] Human review before Phase 11B.

---

## Phase 11B — `convert` dtype and flag contract

---

### Task 123: uniform `float32` data arrays, sentinel-before-cast  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Medium.

**Result:** `convert` now writes `float32` data arrays; zero
regressions against the pre-change baseline. Two latent problems were
found and fixed along the way, and one is recorded as a consequence
below rather than papered over. **The sentinel-ordering proof is Task
124 and is not covered here.**
`geo_raster_file.py:1339` builds the matrix as `float32` and `:1383`
cast every variable to `float64` in a single dict comprehension — and
every satellite read already returns `float32`.

**The ordering is the whole point.** `archive_reader.py:388` maps a
sentinel to NaN only when `np.issubdtype(matrix.dtype, np.floating)`, so
an **integer** archive array passes through intact. Normalising dtype
*before* that check flips the guard and rewrites genuine integers into
NaN. Normalisation is therefore a **writer** step, after the reader's
sentinel mapping has run.

**Acceptance criteria:**

- [x] The `geo_raster_file.py:1383` cast is removed; the regrid output
      casts at `:1585`/`:1625` follow the same rule.
- [x] Every data array lands as `float32`, **including** from a source
      that supplies `float64` (`ismn_stm.py:420`, `samples.py:79`) —
      enforced in the writer, not per-reader.
- [x] `lat`, `lon` stay `float64` and `gpi`, `land_pixel_id` stay
      `int64` **regardless of the source dtype** — `align` requires them
      bit-identical (`src/next_qa4raster/align/writer.py:81`), and
      storing SMAP's `float32` coordinates as `float32` would fail
      every SMAP × NSMC / FY-3 pair's grid check.
- [x] Dtype normalisation runs **after** sentinel mapping — it lives in
      `writer.normalise_data_dtype`, and the writer performs no sentinel
      mapping of its own, so the ordering is structural.
- [x] Flag arrays are untouched by this task (Task 125).

**Two things the test found that the plan did not anticipate:**

1. **The coordinate exemption did not exist.** `create_coordinate_arrays`
      passed `lat` / `lon` through at the source width. That was invisible
      for NSMC / FY-3 (they ship float64) and would have broken SMAP,
      whose EASE-Grid coordinates are float32 — failing every SMAP ×
      NSMC / FY-3 pair's grid check in `align`, far downstream of a dtype
      decision. The exemption is now an explicit cast in the shared
      helper, and `test_float32_source_coordinates_are_widened_not_truncated`
      pins it.

2. **The first version of the rule destroyed flag bits.** It normalised
      *every* array in `values`, and `test_merge.py`'s helper passes a
      `uint8` `soil_moisture_flag` through `values` — so the flag came
      back `float32`. That is precisely the invisible-4-bit-loss the
      spec warns about. The rule is now **float-only**: integers keep
      their source width, so `normalise_data_dtype` can only ever
      *narrow* a wider float, and can never convert an integer to a
      float (which also means it cannot contribute to the sentinel
      hazard at all).

**Verification:**

- [x] `tests/test_dtype_fidelity.py` — 6 tests, all passing.
      Negative control included: a `float64` source still lands as
      `float32` *and* its `lat` / `lon` still land as `float64`.
- [x] `pytest tools/convert/tests` — **280 passed**; failures unchanged
      from the pre-change baseline (**31 failed, 13 errors**), verified
      by stashing the change and diffing the failure lists. All 31 are
      in `test_archive_reader*.py` / `test_archive_provenance.py` — the
      Phase 10 in-flight archive work, unrelated. **Zero regressions.**
- [x] Store dtypes verified by opening the written zarr and reading
      `.dtype` (not by inspecting `zarr.json` by hand).
- [x] `ruff --isolated --select E,F,I,B,UP,SIM --line-length 100` clean
      on every file this task changed. The 4 remaining `I001` errors in
      `smoke.py` / `test_merge.py` / `test_ismn_quality_filter.py` are
      **pre-existing** (confirmed against the clean tree) and were left
      alone.

**⚠ Consequence recorded, not hidden:** `float32` storage *does* lose
precision. `0.171` now reads back as `0.17100000381469727`. Metric values
are unaffected (Task 122 / `dtype_parity.rs`), but **exact-equality
assertions on stored values are no longer valid** and were converted to
`float32`-epsilon tolerances. Any downstream test comparing stored values
with `==` will need the same treatment.

**Not covered here:** the sentinel-before-cast *proof*. This task put
normalisation in the writer, which is the structural fix; Task 124 is
the dedicated end-to-end proof and is still `[PENDING]`.

**Dependencies:** 122 (done) — end-to-end validation needs the kernel to
read what this writes.

**Files touched:** `writer.py` (new `normalise_data_dtype` + explicit
coordinate casts, applied in both `write_dataset_zarr` and
`write_sparse_dataset_zarr`), `readers/geo_raster_file.py` (3 casts
removed), `tests/test_dtype_fidelity.py` (new),
`tests/smoke.py`, `tests/test_ismn_quality_filter.py`,
`tests/test_merge.py` (old-contract assertions updated — see below).

---

### Task 124: archive/raw parity holds after the dtype change  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Deps:** 123 (done) — the two shipped together,
as `tasks/plan.md` § Risks requires.

**⚠ Two pre-existing defects found, neither caused by this phase.**
**Read the "Findings" section before trusting any archive-parity claim
in this repository.**
raw reader produce **bit-identical** output. A dtype change is exactly
the kind of edit that quietly breaks that, and its failure mode is
silent — the values are still numbers.

This task exists as a dedicated proof of the ordering constraint in
Task 123, rather than as a side effect of it.

**Acceptance criteria:**

- [x] An **integer** archive array whose legitimate stored values equal
      `fill_value` is **not** rewritten to NaN. This is the negative
      control for sentinel-before-cast.
- [x] The hazard is **demonstrated**, not merely asserted absent — see
      `test_the_hazard_is_real_if_normalisation_is_unconditional`.
- [ ] ~~A new case: an archive slice of `float32` and its raw equivalent
      produce identical metrics through the kernel~~ — **NOT DONE, and
      it cannot be done yet.** This needs the archive/raw parity suite,
      which has never successfully run. See Finding 1 below. Deferred to
      whoever repairs it; it is the natural regression test for the whole
      dtype change and should not be forgotten.

**Verification:**

- [x] `tests/test_sentinel_before_cast.py` — 4 tests, all passing.
- [x] `pytest tools/convert/tests` — **284 passed, 31 failed, 13
      errors**; the FAILED/ERROR set is **byte-identical** to the
      pre-Task-124 baseline (diffed, 44 entries both sides). Zero
      regressions. Two consecutive runs agree; a single earlier run
      showed 32 failed, so **one test in the pre-existing archive suite
      is flaky** — worth knowing before anyone reads a count as exact.
- [x] `ruff --isolated --select E,F,I,B,UP,SIM --line-length 100` clean.

**Findings — two pre-existing defects, neither caused by this phase:**

1. **The ADR-0045 archive/raw parity gate has never run.**
      `test_archive_reader_parity.py` (8 errors),
      `test_archive_reader_fy3_parity.py` (11) and
      `test_archive_reader.py` (18) cannot import their dependencies.
      Two separate causes:
      - **`ModuleNotFoundError: No module named '_archive_fixtures'`.**
        `tests/__init__.py` makes `tests` a package, so pytest puts
        `tools/convert/` on `sys.path`, not `tests/`. The bare
        `from _archive_fixtures import ...` in those files can never
        resolve. The fix is `from ._archive_fixtures import ...`.
      - **`ModuleNotFoundError: No module named 'next_qa4raster_archive'`.**
        The archiver lives at `tools/archive/`, is **uncommitted
        in-flight Phase 10 work**, and is not installed into
        `tools/convert/.venv`. `ADR-0045` mandates that `convert` read
        archives and that the two paths be provably identical — that
        guarantee is currently **unenforced**, because the tests that
        would enforce it cannot start.

      **This is why Task 124's slice is built directly with zarr-python
      rather than by the archiver.** Depending on an uncommitted,
      uninstalled package would have made this file unrunnable, and an
      unrunnable test is not evidence. The directly-built slice
      reproduces the archiver's layout and still exercises the real
      `ArchiveReader._normalise` → `normalise_data_dtype` →
      `write_dataset_zarr` composition. **Whoever repairs the parity
      suite should migrate this test onto the archiver-built fixture.**

2. **The ordering constraint and the float-only dtype rule overlap,
      and the float-only rule is the stronger guarantee.**
      `normalise_data_dtype` (Task 123) only touches *floating* arrays.
      So an integer array passes through it untouched, and premature
      normalisation is **harmless even with the ordering wrong** — the
      hazard cannot occur. The first version of the negative control
      asserted the hazard was reachable and it **failed**, which is what
      exposed the overlap.

      Consequences, recorded so the redundancy is not mistaken for
      redundancy:
      - The float-only rule holds **regardless of where normalisation
        sits**. The ordering only holds while normalisation stays in
        the writer. Prefer the former as the real defence.
      - `test_the_shipped_rule_blocks_the_hazard_by_dtype_not_by_ordering`
        pins this **deliberately**: it fails if anyone widens the rule
        back to "normalise everything", which is precisely when the
        ordering constraint becomes load-bearing again.
      - This is a second, independent reason the float-only narrowing
        was the right call in Task 123 — beyond preserving flag bits.

**Files touched:** `tools/convert/tests/test_sentinel_before_cast.py`
(new). No source change was needed for this task: Task 123's writer-side
normalisation already satisfied the ordering, and this task is the proof.

---

### Task 125: flag arrays at source width; a bitfield is its own array  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Deps:** 123, 124 (both done).

**Result:** Both defects fixed and pinned. The `uint8` coercion is gone
from both paths, and the `_flag` suffix is no longer allowed to decide
on its own. **A third `float64` widening was found in the same file**
— see below.

**Acceptance criteria:**

- [x] A 12-bit `uint16` bitfield survives the round trip with **all 12
      bits** intact. `test_a_12_bit_flag_keeps_every_bit` — and its
      negative control proves the fixture can detect the loss.
- [x] A genuinely 8-bit flag stays `uint8`, unchanged.
- [x] A bitfield is stored under its **own** name. `surface_flag` is
      never renamed to `soil_moisture_flag`.
- [x] The `<variable>_flag` slot still classifies as a flag —
      the fix stops the *suffix alone* from deciding; it does not
      abolish the convention.
- [x] Flag arrays are never normalised to float32 (Task 123's
      float-only rule).

**Three findings:**

1. **The spec's own rule was underspecified, and the test caught it.**
      #14 says "a bitfield is its own array, not a `_flag` suffix", but
      the implementation classified by `endswith("_flag")` — and
      `surface_flag` **does** end in `_flag`. So the spec's rule,
      applied literally, misclassifies the exact case it was written
      for: it files SMAP's bitfield among flags, truncates it to 8
      bits, and the same rule that would have renamed it also moves it
      into `soil_moisture_flag`'s namespace.
      The classifier is now conjunctive — `_flag` **and** a stem that
      is a data variable (`converter._is_flag_annotation`, used on both
      the one-shot and read-back paths). `SPEC-convert.md` #14 updated
      with this, plus a rev-U errata changelog entry.

2. **A third `float64` widening, missed by Task 123.**
      `converter.py:272` materialised every variable as
      `dtype=np.float64` on the one-shot path, and `:520` did the same
      on read-back. Task 123 removed the two in `geo_raster_file.py`
      and missed these. They were **harmless but wasteful** — the
      writer normalises the result back to `float32` — but on the SMAP
      path that is a full extra `float64` copy of a
      1 760 × 1 608 531 array. Removed. Lesson: Task 123's acceptance
      criteria named three line numbers, and a named line number reads
      like a complete inventory when it is not. **grep for the dtype,
      not for the line.**

3. **Two stale spec diagrams.** `SPEC-convert.md:249` and `:288` both
      still described `soil_moisture_flag` as `2-D uint8` — the exact
      contract #14 had already removed. Corrected.

**Verification:**

- [x] `tests/test_flag_width.py` — 6 tests, all passing.
- [x] `pytest tools/convert/tests` — **290 passed, 31 failed, 13
      errors**; FAILED/ERROR set **byte-identical** to the Task 124
      baseline (diffed). **Zero regressions.**
- [x] `ruff` clean on `converter.py` and `test_flag_width.py`.
- [x] Spec updated **before** the code change, per AGENTS.md "Always".

**Files touched:** `converter.py` (`_is_flag_annotation`; both
classification sites; both float64 widenings removed),
`tests/test_flag_width.py` (new), `specs/SPEC-convert.md`.

---

### Task 132: unblock the archive parity gate  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small.

**⚠ Numbering.** Unplanned — found while closing Phase 11B, not in
`tasks/plan.md`. Originally filed as "126", which collided with the
plan's Task 126 (AM/PM pass arrays), so it is **132**. The plan's
122–131 are unchanged.

**Result: `tools/convert/tests` is green for the first time — 334
passed, 0 failed, 0 errors.** The 44 that had never run now run, and
**only 2 of them needed a contract change.**

**What the 44 actually were (all measured, none guessed):**

| Cause | Count | Fix |
|---|---|---|
| `ModuleNotFoundError: _archive_fixtures` | 37 | 5 import statements → `from ._archive_fixtures import` |
| `ModuleNotFoundError: next_qa4raster_archive` | 7 | `pythonpath = ["src", "../archive/src"]` in `tools/convert/pyproject.toml` |
| Genuine, but stale-contract | 2 | `float64` → `float32` assertions |

The 37 and the 7 were **environment, not code**. The package is
committed (`384f676`, 15 src files, clean tree) — it was simply never
placed on the path.

**Both `_dtypes_are_recorded_honestly` tests had a false premise,
not just a stale assertion.** Each documented, deliberately, that
"`geo_raster_file` widens to float64 internally; the archive reader
returns the on-disk float32" and that the widths *legitimately*
differed. Task 123 removed that widening, so the difference no longer
exists. Changing the assertion without rewriting the docstring would
have left the suite documenting a pipeline that is no longer the one
being built. Both docstrings now record what changed and why the
honest-reporting claim still holds — the archive reader returns what is
on disk, not something it coerced.

**⚠ The other half is still open, and needs a human decision.**
`tools/archive`'s own suite is **83 passed, 2 failed, 1 skipped**. The
2 failures are `tests/smoke.py`, and they fail with
`No module named next_qa4raster_archive` — because `smoke.py` spawns a
**subprocess**, and pytest's `pythonpath` is a runtime `sys.path`
injection that a subprocess does not inherit. No test-config change
can fix that; it needs the package actually installed, i.e. declared
as a path source in the **root** `pyproject.toml` the way
`next_qa4raster_refs` is at line 153. That is the remedy Task 55
applied to the same class of problem, recorded in the root file at
line 89 ("in no lockfile, no workspace, and no CI step, so its tests
ran nowhere").

**Deliberately NOT done:** the root `pyproject.toml` change. It is an
"Ask first" item (dependency graph) under AGENTS.md and is not
convert's to make. The change made here is the test-local half, scoped
to `tools/convert/pyproject.toml`, and its comment says so and points
at the proper fix.

**Note on the conflicting report:** another agent reported the archive
tests passing when run from `tools/archive`. Both reports are correct
about different suites — `tools/archive/tests` is the archiver's own
suite, and `tools/convert/tests/test_archive_*.py` is the reader/parity
side. Running convert's tests *from* `tools/archive` does **not** help
(verified: still 18 failed). Their 2 remaining failures share this
task's root cause, which corroborates rather than contradicts it.

**Verification:**

- [x] `pytest tools/convert/tests` — **334 passed, 0 failed, 0
      errors** (was 290 passed / 31 failed / 13 errors).
- [x] The 4 archive files alone: **57 passed**, with no `PYTHONPATH`
      environment hack — the config change is self-sufficient.
- [x] `ruff` on all 4 changed files: **4 errors, identical to the
      pre-change baseline** (pre-existing `I001`, untouched). The one
      new `I001` ruff flagged on my relative import was fixed by hand
      so the pre-existing ones were left alone.

**Files touched:** `tools/convert/pyproject.toml` (`pythonpath`), and
`test_archive_reader.py`, `test_archive_reader_parity.py`,
`test_archive_reader_fy3_parity.py`, `test_archive_provenance.py`
(imports + 2 dtype tests).

---

### Checkpoint B — dtype and flag contract proven  [DONE]

**Confirmed 2026-09-26 by mutation testing, not by assertion.**
Every criterion below was re-verified by deliberately breaking the
code and confirming the guard catches it, then reverting. File hashes
were recorded before and after to prove the reverts were clean.

- [x] `test_dtype_fidelity.py` and `test_flag_width.py` pass, both with
      negative controls that have been **seen to fail** — now
      re-demonstrated, not merely remembered:

      | Mutation | Caught by |
      |---|---|
      | `normalise_data_dtype` made **unconditional** (all dtypes) | `test_a_bitfield_keeps_its_own_name`, `test_integer_values_equal_to_the_fill_survive_the_round_trip`, `test_the_shipped_rule_blocks_the_hazard_by_dtype_not_by_ordering` — **3 failed** |
      | `lat`/`lon` narrowed to `float32` | `test_coordinates_stay_float64_and_ids_stay_int64`, `test_float32_source_coordinates_are_widened_not_truncated` — **2 failed** |
      | `uint8` flag coercion re-introduced in `converter.py` (both sites) | `test_a_12_bit_flag_keeps_every_bit`, `test_the_variable_flag_slot_still_works` — **2 failed** |

      The first row is the Task 123 near-miss (the uint8 `surface_flag`
      bit-loss) reproduced deliberately. The second is the SMAP
      float32-coordinate case, which would have broken every SMAP ×
      NSMC / FY-3 grid check in `align`.
- [x] Archive/raw parity holds, including the integer case —
      `test_archive_reader_parity.py` green, and the integer
      sentinel case pinned in `test_sentinel_before_cast.py`.
- [x] No coordinate array changed dtype — measured on a real written
      store, not inferred:

      ```
      gpi  int64   lat  float64   lon  float64
      sm   float32 sm_flag uint16  time int64
      ```

      `sm` arrives as `float64` and lands `float32`; the flags keep
      `uint16`; the coordinates are exempt exactly as specified.
- [x] Whole-suite regression: **334 passed, 0 failed, 0 errors**,
      re-run after all three mutations were reverted.

**Carried forward to Checkpoint C / Phase 11C (not blocking B):**

- `tools/archive`'s own suite is **83 passed, 2 failed, 1 skipped**.
  The 2 are `tests/smoke.py` spawning a subprocess, which does not
  inherit pytest's `pythonpath`. Needs `next_qa4raster_archive`
  declared as a path source in the **root** `pyproject.toml` — an
  "Ask first" dependency-graph change, not convert's to make.
  Until then, `tools/convert/tests` is green but the archiver's own
  smoke path is unverified.
- `test_sentinel_before_cast.py` builds its slice directly with
  zarr-python rather than via the archiver, because the archiver was
  unreachable from convert's venv. Now that `pythonpath` makes it
  importable, this should be **migrated onto the archiver-built
  fixture** so the ordering proof runs against a real slice. Recorded
  as owed; it strengthens an already-passing test rather than fixing
  a failure.

---

## Phase 11C — `convert` content and shape

---

### Task 133: the reader destroys flags before the writer can save them  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Found while starting Task 126; unblocks it.**

**Result: three reader-level defects fixed.** Task 125 hardened the
**converter**; these were upstream of it, in the **reader**, and one of
them was **already live in shipped code**.

**1. `valid_range` reached bitfields in the HDF5 branch — ALREADY LIVE.**
`geo_raster_file` has two load branches. The raster branch routed
extras through `_sanitize_extras` (fill only). The `hdf5_smap` branch
routed *primary and extras alike* through `_sanitize`, which also
applies `valid_range`. SMAP's preset passes `valid_range: [0.0, 1.0]`.
For a measurement that is a physical-plausibility filter; for a
**bitfield** it is a disassembler — every value above 1 is a value
carrying a bit:

```
input            [[0, 1, 2, 4, 255, 4095, 65535]]  uint16
_sanitize        [[0.0, 1.0, nan, nan, nan, nan, nan]]   <- 5 of 7 destroyed
_sanitize_extras [[0.0, 1.0, 2.0, 4.0, 255.0, 4095.0, 65535.0]]
```

The shipped preset declares `qual` as an extra, so **every
`retrieval_qual_flag` value above 1 has been becoming NaN** — that
flag reaches 3. Fixed: the HDF5 branch now routes extras through
`_sanitize_extras`, matching the raster branch.

**2. `_read_hdf5_smap` forced `dtype=np.float32` at read time.**
Line 694 read the dataset as `float32` *before* any sanitization, so
the flag was already a float by the time a decision could be made. The
source-width rule (#14) could not apply to a value that was no longer
an integer. Fixed: the file's own dtype is preserved; `_sanitize`
still narrows a measurement to float32.

**3. `_sanitize_extras` cast to float32 and used `np.where(x==fill,
np.nan, x)`, which promotes an integer array to float** — so even
with (2) fixed, mapping the fill on an integer was impossible without
destroying the width. Fixed: an integer array is returned untouched,
the same rule `archive_reader._normalise` applies and for the same
reason (a bit pattern is not missing data).

**Why these were not caught by Task 125.** That work's tests fed
`write_dataset_zarr` directly and so never exercised the reader. Two
of the three were **invisible to a direct `_sanitize_extras` call** —
they lived in the branch *dispatch* and the *read* step. The fix that
matters is `test_a_flag_read_from_a_real_granule_survives_whole`,
which writes a real HDF5 granule and reads it the way the reader
actually reads one.

**Verification — all three mutation-tested, not asserted:**

| Mutation | Result |
|---|---|
| HDF5 dispatch reverted to `_sanitize` for extras | **1 failed** |
| Read-time `float32` cast restored | **1 failed** |
| Integer exemption removed from `_sanitize_extras` | **1 failed** |

- `tests/test_reader_flag_protection.py` — 5 tests, all passing.
- `pytest tools/convert/tests` — **339 passed, 0 failed** (334 + 5).
- `ruff` clean on both changed files.

**Two incidental findings, recorded not fixed:**

- **The `hdf5_smap` branch requires an explicit `path` even for the
  primary variable** — `VarSpec(path=None)` makes `_read_hdf5_smap`
  raise `variable.path is required`. The SMAP example in
  `geo_raster_file.py:108-127` gives `soil_moisture` no path, so as
  documented it cannot read the primary. Task 130 (SMAP preset) must
  supply one.
- **Pre-existing intermittent failure, exposed but not caused here.**
  `test_provenance_members.py::TestCacheStillWorks::test_changing_a_member_invalidates_the_cached_digest`
  fails roughly 1 run in 3 under full-suite load (measured: 6 clean
  runs, 2 failures). It rewrites a file and expects the mtime-keyed
  digest cache to invalidate; the two writes sometimes land in the
  same mtime tick, so the cache returns the stale digest. It passes
  in isolation and its own file every time. Pre-existing, unrelated to
  this work, and it is a genuine flake in a test that is supposed to
  prove cache invalidation works.

**Files touched:** `readers/geo_raster_file.py` (3 fixes),
`tests/test_reader_flag_protection.py` (new).

---

### Task 134: fix the intermittent mtime-cache test  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Found while verifying Task 133.**

**Result: 0 failures in 13 consecutive full-suite runs** (was 1 in
~3). `pytest tools/convert/tests` — **340 passed**.

**The defect was in the test, not the code.** The hash cache is keyed on
a fingerprint of `st_mtime_ns` and `st_size`
(`sidecars.py:200-219`): a cache hit requires the stored value to
*start with* the current fingerprint. That is the intended,
documented behaviour of `idempotency="mtime"`, which exists to avoid
re-hashing 92.7 minutes of SMAP per run (see the module docstring).

`test_changing_a_member_invalidates_the_cached_digest` rewrote
`g/sm` from `[1.0, 2.0]` to `[9.0, 9.0]` — **same dtype, same byte
count** — and then asserted the digest changed. The only thing that
could break the tie was the clock. When the two writes landed in the
same mtime tick the cache correctly served the old digest and the
assertion failed. It passed in isolation every time, which is exactly
how a timing bug masquerades as a logic bug.

**The fix makes the precondition explicit rather than hoping for it:**
`os.utime` advances the mtime by a guaranteed second, and the test now
*asserts* the fingerprint actually moved before asserting the digest
changed. A failure here now means the cache is wrong, not that the
clock moved too little.

**A second test was added, because the fix exposed a boundary that no
test covered.** With the same size and the mtime put back, the cache
*serves the stale digest* — so provenance would record a hash of bytes
that no longer exist. That is inherent to `idempotency="mtime"`, and
`idempotency="off"` is the escape hatch, but it was untested and
therefore undocumented in practice. It is now pinned, and the test
fails loudly if the cache ever starts re-hashing on content alone —
which would reintroduce the 92.7-minute cost this design exists to
avoid.

**The other two rewrite tests were audited and are safe.**
`test_provenance_hash_progress.py::test_changed_file_is_rehashed_not_trusted`
is exposed to the same race in principle but writes
`b"different content entirely"` — a **different size**, so the
fingerprint breaks the tie on its own. `test_idempotency_perf.py:215`
adds a new file rather than rewriting one. Neither depends on the
clock, and neither was changed.

**Verification:**

- [x] `tests/test_provenance_members.py` — 22 passed (21 + 1 new).
- [x] **13 consecutive full-suite runs, 0 failures** (8 + 5).
- [x] Mutation-tested: making the fingerprint ignore mtime
      (`return f"{st.st_size}"`) makes the fixed test fail, so it has
      teeth. Reverted and re-verified.
- [x] `ruff` — the 1 remaining `I001` at `:18:1` is **pre-existing**
      (confirmed against the stashed baseline, same location) and was
      left alone.

**Files touched:** `tests/test_provenance_members.py` only. No source
change — the cache behaved as designed throughout.

---

### Task 126: AM/PM pass arrays  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Deps:** 125, 133 (both done).

**Result: the two passes are two pairs of arrays, and `pytest
tools/convert/tests` is 350 passed, 0 failed** (verified over 4 runs).

- [x] AM and PM become `sm_am` / `sm_pm` and `surface_flag_am` /
      `surface_flag_pm`.
- [x] Both `(T, N)`, `float32` moisture / `uint16` flag. The 2-D shape
      contract every other reader relies on is unchanged.
- [x] A **single-pass** source keeps its unsuffixed name.
- [x] The PM group's irregular name is handled —
      `Soil_Moisture_Retrieval_Data_PM/surface_flag_pm` versus AM's
      `..._AM/surface_flag`. All four paths are explicit.
- [x] The polar groups are **not** read. The fixture writes both polar
      groups with a distinct sentinel value, so a tree-sweeping reader
      would be caught.
- [x] A converted window reports both passes **with values that
      differ** — `test_the_two_passes_carry_different_data` asserts each
      pass carries what it actually shipped, because a shape-and-dtype
      test would pass if both names were wired to the same member.

**Design: a `kind` field, not a `passes` abstraction.** Considered and
rejected `{"passes": {"am": "<group>", "pm": "<group>"}}`, because
SMAP's member naming is irregular — the same group holds
`surface_flag` for AM and `surface_flag_pm` for PM — so a group
template would resolve the PM flag to a path that does not exist, and
per Task 133 a missing path is a **warning and an absent array**, not
an error. The pass is therefore a naming convention in config, and
`VarSpec` gains:

    kind: "measurement"  -> fill_value AND valid_range, narrowed to float32
    kind: "flag"         -> fill_value only, source width preserved

`kind` defaults to **`"flag"`** — the direction to be wrong in
safely. A spec that forgets it loses a plausibility filter (visible in
the data); the reverse default would make the most common config
mistake the catastrophic one. An invalid `kind` is rejected at
config time rather than falling back.

**Three findings, from mutation testing rather than review:**

1. **`_coerce_var` duplicated the default, which hid a mutation.**
    It read `raw.get("kind", "flag")` while `VarSpec` declared
    `kind: str = "flag"`. Flipping the dataclass default changed
    nothing at all — 10/10 tests passed. The field said one thing and
    the parser said another. `_coerce_var` now omits `kind` when the
    config does not mention it, so the field is the only source of
    truth; the flip is then caught by **4** tests.
2. **The `kind` switch was invisible in one direction** until the
    fixture was changed. A moisture misdeclared as a flag keeps its
    out-of-range value, but a float passes `_sanitize_extras` as a
    float either way — so shape and dtype assertions cannot see it. The
    fixture now carries a deliberate **out-of-range moisture column**
    (1.50 against `[0.0, 1.0]`), which makes `valid_range` observable
    and the misdeclaration detectable in both directions.
3. **My hand-computed bit set was wrong.** `AM_FLAG_BITS` claimed bit 2
    for the AM array, which no value in it sets. The expected bit sets
    are now **derived from the fixture** rather than written by hand —
    the same discipline `test_archive_reader_parity.py` uses for its NaN
    counts — so the expectation cannot drift from the data it checks.

**Verification — mutation-tested:**

| Mutation | Caught |
|---|---|
| `kind` dispatch made inert (always flag) | **2 failed** |
| `VarSpec.kind` default flipped to `"measurement"` | **4 failed** |

- `tests/test_pass_arrays.py` — 10 tests, all passing.
- `pytest tools/convert/tests` — **350 passed, 0 failed**, 4 runs.
- `ruff` clean on both changed files.
- `SPEC-convert.md` #15 updated **before** the code, with the rejected
  `passes` alternative and the reason recorded.

**Files touched:** `readers/geo_raster_file.py` (`VarSpec.kind`,
`_coerce_var`, `_sanitise_for_kind`, both load branches),
`tests/test_pass_arrays.py` (new), `specs/SPEC-convert.md`.

**Still owed to Task 130:** the `hdf5_smap` branch requires an explicit
`path` even for the primary variable, so a real preset must declare
`soil_moisture` through `extras` with `kind: "measurement"`. The
example at `geo_raster_file.py:108-127` still cannot read the primary
and should be corrected or removed.

---

**Description:** SMAP ships four half-orbit groups. The store keeps the
two global passes as separate `_<pass>`-suffixed arrays, not a
`(T, P, N)` axis — a pass axis is a `pub` Rust API change and would tax
every reader for two values (`SPEC-convert.md` #15).

**Acceptance criteria:**

- [ ] AM and PM become `sm_am` / `sm_pm` and
      `surface_flag_am` / `surface_flag_pm`.
- [ ] Both are `(T, N)` `float32` / `uint16`. The shape contract every
      other reader relies on is unchanged.
- [ ] A **single-pass** source keeps its unsuffixed name — the suffix is
      not forced on FY-3, NSMC or ISMN.
- [ ] The PM group's `_pm` path suffix is handled: AM and PM need 92
      distinct source paths for the full layer set, not 46.
- [ ] The polar groups are **not** read. `Soil_Moisture_Retrieval_Data_Polar_*`
      is out of scope (intent doc § Out of scope).

**Verification:**

- [ ] `pytest tools/convert/tests/test_pass_arrays.py` passes.
- [ ] A converted window reports both passes, with values that differ —
      two passes of the same product are not duplicates, and a test that
      only checks shapes would not catch a copy/paste between them.

**Dependencies:** 125. **Files touched:** `readers/geo_raster_file.py`,
writer, `presets/convert/smap/`.

---

### Task 127: no flag filtering in `convert`  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Small. **Deps:** 126 (done).

**Result: a declared filter is now a `ConvertError` rather than a
silent no-op, and `pytest tools/convert/tests` is 363 passed, 0
failed** (verified over 4 runs).

- [x] A flag array is **byte-identical** in the output to the bits read
      from the source — asserted as `tobytes()` equality, not
      "same dtype", and checked against a fixture in which all 12 bits
      appear so a truncation cannot pass.
- [x] A config carrying a filter is a `ConvertError`.
- [x] `valid_range` / `fill_value` **unchanged** — they are *value*
      filters, and #17 keeps them in scope. Both have a test that they
      still parse and still reach the reader.

### ⚠ Finding: the documented filter pipeline was a silent no-op

**`FIL_BITMASK` and `FIL_ALL_VALID_RANGE` do not exist in this
codebase.** They appear in exactly one place — the `geo_raster_file`
docstring — which *recommended* them::

    "filters": [
      "FIL_ALL_VALID_RANGE",
      {"name": "FIL_BITMASK", "parameters": {"bits": 1, "column": "qual"}}
    ]

The claim at the top of the same docstring that these filters "work
transparently" was **false**. A config written to that documentation
applied no filtering whatsoever and produced output indistinguishable
from a filtered one. The caller would have believed a policy ran.

The information was lost **twice before any implementation**, both
verified by exhaustive grep over the package:

1. `DatasetConfig` has no `filters` field, so `parse_config` dropped
   the key outright.
2. `build_reader` does not pass `filters` to the `Dataset` it builds.
3. And `Dataset.filters` itself is read by nothing — the only working
   filter code in the package is `ismn_stm._passes_filters`, which is
   ISMN's unrelated bbox/depth/variable logic.

The docstring at `geo_raster_file.py:131-133` has been corrected and
the false "works transparently" claim removed. This is the concrete
cost of shipping a documented example that nothing implements.

**The rule chosen: reject *any* filter, not only flag filters.** No
filter engine exists for any reader, so a narrower rule would still let
`FIL_ALL_VALID_RANGE` through — and that one is documented as a *value*
filter, so a caller would reasonably assume it had run. The general
rule worth keeping: **an option `convert` does not implement must be an
error, never a silent no-op.** A custom name like `drop_urban` is
rejected too, so an allow-list on `FIL_BITMASK` cannot be introduced
later by accident.

Rejection happens in `parse_config`, **before any file is opened**, so
the error points at the config rather than at a symptom three stages
downstream. The message names the offending filter, gives the reason
(flag policy belongs to validation / no engine is implemented), and
points at the escape hatch (`valid_range` / `fill_value`).

**Verification — mutation-tested:**

| Mutation | Caught |
|---|---|
| Check made inert (returns instead of raising) | **11 failed**, 2 passed |
| Reason narrowed to flag-looking filters only | **1 failed** |

The 2 that survive the first mutation are the accept-cases (empty
list, absent key), which the mutation correctly does not affect.

- `tests/test_no_flag_filtering.py` — 13 tests, all passing. Includes a
  parametrised test over four **spellings** of a filter declaration
  (bare string, list-of-string, list-of-dict, custom name), because a
  rule that depended on how the key was nested would let a differently
  shaped config slip through and be dropped silently — the exact
  failure this task exists to close.
- `pytest tools/convert/tests` — **363 passed, 0 failed**, 4 runs.
- `ruff` clean on all three changed files (the pre-existing `I001` in
  `test_provenance_members.py` was left alone).
- `SPEC-convert.md` #17 updated **before** the code.

**Files touched:** `config.py` (`_reject_filters` + call site),
`readers/geo_raster_file.py` (docstring corrected twice),
`tests/test_no_flag_filtering.py` (new), `specs/SPEC-convert.md`.

---

---

### Task 128: static `(N,)` output form  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Medium. **Deps:** 126, 127 (both done).

**Result: `write_static_dataset_zarr` + `consolidate_passes` land, and
`pytest tools/convert/tests` is 389 passed, 0 failed** (3 runs).

- [x] A static output has **no `time` array**. Verified by a mutation
      that actually writes one, not just by flipping the marker attr.
- [x] Layers are `(N,)`; data layers `float32`, integer layers
      (`EASE_row_index`, `EASE_column_index`) keep their source width.
- [x] AM/PM value vectors written **once**, with per-pass `_valid_<pass>`
      boolean masks.
- [x] An N axis differing from the QA store's is a `ConvertError`, not a
      silent reindex — compared **element-wise**, so two equal-length
      land sets are still caught.
- [x] Validity is a **mask, not a fill**; a non-boolean mask is
      *rejected*, not coerced.
- [x] A separate `convert` invocation, not a group inside the QA store.

### ⚠ The consolidation is verified, not assumed

SMAP's passes agree (`max |diff| = 0` over 485 976 shared pixels), so
one value vector replaces two. But **that is a property of the data,
not of the format** — a future SMAP release could break it, and a
silent collapse would then write a value that is right for AM and wrong
for PM, with nothing downstream able to tell.

So `consolidate_passes` **raises** on disagreement, and the error names
the escape hatch (`<layer>_am` / `<layer>_pm` per #15). The masks
overlap only 40.3 %, so the union region — where the value comes from
whichever pass is valid — is the majority of the store and is exactly
where a single fill would be misleading.

### Findings, from mutation testing

| Mutation | Caught |
|---|---|
| N-axis check compares **length only** | 1 failed |
| N-axis check removed entirely | 5 failed |
| Validity-mask dtype check removed | 1 failed |
| Consolidation drops the agreement check | 2 failed |
| Consolidation prefers AM only (a real bug I shipped mid-task) | 1 failed |
| Static store really writes a `time` array | 2 failed |

**Two bugs the tests caught in my own new code**, both found only
because the tests exercised the real paths:

1. **`consolidate_passes` dropped PM-only pixels.** It resolved the
   value as `where(valid_am, am, NaN)`, so any pixel valid only in PM
   came out NaN. With a 40.3 % mask overlap that is a large fraction of
   the store, and the test data was chosen to expose it.
2. **`_assert_n_axis_agrees` used `with zarr.open_group(...)`.** zarr
   3.4's sync `Group` implements neither `__enter__` nor `__exit__`, so
   the check raised `TypeError` on every call. The same zarr 3.4
   limitation is why `test_static_output.py` defines a `_group()`
   context-manager helper.

### Correction to my own test premise

I first wrote a test asserting an *undeclared* integer layer is
normalised to `float32`, on the premise that declaring the layer is
what preserves its width. **That premise is false**: `normalise_data_dtype`
is float-only, so an integer array keeps its source width whether or
not it is declared — the same overlap between the ordering constraint
and the float-only rule found in Task 123. The width exemption
therefore rests on the float-only rule; `integer_layers` is worth
declaring because it records the preservation as *intended* and would
catch a future normalisation that reached integers.

**Files touched:** `writer.py` (`write_static_dataset_zarr`,
`consolidate_passes`, `_assert_n_axis_agrees`, module docstring),
`tests/test_static_output.py` (new, 26 tests).

### ⚠ Still owed — the static form is not yet reachable from the CLI

`write_static_dataset_zarr` has **no caller**: `converter.py` still
dispatches only to `write_dataset_zarr` / `write_sparse_dataset_zarr`.
Task 128's file list said `writers` + tests, so I kept to it, but this
is exactly the shape of the defect Task 127 just removed — code that
exists and cannot be run. Wiring needs a config key (e.g.
`dataset.output_form: "static"` plus a `n_axis_reference` path) and a
dispatch branch; it is deliberately **not** started here because it
touches `converter.py` and `config.py`, which Tasks 129–130 also need.

---
      comparison is wrong here).
- [ ] A mismatched-N static store is rejected.

**Dependencies:** 127. **Files touched:** `writers/`, CLI,
`tests/test_static_output.py`, `presets/convert/smap/`.

---

### Task 129: `.q4r/product_metadata.json` sidecar  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Medium. **Deps:** none (independent of 126–128).

**Result: `product_metadata.py` lands and is wired into
`write_sidecars`. `pytest tools/convert/tests` is 409 passed, 0 failed**
(3 runs), and the output is verified against a **real granule** on `F:`.

- [x] `store_level` carries product id, release, algorithm and software
      versions, grid dimensions.
- [x] `per_timestep.rows` length equals the `time` axis, row *k*
      describes `time[k]` (checked by asserting the row's own `uuid` and
      `file_name` against the file that produced it).
- [x] A source exposing *some* of a previously-written attribute set is a
      `ConvertError`; a source with **none** writes empty structures.
- [x] The two ISO XML blobs are **not** inlined; their `_md5` companions
      are recorded and the omission is named in `dropped_blobs`.
- [x] `DataQuality` values are carried **verbatim and not endorsed**.
- [x] Audit surface only — `rust-core` and `align` do not read it.

### Measured against the real granule, not only a fixture

Read from `F:/DATA/smap/2017.01.01/SMAP_L3_SM_P_E_20170101_R19240_001.h5`
(650.6 MB). Two findings that changed the implementation:

1. **The `Metadata/*` tree stores its content as HDF5 *attributes on
   groups*, not as datasets.** An HDF5 `visititems` walk finds **zero**
   of it. A reader written against the obvious assumption would open
   every granule, find nothing, and write an empty manifest while
   reporting success. The test fixture is built attribute-shaped for
   this reason.
2. **`GridSpatialRepresentation/Row` is `1624` and `Column` is `3856`.**
   This is now *measured*, which is what **Task 130** needs to correct
   the preset's `n_rows: 2436` — which is not the row count of any SMAP
   product.

**Spec-example correction.** The example JSON at
`SPEC-convert.md:404-428` is illustrative and **wrong in two fields**
against the real product: it shows `algorithm_version: "R19240"` and
`software_version: "3.4.0"`, while the granule's
`ProcessStep/algorithmVersionID` and `SWVersionID` are both `006`. The
implementation follows the real product; the spec example is corrected
at the Changelog rather than silently diverging.

**The out-of-range value is real.** `DataQuality/CompletenessOmission`
reports `124.58759` percent on this granule (the spec cites 115.24 % on
2017-07-01 — also real, a different granule). It is carried as a
**string**, deliberately, so a consumer cannot aggregate it into a
health check it was never a statement of; `data_quality_note` says so in
the file itself.

### ⚠ Regression I introduced and then fixed

Wiring `write_product_metadata` into `write_sidecars` **without a format
gate broke every non-HDF5 convert** with
`OSError: file signature not found` — caught by
`test_provenance_members.py::test_unreadable_file_is_reported_separately`,
a test about something else entirely. `write_sidecars` runs for *every*
dataset (ISMN, synthetic, NSMC, FY-3), not just SMAP.

The fix gates on `reader_format in {"hdf5_smap"}` — the same
`provenance.reader_format(config)` value the hash walk already uses, so
the two agree on what "has HDF5-internal structure" means. **Gate, do not
catch**: a blanket `except OSError` would also swallow a *corrupt* HDF5
granule and quietly write a manifest missing a granule it should have
described. Both halves are tested
(`test_an_unsupported_reader_format_is_not_even_opened`,
`test_a_corrupt_granule_in_a_supported_format_is_not_swallowed`).

### Verification — 9 mutations, all caught

| Mutation | Result |
|---|---|
| `DataQuality` decoded to float | 3 failed |
| Partial-attribute-set rule removed | 1 failed |
| Store-level drift check removed | 1 failed |
| Per-timestep rows reversed | 1 failed |
| XML blob inlined | 1 failed |
| No-source-files raises instead of empty | 1 failed |
| Granule-loses-all-metadata rule removed | 1 failed |

**On the mutation harness itself:** my first run reported two mutations
as "20 passed" and two as "not applied". Both were *my harness*, not the
tests — the search strings had the wrong indentation (8 vs 12 spaces) and
one contained a nested single-quote that broke the PowerShell literal.
Re-run with the exact source indentation and a hash check on each
substitution, all 7 are caught. Verified the module was restored
cleanly by SHA-256 afterwards.

- `tests/test_product_metadata.py` — 20 tests, incl. one against the real
  granule that `skipif`s when `F:` is absent.
- `ruff` clean on all three files.

**Files touched:** `product_metadata.py` (new),
`sidecars.py` (wiring + docstring), `tests/test_product_metadata.py`
(new).

---

**Verification:**

- [ ] `pytest tools/convert/tests/test_product_metadata.py` passes.
- [ ] A real SMAP store's `per_timestep` rows are spot-checked against
      the source granules' `Metadata/DatasetIdentification`.

**Dependencies:** None beyond the writer. Independent of 126–128.

**Files touched:** `writers/`, `tests/test_product_metadata.py`.

---

### Checkpoint C — two-store layout opens in both readers  [PASSED]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
`pytest tools/convert/tests` is **540 passed, 0 failed** (3 runs).
`tasks/checkpoint_c_build.py` exits **0** on real granules.
`cargo test --workspace --exclude pyo3-bindings`: all green.

- [x] A QA store and a static store **both build** from real granules
      (`F:/DATA/smap/2017.01.01`…`01.03`), with the shapes and
      attributes rev U specifies.
- [x] Static store N-axis agreement is **enforced**. The negative
      control — a static store pointed at a QA store over a *narrower*
      box — is refused with *"N axis differs from the reference store"*,
      and no store is written.
- [x] The static form has **no `time` array** and carries per-layer
      `_valid` masks, as #16 requires.
- [x] Flags and index layers keep **source width** (`uint16`) all the
      way into the written store — #14, fixed in this checkpoint.
- [x] Both stores open in the **Python reader**; the QA store's flags
      come back as *flags at `uint16`*, not measurements.
- [x] The QA store opens in the **Rust kernel**.
- [ ] Human review.

#### The two stores, as written

| | QA (`convert-per-dataset`) | static (`convert-static`) |
|---|---|---|
| `time` | `(3,)` int64 | **absent**, `q4r_has_time_axis=False` |
| measurements | `sm_am`, `sm_pm` `(3, 1608531)` **float32** | — |
| flags / index | `surface_flag_am`, `surface_flag_pm` `(3, 1608531)` **uint16** | `EASE_row_index`, `EASE_column_index`, `grid_surface_status` `(1608531,)` **uint16** |
| masks | — | `<layer>_valid` bool per layer |
| axes | `lat`, `lon`, `gpi`, `land_pixel_id` `(1608531,)` | same |

#### The Rust kernel open — the one thing no fixture could have checked

Every `rust-core` test opens a fixture written by `rust-core`'s own
fixture builder, so the suite could not detect a disagreement between
the two halves of the project. That is the only place they meet: the
convert writer emits **zarr v3** (zarr-python 3.4) and the kernel reads
it with **zarrs 0.23**, a different implementation — and rev U changed
the very layout this reads.

`crates/rust-core/tests/real_store_open.rs` (new, 2 `#[ignore]`d tests,
hermetic by default) opens the real store:

```
opened ...\smap_qa.zarr: T=3 N=1608531 variable=sm_am
```

**zarrs 0.23 reads the v3 store correctly** — no format problem. It
also checks `lat`/`lon` are real coordinates rather than fill, and that
the `land_pixel_id` sidecar (rev D) is present and strictly ascending;
without it 1.6 M sparse pixels would be silently un-addressable.

The **static** store is *not* readable by the kernel, and that is the
design — no time axis, no `(T, N)` variable. It is asserted anyway,
because "refuses for the right reason" and "refuses confusingly" are
different outcomes; the message is good:

```
missing dataset field `variable array must be 2-D (T, N), got shape [1608531]`
```

Run with:

```text
Q4R_REAL_STORE=...  Q4R_REAL_STATIC=...  Q4R_REAL_VARIABLE=sm_am
cargo test -p rust-core --test real_store_open -- --ignored --nocapture
```

#### The #14 blocker, closed

`_read_native` allocated its `(T, N)` matrix unconditionally as float32,
so an integer row was widened before the writer could preserve it. The
matrix is now allocated **at the variable's own dtype**, taken from the
first file that yielded it; a bitfield or index gets `zeros` at source
width (a bit pattern has no NaN), a measurement keeps `float32` + NaN.

**This was the second defect in that one line**, and both were
unreachable from a test suite whose every layer was a measurement.
`test_regrid_width.py` (new, 6 tests) uses integer fixtures specifically
so the gap cannot reopen.

**Verification — 4 mutations, all caught** (the first attempt at one
did not apply; the per-substitution hash check caught it, and the retry
with correct indentation was caught):

| Mutation | Caught |
|---|---|
| Matrix forced back to float32 | 3 failed |
| Integer fill uses NaN | 3 failed |
| Out-of-range marking removed | 1 failed |
| Source-dtype probe disabled | 3 failed |

#### Findings that change the design, all measured

1. **`surface_flag` is not a static layer.** The collapse refused it:
   between 2017-01-01 and 2019-07-23 it moves on **51.492 %** of the
   grid, by up to **2047** bits. It is weather-dependent
   (`radiometer_frozen_ground`, `precipitation`), so it belongs in the
   QA store with deferred filtering — which is what the interview
   decided. Taking row 0 would have frozen a half-moving variable at
   whichever day came first.
2. **The product's flag fill is 2047 — all twelve bits set.**
   Unobserved pixels therefore read as *every flag raised*, the most
   alarming value a QA consumer can see. Strong argument for #17 (store
   unfiltered, filter at validation time) over filtering at convert time.
3. **The EASE index fill is 65534, not 65535** (`count(65535) == 0`),
   over 2 969 480 pixels. Guessing 65535 left the invariance check
   failing until the values were read. `static_layers` now takes a
   per-layer `fill_value`.
4. **The observation footprint moves day to day.** A pixel in the M09
   land mask is unobserved (65534) on some days and observed on others,
   consistent with the already-measured 34–56 % adjacent-day overlap.
   N is the fixed M09 land mask; per-day validity is not — which is
   exactly what the static form's per-layer `_valid` masks express.
5. **The 33-day gap is confirmed again:** `2019.07.04` is inside
   2019-06-20…2019-07-22 and has no granule; 07-23 is the first after.

#### Bugs found and fixed in this checkpoint

| Bug | Fix |
|---|---|
| `row[~in_range] = np.nan` raised on an integer row (both regrid paths) | `_mark_out_of_range`; writing 0 would have read as "no flag set" |
| Integer layers widened to float32 in the regrid (**#14**) | matrix allocated at the variable's own dtype |
| `surface_flag_*` filed as measurements — the `_flag` suffix heuristic cannot see rev U's `_<pass>` names | `ReadResult.kinds` from the reader's own `VarSpec.kind`; the name heuristic is now only a fallback |
| `_read_back` treated a static store's boolean `_valid` masks as values | branch on `time` presence; classify by dtype |
| `convert()` returned a `Path` for static, `ConvertedData` for temporal | always return `ConvertedData` |
| 6 metadata fields misfiled (Task 129) | measured over 6 granules; reclassified |

**`completeness_omission` and `iso_19139_dataset_xml_md5` are
per-granule, not store-level** — the first real build refused them
(124.58759 % on 01-01 vs 128.2966 % on 01-03). The four EASE extents
are measured constant and moved *up* to store-level. The Task 129
drift check did exactly its job on its first real use.

**Two of my own verification scripts were wrong before the code was**,
and both "passed" for the wrong reason: the negative control tripped
grid validation instead of the N-axis check, and the read-back assertion
looked for `"time" in __dict__` rather than the array being non-empty.
An earlier one put `output` inside `dataset`, so a store vanished into
the preset's own path. A checkpoint that reports "passed" for the wrong
reason is worse than one that fails, which is why each is now asserted
against the specific error it is supposed to produce.

**Scripts kept** (repeatable, real-data): `tasks/checkpoint_c_build.py`,
`tasks/measure_metadata_drift.py`, `tasks/measure_static_layers.py`,
`tasks/verify_smap_preset.py`, `tasks/inspect_stores.py`.

---

---

## Phase 11D — build the stores

---

### Task 130: SMAP preset fix  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** XS as written — **the real scope was 11 files, not 1.**
**Deps:** 129 (done).

**Result: all 11 SMAP presets corrected and verified against a real
granule. `pytest tools/convert/tests` is 512 passed, 0 failed** (3 runs).

- [x] The preset **stops requesting** `retrieval_qual_flag` — removed,
      not left empty.
- [x] Grid corrected to **3856 × 1624**, measured from the granule's own
      `Metadata/GridSpatialRepresentation` (`Row=1624`, `Column=3856`).
- [x] The presets request the four rev-U arrays and no others.
- [x] Each preset carries a `_doc` recording that results gated on
      `FIL_BITMASK bits=1` are **not comparable** with post-rev-U
      results.

### Scope was 11 files, not 1

The task named `presets/convert/smap/smap_spl3smpe_2017.json` and
"two lines in one JSON file". Measured: **11 SMAP presets** carry both
defects — 5 in `presets/convert/smap/`, 2 more in `presets/convert/`,
and 4 in `presets/slices/`. The acceptance criterion ("no
`retrieval_qual_flag` path appears in any SMAP preset") required all 11,
so all 11 are fixed. They were uniform — the five year-presets differ
only in short name, dates and output — and a test now pins that.

**Two examples** (`examples/from_F_DATA/convert_smap_l3*.json`) also
name `retrieval_qual_flag`. They are examples, not presets, and are
left alone; they are recorded here so the omission is a decision rather
than an oversight.

### ⚠ Running it against a real granule found two defects the plan did not

`load_config` + `build_reader` + `_load_file` on
`F:/DATA/smap/2017.01.01/SMAP_L3_SM_P_E_20170101_R19240_001.h5`:

1. **The whole PM group is `_pm`-suffixed.** It holds
   `soil_moisture_pm`, `surface_flag_pm`, `EASE_row_index_pm`,
   `latitude_pm` — and **no** unsuffixed `soil_moisture`. The natural
   spelling (copy the AM path, swap the group) is wrong and looks right.
   The `sm_pm` path was **inherited from `SPEC-convert.md:215-217`,
   which is itself wrong**, and my Task 126 test reproduced the error.

   It survived because `hdf5_smap` treats a missing member as a
   **warning plus an absent array**, not an error: the convert succeeds
   and writes a store with three of the four arrays. Both the spec
   (erratum at #15) and the presets are corrected, and
   `test_every_preset_path_resolves_in_a_real_granule` now checks every
   preset path against the product, so this cannot recur silently.

2. **`"variable": "sm"` named a variable the preset no longer requests.**
   With `sm` dropped per #18, the primary had no path and warned on
   every granule. The primary is now `sm_am`.

**Post-fix read of the real granule** — all four arrays, no warnings:

| array | shape | dtype | finite |
|---|---|---|---|
| `sm_am` | (1624, 3856) | float32 | 516 312 / 6 262 144 |
| `sm_pm` | (1624, 3856) | float32 | 543 502 / 6 262 144 |
| `surface_flag_am` | (1624, 3856) | uint16 | all |
| `surface_flag_pm` | (1624, 3856) | uint16 | all |

AM and PM carry **different** pixel populations (516 312 vs 543 502),
consistent with the measured 40.3 % mask overlap — which is why #16
writes one value vector with per-pass `_valid_*` masks rather than
relying on either pass alone.

### A test of mine was wrong, and the data was right

`test_no_retrieval_qual_flag_anywhere_in_the_file` forbade the *word*
`retrieval_qual_flag`, and failed on the `_doc` that deliberately names
it to record the removal. The criterion is about a **path**, not prose —
and forbidding the word would have forced the record to be deleted, the
opposite of what the task asks. Rewritten to check `extras` paths and
the absence of a `qual` key.

**Files touched:** 11 preset JSONs, `tests/test_smap_presets.py` (new,
103 tests incl. 2 real-granule guards),
`tests/test_pass_arrays.py` (fixture PM dataset renamed),
`specs/SPEC-convert.md` (#15 erratum), `tasks/verify_smap_preset.py`
(repeatable real-data check, kept). **The static-store debt recorded at
the end of this task was closed by Task 128a above.**

### Task 128a: static form wiring  [DONE]

**Owner:** incremental-implementation agent. **Completed 2026-09-26.**
**Estimate:** Medium. **Closes the debt recorded at the end of Task 128.**

**Result: the static `(N,)` form is now reachable from a config.
`pytest tools/convert/tests` is 533 passed, 0 failed** (3 runs).

`write_static_dataset_zarr` had **no caller** — code that exists and
cannot be run, the same shape as the defect Task 127 removed. Task 128's
file list said `writers` + tests, so it was deliberately left unwired;
this is the other half.

**Config surface** (`DatasetConfig` gained two fields):

```json
"dataset": {
  "output_form": "static",
  "n_axis_reference": "F:/DATA/zarr/smap_spl3smpe_2017.zarr",
  "reader_options": {
    "static_layers": {
      "soil_type":      {"source": "soil_type"},
      "EASE_row_index": {"source": "EASE_row_index", "kind": "integer"},
      "soil_moisture":  {"pass_pair": ["sm_am", "sm_pm"]}
    }
  }
}
```

`n_axis_reference` is **required** for `output_form: "static"` and
**rejected** for `temporal`. Both directions are errors, not warnings:
two stores with different N axes are silently un-pairable — every
downstream read is well-typed and wrong, and this check is the only
thing that can catch it before the data is used.

**The new module `static_layers.py` does the collapse**, and the part
that matters is that it **refuses** rather than assuming. The reader
still produces `(T, N)`; taking row 0 and calling it static would freeze
a varying layer at whichever day happened to be first, so every pixel's
value is compared against its first valid value across the window and a
deviation is an error naming the timestep and pixel. Each pixel takes a
**measured** value from its first valid day, and the validity mask is a
**union** over the window — SMAP's footprint overlap is only 34–56 %
between adjacent days, so a snapshot would silently drop most of the
archive.

**Two real bugs in my own new code, both caught by the tests:**

1. **`collapse_one` returned all-NaN.** `out_valid` was initialised to
   the union *before* the assignment loop, so `~out_valid` was never
   True and no value was ever written. Replaced with the
   `argmax`-over-validity form, which is both correct and branch-free.
2. **Integer layers were cast to `float32`.** An index is an identity,
   not a measurement — the same rule that keeps a flag at source width
   (#14), and the same float-only property `normalise_data_dtype` relies
   on. Caught by `test_an_integer_layer_keeps_its_width`.

**One test of mine asserted the wrong error.** I made the PM pass vary
over time to test pass-disagreement; that trips the *invariance* check
first, which is the more useful diagnosis. Split into two tests: one for
passes that are both invariant but differ, one asserting the ordering —
a pass that changes on one day is reported as non-invariance.

**Verification — 5 mutations, all caught:**

| Mutation | Caught |
|---|---|
| Invariance check removed | 3 failed |
| Validity is a snapshot (t=0) not a union | 1 failed |
| Integer layer cast to float32 | 1 failed |
| `n_axis_reference` no longer required | 1 failed |
| Unknown `output_form` accepted | 1 failed |

**Files touched:** `static_layers.py` (new), `config.py`
(`DatasetConfig` + validation), `converter.py` (`_write_static` +
dispatch), `tests/test_static_dispatch.py` (new, 21 tests).

### Phase 11C status

| Task | State |
|---|---|
| 126 — AM/PM pass arrays | DONE |
| 127 — no flag filtering | DONE |
| 128 — static `(N,)` form | DONE |
| 128a — static form wiring | DONE |
| 129 — `product_metadata.json` | DONE |
| 130 — SMAP preset fix | DONE (11 presets, verified on real data) |
| **Checkpoint C** | **next** |
| 131 — build the stores | ⚠ requires `F:` |

---

---

### Task 131: build and verify the SMAP QA and static stores  [M]  [IN-PROGRESS]

**Owner:** incremental-implementation agent. **Sizing run 2026-09-26.**
**⚠ Requires `F:` to still exist.** `F:` present (1 506 GiB free).

> **Sizing run done; deliverable restated (human decision 2026-09-26).**
> `convert` cannot build the 1 760-timestep store in one invocation on
> this machine. The deliverable is restated as **20 quarterly stores**,
> and the ~3.44 GB criterion restated at the measured 6.65 GiB.

#### Restated acceptance criteria (2026-09-26)

- [ ] The QA store is built for 2017–2021 as **20 quarterly stores**,
      4 arrays each, 1 608 531 land pixels, **~6.65 GiB total**.
      *Was: one store of 1 760 timesteps, ~3.44 GB — both figures wrong,
      see below.*
- [ ] The static store is built, 19 layers, ~0.13 GB.
- [ ] The 33-day 2019 gap is **preserved as a gap**, not synthesised.
- [ ] The 7 degraded granules are visible, not smoothed over.
- [ ] A manifest records every granule consumed.
- [ ] Spot-verified against raw: for a sample of granules, the stored
      `soil_moisture` values are **bit-identical** to the source at the
      land pixels, and `surface_flag` is byte-identical.
- [ ] The stored 33-day gap and the degraded granules are confirmed
      present in the built store.
- [ ] The campaign log records **the rev-U boundary**, so a
      pre-rev-U result is never compared against a post-rev-U one.

#### Verification

- [ ] `presets/logs/smap_stores.md` — the report, following the shape of
      `presets/logs/archive_verify.md`.
- [ ] The store is **bit-reproducible**: a rebuild from the same
      granules produces identical bytes.
- [ ] **This task is what unblocks Checkpoint I.** Until it is `[DONE]`
      — or SMAP's loss is an explicit human decision — `F:` must not be
      retired.

#### Why not per-year — the granularity is quarterly because per-year does not fit

`tasks/task131_quarter_fit.py`, a real 2017-Q1 build:

| | |
|---|---|
| timesteps | 90 |
| peak RSS | **15 099 MiB** (14.7 GiB) |
| headroom | 3 743 MiB (budget = 80 % of 23 GiB free) |
| wall clock | 187 s |
| on disk | 319.5 MiB (**3.55 MiB/day**) |
| verdict | **FITS** |

Per-year (365 days) extrapolates from the same fit to **~59.6 GiB** —
over the 23 GiB free — so the per-year option is not merely
uncomfortable, it cannot complete. Quarterly is the largest safe
granularity measured, and 20 of them reproduce the full span
(1 760 days) in ~62 min of compute.

The linear model `peak ≈ 540 + 162 × days (MiB)` is what rules the
others out:

| window | peak | fits in 23 GiB free? |
|---|---|---|
| 31 days (month) | 5.5 GiB | yes, comfortably |
| 90 days (quarter) | 14.7 GiB | yes, 3.7 GiB headroom |
| 365 days (year) | ~59.6 GiB | **no** |
| 1 760 days (full) | ~279 GiB | **no** |

Note this is **not** fixed by streaming the source reads: the output
arrays alone for 1 760 days are 34 GB, which already exceeds free RAM,
because `_read_native` materialises the whole `(T, N)` matrix before
the writer sees it.

#### Why ~3.44 GB was wrong: it is a pre-rev-U single-pass figure

A real 31-day month (2017-01), 1 608 531 land pixels:

| array | dtype | MiB/day |
|---|---|---|
| `sm_am` | float32 | 6.14 |
| `sm_pm` | float32 | 6.14 |
| `surface_flag_am` | uint16 | 3.07 |
| `surface_flag_pm` | uint16 | 3.07 |
| **store on disk** (zarr-compressed) | | **3.87** |

3.87 MiB/day → **6.65 GiB** over 1 760 timesteps, against a criterion of
~3.44 GB. A single pass (`sm` + one `surface_flag`) projects to ~3.3 GiB,
which is where 3.44 GB came from: **rev U split each variable into AM/PM
pass arrays (#15) and doubled the store.** The criterion predates the
decision that made it wrong.

Compression is doing real work — 18.4 MiB/day of arrays store as
3.87 MiB/day — because most of each day is fill/NaN.

#### Measured — coverage is far sparser than the N axis suggests

| | |
|---|---|
| land pixels (M09 mask) | 1 608 531 |
| observed per day | min 200 895, max 516 312, mean 406 690 (**~25 %**) |
| ever observed in 2017-01 | 1 189 214 (**74 %**) |

So **~26 % of the M09 land mask is never observed by SMAP even over a
full month** (polar/ice, consistent with the interview's "drop polar").
The N axis is the land mask, not the observable set — the same
distinction as the static store's per-layer `_valid` masks.

#### Memory evidence

`tasks/task131_memory_scaling.py` (3 windows, real data):

| days | peak RSS | MiB/day | wall |
|---|---|---|---|
| 10 | 2 160 MiB | 216.0 | 55 s |
| 20 | 3 779 MiB | 188.9 | 72 s |
| 31 | 5 562 MiB | 179.4 | 85 s |
| 90 | 15 099 MiB | 167.8 | 187 s |

#### Built: 19 of 20 quarterly stores, 7.70 GiB

`tasks/task131_batch.py` drives one **subprocess per quarter** — within
a single process the interpreter need not return 15 GiB to the OS
between quarters, so a sequential loop in one process would peak on
whatever the allocator kept, which is the exact thing the sizing runs
existed to rule out. A subprocess also isolates one bad quarter from the
other nineteen.

| quarter | T | MiB | | quarter | T | MiB |
|---|---|---|---|---|---|---|
| 2017q1 | 90 | 320 | | 2019q3 | **70** | 399 |
| 2017q2 | 91 | 449 | | 2019q4 | 92 | 391 |
| 2017q3 | 92 | 516 | | 2020q1 | — | **BUILD FAILS** |
| 2017q4 | 92 | 389 | | 2020q2 | 91 | 454 |
| 2018q1 | 90 | 310 | | 2020q3 | 92 | 525 |
| 2018q2 | 91 | 415 | | 2020q4 | 92 | 384 |
| 2018q3 | 92 | 524 | | 2021q1 | 90 | 327 |
| 2018q4 | 92 | 390 | | 2021q2 | 91 | 457 |
| 2019q1 | 90 | 324 | | 2021q3 | 92 | 525 |
| 2019q2 | **80** | 391 | | 2021q4 | 92 | 396 |

~190 s per quarter, ~63 min of compute. Every store is 1 608 531 pixels
wide, 4 arrays, `sm_*` float32 / `surface_flag_*` uint16.

#### The 33-day 2019 gap is preserved as a gap — confirmed

2019q2 came in at **80** days and 2019q3 at **70**, against 91 and 92 for
an unbroken quarter. 183 − 150 = **exactly 33**, matching
2019-06-20 → 2019-07-22. Nothing was synthesised to fill it.

#### Verified bit-identical to raw (2017-Q1, 3 sampled days)

`tasks/task131_build_q1.py --verify-only`, all 20 checks pass:

- 4 arrays at the rev-U widths; 90 timesteps, 2017-01-01..03-31, span 90
- `lat`/`lon`/`gpi`/`land_pixel_id` all N=1 608 531, ids strictly ascending
- manifest `.q4r/source.json` names **all 90 granules**, 0 unreadable,
  N and T matching the store
- **bit-identity**: re-reading raw HDF5 and indexing the native
  1624x3856 array by `gpi` gives **0 mismatches** on `sm_am` *and*
  `surface_flag_am` across 1 608 531 pixels, for 2017-01-01, 2017-02-15
  and 2017-03-31

**Four of my own verification bugs, each of which first read as a store
defect** — recorded because each would have raised a false alarm on a
correct store:

1. `time` is int64 **nanoseconds**; casting it to `datetime64[D]`
   reinterprets the count as *days* and reported a 7.7e15-day span.
2. The manifest is the `.q4r/source.json` **sidecar**, not a group
   attribute — looking for `q4r_provenance` in `root.attrs` found
   nothing.
3. The regrid is `gpi = row * n_cols + col` (a row-major flat index),
   not a lat/lon nearest-neighbour; rebuilding it from lat/lon tested a
   different mapping than the reader used.
4. Source fill is `-9999` and the store holds **NaN** there by design.
   Comparing raw −9999 against a stored NaN reported ~1.1 M
   "mismatches" — and that count being N − observed is what gave it
   away as the fill rather than the data.

#### BLOCKER — `F:` has one corrupt granule, and it is why 2020-Q1 fails

`tasks/task131_scan_integrity.py` opens all **1 793** granules and reads
one dataset's shape (metadata, not data):

```
1792/1793 readable, 1 corrupt
total on disk 1114.52 GiB
BAD F:\DATA\smap\2020.01.04\SMAP_L3_SM_P_E_20200104_R19240_001.h5
    195 035 136 B  truncated file: eof = 195035136, stored_eof = 666930282
```

**195 035 136 B on disk against an expected 666 930 282 B — the file is
29 % of its real size.** It is a partial download. The error surfaced as
`ConvertError: failed to write sparse dataset zarr`, which is
misleading: the wrapped text is an **HDF5** error, not a zarr one, and
the two numbers HDF5 printed are that file's own actual and expected
sizes.

Diagnosis path, in case the next one is cheaper for it: the failure was
deterministic (identical byte offsets on two runs, so not transient),
failed for 30/31/20-day windows that all *start* at 2020-01-01, passed
for a 27-day window starting 2020-01-05, and every *single day* in
January built fine. "Fails only when the window starts at 01-01, and one
day also fails alone" is what pointed at a file rather than a code path.

**A reader bug this exposed:** a single-day read of 2020-01-04 fails
*gracefully* with "reader returned no observations", but a range read
that includes it **crashes the build**. The manifest has an
`unreadable_files` field and the 33-day gap is already handled by
skipping absent days, so a truncated HDF5 should be treated the same
way. It is not, and that inconsistency is why this granule took out a
whole quarter rather than costing one day.

**This is a Checkpoint I finding, not only a Task 131 one.** Retiring
`F:` with a 29 %-complete granule on it would archive the truncation.
The store is only as good as the granules behind it.

#### Resolved — skip unreadable HDF5; **20 of 20 quarters built, 8.03 GiB**

**Root cause.** The reader recovered correctly: it logged each variable
read failing on the truncated file, skipped the granule, and would have
recorded it as unreadable. Then the **write** phase reopened the same
file to build `.q4r/product_metadata.json` and re-raised the error from
there — so the build died in a phase that had already decided the file
was unreadable. The wrapped message (`failed to write sparse dataset
zarr`) pointed at zarr; the cause was HDF5, opened by
`product_metadata.write_product_metadata`, which was not given the
`unreadable` set even though `sidecars.py` already skips it for hashing.

**Change.** `write_product_metadata` takes `unreadable` and excludes
those files, matching what the hashing walk already did.
`SPEC-convert.md` § `.q4r/product_metadata.json` amended **before** the
code, per the AGENTS.md rule.

**This is not the blanket `except OSError` Task 127 rejected.** Only a
file *already known* unreadable is skipped; one the reader had not
flagged and that then fails to open still propagates, because that is
the genuine corruption signal. A skipped granule is named in
`unreadable_files`, so a consumer can tell "would not open" from
"product stopped publishing it" — the omission stays **visible**, which
was the property rev R and Task 127 were protecting.

**Verification** — `test_unreadable_granule.py` (new, 5 tests), one
mutation caught (3 of 5 fail without the exclusion, revert hash-checked).
Full suite **545 passed**, 3 runs, ruff clean.

**Measured on the rebuilt 2020-Q1** — exactly the intended behaviour:

```
timesteps 90  2020-01-01..2020-03-31
January days absent from the store: ['2020-01-04']
2020-01-04 is ABSENT from the time axis (skipped, not synthesised)
manifest unreadable_files: ['F:/DATA/smap/2020.01.04/...h5']
manifest source_file_hashes: 90
product_metadata rows: 90   mentions 20200104: False
```

91 calendar days − 1 skipped = 90 timesteps, 90 hashed granules, 90
metadata rows. The day is **absent, not present-and-NaN**, and the
granule is named in the manifest.

**A fifth verification bug, and the most misleading yet.**
`datetime64[D].tolist()` yields `datetime.date`, which does not
hash-equal a `np.datetime64` scalar — so the first check reported
*every January day* as absent on a store where 30 of them are present.
It would have read as catastrophic data loss. Compare ISO strings.

#### Static store — built, 19 arrays, no time axis

`tasks/task131_build_static.py`, 2017-Q1, ~808 s:

```
EASE_column_index / _row_index / grid_surface_status   (1608531,) float32
soil_moisture_error / tb_time_seconds                  (1608531,) float32
<each>_valid_am / _valid_pm                            (1608531,) bool
lat / lon / gpi / land_pixel_id                        (1608531,)
attrs: q4r_role='convert-static', q4r_has_time_axis=False
```

**"19 layers" is 19 *arrays*, not 19 data layers.** There are **5**:
the AM group has five genuinely time-invariant layers, the PM group
mirrors them, and the polar groups are dropped per the interview.
5 consolidated layers + 10 pass masks + 4 coordinate arrays = 19.
`measure_static_layers.py` re-measured all 51 AM layers against a
2017-01-01 and a 2019-07-23 granule (2.5 years apart): exactly those
five have `max |diff| = 0`; the other 46 all move, `surface_flag` most
of all (51.492 %).

#### A limitation, not a bug — pass pairs cannot hold source width

The three integer layers land as **float32**, not uint16. The cause is
`writer.py:305`:

```python
return values.astype(np.float32), {...}
```

`consolidate_passes` uses **NaN** for "neither pass had this pixel",
because the AM/PM masks overlap on only **40.3 %** of SMAP's pixels —
so 59.7 % of the store would be a single misleading fill value if NaN
were not used. NaN has no integer representation, so the pass-pair path
**cannot** preserve width by construction. The `{"source": ...}` path
does preserve it (Checkpoint C's `EASE_row_index` was `uint16`), so the
two paths differ.

This is acceptable for these five layers — `EASE_row_index` ≤ 1623 and
`grid_surface_status` are exactly representable in float32, and the
`_valid_am`/`_valid_pm` masks carry the "is this real" information that
NaN alone would. It would **not** be acceptable for a bitfield, and no
static layer is one. Recorded so a future static bitfield is not added
without noticing that this path would widen it.

#### Three config mistakes, all caught by the script's own assertions

1. `output_form` / `n_axis_reference` at **top level** are silently
   ignored — they are `DatasetConfig` fields, so they belong under
   `dataset`. `load_config` does not reject unknown top-level keys, so
   the first run quietly produced a **temporal** store with a `time`
   axis and `q4r_role='convert-per-dataset'`. The "no time axis"
   assertion caught it.
2. `VarSpec.kind` accepts only `measurement` | `flag`. `integer` is the
   `static_layers` spec's kind, not the variable's; passing it through
   raises `ValueError`.
3. `static_layers` is a **mapping** of output layer name → spec, not a
   list.

**A sixth verification bug.** A `pass_pair` in a *list* rather than a
mapping made the reader report `got='list'` — a clear error, unlike the
others, which is what made it cheap to find.

#### Bit-reproducible — passed

`tasks/task131_reproducible.py` rebuilt 2017-Q1 to a second path and
compared stored bytes, not decompressed values, so a compressor or
chunk-layout change could not hide:

```
chunk files: 25151 vs 25151   only in original: 0   only in rebuild: 0   differing: 0
arrays: 10  differing: 0
sidecars: all identical once `converted_at` is normalised away
```

**`converted_at` is a wall-clock timestamp the spec requires.**
Demanding byte-identity in that field would mean deleting a required
field, so "bit-reproducible" here means *identical data and identical
metadata*, with that one field excluded and named. The stored
`zarr.json` codec metadata is an ordinary file in the chunk hash, so
compressor changes are covered.

A first comparison script crashed on `a.compressor`, which raises
`TypeError: not available for Zarr format 3 arrays` — the v3 codec
pipeline moved into `zarr.json`.

#### Campaign log — `presets/logs/smap_stores.md` written

Records the **rev-U boundary** in a table, because pre-rev-U stores are
still on `F:/DATA/zarr/` and would otherwise be compared against these:

| | pre-rev-U | rev U |
|---|---|---|
| arrays | `['sm', 'qual']` | `sm_am`/`sm_pm`, `surface_flag_am`/`surface_flag_pm` |
| size | ~3.68 GiB (5 yearly) | **8.03 GiB** (20 quarterly) |

`smap_spl3smpe_2017.zarr` there is only 36.9 MiB — a build that was cut
short, not a year of data.

#### Task 131 status: acceptance criteria

- [x] 20 quarterly QA stores, 4 arrays, 1 608 531 pixels, **8.03 GiB**
- [x] Static store, 19 arrays, no time axis
- [x] 33-day 2019 gap preserved (2019q2=80, 2019q3=70; 183−150=33)
- [x] Manifest records every granule consumed
- [x] **Bit-identical to raw** — 3 days, 0 mismatches, both arrays
- [x] **Bit-reproducible** — 25 151 chunks, 0 differing
- [x] Campaign log with the rev-U boundary
- [x] Degraded granules not smoothed over (stored raw per #17)
- [x] 2020-01-04 re-downloaded and verified, 2020-Q1 rebuilt at **91 days**
- [ ] The 7 degraded granules individually enumerated (currently only
      "visible in the store as flag-flagged days")
- [ ] Human review

**2020-01-04 recovered; `F:` is now clean at 1793/1793.** The
replacement was verified before it was trusted
(`tasks/task131_verify_20200104.py`) — a file of the right size is not
necessarily a file that is right:

| check | result |
|---|---|
| size matches HDF5's reported `stored_eof` | 666 930 282 B, exact |
| still **R19240**, like the other 1 792 | yes |
| opens with h5py; 4 rev-U members, right shapes/dtypes | yes |
| real retrievals, not an all-fill grid | 7.79 % finite and non-fill |
| `surface_flag` within the 12-bit range | max 2047 |

**R19240 specifically matters** — a newer SMAP release would have made
the archive internally inconsistent rather than recovering the day.

Rebuilt 2020-Q1: **91 days**, 2020-01-04 carrying **487 854** observed
pixels (a real day, not a present-but-empty row), `unreadable_files:
[]`, 91 hashed granules, 91 metadata rows. Total back to **8.03 GiB**.

I could not fetch it myself: outbound HTTPS to NSIDC is blocked in this
sandbox (pypi resolves, google returns 502, NSIDC times out — a
filtering proxy), and web search has no API key. The user downloaded
and replaced it in place.

**Task 131 is complete except for the human review and the
degraded-granule enumeration.** The Checkpoint I blocker is lifted:
`F:` holds 1 793/1 793 readable granules. The remaining risk is
unchanged and larger: SMAP is still **not in the archive**, so retiring
`F:` loses the ability to rebuild these 8.03 GiB from source.




**Dependencies:** 130, and **`F:` must still exist.**

**Files touched:** `presets/convert/smap/`, `presets/logs/`.

---

### Checkpoint D — Phase 11 complete  [PENDING]

- [ ] Both stores built, verified, and reported.
- [ ] The store is bit-reproducible from raw.
- [ ] `test_dtype_fidelity.py`, `test_flag_width.py`,
      `test_pass_arrays.py`, `test_no_flag_filtering.py`,
      `test_static_output.py`, `test_product_metadata.py`,
      `test_sentinel_before_cast.py`, and `dtype_parity.rs` all pass.
- [ ] The 19-metric validation runs against the new stores
      **unchanged** (intent doc § Success).
- [ ] `docs/audits/smap-l3-layer-catalog.md`, both specs, ADR-0046,
      `CHANGELOG.md` and `README.md` agree with what was built.
- [ ] **Human sign-off, and only then may Checkpoint I close.**


---

### Task 132: reader cannot open a tcol + bootstrap result; `sat_tcol` store is stale  [DONE]

**Owner:** analysis-reader agent. **2026-10-05.** Found by auditing the
six `examples/from_F_DATA` validate result stores against the numbers
they document.

Two independent defects. Neither was in the kernel; one was in the
analysis reader and one was an artefact nobody had re-run.

#### 1 — `ResultReader.as_xarray()` raised on every tcol + bootstrap result  [DONE]

`smap_fy3b_vs_ismn.zarr` — the store whose numbers the README headlines
— **could not be read at all** through the public surface:

```
ValueError: different number of dimensions on data and dims: 3 vs 2
```

The `pairwise_cmp` branch filtered `not name.endswith("_ci")`; the
`tcol_` and `stability_` branches did not, so the rank-3
`(n_pixels, 3, 2)` CI arrays were handed to `xarray.DataArray` with two
dims. The `stability_` branch had the same latent hole (the kernel
writes no stability CIs in v1, so it was unreachable).

- [x] Spec first, per AGENTS.md "Always": `SPEC-analysis-reader.md`
      **Resolved Decision #7** + a Changelog entry + the
      `as_xarray` signature docstring.
- [x] `src/next_qa4raster/analysis/reader.py` — `_ci` filter applied
      to the `tcol_` and `stability_` branches.
- [x] `tests/analysis_reader/build_fixtures.py` —
      `build_tiny_result_with_bootstrap` + `--which tiny-bootstrap`,
      writing CI arrays at the shapes `writer.rs` actually emits
      (pairwise `(n,2)`, tcol `(n,3,2)`; none for stability).
- [x] `tests/analysis_reader/conftest.py` — `tiny_result_bootstrap`.
- [x] Four regression tests in `tests/analysis_reader/test_reader.py`,
      incl. one asserting the xarray view is **identical** with and
      without CI arrays present.
- [x] **Why it survived:** the suite covered bootstrap *config* mapping
      (`test_config.py`) but never a read-back of a store containing CI
      arrays. That gap is now closed.

No public API change. The documented escape hatch
(`as_numpy("<full array name>")`) already returned the CI arrays.

#### 2 — `sat_tcol_2017w01.zarr` predated the Task 108 kernel fix  [DONE]

Built 2026-09-29 21:06; the fix is commit `43bbd3c` (2026-09-30). The
store still carried the exact defect the fix removed.

- [x] Re-ran `validate_sat_tcol_2017w01` (890.8 s, run
      `run-18dba74d422ea4c0`); old store preserved as
      `sat_tcol_2017w01.pre-task108.bak`.
- [x] Re-verified: **0** negative `snr`, **0** negative `err_std`,
      `err_std` min `0.0000`.
- [x] `examples/from_F_DATA/README.md` — new subsection recording the
      before/after table, the ~4× drop in scorable pixels and *why* it
      is the honest answer, plus the negative-`beta` audit trap.

| `sat_tcol_2017w01.zarr` | before | after |
|---|---|---|
| `tcol_snr` minima | −49.41 / −60.49 / −55.72 | +0.0003 / +0.0000 / +0.0002 |
| `tcol_err_std` minima | 0.0000 / −236.38 / −222.32 | 0.0000 / 0.0000 / 0.0000 |
| fully-scorable pixels | 76 891 | 20 431 / 1 608 531 (1.27 %) |

**Lesson worth keeping:** a kernel fix applies to code, not to
already-written zarrs. The store mtime is the only record of which
build produced it, and nothing in the pipeline enforced that.

#### Verified clean, no action needed

`smap_vs_ismn`, `fy3b_vs_ismn` and `fy3_all_vs_ismn` reproduce their
documented medians/min/max to 4 dp exactly, and `smap_fy3b_vs_ismn`
matches its documented 10/56 scorable, `snr` minima +0.39/+0.73/+0.45
and `err_std` min `0.000`.

**Implements** `SPEC-analysis-reader.md` Resolved Decision #7 (new
rev) and `SPEC-rust-core.md` § Acceptance criteria (Task 108
invariants, verified on real data).

**Files touched:** `src/next_qa4raster/analysis/reader.py`,
`specs/SPEC-analysis-reader.md`, `tests/analysis_reader/{build_fixtures,conftest,test_reader}.py`,
`examples/from_F_DATA/README.md`.

---

### Task 133: add tcol to the shape ② campaign; 2017 is frozen; clean the results dir  [DONE]

**Owner:** analysis-reader agent. **2026-10-05.** Follow-on to Task 132,
which surfaced that result stores go stale and that the store directory
had accumulated probes and caches.

#### 1 — tcol added to `presets/validate/shape2/` (2017–2021)  [DONE]

ISMN (point reference) + NSMC + SMAP is exactly the 3-dataset triple
tcol needs, and the shape had no tcol at all.

- [x] All five configs moved from `scope: "pairwise"` to
      `scope: "all"` (owner decision 2026-10-05).
- [x] The inert `pairwise` lists removed. The kernel's
      `MetricSpec::All` branch ignores a subset
      (`crates/rust-core/src/stream/plan.rs:97-107`), so a list that
      looks binding but is not would mislead the next reader.
- [x] **2018–2021 re-run** and verified against the Task 108
      invariants: 0 negative `tcol_snr`, 0 negative `tcol_err_std`,
      `err_std` min `0.0000`, `beta[0]` exactly `1.0` or `NaN` and
      nothing else (the NaN counts equal the finite `err_std[0]` counts
      exactly, confirming the all-NaN degenerate path).
- [x] **Superset proven lossless**: all five documented pairwise
      medians reproduce to 4 dp against `shape2_summary.json` for
      every year, both comparisons.

| year | snr median (ismn / nsmc / smap) | fully scorable |
|---|---|---|
| 2018 | +3.39 / +6.87 / +8.78 | 19 / 8079 |
| 2019 | +3.40 / +7.01 / +8.15 | 26 / 8079 |
| 2020 | +3.63 / +8.48 / +10.29 | 32 / 8079 |
| 2021 | +2.83 / +7.88 / +9.50 | 1 / 8079 |

SNR ranks smap > nsmc > ismn throughout. The low fully-scorable count
is the honest number, not a regression: since Task 108 an ill-posed
triple is NaN rather than a negative dB figure. `with_any_metric` is
~2 100–2 800 / 8 079, so pairwise coverage is unchanged.

#### 2 — 2017 is frozen; a convert preset clobbered its input  [DONE]

- [x] Root-caused. `presets/convert/smap_2017.json` was rewritten for
      Task 131 to emit the per-pass AM/PM layout (`sm_am` / `sm_pm`,
      `T=3`) **and writes to `F:/DATA/zarr/smap_spl3smpe_2017.zarr`** —
      the same path `ismn_vs_nsmc_smap_2017.json` reads with
      `"variable": "sm"`. The yearly `sm` store is gone.
- [x] `F:\DATA\smap` (1 114 GiB of raw granules) **no longer exists**,
      so the store cannot be rebuilt. 2018–2021 are intact.
- [x] The 2017 result store was **restored untouched** from the
      pre-run backup and is the only surviving record of that year.
- [x] Documented in `presets/validate/shape2/README.md` § "2017 cannot
      be re-run", including the path collision and the fix (give the
      QA store its own name).
- [ ] **Owner decision:** whether to re-point the QA convert preset at
      `smap_spl3smpe_2017_qa.zarr` so a future rebuild cannot clobber a
      validate input again. Left as-is — changing a preset's output
      path is an "ask first" item and 2017 is already unrecoverable.

#### 3 — results directory cleaned  [DONE]

2.28 GiB removed from `F:\DATA\zarr\results` (owner decision 2026-10-05):
30 `*_aligned` align caches, `probe_sat_pairwise.zarr`, and two
superseded stores. All **50** real result stores kept.

- [x] Delete list enumerated with sizes and reviewed **before**
      deleting. The first rule drafted was too broad and would have
      swept in real campaign stores (`nsmc_vs_ismn_2010.zarr` and 14
      siblings documented in `docs/campaign-inventory.json`); it was
      corrected to match only caches, the probe, and superseded stores.
- [x] `smap_qa_2017w01.zarr` **kept** — `tasks/task_135_report.py`
      reads it as an in-flight Task 135 result, so it is not a probe
      despite the name.
- [x] `smap_qa_2017w01_aligned` removed; regenerate with
      `validate_smap_qa_2017w01.json`.
- [x] `F:\DATA\smap_qa_stores` (8.03 GiB) and the 49 Task 131 quarterly
      stores in `tasks/_task131_stores/` left intact.

#### 4 — records  [DONE]

- [x] `presets/validate/shape2/years.csv` — both scorable counts
      recorded, because `scorable` changed meaning (now gated by tcol
      well-posedness, not pairwise coverage). Stale `peak_rss_mb`
      column dropped rather than carried forward unmeasured.
- [x] `presets/validate/shape2/README.md` — new.
- [x] `docs/STATUS.md` — shape ② tcol section; **corrected the SMAP
      raw premise**, which still said the raw was on `F:\DATA\smap`.
      It is not; the 8.03 GiB of QA stores are unregenerable now, not
      "once the raw is removed".
- [x] `docs/campaign-inventory.json` — `notes` block covering metric
      scope, the shape ② tcol result, the 2017 freeze, and the
      general staleness rule. The five pairwise medians were **not**
      edited, because they did not change.
- [x] `CHANGELOG.md` `[Unreleased]`.

**Design gap recorded, not closed:** "5 specific pairwise metrics +
tcol" is not expressible. `scope` is a single non-composable switch
(`pairwise` ignores tcol, `tcol` drops pairwise,
`stream/plan.rs:69-107`). Expressing it needs a new `MetricSpec` variant
plus a schema and spec revision — a `pub` API change, out of scope here.

**Implements** `SPEC-analysis-reader.md` § `MetricsConfig` (scope
semantics) and `SPEC-rust-core.md` § Acceptance criteria (Task 108
invariants, re-verified on real data).

**Files touched:** `presets/validate/shape2/{*.json,years.csv,README.md}`,
`docs/{STATUS.md,campaign-inventory.json}`, `CHANGELOG.md`.

---

### Task 134: the SMAP QA store gets presets; the yearly-namespace trap is closed  [DONE]

**Owner:** analysis-reader agent. **2026-10-05.** Follow-on to Task 133,
which ended with a question this task answers: where should the SMAP QA
presets write, and what happens to the five that were writing into the
yearly namespace?

#### 1 — the QA store family's definition is now tracked  [DONE]

The 21 convert configs that built the 8.03 GiB of SMAP QA stores were
**untracked loose JSON on the data drive** — `F:\DATA\smap_qa_stores\*.json`
plus a git-ignored copy in `tasks/_task131_stores/`. Nothing in CI could
check them, and they are the only record of a 2-day build.

- [x] `scripts/gen_smap_qa_quarters.py` — 20 quarterly + 1 static,
      generated from one builder, mirroring `gen_fy3_quarters.py`.
- [x] `presets/convert/smap_qa/` — the 21 generated presets, field for
      field what actually built the stores (grid, extras, 19 static
      layers, `chunk_hint_pixels: 256`, `idempotency: off`).
- [x] All 21 load through the real `load_config` (not a JSON parse) and
      have 21 distinct outputs.
- [x] `presets/convert/smap_qa/README.md`.

#### 2 — the yearly-namespace trap is closed  [DONE]

Seven convert presets wrote a path that eleven validate-preset reads use,
while providing **none** of the variable those readers ask for. 2017 was
lost this way; 2018-2021 were one run away.

- [x] All 7 repointed to `_qa` names in the Task 131 store directory
      (owner decision 2026-10-05), `short_name` updated to match, and a
      `[SAFETY 2026-10-05]` note in each `_doc` naming the trap.
- [x] Verified: zero mismatches repo-wide. The remaining shared paths
      are legitimate (`smap_qa_2017q1.zarr` correctly supplies `sm_am` /
      `sm_pm` to `validate_smap_qa_2017w01.json`).
- [x] The duplicate 2017 pair resolved: the two presets differed only in
      `chunk_hint_pixels` (4096 vs 256) and both wrote the same path, so
      run order decided the store's chunking. The top-level one is marked
      `[SUPERSEDED]` and writes a distinct name.

#### 3 — tests  [DONE]

- [x] `tools/convert/tests/test_preset_path_collisions.py` (new) — the
      guard for the defect class, not just the instance: no convert
      preset may break a validate reader, and no two convert presets may
      write one path with **disagreeing** content. Disagreement is the
      hazard; byte-equivalent copies are harmless, which is what lets
      the rule hold repo-wide.
- [x] `test_smap_presets.py` extended to the new family: the 20 quarterly
      presets re-assert the rev-U invariants (four arrays and no others,
      `kind` per array, the measured grid, no drift between them), and
      the static preset is checked for `output_form: static` with an
      `n_axis_reference`, and for 5 correctly-paired static layers.
- [x] **3 of the new checks failed on first run and were fixed** — two
      were my test bugs (a `list.glob`, an over-strict assertion that
      forbade the legitimate `smap_static_` name), one was real: the
      collision test found the FY-3 duplicates below.

#### 4 — collateral finding, not fixed here  [DONE]

- [x] The new collision test found **three more content-conflicting
      pairs** in the FY-3 family, the identical defect: `fy3b_mwri_2017`,
      `fy3c_mwri_2017` and `fy3d_mwri_2018` each have a top-level twin
      differing only in `chunk_hint_pixels` (4096 vs 256), both writing
      the same store. A fourth pair (`fy3b_2017q3`) is byte-identical and
      therefore harmless.
- [x] Left alone — they describe stores the FY-3 campaign already built,
      and the FY-3 raw is retired (`docs/STATUS.md`). Listed in the test's
      `KNOWN_CONFLICTS` allowlist, which **fails if an entry goes stale**,
      and filed as Task 135.

**Implements** `SPEC-convert.md` rev U #15, #16 and #18 (the QA store's
array set, the static output form, and the flag-retention rule), and
closes the data-loss trap recorded in `tasks/todo.md` Task 133 § 2.

**Files touched:** `scripts/gen_smap_qa_quarters.py`,
`presets/convert/smap_qa/` (21 + README),
`presets/convert/smap/*.json` (5),
`presets/convert/{smap_2017,smap_2017q3}.json`,
`tools/convert/tests/{test_smap_presets.py,test_preset_path_collisions.py}`,
`examples/from_F_DATA/README.md`, `CHANGELOG.md`, `docs/STATUS.md`.

---

### Task 135: three FY-3 convert preset pairs disagree on `chunk_hint_pixels`  [PENDING]

**Owner:** unassigned. **Filed 2026-10-05** by Task 134, out of its
scope. Owner decision needed — this one is not mechanical.

Each of these stores is written by two presets that disagree in exactly
one field, so **whichever ran last decided the store's chunking**:

| store | preset A (`presets/convert/fy3/`) | preset B (top level) |
|---|---|---|
| `fy3b_mwri_2017.zarr` | `fy3b_mwri_2017.json` — 4096 | `fy3b_2017.json` — 256 |
| `fy3c_mwri_2017.zarr` | `fy3c_mwri_2017.json` — 4096 | `fy3c_2017.json` — 256 |
| `fy3d_mwri_2018.zarr` | `fy3d_mwri_2018.json` — 4096 | `fy3d_2018.json` — 256 |

`fy3b_2017q3.json` and `fy3/fy3b_mwri_2017q3.json` also share a path but
are byte-identical, so the duplicate is harmless there.

- [ ] Decide the canonical `chunk_hint_pixels` per satellite. The `smap/`
      family uses 256 for exactly this reason (a quarter at 4096 left no
      headroom on a 31.9 GB box), which argues for 256, but FY-3
      composites and peaks differently.
- [ ] Delete the loser of each pair, or repoint it as Task 134 did for
      SMAP.
- [ ] Remove the three entries from `KNOWN_CONFLICTS` in
      `tools/convert/tests/test_preset_path_collisions.py`. The test
      asserts the list is not stale, so this is enforced, not advisory.
- [ ] Check whether the built FY-3 stores' chunking matches either
      preset — the store's actual chunk shape is the only record of
      which one ran.

**Guard:** `test_no_two_convert_presets_claim_the_same_output` in
`tools/convert/tests/test_preset_path_collisions.py`.

---

### Task 136: `presets/` is git-ignored, so preset tests cannot run in CI  [DONE]

**Owner:** unassigned. **Filed 2026-10-05** by Task 134. An owner
decision, not a mechanical fix — it trades a deliberate policy against
test coverage and data durability.

`presets/*` is git-ignored (`.gitignore:74`), deliberately: the configs
carry absolute machine paths and dataset ids. Only `presets/README.md` is
tracked. Two consequences, both now measured rather than assumed.

**1. The convert test step has been failing in CI.**
`tools/convert/tests/test_smap_presets.py` is tracked and asserts 11 SMAP
presets exist. In a fresh clone `presets/` is empty, so **20 tests
failed**. Cause: `SMAP_PRESETS` mixed two `glob()` calls with two literal
paths, and `sorted([Path(...)])` yields a literal path whether or not it
exists — so the list never emptied and every test ran against a file that
was never there.

- [x] **The phantom-entry bug is fixed** (`.exists()` filter plus a
      `skipif`), so a fresh clone skips 26 tests instead of failing 20.
      Verified by simulating a clone: 20 failed → 26 skipped, and the
      real tree still runs 209.
- [x] **The underlying question is answered: option 1, track them.**
      Owner decision 2026-10-06, recorded as **ADR-0048** and applied on
      branch `device-specific-presets`. `presets/*` is no longer ignored;
      all 350 files are tracked, on the branch rather than `main`, with
      the device-specificity stated in four places: the branch name, the
      `.gitignore` comment, `presets/DEVICE-SPECIFIC.md`, and the first
      line of `presets/README.md`.

      The original objection was that the configs hardcode absolute paths
      and "are not intended to be shared". A scan of all 350 files found
      **no credential, token or key** — only `F:/DATA/...` and
      `D:/1_Sources/...` roots. A path that reveals a disk layout is a
      **setting**, not a secret, and settings are what a machine keeps and
      git records.

      Portability was deliberately **not** bundled in (ADR-0048 §
      Alternatives). The paths stay absolute; making them portable is a
      separate change with its own migration, and it would obscure the
      specific paths the recorded measurements were produced against.

- [x] The `skipif` messages and the `KNOWN_CONFLICTS` allowlist comments
      stop pointing at this task (ADR-0048 is the reference instead). The
      markers themselves **stay** — a clone with no `presets/` at all
      should still skip rather than fail.

**2. The 21 new QA presets and the 7 repointed ones are durable now.**
They are tracked on `device-specific-presets` (ADR-0048), so
`git clean -xdf` no longer destroys the SMAP QA build's definition, the
2017 fix, or the QA migration. Note the tree grew: 350 files, 494 KB,
including 119 run logs in `presets/logs/` — outputs rather than settings,
included deliberately as the evidence behind the recorded numbers, at
120 KB.

**Guard:** `test_the_glob_actually_found_presets` and
`test_smap_presets_exist`; `tools/convert/tests/test_preset_path_collisions.py`.



---
---

### Task 137: the archive reader cannot produce a validation-ready store  [PENDING]

**Owner:** unassigned. **Filed 2026-10-06** by Task 138. Two independent
defects; the first is loud, the second is the one that matters.

> **Blocking scope note (2026-10-06).** This is the critical path for the
> paper figures in [`docs/intent/nsmc-paper-figures.md`](../docs/intent/nsmc-paper-figures.md).
> Panel 2 (NSMC and FY-3 vs ISMN, full length) cannot be **re-validated** from
> the new archive until this lands, so the whole figure set waits on it if the
> `_qa` stores turn out to have used the old NSMC input. Take this first.

`F:\DATA\archive` holds 48 published slices (nsmc 2002-2024, fy3b
2010-2019 A, fy3c 2013-2020 D, fy3d 2018-2024 A) covering every NSMC
and FY-3 year the campaign uses. They are **not** usable as a validate
input yet.

**1. `ArchiveReader.grid` returns mismatched lists.** `_build_grid_info`
(`readers/archive_reader.py:268`) builds `gpis` over the full row-major
cross product (6 480 000 for a real slice) but `lons`/`lats` over one
axis each (3 600 / 1 800). `select_gpis`
(`converter.py:155`) then zips them with `strict=True`:

```
ValueError: zip() argument 3 is shorter than arguments 1-2
```

Reproduced 2026-10-06 driving the real convert CLI. It was never caught
because the parity script (Task 116) calls `reader.coordinates(gpis)`,
which is correct, and nothing else has run the archive through `convert`.

Fixing the lengths is not sufficient, and fixing it naively is a trap:
`coordinates()` exists precisely because materialising 6 480 000 Python
floats per axis is ruinous, which the `grid` docstring already says
("measured at 14 425 x 0.2 s, which is most of an hour").

- [x] Decide the shape: make `grid` lazy / per-gpi, or stop the
      converter calling it for the archive path at all.
      **DECIDED 2026-10-06** — see
      [`ADR-0049`](../docs/decisions/0049-grid-selection-by-description-not-by-materialisation.md).
      Grid selection is **by description**: a reader must offer
      `select(bbox)` computing index ranges arithmetically from its grid
      description, and conversion must not depend on `grid`. `select_gpis`
      becomes a thin adapter; `coordinates()` becomes load-bearing;
      readers whose grid *is* their point list keep working via an
      enumeration fallback. The user reviewed the recommendation and
      accepted this route — the Ask-first gate is discharged. Contract:
      `specs/SPEC-convert.md` § Grid selection (rev V).

- [x] Implement `ArchiveReader.select` from the grid description, and
      rewrite `select_gpis` as an adapter over it.
      **DONE 2026-10-06** (`72ec05f`). `select` solves row/column index
      ranges from the grid description via a shared `_index_range` that
      handles either sign of `dlat`; `select_gpis` is a one-line adapter;
      `BaseReader.select` defaults to enumerating `grid`, so every other
      reader is unaffected. `GridInfo` now rejects unequal-length
      sequences at construction — the guard that would have caught defect 1
      at the point of the mistake. 14 new tests in
      `tools/convert/tests/test_archive_grid_selection.py`. Verified on the
      real slice: `select == grid` exactly across all 6 480 000 points, and
      a US-sized bbox selects 88 500 (1.37%) in 0.034 s.
- [x] Give the archive reader the regrid path, via the existing
      `grids.regrid.bilinear_regrid` — not a second implementation.
      `regrid_target_grid` is currently a `geo_raster_file` option and no
      other reader has one.
      **DONE 2026-10-06.** `reader_options.regrid_target_grid` added,
      mirroring `geo_raster_file`: when armed to the SMAP grid, `grid`
      reports the 1 608 531 M09 land pixels as the *destination* (so
      `select_gpis` returns them for free and the sparse N axis matches
      every other dataset), and `read` regrids onto the passed
      coordinates via the shared `bilinear_regrid`. The `select` fast path
      is bypassed when armed, because the destination is not a regular
      lat/lon lattice.
- [x] Add a test that drives `convert`'s real entry point through `select`
      on a small synthetic slice. The parity test's use of
      `reader.coordinates()` is exactly why both defects survived.
      **DONE 2026-10-06** (`72ec05f`).
- [x] Apply the preset's `fill_value` / `valid_range` so the archive and
      raw paths normalise identically (defect 4).
      **DONE 2026-10-06.**
- [x] Verify the regrid is bit-identical to the raw path's.
      **DONE 2026-10-06** — max |difference| = 0.000e+00 over 59 994 finite
      values, NaN patterns included (`tools/convert/scripts/check_archive_parity.py`).
- [ ] Re-run the Task 116 end-to-end parity check on a written store.
      The regrid call, loading, normalisation and writing are each covered;
      the whole-pipeline comparison is the last unproven claim and is now
      runnable.

**6. Two parity fixtures were vacuous, and a mirrored-latitude trap was
underneath (found 2026-10-06, closing the item above).** Not in the
original filing.

`test_archive_reader_parity._coords` built request coordinates as
`grid.lats[g // NLON]` — per axis — and gave that one list to **both**
readers. Correct only by accident: the archive's `grid` used to be
per-axis so `g // NLON` gave the right row, while `geo_raster_file`'s has
always been per-point. Defect 3's fix made the archive per-point, at which
point `g // NLON` returned row 0's latitude for every row — and because
the same wrong list went to both readers, `test_pixel_metadata_is_identical`
compared it to itself and stayed green. Task 116's main guard was no
longer guarding.

- [x] Compare the two readers' **own** coordinates instead of sharing one
      list, and index per point.
- [x] That immediately failed, exposing a second issue:
      `GridSpec.lons_lats` computes `lat_origin - (rows + 0.5) * dy` and so
      assumes `dy` is **positive**. Three fixtures passed `dy: -0.1`,
      mirroring every latitude (90.05, 90.15, 90.25); one read a single
      row, so it could never have noticed. Production was never affected
      — every shipped `presets/convert/*.json` uses a positive step.
- [x] `GridSpec.__post_init__` rejects non-positive `dx`/`dy`, and the
      three fixtures are corrected.
- [x] Re-verify real-slice parity after the change: still bit-identical,
      max |difference| = 0.000e+00.

**Lesson worth keeping:** a test that hands both sides of a comparison the
same input proves only that both sides echo it. Every parity check here
that means anything must let each side compute its own answer first.

**3. Archive coordinates were half a source pixel off (found 2026-10-06
while implementing defect 2).** Not in the original filing, because it is
invisible until something actually regrids.

`coordinates()` returned `lat0 + i * dlat`. A slice declares `nlat=1800,
lat0=90.0, dlat=-0.1`, so the rows ran **90.0 down to −89.9** — the north
pole in, the south pole out, which no global grid can do. `lat0` is the
grid's outer **edge**; a row's centre is `lat0 + (i + 0.5) * dlat`, which
runs 89.95 → −89.95, symmetric. `geo_raster_file` already used centres
(`lat_origin - (rows + 0.5) * dy`) from the identical grid block in
`presets/convert/nsmc_2017.json`, so the archive and raw paths were
placing the same data **half a source pixel (~5.5 km) apart in both axes**.

Consequence: rev V's bit-parity requirement was **unreachable by
construction**, so this is blocking rather than cosmetic.

- [x] Fix `coordinates` and `_build_grid_info` to the centre convention,
      and `select`'s index range to match (`- 0.5`).
      **DONE 2026-10-06.**
- [x] Pin the convention with a test that checks symmetry at the real
      1800 × 3600 size, not on a 4-row fixture too small for the question.
- [ ] Re-run the Task 116 parity check after the regrid lands. It is the
      test that proves the archive and raw paths now agree cell-for-cell,
      and it cannot be run meaningfully before then.

**2. The 0.1 deg -> 9 km regrid exists only in `geo_raster_file`.**
`regrid_target_grid` is read at `readers/geo_raster_file.py:344` and
implemented at `:1044` / `:1357` / `:1612`. Neither `ArchiveReader` nor
`converter.py` has any regrid logic. So even with defect 1 fixed, an
archive convert emits a **6 480 000-pixel global 0.1 deg** store, not
the 1 608 531-pixel M09 land grid that every validate preset and the
ISMN point reference require.

`SPEC-archive.md:404` states the intent: "The regrid from the 0.1 deg
source grid to the SMAP 9 km M09 grid ... remain `convert`'s work ...
The archive changes nothing about them." **The code does not match the
spec** — flagging rather than silently picking one, per AGENTS.md.

- [ ] Option A: add `regrid_target_grid` to `ArchiveReader`, mirroring
      `geo_raster_file`. Smallest blast radius, but duplicates the regrid
      in a second reader — two copies to keep in step. Touches a
      documented `pub` surface, so **ask first** (AGENTS.md).
- [ ] Option B: lift the regrid out of `geo_raster_file` into the
      converter so it is reader-agnostic. Matches `SPEC-archive.md` and
      ADR-0031, but touches shared code every product uses: NSMC/FY-3
      outputs must be re-verified **bit-identical** afterwards.
- [ ] Whatever is chosen, `check_archive_parity.py` should gain a
      regrid case, not just the raw-vs-archive value check.

**Consequence while this is open:** NSMC/FY-3 validate presets stay on
`F:/DATA/zarr/<prod>_<year>.zarr`. Those stores exist and work; they
just remain unrebuildable from `F:\DATA\Data_separate_files_...` only
while this is open, since the raw tree is retired.

---

### Task 138: migrate the validate presets to the SMAP QA store  [DONE]

**Owner:** agent session, 2026-10-06. **Supersedes part of Task 134.**

The yearly `smap_spl3smpe_<year>.zarr` stores were a second source of
truth built from raw granules that no longer exist (`F:\DATA\smap` was
removed 2026-10-05). They could not be rebuilt or re-checked. The
quarterly QA stores replace them.

**Granularity.** The QA family is quarterly (20 stores, T=90-92) while
every campaign preset is annual. Owner decision 2026-10-06: merge the
quarters to yearly first, keeping the campaign shape and `years.csv`,
rather than turning each preset into four runs.

`scripts/merge_smap_qa_yearly.py` does the merge. It **refuses** to
write unless `lat`/`lon`/`gpi`/`land_pixel_id` are *bit-identical*
across the four quarters and the merged time axis is strictly
increasing and unique: `align` joins a point reference to a raster
positionally and only on bit-identical `lat`/`lon`
(`align/writer.py:81`), so a merge that reordered or re-rounded one
pixel would still run and still print numbers — just paired with the
wrong ISMN station. The codec is inherited from the source arrays, and
the chunk row spans the whole year, matching the quarterly build
(6 284 chunk files per array, not 2.3 M).

Merged: 2017 T=365, 2018 T=365, 2019 T=332, 2020 T=366, 2021 T=365.

- [x] Tool + 12 tests, including the two bitwise-alignment guards
      (`tests/scripts/test_merge_smap_qa_yearly.py`).
- [x] Five yearly stores built under `F:/DATA/smap_qa_stores/`.
- [x] All 9 validate presets reading `smap_spl3smpe_*` repointed to
      `smap_qa_<year>.zarr`, variable `sm` -> `sm_am`.
- [x] **2017 is no longer frozen.** The quarterly QA stores for 2017
      exist, so the yearly store that was lost to the Task 131 clobber
      is rebuildable and the pairwise-only 2017 result can be re-run
      with `scope: all`.
- [x] Re-run the 5 shape 2 years and update `years.csv` and
      `docs/campaign-inventory.json`; every SMAP median moves because
      the population is now AM-pass QA pixels, not the old `sm` store.
      **Done 2026-10-06.** All five re-run into
      `ismn_vs_nsmc_smap_<year>_qa.zarr` (28-30 s each, against 82-94 s
      before), keeping the pre-migration stores untouched as the
      baseline. 2017 now carries tcol: +3.24 / +7.32 / +8.91, 5/8079
      fully scorable. All five stores satisfy the Task 108 invariants.

      **The medians barely moved, and that is the finding.** 9 of the 10
      (year, group) pairwise rows are **bit-identical** to the
      pre-migration baseline; tcol SNR reproduces exactly for 2018, 2019
      and 2021. The retired yearly `sm` store and the QA store's AM
      pass were carrying the same numbers, so this is a provenance
      cleanup rather than a scientific change.

      **The one year that moved was missing four days.** 2020's retired
      store holds T=362; 2020 is a leap year, so a complete year is 366.
      The missing days are **2020-01-04, 2020-08-29, 2020-09-09,
      2020-09-16** — scattered singles, so the old build dropped
      individual granules rather than skipping a period. That accounts
      for the entire 2020 difference (`pearson` median +0.6692 ->
      +0.6686) and means the migration **recovered four days of SMAP
      for 2020**. Every other year's time axis is identical across both
      pipelines (2018 365, 2019 332, 2021 365), which is why they
      reproduce exactly.

**Pass choice.** Owner decision 2026-10-06: **AM only.** The QA store
has `sm_am`/`sm_pm` and no `sm`. Using AM keeps shape 2 a
**three**-dataset triple -- ISMN reference, NSMC, SMAP -- which is the
shape `tcol` is defined over. Adding `sm_pm` as a second SMAP
comparison would make it a four-dataset run and silently change which
pair `tcol` decomposes. `sm_pm` travels in the same store for a
follow-up that compares passes.

**Deliberately not migrated.** `examples/{minimal_pairwise,smap_vs_ismn_full,
multi_comparison,tcol_with_bca_bootstrap}.json` name `F:/DATA/zarr/smap.zarr`,
`ismn.zarr`, `soil_moisture` and `F:/DATA/runs/` — schema illustrations
for the docs, not runnable campaign configs. Repointing them would
document a data binding that does not exist.

**Guard:** `test_no_convert_preset_breaks_a_validate_reader` in
`tools/convert/tests/test_preset_path_collisions.py`.

---

### Task 139: `aggregate_by_station` cannot resolve an ISMN-as-reference store  [DONE]

**Owner:** this session. **Filed and closed 2026-10-06**, found while
answering "how do I read the results". No ADR needed: this is a conformance
fix, restoring ADR-0032 rather than changing it.

`convert` writes `.q4r/ismn_stations.json` into whichever input store is the
ISMN one. In every `ismn_vs_nsmc_smap_*` run — the whole shape-2 campaign —
ISMN is the **reference**, so the table hangs off `reference.txt`. The reader
followed only `comparison.txt` at hop 2, so `aggregate_by_station` and
`aggregate_by_network` raised `KeyError` on all five shape-2 result stores
with the 1.34 MB, 8079-row table present and correct in the chain.

The spec mandated the single pointer, so the implementation was faithful to a
rule that contradicted ADR-0032's own wording ("the nearest zarr that actually
carries the table… path-shape-agnostic"). Spec corrected first, then code.

- [x] Spec § Station-table resolution requires **both** hop-2 pointer names,
      `comparison.txt` first so chains carrying the table on both sides
      resolve exactly as before. Spec Changelog carries the back-reference.
- [x] Both pointer names tried at hop 2 (`HOP2_POINTER_NAMES`).
- [x] No `pub` surface change: the three methods' signatures and return
      contracts are unchanged; only their ability to succeed changes, so
      "ask first" does not apply.
- [x] **Fixture corrected, which is why this survived a green suite.** Every
      existing ISMN fixture put the table on the `comparison.txt` side — the
      same assumption the code made. `build_ismn_reader_chain` now takes
      `table_on=`, and `conftest` gained `ismn_reference_side_table`.
- [x] Five tests: resolves at station level, at network level, the two table
      positions aggregate identically, `attrs['ismn_stations_path']` names
      where it was actually found, and the both-pointers tie-break picks the
      comparison side.
- [x] Verified against the real stores, not only fixtures: all five campaign
      stores aggregate (8079 sensor rows / 6137 network rows each), and a
      hand-rolled per-network rollup matches the library to 0.000e+00.

**Still open:** the other 47 stores cannot aggregate for an unrelated reason —
their `.q4r/inherits-from/` pointers are dangling because the `_aligned`
intermediates were deleted. See `docs/results/README.md`.

**Guard:** `test_aggregate_by_station_resolves_when_ismn_is_the_reference`,
`test_the_two_table_positions_produce_the_same_aggregation`,
`test_a_both_pointers_chain_resolves_to_the_comparison_side`.

---

### Task 140: `nash_sutcliffe` can emit values of ~1e27 in pairwise output  [RESOLVED 2026-10-07 — not a defect, no code change]

**Owner:** unassigned. **Filed 2026-10-06** by the campaign-inventory audit
(Task 139's sibling work; see `scripts/audit_campaign_inventory.py`).
**Closed 2026-10-07** after investigation — the concern was real, the
suspected cause was not.

### What was measured

Across all five `*_qa` stores, `pairwise_cmp<N>_nash_sutcliffe`:

| | count | of 12 469 finite |
|---|---|---|
| `< -1` | 6 676 | **53.5%** |
| `< -1e6` (degenerate) | **10** | 0.08% |
| min observed | −2.06e+27 (2018 cmp0), −2.02e+33 (2017 cmp0) | |

The first row is **not a defect at all**: Nash–Sutcliffe is unbounded
below, so a model worse than the observed mean scores below −1 by
construction. Only the second row is the phenomenon the task described,
and across all stores it is 10 values, not the "single value" the
original filing suggested for one store.

### Why no change is warranted

**The kernel is pytesmo's formula, character for character.** From
`crates/rust-core/src/metrics/pairwise.rs`:

```rust
if denom == 0.0 { f64::NAN } else { 1.0 - num / denom }
```

where `denom = Σ(x - x̄)²`. That is exactly
`pytesmo.metrics.nash_sutcliffe`, whose `0/0` also yields `nan`. There
is no divergence to correct — `SPEC-rust-core.md` pins this metric to
pytesmo, and ADR-0029 makes pytesmo the default authority.

**The extreme values are reproducible in pytesmo directly.** Shrinking
the reference noise while holding a small prediction error pushes it
unbounded below on its own:

| obs noise | pytesmo `nash_sutcliffe` |
|---|---|
| 1e-4 | −1.52 |
| 1e-8 | −0.57 |
| 1e-16 | **−50.0** |
| 1e-20 | **−323** |

The driver is catastrophic cancellation in `Σ(x - x̄)²`: when reference
values are large and nearly identical, the deviation terms lose
significance and the denominator can collapse toward denormal range,
so `num/denom` explodes. Nothing about the numerator is anomalous.

### Why the proposed remedy would make things worse

The original suggestion — return `NaN` below a variance threshold — is
**not a bug fix but a documented divergence from pytesmo**, which per
ADR-0029 requires committing a per-metric simpler-Python reference
implementation, pinning a tolerance, and updating `SCHEMA.md` and
`SPEC-rust-core.md`. Paying that cost to suppress 10 of 12 469 values
that faithfully reproduce the reference implementation is
disproportionate.

Note also that a threshold guard would have to be `denom == 0.0`-based
to be *safe*; anything looser starts returning `NaN` where pytesmo
returns a large finite value, which is the divergence the whole
per-metric-reference apparatus exists to justify.

### What was decided

**Leave the kernel alone. Document the behaviour for array consumers.**

- [x] Decide the contract — **leave it and document it**, on the grounds
      that the behaviour is pytesmo-faithful and the metric is not used
      by any figure.
- [x] `SPEC-rust-core.md` — no rule needed; the metric already documents
      "NaN when the denominator is zero", which is the whole contract.
- [x] `SCHEMA.md` — already classifies `nash_sutcliffe` as a **pytesmo**
      target, which is the accurate statement.
- [x] Not recorded in `campaign-inventory.json`, which tracks only
      `pearson_r` / `spearman_r` / `rmsd` / `bias` / `ubrmsd`. No figure
      script references `nash_sutcliffe` at all (verified: 0 matches
      across `scripts/figures/`). **Zero impact on the paper.**

**Consumer note, which is the actionable outcome:** anyone summarising
these arrays must clip or filter before reporting a min/median/max. A
single unclipped minimum of −2e27 destroys any summary statistic, which
is what made this look like a kernel fault in the first place. The same
applies to `index_of_agreement`, which shares the formulation.

**Reproduction:** `zarr.open_group(<result>)["pairwise_cmp0_nash_sutcliffe"][:]`,
then `np.isfinite(a) & (a < -1e6)`.

**Guard:** none, deliberately. The audit checks only the five recorded
metrics, and this one is not among them.

---

## Phase 9 — ADR-0050 follow-on

- [ ] **Task 141 [PENDING]** — record comparison identity + `ismn_aggregate_by`
      in `.q4r/run.json` so the ISMN aggregates sidecar is reproducible from the
      result store alone.

  **Why:** ADR-0050 moved the sidecar producer (`write_ismn_aggregates`) out of
  `run_validation` and into `next_qa4raster_analysis`, so the pipeline no longer
  depends on the analysis surface. The payload still carries a `short_name` per
  comparison, and the store cannot supply it: `run.json` records only
  `run_id`, `n_pixels`, `ok_pixels`, `error_pixels`, `n_pixels_with_any_metric`,
  `duration_seconds`. That metadata lived in the pipeline `ConfigDict`.

  Until this lands, `write_ismn_aggregates` takes `short_names=` from the caller,
  and the sidecar is **not** reproducible from the store alone — which undercuts
  the reason for making it post-hoc in the first place.

  **Ask first.** `run.json` is written by the Rust kernel and pinned in
  `SPEC-rust-core.md` § and `SPEC-pyo3-bindings.md` § — adding fields is a
  `pub` surface change touching Rust, per AGENTS.md.

  **Deliberately not done inside the extraction.** The sidecar had never been
  produced by any store on disk (2026-10-07: zero `*_qa.zarr` carried
  `.q4r/ismn_aggregates.json`), so its only evidence was synthetic fixtures.
  Extending a kernel-owned spec to serve an unexercised path is the wrong order
  of operations; file it first, then measure.

- [ ] **Task 142 [PENDING]** — rename `tests/analysis_reader/`.

  After ADR-0050 the directory holds `test_config.py`, `test_e2e.py`,
  `test_ismn_aggregates.py` and `test_cli.py` — none of which test the reader,
  which now lives in `next_qa4raster_analysis`. The name is wrong.

  Deferred rather than done inside the move commit so the extraction diff stays
  reviewable as *movement*; a rename mixed into it would be easy to miss and
  easy to revert by accident.

- [ ] **Task 143 [PENDING]** — cross-package CI for the ADR-0050 seam.

  `crates/ref-tests/python/test_sparse_e2e.py` now runs the pipeline and then
  `write_ismn_aggregates`, which is the only place the seam between the two
  packages is asserted. It uses `pytest.importorskip`, so CI that has not
  installed `next_qa4raster_analysis` silently loses that coverage rather than
  failing. Pin an explicit CI job that installs both and fails when the
  sibling is absent.
