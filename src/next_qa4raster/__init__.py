"""`next_qa4raster` — soil-moisture cross-validation library.

Three-layer architecture (per docs/intent/next-qa4raster.md):

1. Python readers/converters (this package, plus
   ``next_qa4raster_convert`` for per-dataset zarr conversion).
2. Rust streaming kernel (``rust-core`` crate) compiled into the
   ``_native`` extension module.
3. Python analysis surface (``next_qa4raster_analysis`` (separate distribution),
   ``next_qa4reader``-compatible zarr consumption).

This ``__init__`` is intentionally empty in the foundation slice
(Task 3). The first real symbols are added in Phase 3 once
``pyo3-bindings`` produces the compiled extension and exposes the
``ValidationConfig`` / ``run`` / ``RunSummary`` Python surface.
"""

__version__ = "0.1.0-dev"
