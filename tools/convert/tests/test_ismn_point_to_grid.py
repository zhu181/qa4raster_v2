"""ISMN point-to-grid tests (Task 39, convert rev D per ADR-0031 #8).

Covers two surfaces:

* :mod:`next_qa4raster_convert.grids.smap_grid` — the M09
  forward/inverse projection (``lat_lon_to_full_pixel`` /
  ``full_pixel_to_lat_lon``): self-consistent round-trip, in-bounds
  indices, row-major ordering with north at row 0.
* :class:`next_qa4raster_convert.readers.ismn_stm.IsmnStmReader` —
  the point-to-grid assignment: every station is snapped onto the
  frozen SMAP-derived land set (rev F) and gets one of *its* pixel
  ids; multiple stations in the same pixel keep distinct N entries
  (no mean, no collapse, per ADR-0031 #8); the station rows are
  parallel to the N axis and
  ``ReadResult.meta["land_pixel_ids"]`` carries the same ids for the
  sparse zarr root array.

Per ``SPEC-convert.md`` § Resolved Decisions #8: every station ×
network × depth combination is its own pseudo-pixel in the N axis.

The module's synthetic ``lat_lon_to_full_pixel`` projection is still
covered here (its own round-trip and row-major ordering), but it is
**not** what places real stations: it carries a ~0.5° latitude bias
against SMAP's real grid.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.grids.smap_grid import (
    M09_N_COLS,
    M09_N_ROWS,
    full_pixel_to_lat_lon,
    land_pixel_ids,
    lat_lon_to_full_pixel,
    nearest_land_pixel,
)
from next_qa4raster_convert.readers import IsmnStmReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.writer import ISMN_STATIONS_COLUMNS

# ---------------------------------------------------------------------------
# Fixture builders (same STM shape as test_ismn_stm.py)
# ---------------------------------------------------------------------------


def _write_stm(
    path: Path,
    network: str,
    station: str,
    lat: float,
    lon: float,
    rows: list[tuple[str, str, float, str]],
) -> None:
    """Write a minimal ``.stm`` file (fixed header + value rows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{network:<14s}{network:<14s}{station:<18s}"
        f"{lat:9.5f} {lon:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X\n"
    )
    body = "\n".join(f"{d} {t} {v} {f}" for d, t, v, f in rows)
    path.write_text(header + body + "\n", encoding="utf-8")


def _stm_filename(network: str, station: str, start: str, end: str) -> str:
    return f"{network}_{network}_{station}_sm_0.0000_0.0500_ThetaProbe-ML2X_{start}_{end}.stm"


def _make_reader(storage: Path, *, bbox: list[float] | None = None) -> IsmnStmReader:
    options: dict = {"variable_filter": "soil_moisture"}
    if bbox is not None:
        options["bbox"] = bbox
    return IsmnStmReader(
        Dataset(
            short_name="ISMN_test",
            reader="ismn_stm",
            storage_path=str(storage),
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options=options,
        )
    )


_PERIOD = (np.datetime64("2010-01-01T00:00:00"), np.datetime64("2010-12-31T00:00:00"))
_ROWS = [
    ("2010/07/22", "05:00", 0.171, "G"),
    ("2010/07/22", "06:00", 0.169, "G"),
]


def _read_tree(storage: Path, *, bbox: list[float] | None = None):
    """Build a reader over ``storage`` and read its full grid."""
    reader = _make_reader(storage, bbox=bbox)
    grid = reader.grid
    result = reader.read(
        [int(g) for g in grid.gpis],
        [float(x) for x in grid.lons],
        [float(x) for x in grid.lats],
        _PERIOD,
    )
    return grid, result


# ---------------------------------------------------------------------------
# Grid math: lat_lon_to_full_pixel / full_pixel_to_lat_lon
# ---------------------------------------------------------------------------


def test_point_to_grid_round_trip_via_inverse():
    """``lat_lon_to_full_pixel(full_pixel_to_lat_lon(idx)) == idx`` exactly.

    The inverse returns pixel centers; the forward projection of a
    center lands mid-cell so floor() recovers the same cell. This
    is the self-consistency property the ISMN point-to-grid
    assignment relies on.
    """
    sample = [0, 1, 42, M09_N_COLS, M09_N_COLS + 1, M09_N_COLS * M09_N_ROWS - 1]
    for idx in sample:
        lat, lon = full_pixel_to_lat_lon(idx)
        assert lat_lon_to_full_pixel(lat, lon) == idx, (
            f"round-trip broken for full pixel {idx}: inverse gave "
            f"(lat={lat}, lon={lon}), forward recovered "
            f"{lat_lon_to_full_pixel(lat, lon)}"
        )


def test_point_to_grid_bounds_and_row_major():
    """Indices are in-bounds, row-major, north at row 0, west at col 0."""
    # Mid-grid pixel (row 800, col 1900) so the +0.5° probes below
    # actually cross cell boundaries (~0.09° in lon at the projection
    # level; near the north edge there are no rows above row 0).
    mid_idx = M09_N_COLS * 800 + 1900
    lat, lon = full_pixel_to_lat_lon(mid_idx)
    assert -90.0 <= lat <= 90.0
    assert -180.0 <= lon <= 180.0
    # Row-major: same lat, increasing lon → increasing full index.
    idx_east = lat_lon_to_full_pixel(lat, lon + 0.5)
    assert idx_east > mid_idx
    # North at row 0: same lon, increasing lat → decreasing full index.
    idx_north = lat_lon_to_full_pixel(lat + 0.5, lon)
    assert idx_north < mid_idx
    # And decreasing lat → increasing full index (south at the bottom).
    idx_south = lat_lon_to_full_pixel(lat - 0.5, lon)
    assert idx_south > mid_idx


def test_point_to_grid_is_deterministic():
    """The same (lat, lon) always maps to the same full pixel."""
    a = lat_lon_to_full_pixel(12.5, 112.5)
    b = lat_lon_to_full_pixel(12.5, 112.5)
    assert a == b
    # Different locations map to different pixels.
    c = lat_lon_to_full_pixel(15.0, 115.0)
    assert a != c


# ---------------------------------------------------------------------------
# Reader point-to-grid assignment
# ---------------------------------------------------------------------------


def test_reader_assigns_point_to_grid_land_pixel_ids(tmp_path):
    """``ReadResult.meta["land_pixel_ids"]`` is parallel to the N axis.

    Each station's id is the pixel of the **frozen SMAP-derived land
    set** nearest its (lat, lon) — the point-to-grid assignment per
    ``SPEC-convert.md`` § Resolved Decisions #6/#8 as revised in rev F.
    """
    stations = [("ARM-1", 36.60540, -97.48780), ("ARM-2", 36.10000, -97.00000)]
    for name, lat, lon in stations:
        fname = _stm_filename("COSMOS", name, "20100101", "20100723")
        _write_stm(
            tmp_path / "COSMOS" / name / fname,
            network="COSMOS",
            station=name,
            lat=lat,
            lon=lon,
            rows=_ROWS,
        )

    grid, result = _read_tree(tmp_path)
    assert len(grid.gpis) == 2

    ids = result.meta.get("land_pixel_ids")
    assert ids is not None, (
        "ReadResult.meta is missing 'land_pixel_ids' — Task 39 "
        "(ISMN point-to-grid) is what forwards the per-station ids "
        "for the sparse zarr root array."
    )
    ids = np.asarray(ids, dtype=np.int64)
    assert ids.shape == (2,)

    # Every id must be a *member of the frozen land set* — that is the
    # rev-F invariant that makes ISMN pairable with the raster datasets.
    land = set(int(i) for i in land_pixel_ids)
    for i in ids.tolist():
        assert int(i) in land, f"{i} is not in the frozen M09 land set"

    # And it is specifically the nearest land pixel, not the synthetic
    # projection's answer.
    for (name, lat, lon), got in zip(stations, ids.tolist(), strict=True):
        snapped = nearest_land_pixel(lat, lon)
        assert snapped is not None, f"{name} did not snap onto the land set"
        assert got == snapped[1]


def test_reader_rejects_station_far_from_any_land_pixel(tmp_path):
    """A station nowhere near land is a hard error, not a guessed id."""
    from next_qa4raster_convert.readers.base import ReaderError

    # Mid-Pacific: the nearest sampled-land pixel is thousands of km away.
    fname = _stm_filename("COSMOS", "OCEAN-1", "20100101", "20100723")
    _write_stm(
        tmp_path / "COSMOS" / "OCEAN-1" / fname,
        network="COSMOS",
        station="OCEAN-1",
        lat=-30.0,
        lon=-140.0,
        rows=_ROWS,
    )

    with pytest.raises(ReaderError, match="snap radius"):
        _read_tree(tmp_path)


def test_same_pixel_stations_keep_distinct_n_entries(tmp_path):
    """Two stations in the same SMAP pixel → distinct N entries.

    Per ADR-0031 #8: no mean, no collapse — both stations stay as
    their own N column (own pseudo-pixel) even though they map to
    the same containing SMAP pixel.
    """
    same_lat, same_lon = 45.0, 10.0
    stations = [("SAME-1", same_lat, same_lon), ("SAME-2", same_lat, same_lon)]
    for name, lat, lon in stations:
        fname = _stm_filename("COSMOS", name, "20100101", "20100723")
        _write_stm(
            tmp_path / "COSMOS" / name / fname,
            network="COSMOS",
            station=name,
            lat=lat,
            lon=lon,
            rows=_ROWS,
        )

    grid, result = _read_tree(tmp_path)
    values = result.data["soil_moisture"]
    # Distinct N entries: (T, 2), two separate columns (no collapse
    # into one).
    assert values.shape[1] == 2, values.shape

    ids = np.asarray(result.meta.get("land_pixel_ids"), dtype=np.int64)
    snapped = nearest_land_pixel(same_lat, same_lon)
    assert snapped is not None
    # Both map to the same land pixel...
    assert ids[0] == ids[1] == snapped[1]
    # ...but the gpis stay distinct (one per station).
    assert grid.gpis[0] != grid.gpis[1]


def test_reader_ismn_stations_rows_parallel_to_n_axis(tmp_path):
    """The reader's station rows are parallel to the N axis.

    ``ReadResult.ismn_stations`` carries one row per station in the
    ``ISMN_STATIONS_COLUMNS`` order; ``original_timestamp_index``
    points into the ``time`` axis of the station's first observation.
    """
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    _write_stm(
        tmp_path / "COSMOS" / "ARM-1" / fname,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=_ROWS,
    )

    _, result = _read_tree(tmp_path)
    rows = getattr(result, "ismn_stations", None)
    assert rows is not None, (
        "ReadResult is missing 'ismn_stations' — Task 39 "
        "(ISMN point-to-grid + flat 2-D) is what builds the station "
        "rows parallel to the N axis."
    )
    assert len(rows) == 1
    row = rows[0]
    assert len(row) == len(ISMN_STATIONS_COLUMNS)
    # Positional layout (rev I #12 / ADR-0044, sensor-level):
    # (land_pixel_id, network, depth_from, depth_to, sensor_type,
    #  station_id, lat, lon, original_timestamp_index).
    assert row[1] == "COSMOS"
    assert row[2] == pytest.approx(0.0)  # depth_from (top of layer)
    assert row[3] == pytest.approx(0.05)  # depth_to (bottom of layer; equal for point sensors)
    assert row[4] == "ThetaProbe ML2X"  # sensor_type: the header's instrument
    # (parser_ismn.py stamps ``header.instrument`` onto ``SensorId.instrument``,
    # and the sidecar row mirrors what the reader sees; the STM header in
    # the fixture reads ``ThetaProbe ML2X`` with a space).
    assert row[5] == "ARM-1"
    assert row[6] == pytest.approx(36.60540)  # lat
    assert row[7] == pytest.approx(-97.48780)  # lon
    # First observation is the first row on the output time axis.
    assert row[8] == 0
