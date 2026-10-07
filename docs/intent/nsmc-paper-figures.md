# NSMC data-quality paper figures — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2026-10-06.
> This document records **why** these figures exist and **what they must
> show** — not **how** they are produced. Implementation belongs in the
> relevant spec and in `tasks/todo.md`.
>
> Supersedes nothing. Sits alongside [`full-archive-validation-campaign.md`](full-archive-validation-campaign.md)
> (which produced the result stores these figures read) and
> [`smap-qa-stores.md`](smap-qa-stores.md) (which produced the SMAP inputs).

## Outcome

Reproduce the supplementary figures for a paper evaluating **NSMC data
quality**, from the q4r zarr result stores in this repo.

The science already exists at `D:\1_Sources\qa4sm_supplementary`, written
against **QA4SM NetCDF** outputs. This work ports the *science* — the
panels, the predictors, the filtering rules, the figure conventions — onto
the q4r zarr format. **The code is not ported, and `qa4sm_reader.plot_all`
is not vendored.** Its panel *types* are reproduced against zarr.

Five figure families:

| # | Figure | Window | Status |
|---|---|---|---|
| 1 | Global NSMC vs SMAP map | 2017–2021 | values verified current (provenance retired); optional hygiene re-run |
| 2 | NSMC and FY-3 vs ISMN | **full length, 2002–2024** | **blocked** — no full-length validation exists, archive or not |
| 3 | NSMC and SMAP vs ISMN — pairwise **and** tcol | 2017–2021 | values verified current; optional hygiene re-run |
| 4 | Grouped comparison by ISMN metadata | 2017–2021 | values verified current; optional hygiene re-run |
| 5 | Random-forest attribution | 2017–2021 | values verified current; optional hygiene re-run |

"Values verified current" means the NSMC convert stores were measured to be
value-identical to what the archive produces today — see the resolved
provenance section. The optional re-run is about the stores predating rev U,
not about the numbers being wrong.

## User

The author of the paper. Single consumer; the figures are the deliverable,
not a dashboard or a service.

## Why now

The result stores exist and are **verified** —
`scripts/audit_campaign_inventory.py` re-derives all 278 recorded metric
cells from the arrays they summarise, with 0 drift. The `aggregate_by_station`
resolver bug that made ISMN-as-reference aggregation fail is fixed
(`a4a72b5`), so station and network rollups now work for the shape-2
stores.

What is *not* true yet is that the results reflect the current inputs. The
FY-3 and full-length NSMC results were produced from the **old** inputs and
are stale; they must be renewed from `F:/DATA/archive` and the SMAP QA
stores before they can honestly appear in the paper.

## Decisions

**Window split, and it is not arbitrary.** ERA5-Land and MODIS NDVI metadata
stop at 2020. A metadata-joined analysis over the full `nsmc_vs_ismn`
series would silently drop 2021–2024 under the inherited `valid_mask`
(`X.notna().all(axis=1)`), yielding a figure labelled 2010–2024 that is
really 2010–2020 with nothing on the figure saying so. So the metadata work
is confined to 2017–2021, where every feature has a value for every row and
where the NSMC×ISMN×SMAP triple actually exists — and which is the paper's
real subject.

**Panel 2 is metadata-free and runs full length.** It needs no predictors, so
the metadata horizon does not constrain it. It is also the better framing:
FY-3 stops being an ablation of the 5-year window and becomes a ~14-year
record of the *fusion input* that NSMC was built from, which is what a
reviewer asks about for a fusion product.

**Panel 2 is a plot, but its inputs must be re-validated first.** The
existing `nsmc_vs_ismn_*` / `fy3b|c|d_vs_ismn_*` stores were built from the
previous inputs. Plotting them unchanged would put stale numbers in the
paper.

**The random forest is fixed, not copied.** The prior pipeline scores the
training set against itself —

```python
X_train = X
X_test  = X          # same data
score = model.score(X_test, y_test)
```

— and that in-sample R² is printed on the feature-importance figure.
Importance is impurity-based with no permutation. With correlated climate
and soil predictors over spatially autocorrelated station rows, this
overstates high-cardinality features and can rank *location* proxies above
the soil variables the attribution is meant to test. The figure's whole
claim is that ordering, so it has to be out-of-sample.

Retained unchanged: the 8 continuous features, the `|y - mean| / std < 3`
target filter, median imputation, `random_state=42`, importance bar plus
top-2 partial dependence with the feature's own distribution overlaid,
dpi 300.

## Random-forest specification

**Predictors (8, continuous).** Four from the ISMN source metadata at
`F:/DATA/Data_separate_files_header_*/python_metadata/*.csv` (34 813 rows,
66 columns): `clay_fraction`, `silt_fraction`, `sand_fraction`,
`organic_carbon`. Four from `qa4sm_supplementary/inputs/metadata/`:
`NDVI` (MOD13A2061), `temperature` + `precipitation` (ERA5-Land),
`roughness_trans` (log10 of roughness − 1).

Note the ISMN CSV carries its columns **triplicated** per variable block, so
it is long-format and needs deduplication before joining.

### The triplication is not duplication, and the feature list was wrong

Both premises above turned out false once the files were opened, and the
correction is load-bearing for how panel 5 may be read.

**The three copies are three different source files, not the same one
three times.** They are not duplicates to be deduplicated — they differ
in units, and picking the wrong one silently changes every value by
100×:

| copy | clay median | sand median | join keys? |
|---|---|---|---|
| `clay_fraction` | 0 | 0 | no |
| `clay_fraction.1` | 0.3 | 0.3 | no |
| `clay_fraction.2` | **22** | **38** | **yes** |

Only `.2` carries `station` / `network` / `latitude` / `longitude`, and
its three fractions sum to exactly 100 per row (p05, median and p95 are
all 100.000) — percentages, not fractions. The first two copies are
near-empty and their clay/sand/silt are the *same* column, so "dedupe
the triplicated columns" would have kept one arbitrary copy and most
likely the wrong one.

**Three of the eight specified features are not on disk.** A recursive
search of `F:/DATA` found no NDVI, no ERA5-Land and no roughness file
anywhere, and `qa4sm_supplementary/inputs/metadata/` does not exist. So
panel 5 uses five features, not eight:

    clay / sand / silt / organic carbon   HWSD v1.1, IIASA, 30 arc-seconds
    saturation                            HWSD v1.1
    NDVI, temperature, precipitation,
    roughness_trans                       ABSENT

What is present is better sourced than what was specified. The feature
table is built from the per-station `*_static_variables.csv` files
(3 267 of them) rather than the concatenated metadata table, because
those carry HWSD with a named provider and a recorded resolution.

**Sentinels, which were the real hazard.** The static files use `-99.90`
as a depth fill value, and the value columns contain physical
impossibilities that are *not* sentinels — organic carbon reaches
7 000 %, saturation 3.82. Left alone these would have driven the model.
Every feature is range-filtered against physical bounds and the count
removed is reported; dropping the depth sentinel alone removed 425 rows
and with them almost all of the garbage (organic carbon went from one
bad row to 7 438 good ones).

**Rows are aggregated to station-year before fitting.** The result store
has 8 079 sensor rows but only ~3 100 stations, and every sensor at a
station shares that station's soil. Fitting on sensor rows would treat
~3 correlated copies of each station as independent evidence.

### Panel 5 RESOLVED 2026-10-07 — five features, not eight

    6,334 station-years across 1,773 stations, 5 features
    10-degree spatial blocks, 5 folds

    out-of-fold R², real target      +0.0542
    out-of-fold R², shuffled target  -0.0236  (median of 20 runs)
    real R² beats 20 of 20 shuffled-target runs

    marginal correlations with r
      organic carbon  -0.143      silt  -0.136
      saturation      -0.120      clay  +0.079      sand  +0.040

**Soil properties explain about 5% of the variance in NSMC's
disagreement with ISMN, and that is more than nothing.** The shuffled
null is the load-bearing part: a random forest returns a positive R²
against any target, so +0.054 only means something because 20 shuffled
targets under identical folds all came in *negative* (median −0.024).

**This must not be written up as "soil does not matter", and it must not
be written up as "soil explains NSMC error".** It is a small real effect
from the five features that happen to be on disk, and the three
features that would plausibly dominate a soil-moisture retrieval —
vegetation state and climate — are absent. The honest statement is that
the attribution is incomplete by construction.


**Targets.** The pairwise metrics (`pearson_r`, `ubrmsd`) and the tcol
family (`tcol_snr`, `tcol_beta`, `tcol_err_std`), since panel 3 asks for
tcol explicitly. *Assumed, not explicitly confirmed — correct on first use.*

**Corrections applied.** Spatial-blocked CV — train/test split by
geographic block, so reported importance is predictive somewhere unseen —
and permutation importance in place of impurity importance.

## Success

- Every figure traces to a **named store and metric**; the provenance
  pointer is in the output, not in the author's head.
- The RF reports **out-of-sample** R² and permutation importance. The figure
  never shows an in-sample score.
- No figure in the paper is built from a store whose inputs predate
  `F:/DATA/archive` and the SMAP QA stores.

## Out of scope

- Porting `qa4sm_reader.plot_all`; reproducing its figure *types* only.
- `nash_sutcliffe`, which carries values around `-2e+27` from a near-zero
  reference variance in `1 - MSE/var`. Filed as Task 140; it is a **kernel**
  behaviour and therefore ask-first, and it is not among the recorded
  metrics so no published number is currently wrong.
- Any change to the metric kernel or `run_validation`. This work reads
  existing stores and, for panel 2, re-runs validation through the existing
  CLI and presets.
- Deleting or reorganising the results root.
- SMAP-involving comparisons outside 2017–2021.

## Blocking dependency

**Task 137 — the archive reader cannot produce a validation-ready store.**
`F:/DATA/archive` holds 48 published slices (nsmc 2002–2024, fy3b
2010–2019 A, fy3c 2013–2020 D, fy3d 2018–2024 A) covering every NSMC and
FY-3 year these figures need, and **none of it is usable as a validate
input yet**.

1. `ArchiveReader.grid` builds `gpis` over the full row-major cross product
   (6 480 000 for a real slice) but `lons`/`lats` over one axis each
   (3 600 / 1 800), so `select_gpis` dies on `zip(strict=True)`.
2. The 0.1°→9 km regrid exists only in `geo_raster_file`. The naive fix to
   (1) is a trap: `coordinates()` exists precisely because materialising
   6.48 M Python floats per axis costs roughly an hour per slice.

Both need a **user decision** — lazy `grid`, or the converter stops calling
it for the archive path — and (2) touches the public reader surface, so it
is ask-first under AGENTS.md and needs the spec updated first.

**Task 135** compounds it: three FY-3 preset pairs disagree on
`chunk_hint_pixels` (4096 vs 256), so whichever preset ran last decided each
store's chunking. `test_preset_path_collisions.py` enforces that the
conflict list is not stale, so this cannot be deferred silently.

**Ordering.** Task 137 first — it is the longest pole, and it also gates
panels 1/3/4/5 (below).

## Open question carried into execution — ANSWERED 2026-10-06

**Question.** Were the 5 `ismn_vs_nsmc_smap_*_qa.zarr` stores built from the
new NSMC archive, or only from the new SMAP QA store?

**Answer: neither is current on the NSMC side, so all five panels are stale.**

`scripts/check_input_provenance.py` walks each result store's
`inherits-from` chain to the NSMN convert store and reads its recorded
`source_path`. All five resolve to `F:/DATA/zarr/nsmc_<Y>.zarr`, converted
**2026-09-29** from `F:/DATA/数据集` — the previous raw tree, **not**
`F:/DATA/archive`. `2017` reports no `source_path` at all and is treated as
unresolved, never as fresh.

So `docs/campaign-inventory.json` records `smap_input` accurately and simply
has no field for the NSMC side, which is how the gap went unnoticed.

**Consequence, as understood at the time:** every figure must be re-run, not
just panel 2, and **Task 137 gates the entire figure set**. Ordering it first
was correct.

> **Superseded 2026-10-06.** The premise held — the stores were built from
> raw, not the archive — but the consequence did not. Having built the
> archive path, the two sources were measured to produce identical values, so
> the provenance gap is not a correctness problem. The remaining reason to
> re-run is that the stores predate rev U, which is hygiene, not accuracy.
> See "RESOLVED 2026-10-06" below before relying on this paragraph.

**The value question is separate and was open at the time of writing. It is
now answered — see "RESOLVED 2026-10-06" below.**

RESOLVED 2026-10-06 (Task 137 complete, `b2f10f8`). The archive produces the
**same values** as the raw path, so the provenance gap above does *not* by
itself invalidate the recorded results. Measured end to end, not argued:
`tools/convert/scripts/check_store_equivalence.py` runs the real convert
pipeline from `F:\DATA\archive\nsmc\nsmc_2018.zarr` over January 2018 using
the raw preset verbatim except for the source, then compares against the
existing raw-built `F:\DATA\zarr\nsmc_2018.zarr`:

```
land_pixel_id / lat / lon / gpi  identical : True
elements compared                : 49,864,461
NaN positions differ             : 0
max |difference|                 : 0.000e+00
```

So "the store was built from raw rather than the archive" is **not** a
correctness problem: the two sources are interchangeable at the value level,
which is what rev V's parity requirement was for.

**But the re-run is still worth doing, for a different reason.** The one
difference found is dtype: the existing store's `sm` is **float64**, a store
built from the archive today is **float32**. That is *staleness*, not an
archive/raw disagreement — `normalise_data_dtype` (`DATA_DTYPE = np.float32`,
rev U / ADR-0046) landed in `7affbae` on **2026-10-05**, and the existing
stores were converted **2026-09-29**, before the narrowing existed. Re-running
the raw path today would produce float32 as well. Since the source values are
already float32-representable, this changes no value (hence the 0.000e+00
above), only the stored width.

So the corrected position:

- **Provenance is retired as a correctness concern.** The recorded NSMC
  values are the values the archive would produce.
- **A re-run is still justified for hygiene**, because the stores predate
  rev U entirely and therefore also predate its other changes (flag widths,
  AM/PM pass arrays, deferred quality filtering). That is a decision about
  pipeline consistency, not about whether the existing numbers are right.
- **Panel 2 is still blocked for a separate reason** — it is full-length
  (2002–2024) validation, which does not exist in any store, archive or not.

## What the panels are actually waiting on  [added 2026-10-06]

Provenance was the assumed blocker. It was not the only one, and the
others were not visible from the store names.

**Panel 1 is blocked on a validation run that has never been done.** The
only land-pixel satellite-vs-satellite store is
`sat_pairwise_2017w01.zarr`, covering **2017-01-01 … 2017-01-07** — a
deliberate one-week winter slice built as an adversarial regression test
(Task 60). The five `ismn_vs_nsmc_smap_*_qa.zarr` stores are
point-reference results (8 079 ISMN sensor rows at 56 stations) and
cannot make a global map. Panel 1 needs a satellite-vs-satellite run
over 2017–2021 that has not been executed.

**And one week cannot carry a global map at all.** This was measured, not
assumed (`scripts/figures/check_correlation_noise.py`). A per-pixel
Pearson r from seven points has a sampling sd of `1/sqrt(n-3)` = 0.50.
The 7-day NSMC-vs-SMAP window has 1 161 861 land pixels of which 98.5%
are scorable, and its observed sd of r is 0.377 — **0.75× the null**, so
its spread is indistinguishable from sampling noise. See the correction
below: the +0.350 originally quoted here was the wrong column.

### RESOLVED 2026-10-07 — the run exists, and the window was the whole story

`sat_pairwise_<Y>_qa.zarr` for 2017–2021, 1 826 days, written by
`scripts/run_sat_pairwise_2017_2021.py` in 6.2 h (not the 61 h projected —
the cost is dominated by per-run overhead, not by day count).

| | 7-day window | 2017–2021 |
|---|---|---|
| scorable land pixels | 98.5% | **97.8%** |
| median r | +0.865 | **+0.864** |
| p05 of r | **−0.570** | **+0.462** |
| observed sd of r / null sd | 0.75× | **3.33×** |
| what the spread is | sampling noise | **real spatial structure** |

At 365 days the observed dispersion is 3.33× the sampling null and no
single true correlation explains the quantiles — which is itself the
evidence that the true correlation genuinely varies from pixel to pixel.
That is what makes the map readable. Panel 1 now renders on this data.

### CORRECTION 2026-10-07 — the +0.350 was the wrong column

The comparison above originally read against `sat_pairwise_2017w01.zarr`
and reported a 7-day median of **+0.350** on 1 153 602 scorable pixels,
against a best-fitting true r of ≈ 0.25–0.30. **Those numbers are NSMC
vs FY-3C, not NSMC vs SMAP.**

`examples/from_F_DATA/validate_sat_pairwise_2017w01.json` lists its
comparisons in the order `fy3c`, then `smap`. So in that store
`pairwise_cmp0_*` is NSMC vs **FY-3C** and `pairwise_cmp1_*` is NSMC vs
**SMAP**. The reading was right, the column was not, and it produced a
number 0.55 below the truth for the panel's own subject.

NSMC vs SMAP over the identical 2017-01-01…07 window:

| | legacy `2017w01` **cmp1** | re-run `seasonal_jan` **cmp0** |
|---|---|---|
| scorable pixels | 8 711 | 8 711 |
| median r | +0.896 | +0.896 |
| p05 of r | −0.164 | −0.164 |

Two builds from different code paths — the legacy one reading a
pre-extracted weekly NSMC store, the re-run filtering the full-year store
by `time_range` — agree exactly, and the correlation between them on
their shared pixels is **+1.0000**. So the corrected value is not in
doubt.

**Everything the +0.350 was used to argue is retracted.** There was no
winter collapse, no "January is a plausible worst case for NSMC", and no
confound between season and window length. The genuine finding survives
and is the one panel 1 was built on: at 7 days the map's spread is
below its own noise null, and at 365 days it is 3.33× above it. That is a
statement about **window length**, and it never needed the seasonal
story to make it.

`check_correlation_noise.py` now defaults to
`sat_pairwise_2017_seasonal_jan`, and its docstring records the error so
the next reader does not repeat it.

### The seasonal trace, after the correction

`scripts/run_sat_pairwise_seasonal.py` ran four 7-day windows in 2017
(68–75 min each, not the ~15 min projected). All four carry the same
sampling sd of 0.500, so differences between them are seasonal rather
than statistical.

| window | scorable | median r | obs sd ÷ null |
|---|---|---|---|
| jan (01-01…07) | 8 393 | **+0.896** | 0.75× |
| apr (04-01…07) | 42 403 | +0.725 | 0.86× |
| jul (07-01…07) | 301 392 | +0.804 | 0.70× |
| oct (10-01…07) | 192 213 | +0.838 | 0.73× |
| full year | 1 577 735 | +0.865 | 3.33× |

**January is the best window, not the worst.** The seasonal spread is
0.171 and the weeks bracket the full year rather than falling below it.

**The caveat that matters more than the spread: the windows do not
measure the same ground.** January has 8 393 scorable pixels against
July's 301 392 — a 36× difference. A week with no retrievals over snow
and frozen soil is not a week where NSMC did well; it is a week measured
only where NSMC produced anything at all. January's +0.896 describes a
small selected subset and **must not be quoted as winter skill**.

The seasonal question is now answered, and the answer is that season was
never the problem. Window length was.

**Panels 3–5 have the data they need** — the shape-2 ISMN stores, whose
metrics are computed over 2017–2021 rather than a week, so they are not
exposed to this. Panel 5 additionally needs the metadata features
assembled from `python_metadata/*.csv`, which has not been started.

### Panel 2 RESOLVED 2026-10-07 — it was never blocked, and the brief's
### 2002-2024 window is not reachable

An earlier assessment called panel 2 blocked for want of a full-length
validation. That was wrong. The record is already on disk:

    nsmc_vs_ismn_{2010..2024}     15 years, 8 079 sensor rows each
    fy3b_vs_ismn_{2011..2018}      8 years
    fy3c_vs_ismn_{2014..2019}      6 years
    fy3d_vs_ismn_{2018..2023}      6 years   -> FY-3 union 2011-2023

**The 2002 in the brief cannot be reached, and not because NSMC is
missing it.** NSMC has 23 years in the archive (`F:/DATA/archive/nsmc/
nsmc_2002.zarr` .. `_2024`). The limit is at the other two ends:

    NSMC archive          2002-2024
    NSMC converted zarr   2010-2024   <- conversion stops at 2010
    ISMN converted        2010-2024   <- reference stops at 2010

A validation needs all three; the intersection is 2010-2024. Converting
the 2002-2009 NSMC archive is a real option and is deliberately not
taken — those years predate SMAP and the current ISMN release, so adding
them would change what the panel says rather than extend it. The figure
prints the window it covered and names the one the brief asked for.

**NSMC vs ISMN, median r by year** (all 15 years, ~2 000-3 000 scorable
sensors each):

    2010 .513  2011 .494  2012 .325  2013 .426  2014 .459
    2015 .438  2016 .497  2017 .508  2018 .490  2019 .490
    2020 .533  2021 .485  2022 .509  2023 .422  2024 .358

Broadly flat around +0.49 with two dips, 2012 (.325) and 2024 (.358).

### FY-3 is three instruments, and plotting them separately found a bad
### input store

FY-3B 2011-2018, FY-3C 2014-2019, FY-3D 2018-2023. Pooling them would
draw one smooth line through two instrument changes, which is the kind
of artefact that makes a validation figure unfalsifiable. Plotted
separately, the overlaps become a check -- same year, same ISMN stations,
different instrument:

    year   spread between platforms
    2014   0.005
    2015   0.110   <- 5x the median
    2016   0.013
    2017   0.001
    2018   0.034   (three-way)
    2019   0.044

Median spread 0.023. **2015 is the outlier, and it is FY-3C's input,
not an instrument difference.** FY-3C is worse on *every* metric that
year, not only the one being plotted:

                   FY-3B 2015   FY-3C 2015
      pearson_r        +0.392      +0.282
      spearman_r       +0.377      +0.359
      ubrmsd            0.0513      0.0613
      rmsd              0.0971      0.1048
      bias             -0.0044     -0.0118

whereas 2014, 2016 and 2017 agree closely on all five. A uniform
degradation across correlation, uRMSD, RMSD and bias at once is what a
damaged or mis-parsed input looks like; a real instrument difference
would not move all four in step. The panel prints this as a FLAG
rather than plotting 2015 as if it were a finding.

**Open item:** ~~`fy3c_mwri_2015.zarr` needs checking against its source
before panel 2 is used.~~ **RESOLVED 2026-10-07 — the source is short,
and the conversion is innocent.**

### The FY-3C 2015 defect is upstream, and rebuilding will not fix it

The time axis is int64 **nanoseconds since 1970-01-01**, and its diffs
take exactly two values: one day, and one 42-day jump.

| input store | steps | gap |
|---|---|---|
| `fy3c_mwri_2015.zarr` | 324 | **2015-05-30 → 2015-07-11, 41 days** |
| `fy3b_mwri_2015.zarr` | 363 | 2015-05-04 → 2015-05-07, 2 days |
| `fy3c_mwri_2014` / `_2016` / `_2017` | 365 / 366 / 365 | none |
| `nsmc_2015.zarr` | 365 | none |

All of **June 2015 is absent** from the FY-3C record.

**The gap is in the source archive, not in the conversion.** The archive
`F:/DATA/archive/fy3c/fy3c_2015_D.zarr` has the same 324 steps and the
same 41-day hole, and its 2014/2016/2017 siblings are all contiguous. The
converted store reproduced its input faithfully; re-running the
conversion would produce the identical hole. This is a data-availability
defect in the upstream FY-3C 2015 product, not a library fault and not a
validation error.

**Panel 2 now gates on source coverage.** Every platform-year is checked
against the time axis of its own input store and dropped below 98% of
its calendar span, because a result store carries per-row metrics and no
time axis — completeness is only visible upstream. `fy3c 2015` is
excluded and the exclusion is printed. With it gone the platform overlaps
tighten from a median spread of 0.023 to **0.013**, worst year 0.044.

**The overlap flag now needs a ratio *and* an absolute floor.** Removing
the one bad year moved the typical from 0.023 to 0.013, which made an
entirely ordinary 0.044 look like "3× the typical" — a ratio test alone
flags whatever year is worst once the real outlier is gone. Two
instruments differing by 0.044 in median correlation is ordinary
variation; 0.110 over identical stations is not. Both conditions are
required, and the panel now prints "no FLAG" explicitly rather than
saying nothing.

**CONFIRMED 2026-10-07 — the data does not exist, and the paper will not
use FY-3C 2015.** The user's decision, after being shown the 41-day gap:
FY-3C 2015 is unavailable upstream and is not to be used. So this is not
an open investigation that might resolve favourably; it is a settled
constraint on the record, and the paper should state the gap as a
property of the product rather than as a caveat on the analysis.

What that means concretely:

- **FY-3C's record is 2014, 2016–2019** (5 platform-years), not 2014–2019.
- **The FY-3 union is still 2011–2023 with no missing year**, because
  FY-3B covers 2015. Nothing in the panel's stated window changes.
- **Panel 2's line for FY-3C breaks at 2015** rather than running 2014
  straight to 2016. `time_series` now inserts explicit gaps so a missing
  period cannot be drawn as an interpolated segment — a reader would
  otherwise see a measurement where the product has none.



**Two of my own measurement errors are worth recording, because both pointed
at a nonexistent problem.** First, the earlier draft compared only array names
common to both stores, which was the `time` axis alone. Second, the first run
of the end-to-end check reported "values differ" — on `np.array_equal` over
`view()`ed bit patterns, which cannot broadcast at all when the dtypes differ,
so the comparison failed on shape before it compared a single value. Reporting
that as a data difference would have triggered a pointless re-run of the whole
figure set. The dtype is now compared as values first, and only bit-compared
when the dtypes agree.

**A store that predates the code that would write it is not evidence about
the current pipeline.** That is worth keeping: the float64 here says nothing
about the archive, and reading it as a disagreement would have been wrong.

**Correction worth recording.** An earlier draft of this check compared only
the array names common to both stores. That was the `time` axis alone, and it
reported "0 differing", which reads as *the values agree* and is evidence of
nothing. The committed script does not perform that comparison and says so in
its module docstring, so the false negative cannot be reintroduced by
reusing it.