"""Atomic zarr v3 writer for a per-dataset convert output.

The on-disk array layout (`time`, `lat`, `lon`, `gpi`, `<variable>`,
optional `<variable>_flag`), chunking, and the atomic tmp+rename
strategy are all pinned in `SPEC-convert.md` § On-Disk Layout and §
Code Style.
"""

from __future__ import annotations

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
        _create_array(
            root, "time", time_ns, chunks=(time_ns.shape[0],), attributes={"units": TIME_UNITS}
        )
        _create_array(root, "lat", lat, chunks=(n_p,), attributes={"units": "degrees"})
        _create_array(root, "lon", lon, chunks=(n_p,), attributes={"units": "degrees"})
        _create_array(root, "gpi", gpi, chunks=(n_p,), attributes={"units": "gpi_index"})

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


def array_names(values: dict[str, Any] | None, flags: dict[str, Any] | None = None) -> list[str]:
    """Public helpers / test inspection: names of arrays a write produces."""
    base = ["time", "lat", "lon", "gpi"] + (list(values) if values else [])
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
