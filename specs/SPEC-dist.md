# Spec: dist

> Module id: `dist`
> Build order position: 7 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-rust-core.md`, `specs/SPEC-pyo3-bindings.md`,
> `specs/SPEC-convert.md`, `specs/SPEC-align.md`,
> `specs/SPEC-analysis-reader.md`, `specs/SPEC-ref-tests.md`
> Status: approved (open questions resolved: Q1=A trusted publishing from day one, Q2=A skip pre-commit in v1, Q3=A Python 3.11 matrix only)

## Objective

Define everything needed to install, build, test, and ship
`next_qa4raster`. Three concerns:

1. **Packaging.** The wheel that ships the compiled extension plus
   the Python package; the pyproject for `next_qa4raster`; the
   separate pyproject for `next_qa4raster_convert`; the maturin
   configuration that links them.
2. **CI.** GitHub Actions workflows that build the wheels and run
   `ref-tests` on every push and PR.
3. **Release.** Versioning, changelog, tag conventions.

`dist` is not a runtime module. It is the contract between the
project and the outside world — what a user does when they
`pip install`, what CI does when it runs a build, what the
maintainer does when they cut a release.

### Acceptance criteria

- `pip install next_qa4raster` from a published wheel succeeds on
  Windows (Python 3.11+, MSVC) and Linux (Python 3.11+, glibc)
  with no extra system dependencies beyond the bundled ones.
- `pip install next_qa4raster_convert` (separate package) succeeds
  on the same platforms.
- A single `make wheel` (or documented equivalent) builds both
  wheels from a clean checkout.
- CI runs on every push to `main` and every PR: builds the
  extension, runs `cargo test -p ref-tests`, runs `pytest` for
  every Python module, and fails if any of those fail.
- Versioning follows semver. Tags follow `vMAJOR.MINOR.PATCH`.
- Environment-variable contract is documented in one place
  (`dist/env.md` or equivalent) and every env var referenced in
  any spec is listed there.

### Out of scope (for this module)

- Runtime behavior. Every other module owns its own runtime.
- Documentation site / ReadTheDocs. v1 is "docs in the repo."
- Binary distribution via `conda` / `mamba` / homebrew. Wheels
  on PyPI are sufficient for v1.
- Container images / Dockerfiles. Future v2 if a user asks.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Build backend | `maturin` (latest stable) for the binding; `setuptools` or `hatchling` for the pure-Python packages | maturin is the standard for pyo3-bound wheels; hatchling is the modern standard for pure-Python. |
| Rust workspace | Single `Cargo.toml` at the repo root declaring `crates/rust-core`, `crates/pyo3-bindings`, `crates/ref-tests` as workspace members | Already implied by `SPEC-rust-core.md` and `SPEC-pyo3-bindings.md`. |
| Python packaging | Three `pyproject.toml` files: root (the `next_qa4raster` package), `tools/convert/` (the `next_qa4raster_convert` package), and one inside `crates/pyo3-bindings/` consumed by maturin | Matches the three-package layout the specs imply. |
| CI | GitHub Actions | Standard, free for public repos, runs Windows + Linux runners. |
| Lockfiles | `uv.lock` (Python) and `Cargo.lock` (Rust) both committed | Reproducible installs. |
| Lint / format | `ruff` (Python), `cargo clippy` + `cargo fmt` (Rust) | Already implied by other specs. |
| Pre-commit | Optional. `pre-commit` config with ruff + cargo fmt hooks. v1 may skip this. | Low priority. |

## Repository Layout (final)

```
next_qa4raster/
├── AGENTS.md
├── README.md                          ← user-facing overview (TBD post-spec)
├── LICENSE
├── pyproject.toml                     ← the `next_qa4raster` package
├── uv.lock
├── Cargo.toml                         ← workspace root, declares all Rust crates
├── Cargo.lock
├── rust-toolchain.toml                ← pinned Rust version (MSRV 1.91)
├── .python-version                    ← pinned Python 3.11
├── crates/
│   ├── rust-core/                     ← from SPEC-rust-core.md
│   ├── pyo3-bindings/                 ← from SPEC-pyo3-bindings.md
│   │   └── pyproject.toml             ← consumed by maturin
│   └── ref-tests/                     ← from SPEC-ref-tests.md
├── tools/
│   └── convert/                       ← from SPEC-convert.md
│       └── pyproject.toml             ← the `next_qa4raster_convert` package
├── src/
│   └── next_qa4raster/                ← Python package (from SPEC-analysis-reader.md)
│       ├── __init__.py
│       ├── __main__.py                # CLI entry
│       ├── _native/                   # the compiled extension (built by maturin)
│       ├── align/                     # from SPEC-align.md
│       ├── analysis/                  # from SPEC-analysis-reader.md
│       ├── config/                    # from SPEC-analysis-reader.md
│       └── pipeline/                  # from SPEC-analysis-reader.md
├── tests/
│   ├── align/                         # from SPEC-align.md
│   ├── analysis_reader/               # from SPEC-analysis-reader.md
│   └── ...                            # one folder per Python module
├── specs/                             ← all design specifications (current)
├── docs/
│   └── intent/                        ← confirmed intent (current)
└── .github/
    └── workflows/
        ├── ci.yml                     ← runs on every push and PR
        └── release.yml                ← builds + publishes wheels on tag
```

## Commands (the canonical contract)

Every command a user, maintainer, or CI runner needs.

### Local development

```bash
# One-time: install uv and rustup if not present
# https://docs.astral.sh/uv/ and https://rustup.rs/

# Sync Python deps (creates .venv automatically)
uv sync --extra dev

# Install the binding into the active venv (editable)
maturin develop -p crates/pyo3-bindings --release

# Install the convert tool
uv pip install -e tools/convert

# Run all Rust tests
cargo test --workspace

# Run all Python tests
pytest

# Lint
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --all --check
ruff check .
ruff format --check .
```

### Local build (wheels)

```bash
# Build the binding wheel (binary)
maturin build -p crates/pyo3-bindings --release --strip --out dist/

# Build the next_qa4raster source distribution (pure-Python wrapper)
uv build --out dist/

# Build the convert tool sdist + wheel
uv build tools/convert --out dist/

# Result: dist/
#   next_qa4raster_convert-0.1.0-py3-none-any.whl
#   next_qa4raster-0.1.0-py3-none-any.whl       (pure-Python wrapper)
#   next_qa4raster-0.1.0-cp311-cp311-win_amd64.whl   (binding)
#   next_qa4raster-0.1.0-cp311-cp311-manylinux_2_28_x86_64.whl
```

### Local install (testing a built wheel)

```bash
uv pip install dist/next_qa4raster-0.1.0-py3-none-any.whl
uv pip install dist/next_qa4raster-0.1.0-cp311-*.whl
uv pip install dist/next_qa4raster_convert-0.1.0-py3-none-any.whl
```

### Cutting a release

```bash
# Bump version in pyproject.toml + crates/pyo3-bindings/pyproject.toml
# Update CHANGELOG.md
# Commit, push, tag:
git tag v0.1.0
git push origin v0.1.0
# CI's release.yml picks up the tag, builds wheels for both
# platforms, publishes to PyPI.
```

## Environment Variables (the full contract)

Every `NEXT_Q4R_*` env var used anywhere in the codebase. This
table is the single source of truth — if any other spec references
an env var, it must appear here.

| Variable | Module | Default | Effect |
|---|---|---|---|
| `NEXT_Q4R_CHUNK_PIXELS` | rust-core | 256 | Override the sidecar chunk hint. Useful for debugging or for squeezing very large datasets through memory-constrained machines. |
| `NEXT_Q4R_LOG_LEVEL` | pyo3-bindings, analysis-reader | INFO | Standard Python log level name applied to the Rust `tracing` bridge and the Python logger. |
| `NEXT_Q4R_LOG_FORMAT` | pyo3-bindings | text | `text` or `json`. JSON is intended for production log aggregators. |
| `NEXT_Q4R_DATASET_CACHE` | analysis-reader | `<output>/datasets` | Where per-dataset zarr live (from `convert`). Defaults to a sibling directory of the run output. |
| `NEXT_Q4R_NO_RESUME` | rust-core | unset | If set, the streaming runner does not skip already-computed chunks. Currently a placeholder; full crash-resume is v2. |
| `NEXT_Q4R_TEST_REF_INSTALL_PATH` | test harness | unset | Opt-in gate for tests that compare against a *separately installed* copy of the deprecated `neo_qa4raster` (or of its reference-value package). The clean-machine gauntlet runs with it unset, per `docs/intent/deprecate-neo_qa4raster.md` § Success criteria 1; it exists so a developer who still has the sibling on disk has an explicit way to enable the sibling-comparison path. **No code reads it today** — the Phase 6 deprecation removed every such consumer, so the variable is documented-for-contract and is a candidate for removal in the next minor release. |

Each entry in the table must be cited from at least one spec
that uses the variable. Variables that are unused are removed in
the next minor release. Per `docs/intent/deprecate-neo_qa4raster.md`
§ Success criteria 1, no entry in this table may require
`neo_qa4raster` to be installed — the repo is the canonical,
pytesmo-pinned implementation and ref-tests compare against pytesmo
(default) or against per-metric simpler-Python reference
implementations (for documented divergences), per
[`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md).

## CI Workflows

### `ci.yml` (every push and PR)

Triggers:

- `push` to `main`
- `pull_request` to `main`

Jobs (matrix: `[windows-latest, ubuntu-latest]`):

1. **setup.** Install Rust (pinned via `rust-toolchain.toml`),
   Python (pinned via `.python-version`), uv. Cache cargo + uv
   caches keyed by hash of lockfiles.
2. **rust-build.** `cargo build --workspace --release`. Must pass.
3. **rust-test.** `cargo test --workspace`. Must pass. Includes
   `ref-tests`.
4. **maturin-develop.** `maturin develop -p crates/pyo3-bindings
   --release`. Must pass.
5. **python-test.** `pytest tests/`. Must pass.
6. **lint-rust.** `cargo clippy --workspace --all-targets --
   -D warnings` and `cargo fmt --all --check`. Must pass.
7. **lint-python.** `ruff check .` and `ruff format --check .`.
   Must pass.

All jobs run in parallel after `setup`. PR is mergeable only when
all jobs pass on at least one platform; release additionally
requires both platforms green.

CI does not require `neo_qa4raster` to be installed; per
[`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 1, the full pytest + cargo test suite runs on
a clean machine without the sibling. Per-metric correctness is
checked against pytesmo's documented output (default) or against
the per-metric simpler-Python reference implementations (for
documented divergences from pytesmo); the authoritative metric
inventory and per-metric reference targets live in
[`specs/SCHEMA.md`](SCHEMA.md) and the stance change is recorded
in
[`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md).

### `release.yml` (tag push)

Trigger: `push` of a tag matching `v*.*.*`.

Jobs:

1. **build-wheels-windows.** `maturin build` on `windows-latest`.
2. **build-wheels-linux.** `maturin build` on `ubuntu-latest`
   using the `manylinux` Docker image.
3. **build-source-distributions.** `uv build` for both
   `next_qa4raster` and `next_qa4raster_convert`.
4. **publish-pypi.** Uses `pypa/gh-action-pypi-publish` with a
   trusted-publisher OIDC token (no API tokens in CI). Uploads
   all artifacts.
5. **create-github-release.** Uses `softprops/action-gh-release`
   to create a GitHub Release from the tag, attaching the
   artifacts.

Trusted publishing is mandatory — no long-lived API tokens in
secrets.

## Versioning and Release

- **Semver.** `MAJOR.MINOR.PATCH`. Bump MAJOR for breaking
  changes to any spec'd public surface (Rust API, Python API,
  JSON config schema, zarr schema). Bump MINOR for new features
  that are backwards-compatible. Bump PATCH for backwards-
  compatible bug fixes.
- **Version source of truth.** The root `pyproject.toml` is the
  canonical version. `crates/pyo3-bindings/pyproject.toml`
  mirrors it. `Cargo.toml` workspace members do **not** need
  their own version — they all ship as one wheel.
- **Changelog.** `CHANGELOG.md` at the repo root. One section
  per release. Format: Keep A Changelog (https://keepachangelog.com).
- **Pre-release tags.** Allowed: `v0.1.0-alpha.1`,
  `v0.1.0-rc.1`. Wheels for pre-releases are published under
  the same PEP 440 rules but tagged as `pre-release` on the
  GitHub Release.

## Code Style (for dist-owned files only)

The CI workflows are YAML. Style conventions:

- One workflow per file. No "kitchen sink" workflows.
- Pin action versions by SHA, not tag (supply-chain hardening).
- Use `concurrency:` groups to cancel superseded runs.
- All job names are `snake_case`.
- Secrets are referenced by name, never inlined.

## Testing Strategy

`dist` itself is the CI configuration; it doesn't have its own
unit tests. The acceptance criteria above **are** the test suite.

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Build smoke | `maturin build` succeeds on both platforms | `ci.yml` build-wheels jobs | CI |
| Test smoke | `cargo test --workspace` + `pytest` pass on both platforms | `ci.yml` rust-test + python-test jobs | CI |
| Lint smoke | `clippy -D warnings` + `ruff check` clean on both platforms | `ci.yml` lint jobs | CI |
| Install smoke | `pip install dist/*.whl` succeeds in a clean venv and `python -m next_qa4raster --help` runs | `release.yml` post-build verify step | CI on tag |
| Release smoke | `twine check dist/*` clean and PyPI upload succeeds | `release.yml` publish-pypi job | CI on tag |

## Boundaries

### Always

- Wheels are published via trusted publishing (OIDC), never
  with API tokens.
- `Cargo.lock` and `uv.lock` are committed.
- The Rust toolchain is pinned via `rust-toolchain.toml`.
  Python is pinned via `.python-version`.
- CI runs on both Windows and Linux on every push and PR.
- Pre-release tags follow `vMAJOR.MINOR.PATCH-PRERELEASE`.
- The changelog is updated in the same PR as any version bump.

### Ask first

- Adding a new CI job. Every new job is a new maintenance cost.
- Changing the pinned toolchain versions. Discuss in the relevant
  spec first.
- Adding a new distribution channel (conda, homebrew, etc.).
- Changing the trusted-publishing setup.

### Never

- Commit API tokens or other secrets. Use OIDC.
- Publish a wheel from a non-CI source. All publishes go through
  the release workflow.
- Bump versions outside a release. The version in `pyproject.toml`
  matches the latest tag, not the next planned release.
- Skip CI on a "trivial" change. CI is the gate; the gate doesn't
  open for anyone.

## Success Criteria

The module is "done for v1" when:

1. `maturin build -p crates/pyo3-bindings --release` succeeds on
   Windows and Linux.
2. `uv build` succeeds for both `next_qa4raster` and
   `next_qa4raster_convert`.
3. A clean `pip install` of all three artifacts in a fresh venv
   succeeds and `python -m next_qa4raster --help` runs.
4. CI is green on the main branch with all jobs passing on both
   platforms.
5. A test tag (`v0.0.1-rc.1`) successfully publishes wheels to
   TestPyPI.
6. The environment-variable contract in this spec matches
   what's actually referenced in the other specs (verified by a
   `scripts/check_env_contract.py` script run in CI).

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **Trusted publishing at PyPI from day one.** `release.yml`
   uses `pypa/gh-action-pypi-publish` with a trusted-publisher
   OIDC token. No API tokens in CI secrets. The PyPI project
   is configured to accept OIDC from this GitHub repo as part
   of the v1 release preparation. This is the modern best
   practice; deferring it to v2 would mean rotating and
   retiring a long-lived secret later.

2. **Pre-commit hooks skipped in v1.** CI's lint jobs (clippy
   with `-D warnings`, ruff check, ruff format --check) catch
   everything a pre-commit hook would catch, and they run in
   CI rather than only on the developer's machine. A
   `.pre-commit-config.yaml` is added as a v2 follow-up if/when
   the team grows past one or two contributors and pre-commit
   starts paying for itself.

3. **Python matrix: 3.11 only in v1.** The CI matrix is
   `[windows-latest, ubuntu-latest]` × `[Python 3.11]`. 3.12
   is added in v2. This keeps CI fast and the failure surface
   narrow while v1 stabilises. The `abi3-py311` build in
   maturin means the wheel still installs on 3.12+ Python
   interpreters; only CI coverage is limited to 3.11.

## Open Questions

None at this revision. Future forks (legacy API-token
publishing, pre-commit config, multi-Python matrix) are v2+
considerations and should be proposed as new decisions, not
silently changed in place.

## Handoff

This is the last module spec. Downstream of `dist`:

- `specs/SPEC.md` is fully approved. Implementation can begin
  via `planning-and-task-breakdown`.
- Future v2 capabilities (new metrics, new CLI subcommands,
  GPU acceleration, conda packaging) get their own module
  specs added to `SPEC.md` first.

If the environment-variable contract changes, every spec that
references an env var must be re-reviewed.
