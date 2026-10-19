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
├── pyproject.toml             ← the `next_qa4raster` distribution (Python 3.11+, abi3-py311)
├── docs/
│   ├── STATUS.md              ← single-page snapshot of where v1 sits
│   ├── agents/                ← per-repo config for the engineering skills
│   │   ├── issue-tracker.md   ← issues live in .scratch/<feature-slug>/
│   │   ├── triage-labels.md   ← the five canonical roles → Status: strings
│   │   └── domain.md          ← glossary + ADR consumption rules
│   ├── intent/                ← 8 confirmed intents: the project, archive, analysis,
│   │                           ←   figures, QA stores, deprecation, workflow, campaign
│   ├── decisions/             ← ADR index (docs/decisions/README.md) — 49 records, 0001–0050
│   │   └── NNNN-<topic>.md
│   ├── audits/                ← per-metric classification, SMAP L3 layer catalog
│   └── handoff/ results/ ideas/
├── specs/                     ← all design specifications
│   ├── SPEC.md                ← capability map (APPROVED, v3): 8 in-repo modules + 1 external
│   ├── SPEC-rust-core.md      ← Rust metric kernel + streaming (APPROVED; rev per ADR-0031, decision #12 per ADR-0046)
│   ├── SPEC-pyo3-bindings.md  ← Python FFI surface (APPROVED)
│   ├── SPEC-convert.md        ← per-dataset zarr converter (APPROVED, exercised end to end, **rev V**: T archive reader, U dtype + flag contract, V grid selection by description)
│   ├── SPEC-align.md          ← pair-aligned zarr producer (APPROVED, rev C per ADR-0036)
│   ├── SPEC-preprocess.md     ← optional CDF / anomaly transforms (APPROVED, rev C per ADR-0031)
│   ├── SPEC-ref-tests.md      ← integration gate (APPROVED)
│   ├── SPEC-archive.md        ← values-faithful raw archive (APPROVED, rev A; ADR-0045)
│   ├── SPEC-dist.md           ← packaging + CI + release (APPROVED)
│   ├── SPEC-analysis-reader.md← **EXTERNAL per ADR-0050** — ships as its own distribution,
│   │                           ←   `next_qa4raster_analysis`, not a module of this repo
│   └── SCHEMA.md              ← authoritative metric inventory (19 metrics, no TBD cells)
├── tools/                     ← two in-repo Python packages, each with its own pyproject.toml
│   ├── archive/               ← module `archive` (ADR-0045)
│   └── convert/               ← module `convert` + vendored geo_raster / ISMN readers (ADR-0034)
├── crates/
│   ├── rust-core/             ← metric kernel + the zarr streaming loop
│   ├── pyo3-bindings/         ← the `_native` extension module
│   └── ref-tests/             ← integration gate + per-metric references
├── src/next_qa4raster/        ← align, config, pipeline, preprocess (no reader — external)
├── examples/                  ← runnable configs, incl. from_F_DATA/ (7 convert + 7 validate)
├── .scratch/                  ← the issue tracker: <feature>/spec.md + issues/NN-<slug>.md
└── tasks/                     ← todo.md = the ledger of record (144 tasks); plan.md = the plans
```

Three Python distributions live in this tree — the root `pyproject.toml`,
`tools/convert/`, and `tools/archive/` — plus `crates/pyo3-bindings/`. The
analysis reader is the fourth and is **not** here (ADR-0050).

The crate workspace (`crates/rust-core/`, `crates/pyo3-bindings/`,
`crates/ref-tests/`) **exists and is implemented**, as do both `tools/`
packages. v1 is shippable pending the manual PyPI trusted-publisher
configuration + first tagged release.

**Phases 1–11 are complete.** `tasks/todo.md` holds **144 task headings**:
135 carry a `[DONE]`/`[RESOLVED]` marker, 7 carry an open marker, and 3
(83, 90, 91) carry none — those three are implemented per `SPEC-convert.md`
revs J and K, but were never marked, so treat the count as a floor rather
than a measurement. The 18 open items are indexed in
`.scratch/open-work/`.

Two changes since this section was last accurate, both load-bearing for a
cold reader:

- **`analysis-reader` is external (ADR-0050).** It was build order 7/8 and a
  module of this repo; it now ships as `next_qa4raster_analysis`, its own
  distribution, at `D:/1_Sources/next_qa4raster_analysis`. It has no
  compiled extension — its only import of `_native` is under
  `if TYPE_CHECKING:` — which is what lets a reader install it without a
  Rust toolchain. It depends on this repository's **output**, not its code.
  `specs/SPEC-analysis-reader.md` stays here because it still pins the
  on-disk contract this repo produces.
- **`convert` is at rev V, not rev I.** Rev T added the `archive` reader,
  rev U the source-precision dtype and flag-width contract, rev V grid
  selection *by description* (`reader.select(bbox)`) so conversion never
  materialises a full grid. The archive module is `tools/archive/`.

> **Open work lives in `.scratch/open-work/issues/`** — **18 tickets**,
> `01`–`18`, one file per ticket. `tasks/todo.md` remains the ledger of
> record and the full history of all 144 tasks; nothing was deleted. See
> `.scratch/open-work/spec.md` for the index.
>
> **The frontier is 5 tickets** (02, 03, 05, 06, 18), of which **02 is the
> critical path for the paper figures** — the archive reader's end-to-end
> parity re-run, whose **raw side no longer exists** (read ticket 02 before
> running it). 01 is no longer a build ticket: the SMAP stores were verified
> on 2026-10-19 and only a disposition remains; it gates checkpoints 12
> and 13.
>
> Four more (07, 08, 09, 10) are `ready-for-human` disposition calls, and 04
> is `needs-triage` because it carries an undischarged **"Ask first"** gate.
> Read each ticket's `Status:` line before picking work up.
>
> ⚠ **The raw data is gone — measured, not inferred (2026-10-19).** With
> `F:` re-attached, `F:\DATA` was enumerated directly. It holds four
> directories: `archive/` 51.98 GB (48 slices — nsmc 23, fy3b 10, fy3c 8,
> fy3d 7), `zarr/` 102.29 GB, `smap_qa_stores/` 15.66 GB, and the 41.38 GB
> ISMN archive. **`smap/` and `数据集/` are both absent** — the SMAP raw and
> the raw NSMC/FY-3 are gone, permanently.
>
> This settles a contradiction the repo carried for two weeks.
> `docs/STATUS.md` was **right**; `tasks/todo.md` § Checkpoint I's claim that
> "SMAP's 1 114 GiB *do still exist*" was **wrong**, though both were dated
> 2026-10-05. Two acceptance criteria — SMAP bit-identity to source, and
> bit-reproducible rebuild (ticket 01) — and the raw side of the archive
> parity check (ticket 02) **can no longer be met by any means**. Say so
> rather than substituting a weaker check and reporting it as the same one.
>
> **The stores are the last surviving copy of SMAP L3 for 2017–2021 at this
> resolution.** Do not let them be deleted as "terminal" without a decision;
> `docs/intent/nsmc-paper-figures.md` reads them.

`align` rev C adds **spatial identity resolution** so a point reference
(ISMN, N = 56 stations) can pair with a raster comparison
(N = 1 608 531 M09 land pixels) by exact `land_pixel_id` match. **Phase 8
(Tasks 57–67) is `[DONE]`** — the failing `examples/from_F_DATA` presets it
described were re-windowed by Tasks 63–64, and Tasks 100/101 re-windowed the
rest onto growing-season windows with measured non-zero scores (24/56, 26/56,
10/56). There are now 7 convert + 7 validate presets there. Read
`specs/SPEC-align.md` rev C and
`docs/decisions/0036-align-spatial-identity-resolution.md` before touching
`src/next_qa4raster/align/`. The satellite × satellite path works and must
stay **bit-identical** (Task 60 is the adversarial regression test that pins
this, and it is `[DONE]`).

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
3. Read `specs/SPEC.md` to see which specs exist. All 9 module
   specs are approved, so nothing is "pending in build order" —
   the open question is what work exists, not what specs do.
4. Read `.scratch/open-work/spec.md` for the frontier, then the
   relevant ticket(s) under `.scratch/open-work/issues/`. Check each
   ticket's `Status:` line before starting.
5. Read the spec(s) relevant to the task at hand. Do not skip
   cross-references — they usually carry the load-bearing contract.
6. Confirm the task is on the "ask first" / "always" / "never"
   list. If it's on "ask first," ask before writing code.
7. Implement. Update the spec first if a design choice changes.
8. Reference the spec section in your commit message.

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
2. **Refresh task status before starting work.** If the work is a
   ticket under `.scratch/open-work/issues/` (or a new
   `.scratch/<feature>/` ticket), set its `Status:` line and add a
   one-line "Owner: <agent-id / human>" tag. Only `tasks/todo.md`
   entries without a ticket still get their `[IN-PROGRESS]` marker
   updated there. See `docs/agents/issue-tracker.md`.
3. **One task per thin slice.** Each delegated agent takes
   exactly one numbered ticket. Do not split, merge, or skip tickets
   in flight — file a new one if scope drifts.
4. **Commit messages must reference specs.** Per the "Always" rule
   above. Example footer: `Implements SPEC-rust-core § Public Rust API
   and SPEC-pyo3-bindings § Public Python Surface.`
5. **Update status before exiting.** Set the ticket's `Status:` to
   `resolved` (or close the issue), flip its acceptance-checkboxes to
   `[x]`, and update the corresponding spec's `Status:` line if a
   decision changed. If the ticket came from `tasks/todo.md`, add a
   pointer to the ticket rather than deleting the ledger entry. Then
   commit. A pull-request or session-end summary should be one
   paragraph: what changed, what tests prove it, what's next.
6. **Use subagents for bounded, parallelisable work; workflow
   tools only for true fan-out** (e.g. cross-format compatibility
   audits over many fixtures). A 1–2-delegation job is fine in
   the foreground; fan out only when the work is genuinely
   independent.
7. **Shared workspace is the durable memory.** Every commit is a
   checkpoint. Every ticket-status update is a checkpoint. Do
   not rely on chat history — the next agent starts cold and
   reads only what's in the working tree. `.scratch/` is **tracked**,
   not git-ignored, for exactly this reason.
8. **A status line is a claim, not a measurement.** Verify before
   you rely on one — read the store, read the preset, run the suite.
   `tasks/review-open-work.md` is the standing audit, and the
   ledger's own header has been wrong about this at least twice.
9. **Conflicts are resolved by the spec, not the latest commit.**
   If two agents disagree, the relevant `SPEC-<module-id>.md`
   wins; if the spec is silent, write an ADR-style note into
   the spec's Changelog and re-refer. Per AGENTS.md "Always":
   update the spec before changing the code.

## What you don't need to do

- Don't write a *new* user-facing README — one already exists at
  `README.md`. Refresh it (install / quick-start / commands /
  architecture) only when an actual change warrants it.
- Don't re-author the spec phase. All 9 module specs are approved (`archive`
  was added per ADR-0045); new modules need a fresh `SPEC-<id>.md` + an
  entry in the `specs/SPEC.md` capability map, not a re-debate of the
  existing ones.
- Don't move `docs/intent/next-qa4raster.md`. Its path is the
  canonical pointer referenced from this file. (There are now 8 intent
  docs; only this one is load-bearing for that pointer.)
- Don't try to "tidy" the specs into a single tree. `SPEC-analysis-reader.md`
  documents a distribution that lives outside this repository (ADR-0050),
  which is exactly why it is still here.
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
lazily by `/domain-modeling`) and the ADRs in **`docs/decisions/`** — 49
of them, `0001`–`0050`, indexed by `docs/decisions/README.md`. Until a
glossary exists, `specs/SCHEMA.md` is the authoritative metric inventory
and `specs/SPEC.md` is the capability map; use their exact vocabulary. See
`docs/agents/domain.md`.

**This file outranks any skill on the rules of this repo.** If a skill
proposes something the "Always / Ask first / Never" lists above forbid, the
rule wins and the conflict gets surfaced rather than silently resolved.
