"""Reference-driven temporal alignment for next_qa4raster.

Task 12 (align scaffold + matching algorithm) is the first
slice; it ships:

- ``nearest_indices`` (copied from
  ``neo_qa4raster.adjustments.temporal_match``);
- ``AlignedPair`` (frozen dataclass; full surface in Task 13);
- ``align_one_pair`` (per-pair core function; full surface in
  Task 13);

The full ``reference_driven`` orchestrator — accepts a list of
``AlignedPair`` and writes one pair-aligned zarr per pair — is
Task 13. Per ``SPEC-align.md`` § Public Python Surface the
package's public symbols are listed below; new symbols are
added by updating this ``__init__`` and the ``SPEC-align.md``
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
]

from next_qa4raster.align._nearest_indices import nearest_indices
from next_qa4raster.align.core import AlignedPair, align_one_pair
