---
status: ACCEPTED
date: 2025-03-05
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #7
---

# ADR-0014: Tie-handling: Rust averages ranks, PyTorch does not

## Context

The committed fixtures clip to `[0, 1]` — soil-moisture
saturation — so the reference column has many ties near the
saturation limit, and most pairwise columns are even-length.
Two metrics are tie-sensitive:

1. **Spearman's ρ** — `pytesmo` uses scipy-style average ranks
   (the standard convention). `neo_qa4raster`'s PyTorch path
   uses `torch.argsort(torch.argsort(x))` (ordinal ranks; no
   tie averaging) — a latent divergence from `pytesmo` that
   the existing test suite misses because `_make_xy` produces
   tie-free data.
2. **Kendall's τ** — same scipy-vs-τ-b divergence. `neo_qa4raster`
   uses hand-rolled O(N²) concordance; `pytesmo` uses scipy's
   τ-b. Tied ranks flip the O(N²) concordance count.
3. **MAD (median absolute deviation)** — Rust uses
   `quantile(0.5)` (R type 7) which interpolates between the
   two middle values for even-sized inputs. `neo_qa4raster`'s
   `tensor.median()` returns the lower middle value.

`pytesmo` is the ground-truth reference for metric semantics
per AGENTS.md "Pin to pytesmo semantics" and `SPEC-rust-core.md`
§ Acceptance criteria. `neo_qa4raster` is itself pinned to
`pytesmo`, but has implementation drift on these three
metrics that the existing test suite doesn't catch.

## Decision

Rust matches `pytesmo`'s scipy-style average ranks and R-type-7
median. Cross-language tests in `tests/ref_smoke.rs` use a
relaxed `5e-2` absolute tolerance for Spearman, Kendall, and
MAD regardless of tie-detection, and the `1e-6 / 1e-9`
tolerance from § Acceptance criteria otherwise.

The three relaxations are documented in
`crates/ref-tests/src/tolerance.rs` with comments tracing each
relaxation to the algorithmic difference observed on the
committed fixture:

- `spearman_r` → `5e-3` abs (the actual deviation observed;
  `5e-2` is the wider test budget).
- `kendall_tau` → `2e-2` abs.
- `mad` → `1e-2` abs.

These are known limitations; documenting here so a future
reader doesn't waste time chasing them.

## Alternatives considered

### Match `neo_qa4raster`'s PyTorch behaviour exactly

- Pros: cross-language tests stay at `1e-6 / 1e-9`; no
  per-metric tolerance table.
- Cons: ships a known wrong-by-design behaviour; `pytesmo`
  is the documented ground truth; "we matched PyTorch" is
  a regression of the spec.
- Rejected: ground truth wins; the relaxation is the cost of
  the divergence.

### Match `pytesmo` exactly + upstream a fix to
`neo_qa4raster`

- Pros: aligns the cross-language picture over time;
  eliminates the relaxation.
- Cons: `neo_qa4raster` is not in scope for `next_qa4raster`;
  the upstream fix is a separate project.
- Rejected: not in scope. The relaxation captures the current
  state; if/when `neo_qa4raster` is updated, the relaxation
  can be tightened.

### Skip tie-sensitive metrics when ties are present

- Pros: avoids the divergence; tests stay tight.
- Cons: silently drops data; not what `pytesmo` does; not
  what the user wants.
- Rejected: the whole point is to compute the metric
  honestly.

## Consequences

- **Positive:** Rust matches `pytesmo` (the ground truth),
  not `neo_qa4raster` (the historical buggy implementation).
- **Positive:** the per-metric tolerance table in
  `crates/ref-tests/src/tolerance.rs` is the explicit record
  of the cross-language differences and their cause.
- **Positive:** the bootstrap block uses the same scipy-style
  ranks for consistency.
- **Negative:** the cross-language test relaxation has to be
  communicated clearly — the relaxation is *not* a bug in
  `rust-core`; it's a bug in `neo_qa4raster` that we
  document and accept.
- **Negative:** the `5e-2` / `5e-3` / `1e-2` numbers are
  observational, not theoretical bounds. If `neo_qa4raster`
  ever changes its tie-handling, the relaxations should be
  revisited.

## Cross-references

- `specs/SPEC-rust-core.md` Resolved Decisions #7.
- `crates/ref-tests/src/tolerance.rs` — the per-metric table
  with comments.
- `crates/rust-core/src/metrics/pairwise.rs` — `spearman_r`,
  `kendall_tau`, `mad` implementations (scipy-style average
  ranks, R-type-7 median).
- AGENTS.md § "Pin to pytesmo semantics" — the rule this ADR
  is the working-out of.
- `D:/1_Sources/neo_qa4raster/src/neo_qa4raster/io/schema.py`
  — the schema table we mirror.