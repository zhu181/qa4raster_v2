# SMAP L3 (SPL3SMP_E) — original data structure and layer catalogue

> **Status:** exploration output, not a spec. No implementation depends
> on this file. It is the measured reference that a SMAP `convert`
> spec cites.
>
> **Scope is settled elsewhere.** The layer set, the passes, the dtypes
> and the filtering policy are decided in
> [`docs/intent/smap-qa-stores.md`](../intent/smap-qa-stores.md)
> (confirmed 2026-09-26), recorded in
> [`specs/SPEC-convert.md` rev U](../../specs/SPEC-convert.md)
> Resolved Decisions #13–#18, and governed by
> [`ADR-0046`](../decisions/0046-convert-source-precision-and-rust-core-f32.md).
> **This document is the measurement record; those are the scope
> record.** Where the two could be read as disagreeing, those win and
> this file is the one out of date.
>
> **Reproduce.** All commands are run from the repo root with the
> `tools/convert` virtualenv, the only environment that has `h5py`:
>
> ```powershell
> $py = ".\tools\convert\.venv\Scripts\python.exe"
> $g  = "F:\DATA\smap\2017.07.01\SMAP_L3_SM_P_E_20170701_R19240_001.h5"
> & $py scripts\inspect_smap_h5.py       $g --profile   # full HDF5 tree
> & $py scripts\summarize_smap_h5.py                    # compact table
> & $py scripts\survey_smap_store.py "F:\DATA\smap" --sample 14
> & $py scripts\smap_layer_inventory.py  $g --all-granules
> & $py scripts\check_smap_land_variance.py <4 granules>
> & $py scripts\smap_layer_decision_table.py <4 granules>
> & $py scripts\verify_smap_geometry.py   $g
> & $py scripts\check_smap_polar_overlap.py $g
> & $py scripts\probe_smap_granules.py    $g --flag-hist
> & $py scripts\check_smap_final_scope.py <4 granules>   # § 9 drop-set check
> ```
>
> `check_smap_final_scope.py` is the one that backs § 9: it tests
> whether `retrieval_qual_flag` is redundant given the `soil_moisture`
> fill, and measures what `surface_flag` actually rejects.
> `smap_layer_decision_table.py` produces the § 4 / § 6 cost model.

---

## 1. The store

```
F:\DATA\smap\<YYYY.MM.DD>\SMAP_L3_SM_P_E_<YYYYMMDD>_R19240_<seq>.h5
```

| | |
|---|---|
| Day directories | 1 826 |
| Granules | **1 793** |
| Coverage | 2017-01-01 … 2021-12-31 (98.2 % of span) |
| Total size | **1 196.71 GB** (median 674 MB/granule) |
| Product | `L3_SM_P_E` / `SPL3SMP_E`, uniformly release `R19240` |
| Sequence suffix | `001` ×1790, `002` ×1, `003` ×2 |
| File types present | **`.h5` only** |

The metadata references `.qa` quick-look files, `.xml` and browse
images. **None of them are in this store.** A dump of "the original
data store" is therefore a dump of the HDF5 granules and nothing else.

### 1.1 Coverage gaps

2017, 2018, 2020 and 2021 are complete. **2019 is missing 33
consecutive days: 2019-06-20 … 2019-07-22.** The day directories exist
but are empty. A conversion either emits 332 timesteps for 2019 or
synthesises the gap; `SPEC-convert.md`'s time axis must state which.

### 1.2 Degraded granules

Seven granules are far below the 674 MB median (47–275 MB). They are
**not** corrupt — all datasets read cleanly. They are days where the
composite has little or no data, e.g. 2018-05-05 has **zero** valid
retrievals in all four groups. A conversion must not assume a uniform
per-file payload or a uniform valid-pixel count.

---

## 2. File structure

Each granule holds **35 groups** and **184 distinct datasets**.

| Group | Grid | Named layers | Canonical layers |
|---|---|---:|---:|
| `Soil_Moisture_Retrieval_Data_AM` | 1624 × 3856 | 51 | 46 |
| `Soil_Moisture_Retrieval_Data_PM` | 1624 × 3856 | 51 | 46 |
| `Soil_Moisture_Retrieval_Data_Polar_AM` | 2000 × 2000 | 51 | 46 |
| `Soil_Moisture_Retrieval_Data_Polar_PM` | 2000 × 2000 | 51 | 46 |
| `Metadata/*` (31 nodes) | — | 0 | 152 attributes |

```
46 canonical layers x 4 half-orbit grids = 184 distinct arrays
```

### 2.1 Hard-link aliases — 51 names, 46 arrays

Five layers per group are HDF5 **hard links** to another name in the
same group. Same object id, same bytes, two names:

```
soil_moisture            == soil_moisture_dca
albedo                   == albedo_dca
retrieval_qual_flag      == retrieval_qual_flag_dca
roughness_coefficient    == roughness_coefficient_dca
vegetation_opacity       == vegetation_opacity_dca
```

The `_dca` spelling is the algorithm-explicit one; the plain name is the
documented default and is what downstream consumers cite. **A dump that
iterates `for name in group` writes each of these twice.** Aliases must
be resolved deliberately and recorded in the manifest.

### 2.2 The PM naming asymmetry

The PM groups spell every layer with a `_pm` suffix and the AM groups
do not:

```
AM group:   soil_moisture        soil_moisture_scah    latitude
PM group:   soil_moisture_pm     soil_moisture_scah_pm latitude_pm
```

Both groups carry the **same 46 layers**. A converter keyed on literal
HDF5 paths needs 92 distinct paths for AM+PM, not 46.

### 2.3 Storage layout

| | |
|---|---|
| Chunking | `(1, N_COLS)` — one row per chunk, row-major |
| Compression | gzip level 2 |
| Achieved ratio | 0.143× (≈7×) vs uncompressed |

**No chunk is shared between layers.** Each layer is a clean sequential
row-chunk scan, so reading more layers costs linear time with no
read amplification. This is the single most favourable fact about the
format for a wider conversion.

---

## 3. How to read the layer names

The product runs **three soil-moisture retrieval algorithms**, and most
layer names carry a suffix naming which one they belong to:

| Suffix | Algorithm | Polarisation |
|---|---|---|
| *(none)* / `_dca` | **DCA** — Dual-channel Algorithm | H + V |
| `_scah` | **SCA-H** — Single-channel Algorithm, H-pol | H |
| `_scav` | **SCA-V** — Single-channel Algorithm, V-pol | V |

DCA is the default product. SCA-H and SCA-V exist for conditions where
the vertical channel is unusable. Where a layer has no suffix
(`bulk_density`, `surface_temperature`, `tb_h_corrected`) it is a
**shared input**, not a per-algorithm quantity.

---

## 4. Layer catalogue

46 canonical layers. `STATIC` / `dense` is **measured**: the layer's
values on the frozen 1 608 531-pixel land set, compared across
granules spanning 2017–2021. Cost is 5 years (1 760 timesteps), AM+PM,
at the source's own precision — which for every layer in this catalogue
is already `float32` or a `uint16` bitfield, i.e. what
`SPEC-convert.md` rev U #13 will write unchanged. (The `float64`
widening this catalogue's § 6.1 measures is `convert`'s doing, not the
product's.)

**Only two of these 46 are kept** — `soil_moisture` and `surface_flag`.
The other 44 are catalogued here so the cost of dropping them is a
measurement rather than an assumption; see § 9.

### 4.1 Science — soil moisture (4 layers)

The retrievals themselves. `cm**3/cm**3` volumetric.

| Layer | Dtype | Valid range | Kind | GB/5yr | What it is |
|---|---|---|---|---|---|
| `soil_moisture` (= `_dca`) | float32 | 0.02 – 0.5 | dense | 2.29 | DCA retrieval. The product of record. |
| `soil_moisture_scah` | float32 | 0.02 – 0.5 | dense | 2.29 | SCA-H retrieval, H-pol only. |
| `soil_moisture_scav` | float32 | 0.02 – 0.5 | dense | 2.29 | SCA-V retrieval, V-pol only. |
| `soil_moisture_error` | float32 | 0.0 – 0.2 | **STATIC** | 0.013 | Net uncertainty on the DCA value. *The ATBD marks the calculation method as TBD, and it is near-100 % fill in every granule tested — treat as unusable, not merely uninformative.* |

`soil_moisture` is the only science layer kept (§ 9). The two SCA
variants are a **different answer to the same question**, not a
supplement to it — useful precisely when you want to know how much of
the inter-satellite disagreement is retrieval-algorithm choice.

### 4.2 Retrieval quality (9 layers)

`uint16` bitfields. **The bits are the information** — they must be
stored raw and unscaled, never normalised to a float score. One of
these nine, `surface_flag`, is kept (§ 9).

| Layer | Kind | GB/5yr | Bits | Kept |
|---|---|---:|---:|---|
| `retrieval_qual_flag` (= `_dca`) | dense | 1.15 | 4 | no — see § 8.3 |
| `retrieval_qual_flag_scah` | dense | 1.15 | 4 | no |
| `retrieval_qual_flag_scav` | dense | 1.15 | 4 | no |
| `surface_flag` | dense | 1.15 | 12 | **yes** |
| `grid_surface_status` | **STATIC** | 0.006 | 1 | static store |
| `tb_qual_flag_h` | dense | 1.15 | 16 | no |
| `tb_qual_flag_v` | dense | 1.15 | 16 | no |
| `tb_qual_flag_3` | dense | 1.15 | 14 | no |
| `tb_qual_flag_4` | dense | 1.15 | 14 | no |

`retrieval_qual_flag` — documented as four bits deciding whether a
retrieval happened:

| Mask | Bit | Documented meaning |
|---|---|---|
| `1s` | 0 | `Retrieval_recommended` |
| `2s` | 1 | `Retrieval_attempted` |
| `4s` | 2 | `Retrieval_success` |
| `8s` | 3 | `FT_retrieval_success` (freeze/thaw) |

> **These meanings do not survive contact with the data.** Measured over
> the land set, `Retrieval_success` is set on 100 % of pixels with *no*
> soil moisture and 9.5 % of pixels with some, and `Retrieval_attempted`
> is set on **zero** pixels that have a value. The mapping is not
> recoverable from the archive. See § 8.3 — this is why the layer is
> dropped rather than reinterpreted.

> **Bit 0 is `Retrieval_recommended`, not a validity flag.** It is set
> on **~93 % of the entire global grid, ocean included.** The current
> convert filters on exactly this bit (`FIL_BITMASK bits=1`), so that
> filter is not a data gate at all. The real gate is the fill value
> plus the land mask. A conversion that documents its quality policy
> must say which bit it means; bit 2 (`Retrieval_success`) is the one
> that corresponds to "a value was produced".

`surface_flag` — **the kept quality layer**. 12 bits describing the
ambient surface conditions: `9_km_static_water_body`,
`radar_water_body_detection`, `coastal_proximity`, `urban_area`,
`precipitation`, `snow_or_ice`, `permanent_snow_or_ice`,
`radiometer_frozen_ground`, `model_frozen_ground`,
`mountainous_terrain`, `dense_vegetation`, `nadir_region`.

It is stored **raw and unfiltered** — `convert` does not decide what
`nadir_region` or `urban_area` should mean for a given study
(`SPEC-convert.md` rev U #17). Measured share of valid land pixels with
each bit set, which is why the reject policy cannot be a default:

| bit | reason | % of valid |
|---:|---|---:|
| 7 | `radiometer_frozen_ground` | **42.6 %** |
| 10 | `dense_vegetation` | **27.8 %** |
| 0 / 1 | `static_water_body` / `radar_water_body_detection` | 15.2 % each |
| 5 | `snow_or_ice` | 4.6 % |
| 2 | `coastal_proximity` | 4.2 % |
| 3 | `urban_area` | 2.9 % |
| 4 | `precipitation` | 2.4 % |
| 9 | `mountainous_terrain` | 1.7 % |
| 6 | `permanent_snow_or_ice` | 1.5 % |
| 8 / 11 | `model_frozen_ground` / `nadir_region` | 0.0 % each |

A policy rejecting every set bit would discard most of the archive, and
bits overlap, so the counts do not sum to 100. Choosing which bits
rejects a pixel is a research decision made at validation time.
Reproduce with `check_smap_final_scope.py`.

`tb_qual_flag_*` — 14–16 bits each: range, RFI detection and
correction, NEDT, sun/moon/galaxy corrections, atmosphere correction,
Faraday rotation, water correction, RFI check/clean, and a
`null_value_bit` at bit 12 that is *not* a quality signal.

`grid_surface_status` — 0 = land, 1 = water. Cheap and worth keeping:
it is a product statement about the cell, independent of whether a
retrieval was attempted.

### 4.3 Brightness temperature and acquisition time (8 layers)

The **radiometric inputs** to the retrieval. This is the physics.

| Layer | Dtype | Units | Kind | GB/5yr | What it is |
|---|---|---|---|---|---|
| `tb_h_corrected` | float32 | K | dense | 2.29 | H-pol TB, 9 km, water-body adjusted. |
| `tb_v_corrected` | float32 | K | dense | 2.29 | V-pol TB, 9 km, water-body adjusted. |
| `tb_h_uncorrected` | float32 | K | dense | 2.29 | H-pol TB, 36 km, before water adjustment. |
| `tb_v_uncorrected` | float32 | K | dense | 2.29 | V-pol TB, 36 km, before water adjustment. |
| `tb_3_corrected` | float32 | K | dense | 2.29 | 3rd Stokes parameter, water-body adjusted. |
| `tb_4_corrected` | float32 | K | dense | 2.29 | 4th Stokes parameter, water-body adjusted. |
| `tb_time_seconds` | float64 | s | dense | 4.58 | Mean acquisition time of the TB footprints, epoch seconds. |
| `tb_time_utc` | **\|S24** | — | dense | **13.74** | The same instant rendered as ISO-8601 text. |

**`tb_time_utc` is redundant.** It is a text rendering of
`tb_time_seconds` to millisecond precision
(`2017-07-01T21:39:43.470Z` against the same epoch second). float64
epoch seconds resolves ~1 µs at 2017, so the milliseconds survive
exactly. It is **20.6 % of the entire store** and dropping it loses
nothing.

**3rd and 4th Stokes parameters are not used by any published SMAP
soil-moisture algorithm** — DCA is H+V polarisation, SCA is
single-channel. They are safe to drop unless you intend to build
something SMAP has not published.

Note the two spatial scales: `*_corrected` is the 9 km product grid;
`*_uncorrected` is on the **36 km** footprint the radiometer natively
sees. They are not co-registered to the same resolution.

### 4.4 Ancillary — the retrieval's inputs (19 layers)

**19 of 46 (41 %) are STATIC** — their values never move on the land
set. All 19 together cost **0.225 GB** across five years. They are
effectively free; there is no reason to drop any of them.

#### 4.4.1 Static (11 layers, 0.146 GB)

| Layer | Units | Range | What it is |
|---|---|---|---|
| `bulk_density` | — | 0 – 2.65 | Soil bulk density. DCA τ-ω model input. |
| `clay_fraction` | — | 0 – 1 | Soil clay fraction. DCA τ-ω model input. |
| `roughness_coefficient` (+`_scah`,`_scav`) | — | 0 – 1 | Bare-soil roughness, per algorithm. |
| `albedo` (+`_scah`,`_scav`) | — | 0 – 1 | Surface diffuse reflecting power, per algorithm. |
| `static_water_body_fraction` | — | 0 – 1 | Water fraction from a DEM-derived static water body map. |
| `radar_water_body_fraction` | — | 0 – 1 | Water fraction from the SAR water-detection algorithm. |
| `freeze_thaw_fraction` | — | 0 – 1 | Fraction of the cell flagged frozen. |
| `grid_surface_status` | — | 0 – 1 | Land / water. *(see §4.2)* |

#### 4.4.2 Varying (8 layers, 18.32 GB)

| Layer | Dtype | Units | GB/5yr | What it is |
|---|---|---|---|---|
| `vegetation_water_content` | float32 | kg/m² | 2.29 | Canopy water. |
| `vegetation_opacity` (+`_scah`,`_scav`) | float32 | — | 2.29 ea | Vegetation opacity, per algorithm. |
| `surface_temperature` | float32 | K | 2.29 | Land-surface temperature from GMAO GEOS-5. |
| `surface_water_fraction_mb_h` | float32 | — | 2.29 | Gain-weighted static-water fraction in the **H-pol** footprint. |
| `surface_water_fraction_mb_v` | float32 | — | 2.29 | The same in the **V-pol** footprint. |
| `boresight_incidence` | float32 | degrees | 2.29 | Antenna boresight angle to the surface normal. |

The vegetation/water/surface terms are *radiative-transfer inputs to
the retrieval*, recomputed per day because the observation geometry
moves. `surface_water_fraction_mb_*` is what the `_corrected`
brightness temperatures were adjusted by — keeping the correction
inputs alongside the corrected outputs is what makes the TB stack
auditable.

### 4.5 Grid geometry (6 layers, 0.079 GB — all STATIC)

| Layer | Dtype | Range | What it is |
|---|---|---|---|
| `latitude` | float32 | — | Latitude of the Earth-based grid-cell centre. **No `_FillValue` attribute.** |
| `longitude` | float32 | — | Longitude of the cell centre. **No `_FillValue` attribute.** |
| `latitude_centroid` | float32 | −90 – 90 | Footprint-weighted mean latitude of the contributing TB observations. |
| `longitude_centroid` | float32 | −180 – 180 | Footprint-weighted mean longitude. |
| `EASE_row_index` | uint16 | 0 – 1623 | Row index of the containing M09 cell. |
| `EASE_column_index` | uint16 | 0 – 3855 | Column index of the containing M09 cell. |

The `*_centroid` pair is the **observation** location, the plain pair
is the **cell** location. They differ where a cell's contributing
footprints are asymmetric. Keeping both preserves the distinction
between "where the cell is" and "where SMAP actually looked".

**The EASE index layers are exactly positional**: at every pixel
carrying a retrieval, `EASE_row_index == arange(1624)` and
`EASE_column_index == arange(3856)`. The full-grid pixel id is
therefore just `row * 3856 + col`, which is what
`grids/smap_grid.py` already assumes. Verified against the frozen asset:
**100 % of a granule's retrievals fall inside the 1 608 531 land
pixels, and lat/lon agree bit-exactly (max |Δ| = 0).**

---

## 5. Static versus varying — the measurement

Restricting the comparison to the land pixels `convert` actually keeps:

| | Count | 5-yr cost |
|---|---:|---:|
| STATIC — `(N,)` vector, one per layer | **19** | 0.225 GB (0.3 %) |
| dense — `(T, N)` array per layer | **27** | 66.41 GB (99.7 %) |

> **A methodological warning.** Hashing the whole 6 262 144-cell plane
> — fill pattern included — makes *all 51 layers* look time-varying,
> because the daily processing footprint moves. Only 110 767 of the
> 1 608 531 land pixels carry a value on all four sample granules, so
> the full-plane hash differs on the other 1.5 M. Any variance analysis
> that does not restrict to the land set will reach the wrong answer.
> `check_smap_land_variance.py` asserts that `soil_moisture` reports as
> varying and fails loudly otherwise, for exactly this reason.

### 5.1 The footprint is stable, but not daily

| Pair | Valid px | Overlap |
|---|---:|---:|
| 2017-07-01 vs 2021-07-04 (same season, 4 yr apart) | 829 k / 831 k | **97.6 %** |
| 2020-07-04 vs 2021-07-04 | 822 k / 831 k | 78.3 % |
| 2017-07-01 vs 2018-07-01 | 829 k / 839 k | 75.7 % |
| 2017-06-28 vs 2017-06-30 (adjacent days) | 849 k / 797 k | 55.8 % |
| 2017-07-01 vs 2018-03-15 (degraded granule) | 829 k / 460 k | 10.7 % |

The grid geometry is **fixed** — a per-point match test over 20 000
sampled retrievals gave an offset of exactly (0, 0) for every matched
location, and 2017-07-01 vs 2021-07-04 agrees to 97.6 %. The
low-overlap cases are *degraded granules*, not grid drift.

---

## 6. Cost

> **The drop decision is closed** — see § 9. The intermediate cuts are
> kept because they are the evidence for *why* it closed where it did,
> not because they are still options.

Five years, 1 760 timesteps, 1 608 531 pixels, **AM+PM**, at source
precision.

| Cut | GB | Removed |
|---|---:|---|
| All 46 layers | 66.64 | — |
| − `tb_time_utc` | 52.90 | text rendering of `tb_time_seconds`; **zero information loss** |
| − 3rd/4th Stokes | 46.03 | `tb_3/4_corrected`, `tb_qual_flag_3/4`; unused by any published SM algorithm |
| − all 8 `tb_*` dense | 30.00 | the retrieval's physics input |
| Science + quality only | 16.26 | every varying ancillary as well |
| **Chosen: `soil_moisture` + `surface_flag`** | **3.44** | everything else, on the grounds it is useless to this research |

**The 19 static layers were never part of this decision.** At 0.3 % of
the budget they are free, and they are the documented assumptions behind
every retrieval in the store. They go to their own `(N,)` output
(`SPEC-convert.md` rev U #16) because a `(T, N)` array asserts a
temporal variation that does not exist — not to save bytes.

### 6.1 The existing stores are wasting half the space

`F:/DATA/zarr/smap_spl3smpe_2017.zarr` holds:

| Array | Shape | Dtype | Source dtype |
|---|---|---|---|
| `sm` | (365, 1608531) | **float64** | float32 |
| `qual` | (365, 1608531) | **float64** | **uint16** |
| `gpi`, `land_pixel_id` | (1608531,) | int64 | — |
| `lat`, `lon` | (1608531,) | float64 | float32 |
| `time` | (365,) | int64 | — |

`sm` is 2× and `qual` is **4×** wider than the source. Both are fixed by
`SPEC-convert.md` rev U #13 (data arrays become uniform `float32`) and
#14 (flag arrays take the source's width). The store also already
contains the static `(N,)` array kind the new design needs (`gpi`,
`land_pixel_id`, `lat`, `lon`), so adding 19 more static layers
introduces no new schema concept.

> **The `lat` / `lon` rows must stay `float64`.** SMAP's own granules
> carry coordinates as `float32`, and it is tempting to put them in the
> same bucket. Do not: `align` joins positionally only when `lat` and
> `lon` are **bit-identical**
> (`src/next_qa4raster/align/writer.py:81`), and NSMC / FY-3 regrid onto
> the shared grid as `float64`. Storing SMAP's coordinates at source
> precision would fail every SMAP × NSMC and SMAP × FY-3 pair's grid
> check. See `SPEC-convert.md` rev U #13.

---

## 7. Metadata

`Metadata/*` is a 31-node ISO-19139 tree with **152 attributes**, plus
two large XML documents stored as root attributes:

| Attribute | Size |
|---|---:|
| `iso_19139_dataset_xml` | 182 713 chars (with `_md5`) |
| `iso_19139_series_xml` | 32 201 chars (with `_md5`) |

Nodes: `DatasetIdentification` (21 attrs — UUID, release, ECS version,
fileName, format/version, status), `SeriesIdentification` (18),
`Extent` (7 — spatial bounds and the date range), `ProcessStep` (21 —
algorithm title/version/date, software version, epoch dates),
`GridSpatialRepresentation` (+ `Row`/`Column` dimension sizes and
resolutions), `Lineage` (7 children — **including the L2 half-orbit
granules that fed the composite**, `L2_SM_P@fileName`, 1 680 chars),
`DataQuality` (`CompletenessOmission`, `DomainConsistency`),
`AcquisitionInformation` (platform, radar, radiometer, documents),
`QADatasetIdentification`, `ProductSpecificationDocument`,
`OrbitMeasuredLocation`.

`DataQuality` for the 2017-07-01 granule reports
`CompletenessOmission = 115.24 %` and `DomainConsistency = 100.0 %` —
i.e. the product's own QA states that the completeness statistic is out
of range and that no retrieved value fell inside the acceptable range
by its own measure. **Do not copy these numbers into a manifest as
if they were health checks.**

---

## 8. Conversion hazards

1. **Resolve the 5 hard-link aliases.** Naive group iteration writes
   every DCA layer twice and the manifest will over-count.
2. **AM and PM need 92 distinct paths, not 46.** PM layers are
   `_pm`-suffixed.
3. **`retrieval_qual_flag`'s documented bit meanings are contradicted
   by its own values, and the layer is excluded.** Measured over the
   land set, split by whether a soil-moisture value exists:

   | bit | documented meaning | set where a value **exists** | set where it **does not** |
   |---|---|---:|---:|
   | 0 | `Retrieval_recommended` | 48.5 % | 100 % |
   | 1 | `Retrieval_attempted` | **0.0 %** | 99.3 % |
   | 2 | `Retrieval_success` | **9.5 %** | 100 % |
   | 3 | `FT_retrieval_success` | 38.3 % | 1.1 % |

   `Retrieval_success` is set on essentially every pixel that has **no**
   soil moisture. Bit 0 — the bit the current `FIL_BITMASK bits=1`
   filter gates on — is set over ~93 % of the whole globe including
   ocean, so that filter is not a data gate at all.

   **The correct mapping cannot be recovered from the archive**; it needs
   the R19240 ATBD. Guessing a corrected bit order would be worse than
   carrying the layer, so the layer is dropped and the SMAP preset stops
   requesting it. *Resolved: `SPEC-convert.md` rev U #18. Any SMAP QA
   result gated on `FIL_BITMASK bits=1` is not comparable to a post-rev-U
   result.*
4. **Two sentinels coexist**: `-9999.0` (float32) and `65534` (uint16),
   each declared per-layer. Neither is `NaN`.
5. **Three layers declare no `_FillValue` at all**: `latitude` and
   `longitude` in the AM groups, and `tb_time_utc` (which uses empty
   bytes `b''`). A config model that requires a declared fill value
   cannot be satisfied from the file for these.
6. **`tb_time_utc` is `|S24` fixed-width ASCII** — 24 bytes/pixel, 20.6 %
   of the store, and fully derivable from `tb_time_seconds`.
7. **`latitude`/`longitude` contain `-9999` as a raw fill** even though
   they declare no `_FillValue` attribute. A reader that trusts the
   attribute list will treat fill as data.
8. **33 missing days in 2019** (2019-06-20 … 2019-07-22).
9. **Seven degraded granules** with near-zero or zero retrievals.
10. **Polar groups are a different grid.** 2000 × 2000, indices to
    1993/1986 against M09's declared 0–1623 / 0–3855. Spatially they
    land on the *same* land cells — 98.7 % of sampled valid polar
    pixels find an AM retrieval within a median 4.4 km — **but the
    retrievals disagree 82 % of the time** (only 18.2 % agree within
    1e-3). They are additional observations of the same cells, not
    duplicate renderings. *Resolved: polar groups are out of scope;
    see § 9.*

---

## 9. Decisions

> **These are settled, not proposals.** They were taken during the
> `interview-me` session whose output is
> [`docs/intent/smap-qa-stores.md`](../intent/smap-qa-stores.md)
> (confirmed 2026-09-26), recorded in
> [`specs/SPEC-convert.md` rev U](../../specs/SPEC-convert.md)
> Resolved Decisions #13–#18, and governed by
> [`ADR-0046`](../decisions/0046-convert-source-precision-and-rust-core-f32.md).
> This catalogue remains the **measurement** record; the intent and spec
> own the **scope**.

| Decision | Value | Spec |
|---|---|---|
| Destination | `convert` output, not the values-faithful archive | — |
| Layers kept | `soil_moisture` (DCA) + `surface_flag` | #18 |
| Half-orbit views | **AM + PM only**; polar groups dropped | #15 |
| Layer drop set | **closed** — the 44 others are out of scope | #18 |
| Static layers | separate `(N,)` output form, per-pass validity mask | #16 |
| Data dtype | **uniform `float32`**, not the `float64` the existing stores use | #13 |
| Flag dtype | source width (`surface_flag` is 12 bits, so `uint16`) | #14 |
| Coordinate dtype | `float64` / `int64`, **exempt** from the `float32` rule | #13 |
| Quality filtering | **none in `convert`**; raw flags, reject policy at validation time | #17 |
| `retrieval_qual_flag` | **removed**, not left empty | #18 |
| `tb_time_utc` | dropped with the other 44 — redundant with `tb_time_seconds` | #18 |
| Product metadata | 152 ISO-19139 attributes carried, split store-level vs per-timestep | rev U § |

**Resulting cost: ~3.44 GB** (four `float32`/`uint16` `(T, N)` arrays,
AM + PM, 2017–2021) against **4.575 GB** for today's two `float64`
arrays, AM only. Smaller while carrying more — see § 6.

### What was given up

Dropping 44 of 46 layers is only safe because the raw archive is being
retained for now. Once it is gone: the retrieval **cannot be re-run**,
`retrieval_qual_flag`'s true semantics stay unresolved, and the polar
half-orbits stay unused. The polar loss is the one worth restating,
because it is not redundancy: 98.7 % of sampled valid polar pixels
observe a cell the global groups also cover, yet the retrievals disagree
**82 %** of the time (§ 8.10). A real quantity of independent
observations is being left behind. Accepted, and recorded in the intent
doc so it is not rediscovered as a surprise.

---

## 10. Out of scope, recorded for completeness

The polar groups (§ 8.10) are 92 of the 184 arrays — half the file — and
were measured rather than assumed. If they are ever wanted back, the
finding to build on is that they are *additional* observations of the
same land cells rather than a second geography, so they would fit the
existing `(N,)`-shaped land set under a pass label, not as a second
grid. Note that this is the *inverse* of what rev U did for AM/PM: there,
the passes are kept as separate suffixed arrays because they are the
same product's two views; here, the polar groups would be kept because
they are genuinely different measurements of the same cells.
