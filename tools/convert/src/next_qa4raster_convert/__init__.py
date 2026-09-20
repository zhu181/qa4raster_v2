"""`next_qa4raster_convert` — per-dataset zarr converter.

Reuses ``neo_qa4raster`` readers to read raw SMAP HDF5 / NSMC /
ISMN / similar inputs and writes self-contained per-dataset zarr v3
stores with native time axes. The library proper
(``next_qa4raster``) consumes these zarr but never imports this
package — they are released independently and live in separate
Python distributions.

Public surface: config, the conversion entry point, and the
module-level error type.
"""

from next_qa4raster_convert.config import ConvertConfig, load_config
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError

__all__ = ["ConvertConfig", "ConvertError", "convert", "load_config"]

__version__ = "0.1.0-dev"
