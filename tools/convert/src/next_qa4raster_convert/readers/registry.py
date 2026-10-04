"""Local reader registry for `next_qa4raster_convert`.

Provenance: mirrors the shape of
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/registry.py``
(sibling license: MIT) but is intentionally minimal:

* Only the v1-vendored reader names are pre-registered
  (``synthetic``, ``csv_stations``). Other formats are documented
  as out-of-scope gaps per
  [`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
  § Success criteria 5; they do NOT import the deprecated sibling
  at runtime.
* ``get_reader`` raises a :class:`ReaderError` (from
  :mod:`.base`) with a friendly message listing the vendored set
  and pointing users at the upstream sibling for the gap formats
  (see SPEC-convert.md Resolved Decision 0).
* No decorator API is exposed — the surface is hard-coded so the
  v1 audit is grep-friendly. Adding a new vendored reader is a
  one-line edit to ``READER_REGISTRY`` plus a sibling import
  above.
"""

from __future__ import annotations

from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.base import BaseReader, ReaderError
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.ismn_stm import IsmnStmReader
from next_qa4raster_convert.readers.models import Dataset
from next_qa4raster_convert.readers.samples import CsvStations, SyntheticReader

# Mapping name -> reader class. Adding a new vendored reader is a one-line edit.
READER_REGISTRY: dict[str, type[BaseReader]] = {
    "synthetic": SyntheticReader,
    "csv_stations": CsvStations,
    "geo_raster_file": GeoRasterFileReader,
    "ismn_stm": IsmnStmReader,  # ADR-0034: ISMN data_separate_files_header (STM-direct, no pyarrow)
    # ADR-0045: reads a SPEC-archive.md slice by its PUBLISHED schema.
    # This module must not import next_qa4raster_archive — the dependency
    # is one-way and by format only. Pinned by
    # tests/test_archive_reader.py::test_reader_does_not_import_the_archiver.
    "archive": ArchiveReader,
}


def get_reader(name: str) -> type[BaseReader]:
    """Return the reader class registered for ``name``.

    Raises :class:`ReaderError` with a friendly message when
    ``name`` is not in the vendored v1 set. Other formats (ISMN
    header, gridded NetCDF, geo-raster, ...) are documented gaps
    per the intent doc § Success criteria 5.
    """
    try:
        return READER_REGISTRY[name]
    except KeyError as exc:
        available = ", ".join(sorted(READER_REGISTRY))
        raise ReaderError(
            f"'{name}' is not a vendored reader in this build. "
            f"Vendored readers in v1: {available}. "
            "For other formats (ismn_header, gridded_nc_ortho, ...), "
            "install `neo_qa4raster` separately (note: the sibling is deprecated "
            "and frozen; see docs/intent/deprecate-neo_qa4raster.md)."
        ) from exc


def list_readers() -> list[str]:
    """Return the sorted names of all vendored readers."""
    return sorted(READER_REGISTRY)


def build_reader(dataset: Dataset) -> BaseReader:
    """Instantiate the reader registered for ``dataset.reader``."""
    factory = get_reader(dataset.reader)
    return factory(dataset)
