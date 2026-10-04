"""`next_qa4raster_archive` — values-faithful archive of the raw source data.

Builds a standalone, compressed zarr v3 archive of the raw NSMC and FY-3
source data: native grids, original dtypes, the source's declared
sentinel preserved as zarr v3's native `fill_value`, quality flags raw
and unscaled, and no resampling of any kind.

This package is **not** the QA pipeline. It stores; it never decides.
`next_qa4raster_convert` reads the result through its `archive` reader
and applies its own normalization (`fill -> NaN`, regrid, composite).

Per [`ADR-0045`](../../../../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md)
(accepted 2026-10-02), the dependency between the two is by **published
format, not by code**: this package vendors its own minimal decoders and
neither side imports the other. The library, `convert`, and
`neo_qa4raster` never import this package.

Public surface: the schema constants, the archiver, and the CLI entry
point.
"""

from next_qa4raster_archive.schema import (
    ARCHIVE_FORMAT_VERSION,
    ARCHIVE_FORMAT_VERSION_KEY,
    MANIFEST_NAME,
    PRODUCTS,
    SIDECAR_DIR,
    TIME_ARRAY,
    is_supported_product,
)

__all__ = [
    "ARCHIVE_FORMAT_VERSION",
    "ARCHIVE_FORMAT_VERSION_KEY",
    "MANIFEST_NAME",
    "PRODUCTS",
    "SIDECAR_DIR",
    "TIME_ARRAY",
    "is_supported_product",
    "__version__",
]

__version__ = "0.1.0-dev"
