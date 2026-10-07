# Spec: align

> Module id: `align`
> Build order position: 4 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-convert.md` (input zarr shape + sidecars)
> Status: approved (rev C: see Changelog; open questions resolved: Q1=B partial-success, Q2=A window_hours=0 allowed, Q3=A variable-only handling, harmonization out of scope for v1; rev B notes that convert now regrids to SMAP-grid sparse land pixels per ADR-0031, so the grid-equality check passes trivially; rev C adds **spatial identity resolution** so a point reference (ISMN) can pair with a raster comparison per ADR-0036 — one open question remains, see § Open Questions)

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
*(Superseded in part by the rev-C note below: the grid-equality
premise holds only for the satellite readers, and the
"temporal matching only" sentence no longer describes the whole
module.)*

Note (rev C, per ADR-0036): the rev-B claim above is true for the
satellite readers and **false for ISMN**. `IsmnStmReader` deliberately
emits one row per station (`gpi` = the `stable_gpi` station hash,
`lat`/`lon` = the station's own coordinates), because rev-D #8 of
`SPEC-convert.md` forbids collapsing station × network × depth onto a
shared pixel. So a satellite × ISMN pair has *different* `lat`/`lon`
arrays by construction, and the rev-B check rejected it —
`ValueError: Reference and comparison must share the same lat grid` —
for every `examples/from_F_DATA` preset.

`align` therefore gains **spatial identity resolution** as a pre-step
to temporal matching. When the two grids are not bit-identical but
both sides carry a `land_pixel_id` array, the comparison is re-indexed
onto the reference's N axis by exact id match instead of being
rejected. `align` still does not regrid and still does not read raw
files: it resolves which existing column of `comparison` corresponds
to each column of `reference`, which is an identity question, not a
resampling one. The responsibility is recorded in the capability map
(`specs/SPEC.md`).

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
- **(rev C)** Spatial identity resolution:
  - Two stores with bit-identical `lat`/`lon` arrays pair by position,
    exactly as in rev B — no behaviour change.
  - Two stores with **different** `lat`/`lon` arrays pair by exact
    `land_pixel_id` match when both carry that array, with the
    reference's N axis and column order preserved.
  - A reference column whose `land_pixel_id` does not occur in the
    comparison yields an all-NaN comparison column and does not raise.
  - Two stores with different `lat`/`lon` arrays where either side
    lacks `land_pixel_id` still raise `ValueError` (the rev-B
    behaviour, retained as the fallback).
  - A satellite × ISMN pair (reference = ISMN, N ≈ 56 stations;
    comparison = satellite, N = 1 608 531 land pixels) aligns without
    error and produces one result row per station.
- **(rev C)** The spatial-mapping mode actually used is recorded in
  `.q4r/alignment.json` so a result can be reproduced and audited.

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
│   ├── _nearest_indices.py     # per-metric simpler-Python ref for matching
│   │                            # (per ADR-0029; historically a port of
│   │                            # neo_qa4raster.adjustments.temporal_match._nearest_indices)
│   └── _spatial_join.py        # spatial identity resolution (rev C, per ADR-0036)
└── analysis/                   # the analysis-reader module
    └── ...
```

`_spatial_join.py` is a private helper (leading underscore), not part of
the public surface: `reference_driven` remains the only documented
entry point, and callers never select a spatial mode (see § Public
Python Surface).

## Commands

```bash
# Run the align unit + integration tests (the module's own suite).
python -m pytest tests/align -q

# Just the rev-C spatial-identity coverage.
python -m pytest tests/align/test_spatial_join.py -q

# Regenerate the committed tiny synthetic fixtures after changing
# tests/align/build_fixtures.py (AGENTS.md "Never hand-edit zarr test
# fixtures" — always regenerate).
python tests/align/build_fixtures.py

# Cross-tool check: the aligned zarr must open in `zarrs`.
cargo test -p rust-core --test cross_format_smoke

# Matching-equivalence gate (ADR-0029 reference-of-record).
python -m pytest crates/ref-tests/python/test_matching_equivalence.py -q
```

`align` has no CLI in v1 (see § Out of scope); the module is exercised
through `next_qa4raster.align.reference_driven` or the `validate` CLI,
which drives it as a pipeline stage.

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
    variable: str = "soil_moisture"       # variable name in BOTH inputs (legacy)
    reference_variable: str | None = None    # overrides `variable` for the reference side
    comparison_variable: str | None = None   # overrides `variable` for the comparison side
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
            different spatial grids and cannot be reconciled.
            Reconciliation is attempted by exact ``land_pixel_id``
            match when both stores carry that array (rev C, per
            ADR-0036); the error is raised only when the grids
            differ *and* at least one side lacks ``land_pixel_id``.
            Message: "Reference and comparison must share the same
            lat grid" / "... lon grid", unchanged from rev B.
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
- **(rev C)** The signature is unchanged. No parameter selects the
  spatial-mapping mode: it is *detected* from the inputs (identical
  grids → positional; differing grids + `land_pixel_id` on both →
  id join; otherwise error). A flag would let a caller assert a mode
  the data does not support, and the detection is total — every
  input pair lands in exactly one branch.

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
  "version": 2,
  "reference": "F:/DATA/zarr/ismn_cosmos.zarr",
  "comparison": "F:/DATA/zarr/smap_spl3smpe_2017_w01.zarr",
  "variable": "sm",
  "window_hours": 24.0,
  "n_reference_timesteps": 1826,
  "n_comparison_timesteps": 7,
  "n_matched_rows": 7,
  "n_unmatched_rows": 1819,
  "spatial_mapping": "land_pixel_id",
  "n_spatial_matched": 56,
  "n_spatial_missing": 0,
  "aligned_at": "2025-01-15T11:02:44Z",
  "aligner_version": "next_qa4raster 0.1.0"
}
```

`version` 2 (rev C, per ADR-0036) adds `spatial_mapping`,
`n_spatial_matched` and `n_spatial_missing`; version 1 lacked them.
The example above is the satellite × ISMN direction — note
`n_reference_timesteps` is the *station* store's time axis and
`n_comparison_timesteps` is the satellite's, because the reference is
the master clock.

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

For a satellite × ISMN pair the copied `land_mask.json` is the
**reference's** — i.e. the ISMN store's, whose `land_pixel_ids` are
the 56 snapped station pixels. That is the correct mapping for the
aligned N axis, because the aligned N axis *is* the reference's N
axis.

### Spatial identity resolution: what gets recorded (rev C, per ADR-0036)

Before temporal matching, `align` resolves which comparison column
corresponds to each reference column. Exactly one of three modes
applies:

| Reference vs comparison grids | `land_pixel_id` on both sides | Mode |
|---|---|---|
| bit-identical `lat` **and** `lon` | either | **positional** — column *k* ↔ column *k* (rev-B behaviour, unchanged) |
| differ | yes | **id-join** — column *k* ↔ the comparison column whose `land_pixel_id` equals `reference.land_pixel_id[k]` |
| differ | no (either side) | **error** — `ValueError("Reference and comparison must share the same lat grid" / "... lon grid")` |

Details that are part of the contract:

- **Exact match, not nearest.** The join is integer equality on
  `land_pixel_id`. `align` performs no spatial search: the ISMN reader
  already resolved each station to its M09 pixel at convert time via
  `nearest_land_pixel` (`SPEC-convert.md` rev F), so the id *is* the
  spatial answer. Re-searching at align time would risk a second,
  different answer.
- **Order-agnostic.** The comparison's `land_pixel_id` need not be
  sorted and need not have the same length. Satellite stores happen to
  be ascending (the frozen asset's order); the ISMN store is in station
  order and is **not** sorted. Implementation must therefore sort a
  permutation rather than assume a sorted comparison axis.
- **Duplicates.** Duplicate ids in the reference are all mapped to the
  same comparison column (several ISMN stations can share one pixel —
  56 COSMOS stations land on 51 unique pixels). Duplicate ids in the
  comparison resolve to the first occurrence.
- **Missing ids.** A reference id absent from the comparison produces an
  all-NaN comparison column for every timestep. This is not an error:
  it means the comparison has no data for that location, which is the
  same class of absence as an unmatched timestamp.
- **`comparison_flag`** (when the comparison carries
  `<variable>_flag`) is remapped through the *same* spatial index, so a
  flag can never describe a different pixel than its value.
- **No shape change.** `comparison` remains `(T_ref, N_ref)`. Only
  which comparison column each reference column draws from changes.

`.q4r/alignment.json` gains two fields (schema `version` 2, per the
§ Boundaries "Ask first" rule):

```json
{
  "version": 2,
  "spatial_mapping": "identical-grid",
  "n_spatial_matched": 1608531,
  "n_spatial_missing": 0
}
```

- `spatial_mapping` — `"identical-grid"` or `"land_pixel_id"`.
- `n_spatial_matched` — reference columns that resolved to a comparison
  column (equals `N_ref` in `identical-grid` mode).
- `n_spatial_missing` — reference columns with no comparison column
  (`N_ref - n_spatial_matched`).

The fields are additive; `version` is bumped from 1 to 2 because the
existing schema is versioned and the § Boundaries rule requires a bump
on change. No reader of this sidecar exists in-repo (only `align`
writes it), so there is no migration to write — but the bump is what
tells a future reader the fields may be present.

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

### Spatial identity resolution: the algorithm (rev C, per ADR-0036)

`nearest_indices` above is unchanged and still owns **temporal**
matching only. Rev C adds a *separate*, preceding step that owns
**spatial identity**. It is a second `searchsorted` — over integer
pixel ids rather than timestamps — and is deliberately not folded into
`nearest_indices`, because conflating the two would change the
reference-of-record that `ref-tests` pins the Rust kernel against.

```python
# src/next_qa4raster/align/_spatial_join.py

import numpy as np


def spatial_index(
    ref_ids: np.ndarray,
    cmp_ids: np.ndarray,
) -> np.ndarray:
    """For each ``ref_ids`` entry, return the index in ``cmp_ids``
    holding the same id, or ``-1`` when absent.

    Order-agnostic, so the comparison axis need not be sorted (the
    ISMN store is in station order; satellite stores are ascending).
    Ties on a duplicated comparison id resolve to the first
    occurrence.
    """
    if cmp_ids.size == 0:
        return np.full(ref_ids.shape, -1, dtype=np.int64)
    order = np.argsort(cmp_ids, kind="stable")
    sorted_ids = cmp_ids[order]
    pos = np.searchsorted(sorted_ids, ref_ids)
    in_range = pos < sorted_ids.size
    safe = np.where(in_range, pos, 0)
    hit = in_range & (sorted_ids[safe] == ref_ids)
    out = np.full(ref_ids.shape, -1, dtype=np.int64)
    out[hit] = order[safe[hit]]
    return out
```

Semantics of the two `-1` producers must not be confused:

- `nearest_indices(...) == -1` — no comparison **timestamp** within
  `window_hours`. Leaves a whole NaN **row**.
- `spatial_index(...) == -1` — no comparison **column** with that
  pixel id. Leaves a whole NaN **column**, for every timestep.

`rust-core` sees only the resulting `(T_ref, N_ref)` arrays and does
not distinguish the two, which is why both must be NaN and neither may
raise.

## Code Style

```python
# src/next_qa4raster/align/core.py

from pathlib import Path
import numpy as np
import zarr

from ._nearest_indices import nearest_indices
from ._spatial_join import spatial_index


def _resolve_spatial_columns(
    reference_zarr: zarr.Group,
    comparison_zarr: zarr.Group,
) -> tuple[np.ndarray, str]:
    """Return ``(cmp_col_index, mode)`` mapping each reference column to
    a comparison column.

    ``mode`` is ``"identical-grid"`` or ``"land_pixel_id"``; a third
    outcome — differing grids with no usable ``land_pixel_id`` — raises
    ``ValueError`` (rev B behaviour, retained).
    """
    ref_lat = np.asarray(reference_zarr["lat"][:])
    cmp_lat = np.asarray(comparison_zarr["lat"][:])
    ref_lon = np.asarray(reference_zarr["lon"][:])
    cmp_lon = np.asarray(comparison_zarr["lon"][:])
    if np.array_equal(ref_lat, cmp_lat) and np.array_equal(ref_lon, cmp_lon):
        return np.arange(ref_lat.shape[0], dtype=np.int64), "identical-grid"

    can_join = (
        "land_pixel_id" in reference_zarr.array_keys()
        and "land_pixel_id" in comparison_zarr.array_keys()
    )
    if not can_join:
        # Same messages as rev B, so existing callers/tests still match.
        if not np.array_equal(ref_lat, cmp_lat):
            raise ValueError("Reference and comparison must share the same lat grid")
        raise ValueError("Reference and comparison must share the same lon grid")

    return (
        spatial_index(
            np.asarray(reference_zarr["land_pixel_id"][:], dtype=np.int64),
            np.asarray(comparison_zarr["land_pixel_id"][:], dtype=np.int64),
        ),
        "land_pixel_id",
    )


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

    # Spatial identity resolution (rev C, per ADR-0036): which
    # comparison column feeds each reference column.
    cmp_col, spatial_mode = _resolve_spatial_columns(reference_zarr, comparison_zarr)
    n_missing = int((cmp_col < 0).sum())

    win_ns = int(window_hours * 3_600_000_000_000)
    best = nearest_indices(ref_time_ns, cmp_time_ns, win_ns)

    cmp_values = comparison_zarr[variable][:]  # (T_cmp, N_cmp)
    cmp_flag = (
        comparison_zarr[f"{variable}_flag"][:]
        if f"{variable}_flag" in comparison_zarr.array_keys()
        else None
    )  # (T_cmp, N_cmp)

    n_ref, n_pix = reference_zarr["time"].shape[0], reference_zarr["lat"].shape[0]
    aligned_values = np.full((n_ref, n_pix), np.nan, dtype=np.float64)
    aligned_flag = np.zeros((n_ref, n_pix), dtype=np.uint8)

    # Apply the spatial index FIRST. A missing pixel then becomes NaN
    # for every row, and a missing timestamp becomes NaN for every
    # column — the two absences stay independent.
    safe_col = np.where(cmp_col >= 0, cmp_col, 0)
    cmp_values = cmp_values[:, safe_col]
    cmp_values[:, cmp_col < 0] = np.nan

    if cmp_flag is not None:
        # The flag is remapped through the SAME index, and a missing
        # pixel's flag is 0 (unmatched) rather than borrowed from
        # another pixel.
        cmp_flag = cmp_flag[:, safe_col]
        cmp_flag[:, cmp_col < 0] = 0

    valid = best >= 0
    if valid.any():
        aligned_values[valid] = cmp_values[best[valid]]
        if cmp_flag is not None:
            aligned_flag[valid] = cmp_flag[best[valid]]

    n_matched = int(valid.sum())
    n_unmatched = n_ref - n_matched

    # Atomic write (unchanged), except the sidecar is now version 2:
    #   spatial_mapping    = spatial_mode
    #   n_spatial_matched  = n_pix - n_missing
    #   n_spatial_missing  = n_missing
    ...
```

Note for the implementer: `cmp_values[best[valid]]` is a gather over the
already-spatially-indexed array, so `best` (a *time* index) and
`cmp_col` (a *space* index) are applied in that order and never mixed.
Applying them the other way round silently produces a transposed
mismatch that no shape check would catch.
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
| Matching equivalence | `nearest_indices` reference output is reproducible, and the Rust kernel's matching agrees with it within tolerance. No sibling comparison; ADR-0029. | `crates/ref-tests/python/test_matching_equivalence.py` (pytest, not a cargo target) | CI |
| Unit — spatial join (rev C) | `spatial_index` against: unsorted comparison ids, duplicate ids on both sides, an id absent from the comparison (`-1`), an empty comparison, and a single-element axis. Must be order-agnostic — the ISMN store is in station order, the satellite stores ascending. | `tests/align/test_spatial_join.py` | `pytest` |
| Regression — positional path (rev C) | A satellite × satellite pair (bit-identical grids) produces a **bit-for-bit** identical aligned store before and after rev C. This is the guarantee that the change cannot regress sat×sat, and it must compare arrays with `array_equal(..., equal_nan=True)`, not metrics. | `tests/align/test_spatial_join.py` | `pytest` |
| Unit — mode detection (rev C) | All three branches: identical grids → positional; differing grids + `land_pixel_id` both sides → id join; differing grids without it → `ValueError` with the rev-B message. | `tests/align/test_spatial_join.py` | `pytest` |
| Integration — point vs raster (rev C) | A synthetic ISMN-shaped reference (few station rows, unsorted `land_pixel_id`) against a synthetic satellite-shaped comparison (many ascending pixel columns) aligns, yields `N_ref == n_stations`, and puts each station's timestamps against its own pixel's values — asserted by giving every comparison column a distinct constant so a mis-index is visible. | `tests/align/test_spatial_join.py` | `pytest` |
| Integration — flag remap (rev C) | `comparison_flag` is remapped through the same index, and a reference column with no comparison pixel gets flag 0, never another pixel's flag. | `tests/align/test_spatial_join.py` | `pytest` |

Fixtures:

- Tiny synthetic zarr (a few timesteps, a few pixels). Generated
  by `tests/align/build_fixtures.py` and committed.
- Larger fixtures generated on demand for `ref-tests`.
- **(rev C)** A second tiny synthetic pair with *differing* grids and
  explicit `land_pixel_id` arrays, to exercise the id-join and the
  error fallback without needing the real 1.6 M-pixel stores. Per
  AGENTS.md "Never hand-edit zarr test fixtures", it must be generated
  by `tests/align/build_fixtures.py`, not committed as a hand-edited
  store.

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
- **(rev C)** Resolve spatial identity before temporal matching, and
  record which mode was used in `.q4r/alignment.json`. When the grids
  are bit-identical the positional mode must be taken, so a same-grid
  pair is bit-for-bit unaffected by rev C.
- **(rev C)** Never let a spatial mapping and a temporal mapping be
  applied in the wrong order: spatial selects *columns*, temporal
  selects *rows*.
- **(rev C)** `nearest_indices` keeps owning temporal matching only.
  Spatial identity lives in a separate helper so the
  reference-of-record that `ref-tests` pins does not change.

### Ask first

- Changing the matching algorithm (e.g. linear interpolation within
  the window instead of nearest-snap). Every metric downstream
  relies on the matching being exactly what `_nearest_indices`
  does (the per-metric simpler-Python reference, per ADR-0029).
- Changing the aligned zarr's array names (`reference`,
  `comparison`, `comparison_flag`). `rust-core` reads them by
  name.
- Changing the `.q4r/alignment.json` schema. Bump the `version`
  field and write a migration. (rev C does this once, to version 2;
  see § Spatial identity resolution.)
- Adding a new alignment strategy (e.g. union axis, non-reference-
  driven). New strategies must be a separate function, not a flag
  on `reference_driven`.
- **(rev C)** Changing the spatial-identity *key*. `land_pixel_id` is
  specified; using coordinates, `gpi`, or a nearest-neighbour search
  instead would each give a different pairing and must be decided,
  not assumed.
- **(rev C)** Making the spatial mode caller-selectable. Detection is
  total (see § Public Python Surface); a flag would let a caller
  assert a mode the data does not support.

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
- **(rev C)** Perform a spatial nearest-neighbour search, regrid, or
  interpolate. `align` resolves *identity* between existing columns; it
  never invents a column. The one spatial search in the pipeline is
  `nearest_land_pixel` in `convert` (rev F), which runs once at
  convert time and is recorded in `land_pixel_id`.
- **(rev C)** Read `land_pixel_id` from only one side and infer the
  other. Both sides must carry it, or the pair takes the rev-B error
  path.

## Success Criteria

The module is "done for v1" when:

1. `next_qa4raster.align.reference_driven(...)` aligns a
   real (convert-produced, SMAP-derived) reference against an
   ISMN-derived comparison and produces a valid pair-aligned
   zarr.
   **(rev C)** …and, in the mirror direction, aligns an ISMN
   reference (N ≈ 56 station rows) against a SMAP/FY-3/NSMC
   comparison (N = 1 608 531 land pixels) without error, producing one
   result row per station. Both directions must work; the rev-C change
   is what unblocks the second.
2. The output zarr opens cleanly in `zarr-python` (verified by a
   `pytest`) and in `zarrs` (verified by `cross_format_smoke`).
3. `n_matched_rows + n_unmatched_rows == T_reference` for every
   pair (verified by integration test).
   **(rev C)** and `n_spatial_matched + n_spatial_missing == N_reference`.
4. `ref-tests` confirms `_nearest_indices` is reproducible and the
   Rust kernel's matching agrees with it within tolerance (no
   sibling comparison, per ADR-0029).
5. `rust-core` consumes the aligned zarr without error and
   produces metric values that agree with pytesmo's documented
   output (default) or the per-metric simpler-Python reference (for
   documented divergences) on the same data.
6. **(rev C)** A satellite × satellite pair produces metrics
   bit-identical to those produced before rev C, on the same inputs —
   the regression guarantee for the positional path.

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
   `AlignedPair.reference_variable` / `comparison_variable`
   fields for variable name selection. **These may name
   different arrays in the two inputs** (rev C, amended
   2026-10-05) — `align` looks each one up in its own group.
   Different *units*, different fill-value conventions, and
   cross-dataset coordinate transforms are explicitly NOT
   handled by `align`. These belong in a future v2 either as
   pre-processing steps in `convert` or as a new
   `harmonize` module. `align` does what it says on the tin:
   reference-driven temporal alignment of already-similar
   datasets.

   The legacy single `variable` field remains, and is the
   fallback for whichever side has no explicit name. It is
   **not** deprecated-and-removed: it is the whole of the
   pre-rev-C calling convention and is still what most callers
   pass. Resolution is `reference_variable or variable` and
   `comparison_variable or variable`, so a pair that names
   only one side behaves as if `variable` were set for the
   other.

   **Why this exists.** `align` previously read
   `reference_zarr[variable]` and `comparison_zarr[variable]`
   with one name, so a pair could only align when both sides
   called the array the same thing. That stopped rev-U
   `convert` output from being usable: SMAP's pass-split
   arrays are `sm_am` / `sm_pm` (SPEC-convert.md rev U #15)
   while NSMC and FY-3 call theirs `sm`, so
   `reference_driven` raised `KeyError: 'sm_am'` on the
   reference store. A pipeline defect rode along with it —
   `run_validation` built each `AlignedPair` from
   `comparisons[].variable` alone and never read
   `reference.variable`, which the config schema has always
   accepted. Every preset so far had the same name on both
   sides, so neither flaw was reachable.

4. **(rev C) Spatial identity resolution lives in `align`, keyed on
   `land_pixel_id`.** What was asked: which module should make an
   ISMN point set and a satellite raster comparable, and by what key?

   Decided:
   - **`align`, not `convert`.** The alternative was to have `convert`
     emit ISMN on the full 1 608 531-row shared grid so the rev-B
     grid check passes unchanged. That is architecturally impossible
     without breaking rev-D #8 of `SPEC-convert.md`, which exists to
     keep station × network × depth distinct: several ISMN stations
     land on one M09 pixel (56 COSMOS stations → 51 unique pixels),
     so a one-row-per-pixel ISMN store would silently collapse them.
     `align` is the module that already pairs one store's axis against
     another's, so the responsibility belongs there.
   - **Keyed on `land_pixel_id`, not coordinates and not a spatial
     nearest-neighbour search.** The ISMN reader already resolved each
     station to its M09 pixel at convert time via `nearest_land_pixel`
     and recorded it as `land_pixel_id`. Joining on that integer is
     exact, cheap (`searchsorted`, no tree built at align time), and —
     critically — *reproducible*: a second spatial search at align
     time could return a different pixel than the one `convert`
     recorded, and nothing would flag the disagreement.
   - **Detected, not configured.** See § Public Python Surface.
   - **The rev-B `ValueError` is retained as the fallback** for pairs
     where either side lacks `land_pixel_id`, so genuinely
     incompatible grids stay a loud failure rather than silently
     producing a NaN-filled store.
   - **`nearest_indices` is untouched**; the spatial step is a separate
     helper (`_spatial_join.spatial_index`) so the
     reference-of-record that ADR-0029 pins does not move.

   Consequence: `align`'s responsibility widens from "temporal matching
   only" to "temporal matching plus spatial identity resolution". The
   capability-map row in `specs/SPEC.md` is updated to say so, and the
   rev-B Objective note ("it only does temporal matching") is
   superseded. `align` still does **not** regrid, interpolate, or read
   raw files.

## Open Questions

1. **(rev C) Should the ISMN aggregation path support ISMN as the
   *reference*?** The rev-C change makes an ISMN-referenced pair align
   and produce one result row per station, which satisfies the
   per-station goal. But the analysis layer is written for ISMN in the
   **comparison** position, and *deliberately* so — this is not an
   oversight to patch over:

   - `pipeline/run_validation.py::_ismn_comparison_indices` scans
     `cfg.comparisons` only, so `write_ismn_aggregates` logs
     "no ISMN-derived comparison; skipping
     `.q4r/ismn_aggregates.json`". Per ADR-0050 that call now lives in
     `next_qa4raster_analysis`, not in the pipeline; the
     comparison-only scan it relies on is unchanged.
   - `analysis/reader.py::_resolve_station_table` walks
     `comparison_<ci>.txt` pointers only, so
     `aggregate_by_station` / `aggregate_by_network` raise `KeyError`
     with the message "...require an ISMN-derived **comparison**; use
     `aggregate_by_pixel` for per-pixel values". It never follows
     `reference.txt`.
   - ADR-0032 § Decision items 2 and 3 specify exactly this
     comparison-index-keyed resolution and this `KeyError`, and item 4
     explicitly gives `align`/`preprocess` **no** new sidecar carry.
     Supporting ISMN-as-reference therefore revises ADR-0032; it is not
     a two-call-site patch.

   Consequence if left alone: an ISMN-referenced run gets per-station
   metrics (they are the result arrays themselves, which is what the
   intent requires) but no `.q4r/ismn_aggregates.json`, and
   `aggregate_by_network` / `aggregate_by_pixel` are unavailable. The
   failure is at least loud and self-describing rather than wrong.

   Options:
   - **(A)** Out of scope for this revision. Per-station metrics come
     free from the result arrays; record the aggregation limitation in
     `SPEC-analysis-reader.md` and leave ADR-0032 intact.
   - **(B)** Extend both call sites to also follow `reference.txt`, and
     revise ADR-0032 so the two positions are symmetric. Makes
     `aggregate_by_network` / `aggregate_by_pixel` work for an
     ISMN-referenced run.

   Recommendation: **(A) for this revision.** Reasoning: the intent's
   three success criteria are satisfiable without it; (B) widens the
   change into `analysis-reader` and revises a recent ADR for a
   convenience table rather than a correctness fix; and the existing
   `KeyError` message already tells a user exactly what to do
   (`aggregate_by_pixel`). (B) remains a clean follow-up if the
   network-level table turns out to be needed for the write-up.

   This is the one item in this revision I am **not** deciding
   unilaterally — see the accompanying question. If (A), this spec is
   complete as written.

## Changelog

- **rev E (2026-09-30, Task 98):** The aligned store records the
  **shape** of its inputs, and reusing a stale aligned store becomes a
  hard error instead of a silent skip.

  `reference_driven` skips an output that already exists and recomputes
  only the metrics. Nothing checked that the aligned store still matched
  its inputs, and **paths are not identity**: a store rebuilt in place
  keeps its path. Measured on the Task 84 campaign, after the ISMN
  reference was re-converted under `SPEC-convert.md` rev O, the first
  re-run reported `6270/15668 pixels fully scorable, PEAK_RSS_MB=59.3` —
  the *previous* run's exact numbers, and a 59 MB peak where the real
  cost is 4 564 MB — against a reference that now had 8 079 sensors. The
  aligned store was still `(5479, 15668)`. The run exited 0. A wrong
  answer that reports success and coincides with the prior result is
  close to the hardest failure mode to notice.

  Two additive keys, `reference_shape` and `comparison_shape`, each a
  `[T, N]` list, record the inputs' geometry:

  | key | meaning |
  |---|---|
  | `reference_shape` | `(T_ref, N_ref)` of the reference value array |
  | `comparison_shape` | `(T_cmp, N_cmp)` of the comparison value array |

  On skip-if-exists, `reference_driven` compares the recorded shapes
  with the current inputs' — metadata reads, so effectively free — and
  **raises** on any difference, naming both the recorded and the current
  geometry. The recorded `reference` / `comparison` paths are checked
  too, which catches an input being repointed under the same name.

  **`version` stays 2.** This is additive: a consumer reading the keys
  it knows is unaffected, and the rev-C bump is reserved for a genuine
  break. Approved as an additive change on 2026-09-30 rather than
  treated as a version bump.

  An aligned store written **before** rev E has no such keys. Its reuse
  is allowed through, with a warning — refusing would break every
  existing on-disk aligned store, and the recorded paths and
  `n_reference_timesteps` still give a partial check. The honest limit
  is that a pre-rev-E aligned store whose input changed *in place* at
  the *same* shape is still undetectable; closing that needs a content
  hash, which is a larger change than this one.

- **rev D (2026-09-30, Task 99):** Makes the `land_pixel_id` path read
  **only the comparison columns it needs**, instead of materialising the
  whole comparison array and subsetting afterwards. No output change;
  this is purely a memory contract.

  Rev C resolved the join — it computes, for each reference column, the
  comparison column that matches — and then threw that information away
  at the read:

  ```python
  cmp_values = np.asarray(comparison_zarr[variable][:])  # (T_cmp, N_cmp)
  ...
  cmp_values = cmp_values[:, safe_col]                   # then subset
  ```

  For a point reference this is the wrong order. Measured on the Task 84
  campaign (ISMN 2010–2024, 8 079 sensors × 1 608 531 NSMC pixels):

  | | |
  |---|---|
  | reference columns matched | 8 079 of 8 079 |
  | distinct comparison columns needed | 2 044 |
  | comparison chunk shape | `(365, 256)` |
  | distinct column chunks touched | **962** of 6 283 |
  | full read (today) | **4.70 GB** |
  | chunked gather | **0.72 GB** |

  An **84.7 % reduction**, and the reason is clustering rather than
  sparsity: 2 044 needed columns land in 962 chunks, so the ISMN
  stations' land pixels average 2.1 per chunk. A uniformly scattered
  reference would gain nothing — 8 079 columns in 8 079 chunks is the
  whole array — so the saving is a property of the network
  geography, not a guarantee.

  The gather reads a chunk at a time and keeps only the requested
  columns, so the bytes handed to NumPy are the same bytes a full read
  would have produced: **the `sat × sat` path and the identity-grid path
  are bit-identical**, which Task 60 pins. Row selection is *not*
  attempted, because these stores chunk `(T, 256)` — one chunk row spans
  the whole time axis, so dropping rows would save nothing.

  The gather is used only when it strictly touches fewer chunks than a
  full read. The `identical-grid` path maps every reference column to
  itself, needs every comparison column, and therefore still reads in
  one call rather than paying Python-loop overhead over 6 283 chunks.

- **rev C (per ADR-0036):** Adds **spatial identity resolution** so a
  point reference (ISMN, one row per station) can pair with a raster
  comparison (SMAP/FY-3/NSMC, 1 608 531 land pixels). Corrects the
  rev-B note that "every convert output is on the SMAP grid" — true
  for the satellite readers, false for `IsmnStmReader`, which
  deliberately emits station rows per rev-D #8 of `SPEC-convert.md`.
  Three-way mode detection (identical grid → positional; differing
  grids + `land_pixel_id` both sides → id join; otherwise the rev-B
  `ValueError`). New helper `_spatial_join.spatial_index`;
  `_nearest_indices` unchanged so the ADR-0029 reference-of-record does
  not move. `.q4r/alignment.json` → `version` 2 with
  `spatial_mapping` / `n_spatial_matched` / `n_spatial_missing`. Aligned
  array names and `(T_ref, N_ref)` shapes unchanged. Requires
  `SPEC-convert.md`'s Objective to stop claiming every convert output
  is on the shared grid. One open question remains (ISMN-as-reference
  aggregation).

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
  **(rev C)** Its Objective claim that *every* convert output is on
  the shared grid is false for the ISMN reader and must be corrected;
  rev F's `.q4r/land_mask.json` wording already carries the ISMN
  exception, so the two sections currently disagree.

If the aligned zarr shape or the `nearest_indices` algorithm
changes, every downstream spec must be re-reviewed.

**(rev C) Additional downstream work this revision implies:**

- `specs/SPEC.md` — the `align` capability-map row now includes
  spatial identity resolution, not "temporal matching only".
  *(Done in this revision.)*
- `docs/decisions/0036-align-spatial-identity-resolution.md` — the ADR
  for the module-boundary decision (why `align` and not `convert`; why
  `land_pixel_id`). *(Done in this revision.)*
- `specs/SPEC-convert.md` § Objective — the universal shared-grid claim
  is now scoped to the satellite readers. *(Done in this revision.)*
- `specs/SPEC-analysis-reader.md` — only if Open Question 1 resolves
  to option (B); otherwise record the ISMN-as-reference aggregation
  limitation there. **(Outstanding.)**
