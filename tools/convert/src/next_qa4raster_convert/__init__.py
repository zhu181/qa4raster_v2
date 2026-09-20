"""`next_qa4raster_convert` — per-dataset zarr converter.

Reuses ``neo_qa4raster`` readers to read raw SMAP HDF5 / NSMC /
ISMN / similar inputs and writes self-contained per-dataset zarr
stores with native time axes. The library proper
(``next_qa4raster``) consumes these zarr but never imports this
package — they are released independently and live in separate
Python distributions.

This ``__init__`` is intentionally empty in the foundation slice
(Task 3). The CLI entry point, config loader, reader adapter,
writer, and chunk_hint modules are added in Task 8.
"""

__version__ = "0.1.0-dev"
