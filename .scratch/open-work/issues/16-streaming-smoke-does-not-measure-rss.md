# 16: `streaming_smoke` does not measure RSS, contrary to ADR-0010 and SPEC-rust-core

**Found:** 2026-10-18, by auditing the code against the specs while building
`docs/next_qa4raster-design-figure.tex`. Not a migration from `tasks/todo.md` —
a new finding.

**What is wrong:** `docs/decisions/0010-per-pixel-batch-streaming-model.md:57-60`
says the model is "implemented in `crates/rust-core/src/stream/mod.rs` and
verified by `crates/rust-core/tests/streaming_smoke.rs` (**peak RSS ≤ `1.5×`
chunk size** on the standard fixture)". `specs/SPEC-rust-core.md:552-555`
repeats it: "Verified by the `streaming_smoke` property test."

The test does not measure RSS. Its own docstring,
`crates/rust-core/tests/streaming_smoke.rs:18-23`, is explicit:

> A future revision can plug in a platform-specific RSS sampler (Windows
> `GetProcessMemoryInfo`, Linux `/proc/self/status`) to turn the structural
> assertion into a numeric one. The structural assertion is sufficient for v1
> because the implementation never holds more than one batch's worth of
> per-pixel column data in memory at once.

What it actually asserts (`:136-160`) is that an `N=1` run and an `N=100` run
both return `Ok` and produce finite values. There is also **no test anywhere
that runs a large `N_pixels`** — `docs/decisions/0010-…md:93-94` claims
"`N_pixels = 1M` and `N_pixels = 100M` cost the same peak RSS"; neither is run.

**This does not mean the bound is false.** The structural argument in
`crates/rust-core/src/stream/mod.rs:1-40` is sound and the measured numbers
elsewhere are consistent with it: validate peak RSS held at
**766.6–768.5 MB across 14 years** (`presets/validate/ismn/years.csv`) and
`docs/performance-envelope.md:362` measures 767 MB after the align gather.
What is wrong is that **two documents claim a numeric verification that no
test performs**.

**Status:** needs-triage — undischarged **Ask first** gate, but a narrow one.
Two resolutions:

- (a) add a platform RSS sampler to `streaming_smoke` and make the claim
  true. The sampler pattern already exists outside Rust:
  `docs/performance-envelope.md:29-41` describes a `psapi` /
  `GetProcessMemoryInfo` self-report, and `presets/logs/*.log` carry the
  resulting `PEAK_RSS_MB=` lines
- (b) amend `ADR-0010:57-60` and `SPEC-rust-core.md:552-555` to say
  *structurally asserted, not numerically verified*, matching the test's own
  docstring

(a) is better but is a platform-portability task (Windows **and** Linux) and
belongs to whoever owns the crate. (b) makes the tree honest in an hour.

**Specs:** `specs/SPEC-rust-core.md` § Success criteria 4, § Resolved
Decisions #4
**ADRs:** ADR-0010, ADR-0002 (the latter repeats "bounded peak RSS via
per-pixel batching")

## Acceptance criteria

- [ ] Decision recorded: add the sampler, or correct the two claims
- [ ] If (a): the assertion becomes numeric and states the platform it ran on
- [ ] If (b): both `ADR-0010:57-60` and `SPEC-rust-core.md:552-555` carry the
      structural-only qualifier, and `SPEC-rust-core.md` Changelog records it

**Blocked by:** nothing for (b). (a) needs a decision about whether the
`ref-tests` / CI matrix includes both platforms —
`specs/SPEC-dist.md:29-44` promises Windows **and** Linux wheels.
