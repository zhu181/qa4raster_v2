# Status — `next_qa4raster`

> Single-page snapshot of where the project sits at this commit.
> For task-level progress, see `tasks/todo.md`. For release
> notes, see `CHANGELOG.md`. For design rationale, see
> `docs/decisions/`.

**Snapshot:** v1 is ready to ship. All 19 implementation tasks
in `tasks/todo.md` are `[DONE]`. Test suites pass locally on
Windows; the Linux CI row is owned by the GitHub Actions
matrix. The release workflow (`.github/workflows/release.yml`)
is in place; the only manual owner-side step before the first
tag is the PyPI trusted-publisher configuration.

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

All seven modules in the capability map are implemented and
tested:

| Module          | Where                                       | Status |
|-----------------|---------------------------------------------|--------|
| `rust-core`     | `crates/rust-core/`                          | DONE   |
| `pyo3-bindings` | `crates/pyo3-bindings/`                      | DONE   |
| `convert`       | `tools/convert/`                             | DONE   |
| `align`         | `src/next_qa4raster/align/`                  | DONE   |
| `analysis-reader` | `src/next_qa4raster/` (analysis, config, pipeline) | DONE   |
| `ref-tests`     | `crates/ref-tests/` + `crates/ref-tests/python/` | DONE   |
| `dist`          | `.github/workflows/{ci,release}.yml`, `scripts/` | DONE   |

Each module's spec lives at `specs/SPEC-<id>.md`; each task
that implemented it is documented in `tasks/todo.md` with
acceptance criteria, verification steps, and implementation
notes.

## Test posture

| Suite                                                | Tests  | Note |
|------------------------------------------------------|--------|------|
| `cargo test -p rust-core`                            | ~9 smoke + property tests | Streaming RSS bounded on the standard fixture |
| `cargo test -p ref-tests`                            | 28     | One test per `PAIRWISE_METRICS` / `TCOL_METRICS` / `STABILITY_METRICS` entry + schema compat + fixture smoke |
| `pytest tests/`                                      | 130    | align + nearest_indices + analysis_reader + scripts |
| `pytest crates/pyo3-bindings/tests/`                 | 43     | One test per public surface element + concurrency smoke + error mapping |
| `pytest crates/ref-tests/python/`                    | 7 + 12 skips | Matching equivalence (vs `neo_qa4raster`) + schema compat + e2e pipeline; the 12 skips gate on `neo_qa4raster` being on `sys.path` |
| `pytest tests/analysis_reader/`                      | 29     | Config + deprecation adapter + ResultReader + CLI |
| `pytest tools/convert/tests/`                        | n/a in sandbox | Requires `neo_qa4raster` (CI-only) |
| `scripts/check_env_contract.py`                      | 5 tests | Enforces the env-var contract in `SPEC-dist.md` |

Local reproducer commands (Windows):

```bash
# Rust
cargo test --workspace --exclude pyo3-bindings  # 120 tests
cargo clippy --workspace --exclude pyo3-bindings -D warnings
cargo fmt --all --check

# Python
pytest tests/                                     # 130 tests
pytest crates/pyo3-bindings/tests/                # 43 tests
pytest crates/ref-tests/python/                   # 7 + 12 neo-only skips
pytest tests/analysis_reader/                     # 29 tests
pytest tests/scripts/                             # 5 tests

# Env-var contract
python scripts/check_env_contract.py
```

`pyo3-bindings` is excluded from the local `cargo test
--workspace` because the test binary loads the CPython runtime
DLL at start-up and fails with `STATUS_DLL_NOT_FOUND` when no
Python is on PATH. End-to-end coverage of the pyo3 surface
goes through `maturin-develop` + `python-test` in CI.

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

3. **`tools/convert` tests in CI only** — `tools/convert`
   depends on `neo_qa4raster` (the documented design intent),
   so its tests run in CI where `neo_qa4raster` is installed
   editable from `D:/1_Sources/neo_qa4raster/`. The local
   sandboxed-agent install path is gated on outbound network
   for the sibling path install; see AGENTS.md § "Outbound
   HTTPS for `cargo fetch`" (the same constraint applies to
   `pip install` of the sibling).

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
- **`pyo3-bindings` `cargo test --lib` is broken on Windows
  without Python on PATH** — handled by `maturin-develop` +
  `python-test` in CI. See `tasks/todo.md` Task 15 notes.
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