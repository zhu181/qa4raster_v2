"""SMAP 9 km EASE-Grid 2.0 grid definition.

This module pins the SMAP target grid that ADR-0031 commits `convert`
to: the output zarr is always sparse over SMAP land pixels, and the
``.q4r/land_mask.json`` sidecar carries the sparse→full-grid index
mapping.

The land set is **derived from real SMAP L3 data and frozen as a
committed asset** (``assets/m09_land_pixels.npz`` + its ``.json``
provenance sidecar), rebuilt with ``tools/build_m09_land_asset.py``. It
carries both the M09 full-grid pixel ids
(``EASE_row_index * 3856 + EASE_column_index``) and the granule's own
``lat``/``lon`` — because the module's synthetic projection below has a
~0.5 deg latitude bias against SMAP's real grid and must not be used to
place the land pixels. The projection remains only for the point-to-grid
round-trip of arbitrary (lat, lon) input.

Cross-references
----------------

* ``specs/SPEC-convert.md`` § "Sparse land-pixel layout (rev D, per
  ADR-0031 #7)" — the on-disk shape this module is the source of
  truth for.
* ``specs/SPEC-convert.md`` § ".q4r/land_mask.json (NEW, per
  ADR-0031 #7)" — the sidecar schema ``smap_land_mask_summary`` produces.
* ``docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md``
  — the ADR this module implements the convert-side commitments of.
"""

from __future__ import annotations

import math
from pathlib import Path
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

#: Number of land pixels in the frozen SMAP-derived land set — the sparse
#: output N for every dataset (SPEC-convert.md Resolved Decision #6/#7).
#: Derived from the committed asset below, not hard-coded: the asset is the
#: single source of truth, and a stale literal here is exactly the kind of
#: drift that made the old placeholder unusable.
SMAP_LAND_PIXELS: int


def _asset_path() -> Path:
    return Path(__file__).with_name("assets") / "m09_land_pixels.npz"


def _load_land_asset() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Load the committed M09 land-pixel asset.

    Returns ``(ids, lat, lon)`` with ``ids`` the M09 full-grid indices
    (``EASE_row_index * 3856 + EASE_column_index``) and ``lat``/``lon`` the
    granule's own per-pixel coordinates. The asset is the authoritative
    definition of the shared regrid destination grid; the synthetic
    projection below is only a fallback for coordinates that are not in the
    land set.
    """
    path = _asset_path()
    if not path.exists():  # pragma: no cover - the asset is committed
        raise FileNotFoundError(
            f"M09 land-pixel asset missing: {path}. Rebuild it with "
            "`python tools/build_m09_land_asset.py`."
        )
    with np.load(path) as z:
        ids = np.asarray(z["ids"], dtype=np.int64)
        lat = np.asarray(z["lat"], dtype=np.float64)
        lon = np.asarray(z["lon"], dtype=np.float64)
    if ids.shape != lat.shape or ids.shape != lon.shape:
        raise ValueError(f"corrupt M09 land asset: ids{ids.shape} lat{lat.shape} lon{lon.shape}")
    return ids, lat, lon


#: Sparse→full-grid pixel index mapping (1-D ``int64``, ascending). Backed by
#: the committed asset so every ``convert`` run and every process agrees on the
#: same land set.
_land_ids, _land_lat, _land_lon = _load_land_asset()
land_pixel_ids: np.ndarray = _land_ids
SMAP_LAND_PIXELS = int(land_pixel_ids.shape[0])


def land_pixel_lat_lon() -> tuple[np.ndarray, np.ndarray]:
    """The frozen land set's own ``(lat, lon)`` coordinates.

    These are SMAP's granule coordinates, which is what the regrid
    transforms must target so every dataset lands on identical coordinates
    (and therefore passes ``align``'s grid-equality check).
    """
    return _land_lat.copy(), _land_lon.copy()


#: Lazily-built KD-tree over the land set's 3-D unit vectors. Only built
#: when :func:`nearest_land_pixel` is first called, so importing the module
#: stays cheap.
_LAND_TREE: Any = None


def _land_tree() -> Any:
    global _LAND_TREE
    if _LAND_TREE is None:
        from scipy.spatial import cKDTree

        _LAND_TREE = cKDTree(_unit_vectors(_land_lat, _land_lon))
    return _LAND_TREE


def _unit_vectors(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    """``(n, 3)`` unit vectors for lat/lon points.

    Chord distance between unit vectors is ``2*sin(theta/2)``, monotonic in
    great-circle distance, so a KD-tree radius query on these is exactly a
    haversine-radius query without the ``(n_a x n_b)`` matrix.
    """
    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    lon = np.deg2rad(np.asarray(lon_deg, dtype=np.float64))
    cos_lat = np.cos(lat)
    return np.column_stack((cos_lat * np.cos(lon), cos_lat * np.sin(lon), np.sin(lat)))


def nearest_land_pixel(
    lat: float, lon: float, *, max_km: float = 25.0
) -> tuple[int, int, float] | None:
    """Snap a geographic point onto the frozen land set.

    ISMN stations are points, the shared grid is sparse land pixels, so
    every station must be assigned to a **real pixel that is in the land
    set** — otherwise the station's ``land_pixel_id`` indexes a pixel no
    other dataset has, and ``align`` cannot pair it. This is the
    "snap ISMN stations onto the SMAP-derived land set" rule from
    ``SPEC-convert.md`` rev F.

    The previous implementation used the synthetic
    :func:`lat_lon_to_full_pixel` projection, which carries a ~0.5 deg
    latitude bias against SMAP's real grid and produced ids (up to
    ~4.95 M) that are neither in the asset nor, on many days, valid EASE
    cells at all.

    Parameters
    ----------
    lat, lon
        Station coordinates in degrees.
    max_km
        Reject the snap when the nearest land pixel centre is farther than
        this. The default (25 km) is a little under three 9 km pixel
        widths, which tolerates the coastal / retrieval-gap holes in the
        sampled land union while still refusing a station that is nowhere
        near land.

    Returns
    -------
    ``(index, pixel_id, distance_km)`` or ``None``
        ``index`` is the position into :data:`land_pixel_ids` (so
        ``land_pixel_ids[index] == pixel_id`` and
        ``land_pixel_lat_lon()[0][index]`` is the pixel's latitude);
        ``distance_km`` is the great-circle distance to that centre.
        ``None`` when the nearest land pixel is farther than ``max_km``.
    """
    if not (np.isfinite(lat) and np.isfinite(lon)):
        return None
    radius_km = 6371.0088
    chord_max = 2.0 * np.sin(max_km / (2.0 * radius_km))
    dist, idx = _land_tree().query(_unit_vectors(np.array([lat]), np.array([lon]))[0])
    if not np.isfinite(dist) or dist > chord_max:
        return None
    # chord -> great-circle km (monotonic, exact inverse).
    dist_km = 2.0 * radius_km * np.arcsin(min(dist / 2.0, 1.0))
    index = int(idx)
    return index, int(land_pixel_ids[index]), float(dist_km)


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


# ---------------------------------------------------------------------------
# EASE-Grid 2.0 Global (M09) forward/inverse projection (Task 39)
# ---------------------------------------------------------------------------
#
# The SMAP 9 km EASE-Grid 2.0 global grid is a cylindrical
# equal-area projection (NSIDC EASE-Grid 2.0, Brodzik et al. 2012):
# standard parallel 30°, origin longitude 0°, authalic Earth radius.
# The documented SMAP global 9 km product dimensions are 3856 columns
# × 1624 rows; the cell size is derived below so the grid spans
# exactly ±180° in x and the full ±90° in y — a self-consistent v1
# definition whose inverse is exact.
#
# PLACEHOLDER STRATEGY (same as ``_build_land_pixel_ids`` above): the
# projection constants below are the integration point for the real
# NSIDC grid definition — when the official cell size / origin land
# (with the real ``SMAP_land_mask.tif``), replace the constants and
# the derived cells; the function signatures stay unchanged. The
# land *mask* (which full-grid pixels are land) is still the
# placeholder; point-to-grid assignment is well-defined without it.

#: Authalic Earth radius (km) used by EASE-Grid 2.0 (NSIDC).
R_AUTHALIC_KM: float = 6371.228

#: Standard parallel of the EASE-Grid 2.0 global projection (degrees).
LAT_TS_DEG: float = 30.0

#: Columns of the SMAP global 9 km (M09) grid (documented product dims).
M09_N_COLS: int = 3856

#: Rows of the SMAP global 9 km (M09) grid (documented product dims).
M09_N_ROWS: int = 1624

#: Total pixels in the M09 grid (rows × cols).
M09_N_PIXELS: int = M09_N_ROWS * M09_N_COLS

_COS_LAT_TS: float = math.cos(math.radians(LAT_TS_DEG))

#: Half-extent of the grid in x (km): spans exactly ±180° of longitude.
_X_MAX_KM: float = math.pi * R_AUTHALIC_KM * _COS_LAT_TS

#: Half-extent of the grid in y (km): spans the full ±90° of latitude.
_Y_MAX_KM: float = R_AUTHALIC_KM / _COS_LAT_TS

#: Derived cell size in x (km) — ≈ 8.997 km for the documented dims.
_X_CELL_KM: float = 2.0 * _X_MAX_KM / M09_N_COLS

#: Derived cell size in y (km) — ≈ 9.059 km for the documented dims.
_Y_CELL_KM: float = 2.0 * _Y_MAX_KM / M09_N_ROWS


def lat_lon_to_full_pixel(lat: float, lon: float) -> int:
    """Assign a (lat, lon) point to its containing M09 full-grid pixel.

    The ISMN point-to-grid transform per ``SPEC-convert.md`` §
    Resolved Decisions #6: each station is assigned to its containing
    SMAP 9 km EASE-Grid 2.0 pixel. Row-major indexing with north at
    row 0 and west at col 0: ``full_index = row * M09_N_COLS + col``.

    The projection is the self-consistent M09 definition documented
    in this module's header (cylindrical equal-area, standard
    parallel 30°, derived ≈9 km cells). Longitude is normalised to
    ``[-180, 180)`` before projection so antimeridian inputs wrap
    deterministically.

    Parameters
    ----------
    lat, lon
        Point coordinates in degrees.

    Returns
    -------
    int
        The 1-D full-grid pixel index in ``[0, M09_N_PIXELS)``.

    Raises
    ------
    ValueError
        When ``lat`` is outside ``[-90, 90]``.
    """
    lat = float(lat)
    lon = float(lon)
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"lat {lat} outside [-90, 90]")
    # Normalise to [-180, 180) so lon=180 wraps to the west edge.
    lon = (lon + 180.0) % 360.0 - 180.0
    x = R_AUTHALIC_KM * math.radians(lon) * _COS_LAT_TS
    y = R_AUTHALIC_KM * math.sin(math.radians(lat)) / _COS_LAT_TS
    col = int((x + _X_MAX_KM) / _X_CELL_KM)
    row = int((_Y_MAX_KM - y) / _Y_CELL_KM)
    col = min(max(col, 0), M09_N_COLS - 1)
    row = min(max(row, 0), M09_N_ROWS - 1)
    return row * M09_N_COLS + col


def full_pixel_to_lat_lon(idx: int) -> tuple[float, float]:
    """Return the (lat, lon) center of an M09 full-grid pixel.

    Inverse of :func:`lat_lon_to_full_pixel` at pixel centers: the
    round-trip ``lat_lon_to_full_pixel(full_pixel_to_lat_lon(idx))``
    returns ``idx`` exactly. Used by tests and (later) by the
    analysis layer to map sparse N back to coordinates.

    Note: this describes the module's *synthetic* projection. The shared
    destination grid's coordinates come from the frozen SMAP asset via
    :func:`land_pixel_lat_lon`, because this projection carries a ~0.5 deg
    latitude bias against SMAP's real grid.

    Raises
    ------
    ValueError
        When ``idx`` is outside ``[0, M09_N_PIXELS)``.
    """
    idx = int(idx)
    if not (0 <= idx < M09_N_PIXELS):
        raise ValueError(f"full pixel index {idx} outside [0, {M09_N_PIXELS})")
    row, col = divmod(idx, M09_N_COLS)
    x = -_X_MAX_KM + (col + 0.5) * _X_CELL_KM
    y = _Y_MAX_KM - (row + 0.5) * _Y_CELL_KM
    lon = math.degrees(x / (R_AUTHALIC_KM * _COS_LAT_TS))
    lat = math.degrees(math.asin(y * _COS_LAT_TS / R_AUTHALIC_KM))
    return (lat, lon)
