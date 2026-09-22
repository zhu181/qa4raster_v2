"""Smoke tests for the vendored ``ismn_stm`` reader (ADR-0030).

Exercises the STM-direct path end-to-end with synthetic on-disk
fixtures: builds a fake ``<root>/<Network>/<Station>/*.stm`` tree
under a ``tmp_path`` (per the conftest sandbox rules) and confirms the
reader honours the contract documented in ``base.ReadResult``.

We deliberately do NOT touch the user's real
``F:\\DATA\\Data_separate_files_header_*`` directory — every fixture is
written from scratch into the per-test tmp dir.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers import (
    READER_REGISTRY,
    GridInfo,
    IsmnStmReader,
    ReadResult,
    stable_gpi,
)
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _write_stm(
    path: Path,
    network: str,
    station: str,
    lat: float,
    lon: float,
    rows: list[tuple[str, str, float, str]],
) -> None:
    """Write a minimal ``.stm`` file.

    ``rows`` is a list of ``(YYYY/MM/DD, HH:MM, value, flag)``. The
    produced header uses ``elevation=300.0`` and ``depth=0.0/0.05``
    because the vendored parser doesn't filter on those fields for our
    bbox/depth tests.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{network:<14s}{network:<14s}{station:<18s}"
        f"{lat:9.5f} {lon:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X\n"
    )
    body = "\n".join(f"{d} {t} {v} {f}" for d, t, v, f in rows)
    path.write_text(header + body + "\n", encoding="utf-8")


def _make_dataset(
    storage: Path,
    *,
    bbox: list | None = None,
    variable_filter: str | None = None,
    min_depth_m: float | None = None,
    max_depth_m: float | None = None,
    network_filter: list[str] | None = None,
) -> Dataset:
    options: dict = {}
    if bbox is not None:
        options["bbox"] = bbox
    if variable_filter is not None:
        options["variable_filter"] = variable_filter
    if min_depth_m is not None:
        options["min_depth_m"] = min_depth_m
    if max_depth_m is not None:
        options["max_depth_m"] = max_depth_m
    if network_filter is not None:
        options["network_filter"] = network_filter
    return Dataset(
        short_name="ISMN_test",
        reader="ismn_stm",
        storage_path=str(storage),
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options=options,
    )


# Filename templates follow the ISMN strict 9-token shape:
#   <NETWORK>_<NETWORK>_<STATION>_<var>_<from>_<to>_<instr>_<start_YYYYMMDD>_<end_YYYYMMDD>.stm
# A variable token of "sm" maps to the canonical short_name "soil_moisture".
def _stm_filename(network: str, station: str, start: str, end: str) -> str:
    return (
        f"{network}_{network}_{station}_sm_0.0000_0.0500_ThetaProbe-ML2X"
        f"_{start}_{end}.stm"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_ismn_stm_is_registered() -> None:
    """The reader is wired into READER_REGISTRY under the name ``ismn_stm``."""
    assert READER_REGISTRY["ismn_stm"] is IsmnStmReader


def test_grid_walks_network_station_layout(tmp_path) -> None:
    """``grid`` discovers the single fake station and returns its header coords."""
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[
            ("2010/07/22", "05:00", 0.171, "G"),
            ("2010/07/22", "06:00", 0.169, "G"),
        ],
    )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid: GridInfo = reader.grid
    assert len(grid.gpis) == 1
    assert grid.gpis[0] == stable_gpi(stm)
    assert grid.lats[0] == pytest.approx(36.60540)
    assert grid.lons[0] == pytest.approx(-97.48780)


def test_read_pivots_long_to_wide(tmp_path) -> None:
    """``read`` returns a ``(T, N)`` array with values in the requested period."""
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[
            ("2010/07/22", "05:00", 0.171, "G"),
            ("2010/07/22", "06:00", 0.169, "G"),
        ],
    )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    gpi = stable_gpi(stm)
    period = (datetime(2010, 7, 22, 5, 0), datetime(2010, 7, 22, 6, 0))
    result: ReadResult = reader.read(
        gpis=[gpi], lons=[-97.48780], lats=[36.60540], period=period
    )
    assert "soil_moisture" in result.data
    arr = result.data["soil_moisture"]
    assert arr.shape == (2, 1)
    assert arr[0, 0] == pytest.approx(0.171)
    assert arr[1, 0] == pytest.approx(0.169)
    # Per-gpi meta forwarded as numpy arrays of the right dtype.
    assert result.meta["gpi"].dtype == np.int64
    assert result.meta["gpi"].tolist() == [gpi]


def test_fill_value_9999_maps_to_nan(tmp_path) -> None:
    """The ISMN ``-9999.0`` sentinel surfaces as ``NaN`` in the output."""
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[
            ("2010/07/22", "05:00", 0.171, "G"),
            ("2010/07/22", "06:00", -9999.0, "G"),
        ],
    )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    gpi = stable_gpi(stm)
    period = (datetime(2010, 7, 22, 5, 0), datetime(2010, 7, 22, 6, 0))
    result = reader.read(
        gpis=[gpi], lons=[-97.48780], lats=[36.60540], period=period
    )
    arr = result.data["soil_moisture"]
    assert arr.shape == (2, 1)
    assert arr[0, 0] == pytest.approx(0.171)
    assert np.isnan(arr[1, 0])


def test_bbox_filter_excludes_out_of_range_stations(tmp_path) -> None:
    """Stations outside the configured bbox are dropped from ``grid``."""
    # In-range: mid-USA.
    in_fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    _write_stm(
        tmp_path / "COSMOS" / "ARM-1" / in_fname,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[("2010/07/22", "05:00", 0.171, "G")],
    )
    # Out-of-range: Antarctic peninsula (way south of the bbox below).
    out_fname = _stm_filename("COSMOS", "ARM-2", "20100101", "20100723")
    _write_stm(
        tmp_path / "COSMOS" / "ARM-2" / out_fname,
        network="COSMOS",
        station="ARM-2",
        lat=-75.0,
        lon=-65.0,
        rows=[("2010/07/22", "05:00", 0.200, "G")],
    )

    bbox = [20.0, -130.0, 50.0, -60.0]  # south, west, north, east
    reader = IsmnStmReader(_make_dataset(tmp_path, bbox=bbox))
    grid = reader.grid
    assert len(grid.gpis) == 1
    assert grid.lats[0] == pytest.approx(36.60540)
    assert grid.lons[0] == pytest.approx(-97.48780)