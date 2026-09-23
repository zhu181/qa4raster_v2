# `examples/from_F_DATA/` — smoke configs for the user's F:\DATA datasets

These configs exercise the two newly-vendored readers in
`next_qa4raster_convert`:

- `geo_raster_file` (commit `96f9b72`) — supports SMAP L3 HDF5
  (`hdf5_smap` format) and FY-3 MWRI GeoTIFF (`geotiff_strip`
  format).
- `ismn_stm` (commit `0432b85`) — supports ISMN
  `data_separate_files_header` STM exports.

Each convert config is a single-day smoke test, not a full-archive
ingest — the goal is to verify the reader wires through cleanly
end-to-end. The cross-validate configs pair the converted zarrs
through the `next_qa4raster validate` CLI.

## Layout

| File | Purpose |
|---|---|
| `convert_smap_l3.json` | SMAP L3 HDF5 → zarr (2017-06-28 only) |
| `convert_fy3b_2010.json` | FY-3B MWRI GeoTIFF → zarr (2010-11-11 only) |
| `convert_ismn.json` | ISMN COSMOS network → zarr (2010-07-22..23) |
| `validate_smap_ismn.json` | Pairwise SMAP × ISMN (2017-06-28) |
| `validate_fy3b_ismn.json` | Pairwise FY-3B × ISMN (2010-11-11) |
| `validate_smap_fy3b_ismn.json` | Triple-collocation SMAP + FY-3B vs ISMN (2017-06-28) |

## Order to run

```bash
# 1. Convert each dataset to per-dataset zarr (paths come from each config).
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_smap_l3.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3b_2010.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_ismn.json

# 2. Run a pairwise or tcol validation. ISMN is the in-situ reference.
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_ismn.json
python -m next_qa4raster validate examples/from_F_DATA/validate_fy3b_ismn.json
python -m next_qa4raster validate examples/from_F_DATA/validate_smap_fy3b_ismn.json
```

The `--output` zarr path is taken from each config's `output` field.
The `validate` CLI ignores `--output` when the config already has
one (see `__main__.py`).

## Expected output zarr paths

| Config | Output zarr |
|---|---|
| `convert_smap_l3.json` | `F:/DATA/zarr/smap_spl3smpe_20170628.zarr` |
| `convert_fy3b_2010.json` | `F:/DATA/zarr/fy3b_mwri_20101111.zarr` |
| `convert_ismn.json` | `F:/DATA/zarr/ismn_cosmos.zarr` |
| `validate_smap_ismn.json` | `F:/DATA/zarr/results/smap_vs_ismn.zarr` |
| `validate_fy3b_ismn.json` | `F:/DATA/zarr/results/fy3b_vs_ismn.zarr` |
| `validate_smap_fy3b_ismn.json` | `F:/DATA/zarr/results/smap_fy3b_vs_ismn.zarr` |

## Notes

### Time range and bbox are smoke-test narrow by design

Every convert config above targets a single day (or 2 days for
ISMN) — long enough to verify reader wiring, short enough to
finish in seconds. The full-archive presets live under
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

### FY-3B template vars

`{sat}` and `{pass}` are fixed by `reader_options.template_vars`
(`"B"` and `"A"`). To ingest FY-3C or FY-3D, change `sat` to
`"C"` / `"D"`; to ingest the descending pass, change `pass` to
`"D"`.

### tcol overlap caveat

`validate_smap_fy3b_ismn.json` uses 2017-06-28 (the SMAP smoke
day); FY-3B's smoke zarr covers 2010-11-11. tcol requires all
three datasets to have observations within `window_hours` of a
common reference timestamp, so this config is a **structural
smoke test** for the tcol JSON shape — it will produce empty
metric arrays unless both satellites' smoke zarrs cover an
overlapping window. To get real tcol values, re-run the
converts over a shared date range and update the validate
config's `time_range`.

### FY-3C and FY-3D convert configs

The FY-3 satellite constellation has three active MWRI missions
with the same on-disk layout (`FY3{sat}_MWRI_{pass}_{date}.TIFF`
under `F:/DATA/验证数据/卫星数据/FY3{sat}/{year}/`). Two
sibling smoke configs round out the FY-3 coverage:

| File | Satellite | Smoke day | Output zarr |
|---|---|---|---|
| `convert_fy3c_2017.json` | FY-3C (template_vars.sat=`"C"`) | 2017-01-01 | `F:/DATA/zarr/fy3c_mwri_20170101.zarr` |
| `convert_fy3d_2018.json` | FY-3D (template_vars.sat=`"D"`) | 2018-01-01 | `F:/DATA/zarr/fy3d_mwri_20180101.zarr` |

The reader branches only on the `template_vars.sat` value — the
rest of the config (grid, date regex, filename glob, parallel_io)
is identical to `convert_fy3b_2010.json`. To ingest the
descending pass, flip `template_vars.pass` from `"A"` to `"D"`.

Run order (these depend on no other config):

```bash
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3c_2017.json
python -m next_qa4raster_convert convert --config examples/from_F_DATA/convert_fy3d_2018.json
```

### Multi-comparison validate config

`validate_fy3_all_ismn.json` is a **structural smoke test** for
the multi-comparison JSON shape: ISMN as the reference, with
three comparisons (FY-3B, FY-3C, FY-3D). Like
`validate_smap_fy3b_ismn.json`, this is meant to verify the
config schema and the validate CLI's ability to ingest an
arbitrary-length `comparisons` array — not to produce real
metric values out of the box.

**Time-range mismatch caveat.** The four per-dataset smoke
zarrs cover disjoint days (FY-3B 2010-11-11, FY-3C 2017-01-01,
FY-3D 2018-01-01, ISMN 2010-07-22..23). The validate config
uses `2017-06-28` as a placeholder, which means the validate
run will produce empty metric arrays as written.

For a runnable end-to-end multi-comparison, pick a shared day
and re-run the four converts against it. Easiest option:
extend FY-3C / FY-3D / ISMN's convert configs to also cover
2010-11-11 (FY-3B's smoke day) and update this validate
config's `time_range` to `["2010-11-11", "2010-11-11"]`. The
note at the top of `validate_fy3_all_ismn.json` restates this.

Run:

```bash
python -m next_qa4raster validate examples/from_F_DATA/validate_fy3_all_ismn.json
```
