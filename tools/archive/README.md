# next-qa4raster-archive

Values-faithful zarr v3 archive of the **raw** NSMC and FY-3 source data.

This tool **stores; it never decides.** It preserves what the source
files contain — native grid, original dtype, the declared no-data
sentinel, raw quality flags — and applies no regridding, compositing, or
masking. `next_qa4raster_convert` reads the result through its
`archive` reader and makes the science decisions itself.

> **Status: scaffold (Task 110).** The argument surface and schema are
> complete and tested. `preserve` and `verify` raise `ArchiveError`
> until Tasks 111–113. See `tasks/todo.md` § Phase 10.

## Why it exists

`convert` bakes the bilinear regrid target, the FY-3 composite window,
and the SMAP land mask into every QA store it writes. Those decisions
cannot be revisited from a QA store. This archive is the re-processable
copy of the raw record that makes revisiting them possible — and once
the raw is gone, the **only** path back.

## Install

```bash
pip install -e tools/archive
```

Runtime dependencies are `zarr>=3.0` and `numpy>=2.0`, and nothing else.
Both source formats decode with numpy alone: ENVI BSQ is a flat
`np.fromfile`, and the FY-3 GeoTIFFs are one-band float32 with
`RowsPerStrip=1` whose IFD and strips are hand-parsed. Measured in
Task 109. Adding a dependency is an "Ask first" item.

## Run

```bash
# Build one product-year slice
python -m next_qa4raster_archive preserve \
    --config tools/archive/examples/nsmc_2017.json \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr

# Report the plan without writing anything
python -m next_qa4raster_archive preserve --config ... --dry-run

# Re-check a slice against its own manifest
python -m next_qa4raster_archive verify \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr

# Also compare against the ORIGINAL files — the pre-deletion check
python -m next_qa4raster_archive verify \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr \
    --against-raw F:/DATA/数据集/2017
```

`verify --against-raw` is the check that matters. It compares the
archive's values against the sources rather than against the archive's
own bookkeeping, so it is the only thing that detects a *silent*
fidelity loss. It is runnable **only while the raw data still exists**.

## Layout on disk

`F:/DATA/archive/`, one folder per satellite, one slice per calendar
year:

```
F:/DATA/archive/
├── nsmc/nsmc_2002.zarr … nsmc_2024.zarr
├── fy3b/fy3b_2010_A.zarr … fy3b_2019_A.zarr
├── fy3c/fy3c_2013_D.zarr … fy3c_2020_D.zarr
└── fy3d/fy3d_2018_A.zarr … fy3d_2024_A.zarr
```

## The fidelity contract

| Aspect | Rule |
|---|---|
| Grid | Native. Both products are a regular global 0.1° grid, 3600 × 1800. |
| Dtype | Original. Never promoted to `float64`. |
| Sentinel | Kept as zarr v3's native `fill_value`. **Never** written as `NaN`. |
| Flags | Raw and unscaled. The bits are the information. |
| Time | The source's own day list, gaps preserved as gaps. |

`U` is the number of source observations **present**, never the
calendar day count. NSMC's years are irregular — 2002 has 196 files,
2010 has 363, 2024 has 271 (a partial year) — and the archive records
what is there. A partial year is a partial slice.

The two products declare their no-data differently, and `-9999` is
wrong for both:

- **NSMC** — the ENVI `.hdr` declares no `data ignore value` at all, so
  the sentinel can only come from config.
- **FY-3** — `GDAL_NODATA = "nan"`, so the sentinel is `NaN`.

This is why `fill_value` is mandatory in the config and has no default.

## Not reversible

There is no `expand` / `restore`. The archive cannot be turned back into
ENVI or GeoTIFF files, and none is planned. The accepted cost: a
colleague can read the archive but cannot obtain the original `.img` /
`.tif` files from it.

## Test

```bash
pytest tools/archive/tests/
```

## See also

- [`specs/SPEC-archive.md`](../../specs/SPEC-archive.md) — the spec this
  implements.
- [`docs/decisions/0045-convert-reads-archive-by-schema-not-code.md`](../../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md)
  — why the two packages share no code.
- [`docs/intent/next-qa4raster-archive.md`](../../docs/intent/next-qa4raster-archive.md)
  — the confirmed intent.
