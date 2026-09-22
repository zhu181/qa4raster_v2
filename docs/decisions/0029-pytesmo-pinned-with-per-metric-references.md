---
status: ACCEPTED
date: 2025-03-15
supersedes: 0024
source-of-truth: docs/intent/deprecate-neo_qa4raster.md
---

# ADR-0029: `next_qa4raster` is the canonical, pytesmo-pinned implementation; per-metric simpler-Python references for documented divergences

## Context

The repo's metric-correctness stance has, until now, been expressed
as "Rust must match `neo_qa4raster`'s PyTorch path on shared
fixtures within `1e-6` abs / `1e-9` rel, with documented exceptions
for known implementation drift." That stance is load-bearing in many
places: `AGENTS.md` § "Authoritative external reference" calls
`D:/1_Sources/neo_qa4raster/` the "bug-for-bug ground truth" and
pins its `io/schema.py` as a dependency; `AGENTS.md` § Rules —
Always ("Pin to pytesmo semantics") reaches the same place via
`neo_qa4raster`'s PyTorch path; every `SPEC-<module-id>.md` cross-
references `neo_qa4raster/io/schema.py` as the metric-schema
source; and the `ref-tests` harness's matching-equivalence and
metric-equivalence tests both import or walk the sibling repo.

That stance is about to change. Per
[`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
§ "Why now," `neo_qa4raster` has never been actively used or tested
against real use cases, so the "bug-for-bug ground truth" stance
was load-bearing on something that was not actually load-bearing —
there is no audience who depends on `neo_qa4raster`'s specific
numerical behavior. The sibling repo is deprecated and frozen
(effective immediately, per the intent doc); this repo no longer
takes a runtime, build-time, or test-time code dependency on it.

The new stance must be expressed as a general principle, not as a
one-metric carve-out, because every metric in the Rust kernel will
need to be re-classified during the Layer-1 cleanup work (per
intent doc § "Sequencing note" Layer 1). The principle already has
a precedent: ADR-0014 (tie-handling) explicitly says "Rust
matches `pytesmo` (the ground truth), not `neo_qa4raster` (the
historical buggy implementation)" and treats the divergence as a
documented per-metric exception with a tolerance row in
`crates/ref-tests/src/tolerance.rs`. ADR-0014 is the
already-accepted working-out of the same idea for one specific
metric family. ADR-0029 generalizes that to all metrics.

The other two known per-metric divergence ADRs are
[ADR-0012](0012-handrolled-theil-sen-year-axis.md) (hand-rolled
Theil-Sen year axis to avoid `chrono`/`time`) and
[ADR-0013](0013-bootstrap-ci-tuple-shape.md) (bootstrap CI
`(lower, upper)` tuple shape, not the historical flat pair). Both
fit the new stance without modification — they are the per-metric
adjustments that get encoded into per-metric simpler-Python
references rather than into `neo_qa4raster`-matching relaxations.

This ADR also supersedes
[ADR-0024](0024-nearest-indices-verbatim-port.md) (the
`nearest_indices` verbatim port). ADR-0024 was the decision "copy
the algorithm from `neo_qa4raster` because we need cross-language
equivalence." With the new stance, the verbatim-port rationale no
longer applies: the matching algorithm's reference-of-record is
now the per-metric simpler-Python reference implementation that
`_nearest_indices.py` already is — it has always been a port, and
under the new stance it is the reference, period. ADR-0024 stays
in the tree as a historical artifact explaining why the port was
made and gets a `superseded-by: 0029` field added by a separate
task; this ADR is the live contract.

## Decision

`next_qa4raster` is the canonical, pytesmo-pinned implementation.
Per-metric correctness is tested against pytesmo's documented
output (default), or against committed per-metric simpler-Python
reference implementations (for documented divergences from
pytesmo). The per-metric simpler-Python references live in
`crates/ref-tests/references/` (location TBD pending Layer-1
implementation). The deprecated `neo_qa4raster` is no longer
ground truth; cross-references to its source code are historical,
not load-bearing.

## Alternatives considered

### Keep the cross-language equivalence testing against `neo_qa4raster` indefinitely

- Pros: zero immediate refactor; existing tests stay
  byte-equivalent; the seven ADRs that reference the sibling stay
  valid; the `ref-tests` harness's matching-equivalence and
  metric-equivalence tests keep their current shape.
- Cons: continues to pin this repo's correctness to an
  unmaintained sibling that has never been actively used or
  tested against real use cases (per intent doc § "Why now");
  blocks the clean-machine build/test/lint success criterion
  (intent doc § Success criteria 1); the "bug-for-bug ground
  truth" stance remains load-bearing on something that isn't.
- Rejected: the do-nothing path inherits the stale coupling. The
  cleanup window is the reason the work is happening now; not
  making the change is making the opposite change.

### Match `neo_qa4raster`'s PyTorch path exactly (revert to pre-ADR-0014 stance)

- Pros: cross-language tests stay at `1e-6` abs / `1e-9` rel
  with no per-metric tolerance table; the metric-acceptance
  criteria in `SPEC-rust-core.md` stay at the tight end; no
  per-metric simpler-Python reference implementations need to
  be written.
- Cons: ships known wrong-by-design behaviour on Spearman,
  Kendall, and MAD (ADR-0014); pytesmo is the documented
  ground truth and "we matched PyTorch instead" is a
  regression of the spec; reintroduces the divergence class
  ADR-0014 was written to resolve.
- Rejected: ground truth wins. The new stance explicitly
  generalizes ADR-0014 to all metrics; reverting to PyTorch
  matching is the opposite move.

### Pin to a fresh reimplementation of pytesmo that lives in this repo, replacing pytesmo itself as the upstream reference

- Pros: most similar in spirit to ADR-0024 (the verbatim port
  rationale) — a fresh Rust reimplementation with documented
  pytesmo source instead of `neo_qa4raster` source; the metric
  algorithms are read in one place; the per-metric simpler-
  Python references can be checked against pytesmo at golden-
  generation time and frozen.
- Cons: shifts the ground truth from pytesmo (an externally
  maintained library with a real audience and a real test
  suite) to a local copy that will drift if pytesmo changes;
  the bug-for-bug ground-truth stance just moved one repo over;
  the intent doc § Success criteria 3 explicitly says "pytesmo's
  documented output on a documented input" is the default, not
  a local reimplementation.
- Rejected: pytesmo is the contract with the wider soil-
  moisture cross-validation community. A local reimplementation
  becomes a fork the moment it diverges; this ADR's stance
  keeps pytesmo as the contract and uses per-metric simpler-
  Python references only where a documented divergence from
  pytesmo exists.

## Consequences

- **Positive:** every metric in the Rust kernel has an explicit,
  reviewable reference — either pytesmo's documented output or
  a committed per-metric simpler-Python implementation. The
  stance change is visible at the ADR level rather than
  scattered across specs and the AGENTS.md "Authoritative
  external reference" rule.

- **Positive:** the per-metric simpler-Python references can
  encode the documented pytesmo divergences in one place. Today
  those divergences live in three different ADRs (0012, 0013,
  0014) plus per-metric notes in
  `crates/rust-core/src/metrics/`; under the new stance each
  divergence has a reference implementation to live next to.

- **Positive:** dropping `neo_qa4raster` as ground truth frees
  the cleanup workstream (per intent doc § "Success criteria" #1
  and #2) to proceed without a sibling-install requirement. The
  clean-machine build/test/lint story becomes plausible.

- **Negative:** a per-metric classification audit (Layer 1
  prerequisite per intent doc § "Sequencing note") is required
  to enumerate which metrics fall into the pytesmo bucket vs.
  the per-metric-reference bucket. Until that audit lands, the
  `SCHEMA.md` (hand-written schema spec, intent doc § Success
  criteria 4) and `SPEC-ref-tests.md` will reference this ADR
  with TBD markers.

- **Negative:** the existing `1e-6` abs / `1e-9` rel tolerance
  pins in `SPEC-rust-core.md` § Acceptance criteria need to be
  re-derived from the new reference targets. The relaxations in
  `crates/ref-tests/src/tolerance.rs` (per ADR-0014) may need
  tightening or replacement once pytesmo is the direct target
  rather than `neo_qa4raster`-with-pytesmo-as-the-documented-truth.

- **Negative:** ADR-0024 (the verbatim-port rationale for the
  matching algorithm) is superseded. The historical record is
  preserved per AGENTS.md "Do not delete old ADRs" — ADR-0024
  stays in the tree with a `SUPERSEDED` status and a
  `superseded-by: 0029` field added by a separate task. The
  verbatim-port pattern it documents is replaced by the new
  pattern (commit a simpler-Python reference, test against
  that).

## Cross-references

- [`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
  § "Outcome," § "Success criteria" #3, § "Constraint" — the
  upstream intent this ADR is the working-out of.

- [`docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md`](0014-tie-handling-rust-averages-pytorch-does-not.md)
  — the existing precedent this ADR generalizes. The
  per-metric simpler-Python reference for Spearman, Kendall,
  and MAD lives in `crates/ref-tests/references/` and encodes
  scipy-style average ranks + R-type-7 median (the
  tie-handling ADR's contract).

- [`docs/decisions/0012-handrolled-theil-sen-year-axis.md`](0012-handrolled-theil-sen-year-axis.md),
  [`docs/decisions/0013-bootstrap-ci-tuple-shape.md`](0013-bootstrap-ci-tuple-shape.md)
  — the two other per-metric divergence ADRs already in scope;
  both fit the new stance unchanged.

- [`docs/decisions/0024-nearest-indices-verbatim-port.md`](0024-nearest-indices-verbatim-port.md)
  — superseded by this ADR. ADR-0024 stays in the tree as a
  historical artifact; a separate task adds a `SUPERSEDED`
  status and a `superseded-by: 0029` field.

- `AGENTS.md` § "Authoritative external reference" — to be
  rewritten in a separate task to remove the
  `neo_qa4raster`-as-ground-truth language and point at this
  ADR instead.

- `specs/SPEC-rust-core.md` § "Acceptance criteria" — to be
  rewritten in a separate task to retarget the `1e-6` abs /
  `1e-9` rel tolerance pins at the new reference targets.

- `specs/SPEC-ref-tests.md` — substantial rewrite in a
  separate task: ref-tests compare against pytesmo (default)
  or against per-metric simpler-Python references (for
  documented divergences), not against `neo_qa4raster`.

- `crates/ref-tests/references/` — location TBD pending
  Layer-1 implementation (per intent doc § "Sequencing note"
  Layer 1).