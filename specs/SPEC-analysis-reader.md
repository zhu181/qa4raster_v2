# Spec: analysis-reader

> Module id: `analysis-reader`
> Build order position: 6 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-rust-core.md`, `specs/SPEC-pyo3-bindings.md`,
> `specs/SPEC-convert.md`, `specs/SPEC-align.md`
> Status: approved and **exercised end to end** (Resolved Decision #6 — the sensor-level ISMN identity that `depth_from` / `depth_to` / `sensor_type` implement — carried the whole Phase 9 campaign: 37 (shape, year) pairs, every station keyed and grouped by sensor, no failures; see `docs/campaign-inventory.json`. "Exercised" is not "validated against a reference": it means the path ran, not that its output was independently confirmed correct. Reader history: approved (open questions resolved: Q1=A single validate subcommand, Q2=A one-per-field-per-session warnings, Q3=A auxiliary lat/lon coords; rev per ADR-0031 adds ISMN re-bucketing responsibility: aggregate_by_station / aggregate_by_network / aggregate_by_pixel + ismn_aggregate_by config field; rev per ADR-0032 pins how the ISMN station table is located — result-zarr `inherits-from` pointers + a bounded provenance walk; rev per ADR-0044 moves the ISMN re-bucketing identity to sensor level — `depth_from` / `depth_to` / `sensor_type` replace `depth_m` in the filters and grouping keys)

## Objective

Provide the user-facing Python surface for `next_qa4raster`. Three
responsibilities:

1. **Orchestration.** Parse a JSON config, drive the full pipeline
   (`align` → `run`), and return a result handle pointing at the
   output zarr.
2. **Reader.** Open the output zarr (produced by `rust-core`) as
   `xarray.Dataset` / `numpy.ndarray` so downstream analysis code
   can consume it without knowing zarr exists.
3. **CLI.** Provide a thin `python -m next_qa4raster validate ...`
   entry point so the user can run a validation from a terminal
   without writing Python.


4. **ISMN re-bucketing (rev per ADR-0031; sensor-level per ADR-0044).**
   When a comparison is ISMN-derived, the analysis layer reads
   `.q4r/ismn_stations.json` (per `SPEC-convert.md` rev I) and
   re-buckets the per-N-entry metric results by `(pixel_id,
   network, depth_from, depth_to, sensor_type, station_id)` so the
   validation report can show per-pixel, per-network, and per-depth
   aggregates. The kernel
   emits uniform `(T, N)` per pixel; the per-sensor identity is
   recovered here from the sidecar, not in the kernel.

`analysis-reader` does **not** compute metrics, do I/O orchestration
inside the streaming loop, or define the on-disk format. Those
belong to `rust-core`, `pyo3-bindings`, `align`, and `convert`
respectively.

### Acceptance criteria

- A single Python function — `next_qa4raster.run_validation(config)`
  — accepts a JSON file path (or a Python dict) and a destination
  path. It:
  - Parses the JSON into a `ValidationConfig` (per
    `SPEC-pyo3-bindings.md`).
  - Discovers or reuses the per-dataset zarr from `convert`.
  - Calls `align.reference_driven` to produce pair-aligned zarr.
  - Calls `next_qa4raster._native.run` to compute metrics.
  - Returns a `RunResult` (handle) with the output zarr path,
    `RunSummary`, and a method to open the result as xarray.
- A reader class — `next_qa4raster.analysis.ResultReader` — opens
  the output zarr and exposes:
  - `as_xarray() -> xarray.Dataset` with named dimensions
    (`pixel`, `metric`, `time` for temporal metrics).
  - `as_numpy(metric: str) -> numpy.ndarray` for the common case
    of "give me one metric as a flat array."
  - `summary -> RunSummary` accessor.
- A CLI entry point — `python -m next_qa4raster validate <config>`
  — wraps the function with argparse, `--dry-run`, `--log-level`,
  and exits with a documented status code.
- Field names in the JSON config are kept compatible with the
  `validation_run`-style schema for legacy config migration per
  ADR-0026; the new canonical schema is documented separately in
  this spec. The overlapping fields (`short_name`, `reader`,
  `min_lat`, `min_lon`, `max_lat`, `max_lon`, `interval_from`,
  `interval_to`, `scaling_method`, `temporal_matching`,
  `temporal_stability`, `tcol`, `bootstrap_tcol_cis`) are kept
  compatible where the new design doesn't actively improve them.
  Where the new design diverges, the new field name is the
  canonical one and the old name is documented as deprecated but
  still accepted in v1.

### Out of scope (for this module)

- Metric computation. That's `rust-core`.
- Per-dataset conversion. That's `convert`.
- Temporal matching. That's `align`.
- Plotting / `qa4sm-reader`-style figure generation. Future v2.
- Server / web / multi-tenant scheduling. Not in this project.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Standard for the Python surface. |
| xarray | `xarray` (latest stable) | Reader output format; bridges zarr, numpy, pandas. |
| zarr | `zarr-python` v2 | Matches `convert` and `align` output. |
| Config parsing | `pydantic` v2 (latest stable) | Type-validated JSON parsing with good error messages. |
| CLI | `argparse` | Standard `argparse` conventions; matches `tools/convert/`'s CLI style. |
| Packaging | Same Python package as `align` and the binding (`next_qa4raster`) | One install, one import path. |

Workspace location (preview):

```
src/next_qa4raster/
├── __init__.py             # re-exports run_validation, ResultReader
├── __main__.py             # CLI entry: python -m next_qa4raster
├── config/
│   ├── __init__.py
│   ├── schema.py           # pydantic models for the JSON config
│   ├── load.py             # parse_config(path) -> ConfigDict
│   └── deprecations.py     # old_name -> new_name mapping, warning messages
├── pipeline/
│   ├── __init__.py
│   ├── run_validation.py   # the orchestration function
│   └── discovery.py        # locate per-dataset zarr in a cache dir
├── analysis/
│   ├── __init__.py
│   ├── reader.py           # ResultReader (as_xarray, as_numpy, summary)
│   └── selectors.py        # named helpers like "all pairwise pearson_r"
├── _native/                # the compiled extension from pyo3-bindings
│   └── ...
└── align/                  # ← from SPEC-align.md
    └── ...
```

## Public Python Surface

### The orchestration function

```python
# src/next_qa4raster/pipeline/run_validation.py

from pathlib import Path
from dataclasses import dataclass

from next_qa4raster._native import RunSummary
from next_qa4raster.analysis.reader import ResultReader


@dataclass(frozen=True)
class RunResult:
    output_zarr: Path
    summary: RunSummary
    config_hash: str          # for reproducibility / cache lookup

    def open(self) -> ResultReader:
        return ResultReader(self.output_zarr, self.summary)


def run_validation(
    config: Path | dict,
    output: Path,
    *,
    dataset_cache: Path | None = None,
    overwrite: bool = False,
    log_level: str = "INFO",
) -> RunResult:
    """Drive the full pipeline: parse → align → run.

    Args:
        config: Path to a JSON config file, or a Python dict
            already matching the schema.
        output: Where to write the result zarr.
        dataset_cache: Directory where per-dataset zarr (from
            `convert`) live. Defaults to ``output.parent /
            "datasets"``. Created if absent.
        overwrite: If True, re-run even if the output exists.
        log_level: Standard Python log level name.

    Returns:
        RunResult pointing at the output zarr.

    Raises:
        ConfigError: the config failed to parse or validate.
        PipelineError: any stage (align, run) failed. The
            exception's ``partial_state`` attribute records which
            stages completed successfully.
    """
```

### The reader

```python
# src/next_qa4raster/analysis/reader.py

from pathlib import Path
import xarray
import numpy as np

from next_qa4raster._native import RunSummary


class ResultReader:
    """Read a `rust-core` output zarr as xarray or numpy."""

    def __init__(self, output_zarr: Path, summary: RunSummary) -> None: ...
    @property
    def summary(self) -> RunSummary: ...

    def as_xarray(self) -> xarray.Dataset:
        """Open the output zarr as xarray.Dataset.

        Dimensions:
            pixel: index in the original grid (0..N-1)
            metric: one entry per computed metric
            combination: (reference, comparison) pairs

        Variables per (combination, metric) tuple are float64
        arrays of shape (pixel,) for scalar metrics, or
        (pixel, time) for temporal metrics.

        Bootstrap CI arrays (``*_ci``) are NOT part of this view:
        they are 3-D and belong to no dimension set here. Read them
        with ``as_numpy("<full array name>")`` (Resolved Decision #7).
        """

    def as_numpy(self, metric: str, combination: tuple[str, str] | None = None) -> np.ndarray:
        """Convenience: get one metric as a flat numpy array.

        ``combination`` defaults to the first one in the run if
        omitted. Raises KeyError if the metric wasn't computed.
        """

    def to_netcdf(self, path: Path) -> None:
        """Convert the xarray view to a single netCDF4 file.

        not preserve every zarr-specific detail.
        """

    # NEW (rev per ADR-0031; sensor-level key per ADR-0044)
    def aggregate_by_station(
        self,
        metric: str,
        *,
        network: str | None = None,
        depth_from: float | None = None,
        depth_to: float | None = None,
        sensor_type: str | None = None,
    ) -> pandas.DataFrame:
        """Per-sensor aggregates for ISMN comparisons.

        Returns a DataFrame indexed by `(land_pixel_id, network,
        depth_from, depth_to, sensor_type, station_id)` with one
        row per unique combination, columns for the requested
        metric's mean / std / count / n_nan.

        **One row per sensor, not per station** (ADR-0044). `convert`
        writes one `.q4r/ismn_stations.json` row per `.stm` file, so two
        sensors of one station that share a network and a depth band
        appear as two rows and are never collapsed. The method name is
        carried over from the station-level era; the grouping key, not
        the name, is the contract.

        If `network` is given, filter to that network only.
        If `depth_from` is given, filter to that `depth_from` only.
        If `depth_to` is given, filter to that `depth_to` only.
        If `sensor_type` is given, filter to that sensor type only.
        Every filter is an exact-value match on the corresponding
        sidecar column — no tolerance, and no band reconciliation
        between `depth_from` and `depth_to`.
        Locates `.q4r/ismn_stations.json` through the result zarr's
        `.q4r/inherits-from/` chain (ADR-0032; see § Station-table
        resolution below) — it is not copied into the result zarr.
        Raises `KeyError` if the comparison is not ISMN-derived.
        Note that an ISMN-*referenced* run has no ISMN comparison and
        so cannot use this — see § Limitation: ISMN must be a
        comparison, not the reference (option (A)).
        """

    def aggregate_by_network(
        self,
        metric: str,
        *,
        depth_from: float | None = None,
        depth_to: float | None = None,
        sensor_type: str | None = None,
    ) -> pandas.DataFrame:
        """Per-network aggregates for ISMN comparisons.

        Returns a DataFrame indexed by `(land_pixel_id, network,
        depth_from, depth_to, sensor_type)` with one row per
        unique combination, columns for the requested metric's
        mean / std / count / n_nan / n_sensors.

        The key is widened to the full sensor identity (ADR-0044) for
        the same reason as :meth:`aggregate_by_station`: without
        `depth_to` and `sensor_type`, two distinct sensors would share a
        row and their values would be silently combined. The count
        column is `n_sensors`, not `n_stations`, for the same reason.

        If `depth_from` is given, filter to that `depth_from` only.
        If `depth_to` is given, filter to that `depth_to` only.
        If `sensor_type` is given, filter to that sensor type only.
        Raises `KeyError` if the comparison is not ISMN-derived.
        """

    def aggregate_by_pixel(
        self,
        metric: str,
    ) -> pandas.DataFrame:
        """Per-pixel aggregates for ISMN comparisons.

        Returns a DataFrame indexed by `land_pixel_id` with
        columns for the requested metric's
        mean / std / count / n_nan / n_sensors / n_networks.

        Works for any comparison, but for non-ISMN comparisons
        the per-pixel value is the single metric value at that
        pixel (no aggregation needed).
        """
```

### The CLI

```python
# src/next_qa4raster/__main__.py

import argparse
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m next_qa4raster",
        description="Validate raster products against reference datasets.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    val = sub.add_parser("validate", help="Run a validation from a JSON config.")
    val.add_argument("config", type=Path, help="Path to JSON validation config.")
    val.add_argument("--output", "-o", type=Path, required=True, help="Output zarr path.")
    val.add_argument("--dataset-cache", type=Path, default=None, help="Per-dataset zarr cache dir.")
    val.add_argument("--overwrite", action="store_true", help="Re-run even if output exists.")
    val.add_argument("--dry-run", action="store_true", help="Parse + plan, no compute.")
    val.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])

    args = parser.parse_args(argv)

    if args.command == "validate":
        return _run_validate(args)
    return 1  # unreachable; required=True on subparsers


def _run_validate(args: argparse.Namespace) -> int:
    try:
        result = run_validation(
            config=args.config,
            output=args.output,
            dataset_cache=args.dataset_cache,
            overwrite=args.overwrite,
            log_level=args.log_level,
        )
        s = result.summary
        print(f"Run {s.run_id} complete: {s.ok_pixels}/{s.n_pixels} ok, {s.error_pixels} errors, {s.duration_seconds:.1f}s")
        print(f"Output: {result.output_zarr}")
        return 0
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 2
    except PipelineError as e:
        print(f"Pipeline error: {e}", file=sys.stderr)
        if e.partial_state:
            print(f"Partial output: {e.partial_state}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
```

## JSON Config Schema (new design)

The engineering surface is free to redesign. New canonical schema:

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
    },
    {
      "short_name": "nsmc_fy3d",
      "dataset_zarr": "F:/DATA/zarr/nsmc_fy3d.zarr",
      "variable": "soil_moisture",
      "window_hours": 24.0
    }
  ],
  "metrics": {
    "scope": "pairwise",
    "pairwise": ["pearson_r", "spearman_r", "bias", "rmsd"],
    "tcol": false,
    "stability": false,
    "bootstrap": {
      "n_resamples": 1000,
      "method": "percentile"
    }
  },
  "ismn_aggregate_by": ["station", "network", "pixel"],
  "time_range": ["2017-01-01", "2021-12-31"],
  "bbox": {"south": 33.0, "west": 110.0, "north": 38.0, "east": 115.0},
  "output": "F:/DATA/runs/2025_smap_vs_ismn.zarr"
}
```


### ISMN re-bucketing config (rev per ADR-0031, ADR-0050)

`ismn_aggregate_by` is a list of one or more of `"station"`,
`"network"`, `"pixel"` (default `["station"]`). It names the
`ResultReader.aggregate_by_*` re-buckets that were requested for the run.

**`run_validation` records this field but no longer computes the
sidecar.** Before ADR-0050 it wrote `.q4r/ismn_aggregates.json` itself,
using `ResultReader` methods — a dependency from the pipeline back into
the analysis surface that would have survived the extraction of this
module. ADR-0050 resolved that by moving the contract: the aggregates
are now produced by an explicit call in the analysis package.

```python
from next_qa4raster_analysis import write_ismn_aggregates
write_ismn_aggregates(result_zarr, aggregate_by=["station", "network"])
```

For each entry, the analysis layer reads
`.q4r/ismn_stations.json` (per `SPEC-convert.md` rev D) and
`.q4r/land_mask.json` and emits a per-N re-bucketing of the
metric results.

This field has no effect on non-ISMN comparisons — for SMAP,
NSMC, and FY-3, the per-pixel aggregate is the single metric
value at that pixel and no aggregation is needed.

#### `.q4r/ismn_aggregates.json` payload (pinned, Task 44; producer moved per ADR-0050)

`write_ismn_aggregates` writes `.q4r/ismn_aggregates.json` into the
result zarr, but only when `aggregate_by` is non-empty **and** at least
one comparison is ISMN-derived (the comparison's `dataset_zarr` carries
`.q4r/ismn_stations.json`). The payload is a JSON object:

```json
{
  "version": 1,
  "comparisons": [
    {
      "index": 0,
      "short_name": "ismn_header",
      "metrics": [
        {
          "metric": "pearson_r",
          "aggregates": {
            "station": {
              "columns": ["land_pixel_id", "network", "depth_from", "depth_to",
                          "sensor_type", "station_id",
                          "mean", "std", "count", "n_nan"],
              "records": [
                {"land_pixel_id": 3, "network": "COSMOS", "depth_from": 0.0,
                 "depth_to": 0.05, "sensor_type": "Cosmic-ray-Probe",
                 "station_id": "COSMOS-001", "mean": 0.1, "std": 0.0,
                 "count": 1, "n_nan": 0}
              ]
            },
            "network": {"columns": ["..."], "records": ["..."]},
            "pixel": {"columns": ["..."], "records": ["..."]}
          }
        }
      ]
    }
  ]
}
```

- One `comparisons[]` entry per ISMN-derived comparison, ascending
  by comparison index.
- `metrics[]` lists every pairwise metric array the kernel wrote
  for that comparison, ascending by metric name.
- `aggregates` carries exactly the kinds requested in
  `ismn_aggregate_by` (a subset of `station` / `network` /
  `pixel`).
- Each table is `{"columns": [...], "records": [{col: value,
  ...}, ...]}` — a list of records with explicit column names, no
  nested index tuples. Records are sorted by the index columns.
- Non-finite floats are written as `null` (strict JSON — no bare
  `NaN` / `Infinity` token).
- The file is written with `sort_keys=True`, so two runs with the
  same inputs produce byte-identical sidecars.

#### Limitation: ISMN must be a comparison, not the reference (option (A))

Every ISMN-specific feature in this module — `aggregate_by_station`,
`aggregate_by_network`, and the `.q4r/ismn_aggregates.json` sidecar —
keys off an ISMN-derived **comparison**. ADR-0032 fixed that
deliberately: the aggregation re-buckets the *comparison* index onto the
sensor identity
`(land_pixel_id, network, depth_from, depth_to, sensor_type,
station_id)`, which is what makes the per-station and per-network tables
meaningful.

An **ISMN-referenced** run therefore has none of them. In

```json
{"reference": {"short_name": "ismn", ...},
 "comparisons": [{"short_name": "smap", ...}]}
```

ISMN occupies the reference slot, the comparison is the satellite, and
`write_ismn_aggregates` writes **no** `.q4r/ismn_aggregates.json`, and
logs so explicitly. This is expected, not a defect.

The reason is structural, not a missing feature. In a reference-referenced
run the result's `N` axis is already one row per ISMN station
(`SPEC-align.md` rev C resolves the join spatially by exact
`land_pixel_id`, ADR-0036), so the aggregates would be a table whose
every group has exactly one member: the per-station mean would equal the
value it came from, `std` would always be `0.0`, and `count`/`n_nan`
would be `1`/`0` or `0`/`1`. Aggregating that is a no-op dressed up as a
summary, and emitting it would invite reading a `std` of `0.0` as
"this station agrees with itself" rather than "this group has one row".

Consequently, **if you want per-station aggregates, make ISMN the
comparison**, i.e. run `reference: <satellite>` with
`comparisons: [ismn]`. If you want one row per station *without*
aggregation, make ISMN the reference and read the result's `N` axis
directly — `lat` / `lon` / `gpi` are already indexed by station. The two
shapes answer different questions and both are supported.

#### Station-table resolution (rev per ADR-0032)

`ResultReader.aggregate_by_*` never takes a comparison index (the
signature is pinned above). Pinned resolution rule:

- The station table is resolved for the **lowest-index
  ISMN-derived comparison**. When several comparisons are
  ISMN-derived, that is the one used. Callers who need another
  comparison must read `.q4r/ismn_aggregates.json` (which is keyed
  by comparison index) or open one reader per result zarr.
- Resolution walks the result zarr's `.q4r/inherits-from/` chain —
  `comparison_<ci:02d>.txt` at hop 1, then **every** pointer that
  hop-1 zarr carries (`reference.txt` **and** `comparison.txt`)
  at hop 2 (bounded at two hops, per ADR-0032) — and uses the
  first zarr carrying a `.q4r/ismn_stations.json` whose row count
  matches the metric array's length.

  **Both pointer names are tried at hop 2, not just
  `comparison.txt`.** The table is written by `convert` into
  whichever input store is the ISMN one, and ISMN is not always
  the comparison. When ISMN is the **reference** (every shape-2
  preset: `ismn_vs_nsmc_smap_*`), the table hangs off
  `reference.txt` and following only `comparison.txt` can never
  resolve it — the reader then raises `KeyError` for a store whose
  evidence is present and correct. Fixing this restores ADR-0032's
  stated contract ("the nearest zarr that actually carries
  `.q4r/ismn_stations.json`… path-shape-agnostic"), which the
  earlier wording of this section had narrowed past what the ADR
  decided.
- `aggregate_by_station` / `aggregate_by_network` raise `KeyError`
  when no comparison has a resoluble station table. The message
  names every hop that was tried and why it was rejected (missing
  pointer file, missing sidecar, row-count mismatch).
- `aggregate_by_pixel` works for every comparison. When no station
  table is resoluble it falls back to comparison `0` and the raw
  per-pixel metric value: `land_pixel_id` is the result zarr's own
  pixel coordinate (the auxiliary `gpi` array when present, else
  the `pixel` index), `mean` is the value, `std` is `0.0` for a
  finite value and `NaN` otherwise, `count` is `1` / `0`,
  `n_sensors` and `n_networks` are `1`.
- `.q4r/land_mask.json` is read for full-grid corroboration from
  the nearest chain member that carries it. The returned
  `DataFrame.attrs` records `ismn_stations_path`,
  `comparison_index`, `land_mask_target_grid`, `n_full_pixels`,
  `n_land_pixels`, and `land_pixel_ids_in_land_mask` (a bool when
  both sidecars are available: are all sidecar `land_pixel_id`
  values members of the land mask's `land_pixel_ids`?, else
  `None`). `land_pixel_id` in the station table is the full-grid
  SMAP pixel index (`convert`'s ISMN reader assigns it via
  `lat_lon_to_full_pixel`), not the sparse N index.

Aggregation semantics (all three methods):

- The index columns are **grouping keys**, so a `station`-level row
  aggregates only the N entries that share all six of
  `(land_pixel_id, network, depth_from, depth_to, sensor_type,
  station_id)`. In the ISMN flat 2-D layout each `.stm` sensor is its own
  N entry, so a station-level row is normally a single entry
  (`count + n_nan == 1`); two sensors at the same pixel/network/depth
  band stay distinct rows — including two sensors of the *same station*
  that differ only in `sensor_type`. Collapsing them is what the
  `network` level is for (`n_sensors` counts how many were collapsed).
- `mean` / `std` skip non-finite entries — `nanmean` /
  `nanstd(ddof=0)` semantics. A single finite value therefore has
  `std == 0.0`.
- `count` is the number of finite values contributed; `n_nan` is
  the number of non-finite (NaN or ±inf) values contributed.
- An all-non-finite group yields `mean = std = NaN` and
  `count = 0` (written as `null` in `.q4r/ismn_aggregates.json`).
- `network=` filters on the sidecar's `network` string exactly.
  `depth_from=`, `depth_to=` and `sensor_type=` each filter on the
  corresponding sidecar column's **exact value** — no tolerance, and no
  reconciliation between `depth_from` and `depth_to`. The value the
  sidecar carries is the contract.
- **Every grouping key is the full sensor identity** (ADR-0044):
  `(land_pixel_id, network, depth_from, depth_to, sensor_type,
  station_id)` at the station level, and the same minus `station_id` at
  the network level. This is what stops two sensors of one station from
  collapsing into a single aggregate — the same "no mean, no collapse"
  guarantee `convert` gives on the N axis (`SPEC-convert.md` rev-D #8),
  now honoured at the analysis layer as well. A key narrower than this
  (in particular one carrying only `depth_from`) would silently average
  distinct sensors.

### v1 backwards-compatibility with `neo_qa4raster` config

> **Note (per ADR-0029 / ADR-0026):** v1 does not require
> `neo_qa4raster` to be installed at runtime or test time for
> legacy-config loading. The legacy-config compatibility is
> implemented entirely in this repo (per
> `docs/decisions/0026-legacy-deprecation-warnings-no-hard-errors.md`);
> the deprecated sibling is not consulted.

For users coming from `neo_qa4raster`, the following legacy fields
are accepted in v1 and mapped to the new schema with a
`DeprecationWarning`:

| Legacy field (in `neo_qa4raster`) | New field |
|---|---|
| `validation_run.interval_from` / `interval_to` | `time_range[0]` / `time_range[1]` |
| `validation_run.dataset_configurations[].dataset.short_name` | (per-dataset, see above) |
| `validation_run.dataset_configurations[].dataset.reader` | (no equivalent; `convert` owns readers) |
| `validation_run.dataset_configurations[].dataset.storage_path` | (no equivalent; `dataset_zarr` instead) |
| `validation_run.tcol` (bool) | `metrics.tcol` (bool) |
| `validation_run.bootstrap_tcol_cis` (bool) | `metrics.bootstrap` (null if not requested) |
| `validation_run.temporal_matching` (hours) | per-comparison `window_hours` |
| `bbox` as `min_lat, min_lon, max_lat, max_lon` (4 floats) | `bbox` as object `{south, west, north, east}` |
| `output_root` + `run_id` | `output` (single path) |

The legacy-shape configs that get translated land in the deprecated
adapter and emit `DeprecationWarning` per field on first load. v2
removes the adapter.

## Code Style

```python
# src/next_qa4raster/pipeline/run_validation.py

from pathlib import Path
import logging

from next_qa4raster._native import ValidationConfig, DatasetRef, MetricScope
from next_qa4raster.align import reference_driven, AlignedPair
from next_qa4raster.config.load import parse_config
from next_qa4raster.config.schema import ConfigDict

_LOGGER = logging.getLogger(__name__)


def run_validation(
    config: Path | dict,
    output: Path,
    *,
    dataset_cache: Path | None = None,
    overwrite: bool = False,
    log_level: str = "INFO",
) -> RunResult:
    """Drive the full pipeline: parse → align → run."""
    logging.basicConfig(level=log_level)

    cfg = parse_config(config)  # type: ConfigDict
    cache = dataset_cache or output.parent / "datasets"
    cache.mkdir(parents=True, exist_ok=True)

    # Step 1: align each comparison to the reference
    aligned_outputs: list[Path] = []
    aligned_dir = output.parent / (output.stem + "_aligned")
    aligned_dir.mkdir(parents=True, exist_ok=True)

    pairs = [
        AlignedPair(
            reference=Path(cfg.reference.dataset_zarr),
            comparison=Path(c.dataset_zarr),
            output=aligned_dir / f"{cfg.reference.short_name}_vs_{c.short_name}.zarr",
            variable=c.variable,
            window_hours=c.window_hours,
        )
        for c in cfg.comparisons
    ]

    try:
        aligned_outputs = reference_driven(pairs, overwrite=overwrite)
    except Exception as e:
        raise PipelineError(f"align failed: {e}") from e

    _LOGGER.info("Aligned %d pairs", len(aligned_outputs))

    # Step 2: build the Rust ValidationConfig and run
    native_cfg = ValidationConfig(
        reference=DatasetRef(path=aligned_outputs[0], variable="reference"),
        comparisons=[
            DatasetRef(path=p, variable="comparison")
            for p in aligned_outputs
        ],
        scope=_scope_from_metrics(cfg.metrics),
        pairwise=_pairwise_from_metrics(cfg.metrics) or None,
        time_range=tuple(cfg.time_range) if cfg.time_range else None,
        bbox=_bbox_tuple(cfg.bbox) if cfg.bbox else None,
        bootstrap=_bootstrap_from_metrics(cfg.metrics),
    )

    try:
        summary = _native.run(native_cfg, output)
    except Exception as e:
        raise PipelineError(f"rust-core run failed: {e}", partial_state={"aligned": aligned_outputs}) from e

    return RunResult(
        output_zarr=output,
        summary=summary,
        config_hash=hash_config(cfg),
    )
```

Conventions:

- `snake_case` for functions, `PascalCase` for dataclasses /
  classes. Same as `convert` and `align`.
- All public functions have a docstring and a type-annotated
  signature.
- Pydantic models for config parsing — every field has a type and
  (where appropriate) a validator.
- Errors propagate as `ConfigError` (parse failures) or
  `PipelineError` (runtime failures). Both inherit from a common
  `NextQ4RasterError` so callers can catch the family.
- `logging` only, no `print`.

## Testing Strategy

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Unit | Pydantic schema validation (one test per field type), deprecation adapter (one test per legacy field) | `tests/analysis_reader/test_config.py` | `pytest` |
| Unit | `ResultReader.as_xarray` / `as_numpy` on a hand-crafted result zarr | `tests/analysis_reader/test_reader.py` | `pytest` |
| Integration | End-to-end on a tiny synthetic config (1 reference, 1 comparison, 1 metric) — runs through `run_validation` and verifies `RunResult` + result zarr contents | `tests/analysis_reader/test_e2e.py` | `pytest` |
| CLI | `python -m next_qa4raster validate <config>` from a subprocess, asserts exit codes | `tests/analysis_reader/test_cli.py` | `pytest` |

Fixtures: reuse `ref-tests`'s committed zarr stores where possible.
New fixtures are tiny (1 pixel × 5 timesteps) and generated by a
script under `tests/analysis_reader/build_fixtures.py`.

## Boundaries

### Always

- The CLI prints to stdout/stderr and returns a documented exit
  code. No GUI, no prompts, no interactive mode in v1.
- Errors are surfaced via `ConfigError` / `PipelineError`, never
  bare `Exception`.
- The reader never writes to the result zarr; it only reads.
- All JSON config field names use the new canonical schema in
  v1+1. Legacy fields are accepted but emit
  `DeprecationWarning`.


- When a comparison is ISMN-derived, compute the
  `ismn_aggregate_by` aggregates during `run_validation` and
  emit them to `.q4r/ismn_aggregates.json` (rev per ADR-0031).
- For ISMN comparisons, `ResultReader` exposes per-station /
  per-network / per-pixel aggregation methods that re-bucket
  on `.q4r/ismn_stations.json` (rev per ADR-0031).

### Ask first

- Adding a new top-level JSON config section. Touches every
  user-config file and the deprecation adapter.
- Changing a public type (`RunResult`, `ResultReader`,
  `ValidationConfig` in this module).
- Adding a new CLI subcommand.
- Adding a new reader output format beyond xarray/numpy/netcdf.

### The figures

Added 2026-10-06, for the NSMC data-quality paper
([`docs/intent/nsmc-paper-figures.md`](../docs/intent/nsmc-paper-figures.md)).
Asked and answered 2026-10-06: matplotlib is **not** a runtime dependency,
because the library never plots — it reads result stores and returns
frames. Only this section draws, so the drawing dependencies sit behind
the `figures` extra.

#### What lives here, and what does not

`next_qa4raster.analysis.figures` provides **reusable plotting
primitives**; the five panels themselves are **scripts** that compose
them. The line is drawn at "would this still be correct for a different
paper?":

- A primitive takes data plus a specification of what to show, and knows
  nothing about soil moisture, ISMN, or which figure it is in.
- A panel script knows the science — which store, which metric, which
  window, which grouping — and lives outside the library surface.

A primitive that hard-codes a metric name or a year would be the wrong
shape, and the cost of that is a figure that cannot be re-pointed when a
reviewer asks for 2020–2021 instead of 2017–2021.

#### Primitives

- `map_scatter(lon, lat, value, *, title, cmap, vmin, vmax)` — a global
  map. **EASE-Grid 2.0 is not lat/lon**, so the projection must be
  inverted before plotting; `pyproj` implements it natively, which is why
  cartopy is not a dependency. Points are drawn, not raster cells: the
  M09 land mask is 1 608 531 discrete pixels out of 9 634 952, and
  filling a full grid would draw two thirds ocean as if it were data.
- `grouped_metric_bars(frame, *, group_col, value_cols, ...)` — one
  panel, many groups (the ISMN land-cover / soil-type comparison).
- `paired_scatter(ref, cmp, *, ...)` — the reference-vs-comparison
  scatter, with the 1:1 line and the density of overlap rather than a
  cloud of 8 079 overplotted points.
- `attribution_panel(...)` — panel 5, wrapping scikit-learn.

#### Two rules that are corrections, not preferences

- **Attribution is cross-validated and spatially blocked.** In-sample
  `model.score(X, y)` and impurity importance are what this panel exists
  to replace; an R² fitted and scored on the same pixels is a number
  that describes the fit, not the skill. Permutation importance is
  reported for the same reason.
- **Every panel states its window and its `n`.** A figure whose axis says
  nothing about how many pixels or how many days it covers cannot be
  checked by a reader, and these panels are being checked by reviewers.

#### Never

- Compute a metric. The figures consume stored metrics; they do not
  produce them. That boundary is the same one § Never draws for the rest
  of this module.
- Write into a result store. Figures read.
- Hide a silent `NaN` drop. If a panel filters, it says so on the face
  of the figure.

### Never

- Compute metrics. That's `rust-core`.
- Do per-dataset conversion. That's `convert`.
- Do temporal matching. That's `align`.
- Hold open file handles on the result zarr across calls. Each
  reader call opens fresh; caching is the caller's responsibility.
- Reach into `next_qa4raster._native` private internals. Use only
  the documented surface from `SPEC-pyo3-bindings.md`.

## Success Criteria

The module is "done for v1" when:

1. `python -m next_qa4raster validate <config>` runs end-to-end on
   a real SMAP×ISMN config and produces a result zarr matching
   `ref-tests`'s end-to-end expectation.
2. `ResultReader.as_xarray()` opens the result zarr and exposes
   the metrics with the documented dimensions.
3. `ResultReader.as_numpy("pearson_r")` returns a flat float64
   array of shape `(N_pixels,)`.
4. A legacy `neo_qa4raster`-style config is loaded with one
   `DeprecationWarning` per legacy field, and produces a run that
   matches the equivalent new-style config's outputs.
5. CLI exit codes match the documented values (0 = success, 2 =
   config error, 3 = pipeline error, 130 = interrupted).
6. `pytest tests/analysis_reader/` passes on Windows and Linux.

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **CLI subcommand structure: single `validate` subcommand for
   v1.** `analysis-reader` owns `python -m next_qa4raster
   validate`. `convert` is invoked via its own
   `python -m next_qa4raster_convert` (separate tool, separate
   spec). `align` is a Python function, not a CLI in v1. New
   subcommands (`convert`, `align`, `inspect-result`, ...) are
   v2+ additions and should be proposed as new decisions, not
   silently added.

2. **Deprecation warning policy: one warning per legacy field
   per session, via the `warnings` module.** Python's default
   rate-limiting ("once per call site") applies, which is
   sufficient. Tests that exercise the deprecation adapter
   filter `DeprecationWarning` and assert each legacy field
   produced exactly one warning across the test session. The
   adapter sets `stacklevel=2` on every warning so the message
   points at the user's call site, not the adapter.

3. **`as_xarray` coordinate naming: auxiliary `lat` / `lon`
   coords alongside the `pixel` dim.** The result zarr already
   carries `lat` and `lon` 1-D arrays of length N_pixels; the
   reader attaches them as auxiliary coords so
   `result.sel(pixel=...)` and `result.swap_dims({"pixel":
   "lat"}, ...) → result.sel(lat=..., lon=...)` both work. Cost
   is zero; the alternative is forcing every downstream user to
   re-attach coords themselves.


4. **ISMN re-bucketing responsibility lives in `analysis-reader`,
   not in `rust-core` (per ADR-0031 #8).** ISMN per-station ×
   network × depth identity is preserved as separate N entries
   in the kernel's uniform `(T, N)` shape. The analysis layer
   recovers the identity by reading `.q4r/ismn_stations.json`
   (per `SPEC-convert.md` rev D) and re-buckets the metric
   results. The kernel does not learn a new tensor rank; the
   analysis layer does the re-bucketing.

5. **Three aggregation modes for ISMN (per ADR-0031).** The
   analysis layer exposes `ResultReader.aggregate_by_station`,
   `ResultReader.aggregate_by_network`,
   `ResultReader.aggregate_by_pixel` for ISMN comparisons. All
   three read `.q4r/ismn_stations.json` and `.q4r/land_mask.json`
   to map back from sparse N to the sensor identity (see #6).
   The `ismn_aggregate_by` config field
   controls which of these are pre-computed and written to the
   result zarr's `.q4r/ismn_aggregates.json` sidecar during
   `run_validation`.

6. **ISMN aggregation keys are the full sensor identity, not the
   station (per ADR-0044).** `SPEC-convert.md` rev I #12 renamed the
   sidecar's `depth_m` to `depth_from` and added `depth_to` and
   `sensor_type`, because one `.stm` file is one sensor and a station
   may carry several. The aggregation keys therefore widen to
   `(land_pixel_id, network, depth_from, depth_to, sensor_type,
   station_id)` at the station level and the same minus `station_id`
   at the network level. `depth_m=` is replaced by three exact-match
   filters — `depth_from=`, `depth_to=`, `sensor_type=` — and the
   network-level count column becomes `n_sensors`, not `n_stations`.

   **Why widening is not optional.** The old key
   `(land_pixel_id, network, depth_m, station_id)` groups two sensors
   of one station that share a depth band into a single row, and the
   aggregator would combine their values silently. That is precisely
   the collapse `SPEC-convert.md` rev-D #8 forbids at the N axis: the
   narrow key was correct only while the unit was the station.

   **This is a breaking change to a public Python surface**, taken with
   the user's explicit approval and safe because v1 has not been
   released. `aggregate_by_station` / `aggregate_by_network` **keep
   their names** — the grouping key, not the name, is the contract —
   even though each row is now one sensor. Renaming them was judged a
   larger break than the accuracy gain justified, and is a candidate
   for v2 rather than v1.

7. **Bootstrap CI arrays are excluded from the `as_xarray` view for
   *every* metric family, not just `pairwise`.** The `as_xarray`
   dataset is the 2-D `(pixel, ...)` metric view; a bootstrap CI
   array is 3-D — `(pixel, n_datasets, 2)` for `tcol_*_ci` — and has
   no place in it. The `pairwise_cmp` branch has always filtered
   `not name.endswith("_ci")`; the `tcol_` and `stability_` branches
   must apply the same filter. CI arrays stay reachable through
   `as_numpy("<full array name>")`, which returns the full-rank
   array.

   **Why this is stated now.** A tcol + bootstrap result could not be
   opened at all: the unfiltered `tcol_*_ci` arrays were handed to
   `xarray.DataArray` with 2 dims, raising `ValueError: different
   number of dimensions on data and dims: 3 vs 2`. The failure was
   invisible to the suite because the tests covered bootstrap
   *config* mapping (`test_config.py`) but never a read-back of a
   store that actually contains CI arrays. The rule is therefore
   pinned per-family, and `tests/analysis_reader/test_reader.py` now
   asserts a tcol + bootstrap store opens and that its CI arrays are
   reachable via `as_numpy`.

## Open Questions

None at this revision. Future forks (multi-subcommand CLI,
stricter deprecation policy, pixel-only coords) are v2+
considerations and should be proposed as new decisions, not
silently changed in place.

## Changelog

- **rev (bootstrap CI excluded from `as_xarray` for all families):**
  Resolved Decision #7 pins the `_ci` exclusion across the `tcol_`
  and `stability_` branches, not only `pairwise_cmp`. Fixes a
  `ValueError: different number of dimensions on data and dims: 3 vs
  2` that made every tcol + bootstrap result unreadable through
  `ResultReader.as_xarray()` — the exact shape of the
  `smap_fy3b_vs_ismn` result store. No public API changes: the
  documented escape hatch (`as_numpy("<full array name>")`) already
  returned the CI arrays, and the `as_xarray` dataset keeps the same
  dimensions and variables it has for a non-bootstrap run. Covered by
  a new read-back test in `tests/analysis_reader/test_reader.py`.

- **rev per ADR-0044 (sensor-level ISMN identity):** ISMN aggregation
  moves from station-level to sensor-level identity, matching
  `SPEC-convert.md` rev I #12. `aggregate_by_station` and
  `aggregate_by_network` replace the `depth_m=` parameter with
  `depth_from=`, `depth_to=` and `sensor_type=`, each an exact-value
  filter; the station key becomes `(land_pixel_id, network, depth_from,
  depth_to, sensor_type, station_id)` and the network key the same minus
  `station_id`; the network-level count column becomes `n_sensors`; and
  the `.q4r/ismn_aggregates.json` example record is updated to the
  widened shape. Resolved Decision #6 states the contract and why the
  narrow key was a **silent-collapse bug** rather than a cosmetic
  mismatch: two sensors of one station sharing a depth band would have
  been combined without warning. **Breaking public Python surface**,
  taken with the user's explicit approval and safe because v1 is
  unreleased. Method names are deliberately unchanged. Implementation
  follows in `src/next_qa4raster/analysis/reader.py`
  (`ISMN_STATIONS_COLUMNS`, `_STATION_INDEX`, `_NETWORK_INDEX`,
  `_DEPTH_FROM_POS`, `_DEPTH_TO_POS`, `_SENSOR_TYPE_POS`, and the
  `aggregate_by_*` signatures). **Existing ISMN results are stale** —
  they were built against a COSMOS-only, station-level sidecar.

- **Task 44 implementation correction (station-level grouping):** the
  `.q4r/ismn_aggregates.json` example record for
  `(3, COSMOS, 0.05, COSMOS-001)` was internally inconsistent: it
  carried `count: 2` / `mean: 0.2` / `std: 0.1` — the *network* level's
  numbers — while the pinned station-level index already includes
  `station_id`. Since all four index columns are grouping keys, a
  station-level row can only aggregate N entries sharing all four, so
  the example now reads `mean: 0.1, std: 0.0, count: 1, n_nan: 0`, and
  § Aggregation semantics states the singleton expectation explicitly
  (collapsing co-located stations is the `network` level's job, via
  `n_stations`). The implementation
  (`src/next_qa4raster/analysis/reader.py`) and the hand-computed
  expectations in `tests/analysis_reader/test_ismn_aggregates.py`
  follow this reading.
- **rev per ADR-0032 (Task 44 — payload and resolution pinned):**
  § ISMN re-bucketing config gains two subsections.
  "`.q4r/ismn_aggregates.json` payload (pinned, Task 44)" fixes the
  sidecar shape (a `comparisons[]` list keyed by comparison index +
  short name, per-metric `station` / `network` / `pixel` tables as
  `{"columns": [...], "records": [{col: value, ...}]}`, non-finite
  floats as `null`, `sort_keys=True`).
  "Station-table resolution (rev per ADR-0032)" pins the
  no-comparison-index rule (lowest-index ISMN-derived comparison),
  the two-hop `inherits-from` walk, the `KeyError`-names-the-missing-
  hop contract, the non-ISMN `aggregate_by_pixel` fallback
  (`land_pixel_id` from the result zarr's `gpi` / pixel index,
  `n_stations = n_networks = 1`), the `land_mask.json` full-grid
  corroboration recorded on `DataFrame.attrs`, the
  `nanmean` / `nanstd(ddof=0)` NaN semantics, and the
  `depth_m` exact-value (no tolerance) filter contract. No `pub`
  Python surface change beyond the `ismn_aggregate_by` config field
  and the three ADR-0031 methods.
- **rev per ADR-0032:** the ISMN station table is resolved by
  provenance, not by a new constructor parameter. `run_validation`
  writes `.q4r/inherits-from/reference.txt` and
  `.q4r/inherits-from/comparison_<ci>.txt` into the result zarr
  (absolute paths of the input zarrs), and
  `ResultReader.aggregate_by_*` walks that chain to the nearest
  zarr carrying `.q4r/ismn_stations.json`. The result zarr is
  therefore **not self-contained** for ISMN re-bucketing: moving or
  deleting an input zarr after a run makes
  `aggregate_by_station` / `aggregate_by_network` raise `KeyError`.
  See
  [`docs/decisions/0032-ismn-station-provenance-through-the-pipeline.md`](../docs/decisions/0032-ismn-station-provenance-through-the-pipeline.md).
  No `pub` Python surface change; no `rust-core` change; SPEC-align
  and SPEC-preprocess are unchanged.
- **rev per ADR-0031:** ISMN re-bucketing is now a first-class
  responsibility of the analysis layer. Three new methods on
  `ResultReader`: `aggregate_by_station`, `aggregate_by_network`,
  `aggregate_by_pixel`. New JSON config field
  `ismn_aggregate_by` (default `["station"]`) controls which
  aggregates are pre-computed and emitted to
  `.q4r/ismn_aggregates.json`. The kernel (`SPEC-rust-core.md`),
  `convert` (`SPEC-convert.md` rev D), and `align`
  (`SPEC-align.md` rev B) are unchanged from their ADR-0031
  revs.
- **2026-10-06 — station-table resolution conformance fix (no ADR).**
  "Station-table resolution" required the hop-2 walk to follow
  `comparison.txt` only. That was narrower than what ADR-0032
  decided ("the nearest zarr that actually carries
  `.q4r/ismn_stations.json`… path-shape-agnostic"), and it made the
  rule wrong for the campaign's dominant shape: `convert` writes the
  table into whichever input store is the ISMN one, and in every
  `ismn_vs_nsmc_smap_*` run ISMN is the **reference**, so the table
  hangs off `reference.txt`. `aggregate_by_station` /
  `aggregate_by_network` therefore raised `KeyError` on all five
  shape-2 result stores with the 1.34 MB, 8079-row table sitting
  present and correct in the chain.

  The section now requires **both** hop-2 pointer names, `comparison.txt`
  first so a chain carrying the table on both sides resolves exactly
  as before. No `pub` surface change: the three methods' signatures
  and return contracts are unchanged, and only their ability to
  succeed changes. ADR-0032 needs no revision — this restores it.
  Five tests added; the fixture gained `table_on=` because every
  existing ISMN fixture put the table on the `comparison.txt` side,
  which is why the defect survived a fully green suite.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-dist.md` — owns the `pyproject.toml` for the
  `next_qa4raster` package, including the `python -m next_qa4raster`
  console script entry point.
- `specs/SPEC-ref-tests.md` — uses the public surface here to
  drive the end-to-end test.

If the JSON config schema or the reader output structure changes,
every consumer downstream of this spec must be re-reviewed.
