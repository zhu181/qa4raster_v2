"""Vendored reader subset for `next_qa4raster_convert`.

Vendoring rationale: per
[`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5, `tools/convert/` vendors only the subset of
format readers this repo's tests and example actually exercise
(synthetic + csv_stations + geo_raster_file); other formats are
documented as out-of-scope gaps. The vendored code is ported verbatim
from the deprecated sibling
`D:/1_Sources/neo_qa4raster/src/neo_qa4raster/`
(license: MIT), with the `torch.as_tensor` / `tensor_from` calls
replaced by plain `np.asarray(...)`. See module docstrings for
provenance per file.

Public surface re-exported for callers:

* :class:`BaseReader`, :class:`ReadResult`, :class:`GridInfo`,
  :class:`ReaderError` (from :mod:`.base`)
* :class:`SyntheticReader`, :class:`CsvStations` (from :mod:`.samples`)
* :class:`GeoRasterFileReader` (from :mod:`.geo_raster_file`) — covers
  SMAP L3 HDF5, FY-3B/C/D MWRI GeoTIFF, and NSMC / ESA CCI ENVI binary.
* :class:`Dataset`, :class:`DatasetVariable` (from :mod:`.models`)
* :func:`get_reader`, :data:`READER_REGISTRY` (from :mod:`.registry`)
"""

from __future__ import annotations

from next_qa4raster_convert.readers.base import (
    BaseReader,
    GridInfo,
    ReaderError,
    ReadResult,
)
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.registry import READER_REGISTRY, get_reader
from next_qa4raster_convert.readers.samples import CsvStations, SyntheticReader

__all__ = [
    "BaseReader",
    "CsvStations",
    "Dataset",
    "DatasetVariable",
    "GeoRasterFileReader",
    "GridInfo",
    "READER_REGISTRY",
    "ReadResult",
    "ReaderError",
    "SyntheticReader",
    "get_reader",
]