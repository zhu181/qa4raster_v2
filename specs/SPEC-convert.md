# Spec: convert

> Module id: `convert`
> Build order position: 1 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Status: approved (rev E: see Changelog; open questions resolved: Q1=A int64-ns time axis, Q2=A conversion-time bbox, Q3=A cached mtime-gated hashes, Q4=B zarr v3 output; rev D adds #6 regrid-to-SMAP-grid, #7 sparse-land-pixel-only default, #8 ISMN flat 2-D; rev E pins the regrid timestamp convention and the fallback behaviour)

## Objective

Build a Python tool that reads raw soil-moisture datasets (SMAP HDF5,
NSMC, ISMN, etc.) by **vendoring the subset of format readers this
repo actually exercises** (synthetic + csv_stations in v1; other
formats are documented gaps per
[`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5), and writes **per-dataset** zarr stores to
disk. Each output zarr is a self-contained, reusable asset with its
own native time axis — no reference- or pair-specific alignment
happens here. The output zarr can then be mixed-and-matched across
different (reference, comparison) configurations by the `align`
module.

As of rev D (per
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)),
`convert` is also responsible for re-gridding each input dataset
onto a fixed target grid (SMAP 9 km EASE-Grid 2.0) and emitting a
sparse land-pixel-only zarr by default. This is what makes
cross-dataset validation possible: every convert output is on the
same grid and indexed by the same land-pixel ordering, so `align`'s
grid-equality check passes trivially and `rust-core` iterates
over real data only.

`convert` is **not** part of the runtime library. It is a one-off
data-preparation tool. The library never imports it.

### Acceptance criteria

- A single Python entry point (`python -m next_qa4raster_convert` or
  equivalent) that takes a dataset config (which reader plugin to
  use, which files to scan, what time range, what spatial bbox) and
  produces a zarr group on disk.
- Output zarr contains, at minimum:
  - `time` — 1-D array of **`int64` nanoseconds since the Unix epoch**,
    monotonically increasing (see Resolved Decisions OQ1 = A). The
    unit is declared in `.zattrs` so Python consumers can wrap it as
    `pd.to_datetime(time, unit="ns")`. Must match the contract
    `rust-core`'s `DatasetStore.time_ns: Vec<i64>` already reads.
  - `lat`, `lon` — 1-D arrays of `float64`, length = number of grid
    points in the bbox
  - `gpi` — 1-D array of `int64`, length = number of grid points
  - `<variable>` — 2-D array of shape `(T, N)` of `float64`,
    NaN where observation is missing or filtered
  - `<variable>_flag` (optional) — 2-D `uint8` of per-observation
    quality flags, same shape as `<variable>`
  - `.q4r/chunk_hint.json` — sidecar metadata (see § "Sidecar hint
    format" below)
  - `.q4r/source.json` — provenance metadata (see § "Provenance
    metadata" below)
- The same zarr can be opened by both `align` (Python, via
  `zarr-python`) and `rust-core` (via `zarrs`). No format quirks
  that one library can't read.
- Re-running `convert` over the same input is idempotent: if the
  zarr already exists and matches the source, it is left alone
  (mtime check + hash of the source manifest). If the source has
  changed, the zarr is rebuilt atomically (write to `<dst>.tmp`,
  rename).

### Out of scope (for this module)

- Temporal matching / resampling. That belongs to `align`.
- Reading multiple datasets in one run and producing a single
  combined store. Each `convert` invocation handles one dataset.
- Plotting, analysis, or any other downstream use.
- Re-implementing the full reader-plugin registry. `convert`
  vendors only the subset of format readers the repo's tests and
  examples actually exercise (synthetic + csv_stations in v1, per
  the intent doc § Success criteria 5). Other formats are
  documented as out-of-scope gaps.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Standard for the Python surface. |
| Reader reuse | Vendor the subset of format readers this repo actually exercises (synthetic + csv_stations in v1) | Don't re-implement format-specific quirks; per [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md) § Success criteria 5, other formats are documented gaps. |
| zarr I/O | `zarr-python` v3 | Matches the Phase-2 fixtures (`fixtures/build.py`) and `rust-core`'s writer, both of which emit zarr v3. `zarrs` 0.23 auto-detects v2/v3, so a v3 output is readable by `rust-core` either way; choosing v3 keeps the whole pipeline consistent and halves the per-chunk file count. |
| Numeric | `numpy` + `pandas` | Standard for the conversion layer. |
| Regrid / re-sampling | `scipy.ndimage` (bilinear for NSMC), custom temporal compositing (FY-3), custom point-to-grid (ISMN) | Sparse re-projection onto SMAP 9 km EASE-Grid 2.0 grid; lives in `convert` per ADR-0031 #6 |
| CLI | `argparse` | Standard. |
| Packaging | Standalone Python package `next_qa4raster_convert`, installable via `pip install -e .` from `tools/convert/` | Keeps it cleanly out of the runtime library. |
| Config | JSON, one dataset per file | Easy to template, easy to diff. |

Workspace location (preview; `SPEC-dist.md` will finalise the exact
layout):

```
tools/convert/                  ← not under crates/, not under src/
├── pyproject.toml
├── src/
│   └── next_qa4raster_convert/
│       ├── __init__.py
│       ├── __main__.py         # `python -m next_qa4raster_convert`
│       ├── cli.py
│       ├── config.py
│       ├── writer.py           # writes zarr + sidecars
│       └── chunk_hint.py       # computes the chunk_hint.json contents
└── tests/
    ├── smoke.py
    ├── idempotency.py
    └── sidecar_roundtrip.py
```

## Commands

```bash
# Install (editable, into the active venv)
pip install -e tools/convert

# Run
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/smap_spl3smpe.json \
    --output F:/DATA/zarr/smap_spl3smpe.zarr

# Dry-run (parse config + report what would be written, no I/O)
python -m next_qa4raster_convert convert --config ... --dry-run

# Test
pytest tools/convert/tests/

# Lint
ruff check tools/convert/
ruff format --check tools/convert/
```

## JSON Config Schema

The engineering surface is free, so the JSON shape is up to `convert`.
Proposed schema (will be revised if you push back):

```json
{
  "dataset": {
    "short_name": "smap_spl3smpe",
    "reader": "synthetic",
    "storage_path": "F:/DATA/smap",
    "variable": "soil_moisture",
    "bbox": [33.0, 110.0, 38.0, 115.0]
  },
  "time_range": ["2017-01-01", "2021-12-31"],
  "chunk_hint_pixels": 256,
  "idempotency": "mtime",
  "output": "F:/DATA/zarr/smap_spl3smpe.zarr"
}
```

- `reader` is the name of a registered reader in this repo's
  vendored reader registry (`next_qa4raster_convert.readers`).
  In v1 only `synthetic` and `csv_stations` are vendored; other
  reader names are documented gaps per the intent doc § Success
  criteria 5. `convert` resolves the reader at runtime.
- `bbox` is `(south, west, north, east)`, matching
  `SPEC-pyo3-bindings.md` OQ2 = B.
- `time_range` is `[ISO date, ISO date]`.
- `chunk_hint_pixels` is the recommended pixel-chunk size for
  `rust-core`'s streaming runner. Optional; `convert` computes a
  sensible default from the dataset's grid density if absent.
- `idempotency` is `"mtime"` (default) or `"off"`. `"mtime"` skips
  rebuild if source files are older than the output zarr's
  timestamp.

## On-Disk Layout of the Output Zarr

A `convert` output is a zarr **v3** group (opened by zarr-python 3.x
as `update`/`r+`, auto-detected by `zarrs` 0.23):

```
<output>.zarr/
├── time                          # 1-D int64 ns since Unix epoch
├── lat                           # 1-D float64
├── lon                           # 1-D float64
├── gpi                           # 1-D int64
├── soil_moisture                 # 2-D float64, shape (T, N), NaN for missing
├── soil_moisture_flag            # 2-D uint8,  same shape (optional)
├── zarr.json                     # standard zarr v3 group metadata
└── .q4r/
    ├── chunk_hint.json
    └── source.json
```

`time` also carries a `units` attribute (`"nanoseconds since
1970-01-01T00:00:00Z"`); the other coordinate arrays carry a
`units` attribute too (`"degrees"` for `lat`/`lon`, `"gpi_index"`
for `gpi`). `rust-core` ignores attributes — it reads raw dtypes —
but the annotations keep the zarr self-describing for Python tools.

Chunking:

- `time` chunked as **one single chunk of full length T**. It is read
  once per run by `rust-core` (`DatasetStore.time_ns`) and once by
  `align`; splitting it buys nothing. (This supersedes an earlier
  draft line suggesting `time` be chunked in `min(T, 365)` slices —
  that was wrong and contradicted the code snippet; the anchor is
  full-T-single-chunk.)
- `<variable>` chunked as `(min(T, 365), min(N, chunk_hint_pixels))`.
  This is the data path; chunking here is what `rust-core` will
  pick up via `zarrs`.
- `lat`, `lon`, `gpi` chunked as one chunk of full length.

### Sparse land-pixel layout (rev D, per ADR-0031 #7)

The default output form is sparse over SMAP land pixels. The on-disk
shape is:

```
<output>.zarr/
├── time                          # 1-D int64 ns, full T (single chunk)
├── land_pixel_id                 # 1-D int64, sparse index into the SMAP grid (N entries)
├── lat                           # 1-D float64, length N (only land pixels)
├── lon                           # 1-D float64, length N (only land pixels)
├── gpi                           # 1-D int64, length N (only land pixels)
├── soil_moisture                 # 2-D float64, shape (T, N), NaN where missing
├── soil_moisture_flag            # 2-D uint8, shape (T, N) (optional)
├── zarr.json                     # zarr v3 group metadata
└── .q4r/
    ├── chunk_hint.json
    ├── source.json
    ├── land_mask.json            # NEW: full-grid index <-> sparse mapping
    └── ismn_stations.json        # NEW: only present for ISMN convert outputs
```

Chunking under the sparse layout: same rules as the dense layout
above (`time` single chunk of full T; `<variable>` chunked
`(min(T, 365), min(N, chunk_hint_pixels))`; `land_pixel_id`,
`lat`, `lon`, `gpi` single chunk of full length).

#### `.q4r/land_mask.json` (NEW, per ADR-0031 #7)

```json
{
  "version": 1,
  "target_grid": "smap_9km_ease_grid_2",
  "n_full_pixels": 9634952,
  "n_land_pixels": 2942681,
  "land_pixel_ids": [0, 1, 2, 7, 12, ...]
}
```

- `land_pixel_ids` is the array of full-grid pixel indices that
  are land (i.e. `convert`'s N entries correspond to these
  full-grid indices in ascending order).
- `rust-core` reads this to know the sparse→full mapping; the
  analysis layer (`SPEC-analysis-reader.md`) also reads it to
  map sparse N back to full-grid coordinates for plots.

#### `.q4r/ismn_stations.json` (NEW, per ADR-0031 #8, only for ISMN)

```json
{
  "version": 1,
  "n_stations": 412,
  "columns": ["land_pixel_id", "network", "depth_m", "station_id", "lat", "lon", "original_timestamp_index"],
  "rows": [
    [142857, "COSMOS", 0.05, "COSMOS-001", -33.61, 150.74, 0],
    ...
  ]
}
```

- `rows` is parallel to the `lat` / `lon` arrays in the zarr
  root — i.e. row K corresponds to `lat[K]`, `lon[K]`,
  `gpi[K]`, and the N-th axis column of `soil_moisture`.
- `original_timestamp_index` points into the `time` array for
  each station's first observation; subsequent observations
  follow the time axis.
- The analysis layer (`SPEC-analysis-reader.md`) re-buckets
  results by `(land_pixel_id, network, depth_m)` to produce
  per-pixel / per-network / per-depth aggregates. **No
  aggregation happens in `convert` or `rust-core`** — every
  station × network × depth stays distinct.

### Sidecar hint format (`.q4r/chunk_hint.json`)

This is the file `rust-core` reads at streaming time to choose its
chunk size. Locked-in format:

```json
{
  "version": 1,
  "pixels_per_chunk": 256,
  "rationale": "default; ~ 6.5 MB f64 chunks at 9 km SMAP grid",
  "overrides": {
    "t_col": 64,
    "bootstrap": 32
  }
}
```

- `version` is an integer; bumped if the format ever changes.
- `pixels_per_chunk` is the default `rust-core` uses. `rust-core`
  reads this value and uses it unless overridden via env var
  (`NEXT_Q4R_CHUNK_PIXELS`).
- `overrides` lets `convert` declare smaller chunks for metric
  families that are memory-hungry. `rust-core` reads these and
  applies them when the requested metric scope matches.
- `rationale` is human-readable, optional, ignored by `rust-core`.

If the file is absent, `rust-core` falls back to its built-in
default of 256 (see `SPEC-rust-core.md` § Resolved Decisions OQ1).

### Provenance metadata (`.q4r/source.json`)

Captured for reproducibility:

```json
{
  "version": 1,
  "short_name": "smap_spl3smpe",
  "reader": "synthetic",
  "source_path": "F:/DATA/smap",
  "time_range": ["2017-01-01", "2021-12-31"],
  "bbox": [33.0, 110.0, 38.0, 115.0],
  "n_pixels": 1024,
  "n_timesteps": 1826,
  "converted_at": "2025-01-15T10:32:11Z",
  "converter_version": "next_qa4raster_convert 0.1.0",
  "source_file_hashes": {
    "F:/DATA/smap/2017.06.15/SMAP_L3_SM_P_20170615.h5": "sha256:abcd..."
  }
}
```

`sha256:`-prefixed hashes per source file. `rust-core` and `align`
do not read this file; it is for humans auditing results.

## Code Style

```python
# tools/convert/src/next_qa4raster_convert/writer.py

from pathlib import Path
import numpy as np
import zarr

from .chunk_hint import compute_chunk_hint


def write_dataset_zarr(
    *,
    output: Path,
    time: np.ndarray,             # 1-D int64, ns since Unix epoch
    lat: np.ndarray,              # 1-D float64
    lon: np.ndarray,              # 1-D float64
    gpi: np.ndarray,              # 1-D int64
    values: dict[str, np.ndarray],# name -> (T, N) float64
    flags: dict[str, np.ndarray] | None = None,
    chunk_hint_pixels: int = 256,
    provenance: dict | None = None,
) -> Path:
    """Atomically write a per-dataset zarr v3 group at ``output``.

    Writes to ``<output>.tmp`` and renames on success so a mid-write
    crash never leaves a half-written zarr.
    """
    tmp = output.with_suffix(output.suffix + ".tmp")
    tmp.mkdir(parents=True, exist_ok=False)

    try:
        root = zarr.open_group(tmp, mode="w", zarr_format=3)
        n_t, n_p = next(iter(values.values())).shape

        root.create_dataset("time", data=time, chunks=(time.shape[0],),
                            attrs={"units": "nanoseconds since 1970-01-01T00:00:00Z"})
        root.create_dataset("lat", data=lat, chunks=(n_p,),
                            attrs={"units": "degrees"})
        root.create_dataset("lon", data=lon, chunks=(n_p,),
                            attrs={"units": "degrees"})
        root.create_dataset("gpi", data=gpi, chunks=(n_p,),
                            attrs={"units": "gpi_index"})

        for name, arr in values.items():
            root.create_dataset(
                name,
                data=arr,
                chunks=(min(n_t, 365), min(n_p, chunk_hint_pixels)),
            )
        if flags:
            for name, arr in flags.items():
                root.create_dataset(
                    name,
                    data=arr,
                    chunks=(min(n_t, 365), min(n_p, chunk_hint_pixels)),
                )

        _write_sidecars(root, chunk_hint_pixels, provenance)
        _write_q4r_attrs(root, n_t, n_p)

        tmp.rename(output)  # atomic on POSIX; best-effort on Windows
    except Exception:
        # Best-effort cleanup of the half-written tmp
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    return output
```

Conventions:

- `snake_case` for functions, `PascalCase` for classes,
  `SCREAMING_SNAKE_CASE` for constants. Standard Python.
- All public functions have a docstring and a type-annotated
  signature.
- No bare `except:` — catch specific exceptions and either recover
  or re-raise with context.
- Atomic write via tmp-dir + rename. The rename is atomic on POSIX
  and best-effort on Windows (close enough; the alternative is
  `os.replace` which is also atomic on Windows since Python 3.3).
- Errors propagate as `ConvertError`. Module-level exception,
  importable from the top-level package.

## Testing Strategy

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Unit | One writer / sidecar / config function per test | `tools/convert/tests/test_<file>.py` | `pytest` |
| Smoke | Convert a tiny synthetic dataset (a `synthetic` reader vendored at `next_qa4raster_convert.readers.synthetic.SyntheticReader`), verify output zarr shape and contents | `tools/convert/tests/smoke.py` | `pytest` |
| Idempotency | Run convert twice with no source change; second run is a no-op (no rewrite) | `tools/convert/tests/idempotency.py` | `pytest` |
| Sidecar round-trip | Open the produced `.q4r/chunk_hint.json` and verify shape matches the documented schema | `tools/convert/tests/sidecar_roundtrip.py` | `pytest` |
| Cross-tool | Open the produced zarr with `zarrs` via a tiny Rust test (lives in `rust-core`'s test suite, not here) — verifies format compatibility | `crates/rust-core/tests/cross_format_smoke.rs` | `cargo test` |

Fixtures:

- Tiny synthetic reader fixture (a few hundred pixels, a few
  hundred timesteps). Committed.
- No real SMAP/HDF5 data in this module's tests. Real-data
  integration belongs in `ref-tests`.

## Boundaries

### Always

- Output zarr is written atomically (tmp + rename).
- Each `convert` invocation handles one dataset.
- Output zarr contains the documented arrays (`time`, `lat`, `lon`,
  `gpi`, `<variable>`, optional `<variable>_flag`) and the two
  `.q4r/` sidecar files.
- Idempotent re-runs by default (`idempotency: mtime`).
- Sidecar formats match `SPEC-rust-core.md` § Resolved Decisions
  OQ1 / `SPEC-align.md` § "Aligned zarr shape".
- Vendor the subset of format readers exercised by this repo's
  tests and examples (synthetic + csv_stations in v1); other
  formats are documented gaps per the intent doc § Success
  criteria 5.

### Ask first

- Adding a new dependency (especially anything heavy like a new
  zarr backend or a new format reader).
- Bumping the sidecar hint format version (`chunk_hint.json`
  `version` field). Every existing zarr must be readable or
  migrated.
- Adding a new output array (e.g. `quality_bitmask` if we decide
  `flag` isn't enough).
- Reading multiple datasets in one `convert` invocation.

### Never

- Re-implement the full reader-plugin registry. `convert` vendors
  only the subset exercised by this repo (synthetic + csv_stations
  in v1); other formats are documented gaps per the intent doc.
- Import from `neo_qa4raster` at runtime. The sibling is deprecated
  and frozen; `convert` is self-contained.
- Perform temporal matching across datasets. That's `align`'s job.
- Touch zarr that `align` or `rust-core` writes. `convert` writes
  the **input** zarr; `align` writes the **intermediate** zarr;
  `rust-core` writes the **output** zarr. Three different stores
  with three different consumers.
- Skip regridding. Every convert output must be on the SMAP 9 km
  EASE-Grid 2.0 sparse land-pixel grid (rev D, per ADR-0031 #6
  and #7). Datasets with no overlap to land pixels produce an
  empty land-pixel zarr (N=0).
- Aggregate ISMN stations within a pixel. Each station ×
  network × depth is its own N entry; no mean anywhere (rev D,
  per ADR-0031 #8).
- Hold the GIL during long zarr writes in a way that other Python
  threads can't progress. (Not a Rust layer, but the principle
  applies: I/O-heavy Python code should yield.)

## Success Criteria

The module is "done for v1" when:

1. `python -m next_qa4raster_convert convert --config ...` succeeds
   on a real SMAP HDF5 slice from `F:/DATA/smap`.
2. The output zarr opens cleanly in `zarr-python` (verified by a
   `pytest` that does so) and in `zarrs` (verified by the
   `cross_format_smoke` Rust test).
3. The output zarr can be consumed by `align` and produces a
   pair-aligned zarr that `rust-core` opens without error.
4. Re-running `convert` over the same input is a no-op (verified
   by `idempotency` test).
5. The `.q4r/chunk_hint.json` matches the documented schema
   (verified by `sidecar_roundtrip` test).
6. `ref-tests` end-to-end can use a `convert`-produced zarr as its
   input and produce metric values that match pytesmo's documented
   output (default) or the per-metric simpler-Python reference (for
   documented divergences), per ADR-0029.

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

0. **Reader reuse: vendor the exercised subset (synthetic +
   csv_stations) per the intent doc.** `convert` vendors only the
   subset of format readers this repo's tests and examples
   actually exercise. In v1 that is `synthetic` and `csv_stations`;
   other formats are documented gaps per
   [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
   § Success criteria 5. `convert` does not import from the
   deprecated sibling at runtime, and `convert` does not vendor
   the full reader-plugin registry. Future readers are added by
   new tasks under `tasks/todo.md`, not by reverting to a sibling
   dependency.

1. **Time representation: `int64` nanoseconds since the Unix epoch
   (OQ1 = A).** Stored as a plain zarr `int64` array (not a zarr v3
   `datetime64[ns]` extension dtype). Rationale:
   - It is literally the type `rust-core`'s `DatasetStore.time_ns:
     Vec<i64>` already reads and that the Phase-2 fixtures
     (`fixtures/build.py`) already write, so `convert` produces
     byte-for-byte what the kernel consumes.
   - zarr v3's `datetime64` is an add-on extension dtype; avoiding
     it means `convert` outputs need no extension registration to open
     in either `zarrs` (0.23) or zarr-python 3.x.
   - Python consumers wrap it once: `pd.to_datetime(time, unit="ns")`.
   - The unit is declared in the `time` array's `units` attribute for
     self-description. The `write_dataset_zarr` signature and the
     time-axis chunking rules assume this representation.
   - This is a **revision** of the originally approved `datetime64[ns]`
     (OQ1 = A in the draft review) to match the rust-core contract that
     landed in Phase 2. See § Changelog.

2. **Bbox in `.q4r/source.json`: conversion-time bbox.** The
   sidecar records the bbox the user actually used when running
   `convert`, not the full spatial extent of the dataset. This
   is what "what was I looking at?" needs for debugging. The
   `bbox` field of `source.json` is mandatory and matches the
   format of the JSON config: `[south, west, north, east]`.

3. **`source_file_hashes` scope: cached mtime-gated hashes.**
   Hashes are computed lazily: on first convert, every source
   file is hashed and the result is cached in a side-cache
   (`.q4r/.hash_cache.json`, not committed). Subsequent runs
   only re-hash files whose mtime has changed. The
   `source_file_hashes` field in `source.json` is always
   populated when the conversion completes; the cost is paid
   once per source file, not once per run.

4. **zarr format version: v3 (OQ4 = B).** `convert` writes zarr
   v3 to match the Phase-2 fixtures and `rust-core`'s writer.
   `zarrs` 0.23 auto-detects v2/v3, so readability by `rust-core`
   is guaranteed either way; v3 halves the per-chunk file count and
   keeps the whole pipeline on one format. Required dependencies:
   `zarr-python>=3`.

5. **Vendored readers cover SMAP, FY-3, NSMC, ISMN (per ADR-0030).**
   The convert package ships with four vendored readers:
   - `synthetic` (deterministic sinusoid, no I/O; smoke tests).
   - `csv_stations` (long-format CSV per station).
   - `geo_raster_file` (vendored from deprecated sibling; covers
     `hdf5_smap`, `geotiff_strip`, `envi_bsq` formats; supports SMAP
     L3, FY-3B/C/D MWRI, and NSMC / ESA CCI).
   - `ismn_stm` (new; STM-direct pandas walker; supports ISMN
     `data_separate_files_header` exports; no parquet intermediate).

   The convert package depends on `h5py` (added per AGENTS.md "Ask
   first", user confirmed for SMAP HDF5 reading). It does NOT
   depend on `pyarrow` (the sibling's ISMN reader cache-path is
   bypassed in favor of an STM-direct reader).

   `DatasetConfig` grows a `reader_options: dict` field so
   per-reader configuration (SMAP grid spec + HDF5 paths; FY-3
   filename template + date regex; ISMN bbox filter) flows from the
   convert JSON into the vendored reader constructors.

   Closed gap: the intent doc § "Success criteria" 5 ("convert
   vendors only the exercised subset") is satisfied for SMAP, FY-3,
   NSMC, ISMN. The intent doc § "Out of scope" item 1
   ("reimplementing the full reader registry") is satisfied by
   vendoring rather than reimplementing.

   Cross-references: ADR-0030,
   [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md).

6. **Regrid-to-SMAP-grid lives in `convert` (per ADR-0031).** Every
   `convert` invocation re-grids its input onto the **SMAP 9 km
   EASE-Grid 2.0** target grid as part of the convert step. SMAP
   itself is the identity transform. NSMC and FY-3 use bilinear
   re-sampling. ISMN uses point-to-grid (each station assigned to
   its containing SMAP pixel). FY-3 swath → SMAP grid uses
   temporal compositing within a configurable window (mean of all
   swath observations whose footprint overlaps the pixel and
   whose observation time falls inside the window; NaN if no
   observations). Target grid is fixed (always SMAP 9 km EASE-Grid
   2.0); ISMN-as-target is not supported in v1. The grid-equality
   check in `align` now passes trivially because every convert
   output is already on the SMAP grid. Per ADR-0003, temporal
   matching stays in `align`; this decision moves *spatial*
   alignment (not temporal) into `convert`.

   The compositing window (rev E) compares **int64 nanoseconds
   since the Unix epoch**, with naive timestamps read as UTC —
   the same convention OQ1 = A already fixes for the output
   `time` array. FY-3 swath observation times are parsed from
   filenames and are therefore naive, so both sides of the
   comparison are normalised through
   `next_qa4raster_convert.timeaxis.to_time_ns`; nothing may use
   `DatetimeIndex.asi8` directly, because it reports in the
   index's *own* resolution (`datetime64[us]` under pandas 3,
   not the nanoseconds the comment used to claim). If the
   caller's grid does not match the SMAP land-pixel grid, the
   regrid path logs and falls back to a **native read exactly
   once**.

7. **Sparse land-pixel-only is the new default output form (per
   ADR-0031).** The convert output zarr stores only the SMAP land
   pixels (~30% of the full grid). The N axis is indexed by a
   sparse `land_pixel_id`. A sidecar `.q4r/land_mask.json`
   records the mapping back to full-grid pixel coordinates.
   Storage shrinks by ~3.3× and the metric kernel iterates over
   real data only. Dense full-grid output is **not supported** in
   v1.

8. **ISMN stays flat 2-D `(T, N)`, not multi-dimensional (per
   ADR-0031).** Every ISMN station × network × depth combination
   becomes its own pseudo-pixel in the N axis. **No mean /
   aggregation anywhere**, even when multiple stations from the
   same network at the same depth land in the same SMAP pixel.
   A sidecar `.q4r/ismn_stations.json` maps each N index back to
   `(pixel_id, network, depth, station_id, lat, lon,
   original_timestamp)`. Per-pixel / per-network / per-depth
   aggregates are computed by the analysis layer
   (`SPEC-analysis-reader.md`) by re-bucketing on the sidecar
   keys. `rust-core` sees uniform `(T, N)` for every comparison.

## Changelog

- **rev A (original):** OQ1 = `datetime64[ns]`.
- **rev A.** zarr v2 output; `time` chunked in `min(T, 365)` slices.
- **rev B (this revision, after Phase 2 rust-core landed):** OQ1 = A now
  `int64` ns since epoch (matches `DatasetStore.time_ns`); OQ4 = B zarr v3
  output; `time` reverted to a single full-T chunk (the earlier `min(T,
  365)` time-axis chunking was a contradiction — shown to be wrong by the
  `write_dataset_zarr` snippet, which used `chunks=(n_t,)`). These changes
  reconcile `convert`'s on-disk contract with what rust-core's dataset
  reader and fixtures actually produce. All other decisions unchanged.
- **rev C (neo_qa4raster deprecation, per
  [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)):**
  reader reuse stance updated from "import from `neo_qa4raster`
  (vendored or installed dep)" to "vendor the subset of format
  readers this repo actually exercises (synthetic + csv_stations in
  v1); other formats are documented gaps." Resolved Decision #0
  captures the new stance; the smoke-test description, Tech Stack
  table, Out-of-scope section, Boundaries → Never rule, and JSON
  config / source.json examples updated to match. No on-disk
  contract changed.
- Resolved Decision #5: Vendored readers cover SMAP, FY-3, NSMC,
  ISMN. Per
  [`docs/decisions/0030-vendoring-geo-raster-and-ismn-readers.md`](../docs/decisions/0030-vendoring-geo-raster-and-ismn-readers.md).
  Adds `geo_raster_file` (vendored from deprecated sibling, covers
  `hdf5_smap` + `geotiff_strip` + `envi_bsq` formats) and `ismn_stm`
  (new STM-direct reader, no pyarrow). `DatasetConfig` grows a
  `reader_options` field. Adds `h5py` to
  `tools/convert/pyproject.toml`.
- **rev D (per ADR-0031):** Three contract additions. (#6)
  Regrid-to-SMAP-grid lives in `convert` (NSMC bilinear, FY-3
  temporal compositing, ISMN point-to-grid, SMAP identity). (#7)
  Sparse land-pixel-only is the new default output form;
  `.q4r/land_mask.json` records the sparse→full-grid mapping.
  (#8) ISMN stays flat 2-D `(T, N)`; each station × network ×
  depth is its own N entry with metadata in
  `.q4r/ismn_stations.json`; per-pixel / per-network aggregates
  are computed by the analysis layer (`SPEC-analysis-reader.md`)
  via re-bucketing. The grid-equality check in `align` now
  passes trivially. The temporal-matching responsibility stays
  in `align` per ADR-0003.


- **rev E (2026-09-25):** Pins three details of the rev-D contract
  that the code had left implicit, all found when the FY-3 path got
  its first test coverage. (#6) The temporal-compositing window is
  compared in int64 **nanoseconds since the Unix epoch**, with naive
  timestamps read as UTC — the convention OQ1 = A already fixes for
  the output `time` array. Both sides now go through the shared
  `next_qa4raster_convert.timeaxis.to_time_ns` helper instead of
  `DatetimeIndex.asi8`, which reports in the index's own resolution:
  under pandas 3 a `DatetimeIndex` built from naive `datetime`s is
  `datetime64[us]`, so the two sides of the comparison were a factor
  of 1000 apart and every FY-3 composite silently came back NaN.
  Also states that a caller grid which does not match the SMAP
  land-pixel grid falls back to a native read **once** — it
  previously re-entered `read()`'s regrid dispatch and recursed until
  `RecursionError`. Declares `pandas` in
  `tools/convert/pyproject.toml`; three vendored readers already
  import it unconditionally, and the dependency was previously
  satisfied only by accident in the local venv.

## Open Questions

None at this revision. Future forks (different time
representations, full-dataset bbox, eager hashing) are v2+
considerations and should be proposed as new decisions, not
silently changed in place.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-align.md` — consumes the per-dataset zarr shape and
  the sidecar hint.
- `specs/SPEC-analysis-reader.md` — may also read convert outputs
  directly for ad-hoc inspection.
- `specs/SPEC-ref-tests.md` — uses convert-produced zarr as the
  starting point of the equivalence check.

If the input zarr shape or the sidecar hint format changes, every
downstream spec must be re-reviewed.
