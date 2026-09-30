"""Atomic zarr v3 writer for a per-dataset convert output.

Two on-disk forms are supported (SPEC-convert.md rev D, per ADR-0031):

* ``write_dataset_zarr`` — **legacy dense form** (the v1 output
  shape). Writes ``time``, ``lat``, ``lon``, ``gpi``, ``<variable>``
  arrays + ``.q4r/{chunk_hint,source}.json`` sidecars. Retained
  behind the ``--dense`` CLI flag for legacy support (Task 37 brief).
* ``write_sparse_dataset_zarr`` — **sparse land-pixel form (the v1
  default after rev D)**. Adds the ``land_pixel_id`` 1-D ``int64``
  sparse-index array, trims ``lat``/``lon``/``gpi`` to the
  land-pixel subset, and writes the ``.q4r/land_mask.json`` sidecar
  per ``SPEC-convert.md`` § ".q4r/land_mask.json (NEW, per ADR-0031
  #7)".

The atomic tmp+rename strategy is shared between both writers — see
``_publish``. ``SPEC-convert.md` § Code Style pins the strategy; the
``os.replace`` rename is atomic on POSIX and best-effort on Windows
(``*.old`` shuffle restores the previous store on mid-publish
failure).
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import zarr

from next_qa4raster_convert import sidecars
from next_qa4raster_convert.config import ConvertConfig
from next_qa4raster_convert.errors import ConvertError

TIME_UNITS = "nanoseconds since 1970-01-01T00:00:00Z"

#: zarr chunk size along the time axis for the `<variable>` array.
#: (SPEC-convert.md: variable chunked `(min(T, 365), min(N, chunk))`).
VARIABLE_TIME_CHUNK = 365

#: ``units`` attribute for each axis array, pinned by
#: ``SPEC-convert.md`` § On-Disk Layout. Shared with `merge`, which
#: recreates the same arrays from the same inputs.
COORDINATE_UNITS: dict[str, str] = {
    "time": TIME_UNITS,
    "land_pixel_id": "full_grid_pixel_index",
    "lat": "degrees",
    "lon": "degrees",
    "gpi": "gpi_index",
}

#: Sidecar filename for the sparse→full-grid mapping (rev D, per
#: ADR-0031 #7). Sibling to ``chunk_hint.json`` + ``source.json``.
LAND_MASK_FILENAME = "land_mask.json"

#: Sidecar filename for the ISMN station table (rev D, per
#: ADR-0031 #8). Written **only** for ISMN convert outputs; sibling
#: to ``land_mask.json``.
ISMN_STATIONS_FILENAME = "ismn_stations.json"

#: Column order of the ``.q4r/ismn_stations.json`` ``rows`` table per
#: ``SPEC-convert.md`` § ".q4r/ismn_stations.json" (rev I #12 /
#: ADR-0044 — sensor-level). The rows are positional lists in this
#: order (JSON arrays), parallel to the zarr root's ``land_pixel_id`` /
#: ``lat`` / ``lon`` / ``gpi`` arrays. ``depth_from`` is the top of the
#: measured layer and ``depth_to`` the bottom (``depth_from ==
#: depth_to`` for point sensors); ``sensor_type`` mirrors
#: ``SensorId.instrument``.
ISMN_STATIONS_COLUMNS = [
    "land_pixel_id",
    "network",
    "depth_from",
    "depth_to",
    "sensor_type",
    "station_id",
    "lat",
    "lon",
    "original_timestamp_index",
]


def write_dataset_zarr(
    *,
    output_dir: Path,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    values: dict[str, np.ndarray],
    flags: dict[str, np.ndarray] | None = None,
    chunk_hint_pixels: int = 256,
    config: ConvertConfig | None = None,
    files: Sequence[Path] | None = None,
    members: dict[str, list[str]] | None = None,
    unreadable: Sequence[Path] | None = None,
) -> Path:
    """Atomically write a per-dataset zarr v3 group.

    Writes to ``<output>.tmp`` then renames, so a mid-write crash never
    leaves a half-written zarr. Returns the final output path.

    When ``files`` is supplied, the provenance sidecar's
    ``source_file_hashes`` map is scoped to that exact set instead of
    walking the full ``storage_path`` — keeps the first-run hash cost
    bounded by what was actually read. See
    ``tools/convert/src/next_qa4raster_convert/sidecars.py`` for the
    cache contract (SPEC-convert.md OQ3 = A).
    """
    if not values:
        raise ConvertError("no value arrays to write")
    n_t, n_p = next(iter(values.values())).shape
    for name, arr in values.items():
        if arr.shape != (n_t, n_p):
            raise ConvertError(
                f"value array {name!r} shape {arr.shape} != ({n_t}, {n_p})",
                context={"name": name},
            )
    if flags:
        for name, arr in flags.items():
            if arr.shape != (n_t, n_p):
                raise ConvertError(
                    f"flag array {name!r} shape {arr.shape} != ({n_t}, {n_p})",
                    context={"name": name},
                )

    output_dir = Path(output_dir)
    tmp = output_dir.with_name(output_dir.name + ".tmp")
    # Atomic cleanup: rmtree then mkdir is two operations and can race
    # with another convert process touching the same output_dir. Use
    # exist_ok=True for the mkdir; the rmtree + mkdir pair handles the
    # common "stale .tmp from a prior crash" case (rmtree removes it,
    # mkdir succeeds), and the race with a concurrent writer is
    # tolerated (the second mkdir succeeds; whoever finishes first
    # atomically renames their tmp to output_dir, and the second
    # rename clobbers — which is the same behavior the previous code
    # had on a fresh run, just without the FileExistsError trap).
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    try:
        root = zarr.open_group(tmp, mode="w", zarr_format=3)
        create_coordinate_arrays(root, time_ns=time_ns, lat=lat, lon=lon, gpi=gpi)

        var_chunks = (min(n_t, VARIABLE_TIME_CHUNK), min(n_p, int(chunk_hint_pixels)))
        for name, arr in values.items():
            _create_array(root, name, arr, chunks=var_chunks)
        if flags:
            for name, arr in flags.items():
                _create_array(root, name, arr, chunks=var_chunks)

        if config is not None:
            sidecars.write_sidecars(
                tmp,
                config,
                n_pixels=n_p,
                n_timesteps=n_t,
                converter_version="next_qa4raster_convert " + _version(),
                files=files,
                members=members,
                unreadable=unreadable,
            )
        else:
            _write_minimal_sidecars(tmp, n_t, n_p, chunk_hint_pixels)

        _write_q4r_attrs(root, n_t, n_p)

        _publish(tmp, output_dir)
    except Exception as exc:
        shutil.rmtree(tmp, ignore_errors=True)
        if isinstance(exc, ConvertError):
            raise
        raise ConvertError(
            "failed to write dataset zarr", context={"tmp": str(tmp), "detail": str(exc)}
        ) from exc

    return output_dir


def write_sparse_dataset_zarr(
    *,
    output_dir: Path,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    land_pixel_ids: np.ndarray,
    values: dict[str, np.ndarray],
    flags: dict[str, np.ndarray] | None = None,
    chunk_hint_pixels: int = 256,
    config: ConvertConfig | None = None,
    files: Sequence[Path] | None = None,
    land_mask_payload: dict[str, Any] | None = None,
    ismn_stations: list[list] | None = None,
    members: dict[str, list[str]] | None = None,
    unreadable: Sequence[Path] | None = None,
) -> Path:
    """Atomically write the sparse land-pixel form of a per-dataset zarr.

    Implements ``SPEC-convert.md`` § "Sparse land-pixel layout (rev
    D, per ADR-0031 #7)":

    * ``time`` — 1-D ``int64`` ns, single chunk of full ``T``.
    * ``land_pixel_id`` — 1-D ``int64``, sparse index into the SMAP
      full grid (length = ``N_land_pixels``).
    * ``lat``, ``lon``, ``gpi`` — 1-D, length = ``N_land_pixels``
      (only land pixels).
    * ``<variable>`` — 2-D ``float64`` of shape ``(T, N_land_pixels)``,
      NaN where missing.
    * ``<variable>_flag`` (optional) — 2-D ``uint8`` same shape.
    * ``.q4r/land_mask.json`` — sparse→full-grid mapping sidecar per
      ``SPEC-convert.md`` § ".q4r/land_mask.json".
    * ``.q4r/chunk_hint.json`` + ``.q4r/source.json`` — same as the
      dense form.

    All arrays share the ``units`` attributes pinned by
    ``SPEC-convert.md`` § On-Disk Layout. The atomic
    tmp+rename strategy is the same as the dense form
    (``_publish``).

    Parameters
    ----------
    land_pixel_ids
        1-D ``int64`` array of full-grid pixel indices that the
        sparse N axis indexes into. Length must equal ``len(lat)``
        and the second axis of every value / flag array.
    land_mask_payload
        Optional override for the ``.q4r/land_mask.json`` payload.
        When ``None`` (the default), the writer builds the payload
        from ``land_pixel_ids`` + the ``SMAP_GRID_NAME`` /
        ``SMAP_FULL_N_PIXELS`` constants in
        :mod:`next_qa4raster_convert.grids.smap_grid`. Tests pass
        custom payloads to assert specific sidecar shapes.
    ismn_stations
        Optional per-station row table (Task 39, rev D per
        ADR-0031 #8) — written to ``.q4r/ismn_stations.json`` and
        present **only** for ISMN convert outputs. One row per N
        entry, each a positional list in the
        ``ISMN_STATIONS_COLUMNS`` order, parallel to ``lat``/``lon``/
        ``gpi``. ``None`` (the default) for non-ISMN datasets: no
        sidecar is written. A row count different from the N axis
        raises :class:`ConvertError` (the parallel-array contract).
        numpy scalars in rows are coerced to Python scalars before
        serialisation.

    Raises
    ------
    ConvertError
        On shape mismatches or a mid-write failure.
    """
    if not values:
        raise ConvertError("no value arrays to write")
    n_t, n_p = next(iter(values.values())).shape
    if land_pixel_ids.shape[0] != n_p:
        raise ConvertError(
            "land_pixel_ids length must match the N axis",
            context={"land_pixel_ids_len": int(land_pixel_ids.shape[0]), "n_p": int(n_p)},
        )
    if lat.shape[0] != n_p or lon.shape[0] != n_p or gpi.shape[0] != n_p:
        raise ConvertError(
            "lat/lon/gpi length must match the N axis",
            context={
                "n_p": int(n_p),
                "lat_len": int(lat.shape[0]),
                "lon_len": int(lon.shape[0]),
                "gpi_len": int(gpi.shape[0]),
            },
        )
    if ismn_stations is not None and len(ismn_stations) != n_p:
        raise ConvertError(
            "ismn_stations rows must be parallel to the N axis",
            context={"n_rows": len(ismn_stations), "n_p": int(n_p)},
        )
    for name, arr in values.items():
        if arr.shape != (n_t, n_p):
            raise ConvertError(
                f"value array {name!r} shape {arr.shape} != ({n_t}, {n_p})",
                context={"name": name},
            )
    if flags:
        for name, arr in flags.items():
            if arr.shape != (n_t, n_p):
                raise ConvertError(
                    f"flag array {name!r} shape {arr.shape} != ({n_t}, {n_p})",
                    context={"name": name},
                )

    output_dir = Path(output_dir)
    tmp = output_dir.with_name(output_dir.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    try:
        root = zarr.open_group(tmp, mode="w", zarr_format=3)
        create_coordinate_arrays(
            root,
            time_ns=time_ns,
            lat=lat,
            lon=lon,
            gpi=gpi,
            land_pixel_ids=land_pixel_ids,
        )

        var_chunks = (min(n_t, VARIABLE_TIME_CHUNK), min(n_p, int(chunk_hint_pixels)))
        for name, arr in values.items():
            _create_array(root, name, arr, chunks=var_chunks)
        if flags:
            for name, arr in flags.items():
                _create_array(root, name, arr, chunks=var_chunks)

        # Sidecars: the two always-present + the sparse-only
        # ``land_mask.json``. Order is irrelevant for runtime — the
        # writers are all on the same JSON dict and the files are
        # independent — but we write ``land_mask.json`` first so it
        # is visible even if a later sidecar writer fails.
        _write_land_mask_json(
            tmp,
            land_pixel_ids,
            payload=land_mask_payload,
        )
        if ismn_stations is not None:
            _write_ismn_stations_json(tmp, ismn_stations)
        if config is not None:
            sidecars.write_sidecars(
                tmp,
                config,
                n_pixels=n_p,
                n_timesteps=n_t,
                converter_version="next_qa4raster_convert " + _version(),
                files=files,
                members=members,
                unreadable=unreadable,
            )
        else:
            _write_minimal_sidecars(tmp, n_t, n_p, chunk_hint_pixels)

        _write_q4r_attrs(root, n_t, n_p)

        _publish(tmp, output_dir)
    except Exception as exc:
        shutil.rmtree(tmp, ignore_errors=True)
        if isinstance(exc, ConvertError):
            raise
        raise ConvertError(
            "failed to write sparse dataset zarr",
            context={"tmp": str(tmp), "detail": str(exc)},
        ) from exc

    return output_dir


def create_coordinate_arrays(
    root: zarr.Group,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    land_pixel_ids: np.ndarray | None = None,
) -> None:
    """Create the 1-D axis arrays with their pinned ``units`` attributes.

    One definition shared by ``write_dataset_zarr``,
    ``write_sparse_dataset_zarr`` and ``merge``, so a merged store's
    coordinate metadata cannot drift from a one-shot convert's
    (SPEC-convert.md rev I #11 — a merged store must be
    indistinguishable downstream). ``land_pixel_ids`` is passed only by,
    and only for, the sparse land-pixel form.
    """
    n_p = int(lat.shape[0])
    _create_array(
        root,
        "time",
        time_ns,
        chunks=(time_ns.shape[0],),
        attributes={"units": COORDINATE_UNITS["time"]},
    )
    if land_pixel_ids is not None:
        _create_array(
            root,
            "land_pixel_id",
            land_pixel_ids,
            chunks=(n_p,),
            attributes={"units": COORDINATE_UNITS["land_pixel_id"]},
        )
    _create_array(root, "lat", lat, chunks=(n_p,), attributes={"units": COORDINATE_UNITS["lat"]})
    _create_array(root, "lon", lon, chunks=(n_p,), attributes={"units": COORDINATE_UNITS["lon"]})
    _create_array(root, "gpi", gpi, chunks=(n_p,), attributes={"units": COORDINATE_UNITS["gpi"]})


def write_q4r_attrs(root: zarr.Group, n_t: int, n_p: int) -> None:
    """Public entry point for the informational group attrs (`merge`)."""
    _write_q4r_attrs(root, n_t, n_p)


def publish_store(tmp: Path, output: Path) -> None:
    """Public entry point for the atomic tmp→output rename (`merge`)."""
    _publish(tmp, output)


def _write_land_mask_json(
    output_dir: Path,
    land_pixel_ids: np.ndarray,
    *,
    payload: dict[str, Any] | None = None,
) -> Path:
    """Write the ``.q4r/land_mask.json`` sidecar per ``SPEC-convert.md``.

    The schema is fixed:

    * ``version`` — integer (locked at 1 for v1).
    * ``target_grid`` — the canonical grid identifier
      (``"smap_9km_ease_grid_2"``).
    * ``n_full_pixels`` — the SMAP full-grid pixel count.
    * ``n_land_pixels`` — the SMAP land-pixel count (``len(land_pixel_ids)``).
    * ``land_pixel_ids`` — the sparse→full-grid index list.

    When ``payload`` is ``None`` (the default), the writer builds
    the payload from the grid constants in
    :mod:`next_qa4raster_convert.grids.smap_grid`. When supplied,
    the payload is used verbatim — tests pass synthetic payloads to
    assert specific shapes (e.g. the small 10×10 bbox subset used
    by the ref-tests smoke).

    Returns the path of the written file.
    """
    if payload is None:
        from next_qa4raster_convert.grids.smap_grid import (
            SMAP_FULL_N_PIXELS,
            SMAP_GRID_NAME,
            smap_land_mask_summary,
        )

        payload = smap_land_mask_summary()
        payload["land_pixel_ids"] = np.asarray(land_pixel_ids, dtype=np.int64).tolist()
        payload["n_land_pixels"] = int(land_pixel_ids.shape[0])
        payload["n_full_pixels"] = int(SMAP_FULL_N_PIXELS)
        payload["target_grid"] = SMAP_GRID_NAME
        payload["version"] = 1

    q4r = output_dir / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    sidecar = q4r / LAND_MASK_FILENAME
    sidecar.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return sidecar


def _write_ismn_stations_json(output_dir: Path, rows: list[list]) -> Path:
    """Write the ``.q4r/ismn_stations.json`` sidecar per ``SPEC-convert.md``.

    Present **only** for ISMN convert outputs (rev D, per ADR-0031
    #8). The schema is fixed and sensor-level (rev I #12, ADR-0044):

    * ``version`` — integer (locked at 1 for v1).
    * ``n_stations`` — the row count (== the N axis length; one row per
      sensor because ``grid()`` already assigns one ``stable_gpi`` per
      ``.stm`` file, so two same-band sensors of one station become two
      rows).
    * ``columns`` — the ``ISMN_STATIONS_COLUMNS`` order.
    * ``rows`` — one positional list per N entry, parallel to the
      zarr root's ``land_pixel_id`` / ``lat`` / ``lon`` / ``gpi``
      arrays. ``original_timestamp_index`` is ``-1`` when the station
      has no observation in the period.

    numpy scalars in rows are coerced to Python scalars so
    ``json.dumps`` serialises cleanly. Returns the written path.
    """
    coerced = [[v.item() if isinstance(v, np.generic) else v for v in row] for row in rows]
    payload = {
        "version": 1,
        "n_stations": len(coerced),
        "columns": ISMN_STATIONS_COLUMNS,
        "rows": coerced,
    }
    q4r = output_dir / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    sidecar = q4r / ISMN_STATIONS_FILENAME
    sidecar.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return sidecar


def _write_minimal_sidecars(tmp: Path, n_t: int, n_p: int, chunk_hint_pixels: int) -> None:
    """Sidecars when no full config is available (direct tests call write())."""
    from next_qa4raster_convert import chunk_hint as chunk_hint_mod

    q4r = tmp / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    hint = chunk_hint_mod.compute_chunk_hint(
        n_pixels=n_p, n_timesteps=n_t, pixels_per_chunk=chunk_hint_pixels
    )
    import json

    (q4r / "chunk_hint.json").write_text(json.dumps(hint, indent=2), encoding="utf-8")


def _write_q4r_attrs(root: zarr.Group, n_t: int, n_p: int) -> None:
    """Record informational group attrs; page the runtime never depends on."""
    root.attrs["q4r_n_timesteps"] = n_t
    root.attrs["q4r_n_pixels"] = n_p
    root.attrs["q4r_role"] = "convert-per-dataset"


def _version() -> str:
    from next_qa4raster_convert import __version__

    return __version__


def _publish(tmp: Path, output: Path) -> None:
    """Atomically move the finished `tmp` store into place at `output`.

    On POSIX, `os.replace` renames over an existing dir atomically. On
    Windows a non-empty destination blocks `os.replace` (WinError 5),
    so we first move the old store aside to a `.old` sibling, publish
    the new one, then delete the backup — restoring the old store if
    the publish fails. Best-effort atomic (SPEC-convert.md § Code
    Style): an interruption between the two renames leaves the old
    store recoverable under `.old`.
    """
    if output.exists():
        backup = tmp.with_name(tmp.name + ".old")
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        os.replace(output, backup)  # move old out of the way
        try:
            os.replace(tmp, output)
        except BaseException:
            os.replace(backup, output)  # restore on failure
            raise
        shutil.rmtree(backup, ignore_errors=True)
    else:
        os.replace(tmp, output)


def array_names(
    values: dict[str, Any] | None,
    flags: dict[str, Any] | None = None,
    *,
    sparse: bool = False,
) -> list[str]:
    """Public helpers / test inspection: names of arrays a write produces.

    ``sparse=True`` adds the ``land_pixel_id`` array to the list
    (the sparse form always carries it).
    """
    base = ["time", "lat", "lon", "gpi"]
    if sparse:
        base.append("land_pixel_id")
    base.extend(list(values) if values else [])
    if flags:
        base.extend(flags)
    return base


def _create_array(
    root: zarr.Group,
    name: str,
    data: np.ndarray,
    *,
    chunks: tuple[int, ...],
    attributes: dict[str, Any] | None = None,
) -> None:
    """Create a zarr v3 array with the given data, chunks, and attributes.

    `create_array` is the zarr-python 3.x API (v2's `create_dataset`
    was removed); the attribute argument is `attributes` (not `attrs`).
    """
    root.create_array(
        name,
        data=data,
        chunks=chunks,
        attributes=attributes or None,
    )
