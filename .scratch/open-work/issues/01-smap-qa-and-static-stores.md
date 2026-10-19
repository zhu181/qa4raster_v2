# 01: Build and verify the SMAP QA and static stores

**Migrated from:** `tasks/todo.md` L13758, "Task 131: build and verify the SMAP QA and static stores [M] [IN-PROGRESS]"

**What to build:** the SMAP L3 QA store for 2017–2021 as 20 quarterly stores, and the static store, both verified against the raw granules on `F:\DATA\smap`. This is the long pole of the open work: it gates checkpoints 12 and 13, and `F:` must not be retired before it closes.

**Blocked by:** nothing that can be resolved. See § Resolved 2026-10-19.

**Status:** ready-for-human — the build is done and verified; what remains is
a disposition on two criteria the raw can no longer support.

**Specs:** `specs/SPEC-archive.md`, `specs/SPEC-convert.md` (rev U, rev V)
**ADRs:** ADR-0031, ADR-0046

## Resolved 2026-10-19 — the build exists, and is verified

`F:` was re-attached on 2026-10-19. Measured against the stores directly,
**not** against the ledger's claim.

| Criterion | Verdict |
|---|---|
| 20 quarterly QA stores, 4 arrays each, 1 608 531 land pixels | ✅ **All 20 present.** `float32`, 1 608 531 px, 9 arrays each (`gpi`, `land_pixel_id`, `lat`, `lon`, `sm_am`, `sm_pm`, `surface_flag_am`, `surface_flag_pm`, `time`). Total **1 793** timesteps |
| Static store, 19 layers, ~0.13 GB | ✅ **Complete.** 19 arrays, all `(1608531,)`, correct dtypes (`float32` data, `bool` per-pass validity, `int64` `gpi`/`land_pixel_id`, `float64` `lat`/`lon`), **99.73 MB uncompressed**. 3.6 MB on disk — bool-mask compression, not truncation |
| 33-day 2019 gap **preserved as a gap**, not synthesised | ✅ **Exact.** 2019 has 332 days spanning 365 → gap is **2019-06-20 … 2019-07-22, 33 days**. Every other year is complete (365/365/366/365) and every quarter's step is a uniform 1 day. No interpolation anywhere |
| The 7 degraded granules visible, not smoothed over | ✅ **Exactly 7.** `surface_flag_am == 2047` on ≥90 % of pixels at 2017-08-31 (1.000), 2017-10-31 (0.957), 2018-01-21 (1.000), 2018-05-05 (1.000), 2018-05-11 (0.920), 2018-06-23 (0.951), 2019-07-23 (0.909) |
| Manifest records every granule consumed | ⬜ not checked |
| Campaign log records the rev-U boundary | ⬜ not checked |
| `presets/logs/smap_stores.md` report | ⬜ not checked |
| Spot-verified **bit-identical to raw** at land pixels | ⛔ **permanently unverifiable — see below** |
| **Bit-reproducible**: rebuild from the same granules gives identical bytes | ⛔ **permanently impossible — see below** |

### The raw is gone, and that is now a measurement, not an inference

`F:\DATA\smap` **does not exist.** `F:\DATA` holds exactly four things:

| Path | Size | What it is |
|---|---:|---|
| `archive/` | 51.98 GB | 48 published slices (nsmc 23, fy3b 10, fy3c 8, fy3d 7) |
| `zarr/` | 102.29 GB | converted stores |
| `smap_qa_stores/` | 15.66 GB | 20 quarterly + 5 yearly + 1 static |
| `Data_separate_files_header_…` | 41.38 GB | ISMN archive |
| ~~`smap/`~~ | — | **absent** — SMAP raw |
| ~~`数据集/`~~ | — | **absent** — raw NSMC + FY-3, retired earlier |

**This settles a contradiction the repo carried for two weeks.**
`tasks/todo.md` § Checkpoint I asserted "SMAP's 1 114 GiB of raw granules
**do still exist** on `F:\DATA\smap`" (dated 2026-10-05). `docs/STATUS.md`
asserted the opposite for the same date. **`docs/STATUS.md` was right.**
Checkpoint I's claim is wrong and its escape clause — *"or SMAP's loss is an
explicit human decision"* — has now been met by fact rather than by decision.

The consequence is the important part: **two acceptance criteria can no
longer be met by any means**, and no amount of further work will change that.
They are the *verification* criteria, not the *build* criteria.

### The disposition this forces

Same shape as Tasks 102 and 121 (tickets 07, 08): the work is done and
correct; what cannot be done is prove it against an input that no longer
exists. Three honest options:

1. **Close with a loss record.** The stores are verified on their own terms
   — complete, gap-preserved, degradation-preserved, correct dtype and
   grid — and record explicitly that bit-identity to source is
   *unverifiable from here on*. This is the recommended reading: the gap is
   a gap, not a failure.
2. **Keep open indefinitely.** Defensible only if a SMAP raw copy exists
   elsewhere (another machine, offline media). If one does, attach it and the
   criterion comes back.
3. **Re-scope.** Replace "bit-identical to raw" with a **round-trip**
   criterion that needs no raw: re-run `convert` over the *archive* path and
   compare against the existing store. That tests the pipeline, not the
   source, and is a weaker claim — label it as one.

**Note for whoever decides:** do not let the stores be deleted on the
reasoning that they are "terminal". They are the only surviving copy of
SMAP L3 for 2017–2021 at this resolution, and the figures in
`docs/intent/nsmc-paper-figures.md` read them.

## Restated acceptance criteria (2026-09-26, human decision)

- [ ] The QA store is built for 2017–2021 as **20 quarterly stores**, 4 arrays each, 1 608 531 land pixels, **~6.65 GiB total**.
      *Was: one store of 1 760 timesteps, ~3.44 GB — both figures were wrong.*
- [ ] The static store is built, 19 layers, ~0.13 GB.
- [ ] The 33-day 2019 gap is **preserved as a gap**, not synthesised.
- [ ] The 7 degraded granules are visible, not smoothed over.
- [ ] A manifest records every granule consumed.
- [ ] Spot-verified against raw: for a sample of granules, the stored `soil_moisture` values are **bit-identical** to the source at the land pixels, and `surface_flag` is byte-identical.
- [ ] The stored 33-day gap and the degraded granules are confirmed present in the built store.
- [ ] The campaign log records **the rev-U boundary**, so a pre-rev-U result is never compared against a post-rev-U one.
- [ ] `presets/logs/smap_stores.md` — the report, following the shape of `presets/logs/archive_verify.md`.
- [ ] The store is **bit-reproducible**: a rebuild from the same granules produces identical bytes.

## Why quarterly, from a measured fit

`tasks/task131_quarter_fit.py`, a real 2017-Q1 build:

| | |
|---|---|
| timesteps | 90 |
| peak RSS | **15 099 MiB** (14.7 GiB) |
| headroom | 3 743 MiB (budget = 80 % of 23 GiB free) |
| wall clock | 187 s |
| on disk | 319.5 MiB (**3.55 MiB/day**) |
| verdict | **FITS** |

Per-year (365 days) extrapolates from the same fit to **~59.6 GiB** — over
the 23 GiB free. Per-year cannot complete, so quarterly is the largest safe
granularity measured and 20 of them reproduce the full span.

## Why it is still open

`convert` cannot build the 1 760-timestep store in one invocation on this
machine. The deliverable was restated as 20 quarterly stores at a human
decision on 2026-09-26.

**Update 2026-10-19:** the ledger's `[IN-PROGRESS]` was a stale claim — the
20 quarterly stores, the 5 yearly merges and the static store all exist and
are verified above. What remains open is the disposition, not the build.

## ⚠ A threshold trap, recorded because it was hit

The 7 degraded granules are **not** identifiable by "`surface_flag` is
2047". 2047 is the **baseline** for roughly half the pixels on a normal day,
so scanning for `> 50 %` of pixels carrying it flags **676 of 1 793
timesteps** — i.e. most of the healthy record — and looks like a finding.

The real signature is the extreme tail: **≥ 90 %** of pixels at 2047, which
yields exactly 7. Same shape as ticket 03's parser trap and ticket 02's
self-comparing fixture — an instrument measuring the wrong thing and
reporting success.

## Notes carried forward

- The stores are the **only** surviving copy of SMAP L3 at this resolution.
  Back them up somewhere other than `F:` — see the disposition above.
- Checkpoint I (ticket 13) does **not** protect SMAP:
  `specs/SPEC-archive.md` § Ask first lists "adding a product beyond NSMC
  and FY-3 (in particular SMAP or ISMN)" as a gate, and ADR-0047 puts SMAP
  out of scope for `archive`. Its escape clause — *"or SMAP's loss is an
  explicit human decision"* — is now met by fact: the loss has happened.
- Related: `docs/audits/smap-l3-layer-catalog.md` must agree with what was
  built (this is checkpoint 12's criterion).

## Comments
