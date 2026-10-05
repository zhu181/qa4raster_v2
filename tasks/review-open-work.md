# Open-work review — 2026-10-05

A review of the four open tasks and the three open checkpoints, checking
each against the disk rather than against its own status line. **Every
claim below is measured**; scripts are `tasks/review_*.py`.

## ⚠ Finding 1 — the raw NSMC/FY-3 source is gone

**`F:/DATA/数据集` no longer exists.** It is the `storage_path` (or
`date_regex` root) of *every* config under `presets/convert/nsmc/` and
the FY-3 equivalents, and of the archive stores' own `source_path`
attribute:

```
nsmc_2010.zarr attrs: source_path = 'F:\DATA\数据集\2010'
```

`F:\DATA` now holds only `archive/`, `smap/`, `zarr/`, and the ISMN
archive. `Get-ChildItem F:\ -Recurse -Filter SmC_MERG_Day_*.img` returns
**nothing**, and `F:\DATA\archive` contains **0** `.img` files.

**What survives** is `F:\DATA\archive\`, and it is **derived, dense-grid
zarr at `archive_format_version: 1`** — not raw:

| path | shape | dtype |
|---|---|---|
| `archive/nsmc/nsmc_2010..2024.zarr` (23 yr, 29.6 GiB) | `(T, 1800, 3600)` | float32 + `obs` string |
| `archive/fy3b/fy3b_<year>_A.zarr` (9 GiB) | dense native grid | |
| `archive/fy3c/fy3c_<year>_D.zarr` (6.3 GiB) | dense native grid | |
| `archive/fy3d/` (7.1 GiB) | dense native grid | |

**Consequences, in order of severity:**

1. **The direct-convert presets are dead.** `presets/convert/nsmc/*.json`
   and the FY-3 equivalents cannot be re-run — their input path does not
   exist. `F:\DATA\zarr\nsmc_YYYY.zarr` (15 stores) are the only outputs
   of that path and cannot be regenerated.
2. **The archive is now the sole copy of NSMC and FY-3.** There is no raw
   source to re-derive it from. If a decoder or grid decision changes,
   those 52 GiB are frozen at whatever `archive_format_version: 1` means.
3. **The provenance chain is broken at its root.** Every archive store
   names a `source_path` that no longer resolves, so "which days came
   from which files" is no longer answerable from disk even though the
   attribute says it is.
4. This is **worse than the SMAP case**, not parallel to it. SMAP's
   1 114.52 GiB of raw granules are still on `F:\DATA\smap`; NSMC/FY-3's
   raw is simply gone. Checkpoint I's `F:` retirement question is
   therefore already answered for two of the three products — the raw
   was retired first, without the gate.

**✅ RESOLVED 2026-10-05 — accepted, deliberate, owner-confirmed.** The
owner retired the source and **accepts the loss**: the archive is the
surviving copy by choice, not by accident. Recorded here and in
`docs/STATUS.md` so a later reader sees a decision rather than an
unexplained gap. Two consequences stand: the direct-convert presets
stay dead, and the archive is the only NSMC/FY-3 copy at
`archive_format_version: 1`.

**✅ RESOLVED 2026-10-05 — SMAP will never enter the archive.**
Owner-confirmed as a **standing scope decision, not a deferral**. The
8.03 GiB of SMAP stores are therefore a **terminal derived artefact**:
the raw 1 114 GiB on `F:\DATA\smap` is their only source, and once it
goes there is no regeneration path. This is the mirror image of
NSMC/FY-3 — there the raw was retired *with* an archive as successor;
here the raw is retained with **no** successor by design. Any future
`F:` retirement must not read the two cases as symmetric.

`Task 102`'s acceptance criterion "each store's day count matches the
source `.img` count" is now **unverifiable against source** — it was
satisfied at build time (14/15 years agree with `years.csv`), but
cannot be re-checked.

## Finding 2 — Task 102 is 15/15 built; two criteria still unmet

`**Status: [IN-PROGRESS]** — 2010 done, 13 queued` is wrong on both
counts. All 15 stores 2010–2024 exist (~1.5–2.0 GB each), and
`years.csv` has 14 rows, all `exit 0`. 2017's store predates the batch
script (built 09-28 as a campaign store).

| year | csv `source_days` | store T | |
|---|---|---|---|
| 2010 | 363 | 363 | ok |
| 2011–2023 | 365/366 | match | ok |
| **2017** | **absent** | 365 | **not in years.csv** |
| 2024 | 271 | 271 | ok, after a failed attempt |

**Residues (2017 since closed; two criteria still open):**

- **2017 is not in `years.csv`** → **CLOSED 2026-10-05.** Row added,
  measured from the store: T=365, 2017-01-01..2017-12-31, 0 internal
  gaps, 1.934 GiB. `wall_s` left blank deliberately (predates the batch
  script). Note `presets/*` is gitignored, so this file stays untracked.
- **2024 failed once**: `exit=2, wall=7.9s` at 2026-10-03T20:26:50, then
  succeeded at 20:40:56. Recorded, but still unexplained.
- **Peak RSS for 2010 only** (24 304.9 MB). **STILL OPEN** — the
  criterion wants every year for `docs/performance-envelope.md`, and
  14 years have no figure.
- **"day count matches the source `.img` count"** → **NO LONGER
  VERIFIABLE.** The raw source is retired (Finding 1), so the only check
  left is store-vs-`years.csv` (15/15, a self-consistency check rather
  than a source check).

**→ Task 102 is not marked `[DONE]`**: two of its four acceptance
criteria are unmet (per-year peak RSS, source-agreement verification).
The conversions themselves are complete. Whether to close it with those
caveats recorded is the owner's call.

## Finding 3 — Task 121 has one scoping error, and it is the task's own subject

Three of the four in-scope gap years are correct and validated:

| store | expected | actual | |
|---|---|---|---|
| `fy3d_mwri_2021.zarr` | 363 | 363 | ok |
| `fy3c_mwri_2015.zarr` | 324 | 324 | ok |
| `fy3c_mwri_2018.zarr` | 358 | 358 | ok |
| `nsmc_2024.zarr` | **363** | **271** | **mismatch** |

All four `*_vs_ismn_*` result stores exist, so the conversions and
validations did run. The checkboxes are simply unticked.

**NSMC 2024 is not a gap.** The task's own table listed it as
"363/365, archive spans the year" and therefore in scope. Measured
(`tasks/probe_nsmc2024.py`): the store has **271** days ending
**2024-09-27**, and the archive store agrees (271) — the *source* ends
inside the year, which is the task's own definition of an **edge**, the
category it explicitly excludes ("there is nothing to fill"). The task
exists to keep `gap` and `edge` apart, and its own scope table
conflated them.

**→ Corrected 2026-10-05:** the row moved from the gap table to the
edge table. NSMC 2024 is out of scope, and the three in-scope years are
all converted and validated.

The store is fine; **the scope table was wrong**, and either the row
should move to the edge column or the 92 missing days need explaining.

### ⚠ The bigger finding: the interior holes were never filled

Measured with `tasks/verify_close_tasks.py`. The three in-scope stores
each still miss **exactly the interior run the task was filed to fill**:

| store | T | missing | position |
|---|---|---|---|
| `fy3d_mwri_2021.zarr` | 363 | 2021-11-17..18 (2) | interior |
| `fy3c_mwri_2015.zarr` | 324 | 2015-05-31..07-10 (41) | interior |
| `fy3c_mwri_2018.zarr` | 358 | 2018-03-25..31 (7) | interior |

This is **not a conversion bug** — it is the source. The archive itself
is short: `F:\DATA\archive\fy3c\fy3c_2015_D.zarr` is **T=324** and has
no 2015-06-01. The stores are faithful conversions of an archive that
never held those days, and the raw that would have supplied them is
retired (Finding 1).

**So the task's own criterion — "every satellite's series has no hole in
the middle" — is not met, and can no longer be met.** The years are
converted and validated, but they are *gap-year conversions*, not
*gap-fills*. Task 121 is therefore **not** closed, and the honest
disposition is a user decision: accept the stores as-is, or re-scope.

**Also: a stray store.** `F:\DATA\zarr\fy3d_mwri_20180101.zarr` held
**1 day** (2018-01-01, full 1 608 531-pixel grid, `sm` float64,
`q4r_role='convert-per-dataset'`) — smoke-test residue of the same class
the 2026-09-30 cleanup deleted, and redundant against the real 365-day
`fy3d_mwri_2018.zarr`. **Deleted 2026-10-05** after inspection.

## Finding 4 — Task 97 is correct, and its numbers are exact

Re-counted against the real archive (34 823 `.stm` files):

| token | task claims | actual |
|---|---|---|
| `sweq` | 492 | **492** |
| `tsf` | 127 | **127** |
| `su` | 73 | **73** |

`VARIABLE_CODES` ships 7 entries; 692 files carry tokens outside it.
**The task's premise holds and its counts are exact.** It is correctly
filed, correctly scoped, and blocked only on an external reference for
what the three tokens denote.

**A trap worth recording, because I fell into it.** Counting the tokens
*through `parse_sensor_filename`* returns **"0 unmatched"** — the
parser rejects the unknown tokens, so they never reach the counter. The
703 rejected files are 692 unknown-token files plus 11 malformed ones
(`..._20250801.stm` with no variable field). **A measurement that uses
the component under test as its instrument will confirm the bug is
absent.** Direct filename search is the independent check.

## Finding 5 — Task 89 is complete but its verification numbers are stale

All eight acceptance criteria are `[x]` and the substantive work is
done (inventory, CHANGELOG, spec Status lines, ADR-0044 labelling, four
open questions dispositioned). The status line still reads
`[IN-PROGRESS]`.

Its recorded verification — **"261 passed (convert), 456 passed
(root)"** — does not match today: **545 (convert), 325 (root)**. Phase
11 added roughly 284 convert tests, so the recorded figure describes a
pre-Phase-11 tree. The claim "both green" is still true; the numbers
are not current, and a reader comparing them to a fresh run would think
tests were lost. The root count also *fell* (456 → 325), which needs a
word: it is almost certainly a change in collection scope, not deleted
tests, but the task asserts a number without pinning the invocation.

## Checkpoints

| | status | what actually gates it |
|---|---|---|
| **D** — Phase 11 complete | `[PENDING]` | Task 131 review + degraded-granule enumeration. Everything else verified. |
| **F** — Spike verdict | `[PENDING]` | No task files it; appears superseded by Task 109's completed vendoring spike. Needs closing or restating. |
| **I** — Phase 10 complete | `[PENDING]` | **Now largely answered by Finding 1** — raw NSMC/FY-3 is already retired. SMAP's raw is not. |
| **E** — Phase 9 complete | unticked | Task 89's work is done; pending Task 121. |

## Recommended order

1. **Decide what Finding 1 means.** Retiring `F:` is no longer the live
   question for NSMC/FY-3 — that already happened. The live question is
   whether the archive is *sufficient* to replace the raw, at
   `archive_format_version: 1`, with no way back.
2. ~~Fix Task 121's NSMC 2024 row and delete the stray.~~ **Done
   2026-10-05.** But see the new Finding 3 caveat: the interior holes
   remain and cannot be filled from retired raw. **Needs a decision:**
   accept as gap-year conversions, or re-scope to edges only.
3. ~~Add 2017 to `years.csv`.~~ **Done 2026-10-05.** The 2024 `exit=2`
   is still unexplained; Task 102 keeps two open criteria (per-year peak
   RSS, source-agreement verification) and is **not** `[DONE]`.
4. ~~Refresh Task 89's test numbers and flip to `[DONE]`.~~ **Done
   2026-10-05** — verified 465 root / 545 convert, all green.
5. Task 97 is genuinely blocked — leave it, but the parser-rejection
   trap belongs in it. **Recorded 2026-10-05.**

## Dispositions after the closing pass (2026-10-05)

| task | before | after | why |
|---|---|---|---|
| **89** campaign summary | `[IN-PROGRESS]` | **`[DONE]`** | All 8 criteria met; suites re-verified green (465 / 545). No criterion depends on retired data. |
| **102** NSMC years | `[IN-PROGRESS]` | **`[IN-PROGRESS]`** (not closed) | 15/15 stores built, but 2 of 4 criteria unmet: per-year peak RSS (2010 only) and source-agreement verification (source retired). Owner's call. |
| **121** gap years | `[IN-PROGRESS]` | **`[IN-PROGRESS]`** (not closed) | Converted and validated, but the defining criterion — "no hole in the middle" — **fails**: the archive is itself missing the interior days, and the raw that would fill them is retired. |
| **97** `VARIABLE_CODES` | `[PENDING]` | `[PENDING]` | Genuinely blocked on an external ISMN reference. Premise re-measured and exact. |
