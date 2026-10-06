"""Reader base class for the vendored subset.

Provenance: vendored from
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/base.py``
(sibling license: MIT). Changes from the sibling:

* :class:`ReadResult.data` and :attr:`ReadResult.meta` map to plain
  numpy ``np.ndarray`` (not ``torch.Tensor``); `tools/convert`
  uses numpy end-to-end per SPEC-convert.md § Tech Stack.
* :class:`SparseReadResult` and :meth:`BaseReader.read_sparse` are
  omitted: `tools/convert` only consumes the dense
  ``ReadResult`` path. The orchestrator that would consume the
  sparse path lives in `next_qa4raster.align`, which is a
  separate module not touched by this vendoring.
* :meth:`BaseReader.read` type-annotates ``gpis``, ``lons``,
  ``lats`` as plain Python lists (no Tensor union) to match the
  call sites in `converter.py`.

The class structure and the :meth:`is_empty` / :attr:`grid`
contracts that :class:`SyntheticReader` and :class:`CsvStations`
depend on are preserved verbatim.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from next_qa4raster_convert.readers.models import Dataset, GridInfo


class ReaderError(RuntimeError):
    """Raised when a reader cannot honour a request (e.g. corrupt input)."""


@dataclass
class ReadResult:
    """The output of :meth:`BaseReader.read`.

    ``data`` maps the configured variable's ``short_name`` to a
    numpy array of shape ``(T, N)`` where ``T`` is the number of
    time steps covered by ``period`` and ``N`` is the number of
    grid points in the request.

    ``meta`` exposes static per-gpi metadata (lat, lon, gpi, ...).

    ``files`` is the list of source files the reader actually opened
    for this call (best-effort: ``None`` for readers that don't track
    it). The converter passes it to ``source_file_hashes`` so the
    provenance hash work stays bounded by what was read instead of
    the entire archive. Defaults to ``None`` for backwards compat
    with vendored readers.

    ``members`` (SPEC-convert.md rev Q, Task 105) maps each opened file's
    posix path to the members actually consumed from it — for
    ``hdf5_smap``, the configured ``variable.path`` values. It lets
    provenance hash only the bytes that could have influenced the output
    instead of the whole file. ``None`` means the reader cannot enumerate
    its members, and the record falls back to whole-file hashing rather
    than quietly claiming the narrower guarantee.

    ``unreadable`` (SPEC-convert.md rev R) lists the files the reader
    opened but could not extract any data from — a truncated download,
    a corrupt container. They are excluded from ``source_file_hashes``
    and recorded separately as ``unreadable_files``, because a file
    that produced nothing cannot have shaped the output, and because one
    such file must not force the rest of the record onto the much
    costlier whole-file hashing path.

    ``ismn_stations`` (Task 39, convert rev D per ADR-0031 #8; sensor-
    level at rev I #12 / ADR-0044) is the per-sensor row table for
    ISMN-shaped outputs: one row per N entry, each ``[land_pixel_id,
    network, depth_from, depth_to, sensor_type, station_id, lat, lon,
    original_timestamp_index]`` in the ``writer.ISMN_STATIONS_COLUMNS``
    order, parallel to the ``lat`` / ``lon`` / ``gpi`` arrays. ``None``
    for non-ISMN readers.
    """

    times: pd.DatetimeIndex
    data: dict[str, np.ndarray] = field(default_factory=dict)
    meta: dict[str, np.ndarray] = field(default_factory=dict)
    files: list[Path] | None = None
    members: dict[str, list[str]] | None = None
    unreadable: list[Path] | None = None
    ismn_stations: list[list] | None = None
    #: ``output variable name -> "measurement" | "flag"``, when the reader
    #: knows it. A reader that read the config has the authoritative
    #: answer in its own ``VarSpec.kind``; without this the converter has
    #: to *guess* from the variable's name, and the guess breaks on the
    #: rev U pass-suffixed names — ``surface_flag_am`` neither ends in
    #: ``_flag`` nor has the stem of a data variable, so it was filed as
    #: a measurement and cast to float32. ``None`` means "I cannot say",
    #: and the caller falls back to the name heuristic — which is a
    #: guess, not a contract, and is why this field exists.
    kinds: dict[str, str] | None = None

    def is_empty(self) -> bool:
        if not self.times.size:
            return True
        return all(t.size == 0 for t in self.data.values())


class BaseReader(abc.ABC):
    """Abstract base for readers.

    Subclasses must implement :meth:`grid` and :meth:`read`.
    """

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset

    # -- grid ----------------------------------------------------------------

    @property
    @abc.abstractmethod
    def grid(self) -> GridInfo:
        """Static description of the grid covered by this reader.

        `gpis`, `lons` and `lats` are index-aligned and equal-length --
        one entry per grid point. `GridInfo` rejects anything else.

        That makes `grid` safe to zip, but **not** necessarily cheap: a
        reader over a 0.1 deg global grid has 6 480 000 points to
        materialise. Conversion should not use this. It selects a bbox,
        so it calls :meth:`select`, whose default here enumerates `grid`
        and whose readers override it to compute the selection from the
        grid description instead. See ADR-0049.
        """

    def select(self, bbox: list[float]) -> tuple[list[int], list[float], list[float]]:
        """Return ``(gpis, lons, lats)`` for the grid points inside ``bbox``.

        ``bbox`` is ``[south, west, north, east]``.

        The default enumerates :attr:`grid`. That is correct, and cheap
        for a reader whose grid *is* its point list -- ISMN has one
        station per gpi -- so overriding this is only worthwhile for a
        reader whose grid is the globe and whose bbox is not.
        """
        south, west, north, east = bbox
        gpis: list[int] = []
        lons: list[float] = []
        lats: list[float] = []
        grid = self.grid
        for g, lon, lat in zip(grid.gpis, grid.lons, grid.lats, strict=True):
            if south <= lat <= north and west <= lon <= east:
                gpis.append(int(g))
                lons.append(float(lon))
                lats.append(float(lat))
        return gpis, lons, lats

    # -- reading -------------------------------------------------------------

    @abc.abstractmethod
    def read(
        self,
        gpis: list[int],
        lons: list[float],
        lats: list[float],
        period: tuple[datetime, datetime],
    ) -> ReadResult:
        """Return a :class:`ReadResult` for the requested subset.

        Implementations should:
          1. Load the requested columns / variables.
          2. Restrict to the time window defined by ``period``.
          3. Return all values as ``np.ndarray`` of shape ``(T, N)``.
        """
