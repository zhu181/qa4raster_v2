# Spec: align

> Module id: `align`
> Build order position: 4 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-convert.md` (input zarr shape + sidecars)
> Status: approved (rev B: see Changelog; open questions resolved: Q1=B partial-success, Q2=A window_hours=0 allowed, Q3=A variable-only handling, harmonization out of scope for v1; rev B notes that convert now regrids to SMAP-grid sparse land pixels per ADR-0031, so the grid-equality check passes trivially)

## Objective

Provide a Python function that takes one reference zarr + one or
more comparison zarr (all produced by `convert`) and produces
pair-aligned zarr stores ready for `rust-core` to consume. The
alignment is reference-driven: each output's time axis equals the
reference's, with NaN rows where the comparison had no observation
within `window_hours` of a reference timestamp.

`align` owns temporal matching end-to-end. `convert` does not match
(per-dataset zarr carry each dataset's native time axis). `rust-core`
does not match (it operates on pre-aligned `(T, N)` tensors).

Note (rev B, per ADR-0031): `align` continues to enforce grid
equality between reference and comparison zarr via `array_equal(lat)`
/ `array_equal(lon)`. After rev D of `convert`, both inputs are
already on the SMAP 9 km EASE-Grid 2.0 sparse land-pixel grid, so
the check passes trivially. `align` does not perform regridding
(that's `convert`'s job per ADR-0003 + ADR-0031); it only does
temporal matching.

### Acceptance criteria

- A single Python function — `next_qa4raster.align.reference_driven`
  — that:
  - Takes one reference zarr path and a list of comparison zarr
    paths.
  - Takes a `window_hours` parameter (default `12.0`, matching
    pytesmo's default).
  - For each comparison, produces a pair-aligned zarr at a
    caller-specified output path.
  - Each output has shape `(T_reference, N_pixels)` for both the
    aligned variable array and the aligned flag array.
  - NaN rows where the comparison had no observation within
    `window_hours`.
  - Reference-driven semantic: identical timestamps across all
    pair outputs (the reference's time axis is the master clock).
- The matching algorithm is the per-metric simpler-Python reference
  implementation for matching, per ADR-0029. It encodes the matching
  algorithm specified by ADR-0003 and the pytesmo-pinned stance.
  The cross-reference to the deprecated sibling's
  `neo_qa4raster.adjustments.temporal_match` is historical; ADR-0024
  (the original verbatim-port rationale) is superseded by ADR-0029.
- The pair-aligned zarr opens cleanly in both `zarr-python` and
  `zarrs` (cross-format smoke test, same as `convert`).

### Out of scope (for this module)

- Reading raw HDF5 / NetCDF / ISMN files. `align` consumes zarr
  produced by `convert`.
- Computing metrics. That's `rust-core`.
- CLI / argparse. v1 is function-only; a CLI can come later if
  desired (see `specs/SPEC-dist.md` for the eventual CLI surface,
  if any).
- Pair-of-pair matching or non-reference-driven alignment
  strategies. v1 is strictly reference-driven.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Matches the rest of the Python surface. |
| zarr I/O | `zarr-python` v2 | Matches `convert`'s output. |
| Numeric | `numpy` + `pandas` | Standard for numeric matching code. |
| Matching algorithm | `_nearest_indices` is the per-metric simpler-Python reference for matching, per ADR-0029 | The algorithm encodes ADR-0003 (the matching spec) and is the reference-of-record for `ref-tests`'s matching-equivalence tests. The historical cross-reference to `neo_qa4raster.adjustments.temporal_match._nearest_indices` (ADR-0024, verbatim-port rationale) is superseded by ADR-0029. |
| Packaging | Part of the `next_qa4raster` Python package (the same package that exposes `next_qa4raster._native` from `pyo3-bindings`). | One Python distribution, not two. |
| Testing | `pytest` + property tests via `hypothesis` for matching edge cases | Standard for numeric code. |

Workspace location (preview; `SPEC-dist.md` will finalise):

```
src/next_qa4raster/
├── __init__.py
├── _native/                    # the compiled extension from pyo3-bindings
│   └── ...
├── align/                      # ← this module
│   ├── __init__.py             # exports reference_driven
│   ├── core.py                 # the alignment algorithm
│   ├── writer.py               # writes pair-aligned zarr
│   └── _nearest_indices.py     # per-metric simpler-Python ref for matching
│                                # (per ADR-0029; historically a port of
│                                # neo_qa4raster.adjustments.temporal_match._nearest_indices)
└── analysis/                   # the analysis-reader module
    └── ...
```

## Public Python Surface

This is the contract `analysis-reader` and `ref-tests` consume.

```python
# src/next_qa4raster/align/__init__.py

from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class AlignedPair:
    """One reference + one comparison, plus the output location."""
    reference: Path                       # zarr produced by convert
    comparison: Path                      # zarr produced by convert
    output: Path                          # where to write the pair-aligned zarr
    variable: str = "soil_moisture"       # variable name in both input zarr
    window_hours: float = 12.0


def reference_driven(
    pairs: list[AlignedPair],
    *,
    overwrite: bool = False,
) -> list[Path]:
    """Produce pair-aligned zarr for each (ref, comp) pair.

    Returns the list of output paths actually written, in the same
    order as ``pairs``. Skips pairs whose output already exists
    unless ``overwrite=True``.

    Raises:
        ValueError: if a pair's reference and comparison have
            different spatial grids (different lat/lon arrays).
            Pair alignment only makes sense when the two datasets
            share the same grid.
            (After rev D of `convert`, this should not happen in
            practice — both inputs come from `convert` already
            on the SMAP 9 km EASE-Grid 2.0 sparse land-pixel grid.
            The check remains as a safety net.)
        FileNotFoundError: if a pair's reference or comparison path
            does not exist or is not a zarr group.
        RuntimeError: if writing any output fails partway through.
            Already-written outputs are left in place; the
            exception's ``partial_outputs`` attribute lists them.
    """
```

Notes on the surface:

- One function call, multiple pairs. Common case is "one reference,
  N comparisons" — that's the v1 sweet spot.
- `window_hours` is per-pair (not global), because some datasets
  pair more loosely than others and a user-facing config will
  want to express that.
- The matching algorithm is reference-driven and synchronous
  (one pair at a time). v2 may add an async / chunked variant
  for very large datasets; not a v1 requirement.

## Aligned Zarr Shape

The output of `align` for one pair:

```
<output>.zarr/
├── time                          # 1-D, copied from the reference zarr
├── lat                           # 1-D float64, copied from the reference zarr
├── lon                           # 1-D float64, copied from the reference zarr
├── gpi                           # 1-D int64, copied from the reference zarr
├── reference                     # 2-D float64, shape (T_ref, N), copied from reference zarr
├── comparison                    # 2-D float64, shape (T_ref, N), NaN for unmatched
├── comparison_flag               # 2-D uint8,   shape (T_ref, N), 0 for unmatched (or copied from comp)
├── .zattrs                       # standard zarr group attrs
├── .zgroup                       # standard zarr v2 marker
└── .q4r/
    ├── alignment.json            # NEW: records the matching provenance
    └── inherits-from/            # convenience: source paths the user can audit
        ├── reference.txt         # contents = absolute path of the source zarr
        └── comparison.txt        # contents = absolute path of the source zarr
```

Why this shape:

- `time`, `lat`, `lon`, `gpi` are copied from the reference — they
  define the grid `rust-core` will iterate over.
- `reference` is copied verbatim from the reference zarr so
  `rust-core` doesn't have to know which one is "the reference" —
  it just sees two variables of shape `(T, N)` and computes
  metrics.
- `comparison` and `comparison_flag` are the aligned arrays.
- `.q4r/alignment.json` records the matching parameters:

```json
{
  "version": 1,
  "reference": "F:/DATA/zarr/smap_spl3smpe.zarr",
  "comparison": "F:/DATA/zarr/ismn_header.zarr",
  "variable": "soil_moisture",
  "window_hours": 12.0,
  "n_reference_timesteps": 1826,
  "n_comparison_timesteps": 4127,
  "n_matched_rows": 1614,
  "n_unmatched_rows": 212,
  "aligned_at": "2025-01-15T11:02:44Z",
  "aligner_version": "next_qa4raster 0.1.0"
}
```

- `.q4r/inherits-from/` is human-readable provenance. `rust-core`
  does not read it; humans do.

### Sparse land-pixel form (rev B, per ADR-0031)

After `convert` rev D, both the reference and comparison zarr
emit only SMAP land pixels. The aligned zarr's N axis is therefore
`N_land_pixels`, not the full SMAP grid. The aligned zarr carries
a `.q4r/land_mask.json` sidecar that mirrors the convert sidecar
so the analysis layer can map back to full-grid coordinates:

```
.q4r/
├── alignment.json
├── inherits-from/
│   ├── reference.txt
│   └── comparison.txt
└── land_mask.json       # NEW: copied / referenced from convert
```

`.q4r/land_mask.json` is identical in shape to the convert
sidecar (see `SPEC-convert.md` § "Sparse land-pixel layout"). It
records `n_full_pixels`, `n_land_pixels`, and `land_pixel_ids`.
`rust-core` does not read this file; humans and the analysis
layer (`SPEC-analysis-reader.md`) do.

## Matching Algorithm

The per-metric simpler-Python reference implementation for matching,
per ADR-0029:

```python
# src/next_qa4raster/align/_nearest_indices.py

import numpy as np


def nearest_indices(
    ref_ns: np.ndarray,
    oth_ns: np.ndarray,
    win_ns: int,
) -> np.ndarray:
    """For each ``ref_ns`` value, return the index in ``oth_ns`` whose
    value is closest to it and within ±win_ns. Returns -1 when no
    candidate falls inside the window.
    """
    if oth_ns.size == 0:
        return np.full(ref_ns.shape, -1, dtype=np.int64)
    ins = np.searchsorted(oth_ns, ref_ns)
    t_ref = ref_ns.shape[0]
    best = np.full(t_ref, -1, dtype=np.int64)
    for i in range(t_ref):
        candidates: list[int] = []
        if ins[i] - 1 >= 0:
            candidates.append(ins[i] - 1)
        if ins[i] < oth_ns.shape[0]:
            candidates.append(ins[i])
        if not candidates:
            continue
        diffs = np.abs(np.asarray([oth_ns[c] - ref_ns[i] for c in candidates]))
        argmin = int(np.argmin(diffs))
        if diffs[argmin] <= win_ns:
            best[i] = candidates[argmin]
    return best
```

This algorithm is the reference-of-record for matching per ADR-0029.
It was historically a verbatim port of the deprecated sibling's
`neo_qa4raster.adjustments.temporal_match._nearest_indices`; ADR-0024
(the verbatim-port rationale) is superseded by ADR-0029, and the
cross-reference to the sibling is now historical record only. The
matching loop is on small 1-D arrays of timestamps, not on `(T, N)`
values.

## Code Style

```python
# src/next_qa4raster/align/core.py

from pathlib import Path
import numpy as np
import zarr

from ._nearest_indices import nearest_indices


def align_one_pair(
    reference_zarr: zarr.Group,
    comparison_zarr: zarr.Group,
    output: Path,
    variable: str,
    window_hours: float,
) -> dict:
    """Align one (reference, comparison) pair and write the result.

    Returns a dict suitable for the .q4r/alignment.json sidecar.
    """
    ref_time_ns = reference_zarr["time"][:].astype("int64")
    cmp_time_ns = comparison_zarr["time"][:].astype("int64")

    # Grid compatibility check
    if not np.array_equal(reference_zarr["lat"][:], comparison_zarr["lat"][:]):
        raise ValueError("Reference and comparison must share the same lat grid")
    if not np.array_equal(reference_zarr["lon"][:], comparison_zarr["lon"][:]):
        raise ValueError("Reference and comparison must share the same lon grid")

    win_ns = int(window_hours * 3_600_000_000_000)
    best = nearest_indices(ref_time_ns, cmp_time_ns, win_ns)

    cmp_values = comparison_zarr[variable][:]  # (T_cmp, N)
    cmp_flag = comparison_zarr.get(f"{variable}_flag")  # may be None

    n_ref, n_pix = reference_zarr["time"].shape[0], reference_zarr["lat"].shape[0]
    aligned_values = np.full((n_ref, n_pix), np.nan, dtype=np.float64)
    aligned_flag = np.zeros((n_ref, n_pix), dtype=np.uint8)

    valid = best >= 0
    if valid.any():
        aligned_values[valid] = cmp_values[best[valid]]
        if cmp_flag is not None:
            aligned_flag[valid] = cmp_flag[best[valid]]

    n_matched = int(valid.sum())
    n_unmatched = n_ref - n_matched

    # Atomic write
    tmp = output.with_suffix(output.suffix + ".tmp")
    tmp.mkdir(parents=True, exist_ok=False)
    try:
        root = zarr.open_group(tmp, mode="w")
        root.create_dataset("time", data=reference_zarr["time"][:], chunks=(n_ref,))
        root.create_dataset("lat", data=reference_zarr["lat"][:], chunks=(n_pix,))
        root.create_dataset("lon", data=reference_zarr["lon"][:], chunks=(n_pix,))
        root.create_dataset("gpi", data=reference_zarr["gpi"][:], chunks=(n_pix,))
        root.create_dataset("reference", data=reference_zarr[variable][:], chunks=(min(n_ref, 365), min(n_pix, 256)))
        root.create_dataset("comparison", data=aligned_values, chunks=(min(n_ref, 365), min(n_pix, 256)))
        if cmp_flag is not None:
            root.create_dataset("comparison_flag", data=aligned_flag, chunks=(min(n_ref, 365), min(n_pix, 256)))
        _write_alignment_sidecar(root, reference_zarr, comparison_zarr, variable, window_hours,
                                 n_ref, cmp_time_ns.shape[0], n_matched, n_unmatched)
        tmp.rename(output)
    except Exception:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    return {
        "n_reference_timesteps": n_ref,
        "n_comparison_timesteps": cmp_time_ns.shape[0],
        "n_matched_rows": n_matched,
        "n_unmatched_rows": n_unmatched,
    }
```

Conventions:

- `snake_case` for functions, `PascalCase` for dataclasses. Same
  as `convert`.
- All public functions have a docstring and a type-annotated
  signature.
- Atomic write via tmp-dir + rename, identical pattern to
  `convert`.
- Errors propagate as `AlignError` from the module. `ValueError`
  is used for the public-facing "grids don't match" case (no need
  for a custom exception type for what's effectively a contract
  violation).

## Testing Strategy

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Unit | `nearest_indices` against a battery of edge cases (empty other, all-out-of-window, exact match, ties) | `tests/align/test_nearest_indices.py` | `pytest` |
| Property | Matching is reference-driven — for any (ref, comp) the output length equals the reference length | `tests/align/test_properties.py` (hypothesis) | `pytest` |
| Integration | Align two synthetic convert-produced zarr; verify output shape and that `n_matched_rows + n_unmatched_rows == T_reference` | `tests/align/test_integration.py` | `pytest` |
| Cross-tool | The aligned zarr opens cleanly in `zarrs` via a tiny Rust test | `crates/rust-core/tests/cross_format_smoke.rs` | `cargo test` |
| Matching equivalence | `nearest_indices` reference output is reproducible, and the Rust kernel's matching agrees with it within tolerance. No sibling comparison; ADR-0029. | `crates/ref-tests/test_align_equivalence.py` | CI |

Fixtures:

- Tiny synthetic zarr (a few timesteps, a few pixels). Generated
  by `tests/align/build_fixtures.py` and committed.
- Larger fixtures generated on demand for `ref-tests`.

## Boundaries

### Always

- Output zarr is written atomically (tmp + rename).
- Output zarr contains the documented arrays (`time`, `lat`, `lon`,
  `gpi`, `reference`, `comparison`, optional `comparison_flag`)
  and the `.q4r/alignment.json` + `.q4r/inherits-from/` sidecars.
- The reference's time axis is the master clock for every pair.
- Grid compatibility is checked before any matching is attempted.
- A pair whose output already exists is skipped unless
  `overwrite=True`.
- `nearest_indices` is the per-metric simpler-Python reference for
  matching, per ADR-0029. The Rust kernel's matching is tested
  against this reference (and against itself for reproducibility),
  not against the deprecated sibling.
- Carry a `.q4r/land_mask.json` reference in the aligned zarr so
  the sparse N axis can be mapped back to full-grid coordinates
  (rev B, per ADR-0031).

### Ask first

- Changing the matching algorithm (e.g. linear interpolation within
  the window instead of nearest-snap). Every metric downstream
  relies on the matching being exactly what `_nearest_indices`
  does (the per-metric simpler-Python reference, per ADR-0029).
- Changing the aligned zarr's array names (`reference`,
  `comparison`, `comparison_flag`). `rust-core` reads them by
  name.
- Changing the `.q4r/alignment.json` schema. Bump the `version`
  field and write a migration.
- Adding a new alignment strategy (e.g. union axis, non-reference-
  driven). New strategies must be a separate function, not a flag
  on `reference_driven`.

### Never

- Read raw HDF5 / NetCDF / ISMN files. `align` consumes zarr.
- Compute metrics. That's `rust-core`.
- Import from `neo_qa4raster` at runtime. `_nearest_indices` is the
  per-metric simpler-Python reference for matching per ADR-0029; it
  does not import from the deprecated sibling at runtime or test
  time. (The historical cross-reference is documented in
  `SPEC-ref-tests.md` and `ADR-0024` for provenance, but no test
  imports the sibling.)
- Write zarr that `convert` or `rust-core` writes. Three different
  stores, three different consumers.

## Success Criteria

The module is "done for v1" when:

1. `next_qa4raster.align.reference_driven(...)` aligns a
   real (convert-produced, SMAP-derived) reference against an
   ISMN-derived comparison and produces a valid pair-aligned
   zarr.
2. The output zarr opens cleanly in `zarr-python` (verified by a
   `pytest`) and in `zarrs` (verified by `cross_format_smoke`).
3. `n_matched_rows + n_unmatched_rows == T_reference` for every
   pair (verified by integration test).
4. `ref-tests` confirms `_nearest_indices` is reproducible and the
   Rust kernel's matching agrees with it within tolerance (no
   sibling comparison, per ADR-0029).
5. `rust-core` consumes the aligned zarr without error and
   produces metric values that agree with pytesmo's documented
   output (default) or the per-metric simpler-Python reference (for
   documented divergences) on the same data.

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **Pair ordering preservation: partial-success.** If
   `reference_driven` is given N pairs and pair K fails
   partway, the function returns the list of successfully
   written outputs (the K-1 outputs written before the failure)
   and raises with `partial_outputs` attached listing them. The
   already-written outputs are left in place. This is the
   behavior already documented in the public surface section
   above; the resolution confirms it as the contract.

2. **`window_hours=0` is allowed.** Strict equality on
   timestamps. Useful for already-aligned inputs where the
   caller wants `align` to act as a pure copy with provenance
   metadata. The caller is responsible for knowing what
   they're doing; no special validation beyond the existing
   `window_hours` type check.

3. **Variable-name / unit / fill-value mismatch handling:
   out of scope for v1.** v1 relies on the per-pair
   `AlignedPair.variable` field for variable name selection.
   Different units, different fill-value conventions, and
   cross-dataset coordinate transforms are explicitly NOT
   handled by `align`. These belong in a future v2 either as
   pre-processing steps in `convert` or as a new
   `harmonize` module. `align` does what it says on the tin:
   reference-driven temporal alignment of already-similar
   datasets.

## Open Questions

None at this revision. Future forks (all-or-nothing failure
mode, explicit window validation, harmonization as a separate
step) are v2+ considerations and should be proposed as new
decisions, not silently changed in place.

## Changelog

- **rev B (per ADR-0031):** Notes that `convert` rev D now
  regrids every output to SMAP 9 km EASE-Grid 2.0 sparse
  land-pixel form, so the grid-equality check passes trivially.
  The aligned zarr's N axis is `N_land_pixels` (not full grid).
  Adds a `.q4r/land_mask.json` reference sidecar. `align` does
  not learn spatial responsibility; it continues to do temporal
  matching only. ADR-0003 still governs.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-analysis-reader.md` — orchestrates the
  (convert → align → run) pipeline; calls
  `reference_driven` from a notebook or CLI.
- `specs/SPEC-ref-tests.md` — pins `_nearest_indices`
  reproducibility and the Rust kernel's matching agreement (per
  ADR-0029; no sibling comparison).
- `specs/SPEC-convert.md` rev D — supplies the SMAP-grid
  sparse land-pixel zarr that `align` consumes; the grid-
  equality check now passes trivially.

If the aligned zarr shape or the `nearest_indices` algorithm
changes, every downstream spec must be re-reviewed.
