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
``align → preprocess → run``.

``rust-core`` never reads this file; the analysis layer and humans
do. A no-op run (both transforms disabled) still writes the sidecar
with ``"transforms_applied": []`` so every input to ``rust-core``
carries ``preprocess.json``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

__all__ = [
    "PREPROCESS_SIDECAR_FILENAME",
    "PREPROCESS_SIDECAR_RELPATH",
    "read_preprocess_sidecar",
    "write_preprocess_sidecar",
]

#: Filename of the provenance sidecar, relative to the store root.
PREPROCESS_SIDECAR_FILENAME = "preprocess.json"

#: Full relative path of the sidecar inside a preprocessed zarr store.
PREPROCESS_SIDECAR_RELPATH = Path(".q4r") / PREPROCESS_SIDECAR_FILENAME

#: Relative path of the human-readable aligned-zarr provenance pointer.
INHERITS_FROM_RELPATH = Path(".q4r") / "inherits-from" / "aligned.txt"


def write_preprocess_sidecar(
    output: Path,
    *,
    aligned_zarr: Path,
    transforms_applied: list[dict[str, Any]],
    preprocess_warnings: list[dict[str, Any]] | None = None,
) -> Path:
    """Write ``.q4r/preprocess.json`` and ``inherits-from/aligned.txt``.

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
