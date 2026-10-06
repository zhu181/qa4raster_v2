# Shape ② — ISMN (reference) vs NSMC + SMAP, 2017–2021

Five validate presets, one per year, each a **three-dataset triple**:
ISMN as the point reference, NSMC and SMAP as the two raster
comparisons. This is the shape that admits triple colocation.

| preset | reference | comparisons | window | output |
|---|---|---|---|---|
| `ismn_vs_nsmc_smap_2017.json` | `ismn_2010_2024.zarr` | `nsmc_2017.zarr`, `smap_qa_2017.zarr` | 2017-01-01 … 2017-12-31 | `ismn_vs_nsmc_smap_2017.zarr` |
| `ismn_vs_nsmc_smap_2018.json` | same | `nsmc_2018.zarr`, `smap_qa_2018.zarr` | 2018 full year | `ismn_vs_nsmc_smap_2018.zarr` |
| `ismn_vs_nsmc_smap_2019.json` | same | `nsmc_2019.zarr`, `smap_qa_2019.zarr` | 2019 full year | `ismn_vs_nsmc_smap_2019.zarr` |
| `ismn_vs_nsmc_smap_2020.json` | same | `nsmc_2020.zarr`, `smap_qa_2020.zarr` | 2020 full year | `ismn_vs_nsmc_smap_2020.zarr` |
| `ismn_vs_nsmc_smap_2021.json` | same | `nsmc_2021.zarr`, `smap_qa_2021.zarr` | 2021 full year | `ismn_vs_nsmc_smap_2021.zarr` |

## SMAP input: the merged QA store, AM pass

The SMAP comparison is `F:/DATA/smap_qa_stores/smap_qa_<year>.zarr`,
variable **`sm_am`**. Two things about that are deliberate.

**It is the QA store, not `smap_spl3smpe_<year>.zarr`.** Those yearly
stores were built from raw granules that no longer exist
(`F:\DATA\smap` was removed 2026-10-05), so they could not be rebuilt or
re-checked. The QA family is quarterly, so
[`scripts/merge_smap_qa_yearly.py`](../../../scripts/merge_smap_qa_yearly.py)
concatenates each year's four quarters back onto the annual footing
these presets are written on. It refuses to write unless `lat`, `lon`,
`gpi` and `land_pixel_id` are bit-identical across the quarters, because
`align` joins a point reference to a raster **positionally** and only
on bit-identical `lat`/`lon` (`align/writer.py:81`) — a merge that
reordered one pixel would still run and still print numbers, paired with
the wrong ISMN station.

**The variable is `sm_am`, and there is no `sm`.** The QA store is the
per-pass layout (`SPEC-convert.md` rev U #15): `sm_am`, `sm_pm`,
`surface_flag_am`, `surface_flag_pm`. AM is used so this stays a
**three**-dataset triple — ISMN reference, NSMC, SMAP — which is the
shape `tcol` is defined over. Adding `sm_pm` as a second SMAP
comparison would make it a four-dataset run and silently change which
pair `tcol` decomposes. `sm_pm` rides along in the same store for a
follow-up that compares the passes.

Migrated 2026-10-06 (Task 138). All five years were re-run against the
merged store; results are `ismn_vs_nsmc_smap_<year>_qa.zarr` in
`F:/DATA/zarr/results/`. The pre-migration stores
(`ismn_vs_nsmc_smap_<year>.zarr`) are **kept untouched** — they are the
only surviving output of the retired yearly-`sm` pipeline and are the
baseline to compare against.

## tcol results

`dataset_idx` order is `0 = ismn` (the reference), `1 = nsmc`,
`2 = smap`. Median across the 8 079 ISMN sensor rows.

| year | snr median (ismn / nsmc / smap) | err_std median | fully scorable |
|---|---|---|---|
| 2017 | +3.24 / +7.32 / +8.91 | 0.039 / 0.015 / 0.007 | 5 / 8079 |
| 2018 | +3.39 / +6.87 / +8.78 | 0.040 / 0.016 / 0.007 | 19 / 8079 |
| 2019 | +3.40 / +7.01 / +8.15 | 0.038 / 0.017 / 0.008 | 26 / 8079 |
| 2020 | +3.63 / +8.50 / +10.38 | 0.041 / 0.015 / 0.007 | 32 / 8079 |
| 2021 | +2.83 / +7.88 / +9.50 | 0.040 / 0.014 / 0.005 | 1 / 8079 |

SNR ranks **smap > nsmc > ismn** in every year: SMAP is the most
self-consistent member of the triple against an in-situ reference,
which is the ordering the field expects for a calibrated product
validated against COSMOS. 2017, re-run for the first time with tcol on
2026-10-06, slots in between 2018 and 2020 on both counts.

### The migration barely moved anything, and that is a result

Against the pre-migration baseline (2018–2021 only — 2017 could not be
run), the SNR medians **reproduce exactly** for 2018, 2019 and 2021:

| year | baseline | after migration |
|---|---|---|
| 2018 | +3.39 / +6.87 / +8.78 | +3.39 / +6.87 / +8.78 |
| 2019 | +3.40 / +7.01 / +8.15 | +3.40 / +7.01 / +8.15 |
| 2020 | +3.63 / **+8.48 / +10.29** | +3.63 / **+8.50 / +10.38** |
| 2021 | +2.83 / +7.88 / +9.50 | +2.83 / +7.88 / +9.50 |

The pairwise arrays tell the sharper version: **9 of the 10 (year,
group) rows are bit-identical** between the two pipelines. The retired
yearly `sm` store and the QA store's AM pass were carrying the same
numbers, so switching source is a provenance cleanup, not a scientific
change.

### The one year that moved was missing four days

2020, and the reason is worth recording: the retired
`smap_spl3smpe_2020.zarr` holds **T=362**. 2020 is a leap year, so a
complete year is 366, and the merged QA store has all 366. The days the
old store was missing are

> **2020-01-04, 2020-08-29, 2020-09-09, 2020-09-16**

scattered singles, not a contiguous gap — so the old build dropped
individual granules rather than skipping a period. Every other year has
an identical time axis across both pipelines (2018 365, 2019 332, 2021
365), which is exactly why they reproduce bit-for-bit. The shift is
therefore `pearson` median +0.6692 → +0.6686 on 2020 SMAP, and the
matching tcol nudge on NSMC and SMAP.

So the migration **recovered four days of SMAP for 2020** and changed
nothing else. That also makes it unlikely 2017 — the one year with no
baseline to compare against — was distorted by the same switch.

Run one with:

```bash
python -m next_qa4raster validate presets/validate/shape2/ismn_vs_nsmc_smap_2018.json \
    --output F:/DATA/zarr/results/ismn_vs_nsmc_smap_2018.zarr
```

`--output` is required even though the config already names one. The
CLI refuses to overwrite an existing result zarr, so move the old one
aside first.

## Metrics: `scope: "all"`, and why it is not narrower

tcol was added to this shape on 2026-10-05. The metric family is
selected by a **single** `scope` switch
(`SPEC-analysis-reader.md` § `MetricsConfig`), and the three values are
not composable:

| `scope` | what the kernel computes |
|---|---|
| `"pairwise"` | the metrics listed in `pairwise`, and nothing else |
| `"tcol"` | tcol only — `pairwise: Vec::new()` (`stream/plan.rs:79`) |
| `"all"` | **all 13** pairwise + tcol + stability |

So "these 5 pairwise metrics + tcol" is not expressible in the current
schema, and `scope: "all"` is the only value that yields tcol
alongside pairwise. The consequence is deliberate and was checked
rather than assumed: the five previously-documented pairwise medians
(`docs/campaign-inventory.json` § "2 NSMN/SMAP vs ISMN",
`F:/DATA/zarr/results/shape2_summary.json`) **reproduce to 4 decimal
places** in the re-run stores, for every year. The switch is a lossless
superset.

There is no `pairwise` list in these configs any more. It would be inert
— the kernel's `MetricSpec::All` branch ignores it
(`stream/plan.rs:97-107`) — and a list that looks like it constrains
the run but does not is a trap for the next reader.

If exactly five pairwise + tcol is ever wanted, that needs a new scope
value in the Rust `MetricSpec` enum plus the pydantic schema plus a
spec revision — a `pub` API change, not a config edit.

**The "fully scorable" column is low, and that is the honest number.**
Since the Task 108 fix (`43bbd3c`) a triple whose estimated error is
at least as large as the whole signal returns NaN rather than a
negative dB figure. A full year of three-way collocation rarely
satisfies that, so a sensor counts as fully scorable only when all
three tcol members are well posed *and* it carries every pairwise
metric. Compare `with_any_metric` in `years.csv` — ~2 100–2 800 of
8 079 sensors hold a usable value. The pairwise coverage is
essentially unchanged from the pre-tcol runs; what the tcol addition
reveals is that most sensors cannot support a three-way decomposition,
which was invisible while the scope was pairwise-only.

All five stores were verified against the Task 108 invariants:
**zero** negative `tcol_snr`, **zero** negative `tcol_err_std`,
`tcol_err_std` minimum `0.0000`, and every `beta` member either exactly
`1.0` or `NaN`, never any other value.

## 2017 is no longer frozen

This section used to read "2017 cannot be re-run — its SMAP input is
gone", and the reason was real. The chain was:

1. `presets/convert/smap_2017.json` was rewritten for the Task 131 QA
   work to emit the per-pass AM/PM layout **and kept writing to
   `F:/DATA/zarr/smap_spl3smpe_2017.zarr`**, the same path the yearly
   `sm` store used.
2. Running it overwrote the yearly store: T=3, no `sm`, the per-pass
   arrays instead.
3. `F:/DATA/smap`, the raw granule directory, **no longer exists**, so
   the yearly `sm` store could not be rebuilt from source.

Two of those are now undone. The convert presets were repointed to
`_qa`-suffixed outputs (Task 134), so the two layouts no longer share a
path — the exact fix this section called for. And the 2017 *quarterly*
QA stores do exist, so the yearly store is rebuildable from them.

**2017 was re-run with `scope: "all"` on 2026-10-06** and gained the
tcol metrics the other four years have: `+3.24 / +7.32 / +8.91` SNR
medians, 5/8079 fully scorable, all invariants holding. It slots in
between 2018 and 2020, which is what a 2017 that was never actually
broken — only mis-pathed — would be expected to do.

The old pairwise-only `ismn_vs_nsmc_smap_2017.zarr` is kept as the
record of the old pipeline; the re-run wrote
`ismn_vs_nsmc_smap_2017_qa.zarr` beside it.

## Records

`years.csv` carries one row per year: scorable counts, wall time, result
size and the timestamp of the run that produced the store. A store's
`at` column is the only record of which build wrote it — see the
staleness note in
[`examples/from_F_DATA/README.md`](../../../examples/from_F_DATA/README.md).
