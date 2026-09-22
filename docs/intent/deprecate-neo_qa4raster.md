# Intent: Deprecate `neo_qa4raster` and make `next_qa4raster` self-contained

> Confirmed via `interview-me` on this session. This document is the
> authoritative statement of intent for the cleanup work that follows.
> Anything in AGENTS.md, specs, or ADRs that contradicts this document
> is wrong until updated.

## Outcome

`next_qa4raster` is the canonical, pytesmo-pinned soil-moisture
cross-validation library. It builds, tests, lints, and ships on a
machine that has never heard of `neo_qa4raster`. The sibling repo
(`D:/1_Sources/neo_qa4raster/`) is deprecated and frozen; this repo
no longer takes a runtime, build-time, or test-time code dependency on
it. The metric schema (list of metrics + shapes) is owned by this
repo, hand-written in a fresh spec, and consumed by both the Rust
kernel and the Python readers.

## User

The author of `next_qa4raster` and any future contributor to it.
Existing `neo_qa4raster` users are out of scope for this work; they
are handled by the legacy-config adapter already specified in
`specs/SPEC-analysis-reader.md` (legacy `neo_qa4raster` configs load
with deprecation warnings, per ADR 0026).

## Why now

`neo_qa4raster` has never been actively used or tested against real
use cases. The "bug-for-bug ground truth" stance encoded in AGENTS.md
and every spec was load-bearing on something that was not actually
load-bearing — there is no audience who depends on `neo_qa4raster`'s
specific numerical behavior. Dropping the cross-reference is overdue;
this is the cleanup window.

## Success criteria

1. **Clean-machine build/test/lint.** `cargo test --workspace`,
   `cargo clippy --workspace --all-targets -- -D warnings`,
   `uv sync --extra dev`, and the full pytest suite all pass on a
   machine with no `D:/1_Sources/neo_qa4raster/` present and no
   `NEXT_Q4R_TEST_REF_INSTALL_PATH` set.

2. **No code-path coupling.** No `.py` / `.rs` file in this repo
   imports `neo_qa4raster` at runtime or build time, and none walks a
   filesystem path into the sibling. This includes (but is not
   limited to):
   - `crates/rust-core/tests/schema_smoke.rs` (filesystem walk to
     `../../../neo_qa4raster/src/neo_qa4raster/io/schema.py`)
   - `scripts/build_references.py` (imports
     `neo_qa4raster.indicators.*`)
   - `crates/rust-core/tests/generate_expected.py` (imports
     `neo_qa4raster.indicators.*`)
   - `crates/ref-tests/python/test_matching_equivalence.py` (imports
     `neo_qa4raster.adjustments.temporal_match._nearest_indices`)
   - `tools/convert/` (imports `neo_qa4raster.readers.registry`)
   - `tests/analysis_reader/test_reader.py`,
     `tests/analysis_reader/test_e2e.py`,
     `tests/analysis_reader/test_config.py` (legacy-config tests;
     these may keep *narrative* references to neo_qa4raster in
     docstrings but must not import it)
   - `crates/pyo3-bindings/tests/test_python_smoke.py` (asserts schema
     agreement with `neo_qa4raster`)

3. **Ref-tests compare against pytesmo (default) or per-metric
   simpler-Python reference (for documented divergences).** Each
   metric in the Rust kernel has a reference-of-record for testing:
   - Default: pytesmo's documented output on a documented input
     (run once at golden-generation time, committed as static golden
     values).
   - Documented divergences: a hand-written simpler-Python
     implementation living in `crates/ref-tests/references/` (or
     similar), encoding the metric as pytesmo + the documented
     adjustment (per the relevant ADR). The kernel is tested against
     this simpler-Python reference.
   - The first-pass audit must identify which metrics fall into each
     bucket. Already-known divergences from `neo_qa4raster`/pytesmo:
     theil-sen year axis (ADR 0012), bootstrap CI tuple shape
     (ADR 0013), and any others surfaced by reading `SPEC-rust-core.md`
     § Acceptance criteria and the per-metric notes in
     `crates/rust-core/src/metrics/`.

4. **Hand-written schema spec.** A fresh authoritative schema lives
   in this repo (suggested location: `crates/rust-core/src/schema.rs`
   if code-side, or `specs/SCHEMA.md` if doc-side — final location
   decided during planning). The Rust kernel and Python readers both
   consume it. The sibling filesystem walk in
   `crates/rust-core/tests/schema_smoke.rs` is deleted.

5. **`convert` vendors the reader plugins it actually uses.** Audit
   `tools/convert/` to identify which `neo_qa4raster.readers.*`
   plugins the repo's tests and examples exercise. Vendor only that
   subset into a new `next_qa4raster.readers` subpackage (or
   equivalent). Other formats are documented as out-of-scope gaps
   that still require a separate `neo_qa4raster` install — but the
   documented subset works on a clean machine.

6. **Documentation refresh.** AGENTS.md, all seven `specs/SPEC-*.md`
   files, and the relevant ADRs are updated. The "bug-for-bug ground
   truth" language is removed and replaced with "pytesmo-pinned;
   per-metric simpler-Python reference for documented divergences."
   A new ADR under `docs/decisions/` records this stance change
   itself (template at `docs/decisions/README.md`).

## Constraint

No semantic regression in metrics that pytesmo gets right. For
metrics where `neo_qa4raster` was right by coincidence but pytesmo is
wrong (or vice versa), the simpler-Python reference encodes the
correct behavior and an ADR explains why. No breaking change to the
public Python or Rust surface — this is a dependency-cleanup refactor,
not an API redesign.

## Out of scope

1. **Reimplementing the full `neo_qa4raster` reader-plugin registry.**
   Only the audited subset gets vendored. The rest stay documented as
   gaps.

2. **Migrating `neo_qa4raster` users.** Separate workstream. The
   legacy-config adapter already specified in
   `specs/SPEC-analysis-reader.md` (and `docs/decisions/0026`) covers
   the config-loading side. A future migration guide is its own
   deliverable.

3. **Updating `neo_qa4raster` itself.** It stays frozen as-is.

4. **Any change to metric *semantics* beyond "stop inheriting
   `neo_qa4raster` bugs."** If a metric's behavior changes during
   this work, it gets its own ADR and its own PR.

5. **PyPI trusted-publisher setup and the first tagged release.**
   Already tracked separately in `tasks/todo.md` (the manual config
   steps that gate v1 shippability).

## Sequencing note (non-binding)

The cleanup is naturally layered:

- **Layer 0 — schema spec.** Write the hand-written schema first
  (success criterion 4). Everything else depends on having an
  authoritative metric list inside the repo.
- **Layer 1 — ref-test reference implementations.** Write the
  per-metric simpler-Python references for documented divergences
  first (success criterion 3 second half), then update ref-tests to
  compare against pytesmo + the references instead of against
  `neo_qa4raster`. After this layer, `cargo test` and `pytest` work
  on a clean machine.
- **Layer 2 — `convert` reader vendoring.** Audit + vendor (success
  criterion 5). Independent of Layers 0–1.
- **Layer 3 — documentation refresh.** Update AGENTS.md, specs, ADRs
  (success criterion 6). Last because it describes the post-cleanup
  state and is easiest to write when that's known.
- **Layer 4 — verification.** Run the full clean-machine CI
  gauntlet from success criterion 1 and confirm everything is green.

This sequencing is a suggestion for `planning-and-task-breakdown`,
not a commitment; the planner may re-order if dependencies demand it.
