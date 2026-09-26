# `examples/from_F_DATA/` — smoke configs for the user's F:\DATA datasets

These configs exercise the two newly-vendored readers in
`next_qa4raster_convert`:

- `geo_raster_file` (commit `96f9b72`) — supports SMAP L3 HDF5
  (`hdf5_smap` format), FY-3 MWRI GeoTIFF (`geotiff_strip`
  format), and NSMC ENVI binary (`envi_bsq` format).
- `ismn_stm` (commit `0432b85`) — supports ISMN
  `data_separate_files_header` STM exports.

Each convert config is a single-day smoke test (one week for
NSMC), not a full-archive ingest — the goal is to verify the
reader wires through cleanly end-to-end. The validate configs pair
the converted zarrs through the `next_qa4raster validate` CLI.

## Layout

| File | Purpose |
|---|---|
| `convert_smap_l3.json` | SMAP L3 HDF5 → zarr (2017-06-28 only) |
| `convert_fy3b_2010.json` | FY-3B MWRI GeoTIFF → zarr (2010-11-11 only) |
| `convert_fy3c_2017.json` | FY-3C MWRI GeoTIFF (pass **D**) → zarr (2017-01-01 only) |
| `convert_fy3d_2018.json` | FY-3D MWRI GeoTIFF → zarr (2018-01-01 only) |
| `convert_nsmc_2017.json` | NSMC ENVI BSQ → zarr (2017-01-01..07) |
| `convert_ismn.json` | ISMN COSMOS network → zarr (2010-07-22..23) |
| `validate_smap_ismn.json` | Pairwise SMAP × ISMN (2017-06-28) |
| `validate_fy3b_ismn.json` | Pairwise FY-3B × ISMN (2010-11-11) |
| `validate_smap_fy3b_ismn.json` | Triple-collocation SMAP + FY-3B vs ISMN (2017-06-28) |
| `validate_fy3_all_ismn.json` | Multi-comparison ISMN vs FY-3B/C/D (2017-06-28) |

## Shared destination grid

Every convert config sets
`reader_options.regrid_target_grid = "smap_9km_ease_grid_2"`, so every
output is sparse over the **same** 1 608 531 M09 land pixels in the
same order (`gpi == land_pixel_id`, and `lat`/`lon` bit-identical
across stores). That is what `align`'s grid-equality check and its
positional comparison mapping require. The land set is a committed
asset; see [`docs/decisions/0035-frozen-m09-land-grid-asset.md`](../../docs/decisions/0035-frozen-m09-land-grid-asset.md)
and `specs/SPEC-convert.md` rev F. Rebuild it with
`python tools/build_m09_land_asset.py`.

**ISMN is the exception:** it is one N entry per station (56 for the
COSMOS smoke extract), with `gpi` = the `stable_gpi(path)` station hash
and `land_pixel_id` = the snapped land pixel. Its N axis therefore does
*not* match the raster stores' **1 608 531**.

## Order to run

```bash
# 1. Convert each dataset to per-dataset zarr (paths come from each config).
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_smap_l3.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3b_2010.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3c_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3d_2018.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_nsmc_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_ismn.json

# 2. Run a validation.
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json --output F:/DATA/zarr/results/smap_vs_ismn.zarr
```

`--output` is **required** by the `validate` CLI even though the config
also carries an `output` field; the flag wins. `--dataset-cache`
defaults to `<output.parent>/datasets`, so pass
`--dataset-cache F:/DATA/zarr` to point at the convert outputs above.

> **These ISMN-referenced validate configs do not run to completion
> yet.** `align`'s `_check_grid` requires the reference and comparison
> to have *bit-identical* `lat`/`lon` arrays, and
> `writer.write_aligned_pair` maps the comparison onto the reference
> positionally. With ISMN as the reference (N = 56) and a raster store
> as the comparison (N = 1 608 531) the check fails with
> `ValueError: Reference and comparison must share the same lat grid`.
> Only a raster-referenced pair works today — see
> [Raster-vs-raster validation](#raster-vs-raster-validation-works-today).

## Expected output zarr paths

| Config | Output zarr |
|---|---|
| `convert_smap_l3.json` | `F:/DATA/zarr/smap_spl3smpe_20170628.zarr` |
| `convert_fy3b_2010.json` | `F:/DATA/zarr/fy3b_mwri_20101111.zarr` |
| `convert_fy3c_2017.json` | `F:/DATA/zarr/fy3c_mwri_20170101.zarr` |
| `convert_fy3d_2018.json` | `F:/DATA/zarr/fy3d_mwri_20180101.zarr` |
| `convert_nsmc_2017.json` | `F:/DATA/zarr/nsmc_2017_w01.zarr` |
| `convert_ismn.json` | `F:/DATA/zarr/ismn_cosmos.zarr` |
| `validate_smap_ismn.json` | `F:/DATA/zarr/results/smap_vs_ismn.zarr` |
| `validate_fy3b_ismn.json` | `F:/DATA/zarr/results/fy3b_vs_ismn.zarr` |
| `validate_smap_fy3b_ismn.json` | `F:/DATA/zarr/results/smap_fy3b_vs_ismn.zarr` |
| `validate_fy3_all_ismn.json` | `F:/DATA/zarr/results/fy3_all_vs_ismn.zarr` |

## Raster-vs-raster validation works today

A raster-referenced pair — both sides on the shared M09 land grid —
aligns and produces real per-pixel metrics. The only pair in these
smoke zarrs whose time ranges overlap is **NSMC (2017-01-01..07) ×
FY-3C (2017-01-01)**:

```json
{
  "version": 1,
  "reference": {"short_name": "nsmc", "dataset_zarr": "F:/DATA/zarr/nsmc_2017_w01.zarr", "variable": "sm"},
  "comparisons": [
    {"short_name": "fy3c", "dataset_zarr": "F:/DATA/zarr/fy3c_mwri_20170101.zarr", "variable": "sm", "window_hours": 24.0}
  ],
  "metrics": {"scope": "pairwise", "pairwise": ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]},
  "time_range": ["2017-01-01", "2017-01-01"],
  "output": "F:/DATA/zarr/results/fy3c_vs_nsmc.zarr"
}
```

With that config, `align` reports `aligned 1 pairs` and the kernel
writes 780 999 finite `bias` / `rmsd` / `ubrmsd` values (mean bias
−0.0054 m³ m⁻³, mean rmsd 0.019 m³ m⁻³). `pearson_r` and `spearman_r`
are all-NaN because a single matched timestep cannot support a
correlation — convert a multi-day window (e.g. NSMC already spans
2017-01-01..07; widen FY-3C's `time_range` to match) to get
correlations.

To validate against ISMN, either teach `align` to intersect the two
stores on `land_pixel_id`, or emit ISMN on the full shared grid. That
choice is deliberately left open — see ADR-0035 § Consequences.

## Notes

### Time range and bbox are smoke-test narrow by design

Every convert config above targets a single day (2 days for ISMN, 7
for NSMC) — long enough to verify reader wiring, short enough to
finish quickly. The full-archive presets live under
[`presets/`](../../presets/) (e.g. `presets/from_F_DATA_full_year.json`
for a 1-month SMAP × ISMN cross-validate).

### ISMN bbox lives in `reader_options.bbox`

The `IsmnStmReader` reads its bbox filter from
`dataset.reader_options.bbox`, NOT from the outer
`DatasetConfig.bbox` field (the outer bbox is only consulted by
`converter.select_gpis` to pre-narrow `reader.grid`). Both bboxes
are set in `convert_ismn.json` for consistency; the
`reader_options.bbox` is the one the reader actually applies.

### Variable names

- SMAP: the vendored reader's primary variable comes from
  `Dataset.variable.short_name` (here `"sm"`). The HDF5 path for
  the soil-moisture dataset is supplied via `reader_options.extras.sm.path`.
  This mirrors `TestLiveSmap` in
  `D:/1_Sources/neo_qa4raster/tests/test_geo_raster_reader.py:643`.
- FY-3B: variable `"sm"` matches the `FIL_ALL_VALID_RANGE`-clipped
  soil-moisture values in the GeoTIFF.
- ISMN: `"sm"` is the raw filename token (matches
  `VARIABLE_CODES["sm"] = "soil_moisture"` in
  `readers/schema_ismn.py`); the reader maps it back to the
  canonical short name automatically.

### SMAP directory layout

The SMAP path template uses `{year}.{month}.{day}` in the directory
part because the on-disk layout is
`F:/DATA/smap/2017.06.28/SMAP_L3_SM_P_E_20170628_R19240_001.h5` —
both the directory name and the file stem encode the date, and
the template references all three pieces to resolve both halves
deterministically. The `extras.sm.path` resolves to the
`Soil_Moisture_Retrieval_Data_AM` group; swap to `_PM` if your
file uses the PM pass.

The `grid` block in `convert_smap_l3.json` is a **placeholder** and
does not describe the EASE grid; with `regrid_target_grid` set, the
reader's grid is the shared land grid and SMAP `gpi` indexes the HDF5
array flat, so the placeholder's `n_cols`/`n_rows` are not consulted on
the `hdf5_smap` path.

### FY-3 template vars and the pass suffix

`{sat}` and `{pass}` are fixed by `reader_options.template_vars`.
The pass letter is **not** uniform across the archive: on the smoke
days FY-3B and FY-3D have an `A` (ascending) file while FY-3C has only
a `D` (descending) one, which is why `convert_fy3c_2017.json` sets
`"pass": "D"`. Check
`F:/DATA/验证数据/卫星数据/FY3{sat}/{year}/` for the suffix actually
present before changing a satellite or day.

| File | Satellite | Pass | Smoke day | Output zarr |
|---|---|---|---|---|
| `convert_fy3b_2010.json` | FY-3B | A | 2010-11-11 | `F:/DATA/zarr/fy3b_mwri_20101111.zarr` |
| `convert_fy3c_2017.json` | FY-3C | D | 2017-01-01 | `F:/DATA/zarr/fy3c_mwri_20170101.zarr` |
| `convert_fy3d_2018.json` | FY-3D | A | 2018-01-01 | `F:/DATA/zarr/fy3d_mwri_20180101.zarr` |

### Multi-comparison validate config

`validate_fy3_all_ismn.json` is a **structural smoke test** for the
multi-comparison JSON shape: ISMN as the reference, with three
comparisons (FY-3B, FY-3C, FY-3D). It verifies the config schema and
the validate CLI's ability to ingest an arbitrary-length `comparisons`
array. It has no top-level note field because the config schema uses
pydantic `extra="forbid"` — an unknown key such as `_note` is a hard
`ConfigError`, so the caveat lives here instead.

**Two independent blockers.** (1) The reference is ISMN, so the
grid-equality check fails for every comparison (see the boxed note
above). (2) The four per-dataset smoke zarrs cover disjoint days
(FY-3B 2010-11-11, FY-3C 2017-01-01, FY-3D 2018-01-01, ISMN
2010-07-22..23) while the config asks for 2017-06-28. `validate` stops
at the first of these, so nothing is written today.

For a runnable end-to-end multi-comparison, pick a shared day, convert
all datasets over it, and use a raster reference.
