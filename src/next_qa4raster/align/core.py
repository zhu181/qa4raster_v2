"""Reference-driven temporal alignment: per-pair core + multi-pair orchestrator.

Task 12 (align scaffold + matching algorithm) implemented
``align_one_pair`` plus the ``AlignedPair`` dataclass.
Task 13 (align ``reference_driven`` + writer + integration) adds
the multi-pair orchestrator.

Public surface (per ``SPEC-align.md`` § Public Python Surface):

- ``AlignedPair(reference, comparison, output, variable,
  window_hours)`` — frozen dataclass describing one
  (ref, cmp) → output triple.
- ``align_one_pair(reference_zarr, comparison_zarr, output,
  variable, window_hours)`` — write the pair-aligned zarr at
  ``output``; return the dict that goes into
  ``.q4r/alignment.json``.
- ``reference_driven(pairs, *, overwrite=False)`` — orchestrator
  over a list of pairs; skip-if-exists unless ``overwrite=True``;
  partial-success on mid-list failure (returns ``partial_outputs``
  list attached to the raised ``RuntimeError``).

The actual zarr-writing logic is in ``writer.py`` (factored out in
Task 13 for ref-tests / future integration consumers). This module
is pure-Python and lives in the ``next_qa4raster`` runtime surface
(not behind an extra). It does not import from ``neo_qa4raster``
(the matching algorithm was ported in ``_nearest_indices.py``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import zarr

from next_qa4raster.align.writer import write_aligned_pair

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "AlignedPair",
    "align_one_pair",
    "reference_driven",
]


@dataclass(frozen=True)
class AlignedPair:
    """One reference + one comparison, plus the output location.

    Frozen so a single ``reference_driven`` call can never
    accidentally mutate a pair mid-flight (Task 13's
    partial-success path needs to surface the written outputs
    alongside the failure; mutability in the input would make
    that ambiguous).

    ``reference_variable`` and ``comparison_variable`` name the
    value array in *their own* input, so the two sides need not
    agree. ``variable`` is the legacy single-name field and is
    the fallback for any side with no explicit name — see
    ``SPEC-align.md`` § Resolved Decisions item 3.
    """

    reference: Path  # zarr produced by convert
    comparison: Path  # zarr produced by convert
    output: Path  # where to write the pair-aligned zarr
    variable: str = "soil_moisture"  # legacy: variable name in BOTH inputs
    reference_variable: str | None = None  # overrides `variable` on the reference side
    comparison_variable: str | None = None  # overrides `variable` on the comparison side
    window_hours: float = 12.0  # ±window_hours tolerance for matching

    def variable_names(self) -> tuple[str, str]:
        """Resolve the ``(reference, comparison)`` array names.

        Each side falls back to the legacy ``variable`` field, so a
        pair that sets neither resolves to ``variable`` on both
        sides exactly as it did before these fields existed.
        """
        return (
            self.reference_variable or self.variable,
            self.comparison_variable or self.variable,
        )


def _open_zarr_pair(pair: AlignedPair) -> tuple[zarr.Group, zarr.Group]:
    """Open both zarr groups for a pair or raise ``FileNotFoundError``.

    Per ``SPEC-align.md`` § Public Python Surface: a missing reference
    or comparison raises ``FileNotFoundError`` (not ``zarr.errors.*``).
    The check is done on the filesystem paths first because the zarr
    open call's own error is implementation-specific.
    """
    ref_path = Path(pair.reference)
    cmp_path = Path(pair.comparison)
    if not ref_path.exists():
        raise FileNotFoundError(f"reference zarr not found: {ref_path}")
    if not cmp_path.exists():
        raise FileNotFoundError(f"comparison zarr not found: {cmp_path}")
    return (
        zarr.open_group(ref_path, mode="r"),
        zarr.open_group(cmp_path, mode="r"),
    )


def align_one_pair(
    reference_zarr: zarr.Group,
    comparison_zarr: zarr.Group,
    output: Path,
    variable: str,
    window_hours: float,
) -> dict:
    """Thin wrapper around ``writer.write_aligned_pair``.

    Preserved for backward compatibility with Task 12's public surface
    (and the existing ``test_align_one_pair.py`` suite). New code
    should call ``writer.write_aligned_pair`` directly.

    ``variable`` is the single shared name, kept as-is because this
    wrapper *is* the pre-rev-C signature. Callers that need the two
    sides to differ should use ``write_aligned_pair`` directly or
    ``reference_driven`` with ``reference_variable`` /
    ``comparison_variable``.
    """
    return write_aligned_pair(
        reference_zarr=reference_zarr,
        comparison_zarr=comparison_zarr,
        output=output,
        reference_variable=variable,
        comparison_variable=variable,
        window_hours=window_hours,
    )


def _current_shape(path: Path, variable: str) -> tuple[int, int] | None:
    """``(T, N)`` of ``path[variable]``, or ``None`` if unreadable.

    Metadata only, so this is effectively free even for a 1 608 531-pixel
    raster -- which is the point: the staleness check must not cost what
    the align it is protecting costs.
    """
    try:
        g = zarr.open_group(str(path), mode="r")
        arr = g[variable]
        return int(arr.shape[0]), int(arr.shape[1])
    except (OSError, KeyError, ValueError):
        return None


def _check_aligned_freshness(out: Path, pair: AlignedPair) -> None:
    """Raise if ``out`` was aligned from different inputs than ``pair``.

    Skip-if-exists is a real optimisation, but a store rebuilt in place
    keeps its path, so "the file is there" does not mean "these inputs
    were used". ``SPEC-align.md`` rev E: the aligned sidecar records its
    inputs' shapes, and a disagreement is a hard error -- the previous
    behaviour returned metrics computed against a superseded geometry
    while reporting success.

    An aligned store written before rev E records no shapes. Its reuse
    is allowed with a warning: refusing would invalidate every aligned
    store already on disk, and the recorded paths plus
    ``n_reference_timesteps`` still catch the repointing case.
    """
    sidecar = out / ".q4r" / "alignment.json"
    try:
        recorded = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return

    for key, path in (("reference", Path(pair.reference)), ("comparison", Path(pair.comparison))):
        if key in recorded and Path(recorded[key]).resolve() != path.resolve():
            raise RuntimeError(
                f"refusing to reuse aligned store {out}: it was aligned from "
                f"{key} {recorded[key]!r}, but this run was given {str(path)!r}. "
                f"Delete the aligned store, or pass overwrite=True."
            )

    ref_var, cmp_var = pair.variable_names()
    for key, path, var in (
        ("reference_shape", Path(pair.reference), ref_var),
        ("comparison_shape", Path(pair.comparison), cmp_var),
    ):
        if key not in recorded:
            _LOGGER.warning(
                "aligned store %s predates the input-shape record (SPEC-align.md rev E); "
                "reusing it without checking that its inputs still match",
                out,
            )
            continue
        now = _current_shape(path, var)
        if now is None:
            continue
        if list(now) != list(recorded[key]):
            raise RuntimeError(
                f"refusing to reuse aligned store {out}: it was aligned from a "
                f"{key} of {tuple(recorded[key])}, but {str(path)!r} is now "
                f"{now}. Its inputs were rebuilt; the metrics it feeds would be "
                f"computed against the old geometry. Delete the aligned store, or "
                f"pass overwrite=True."
            )


def reference_driven(
    pairs: Sequence[AlignedPair],
    *,
    overwrite: bool = False,
) -> list[Path]:
    """Produce pair-aligned zarr for each ``(ref, comp)`` pair.

    Returns the list of output paths actually written, in the same
    order as ``pairs``. Skips pairs whose output already exists unless
    ``overwrite=True``. Atomic writes: tmp + rename per pair, with a
    Windows-safe ``.old`` shuffle on overwrite.

    Args:
        pairs: sequence of ``AlignedPair`` describing each
            ``(reference, comparison) → output`` mapping.
        overwrite: if ``True``, rewrite outputs that already exist
            (default ``False``).

    Returns:
        List of paths written (or skipped because they already exist),
        in the same order as ``pairs``.

    Raises:
        RuntimeError: when any pair fails (missing reference /
            comparison path, grid mismatch, or unexpected write
            failure). The ``partial_outputs`` attribute holds the
            list of paths written before the failure (empty for a
            single-pair call that fails immediately). Already-written
            outputs are left in place. The original exception type
            is preserved via ``__cause__`` for debuggability.

    Notes on partial-success semantics (SPEC-align.md Resolved
    Decisions OQ1 + § Public Python Surface):

    - ``reference_driven`` always wraps write-side failures as
      ``RuntimeError(partial_outputs=[...])`` so callers have one
      uniform exception type to handle. The original
      ``ValueError`` / ``FileNotFoundError`` is chained via
      ``__cause__`` so the caller can still distinguish causes.
    - The single-pair case is a degenerate multi-pair: if the one
      pair fails, ``partial_outputs`` is empty (no prior pairs
      existed to write).
    """
    written: list[Path] = []
    for idx, pair in enumerate(pairs):
        out = Path(pair.output)
        if out.exists() and not overwrite:
            # Skip-if-exists, but only when the aligned store actually
            # came from these inputs (rev E, Task 98).
            _check_aligned_freshness(out, pair)
            # Still include in the reported list so
            # callers can see the full inventory.
            written.append(out)
            continue
        try:
            ref_g, cmp_g = _open_zarr_pair(pair)
            ref_var, cmp_var = pair.variable_names()
            write_aligned_pair(
                reference_zarr=ref_g,
                comparison_zarr=cmp_g,
                output=out,
                reference_variable=ref_var,
                comparison_variable=cmp_var,
                window_hours=pair.window_hours,
            )
        except (FileNotFoundError, ValueError) as primary:
            # Wrap as RuntimeError with partial_outputs so callers
            # have one uniform hook per SPEC § Public Python Surface.
            err = RuntimeError(
                f"reference_driven failed at pair {idx} writing {out}: "
                f"{type(primary).__name__}: {primary}"
            )
            err.partial_outputs = list(written)
            raise err from primary
        except Exception as exc:
            err = RuntimeError(f"reference_driven failed at pair {idx} writing {out}: {exc}")
            err.partial_outputs = list(written)
            raise err from exc
        written.append(out)
    return written
