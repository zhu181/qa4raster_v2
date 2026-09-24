"""``next_qa4raster.preprocess`` — optional pair-zarr transforms.

Build order 5/8 in ``specs/SPEC.md``; sits between ``align``
(build order 4/8) and ``rust-core`` (build order 2/8) in the data
flow. It rewrites only the ``comparison`` values of a pair-aligned
zarr — CDF matching and/or a sliding-window anomaly — and writes a
zarr with the identical ``(T, N)`` shape, so the Rust kernel neither
knows nor cares that preprocess exists.

Public surface (SPEC-preprocess.md § Public Python Surface):

- :class:`~next_qa4raster.preprocess.types.PreprocessSpec`
- :class:`~next_qa4raster.preprocess.types.CdfMatchSpec`
- :class:`~next_qa4raster.preprocess.types.SlidingWindowAnomalySpec`
- :func:`~next_qa4raster.preprocess.core.apply_transforms`

The dataclasses live in :mod:`next_qa4raster.preprocess.types`
rather than here because SPEC-preprocess.md § Code Style imports
``PreprocessSpec`` as ``from .types import PreprocessSpec`` and
``core`` is itself re-exported from this module; re-exporting keeps
the public surface name-identical to the spec.
"""

from __future__ import annotations

from .core import apply_transforms
from .types import CdfMatchSpec, PreprocessSpec, SlidingWindowAnomalySpec

__all__ = [
    "CdfMatchSpec",
    "PreprocessSpec",
    "SlidingWindowAnomalySpec",
    "apply_transforms",
]
