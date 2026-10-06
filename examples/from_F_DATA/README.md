# `examples/from_F_DATA/` — runnable configs for the F:\DATA datasets

These configs exercise the two vendored readers in
`next_qa4raster_convert` and the three validation shapes the pipeline
supports:

- `geo_raster_file` (commit `96f9b72`) — SMAP L3 HDF5 (`hdf5_smap`),
  FY-3 MWRI GeoTIFF (`geotiff_strip`), NSMC ENVI binary (`envi_bsq`).
- `ismn_stm` (commit `0432b85`) — ISMN `data_separate_files_header`
  exports.

**Everything here runs.** For the current evidence and the run
instructions see [Order to run](#order-to-run).

## The window: 2017-01-01..07

Every satellite config targets **2017-01-01..07** so that all of them
share one time axis and can be aligned against each other. Only ISMN
spans the full archive (2010-01-01..2018-12-31) and FY-3D is a
single-day 2018-01-01 extract, so those two are the exceptions.

`time_range` is **inclusive at both ends**, and a bare-date end bound
means the **end of that day** (ADR-0040). So
`["2017-01-01", "2017-01-07"]` is the seven whole days, which is what
these configs intend. The start bound is midnight; a bound carrying a
time component (`"2017-01-07T06:00:00"`) keeps its exact-instant meaning
if you need a precise boundary.

## The three shapes

| # | Shape | Reference | Comparison | Example config |
|---|---|---|---|---|
| 1 | raster × raster | satellite | satellite | `validate_sat_pairwise_2017w01.json`, `validate_sat_tcol_2017w01.json` |
| 2 | point reference × raster | ISMN | satellite | `validate_smap_ismn.json`, `validate_fy3b_ismn.json`, `validate_smap_fy3b_ismn.json`, `validate_fy3_all_ismn.json` |
| 3 | raster reference × point | satellite | ISMN | *(no config here yet — see below)* |

Shape 1 aligns **positionally** (both sides are the same M09 grid).
Shape 2 aligns by **exact `land_pixel_id`** — `align`'s rev-C spatial
identity resolution (ADR-0036) — because a 56-station reference and a
1 608 531-pixel comparison cannot be matched positionally. Both are
detected automatically; there is nothing to configure.

Shape 3 is the only way to get ISMN **aggregates**
(`ismn_aggregate_by`, `aggregate_by_station`, `aggregate_by_network`),
because those key off an ISMN-derived *comparison*. An ISMN-referenced
run (shape 2) writes no `.q4r/ismn_aggregates.json` — deliberately, and
the log says so. See `specs/SPEC-analysis-reader.md`
§ Limitation: ISMN must be a comparison, not the reference (option (A)).

## Layout

| File | Purpose |
|---|---|
| `convert_smap_l3.json` | SMAP L3 HDF5 → zarr (2017-01-01..07) |
| `convert_fy3b_2010.json` | FY-3B MWRI GeoTIFF, pass **A** → zarr (2017-01-01..07) |
| `convert_fy3c_2017.json` | FY-3C MWRI GeoTIFF, pass **D** → zarr (2017-01-01..07) |
| `convert_fy3d_2018.json` | FY-3D MWRI GeoTIFF, pass **A** → zarr (2018-01-01) |
| `convert_nsmc_2017.json` | NSMC ENVI BSQ → zarr (2017-01-01..07) |
| `convert_ismn.json` | ISMN COSMOS network → zarr, quality-`G` only (2010-01-01..2018-12-31) |
| `validate_sat_pairwise_2017w01.json` | Shape 1, pairwise: NSMC vs FY-3C + SMAP |
| `validate_sat_tcol_2017w01.json` | Shape 1, triple collocation: NSMC vs FY-3C + SMAP |
| `validate_smap_ismn.json` | Shape 2, pairwise: ISMN vs SMAP |
| `validate_fy3b_ismn.json` | Shape 2, pairwise: ISMN vs FY-3B |
| `validate_smap_fy3b_ismn.json` | Shape 2, tcol + bootstrap: ISMN vs SMAP + FY-3B |
| `validate_fy3_all_ismn.json` | Shape 2, two comparisons: ISMN vs FY-3B + FY-3C (FY-3D removed — no 2017 data) |

> The two `convert_fy3b_2010.json` / `convert_fy3c_2017.json` filenames
> are historical: both configs now target the **2017** window and write
> `*_2017_w01.zarr`. The names were kept so existing references keep
> resolving; read `time_range` and `output`, not the filename.

`validate_fy3_all_ismn.json` spans `["2017-01-01", "2018-01-01"]`
because FY-3D's only converted extract is 2018-01-01 while FY-3B/C are
2017 week 1. The wide `time_range` is what lets all three comparisons
match their own data in a single run; FY-3D contributes whichever ISMN
stations it happens to cover on its one day.

## Shared destination grid

Every satellite convert config sets
`reader_options.regrid_target_grid = "smap_9km_ease_grid_2"`, so every
output is sparse over the **same** 1 608 531 M09 land pixels in the same
order (`gpi == land_pixel_id`, and `lat`/`lon` bit-identical across
stores). That is what shape 1's positional mapping relies on. The land
set is a committed asset; see
[`docs/decisions/0035-frozen-m09-land-grid-asset.md`](../../docs/decisions/0035-frozen-m09-land-grid-asset.md)
and `specs/SPEC-convert.md` rev F. Rebuild it with
`python tools/build_m09_land_asset.py`.

**ISMN is the exception:** it is one N entry per station (56 for the
COSMOS extract), with `gpi` = the `stable_gpi(path)` station hash and
`land_pixel_id` = the snapped land pixel. Its N axis therefore does
*not* match the raster stores' **1 608 531**. 56 stations snap onto 51
distinct land pixels, so `land_pixel_id` is **not unique** on the ISMN
axis — which is why shape 2 joins on it but keeps one result row per
station rather than per pixel.

`convert_ismn.json` sets `reader_options.time_aggregation: "daily"`, so
the ISMN store is a **3 165-day** axis over 2010-01-01..2018-12-31, not
an hourly one. Daily is what shape 2's `window_hours: 24.0` comparisons
want, and it is what every satellite product already is.

## Order to run

```bash
# 1. Convert each dataset to per-dataset zarr (paths come from each config).
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_smap_l3.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_smap_l3_summer.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3b_2010.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3c_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3d_2018.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_nsmc_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_ismn.json

# 1b. The July window the shape-2 FY-3 presets need. These live under
#     presets/convert/ rather than here, because they serve the re-windowed
#     examples and the campaign, and the two should not drift apart.
python -m next_qa4raster_convert convert --config presets/convert/fy3b_2017_s27.json
python -m next_qa4raster_convert convert --config presets/convert/fy3c_2017_s27.json
python -m next_qa4raster_convert convert --config presets/convert/fy3b_2017q3.json
python -m next_qa4raster_convert convert --config presets/convert/smap_2017q3.json

# 2. Shape 1 — raster vs raster.
python -m next_qa4raster validate examples/from_F_DATA/validate_sat_pairwise_2017w01.json \
  --output F:/DATA/zarr/results/sat_pairwise_2017w01.zarr \
  --dataset-cache F:/DATA/zarr --overwrite

# 3. Shape 2 — ISMN as reference, one result row per station.
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json \
  --output F:/DATA/zarr/results/smap_vs_ismn.zarr \
  --dataset-cache F:/DATA/zarr --overwrite

# 3b. The re-windowed FY-3 shape-2 presets. Delete each output (and its
#     _aligned sibling) first: --overwrite does not clear a result store.
python -m next_qa4raster validate examples/from_F_DATA/validate_fy3b_ismn.json \
  --output F:/DATA/zarr/results/fy3b_vs_ismn.zarr \
  --dataset-cache F:/DATA/zarr --overwrite
python -m next_qa4raster validate examples/from_F_DATA/validate_fy3_all_ismn.json \
  --output F:/DATA/zarr/results/fy3_all_vs_ismn.zarr \
  --dataset-cache F:/DATA/zarr --overwrite
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_fy3b_ismn.json \
  --output F:/DATA/zarr/results/smap_fy3b_vs_ismn.zarr \
  --dataset-cache F:/DATA/zarr --overwrite
```

`--output` is **required** by the `validate` CLI even though the config
also carries an `output` field; the flag wins. `--dataset-cache`
defaults to `<output.parent>/datasets`, so pass
`--dataset-cache F:/DATA/zarr` to point at the convert outputs above.

> **`--overwrite` does not clear an existing result store.** It is passed
> only to `align.reference_driven`, which regenerates the aligned
> intermediate; `rust-core` refuses to overwrite a result store and the
> run fails with exit 3 (`output path already exists`). Delete the
> output directory first when re-running:
>
> ```bash
> rm -rf F:/DATA/zarr/results/smap_vs_ismn.zarr F:/DATA/zarr/results/smap_vs_ismn_aligned
> ```

## Three windows, and why

The presets use **three different windows on purpose**:

| window | used by | why |
|---|---|---|
| `2017-01-01 … 2017-01-07` | shape ① (`validate_sat_pairwise_2017w01`, `validate_sat_tcol_2017w01`) | a fixed 7-day slice; the coverage table below is measured on it |
| `2017-07-01 … 2017-07-14` | shape ② pairwise (`validate_smap_ismn`, `validate_fy3b_ismn`, `validate_fy3_all_ismn`) | COSMOS's growing season, and long enough to clear ADR-0039's floor |
| `2017-07-01 … 2017-09-30` | shape ② tcol (`validate_smap_fy3b_ismn`) | 92 days; see the tcol caveat below |

Shape ② originally used the January week and scored **0 of 56 stations**,
which looks like a pipeline failure and is not. The arithmetic over the
aligned store:

| window | ISMN station-days | SMAP station-days | both |
|---|---:|---:|---:|
| 2017-01-01 … 07 | 72 / 392 | 98 / 392 | 29 |
| 2017-07-01 … 07 | 175 / 392 | 178 / 392 | 82 |
| 2017-07-01 … 14 | 351 / 784 | 373 / 784 | 173 |

January is COSMOS's annual minimum (a US network at its snow-season
minimum), and SMAP L3 itself only clears its quality mask on ~4 of 7
days at most of these pixels. ADR-0039 scores a station on the days
**both** sides have data, with a floor of 5, so a station needs ≥5 joint
days: the best January station reached 4. Moving to a fortnight of July
puts SMAP's typical station at ~8 valid days and the example scores
**24 of 56 stations**:

| metric | median | min | max |
|---|---:|---:|---:|
| pearson_r | +0.4385 | −0.5956 | +0.9934 |
| spearman_r | +0.4286 | −0.9000 | +1.0000 |
| bias | +0.0142 | −0.0527 | +0.2476 |
| rmsd | +0.0561 | +0.0094 | +0.2532 |
| ubrmsd | +0.0334 | +0.0060 | +0.0689 |

A median ubRMSD of 0.033 m³/m³ sits just under SMAP's 0.04 target,
which is the expected result against COSMOS — a gravimetric network
SMAP is itself calibrated and validated against.

`convert_smap_l3_summer.json` exists **only** to serve shape ②. The
`sat × sat` presets keep the January week so the coverage table below
stays reproducible.

> ⚠️ **The FY-3 presets also moved to July, for the same reason.**
> `validate_fy3b_ismn.json`, `validate_fy3_all_ismn.json` and
> `validate_smap_fy3b_ismn.json` were still pointing at the January week
> and scored **0 of 56** for the reason above. They now score 26, 26 and
> 27. The ISMN reference needed no change: `ismn_cosmos.zarr` already
> spans 2010-01-01…2018-12-31, so only the *comparison* stores were
> winter-cropped.
>
> | preset | window | scorable |
> |---|---|---|
> | `validate_fy3b_ismn` | 2017-07-01 … 07-14 | 26 / 56 |
> | `validate_fy3_all_ismn` | 2017-07-01 … 07-14 | 26 / 56 |
> | `validate_smap_fy3b_ismn` | 2017-07-01 … 09-30 | 10 / 56 |
>
> Median metrics on the fortnight: FY-3B ubRMSD **0.0229**, r **+0.5140**,
> bias **+0.0241**; FY-3C ubRMSD **0.0200**, r **+0.4803**, bias **+0.0141**.
> The low ubRMSD next to the ~0.05 the yearly campaign reports is
> expected, not a red flag — ubRMSD scales with the window's temporal
> variability and a quiet July fortnight has much less of it than a year.

### FY-3D is no longer in `validate_fy3_all_ismn.json`

It was the third comparison there. FY-3D has **no 2017 data at all** —
the archive starts 2018 (`F:/DATA/验证数据/卫星数据/FY3D/2018`, 365
files) — so it cannot appear in a 2017 window, and a single
`time_range` cannot straddle both years. It is removed from that preset
and covered separately by its own config. `convert_fy3d_2018.json` and
`fy3d_mwri_20180101.zarr` are still valid for the shape-① work.

### `validate_smap_fy3b_ismn.json` needed a kernel fix, not just a window

This preset originally ran the January week and scored **0 of 56**
stations. Re-windowed to July it scored 27 — but its tcol metrics were
not trustworthy: `tcol_err_std` went **negative** (column 1 to −0.166,
from a `beta` of −24.68) and so did `tcol_snr` (to −33). An error
standard deviation cannot be negative, and a signal-to-error ratio
cannot be negative.

The obvious explanation — a short window being too few samples to
estimate three error variances — was tested rather than assumed: the
window was widened to the 92-day quarter, 6.6× the samples, and the
degeneracy survived. It was a **kernel defect**, fixed in
`crates/rust-core/src/metrics/tcol.rs` as **Task 108**: a not-well-posed
triple (estimated error at least as large as the whole signal) now
returns NaN per dataset instead of a negative number, and `beta` is
clamped before the `err_std * beta` product.

After the fix the same run reports `snr` minima of **+0.39 / +0.73 /
+0.45** and an `err_std` minimum of **0.000**. Fully-scorable pixels
fell from 27 to **10**, which is the honest result rather than a
regression: those stations had no valid three-way decomposition, and
the old code was reporting a negative dB figure for them as though it
were an answer.

The FY-3B `beta` column being exactly 1.00000 for every pixel is the
intended convention — the reference's regression against itself is the
identity.

### `validate_sat_tcol_2017w01.zarr` was stale until 2026-10-05

The Task 108 kernel fix above landed in commit `43bbd3c` (2026-09-30)
and was verified against `smap_fy3b_vs_ismn.zarr`. The **sat × sat**
tcol store was built on 2026-09-29, a day *before* that commit, and was
never re-run — so it still carried exactly the defect the fix removed:

| `sat_tcol_2017w01.zarr` | before (stale) | after (re-run) |
|---|---|---|
| `tcol_snr` minima | **−49.41 / −60.49 / −55.72** | +0.0003 / +0.0000 / +0.0002 |
| `tcol_err_std` minima | +0.0000 / **−236.38** / **−222.32** | 0.0000 / 0.0000 / 0.0000 |
| fully-scorable pixels | 76 891 | 20 431 / 1 608 531 (1.27 %) |

Re-running the preset dropped the scorable count by ~4×. That is the
**same honest-reporting change** described above, not a regression: a
triple whose estimated error is at least as large as the whole signal is
not well posed, and the kernel now returns NaN for it instead of a
negative dB figure presented as an answer. After the re-run the store has
**zero** negative `snr` values and **zero** negative `err_std` values,
which is the invariant the fix exists to guarantee.

> ⚠️ **Do not flag a negative `tcol_beta` when auditing these stores.**
> `beta` is deliberately left as estimated even when the emitted
> `err_std * beta` is NaN (`crates/rust-core/src/metrics/tcol.rs`,
> the "beta is left as estimated" comment). Both stores here carry
> `beta` minima around −2.2e5, and that is correct — only the *scaled*
> error is NaN-ised.

**Result stores are only as current as their last run.** A kernel fix
applies to the code, not to already-written zarrs. Re-run a preset
whenever the kernel changes; the mtime on the store is the only record
of which build produced it.

## Expected output zarr paths

| Config | Output zarr |
|---|---|
| `convert_smap_l3.json` | `F:/DATA/zarr/smap_spl3smpe_2017_w01.zarr` ⚠ dead — see below |
| `convert_smap_l3_summer.json` | `F:/DATA/zarr/smap_spl3smpe_2017_s27.zarr` ⚠ dead — see below |
| `convert_fy3b_2010.json` | `F:/DATA/zarr/fy3b_mwri_2017_w01.zarr` |
| `convert_fy3c_2017.json` | `F:/DATA/zarr/fy3c_mwri_2017_w01.zarr` |
| `convert_fy3d_2018.json` | `F:/DATA/zarr/fy3d_mwri_20180101.zarr` |
| `convert_nsmc_2017.json` | `F:/DATA/zarr/nsmc_2017_w01.zarr` |
| `convert_ismn.json` | `F:/DATA/zarr/ismn_cosmos.zarr` |
| `validate_sat_pairwise_2017w01.json` | `F:/DATA/zarr/results/sat_pairwise_2017w01.zarr` |
| `validate_sat_tcol_2017w01.json` | `F:/DATA/zarr/results/sat_tcol_2017w01.zarr` |
| `validate_smap_ismn.json` | `F:/DATA/zarr/results/smap_vs_ismn.zarr` |
| `validate_fy3b_ismn.json` | `F:/DATA/zarr/results/fy3b_vs_ismn.zarr` |
| `validate_smap_fy3b_ismn.json` | `F:/DATA/zarr/results/smap_fy3b_vs_ismn.zarr` |
| `validate_fy3_all_ismn.json` | `F:/DATA/zarr/results/fy3_all_vs_ismn.zarr` |
| `presets/convert/fy3b_2017_s27.json` | `F:/DATA/zarr/fy3b_mwri_2017_s27.zarr` |
| `presets/convert/fy3c_2017_s27.json` | `F:/DATA/zarr/fy3c_mwri_2017_s27.zarr` |
| `presets/convert/fy3b_2017q3.json` | `F:/DATA/zarr/fy3b_mwri_2017q3.zarr` |
| `presets/convert/smap_2017q3.json` | `tasks/_task131_stores/smap_spl3smpe_2017q3_qa.zarr` ⚠ repointed 2026-10-05 — see below |

> ⚠️ **The SMAP convert step is dead; the SMAP validate step moved
> (2026-10-06, Task 138).** The two are no longer a pair.
>
> *Convert side.* `convert_smap_l3.json` and
> `convert_smap_l3_summer.json` read `F:/DATA/smap`, the raw granule
> directory, which **no longer exists** (removed 2026-10-05). Their
> outputs `smap_spl3smpe_2017_w01.zarr` and `..._s27.zarr` therefore
> cannot be regenerated. Both stores still exist on disk, and the
> repointed `smap_2017q3.json` output carries a `_qa` suffix, so
> nothing clobbers them — but no preset in this directory produces them
> any more.
>
> *Validate side.* All four SMAP-reading validate presets here
> (`validate_sat_pairwise_2017w01`, `validate_sat_tcol_2017w01`,
> `validate_smap_ismn`, `validate_smap_fy3b_ismn`) now read
> `F:/DATA/smap_qa_stores/smap_qa_2017.zarr` with `variable: "sm_am"`,
> not the `_w01` / `_s27` / `2017q3` stores with `variable: "sm"`.
> Their `time_range` is unchanged — the yearly merge covers every
> window they use.
>
> The QA store is the per-pass layout and has no `sm` array. That is why
> the variable changed, and why asking the old preset for `sm` against
> it is the mismatch class that destroyed
> `smap_spl3smpe_2017.zarr` on 2026-10-05 — the same trap, stated once
> here rather than three times per preset.

## Notes

### Coverage: the 2.6 % figure is not a defect

Task 65's first re-run produced metrics for only 41 232 of 1 608 531 land
pixels (2.6 %) on this window. That is the **complete-case** rule meeting
daily swath mosaics whose gaps reshuffle: FY-3C's consecutive-day finite
masks agree at a Jaccard of only 0.53–0.56, and its ~5-day orbit
near-repeat means a 7-day window holds only ~5 distinct swath geometries.
`align` is a bit-identical passthrough here — the limit is the source
instrument masks, not the matching or regrid step.

All figures below are the `sm` variable on the 2017-01-01..07 window,
measured after the ADR-0040 window fix:

| product | pixels with ≥1 day | of 1 608 531 | pixels with all 7 days |
|---|---|---|---|
| NSMC | 1 364 848 | 84.9 % | 1 027 779 |
| FY-3C | 1 377 425 | 85.6 % | 52 899 |
| FY-3B | 1 377 287 | 85.6 % | 24 775 |
| SMAP | 1 165 517 | 72.5 % | 1 648 |

The gap between the first and last columns is the reshuffle, and it is
why the all-7 intersection collapses. Two things fix it, and they are
both now in place:

1. **Available-case scoring** (ADR-0039) — a pixel is scored on the
   timesteps where *both* sides have data, with a floor of 5. This alone
   took NSMC × FY-3C from 41 232 to 539 034.
2. **The composite window below**, which fills the reshuffle gaps.

> **A longer `time_range` is not a coverage fix.** With a ~5-day orbit
> repeat, requiring more days makes all-`T` coverage *strictly harder* —
> the complete-case intersection can only shrink. A longer window
> enlarges the available-case sample; it does not raise the ceiling.

### The composite window: `composite_window_hours = 24.0`

All three FY-3 convert configs set
`reader_options.composite_window_hours = 24.0`. It is a **half-width**,
so each of the 7 target timesteps averages the days within ±1 day of it —
up to three days — and `T` stays 7.

This matters because every swath's observation time is the *filename
midnight* (the real overpass time-of-day is never read). The previous
implicit default of 12 h therefore matched only the same day's file, and
the FY-3 path was performing a **regrid, not a composite**. FY-3C's daily
gaps reshuffle, so a pixel missed on one day is usually covered within a
day or two; averaging across neighbours converts that temporal redundancy
into spatial coverage.

> ⚠️ **Compositing only applies to the FY-3 (swath) readers.** It is read
> by `geo_raster_file`'s `geotiff_strip` path only. NSMC (`envi_bsq`) and
> SMAP (`hdf5_smap`) are already daily products with no composite step, so
> **only the FY-3 side of a pair changes**. This is not a limitation you
> can configure away — it reflects that a swath product has *spatial* gaps
> to fill and a daily product does not.

Measured effect of setting it to 24 h, re-converting FY-3C and FY-3B
(NSMC and SMAP stores untouched):

| pair | ≥5 co-valid before | after | × | all 7 before | after | × |
|---|---|---|---|---|---|---|
| NSMC × FY-3C | 539 034 | **1 162 091** | 2.16 | 41 232 | **648 990** | 15.7 |
| NSMC × FY-3B | 333 634 | **1 171 318** | 3.51 | 17 010 | **367 260** | 21.6 |
| NSMC × SMAP | 8 711 | 8 711 | 1.00 | 1 198 | 1 198 | 1.00 |
| FY-3C × SMAP | 2 981 | 5 558 | 1.86 | **0** | **0** | — |

The gain is concentrated in the near-complete cases the complete-case rule
used to discard. **It does not help sat × SMAP** — NSMC × SMAP is
untouched and FY-3C × SMAP stays at 0 for all seven days, still blocked by
the latitude ceiling below.

24 h is the knee: a 48 h A/B adds only +9 % on the ≥5 count for +53 %
smoothing multiplicity. See
[ADR-0041](../../docs/decisions/0041-widen-composite-window-for-coverage.md).

> ⚠️ **This changes what a value means.** A "daily" value at a 24 h
> half-width is the mean of that day and its two neighbours, not a
> snapshot of it. Every metric computed *across* timesteps — all
> correlations, and Theil-Sen stability — therefore describes a **smoothed
> series**, and consecutive targets share 2 of their 3 source days, so
> correlations are inflated relative to daily data. `bias` / `rmsd` /
> `ubrmsd` stay interpretable but damped. These numbers are not
> comparable to pre-ADR-0041 runs. Keep the window narrow, or document
> the smoothing, when a result depends on within-week variability.

### Metrics are computed on co-valid pairs, with a floor of 5

The kernel is **available-case** (ADR-0039): for each pixel it uses the
timesteps where both sides are present, and scores the pixel only if at
least 5 such pairs exist. So a per-station metric here rests on as few
as 5 observations, and the output does not record how many. Treat these
smoke-run numbers as wiring evidence, not as validation results.

### Time range and bbox are smoke-test narrow by design

Long enough to verify reader wiring and to give the metrics something to
chew on, short enough to finish quickly. Full-archive presets live under
[`presets/`](../../presets/).

### ISMN keeps only quality-`G` observations

Per [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) rev H §
Resolved Decisions #10 and
[ADR-0042](../../docs/decisions/0042-ismn-convert-quality-g-only.md), the
`ismn_stm` reader keeps only ISMN quality-`G` observations and **drops**
every other row before the pivot — a rejected observation contributes
neither a value nor a timestamp. `convert_ismn.json` states
`reader_options.quality_flags: ["G"]` explicitly even though that is
already the default; the preset would have to write
`"quality_flags": null` to keep the full series.

Two consequences for these presets:

- **`ismn_cosmos.zarr` has been re-converted** (Task 96). The store that
  predated rev O was built with a `variable_filter` that matched nothing
  and read the whole archive, and with no `_accepts_flag` check in the
  fill loop. The rebuilt store is 3 165 × 56 and its values span
  **0.0000 … 0.5896 m³/m³** with nothing outside physical range. The old
  one reached 6.9880 and −0.4150, because COSMOS's flagged-out rows
  (`C02,C03,M` and `C01,M`) were being kept.
- **Every ISMN figure moves.** The ISMN store is the *reference* in all
  four shape-2 presets, so its filtered time axis sets the aligned
  `n_reference_timesteps`, and per-station sample sizes drop wherever a
  station reported non-`G` data. Do not compare pre-/post-rev-H ISMN
  results.

### COSMOS rows are never a bare `G`

`quality_flags: ["G"]` matches the ISMN **flag** column, which is a
single comma-joined token. COSMOS writes two columns: the flag
(`G`, or `C02,C03`, or `C01`) and the provider's original flag (`M`).
So a good COSMOS row reads `G M` and its parsed flag is exactly `G` — the
match is equality against `parts[3]`, not a subset test, and a subset
test would silently drop **100 % of COSMOS** (`G,M` is not ⊆ `{G}`).

Measured over the 56 COSMOS `sm` files in 0–0.2 m:

| flag | observations | value range | kept? |
|---|---:|---|---|
| `G,M` | 1 491 835 | 0.0000 … 0.6000 | yes |
| `D03,M` | 202 370 | 0.0080 … 0.4900 | no |
| `C03,M` | 85 378 | 0.4040 … 0.6000 | no |
| `C02,C03,M` | 48 059 | 0.6010 … **6.9880** | no |
| `C01,M` | 1 859 | **−0.3340** … −0.0010 | no |
| `C01,D09,M` | 293 | **−0.4150** … −0.0030 | no |

The `C01*` negatives and the `C02*` values above 1.0 are exactly the
range the pre-fix store exhibited, which is how the two ISMN defects
were told apart: the variable filter (rev O) hit the all-networks store
at 44 % contamination, the `_accepts_flag` gap (rev M) hit this one at
1.1 %, and the COSMOS `N` never moved from 56 because every COSMOS file
in 0–0.2 m is an `sm` file.

### ISMN bbox lives in `reader_options.bbox`

The `IsmnStmReader` reads its bbox filter from
`dataset.reader_options.bbox`, NOT from the outer `DatasetConfig.bbox`
field (the outer bbox is only consulted by `converter.select_gpis` to
pre-narrow `reader.grid`). Both bboxes are set in `convert_ismn.json`
for consistency; `reader_options.bbox` is the one the reader applies.

### Variable names

- SMAP: the vendored reader's primary variable comes from
  `Dataset.variable.short_name` (here `"sm"`). The HDF5 path for the
  soil-moisture dataset is supplied via
  `reader_options.extras.sm.path`. This mirrors `TestLiveSmap` in
  `D:/1_Sources/neo_qa4raster/tests/test_geo_raster_reader.py:643`.
- FY-3B/C/D: variable `"sm"` matches the `FIL_ALL_VALID_RANGE`-clipped
  soil-moisture values in the GeoTIFF.
- ISMN: `"sm"` is the raw filename token (matches
  `VARIABLE_CODES["sm"] = "soil_moisture"` in
  `readers/schema_ismn.py`); the reader maps it back to the canonical
  short name automatically.

### SMAP directory layout

The SMAP path template uses `{year}.{month}.{day}` in the directory part
because the on-disk layout is
`F:/DATA/smap/2017.06.28/SMAP_L3_SM_P_E_20170628_R19240_001.h5` — both
the directory name and the file stem encode the date. The
`extras.sm.path` resolves to the
`Soil_Moisture_Retrieval_Data_AM` group; swap to `_PM` if your file uses
the PM pass. Only the AM pass is read.

The `grid` block in `convert_smap_l3.json` is a **placeholder** and does
not describe the EASE grid; with `regrid_target_grid` set, the reader's
grid is the shared land grid and SMAP `gpi` indexes the HDF5 array flat,
so the placeholder's `n_cols`/`n_rows` are not consulted on the
`hdf5_smap` path.

### FY-3 pass letters

The pass letter is set in `reader_options.template_vars.pass` (not a
top-level `pass` key) and is **not uniform across the archive**: FY-3C
has only a descending (`D`) file for the 2017 window while FY-3B and
FY-3D have ascending (`A`) ones. Check
`F:/DATA/验证数据/卫星数据/FY3{sat}/{year}/` for the suffix actually
present before changing a satellite or a day.

| Config | Satellite | Pass | Window | Output zarr |
|---|---|---|---|---|
| `convert_fy3b_2010.json` | FY-3B | A | 2017-01-01..07 | `F:/DATA/zarr/fy3b_mwri_2017_w01.zarr` |
| `convert_fy3c_2017.json` | FY-3C | D | 2017-01-01..07 | `F:/DATA/zarr/fy3c_mwri_2017_w01.zarr` |
| `convert_fy3d_2018.json` | FY-3D | A | 2018-01-01 | `F:/DATA/zarr/fy3d_mwri_20180101.zarr` |
| `presets/convert/fy3b_2017_s27.json` | FY-3B | A | 2017-07-01..14 | `F:/DATA/zarr/fy3b_mwri_2017_s27.zarr` |
| `presets/convert/fy3c_2017_s27.json` | FY-3C | D | 2017-07-01..14 | `F:/DATA/zarr/fy3c_mwri_2017_s27.zarr` |
| `presets/convert/fy3b_2017q3.json` | FY-3B | A | 2017-07-01..09-30 | `F:/DATA/zarr/fy3b_mwri_2017q3.zarr` |

The July FY-3 configs live in `presets/convert/` rather than beside
their example presets, because the same windows serve the campaign and
the examples; keeping one copy stops the two drifting.

### FY-3 has a latitude ceiling (C and B)

FY-3C's GeoTIFF only carries data for rows 321..1454 of 1800, i.e.
roughly **−55.5° to +58.8°N**, and it has **0** finite pixel-days above
60°N (of 1 291 080). FY-3B is the same product family and measures
identically; **NSMC has 48 002** and **SMAP 56 822** finite pixel-days
above 60°N.

The consequence is exact, not approximate. FY-3C's all-7-day set tops out
at **57.89°N** while SMAP's runs **58.82–72.15°N** (Fennoscandia / West
Siberia). The two sets are disjoint by 0.93°, so `FY3C-all7 ∩ SMAP-all7`
is **0 by geography**, and no configuration or compositing choice changes
it. Do not target NSMC × FY-3C above ~57.9°N and expect overlap.

### Multi-comparison validate config

`validate_fy3_all_ismn.json` exercises the multi-comparison JSON shape:
ISMN as the reference with two comparisons (FY-3B, FY-3C). It
verifies the config schema, the validate CLI's handling of an
arbitrary-length `comparisons` array, and that each comparison matches
against its own time coverage. (It previously had three comparisons;
FY-3D left when the preset was re-windowed to July 2017, because the
mission has no 2017 data.) It has no top-level note field because
the config schema uses pydantic `extra="forbid"` — an unknown key such
as `_note` is a hard `ConfigError`, so the caveats live here instead.
