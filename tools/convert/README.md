# next-qa4raster-convert

One-off per-dataset zarr v3 converter for `next_qa4raster`.

Reuses `neo_qa4raster`'s reader plugins verbatim to read a raw
soil-moisture dataset (SMAP HDF5, NSMC, ISMN, NetCDF, CSV, or the
built-in `synthetic` reader) and write a self-contained per-dataset
zarr v3 store with a native time axis, plus `.q4r/` sidecar metadata
(`chunk_hint.json`, `source.json`).

`convert` is **not** part of the runtime library. See
`../../specs/SPEC-convert.md` for the full design.

## Install

```bash
pip install -e tools/convert
```

(Reuses the sibling `neo_qa4raster` checkout; `pyproject.toml` pins it
as a path dependency via `[tool.uv.sources]`.)

## Run

```bash
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/synthetic.json \
    --output F:/DATA/zarr/synthetic_demo.zarr

# dry-run (parse + report, no I/O)
python -m next_qa4raster_convert convert --config ... --dry-run
```

## Test

```bash
pytest tools/convert/tests/
```