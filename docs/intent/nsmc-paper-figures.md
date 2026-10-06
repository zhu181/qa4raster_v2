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
| 1 | Global NSMC vs SMAP map | 2017–2021 | needs re-run |
| 2 | NSMC and FY-3 vs ISMN | **full length, 2002–2024** | needs re-run, blocked |
| 3 | NSMC and SMAP vs ISMN — pairwise **and** tcol | 2017–2021 | needs re-run |
| 4 | Grouped comparison by ISMN metadata | 2017–2021 | needs re-run |
| 5 | Random-forest attribution | 2017–2021 | needs re-run |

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

**Consequence:** every figure must be re-run, not just panel 2, and **Task 137
gates the entire figure set**. Ordering it first was correct.

**The value question is separate and still open.** Whether the archive would
produce the *same numbers* cannot be determined cheaply: the archive slice is
`(T, 1800, 3600)` float32 over the dense 0.1° global grid, while the
converted store is `(T, 1608531)` float64 over land pixels only. No data
array is comparable without performing the 0.1°→9 km regrid — which is
precisely Task 137's second defect. Resolving it is a *consequence* of
finishing Task 137, not a prerequisite for starting it.

**Correction worth recording.** An earlier draft of this check compared only
the array names common to both stores. That was the `time` axis alone, and it
reported "0 differing", which reads as *the values agree* and is evidence of
nothing. The committed script does not perform that comparison and says so in
its module docstring, so the false negative cannot be reintroduced by
reusing it.