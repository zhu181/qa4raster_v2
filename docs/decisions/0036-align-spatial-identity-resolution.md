---
status: ACCEPTED
date: 2026-09-26
source-of-truth: specs/SPEC-align.md
---

# ADR-0036: `align` owns spatial identity resolution, keyed on `land_pixel_id`, so a point reference can pair with a raster comparison

## Context

`align` was specified (rev B, per ADR-0031) to enforce grid equality
between the reference and comparison zarr via `array_equal(lat)` /
`array_equal(lon)`, on the premise that **every** `convert` output is
already on the shared SMAP 9 km EASE-Grid 2.0 sparse land-pixel grid.
That premise is false for exactly one reader.

`IsmnStmReader` emits one row per station — `gpi` = the
`stable_gpi(path)` station hash, `lat`/`lon` = the station's own
coordinates, `land_pixel_id` = the M09 pixel the station snapped to.
It cannot do otherwise: `SPEC-convert.md` rev-D Resolved Decision #8
exists to keep station × network × depth distinct, and several stations
fall on one 9 km pixel (measured: 56 COSMOS stations → 51 unique
pixels), so a one-row-per-pixel ISMN store would silently collapse
them.

Consequence, measured by running all four `examples/from_F_DATA`
validate presets (every one uses ISMN as the reference):

```
Pipeline error: align stage failed: reference_driven failed at pair 0
writing ...\ismn_vs_smap.zarr: ValueError: Reference and comparison
must share the same lat grid
```

All four presets die identically at the first pair. Meanwhile the
satellite × satellite path works and is verified end-to-end
(FY-3C × NSMC, 2017-01-01: `aligned 1 pairs`, 780 999 finite
`bias` / `rmsd` / `ubrmsd`).

So the spatial question — *which existing column of the comparison
corresponds to each column of the reference?* — has no owner in the
current design. Something must resolve it, and the choice of module and
of key are both load-bearing.

The user's confirmed intent
([`docs/intent/from-data-workflow.md`](../intent/from-data-workflow.md))
is that **all three** workflow shapes work on one overlapping window:
satellite × satellite pairwise, satellite × satellite triple
collocation, and satellite × ISMN per-station. The result of a
satellite × ISMN run must be **one row per station**, not one row per
pixel.

## Decision

**`align` gains spatial identity resolution, keyed on `land_pixel_id`,
with the mode detected from the inputs.**

1. **The module is `align`, not `convert`.** `align` is the module that
   already pairs one store's axis against another's. The alternative —
   have `convert` emit ISMN on the full 1 608 531-row shared grid so
   the rev-B check passes unchanged — is architecturally impossible
   without breaking rev-D #8 (see Context).
2. **The key is `land_pixel_id`** — an exact integer join, not a
   coordinate comparison and not a spatial nearest-neighbour search.
   The ISMN reader *already* resolved each station to its M09 pixel at
   convert time via `nearest_land_pixel` (`SPEC-convert.md` rev F) and
   recorded it. Joining on that integer is exact, cheap
   (`searchsorted`; no tree is built at align time), and
   **reproducible**: a second spatial search at align time could return
   a different pixel than the one `convert` recorded, and nothing would
   flag the disagreement.
3. **The mode is detected, not configured.** Three exhaustive branches:
   - `lat` and `lon` both bit-identical → **positional** (rev-B
     behaviour, unchanged);
   - grids differ **and** both sides carry `land_pixel_id` →
     **id join**;
   - grids differ **and** either side lacks `land_pixel_id` → the
     rev-B `ValueError`, retained.
4. **`nearest_indices` is untouched.** The spatial step is a separate
   helper (`align/_spatial_join.py::spatial_index`) so the
   reference-of-record that ADR-0029 pins the Rust kernel against does
   not move.
5. **`.q4r/alignment.json` goes to `version` 2**, adding
   `spatial_mapping`, `n_spatial_matched`, `n_spatial_missing` so a
   result records which pairing produced it.

## Alternatives considered

### Have `convert` emit ISMN on the full 1 608 531-row shared grid

- Pros: `align` needs no change at all; the rev-B grid check keeps
  passing trivially; one uniform story ("every convert output is on the
  shared grid").
- Cons: several stations land on one pixel, so per-pixel rows cannot
  represent them without either collapsing station × network × depth
  (breaking rev-D #8) or inflating the axis to
  `N_pixels × max_stations_per_pixel`. It also makes every ISMN store
  carry a 1.6 M-entry `land_mask.json` and a mostly-NaN `(T, 1.6 M)`
  array.
- Rejected: it cannot represent the data the pipeline exists to
  compare.

### Do the resolution in `validate` / the analysis layer

- Pros: keeps `align` purely temporal, matching its rev-B framing; the
  subsetting is arguably an analysis concern.
- Cons: `align`'s *output* zarr is the contract `rust-core` consumes,
  and it must already be `(T_ref, N_ref)` with the comparison columns in
  the reference's order — a post-hoc subset would have to rewrite an
  aligned store, duplicating the write path and splitting the pairing
  logic across two modules. `preprocess` sits downstream of `align` and
  is documented as value-transforming only, not shape-changing.
- Rejected: the pairing must exist *before* the aligned store is
  written, which is inside `align`.

### Key on coordinates (`lat`/`lon` comparison or nearest-neighbour search)

- Pros: would also work for stores that lack `land_pixel_id`; no
  dependence on convert's sidecar conventions.
- Cons: floating-point coordinate equality is fragile, and a
  nearest-neighbour search is a *second, independent* spatial answer
  that can disagree with the one `convert` already recorded — silently.
  It also costs a KD-tree build per pair for no gain, since the id is
  already there.
- Rejected: it replaces a recorded exact answer with a recomputed
  approximate one.

### Make the mode a caller-selected parameter

- Pros: explicit; no detection surprises.
- Cons: lets a caller assert a mode the data does not support (e.g.
  "identical-grid" on differing grids), and detection is total — every
  input pair lands in exactly one branch.
- Rejected: configuration that can only ever be wrong is a liability.

### Raise a clearer error and require the user to pre-subset

- Pros: no new module responsibility; no new failure modes.
- Cons: the user would have to hand-build subset stores for every
  satellite × ISMN pair, outside the pipeline, and the result could not
  be reproduced from the config alone. It also abandons the stated goal.
- Rejected.

## Consequences

- **Positive:** all three workflow shapes in
  [`docs/intent/from-data-workflow.md`](../intent/from-data-workflow.md)
  become reachable on one overlapping window, with no change to
  `rust-core`, the result schema, or the per-metric contract.
- **Positive:** the satellite × satellite path is provably unaffected.
  Identical grids take the positional branch, so those pairs are
  bit-for-bit what they were before this ADR.
- **Positive:** the join key is the *same* quantity `convert` already
  recorded and the analysis layer already re-buckets on
  (`.q4r/ismn_stations.json` carries `land_pixel_id`), so there is one
  spatial answer in the pipeline rather than two.
- **Positive:** the existing `ValueError` is retained for genuinely
  incompatible grids — a loud failure, not a NaN-filled store.
- **Negative:** `align`'s documented responsibility widens from
  "temporal matching only" to "temporal matching plus spatial identity
  resolution". The rev-B Objective note saying "it only does temporal
  matching" is superseded, and the `align` capability-map row changes.
  This is a real widening and the reason this ADR exists.
- **Negative:** `.q4r/alignment.json` changes to `version` 2. No
  in-repo reader exists (only `align` writes it), so there is no
  migration to write — but an out-of-repo consumer pinned to version 1
  would need to tolerate the added fields.
- **Negative:** the abstraction now has two `-1` sentinels with
  different meanings — `nearest_indices`'s "no timestamp in window"
  (NaN row) and `spatial_index`'s "no such pixel" (NaN column).
  `rust-core` sees neither. Documented in `SPEC-align.md` § Matching
  Algorithm because conflating them is an easy implementation slip.
- **Open, and deliberately not resolved here:** whether the ISMN
  aggregation path (`run_validation._ismn_comparison_indices`,
  `ResultReader._resolve_station_table`) should also follow the
  *reference* pointer. Both key their resolution on a comparison index,
  and ADR-0032 § Decision items 2–3 specify that deliberately — so
  supporting an ISMN reference there revises ADR-0032 rather than
  patching a call site. An ISMN-referenced run therefore gets
  per-station result arrays but no `.q4r/ismn_aggregates.json`, and
  `aggregate_by_station` / `aggregate_by_network` raise a
  self-describing `KeyError`. Recorded as Open Question 1 in
  `SPEC-align.md` rev C, with a recommendation of "out of scope for
  this revision".

## Cross-references

- [`specs/SPEC-align.md`](../../specs/SPEC-align.md) rev C —
  § Spatial identity resolution, § Matching Algorithm, Resolved
  Decisions #4, Open Question 1. The spec-level record of this
  decision.
- [`specs/SPEC.md`](../../specs/SPEC.md) — the `align` capability-map
  row, updated to include spatial identity resolution.
- [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) § Objective —
  corrected to scope the shared-grid claim to the satellite readers and
  name ISMN as the exception; Resolved Decision #8 and rev F § The
  frozen land asset supply the `land_pixel_id` this ADR joins on.
- [`docs/intent/from-data-workflow.md`](../intent/from-data-workflow.md)
  — the confirmed intent whose success criteria this serves.
- [ADR-0031](0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
  — regrid-in-convert + sparse default; introduced the grid-equality
  premise this ADR narrows.
- [ADR-0035](0035-frozen-m09-land-grid-asset.md) — the frozen
  SMAP-derived M09 land asset that gives `land_pixel_id` a shared
  meaning across datasets.
- [ADR-0029](0029-pytesmo-pinned-with-per-metric-references.md) — the
  matching reference-of-record (`nearest_indices`), deliberately
  untouched.
- `src/next_qa4raster/align/writer.py` — `_check_grid` becomes the
  three-branch resolver; `src/next_qa4raster/align/_spatial_join.py` is
  new.
