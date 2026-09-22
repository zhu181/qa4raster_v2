# CLI usage

> User-facing reference for the two CLI entry points in
> `next_qa4raster`: `python -m next_qa4raster_convert convert` (per-dataset
> zarr converter) and `python -m next_qa4raster validate` (full
> validation pipeline).
>
> For the Quick start / Install / Commands overview, see
> [`README.md`](../README.md). This document is the detailed
> reference for each subcommand: argument grammar, config schema,
> exit codes, output, and edge cases.

## Overview

`next_qa4raster` ships with two CLI commands that implement the
three-layer pipeline described in
[`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md):

```
   [SMAP HDF5 / NSMC / ISMN / etc.]
                │
                ▼
   python -m next_qa4raster_convert convert   (Layer 1: convert)
   reads raw formats, writes per-dataset zarr
                │
                ▼
        [per-dataset zarr]
                │
                ▼
   python -m next_qa4raster validate          (Layer 3: validate)
   runs align + Rust metric kernel, writes result zarr
```

You run `convert` first to ingest raw data into zarr; then run
`validate` to compute metrics against the converted zarr.

The `align` step (Layer 2 of the architecture) is invoked
transparently by `validate`; there is no standalone `align` CLI.
Likewise, there is no separate `analyze` CLI — post-run analysis is
done from Python via `next_qa4raster.ResultReader` (or directly with
`xarray.open_zarr`).

The two commands live in two different Python packages:

- **`next_qa4raster_convert`** — under `tools/convert/`. Installed
  via `pip install -e tools/convert`. Not part of the runtime
  library; this is the one-off dataset-ingest tool.
- **`next_qa4raster`** — the runtime package, installed via
  `pip install -e .` from the repo root.

---

## `python -m next_qa4raster_convert convert` — per-dataset zarr converter

> **Note on the entry-point name.** The convert tool is invoked via
> `python -m next_qa4raster_convert convert ...`, not via a
> `next-qa4raster-convert` script. It is its own sub-package
> (`tools/convert/`) and the single subcommand is literally `convert`.

### Synopsis

```bash
python -m next_qa4raster_convert convert \
    --config <path-to-config.json> \
    [--output <zarr-path>] \
    [--dry-run]
```

Arguments (see
[`tools/convert/src/next_qa4raster_convert/cli.py`](../tools/convert/src/next_qa4raster_convert/cli.py)
and [`specs/SPEC-convert.md`](../specs/SPEC-convert.md) § Commands):

- `--config <path>` (required): path to a convert JSON config.
- `--output <zarr-path>` (optional): override the `output` field from
  the config. Must not already exist (the convert refuses to
  overwrite).
- `--dry-run` (optional): parse + report, no I/O. Prints the
  resolved reader, variable, bbox, time range, and target output
  path; exits 0.
- `--version`: prints `next_qa4raster_convert <version>` and exits.
- `--help`: argparse help.

### What it does

Reads a JSON config describing a single dataset, reads the raw
format via the named reader (SMAP HDF5 / NSMC / ISMN / NetCDF / CSV
/ `synthetic` / etc., depending on which readers are vendored), and
writes a per-dataset zarr **v3** store on disk. The output zarr has
each dataset's native time axis and is a self-contained, reusable
asset — once a SMAP × ISMN pair has been converted, running many
different validation sweeps against the converted zarr is cheap.

See [`specs/SPEC-convert.md`](../specs/SPEC-convert.md) § "On-Disk
Layout of the Output Zarr" for the exact array names and chunking.

### Config schema

The config JSON has the following shape (see
[`tools/convert/examples/synthetic.json`](../tools/convert/examples/synthetic.json)
for the working example). The authoritative reference is
[`specs/SPEC-convert.md`](../specs/SPEC-convert.md) § "JSON Config
Schema"; the parser is
[`tools/convert/src/next_qa4raster_convert/config.py`](../tools/convert/src/next_qa4raster_convert/config.py).

```json
{
  "dataset": {
    "short_name": "synthetic_demo",
    "reader": "synthetic",
    "storage_path": "synthetic://ignore",
    "variable": { "short_name": "soil_moisture" },
    "bbox": [-90.0, -180.0, 90.0, 180.0]
  },
  "time_range": ["2020-01-01", "2020-01-10"],
  "chunk_hint_pixels": 256,
  "idempotency": "mtime",
  "output": "F:/DATA/zarr/synthetic_demo.zarr"
}
```

Field-by-field (top level):

- **`dataset`** (object, required):
  - **`short_name`** (str, required): human-readable label for the
    dataset. Used as the dataset key in result zarrs and recorded
    verbatim in the convert output's `.q4r/source.json`.
  - **`reader`** (str, required): which reader plugin to use.
    Currently vendored: `synthetic` (deterministic sinusoid, no
    I/O) and `csv_stations` (long-format CSV with
    `gpi,time,<variable>` columns). Other formats are documented
    gaps — see "Reader plugins" below.
  - **`storage_path`** (str, required): input data path. For
    `synthetic`, use `synthetic://ignore` (ignored). For
    `csv_stations`, this is the directory containing the CSV file.
    For real formats (when vendored), this is the on-disk path to
    the raw files.
  - **`variable`** (object, required) — in v1 this is a nested
    object with a `short_name` field, e.g.
    `{"short_name": "soil_moisture"}`. A bare string is not
    accepted by the current parser.
  - **`bbox`** (4-element list of floats, required):
    `[south, west, north, east]` in degrees. Must satisfy
    `south <= north` and `west <= east`; inverted bboxes are
    rejected with a `ConvertError`.
- **`time_range`** (2-element list of ISO dates, required):
  `[start, end]` inclusive. Times outside this range are dropped.
  ISO-8601 dates (`YYYY-MM-DD`) and datetimes (`YYYY-MM-DDTHH:MM:SS`
  or with space separator, and a trailing `Z`) are all accepted.
  Inverted ranges (`start > end`) are rejected.
- **`chunk_hint_pixels`** (int, optional): zarr chunk-size hint for
  the pixel dimension of the data array. Defaults to `256`. Must be
  positive.
- **`idempotency`** (str, optional): `"mtime"` (default) or
  `"off"`. With `"mtime"`, the convert re-runs only if the input's
  mtime has changed (skips rebuild when source files are older than
  the output zarr's timestamp); with `"off"`, idempotency checking
  is disabled.
- **`output`** (str, required): destination zarr path. The convert
  creates the directory if it doesn't exist; if the path already
  exists, the convert refuses to overwrite (the script's CLI also
  refuses, by the same rule). Use `rm -rf` (or equivalent) on the
  target before re-running.

### Example invocations

```bash
# Convert a synthetic dataset (smoke test — no real I/O).
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/synthetic.json

# Override the output path (the config's `output` is replaced).
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/synthetic.json \
    --output F:/DATA/zarr/my_synthetic.zarr

# Dry-run: parse + report what would be written, no I/O.
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/synthetic.json \
    --dry-run

# Help / version.
python -m next_qa4raster_convert --help
python -m next_qa4raster_convert --version
python -m next_qa4raster_convert convert --help
```

### Exit codes

- `0` — success (output zarr written, idempotent skip, or dry-run
  parse-only).
- `1` — I/O / convert failure (reader raised, write failed,
  pre-existing output path, etc.).
- `2` — config error: malformed JSON, missing required field,
  invalid reader name, invalid `bbox`, inverted `time_range`,
  invalid `idempotency`, etc.

### Output layout

A zarr **v3** group at the path from `--output` (or the config's
`output` field). The expected on-disk layout is documented in
[`specs/SPEC-convert.md`](../specs/SPEC-convert.md) § "On-Disk
Layout of the Output Zarr":

```
<output>.zarr/
├── time                          # 1-D int64, ns since Unix epoch
├── lat                           # 1-D float64
├── lon                           # 1-D float64
├── gpi                           # 1-D int64
├── soil_moisture                 # 2-D float64, shape (T, N); NaN for missing
├── soil_moisture_flag            # 2-D uint8, same shape (optional)
├── zarr.json                     # standard zarr v3 group metadata
└── .q4r/
    ├── chunk_hint.json
    └── source.json
```

The `.q4r/source.json` sidecar records the convert config (provenance).
The `.q4r/chunk_hint.json` sidecar records the pixel-chunk hint used
at convert time (`rust-core` reads this at streaming time to pick
its chunk size).

### Reader plugins

Vendored in `tools/convert/src/next_qa4raster_convert/readers/`
(see `registry.py`):

- **`synthetic`** — deterministic sinusoid, no I/O. Use this for
  smoke tests and small experiments.
- **`csv_stations`** — long-format CSV with columns
  `gpi,time,<variable>`. Use this for small CSV-based datasets.

Not vendored (documented gaps; per
[`docs/intent/deprecate-neo_qa4raster.md`](intent/deprecate-neo_qa4raster.md)
§ Success criteria 5):

- `ismn_header` (ISMN network header format)
- `gridded_nc_ortho` (orthogonal gridded netCDF)
- `geo_raster_file` (GeoTIFF / generic raster)

`convert` raises a friendly `ReaderError` when a non-vendored reader
is requested, listing the vendored subset and pointing at the
deprecation intent doc. The reader registry is intentionally
minimal: no decorator API, no plugin discovery — adding a new
vendored reader is a one-line edit to `READER_REGISTRY` plus a
sibling import in `registry.py`.

---

## `python -m next_qa4raster validate` — full validation pipeline

### Synopsis

```bash
python -m next_qa4raster validate <config> \
    --output <zarr-path> \
    [--dataset-cache <dir>] \
    [--overwrite] \
    [--dry-run] \
    [--log-level {DEBUG,INFO,WARNING,ERROR,CRITICAL}]
```

Arguments (see
[`src/next_qa4raster/__main__.py`](../src/next_qa4raster/__main__.py)
and [`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md)
§ Public Python Surface):

- `<config>` (positional, required): path to a JSON validation
  config. Accepts the new canonical schema or the legacy
  `neo_qa4raster` `validation_run`-envelope shape (auto-translated
  with `DeprecationWarning`s — see "Legacy configs" below).
- `--output <path>` / `-o <path>` (required): destination zarr path
  for the result zarr. Must not already exist on disk — the kernel
  will not overwrite. To re-run, pass a new path or delete the
  existing one (then optionally also pass `--overwrite` to force a
  fresh `align` step; see below).
- `--dataset-cache <dir>` (optional): per-dataset zarr cache
  directory (the dir where `next_qa4raster_convert` wrote its
  outputs). Defaults to `<output.parent>/datasets`. The cache is
  auto-`mkdir`-ed.
- `--overwrite` (optional flag): re-run `align` even if the
  pair-aligned zarrs already exist. Useful when the underlying
  converted zarr has been replaced or `align`'s parameters changed.
  The **output** zarr itself is never overwritten by this flag;
  pass a new path or delete the existing one to replace it.
- `--dry-run` (optional flag): parse + plan, no compute. Returns 0
  if the config parses and the input paths exist; returns 3 if any
  input zarr is missing; returns 2 if the config itself is invalid.
  No output is written.
- `--log-level <LEVEL>` (optional, default `INFO`): Python logging
  level. One of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.

### What it does

Reads a JSON config describing a reference dataset + one or more
comparison datasets + a metric set + optional bootstrap config. The
validate pipeline:

1. Parses the config (new schema or legacy `neo_qa4raster` v1 shape
   via the deprecation adapter).
2. Resolves the per-dataset zarr paths via `dataset-cache` (or the
   default `<output.parent>/datasets`).
3. Runs `align` (Layer 2 of the architecture — see
   [`specs/SPEC-align.md`](../specs/SPEC-align.md)) to produce
   pair-aligned zarrs.
4. Runs the Rust kernel (`crates/rust-core/`) to compute the metric
   values.
5. Writes a result zarr consumable by the Python analysis reader
   (Layer 3 of the architecture).

### Config schema (new canonical shape)

See
[`examples/minimal_pairwise.json`](../examples/minimal_pairwise.json)
for the smallest working example, and
[`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md)
§ "JSON Config Schema (new design)" for the full schema. Briefly:

```json
{
  "version": 1,
  "reference": {
    "short_name": "smap_spl3smpe",
    "dataset_zarr": "F:/DATA/zarr/smap_spl3smpe.zarr",
    "variable": "soil_moisture"
  },
  "comparisons": [
    {
      "short_name": "ismn_header",
      "dataset_zarr": "F:/DATA/zarr/ismn_header.zarr",
      "variable": "soil_moisture",
      "window_hours": 12.0
    }
  ],
  "metrics": {
    "scope": "pairwise",
    "pairwise": ["pearson_r", "spearman_r", "rmsd"],
    "tcol": false,
    "stability": false,
    "bootstrap": {
      "n_resamples": 1000,
      "method": "percentile"
    }
  },
  "time_range": ["2017-01-01", "2021-12-31"],
  "bbox": {"south": 33.0, "west": 110.0, "north": 38.0, "east": 115.0},
  "output": "F:/DATA/runs/2025_smap_vs_ismn.zarr"
}
```

Field-by-field:

- **`version`** (int, required): `1`.
- **`reference`** (object, required): the reference dataset.
  - **`short_name`** (str): the label; used as the dataset key in
    the result zarr.
  - **`dataset_zarr`** (str): path to the per-dataset zarr produced
    by `next_qa4raster_convert`. Resolved against
    `--dataset-cache` if relative.
  - **`variable`** (str): which variable inside the per-dataset zarr
    to read. Almost always `"soil_moisture"`.
- **`comparisons`** (list of objects, required): one or more
  comparison datasets. Each has the same fields as `reference`, plus
  optional:
  - **`window_hours`** (float): temporal matching window in hours;
    defaults to 12 h. Different comparisons can use different
    windows.
  - **`time_range`** (ISO dates, optional per-comparison): subset of
    the top-level `time_range`.
  - **`bbox`** (object, optional per-comparison): subset of the
    top-level `bbox`.
- **`metrics`** (object, required):
  - **`scope`** (str): one of `"pairwise"`, `"tcol"`, `"all"`.
    Determines which metric families to compute.
  - **`pairwise`** (list of str): pairwise metric names within
    `scope: "pairwise"`. See [`specs/SCHEMA.md`](../specs/SCHEMA.md)
    for the full inventory (e.g. `pearson_r`, `spearman_r`,
    `kendall_tau`, `bias`, `rmsd`, `ubrmsd`).
  - **`tcol`** (bool): include the temporal-collocation metric
    family. Required when a `bootstrap` block is present (the
    schema validator enforces this — see
    [`ADR-0013`](../docs/decisions/0013-bootstrap-ci-tuple-shape.md)).
  - **`stability`** (bool): include the temporal-stability metric
    family.
  - **`bootstrap`** (object, optional): confidence-interval config
    for tcol metrics. Pairwise metrics do not get CIs.
    - **`method`**: `"percentile"` (default), `"basic"`, or
      `"bca"`. BCa is the most expensive (bias-corrected and
      accelerated).
    - **`n_resamples`**: int, default `1000`.
    - **`seed`**: optional int; defaults to a fixed value per
      ADR-0017 (`0xC0FFEE`).
    Omit for no bootstrap CIs.
- **`time_range`** (2-element list of ISO dates, optional):
  `[start, end]` inclusive; applied to all comparisons.
- **`bbox`** (object, optional): `{south, west, north, east}` in
  degrees; applied to all comparisons.
- **`output`** (str, required in the config file too — but the CLI's
  `--output` flag is also accepted and overrides this): path to the
  result zarr.

> **Note on `scope`.** Some examples in this repo use a `set` field
> for the metric list, and the `scope` values include `"stability"`.
> The current implementation accepts `scope: "pairwise" | "tcol" |
> "all"`; check your installed version's `_build_parser` /
> `ConfigDict` for the exact enum before relying on a particular
> string.

### Example invocations

```bash
# Smallest valid config: one reference, one comparison, three
# pairwise metrics, no time / bbox filter.
python -m next_qa4raster validate examples/minimal_pairwise.json \
    --output F:/DATA/runs/minimal_pairwise.zarr

# Full canonical example with bootstrap CIs (must also enable
# `tcol: true` — bootstrap requires tcol or stability).
python -m next_qa4raster validate examples/smap_vs_ismn_full.json \
    --output F:/DATA/runs/2025_smap_vs_ismn.zarr

# Multi-comparison: 4 comparisons with mixed window_hours.
python -m next_qa4raster validate examples/multi_comparison.json \
    --output F:/DATA/runs/multi_comparison.zarr

# Most expensive path: tcol + stability + BCa bootstrap.
python -m next_qa4raster validate examples/tcol_with_bca_bootstrap.json \
    --output F:/DATA/runs/tcol_bca.zarr

# Legacy neo_qa4raster config (auto-translated, emits one
# DeprecationWarning per legacy field — see "Legacy configs" below).
python -m next_qa4raster validate examples/legacy_neo_qa4raster.json \
    --output F:/DATA/runs/legacy_run.zarr

# Dry-run: parse + verify input paths exist, no compute.
python -m next_qa4raster validate examples/minimal_pairwise.json \
    --output F:/DATA/runs/minimal_pairwise.zarr --dry-run

# Force a fresh align step even if pair-aligned zarrs exist.
python -m next_qa4raster validate examples/minimal_pairwise.json \
    --output F:/DATA/runs/minimal_pairwise.zarr --overwrite

# Custom dataset cache directory.
python -m next_qa4raster validate examples/minimal_pairwise.json \
    --output F:/DATA/runs/minimal_pairwise.zarr \
    --dataset-cache F:/DataStore/zarr

# Verbose logging.
python -m next_qa4raster validate examples/minimal_pairwise.json \
    --output F:/DATA/runs/minimal_pairwise.zarr --log-level DEBUG
```

### Output

A result zarr at the path passed to `--output`. On a successful run,
the CLI prints a one-line summary to stdout:

```
Run {run_id} complete: {ok_pixels}/{n_pixels} ok, {error_pixels} errors, {duration_seconds:.1f}s
Output: {output_zarr}
```

The result zarr contains the metric arrays plus `.q4r/` metadata
(`run.json`, `config.json` — the resolved new-schema config that was
actually used, after deprecation-adapter translation).

### Reading the result zarr

Use the analysis reader's Python API:

```python
import next_qa4raster

reader = next_qa4raster.ResultReader("F:/DATA/runs/minimal_pairwise.zarr")
print(reader.metric_names)
print(reader.as_xarray("pearson_r"))
```

Or interactively in a notebook:

```python
import xarray as xr
ds = xr.open_zarr("F:/DATA/runs/minimal_pairwise.zarr")
ds["pearson_r"].plot()
```

### Exit codes

Per
[`src/next_qa4raster/__main__.py`](../src/next_qa4raster/__main__.py)
and
[`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md):

- `0` (`EXIT_OK`) — success.
- `1` (`EXIT_INTERNAL_ERROR`) — unexpected internal error. The CLI
  logs the traceback and prints `Internal error: <repr>` to
  stderr. Treat this as a bug; please file an issue.
- `2` (`EXIT_CONFIG_ERROR`) — config parse / validation failure
  (`next_qa4raster.errors.ConfigError`).
- `3` (`EXIT_PIPELINE_ERROR`) — pipeline failure
  (`next_qa4raster.errors.PipelineError`): missing input zarr,
  read error from the Rust kernel, etc. If a partial output was
  written, the error message includes the `Partial output: ...`
  path.
- `130` (`EXIT_INTERRUPTED`) — `KeyboardInterrupt`; mirrors the
  conventional shell exit code for SIGINT.

Anything else is treated as an internal error and exits `1` so CI
/ shell scripts can distinguish documented failures from
unexpected ones.

### Legacy configs (`neo_qa4raster` v1)

`next_qa4raster` v1 accepts legacy `neo_qa4raster` v1 config formats
with one `DeprecationWarning` per legacy field (per
[`ADR-0020`](../docs/decisions/0020-deprecation-warnings-one-per-field.md)
and
[`ADR-0026`](../docs/decisions/0026-legacy-deprecation-warnings-no-hard-errors.md)).
The deprecation adapter translates legacy fields to the new schema
before validation. This lets you run old configs without rewriting
them, but the warnings tell you which fields to migrate.

The legacy-shape example is
[`examples/legacy_neo_qa4raster.json`](../examples/legacy_neo_qa4raster.json).
Run it with `python -m next_qa4raster validate
examples/legacy_neo_qa4raster.json --output F:/DATA/runs/legacy.zarr`
and you'll see one `DeprecationWarning` per legacy field.

Per
[`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md) §
"v1 backwards-compatibility with `neo_qa4raster` config", the legacy
field mapping is:

| Legacy field (in `neo_qa4raster`) | New field |
|---|---|
| `validation_run.interval_from` / `interval_to` | `time_range[0]` / `time_range[1]` |
| `validation_run.dataset_configurations[].dataset.short_name` | (per-dataset) |
| `validation_run.dataset_configurations[].dataset.reader` | (no equivalent; `convert` owns readers) |
| `validation_run.dataset_configurations[].dataset.storage_path` | (no equivalent; `dataset_zarr` instead) |
| `validation_run.tcol` (bool) | `metrics.tcol` (bool) |
| `validation_run.bootstrap_tcol_cis` (bool) | `metrics.bootstrap` (null if not requested) |
| `validation_run.temporal_matching` (hours) | per-comparison `window_hours` |
| `bbox` as `min_lat, min_lon, max_lat, max_lon` (4 floats) | `bbox` as object `{south, west, north, east}` |
| `output_root` + `run_id` | `output` (single path) |

> **Important:** the legacy config references raw HDF5 / CSV
> storage paths under `F:/DATA/raw/`. The deprecation adapter **does
> not invoke `convert`** — it expects you to have already converted
> those to zarr, and the `reader` / `storage_path` legacy fields
> are ignored (they emit a warning, then are dropped from the
> new-shape payload). Convert each dataset with
> `python -m next_qa4raster_convert convert` first, then point the
> deprecation adapter at the resulting zarr paths via a config edit
> (the simplest path: copy the deprecation-warned shape, hand-edit
> the zarr paths to the convert output, save).

The legacy-config compatibility is implemented entirely in this
repo (per
[`ADR-0026`](../docs/decisions/0026-legacy-deprecation-warnings-no-hard-errors.md));
the deprecated `neo_qa4raster` sibling is **not** consulted at
runtime or test time. v2 removes the deprecation adapter.

---

## See also

- [`README.md`](../README.md) — Quick start, install, commands,
  architecture overview.
- [`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md) —
  project intent (the three-layer pipeline).
- [`docs/intent/deprecate-neo_qa4raster.md`](intent/deprecate-neo_qa4raster.md) —
  the deprecation cleanup workstream that produced the v1 reader
  registry.
- [`specs/SPEC-convert.md`](../specs/SPEC-convert.md) — convert CLI
  specification (full schema, on-disk layout, sidecars).
- [`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md) —
  validate CLI specification (full schema, exit codes, error
  handling, legacy-config adapter).
- [`specs/SPEC-align.md`](../specs/SPEC-align.md) — the `align`
  step that `validate` invokes transparently.
- [`specs/SCHEMA.md`](../specs/SCHEMA.md) — authoritative metric
  inventory.
- [`examples/README.md`](../examples/README.md) — example configs
  for `validate`.
- [`tools/convert/examples/synthetic.json`](../tools/convert/examples/synthetic.json) —
  the example config for `convert`.
- [`docs/handoff/phase-6b-deprecation-cleanup.md`](handoff/phase-6b-deprecation-cleanup.md) —
  the close-out handoff for the deprecation cleanup.
