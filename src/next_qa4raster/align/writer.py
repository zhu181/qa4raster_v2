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
from next_qa4raster.align._spatial_join import spatial_index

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


#: ``.q4r/alignment.json`` ``spatial_mapping`` value for a pair whose
#: grids are bit-identical (rev C, per ADR-0036). The positional path.
SPATIAL_MODE_IDENTICAL_GRID = "identical-grid"

#: ``.q4r/alignment.json`` ``spatial_mapping`` value for a pair resolved
#: by exact ``land_pixel_id`` join (rev C, per ADR-0036).
SPATIAL_MODE_LAND_PIXEL_ID = "land_pixel_id"

#: The comparison-side key used for the spatial join.
LAND_PIXEL_ID_ARRAY = "land_pixel_id"


def _resolve_spatial_columns(
    reference_zarr: zarr.Group,
    comparison_zarr: zarr.Group,
) -> tuple[np.ndarray, str]:
    """Return ``(cmp_col_index, mode)`` mapping each **reference**
    column to the **comparison** column that supplies its values.

    Three exhaustive branches (``SPEC-align.md`` rev C § Spatial
    identity resolution, per ADR-0036):

    1. ``lat`` **and** ``lon`` bit-identical → positional: column *k*
       ↔ column *k*. The satellite × satellite path, unchanged from
       rev B and deliberately checked first so rev C cannot perturb it.
    2. Grids differ **and** both sides carry ``land_pixel_id`` → exact
       id join. Entry ``k`` is the comparison column whose pixel id
       equals ``reference.land_pixel_id[k]``, or ``-1`` when the
       reference has a pixel the comparison lacks (that column becomes
       all-NaN; it is not an error).
    3. Grids differ **and** either side lacks ``land_pixel_id`` → the
       rev-B ``ValueError``, retained with byte-identical messages so a
       genuinely incompatible pair stays a loud failure rather than
       silently producing a NaN-filled store.

    The mode is **detected, never configured**: every input pair lands
    in exactly one branch, so there is no way for a caller to assert a
    mode the data does not support.

    Raises:
        ValueError: in branch 3 only, with the same message rev B
            raised.
    """
    ref_lat = np.asarray(reference_zarr["lat"][:])
    cmp_lat = np.asarray(comparison_zarr["lat"][:])
    ref_lon = np.asarray(reference_zarr["lon"][:])
    cmp_lon = np.asarray(comparison_zarr["lon"][:])

    # Branch 1 — positional. Checked first, on purpose.
    if np.array_equal(ref_lat, cmp_lat) and np.array_equal(ref_lon, cmp_lon):
        return np.arange(ref_lat.shape[0], dtype=np.int64), SPATIAL_MODE_IDENTICAL_GRID

    # Branch 3 — no usable join key: keep rev B's loud failure, in the
    # same lat-then-lon order, so existing callers and tests match.
    can_join = LAND_PIXEL_ID_ARRAY in reference_zarr.array_keys() and (
        LAND_PIXEL_ID_ARRAY in comparison_zarr.array_keys()
    )
    if not can_join:
        if not np.array_equal(ref_lat, cmp_lat):
            raise ValueError("Reference and comparison must share the same lat grid")
        raise ValueError("Reference and comparison must share the same lon grid")

    # Branch 2 — exact land_pixel_id join.
    return (
        spatial_index(
            np.asarray(reference_zarr[LAND_PIXEL_ID_ARRAY][:]),
            np.asarray(comparison_zarr[LAND_PIXEL_ID_ARRAY][:]),
        ),
        SPATIAL_MODE_LAND_PIXEL_ID,
    )


def _gather_columns(zarr_arr, need: np.ndarray) -> np.ndarray:
    """Read ``zarr_arr`` restricted to the columns in ``need``.

    ``need`` must be a sorted 1-D array of column indices, all valid.
    Returns an ``(T, need.size)`` array whose column ``j`` is column
    ``need[j]`` of ``zarr_arr``.

    Reads a whole column-chunk at a time and keeps only the requested
    columns out of it, so the bytes handed to NumPy are the bytes a full
    read would have produced -- the result is bit-identical, not merely
    close. Reading chunk-at-a-time is what makes the saving: these stores
    chunk ``(T, 256)``, so a handful of scattered pixels costs whole
    256-column blocks, not single-column reads.

    Only the column axis is gathered. These stores put the entire time
    axis in one chunk row, so selecting rows would not avoid reading
    anything.
    """
    n_time, n_cols = zarr_arr.shape
    chunk_cols = int(zarr_arr.chunks[1])
    out = np.empty((n_time, need.size), dtype=zarr_arr.dtype)

    chunk_id = need // chunk_cols
    uniq, inverse = np.unique(chunk_id, return_inverse=True)
    for k, cid in enumerate(uniq):
        lo = int(cid) * chunk_cols
        hi = min(lo + chunk_cols, n_cols)
        block = np.asarray(zarr_arr[:, lo:hi])
        members = inverse == k
        out[:, members] = block[:, need[members] - lo]
    return out


def _n_column_chunks(zarr_arr) -> int:
    n_cols = int(zarr_arr.shape[1])
    return -(-n_cols // int(zarr_arr.chunks[1]))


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
    reference_shape: tuple[int, int],
    comparison_shape: tuple[int, int],
    reference_variable: str,
    comparison_variable: str,
    window_hours: float,
    n_ref: int,
    n_cmp: int,
    n_matched: int,
    n_unmatched: int,
    spatial_mode: str,
    n_spatial_matched: int,
    n_spatial_missing: int,
) -> None:
    """Write the ``.q4r/alignment.json`` and ``.q4r/inherits-from/``
    sidecars onto the freshly-published zarr group. The schema is
    pinned in ``SPEC-align.md`` § Aligned Zarr Shape.

    ``version`` 2 (rev C, per ADR-0036) adds ``spatial_mapping``,
    ``n_spatial_matched`` and ``n_spatial_missing`` so a result records
    which pairing produced it. ``spatial_mapping`` is
    ``"identical-grid"`` or ``"land_pixel_id"``.

    The bump is a deliberate "Ask first" item in ``SPEC-align.md``
    § Boundaries. No in-repo reader exists — ``align`` is the only
    writer — so there is no migration to ship; an out-of-repo consumer
    pinned to version 1 simply sees three extra keys.
    """
    q4r = tmp / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)

    payload = {
        "version": 2,
        "reference": str(Path(reference_path).resolve()),
        "comparison": str(Path(comparison_path).resolve()),
        # rev E: a path is not identity -- a store rebuilt in place keeps
        # its path. These two are what let reference_driven notice that a
        # skip-if-exists is reusing an aligned store whose inputs moved
        # underneath it. Additive, so `version` stays 2.
        "reference_shape": [int(reference_shape[0]), int(reference_shape[1])],
        "comparison_shape": [int(comparison_shape[0]), int(comparison_shape[1])],
        # `variable` is retained verbatim for a same-name pair. When the
        # two sides name their array differently there is no single
        # honest value for it, so it records the comparison's name —
        # the one that varies per product — and the per-side names are
        # added alongside. A consumer that read only `variable` before
        # still gets the comparison's array, which is what it was
        # getting when both sides agreed.
        "variable": comparison_variable,
        "reference_variable": reference_variable,
        "comparison_variable": comparison_variable,
        "window_hours": float(window_hours),
        "n_reference_timesteps": int(n_ref),
        "n_comparison_timesteps": int(n_cmp),
        "n_matched_rows": int(n_matched),
        "n_unmatched_rows": int(n_unmatched),
        "spatial_mapping": spatial_mode,
        "n_spatial_matched": int(n_spatial_matched),
        "n_spatial_missing": int(n_spatial_missing),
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
    reference_variable: str,
    comparison_variable: str,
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
        reference_variable: name of the value array in the
            *reference* input (e.g. ``"sm"``).
        comparison_variable: name of the value array in the
            *comparison* input. This may differ from
            ``reference_variable`` — rev-U `convert` output names
            its passes ``sm_am`` / ``sm_pm`` while NSMC and FY-3
            name theirs ``sm``. The comparison's flag array, when
            present, is looked up as
            ``f"{comparison_variable}_flag"``.
        window_hours: ±tolerance in hours. ``0.0`` is allowed and
            selects exact timestamp matches only (SPEC-align.md
            Resolved Decisions OQ2).

    Returns:
        A dict with the four row-count keys that the ``.q4r/alignment.json``
        sidecar also carries (``n_reference_timesteps``,
        ``n_comparison_timesteps``, ``n_matched_rows``,
        ``n_unmatched_rows``). The sidecar additionally records
        provenance (paths, timestamps, version) and the rev-C spatial
        keys; this return value is the summary subset, and its key set
        is pinned by ``tests/align/test_align_one_pair.py``.

    Raises:
        ValueError: if the two inputs are on different grids **and**
            at least one of them lacks ``land_pixel_id``, so no spatial
            identity can be resolved. A pair whose grids differ but
            which carries ``land_pixel_id`` on both sides is aligned by
            exact id join instead (rev C, per ADR-0036).
    """
    ref_time_ns = np.asarray(reference_zarr["time"][:]).astype("int64")
    cmp_time_ns = np.asarray(comparison_zarr["time"][:]).astype("int64")

    # Spatial identity resolution FIRST (rev C, per ADR-0036): decide
    # which comparison column feeds each reference column. Spatial
    # selects COLUMNS; the temporal step below selects ROWS. Applying
    # them in the other order would silently mismatch without any shape
    # check catching it.
    cmp_col, spatial_mode = _resolve_spatial_columns(reference_zarr, comparison_zarr)
    n_spatial_missing = int((cmp_col < 0).sum())

    win_ns = int(float(window_hours) * 3_600_000_000_000)
    best = nearest_indices(ref_time_ns, cmp_time_ns, win_ns)

    # Read the comparison, restricted to the columns the spatial index
    # actually points at (rev D, Task 99). On a point-reference pair the
    # index is sparse -- 2 044 of 1 608 531 columns for the 2017 ISMN x
    # NSMC campaign -- and reading the whole array to then subset it cost
    # 4.70 GB to score 2 877 sensors. The gather is used only when it
    # strictly touches fewer chunks than a full read; the identical-grid
    # path needs every column, so it still reads in one call rather than
    # looping over 6 283 chunks.
    cmp_arr = comparison_zarr[comparison_variable]
    need_cols = np.unique(cmp_col[cmp_col >= 0])
    use_gather = (
        spatial_mode == SPATIAL_MODE_LAND_PIXEL_ID
        and need_cols.size > 0
        and need_cols.size < cmp_arr.shape[1]
        and np.unique(need_cols // int(cmp_arr.chunks[1])).size < _n_column_chunks(cmp_arr)
    )
    if use_gather:
        cmp_values = _gather_columns(cmp_arr, need_cols)
        # Re-express the spatial index against the gathered columns,
        # keeping -1 for unmatched references. The -1 is load-bearing:
        # the NaN-fill below keys off it, and mapping it through
        # searchsorted would silently hand those columns whatever
        # sits at gathered position 0.
        remapped = np.full(cmp_col.shape, -1, dtype=np.int64)
        matched = cmp_col >= 0
        remapped[matched] = np.searchsorted(need_cols, cmp_col[matched])
        cmp_col = remapped
    else:
        cmp_values = np.asarray(cmp_arr[:])  # (T_cmp, N_cmp)

    if f"{comparison_variable}_flag" in comparison_zarr.array_keys():
        flag_arr = comparison_zarr[f"{comparison_variable}_flag"]
        cmp_flag = _gather_columns(flag_arr, need_cols) if use_gather else np.asarray(flag_arr[:])
    else:
        cmp_flag = None

    # Apply the spatial index to the comparison's columns. A reference
    # pixel with no counterpart becomes a NaN column for every row;
    # its flag is 0 (unmatched), never another pixel's flag.
    safe_col = np.where(cmp_col >= 0, cmp_col, 0)
    cmp_values = cmp_values[:, safe_col]
    if n_spatial_missing:
        cmp_values[:, cmp_col < 0] = np.nan
    if cmp_flag is not None:
        cmp_flag = cmp_flag[:, safe_col]
        if n_spatial_missing:
            cmp_flag[:, cmp_col < 0] = 0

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
            data=reference_zarr[reference_variable][:],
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
            reference_shape=(n_ref, n_pix),
            comparison_shape=(int(cmp_time_ns.shape[0]), int(cmp_arr.shape[1])),
            reference_variable=reference_variable,
            comparison_variable=comparison_variable,
            window_hours=window_hours,
            n_ref=n_ref,
            n_cmp=cmp_time_ns.shape[0],
            n_matched=n_matched,
            n_unmatched=n_unmatched,
            spatial_mode=spatial_mode,
            n_spatial_matched=n_pix - n_spatial_missing,
            n_spatial_missing=n_spatial_missing,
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
