# Handoff: Phase 6b neo_qa4raster deprecation cleanup

> **Status:** Tasks 21–26, 28–29 complete (commits `28cd9bb`, `3d72b1b`,
> `08366a4`, `f54224e`, `0cd9629`, `325851e`). Local branch is
> **35 commits ahead of `origin/main`** as of this handoff.
> Remaining: Tasks 27 + 30. This doc captures what's done, what
> remains, and the exact commands to finish.

> Source of truth for the workstream:
> [`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
> (intent) and
> [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../decisions/0029-pytesmo-pinned-with-per-metric-references.md)
> (correctness stance). The per-metric audit at
> [`docs/audits/per-metric-classification.md`](../audits/per-metric-classification.md)
> is the authoritative classification table. Phase plan lives in
> [`tasks/plan.md`](../../tasks/plan.md) § Phase 6b and the task
> breakdown lives in
> [`tasks/todo.md`](../../tasks/todo.md) § Phase 6 (Tasks 20–35).

## What's done

### Task 21 — package skeleton (commit `28cd9bb`)

- 7 new files under `crates/ref-tests/references/`: `pyproject.toml`,
  `README.md`, `__init__.py`, 5 stub modules
  (`spearman_r.py`, `kendall_tau.py`, `mad.py`,
  `theil_sen_per_decade.py`, `tcol.py`), plus
  `tests/test_skeleton.py` (signature-pinning smoke tests).
- Per ADR-0029, the references package is the home for per-metric
  simpler-Python references. Layout is a flat Python package
  (`next_qa4raster_refs`) installed editable
  (`pip install -e crates/ref-tests/references`). Each module
  exposes a single `compute(...)` function with the same signature
  the Rust kernel calls; `__init__.py` re-exports them under the
  `<metric>_compute` naming convention.
- No `scipy` in production deps: the per-metric refs encode
  scipy-style semantics (Spearman/Kendall average ranks per
  ADR-0014; R-type-7 median for MAD; τ-b for Kendall) in plain
  NumPy so the ref itself is the contract, not a transitive dep.

### Tasks 22–24 — per-metric ref implementations (commits `3d72b1b`, `08366a4`, `f54224e`)

- **Task 22** (`3d72b1b`, ADR-0014): `spearman_r_compute`,
  `kendall_tau_compute`, `mad_compute`. Scipy-style average ranks
  for ties, Kendall τ-b (not O(N²) concordance), R-type-7
  median (not lower-middle) for MAD.
- **Task 23** (`08366a4`, ADR-0012): `theil_sen_per_decade_compute`.
  Hand-rolled Julian-year axis (`1970 + epoch_seconds /
  31_557_600`), median of pairwise slopes scaled by 10. No
  `chrono` / `time` dep.
- **Task 24** (`f54224e`, ADR-0030): `tcol_compute`. Returns the
  scalar `ref_ind=0` projection `(snr[0], err_std_scaled[0],
  beta[0])` — encodes the convention that the `err_std` output
  carries `err_std * beta`, matching the historical
  `neo_qa4raster` schema and `specs/SCHEMA.md`.
- Test suite under `crates/ref-tests/references/tests/`: **64
  tests pass, 1 skip**. The skip is
  `test_tcol.py::test_matches_pytesmo_scaling_convention`, gated
  by `pytest.importorskip("pytesmo.metrics")` (pytesmo is not
  installed in the dev venv yet — see "TODO(workspace-deps)"
  below; once pytesmo is added to `pyproject.toml` and `uv
  sync` is run, the test will execute and the suite is 65/65).

### Tasks 25–26 — build script rewrites (commit `0cd9629`)

- `scripts/build_references.py` and
  `crates/rust-core/tests/generate_expected.py` both rewritten
  to use `pytesmo` (default) plus `next_qa4raster_refs` (for the
  5 per-metric divergences) instead of
  `neo_qa4raster.indicators.*`.
- Dropped `import torch` round-trips; outputs are NumPy-native
  (numpy `.npy` for the build-refs script; plain JSON-serialisable
  floats for the rust-core golden script).
- **TODO(workspace-deps)**: `pytesmo` is not in any workspace
  `pyproject.toml`'s `[project].dependencies` list yet. The
  rewritten scripts will `ModuleNotFoundError` in a fresh venv
  until it is. Both scripts carry the comment block
  ``TODO(workspace-deps): ensure ``pytesmo`` is added to
  ``pyproject.toml``...`` documenting this. Adding pytesmo is
  part of the Task 27 pre-reqs (see below).

### Tasks 28–29 — matching-equivalence test rewrites (commit `325851e`)

- `tests/align/test_nearest_indices.py` and
  `crates/ref-tests/python/test_matching_equivalence.py` both
  rewritten to pin against **hand-traced expected values** for
  a battery of edge cases, not sibling cross-language comparison.
- Per ADR-0029, the matching algorithm's reference-of-record is
  now `src/next_qa4raster/align/_nearest_indices.py` itself —
  the per-metric simpler-Python reference pattern, applied to
  matching. ADR-0024's verbatim-port rationale is superseded (see
  ADR-0029 § "Decision").
- No `_HAS_NEO` sentinel; no `pytest.mark.skip` on the
  parametrized equivalence cases. Both files import the local
  port directly.
- **33 tests total** (Task 28: 18 — 8 contract + 10 parametrized;
  Task 29: 15 — 3 contract + 12 parametrized), all green.

## What remains

### Task 27 — regenerate committed golden values

**Goal:** Run the rewritten scripts to regenerate the committed
`.npy` and `.json` golden values against the new upstream
(pytesmo + per-metric refs). Commit the regenerated files.

**Pre-reqs before running:**

1. Add `pytesmo` to the workspace root `pyproject.toml`
   `[project].dependencies` list (and verify
   `crates/ref-tests/references/pyproject.toml` doesn't need it
   too — the references package only needs `numpy>=2.0` per its
   own `pyproject.toml`). Until this is done, the scripts will
   `ModuleNotFoundError`.
2. (Recommended) Pull the latest `main` on the dev box — this
   commit set is **35 commits ahead of `origin/main`** as of the
   handoff. Re-base or merge before pushing the regenerated
   files.

**Steps:**

1. Add `pytesmo` to the workspace `pyproject.toml`
   `[project].dependencies`:
   ```toml
   dependencies = [
       ...
       "pytesmo>=0.7",  # for golden-regen scripts + ref-tests default upstream
       ...
   ]
   ```
2. Run `uv sync --extra dev` to install pytesmo into the venv.
   Confirm with `python -c "import pytesmo.metrics"`.
3. Run the regen scripts:

   ```bash
   # Re-generate the committed .npy fixtures used by the Rust
   # ref-tests metric-equivalence harness.
   python scripts/build_references.py
   # (CLI flags default to:
   #   --fixture crates/ref-tests/fixtures/tiny_synthetic.zarr
   #   --output-dir crates/ref-tests/fixtures/expected
   #   --years-mode decoded
   #  --override any of the above as required.)

   # Re-generate the committed .json golden values used by
   # crates/rust-core/tests/ref_smoke.rs (the
   # pairwise_matches_neo_qa4raster_on_... / tcol_matches... /
   # stability_matches... tests).
   python crates/rust-core/tests/generate_expected.py
   ```
   *(The build_refs CLI is `--fixture <PATH>` /
   `--output-dir <PATH>` / `--years-mode decoded|indices`. The
   rust-core golden script has no CLI flags — it reads
   `crates/rust-core/tests/fixtures/{tiny,standard}/{ref,cmp,cmp_b}/`
   and writes to `crates/rust-core/tests/expected/`. Both
   scripts are import-error tolerant: the build_refs script
   fails fast if pytesmo isn't installed; the rust-core script
   likewise.)*

4. Diff the regenerated outputs vs. the committed versions.

   For the **`.npy` files** in
   `crates/ref-tests/fixtures/expected/`, expect **shape changes
   for the tcol outputs**:
   - `tcol_snr.npy`, `tcol_err_std.npy`, `tcol_beta.npy`: shape
     `(N, 3)` → `(N,)`.
   - The 13 pairwise `.npy` files (13 metrics × 1 scalar) keep
     shape `(N,)`.
   - `mse_decomposition.npy` keeps shape `(N, 4)` (the 4-tuple
     `(mse, mse_corr, mse_bias, mse_var)` per pixel — pytesmo's
     component order, per ADR-0033, which was discovered exactly here).
   - 3 stability `.npy` files keep shape `(N,)`.

   For the **`.json` files** in
   `crates/rust-core/tests/expected/`, expect the same shape
   change:
   - `standard_pairwise_ref_vs_cmp.json`: shape unchanged.
   - `standard_stability_ref_vs_cmp.json`: shape unchanged.
   - `standard_tcol_ref_cmp_cmp_b.json`: shape change per (pair,
     metric) from `[[v0..vN-1], [v0..vN-1], [v0..vN-1]]` (three
     length-N lists, one per dataset of the triple) to
     `[v0..vN-1]` (one length-N list, the scalar
     `ref_ind=0` projection per ADR-0030).
   - `tiny_pairwise_ref_vs_cmp.json`: shape unchanged.

5. Update `crates/rust-core/tests/ref_smoke.rs` to expect the
   new tcol shape. The current `tcol_matches_...` test reads 3
   per-dataset arrays per metric and indexes
   `p * out.n_tcol_per_pixel + d`; the new shape collapses the
   per-dataset dimension so the inner loop drops and the index
   simplifies to `p * out.n_tcol_per_pixel` (or similar — verify
   by reading `crates/rust-core/src/api.rs::RunSummary`'s
   `n_tcol_per_pixel` constant). The
   `split_top_level` / 3-sub-array walking logic in
   `ref_smoke.rs::tcol_matches_neo_qa4raster_on_standard_fixture`
   (lines ~280–335) becomes dead and should be replaced with a
   single `parse_flat_f64_array(&src[start..], key)` call (the
   same helper the pairwise block uses).

6. Update `crates/ref-tests/tests/metric_equivalence.rs` if its
   `tcol_*` blocks index with the old 3-dataset shape — check
   `crates/rust-core/src/api.rs::RunSummary`'s
   `tcol_snr[tcol_err_std|tcol_beta]` indexing convention and
   the corresponding test indexing. This was not touched by the
   Task 25–26 rewrites; the docstring on the regen scripts
   warns "downstream ref-tests that previously read column 0 of
   the full 3-vector now read the single scalar directly".

7. Commit the regenerated files + the `ref_smoke.rs` and
   `metric_equivalence.rs` updates in ONE commit:
   ```
   chore(ref-tests): regenerate golden values against pytesmo + per-metric refs (Task 27)

   - Regenerate crates/ref-tests/fixtures/expected/*.npy and
     crates/rust-core/tests/expected/*.json via the rewritten
     scripts/build_references.py and
     crates/rust-core/tests/generate_expected.py (ADR-0029,
     Tasks 25-26).
   - Update crates/rust-core/tests/ref_smoke.rs and
     crates/ref-tests/tests/metric_equivalence.rs for the new
     tcol shape: (N, 3) -> (N,) per ADR-0030.
   - Per-metric diff vs. historical goldens: see commit message
     body (one line per metric: expected drift, no drift, or
     unexpected drift -> ADR).
   ```

   Capture the per-metric drift summary in the commit body per
   `tasks/todo.md` Task 27 acceptance criteria.

### Task 30 — clean-machine verification

**Goal:** Confirm the cleanup's success criterion 1 (clean-machine
build + test + lint) actually holds on a machine that has never
heard of `D:/1_Sources/neo_qa4raster/`.

**Pre-reqs:** Task 27 must be complete (otherwise the
metric-equivalence tests pin against the old-shape goldens and
the tcol refactor in `ref_smoke.rs` mismatches).

**Steps:**

1. On a clean dev box (or fresh CI runner), with NO
   `D:/1_Sources/neo_qa4raster/` on disk and NO
   `NEXT_Q4R_TEST_REF_INSTALL_PATH` set:
   ```bash
   git pull origin main
   cd next_qa4raster
   uv sync --extra dev
   cargo build --workspace
   cargo clippy --workspace --all-targets -- -D warnings
   cargo test --workspace
   pytest
   ```
   **Known Windows carve-out — and its fix.** `cargo test
   --workspace` includes `pyo3-bindings`' lib tests, whose binary
   loads the Python runtime DLL at start-up. If no directory
   containing `python311.dll` is on `PATH` the loader fails with
   `STATUS_DLL_NOT_FOUND` (exit code `0xc0000135`), which is a
   pre-existing Task 15 observation, not a Phase 6b regression. The
   old workaround was `cargo test --workspace --exclude
   pyo3-bindings`; the better fix is to put the interpreter's own
   directory on `PATH`, which makes the whole workspace green:

   ```powershell
   $env:PATH = "<repo>/.uv-python/cpython-3.11.16-windows-x86_64-none;$env:PATH"
   cargo test --workspace
   ```

   On Linux this does not apply (the loader finds `libpython` via
   the `pyo3-build-config`-recorded rpath).

2. If any step fails, the documented failure modes are:
   - `uv sync` failure: a dep is missing from
     `pyproject.toml`. The rewritten `build_references.py` and
     `generate_expected.py` both depend on `pytesmo` (added in
     Task 27 step 1); `next_qa4raster_refs` (the per-metric
     refs package) must be installed editable via
     `pip install -e crates/ref-tests/references` (or the
     workspace `uv sync` must include it as a `[tool.uv.sources]`
     member — currently it does not).
   - `cargo test` failure: a ref-test is still pinned to a
     sibling path or to the old tcol shape (only if Task 27's
     `ref_smoke.rs` update didn't land cleanly).
   - `pytest` failure: a ref-test or analysis-reader test still
     imports `neo_qa4raster`. The matching tests
     (`test_nearest_indices.py`, `test_matching_equivalence.py`)
     were rewritten in Tasks 28–29 and should be clean; any
     remaining hit is an allow-listed one (see grep guard
     below).

3. **Grep guard** — should return only allow-listed hits
   (vendored-file provenance comments, friendly-error
   messages, legacy-config-adapter docstrings, the new
   docs/ADRs themselves):

   ```bash
   git grep -nE "neo_qa4raster" -- \
       'src/**' 'tests/**' 'crates/**' \
       'tools/convert/**' 'pyproject.toml' \
       ':!tests/analysis_reader/**' \
       ':!**/deprecations.py' \
       ':!docs/intent/deprecate-neo_qa4raster.md' \
       ':!docs/audits/per-metric-classification.md' \
       ':!docs/decisions/0029-*' \
       ':!docs/decisions/0030-*' \
       ':!crates/ref-tests/references/**' \
       ':!tools/convert/src/next_qa4raster_convert/readers/**' \
       ':!docs/cli-usage.md'
   ```

   Expected hits on a clean checkout:
   - `crates/rust-core/src/{dataset,metrics}/*.rs` docstrings —
     trace formulae to the historical `neo_qa4raster/io/schema.py`
     table per `crates/rust-core/src/dataset/schema.rs:1`; these
     are historical record per `AGENTS.md` § "Authoritative
     external reference" and **not** the same as a runtime
     import. If a future cleanup pass wants to, the docstrings
     can be retargeted at the local
     `crates/ref-tests/references/<metric>.py` modules per
     ADR-0029 — out of scope here.
   - `src/next_qa4raster/_native.pyi:47` — narrative reference
     to the historical schema source.
   - `src/next_qa4raster/align/{_nearest_indices.py,core.py,__init__.py}`
     — module docstrings noting the verbatim port from
     `neo_qa4raster.adjustments.temporal_match`. Per ADR-0029,
     the verbatim port *is* the per-metric ref; the docstring
     language is the historical artifact.
   - `crates/ref-tests/src/{lib.rs,tolerance.rs,fixtures.rs}` and
     `crates/ref-tests/tests/metric_equivalence.rs` —
     test names like `pearson_r_matches_neo_qa4raster()` are
     intentional naming (the test's pre-Phase-6b name) and the
     docstrings trace formulae to the historical sibling.
   - `crates/pyo3-bindings/src/{config.rs,lib.rs}` — config-
     adapter provenance, ADR-0012 cite.
   - `crates/rust-core/tests/{ref_smoke.rs,schema_smoke.rs}` —
     pre-existing test names that reference the historical
     sibling (Task 35 dropped the sibling filesystem walk from
     `schema_smoke.rs`, but the test function names retained
     their historical names).

4. Confirm **success criterion 2**: no `.py` or `.rs` file
   imports `neo_qa4raster` at runtime/build/test time. The
   tightest check:
   ```bash
   git grep -nE "^import neo_qa4raster|^from neo_qa4raster" -- \
       'src/**' 'tests/**' 'crates/**' 'tools/convert/**'
   ```
   On a clean checkout of the current branch this returns no
   matches — verified locally (2026-Q4) — confirming
   `docs/intent/deprecate-neo_qa4raster.md` § Success criteria
   2 holds for the import-surface criterion.

## Gauntlet results (2026-09-25)

Run on the Windows dev box, workspace-local toolchain
(`RUSTUP_HOME`/`CARGO_HOME` under the repo), `PYO3_PYTHON` pointed at
`.venv`, and `.uv-python/cpython-3.11.16-windows-x86_64-none` on
`PATH` (see the DLL carve-out note above).

| Step | Result |
|---|---|
| `uv run maturin develop` | exit 0 — `_native` rebuilt |
| `cargo build --workspace` | exit 0 |
| `cargo clippy --workspace --all-targets -- -D warnings` | exit 0, no warnings |
| `cargo test --workspace` | **all suites green**, 0 failed |
| `rustfmt --check --edition 2021` (changed files) | exit 0 |
| `uv run --no-sync pytest` (configured `testpaths`) | **316 passed** |
| `uv run pytest tests/` (CI step 1) | 249 passed |
| `uv run pytest crates/pyo3-bindings/tests/` (CI step 2) | 43 passed |
| `uv run pytest crates/ref-tests/python/` (CI step 3) | 24 passed |
| `tools/convert` e2e (`convert --config examples/synthetic.json`) | exit 0; content-idempotent |
| `git grep -nE "^import neo_qa4raster \| ^from neo_qa4raster"` | **no matches** ✅ |
| `uv run --directory tools/convert pytest tests/` | **79 passed, 0 xfailed** (after Tasks 50–54) |
| `uv run ruff check src tools` / `ruff format --check src tools` | **exit 0** (after Task 51) |

The last two rows were not green in the gauntlet's first pass: the
convert suite was 73 passed / 2 failed and ruff reported 30 errors plus
19 unformatted files. Both were closed by Tasks 50–51 on the same day;
see § Known failures not fixed here for what they were and what the
verification turned up.

Rust totals: `pyo3-bindings` 42 lib; `ref-tests` 9 lib + 1 + 19 + 3;
`rust-core` 55 lib + 6 + 3 + 7 + 1 + 6 + 4 + 14 + 3 + 6 test binaries.

`tools/convert` e2e detail: the run writes
`target/convert-smoke/syn.zarr` (10 timesteps × 5 pixels, sparse
form, `.q4r/` sidecars) on both invocations. Re-running produces a
byte-identical tree for 15 of 16 files; the one difference is
`.q4r/source.json`, which carries a `converted_at` provenance
timestamp by design. `tools/convert/tests/idempotency.py` covers the
mtime-gated no-rewrite path with a real CSV source and passes.

### Defects fixed to get here

1. `crates/rust-core/tests/schema_smoke.rs` did not compile at all
   (E0284 + E0308), which blocked `cargo test -p rust-core`
   wholesale. Task 35.
2. The tcol golden consumers still asserted the pre-Task-27 `(N, 3)`
   golden shape in three places (`ref_smoke.rs`,
   `metric_equivalence.rs`, `crates/ref-tests/python/test_pipeline_e2e.py`).
   Task 46.
3. `mse_decomposition`'s component order did not match pytesmo's
   documented `(mse, mse_corr, mse_bias, mse_var)`. Task 47 →
   ADR-0033.
4. `[tool.pytest.ini_options] pythonpath` read `["src", "tests"]`,
   which put `<root>/tests` on the path rather than `<root>`, so
   `from tests.<subpkg> import ...` failed at collection unless the
   suite was invoked as `python -m pytest`. CI's own `uv run pytest
   tests/` was therefore red. Now `["src", "."]`. Task 49.
5. `NEXT_Q4R_TEST_REF_INSTALL_PATH` was asserted by
   `tests/scripts/test_check_env_contract.py` but missing from the
   SPEC-dist table. Task 49.

### Known failures not fixed here

All three of the convert-suite / lint items below were closed by
Tasks 50–51 on 2026-09-25; the entries are kept for the record of what
the gauntlet run found.

- `tools/convert/tests/{test_fy3_compositing.py,
  test_nsmc_regrid.py}` fail under CI's invocation
  (`uv run --directory tools/convert pytest tests/`) because they
  build the example path as `Path("tools/convert/examples/<x>.json")`,
  which only resolves when the CWD is the repo root. The files do
  exist. Owned by the in-flight convert/regrid workstream; see
  `tasks/todo.md` Task 50. **Fixed** — both now resolve relative to
  the test file; `TestTemporalComposite`'s four
  `Path("target/test-output/tmp")` sites were the same class of bug
  and now use the `tmp_path` fixture. Suite: 73 passed / 2 failed →
  **77 passed / 1 xfailed**.
- `ruff check src tools` reports 30 errors and `ruff format --check`
  wants 19 files reformatted — all under `tools/`, i.e. the same
  in-flight workstream. `src/` is clean. See `tasks/todo.md`
  Task 51. **Fixed** — both gates exit 0; the three
  non-mechanical findings there (`F821`, `B023`, `F841`) have their
  own entries below.
- Task 51's verification of the FY-3 `geotiff_strip` regrid path
  (which had no coverage) found three further defects in that
  workstream's code. All three were fixed in the same session, with the
  user's approval, as `tasks/todo.md` Tasks 52–54:
  `_read_regrid` passed `DatetimeIndex.asi8` as nanoseconds although
  pandas 3 indexes are `datetime64[us]`, so every FY-3 composite was
  NaN; its native-read fallback re-entered `read()`'s dispatch and
  recursed until `RecursionError`; and `pandas` is imported by three
  vendored readers but was not declared in
  `tools/convert/pyproject.toml`. The timestamp fix introduced
  `next_qa4raster_convert/timeaxis.py` as the single home of the
  epoch-ns / naive-read-as-UTC convention, and
  `SPEC-convert.md` rev E records it.
- `tools/convert` cannot be `uv sync`-ed under the agent sandbox:
  setuptools' editable build removes its own tmp dir and the sandbox
  denies the `chmod`/`rmtree` (`PermissionError: [WinError 5]`).
  Worked around by installing the one missing runtime dep
  (`scipy`) with `uv pip install --python tools/convert/.venv`, which
  needs no local build; the tests import the package from `src/` via
  their own `pythonpath` setting. On an unsandboxed runner the plain
  `uv sync` works.

## Rollback plan

If Phase 6b needs to be reverted (e.g., Task 27 regen produces
values the Rust kernel can't agree with), the commits are
independent enough to revert individually:

- `28cd9bb` (skeleton) → `3d72b1b` (spearman/kendall/mad) →
  `08366a4` (theil-sen) → `f54224e` (tcol): independent; revert
  each ref separately.
- `0cd9629` (build scripts) → `325851e` (matching tests):
  independent of the per-metric refs.

Reverted state still has the pre-Phase-6b sibling-coupling —
the `neo_qa4raster` imports come back, the ref-tests pin against
the deprecated sibling again. The git log will show a clean
5-commit (or 6-commit) revert; no data loss.

## Push to origin/main

After Task 27 + Task 30 land clean, push the 35-commit set to
`origin/main`:

```bash
git push origin main
```

(Force-push is **not** required; the 35 commits are
linear-local and should fast-forward `origin/main` cleanly.
Verify with `git log origin/main..main --oneline` before
pushing.)

## Open follow-ups

- `specs/SCHEMA.md` Notes-column update for `snr` / `err_std` /
  `beta` to cite ADR-0030 (e.g., "Error standard deviation per
  dataset, emitted as `err_std * beta` per ADR-0030"). ~3 line
  edits, no behavior change. Per ADR-0030 § Consequences, this
  is an out-of-scope doc-refresh task; flagging here for the
  next agent picking up Phase 7 docs work.
- Workspace-root `pyproject.toml`
  `[tool.pytest.ini_options]` may need
  `crates/ref-tests/references/tests/` added to `testpaths`
  (currently relies on the editable install of
  `next_qa4raster_refs` landing in `sys.path` plus pytest's
  rootdir discovery; works locally but a fresh CI runner with
  a stricter `testpaths` would need the explicit entry).
- `crates/ref-tests/references/pyproject.toml` could add a
  `[project.optional-dependencies].dev` extra for `pytest`
  (currently it has none; tests run via the workspace root's
  `pytest` invocation).
- `tools/convert/tests/` should be confirmed to pass on a clean
  machine (already uses vendored `SyntheticReader` /
  `CsvStations` from commit `6f32338`; should be fine per the
  Phase 6c clean-machine verification Task 34, which is on its
  own track).
- `crates/ref-tests/tests/metric_equivalence.rs` test names
  (`*_matches_neo_qa4raster`) could be renamed to
  `*_matches_pytesmo_or_per_metric_ref` per ADR-0029 — purely
  cosmetic, out of scope.

## Phase 6 status (whole phase)

- **Phase 6a** (audit): Task 20 — **DONE** (commit `e8d096e`)
- **Phase 6b** (per-metric refs): Tasks 21–26, 28–29 — **DONE**;
  Tasks 27, 30 — **TODO** (this handoff)
- **Phase 6c** (convert vendoring): Tasks 31–34 — **DONE**
  (commits `6f32338`, `61bc143`)
- **Phase 6d** (schema smoke rewrite): Task 35 — **DONE**
  (commit `1d7ba92`)
- **Documentation refresh:** AGENTS.md + all 8 specs +
  ADR-0024 status flip — **DONE** (commits `591f9b4`, `f14332b`,
  `f2bcae8`)
- **ADR-0030** (tcol scaling): **DONE** (commit `0452673`)
- **Phase 6 plan:** `tasks/plan.md` Phase 6 + `tasks/todo.md`
  Tasks 20–35 — **DONE** (commit `427d6a4`)

Phase 6 is complete except for Task 27 (golden regen) + Task 30
(clean-machine verification). After those two land and push to
`origin/main`, the cleanup is finished.