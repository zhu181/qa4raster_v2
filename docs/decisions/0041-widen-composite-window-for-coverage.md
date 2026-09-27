---
status: ACCEPTED
date: 2026-09-27
source-of-truth: specs/SPEC-convert.md § Resolved Decisions #9 and rev G
---

# ADR-0041: widen the FY-3 composite window to raise usable overlap

## Context

Task 65's re-run produced correct pairwise metrics for only 41 232 of
1 608 531 land pixels (2.6 %) on the 2017-01-01..07 window, and nothing
at all for tcol. Task 71 was filed to raise that yield. The investigation
established that neither `align` nor the regrid/mask step is at fault:
coverage comes from the source instrument masks, and the limit is the
complete-case rule meeting daily swath mosaics whose gaps reshuffle.

`composite_window_hours` was **unset in every preset**, so it sat at its
12 h default — and it is a **half-width**, and every swath's `obs_time` is
the *filename midnight* (`_parse_date` never reads the real overpass
time-of-day). A 12 h half-width therefore matches only the same day's
file. The FY-3 path was performing a regrid, not a composite.

All figures below are the `sm` variable, measured 2026-09-27 from the
converted stores over the window. **Measurement note:** the SMAP store
holds two data arrays, `qual` and `sm`, and zarr's `array_keys()` order is
**not stable across processes**. An earlier pass of this very
investigation selected "the first data array" and therefore measured
`qual` for SMAP, producing a spurious 22.2 % union figure and a wrong
pair table. Every number here names `sm` explicitly, which is the
variable every validate config selects. Anything reading a convert store
must select its variable by name, never by position.

**Per-product coverage** (of 1 608 531 M09 land pixels):

| product | union (≥1 day) | 7 days |
|---|---|---|
| NSMC | 1 364 848 (84.9 %) | 1 027 779 |
| FY-3C | 1 377 425 (85.6 %) | 52 899 |
| FY-3B | 1 377 287 (85.6 %) | 24 775 |
| SMAP | 1 165 517 (72.5 %) | 1 648 |

**Co-valid days per pixel, no compositing**:

| pair | ≥1 | ≥3 | ≥5 | ==7 |
|---|---|---|---|---|
| NSMC × FY-3C | **1 321 109** | 1 229 380 | 539 034 | 41 232 |
| NSMC × FY-3B | 1 319 956 | 1 273 954 | 333 634 | 17 010 |
| NSMC × SMAP | 1 139 791 | 711 032 | 8 711 | 1 198 |
| FY-3C × SMAP | 1 053 502 | 119 228 | 2 981 | **0** |

**Yield after compositing, pixels with ≥5 co-valid targets**, by
half-width `W` (mean multiplicity = how many targets share an average
source day, i.e. the pseudo-replication a wider window buys):

| `W` | multiplicity | NSMC×FY-3C | NSMC×FY-3B | NSMC×SMAP | FY-3C×SMAP |
|---|---|---|---|---|---|
| 0 h | 1.00 | 539 034 | 333 634 | 8 711 | 2 981 |
| **24 h** | **2.71** | **1 255 485** | **1 239 301** | **1 002 313** | **898 822** |
| 48 h | 4.14 | 1 314 709 | 1 311 904 | 1 031 515 | 1 040 232 |
| 72 h | 5.29 | 1 317 048 | 1 316 926 | 1 044 622 | 1 052 385 |
| 96 h | 6.14 | 1 324 443 | 1 324 377 | 1 140 438 | 1 120 013 |
| 120 h | 6.71 | 1 324 871 | 1 324 809 | 1 140 530 | 1 120 730 |

> ⚠️ **This table is a symmetric-composite simulation and OVERSTATES the
> SMAP rows.** It was built by compositing *both* sides of each pair, but
> `composite_window_hours` is only read by `geo_raster_file`'s
> `geotiff_strip` path. NSMC (`envi_bsq`) and SMAP (`hdf5_smap`) have no
> composite step, so **only the FY-3 side changes**. The true measured
> outcome is in the next table. The simulation is retained because it
> correctly predicts the FY-3 × FY-3 and dense-side cases and because it
> is what established that 24 h is the knee — but it must not be quoted
> as the effect of the change.

**True measured effect, re-converting FY-3C and FY-3B at 24 h** (NSMC and
SMAP stores untouched, as they must be):

| pair | ≥5 before | ≥5 after | × | ==7 before | ==7 after | × |
|---|---|---|---|---|---|---|
| NSMC × FY-3C | 539 034 | **1 162 091** | 2.16 | 41 232 | **648 990** | 15.7 |
| NSMC × FY-3B | 333 634 | **1 171 318** | 3.51 | 17 010 | **367 260** | 21.6 |
| NSMC × SMAP | 8 711 | 8 711 | 1.00 | 1 198 | 1 198 | 1.00 |
| FY-3C × SMAP | 2 981 | 5 558 | 1.86 | **0** | **0** | — |

**Two further facts, both measured rather than argued.**

**The lever cannot help sat × SMAP.** NSMC × SMAP is *completely*
unchanged — neither side is a swath product. FY-3C × SMAP moves only 1.86×
because it is limited by SMAP's own 5-day sparsity, and its all-7
intersection stays **0**, so the latitude ceiling still binds exactly as
before. Compositing a swath fills *spatial* gaps; it cannot fill a daily
product's temporal gaps.

**A wider window is a poor trade under one-sided compositing.** A/B
re-conversion of FY-3C at 48 h gives 1 266 713 (a further **+9 %** on the
metric-relevant ≥5 count) but raises multiplicity from 2.71 to **4.14**
(+53 %). 24 h is kept.

Both tables were measured by compositing the already-regridded `(T=7, N)`
stores, which is arithmetically identical to compositing the swaths: the
regrid has already placed each day's observations on the destination
grid, and the composite is a mean over the selected days.

**Two of Task 71's own premises did not survive contact with the code.**

**First, its recommended lever is blocked.** Task 71 recommended
"compositing the window into one (or 2–3) target timesteps → ~1 321 109
pixels". That table predates ADR-0039, which set
`MIN_VALID_TIMESTEPS = 5`. Collapsing `T` to a single target leaves
**exactly one** co-valid pair, below the floor, so it yields *no metric at
all*; and even with the floor removed it yields no correlation, since
Pearson over one pair is undefined. The 1 321 109 figure is real — it
reproduces exactly as NSMC × FY-3C "≥1 day" — but it is the count of
pixels where compositing *would* produce a single pair, not a count of
pixels that would be scorable. Collapsing `T` and keeping the floor are
mutually exclusive.

**Second, its `n ≥ 5` row is already delivered.** ADR-0039 landed that
lever; the satellite × satellite re-run measures **543 623** pixels with
at least one metric, against the table's `n ≥ 5 → 539 034` (cmp0) plus
8 711 (cmp1) less 4 122 overlap. The pairwise yield problem for
NSMC × FY-3C is substantially solved already; what compositing adds is
the all-7 and near-complete cases (15.7× there), not the ≥5 floor case.

**The FY-3 latitude ceiling is real and was re-verified on `sm`.** FY-3C
and FY-3B have **0** finite pixel-days above 60 °N (of 1 291 080 each),
while NSMC has 48 002 and SMAP 56 822. FY-3C's all-7 set tops out at
**57.89 °N**; SMAP's all-7 set runs **58.82–72.15 °N** (Fennoscandia /
W Siberia). The two are disjoint by 0.93°, so `FY3C-all7 ∩ SMAP-all7 == 0`
is geography, not a config error. This is inherent to the FY-3 product —
its GeoTIFF carries data only in rows 321..1454 of 1800 — and no
temporal lever can change it.

## Decision

**Widen `composite_window_hours` to 24.0 h** — a ±1-day half-width, so
each of the 7 target timesteps averages up to three days — keeping
`T = 7`. Set explicitly in the FY-3 presets rather than left implicit at
the 12 h default, with the temporal trade recorded at the config site.

**Why 24 h specifically.** It is the knee of the measured curve. In the
symmetric simulation for NSMC × FY-3C it reaches 1 255 485 of the
1 324 871 any-window maximum — ~95 % — at the *lowest* multiplicity on
offer (2.71), and the A/B re-conversion at 48 h confirmed the trade is
poor: +9 % on the metric-relevant count for +53 % multiplicity. 24 h is
the smallest widening that delivers the gain, and the whole point of the
trade recorded below is to spend as little temporal resolution as
possible.

**What it actually delivers** (one-sided, as implemented): NSMC × FY-3C
goes from 539 034 to **1 162 091** pixels at ≥5 co-valid targets (2.16×),
and from 41 232 to **648 990** at all seven (15.7×). NSMC × FY-3B goes
from 333 634 to **1 171 318** (3.51×). The gain is concentrated exactly
where the workflow was weakest — the near-complete-coverage cases that
the complete-case rule was discarding.

**What it does not deliver, stated plainly.** It does not help
sat × SMAP: NSMC × SMAP is unchanged and FY-3C × SMAP moves only 1.86×,
because SMAP and NSMC are daily products with no composite step, and
FY-3C × SMAP's all-7 intersection stays **0** behind the latitude
ceiling. This lever fills a swath product's *spatial* gaps; it cannot
fill a daily product's *temporal* gaps. Raising sat × SMAP would need a
different lever on the SMAP side, which is out of scope here.

- `T` is unchanged, so ADR-0039's floor still applies and correlations
  stay defined. This is the decisive property: it is the only large lever
  compatible with the floor as it stands.
- It fills exactly the gap the investigation identified — the orbit
  reshuffle. FY-3C's consecutive-day Jaccard is 0.53–0.56 and its
  reshuffle is a ~5-day near-repeat, so a pixel missed today is very
  likely covered within a day or two. A wider window converts that
  temporal redundancy into spatial coverage.
- It is a **config-only** change. `temporal_composite` already accepted an
  arbitrary `window_ns` and `target_times_ns`; no code path changes.
- Because both the swath times and the targets are midnight-stamped, the
  operation is purely temporal — no sub-daily timing is involved.

**The contract this changes is disclosed, not hidden.** A "daily" value
at a 24 h half-width is the mean of that day and its two neighbours, not a
snapshot of that day. Metrics computed *across* timesteps — every
correlation, and Theil-Sen stability — describe the smoothed series, and
consecutive targets share 2 of their 3 source days, so correlations are
inflated by construction relative to daily data. That is a deliberate
trade of temporal resolution for spatial coverage. It is recorded in
`SPEC-convert.md` Resolved Decision #9, at the config site, and in the
examples README.

## Alternatives considered

### Collapse `T` to 1–3 target timesteps (Task 71's own recommendation)

- Pros: the largest raw number in the table (1 321 109); no smoothing of
  the within-window axis is needed because there is no within-window axis.
- Cons: **incompatible with ADR-0039's five-pair floor.** One target
  leaves one co-valid pair → no metric, and no correlation even if the
  floor were dropped. Adopting it means reversing, two commits later, the
  floor ADR-0039 deliberately set.
- Rejected: the two levers contradict each other, and this one is both
  weaker (no correlations) and more expensive. Recorded here because
  Task 71 explicitly asked for the rejected alternative to be documented.

### A wider window (48–120 h)

- Pros: more yield; 48 h reaches 1 314 709.
- Cons: each step buys less than the last while raising multiplicity
  (4.14 at 48 h, 6.71 at 120 h). At 120 h the interior targets already
  average the whole window, largely averaging away within-week
  variability.
- Rejected as the default: 24 h captures ~95 % of the achievable yield at
  the least smoothing. A caller who wants the extra 5 % can raise the
  option deliberately, and the documented trade tells them what it costs.

### Lower `MIN_VALID_TIMESTEPS`

- Pros: unlocks the 1 321 109-pixel end of the table directly, and is a
  one-constant change.
- Cons: a metric-semantics change needing its own ADR, immediately after
  ADR-0039 chose 5 for a reason (it hides silent sample starvation).
  Lowering it to accommodate a collapsed axis would trade away the
  guarantee to buy pixels.
- Rejected for now, not permanently. If a future run needs single-pair
  `bias` / `rmsd` on composited targets, that is a separate decision which
  must state that correlations are unavailable, not merely unpinned.

### Lengthen the *conversion* window (more days) without widening the composite

- Pros: more source data; enlarges the available-case sample.
- Cons: with a ~5-day orbit near-repeat, adding days makes all-`T`
  coverage **strictly harder** — the complete-case intersection can only
  shrink as more days are required to be mutually valid.
- Rejected, and recorded as a rule: a longer conversion window is not a
  coverage fix. It is only a larger sample for the available-case rule.

### Add the FY-3B `"A"` pass or FY-3D for independent geometries

- Pros: raises per-day coverage with **no** metric-semantics change, since
  it fills spatial gaps rather than smoothing time. FY-3B's `"A"` pass
  already exists on disk (366 files for 2017) and `convert_fy3b_2010.json`
  already selects it.
- Cons: improves FY-3B, not FY-3C, and cannot touch the FY-3 latitude
  ceiling, which is what makes FY-3C × SMAP's all-7 intersection empty.
- Not rejected, deferred: complementary rather than alternative, and its
  yield gain should be measured before it is committed.

## Consequences

- Positive: raises usable overlap for every FY-3 comparison without
  touching the metric kernel, the floor, or any public API. The change is
  a config value plus its documentation.
- Positive: **the near-complete-coverage cases are recovered** — the
  all-7 intersection for NSMC × FY-3C rises 15.7× (41 232 → 648 990).
  These are precisely the pixels the complete-case rule was throwing away.
- Positive: `T` stays 7, so every existing consumer, the `(T, N)` shape,
  the time axis, and the alignment contract are unaffected.
- Positive: the previously-implicit 12 h default is now explicit and
  documented at the config site, so the "regrid, not a composite"
  confusion cannot recur silently.
- Negative: **it does not help sat × SMAP.** NSMC × SMAP is unchanged at
  8 711 and FY-3C × SMAP stays at **0** for all seven days behind the
  latitude ceiling. Anyone reading the symmetric simulation table as the
  expected outcome will be badly misled; that is why the corrected table
  sits beside it with an explicit warning.
- Negative: **the temporal meaning of every FY-3 timestep changes.** A
  value at day `d` becomes a mean over days `d-1 … d+1`. Correlation and
  stability metrics now describe a smoothed series with shared source
  data across neighbouring targets, so their values are **not comparable**
  to the pre-ADR-0041 satellite × satellite numbers and are likely
  inflated. Pairwise `bias` / `rmsd` / `ubrmsd` stay interpretable but
  their magnitude is damped.
- Negative: **no satellite × satellite pinned value survives unchanged.**
  Unlike ADR-0040, this deliberately moves them; the re-run reports the
  new counts rather than asserting parity.
- Negative: FY-3C × SMAP remains structurally **0** above ~57.89 °N. The
  ceiling must be respected by any regional validation plan.
- Watch for: a window this wide means a 7-day series has targets that are
  no longer independent. The multiplicity is recorded (2.71) precisely so
  that a later reader can judge whether a correlation from this data is
  defensible; it should be quoted alongside any such result.
- Watch for: `composite_window_hours` can only select days `convert`
  actually read, so widening it past the configured date range has no
  further effect.
- Watch for: selecting a variable by position in a convert store is
  unsafe — `array_keys()` order is not stable when a store has more than
  one data array (SMAP's `qual` / `sm`). Always select by name. Repo code
  is already safe (every `array_keys()` loop filters by an explicit name
  or prefix), but ad-hoc analysis scripts are not.

## Cross-references

- `specs/SPEC-convert.md` § Resolved Decisions #9 and rev G
- `docs/decisions/0039-pairwise-available-case-min-five.md` — the
  `MIN_VALID_TIMESTEPS` floor that blocks the collapse-`T` lever
- `docs/decisions/0040-bare-date-end-bound-is-end-of-day.md` — the window
  fix these counts were measured under
- `tools/convert/src/next_qa4raster_convert/grids/regrid.py` —
  `temporal_composite`, unchanged
- `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py` —
  the `geotiff_strip` call site
- `tasks/todo.md` — Task 71 (this decision), Task 65
