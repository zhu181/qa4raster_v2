"""Grid definitions for `convert`.

Each grid module under this package pins the on-disk constants for
one target grid (``SMAP 9 km EASE-Grid 2.0`` today; future grids land
as new modules per `SPEC-convert.md` § Resolved Decisions #6). The
surface is deliberately tiny — constants + a small accessor — so
the writer can resolve a target grid without taking on a per-grid
dependency.

Public surface (re-exported):

* :data:`SMAP_GRID_NAME` — the canonical SMAP target grid identifier
  (matches the ``target_grid`` field in ``.q4r/land_mask.json``).
* :data:`SMAP_FULL_N_PIXELS` — the SMAP full-grid pixel count.
* :data:`SMAP_LAND_PIXELS` — the SMAP land-pixel count (== sparse
  output N).
* :data:`land_pixel_ids` — 1-D ``int64`` array of full-grid pixel
  indices for the SMAP land pixels (sparse → full-grid mapping).
* :func:`smap_land_mask_summary` — produce the documented
  ``.q4r/land_mask.json`` payload.
* :func:`bbox_to_land_indices` — slice the SMAP land-pixel array
  for a given lat/lon bbox.
* :func:`bilinear_regrid` — bilinear interpolation from regular
  lat/lon grid to SMAP land pixels (NSMC / ESA CCI).
* :func:`temporal_composite` — temporal compositing from FY-3 MWRI
  swath strips to SMAP land pixels.
"""

from next_qa4raster_convert.grids.regrid import (
    bilinear_regrid,
    temporal_composite,
)
from next_qa4raster_convert.grids.smap_grid import (
    SMAP_FULL_N_PIXELS,
    SMAP_GRID_NAME,
    SMAP_LAND_PIXELS,
    bbox_to_land_indices,
    land_pixel_ids,
    smap_land_mask_summary,
)

__all__ = [
    "SMAP_FULL_N_PIXELS",
    "SMAP_GRID_NAME",
    "SMAP_LAND_PIXELS",
    "bbox_to_land_indices",
    "bilinear_regrid",
    "land_pixel_ids",
    "smap_land_mask_summary",
    "temporal_composite",
]
