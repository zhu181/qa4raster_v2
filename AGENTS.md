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
├── README.md                  ← user-facing overview (install / quick start / commands / architecture)
├── CHANGELOG.md               ← release notes (Keep A Changelog)
├── docs/
│   ├── STATUS.md              ← single-page snapshot of where v1 sits
│   ├── intent/
│   │   └── next-qa4raster.md  ← confirmed project intent (outcome / user / why / scope)
│   └── decisions/             ← ADR index (docs/decisions/README.md)
│       └── NNNN-<topic>.md    ← architecture decision records (see index)
├── specs/                     ← all design specifications
│   ├── SPEC.md                ← capability map: 8 modules, dependencies, build order (APPROVED, v3)
│   ├── SPEC-rust-core.md      ← build order 2/8 — Rust metric kernel + streaming (APPROVED, OQ3 revised v2; rev per ADR-0031)
│   ├── SPEC-pyo3-bindings.md  ← build order 3/8 — Python FFI surface (APPROVED)
│   ├── SPEC-convert.md        ← build order 1/8 — per-dataset zarr converter (APPROVED, rev I per ADR-0043/0044)
│   ├── SPEC-align.md          ← build order 4/8 — pair-aligned zarr producer (APPROVED, rev C per ADR-0036)
│   ├── SPEC-preprocess.md     ← build order 5/8 — optional CDF / anomaly transforms (APPROVED, rev C per ADR-0031)
│   ├── SPEC-ref-tests.md      ← build order 6/8 — integration gate (APPROVED)
│   ├── SPEC-analysis-reader.md← build order 7/8 — user-facing Python surface (APPROVED, rev per ADR-0031; sensor-level ISMN keys per ADR-0044)
│   └── SPEC-dist.md           ← build order 8/8 — packaging + CI + release (APPROVED)
└── tasks/                     ← (planned, populated after planning-and-task-breakdown)
```

The crate workspace (`crates/rust-core/`, `crates/pyo3-bindings/`,
`crates/ref-tests/`) **exists and is implemented**. All **58** tasks in
`tasks/todo.md` Phases 1–7 are `[DONE]`. The last two were filed by the
2026-09-25 records reconciliation and closed the same day: **Task 55**
wired the per-metric reference package
`crates/ref-tests/references/` into the dependency graph and CI (its 65
tests had been collected by nothing, and two were silently failing), and
**Task 56** settled ADR-0030's pytesmo premise. v1 is shippable pending
the manual PyPI trusted-publisher configuration + first tagged release.

> **In flight: `tasks/todo.md` § Phase 8 (Tasks 57–67, `[PENDING]`).**
> `align` rev C adds **spatial identity resolution** so a point
> reference (ISMN, N = 56 stations) can pair with a raster comparison
> (N = 1 608 531 M09 land pixels) by exact `land_pixel_id` match. All
> four `examples/from_F_DATA` validate presets fail today with
> `ValueError: Reference and comparison must share the same lat grid`;
> Phase 8 unblocks them. Read `specs/SPEC-align.md` rev C and
> `docs/decisions/0036-align-spatial-identity-resolution.md` before
> touching `src/next_qa4raster/align/`. The satellite × satellite path
> works and must stay **bit-identical** (Task 60 is the adversarial
> regression test that pins this).

See
[`docs/STATUS.md`](docs/STATUS.md) for the current state and
[`CHANGELOG.md`](CHANGELOG.md) for the release notes. Any new code
under `crates/` should still be checked against
`specs/SPEC-<module-id>.md` before merging.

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

`next_qa4raster` is the canonical, pytesmo-pinned implementation.
Per-metric correctness is tested against pytesmo's documented output
(default) or against committed per-metric simpler-Python reference
implementations (for documented divergences from pytesmo). See
[`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md)
for the full stance, [`specs/SCHEMA.md`](specs/SCHEMA.md) for the
authoritative metric inventory and per-metric reference targets, and
[`docs/intent/deprecate-neo_qa4raster.md`](docs/intent/deprecate-neo_qa4raster.md)
for the cleanup workstream that produced this stance change.

The per-metric simpler-Python references cover documented divergences
where pytesmo's behavior is wrong or doesn't match the field's
intent. The existing precedent is
[ADR-0014](docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md)
(tie-handling for Spearman, Kendall, MAD); other per-metric
divergences are noted in
[ADR-0012](docs/decisions/0012-handrolled-theil-sen-year-axis.md)
(Theil-Sen year axis) and
[ADR-0013](docs/decisions/0013-bootstrap-ci-tuple-shape.md) (bootstrap
CI tuple shape). The full per-metric classification audit **has landed**
(`docs/audits/per-metric-classification.md`, committed `e8d096e`, Task 20):
of the 19 metrics, 10 are `pytesmo` targets and 9 use a per-metric
simpler-Python reference (backed by 5 modules under
`crates/ref-tests/references/`). `specs/SCHEMA.md`'s Reference column has
no TBD cells. The tcol family's classification was re-examined on
2026-09-25 (Task 56) after ADR-0030's "pytesmo emits unscaled `err_std`"
premise turned out not to hold against pytesmo 0.18.1; the outcome was to
**keep** it as a per-metric ref, because the ref still supplies the
scalar `ref_ind = 0` projection that pytesmo's 3-vector output cannot.
ADR-0030's § Context was corrected rather than the classification.

The deprecated sibling `D:/1_Sources/neo_qa4raster/` is **no longer
ground truth** — it is a frozen reference implementation whose
metrics have implementation drift that this repo does not inherit.
Cross-references to its source code (e.g., the historical
`neo_qa4raster/src/neo_qa4raster/io/schema.py` schema dicts) are
historical record, not load-bearing contracts. ADR-0024 (the
verbatim-port rationale for matching) is superseded by ADR-0029; the
matching algorithm's per-metric simpler-Python reference is
`src/next_qa4raster/align/_nearest_indices.py`.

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
- **Pin to pytesmo semantics.** Metric values must match pytesmo's
  documented output (default) or the relevant per-metric simpler-
  Python reference implementation (for documented divergences from
  pytesmo). The per-metric reference classification is recorded in
  `specs/SCHEMA.md`; the tolerance pins live in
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

### Per-module skill cheat-sheet

The repo's work decomposes cleanly into these modules, each with
a stable skill profile. A new agent should pick the matching profile
before starting, not improvise:

| Module           | Primary skills                                                                                  | Notes |
|------------------|-------------------------------------------------------------------------------------------------|-------|
| spec authoring   | `interview-me` → `spec-driven-development` → `documentation-and-adrs`                           | Produces `SPEC-<module-id>.md`. Always update the `Status:` line and `Changelog` when a decision changes. |
| task breakdown   | `planning-and-task-breakdown`                                                                   | Produces `tasks/plan.md` and `tasks/todo.md`. Phases are checkpoints, not gatekeeping — a task is "ready" when its deps land. |
| implementation   | `incremental-implementation` + `test-driven-development` + `code-review-and-quality`             | One task per thin slice; TDD per public surface element. Re-read the spec before every commit. |
| ref-tests / pinning | `test-driven-development` + `constraint-driven-development` + `doubt-driven-development`   | This is where pytesmo semantics get locked in. When in doubt, cross-check `specs/SCHEMA.md` for the per-metric reference target (pytesmo default, or per-metric simpler-Python ref for documented divergences per ADR-0029). |
| packaging / CI   | `ci-cd-and-automation` + `shipping-and-launch`                                                  | Only relevant to Phase 5 (Tasks 18–19). Don't add CI configuration before `SPEC-dist.md` is approved. |
| doc refresh      | `documentation-and-adrs`                                                                       | When updating status or fixing stale references, also fix dependent specs (`SPEC-<module-id>.md`, README, CI). |

### Multi-agent collaboration protocol

This repo is worked on by **multiple agents in parallel** (human
session + delegated subagents on Phase 3+ modules). To avoid
stale state and conflicting edits, every agent follows:

1. **Read AGENTS.md first.** Then `docs/intent/next-qa4raster.md`,
   `specs/SPEC.md`, and the spec(s) for the module you'll touch.
   Do not skip cross-references.
2. **Refresh task status before starting work.** Update
   `tasks/todo.md` so the next human/agent reading it sees current
   state. Mark the task heading `[IN-PROGRESS]` and add a
   one-line "Owner: <agent-id / human>" tag.
3. **One task per thin slice.** Each delegated agent takes
   exactly one numbered task from `tasks/todo.md`. Do not split,
   merge, or skip tasks in flight — file a new task under
   `tasks/todo.md` if scope drifts.
4. **Commit messages must reference specs.** Per the "Always" rule
   above. Example footer: `Implements SPEC-rust-core § Public Rust API
   and SPEC-pyo3-bindings § Public Python Surface.`
5. **Update status before exiting.** Mark the task `[DONE]` in
   `tasks/todo.md`, flip the relevant acceptance-checkboxes to
   `[x]`, and update the corresponding spec's `Status:` line if a
   decision changed. Then commit. A pull-request or session-end
   summary should be one paragraph: what changed, what tests
   prove it, what's next.
6. **Use subagents for bounded, parallelisable work; workflow
   tools only for true fan-out** (e.g. cross-format compatibility
   audits over many fixtures). A 1–2-delegation job is fine in
   the foreground; fan out only when the work is genuinely
   independent.
7. **Shared workspace is the durable memory.** Every commit is a
   checkpoint. Every `tasks/todo.md` update is a checkpoint. Do
   not rely on chat history — the next agent starts cold and
   reads only what's in the working tree.
8. **Conflicts are resolved by the spec, not the latest commit.**
   If two agents disagree, the relevant `SPEC-<module-id>.md`
   wins; if the spec is silent, write an ADR-style note into
   the spec's Changelog and re-refer. Per AGENTS.md "Always":
   update the spec before changing the code.

## What you don't need to do

- Don't write a *new* user-facing README — one already exists at
  `README.md`. Refresh it (install / quick-start / commands /
  architecture) only when an actual change warrants it.
- Don't re-author the spec phase. All 8 specs are approved; new
  modules need a fresh `SPEC-<id>.md` + an entry in
  `specs/SPEC.md` capability map, not a re-debate of the existing
  ones.
- Don't move `docs/intent/next-qa4raster.md`. Its path is the
  canonical pointer referenced from this file.
- Don't bypass `docs/decisions/` when adding a new architectural
  choice. Every new load-bearing decision gets an ADR under
  `docs/decisions/NNNN-<topic>.md` (template at the bottom of
  `docs/decisions/README.md`); the relevant spec's Changelog
  gets a one-line back-reference.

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

## Agent skills

### Issue tracker

Issues and specs live as local markdown under
`.scratch/<feature-slug>/` — one file per ticket, numbered from `01`.
See `docs/agents/issue-tracker.md`.

**`specs/`, `docs/decisions/` and `tasks/todo.md` are not superseded by
this.** They stay where they are and remain canonical; 118 files reference
the spec registry by path and 48 reference `tasks/todo.md`. `.scratch/`
takes **new** work, plus the open items migrated out of the ledger into
`.scratch/open-work/issues/`. A ticket references its spec, it does not
restate or fork it. Don't relocate either tree.

### Triage labels

Five canonical roles — `needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, `wontfix` — recorded in each ticket's `Status:` line.
`needs-triage` is the one that binds to this file's **"Ask first"** list: a
ticket carrying an undischarged ask-first gate stays `needs-triage` until a
human approves the design. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context. Read the root `GLOSSARY.md` (not yet created; created
lazily by `/domain-modeling`) and the ADRs in **`docs/decisions/`** — 50
of them, indexed by `docs/decisions/README.md`. Until a glossary exists,
`specs/SCHEMA.md` is the authoritative metric inventory and `specs/SPEC.md`
is the capability map; use their exact vocabulary. See
`docs/agents/domain.md`.

**This file outranks any skill on the rules of this repo.** If a skill
proposes something the "Always / Ask first / Never" lists above forbid, the
rule wins and the conflict gets surfaced rather than silently resolved.
