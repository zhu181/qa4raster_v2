# AGENTS.md

> Operating guide for AI agents (and humans) working in this repository.
> Read this before doing anything else. If something here contradicts a
> spec, the spec wins — but please flag the contradiction rather than
> silently picking one.

## What this project is

`next_qa4raster` is the third-generation soil-moisture cross-validation
library. It supersedes two prior Python implementations:

- `D:/1_Sources/local_qa4sm` — Dask-streaming pytesmo-based validator, writes netCDF.
- `D:/1_Sources/neo_qa4raster` — PyTorch-tensor rewrite, writes zarr, ships reader plugins and PyTorch↔NumPy ground-truth tests pinned to pytesmo.

The third generation pushes the metric kernel and zarr streaming loop
into Rust; Python keeps config, one-off dataset conversion, and
post-run analysis. The full intent is in
[`docs/intent/next-qa4raster.md`](docs/intent/next-qa4raster.md).

## Repository layout

```
next_qa4raster/
├── AGENTS.md                  ← you are here
├── README.md                  ← user-facing overview (TBD)
├── docs/
│   └── intent/
│       └── next-qa4raster.md   ← confirmed project intent (outcome / user / why / scope)
├── specs/                     ← all design specifications
│   ├── SPEC.md                ← capability map: 7 modules, dependencies, build order (APPROVED, v2)
│   ├── SPEC-rust-core.md      ← build order 2/7 — Rust metric kernel + streaming (APPROVED, OQ3 revised v2)
│   ├── SPEC-pyo3-bindings.md  ← build order 3/7 — Python FFI surface (APPROVED)
│   ├── SPEC-convert.md        ← build order 1/7 — per-dataset zarr converter (APPROVED)
│   ├── SPEC-align.md          ← build order 4/7 — pair-aligned zarr producer (APPROVED)
│   ├── SPEC-ref-tests.md      ← build order 5/7 — integration gate (APPROVED)
│   ├── SPEC-analysis-reader.md← build order 6/7 — user-facing Python surface (APPROVED)
│   └── SPEC-dist.md           ← build order 7/7 — packaging + CI + release (APPROVED)
└── tasks/                     ← (planned, populated after planning-and-task-breakdown)
```

The crate workspace (`crates/rust-core/`, `crates/pyo3-bindings/`)
does **not exist yet** — implementation begins only after the spec
phase is complete. If you find code under `crates/`, treat it as
fresh work and check it against the spec before merging.

## How to navigate the spec phase

1. **Start at `specs/SPEC.md`.** It is the capability map and the
   authoritative index of every spec in this initiative. Module ids
   are stable; do not rename them.
2. **Read each module's `SPEC-<module-id>.md` in build order**, not
   alphabetical order. The map's "Build order" section tells you
   which spec's contract is consumed by the next one.
3. **Cross-references between specs are relative paths**, e.g.
   `specs/SPEC-convert.md`. If a referenced spec does not exist yet,
   that's expected — it's awaiting its turn in build order. Do not
   invent its content; flag it as a missing dependency.

## Authoritative external reference

`D:/1_Sources/neo_qa4raster/` is the **bug-for-bug ground truth** for
metric semantics. The new lib's metric outputs must match its PyTorch
path on shared fixtures. The schema table lives at
`neo_qa4raster/src/neo_qa4raster/io/schema.py` (the `PAIRWISE_METRICS`,
`TCOL_METRICS`, `STABILITY_METRICS` dicts). Treat that file as a
pinned dependency; do not deviate from it without updating the spec
and writing a migration note.

`D:/1_Sources/local_qa4sm/` is the older netCDF-output predecessor.
Its output schema is intentionally not preserved — the new lib
outputs zarr for `qa4sm-reader`-compatible consumption.

## Rules agents must follow

These are derived from the spec phase boundaries. Violating any of
them is grounds to stop and ask the user.

### Always

- **Read the relevant spec before writing code.** No spec → no code.
  If a spec doesn't exist for what you're about to write, write the
  spec first (or stop and flag it).
- **Update the spec before changing the code.** If a decision changes
  during implementation, update the relevant `SPEC-<module-id>.md`
  first, then implement. The spec is a living document.
- **Reference specs in commit messages.** When a commit implements
  part of a spec, reference the spec section. Future agents reading
  `git log` should be able to find the design intent.
- **Pin to pytesmo semantics.** Metric values must match
  `neo_qa4raster`'s PyTorch path (which itself is pinned to pytesmo).
  Numerical tolerance: `1e-6` absolute or `1e-9` relative for
  floating-point metrics. Tolerance lives in
  `specs/SPEC-rust-core.md` § Acceptance criteria.

### Ask first

- **Adding a new dependency** (Cargo crate, pip package, system lib).
  Especially anything with `unsafe` story, large binary impact, or
  build-time cost.
- **Changing a `pub` Rust API or `pub` Python surface** documented in
  any spec. Every consumer downstream of that API will need to update.
- **Adding or removing a metric.** Must come with a matching entry in
  `neo_qa4raster/io/schema.py` if it's a "real" metric, or an
  explicit "Rust-only, not in pytesmo" tag if it isn't.
- **Bumping the Python ABI floor** (currently 3.11+ via `abi3-py311`).
- **Deviating from the three-layer architecture** in
  `docs/intent/next-qa4raster.md` (Python convert → Rust kernel →
  Python analysis).

### Never

- **Use `unsafe` in Rust library code.** No `unsafe` in `rust-core` or
  `pyo3-bindings` library paths. Tests may use `unsafe` for fixture
  setup if needed, with an inline justification.
- **Panic in library code.** Library code returns `Result<T, CoreError>`
  (Rust) or raises documented Python exceptions (binding). Tests may
  panic.
- **Read raw HDF5 / NetCDF / ISMN files from the Rust core or the
  Python binding.** That's `convert`'s job. The Rust core and
  binding consume zarr only.
- **Hand-edit zarr test fixtures.** Always regenerate via the
  fixture-build script for that module.
- **Hold the GIL during the Rust streaming compute loop.** The whole
  point of the Rust layer is parallel compute. Use
  `pyo3::Python::allow_threads` in the binding.
- **Import from one module across its dependency boundary.** The
  dependency graph in `specs/SPEC.md` is one-way; if you think you
  need to reverse an arrow, stop and write an ADR-style note in the
  relevant spec instead.

## Working on this repo — checklist for a new session

1. Read `AGENTS.md` (this file). Done.
2. Read `docs/intent/next-qa4raster.md`. Confirm the intent still
   matches the user's current goals — flag any drift.
3. Read `specs/SPEC.md` to see which specs exist and which are
   pending in build order.
4. Read the spec(s) relevant to the task at hand. Do not skip
   cross-references — they usually carry the load-bearing contract.
5. Confirm the task is on the "ask first" / "always" / "never"
   list. If it's on "ask first," ask before writing code.
6. Implement. Update the spec first if a design choice changes.
7. Reference the spec section in your commit message.

## Skill conventions for this project

When delegating work to subagents on this repo, the standard
chain is:

1. `interview-me` — when the ask is underspecified.
2. `spec-driven-development` — for any new capability or significant
   change. Start at `specs/SPEC.md` and confirm the module you're
   about to write a spec for is in the approved map.
3. `planning-and-task-breakdown` — after a spec is approved, to
   produce the task list under `tasks/`.
4. `incremental-implementation` — for the actual implementation work,
   one thin vertical slice per task.
5. `test-driven-development` — every metric, every schema entry, every
   public surface element gets a test before the implementation merges.

## What you don't need to do

- Don't write a README yet. The user-facing README will be written
  after the spec phase is complete and we know what the install /
  quick-start flow actually looks like.
- Don't create `crates/` directories until `SPEC-rust-core.md` is
  approved and the task breakdown exists. Premature scaffolding is
  misleading.
- Don't add CI configuration until `SPEC-dist.md` is approved.
- Don't move `docs/intent/next-qa4raster.md`. Its path is the
  canonical pointer referenced from this file.

## Toolchain layout (sandbox-aware)

The Rust toolchain is mirrored to a workspace-local path:

- `RUSTUP_HOME = <workspace>/.rustup-home`
- `CARGO_HOME  = <workspace>/.cargo-home`

These directories are git-ignored. They exist so that on machines
where the agent sandbox restricts subprocess exec from
`~/.cargo/bin`, cargo can still find rustc/rustfmt/clippy under
a workspace path. Setting both env vars is the durable fix.

CI and human terminal work both invoke the toolchain via the
mirrored path:

```bash
export RUSTUP_HOME="$(pwd)/.rustup-home"
export CARGO_HOME="$(pwd)/.cargo-home"
export PATH="$RUSTUP_HOME/toolchains/1.91-x86_64-pc-windows-msvc/bin:$PATH"
cargo build --workspace
cargo clippy --workspace --all-targets -- -D warnings
```

On Linux, the toolchain subdir is `1.91-x86_64-unknown-linux-gnu`
and the PATH export needs the matching suffix.

### `cargo fmt --check` on sandboxed agents

Some agent sandboxes block the `cargo fmt` subprocess chain
because cargo spawns a fresh `cargo metadata` for it. Workaround:
invoke `rustfmt --check` directly on each `.rs` file under
`crates/`. The CI workflow's `lint-rust` job does this.

### Verifying the toolchain is active

```bash
rustup show
# expects: 1.91-x86_64-pc-windows-msvc (active)
# active because: overridden by '.../rust-toolchain.toml'
```

If `rustup show` does not show the `1.91` toolchain, run
`rustup toolchain install 1.91 --profile minimal` once.

### Outbound HTTPS for `cargo fetch`

The default sandbox blocks cargo's schannel HTTPS client
(`SEC_E_NO_CREDENTIALS` when fetching `https://index.crates.io/config.json`)
even though raw TCP to crates.io is reachable. This means any task that
introduces a new Cargo dependency (`cargo fetch`, `cargo build` with deps,
`cargo add`) needs the elevated `sandbox_permissions: "danger-full-access"`
on the executing command — `workspace-write` is not enough because the
denial is on outbound credentials handle acquisition, not on file writes.

Once crates are downloaded into `CARGO_HOME/registry/cache/`, subsequent
builds work without elevation. CI runners don't hit this because they
have full network by default.

### `uv` cache and Python download paths

The default sandbox also blocks writes to `~/AppData/Local/uv/`
(which is `uv`'s default cache + Python install location). On a
sandboxed agent set:

```bash
export UV_CACHE_DIR="$(pwd)/.uv-cache"
export UV_PYTHON_DIR="$(pwd)/.uv-python"
uv sync --extra dev
```

Both `.uv-cache/` and `.uv-python/` are git-ignored. Human terminal
work that runs outside the sandbox can use the default paths and
will not need these env vars.
