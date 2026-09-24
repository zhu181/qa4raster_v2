"""Pair-aligned zarr writer (Task 13).

The writer is factored out of ``core.py`` so future ``ref-tests``
(Task 14) can exercise the same write path independently of the
multi-pair orchestrator. The orchestrator ``reference_driven``
itself does not depend on this module directly — it goes through
``align_one_pair`` in ``core.py`` — but the per-pair write logic
lives here for testability.

Public surface (SPEC-align.md § Aligned Zarr Shape, § Code Style):

- ``write_aligned_pair(reference_zarr, comparison_zarr, output,
  variable, window_hours)`` — write the pair-aligned zarr at
  ``output``; return the dict that goes into ``.q4r/alignment.json``.
  When the reference carries ``.q4r/land_mask.json`` (convert rev D
  sparse form), the sidecar is copied into the aligned store (rev B,
  per ADR-0031); a legacy dense reference simply carries no
  land_mask sidecar.

The atomic-write helper ``_publish`` mirrors the convert writer's
(``SPEC-convert.md`` § Code Style): POSIX ``os.replace`` is
atomic; on Windows we move the old store aside, publish the new
one, then delete the backup, restoring on failure.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import zarr

from next_qa4raster.align._nearest_indices import nearest_indices

#: Default chunk size along the time axis for the variable arrays
#: (``reference``, ``comparison``, optional ``comparison_flag``).
#: Matches the convert writer's choice (``SPEC-convert.md``).
VARIABLE_TIME_CHUNK = 365

#: Default chunk size along the pixel axis. Matches
#: ``convert``'s ``chunk_hint_pixels`` default of 256.
VARIABLE_PIXEL_CHUNK = 256

#: Sidecar filename for the sparse→full-grid mapping, copied from the
#: reference convert output into the aligned store (rev B, per
#: ADR-0031). The filename is pinned in ``SPEC-convert.md`` §
#: ".q4r/land_mask.json"; it is hard-coded here rather than imported
#: from the convert package because ``align`` consumes convert's
#: *zarr output*, not its Python package (no runtime dependency on
#: ``next_qa4raster_convert``).
LAND_MASK_FILENAME = "land_mask.json"


def _check_grid(reference_zarr: zarr.Group, comparison_zarr: zarr.Group) -> None:
    """Raise ``ValueError`` if the two input grids differ. Pair
    alignment only makes sense when the two datasets share the
    same grid (SPEC-align.md § Code Style)."""
    ref_lat = np.asarray(reference_zarr["lat"][:])
    cmp_lat = np.asarray(comparison_zarr["lat"][:])
    ref_lon = np.asarray(reference_zarr["lon"][:])
    cmp_lon = np.asarray(comparison_zarr["lon"][:])
    if not np.array_equal(ref_lat, cmp_lat):
        raise ValueError("Reference and comparison must share the same lat grid")
    if not np.array_equal(ref_lon, cmp_lon):
        raise ValueError("Reference and comparison must share the same lon grid")


def _pkg_version() -> str:
    from next_qa4raster import __version__

    return __version__


def _group_store_path(group: zarr.Group) -> Path:
    """Best-effort: return the filesystem path backing a zarr Group.

    zarr-python 3.x exposes ``LocalStore`` via ``group.store``; the
    path is on ``store.root``. Falls back to v2-style ``_path`` for
    backward-compatibility, but the primary path is ``store.root``.
    """
    store = getattr(group, "store", None)
    if store is None:
        return Path("")
    root = getattr(store, "root", None)
    if root is None:
        path = getattr(store, "_path", None) or getattr(store, "path", None)
        if path is None:
            return Path("")
        return Path(path)
    return Path(root)


def _write_alignment_sidecar(
    tmp: Path,
    *,
    reference_path: Path,
    comparison_path: Path,
    variable: str,
    window_hours: float,
    n_ref: int,
    n_cmp: int,
    n_matched: int,
    n_unmatched: int,
) -> None:
    """Write the ``.q4r/alignment.json`` and ``.q4r/inherits-from/``
    sidecars onto the freshly-published zarr group. The schema is
    pinned in ``SPEC-align.md`` § Aligned Zarr Shape."""
    q4r = tmp / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)

    payload = {
        "version": 1,
        "reference": str(Path(reference_path).resolve()),
        "comparison": str(Path(comparison_path).resolve()),
        "variable": variable,
        "window_hours": float(window_hours),
        "n_reference_timesteps": int(n_ref),
        "n_comparison_timesteps": int(n_cmp),
        "n_matched_rows": int(n_matched),
        "n_unmatched_rows": int(n_unmatched),
        "aligned_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "aligner_version": "next_qa4raster " + _pkg_version(),
    }
    (q4r / "alignment.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
    )

    inherits = q4r / "inherits-from"
    inherits.mkdir(parents=True, exist_ok=True)
    (inherits / "reference.txt").write_text(
        str(Path(reference_path).resolve()) + "\n", encoding="utf-8"
    )
    (inherits / "comparison.txt").write_text(
        str(Path(comparison_path).resolve()) + "\n", encoding="utf-8"
    )


def _copy_land_mask_sidecar(tmp: Path, reference_zarr: zarr.Group) -> bool:
    """Copy the reference's ``.q4r/land_mask.json`` into the aligned store.

    SPEC-align.md § "Sparse land-pixel form (rev B, per ADR-0031)":
    the aligned zarr carries a ``.q4r/land_mask.json`` sidecar that
    mirrors the reference convert output's sidecar so the analysis
    layer can map the sparse N axis back to full-grid coordinates.
    The copy is a no-op (returns ``False``) when the reference is the
    legacy dense form — no sidecar, nothing to copy, and the aligned
    output simply carries no land_mask sidecar either.
    """
    ref_root = _group_store_path(reference_zarr)
    if not ref_root:
        return False
    src = ref_root / ".q4r" / LAND_MASK_FILENAME
    if not src.exists():
        return False
    q4r = tmp / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, q4r / LAND_MASK_FILENAME)
    return True


def _publish(tmp: Path, output: Path) -> None:
    """Atomically move the finished `tmp` store into place at `output`.

    POSIX ``os.replace`` is atomic. On Windows a non-empty destination
    blocks ``os.replace`` (WinError 5), so we move the old store aside
    to a ``.old`` sibling, publish the new one, then delete the backup
    — restoring the old store if the publish fails.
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


def write_aligned_pair(
    reference_zarr: zarr.Group,
    comparison_zarr: zarr.Group,
    output: Path,
    variable: str,
    window_hours: float,
) -> dict:
    """Align one (reference, comparison) pair and write the result.

    Args:
        reference_zarr: an open zarr v3 group for the reference
            (time axis is the master clock).
        comparison_zarr: an open zarr v3 group for the comparison.
        output: filesystem path where the pair-aligned zarr is
            written. Created if missing; existing directories at
            this path cause a ``FileExistsError``.
        variable: name of the value array in both inputs (e.g.
            ``"soil_moisture"``).
        window_hours: ±tolerance in hours. ``0.0`` is allowed and
            selects exact timestamp matches only (SPEC-align.md
            Resolved Decisions OQ2).

    Returns:
        A dict suitable for the ``.q4r/alignment.json`` sidecar:
        ``{"n_reference_timesteps": ..., "n_comparison_timesteps":
        ..., "n_matched_rows": ..., "n_unmatched_rows": ...}``.

    Raises:
        ValueError: if the reference and comparison have
            different lat / lon arrays (different grids).
    """
    ref_time_ns = np.asarray(reference_zarr["time"][:]).astype("int64")
    cmp_time_ns = np.asarray(comparison_zarr["time"][:]).astype("int64")

    _check_grid(reference_zarr, comparison_zarr)

    win_ns = int(float(window_hours) * 3_600_000_000_000)
    best = nearest_indices(ref_time_ns, cmp_time_ns, win_ns)

    cmp_values = np.asarray(comparison_zarr[variable][:])  # (T_cmp, N)
    cmp_flag = (
        np.asarray(comparison_zarr[f"{variable}_flag"][:])
        if f"{variable}_flag" in comparison_zarr.array_keys()
        else None
    )

    n_ref = ref_time_ns.shape[0]
    n_pix = reference_zarr["lat"].shape[0]
    aligned_values = np.full((n_ref, n_pix), np.nan, dtype=np.float64)
    aligned_flag = np.zeros((n_ref, n_pix), dtype=np.uint8)

    valid = best >= 0
    if bool(valid.any()):
        aligned_values[valid] = cmp_values[best[valid]]
        if cmp_flag is not None:
            aligned_flag[valid] = cmp_flag[best[valid]]

    n_matched = int(valid.sum())
    n_unmatched = n_ref - n_matched

    output = Path(output)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=False)

    try:
        root = zarr.open_group(tmp, mode="w", zarr_format=3)

        # 1-D coordinate axes — copied verbatim from the reference.
        root.create_array(
            "time",
            data=reference_zarr["time"][:],
            chunks=(n_ref,),
            attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
        )
        root.create_array("lat", data=reference_zarr["lat"][:], chunks=(n_pix,))
        root.create_array("lon", data=reference_zarr["lon"][:], chunks=(n_pix,))
        root.create_array("gpi", data=reference_zarr["gpi"][:], chunks=(n_pix,))

        var_chunks = (
            min(n_ref, VARIABLE_TIME_CHUNK),
            min(n_pix, VARIABLE_PIXEL_CHUNK),
        )
        root.create_array(
            "reference",
            data=reference_zarr[variable][:],
            chunks=var_chunks,
        )
        root.create_array(
            "comparison",
            data=aligned_values,
            chunks=var_chunks,
        )
        if cmp_flag is not None:
            root.create_array(
                "comparison_flag",
                data=aligned_flag,
                chunks=var_chunks,
            )

        root.attrs["q4r_role"] = "align-pair"
        root.attrs["q4r_n_timesteps"] = n_ref
        root.attrs["q4r_n_pixels"] = n_pix

        _write_alignment_sidecar(
            tmp,
            reference_path=_group_store_path(reference_zarr),
            comparison_path=_group_store_path(comparison_zarr),
            variable=variable,
            window_hours=window_hours,
            n_ref=n_ref,
            n_cmp=cmp_time_ns.shape[0],
            n_matched=n_matched,
            n_unmatched=n_unmatched,
        )

        # Sparse land-pixel form (rev B, per ADR-0031): carry the
        # reference's .q4r/land_mask.json so the sparse N axis can be
        # mapped back to full-grid coordinates. No-op for a legacy
        # dense reference (no sidecar to copy).
        _copy_land_mask_sidecar(tmp, reference_zarr)

        _publish(tmp, output)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    return {
        "n_reference_timesteps": n_ref,
        "n_comparison_timesteps": cmp_time_ns.shape[0],
        "n_matched_rows": n_matched,
        "n_unmatched_rows": n_unmatched,
    }
