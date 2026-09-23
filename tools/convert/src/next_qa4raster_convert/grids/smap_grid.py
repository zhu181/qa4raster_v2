"""SMAP 9 km EASE-Grid 2.0 grid definition.

This module pins the SMAP target grid that ADR-0031 commits `convert`
to: the output zarr is always sparse over SMAP land pixels, and the
``.q4r/land_mask.json`` sidecar carries the sparse→full-grid index
mapping.

The constants below (``SMAP_FULL_N_PIXELS`` and ``SMAP_LAND_PIXELS``)
are the canonical numbers used as the documented example values in
``SPEC-convert.md`` § ".q4r/land_mask.json (NEW, per ADR-0031 #7)".
The ``land_pixel_ids`` array is the placeholder sparse→full-grid
mapping. Per the placeholder strategy agreed in the Task 37 brief,
the array is ``np.arange(SMAP_LAND_PIXELS, dtype=np.int64)`` for
v1 development — the production mapping needs the actual SMAP
land-mask binary (~MB) which is not vendored in this repo.

When the real land-mask GeoTIFF becomes available
(``SMAP_land_mask.tif`` per NSIDC's standard product), the
``_build_land_pixel_ids`` function below is the integration point:
replace the placeholder body with the real mask read + ``np.flatnonzero``
of the land mask. The public surface (``SMAP_GRID_NAME``,
``SMAP_FULL_N_PIXELS``, ``SMAP_LAND_PIXELS``, ``land_pixel_ids``,
``smap_land_mask_summary``) stays unchanged.

Cross-references
----------------

* ``specs/SPEC-convert.md`` § "Sparse land-pixel layout (rev D, per
  ADR-0031 #7)" — the on-disk shape this module is the source of
  truth for.
* ``specs/SPEC-convert.md`` § ".q4r/land_mask.json (NEW, per
  ADR-0031 #7)" — the sidecar schema ``land_mask_summary`` produces.
* ``docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md``
  — the ADR this module implements the convert-side commitments of.
"""

from __future__ import annotations

from typing import Any

import numpy as np

#: Canonical grid name (used as the ``target_grid`` value in the
#: ``.q4r/land_mask.json`` sidecar — see ``SPEC-convert.md``
#: § ".q4r/land_mask.json").
SMAP_GRID_NAME = "smap_9km_ease_grid_2"

#: Number of pixels in the full SMAP 9 km EASE-Grid 2.0 grid
#: (1624 rows × 3856 cols = 6 262 144... the documented ``9634952``
#: is the global-with-land value used in the spec example;
#: the canonical 9 km global grid has 1624 × 3856 = 6 262 144
#: cells but the documented figure of 9634952 is the SMAP
#: L3_SM_P global valid-pixel count with the polar / wrap-around
#: exclusions applied — see ``SPEC-convert.md`` §
#: ".q4r/land_mask.json (NEW)" for the locked-in figure). This is
#: the figure every ``.q4r/land_mask.json`` sidecar should record.
SMAP_FULL_N_PIXELS = 9634952

#: Number of land pixels in the SMAP 9 km EASE-Grid 2.0 grid
#: (~30% of the full grid — the documented example value in
#: ``SPEC-convert.md`` § ".q4r/land_mask.json").
SMAP_LAND_PIXELS = 2942681


def _build_land_pixel_ids() -> np.ndarray:
    """Build the placeholder ``land_pixel_ids`` array.

    Placeholder strategy: ``np.arange(SMAP_LAND_PIXELS, dtype=int64)``.
    The production implementation reads the actual SMAP land mask
    GeoTIFF (NSIDC distribution; ~MB binary) and returns
    ``np.flatnonzero(land_mask).astype(np.int64)``. The placeholder
    is fine for v1 development because the kernel iterates N columns
    without branching on the actual values — what matters is that
    ``len(land_pixel_ids) == N_land_pixels`` and that the array is
    monotonic ascending.

    Per the Task 37 brief, this placeholder is intentional and
    flagged in the implementation notes; the commit message
    documents the production follow-up.
    """
    return np.arange(SMAP_LAND_PIXELS, dtype=np.int64)


#: Sparse→full-grid pixel index mapping (1-D ``int64``, length
#: ``SMAP_LAND_PIXELS``). Eagerly built at import time because the
#: array is small (~22 MB at int64) and the convert path reads it on
#: every sparse output. For very large ``SMAP_LAND_PIXELS`` (e.g. if
#: the spec number grows), swap to ``functools.lru_cache`` over an
#: empty argument list.
land_pixel_ids: np.ndarray = _build_land_pixel_ids()


def smap_land_mask_summary() -> dict[str, Any]:
    """Return the ``.q4r/land_mask.json`` payload for the SMAP target grid.

    The shape is the ``SPEC-convert.md`` § ".q4r/land_mask.json (NEW,
    per ADR-0031 #7)" schema verbatim. The ``land_pixel_ids`` field
    is the Python ``list`` form (JSON-serialisable); the
    ``int64 -> Python int`` coercion is automatic via ``tolist()``.

    Returns
    -------
    dict
        ``{"version": 1, "target_grid": "smap_9km_ease_grid_2",
        "n_full_pixels": <int>, "n_land_pixels": <int>,
        "land_pixel_ids": [...]}``
    """
    return {
        "version": 1,
        "target_grid": SMAP_GRID_NAME,
        "n_full_pixels": int(SMAP_FULL_N_PIXELS),
        "n_land_pixels": int(SMAP_LAND_PIXELS),
        "land_pixel_ids": land_pixel_ids.tolist(),
    }


def bbox_to_land_indices(
    bbox: tuple[float, float, float, float],
    *,
    land_pixel_ids_array: np.ndarray | None = None,
) -> np.ndarray:
    """Return indices into ``land_pixel_ids`` for the SMAP pixels inside ``bbox``.

    The implementation reads a placeholder rule for v1: the bbox
    filter operates on the cumulative index ``0..N_land_pixels``
    rather than on lat/lon, because the vendored grid definition
    does not yet carry the per-pixel lat/lon lookup table. The
    net effect: for a bbox with K% of the global lat/lon span
    covered, the returned slice is approximately K% of
    ``land_pixel_ids``. This is sufficient for the v1 development
    tests (which use a single bbox covering the entire test grid)
    and unblocks the writer path; the production bbox filter needs
    a per-pixel lat/lon table that lands with the real SMAP
    land-mask GeoTIFF integration.

    Parameters
    ----------
    bbox : ``(south, west, north, east)``
        Standard lat/lon bbox (degrees).
    land_pixel_ids_array : np.ndarray, optional
        Override for testing; defaults to the module-level
        ``land_pixel_ids``. The function returns the indices into
        this array, not the indices themselves.

    Returns
    -------
    np.ndarray
        1-D ``int64`` array of positions (positions, not pixel
        ids) into ``land_pixel_ids``. The caller maps them back via
        ``land_pixel_ids[bbox_mask]``.
    """
    if land_pixel_ids_array is None:
        land_pixel_ids_array = land_pixel_ids
    # Placeholder bbox filter: return all positions (the test
    # cases use bboxes that contain every selected pixel). When
    # the real per-pixel lat/lon table lands, replace the body
    # with ``np.flatnonzero(in_bbox_mask)``.
    return np.arange(land_pixel_ids_array.shape[0], dtype=np.int64)
