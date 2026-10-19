# 14: `rust-core` never reads the chunk-hint sidecar it is documented to read

**Found:** 2026-10-18, by auditing the code against the specs while building
`docs/next_qa4raster-design-figure.tex`. Not a migration from `tasks/todo.md` —
a new finding.

**What is wrong:** `convert` writes
`<dataset.zarr>/.q4r/chunk_hint.json` (`tools/convert/src/next_qa4raster_convert/chunk_hint.py`,
43 lines, reads correctly and computes `ppc × n_timesteps × 8` MiB as its
rationale). The sidecar is **never consumed by `rust-core`**.

Evidence:

| Source | Claim |
| --- | --- |
| `docs/decisions/0011-sidecar-chunk-hint-not-builtin.md:20-21` | "`rust-core` **reads it** and uses it as the streaming batch size" |
| `docs/decisions/0011-…md:97` | cross-reference: "`crates/rust-core/src/stream/plan.rs` — **hint consumption**" |
| `specs/SPEC-rust-core.md:568-575` | "`rust-core` reads the hint and uses it as the streaming chunk size… fallback to a fixed default of `256`" |
| `specs/SPEC-rust-core.md:611-614` | the hint "governs the **pixel-batch size**" |
| `tools/convert/…/chunk_hint.py:3-6` | the sidecar "**tells `rust-core`**" the batch size |

Actual code:

- `crates/rust-core/src/dataset/reader.rs:27-28` reads **only**
  `.q4r/land_mask.json`.
- `crates/rust-core/src/stream/plan.rs` (205 lines, read in full) contains no
  hint handling.
- `crates/rust-core/src/stream/mod.rs:368` hard-uses
  `rayon::current_num_threads().max(1)`.
- The only Rust-side consumers of the hint are two **presence** assertions:
  `crates/rust-core/tests/cross_format_smoke.rs:66-73` and
  `crates/ref-tests/tests/schema_compatibility.rs:218`.

**Consequence:** the pixel-batch size is neither dataset-shaped nor
user-tunable. ADR-0011's own premise — that the batch size "is the dominant
knob on throughput vs. memory" (`docs/decisions/0011-…md:11-12`) — is
therefore untested as well as unimplemented.

**Status:** needs-triage — this is an undischarged **Ask first** gate. Fixing
it either way changes a documented public surface (`SPEC-rust-core.md`
Success criteria and Resolved Decisions; `ADR-0011`). Per `AGENTS.md`,
resolve by spec, not by latest commit, and write the note into the spec's
Changelog. A human picks which way:

- (a) implement hint consumption in `rust-core`, or
- (b) amend `ADR-0011`, `SPEC-rust-core.md:568-575` and `:611-614` to state
  that the batch size is fixed at the rayon default and the sidecar is
  currently advisory only.

Option (b) is cheaper and makes the tree honest; option (a) makes the design
real. That trade is not an agent's to make.

**Specs:** `specs/SPEC-rust-core.md` § Success criteria, § Resolved Decisions
**ADRs:** ADR-0011
**Related:** ticket `09` (canonical `chunk_hint_pixels`), which also assumes
the hint is read.

## Acceptance criteria (to be written by the human who triages this)

- [ ] Decision recorded: implement or amend, with the spec Changelog updated
      before any code change
- [ ] If (a): a test asserts the hint changes the batch size; if (b):
      `ADR-0011` and both `SPEC-rust-core.md` sites are corrected
- [ ] `docs/next_qa4raster-design-figure.tex` row "Memory"/"Compute" reviewed —
      it currently makes no claim that depends on this ticket, deliberately

**Blocked by:** nothing. Runnable today.
