# Spec: preprocess

> Module id: `preprocess`
> Build order position: 5 of 8
> Parent capability map: `specs/SPEC.md` (v2 — capability-map changelog
> entry for this 5-of-8 addition is pending under the new module's
> handoff, per ADR-0031)
> Depends on: `specs/SPEC-align.md` (input zarr shape + sidecars)
> Consumed by: `specs/SPEC-analysis-reader.md` (orchestrator),
> `specs/SPEC-rust-core.md` (sees the same `(T, N)` shape; values
> only are transformed, layout is unchanged)
> Status: approved (rev C — rev B corrected the anomaly prose's
> centered trailing NaN band and pinned the `window_size > T`
> warning reason; rev C carries the aligned input's
> `.q4r/land_mask.json` forward so the sparse form survives
> `align → preprocess → rust-core`. See § Changelog)

## Objective

Provide a Python function that applies **optional, run-time-selected
transforms** to a pair-aligned zarr produced by `align` (per
[`specs/SPEC-align.md`](SPEC-align.md)) and writes a new zarr whose
**shape is `(T, N)` — the same shape `rust-core` already expects —
but whose values are the post-transform values**. The downstream
metric kernel is not taught a new shape; it sees the same `(T, N)`
arrays in and computes metrics identically.

Two transforms are in scope, both **off by default** and **opt-in
via the `ValidationConfig`** (per
[`specs/SPEC-analysis-reader.md`](SPEC-analysis-reader.md)):

1. **CDF matching.** Per-pixel empirical CDF transform that puts
   the comparison's distribution onto the reference's
   climatology. The training period is a per-run parameter
   (e.g. "use 2017–2019"). Standard practice in soil-moisture
   cross-validation (and the legacy `qa4sm` / `pytesmo` scaling
   family), used to remove systematic bias before computing
   correlation-style metrics.
2. **Sliding-window anomaly.** Subtract a rolling baseline so
   validation runs on deviations, not raw values. Window size is
   configurable; centered vs trailing is a configuration
   choice. Used when validating across sensors with different
   absolute calibrations but shared anomaly information.

Both transforms are **per-pixel** and applied to the
**comparison** column only; the reference column is copied
verbatim through any transform. They are applied
independently per (reference, comparison) pair in a validation
run.

`preprocess` is **not** the right place for temporal matching
(`align`'s job, per
[`docs/decisions/0003-temporal-matching-lives-in-align.md`](../docs/decisions/0003-temporal-matching-lives-in-align.md)),
metric computation (`rust-core`'s job), or per-dataset reading /
spatial regridding (`convert`'s job). The module sits **between
`align` and `rust-core`**, per the architectural commitment in
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
§ Decision 3.

### Acceptance criteria

- A single Python function —
  `next_qa4raster.preprocess.apply_transforms` — that:
  - Takes one aligned zarr path (per `SPEC-align.md` § Aligned
    zarr shape) and a transform specification.
  - Applies CDF matching, sliding-window anomaly, both, or
    neither (passthrough).
  - Returns the path of the new zarr, written atomically
    (tmp + rename).
  - The output shape is `(T, N)` — identical to the input —
    for `reference`, `comparison`, and `comparison_flag` (copied
    verbatim from the input).
- The output zarr opens cleanly in `zarr-python` (verified by a
  `pytest`) and in `zarrs` (cross-format smoke test, same as
  `align` and `convert`).
- The output zarr carries a `.q4r/preprocess.json` sidecar
  recording which transforms were applied and with what
  parameters, so a downstream consumer can reproduce the run.
- Both transforms are off by default. A no-op run is supported
  and writes the input verbatim plus the sidecar, so downstream
  stages can always assume "every input to `rust-core` carries
  a `preprocess.json` sidecar."
- `rust-core` consumes the preprocessed zarr unchanged in
  shape; metric values match the documented references for the
  chosen scenario. The kernel is not re-instrumented.

### Out of scope (for this module)

- Temporal matching. That is `align`'s job.
- Metric computation. That is `rust-core`.
- Spatial regridding. That is `convert`'s job.
- Reading raw HDF5 / NetCDF / ISMN files. `preprocess` consumes
  the aligned zarr; it never reads raw inputs.
- Cross-pixel CDF / spatial pooling. CDFs are computed and
  applied per-pixel, identical to `pytesmo`'s scaling family.
- Distribution-fit parametric transforms (Gamma, Gaussian
  fit). v1 is strictly **empirical** CDF matching; parametric
  fits are v2+.
- Auto-selecting the training period. The caller specifies the
  window; the module does not infer it.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Matches the rest of the Python surface. |
| zarr I/O | `zarr-python` v2/v3 (whichever the input uses) | `preprocess` accepts whatever `align` produced; the writer uses the same format it opened, so format-version is preserved without pinning. |
| Numeric | `numpy` + `pandas` + possibly `scipy.stats` (for tie-handling in `rankdata`; see "Ask first" in § Boundaries) | Standard for numeric code. |
| CDF transform | Custom implementation in `cdf_match.py` (per-pixel empirical CDF) | Tiny shape; want per-pixel determinism and reproducibility, not a third-party library's defaults. |
| Anomaly baseline | `pandas.Series.rolling` (centered or trailing) | Window semantics are well-defined, NaN-aware, and reproducible. |
| Packaging | Part of the `next_qa4raster` Python package (same package as `align`, `analysis`, and the compiled `_native`). | One Python distribution. |
| Testing | `pytest` + property tests via `hypothesis` | Standard for numeric code. |

Workspace location (preview; `SPEC-dist.md` finalises layout):

```
src/next_qa4raster/
├── _native/                    # compiled extension from pyo3-bindings
├── align/                      # from SPEC-align.md
├── analysis/                   # from SPEC-analysis-reader.md
└── preprocess/                 # ← this module
    ├── __init__.py             # exports apply_transforms, PreprocessSpec
    ├── core.py                 # the apply_transforms orchestrator
    ├── cdf_match.py            # the empirical-CDF matching algorithm
    ├── anomaly.py              # the sliding-window anomaly algorithm
    ├── writer.py               # writes the preprocessed zarr + sidecar
    └── sidecar.py              # writes / parses .q4r/preprocess.json
```

Skill profile: standard (spec-driven-development →
planning-and-task-breakdown → incremental-implementation +
test-driven-development).

## Public Python Surface

This is the contract `analysis-reader` (per
[`specs/SPEC-analysis-reader.md`](SPEC-analysis-reader.md) —
orchestrator) consumes. Function-only in v1; a CLI helper can
come later if needed.

```python
# src/next_qa4raster/preprocess/__init__.py

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class CdfMatchSpec:
    """Empirical CDF matching: put the comparison's values onto
    the reference's training-period climatology, per-pixel.

    Attributes:
        enabled: Off by default.
        training_period: Half-open ``[start, stop)`` pair of ISO
            dates (or int64 ns since Unix epoch) delimiting the
            rows of the aligned zarr used to compute the
            reference's empirical CDF. The lookup is built from
            the reference values at those rows and applied to
            all comparison rows.
        n_bins: Quantile bins used to discretize the reference's
            empirical CDF. Default 100.
    """
    enabled: bool = False
    training_period: tuple[str, str] | tuple[int, int] = ("1970-01-01", "1970-01-02")
    n_bins: int = 100


@dataclass(frozen=True)
class SlidingWindowAnomalySpec:
    """Subtract a rolling baseline from the comparison values,
    per-pixel. Reference column passes through unchanged.

    Attributes:
        enabled: Off by default.
        window_size: Positive integer >= 1. Default 35.
        mode: ``"centered"`` (default) or ``"trailing"``.
            Trailing is causal (uses only rows ``<= current_row``).
    """
    enabled: bool = False
    window_size: int = 35
    mode: Literal["centered", "trailing"] = "centered"


@dataclass(frozen=True)
class PreprocessSpec:
    """The user-facing transform specification. Mirrors the
    ``preprocess`` sub-dict of the new ``ValidationConfig``
    schema in
    [`specs/SPEC-analysis-reader.md`](SPEC-analysis-reader.md).
    A no-op run is equivalent to passing all-disabled defaults.
    """
    cdf_match: CdfMatchSpec = field(default_factory=CdfMatchSpec)
    anomaly: SlidingWindowAnomalySpec = field(default_factory=SlidingWindowAnomalySpec)


def apply_transforms(
    aligned_zarr: Path,
    output: Path,
    spec: PreprocessSpec,
    *,
    overwrite: bool = False,
) -> Path:
    """Apply the optional CDF + anomaly transforms to
    ``aligned_zarr`` and write a new zarr at ``output``.

    Output zarr carries the same arrays as the aligned input
    (``time``, ``lat``, ``lon``, ``gpi``, ``reference``,
    ``comparison``, ``comparison_flag``) with the same
    ``(T, N)`` shape. Only the *values* of ``comparison`` are
    transformed; the sidecar ``.q4r/preprocess.json`` records
    exactly which transforms were applied. When both transforms
    are disabled, ``comparison`` is copied verbatim and the
    sidecar records ``"transforms_applied": []``.

    Args:
        aligned_zarr: Path to an aligned zarr from
            ``next_qa4raster.align.reference_driven`` (per
            ``SPEC-align.md``).
        output: Destination path; parent dir created if absent.
        spec: The transform specification.
        overwrite: Re-run even if output exists.

    Returns:
        The ``output`` path, on success.

    Raises:
        FileNotFoundError: ``aligned_zarr`` missing or not a
            zarr group.
        FileExistsError: output exists and ``overwrite=False``.
        ValueError: parameter-validation failure.
        RuntimeError: transform failed partway (the
            ``partial_outputs`` attribute lists files written
            before the failure); tmp dir is cleaned up.
    """
```

Notes:

- The orchestrator calls `apply_transforms` once per
  (ref, comp) pair between `align` and `_native.run`.
- A no-op run is supported (both transforms disabled); the
  sidecar is still written so downstream stages can assume
  "every input to `rust-core` carries `preprocess.json`."
- The `reference` column is **never** modified. The
  reference's training-period values are used to compute the
  empirical CDF that drives the comparison's transform, but
  reference values in the output are byte-identical to the
  input. Transforming the reference would invert the whole
  point.

## Aligned Zarr Shape (after preprocess)

The output of `apply_transforms` for one pair:

```
<output>.zarr/
├── time                          # 1-D, copied from the aligned input
├── lat, lon, gpi                 # 1-D, copied from the aligned input
├── reference                     # 2-D float64, shape (T, N), copied verbatim
├── comparison                    # 2-D float64, shape (T, N), transformed
├── comparison_flag               # 2-D uint8,   shape (T, N), copied verbatim
└── .q4r/
    ├── preprocess.json           # records the transform provenance
    ├── land_mask.json            # copied from the aligned input, when present
    └── inherits-from/aligned.txt # absolute path of the source aligned zarr
```

Key points:

- `time`, `lat`, `lon`, `gpi`, `reference`, `comparison_flag`
  are **copied verbatim** from the aligned input. The grid and
  matching flags are defined by `align`; the preprocess step
  does not recompute them.
- `comparison` is the only array whose values change. Its
  shape is still `(T, N)`.
- `.q4r/preprocess.json` records the transforms applied:

  ```json
  {
    "version": 1,
    "aligned_zarr": "F:/DATA/runs/2025_smap_vs_ismn_aligned.zarr",
    "transforms_applied": [
      {
        "type": "cdf_match",
        "training_period": ["2017-01-01T00:00:00Z", "2019-12-31T23:59:59Z"],
        "training_period_unix_ns": [1483228800000000000, 1577836799000000000],
        "n_bins": 100,
        "n_training_rows": 1095,
        "method": "empirical_quantile_interp",
        "applied_at": "2025-01-15T12:14:02Z",
        "preprocessor_version": "next_qa4raster 0.1.0"
      },
      {
        "type": "sliding_window_anomaly",
        "window_size": 35,
        "mode": "centered",
        "applied_at": "2025-01-15T12:14:03Z",
        "preprocessor_version": "next_qa4raster 0.1.0"
      }
    ]
  }
  ```

  When no transforms are applied, `transforms_applied` is
  `[]` and the sidecar is still written. `rust-core` does
  not read this file; it reads the zarr arrays directly.

- `.q4r/inherits-from/aligned.txt` is human-readable
  provenance; humans audit it, the orchestrator uses it to
  chain `align → preprocess → run`.

- `.q4r/land_mask.json` is **copied forward verbatim** from
  the aligned input when the aligned input carries it, and
  is simply absent when it does not. This mirrors
  [`SPEC-align.md`](SPEC-align.md) § "Sparse land-pixel form
  (rev B, per ADR-0031)", which introduced the same
  carry-forward for `convert → align`.

  The reason it must be carried at *this* stage rather than
  left to `align` is that `rust-core` reads the sidecar from
  **its own input store**. In the `align → preprocess → run`
  chain that store is the *preprocessed* zarr, so a dropped
  sidecar would silently degrade the result zarr's auxiliary
  coordinates from full-grid `land_pixel_id` values back to
  0..N-1 sparse positions (ADR-0027 / ADR-0031 #7). Neither
  `preprocess.json` nor `inherits-from/` is a substitute:
  `rust-core` does not walk provenance chains.

  `preprocess` does **not** copy any other sidecar. In
  particular `.q4r/ismn_stations.json` is deliberately not
  carried here — per
  [`ADR-0032`](../docs/decisions/0032-ismn-station-provenance-through-the-pipeline.md)
  the analysis layer *locates* the nearest ISMN station table
  by walking `inherits-from` at read time rather than copying
  the (large) station row table forward through every stage.
  The land mask is different in kind: it is small, it is
  consumed by the Rust kernel rather than by the analysis
  layer, and the kernel cannot walk a provenance chain.

The consequence: **`rust-core` and `pyo3-bindings` neither
know nor care that `preprocess` exists**. They consume a
`(T, N)` zarr with named arrays; they produce a result.
The `ValidationConfig`'s paths point at the *preprocessed*
zarr, and `preprocess.json` is a sidecar the kernel never
parses. This is the contract that guarantees `rust-core`
does not have to be re-instrumented.

## Transforms

### CDF matching

Per-pixel empirical CDF transform matching the form used by
pytesmo's scaling family and the legacy `qa4sm` validation
pipeline: build the reference's empirical CDF from rows in
the training period, then map every comparison value to its
quantile within the comparison's training-period
distribution and back out to the reference's value at that
quantile. Net effect: over the training period, the
comparison's empirical distribution matches the reference's.

Per-pixel algorithm (one pixel):

1. **Select training rows.** Indices `i` where
   `training_period[0] <= time[i] < training_period[1]`
   (inclusive start, exclusive stop — Python range
   semantics).
2. **Reference empirical inverse-CDF.** Filter to finite
   `reference[i, p]` values at the training rows, sort
   into `ref_sorted` of length `n`. The discrete
   climatology is `ref_sorted[q * (n-1)]` for `q` in
   `linspace(0, 1, n_bins + 1)`.
3. **Map each comparison row to reference.** Compute the
   comparison value's fractional rank within the
   comparison's training-period distribution (midrank, per
   ADR-0014's tie-handling precedent), then look up the
   reference's inverse-CDF at that quantile. Out-of-window
   rows still map cleanly because the CDF is computed once
   on training rows.
4. **NaN handling.** NaN comparison rows at any index emit
   NaN regardless. Degenerate training windows (no finite
   reference values) emit NaN for the whole pixel and are
   recorded as warnings (below).

Per-pixel independence matches pytesmo's `match_land`
semantics; no cross-pixel pooling. See Resolved Decision
#1 on where the comparison's empirical CDF is computed
from.

Pseudocode (per pixel):

```python
# src/next_qa4raster/preprocess/cdf_match.py

import numpy as np


def match_one_pixel(
    ref_train: np.ndarray,   # finite reference values at training rows
    cmp_train: np.ndarray,   # finite comparison values at training rows
    cmp_values: np.ndarray,  # comparison values at ALL rows
    n_bins: int,
) -> np.ndarray:
    """Return the comparison column with empirical CDF matching
    applied. Shape-preserving: input ``(T,)`` -> output ``(T,)``.
    """
    out = np.full_like(cmp_values, np.nan)
    if ref_train.size < 2 or cmp_train.size < 2:
        return out

    ref_sorted = np.sort(ref_train)
    cmp_sorted = np.sort(cmp_train)
    qs = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip((qs * (ref_sorted.size - 1)).astype(np.int64),
                  0, ref_sorted.size - 1)
    ref_quantile_table = ref_sorted[idx]
    cdf_qs = np.linspace(0.0, 1.0, cmp_sorted.size)
    ranks = np.clip(np.interp(cmp_values, cmp_sorted, cdf_qs),
                    0.0, 1.0)
    new_vals = np.interp(ranks, qs, ref_quantile_table)
    out[:] = new_vals
    out[np.isnan(cmp_values)] = np.nan
    return out
```

The implementation may use
`scipy.stats.rankdata(..., method="average")` (per the
ADR-0014 tie-handling precedent) and a more careful
interpolation; the algorithm above is the
reference-of-record pinned by `ref-tests`.

#### Edge cases

- **Ties** in either reference or comparison training
  values are handled by midrank (ties get the average of
  the tied ranks), per ADR-0014. Preprocessed value at a
  tied input is reproducible; pinning test catches
  convention drift.
- **NaN training-period values** are filtered before
  sorting (zero density contribution).
- **All-equal reference pixel:** inverse-CDF collapses to
  a constant; non-NaN comparison rows emit that constant.
  Sidecar records the degenerate quantile table. Not an
  error.
- **No finite reference values in the training window:**
  pixel emits NaN everywhere. Recorded as a
  `preprocess_warnings` entry.
- **Empty `training_period` after filtering** (start ==
  stop, or zero matching rows) is rejected at parameter
  validation with `ValueError`, before any transform runs.

#### Edge case reporting

Pixels that emit all-NaN **because of a degenerate
training window** are recorded under `preprocess_warnings`
in `.q4r/preprocess.json`:

```json
"preprocess_warnings": [
  {
    "kind": "cdf_match",
    "reason": "no_finite_reference_in_training_window",
    "n_pixels": 17,
    "gpi_indices": [1024, 1025, ..., 1040]
  }
]
```

`rust-core` does not read this; humans do. The
orchestrator surfaces warnings via the standard `logging`
channel and continues.

The sliding-window anomaly uses the same entry shape with
`kind: "sliding_window_anomaly"` and a single currently-defined
`reason: "window_size_exceeds_timesteps"` (see § Sliding-window
anomaly → Edge cases). `n_pixels` and `gpi_indices` are
populated as above, so a consumer can parse
`preprocess_warnings` without branching on the transform type.

### Sliding-window anomaly

Per-pixel algorithm:

1. Build a rolling per-pixel mean of size `window_size`.
   Centered mode centers the window on the current row; with a
   full-window requirement (`min_periods=window_size`) that
   leaves the first `window_size // 2` rows and the last
   `(window_size - 1) // 2` rows NaN. Note the two bands are
   equal only for odd `window_size`: a centered window of even
   size `w` spans offsets `[-w // 2, ..., w - w // 2 - 1]` and is
   therefore intrinsically one row short at the tail. Trailing
   mode uses only rows `<= current_row` (the first
   `window_size - 1` rows are NaN, no tail band).
2. Subtract: `comparison_anomaly[i, p] = comparison[i, p] -
   baseline[i, p]`. Where the baseline is NaN (window
   edges) the result is NaN; where the source value is
   NaN the result is NaN regardless.
3. The `comparison_flag` array is copied verbatim from the
   input — the transform's edge-NaNs are a separate
   signal, not a quality flag.

Pseudocode:

```python
# src/next_qa4raster/preprocess/anomaly.py

import pandas as pd


def anomaly_one_pixel(cmp_values, window_size, mode):
    """Return the comparison column with the rolling-baseline
    anomaly applied. Shape-preserving.
    """
    s = pd.Series(cmp_values)
    baseline = s.rolling(
        window=window_size,
        center=(mode == "centered"),
        min_periods=window_size,   # require the window to be full
    ).mean()
    return (s - baseline).to_numpy()
```

`min_periods=window_size` avoids noisy "anomalies" near
the edges where the baseline has high variance; the cost
is a NaN band at the start (and, in centered mode, also at
the end) of the column.

#### Edge cases

- **`window_size < 1`:** rejected at parameter validation
  with `ValueError`.
- **`window_size == 1`:** allowed. Centered and trailing
  behave identically; output is all zeros (or NaN where
  input is NaN). Degenerate identity; not an error.
- **`window_size > T`:** every row's window is incomplete;
  the transform emits an all-NaN column. Recorded as a
  `preprocess_warnings` entry with
  `kind: "sliding_window_anomaly"` and
  `reason: "window_size_exceeds_timesteps"` (pinned by
  `tests/preprocess/test_integration.py`).
- **All-NaN pixel:** as in the input (no warning — it's
  the source data).
- **Summary statistic:** v1 is mean only. Median / sum /
  stddev are v2+.

## Code Style

```python
# src/next_qa4raster/preprocess/core.py

from pathlib import Path
import logging

import numpy as np
import zarr

from .types import PreprocessSpec
from .cdf_match import match_one_pixel
from .anomaly import anomaly_one_pixel
from .writer import write_preprocessed_zarr
from .sidecar import write_preprocess_sidecar


_LOGGER = logging.getLogger(__name__)


def apply_transforms(
    aligned_zarr: Path,
    output: Path,
    spec: PreprocessSpec,
    *,
    overwrite: bool = False,
) -> Path:
    """Apply the optional CDF + anomaly transforms to ``aligned_zarr``
    and write a new zarr at ``output``. See ``SPEC-preprocess.md``
    for the per-transform semantics.
    """
    if not aligned_zarr.exists():
        raise FileNotFoundError(f"Aligned zarr not found: {aligned_zarr}")
    output = Path(output)
    if output.exists() and not overwrite:
        raise FileExistsError(f"Preprocessed zarr already exists: {output}")
    if spec.anomaly.window_size < 1:
        raise ValueError(
            f"anomaly.window_size must be >= 1, got {spec.anomaly.window_size}"
        )
    if spec.cdf_match.enabled and spec.cdf_match.n_bins < 2:
        raise ValueError(
            f"cdf_match.n_bins must be >= 2, got {spec.cdf_match.n_bins}"
        )

    src = zarr.open_group(str(aligned_zarr), mode="r")
    cmp_values = src["comparison"][:]   # (T, N)
    cmp_flag = src["comparison_flag"][:] if "comparison_flag" in src else None
    ref_values = src["reference"][:]    # unchanged
    time = src["time"][:]
    lat = src["lat"][:]
    lon = src["lon"][:]
    gpi = src["gpi"][:]

    # 1. CDF matching (per-pixel) if enabled.
    if spec.cdf_match.enabled:
        training_mask = _training_mask(time, spec.cdf_match.training_period)
        train_idx = np.where(training_mask)[0]
        new_cmp = np.full_like(cmp_values, np.nan)
        for p in range(cmp_values.shape[1]):
            ref_train = ref_values[train_idx, p]
            cmp_train = cmp_values[train_idx, p]
            new_cmp[:, p] = match_one_pixel(
                ref_train=ref_train[np.isfinite(ref_train)],
                cmp_train=cmp_train[np.isfinite(cmp_train)],
                cmp_values=cmp_values[:, p],
                n_bins=spec.cdf_match.n_bins,
            )
        cmp_values = new_cmp

    # 2. Sliding-window anomaly (per-pixel) if enabled.
    if spec.anomaly.enabled:
        new_cmp = np.full_like(cmp_values, np.nan)
        for p in range(cmp_values.shape[1]):
            new_cmp[:, p] = anomaly_one_pixel(
                cmp_values=cmp_values[:, p],
                window_size=spec.anomaly.window_size,
                mode=spec.anomaly.mode,
            )
        cmp_values = new_cmp

    # 3. Atomic write + sidecar.
    write_preprocessed_zarr(
        output=output, time=time, lat=lat, lon=lon, gpi=gpi,
        reference=ref_values, comparison=cmp_values,
        comparison_flag=cmp_flag,
    )
    write_preprocess_sidecar(output=output, aligned_zarr=aligned_zarr, spec=spec)
    return output
```

Conventions:

- `snake_case` for functions, `PascalCase` for dataclasses,
  `SCREAMING_SNAKE_CASE` for constants. Same as `convert`
  and `align`.
- All public functions have a docstring and a typed
  signature.
- Atomic write via tmp-dir + rename (`parents=True,
  exist_ok=False`); on failure, `shutil.rmtree` cleans up
  best-effort and the exception propagates.
- Errors propagate as `PreprocessError`; the orchestrator
  rewrites it as `PipelineError`.
- `logging` only; no `print`.

## Testing Strategy

| Level | What it covers | Where it lives |
|---|---|---|
| Unit (CDF) | `match_one_pixel` against ties, all-equal, NaN-only training, empty training | `tests/preprocess/test_cdf_match.py` |
| Unit (anomaly) | `anomaly_one_pixel` against window-larger-than-T, all-NaN pixel, NaN runs, trailing-vs-centered | `tests/preprocess/test_anomaly.py` |
| Property | For any seedable (T, N) random `cmp_values`, the post-transform array has the same shape and preserves source-NaN positions | `tests/preprocess/test_properties.py` (`hypothesis`) |
| Sidecar round-trip | Read `.q4r/preprocess.json`; verify every field matches the schema | `tests/preprocess/test_sidecar.py` |
| Integration | No-op and both-transforms runs on a tiny synthetic aligned zarr (T = 200, N = 8); check output shape, byte-identical reference, expected `comparison` diffs | `tests/preprocess/test_integration.py` |
| Cross-tool | Output zarr opens cleanly in `zarrs` (same fixture as `align`'s smoke test) | `crates/rust-core/tests/cross_format_smoke.rs` |
| Reference pinning (per ADR-0029) | CDF matching pinned against the simpler-Python ref at `src/next_qa4raster/preprocess/_cdf_match.py`. **No** sibling comparison; **no** pytesmo import | `tests/preprocess/test_cdf_match_pinning.py` |
| Pipeline equivalence | End-to-end: align → preprocess → run; kernel consumes preprocessed zarr unchanged | `crates/ref-tests/test_preprocess_pipeline.py` |

Fixtures: a tiny synthetic aligned zarr generated by
`tests/preprocess/build_fixtures.py` and committed;
regenerated on schema changes. **Never** hand-edit the
committed zarr (per AGENTS.md "Never").

## Boundaries

### Always

- Output zarr is written atomically (tmp + rename).
- Output zarr contains `time`, `lat`, `lon`, `gpi`,
  `reference`, `comparison`, optional `comparison_flag`,
  and the `.q4r/preprocess.json` sidecar.
- Output shape is `(T, N)` — identical to the aligned
  input. `rust-core` is not taught a new shape.
- The `reference` column is **never** modified; CDF
  matching and anomaly apply to `comparison` only.
- The sidecar is written even on a no-op run.
- A target whose output already exists is rejected unless
  `overwrite=True`.

### Ask first

- Adding a new transform (parametric Gamma-fit, seasonal
  detrending, cross-pixel pooling). New transforms are new
  spec sections, new shape decisions, and probably new
  sidecar fields.
- Adding `scipy` as a **direct** dependency of the
  `next_qa4raster` package (per AGENTS.md "Ask first" rule).
  `scipy.stats.rankdata` is the proposed use site; a
  custom ranking helper would avoid the dependency.
- Changing the `.q4r/preprocess.json` schema or
  `version` field.
- Adding an axis to the `(T, N)` shape contract.

### Never

- Read raw HDF5 / NetCDF / ISMN files. `preprocess`
  consumes zarr only.
- Compute metrics. That's `rust-core`.
- Do temporal matching. That's `align`.
- Do spatial regridding. That's `convert`.
- Modify the `reference` column.
- Touch zarr that `rust-core` writes. Three different
  stores, three different consumers (convert / align /
  preprocess / rust-core output).
- Import from `neo_qa4raster` at runtime or test time
  (per ADR-0029).

## Success Criteria

The module is "done for v1" when:

1. `apply_transforms(...)` accepts a real aligned zarr
   and a `PreprocessSpec` with both transforms enabled, and
   produces a valid preprocessed zarr.
2. The output zarr opens cleanly in `zarr-python` and in
   `zarrs` (cross-format smoke test).
3. The output shape is `(T, N)` — identical to the input —
   and `rust-core` consumes it without error and produces
   metric values matching the documented references.
4. The `reference` column of the output is byte-identical
   to the input; only `comparison` differs.
5. A no-op run writes the input verbatim plus the sidecar,
   and downstream stages work unchanged.
6. `ref-tests` (per ADR-0029) confirms the CDF-matching
   reference is reproducible and the kernel consumes the
   preprocessed zarr unchanged. No sibling comparison.
7. The `.q4r/preprocess.json` sidecar round-trips and
   matches the documented schema.
8. Edge-case warnings
   (no-finite-reference-in-training-window,
   window-larger-than-T) are recorded in the sidecar and
   surfaced via `logging` without aborting the run.
9. When the aligned input carries `.q4r/land_mask.json`,
   the preprocessed output carries a byte-identical copy,
   so `rust-core` still emits full-grid auxiliary
   coordinates from the sparse form (rev C, per the Task 45
   gate). Absent input sidecar ⇒ absent output sidecar,
   never an error.

## Resolved Decisions

Resolved during the spec drafting for this module
(anchored on ADR-0031):

1. **Where the comparison's empirical CDF is computed
   from.** The comparison CDF is built from the
   comparison values at the same training-period rows as
   the reference CDF (not from all rows of the aligned
   zarr). The lookup is
   *quantile-in-the-training-distribution* for both
   reference and comparison.
2. **Transforms vs comparison-flag propagation.** The
   `comparison_flag` array is copied verbatim from the
   aligned input; transform-emitted NaN is a separate
   signal consumers can distinguish from source-NaN.
3. **Output zarr format version (v2 vs v3) pinning.**
   No. `preprocess` accepts whatever `align` produced
   and writes the **same format**. Format-aware
   `zarr.open_group` handles both.
4. **CLI surface for v1.** No. v1 is function-only;
   `python -m next_qa4raster preprocess` is v2+.
5. **Passthrough short-circuit.** No in v1.
   `apply_transforms` always writes a new zarr; the
   orchestrator may skip the call in its fast path (that
   is `analysis-reader`'s decision).

## Open Questions

1. **CDF matching training period: per-pair or per-run?**
   Should the `CdfMatchSpec.training_period` be one shared
   value across all (ref, comp) pairs in a validation run
   (one shared climatology; run provenance is one
   `(start, stop)` pair), or per-pair (each comparison
   trains independently)?
   - **Per-run:** simpler config, fewer knobs; matches the
     user's mental model of "use 2017–2019 as the training
     period for this study."
   - **Per-pair:** more flexible — different comparisons
     can train on different windows (e.g. an ISMN network
     whose sensors deployed in 2018); per-pixel CDF is
     per-pair by construction (one transform per
     `(ref, comp)` pair); provenance has one entry per
     pair.
   - **Recommendation (not a decision):** per-pair,
     because per-pixel CDF is per-pair by construction,
     and the orchestrator can derive the per-run default
     by broadcasting. The exact JSON data model is
     documented in `specs/SPEC-analysis-reader.md`; that
     spec may need a rev to capture per-pair training
     periods if per-pair is chosen. Ask the user before
     the rev lands.

## Changelog

- **rev C (Task 45 gate):** the `align → preprocess → rust-core`
  chain dropped the sparse→full-grid mapping. `align` carries
  `.q4r/land_mask.json` forward (rev B of SPEC-align), but
  `preprocess` did not, and `rust-core` reads the sidecar from *its
  own input store* — the preprocessed zarr. The result was a result
  zarr whose `lat`/`lon`/`gpi` auxiliary coordinates silently
  reverted from full-grid `land_pixel_id` values to 0..N-1 sparse
  positions, silently defeating ADR-0031 #7 + ADR-0027 for every
  pipeline that enables a transform. `preprocess` now copies the
  sidecar forward verbatim when the aligned input carries it
  (absent ⇒ absent, not an error), mirroring align rev B.
  `.q4r/ismn_stations.json` is deliberately **not** carried —
  ADR-0032 has the analysis layer locate it via `inherits-from`
  instead. Acceptance criterion 9 added; § Aligned Zarr Shape
  (after preprocess) documents the carried sidecar and why it is
  small enough (and kernel-facing enough) to copy when the station
  table is not. Caught by
  `crates/ref-tests/python/test_sparse_e2e.py`
  (`test_sparse_e2e_pipeline_full_round_trip`), which asserts the
  sidecar survives the stage and that the result zarr's `gpi` holds
  the gapped `land_pixel_id` set rather than the sparse positions.

- **rev B (Task 42):** two corrections to the
  sliding-window-anomaly section, both settling the spec against
  its own normative pseudocode (the anomaly baseline is
  `pandas.Series.rolling`; the pseudocode is the
  reference-of-record):
  - § Transforms → Sliding-window anomaly step 1 described the
    centered trailing NaN band as `ceil(window_size / 2)` rows.
    pandas' centered geometry gives `(window_size - 1) // 2`
    rows — one fewer, for every `window_size`. The bands are
    equal only for odd `window_size`; a centered even-sized
    window is intrinsically asymmetric at the tail. Prose fixed;
    no algorithm change.
  - § Edge cases left the `window_size > T` warning's `reason`
    string unpinned. It is now pinned to
    `"window_size_exceeds_timesteps"` with
    `kind: "sliding_window_anomaly"`, and § Edge case reporting
    documents that both transforms share the
    `{kind, reason, n_pixels, gpi_indices}` entry shape.
  Both are documentation/contract fixes only; the Task 42
  implementation already matched the pseudocode and the new
  pinned strings, and `tests/preprocess/test_anomaly.py` /
  `test_integration.py` pin the geometry and the reason.

- **rev A (this revision):** initial spec, per
  [`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md).
  Adds the `preprocess` module at build-order position 5
  of 8. Two off-by-default transforms (CDF matching,
  sliding-window anomaly), per-pixel, opt-in via
  `ValidationConfig`. Output shape `(T, N)` identical to
  the aligned input — `rust-core` is not re-instrumented.
  Atomic write + sidecars follow the `align` / `convert`
  precedent.

## Handoff

Downstream specs that consume this module's contract:

- [`specs/SPEC-analysis-reader.md`](SPEC-analysis-reader.md)
  — orchestrator. Calls `apply_transforms` once per
  (ref, comp) pair between `reference_driven` and
  `_native.run`; the `ValidationConfig` JSON schema grows
  a `preprocess` sub-object matching `PreprocessSpec`.
- [`specs/SPEC-rust-core.md`](SPEC-rust-core.md) — kernel.
  Consumes the preprocessed zarr's `(T, N)` arrays
  *unchanged in shape*. No rev required; the public Rust
  surface does not need to be touched.
- [`specs/SPEC-ref-tests.md`](SPEC-ref-tests.md) — pinning.
  Grows a per-metric simpler-Python reference for the CDF
  matching transform
  (`src/next_qa4raster/preprocess/_cdf_match.py`, per
  ADR-0029) and a pipeline-equivalence test that runs
  the kernel on the preprocessed zarr. The reference is
  pinned by test, not by import.
- [`specs/SPEC.md`](SPEC.md) Changelog — receives a new
  entry: "`preprocess` module added at build-order
  position 5 of 8." The capability-map table grows a row
  and the build-order diagram gains a step between
  `align` and `rust-core`.

Cross-reference:
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
— design anchor. § Decision 3 names the module, location,
and transforms; § Consequences enumerates the cross-spec
fan-out.

If the `(T, N)` shape ever needs a new axis, the
`comparison` array's name ever needs to change, or
`.q4r/preprocess.json` ever needs a `version` bump, every
downstream spec must be re-reviewed.
