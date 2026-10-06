# `presets/` — full-run convert and validate configs

> **These are device-specific settings, not portable templates.** They
> hardcode absolute `F:/DATA/...` paths and dataset ids for one machine,
> and most of them name raw-data roots that have since been retired.
> Read [`DEVICE-SPECIFIC.md`](DEVICE-SPECIFIC.md) before using anything
> here on a different machine. Policy: ADR-0048.

Per-machine run configs for the full workflow, **tracked in git** since
2026-10-06 (branch `device-specific-presets`, ADR-0048). They were excluded
before, which cost the repo its only automated check on the
convert-output / validate-variable binding — the exact mismatch that
destroyed `smap_spl3smpe_2017.zarr` — and left the definition of a
completed 8.03 GiB build unversioned.

Everything here is derived from the exercised configs in
`examples/from_F_DATA/` — the `reader_options` blocks (grids, regexes,
path templates, filters) are copied verbatim from configs that have
actually converted data, not re-typed.

> **The measurements behind every number below are recorded durably in
> [`docs/performance-envelope.md`](../docs/performance-envelope.md).**
> Both files are tracked as of 2026-10-06.

## Contents

```
convert/
  ismn_full.json        ISMN COSMOS, whole archive (1950-01-01..2025-08-01)
  nsmc_2017.json        NSMC, 2017
  fy3b_2017.json        FY-3B MWRI pass A, 2017
  fy3c_2017.json        FY-3C MWRI pass D, 2017
  fy3d_2018.json        FY-3D MWRI pass A, 2018 (its first full year)
  smap_2017.json        SMAP L3 SPL3SMP_E, 2017
validate/
  sat_pairwise_2017.json   NSMC x {FY-3B, FY-3C, SMAP}, pairwise
  sat_tcol_2017.json       NSMC x {FY-3B, FY-3C, SMAP}, triple collocation
  ismn_vs_smap_2017.json   ISMN x SMAP, one row per station
  ismn_vs_fy3_2017.json    ISMN x {FY-3B, FY-3C}, one row per station
```

## How to run

```powershell
# Convert (the convert CLI lives in its own venv)
uv run --directory tools/convert python -m next_qa4raster_convert convert `
    --config presets/convert/nsmc_2017.json

# Validate (root project, not the convert CLI). `--output` is required;
# a validate config also carries it, so prefer to copy from the config.
python -m next_qa4raster validate presets/validate/sat_pairwise_2017.json `
    --output F:/DATA/zarr/results/sat_pairwise_2017.zarr `
    --dataset-cache F:/DATA/zarr --log-level INFO

# Dry-run: parse + plan, no compute. Returns 0 if the config parses
# and every input path exists.
python -m next_qa4raster validate presets/validate/nsmc_vs_smap_2017.json `
    --output F:/DATA/zarr/results/nsmc_vs_smap_2017.zarr --dry-run

# Run a year through the full pipeline (convert -> merge -> verify -> prune)
pwsh -File presets/run_full_archive.ps1 -Mode full -Product nsmc -Year 2017
pwsh -File presets/run_full_archive.ps1 -Mode full -Product smap -Year 2017 -BudgetGB 8

# Run a validate config without hand-typing --output
pwsh -File presets/run_full_archive.ps1 -Mode validate `
    -ValidateConfig presets/validate/nsmc_vs_smap_2017.json -DryRun
```

`run_full_archive.ps1` is the campaign entry point and accepts five
modes (`convert`, `merge`, `full`, `validate`, `campaign`); sizing can come from a
memory budget (`-BudgetGB`) derived from the per-product model
`peak_MB = 400 + T * MB_per_day` (`presets/run_full_archive.ps1:54`).
`-SliceDays` is the low-level escape hatch when the model isn't right for
a new product or a new machine.

`-Mode campaign` drives the whole validation campaign for one product:
every planned year converted at `-SliceDays 365`, merged, then validated
from `presets/validate/<shape>/`. Whole years, because Task 85 measured
quarter-merge at 4 stores per year against 1 whole-year store for the
same result. The planned year lists are **in the script**
(`$CampaignYears`) and are the same ones `scripts/campaign_manifest.py`
reports — if you change one, change the other. `-PlanOnly` prints the
plan and touches nothing, which is the cheap way to check the runner
covers the campaign before paying 30+ hours for it:

```powershell
pwsh -File presets/run_full_archive.ps1 -Mode campaign -Product fy3d -PlanOnly
```

An existing result store is skipped, never deleted, so campaign mode is
resumable and cannot destroy output.

Convert is idempotent on `mtime`: it **will silently skip** a store whose
sources look unchanged, and a *config* change does not invalidate that.
**Delete the store before re-converting** after changing any option.

Validate refuses to overwrite an existing result store (exit 3,
`output path already exists`); delete it, or pass `--overwrite`, which
rewrites the *align* cache but not the output zarr — the kernel never
overwrites it (`crates/rust-core/src/output/writer.rs`,
`src/next_qa4raster/pipeline/run_validation.py`). So in practice you
must `Remove-Item` the output directory first. Switching a run's
`reference.dataset_zarr` also requires deleting the sibling
`*_aligned/` cache, which is keyed to the reference it was built from
and will refuse reuse against a different one.
`--overwrite` on its own re-runs `align` only.

## Building a year that does not fit in RAM (Task 78)

NSMC and SMAP years cannot be converted in one pass on this box (34 GB and
50 GB predicted), so a year is built as calendar quarters and joined with
`merge` (ADR-0043). `build_yearly.ps1` is that procedure, and the order in
it matters:

```powershell
# 1+2+3+4: convert the 4 quarters, merge them, verify, prune the quarters
pwsh -File presets/build_yearly.ps1 -Product nsmc -Year 2017
pwsh -File presets/build_yearly.ps1 -Product smap -Year 2017

# merge + verify only (the quarters are already on disk)
pwsh -File presets/build_yearly.ps1 -Product nsmc -Year 2017 -SkipConvert

# inspect, or keep the quarters
pwsh -File presets/build_yearly.ps1 -Product smap -Year 2017 -DryRun
pwsh -File presets/build_yearly.ps1 -Product smap -Year 2017 -KeepSlices
```

1. **convert** each quarter, via `run_full_archive.ps1 -SliceDays 90`
   (idempotent: a second run re-checks and skips, ~8 s per slice instead
   of ~55 s).
2. **merge** the four quarter stores into `<Name>_<Year>.zarr`, building
   `presets/merge/<product>_<year>.json` on the way.
3. **verify**: the merged `T` equals the sum of the slice `T`, the store is
   sparse-form, it carries `.q4r/land_mask.json`, and it records its four
   inputs.
4. **prune** the quarter stores — *only* after step 3 passes. `merge`
   publishes atomically, so a failed merge leaves no partial yearly store
   and the quarters are still there to retry with.

Each step is appended to `presets/logs/<product>_<year>.log`, and the slice
configs that were actually converted are **kept** in `presets/slices/`
(they used to be deleted, which left no record of the windows a store came
from).

### `short_name` is the dataset, not the slice

`run_full_archive.ps1` used to set `dataset.short_name` to the slice tag
(`nsmc_20170628`). That made the four quarters of a year look like four
different datasets to `merge`, which requires every input of one merge to
carry the same `dataset.short_name` (ADR-0043) — so the merge was refused.
The slice tag is still what the store *path* carries; `short_name` now
stays the product's (`nsmc_2017`, `smap_spl3smpe_2017`).

### 2017, measured

| step | NSMC | SMAP |
|---|---|---|
| quarters | 4 (calendar, 90 d) | 4 (calendar, 90 d) |
| peak RSS / convert | 7.5–7.7 GB | 12.7 GB |
| wall / convert | 48–55 s | 25–26 min |
| merged `T` | 365 | 365 |
| merged `N` | 1 608 531 | 1 608 531 |
| merged arrays | `sm` | `qual`, `sm` |
| merged store on disk | **1.93 GB** (4.37 GiB uncompressed, ratio 0.442) | **0.93 GB** (8.75 GiB uncompressed, ratio 0.106) |
| disk freed by pruning | 2.00 GB | 1.00 GB |
| compresses to | 0.442× | 0.106× (`qual` is mostly low-cardinality flags) |

**Stores are zstd-compressed**, so every `T × N × 8` figure in this file is
an upper bound: NSMC is 1.93 GB against 4.37 GiB of raw `float64`
(0.442×), SMAP is 0.93 GB against 8.75 GiB raw (0.106× — the `qual`
flag array has very low entropy). The ratio is array-dependent, not
uniform; budget 0.1–0.5× per array. The ADR-0043 "disk doubles during
a merge" estimate (~66 GiB for shape ③) is built from the uncompressed
arithmetic — the real peak is lower, and it is per-product (one
product's slices + its yearly store), not whole-campaign, because the
prune follows each product's verified merge.

### Running under an agent sandbox

`F:/DATA/zarr` is outside the repository, so an agent session with a
workspace-scoped file sandbox cannot publish there: the atomic
`<output>.tmp` → rename fails with `PermissionError: [WinError 5]` *after*
the convert has done all its work. Run the campaign with full filesystem
access, or the slices will appear to convert and then vanish.

---

## The two numbers that drive everything

**Memory is set by `T`, not by disk size.** Both the converter and
`align` allocate one full `(T, N)` `float64` buffer:

| | bytes |
|---|---|
| convert, one variable | `T × N × 8` |
| `align`, per comparison | `T × N × 9` (`float64` value + `uint8` flag) |

with `N = 1 608 531` for the SMAP 9 km land set. At `T = 365` that is
**4.4 GiB** per convert variable and **4.9 GiB** per aligned comparison.
Convert is heavier still, because the readers hold their own
`(T, H, W)` source cube *and* every decoded timestep alongside it.

**Consequence: a full-archive single store is not runnable.**
`convert` has no append mode and there is no merge utility — it writes a
fresh store (`rmtree` + `mkdir`). So a single store spanning the whole
archive would need the whole archive in RAM at once:

| product | archive | files | on disk | single-store RSS |
|---|---|---|---|---|
| NSMC | 2002–2024 | 24 797 | 216 GB | ~108 GB |
| FY-3B | 2010–2019 | 3 190 | 83 GB | ~39 GB |
| FY-3C | 2013–2020 | 2 572 | 66 GB | ~33 GB |
| FY-3D | 2018–2024 | 2 498 | 65 GB | ~38 GB |
| SMAP | 2017–2021 | 1 793 | **1 197 GB** | ~250 GB |
| ISMN | 1950–2025 | 38 097 | 44 GB | 0.9 GB |

Only ISMN is small enough to keep as one store — `N = 56` stations, so
`T × N × 8` is 39 MB even at `T = 86 074`. That is why
`convert/ismn_full.json` is the one un-sliced preset.

**Full-archive work is therefore a loop over slices.** See
`run_full_archive.ps1` in this directory.

---

## Measured convert cost

Full methodology, every measurement, and the corrections log are in
[`docs/performance-envelope.md`](../docs/performance-envelope.md).
This section is the quick reference.

30-day slices, `N = 1 608 531`, 8 logical CPUs. "Cold" is the first pass
over the source files (page cache empty) — the honest number for a
full-archive sweep, since 1.2 TB of SMAP will never sit in page cache.

| product | wall / 30 d (cold) | wall / 30 d (warm) | peak RSS | s / day | MB / day |
|---|---|---|---|---|---|
| NSMC (`envi_bsq`) | 42.7 s | 20.5 s | 3 181 MB | 1.42 | 92.7 |
| FY-3C (`geotiff_strip`, W=24) | 622 s | 558 s | 2 278 MB | 20.7 | 62.6 |
| SMAP (`hdf5_smap`) | 471 s | 280 s | 4 517 MB | 15.7 | 137.2 |
| ISMN (whole archive, T=86 074) | 1 272 s | — | 834 MB | — | flat in T |

FY-3 is ~15× the per-day cost of NSMC because the swath path builds a
`cKDTree` over the swath and runs a 1.6 M-iteration query **per target
timestep per in-window file** — with `composite_window_hours = 24.0`
that is ~3 tree builds and queries per target day
(ADR-0041).

### One year (`T = 365`)

| product | wall | peak RSS | verdict on 32 GB |
|---|---|---|---|
| NSMC | 8.6 min | **24.3 GB** | ✓ fits (model predicts 28.0 GB) |
| FY-3B / C / D | 2.10 h each | **23.2 GB** | ✓ fits |
| SMAP | 1.71 h | **23.8 GB** | ✓ fits, one job at a time |

SMAP and NSMC are **measured**, not extrapolated. The 2018 full-year
convert self-reported `PEAK_RSS_MB=23762.3` in 6 168.5 s; the NSMC
figures are the 14-year campaign's actual peaks.

**The SMAP "✗ swaps" verdict is corrected.** This table previously read
50.5 GB and "✗ swaps", and the same claim was repeated in ADR-0043 and
the campaign intent. The `539 + 132.6·T` model that produced it fits
small `T` well — it predicts 1 202 MB at `T = 5` against 1 207.2 MB
observed — but does not hold to `T = 365`, where it over-predicts by a
factor of two.

Its 23.8 GB peak is in the **read phase**, not the write: the reader
holds `sm` and `qual` as float32 `(365, 1 608 531)` matrices while
decoding, and free physical memory drops to **566 MB** at the high
point. It fits this 32 GB box, but only one such convert can run at a
time.

**What actually bounds a full SMAP year is wall time**: 1.71 h, of
which **5 562 s (92.7 min) is the provenance hash** re-reading 240.19 GB
of HDF5. The hash needs whole files; the convert reads 5.6% of each
one. Full detail and the measurement table are in
[`docs/performance-envelope.md`](../docs/performance-envelope.md) §
SMAP full-year.

### Extrapolated to the whole archive

| product | wall (cold) |
|---|---|
| NSMC 2002–2024 | 9.8 h |
| FY-3B 2010–2019 | 16.5 h |
| FY-3C 2013–2020 | 13.3 h |
| FY-3D 2018–2024 | 12.9 h |
| SMAP 2017–2021 | 15.7 h |
| ISMN full | 21.2 min |
| **total** | **≈ 68.5 h ≈ 2.9 days** |

That total is *unchanged by slicing* — slicing changes memory, not the
work done. It is a single-machine, single-job figure; the runs
parallelise across slices if you launch several.

The SMAP row was 7.8 h until Task 104. That figure came from the warm
per-day convert rate and **omitted provenance hashing entirely**, which
costs 5 562 s (92.7 min) per year of uncached source on this volume;
5 × 1.55 h is added here. The 1.71 h/year is the measured 2018
convert; the archive total is that figure times five, not a measurement.

## Choosing a slice length

`peak ≈ 400 MB + T × (MB/day)`. On this 32 GB machine, budgeting 24 GB
of usable RAM:

| product | max `T` | `T` for 8 GB | for 16 GB | for 24 GB |
|---|---|---|---|---|
| NSMC | 92.7 MB/day | 82 | 168 | 254 |
| FY-3 | 62.6 MB/day | 121 | 249 | 377 |
| SMAP | 137.2 MB/day | 55 | 114 | 172 |

**A 90-day (quarter) slice is the safe default on this box** — every
product fits with large headroom:

| product | peak @ T=90 | wall @ T=90 |
|---|---|---|
| NSMC | 8.7 GB | 2.1 min |
| FY-3 | 6.0 GB | 31 min |
| SMAP | 12.8 GB | 24 min |

The 2017 presets in `convert/` are **year-scoped**, which is the natural
scientific unit and fits FY-3 on this machine, but **NSMC and SMAP years
will swap here**. Use `run_full_archive.ps1 -SliceDays 90` for those, or
run the year presets on a ≥64 GB machine.

### The one real cost of slicing

`composite_window_hours = 24.0` reaches ±1 day, so a slice's **first and
last day** lose the neighbour that lies outside the slice. With 90-day
slices that is 8 days a year with a thinner composite (~2 % of days).
Two consequences:

- Metrics that pool the whole time axis are affected only in proportion
  to those days.
- **Do not change `T` per slice and then compare metrics across slices**
  as if they came from one run — a per-slice correlation is a
  per-slice statistic, which is the standard annual/seasonal framing but
  is *not* the same as a correlation computed over the union.

---

## Measured validate cost

`N = 1 608 531`, 2 comparisons, 5 pairwise metrics, 8 logical CPUs.
Kernel time excludes `align`.

| `T` | kernel wall | total wall | peak RSS | fully scorable |
|---|---|---|---|---|
| 7 | 949 s | 949 s | — | 4 822 |
| 30 | 1 501 s | 1 586 s | 1 205 MB | 1 008 047 |

Two-point fit: **`wall ≈ 781 + 24.0 × T` seconds.**

| `T` | wall | peak RSS |
|---|---|---|
| 90 (quarter) | 49 min | 1.8 GB |
| 365 (year) | **2.65 h** | **5.8 GB** |

**Why the linear extrapolation is trustworthy here.** The scorable-pixel
count jumped **209×** from `T = 7` to `T = 30` (4 822 → 1 008 047) while
wall time rose only **1.58×**. Metric compute is therefore *not* the
bottleneck — the per-pixel column read and `compact_finite_pairs` are,
and those are strictly linear in `T`. So the marginal 24 s/day is a
sound basis for extrapolation, and the dominant term at `T = 365` is
still I/O.

**Validation is far cheaper than conversion** — a year needs 5.8 GB and
under 3 hours, versus 23–50 GB and 8.6 min–2.1 h for a convert. If you
must choose where to spend RAM, spend it on convert.

### Disk footprint

| artefact | bytes | 1 year |
|---|---|---|
| converted store (1 variable) | `T × N × 8` | 4.4 GiB |
| converted store (SMAP: `sm` + `qual`) | `2 × T × N × 8` | 8.8 GiB |
| aligned store, per comparison | `T × N × 9` | 4.9 GiB |
| result store | `N × n_metrics × n_cmp × 8` | ~0.2 GB, flat in `T` |

`sat_pairwise_2017.json` (3 comparisons, 1 year) therefore writes
**~14.8 GiB** of `*_aligned` stores plus ~0.2 GB of results.

---

## Preset inventory and what each one exercises

| preset | why it exists |
|---|---|
| `convert/ismn_full.json` | whole ISMN archive in one store; one store serves every satellite year via `time_range`, and `N = 56` makes it the only un-sliced convert |
| `convert/nsmc_2017.json` | dense daily reference; `envi_bsq` + bilinear regrid, no composite step |
| `convert/fy3b_2017.json` | `geotiff_strip` pass **A**; the composite path that ADR-0041 widened |
| `convert/fy3c_2017.json` | `geotiff_strip` pass **D** |
| `convert/fy3d_2018.json` | 2018 — FY-3D's archive starts mid-2018, so 2018 is its first full year |
| `convert/smap_2017.json` | `hdf5_smap`, two arrays (`sm`, `qual`); 682 MB per granule |
| `validate/sat_pairwise_2017.json` | satellite × satellite over a full year, three comparisons |
| `validate/sat_tcol_2017.json` | triple collocation; needs ≥3 datasets on a common grid, so the sparse SMAP stays in |
| `validate/ismn_vs_smap_2017.json` | the (b) goal — real satellite vs ISMN — one row per station |
| `validate/ismn_vs_fy3_2017.json` | same, against the two dense FY-3 products |

## Known limits

- **FY-3 has a latitude ceiling.** FY-3C and FY-3B carry **0** finite
  pixel-days above 60 °N; FY-3C's all-7 set tops out at **57.89 °N**
  while SMAP's runs **58.82–72.15 °N**. A FY-3 × SMAP all-7 intersection
  is therefore 0 by geography, not by bug. Do not plan a circumpolar
  comparison on FY-3.
- **A longer conversion window is not a coverage fix.** With the ~5-day
  orbit near-repeat, raising `T` makes all-`T` coverage strictly harder;
  it only enlarges the available-case sample.
- **Read convert stores by array name, never by position.**
  `array_keys()` order is not stable across processes when a store holds
  more than one data array — SMAP holds both `qual` and `sm`. Selecting
  by position silently measures the wrong variable.
- `composite_window_hours` is a **half-width**, and every swath's
  observation time is the *filename midnight* — the real overpass
  time-of-day is not read. `24.0` therefore composites that day with its
  two neighbours, and a "daily" value is a 3-day mean (ADR-0041).
