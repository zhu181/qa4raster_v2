# Examples

Example JSON configs for `python -m next_qa4raster validate`. Each
file targets one of the documented config features from
[`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md)
§ "JSON Config Schema (new design)" and § "v1 backwards-
compatibility with `neo_qa4raster` config".

> **Note:** every config here uses the new canonical schema
> except `legacy_neo_qa4raster.json`, which is the
> `neo_qa4raster` legacy shape and exercises the deprecation
> adapter (it loads with one `DeprecationWarning` per legacy
> field — see
> [ADR-0020](../docs/decisions/0020-deprecation-warnings-one-per-field.md)).
>
> The convert CLI has its own example at
> [`tools/convert/examples/synthetic.json`](../tools/convert/examples/synthetic.json).
> These examples are the *analysis* / validate side.

## How to use an example

Every example references real `next_qa4raster_convert`-produced
zarr paths under `F:/DATA/zarr/`. To run one, you must have
the converted datasets in those paths first (use the convert
CLI: `python -m next_qa4raster_convert convert --config
<convert-config> --output <path>`).

```bash
# 1. Pick an example. Edit the paths to match your data.
cp examples/minimal_pairwise.json ./my_config.json

# 2. Validate it. The CLI parses + validates; it does NOT run.
python -m next_qa4raster validate --help         # check exit codes
python -c "from next_qa4raster.config import parse_config; \
           print(parse_config('./my_config.json'))"

# 3. Run the validation.
python -m next_qa4raster validate ./my_config.json
```

## Files

### `minimal_pairwise.json`

The smallest valid config: one reference, one comparison,
three pairwise metrics, no time / bbox filter. Use this as a
template if you are new to the schema.

- Exercises: `reference`, `comparisons[]`, `metrics.pairwise`.
- No bootstrap (pairwise metrics don't get CIs — only tcol /
  stability do).

### `smap_vs_ismn_full.json`

The full canonical new-schema example. Two comparisons
(`ismn_header` + `nsmc_fy3d`) with different `window_hours`,
time range, bbox, and a percentile bootstrap.

- Exercises: `time_range`, `bbox`, `metrics.bootstrap`
  (paired with `metrics.tcol: true` so the
  "bootstrap requires tcol or stability" validator rule is
  satisfied — see
  [`ADR-0013`](../docs/decisions/0013-bootstrap-ci-tuple-shape.md)
  and `src/next_qa4raster/config/schema.py`'s
  `_check_bootstrap_requires_tcol_or_stability`).
- Mirrors the example in the spec, adjusted for the
  bootstrap-with-tcol pairing.

### `tcol_with_bca_bootstrap.json`

The configuration for a full tcol + stability + BCa bootstrap
run. Exercises the most expensive path through the kernel.

- Exercises: `metrics.scope: "all"`, `metrics.tcol: true`,
  `metrics.stability: true`, `metrics.bootstrap.method:
  "bca"` (the bias-corrected-and-accelerated bootstrap; the
  most expensive of the three documented methods — see
  `SPEC-rust-core.md` Resolved Decisions #6 and
  [`ADR-0013`](../docs/decisions/0013-bootstrap-ci-tuple-shape.md)).
- Output zarr will include `_ci` arrays on every tcol metric
  (shape `(n_pixels, 3, 2)`); stability CIs are not emitted in
  v1.

### `multi_comparison.json`

One reference, four comparisons, two different `window_hours`
(12 h for the two ISMN stations, 24 h for the two FY3
missions). Demonstrates per-comparison `window_hours`
override of the 12 h default.

- Exercises: `comparisons[]` of length > 1; mixed
  `window_hours`; six pairwise metrics including rank-based
  ones (`spearman_r`, `kendall_tau`).

### `legacy_neo_qa4raster.json`

A `neo_qa4raster` v1 config in the deprecated
`validation_run`-envelope shape. **Loading this config emits
one `DeprecationWarning` per legacy field** — see
[`ADR-0020`](../docs/decisions/0020-deprecation-warnings-one-per-field.md)
and
[`ADR-0026`](../docs/decisions/0026-legacy-deprecation-warnings-no-hard-errors.md).
The deprecation adapter translates it into the new schema on
load (handled by
`src/next_qa4raster/config/deprecations.py:adapt_legacy_to_new`).

Use this example to:

- See what every legacy field translates to in the new
  schema.
- Validate that a v2 removal of the adapter won't break
  existing workflows (deprecation timeline: v1 ships with the
  adapter; v2 removes it).

> **Important:** the legacy config references raw HDF5 / CSV
> storage paths under `F:/DATA/raw/`. The deprecation adapter
> **does not invoke `convert`** — it expects you to have
> already converted those to zarr, and the `reader` /
> `storage_path` legacy fields are ignored (they emit a
> warning, then are dropped from the new-shape payload).
> Convert each dataset with the `next_qa4raster_convert`
> tool first, then point the deprecation adapter at the
> resulting zarr paths via a config edit (the simplest path:
> copy the deprecation-warned shape, hand-edit the zarr paths
> to the convert output, save).

## Cross-references

- [`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md)
  § "JSON Config Schema (new design)" — the canonical schema
  reference.
- [`src/next_qa4raster/config/schema.py`](../src/next_qa4raster/config/schema.py)
  — the pydantic v2 models with `extra="forbid"` (see
  [`ADR-0025`](../docs/decisions/0025-extra-forbid-on-pydantic-config.md)).
- [`src/next_qa4raster/config/load.py`](../src/next_qa4raster/config/load.py)
  — the single `parse_config(Path | dict)` entry point.
- [`tools/convert/examples/synthetic.json`](../tools/convert/examples/synthetic.json)
  — the convert-side example (different schema, different
  CLI).