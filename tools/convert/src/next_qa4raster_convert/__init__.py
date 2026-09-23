"""`next_qa4raster_convert` — per-dataset zarr converter.

Vendors the subset of format readers this repo actually exercises
(synthetic + csv_stations in v1; see
[`docs/intent/deprecate-neo_qa4raster.md`](../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5) and writes self-contained per-dataset zarr v3
stores with native time axes. Other formats are documented
out-of-scope gaps. The library proper (``next_qa4raster``)
consumes these zarr but never imports this package — they are
released independently and live in separate Python distributions.

Public surface: config, the conversion entry point, and the
module-level error type.
"""

from next_qa4raster_convert.config import ConvertConfig, load_config
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.grids import (
    SMAP_FULL_N_PIXELS,
    SMAP_GRID_NAME,
    SMAP_LAND_PIXELS,
    land_pixel_ids,
    smap_land_mask_summary,
)

__all__ = [
    "ConvertConfig",
    "ConvertError",
    "SMAP_FULL_N_PIXELS",
    "SMAP_GRID_NAME",
    "SMAP_LAND_PIXELS",
    "convert",
    "land_pixel_ids",
    "load_config",
    "smap_land_mask_summary",
]

__version__ = "0.1.0-dev"
