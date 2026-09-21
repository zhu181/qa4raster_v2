"""Reference-driven temporal alignment for next_qa4raster.

Task 12 (align scaffold + matching algorithm) shipped:

- ``nearest_indices`` (copied from
  ``neo_qa4raster.adjustments.temporal_match``);
- ``AlignedPair`` (frozen dataclass);
- ``align_one_pair`` (per-pair core function).

Task 13 (align ``reference_driven`` + writer + integration) ships
the public orchestrator:

- ``reference_driven`` — accepts a list of ``AlignedPair`` and
  writes one pair-aligned zarr per pair; skip-if-exists unless
  ``overwrite=True``; partial-success on mid-list failure
  (``partial_outputs`` attached to the raised ``RuntimeError``).
- ``writer.write_aligned_pair`` — the per-pair zarr write helper,
  factored out into ``writer.py`` for ref-tests and future
  integration consumers.

Per ``SPEC-align.md`` § Public Python Surface the package's
public symbols are listed below; new symbols are added by
updating this ``__init__`` and the ``SPEC-align.md``
§ Public Python Surface in the same commit.

This module consumes zarr produced by ``next_qa4raster_convert``
(``tools/convert``) and produces zarr consumed by the ``rust-core``
crate's streaming runner. ``align`` does not read raw HDF5 /
NetCDF / ISMN files (per ``SPEC-align.md`` § Boundaries "Never")
and does not compute metrics (that's ``rust-core``).
"""

from __future__ import annotations

__all__ = [
    "AlignedPair",
    "align_one_pair",
    "nearest_indices",
    "reference_driven",
]

from next_qa4raster.align._nearest_indices import nearest_indices
from next_qa4raster.align.core import AlignedPair, align_one_pair, reference_driven
