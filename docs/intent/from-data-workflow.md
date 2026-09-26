# `from_F_DATA` — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2026-09-26.
> This document records **why** we're doing this, not **how** —
> implementation details belong in the spec and architecture docs.
> Sibling of [`next-qa4raster.md`](next-qa4raster.md): that doc records
> why the library exists, this one records what "the workflow works"
> means for the real `F:/DATA` archives.

## Outcome

**One overlapping window in which all three workflow shapes produce real
metrics end-to-end:**

1. **satellite × satellite, pairwise** — e.g. SMAP × FY-3C, NSMC × FY-3B.
2. **satellite × satellite, triple collocation** — any three of the
   co-occurring satellites, no in-situ input.
3. **satellite × ISMN, per-station** — the in-situ cross-validation the
   calibration/validation literature actually reports.

The `examples/from_F_DATA/` configs stop being structural smoke tests and
become runnable end-to-end: `convert` → `align` → Rust kernel → non-empty
metric arrays.

## Window

**2017-01-01 .. 2017-01-07** — a confirmed 4-way archive overlap:

| Dataset | On disk for that window |
|---|---|
| SMAP L3 SPL3SMP_E | 7 daily dirs (`F:/DATA/smap/2017.01.0{1..7}`) |
| FY-3B MWRI | 7 GeoTIFFs (pass A) |
| FY-3C MWRI | 7 GeoTIFFs (pass D) |
| NSMC / ESA CCI | 7 ENVI `.img` |
| ISMN COSMOS | present (extract is bbox-limited to 56 stations) |

Seven days is enough for correlations (n = 7 matched timesteps per pixel)
and for tcol (three satellites co-occurring), while keeping the `convert`
cost around 70 minutes instead of the ~4.3 hours a full month would take.
**Widening to the full month later is a one-number change**, so the month
is deliberately deferred rather than rejected.

Why this window rather than the existing smoke days: the previous
per-dataset smoke configs target four mutually disjoint days
(FY-3B 2010-11-11, FY-3C 2017-01-01, FY-3D 2018-01-01, SMAP 2017-06-28),
so at most one pair can ever overlap. January 2017 is the first window
where all four satellites plus ISMN are present simultaneously.

## User

The author, producing numbers good enough to write up — a validation
table of SMAP / FY-3 / NSMC against in-situ stations, plus satellite
inter-comparison. Not a smoke test, not a demo. Same `F:/DATA` Windows
machine, same local-compute profile as
[`next-qa4raster.md`](next-qa4raster.md).

## Why now

The blocking sequence has fully inverted during this work:

- **`convert` is fixed and verified.** The destination grid is a frozen,
  SMAP-derived asset (1 608 531 M09 land pixels); all five raster stores
  now share one bit-identical `lat`/`lon` axis with
  `gpi == land_pixel_id == asset ids`, and the SMAP store's values are
  bitwise identical to a direct HDF5 read at the land pixels
  (849 173 finite on the smoke day, up from 110 827 under the
  misindexing bug). Two genuinely-broken read paths were fixed to get
  here.
- **Satellite × satellite already works.** FY-3C × NSMC on 2017-01-01
  ran `align` → kernel and wrote 780 999 finite `bias` / `rmsd` /
  `ubrmsd` (mean bias −0.0054, mean rmsd 0.019 m³ m⁻³). Nothing in the
  sat×sat path needs fixing.
- **Satellite × satellite is therefore coverage-limited, not
  mechanism-limited.** Of the 10 possible smoke-store pairs, exactly one
  overlaps, for exactly one timestep — which is why `pearson_r` /
  `spearman_r` are structurally all-NaN and sat×sat tcol is impossible
  today.
- **`align` is the only remaining code blocker.** `_check_grid` demands
  bit-identical `lat`/`lon` arrays and `write_aligned_pair` maps the
  comparison positionally. That is correct for two raster stores and
  wrong for a point set against a raster, so all three ISMN-referenced
  validate presets die identically with
  `ValueError: Reference and comparison must share the same lat grid`.

## Success

- **(a) sat × sat pairwise** produces non-NaN `pearson_r` / `spearman_r`,
  not just `bias` / `rmsd` / `ubrmsd` — i.e. genuinely ≥2 matched
  timesteps per pixel.
- **(b) sat × sat tcol** produces values from three co-occurring
  satellites with no in-situ input.
- **(c) sat × ISMN** produces per-station metrics via the
  `land_pixel_id` join.
- **(d) No regression.** The raster × raster path behaves exactly as it
  does today, byte-for-byte, including the strict identical-grid check
  and positional mapping.
- **Evidence standard:** each shape demonstrated on the real `F:/DATA`
  archives with reported finite-value counts and metric ranges, not just
  a green exit code.

## Constraints

- **The layer is `align`.** When both sides carry `land_pixel_id` *and
  their grids differ*, match on that id (`searchsorted` on the id
  arrays). When the grids are bit-identical, today's positional path is
  left untouched. That asymmetry is deliberate: it is what makes (d) a
  guarantee rather than a hope.
- **`convert` and `validate` logic are not the problem.** The ISMN
  convert already writes the snapped `land_pixel_id` per station and
  every satellite store already records which pixel each column is, so
  the join keys already exist.
- **rev-D #8 of `SPEC-convert.md` forbids the alternative fix.** Emitting
  ISMN on the full 1 608 531-row shared grid would collapse station ×
  network × depth, which that decision exists to prevent. Design A
  (join on id) is therefore architecturally forced, not merely preferred.
- **Result shapes stay put.** Satellite stores stay sparse over
  1 608 531 pixels. ISMN result N = **one row per station**, with
  `gpi` the `stable_gpi` station hash and `lat`/`lon` the station
  coordinates. Multiple stations snapping to one pixel stay distinct
  rows (56 COSMOS stations → 51 unique pixels, and the real archive will
  be denser).
- **No Rust kernel change, no per-metric contract change.** The alignment
  fix is upstream of the kernel; metric semantics are untouched.
- **One snapped pixel per station.** No footprint averaging, no point →
  pixel upscaling.

## Out of scope

- **Converting the full archives** (multi-year, all ISMN networks, all
  satellites). That is a separate, much longer job with its own choices
  about years and networks. The 7-day window is a miniature of it.
- **ISMN as a *comparison* against a raster reference.** In-situ stays
  the reference. The mirror direction means *subsetting* the 1.6 M-pixel
  reference down to station pixels rather than broadcasting the station
  set up, which is a materially different `align` contract and is
  deliberately not designed in here.
- **Footprint / neighbourhood averaging**, or otherwise upscaling point
  measurements to a 9 km pixel's area.
- **Changing `convert`'s decision that ISMN is not regridded.** ISMN
  keeps its station-row grid; only satellite datasets are re-gridded onto
  the M09 land grid.
- **New metrics.** The result schema and the per-metric reference
  classification are already settled and are not part of this.

## Notes carried from the interview

- **The wide-range ISMN convert is a superset, not a requirement.**
  Consolidating the satellites onto January 2017 means only
  2017-01-01..07 is *needed* from ISMN. The wider store (spanning
  2010–2018, as chosen) costs essentially nothing extra because the
  ~14-minute walk of all 38 097 ISMN headers dominates either way, and
  it leaves other days checkable without a re-run. Recorded so the wider
  store is not later mistaken for a requirement.
- **The `align` change alters a documented public-surface guarantee.**
  `SPEC-align.md` § Public Python Surface currently specifies that
  `reference_driven` *raises* `ValueError` when the two grids differ, and
  documents that behaviour as intentional
  ("both inputs come from `convert` already on the SMAP grid"). The
  id-join path therefore needs a spec revision plus an ADR, not just a
  code change.

## Handoff

Downstream of this intent doc:

1. **Spec revision + ADR** — `SPEC-align.md` gains the id-join contract;
   a new ADR records why point-vs-raster matching belongs in `align`
   rather than `convert`. Also correct `SPEC-convert.md`'s Objective
   (§ Objective, "every convert output is on the same grid and indexed
   by the same land-pixel ordering"), which is true for the four
   satellite readers and false for ISMN — its grid is station rows. The
   rev-F `.q4r/land_mask.json` wording already carries the ISMN
   exception, so the two places now disagree with each other.
2. **Config updates** — the `from_F_DATA` convert configs re-pointed at
   2017-01-01..07; one sat × sat pairwise, one sat × sat tcol, and the
   ISMN-referenced validate configs made runnable.
3. **`planning-and-task-breakdown`** — a fresh task block; all 58 v1
   tasks in `tasks/todo.md` are `[DONE]`.
4. **`incremental-implementation`** — the `align` id-join, proven by the
   three shapes on the real archives.
