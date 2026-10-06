# Spec: convert

> Module id: `convert`
> Build order position: 1 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Status: approved and **exercised end to end** (rev I's two deliverables — the time-axis `merge`
> subcommand and sensor-level ISMN identity — plus rev D #6 regrid-to-SMAP-grid are the
> load-bearing parts of the Phase 9 campaign and all three ran across 37 (shape, year) pairs with
> no failures; see `docs/campaign-inventory.json`. "Exercised" is not "validated against a
> reference": it means the path ran, not that its output was independently confirmed correct.
> Full revision history: approved (rev H: see Changelog; open questions resolved: Q1=A int64-ns time axis, Q2=A conversion-time bbox, Q3=A cached mtime-gated hashes, Q4=B zarr v3 output; rev D adds #6 regrid-to-SMAP-grid, #7 sparse-land-pixel-only default, #8 ISMN flat 2-D; rev E pins the regrid timestamp convention and the fallback behaviour; rev F freezes the shared M09 land grid as a committed SMAP-derived asset; rev G documents the composite window as a half-width; rev H makes `ismn_stm` keep only quality-`G` observations by default; rev I adds a time-axis `merge` subcommand and moves ISMN metadata to full sensor identity; rev J makes ISMN grid discovery header-only and adds progress reporting; rev K makes `ismn_stm.read` allocate O(T x N) instead of O(observations); rev L adds `reader_options.land_snap` and fixes header parsing for numeric station names and instruments; rev M makes the ISMN store daily via `reader_options.time_aggregation`; rev N makes a `meta` size mismatch in the converter an error rather than a silent fallback; rev T adds the `archive` reader — a dataset source that reads a [`SPEC-archive.md`](SPEC-archive.md) slice instead of raw files — plus an archive provenance link in `.q4r/source.json`; rev U adopts source precision for data arrays, widens flag arrays to the source width, adds the SMAP AM/PM pass as an array-name suffix, adds a static `(N,)` output form, defers quality filtering to validation time, and carries ISO-19139 product metadata — per [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md); rev V restates grid selection as *by description* — `reader.select(bbox)` — so conversion never materialises a full grid, gives the archive reader the regrid path rev T described but never implemented, and corrects the archive's pixel-centre coordinate convention — per [`ADR-0049`](../docs/decisions/0049-grid-selection-by-description-not-by-materialisation.md))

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
cross-dataset validation possible: the four **satellite** readers
(SMAP / FY-3 / NSMC) all emit the same grid indexed by the same
land-pixel ordering, so `align`'s grid-equality check passes
trivially and `rust-core` iterates over real data only.

**ISMN is the exception** (rev F, clarified per ADR-0036).
`IsmnStmReader` is a point reader and emits **one row per station**,
not one row per land pixel: `gpi` is the `stable_gpi` station hash,
`lat`/`lon` are the station's own coordinates, and `land_pixel_id` is
the M09 pixel the station snapped to. It is not sensible for it to do
otherwise — several stations land on one 9 km pixel (56 COSMOS
stations → 51 unique pixels), so a one-row-per-pixel ISMN store would
collapse station × network × depth, which rev-D Resolved Decision #8
forbids. Pairing a satellite store with an ISMN store is therefore
`align`'s job, not a grid-equality check: see
`SPEC-align.md` rev C § Spatial identity resolution.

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
  - `<variable>` — 2-D array of shape `(T, N)`, NaN where observation is
    missing or filtered. **`float32`, uniform across every dataset** —
    see § Resolved Decisions #13. The data dtype is not a per-source
    choice; a source shipping `float64` is narrowed, and a source
    shipping `float32` is stored as read.
  - `<variable>_flag` (optional) — 2-D array of per-observation quality
    flags, same shape as `<variable>`. The dtype is the **source's
    width**, not a fixed `uint8`: a bitfield wider than 8 bits is stored
    at its own width — see § Resolved Decisions #14. `uint8` remains
    correct for genuinely 8-bit flags and is unchanged for them.
  - **Coordinate and id arrays are `float64` / `int64` regardless of
    what the source ships** — see § Resolved Decisions #13. They are
    exempt from the `float32` rule because `align` compares them
    **bit-identically** (`src/next_qa4raster/align/writer.py:81`).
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

# Merge memory-bounded slices into one store along the time axis (rev I)
python -m next_qa4raster_convert merge \
    --config tools/convert/examples/merge_nsmc_2017.json

# Resolve inputs + check every precondition, write nothing
python -m next_qa4raster_convert merge --config ... --dry-run

# Replace an existing output store (refused without this flag)
python -m next_qa4raster_convert merge --config ... --overwrite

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

### Naming multiple arrays and passes (rev U)

A source that ships more than one output array names them through
`reader_options.extras`, whose **keys are the output array names**:

```json
"extras": {
  "sm_am":            { "path": "Soil_Moisture_Retrieval_Data_AM/soil_moisture" },
  "surface_flag_am":  { "path": "Soil_Moisture_Retrieval_Data_AM/surface_flag" },
  "sm_pm":            { "path": "Soil_Moisture_Retrieval_Data_PM/soil_moisture_pm" },
  "surface_flag_pm":  { "path": "Soil_Moisture_Retrieval_Data_PM/surface_flag_pm" }
}
```

- **The array name is the author's choice, and the `_am` / `_pm` suffix
  is the convention** for a half-orbit pass (#15). Nothing in `convert`
  parses the suffix; it is a naming convention so that a consumer can
  tell two passes apart by name, and it is the only thing that makes
  the pass legible without a new array axis.
- **The SMAP PM group spells every layer with a `_pm` suffix and the AM
  group does not**, so AM and PM need **92 distinct source paths**, not
  46, for the full layer set. This asymmetry is a property of the
  product, not of the convention above.
- **A single-pass source keeps its unsuffixed name.** The suffix is not
  added when there is only one pass, so nothing forces a needless rename
  on FY-3, NSMC or ISMN.
- **No `flag` filter key is accepted** (#17). If a config carries one,
  it is a `ConvertError` — silently ignoring it would leave the caller
  believing a filter ran.

## On-Disk Layout of the Output Zarr

A `convert` output is a zarr **v3** group (opened by zarr-python 3.x
as `update`/`r+`, auto-detected by `zarrs` 0.23):

```
<output>.zarr/
├── time                          # 1-D int64 ns since Unix epoch
├── lat                           # 1-D float64
├── lon                           # 1-D float64
├── gpi                           # 1-D int64
├── soil_moisture                 # 2-D float32,     shape (T, N), NaN for missing
├── soil_moisture_flag            # 2-D, source width, same shape (optional)
├── zarr.json                     # standard zarr v3 group metadata
└── .q4r/
    ├── chunk_hint.json
    ├── source.json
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
├── soil_moisture                 # 2-D, source dtype, shape (T, N), NaN where missing
├── soil_moisture_flag            # 2-D, source width, shape (T, N) (optional)
├── zarr.json                     # zarr v3 group metadata
└── .q4r/
    ├── chunk_hint.json
    ├── source.json
    ├── land_mask.json            # NEW: full-grid index <-> sparse mapping
    ├── product_metadata.json     # NEW, rev U: ISO-19139 product metadata
    └── ismn_stations.json        # NEW: only present for ISMN convert outputs
```

Chunking under the sparse layout: same rules as the dense layout
above (`time` single chunk of full T; `<variable>` chunked
`(min(T, 365), min(N, chunk_hint_pixels))`; `land_pixel_id`,
`lat`, `lon`, `gpi` single chunk of full length).

#### `.q4r/land_mask.json` (NEW, per ADR-0031 #7; rev F)

```json
{
  "version": 1,
  "target_grid": "smap_9km_ease_grid_2",
  "n_full_pixels": 9634952,
  "n_land_pixels": 1608531,
  "land_pixel_ids": [31750, 31751, 31752, ...]
}
```

- `land_pixel_ids` is the array of full-grid pixel indices that
  are land (i.e. `convert`'s N entries correspond to these
  full-grid indices in ascending order).
- `rust-core` reads this to know the sparse→full mapping; the
  analysis layer (`SPEC-analysis-reader.md`) also reads it to
  map sparse N back to full-grid coordinates for plots.
- `land_pixel_ids` must be **parallel to the store's own `gpi`
  array** — same length, same order, so `land_pixel_ids[k]` is the
  full-grid pixel of N-column `k`. For readers whose grid *is* the
  rev-F shared destination grid the two arrays are additionally equal
  (`gpi[k] == land_pixel_ids[k]`), which is why the writer can default
  `land_pixel_ids` to `gpi`. ISMN is the one documented exception:
  its `gpi` is the `stable_gpi(path)` station hash (stable identity
  across runs and machines), so it overrides via
  `ReadResult.meta["land_pixel_ids"]` with the snapped land pixels and
  `gpi != land_pixel_id`. `rust-core` and the ref-tests already treat
  `gpi != land_pixel_id` as the interesting case.

#### The frozen land asset (rev F, per ADR-0035)

The land set is **derived once from real SMAP L3 SPL3SMP_E granules and
committed** at
`tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz`
(+ a `m09_land_pixels.json` provenance sidecar):

- `ids` — `int32`, the `EASE_row_index * 3856 + EASE_column_index`
  values that are land, ascending and unique;
- `lat` / `lon` — `float32`, SMAP's own coordinates for those cells.

`grids/smap_grid.py` loads the asset at import and exposes
`land_pixel_ids` / `land_pixel_lat_lon()` / `SMAP_LAND_PIXELS`; the
count is read from the asset, never hard-coded, so a stale literal
cannot drift from the data.

Two properties matter and are the reason for freezing rather than
deriving per run:

1. **The id space is the real M09 flat index.** The previous
   `arange(SMAP_LAND_PIXELS)` placeholder produced ids that are not
   EASE indices at all, so nothing could map N back to a pixel.
2. **Every dataset shares one N axis, in one order.** `align`'s
   `_check_grid` requires *bit-identical* `lat`/`lon` arrays and
   `write_aligned_pair` maps the comparison positionally
   (`cmp_values[best]`), so a shared destination grid is what makes
   the rev-D claim "the `align` grid-equality check passes
   trivially" true.

The asset's coordinate arrays are SMAP's, **not** the module's own
`full_pixel_to_lat_lon` synthetic projection: that projection carries
a ~0.5° latitude bias against SMAP's real grid (measured
`max|dlat| = 0.60`, `mean = 0.50`) and is retained only for
synthetic/no-I/O tests.

Rebuild with `python tools/build_m09_land_asset.py` (defaults:
`--year 2017 --per-month 2 --criterion valid --mode union`). The
committed asset samples 25 granules; `--include-date` guarantees a
named smoke day is covered.

**Snapping onto the asset.** A point dataset (ISMN) is placed on the
grid with `nearest_land_pixel(lat, lon, *, max_km=25.0)`, a KD-tree
radius query over the asset's 3-D unit vectors. The radius is
`reader_options.land_snap_radius_km` (default 25 km, just under three
9 km pixels) and exists so deliberately synthetic fixtures can place a
station in open ocean without weakening the default for real data. **A
station with no asset pixel inside the radius is a hard `ReaderError`**,
not a silent drop: inventing an id would defer the failure to an
`align` grid mismatch, which is far harder to diagnose than
`ISMN station 'X' at (lat, lon) is not within the snap radius …`.


#### `.q4r/product_metadata.json` (NEW, rev U)

Carries the source product's own ISO-19139 metadata, so a QA store
remains auditable after the raw files are gone. Driven by
[`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md) §
Outcome; SMAP exposes a 31-node `Metadata/*` tree with 152 attributes.

Attributes are split **by lifetime**, because a single flat object
cannot represent both without lying about one of them:

- **Store-level** — attributes that are constant across the converted
  window. Product identifier, release, algorithm title / version /
  date, software version, series identification, spatial
  representation. Written once.
- **Per-timestep** — attributes that differ per granule. `UUID`,
  `creationDate`, `fileName`, `stepDateTime`, and the `Extent` bounds.
  Written as a column-oriented table parallel to the `time` axis, so
  row *k* describes the granule that produced `time[k]`.

```json
{
  "version": 1,
  "source_standard": "ISO 19139",
  "store_level": {
    "product_short_name": "SPL3SMP_E",
    "product_long_name": "SMAP L3 Enhanced Soil Moisture Product",
    "product_version": "R19240",
    "algorithm_title": "DCA",
    "algorithm_version": "R19240",
    "algorithm_date": "2024-04-30",
    "software_version": "3.4.0",
    "grid_n_rows": 1624,
    "grid_n_cols": 3856
  },
  "per_timestep": {
    "columns": ["uuid", "creation_date", "file_name", "step_date_time",
                "extent_west", "extent_east", "extent_south", "extent_north"],
    "rows": [
      ["F1C0…", "2019-06-04T12:33:07Z", "SMAP_L3_SM_P_E_20170701_R19240_001.h5",
       "2017-07-01T00:00:00Z", -86.4, 86.4, -86.0, 86.0]
    ]
  }
}
```

- **A missing attribute is an error, not an empty value.** A source that
  does not expose a `Metadata/*` tree writes the file with
  `store_level: {}` and `per_timestep.columns: []`; a source that
  exposes *some* attributes and omits one it previously wrote is a
  schema change and is a `ConvertError`, consistent with rev N's rule
  for a `meta` size mismatch.
- **Not decoded into values.** `DataQuality`'s `CompletenessOmission`
  is carried verbatim even when the product's own QA reports it out of
  range (measured: 115.24 % on a 2017-07-01 granule). Copying it into
  a manifest as though it were a health check would be a false claim;
  it is preserved as a record, not endorsed.
- The two large ISO XML blobs (`iso_19139_dataset_xml`,
  `iso_19139_series_xml`, 182 713 and 32 201 characters) are **not**
  inlined. They are referenced by their `_md5` companion attribute and
  dropped, because they restate the store-level fields above in a form
  no consumer here reads.
- `rust-core` and `align` do not read this file. It is an audit surface,
  like `source.json`.
- **Unreadable granules are excluded, not fatal (rev U, amended
  2026-09-26).** `product_metadata.json` is built by *opening* the
  source files, so a truncated HDF5 granule would otherwise abort the
  whole write — one 29 %-complete download on `F:` cost a full
  quarter's build (2020-Q1, Task 131). Granules already recorded in
  `.q4r/source.json` `unreadable_files` (rev R) are **excluded** from the
  metadata build rather than opened.

  This does not reintroduce the silent degradation rev R rejects, and
  the distinction matters: a granule dropped *quietly* would leave a
  manifest claiming coverage it does not have, which is what Task 127
  refused. Here the omission stays **visible** — the file is named in
  `unreadable_files`, so a consumer can tell "this day has no metadata
  because its granule would not open" from "this day has no metadata
  because the product stopped publishing it". Only a granule that is
  *not* already known-unreadable and still fails to open still
  propagates, because that is the genuine corruption signal.

  Precedent: `sidecars.py` already drops `unreadable` from the hashing
  walk for the same reason — one truncated file must not push the whole
  provenance record onto the whole-file path.

### Static `(N,)` output form (rev U)

> **Ask first — satisfied.** A new output array kind is ordinarily an
> Ask-first item. The user confirmed this form on 2026-09-26 via
> [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md).

Some source layers are **time-invariant**: their value at a pixel does
not change across the converted window. Writing them as `(T, N)`
asserts a temporal variation that does not exist and costs a
dimension that carries no information.

Measured on the SMAP land set, **19 of 46 canonical layers are
time-invariant**, and together they cost 0.225 GB across five years —
0.3 % of the full archive. The split is therefore made for
correctness, not for size.

A static output is a separate zarr group:

```
<static_output>.zarr/
├── land_pixel_id                 # 1-D int64, same order as the QA store
├── lat                           # 1-D float64
├── lon                           # 1-D float64
├── <layer>                       # 1-D: float32 for a data layer, source
│                                 #   width for an index/uint layer; length N
├── <layer>_valid_am              # 1-D bool, length N  (optional, see below)
├── <layer>_valid_pm              # 1-D bool, length N  (optional, see below)
├── zarr.json
└── .q4r/
    ├── chunk_hint.json
    ├── source.json
    ├── land_mask.json
    └── product_metadata.json
```

**Contract.**

- **No `time` array.** There is no time axis; that is the point. A
  consumer reads a static value on any timestep.
- **A data layer is `float32`, uniform** — the #13 rule applies here
  too. An integer layer (`EASE_row_index`, `EASE_column_index`) keeps its
  source width, exactly as a flag array does, because an index is an
  identity rather than a measurement.
- **The static store is a separate `convert` invocation**, not a second
  group inside the QA store. One dataset per invocation is § Boundaries
  → Never, and it keeps each store's manifest and idempotency record
  unambiguous.
- **The N axis must equal the QA store's N axis element-wise.** A
  different land set produces a `ConvertError`, not a reindex. This is
  the sparse-spatial-axis rule of § Resolved Decisions #11, applied
  across two stores.
- **Chunking:** every array is a single chunk of full length N. These
  are read whole; splitting buys nothing, exactly as for `time` above.
- **Per-pass validity, not per-pass values.** Where a source's passes
  agree bit-exactly on a layer (measured for SMAP: `max |diff| = 0`
  across all 485 976 shared pixels) the value vector is written **once**
  and the passes differ only in *which* pixels are populated — the AM
  and PM valid masks overlap by 40.3 %. A per-pass `_valid_<pass>`
  boolean records that distinction. Two identical value vectors are not
  written.
- **Where a source's passes genuinely disagree**, the layer is not
  static-for-the-store's purposes; it is written per pass as separate
  `<layer>_<pass>` arrays, which is the same rule as § Resolved
  Decisions #15.
- **The validity mask is a mask, not a fill.** A static layer's absent
  value is "this pixel has no static value", which is different from
  "this pixel's value is the fill sentinel", and conflating them would
  make the layer unusable where a real value happens to equal the
  sentinel.

**A static layer still needs its mask to move.** The *values* are
invariant; the daily processing footprint is not. Measured SMAP
footprint overlap is 97.6 % between 2017-07-01 and 2021-07-04 but only
34–56 % between adjacent days, so a consumer cannot infer presence from
a single global mask. The per-pass `_valid_*` arrays are what make a
static layer readable on any given timestep.

#### `.q4r/ismn_stations.json` (NEW, per ADR-0031 #8; sensor-level per rev I #12, only for ISMN)

```json
{
  "version": 1,
  "n_stations": 412,
  "columns": ["land_pixel_id", "network", "depth_from", "depth_to",
              "sensor_type", "station_id", "lat", "lon",
              "original_timestamp_index"],
  "rows": [
    [142857, "COSMOS", 0.0, 0.05, "Cosmic-ray-Probe", "COSMOS-001", -33.61, 150.74, 0],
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
- **One row per sensor** (rev I #12). The N axis has always been
  per-`.stm`-file — `grid()` assigns one `stable_gpi` per file — so the
  rows were already sensor-level; `depth_from`, `depth_to` and
  `sensor_type` make that identity legible instead of lossy. Two sensors
  of one station therefore appear as two rows and frequently share a
  `land_pixel_id`, which `align` handles by design (§ Resolved
  Decisions #8 and `SPEC-align.md` rev C).
- The analysis layer (`SPEC-analysis-reader.md`) re-buckets
  results by the sidecar keys to produce
  per-pixel / per-network / per-depth aggregates. **No
  aggregation happens in `convert` or `rust-core`** — every
  sensor × network × depth stays distinct.
  > **Cross-spec change (rev I #12).** `SPEC-analysis-reader.md`
  > carried a `(land_pixel_id, network, depth_m, station_id)` bucketing
  > key and a public `depth_m=` parameter. That key **collapsed two
  > sensors** of one station sharing a depth band, and the parameter
  > name no longer matched this sidecar. Both are fixed: that spec
  > carries a matching revision in the same change (its Resolved
  > Decision #6), widening its keys to the full sensor identity and
  > replacing `depth_m=` with `depth_from=` / `depth_to=` /
  > `sensor_type=`.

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

### Archive provenance link (rev T)

When a dataset is converted from an `archive` slice, `source.json` gains
two keys identifying the slice and its manifest:

```json
{
  "version": 1,
  "short_name": "nsmc_2017",
  "reader": "archive",
  "archive_slice": "F:/DATA/archive/nsmc/nsmc_2017.zarr",
  "archive_format_version": 1,
  "archive_manifest_sha256": "sha256:…",
  "source_path": "F:/DATA/nsmc",
  "time_range": ["2017-01-01", "2017-12-31"],
  "source_file_hashes": { }
}
```

`archive_manifest_sha256` is the SHA-256 of the slice's
`.q4r/manifest.json`. It is what makes any QA store on disk traceable to
the exact archive bytes that produced it. When `reader` is not
`archive`, these keys are **absent**, not null — matching the existing
convention that optional blocks are omitted rather than emptied.

## The `archive` reader (rev T)

> **Ask first — satisfied.** Adding a format reader is an Ask-first item
> (§ Ask first above) and this one is additionally the consumer end of a
> new module. It is governed by
> [`ADR-0045`](../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md),
> which the user **accepted on 2026-10-02**; the gate is discharged. The
> schema it reads is owned by [`SPEC-archive.md`](SPEC-archive.md);
> this section may not contradict it.

A dataset source that reads a [`SPEC-archive.md`](SPEC-archive.md)
slice instead of raw ENVI / GeoTIFF files, so the QA pipeline can run
from the archive once the raw data is gone.

```json
{
  "dataset": {
    "short_name": "nsmc_2017",
    "reader": "archive",
    "reader_options": {
      "archive_path": "F:/DATA/archive/nsmc/nsmc_2017.zarr",
      "product": "nsmc"
    }
  },
  "grid": { "target": "smap_m09" },
  "regrid": { "enabled": true, "method": "bilinear" },
  "output": "F:/DATA/zarr/nsmc_2017.zarr"
}
```

**Contract.**

- The reader **reads the archive's published schema and nothing else.**
  It must not import `next_qa4raster_archive`. The dependency is by
  format, one-way, no code — per the `specs/SPEC.md` v4 arrow. If an
  import is ever added, the arrow is inverted and needs an ADR.
- `archive_path` is required. There is no search path and no
  auto-discovery: an archive is addressed explicitly, because guessing
  which slice is authoritative is how the wrong data gets validated.
- The reader **does not re-derive values**. It hands the archive's
  arrays, with the archive's `fill_value`, into the **existing**
  normalization path unchanged. The sentinel→NaN mapping, the
  regrid, and the FY-3 compositing all happen here, in `convert`, exactly
  as they do for `envi_bsq` and `geotiff_strip`. **The archive never
  makes a decision.**
- The archive's `archive_format_version` is checked on open. An
  unsupported version is a `ReaderError`, not a best-effort read.
- `time` comes from the archive's `time` array, unmodified, gaps
  included.

**Why the reader does not skip `convert`'s normalization.** The archive
holds native grids and a preserved sentinel. Turning that into a
`(T, N)` sparse SMAP-grid store *is* a set of decisions — bilinear vs
nearest, the composite window, the land mask. Those decisions belong to
`convert`, are recorded in the config, and are reproducible. If the
reader short-circuited them, the archive would quietly become the
decision-maker, which is the property this whole design exists to avoid.

**Parity requirement.** For any slice, converting with `reader:
"archive"` and with the raw reader (`envi_bsq` / `geotiff_strip`) on the
same config must produce **bit-identical** output stores. This is pinned
by `tools/convert/tests/test_archive_reader_parity.py`, which is
mandatory — see [`SPEC-archive.md`](SPEC-archive.md) § Testing strategy.
It is the load-bearing test of this feature: without it, "values-faithful"
is an assertion rather than a measurement.

**Not in the metric path.** No code path from `rust-core` or `align`
reaches the archive. `convert` remains the only consumer.

### Grid selection (rev V)

> **Ask first — satisfied.** Rev V changes a documented reader surface
> (`grid`) and the performance contract stated in its docstring. The user
> reviewed the recommendation on 2026-10-06 and accepted the lazy route.
> See [`ADR-0049`](../docs/decisions/0049-grid-selection-by-description-not-by-materialisation.md).

Two defects made the archive path unusable in practice, and a third was
found while fixing the second. All three are **conformance** gaps against
contracts that already existed, not new capability, and the accepted fixes
keep the machinery already in the tree.

**1. `grid` returned mismatched sequences.** `_build_grid_info` built
`gpis` over the full row-major cross product (6 480 000 for a real slice)
but `lons` and `lats` over one axis each (3 600 / 1 800). The implicit
contract — three equal-length, index-aligned sequences, one entry per grid
point — is honoured by `geo_raster_file` and `ismn_stm`, and
`select_gpis` zips them with `strict=True`, so the archive path raised
`ValueError: zip() argument 3 is shorter than arguments 1-2` on every real
slice. It was never caught because the parity test reads
`reader.coordinates(gpis)`, which was always correct, and nothing else had
driven the archive through `convert`.

**The fix is not to expand `lons`/`lats` to 6 480 000 entries.** That would
conform, and it is the naive reading of the existing docstring — but
`select_gpis` then walks 6 480 000 Python triples per convert. The
`coordinates()` method exists *precisely* because materialising the full grid
is ruinous, and the property is documented as "for callers that need every
gpi". Conversion is not such a caller: it selects a **bbox subset**, which
for every shipped preset is the land mask, not the globe.

So the contract is restated as **selection by grid description**:

- A reader **must** offer `select(bbox)` → `(gpis, lons, lats)`, computed
  arithmetically from its grid *description* — deriving row/column index
  ranges from the bbox against `lat0`/`lon0`/`dlat`/`dlon`/`nlat`/`nlon` —
  without materialising any per-point sequence.
- `coordinates(gpis)` remains the canonical way to get coordinates for a
  known subset, and is what `select` is implemented in terms of. It was
  already correct and is now load-bearing rather than incidental.
- `grid` keeps its meaning ("every grid point") and its honesty requirement,
  but **conversion must not depend on it**. A reader whose grid cannot be
  enumerated cheaply should say so in its docstring rather than expose a
  property that is too expensive to call.

`select_gpis` in `converter.py` becomes a thin adapter over `reader.select`,
with the bbox arithmetic in one place. Readers that have no cheap selection
fall back to enumerating `grid`, which is correct and cheap for ISMN (its
grid *is* the station list) and is why this change is compatible with
every existing reader.

**2. The archive had no regrid path.** Rev T says the regrid happens in
`convert` "exactly as [it does] for `envi_bsq` and `geotiff_strip`". That
sentence is **wrong about `envi_bsq`**: `regrid_target_grid` is a
`geo_raster_file` reader option, and no other reader has it. NSMC raw was
converted by whatever preset wrapped the raw in that reader, so the claim
describes intent, not behaviour. Rev V corrects it.

The archive reader must therefore regrid like `geo_raster_file` does,
reusing the existing `grids.regrid.bilinear_regrid` against the same
`sparse_land_pixel` destination — not a second implementation. The archive
is dense 0.1° global; the destination is the sparse M09 land grid. Both the
normalization (sentinel→NaN) and the regrid stay in `convert`, which is what
keeps "the archive never makes a decision" true.

**Parity is unchanged and still mandatory.** Converting a slice with
`reader: "archive"` must still produce a bit-identical store to converting
the same data through the raw reader on the same config. Rev V adds to that
obligation: the archive slice's data must now reach the same
`(T, 1608531)` destination, so the parity test stops being the only thing
that would have caught defect 2 and becomes the thing that proves the regrid
path agrees with the raw one cell-for-cell.

**3. `lat0`/`lon0` are grid edges, so coordinates are pixel centres.**
Found while implementing defect 2: the parity requirement above is
**unreachable** until this is fixed, so it is fixed with it.

`ArchiveReader.coordinates` returned `lat0 + i * dlat`. A slice declares
`nlat=1800, lat0=90.0, dlat=-0.1` — 1800 × 0.1° = 180° of latitude — so
under that reading the rows run **90.0 down to −89.9**: the north pole
included, the south pole missing. No global grid can do that. Reading
`lat0` as the first **centre** instead gives −89.9 as the last row and
still reaches 90.0, so it is wrong on both ends; the only consistent
reading is that `lat0` is the grid's outer **edge** and row `i`'s centre
is `lat0 + (i + 0.5) * dlat`, which runs 89.95 → −89.95, symmetric.

`geo_raster_file` — which built every existing store from raw — already
computes its source axis as `lat_origin - (rows + 0.5) * dy`, i.e. centres,
from the identical `presets/convert/nsmc_2017.json` grid block. So the two
paths were placing the same data **half a source pixel (~5.5 km) apart**,
in both axes. A regrid between grids offset by half a cell does not
degrade gracefully; it samples the wrong cell, everywhere.

- `coordinates` uses the centre convention.
- `select` derives its index range with the matching `- 0.5`, so the
  indices it returns are the same ones either way but the *filter* is
  evaluated at the true centres.
- `GridInfo` validates that `gpis`/`lons`/`lats` are equal-length and
  index-aligned at construction. This is the guard that would have caught
  defect 1 at the point of the mistake rather than as a `zip()` error
  several layers inside `convert`.

The centre convention is asserted against a full 1800 × 3600 grid
description in `test_a_global_grid_is_symmetric_about_the_equator`, so the
symmetry argument is checked at the shipped size rather than on a fixture
too small for the question to mean anything.

**Regression guard.** The archive path must be exercised by a test that
drives `convert`'s real entry point on a small synthetic slice. The parity
test's use of `coordinates()` is precisely what let both defects through;
a test that calls `select` covers the contract conversion actually uses.

**4. The archive and the raw reader normalise values differently.**
Found while implementing defect 2, for the same reason defect 3 was: the
parity requirement is the acceptance criterion, and it fails before the
regrid is even wired up.

`geo_raster_file` applies **both** `fill_value` and `valid_range` to a
measurement (`_apply_fill`, `readers/geo_raster_file.py:1205`), and
`presets/convert/nsmc_2017.json` sets `fill_value: -9999.0` and
`valid_range: [0.0, 0.7]`. `ArchiveReader._normalise` maps only the
*array's declared* fill sentinel, which for NSMC and FY-3 is NaN — a
documented no-op — and never applies a range at all.

Measured on `F:\DATA\archive\nsmc\nsmc_2018.zarr`, four sampled days:
**1 486 of 6 333 157 finite values (0.023 %) lie outside [0.0, 0.7]**, with
a maximum of **0.890438 m³/m³**. `fill_value: -9999.0` never occurs at
all, so the disagreement is entirely `valid_range`.

Two consequences. Bit-parity is impossible until this is fixed, which is
the blocker. And 0.89 m³/m³ is far above any soil porosity: these are
retrieval failures, and keeping them in a data-quality study would
contaminate exactly the population being measured.

The fix keeps the archive's principle intact — *the archive never makes a
decision* — by making the decision the **preset's**, as it already is for
the raw path:

- `reader_options.fill_value` and `reader_options.valid_range` are
  accepted by `ArchiveReader` and applied in `_normalise`, mirroring
  `geo_raster_file._apply_fill`.
- **Neither has a default.** An archive convert with no such option keeps
  the slice's values untouched, which is the current behaviour and the
  correct default for an archive. Parity is opt-in via the preset, exactly
  as it is for raw.
- `valid_range` applies to **measurements only**. An integer flag array
  keeps the fill-only treatment, matching `_apply_extras_fill`.

**5. The regrid path itself.** `ArchiveReader` gains
`reader_options.regrid_target_grid`, mirroring `geo_raster_file`, and the
mechanism is the existing `grids.regrid.bilinear_regrid` — not a second
implementation. `bilinear_regrid` already derives its source spacing from
`src_lat[0] - src_lat[1]`, so a 0.1° source needs no new code there; the
0.25° in its docstring is the common case, not a constraint.

The wiring follows `geo_raster_file` exactly, because the converter's
contract is what forces it:

- When `regrid_target_grid` names the SMAP grid, the reader's **`grid`
  becomes the destination** — the 1 608 531 M09 land pixels, with
  `gpis` = `land_pixel_ids` and `lons`/`lats` = `land_pixel_lat_lon()`.
  This is what makes `converter.select_gpis` produce the destination set
  for free, and it is why the sparse output's N axis is identical across
  every dataset (`align`'s grid-equality check depends on it).
- `read(gpis, lons, lats, period)` then regrids the 0.1° source cube onto
  those coordinates. The source axes are built with the same
  `(i + 0.5)` centre convention that defect 3 fixed, and the same
  `float32` source cube `geo_raster_file` builds, because the dtype is
  observable: the regrid output inherits it, and
  `SPEC-convert.md` rev U #13 keeps float32 through the writer.
- The `select` fast path applies only when the reader is **not** regridding.
  With a destination armed, the point list is 1 608 531 and the cost is
  already proportional to the answer, so enumeration is correct and the
  arithmetic path would be wrong (it derives from the 0.1° grid).

**Parity: verified for the regrid call.** This makes the archive and raw
paths *provably comparable* — same values after normalisation, same axes
after defect 3, same shared interpolation function. Measured on the real
`nsmc_2018.zarr` grid (`tools/convert/scripts/check_archive_parity.py`):
`ArchiveReader._source_axes()` is **bit-identical** to
`geo_raster_file`'s `lat_origin - (rows + 0.5) * dy` construction despite
being spelled differently (signed step vs positive `dy` and a
subtraction), and regridding a float32 cube onto 20 000 real M09 land
pixels gives **max |difference| = 0.000e+00** over 59 994 finite values,
with NaN positions matching as well.

That comparison is on **float bit patterns**, not values. `np.array_equal`
is always `False` once a NaN is present, and NaN is expected here — 6 of
60 000 sampled destinations fell outside the source grid and came back
`cval`. A first version of that check reported a false "not identical" for
exactly that reason, which is why the script compares `view(np.uint32)`.

What is **not** yet proven is end-to-end parity of a written store:
loading, normalisation and writing are covered by the unit tests and by
the value measurement above, but the whole-pipeline check is Task 116's
parity test and must be re-run now that the regrid exists. That is the
one remaining item on Task 137.

**6. Two parity fixtures were comparing a value to itself.** Found by
extending the parity test to compare the two readers' *own* coordinates,
which nothing had done.

`test_archive_reader_parity._coords` built the request's coordinates as
`grid.lats[g // NLON]` — per **axis** — and handed that one list to both
readers. That was only ever correct by accident: the archive reader's
`grid` was per-axis, so `g // NLON` happened to give the right row, while
`geo_raster_file`'s has always been per-point. Once defect 3 made the
archive per-point, `g // NLON` began returning row 0's latitude for every
row, and because the *same* wrong list went to both readers,
`test_pixel_metadata_is_identical` went on comparing it to itself and
stayed green. A guard that quietly stops guarding is worse than a
failure, so the convention is now asserted directly: each reader supplies
its own coordinates and they must agree
(`test_the_two_readers_agree_on_pixel_coordinates`).

That test then failed immediately, exposing a second problem:
`GridSpec.lons_lats` computes `lat_origin - (rows + 0.5) * dy`, so it
assumes `dy` is **positive**, and the fixture's `dy: -0.1` mirrored every
latitude to 90.05, 90.15, 90.25. Three fixtures spelled it that way,
copying the archive presets' `dlat`; the third read a single row, so a
mirrored latitude could not show up in anything it asserted. Production
was never affected — every shipped `reader_options.grid` uses a positive
step, audited across `presets/convert/` — but the trap was one config
edit away and invisible until now. `GridSpec.__post_init__` rejects a
non-positive `dx`/`dy` at construction.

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
    values: dict[str, np.ndarray],# name -> (T, N) float32 (rev U #13)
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
| **dtype fidelity (rev U)** | Every data array is `float32` regardless of whether the source shipped `float32`, `float64` or an integer, and coordinate arrays are `float64` / `int64` regardless of the source. Includes a **negative control**: a source whose data array arrives as `float64` must still land as `float32`, and its `lat` / `lon` must land as `float64` — so the coordinate exemption is pinned too, not just the data rule | `tools/convert/tests/test_dtype_fidelity.py` | `pytest` |
| **sentinel before cast (rev U)** | A reader exposing an **integer** array with `fill_value` equal to a legitimate stored value does **not** have those values rewritten to NaN. This pins that dtype normalisation happens *after* sentinel mapping, per #13 | `tools/convert/tests/test_sentinel_before_cast.py` | `pytest` |
| **flag width (rev U)** | A 12-bit source bitfield survives a round trip with all 12 bits intact, and is stored under its **own** array name rather than as a `<variable>_flag` suffix | `tools/convert/tests/test_flag_width.py` | `pytest` |
| **pass arrays (rev U)** | A two-pass source writes two suffixed arrays; a single-pass source writes the unsuffixed name. Assert the suffixed arrays are `float32`, not `float64` | `tools/convert/tests/test_pass_arrays.py` | `pytest` |
| **static form (rev U)** | A static output has **no** `time` array, is written as `(N,)` at source dtype, carries per-pass `_valid_*` masks, and **errors** when its N axis differs from the QA store's | `tools/convert/tests/test_static_output.py` | `pytest` |
| **no filtering (rev U)** | A source flag array is byte-identical in the output to the bits read from the source. A flag filter anywhere in the config is rejected, not silently applied | `tools/convert/tests/test_no_flag_filtering.py` | `pytest` |
| **product metadata (rev U)** | `product_metadata.json` round-trips; `per_timestep.rows` length equals the `time` axis; a source exposing *some* of a previously-written attribute set is a `ConvertError` | `tools/convert/tests/test_product_metadata.py` | `pytest` |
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
- `ismn_stm` keeps only quality-`G` observations unless
  `reader_options.quality_flags` says otherwise (rev H, per
  ADR-0042).

### Ask first

- Adding a new dependency (especially anything heavy like a new
  zarr backend or a new format reader).
- Adding the `archive` reader (rev T) specifically. It is a format
  reader *and* the consumer end of a new module, so it carries its own
  ADR. **Gate discharged:** ADR-0045 accepted 2026-10-02. The contract
  is § The `archive` reader (rev T); the schema it reads is owned by
  `SPEC-archive.md`.
- Bumping the sidecar hint format version (`chunk_hint.json`
  `version` field). Every existing zarr must be readable or
  migrated.
- Adding a new output array (e.g. `quality_bitmask` if we decide
  `flag` isn't enough). **Discharged for rev U's four arrays** — the
  `_<pass>` suffixed data and flag arrays, the static `(N,)` arrays,
  and the per-pass `_valid_<pass>` masks — by the user confirmation in
  [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md).
  The gate stands for anything beyond those.
- Widening or narrowing a data array's dtype (#13). The `float32`
  data rule and the `float64` coordinate rule are the **only** dtypes
  `convert` may write; anything else needs its own decision. **Gate
  discharged** for these two by
  [`ADR-0046`](../docs/decisions/0046-convert-source-precision-and-rust-core-f32.md)
  (accepted 2026-09-26); the gate stands for a third dtype.
- **Changing `rust-core`'s dataset reader** to accept a dtype it does
  not currently read. **Gate discharged** for `float32` by ADR-0046;
  the `SPEC-rust-core.md` revision it requires is still owed. A `pub`
  Rust change outside that scope needs a fresh ADR.
- Adding a pass axis or any other non-2-D data array. #15 chose an
  array-name suffix precisely to avoid a `pub` Rust API change; a pass
  axis is that change, and needs its own ADR.
- **Applying a quality filter to a flag array** (#17). Out of scope for
  `convert`; a config option for one is a scope change, not a config
  change.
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
- **Write a data array at any dtype other than `float32`**, or a
  coordinate or id array at any dtype other than `float64` / `int64`
  (#13). Coordinates are exempt from the `float32` rule because `align`
  compares them bit-identically; a future agent must not "tidy" them
  into it.
- **Truncate a bitfield to `uint8`** (#14). A 12-bit flag is not a
  quality score.
- **Name a product bitfield as `<variable>_flag`** (#14), or leave a
  flag slot empty in place of removing the request (#18).
- **Filter on a flag array** (#17). Flags are stored raw; the reject
  policy is a validation-time decision.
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
7. **(rev U)** Every data array is `float32` — asserted, not merely
   un-widened by accident — while `lat` / `lon` are `float64` and
   `gpi` / `land_pixel_id` are `int64` regardless of what the source
   ships.
8. **(rev U)** A static output contains no `time` array, and pairing it
   with a QA store whose N axis differs is a `ConvertError`.
9. **(rev U)** A flag array's bits are byte-identical to the source's,
   and a config carrying a flag filter is rejected.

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

5. **Vendored readers cover SMAP, FY-3, NSMC, ISMN (per ADR-0034).**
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

   Cross-references: ADR-0034,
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
   pixels (~26% of the full grid). The N axis is indexed by a
   sparse `land_pixel_id`. A sidecar `.q4r/land_mask.json`
   records the mapping back to full-grid pixel coordinates.
   Storage shrinks by ~3.9× and the metric kernel iterates over
   real data only. Dense full-grid output is **not supported** in
   v1.

   **rev F:** the land set is the frozen SMAP-derived asset
   (§ The frozen land asset), not a synthetic placeholder, and the
   sparse `land_pixel_id` written by the convert writer **defaults to
   the store's own `gpi` array** — for every reader, because the
   reader's grid *is* the destination grid. A reader may still
   override it via `ReadResult.meta["land_pixel_ids"]` (ISMN
   point-to-grid does, keeping its `stable_gpi` station hash as `gpi`),
   but the override must be parallel to the N axis.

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

9. **`composite_window_hours` is a *half-width*, and widening it makes
   each target timestep a multi-day mean (rev G, per ADR-0041).**
   `temporal_composite` matches a swath file to a target timestep when
   `|obs_time - target| <= window`, where `window =
   composite_window_hours × 3600 × 10⁹` ns. It is a **half-width**, so
   the default of 12 h spans 24 h and a one-per-day product whose
   `obs_time` is the filename midnight matches only *its own* day — the
   FY-3 path is then performing a regrid, not a composite.

   Because both the swath `obs_time` and the target timesteps are
   midnight-stamped (`_parse_date` builds a midnight `datetime` from the
   filename; the real overpass time-of-day is never read), widening the
   window is a **purely temporal** operation: target `d` averages every
   day within `±composite_window_hours/24`. This is the documented lever
   for raising usable overlap against daily swath mosaics whose gaps
   reshuffle day to day (Task 71).

   **The contract this changes must be stated wherever the option is
   set:** a value above 12 h means the value reported at timestep `t` is
   an average over a window around `t`, *not* a snapshot of `t`. Metrics
   computed across timesteps — every correlation, and Theil-Sen
   stability — then describe the *smoothed* series. That is a deliberate,
   disclosed trade of temporal resolution for spatial coverage, not a
   neutral performance knob, and it is why the preset values are
   documented at their config site rather than left at the default.

   The number of target timesteps `T` is **unchanged** by the window
   width: compositing smooths within the existing axis, it does not
   collapse it. Collapsing `T` to one or a few targets is a *different*
   lever and is **not** available without also lowering rust-core's
   `MIN_VALID_TIMESTEPS` floor (ADR-0039): a single target leaves exactly
   one co-valid pair, below the floor, and yields no metric at all —
   and no correlation even if the floor were removed, since Pearson over
   one pair is undefined.

   **This option is read only by the `geotiff_strip` (FY-3 swath) path.**
   `envi_bsq` (NSMC) and `hdf5_smap` (SMAP) are daily gridded products
   with no composite step, so setting it changes only the FY-3 side of a
   pair. It fills a swath product's *spatial* gaps and cannot fill a daily
   product's *temporal* gaps: measured, NSMC × SMAP is unchanged at any
   window width and FY-3C × SMAP improves only 1.86×. Do not present a
   wider window as a fix for comparisons that contain no swath product.

10. **The ISMN convert keeps only quality-`G` observations by default
    (rev H, per
    [ADR-0042](../docs/decisions/0042-ismn-convert-quality-g-only.md)).**
    Every ISMN `.stm` value line carries a per-observation quality flag
    (`YYYY/MM/DD HH:MM <value> <ismn_flag> <provider_flag>`), and `G` is
    the "good" class the field validates against. The vendored reader
    parses that flag but previously discarded it, so the output zarr
    carried no quality information at all and no downstream stage could
    filter on it (`align` has no `reference_flag` channel; `rust-core`
    reads no flag array). `IsmnStmReader` therefore gains
    `reader_options.quality_flags`:

    - **Absent → `("G",)`.** A `G`-only convert is the default; a preset
      opts *out*, it does not opt in.
    - **`null` → accept every flag.** The documented escape hatch.
    - **A list → exactly those flags**, matched case-insensitively.

    A non-accepted observation is **dropped before the pivot**: it does
    not enter `time`, `first_seen`, or the `(T, N)` array. A station
    whose every in-period observation is filtered out keeps its N column
    and its `.q4r/ismn_stations.json` row with
    `original_timestamp_index = -1`, so the rev-D #8 parallel-array
    contract is unchanged. This is distinct from the `-9999.0` sentinel,
    which is a reported "no measurement" and stays mapped to `NaN` inside
    a surviving timestamp. Consequence: **every ISMN store must be
    re-converted** before it reflects this, and the four `shape 2`
    presets' station and timestep counts will move.

11. **A time-axis `merge` subcommand lets an archive-spanning store be
    built from memory-bounded slices (rev I, per
    [ADR-0043](../docs/decisions/0043-convert-time-axis-merge.md)).**
    `convert` materialises one `(T, N)` array per variable before writing,
    and its readers hold a full `(T, H, W)` source cube *plus* every
    decoded timestep. Peak RSS therefore grows linearly in `T` — measured
    at `N = 1 608 531` as **NSMC `936 + 74.2·T` MB**, **FY-3
    `397 + 62.7·T`**, **SMAP `539 + 132.6·T`** — so a plain yearly NSMC
    (28.0 GB) or SMAP (48.9 GB) convert does not fit a 32 GB machine.
    There was no append mode and no merge step, which made spanning an
    archive impossible at *any* disk size. That memory ceiling, not the
    metric kernel, is what blocked multi-year validation.

    **Surface.**

    ```
    next_qa4raster_convert merge --config <merge.json> [--dry-run] [--overwrite]
    ```

    ```json
    {
      "version": 1,
      "inputs": [
        "F:/DATA/zarr/nsmc_2017q1.zarr",
        "F:/DATA/zarr/nsmc_2017q2.zarr",
        "F:/DATA/zarr/nsmc_2017q3.zarr",
        "F:/DATA/zarr/nsmc_2017q4.zarr"
      ],
      "output": "F:/DATA/zarr/nsmc_2017.zarr",
      "chunk_hint_pixels": 256
    }
    ```

    - `version` — required, `1`. A versioned envelope so a future
      shape change is detectable rather than silently misread.
    - `inputs` — required, **two or more** store paths. One is an error;
      a merge of one is a copy, and saying so keeps the intent explicit.
    - `output` — required. Must differ from every input; an output
      nested inside an input is an error.
    - `chunk_hint_pixels` — **optional**. Omitted, the inputs' common
      `.q4r/chunk_hint.json` value is used; if the inputs disagree and
      no value is given, that is an error rather than a guess.
    - `--dry-run` — resolve every input, run every precondition check,
      report the merged `T` and variables, write nothing. Same
      contract as `convert --dry-run`.
    - `--overwrite` — required to replace an existing `output`.
      Without it, an existing output is an error, matching
      `validate`'s refusal to clobber a result store.
    - **Input list order is not significant.** The output `time` axis is
      the *sorted* concatenation of the inputs' timestamps, so a caller
      may list slices in any order and still get the same store. This
      removes an ordering footgun rather than documenting one.

    **Contract.**

    - **One dataset, enforced.** Every input's `.q4r/source.json` must
      name the same `dataset.short_name`. Merging two datasets is
      meaningless and is caught here rather than surfacing later as a
      confusing alignment mismatch.
    - **Identical spatial axis, enforced.** Every input's
      `land_pixel_id`, `lat`, `lon` and `gpi` must be element-wise equal.
      A mismatch is an error, never a reindex — the inputs are slices of
      one dataset, so a differing spatial axis means the caller mixed
      datasets.
    - **Time axes strictly disjoint, each internally sorted.** The
      output's `time` is their sorted concatenation. An overlapping
      timestamp is an **error**: silently keeping one copy would hide a
      duplicated observation, and disjointness is precisely what the
      caller chose when slicing.
    - **Same variables and `dtype`.** The output carries the inputs'
      data arrays. A variable present in only some inputs is an error.
    - **Both output forms merge, but never with each other.** The dense
      (`write_dataset_zarr`) and sparse (`write_sparse_dataset_zarr`)
      forms each merge independently. Every input to one `merge` must be
      the same form; mixing them is an error, since the two differ in
      whether `land_pixel_id` exists and in the extent of `lat`/`lon`/
      `gpi`.
    - **A copy, not a recompute.** Merged values are bit-identical to
      what a single `convert` of the same window would write. This is
      what makes the merged store indistinguishable downstream.
    - **Atomic publish.** Write `<output>.tmp`, then rename — the same
      discipline as `write_dataset_zarr`. A failed merge leaves no
      partial store.
    - **Sidecars.** `chunk_hint.json` is recomputed from the merged
      shape — the same `compute_chunk_hint` call a direct convert of the
      same window makes, so the bytes match. `source.json` is rewritten
      as a *merge* provenance record naming each input store and its
      window:

      ```json
      {
        "version": 1,
        "merged": true,
        "short_name": "nsmc",
        "form": "sparse",
        "variables": ["soil_moisture"],
        "time_range": ["2017-01-01T00:00:00", "2017-12-31T00:00:00"],
        "n_pixels": 1608531,
        "n_timesteps": 365,
        "chunk_hint_pixels": 256,
        "created_at": "2026-09-27T21:40:00+00:00",
        "converter_version": "next_qa4raster_convert 0.1.0",
        "inputs": [
          {
            "path": "F:/DATA/zarr/nsmc_2017q1.zarr",
            "time_range": ["2017-01-01T00:00:00", "2017-03-31T00:00:00"],
            "n_timesteps": 90
          }
        ]
      }
      ```

      It deliberately does **not** mimic `convert`'s `source_path` /
      `reader` / `source_file_hashes` fields: a merged store read no raw
      files, so a convert-shaped record would assert something untrue.
      `rust-core` and `align` read neither sidecar (rev-D OQ3 = A), so
      this is an audit-surface shape, not a pipeline contract. The
      `inputs` list is in the same canonical order as the merge itself
      (sorted by first timestamp), so it does not depend on how the
      caller ordered the config either.

      The land-mask and ISMN sensor sidecars are **copied forward
      byte-for-byte** from the inputs, after the spatial-equality check
      above. A per-input disagreement, or a sidecar present in some
      inputs and absent from others, is an error rather than a silent
      pick — either one means the inputs are not slices of one store.
      `align` (rev B) and `preprocess` (Task 45a) already carry
      `land_mask.json` forward the same way. `chunk_hint.json` and
      `source.json` are the only sidecars a merge writes rather than
      copies.
    - **Chunk shape recomputed from the merged `T`.** Data arrays are
      chunked `(min(n_t, 365), min(n_p, chunk_hint_pixels))`
      (`writer.py:43,135,296`). The merged store chunks against the
      *merged* `n_t`, which is exactly what a direct convert of the same
      window would pick.

    **Memory.** Effectively free. One data chunk is at most
    `365 × 256 × 8 B ≈ 0.75 MiB`, so merging streams one chunk tile at a
    time and peak RSS is that plus the `O(N)` coordinate and id arrays
    (≈ 13 MiB each at `N = 1.6 M`). It is **independent of the merged
    `T`**.

    **Why not streaming readers instead.** A reader that wrote
    chunk-by-chunk would remove the ceiling with no merge step, at the
    cost of refactoring all four readers and serialising a product's
    multi-year convert into one process. Slicing keeps 8-way
    parallelism — the slices are the unit of work. Merge is therefore a
    *speed* decision as much as a memory one.

    **What this does not change.** `convert`'s single-window behaviour,
    the on-disk layout of a convert output, and every existing sidecar
    contract are untouched. `merge` is purely additive; a store produced
    by `convert` alone remains valid.

    **Known limitation, stated because it is easy to miss.** For
    `geotiff_strip` (FY-3) the composite window is a ±1-day half-width
    (#9), so a slice's first and last day lose the neighbour that lies
    outside the slice. Merging restores the *time axis*, not those
    samples. Slices should therefore be chosen long enough that the
    edge effect is negligible, or the FY-3 series is thinned at every
    internal slice boundary of the merged store. `envi_bsq` (NSMC) and
    `hdf5_smap` (SMAP) have no composite step and are **unaffected**.

12. **ISMN metadata identifies the *sensor*, not the station (rev I, per
    [ADR-0044](../docs/decisions/0044-ismn-sensor-level-metadata.md)).**
    The unit of ISMN validation is the sensor. One `.stm` file is one
    sensor, and its filename encodes the whole identity:
    `{net}_{net}_{station}_{var}_{depth_from}_{depth_to}_{instrument}_{start}_{end}`.
    `SensorId` already carries every field, `grid()` already assigns one
    `stable_gpi(path)` **per file**, and rev-D #8's "no mean, no
    collapse" already holds — so **the N axis is already per-sensor and
    needs no change**. Likewise `land_pixel_id` becoming many-to-one
    needs no `align` change: `_spatial_join.spatial_index` documents
    that "when several entries of `ref_ids` share an id they all resolve
    to that same column".

    **The actual gap is the sidecar.** `.q4r/ismn_stations.json` records
    `station_meta[gpi] = (network, depth_from, station)` — it drops
    `depth_to` and `instrument`. Two sensors of one station sharing a
    depth band but differing in instrument are therefore
    indistinguishable in the output, which is exactly the distinction a
    sensor-level analysis must preserve.

    **The sidecar columns change.** `.q4r/ismn_stations.json` moves from
    seven columns to nine:

    ```
    [land_pixel_id, network, depth_from, depth_to, sensor_type,
     station_id, lat, lon, original_timestamp_index]
    ```

    `depth_m` is **renamed** to `depth_from` rather than kept, and
    `depth_to` and `sensor_type` join it. The names mirror
    `SensorId.depth_from`, `SensorId.depth_to` and `SensorId.instrument`
    exactly, so the sidecar and the code share one vocabulary instead of
    two. `ISMN_STATIONS_COLUMNS` goes from 7 entries to 9, and the
    `len(...) != 7` layout guard in `_station_rows` moves to 9.

    The depth pair is **grouped** right after `network`, not appended at
    the end. Appending would have preserved positional offsets for the
    original seven columns — but the rename already breaks every consumer
    that selects `depth_m`, and a consumer reading by position breaks
    either way, so there was no compatibility left to buy. Grouping the
    sensor-identity fields is the more readable layout and costs nothing
    further.

    **This half of rev I is a breaking change**, unlike #11. A consumer
    written against `depth_m` must be updated; it fails at the column
    lookup rather than silently reading the wrong value, which is the
    failure mode worth having.

    **Widening beyond COSMOS is configuration, not code.**
    `network_filter` is a `reader_options` filter. Dropping it admits all
    87 networks and roughly 3 000 in-window sensors through the same,
    already-tested path. **The current `ismn_cosmos.zarr` is invalidated**
    by this and by #12 together: `N` moves from 56 to the several
    thousand `grid()` discovers, and the land-pixel set grows with it.
    Any pre-change ISMN result is incomparable.

    **Bound the convert `time_range`.** The reader pivots to `(T, N)`.
    At ~3 000 sensors the full 1950–2025 span is roughly 10 GB, whereas
    2010–2024 is roughly 3 GB. Campaign configs therefore set
    `time_range` to the window they actually need rather than the
    archive's full extent.

    **N is discovered, not declared.** The "~3 000" figure counts `.stm`
    files passing the variable, depth and quality filters within
    2010–2024. This spec pins the *identity* and the *columns*, never a
    station or sensor count.

13. **Data arrays are stored `float32`; coordinate and id arrays are
    `float64` / `int64` (rev U).** `convert` does not widen a source's
    numbers to `float64` on the way to zarr, and the data dtype is
    **uniform across every dataset** rather than "whatever the source
    ships".

    The motivation is that the widening was a defect with a measured
    cost: `F:/DATA/zarr/smap_spl3smpe_2017.zarr` stores `sm` as
    `float64` where the granule ships `float32` (2×) and `qual` as
    `float64` where the granule ships `uint16` (**4×**) — 4.575 GB for
    five years of two arrays, AM only.

    **The widening is a single line.** `geo_raster_file.py:1339` builds
    the `(T, N)` matrix as `float32` and `:1383` casts every variable
    to `float64` in one dict comprehension. Every satellite read already
    returns `float32` — ENVI `:402` / `:449`, GeoTIFF `:622`, SMAP HDF5
    `:694`, regrid source cube `:1559`. So uniform `float32` is the
    existing behaviour with the cast removed, not a new policy.

    **Why uniform beats "source precision".** A consumer that must
    handle `float32`, `float64` *and* "whatever this slice declared" is
    worse than one that handles a single case — and
    `archive_reader.py:285` deliberately returns the archive's own
    dtype, so a source-precision rule would have inherited a second,
    independent dtype policy from a module that has no business owning
    one. The kernel computes in `f64` and compares at ~1e-3; `float32`
    carries ~7 significant decimal digits against soil moisture at 2–3.

    | Array class | Dtype | Why |
    |---|---|---|
    | `<variable>` | **`float32`, uniform** | one case for every consumer; `f32 → f64` at read is lossless |
    | `<variable>_flag` | **source width** (see #14) | a bitfield is not a measurement |
    | `time` | `int64` ns | the `DatasetStore.time_ns` contract (#1) |
    | `lat`, `lon` | `float64` | `align`'s bit-identical grid check |
    | `gpi`, `land_pixel_id` | `int64` | grid identity, not measurement |

    **The coordinate exemption is load-bearing and not optional.**
    `align` decides a positional join only when `lat` and `lon` are
    **bit-identical** (`src/next_qa4raster/align/writer.py:81`, and #7's
    claim that "the `align` grid-equality check passes trivially"). SMAP's
    granules carry `latitude` / `longitude` as `float32` while NSMC and
    FY-3 regrid onto the shared grid as `float64`. Storing SMAP's
    coordinates at source precision would therefore make *every SMAP ×
    NSMC and SMAP × FY-3 pair fail its grid check* — the exact
    cross-dataset validation this module exists to enable. Future
    agents must not "tidy" the coordinate rows into the data row.

    **This narrows, deliberately, and only where a source is `float64`.**
    In practice that is `ismn_stm.py:420` and the synthetic fixture at
    `samples.py:79`; **SMAP, NSMC and FY-3 are all `float32` already**,
    so for the data this decision exists to serve, nothing is lost. The
    raw `.stm` files and the synthetic fixture are re-derivable, so the
    narrowing is not a permanent loss. It would be wrong to write this
    as "lossless".

    **Precondition — discharged, follow-on owed.** The `rust-core`
    reader learns to read `float32`: an `impl FromBytes for f32` plus
    dtype dispatch, and a replacement for the misleading
    `byte buffer too small` error (`crates/rust-core/src/dataset/reader.rs:204`,
    `:233`, `:260-272`). Per
    [`ADR-0046`](../docs/decisions/0046-convert-source-precision-and-rust-core-f32.md),
    **accepted 2026-09-26**, which discharges the `AGENTS.md` § Ask first
    gate for the `pub` Rust change. **A `SPEC-rust-core.md` revision is a
    required deliverable and has not been written**; per `AGENTS.md` §
    Always, the reader change does not start until it exists.

    **The cast happens after sentinel mapping, never before.**
    `archive_reader.py:388` applies the sentinel→NaN mapping only when
    `np.issubdtype(matrix.dtype, np.floating)`, so an **integer** archive
    array passes through with its bit patterns intact — deliberately,
    because a flag bit pattern that happens to equal the sentinel must
    not become NaN. Casting an `int16` slice to `float32` *before* that
    check flips the guard from `False` to `True` and rewrites genuine
    integers into missing data, which is the destruction
    [`SPEC-archive.md`](SPEC-archive.md) exists to prevent. **The dtype
    normalisation is therefore a writer step, after the reader's
    sentinel mapping has run.**

    **NSMC and FY-3 are now served from the zarr v3 archive.** Their
    authoritative dtype is the archive's, not the raw file's, and
    [`ADR-0045`](../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md)
    records that the archiver preserves `float32`, `float64`, `int16` and
    `uint16` as written. Both products archive as `float32`, so uniform
    `float32` is a no-op for them and the raw path is no longer their
    source of truth.

    **This invalidates every existing convert output.** Any store
    written before rev U was written at the widened dtype, and its
    `lat` / `lon` happen to already be `float64` — so the coordinate
    side is unaffected and pairs still align, but the **data arrays must
    be re-converted** to get the size back.

14. **Flag arrays carry the source's width, and a bitfield never shares
    a name with its science variable (rev U).** The output contract
    pinned `<variable>_flag` at `uint8`. That silently truncates any
    product bitfield wider than 8 bits, and SMAP's `surface_flag` is
    **12** bits.

    Two rules replace it:

    - **Width follows the source.** A flag array is stored at the
      width the source uses. `uint8` remains correct for genuinely
      8-bit flags and is unchanged for them; a 12-bit or 16-bit
      bitfield is stored at 12 or 16 bits.
    - **A bitfield is its own array, not a `_flag` suffix.** SMAP's
      `surface_flag` is a *product layer* describing ambient surface
      conditions, not a quality annotation of `soil_moisture`. Naming
      it `soil_moisture_flag` would both collide with the existing
      `qual` slot and assert a parent-child relationship the product
      does not make — SMAP ships it whether or not a retrieval
      succeeded, and it carries reasons the retrieval never enters
      (`urban_area`, `mountainous_terrain`, `dense_vegetation`).

    The `<variable>_flag` suffix remains available and correct for a
    genuine per-observation quality annotation. What is forbidden is
    reusing it for a bitfield that is not one.

    **How the two are told apart (Task 125, rev U).** The suffix alone
    cannot decide it, because `surface_flag` *does* end in `_flag`. The
    classifier is therefore conjunctive: an array is a flag annotation
    iff it ends in `_flag` **and** its stem is a data variable.
    `soil_moisture_flag` has stem `soil_moisture`, which is a variable,
    so it is a flag. `surface_flag` has stem `surface`, which is not,
    so it is a standalone array. A bare `endswith("_flag")` test would
    file SMAP's bitfield among flags, truncate it, and — by the same
    rule that renamed it — put it in `soil_moisture_flag`'s namespace.
    Implemented as `converter._is_flag_annotation`, used on both the
    one-shot and the read-back path.

15. **A source's half-orbit passes become separate arrays, suffixed
    `<variable>_<pass>` (rev U).** SMAP L3 ships four half-orbit groups
    — `AM`, `PM`, `Polar_AM`, `Polar_PM`. A QA store carries the two
    global passes, AM and PM.

    **Why a name suffix and not a pass axis.** A `(T, P, N)` array is
    the more compact representation and keeps the pass as data rather
    than as a name. It is rejected because `rust-core`'s
    `DatasetStore` reads 2-D `(T, N)`, and every resolved decision in
    this spec that keeps ISMN flat 2-D (#8), the ISMN N axis (#12) and
    the `align` pair writer is a decision to preserve that
    uniformity. A pass axis is a `pub` Rust API change and a new
    `SPEC-rust-core.md` revision, and it would tax every reader for
    two values.

    **Why not one store per pass.** Two stores would make `align` run
    twice for what is one dataset, and § Boundaries → Never says each
    `convert` invocation handles one dataset.

    The suffix is `_am` / `_pm` lowercase, matching the dataset's own
    `short_name` convention and the `lat_origin` / `lon_origin` style
    already in the preset grid block.

    **How the passes are declared (Task 126, rev U): as four named
    variables with explicit paths, not a `passes` group abstraction.**
    A `{"passes": {"am": "<group>", "pm": "<group>"}}` shorthand was
    considered and rejected, because SMAP's member naming is not
    regular enough for a group template to be truthful: the PM flag is
    `Soil_Moisture_Retrieval_Data_PM/surface_flag_pm`, while its AM
    counterpart is `Soil_Moisture_Retrieval_Data_AM/surface_flag`. The
    group is the same, the dataset name is not, so a group template
    would silently resolve the PM flag to a path that does not exist —
    and per Task 133 a path that does not exist produces a **warning
    and a missing array**, not an error. The explicit form also makes
    the 92 distinct source paths (not 46) visible at the point of
    configuration, which is where a reviewer can count them.

    This leaves the pass as a **naming convention expressed in config**
    rather than a reader concept. The reader gains no pass axis and no
    pass state; `sm_am` and `sm_pm` are simply two variables. That is
    deliberate: a reader-level pass concept would have to model the
    irregularity above, and modelling it would be more machinery than
    four config lines are worth.

    **What a pass variable must declare.** A pass-scoped variable needs
    a `kind`, because the two arrays in a pair are sanitised
    differently and getting it wrong is silent:

    ```json
    "extras": {
      "sm_am":            {"path": "Soil_Moisture_Retrieval_Data_AM/soil_moisture", "kind": "measurement"},
      "sm_pm":            {"path": "Soil_Moisture_Retrieval_Data_PM/soil_moisture_pm", "kind": "measurement"},
      "surface_flag_am":  {"path": "Soil_Moisture_Retrieval_Data_AM/surface_flag"},
      "surface_flag_pm":  {"path": "Soil_Moisture_Retrieval_Data_PM/surface_flag_pm"}
    }
    ```

    **Erratum (Task 130, measured against the product).** The
    `sm_pm` path in the first draft of this decision read
    `.../PM/soil_moisture`. **That member does not exist.** The entire PM
    group is `_pm`-suffixed: it holds `soil_moisture_pm`,
    `surface_flag_pm`, `EASE_row_index_pm`, `latitude_pm`, and *no*
    unsuffixed `soil_moisture`. The natural spelling — copy the AM path
    and swap the group name — is wrong and looks right.

    It is worth recording how this survived, because the failure mode is
    the quiet one: `hdf5_smap` treats a missing member as a **warning
    plus an absent array**, not an error, so the convert succeeds and
    writes a store with three of the four arrays. The example is
    therefore checked against a real granule by
    `tests/test_smap_presets.py::test_every_preset_path_resolves_in_a_real_granule`.

    `kind` is `"measurement"` (gets `fill_value` **and** `valid_range`)
    or `"flag"`, the default (gets `fill_value` only, and keeps its
    source width). Decision #17 keeps `valid_range` in scope for the
    moisture, so the moisture pair must declare `"measurement"`; a
    default of `"flag"` would be the dangerous direction, so it is the
    value a spec that omits `kind` gets.

    **This is an Ask-first item** ("adding a new output array") and is
    discharged by the user confirmation recorded in
    [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md).

16. **Time-invariant layers get their own static `(N,)` output form
    (rev U).** Specified in full under § Static `(N,)` output form.
    In summary: a separate zarr group with no `time` array, `(N,)`
    arrays at source dtype, a per-pass validity mask, and a mandatory
    N-axis match against the QA store.

    **The justification is semantic, not economic.** A `(T, N)` array
    asserts that day-to-day variation exists to be sampled; for
    `bulk_density` or `clay_fraction` that is simply false. The storage
    saving is real but incidental — measured at 0.225 GB of 66.6 GB
    across five years, or 0.3 % — and the spec would have been wrong to
    choose the representation for those bytes.

    **What is *not* being claimed.** "Static" means the value does not
    move. It does **not** mean presence is constant: the daily
    processing footprint is not, so a per-pass validity mask is part
    of the contract, not an optional extra.

17. **`convert` stores quality flags raw and applies no reject policy
    (rev U).** A flag array is written exactly as the source provides
    it, bit patterns intact and unscaled. `convert` does not filter,
    re-mask, or reduce a bitfield to a pass/fail score.

    The reject policy — which bits, or which combinations, remove a
    pixel from a metric — belongs to validation and analysis, where
    the research question is known. Measured on SMAP this is not a
    cosmetic distinction: of the valid land pixels in a granule,
    `radiometer_frozen_ground` is set on 42.6 % and `dense_vegetation`
    on 27.8 %, so a policy that rejected every set bit would discard
    most of the archive. That judgement is a research decision and is
    not `convert`'s to make.

    **A config declaring a filter is rejected, not ignored (Task 127).**
    `Dataset.filters` existed as a field that nothing ever read, and
    `FIL_BITMASK` / `FIL_ALL_VALID_RANGE` existed only in a docstring
    that recommended them — so a config written to that documentation
    applied **no filtering at all** and looked as though it had. That
    is the worst of the three outcomes: a silent no-op leaves the
    caller believing a policy ran, and the belief is what a QA store
    is later trusted on.

    `parse_config` therefore raises `ConvertError` for **any** entry in
    `dataset.filters`, not only flag filters. The general rule is the
    one worth keeping: **an option `convert` does not implement must be
    an error, never a silent no-op.** A narrower rule that rejected
    only `FIL_BITMASK` would still let `FIL_ALL_VALID_RANGE` — equally
    unimplemented, and equally a value filter this decision keeps in
    scope via `valid_range` — pass through unnoticed.

    Rejection happens at config-parse time, before any file is opened,
    so the error points at the config rather than at a symptom.
    `valid_range` and `fill_value` are unaffected: they are *value*
    filters, declared on `reader_options`, and remain in scope by
    decision.

    **This changes what `convert` must not do**, and it is the reason
    the decision is recorded rather than left implicit: the existing
    SMAP preset passes a `valid_range` of `[0.0, 1.0]` and a
    `fill_value` of `-9999.0` into the reader, which is a *value*
    filter, not a flag filter, and remains in scope. A flag filter
    added to the config would be out of scope by this decision.

18. **The SMAP QA store's variable set is fixed by the intent doc, and
    the `retrieval_qual_flag` slot is removed (rev U).** The store
    carries `soil_moisture` (DCA) and `surface_flag` for AM and PM —
    four arrays — and nothing else.

    **`retrieval_qual_flag` is removed, not left empty.** Measured on
    the land set, its documented bit meanings are contradicted by its
    own values: `Retrieval_success` is set on 100 % of the pixels that
    have *no* soil moisture and 9.5 % of those that do, and
    `Retrieval_attempted` is set on **zero** pixels that have a value.
    A gate built on those bits runs backwards. The correct mapping is
    not recoverable from the archive — it needs the R19240 ATBD — so
    the honest action is to stop requesting the array, not to guess at
    a corrected bit order.

    **Consequence for the existing preset.** The shipped
    `presets/convert/smap/smap_spl3smpe_2017.json` requests
    `retrieval_qual_flag` as its `qual` extra. That request is
    withdrawn; the preset must stop naming it, or the store is not the
    one this spec describes.

    **Consequence for existing results.** Any SMAP QA result computed
    against a store whose quality gate was `FIL_BITMASK bits=1` was
    gated on a bit set over ~93 % of the entire globe including ocean,
    which is not a data gate. Those results are **not** comparable to
    post-rev-U results and must be recomputed. This is stated here
    because it is the one consequence of rev U that silently changes a
    number someone already has.

    **The accepted cost.** Once the raw archive is reclaimed, DCA,
    SCA-H and SCA-V cannot be re-run, the flag semantics stay
    unresolved, and the polar half-orbits — which are *additional*
    observations of the same land cells rather than duplicates, 98.7 %
    spatially coincident but disagreeing 82 % of the time — stay
    unused. Accepted: those layers are out of scope for this research.
    Recorded so the cost is not rediscovered as a surprise.

## Changelog

- **rev U errata (2026-09-26, Task 125):** #14's "bitfield is its own
  array, not a `_flag` suffix" is underspecified as first written, and
  the gap was found by the test rather than by review. The suffix
  **cannot** be the discriminator, because SMAP's `surface_flag` does
  end in `_flag`: a `endswith("_flag")` test files it among flags,
  truncates it to 8 bits, and — the same rule that would have renamed
  it — moves it into `soil_moisture_flag`'s namespace. The classifier
  is now conjunctive: `_flag` **and** a stem that is a data variable
  (`converter._is_flag_annotation`). The two layout diagrams above are
  also corrected: they still described `soil_moisture_flag` as
  `2-D uint8`, which #14 removed.
- **rev U (2026-09-26, per
  [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md)):**
  The SMAP QA store's contents are fixed by a confirmed intent doc, and
  six contract changes follow from it. (#13) Data and flag arrays are
  stored at **source precision** — the float64 widening is removed —
  while the coordinate and id arrays are explicitly **exempt**,
  because `align` compares `lat` / `lon` bit-identically and narrowing
  them would break every SMAP × NSMC / FY-3 pair. (#14) Flag arrays
  carry the **source's width** rather than a fixed `uint8`, and a
  product bitfield is its own array rather than a `<variable>_flag`
  suffix. (#15) A source's half-orbit passes become separate
  `_<pass>`-suffixed arrays, not a `(T, P, N)` pass axis, so
  `rust-core`'s 2-D `DatasetStore` contract is untouched. (#16) A new
  **static `(N,)` output form** for time-invariant layers, with a
  per-pass validity mask, on the grounds that a `(T, N)` array asserts
  a temporal variation that does not exist. (#17) `convert` applies
  **no** quality filter; the reject policy is a validation-time
  decision. (#18) The `retrieval_qual_flag` slot is **removed**,
  because its documented bit meanings are contradicted by its own
  values. New `.q4r/product_metadata.json` sidecar carries the source's
  ISO-19139 metadata split by lifetime.
  **Refined after the first draft, on measurement.** #13 was first
  written as "data arrays keep the source's dtype". It is now **uniform
  `float32`**, because `geo_raster_file.py:1339` already builds the
  matrix as `float32` and `:1383` widens every variable in one cast, and
  every satellite read (ENVI, GeoTIFF, SMAP HDF5, regrid) already
  returns `float32`. Uniform gives consumers one case instead of three,
  and avoids inheriting a dtype policy from `archive_reader.py:285`,
  which deliberately returns the archive's own. Flag arrays keep the
  **source's width** (a bitfield is not a measurement); coordinates and
  ids keep `float64` / `int64`. The narrowing this admits touches only
  ISMN and the synthetic fixture, both re-derivable — SMAP, NSMC and
  FY-3 are already `float32`. Also added an **ordering constraint**:
  dtype normalisation runs *after* sentinel mapping, because
  `archive_reader.py:388` skips integer arrays and casting one to
  `float32` first would rewrite genuine integers into NaN.
  **NSMC and FY-3 are now served from the zarr v3 archive** (ADR-0045),
  so their dtype and sentinel contracts are already pinned by that ADR's
  parity suite and SMAP must conform to them rather than set a new
  precedent.
  **Every existing convert output is invalid under #13** and must be
  re-converted, and **any SMAP QA result gated on
  `FIL_BITMASK bits=1` is not comparable** to a post-rev-U result.
  Neither consequence is silent, and both are stated in #13 and #18
  rather than left to discovery.
  **The Ask-first gate for new output arrays is discharged** for
  rev U's arrays by the user's confirmation of
  [`docs/intent/smap-qa-stores.md`](../docs/intent/smap-qa-stores.md).
  **An ADR (next free number, `0046`) is still owed** for the two
  cross-module consequences: the dtype change and the removal of the
  quality gate.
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
  [`docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md`](../docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md).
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

- **rev F (2026-09-26):** Freezes the shared regrid destination grid as
  a committed, data-derived asset, and makes every convert output carry
  the same N axis in the same order.
  - **New:** `grids/assets/m09_land_pixels.npz` (+ `.json` provenance),
    built by `tools/build_m09_land_asset.py` from 25 SMAP L3 SPL3SMP_E
    granules: 1 608 531 land pixels with real M09 flat indices and
    SMAP's own coordinates. `SMAP_LAND_PIXELS` is now *read from the
    asset* instead of being the literal `2942681`, and
    `land_pixel_ids` is no longer `arange(N)` — the old placeholder
    produced ids that were not EASE indices, so no consumer could map
    sparse N back to a pixel. The module's synthetic
    `lat_lon_to_full_pixel` / `full_pixel_to_lat_lon` projection is
    retained for synthetic tests only; it carries a ~0.5° latitude bias
    against SMAP's real grid and must not place real pixels.
  - **Changed:** `land_pixel_id` written by the sparse writer defaults
    to the store's own `gpi` array rather than `arange(N)`, for every
    reader. The invariant is that `land_pixel_ids` is parallel to the N
    axis; for the shared destination grid it additionally equals `gpi`
    (ISMN keeps `gpi` as its `stable_gpi` station hash and overrides).
  - **Fixed:** `geo_raster_file._read_swath_var` built the FY-3 swath
    coordinates from `self._grid`, which is the *destination* grid once
    `regrid_target_grid` is armed — reshaping 1.6 M destination
    coordinates to a swath's shape raised, and the composite silently
    skipped every file. It now derives them from the configured source
    grid spec. `_read_regrid` also paired the swath timestamps with the
    decoded data dict instead of the file path, so `temporal_composite`
    was handed mappings where it expected paths and skipped every file.
  - **Performance:** `temporal_composite` replaces its
    O(n_dst × n_swath) dense haversine block with a `cKDTree`
    radius query on 3-D unit vectors (exactly equivalent to the
    haversine-radius test, since chord distance is monotonic in great-
    circle distance). The documented 10 km footprint threshold and
    mean-over-overlapping-swath-pixels semantics are unchanged; the old
    loop could not finish at 1.6 M destination pixels.

- **rev G (2026-09-27):** Documents `composite_window_hours` as a
  half-width and records the coverage lever it drives, per
  [ADR-0041](../docs/decisions/0041-widen-composite-window-for-coverage.md)
  and Task 71. No code path changes — `temporal_composite` already took
  an arbitrary `window_ns` and an arbitrary `target_times_ns`; the gap
  was that every FY-3 preset left the option at its 12 h default, which
  the midnight-stamped filename time reduces to "the same day's file
  only". Resolved Decision #9 states the half-width semantics, the
  "widening makes each timestep a multi-day mean" contract, and the fact
  that `T` is unchanged — so compositing cannot substitute for the
  `MIN_VALID_TIMESTEPS` floor (ADR-0039). The FY-3 presets now set the
  option explicitly with the trade recorded at the config site.

- **rev H (2026-09-27):** `ismn_stm` keeps only ISMN quality-`G`
  observations by default, per
  [ADR-0042](../docs/decisions/0042-ismn-convert-quality-g-only.md).
  The reader has always parsed the per-observation quality flag
  (`parser_ismn.iter_value_rows`) but `read()` discarded it at the
  `pivot_table(values="value")`, so no ISMN store carried quality
  information and no later stage could filter on it — `align` has no
  `reference_flag` array and `rust-core` reads no flag array. New
  `reader_options.quality_flags` (absent → `("G",)`, `null` → accept
  all, list → exactly those, case-insensitive) drops non-accepted rows
  **before** the pivot, so they leave no trace in `time`. The
  `-9999.0` sentinel path is unchanged and stays distinct. Resolved
  Decision #10 states the contract; the Boundaries "Always" list gains
  the default. **Existing ISMN stores are stale and must be
  re-converted**; every ISMN result moves.

- **rev I (2026-09-27):** Adds a time-axis `merge` subcommand and moves
  ISMN metadata to full sensor identity, per
  [`docs/intent/full-archive-validation-campaign.md`](../docs/intent/full-archive-validation-campaign.md).
  #11 is purely *additive* to `convert`: its single-window behaviour,
  its on-disk layout, and every existing sidecar contract are unchanged.
  #12 **breaks the ISMN sidecar** — one column is renamed and two are
  added, so a consumer written against the old layout must be updated.

  - **#11 `merge`** (per
    [ADR-0043](../docs/decisions/0043-convert-time-axis-merge.md)) —
    concatenates same-dataset stores along the time axis so an
    archive-spanning store can be built from memory-bounded slices,
    making peak RSS independent of the merged `T`. Motivated by measured
    `(T, N)` growth: `NSMC 936 + 74.2·T MB`, `FY-3 397 + 62.7·T`,
    `SMAP 539 + 132.6·T` at `N = 1 608 531`. Rejected the alternative of
    streaming readers — it refactors all four readers *and* serialises a
    multi-year convert into one process, where slicing keeps 8-way
    parallelism. Records the FY-3 composite edge effect a merge cannot
    undo, and that NSMC/SMAP are unaffected because they have no
    composite step. The config envelope is fixed as
    `{version, inputs[], output, chunk_hint_pixels?}` with `--dry-run`
    and `--overwrite`; input order is not significant, since the merged
    time axis is the sorted concatenation either way. The merged store's
    sidecars are pinned in the same decision: `chunk_hint.json`
    recomputed from the merged shape, a `source.json` that is a *merge*
    provenance record (input paths and windows) rather than a
    convert-shaped one, and land-mask / ISMN-sensor sidecars copied
    forward byte-for-byte.
  - **#12 sensor-level ISMN metadata** (per
    [ADR-0044](../docs/decisions/0044-ismn-sensor-level-metadata.md)) —
    renames `depth_m` to `depth_from` and adds `depth_to` and
    `sensor_type` to `.q4r/ismn_stations.json`, giving a grouped
    nine-column sensor identity whose names mirror `SensorId`. No
    N-axis change: `grid()` has always
    assigned one `stable_gpi` per `.stm` file, so the axis was already
    per-sensor and rev-D #8's no-collapse contract already held. No
    `align` change either: `_spatial_join.spatial_index` already
    resolves duplicate reference ids to a single comparison column.
    Widening past `network_filter: ["COSMOS"]` is config, not code.
    **Existing ISMN stores are invalidated** (`N` 56 → several
    thousand); pre-change ISMN results are incomparable.

- **rev J (2026-09-28):** makes ISMN grid discovery header-only and adds
  progress reporting (Task 85, filed from Task 83's measured cost).
  rev I #12 closed with "widening past `network_filter: ["COSMOS"]` is
  config, not code" — true for the *output* contract, which needed no
  code change. It was wrong about the *cost*: on the all-networks
  archive (85 networks, 34 823 `.stm` files, tens of GB),
  `IsmnStmReader.grid` ran over 3.5 hours without finishing, because it
  obtained the header via `parser_ismn.parse_stm_file`, which
  `readlines()` the whole file and runs `iter_value_rows` over every data
  line — then `grid()` discarded all of it, keeping only `header` and
  the sensor id. `read()` then parsed the same data a second time.

  - **New `parser_ismn.parse_stm_header(path) -> (StmHeader | None,
    SensorId | None)`.** Reads line 0 and stops. Returns `(None, None)`
    for exactly the files `parse_stm_file` skips (bad filename, empty
    file, unparseable header).
  - **Shared `_derive_header`.** Both entry points delegate to it, so
    the fast path cannot drift from the full parse on what a usable file
    is, nor on how the header's depth / instrument are stamped back onto
    the `SensorId`. The filename check stays in the callers *before* the
    open, so a non-ISMN filename still costs no I/O.
  - **`grid()` uses the header path.** No observable contract change:
    the `GridInfo` it returns is identical, and every pre-existing ISMN
    convert test passes unmodified.
  - **Progress logging.** `grid()` logs `scanned/total files` roughly
    every 10% plus a completion line; `read()` does the same for the
    value-row pass. `_count_stm_files()` supplies the denominator via a
    second directory walk that opens no files, so the percentage cannot
    lie — a test pins it against `_iter_stm_files`, with and without
    `network_filter`. A silent multi-hour walk is otherwise
    indistinguishable from a hang.

  Not changed: the on-disk layout, the sidecar contract, the quality-flag
  filter (rev H), the filters themselves, and `parse_stm_file`'s
  behaviour. This is a cost and observability fix only.

- **rev K (2026-09-28):** makes `IsmnStmReader.read` allocate `O(T × N)`
  instead of `O(observations)` (Task 91, filed from Task 90's measured
  re-run). rev J fixed discovery, which exposed the second half of the
  same problem: with discovery fast, the all-networks run reached the
  value-row pass and **reached 21 GB after 10% of the files, with 2.6 GB
  free RAM** — growth is linear, so it projected to ~200 GB and could not
  have completed on a 32 GB machine.

  - **Root cause.** `read` appended one Python `dict` per observation
    (`{"time": dt, "gpi": int, "value": float, "flag": str}`) and handed
    the whole list to `pivot_table` at the end. That is ~300 B per row
    in CPython and it scales with the number of observations, not with
    the output. No constant factor saved it.
  - **Fix: two passes, one dense buffer.** Pass 1
    (`_scan_timestamps`) collects the in-window, quality-accepted
    timestamp *union*; pass 2 fills a preallocated
    `np.full((T, N), np.nan)`. Memory is now the output's own size.
  - **New `parser_ismn.iter_timestamp_keys(lines) -> (key, flag)`.** A
    lazy sibling of `iter_value_rows` that builds no `datetime` and no
    `float` per row, yielding the raw `"YYYY/MM/DD HH:MM"` string. That
    key compares lexicographically in chronological order — the
    components are fixed-width and zero-padded — so pass 1 filters the
    period with two string comparisons and `strptime` runs once per
    *distinct* timestamp rather than once per observation.
  - **`first_seen` is now a time-axis index**, not a `datetime`, so
    `_station_rows` no longer needs the `ts_pos` reverse lookup. The
    sidecar's `original_timestamp_index` is unchanged, including the
    `-1` for a sensor with no accepted observation.
  - **No early return on an empty time axis.** `station_meta` is only
    collected in pass 2, so an all-rejected period still produces its
    parallel station rows (`original_timestamp_index = -1`).

  **Correction to Task 83's memory AC.** That AC predicted "~3 GB" from a
  `T × N` pivot, assuming **daily** data. Measured ISMN resolution is
  **hourly**: a 73-file cross-network sample (one per network) found
  131 473 distinct in-window timestamps over the 5 479-day span, with a
  60.0-min mean step. At `N = 15 867` grid points (also measured, not the
  ~3 000 predicted) the dense buffer is `131 473 × 15 867 × 8 B =
  **16.7 GB**`. That is the output's irreducible size for a single
  whole-period convert and is what the memory AC should have said. The
  `O(T × N)` fix is what makes 16.7 GB *achievable*; the `O(rows)` design
  needed ~200 GB for the same result.

  **One deliberate behaviour difference.** A data row whose timestamp
  string is unparseable (e.g. `90:00`) is admitted to the pass-1 union —
  validating it is exactly the `strptime` that pass 1 exists to avoid —
  and is then dropped by `iter_value_rows` in pass 2, so it leaves behind
  an all-NaN time row. Previously no such row existed, because the
  timestamp never entered the frame. The value is still absent either
  way, and the old `dropna=False` pivot already permitted all-NaN time
  rows; real ISMN exports do not contain impossible clock times. Noted
  here rather than silently absorbed.

- **rev L (2026-09-29):** adds `reader_options.land_snap` so an
  all-networks ISMN convert can run at all, and fixes a header-parsing
  bug that the investigation uncovered (Task 92).

  ### `land_snap: "error" | "skip"`

  Rev F makes a station that cannot be placed on the frozen M09 land set
  a hard error, which is right in isolation: inventing a pixel id would
  put a station on a pixel no other dataset has, and the failure would
  surface much later as an `align` grid mismatch. But it makes
  `network_filter`-less configs unconvertible, and some real ISMN sensors
  fall outside the 25 km default.

  - **New `reader_options.land_snap`.** `"error"` (the default) keeps
    rev F unchanged. `"skip"` drops the sensor's whole N column and logs
    the network, station, lat and lon of each one (first 20, then a
    count), so the loss is auditable rather than a silent N.
  - **Land pixels are resolved before the data is read**
    (`_resolve_land_pixels`), not inside `_station_rows` after it. Two
    reasons: the N axis must be known before `read` allocates its
    `(T, N)` buffer, and a station with no usable land pixel now fails
    in the first second instead of after 2 h 53 min of reading.
  - `_station_rows` takes the resolved `land_by_gpi` map rather than a
    snap function, so a station is snapped once per `read`, not twice.

  **Measured on the full archive** (`presets/probe_ismn_snap.py`, every
  discovered grid point against the committed M09 land asset): **23 of
  15 691 sensors (0.15%)**, across 4 of 86 networks — SCAN 12, USCRN 6,
  PBO-H2O 3, RUSWET-AGRO 2. All are small coastal / island gaps: **zero
  remain unplaceable at 500 km**, so none is a mid-ocean station, and
  16 resolve by 50 km.

  ### Header parsing: numeric station names and numeric instruments

  Found while measuring the above, and a correctness bug in its own
  right rather than a performance matter.

  `parse_header` located the numeric tail by scanning for the first run
  of 5 consecutive floats from token 2. Both ends of that run can be
  ambiguous in real ISMN data, and **the run's shape is identical in
  both cases** — a 6-float run — so the run alone cannot disambiguate:

  - a **numeric station name** (HOBE names its stations `1.01`, `1.02`,
    …) extends the run to the *left*, so the scan started one token
    early: `lat` and `lon` both became the station number, the station
    name came out empty, and elevation / depth / instrument were read
    from the wrong tokens;
  - a **numeric instrument** (ROMPS uses the token `107`) extends it to
    the *right*, so taking the *last* 5 floats of the run would start
    one token late.

  The fix is a new optional `station_name` argument: when the caller has
  the filename (always, via `_derive_header`), the station name from the
  filename pins `lat_idx` to the index where `parts[2:i]` rejoins to it.
  Without it, the old heuristic remains as the fallback.

  **This bug inflated the first measurement of this change.** Before the
  fix, 297 sensors across 6 networks appeared unplaceable — the HOBE
  block of 232 was an artefact of `lat == lon == "1.01"` placing
  Central-African stations in the Gulf of Guinea. Any earlier unplaceable
  figure quoted for ISMN is void, and grid-point counts moved with it
  (15 873 → 15 691).

- **rev M (2026-09-30):** makes the ISMN store **daily**, so the whole
  validation campaign runs on one temporal cadence (Task 94).

  NSMC is already daily (measured `T = 365` for 2017), as are SMAP and
  the FY-3 daily composites. ISMN hourly was the only product on a
  different cadence, so the point-reference and the comparison never met
  on equal footing. Collapsing ISMN to a daily mean makes every shape
  daily, and it is also the cheaper product: `T` falls from 131 473
  hourly timestamps to 5 479 calendar days, so the dense output falls
  from 16.7 GB to ~687 MB.

  - **New `reader_options.time_aggregation`**: `"hourly"` (default,
      unchanged) or `"daily"`. Defaulting to `"hourly"` keeps every
      existing config and test meaningful; campaign configs set
      `"daily"` explicitly, and an unknown value is a config error.
  - **Daily mean over quality-`G` observations only**, matching rev H's
    flag filter. There is **no coverage floor**: a day with one accepted
    observation takes that observation's value. A per-day minimum would
    discard most of the record — the measured mean is ~5.8 good hourly
    observations per sensor per day (499 029 050 observations over
    15 668 sensors over 5 479 days), so a 50% floor would reject the
    typical day.
  - **The `-9999` sentinel is excluded from the average** rather than
    treated as a value, and a day with no accepted observation is `NaN`.
    The day still exists on the time axis if any observation defined it.
  - **Day boundaries are UTC**, per convert's existing naive-as-UTC
    contract (rev E, OQ1 = A). Some ISMN networks report local time, so
    a UTC day boundary can split a local day; accepted for this
    campaign for consistency with the satellite products.
  - **Aggregation happens in the reader's fill pass**, not as a
    post-hoc resample of the hourly store. The hourly store is not being
    produced, and a second pass over 44 GB of `.stm` text to derive
    daily from hourly would cost more than reading the source once.
  - `original_timestamp_index` in the sidecar indexes the **daily** time
    axis, not the hourly one.

  **Bug fixed in the same change.** The fill pass decided whether to
  keep a row by testing whether its timestamp was in the pass-1 union.
  That is exact in hourly mode only because the key carries the hour.
  In daily mode a day is in the union if *any* of its rows was
  accepted, so a non-`G` row on that same day would have passed the
  union test and been averaged in. The quality check is therefore now
  explicit rather than implied by the union membership. This also fixes
  a latent hourly case — two rows sharing one timestamp, one `G` and one
  not.

  **Measured effect on the campaign plan.** With every product daily,
  the satellite-vs-satellite (sat2sat) shape no longer needs a
  single multiyear run: a multiyear NSMC × SMAP run would need
  `(5 479 × 1 608 531 × 9 B) = 79.3 GB` dense and cannot run on this
  machine, whereas year-sliced sat2sat is 4.7 GB per year and is
  already the established pattern (Task 80 measured 2017 at 4 099 s and
  13.55 GB peak). sat2sat is a supporting intercomparison, not the
  load-bearing claim — the primary validation is satellite vs in-situ —
  so the campaign keeps sat2sat **as year slices only** and adds no
  multiyear sat2sat work.

- **rev N (2026-09-29):** fixes a silent-corruption path in the converter
  that rev L's `land_snap: "skip"` made reachable (Task 95).

  `_meta_tensor` — the helper that resolves a reader's `meta` array or
  falls back to the grid handed to `read` — contained a size guard:

  ```python
  if arr.size != fallback.size:
      return fallback
  ```

  It has been there since Phase 3, and its intent was a shape sanity
  check after `squeeze()` (catching a stray `(1, N)` or `(N, 1)`). But
  it compares against the **input grid**, and it **silently** substitutes
  a different-length array when they disagree. Under `land_snap: "skip"`
  the reader's output is legitimately *shorter* than the grid it was
  given, so the guard discarded the reader's correct `gpi` / `lon` /
  `lat` / `land_pixel_ids` and replaced all four with the unfiltered
  grid. The write then failed on an explicit length check — which is the
  only reason this was caught rather than shipped.

  Two changes:

  - The guard now **raises** `ConvertError` instead of falling back.
    Every consumer downstream assumes `meta[key]` is parallel to the
    reader's own output, so a disagreement is a reader bug and must be
    loud. Silence here is how a store ends up claiming one set of pixel
    ids over another's data.
  - It is validated against the reader's **output `N`** (the column
    count of the returned values), not the input grid. That is the
    invariant that actually has to hold.

  Both the meta path and the fallback path are validated, so a reader
  that supplies no `meta` *and* changes `N` is caught here rather than
  at the writer.

  **A second, non-load-bearing fix in the same area.** The
  `read complete, %d timesteps x %d gpis` log printed `len(gpis)` — the
  grid *passed into* `read` — not the reader's output. During this
  investigation it reported 15 691 while the output was 15 668, which
  sent the diagnosis after the reader instead of the converter. It now
  reports the converted `N`.

- **rev S (2026-09-30, Task 106):** A `path_template` that resolves to a
  **file which does not exist** falls back to globbing the resolved
  path's **parent directory**, filtered to the requested date, and a
  day directory holding files the template did not match now logs a
  warning naming the directory and the files it skipped.

  **Why.** `path_template` names an exact file for SMAP —
  `{year}.{month}.{day}/SMAP_L3_SM_P_E_{year}{month}{day}_R19240_001.h5`
  — and `_find_files` returned `[]` whenever that exact path was not a
  file, because the glob fallback only ran when the resolved path was a
  *directory*. A day whose only file is `_R19240_002.h5` or `_003.h5`
  therefore produced **no candidate, no warning, and no timesteps**. The
  reader is not wrong about the files it reads; it never sees them.

  **What it cost, measured.** SMAP 2020 built at T=362. Three of the four
  absent days were valid data dropped by this bug (`2020.08.29` `_002`,
  `2020.09.09` and `2020.09.16` both `_003`, each reading cleanly at
  6 262 144/6 262 144 finite values); the fourth (`2020.01.04`) is
  genuinely truncated and recorded in `unreadable_files` per rev R. The
  damage is **3 days, in 2020 only** — every other year is uniformly
  `_001`, and 2019's 33 absent days are genuinely empty directories, not
  variants. A filename survey over every `.img` for 2010–2024 found 0
  unmatched names and 0 duplicate dates, so no completed year is
  affected.

  **The date filter is load-bearing, not defensive.** A naive parent
  glob is a serious bug for NSMC, whose template is
  `{year}/SmC_MERG_Day_{date}_Global.img` with `filename_glob: *.img`:
  the parent is the **whole year directory** holding 363 files, so the
  fallback would return every day of the year for every day requested.
  Candidates are therefore kept only when `_parse_date` on the file
  name — or, where the date lives in the directory name, on the parent
  name — equals the requested date. This reuses the exact resolution
  order the caller already applies, so a file the fallback returns is a
  file the reader would have accepted anyway.

  **The warning is the other half.** A day directory that holds files
  the template did not match is logged by name, with the skipped files
  listed, at the point the day is dropped. This is what makes the
  remaining "missing day" cases separable: `n_timesteps` cannot
  distinguish "the archive lacks this day" from "we failed to find it",
  and a presence-only file-count survey cannot either — it is blind to
  both corruption and a lookup that returned nothing.

  **Scope.** `path_template` semantics only; no on-disk contract,
  schema, or output format changes. 2020 was **kept as built** (user
  decision, 2026-09-30) and is not rebuilt, so the three recoverable
  days stay out of the campaign; the fix is for future runs, where a
  processing-level variant would again otherwise vanish without a trace.

- **rev R (2026-09-30, Task 105a):** A file that **could not be read
  is excluded from `source_file_hashes`** and listed instead in a new
  `unreadable_files` field. This amends rev Q's all-or-nothing rule.

  **Why.** rev Q was written without a corrupt file in mind, and the
  first real one made the rule's cost concrete. SMAP `2020.01.04` is
  truncated at 186 MB of 667 MB — an interrupted download. The reader
  could not extract members from it, so `resolve_scope` correctly
  downgraded the **entire year** to `whole_file` and the run announced
  **241.51 GB, 12 h remaining**. One bad file, 241 GB.

  A file that produced no data **cannot have influenced the output**, so
  listing it in a map that asserts "these files were read" is itself a
  mild overstatement. Naming it as unread is both **faster and more
  honest**, which is the direction the whole rev Q change was aiming.

  **Schema.** `.q4r/source.json` gains `unreadable_files`: a sorted list
  of posix paths, always present (empty when everything read). The
  entries are the *only* record that those files exist; the omission
  from `source_file_hashes` is what makes `hash_scope` true, so the two
  fields must always be written together.

  **Scope.** `resolve_scope` now evaluates only the files that are
  actually hashed, so an unreadable file cannot downgrade the rest. The
  rule that survives is the one that matters: among the files the
  record claims were read, if *any* cannot report its members, the whole
  record is `whole_file`. Mixed strengths are still not representable.

  **Not silent.** A truncated source is a data-quality fact, not a
  performance detail, so the convert already logs a warning per failure
  and now also writes the list. Consumers that compute annual aggregates
  must read `unreadable_files` alongside `n_timesteps`, because
  `n_timesteps` alone cannot distinguish "no data that day" from "file
  never arrived".

  - **rev Q (2026-09-30, Task 105):** Provenance hashes the **members the
  reader actually read** instead of whole files. `source_file_hashes`
  becomes per-member and gains a `hash_scope` discriminator.

  **Why.** Measured on one 2018 SMAP source file: the convert reads
  **37.6 MB of a 674.2 MB file — 5.6%** (two subdatasets, 25.0 MB and
  12.5 MB). The whole-file hash needs 100%. A full year is therefore
  240.19 GB of hashing to prove something about 94% of each file that
  was never opened — measured at **5 562 s (92.7 min)**, 86% of a full
  year's wall time. Restructuring the I/O cannot help (a single-pass
  read-and-hash would save 6%, not 94%); the bytes are read once,
  deliberately. The only lever is to **assert less**, and the readable
  5.6% is the part that can have influenced the store.

  **What a digest now covers.** For each source file, one digest per
  **member**, where a member is a unit the reader consumed:

  - HDF5 (`hdf5_smap`): one member per configured `variable.path`.
  - Formats with no internal structure (ENVI, GeoTIFF, CSV): the whole
    file, under the member key `""`. Identical to today's behaviour.

  The digest is SHA-256 over a **canonical pre-image**, not the raw
  byte stream: the shape, the dtype's byte order and width as text, and
  then the dataset's bytes. Two reasons. First, the SMAP subdatasets are
  **gzip-compressed and chunked** (`layout=2`, `chunks=(1, 3856)`), so
  the on-disk compressed bytes are not a stable unit — `get_raw_data()`
  does not apply, and this h5py does not expose it. Second, the
  decoded array is the better provenance subject: two archives
  compressed differently but holding identical science hash identically.
  Shape and dtype go into the pre-image so a reinterpretation of the
  same bytes cannot collide, and the byte order is pinned explicitly so
  the digest does not depend on the host's endianness.

  **Schema.** `source_file_hashes` maps path → **member key → digest**
  (uniform for both scopes; the `""` key is the whole-file case). The
  value type changes from `str` to `dict[str, str]`. `.q4r/source.json`
  gains **`hash_scope`**, `read_members` or `whole_file`, so a consumer
  can tell which guarantee a store's provenance satisfies.

  **`hash_scope` is all-or-nothing, deliberately.** If *any* file in the
  walk cannot report its members, the whole record falls back to
  `whole_file` — a per-file mixture is not representable, and a record
  that quietly hashed some files weakly while labelling itself
  `read_members` would be worse than either. Falling back loudly is the
  point.

  **Cost.** Measured: decoding and hashing both SMAP subdatasets is
  **0.215 s/file ≈ 78 s for a full year, against 5 562 s** — a **71×**
  reduction, and the provenance share of a full-year convert drops from
  86% of wall time to under 4%.

  **What is given up, stated rather than implied.** A `read_members`
  record no longer detects a change confined to the 94% of each file
  that was never read. That is a real reduction in strength, and it is
  the correct trade only because unread bytes cannot change the output.
  It is not appropriate for a format whose *directory structure* carries
  meaning the reader does not surface as a member, which is why
  `whole_file` remains the default for anything that cannot enumerate
  its members.

  - **rev P (2026-09-30, Task 104):** The `.q4r/source.json`
  `source_file_hashes` step now **reports progress**. The provenance
  record itself is unchanged.

  The defect was found by a convert that *looked* hung. A full-year SMAP
  L3 convert writes all 12 570 data chunks and then sits silent for well
  over half an hour — CPU at 18% of one core, no disk activity —
  indistinguishable from a hang. It is not hung. It is re-reading every
  source file to hash it, and it does that **after** the data is
  written, so there is nothing on screen to say so.

  Measured, SMAP L3 enhanced 9 km on this machine (F: network-backed
  volume, 1 114.5 GB over 1 793 files, mean 636.5 MB):

  | | |
  |---|---|
  | one source file | 674.2 MB |
  | read, cold (never touched) | 15.4 s → 42.7 MB/s |
  | read, warm (just read by the convert) | 8 s / 3.21 GB → 400 MB/s |
  | SHA-256 over 656 MB | ~1.5 s (≈428 MB/s) |
  | 8 files, 1 thread, cold | 117.5 s → 43 MB/s |
  | 8 files, 4 threads, cold | 123.2 s → 42 MB/s |

  Three things follow.

  **SHA-256 is not the cost.** Hashing needs the *whole* file, while an
  HDF5-SMAP convert reads only a few subdatasets, so the file is fetched
  a second time in full. For a full year that is **240.19 GB**, the
  completed 2018 run's own figure.

  **Whether that re-read is cheap depends entirely on cache
  residency**, which is what makes the symptom so confusing. A 5-day
  convert's 3.21 GB is still in cache when the hash runs, so hashing
  costs 8 s and looks free. A full year's 240.19 GB cannot be, and the
  completed 2018 run hashed all 365 files in **5 562 s = 92.7 minutes**
  at 43.2 MB/s, against ~10 minutes of actual data conversion — ~86% of
  the run's wall time, previously reported as nothing.
  The two regimes are the same code.

  **The volume does not scale with concurrency.** 1 thread reads at
  43 MB/s and 4 threads at 42 MB/s. Parallelising this walk was
  implemented, measured, and removed; there is a fixed bandwidth
  ceiling, so a worker-count knob would be a promise the storage
  cannot keep. `TestTheWalkIsNotOversold` pins that measurement so the
  idea is not re-added on intuition.

  A fourth cost is worth separating out, because it is easy to
  misattribute to hashing. At `chunk_hint_pixels: 256` the chunk
  **count** is `1 608 531 / 256 × 2 arrays` = **12 568 files
  regardless of how many days the store covers**, and a 5-day probe
  spent 213 s of its 230 s writing them, against 8 s hashing. A full
  year writes those same 12 568 files just 73× larger, so file-creation
  overhead is a fixed cost the year length does not amortise.

  **The change is one thing: it reports itself.** A line naming the
  file count and bytes before the walk, then progress lines with files
  done, bytes done, elapsed, and **time remaining**. The estimate is
  the point — the operator's question at minute 35 is "wait or kill",
  and a percentage does not answer it while an ETA does. A cache-hit run
  says so instead of staying silent, and `idempotency: "off"` announces
  itself as a guaranteed full re-read.

  **The cadence is dual, and the interval half is not optional.** A
  full year's 365 source files are ~658 MB each, so 64 of them is 42 GB
  — about 16 minutes at this volume's 43 MB/s. A count-only cadence
  prints the start line and then says nothing for 16 minutes, which is
  the failure this rev exists to prevent, just moved earlier in the run.
  Observed directly: a live 2018 full-year run sat silent for 7.8
  minutes of its 95-minute hash with no progress line emitted. The walk
  now reports when **either** 64 files **or** 120 s have elapsed, plus
  unconditionally on the last file.

  **What this does not fix, stated rather than left implied.** The
  240.19 GB re-read is inherent to hashing whole HDF5 files whose data is
  read partially. Removing it means changing what provenance asserts —
  hashing only the subdatasets actually read, or hashing at ingest —
  which changes the `source_file_hashes` contract and is deliberately
  **not** done here. A full-year SMAP convert still takes ~93 minutes;
  it now tells you so, every 64 files or 120 s, with a finish time.

  **What "not fixed here" means, precisely.** Measured on one 2018
  source file, the two subdatasets the convert reads total **37.6 MB of
  a 674.2 MB file — 5.6%**; the whole-file hash needs 100%. So this is
  *not* a double-read inefficiency that a single-pass read-and-hash
  would recover — that would save 6% of the bytes, not 94%. The bytes
  are read once, deliberately, to assert something about the 94% that
  was never used. The only way to spend less is to assert less, and
  every route to that (hash the subdatasets read, fingerprint head+tail,
  or record path/mtime/size only) changes what `source_file_hashes`
  means. `docs/performance-envelope.md` has the cost and the residue of
  each.

- **rev O (2026-09-30):** fixes a filter that silently accepted every
  file (Task 96). **This one contaminated the ISMN reference store.**

  `_passes_filters` rejects a file on variable when *both* sides
  disagree:

  ```python
  return not (
      self._variable_token_filter is not None
      and sensor_id.variable != self._variable_token_filter
      and sensor_id.variable_short_name != self._variable_filter
  )
  ```

  The first clause is an **and**, so a `None` token makes the whole
  expression `not False` — every file passes. And the token is `None`
  for the most ordinary config there is. `_short_name_to_token`
  inverts `VARIABLE_CODES` (`{"sm": "soil_moisture", ...}`), so it maps
  the **long** form to a token and returns `None` for the **token**
  form. A config written `"variable": "sm"` — which is what the
  campaign preset does — therefore had **no variable filter at all**.

  **Measured consequence.** The archive is 34 823 `.stm` files:

  | variable | files | share |
  |---|---:|---:|
  | `sm` (soil moisture) | 17 568 | 50.4% |
  | `ts` (soil temperature) | 13 459 | 38.6% |
  | `ta` (air temperature) | 1 528 | 4.4% |
  | `p` (precipitation) | 939 | 2.7% |
  | `sd` (snow depth) | 626 | 1.8% |
  | `sweq`, `tsf`, `su` | 692 | 2.0% |
  | unparseable filename | 703 | — |

  Only **8 089** of the 17 568 `sm` files are inside the configured
  0–0.2 m band. The store reported **15 668** sensors, so **7 579 of
  them (48.4%) were not soil moisture** — they were soil temperature
  (°C, which is exactly the −40…70 range that surfaced as
  "out-of-range"), air temperature, precipitation (mm), snow depth
  (mm) and SWE, all of which pass the 0–0.2 m depth filter because
  their nominal depth is shallow too.

  Two changes:

  - `_short_name_to_token` accepts **either** form: a value in
    `VARIABLE_CODES` maps to its token (unchanged), and a key in
    `VARIABLE_CODES` maps to **itself**. `"sm"` now resolves to `"sm"`.
  - **A filter that cannot be resolved is no longer silently "no
    filter".** It logs a warning naming the known variables. The
    general rule this restores: *a filter that quietly means "accept
    everything" is a defect*, because the reader looks like it is
    filtering and is not.

  The test fixtures could never have caught this: every one uses an
  `sm` filename, so "filtered" and "unfiltered" give the same answer.
  A filter is only tested by a file it must **reject**.

  **VARIABLE_CODES is also incomplete against the archive** — it lists
  `swe` and `ssm`, but the files use `sweq`, `tsf` and `su`. Left as a
  filed follow-up (Task 97) rather than silently widened here, because
  the vendored schema is someone else's contract.

- **rev T (2026-10-02):** adds the **`archive` reader** — a dataset
  source that reads a [`SPEC-archive.md`](SPEC-archive.md) slice instead
  of raw ENVI / GeoTIFF files — plus an archive provenance link in
  `.q4r/source.json`. This is the **consumer** end of the new `archive`
  module added to the capability map in `specs/SPEC.md` v4.

  **Why.** Once the raw data is archived and `F:` is deleted, `convert`
  has no input. The archive is values-faithful (native grids, original
  dtypes, sentinel preserved, flags unscaled), so it can serve as a
  source — but only if `convert` can read it. Per
  `docs/intent/next-qa4raster-archive.md`, the archive is **not**
  reversible, so this reader is the *only* way to rebuild a QA store
  once the raw is gone. That makes it load-bearing rather than
  convenient.

  **What it does.** `reader: "archive"` with a required
  `reader_options.archive_path`. It hands the archive's arrays, with the
  archive's `fill_value`, into the **existing** normalization path
  unchanged. The sentinel→NaN mapping, the regrid, and the FY-3
  compositing all still happen **here**, in `convert`, exactly as for
  `envi_bsq` and `geotiff_strip`. The archive never makes a decision.

  **The dependency is by format, not by code.** The reader must not
  import `next_qa4raster_archive`. The arrow in `specs/SPEC.md` v4 is
  `archive-reader` → `archive` **schema only**; an import would invert
  it and would need an ADR (AGENTS.md § Never: "Import from one module
  across its dependency boundary").

  **Parity is the acceptance test.** Converting a slice with
  `reader: "archive"` and with the raw reader on the same config must
  produce **bit-identical** stores, pinned by
  `tools/convert/tests/test_archive_reader_parity.py`. Without it,
  "values-faithful" is an assertion rather than a measurement.

  **Ask first — satisfied.** Adding a format reader is already an
  Ask-first item (§ Ask first); this one is additionally the consumer
  end of a new module, so it carried its own ADR. **ADR-0045 was
  accepted by the user on 2026-10-02** and the gate is discharged.
  Contract: § The `archive` reader (rev T).

  **No effect on existing behaviour.** `convert` from raw files is
  untouched. No on-disk contract changed. `rust-core` and `align` gain
  no path to the archive.

- **rev V (2026-10-06):** makes the archive path actually usable. Two
  conformance gaps, both filed as **Task 137** and found while planning the
  NSMC paper figures ([`docs/intent/nsmc-paper-figures.md`](../docs/intent/nsmc-paper-figures.md)).

  **1. `grid` returned mismatched sequences.** `_build_grid_info` built
  `gpis` over the full 6 480 000-point cross product but `lons`/`lats` over
  one axis each (3 600 / 1 800), so `select_gpis`' `zip(strict=True)` raised
  on every real slice. The accepted fix is **not** to expand `lons`/`lats`:
  conversion selects a bbox subset, and materialising the globe to then
  discard it is the cost `coordinates()` exists to avoid. Grid selection is
  therefore restated as **by description** — a reader must offer
  `select(bbox)` deriving index ranges arithmetically from its grid
  description, and **conversion must not depend on `grid`**. `coordinates()`
  becomes load-bearing rather than incidental. `select_gpis` becomes a thin
  adapter; readers whose grid *is* their point list (ISMN) fall back to
  enumeration and are unaffected. Ask-first, discharged by the user on
  2026-10-06. ADR-0049.

  **2. The archive had no regrid path**, and rev T's sentence claiming the
  regrid happens "exactly as [it does] for `envi_bsq` and `geotiff_strip`"
  was **wrong about `envi_bsq`** — `regrid_target_grid` is a
  `geo_raster_file` option and no other reader has it. Rev V corrects that
  sentence and requires the archive reader to regrid via the existing
  `grids.regrid.bilinear_regrid`, not a second implementation.

  **3. Archive coordinates were half a pixel off** (found while implementing
  #2, because the parity requirement makes it blocking). `coordinates`
  returned `lat0 + i * dlat`; with `nlat=1800, lat0=90.0, dlat=-0.1` that
  runs 90.0 → −89.9, i.e. the north pole in and the south pole out, which no
  global grid can do. `lat0` is the grid's **edge**, so a row's centre is
  `lat0 + (i + 0.5) * dlat` — 89.95 → −89.95, symmetric. `geo_raster_file`
  already used centres (`lat_origin - (rows + 0.5) * dy`) from the same
  `presets/convert/nsmc_2017.json` grid block, so the archive and raw paths
  were placing identical data **half a source pixel (~5.5 km) apart** in both
  axes. `coordinates` and `select`'s index range are corrected to centres;
  `GridInfo` now rejects unequal-length sequences at construction, which is
  the guard that would have caught #1 at the point of the mistake.

  **Why it was invisible.** The parity test reads `reader.coordinates()`,
  which was always correct, so the only test exercising the archive reader
  never touched the broken surface. Rev V adds the obligation that the
  archive reach the same `(T, 1608531)` destination, making parity prove the
  regrid agrees cell-for-cell, plus a test that drives `convert`'s real entry
  point through `select`.

  **No effect on existing behaviour.** `convert` from raw files is unchanged
  — `select` is additive and every current reader keeps its behaviour through
  the enumeration fallback. No on-disk contract changed.

## Open Questions

None at this revision. Both questions raised by rev I were closed before
implementation: the ISMN depth columns are `depth_from` / `depth_to`
(§ Resolved Decisions #12), and the `merge` config envelope is fixed
(§ Resolved Decisions #11). Future forks (different time
representations, full-dataset bbox, eager hashing) are v2+
considerations and should be proposed as new decisions, not
silently changed in place.

Rev V adds one deferred question, deliberately not resolved here: whether
`select` should support a bbox that spans the antimeridian, and whether a
future non-regular source grid needs the same treatment. Neither blocks
Task 137; both are v2+ by the same rule.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-align.md` — consumes the per-dataset zarr shape and
  the sidecar hint.
- `specs/SPEC-analysis-reader.md` — may also read convert outputs
  directly for ad-hoc inspection.
- `specs/SPEC-ref-tests.md` — uses convert-produced zarr as the
  starting point of the equivalence check.
- `specs/SPEC-archive.md` — the **provider** of the `archive` reader's
  input (rev T). The arrow runs *into* this module: `convert` reads
  `archive`'s published schema. It is schema-only, never a code
  import, and `SPEC-archive.md` owns that schema.

If the input zarr shape or the sidecar hint format changes, every
downstream spec must be re-reviewed.
