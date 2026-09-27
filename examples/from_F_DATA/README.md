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

`time_range` is **inclusive at both ends and the end bound is
midnight**: `["2017-01-01", "2017-01-07"]` admits timesteps up to and
including `2017-01-07T00:00:00`. For the midnight-stamped satellite
stores that is exactly 7 rows, which is what the configs intend. On an
hourly point reference the last day contributes only its first instant
(145 ISMN rows rather than 168). This is under review as Task 74 — do
not assume a date range means "the whole of the last day".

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
| `convert_ismn.json` | ISMN COSMOS network → zarr (2010-01-01..2018-12-31) |
| `validate_sat_pairwise_2017w01.json` | Shape 1, pairwise: NSMC vs FY-3C + SMAP |
| `validate_sat_tcol_2017w01.json` | Shape 1, triple collocation: NSMC vs FY-3C + SMAP |
| `validate_smap_ismn.json` | Shape 2, pairwise: ISMN vs SMAP |
| `validate_fy3b_ismn.json` | Shape 2, pairwise: ISMN vs FY-3B |
| `validate_smap_fy3b_ismn.json` | Shape 2, tcol + bootstrap: ISMN vs SMAP + FY-3B |
| `validate_fy3_all_ismn.json` | Shape 2, three comparisons: ISMN vs FY-3B + FY-3C + FY-3D |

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

## Order to run

```bash
# 1. Convert each dataset to per-dataset zarr (paths come from each config).
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_smap_l3.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3b_2010.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3c_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3d_2018.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_nsmc_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_ismn.json

# 2. Shape 1 — raster vs raster.
python -m next_qa4raster validate examples/from_F_DATA/validate_sat_pairwise_2017w01.json \
  --output F:/DATA/zarr/results/sat_pairwise_2017w01.zarr \
  --dataset-cache F:/DATA/zarr --overwrite

# 3. Shape 2 — ISMN as reference, one result row per station.
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json \
  --output F:/DATA/zarr/results/smap_vs_ismn.zarr \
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

## Expected output zarr paths

| Config | Output zarr |
|---|---|
| `convert_smap_l3.json` | `F:/DATA/zarr/smap_spl3smpe_2017_w01.zarr` |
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

## Notes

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

### FY-3C has a latitude ceiling

FY-3C's GeoTIFF only carries data for rows 321..1454 of 1800, i.e.
roughly **−55.5° to +57.9°N**; there are no finite pixel-days above
60°N. Since SMAP's well-covered area sits at 59..72°N, an FY-3C × SMAP
overlap is geographically close to empty. Tracked as Task 71.

### Multi-comparison validate config

`validate_fy3_all_ismn.json` exercises the multi-comparison JSON shape:
ISMN as the reference with three comparisons (FY-3B, FY-3C, FY-3D). It
verifies the config schema, the validate CLI's handling of an
arbitrary-length `comparisons` array, and that each comparison matches
against its own time coverage. It has no top-level note field because
the config schema uses pydantic `extra="forbid"` — an unknown key such
as `_note` is a hard `ConfigError`, so the caveats live here instead.
