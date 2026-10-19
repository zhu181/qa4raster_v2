# 02: Re-run the Task 116 end-to-end parity check on a written store

**Migrated from:** `tasks/todo.md` L14652 and L14709 (the same claim, stated twice), under "Task 137: the archive reader cannot produce a validation-ready store"

**What to build:** the single unproven claim left in the archive-reader work — that a store written *through* `convert` from the archive is cell-for-cell identical to one written from raw. Every component is verified; the whole-pipeline comparison is not.

**Blocked by:** nothing. `F:` is attached again (2026-10-19) and the archive
is present — 48 slices under `F:\DATA\archive` (nsmc 23, fy3b 10, fy3c 8,
fy3d 7). **But see the warning below: the raw side of the comparison may
not exist.**

**Status:** ready-for-agent — run it, and read the warning before reporting.

**Specs:** `specs/SPEC-convert.md` rev T (archive reader), rev V (grid selection)
**ADRs:** ADR-0045, ADR-0049
**Script:** `tools/convert/scripts/check_archive_parity.py`

## Acceptance criteria

- [ ] Re-run the Task 116 end-to-end parity check **on a written store** — the regrid call, loading, normalisation and writing, all of it, compared against the raw path's output.
- [ ] The regrid is bit-identical to the raw path's. *(Already proven at component level: max abs difference `0.000e+00` over 59 994 finite values, NaN patterns included. The whole-pipeline run is what is missing.)*
- [ ] The result is recorded in the ledger with the numbers, not a paraphrase.

## ⚠ The raw side of this comparison may not exist (confirmed 2026-10-19)

The check compares the archive path against **the raw path**. With `F:`
re-attached, the contents are now measured, and both raw sources are absent:

| Path | Status |
|---|---|
| `F:\DATA\archive` | ✅ present, 51.98 GB, 48 slices |
| `F:\DATA\zarr` | ✅ present, 102.29 GB — the converted stores |
| `F:\DATA\数据集` (raw NSMC + FY-3) | ❌ **absent** |
| `F:\DATA\smap` | ❌ **absent** |

So the raw side is gone, and this ticket may not be runnable as written.
**If that is the case, say so rather than substituting a weaker check and
reporting it as this one.** A self-consistency comparison (archive against
itself, or against the existing `zarr/` stores) proves something real and
different: that the *pipeline* is faithful, not that it matches a source
that no longer exists. Record which one you actually ran.

This is the last chance to establish raw parity for NSMC/FY-3 — after this,
the raw does not come back. If a copy of `数据集` exists on other media,
find it before treating the criterion as closed.

## This is the critical path for the paper figures

`tasks/todo.md` L14575 records the scope note: panel 2 of
[`docs/intent/nsmc-paper-figures.md`](../../../docs/intent/nsmc-paper-figures.md)
— NSMC and FY-3 vs ISMN, full length — cannot be **re-validated** from the
new archive until this lands. The whole figure set waits on it if the `_qa`
stores turn out to have used the old NSMC input.

**Take this one first**, ahead of the longer SMAP build (01), even though it
is numbered second. The two are independent.

## Why this one and not the rest

Nine defects were filed under Task 137 and eight are closed. The `grid`
mismatch (defect 1), the `regrid_target_grid` gap (defect 2), the
half-pixel coordinate error (defect 3), the `fill_value` / `valid_range`
normalisation (defect 4) and the two vacuous parity fixtures (defect 6) are
all fixed, with the decisions recorded in ADR-0049 and `specs/SPEC-convert.md`
§ Grid selection. What remains is the end-to-end run.

## The lesson that produced this ticket

Worth keeping, and worth reading before you write the check: **a test that
hands both sides of a comparison the same input proves only that both sides
echo it.**

`test_archive_reader_parity._coords` built request coordinates as
`grid.lats[g // NLON]` and passed that one list to *both* readers. It was
correct by accident — the archive's `grid` used to be per-axis, so `g // NLON`
gave the right row, while `geo_raster_file`'s has always been per-point. When
defect 3's fix made the archive per-point, `g // NLON` returned row 0's
latitude for every row — and because the same wrong list went to both
readers, `test_pixel_metadata_is_identical` compared it to itself and stayed
green. Task 116's main guard was no longer guarding.

So: let each side compute its own answer first, then compare. Any parity
check here that means anything must do that.

## Second lesson, if you regrid anything

`coordinates()` returned `lat0 + i * dlat`. A slice declares
`nlat=1800, lat0=90.0, dlat=-0.1`, so rows ran **90.0 down to −89.9** — the
north pole in, the south pole out, which no global grid can do. `lat0` is the
grid's outer **edge**; a row's centre is `lat0 + (i + 0.5) * dlat`, which runs
89.95 → −89.95, symmetric. The archive and raw paths were placing the same
data **half a source pixel (~5.5 km) apart in both axes**, which made rev V's
bit-parity requirement unreachable by construction rather than merely unmet.

`GridSpec.__post_init__` now rejects non-positive `dx`/`dy`, and the
convention is pinned by a test at the real 1800 × 3600 size — not on a
4-row fixture too small for the question to arise.

## Comments
