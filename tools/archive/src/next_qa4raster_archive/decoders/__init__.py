"""Minimal source-format decoders, vendored per ADR-0045.

These exist so the archiver can read raw source without importing
`next_qa4raster_convert` (see
[`docs/decisions/0045-…`](../../../../../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md)).
Task 109 measured the vendored surface at ~165 lines.

**They were written, not copied.** `geo_raster_file.py` promotes every
read to `float32` (`:402`, `:622`) and hardcodes a little-endian dtype
regardless of the file's byte-order mark (`:558-571`). Both are correct
for `convert` and wrong for an archive, so neither is reproduced here.
The tests in `tools/archive/tests/fidelity.py` pin each rule.
"""

from next_qa4raster_archive.decoders.envi_bsq import (
    EnviHeader,
    envi_dtype_to_numpy,
    parse_envi_header,
    read_envi_bsq,
)
from next_qa4raster_archive.decoders.tiff_strip import (
    TiffGeometry,
    TiffInfo,
    parse_geotiff_ifd,
    read_geotiff,
)

__all__ = [
    "EnviHeader",
    "TiffGeometry",
    "TiffInfo",
    "envi_dtype_to_numpy",
    "parse_envi_header",
    "parse_geotiff_ifd",
    "read_envi_bsq",
    "read_geotiff",
]
