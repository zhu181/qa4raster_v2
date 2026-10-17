# 08: Mid-series gap years — disposition call

**Migrated from:** `tasks/todo.md` L9893, "Task 121: Fill the mid-series gap years [IN-PROGRESS]"

**What to decide:** the three in-scope years are converted, validated and correct. The criterion that *defines* the task — "no hole in the middle" — fails for all three, and cannot be met from any source that still exists.

**Blocked by:** None.

**Status:** ready-for-human

**Specs:** `specs/SPEC-convert.md`, `specs/SPEC-archive.md`
**ADRs:** ADR-0045

## Measured 2026-10-05 (`tasks/verify_close_tasks.py`)

| store | T | missing days | where | is the archive short too? |
|---|---|---|---|---|
| `fy3d_mwri_2021.zarr` | 363 | 2021-11-17..18 (2) | **interior** | yes |
| `fy3c_mwri_2015.zarr` | 324 | 2015-05-31..07-10 (41) | **interior** | **yes — archive `fy3c_2015_D.zarr` is also T=324, no 2015-06-01** |
| `fy3c_mwri_2018.zarr` | 358 | 2018-03-25..31 (7) | **interior** | yes |

**The stores are faithful conversions of the archive, and the archive is
itself missing the very days the task set out to fill.** Filling them
required the days from the raw NSMC/FY-3 source, which is retired.

So these three can be validated and reported, but they **are not gap-filled**,
and calling this `[DONE]` would assert a result the data cannot support.

## Why this needs a human

The ledger's words: *"If the goal is 'no interior hole', this task is now
BLOCKED on retired data and the honest disposition is to either accept the
stores as-is (report them as gap-year conversions, not gap-fills) or re-scope
to edge years only. The user's call — not marked `[DONE]` on my own
initiative."*

Two dispositions:

1. **Accept the stores as-is**, and describe them everywhere as *gap-year
   conversions* rather than *gap-fills*. The naming is the deliverable here.
2. **Re-scope to edge years only**, dropping the interior-hole criterion
   entirely and re-filing the interior gaps against whatever future source
   might carry them.

## Scope, decided earlier — and one row since corrected

Mid-series gaps only was chosen over edge years. NSMC 2024 was **reclassified
2026-10-05 from gap to edge**: measured against the archive
(`tasks/probe_nsmc2024.py`), both the archive store and the converted store
hold T=271, 2024-01-01 .. 2024-09-27, so the *source* ends inside the year.
There are no 92 missing days to recover. The converted store is correct as
built; only the table row was wrong. NSMC 2024 stays out of scope.

| satellite | year | days | why it is a gap, not an edge | in scope |
|---|---|---|---|---|
| FY-3D | 2021 | 363/365 | missing 2 days (20211117–18), archive spans the year | **yes** |
| FY-3C | 2015 | 324/365 | missing 41 contiguous days (May 31 – Jul 10) | **yes** |
| FY-3C | 2018 | 358/365 | missing 7 contiguous days (Mar 25–31) | **yes** |
| FY-3B | 2010 | 51 | archive *starts* 2010-11-11 | no — edge |
| FY-3B | 2019 | 230 | archive *ends* 2019-08-19 | no — edge |
| FY-3C | 2013 | 94 | archive starts 2013-09-29 | no — edge |
| FY-3C | 2020 | 35 | archive ends 2020-02-04 | no — edge |
| FY-3D | 2024 | 309 | archive ends 2024-11-04 | no — edge |
| NSMC | 2024 | 271/365 | archive *ends* 2024-09-27 | no — edge (reclassified) |

## Also done here

The stray 1-day `F:\DATA\zarr\fy3d_mwri_20180101.zarr` was confirmed as
smoke residue and **deleted 2026-10-05**.

## Comments
