"""``.q4r/preprocess.json`` sidecar writer / reader (Task 41).

Schema pinned in SPEC-preprocess.md § Aligned Zarr Shape (after
preprocess):

    {
      "version": 1,
      "aligned_zarr": "<abs path>",
      "transforms_applied": [ {type: cdf_match, ...}, ... ],
      "preprocess_warnings": [ {kind, reason, n_pixels, gpi_indices}, ... ]
    }

plus ``.q4r/inherits-from/aligned.txt`` — a human-readable pointer
to the source aligned zarr, used to chain
``align → preprocess → run`` — and a **verbatim copy of the aligned
input's ``.q4r/land_mask.json``** when that input carries one (rev
C, per SPEC-preprocess.md § Aligned Zarr Shape (after preprocess)).

``rust-core`` never reads ``preprocess.json``; the analysis layer and
humans do. It *does* read ``land_mask.json``, and it reads it from
its own input store — which in the ``align → preprocess → run``
chain is the preprocessed zarr, not the aligned one. That is why the
land mask is carried here rather than left to ``align``: without it
the result zarr's auxiliary coordinates silently revert from
full-grid ``land_pixel_id`` values to sparse positions
(ADR-0027 / ADR-0031 #7). It mirrors ``align/writer.py``'s
``_copy_land_mask_sidecar``. The ISMN station table is deliberately
*not* carried here — ADR-0032 has the analysis layer locate it via
``inherits-from`` instead.

A no-op run (both transforms disabled) still writes the sidecar
with ``"transforms_applied": []`` so every input to ``rust-core``
carries ``preprocess.json``.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

__all__ = [
    "LAND_MASK_FILENAME",
    "LAND_MASK_RELPATH",
    "PREPROCESS_SIDECAR_FILENAME",
    "PREPROCESS_SIDECAR_RELPATH",
    "copy_land_mask_sidecar",
    "read_preprocess_sidecar",
    "write_preprocess_sidecar",
]

#: Filename of the provenance sidecar, relative to the store root.
PREPROCESS_SIDECAR_FILENAME = "preprocess.json"

#: Full relative path of the sidecar inside a preprocessed zarr store.
PREPROCESS_SIDECAR_RELPATH = Path(".q4r") / PREPROCESS_SIDECAR_FILENAME

#: Relative path of the human-readable aligned-zarr provenance pointer.
INHERITS_FROM_RELPATH = Path(".q4r") / "inherits-from" / "aligned.txt"

#: Filename of the sparse→full-grid mapping sidecar, relative to the
#: store root. Hard-coded rather than imported from ``align`` because
#: SPEC.md's dependency graph is one-way: ``align`` (4 of 8) must not
#: become a runtime import of ``preprocess`` (5 of 8) — the same
#: reasoning ``align/writer.py`` records for its own copy of the name.
LAND_MASK_FILENAME = "land_mask.json"

#: Full relative path of the land-mask sidecar inside a zarr store.
LAND_MASK_RELPATH = Path(".q4r") / LAND_MASK_FILENAME


def copy_land_mask_sidecar(output: Path, aligned_zarr: Path) -> bool:
    """Copy the aligned input's ``.q4r/land_mask.json`` into ``output``.

    Per SPEC-preprocess.md § Aligned Zarr Shape (after preprocess) and
    § Changelog rev C: the sparse→full-grid mapping must survive this
    stage, because ``rust-core`` reads it from the preprocessed store
    and cannot walk the ``inherits-from`` provenance chain.

    Args:
        output: Root of the preprocessed zarr store.
        aligned_zarr: Root of the source aligned zarr.

    Returns:
        ``True`` when a sidecar was copied, ``False`` when the aligned
        input carries none (the dense form — not an error, and the
        output simply carries none either).
    """
    src = Path(aligned_zarr) / LAND_MASK_RELPATH
    if not src.is_file():
        return False
    q4r = Path(output) / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, q4r / LAND_MASK_FILENAME)
    return True


def write_preprocess_sidecar(
    output: Path,
    *,
    aligned_zarr: Path,
    transforms_applied: list[dict[str, Any]],
    preprocess_warnings: list[dict[str, Any]] | None = None,
) -> Path:
    """Write ``.q4r/preprocess.json`` and ``inherits-from/aligned.txt``.

    Also copies the aligned input's ``.q4r/land_mask.json`` forward
    when present (SPEC-preprocess.md § Aligned Zarr Shape (after
    preprocess), § Changelog rev C).

    Args:
        output: Root of the preprocessed zarr store (the ``.q4r``
            directory is created inside it if absent).
        aligned_zarr: The source aligned zarr. Recorded as an
            absolute, resolved path.
        transforms_applied: One entry per transform actually
            applied, in application order. Empty list for a no-op
            run. The orchestrator builds these entries (it owns the
            version string and the training-row count); this module
            only serializes them.
        preprocess_warnings: Degenerate-pixel warnings. Defaults to
            an empty list.

    Returns:
        The path of the written ``preprocess.json``.
    """
    output = Path(output)
    q4r = output / ".q4r"
    (q4r / "inherits-from").mkdir(parents=True, exist_ok=True)

    # rev C: keep the sparse→full-grid mapping alive across this stage.
    # Done before the sidecar write so a caller that only inspects
    # `.q4r/` after a successful return sees a consistent store.
    copy_land_mask_sidecar(output, aligned_zarr)

    aligned_abs = str(Path(aligned_zarr).resolve())
    payload = {
        "version": 1,
        "aligned_zarr": aligned_abs,
        "transforms_applied": list(transforms_applied),
        "preprocess_warnings": list(preprocess_warnings or []),
    }

    sidecar = q4r / PREPROCESS_SIDECAR_FILENAME
    tmp = sidecar.with_name(sidecar.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, sidecar)

    (q4r / "inherits-from" / "aligned.txt").write_text(aligned_abs + "\n", encoding="utf-8")
    return sidecar


def read_preprocess_sidecar(output: Path) -> dict[str, Any]:
    """Read and parse ``.q4r/preprocess.json`` from a store root.

    Args:
        output: Root of a preprocessed zarr store.

    Returns:
        The decoded sidecar dict.

    Raises:
        FileNotFoundError: the sidecar is absent.
    """
    sidecar = Path(output) / PREPROCESS_SIDECAR_RELPATH
    if not sidecar.exists():
        raise FileNotFoundError(
            f"No preprocess sidecar at {sidecar} — the store was not "
            f"produced by next_qa4raster.preprocess.apply_transforms."
        )
    return json.loads(sidecar.read_text(encoding="utf-8"))
