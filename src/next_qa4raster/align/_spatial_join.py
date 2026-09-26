"""Spatial identity resolution: which comparison column feeds each
reference column.

This is the spatial twin of ``_nearest_indices`` and lives in its own
module on purpose. ``nearest_indices`` is the reference-of-record that
``ref-tests`` pins the Rust kernel's *temporal* matching against (per
ADR-0029); folding a second, spatial ``searchsorted`` into it would move
that pinned reference for no reason. The two steps are therefore kept
separate and applied in a fixed order — spatial selects **columns**,
temporal selects **rows** (``SPEC-align.md`` rev C § Code Style).

Why an exact ``land_pixel_id`` join rather than a fresh spatial search
(ADR-0036): ``convert`` already resolved every ISMN station to its M09
pixel via ``nearest_land_pixel`` and recorded the result as
``land_pixel_id``. Re-deriving the pairing here with a second
nearest-neighbour search could return a *different* pixel than the one
``convert`` recorded, and nothing downstream would flag the
disagreement. Joining on the recorded integer is exact, cheap, and
reproducible.

Public surface: none. This module is private (leading underscore);
``next_qa4raster.align.reference_driven`` remains the only documented
entry point, and callers never select a spatial mode — it is detected
(``SPEC-align.md`` rev C § Public Python Surface).
"""

from __future__ import annotations

import numpy as np


def spatial_index(ref_ids: np.ndarray, cmp_ids: np.ndarray) -> np.ndarray:
    """For each id in ``ref_ids``, return the index in ``cmp_ids``
    holding the *same* id, or ``-1`` when no such id exists.

    Exact-match semantics only — there is deliberately no
    nearest-neighbour fallback. An id that is merely close (``99``
    against ``100``) does not match.

    Args:
        ref_ids: the reference's pixel/station ids, in the order the
            aligned store's N axis will use. Typically
            ``<reference_zarr>["land_pixel_id"][:]``.
        cmp_ids: the comparison's ids, in whatever order that store
            happens to use. Not required to be sorted — the ISMN store
            is in station order and the satellite stores are ascending.

    Returns:
        An ``int64`` array with the same length as ``ref_ids``. Entry
        ``k`` is the index into ``cmp_ids`` whose id equals
        ``ref_ids[k]``, or ``-1`` if there is none. When several entries
        of ``cmp_ids`` share that id the **first** occurrence wins
        (stable sort), so the result is deterministic; when several
        entries of ``ref_ids`` share an id they all resolve to that same
        column, which is what keeps two stations on one 9 km pixel from
        collapsing (``SPEC-convert.md`` rev-D Resolved Decision #8).

    Note:
        A ``-1`` here means "no such pixel" and leads to an all-NaN
        **column**. That is a different condition from
        ``nearest_indices``'s ``-1``, which means "no timestamp inside
        the window" and leads to an all-NaN **row**. The two are
        independent and must not be conflated.
    """
    ref = np.asarray(ref_ids).reshape(-1)
    cmp_arr = np.asarray(cmp_ids).reshape(-1)

    out = np.full(ref.shape[0], -1, dtype=np.int64)
    if ref.shape[0] == 0 or cmp_arr.size == 0:
        return out

    # Stable sort so duplicate ids resolve to their first occurrence,
    # and so an already-sorted comparison costs nothing extra.
    order = np.argsort(cmp_arr, kind="stable")
    ordered = cmp_arr[order]

    # ``side="left"`` lands on the first position holding the value, so
    # through ``order`` it maps back to the earliest original index.
    pos = np.searchsorted(ordered, ref, side="left")
    in_range = pos < ordered.shape[0]
    safe = np.where(in_range, pos, 0)
    matched = in_range & (ordered[safe] == ref)
    out[matched] = order[safe[matched]]
    return out
