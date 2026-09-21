"""`next_qa4raster.analysis` — read the result zarr as xarray / numpy.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
populates this package per ``SPEC-analysis-reader.md`` § Workspace
location. The package owns:

- ``ResultReader`` — opens the ``rust-core`` output zarr and exposes
  ``as_xarray`` (per-pixel metrics with auxiliary ``lat`` / ``lon``
  coords per OQ3 = A), ``as_numpy`` (flat float64 array for one
  metric), ``to_netcdf`` (qa4sm-reader-compatible export), and
  ``summary`` (the original ``RunSummary``).
- ``selectors`` — named helpers that wrap ``ResultReader.as_numpy``
  for the common case of "give me the pairwise Pearson R for the
  first (reference, comparison) pair". These are convenience
  functions; the underlying ``ResultReader`` is the documented
  surface.

``analysis`` never writes to the result zarr; it only reads.
Compute lives in ``rust-core`` (per ``SPEC-analysis-reader.md`` §
Boundaries "Never").

``xarray`` and ``netCDF4`` are imported lazily inside ``reader.py``
(``as_xarray`` / ``to_netcdf``) so the package's import side
effects stay minimal — callers that only need ``summary`` (or the
public symbols) don't pay the import cost.
"""

from __future__ import annotations

__all__ = ["ResultReader", "selectors"]

from next_qa4raster.analysis import selectors
from next_qa4raster.analysis.reader import ResultReader
