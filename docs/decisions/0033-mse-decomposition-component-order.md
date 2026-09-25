---
status: ACCEPTED
date: 2026-09-23
source-of-truth: specs/SCHEMA.md § Pairwise metrics; docs/audits/per-metric-classification.md § `mse_decomposition`
---

# ADR-0033: `mse_decomposition` emits pytesmo's component order

## Context

`mse_decomposition` is the only pairwise metric whose output is not a
scalar: it returns four components per pixel, shape `(N, 4)`. The four
*values* are not in dispute — they are the textbook decomposition

```
MSE = MSE_corr + MSE_var + MSE_bias
    = 2·σx·σy·(1 − r) + (σx − σy)² + (μx − μy)²
```

What was never pinned down is their **order**. Three sources disagreed:

| Source | Order |
|---|---|
| pytesmo 0.18.1, `pytesmo.metrics.pairwise.mse_decomposition` | `(mse, mse_corr, mse_bias, mse_var)` |
| `rust-core`, `crates/rust-core/src/metrics/pairwise.rs` | `(mse, mse_bias, mse_var, mse_corr)` |
| `neo_qa4raster`, `io/schema.py` (historical comment) | `(mse, bias, var, corr)` |

pytesmo's own docstring names the order explicitly in its `Returns`
block (`mse`, `mse_corr`, `mse_bias`, `mse_var`), so this is
established fact rather than inference. The kernel's doc comment
nonetheless claimed it "follow[ed] `pytesmo.metrics.pairwise.mse_decomposition`"
while emitting a different order — a claim that was simply false.

Two things had hidden the disagreement:

1. **Index 0 is the same in every order.** The streaming runner reads
   only slot 0 (`crates/rust-core/src/stream/mod.rs`), so the result
   zarr — and therefore the whole `convert → align → run → analysis`
   pipeline — never observed slots 1–3. The `(N, 4)` tuple existed
   only inside the kernel and its tests.
2. **The Layer-1 audit checked the identity, not the order.**
   `docs/audits/per-metric-classification.md` classified
   `mse_decomposition` as "no divergence from pytesmo; no ADR needed",
   having verified that the components sum back to the MSE (an
   invariant `mse_decomposition_invariant` already covered) without
   ever comparing component *positions*.

The divergence surfaced only when Task 27 regenerated
`crates/ref-tests/fixtures/expected/mse_decomposition.npy` directly
from pytesmo, and
`metric_equivalence.rs::mse_decomposition_matches_neo_qa4raster`
compared the two 4-tuples slot by slot. On the committed fixture,
pixel 0:

```
rust-core : [2.3449902999938873e-3, 2.286559089165149e-3, 1.88466898900311e-6, 5.654654183970307e-5]
pytesmo   : [2.3449902999938795e-3, 5.6546541839716524e-5, 2.2865590891651597e-3, 1.88466898900311e-6]
```

Same four numbers to ~1e-15, cyclically permuted.

## Decision

`mse_decomposition` emits **pytesmo's order** —
`(mse, mse_corr, mse_bias, mse_var)` — and `rust-core`'s kernel is
reordered to match. `specs/SCHEMA.md` § Pairwise metrics records that
order, and `docs/audits/per-metric-classification.md` is corrected:
the metric's reference target is `pytesmo`, and the order is now
actually pytesmo's.

## Alternatives considered

### Keep `(mse, mse_bias, mse_var, mse_corr)` and declare a divergence

- Pros: no change to a `pub` Rust API; preserves continuity with the
  historical `neo_qa4raster` schema comment.
- Cons: needs a per-metric simpler-Python reference whose *entire*
  content is a cyclic permutation of pytesmo's return value, plus a
  second ADR — permanent machinery to maintain a difference with no
  semantic content. It also leaves `SCHEMA.md` labelling the metric
  `pytesmo` while the code disagrees with pytesmo, which is exactly
  the kind of claim a future agent would trust and be misled by.
- Rejected: ADR-0029's default is pytesmo-faithful, and divergences are
  meant to encode *behaviour we deliberately want*, not an accident of
  port history.

### Emit both orders (a second aliased array)

- Pros: no caller breaks.
- Cons: invents a metric-array name that appears nowhere in
  `specs/SCHEMA.md` and nowhere in pytesmo; expands the zarr schema for
  a tuple whose slots 1–3 nothing currently reads.
- Rejected: solves a compatibility problem that does not exist (see
  below) by enlarging the public schema.

## Consequences

- **Positive:** the kernel now literally does what its doc comment and
  `specs/SCHEMA.md` say. One source of truth for the tuple; no
  per-metric reference needed for this metric; the last red test in
  `cargo test -p ref-tests` goes green for the right reason.
- **Positive:** the previously-untested slots 1–3 are now compared
  against a pytesmo-derived golden, so a future accidental reorder
  fails the build instead of passing unnoticed.
- **Negative (the "wait, why…" moment):** this changes the meaning of
  indices 1–3 of a `pub` Rust function's return value without changing
  its type or its length. A caller indexing slot 1 expecting
  `mse_bias` now silently receives `mse_corr`. The compiler cannot
  catch it, and the pipeline cannot either, because the streaming
  runner reads slot 0 only.
- **Neutral:** no shape change (`(N, 4)` before and after), no result
  zarr change, no `convert` / `align` / `analysis-reader` change, and
  no change to the `pairwise_cmp0_mse_decomposition` array, which
  stores the MSE scalar from slot 0.
- **Negative:** `SCHEMA.md` and the audit doc both had to be corrected
  for the same mistake. Both now cite this ADR so the next reader can
  see that the order was decided rather than inherited.

## Cross-references

- `specs/SCHEMA.md` § Pairwise metrics; § Changelog
- `docs/audits/per-metric-classification.md` § `mse_decomposition`
- `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`
  — pytesmo is the default reference target
- `tasks/todo.md` — Task 20 (audit that misclassified it), Task 27
  (golden regeneration that surfaced it), Task 47 (this fix)
- `crates/rust-core/src/metrics/pairwise.rs` — `mse_decomposition`
- `crates/rust-core/src/stream/mod.rs` — the slot-0-only reader that
  kept the divergence invisible
