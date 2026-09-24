"""Preprocessed zarr writer (Task 41).

Writes the output store of SPEC-preprocess.md § Aligned Zarr Shape
(after preprocess): ``time``/``lat``/``lon``/``gpi``/
``reference``/``comparison`` (+ optional ``comparison_flag``), all
at their input ``(T, N)`` shape. Only ``comparison``'s *values*
differ from the aligned input — the grid, the reference column and
the quality flag are copied verbatim, because the preprocess step
does not own the matching decisions (``align`` does).

The atomic-write helper ``_publish`` mirrors ``align/writer.py``
(which mirrors ``convert``): POSIX ``os.replace`` is atomic; on
Windows a non-empty destination blocks it, so the old store is
moved aside, the new one published, then the backup deleted —
restoring the old store if the publish fails.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import zarr

__all__ = ["write_preprocessed_zarr"]

#: Chunk size along the time axis for the value arrays. Matches the
#: align / convert writers (SPEC-align.md § Code Style).
VARIABLE_TIME_CHUNK = 365

#: Chunk size along the pixel axis. Matches ``convert``'s
#: ``chunk_hint_pixels`` default of 256.
VARIABLE_PIXEL_CHUNK = 256


def _publish(tmp: Path, output: Path) -> None:
    """Atomically move the finished ``tmp`` store into place.

    POSIX ``os.replace`` is atomic. On Windows a non-empty
    destination blocks ``os.replace`` (WinError 5), so the old store
    is moved aside to a ``.old`` sibling, the new one published, then
    the backup deleted — restoring the old store if the publish
    fails. Mirrors ``next_qa4raster.align.writer._publish``.
    """
    if output.exists():
        backup = tmp.with_name(tmp.name + ".old")
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        os.replace(output, backup)
        try:
            os.replace(tmp, output)
        except BaseException:
            os.replace(backup, output)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    else:
        os.replace(tmp, output)


def _build_group(
    tmp: Path,
    *,
    time: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    reference: np.ndarray,
    comparison: np.ndarray,
    comparison_flag: np.ndarray | None,
) -> None:
    """Materialize the zarr v3 group at ``tmp``.

    Kept as a separate function so the group object (and the file
    handles behind its store) is released before the caller renames
    the directory — Windows refuses to rename a directory with open
    handles.
    """
    n_pix = int(np.shape(reference)[1])
    n_t = int(np.shape(reference)[0])
    var_chunks = (min(n_t, VARIABLE_TIME_CHUNK), min(n_pix, VARIABLE_PIXEL_CHUNK))

    root = zarr.open_group(tmp, mode="w", zarr_format=3)
    root.create_array(
        "time",
        data=time,
        chunks=(n_t,),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array("lat", data=lat, chunks=(n_pix,))
    root.create_array("lon", data=lon, chunks=(n_pix,))
    root.create_array("gpi", data=gpi, chunks=(n_pix,))
    root.create_array("reference", data=reference, chunks=var_chunks)
    root.create_array("comparison", data=comparison, chunks=var_chunks)
    if comparison_flag is not None:
        root.create_array("comparison_flag", data=comparison_flag, chunks=var_chunks)

    root.attrs["q4r_role"] = "preprocess-pair"
    root.attrs["q4r_n_timesteps"] = n_t
    root.attrs["q4r_n_pixels"] = n_pix


def write_preprocessed_zarr(
    output: Path,
    *,
    time: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    reference: np.ndarray,
    comparison: np.ndarray,
    comparison_flag: np.ndarray | None = None,
) -> Path:
    """Write the preprocessed pair zarr atomically at ``output``.

    Args:
        output: Destination path. Parent directories are created if
            absent. An existing store is replaced (the orchestrator
            owns the ``overwrite`` policy and has already agreed to
            the replacement by the time it calls this).
        time: 1-D int64 ns since Unix epoch, copied verbatim.
        lat: 1-D float64 degrees, copied verbatim.
        lon: 1-D float64 degrees, copied verbatim.
        gpi: 1-D int64 grid-point indices, copied verbatim.
        reference: 2-D float64 ``(T, N)``, copied verbatim.
        comparison: 2-D float64 ``(T, N)``, transformed.
        comparison_flag: Optional 2-D uint8 ``(T, N)``, copied
            verbatim. Absent in the input → absent in the output.

    Returns:
        The ``output`` path, on success.

    Raises:
        RuntimeError: the write failed partway. The exception
            carries a ``partial_outputs`` attribute listing the
            paths written before the failure (per
            SPEC-preprocess.md § Public Python Surface); the
            temporary store is removed best-effort.
    """
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    partial: list[str] = []
    try:
        tmp.mkdir(parents=True, exist_ok=False)
        partial.append(str(tmp))
        _build_group(
            tmp,
            time=time,
            lat=lat,
            lon=lon,
            gpi=gpi,
            reference=reference,
            comparison=comparison,
            comparison_flag=comparison_flag,
        )
        _publish(tmp, output)
    except Exception as exc:
        shutil.rmtree(tmp, ignore_errors=True)
        error = RuntimeError(
            f"Failed to write preprocessed zarr at {output}: {type(exc).__name__}: {exc}"
        )
        error.partial_outputs = list(partial)
        raise error from exc
    return output
