"""Regridding utilities for the convert layer.

Per SPEC-convert.md Resolved Decisions #6 (ADR-0031), `convert` is
responsible for re-gridding every input dataset onto the **SMAP 9 km
EASE-Grid 2.0** target grid. This module provides the regridding
primitives used by the vendored readers:

* ``bilinear_regrid`` — NSMC / ESA CCI (0.25° regular lat/lon grid)
  uses bilinear interpolation via ``scipy.ndimage.map_coordinates``.
* ``temporal_composite`` — FY-3 MWRI (daily GeoTIFF strips, swath
  geometry) uses temporal compositing: mean of all swath observations
  whose footprint overlaps the target pixel and whose observation time
  falls inside a configurable window.

The SMAP target grid coordinates (land-pixel lat/lon) are provided by
the caller (from :mod:`next_qa4raster_convert.grids.smap_grid`).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

try:
    from scipy.ndimage import map_coordinates
    from scipy.spatial import cKDTree
except ImportError as exc:  # pragma: no cover - scipy is a declared dep
    raise ImportError(
        "bilinear_regrid requires scipy; install with "
        "`pip install 'next-qa4raster-convert[geo-raster-file]'`"
    ) from exc


#: IUGG mean Earth radius, in kilometres. Used for the footprint-radius →
#: chord-length conversion in :func:`temporal_composite`.
_EARTH_RADIUS_KM = 6371.0088


def _unit_vectors(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    """Return an ``(n, 3)`` array of 3-D unit vectors for lat/lon points.

    Chord distance between two unit vectors is ``2·sin(θ/2)`` for angular
    separation ``θ``, so it is monotonic in great-circle distance and a
    KD-tree radius query on these vectors is exactly a haversine-radius
    query — without the ``(n_a × n_b)`` distance matrix.
    """
    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    lon = np.deg2rad(np.asarray(lon_deg, dtype=np.float64))
    cos_lat = np.cos(lat)
    return np.column_stack((cos_lat * np.cos(lon), cos_lat * np.sin(lon), np.sin(lat)))


def bilinear_regrid(
    src_values: np.ndarray,  # (T, src_H, src_W)
    src_lat: np.ndarray,  # (src_H,)
    src_lon: np.ndarray,  # (src_W,)
    dst_lat: np.ndarray,  # (n_land_pixels,)
    dst_lon: np.ndarray,  # (n_land_pixels,)
    *,
    order: int = 1,  # 1 = bilinear, 0 = nearest
    mode: str = "constant",
    cval: float = np.nan,
) -> np.ndarray:  # (T, n_land_pixels)
    """Bilinear interpolation from regular lat/lon grid to SMAP land pixels.

    Parameters
    ----------
    src_values : np.ndarray
        Source data of shape ``(T, src_H, src_W)``. The spatial dimensions
        must correspond to ``src_lat`` (rows, north→south) and ``src_lon``
        (columns, west→east).
    src_lat : np.ndarray
        1-D array of source latitude coordinates (length ``src_H``),
        monotonic decreasing (north to south) for the standard 0.25° grid.
    src_lon : np.ndarray
        1-D array of source longitude coordinates (length ``src_W``),
        monotonic increasing (west to east).
    dst_lat : np.ndarray
        1-D array of destination latitude coordinates (length ``n_land_pixels``).
    dst_lon : np.ndarray
        1-D array of destination longitude coordinates (length ``n_land_pixels``).
    order : int, optional
        Interpolation order (1 = bilinear, 0 = nearest). Default is 1.
    mode : str, optional
        How to handle points outside the source grid. Default ``"constant"``
        with ``cval=np.nan``.
    cval : float, optional
        Fill value for out-of-bounds points when ``mode="constant"``.
        Default is ``np.nan``.

    Returns
    -------
    np.ndarray
        Interpolated values of shape ``(T, n_land_pixels)``.

    Notes
    -----
    The source grid is assumed to be a regular lat/lon grid with pixel
    centres at the given coordinates. ``map_coordinates`` expects
    coordinates in *pixel index space* (0-based), so we convert the
    destination lat/lon to fractional pixel indices in the source grid.

    The source latitude axis is assumed to be **north-to-south** (decreasing
    values), which matches the NSMC / ESA CCI convention (lat_origin = 90,
    dy = -0.25). The conversion handles this by computing the fractional
    row index as ``(src_lat[0] - dst_lat) / (src_lat[0] - src_lat[1])``.
    """
    if src_values.ndim != 3:
        raise ValueError(f"src_values must be 3-D (T, H, W), got {src_values.shape}")
    if src_lat.ndim != 1 or src_lon.ndim != 1:
        raise ValueError("src_lat and src_lon must be 1-D")
    if dst_lat.shape != dst_lon.shape:
        raise ValueError("dst_lat and dst_lon must have the same shape")
    if src_values.shape[1] != src_lat.size:
        raise ValueError(f"src_values H={src_values.shape[1]} != src_lat size={src_lat.size}")
    if src_values.shape[2] != src_lon.size:
        raise ValueError(f"src_values W={src_values.shape[2]} != src_lon size={src_lon.size}")

    t, src_h, src_w = src_values.shape
    n_dst = dst_lat.size

    # Compute fractional pixel indices in the source grid for each
    # destination point. The source grid is regular, so this is a simple
    # affine transform from world (lat/lon) to pixel coordinates.
    #
    # Source grid: lat decreases north→south (e.g. 90, 89.75, 89.5, ...)
    #              lon increases west→east (e.g. -180, -179.75, ...)
    #
    # Pixel index (row) = (src_lat[0] - lat) / dy   where dy = src_lat[0] - src_lat[1] > 0
    # Pixel index (col) = (lon - src_lon[0]) / dx   where dx = src_lon[1] - src_lon[0] > 0

    dy = float(src_lat[0] - src_lat[1])  # positive (lat decreases)
    dx = float(src_lon[1] - src_lon[0])  # positive (lon increases)
    if dy <= 0 or dx <= 0:
        raise ValueError(
            "Source grid must be regular with dy > 0 (lat decreasing) and dx > 0 (lon increasing)"
        )

    # Fractional row indices (0 = first row at north edge)
    row_idx = (src_lat[0] - dst_lat) / dy
    # Fractional column indices (0 = first column at west edge)
    col_idx = (dst_lon - src_lon[0]) / dx

    # Stack as (2, n_dst) for map_coordinates: [row_coords, col_coords]
    coords = np.stack([row_idx, col_idx], axis=0)

    # Interpolate each time slice independently.
    # map_coordinates operates on the last two axes by default; we loop
    # over time to keep the code simple and avoid memory spikes.
    out = np.full((t, n_dst), np.nan, dtype=src_values.dtype)
    for i in range(t):
        out[i] = map_coordinates(
            src_values[i],
            coords,
            order=order,
            mode=mode,
            cval=cval,
            prefilter=False,  # input is not pre-filtered; we want exact bilinear
        )

    return out


def temporal_composite(
    swath_files: list[tuple[float, Path]],  # (obs_time_ns, file_path)
    dst_lat: np.ndarray,  # (n_land_pixels,)
    dst_lon: np.ndarray,  # (n_land_pixels,)
    window_ns: int,  # compositing window half-width in ns
    target_times_ns: np.ndarray,  # (T,) target timestamps
    *,
    reader_fn,  # callable(path) -> (lat, lon, data)
    # reader_fn returns (lat_2d, lon_2d, data_2d) where lat_2d/lon_2d are
    # the per-pixel lat/lon of the swath (2-D arrays matching data_2d),
    # and data_2d is the variable of interest (float32/float64).
) -> np.ndarray:  # (T, n_land_pixels)
    """Temporal compositing for FY-3 MWRI swath data onto SMAP land pixels.

    For each target timestamp and each SMAP land pixel, finds all swath
    observations whose footprint overlaps the pixel and whose observation
    time falls inside ``[target - window_ns, target + window_ns]``, then
    computes the mean. Returns NaN for pixels with no valid observations.

    Parameters
    ----------
    swath_files : list[(float, Path)]
        List of ``(observation_time_ns, file_path)`` tuples. The
        observation time is the nominal acquisition time for the swath
        file (e.g. orbit start time or granule midpoint).
    dst_lat, dst_lon : np.ndarray
        Target SMAP land-pixel coordinates (1-D, length ``n_land_pixels``).
    window_ns : int
        Temporal compositing window half-width in nanoseconds. Default
        per spec is 12 hours = 12 * 3600 * 1e9 ns.
    target_times_ns : np.ndarray
        Target timestamps (1-D, length ``T``) — the SMAP time axis.
    reader_fn : callable
        Function ``reader_fn(path) -> (lat_2d, lon_2d, data_2d)`` that
        reads a swath file and returns the per-pixel lat/lon grids and
        the variable data. ``lat_2d`` and ``lon_2d`` must have the same
        shape as ``data_2d``.

    Returns
    -------
    np.ndarray
        Composited values of shape ``(T, n_land_pixels)``.

    Notes
    -----
    Spatial matching uses a :class:`scipy.spatial.cKDTree` built on the
    swath pixels' 3-D unit vectors, queried with the chord length
    corresponding to ``footprint_km``. Chord distance is monotonic in
    great-circle distance, so this is exactly the haversine-radius test
    it replaced — just without materialising an
    ``(n_swath × n_dst)`` distance block, which at 1.6 M destination
    pixels and ~10⁵–10⁶ valid swath pixels per day cannot finish.
    """
    n_t = target_times_ns.size
    n_p = dst_lat.size
    if n_p != dst_lon.size:
        raise ValueError("dst_lat and dst_lon must have the same size")

    # Result array initialised to NaN
    result = np.full((n_t, n_p), np.nan, dtype=np.float64)

    # Destination points as 3-D unit vectors, computed once.
    dst_xyz = _unit_vectors(dst_lat, dst_lon)
    # Chord length for the footprint radius, **in unit-sphere units**
    # (the same units as ``_unit_vectors`` distances): c = 2·sin(θ/2)
    # with θ = r/R. Not the chord in kilometres — the tree is built on
    # unit vectors, so a kilometre value here would accept a 6371×
    # larger radius.
    footprint_km = 10.0
    chord = 2.0 * np.sin(footprint_km / (2.0 * _EARTH_RADIUS_KM))

    # For each target timestamp, collect swath files within the window
    for t_idx, target_time in enumerate(target_times_ns):
        t_min = target_time - window_ns
        t_max = target_time + window_ns

        # Filter swath files by time
        in_window = [(obs_t, path) for obs_t, path in swath_files if t_min <= obs_t <= t_max]
        if not in_window:
            continue  # all NaN for this timestamp

        # Accumulate sum and count for each destination pixel
        sums = np.zeros(n_p, dtype=np.float64)
        counts = np.zeros(n_p, dtype=np.int32)

        for _, path in in_window:
            try:
                swath_lat, swath_lon, swath_data = reader_fn(path)
            except Exception:
                # Skip unreadable files; they contribute nothing
                continue

            if swath_data.size == 0:
                continue

            # Flatten swath arrays for vectorised distance computation
            swath_lat_flat = swath_lat.ravel()
            swath_lon_flat = swath_lon.ravel()
            swath_data_flat = swath_data.ravel()

            # Mask valid (non-NaN) swath observations
            valid_mask = np.isfinite(swath_data_flat)
            if not np.any(valid_mask):
                continue
            swath_lat_flat = swath_lat_flat[valid_mask]
            swath_lon_flat = swath_lon_flat[valid_mask]
            swath_data_flat = swath_data_flat[valid_mask]

            # For each destination pixel, find swath pixels within the
            # footprint radius. SMAP 9 km pixels are much larger than the
            # FY-3 MWRI native resolution (~10 km at nadir, worse at
            # edges), so the threshold stays a generous 10 km.
            swath_xyz = _unit_vectors(swath_lat_flat, swath_lon_flat)
            tree = cKDTree(swath_xyz)
            # ``query_ball_point`` returns one index array per destination
            # pixel. Summing per neighbour list is O(total neighbours),
            # which is what makes 1.6 M destination pixels tractable.
            neighbours = tree.query_ball_point(dst_xyz, chord)
            counts_chunk = np.fromiter((len(nb) for nb in neighbours), dtype=np.int32, count=n_p)
            sums_chunk = np.fromiter(
                (float(swath_data_flat[nb].sum()) if nb else 0.0 for nb in neighbours),
                dtype=np.float64,
                count=n_p,
            )
            sums += sums_chunk
            counts += counts_chunk

        # Finalise mean for this timestamp
        valid = counts > 0
        result[t_idx, valid] = sums[valid] / counts[valid]

    return result


__all__ = [
    "bilinear_regrid",
    "temporal_composite",
]
