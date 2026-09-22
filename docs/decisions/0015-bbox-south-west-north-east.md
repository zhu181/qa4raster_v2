---
status: ACCEPTED
date: 2025-01-25
source-of-truth: specs/SPEC-pyo3-bindings.md Resolved Decisions #2 (OQ2 = B)
---

# ADR-0015: `bbox` is `(south, west, north, east)`

## Context

Bounding boxes appear in two places:

1. **`ValidationConfig.bbox`** — the spatial extent the user
   wants to run metrics on.
2. **`source.json.bbox`** (the `convert` sidecar) — the
   bounding box the user actually used when running
   `convert`.

Both have to pick a coordinate order. The candidates:

- `(min_lat, min_lon, max_lat, max_lon)` — matches
  `neo_qa4raster`'s `core/models.py:190`.
- `(south, west, north, east)` — matches our own type stub
  convention.
- `(xmin, ymin, xmax, ymax)` — common GIS / shapefile
  convention.

The cross-library consistency with `neo_qa4raster` matters
because legacy configs are loaded through the deprecation
adapter and the bbox field is one of them.

## Decision

`bbox` is parsed as `(south, west, north, east)`. The Python
type stub (`_native.pyi`) documents the order. The binding
parses and forwards the tuple to `rust-core`.

The matching `neo_qa4raster` legacy convention is
`(min_lat, min_lon, max_lat, max_lon)` — the same four
numbers, the same semantic content, just spelled differently.
The deprecation adapter translates between the two.

## Alternatives considered

### `(min_lat, min_lon, max_lat, max_lon)` everywhere

- Pros: matches `neo_qa4raster` exactly.
- Cons: the type stub was already written as `(south, west,
  north, east)`; the convention swap has churn cost.
- Rejected: both orders are common; ours is in the type stub
  and matches what users see in GIS / maps APIs.

### `(xmin, ymin, xmax, ymax)` (GIS shapefile convention)

- Pros: matches the shapefile world; matches GeoJSON
  bounding boxes.
- Cons: `x` / `y` confuses readers who think latitude is
  `y`; GIS folks can adapt.
- Rejected: `(south, west, north, east)` is more honest
  about which dimension is which.

### Two-element `(lat, lon)` pair (point only)

- Pros: simplest.
- Cons: not a bounding box; doesn't support rectangular
  extents.
- Rejected: doesn't solve the problem.

## Consequences

- **Positive:** the type stub is unambiguous; users don't
  have to guess the order.
- **Positive:** legacy `neo_qa4raster` configs round-trip
  through the deprecation adapter without manual fixup.
- **Positive:** the GeoJSON convention is to spell out
  `[lon_min, lat_min, lon_max, lat_max]` — different from
  ours; users migrating from GeoJSON will need a flip.
- **Negative:** `(south, west, north, east)` is not the
  canonical GeoJSON / shapefile order. A future helper that
  ingests GeoJSON bboxes has to do the flip.

## Cross-references

- `specs/SPEC-pyo3-bindings.md` Resolved Decisions #2.
- `specs/SPEC-convert.md` Resolved Decisions #2 — the
  `source.json.bbox` convention.
- `src/next_qa4raster/_native.pyi` — the type stub.
- `src/next_qa4raster/config/deprecations.py` — the legacy
  adapter's bbox handling.