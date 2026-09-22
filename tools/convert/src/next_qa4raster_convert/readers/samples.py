"""Sample reader implementations (vendored subset).

Provenance: vendored from
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/samples.py``
(sibling license: MIT). Changes from the sibling:

* ``tensor_from`` (from ``neo_qa4raster.utils.devices``) is replaced
  with plain ``np.asarray(...)``. ``tensor_from(arr)`` was
  essentially ``torch.as_tensor(np.asarray(arr), dtype=torch.float64)``;
  the vendored readers hand numpy arrays straight back to the
  caller, which is fine because
  ``next_qa4raster_convert.converter._to_numpy`` only branches on
  ``hasattr(value, 'detach')`` and the numpy path is a no-op.
* Only :class:`SyntheticReader` and :class:`CsvStations` are
  carried over; :class:`GriddedNcOrthoTs` is omitted because it is
  not exercised by any test or example under ``tools/convert/``
  (per the intent doc § Success criteria 5 audit).
* ``@register_reader(...)`` decorators are not used; the local
  :mod:`.registry` module builds ``READER_REGISTRY`` explicitly so
  the v1 surface is hard-coded and easy to audit.

The class structure (constructor, ``grid``, ``read``) is preserved
verbatim — no semantic change. ``reader = "synthetic"`` /
``reader = "csv_stations"`` continue to be the registered names.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from next_qa4raster_convert.readers.base import BaseReader, ReadResult
from next_qa4raster_convert.readers.models import Dataset, GridInfo


class SyntheticReader(BaseReader):
    """Deterministic reader used by tests and smoke runs.

    Generates a smooth sinusoidal signal per gpi with a small random noise
    term. No filesystem I/O required. ``storage_path`` is ignored.
    """

    def __init__(self, dataset: Dataset, n_gpis: int = 5, seed: int = 1234) -> None:
        super().__init__(dataset)
        self._n_gpis = n_gpis
        self._seed = seed

    @property
    def grid(self) -> GridInfo:
        rng = np.random.default_rng(self._seed)
        gpis = list(range(self._n_gpis))
        lons = [float(v) for v in rng.uniform(-180.0, 180.0, self._n_gpis)]
        lats = [float(v) for v in rng.uniform(-60.0, 60.0, self._n_gpis)]
        return GridInfo(gpis=gpis, lons=lons, lats=lats)

    def read(
        self,
        gpis,
        lons,
        lats,
        period,
    ) -> ReadResult:
        start, end = sorted(period)
        days = pd.date_range(start=start, end=end, freq="D")
        if days.size == 0:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        gpi_list = list(int(g) for g in gpis)
        if not gpi_list:
            return ReadResult(times=days, data={})

        rng = np.random.default_rng(self._seed)
        t_len = days.size
        n_len = len(gpi_list)
        # base signal per gpi: phase shifted sinusoid + small noise
        out = np.empty((t_len, n_len), dtype=np.float64)
        for j, gpi in enumerate(gpi_list):
            phase = rng.uniform(0.0, 2 * np.pi)
            amp = rng.uniform(0.1, 0.4)
            out[:, j] = 0.3 + amp * np.sin(np.linspace(0, 4 * np.pi, t_len) + phase)
            out[:, j] += rng.normal(scale=0.02, size=t_len)

        col = np.asarray(out)  # sibling used `tensor_from(out)`; numpy equivalent.
        variable = self.dataset.variable.short_name or "value"
        meta = {
            "gpi": np.asarray(gpi_list, dtype=np.int64),
            "lat": np.asarray(
                [self.grid.lats[self.grid.gpis.index(g)] for g in gpi_list]
            ),
            "lon": np.asarray(
                [self.grid.lons[self.grid.gpis.index(g)] for g in gpi_list]
            ),
        }
        return ReadResult(times=days, data={variable: col}, meta=meta)


class CsvStations(BaseReader):
    """Read a long-format CSV with columns ``gpi, time, <variable>``."""

    def __init__(self, dataset: Dataset) -> None:
        super().__init__(dataset)
        path = Path(dataset.storage_path)
        if not path.exists():
            raise FileNotFoundError(f"CSV reader: storage_path not found: {path}")
        self._df = pd.read_csv(path)
        required = {"gpi", "time"}
        missing = required - set(self._df.columns)
        if missing:
            raise ValueError(f"csv_stations reader: missing required columns {missing}")
        self._df["time"] = pd.to_datetime(self._df["time"])
        if not self.dataset.variable.short_name:
            raise ValueError("csv_stations reader: dataset.variable.short_name is required")
        if self.dataset.variable.short_name not in self._df.columns:
            raise ValueError(
                f"csv_stations reader: column {self.dataset.variable.short_name!r} missing in CSV"
            )

    @property
    def grid(self) -> GridInfo:
        gpis = sorted(int(g) for g in self._df["gpi"].unique())
        first = self._df.groupby("gpi").first()
        return GridInfo(
            gpis=gpis,
            lons=[float(first.loc[g, "lon"]) if "lon" in first.columns else 0.0 for g in gpis],
            lats=[float(first.loc[g, "lat"]) if "lat" in first.columns else 0.0 for g in gpis],
        )

    def read(
        self,
        gpis,
        lons,
        lats,
        period,
    ) -> ReadResult:
        start, end = sorted(period)
        gpi_list = list(int(g) for g in gpis)
        if not gpi_list:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        var = self.dataset.variable.short_name
        sub = self._df[
            self._df["gpi"].isin(gpi_list)
            & (self._df["time"] >= start)
            & (self._df["time"] <= end)
        ]
        if sub.empty:
            return ReadResult(times=pd.DatetimeIndex([]), data={})

        # pivot to (T, N)
        pivot = sub.pivot_table(index="time", columns="gpi", values=var, aggfunc="first")
        pivot = pivot.sort_index()
        # align columns to requested gpi order
        pivot = pivot.reindex(columns=gpi_list)
        col = np.asarray(pivot.to_numpy())  # sibling used `tensor_from(...)`.
        meta = {
            "gpi": np.asarray(gpi_list, dtype=np.int64),
        }
        if "lon" in sub.columns:
            meta["lon"] = np.asarray(
                [float(sub.loc[sub["gpi"] == g, "lon"].iloc[0]) for g in gpi_list]
            )
        if "lat" in sub.columns:
            meta["lat"] = np.asarray(
                [float(sub.loc[sub["gpi"] == g, "lat"].iloc[0]) for g in gpi_list]
            )
        return ReadResult(times=pd.DatetimeIndex(pivot.index), data={var: col}, meta=meta)