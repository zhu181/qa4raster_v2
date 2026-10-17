# 07: NSMC year-by-year conversion — disposition call

**Migrated from:** `tasks/todo.md` L7734, "Task 102: NSMC year-by-year conversion for the shape-① campaign [IN-PROGRESS]"

**What to decide:** the 15 stores are built and verified. Two of four acceptance criteria cannot be met, for different reasons — one because the input no longer exists, one because nobody recorded a number. Whether this closes is a judgement, and the ledger explicitly refuses to close it without the owner.

**Blocked by:** None.

**Status:** ready-for-human

**Specs:** `specs/SPEC-convert.md`
**ADRs:** ADR-0045 (convert reads archive by schema, not code)

## Measured 2026-10-05 (`tasks/verify_close_tasks.py`)

All 15 year stores 2010–2024 exist, and every store's day count agrees with
its `years.csv` row — 15/15. (2024 has three rows: one failed attempt plus
two successes, all agreeing at 271.)

The previous "2010 done, 13 queued" was stale by the whole batch.

## The two open criteria

**Criterion 3 — "day count matches the source `.img` count" — can no longer
be verified.** The raw NSMC source (`F:/DATA/数据集`) is retired. The
store-vs-source agreement this criterion asks about is now **unverifiable
against source**. Only store-vs-`years.csv` remains, and that is a
self-consistency check, not a source check.

**Criterion 4 — peak RSS per year — is recorded for 2010 only**
(24 304.9 MB). The other 14 years have no figure, so
`docs/performance-envelope.md` (Task 87) is unpopulated for them.

## Why this needs a human

The conversions themselves are complete and correct-by-construction. What is
missing is (a) a verification whose input no longer exists and (b) a
recorded metric. **The ledger's words:** *"If the user's intent is 'all 15
stores built and validated,' this is effectively complete and can be closed
with those two caveats recorded. If peak-RSS-per-year is genuinely required
for Task 87, it stays open until those figures are re-measured (which needs
the raw, now retired, OR a documented extrapolation). Not marked `[DONE]`
without the owner's call."*

Three defensible dispositions:

1. **Close with both caveats recorded.** The raw is gone; a criterion that
   needs the raw cannot be a live gate forever, and holding it open asserts
   a verification nobody can perform.
2. **Keep open until peak RSS is re-measured.** Requires re-converting from
   the raw, which is retired — so this is only reachable via documented
   extrapolation, and the extrapolation should be labelled as one.
3. **Re-scope.** Fold criterion 3 into "store agrees with its manifest" and
   criterion 4 into a sampling exercise across a few representative years,
   rather than all 14.

## Carry this forward

`presets/convert/nsmc/years.csv`, 2017 row, added 2026-10-05 and measured
from the store itself (`tasks/measure_nsmc2017.py`): T=365,
2017-01-01..2017-12-31, **0 internal day gaps**, 1.934 GiB.

Its `wall_s` is **deliberately blank** — the store was built 2026-09-28 as a
campaign store, before the batch script that records wall time, so there is
no honest figure to write. **Do not fill it in without a re-run.**
`source_days=365` is likewise the store's own count, not a source-derived
one, because the `.img` sources are retired.

## Why year slices at all

Recorded for the sat × sat decision: a single 2010–2024 store would be
`5 479 × 1 608 531 × 9 B = 79.3 GB`. A year is 1.48 GB and 9 minutes. The
campaign wants per-year numbers anyway, so the slice is both the unit of work
and the unit of reporting.

## Comments
