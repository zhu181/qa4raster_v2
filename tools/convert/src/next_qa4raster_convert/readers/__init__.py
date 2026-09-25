"""Vendored reader subset for `next_qa4raster_convert`.

Vendoring rationale: per
[`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5, `tools/convert/` vendors only the subset of
format readers this repo's tests and example actually exercise
(synthetic + csv_stations + geo_raster_file + ismn_stm); other formats
are documented as out-of-scope gaps. The vendored code is ported verbatim
from the deprecated sibling
`D:/1_Sources/neo_qa4raster/src/neo_qa4raster/`
(license: MIT), with the `torch.as_tensor` / `tensor_from` calls
replaced by plain `np.asarray(...)`. See module docstrings for
provenance per file.

Per ADR-0034, the ISMN reader is vendored as
:mod:`.ismn_stm` with the sibling's :mod:`.parser_ismn` + :mod:`.schema_ismn`
vendored alongside; the sibling's pyarrow + parquet-cache path is
deliberately not vendored. See
[`docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md`](../../../../../docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md).

Public surface re-exported for callers:

* :class:`BaseReader`, :class:`ReadResult`, :class:`GridInfo`,
  :class:`ReaderError` (from :mod:`.base`)
* :class:`SyntheticReader`, :class:`CsvStations` (from :mod:`.samples`)
* :class:`GeoRasterFileReader` (from :mod:`.geo_raster_file`) — covers
  SMAP L3 HDF5, FY-3B/C/D MWRI GeoTIFF, and NSMC / ESA CCI ENVI binary.
* :class:`IsmnStmReader` (from :mod:`.ismn_stm`) — covers ISMN
  ``data_separate_files_header`` STM exports directly.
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
from next_qa4raster_convert.readers.ismn_stm import IsmnStmReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.parser_ismn import (
    SensorRows,
    StmHeader,
    iter_value_rows,
    parse_header,
    parse_stm_file,
)
from next_qa4raster_convert.readers.registry import READER_REGISTRY, get_reader
from next_qa4raster_convert.readers.samples import CsvStations, SyntheticReader
from next_qa4raster_convert.readers.schema_ismn import (
    VARIABLE_CODES,
    SensorId,
    parse_sensor_filename,
    stable_gpi,
)

__all__ = [
    "BaseReader",
    "CsvStations",
    "Dataset",
    "DatasetVariable",
    "GeoRasterFileReader",
    "GridInfo",
    "IsmnStmReader",
    "READER_REGISTRY",
    "ReadResult",
    "ReaderError",
    "SensorId",
    "SensorRows",
    "StmHeader",
    "SyntheticReader",
    "VARIABLE_CODES",
    "get_reader",
    "iter_value_rows",
    "parse_header",
    "parse_sensor_filename",
    "parse_stm_file",
    "stable_gpi",
]
