"""`next_qa4raster.pipeline` — orchestration of a validation run.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
populates this package per ``SPEC-analysis-reader.md`` § Workspace
location. The package owns:

- ``run_validation`` — the end-user entry point: parse the JSON
  config, drive ``align.reference_driven`` for every
  ``(reference, comparison)`` pair, hand the aligned zarrs to
  ``next_qa4raster._native.run``, and return a ``RunResult``
  pointing at the output zarr + the ``RunSummary``.
- ``discovery`` — locate the per-dataset zarr (from
  ``next_qa4raster_convert``) under a ``dataset_cache`` directory
  if the user passes a ``dataset_zarr`` as a bare name rather than
  a full path.

Errors propagate as ``ConfigError`` (parse failures) or
``PipelineError`` (runtime failures); both inherit from
``next_qa4raster.errors.NextQ4RasterError`` so callers can
``except NextQ4RasterError`` to catch the family.
"""

from __future__ import annotations

from next_qa4raster.pipeline.discovery import resolve_dataset_zarr
from next_qa4raster.pipeline.run_validation import (
    RunResult,
    run_validation,
)

__all__ = ["RunResult", "resolve_dataset_zarr", "run_validation"]
