---
status: ACCEPTED
date: 2026-09-26
source-of-truth: specs/SPEC-convert.md
---

# ADR-0035: The M09 land grid is a frozen, SMAP-derived committed asset rather than a per-run derivation or a synthetic placeholder

## Context

`SPEC-convert.md` rev D #6/#7 commits `convert` to re-gridding **every**
dataset onto the SMAP 9 km EASE-Grid 2.0 target grid and writing only
the **land pixels** in a sparse form, with `.q4r/land_mask.json`
recording the sparse→full-grid mapping. `align`'s `_check_grid`
(`src/next_qa4raster/align/writer.py`) then requires the reference and
comparison stores to have **bit-identical `lat`/`lon` arrays**, and
`write_aligned_pair` maps the comparison onto the reference
*positionally* (`aligned_values[valid] = cmp_values[best[valid]]`) — it
does not subset or re-order. So "every convert output is already on the
SMAP grid" only buys a passing grid check if every output carries the
same N pixels in the same order.

Three facts broke that, all found while testing
`examples/from_F_DATA`:

1. **The land set was a placeholder.** `smap_grid.py` exposed
   `SMAP_LAND_PIXELS = 2942681` and `land_pixel_ids = arange(N)`. Those
   ids are not EASE indices at all, so nothing downstream could map
   sparse N back to a pixel; the value also corresponded to no measured
   land count. `smap_land_mask_summary()` wrote a 2.9 M-entry id list of
   `0..N-1` into every store's sidecar.

2. **The module's projection is biased against SMAP's real grid.**
   `lat_lon_to_full_pixel` / `full_pixel_to_lat_lon` implement a
   synthetic equal-area projection. Measured against the granules' own
   `latitude` / `longitude` at the same `EASE_row_index` /
   `EASE_column_index`, the latitude error is `max|dlat| = 0.60374`,
   `mean = 0.49972` degrees — about 55 km, i.e. several 9 km pixels. Any
   grid built from it is not SMAP's grid, so ISMN stations snapped with
   it landed on ids that are neither in the land set nor reliably valid
   EASE cells (`lat_lon_to_full_pixel` returned ids up to ~4.95 M).

3. **`hdf5_smap` was not reached on the regrid path**, and its
   flat-index branch was unreachable dead code (see the separate fix in
   SPEC-convert.md rev F). Its config grid spec
   (`n_cols: 1624`, `n_rows: 2436`) is a placeholder whose
   `n_rows * n_cols` is only 3 956 064 — a rectangle that is neither the
   full EASE grid (6 262 144) nor the land set. The old SMAP store had
   N = 1 264 809 pixels, exactly the number of placeholder cells whose
   bogus lat/lon happened to fall inside the bbox — a garbage
   rectangular slice of the EASE array.

The user's explicit choice among the options was: **derive the land set
once from SMAP data and freeze it as a committed asset** — rejecting
both the synthetic placeholder and reusing a converted store as the
authority.

## Decision

1. **Derive the land set once from real SMAP L3 SPL3SMP_E granules and
   commit it** at
   `tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz`
   (4.21 MB; `ids` int32, `lat`/`lon` float32) plus a
   `m09_land_pixels.json` provenance sidecar. `tools/build_m09_land_asset.py`
   is the reproducible builder. The committed asset samples 25 granules
   (`--year 2017 --per-month 2 --criterion valid --mode union
   --include-date 2017.06.28`) and holds **1 608 531** land pixels,
   ids `31750..5715784`, ascending and unique.

2. **`smap_grid.py` loads the asset at import and derives the count
   from it.** `SMAP_LAND_PIXELS` is no longer a literal;
   `land_pixel_lat_lon()` returns the asset's SMAP coordinates; the
   synthetic projection is retained only for synthetic/no-I/O tests and
   is documented as unusable for placing real pixels.

3. **The land set is a union of per-granule valid-retrieval masks.** A
   day-independent geometric criterion was tried first
   (`static_water_body_fraction < 1`) and rejected: that field is a
   *dynamic* surface-water fraction in these granules (its per-granule
   land count swings 1.05 M–1.14 M; the 12-month intersection of the
   "land" sets collapses to 4 % of the grid), so it cannot define a
   stable land mask. The union over 25 granules is stable at 25.7 % of
   M09, and full coverage of a specific smoke day is guaranteed by
   `--include-date`.

4. **`land_pixel_id` defaults to the store's own `gpi`.** Because the
   reader's grid *is* the destination grid, its gpis are already true
   EASE flat indices; `arange(N)` was wrong for every dataset.

5. **ISMN stations are snapped onto the land set** with
   `nearest_land_pixel(lat, lon, *, max_km=25.0)` (a KD-tree radius
   query on 3-D unit vectors). A station that cannot be snapped within
   the radius is a hard `ReaderError` — silently inventing an id would
   defer the failure to an `align` grid mismatch. The radius is
   `reader_options.land_snap_radius_km` so a deliberately synthetic
   fixture (`crates/ref-tests/python/test_sparse_e2e.py`, whose
   stations sit mid-ocean) can widen it without weakening the default
   for real data.

## Alternatives considered

### Keep the synthetic placeholder grid

- Pros: zero asset to build or commit; no HDF5 dependency for the grid
  definition; the existing tests already pass against it.
- Cons: the ids are not EASE indices, so `.q4r/land_mask.json` is
  meaningless and the analysis layer cannot map sparse N to
  coordinates; the ~0.5° latitude bias means the grid is not SMAP's.
- Rejected: it makes the rev-D sparse-form contract unfulfillable.

### Derive the land set at runtime from the user's SMAP archive

- Pros: always consistent with whatever data the user actually has; no
  committed binary; no drift between asset and data.
- Cons: the set depends on which days happen to be present, so two
  users (or two runs against different archives) get different N axes
  and `align`'s bit-identical grid check fails across them; every
  convert pays the HDF5 scan; a partial archive silently yields a
  partial grid.
- Rejected: reproducibility across runs and machines is the whole point
  of a shared destination grid.

### Make a converted SMAP store the authority for the land set

- Pros: no new asset; guaranteed consistent with at least one store.
- Cons: circular — the store's own land set is what we are trying to
  define; a store is produced by `convert`, so the grid definition would
  depend on a `convert` output and could not be used to build the first
  one; the store's N is data-dependent (per-day valid masks).
- Rejected by the user as the authority.

### Emit every dataset on the full EASE grid (dense), with land as NaN

- Pros: no asset and no sparse mapping at all; every store trivially
  shares the grid.
- Cons: ~3.9× more storage, and the metric kernel would iterate over
  4.65 M all-NaN pixels per store; rev D explicitly chose sparse over
  dense and `--dense` is documented as legacy/debugging only.
- Rejected: rev D already settled the storage form.

### Reuse `static_water_body_fraction` as a geometric land mask

- Pros: would be day-independent if the field were static, giving a
  maximal, physically meaningful land set.
- Cons: measured not to be static in these granules (see Decision 3);
  the intersection is unusably small.
- Rejected: it does not produce a stable set.

## Consequences

- **Positive:** every dataset converted against
  `smap_9km_ease_grid_2` now carries the **same** `gpi`, `lat`, `lon`
  and `land_pixel_id` arrays, so `align`'s grid-equality check passes
  for any pair of raster-derived stores.
- **Positive:** `land_pixel_id` values are real M09 flat indices, so
  `.q4r/land_mask.json` is now the mapping its consumers
  (`rust-core`'s `dataset::reader::read_land_pixel_ids`, the analysis
  layer) assume it is.
- **Positive:** the SMAP store's values are now bitwise identical to a
  direct HDF5 read at the land pixels (849 173 finite values on
  2017-06-28, versus 110 827 from the previous misindexing).
- **Negative:** a 4.21 MB binary is committed, and it must be
  regenerated (and the stores re-converted) if the land definition ever
  changes. `[tool.setuptools.package-data]` must ship it, or the
  installed package raises `FileNotFoundError` at import.
- **Negative:** `.q4r/land_mask.json` now carries a 1.6 M-entry id list
  (~19 MB of JSON) **per store**, identical across stores. Moving it to
  a shared, referenced asset (or a hashed digest) is a follow-up worth
  considering, but it is a sidecar-schema change that `rust-core` reads
  and was deliberately not bundled into this ADR.
- **Negative:** the union-of-valid-masks land set is
  *data-availability*-shaped, not purely geometric: a land pixel on
  which no sampled granule had a valid retrieval is absent. This is
  acceptable because it makes SMAP coverage complete by construction
  (a SMAP valid pixel is always in the set), but it means the set is
  tied to the sampling in the provenance sidecar and must be re-derived
  if a dataset ever needs a pixel outside it.
- **Verified:** against the real `F:/DATA` archives, all five raster
  smoke stores (`smap`, `fy3b`, `fy3c`, `fy3d`, `nsmc`) now carry
  N = 1 608 531 with `gpi == land_pixel_id == asset ids` and
  bit-identical `lat`/`lon`, and a raster-referenced validation
  (FY-3C × NSMC, 2017-01-01) runs `align` → kernel to completion with
  780 999 finite per-pixel `bias` / `rmsd` / `ubrmsd`. The SMAP store's
  values are bitwise identical to a direct HDF5 read at the land
  pixels.
- **Open, and not resolved here:** `align`'s `_check_grid` still
  requires *bit-identical* lat/lon arrays, so an ISMN-referenced
  validation (N = number of stations) cannot pair with a
  raster-referenced store (N = 1 608 531) — confirmed by running all
  four `examples/from_F_DATA` validate presets, each of which stops at
  `ValueError: Reference and comparison must share the same lat grid`.
  Either `align` must intersect on `land_pixel_id`, or ISMN must also
  be emitted on the full shared grid. This ADR does not pick one.

## Cross-references

- [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) rev F —
  § "The frozen land asset", § `.q4r/land_mask.json`, Resolved Decisions
  #7 (the spec-level record of this decision).
- [`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
  — the regrid-in-convert + sparse-default decision this ADR supplies
  the missing grid definition for.
- [`docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md`](0034-vendoring-geo-raster-and-ismn-readers.md)
  — the vendored `geo_raster_file` / `ismn_stm` readers this touches.
- `tools/build_m09_land_asset.py` — the asset builder.
- `tools/convert/src/next_qa4raster_convert/grids/smap_grid.py` — the
  asset loader and `nearest_land_pixel`.
