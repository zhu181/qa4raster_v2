# Status — `next_qa4raster`

> Single-page snapshot of where the project sits at this commit.
> For task-level progress, see `tasks/todo.md`. For release
> notes, see `CHANGELOG.md`. For design rationale, see
> `docs/decisions/`.

**Snapshot:** v1 is ready to ship, with two open records items. All
**56** implementation tasks in `tasks/todo.md` are `[DONE]`; **Tasks 55
and 56 are `[PENDING]`**, both filed 2026-09-25 by the Phase 6 records
reconciliation (see § Open records items below). Test suites pass locally
on Windows; the Linux CI row is owned by the GitHub Actions matrix. The
release workflow (`.github/workflows/release.yml`) is in place; the only
manual owner-side step before the first tag is the PyPI
trusted-publisher configuration.

**Read this before trusting any test count below:** the per-metric
reference package `crates/ref-tests/references/` (import name
`next_qa4raster_refs`) is **not declared in the project's dependency
graph, and its 65 tests are collected by nothing** — not by
`[tool.pytest.ini_options] testpaths`, not by any CI step. Two of those
tests were in fact *failing* until 2026-09-25 (they had been broken since
they were written). Task 55 tracks the fix. Every count in the table
below excludes them, and that exclusion is the point.

**Next concrete action** (owner): configure the PyPI trusted
publisher for this repo + the `release.yml` workflow + the
`publish-pypi` environment (see
`SPEC-dist.md` § "Versioning and Release" + Task 19
Implementation Notes), then push `v0.0.1-rc.1` as a test
tag.

---

## What this is

`next_qa4raster` is the third-generation soil-moisture
cross-validation library. It supersedes two prior Python
implementations (`local_qa4sm`, `neo_qa4raster`); the third
generation moves the metric kernel + zarr streaming loop into
Rust and keeps config, format conversion, and post-run
analysis in Python. The full intent is in
[`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md);
the architectural decisions are in
[`docs/decisions/`](decisions/README.md); the contracts are in
[`specs/SPEC.md`](../specs/SPEC.md).

## What ships in v1

All **eight** modules in the capability map are implemented and
tested (`preprocess` was added as build order 5/8 by
[ADR-0031](decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md);
the capability map grew from 7 to 8 modules):

| Module          | Where                                       | Status |
|-----------------|---------------------------------------------|--------|
| `rust-core`     | `crates/rust-core/`                          | DONE   |
| `pyo3-bindings` | `crates/pyo3-bindings/`                      | DONE   |
| `convert`       | `tools/convert/`                             | DONE   |
| `align`         | `src/next_qa4raster/align/`                  | DONE   |
| `preprocess`    | `src/next_qa4raster/preprocess/`             | DONE   |
| `analysis-reader` | `src/next_qa4raster/` (analysis, config, pipeline) | DONE   |
| `ref-tests`     | `crates/ref-tests/` + `crates/ref-tests/python/` | DONE   |
| `dist`          | `.github/workflows/{ci,release}.yml`, `scripts/` | DONE   |

Each module's spec lives at `specs/SPEC-<id>.md`; each task
that implemented it is documented in `tasks/todo.md` with
acceptance criteria, verification steps, and implementation
notes.

## Test posture

Counts measured 2026-09-25 on Windows against the then-current tree.
Note that `pytest tests/` **includes** `tests/analysis_reader/` and
`tests/scripts/`, so those rows are subsets, not additions.

| Suite                                                | Tests  | Note |
|------------------------------------------------------|--------|------|
| `cargo test -p rust-core`                            | ~9 smoke + property tests | Streaming RSS bounded on the standard fixture (not re-measured 2026-09-25) |
| `cargo test -p ref-tests`                            | 32     | 9 schema/streaming + 1 fixture smoke + 3 cross-format + 19 `metric_equivalence` (one per `PAIRWISE_METRICS` / `TCOL_METRICS` / `STABILITY_METRICS` entry) |
| `pytest tests/`                                      | 249    | align + nearest_indices + analysis_reader + scripts + preprocess (was listed as 130) |
| `pytest crates/pyo3-bindings/tests/`                 | 43     | One test per public surface element + concurrency smoke + error mapping |
| `pytest crates/ref-tests/python/`                    | 24, 0 skips | Matching equivalence + schema compat + sparse e2e + pipeline e2e. **No skips**: the 12 `neo_qa4raster`-gated skips are gone (Tasks 28/29 dropped the gates) — the old "7 + 12 skips" row was stale |
| `pytest tests/analysis_reader/`                      | 122    | Config + deprecation adapter + ResultReader + CLI + ISMN aggregates (subset of the 249 above; was listed as 29) |
| `pytest tests/scripts/`                              | 5      | Subset of the 249 above |
| `pytest tools/convert/tests/`                        | 88     | Runs locally: `uv run --directory tools/convert --no-sync pytest tests/`. No longer "CI-only" — the readers are vendored (ADRs 0034) so no `neo_qa4raster` is needed |
| `pytest crates/ref-tests/references/tests/`          | 65     | **Collected by nothing** — absent from `testpaths` and from every CI step, and `next_qa4raster_refs` is not in `uv.lock`. See Task 55. Run it explicitly to see them |
| `scripts/check_env_contract.py`                      | 5 tests | Enforces the env-var contract in `SPEC-dist.md` |
| **`uv run pytest` (root, `testpaths`)**              | **316** | 249 + 43 + 24. This is what CI's three pytest steps sum to |

Local reproducer commands (Windows):

```bash
# Rust
cargo test --workspace --exclude pyo3-bindings
cargo clippy --workspace --exclude pyo3-bindings -D warnings
cargo fmt --all --check

# Python
uv run pytest                                     # 316 tests (CI's set)
uv run pytest tests/                              # 249 tests
uv run pytest crates/pyo3-bindings/tests/         # 43 tests
uv run pytest crates/ref-tests/python/            # 24 tests, no skips
uv run pytest tests/analysis_reader/              # 122 tests
uv run pytest tests/scripts/                      # 5 tests

# Not wired into any of the above (Task 55)
uv run pytest crates/ref-tests/references/tests/  # 65 tests
uv run --directory tools/convert --no-sync pytest tests/   # 88 tests

# Env-var contract
python scripts/check_env_contract.py
```

`cargo test --workspace` runs `pyo3-bindings` too. On Windows the
lib test binary loads the CPython runtime DLL at start-up and
fails with `STATUS_DLL_NOT_FOUND` unless a directory containing
`python311.dll` is on `PATH`; put the workspace interpreter's own
directory there (e.g.
`<repo>/.uv-python/cpython-3.11.16-windows-x86_64-none`) and the
whole workspace goes green. CI also covers the pyo3 surface
end-to-end via `maturin-develop` + `python-test`.

## What's pending (manual, owner-side)

These three items are not in `cargo test` / `pytest`; they
require a human with credentials:

1. **PyPI trusted-publisher configuration** — one-time setup
   in the PyPI web UI: configure the `next_qa4raster` project
   to accept OIDC tokens from this GitHub repo + the
   `release.yml` workflow + the `publish-pypi` environment.
   See `SPEC-dist.md` § "Versioning and Release" and Task 19
   Implementation Notes. **Failure mode is loud** — the
   `pypa/gh-action-pypi-publish` action raises
   `EnvironmentProtectionRule`-style errors when OIDC isn't
   configured. Per
   [ADR-0007](decisions/0007-trusted-publishing-from-day-one.md).

2. **First tagged release `v0.0.1-rc.1`** — once the trusted
   publisher is configured, push a test tag to verify the
   wheel build + TestPyPI upload + install-smoke step all
   pass end-to-end.

3. **`tools/convert` no longer needs the sibling** — its readers
   are vendored under
   `tools/convert/src/next_qa4raster_convert/readers/`
   (`synthetic`, `csv_stations`, plus `geo_raster_file` and
   `ismn_stm` per [ADR-0034](decisions/0034-vendoring-geo-raster-and-ismn-readers.md)),
   and `registry.py` raises a friendly error naming
   `docs/intent/deprecate-neo_qa4raster.md` for any reader that
   was *not* vendored. The end-to-end convert run succeeds with
   no `neo_qa4raster` installed, and all 88 tests in that suite
   pass locally. (The two CWD-relative example-path failures once
   recorded here were fixed by `tasks/todo.md` Task 50.)

## Open records items

Two items were filed on 2026-09-25 by the Phase 6 records
reconciliation. Neither blocks the release; both are recorded in
`tasks/todo.md`.

1. **Task 55 — wire `crates/ref-tests/references/` into the build and
   CI.** The `next_qa4raster_refs` package is a real, installable
   package, but it is absent from `uv.lock` and from any
   workspace/path-source declaration, and its 65 tests are in no
   `testpaths` and no CI step. On a clean machine nothing installs it,
   so the suite and both reference-generation scripts
   (`scripts/build_references.py`, `crates/rust-core/tests/generate_expected.py`)
   can only run where a stray unmanaged copy happens to exist. Fixing it
   declares a dependency, which is AGENTS.md "Ask first".
2. **Task 56 — ADR-0030's pytesmo premise.** [ADR-0030](decisions/0030-tcol-err-std-beta-scaling.md)
   justifies the tcol per-metric reference on the grounds that pytesmo
   emits *unscaled* `err_std`. Against the pinned pytesmo 0.18.1 that is
   not true — `pytesmo.metrics.tcol.tcol_metrics` ends in
   `return snr, np.sqrt(err_var) * beta, beta`, i.e. it emits the
   *scaled* value. Because `beta[ref_ind] == 1.0`, the distinction is
   unobservable at `ref_ind = 0`, which is the only index the ref
   returns; what the ref really pins is the scalar projection, not the
   scaling. Whether the tcol rows stay "per-metric ref + ADR-0030" or
   become plain `pytesmo` targets is an open decision. See the § Caveat
   now carried in ADR-0030.

## Known limitations

These are documented inline in the relevant spec + ADR; they
are *not* bugs but design decisions worth being aware of:

- **Per-metric cross-language tolerances for Spearman,
  Kendall, MAD** — Rust matches `pytesmo` (the ground truth),
  not `neo_qa4raster` (which has known tie-handling drift).
  See [ADR-0014](decisions/0014-tie-handling-rust-averages-pytorch-does-not.md)
  and `crates/ref-tests/src/tolerance.rs`.
- **`align` does not harmonize units / fill values /
  coordinate transforms** — that's `convert`'s job or a
  future `harmonize` module. See `SPEC-align.md` § "Resolved
  Decisions #3".
- **Stability CIs are not emitted in v1** — see
  [ADR-0013](decisions/0013-bootstrap-ci-tuple-shape.md) and
  `SPEC-rust-core.md` § "Resolved Decisions #6".
- **`pyo3-bindings` `cargo test --lib` needs the Python runtime
  DLL on `PATH` on Windows** — resolved by adding the workspace
  interpreter's directory to `PATH`; CI also covers the surface
  via `maturin-develop` + `python-test`. See `tasks/todo.md`
  Task 15 notes.
- **Real-data SMAP×ISMN fixtures are deferred** — the
  committed ref-tests fixture is a synthetic stand-in
  (`tiny_synthetic.zarr`, `convert_synthetic.zarr`). See
  `tasks/todo.md` Task 14 / 15 Implementation Notes.

## Pointers into the rest of the docs

- **"Why is this project shaped this way?"** —
  [`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md)
  + [`docs/decisions/README.md`](decisions/README.md) (the
  index reads in order 0001 → 0010 for the load-bearing
  decisions).
- **"What does each module do?"** —
  [`specs/SPEC.md`](../specs/SPEC.md) (capability map) +
  `specs/SPEC-<module-id>.md` (per-module contracts).
- **"What's been done?"** — [`tasks/todo.md`](../tasks/todo.md)
  + [`tasks/plan.md`](../tasks/plan.md).
- **"What's in this version?"** — [`CHANGELOG.md`](../CHANGELOG.md).
- **"How do I run it?"** — [`README.md`](../README.md) (the
  install + quick-start) + [`examples/README.md`](../examples/README.md)
  (five ready-to-edit validate configs).
- **"How do agents work in this repo?"** —
  [`AGENTS.md`](../AGENTS.md) (the operating guide).

## Multi-agent collaboration

This repo is worked on by multiple agents in parallel (human
session + delegated subagents on Phase 3+ modules). Per
`AGENTS.md` § "Multi-agent collaboration protocol", every
agent follows the same hand-off contract. The current
status board is `tasks/todo.md`; every task heading carries
`[DONE]` / `[IN-PROGRESS]` / `[ ]` and a one-line owner tag.