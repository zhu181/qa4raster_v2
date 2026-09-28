"""Smoke tests for the vendored ``ismn_stm`` reader (ADR-0034).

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
    parser_ismn,
    stable_gpi,
)
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.parser_ismn import parse_stm_file

#: Sentinel for "the caller did not mention ``quality_flags``" — distinct
#: from an explicit ``None``, which is the accept-every-flag opt-out.
_UNSET = object()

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
    quality_flags: object = _UNSET,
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
    # ``_UNSET`` means "leave the key out entirely" so the reader's
    # G-only default applies; an explicit ``None`` is the documented
    # accept-every-flag opt-out and must reach the reader as a key.
    if quality_flags is not _UNSET:
        options["quality_flags"] = quality_flags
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
    return f"{network}_{network}_{station}_sm_0.0000_0.0500_ThetaProbe-ML2X_{start}_{end}.stm"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_ismn_stm_is_registered() -> None:
    """The reader is wired into READER_REGISTRY under the name ``ismn_stm``."""
    assert READER_REGISTRY["ismn_stm"] is IsmnStmReader


# ---------------------------------------------------------------------------
# Header-only grid discovery (Task 85)
#
# ``grid`` needs only the header; it used to obtain it via
# ``parse_stm_file``, which parsed every data row of every file and then
# threw them away. On the all-networks ISMN archive that was tens of GB
# parsed twice per convert. These tests pin (a) that the fast path agrees
# with the full parse about file identity, and (b) that the walk is
# observable.
# ---------------------------------------------------------------------------


def test_parse_stm_header_agrees_with_full_parse(tmp_path) -> None:
    """``parse_stm_header`` and ``parse_stm_file`` must not disagree
    about a file's identity -- both delegate to ``_derive_header``."""
    stm = tmp_path / "COSMOS" / "ARM-1" / _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[("2010/07/22", "05:00", 0.171, "G")],
    )
    full_header, sensors = parse_stm_file(stm)
    fast_header, fast_sensor = parser_ismn.parse_stm_header(stm)
    assert fast_header == full_header
    assert fast_sensor is not None and sensors
    assert fast_sensor == sensors[0].sensor


def test_parse_stm_header_does_not_read_value_rows(tmp_path, monkeypatch) -> None:
    """The whole point: the fast path must not run ``iter_value_rows``.

    Pinned by making ``iter_value_rows`` raise. If ``parse_stm_header``
    ever regresses to a full parse, this fails instead of silently
    re-introducing the double parse of the whole archive.
    """
    stm = tmp_path / "COSMOS" / "ARM-1" / _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[("2010/07/22", "05:00", 0.171, "G")],
    )

    def _boom(*args, **kwargs):
        raise AssertionError("parse_stm_header must not parse value rows")

    monkeypatch.setattr(parser_ismn, "iter_value_rows", _boom)
    header, sensor = parser_ismn.parse_stm_header(stm)
    assert header is not None
    assert sensor is not None
    assert header.lat == pytest.approx(36.60540)


def test_grid_does_not_parse_value_rows(tmp_path, monkeypatch) -> None:
    """``grid`` is the caller that made discovery expensive; it must
    now stay on the header-only path even when value rows are poison."""
    for i in range(3):
        stm = (
            tmp_path
            / "COSMOS"
            / f"ARM-{i}"
            / _stm_filename("COSMOS", f"ARM-{i}", "20100101", "20100723")
        )
        _write_stm(
            stm,
            network="COSMOS",
            station=f"ARM-{i}",
            lat=36.60540 + i,
            lon=-97.48780,
            rows=[("2010/07/22", "05:00", 0.171, "G")],
        )

    def _boom(*args, **kwargs):
        raise AssertionError("grid discovery must not parse value rows")

    monkeypatch.setattr(parser_ismn, "iter_value_rows", _boom)
    grid = IsmnStmReader(_make_dataset(tmp_path)).grid
    assert len(grid.gpis) == 3


def test_parse_stm_header_skips_unusable_files(tmp_path) -> None:
    """The three skip cases stay in lockstep with ``parse_stm_file``:
    bad filename, empty file, unparseable header."""
    bad_name = tmp_path / "not_an_ismn_file.stm"
    bad_name.write_text("junk\n", encoding="utf-8")
    empty = tmp_path / "empty.stm"
    empty.write_text("", encoding="utf-8")

    good_dir = tmp_path / "COSMOS" / "ARM-1"
    good_dir.mkdir(parents=True, exist_ok=True)
    bad_header = good_dir / _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    bad_header.write_text("this is not an ISMN header line\n2010/07/22 05:00 0.1 G\n", "utf-8")

    for path in (bad_name, empty, bad_header):
        assert parser_ismn.parse_stm_header(path) == (None, None), path
        assert parse_stm_file(path) == (None, []), path


def test_grid_logs_progress_with_percent(tmp_path, caplog) -> None:
    """A multi-minute walk must be observable, not silent."""
    for i in range(10):
        stm = (
            tmp_path
            / "COSMOS"
            / f"ARM-{i}"
            / _stm_filename("COSMOS", f"ARM-{i}", "20100101", "20100723")
        )
        _write_stm(
            stm,
            network="COSMOS",
            station=f"ARM-{i}",
            lat=36.6 + i,
            lon=-97.4,
            rows=[("2010/07/22", "05:00", 0.171, "G")],
        )

    with caplog.at_level("INFO", logger="next_qa4raster_convert.readers.ismn_stm"):
        grid = IsmnStmReader(_make_dataset(tmp_path)).grid
    assert len(grid.gpis) == 10

    progress = [r.getMessage() for r in caplog.records if "grid discovery" in r.getMessage()]
    assert progress, "grid discovery emitted no progress"
    assert any("10/10" in m for m in progress), progress
    assert any("complete" in m for m in progress), progress


def test_read_logs_progress(tmp_path, caplog) -> None:
    """``read`` is the other long phase; it reports too."""
    for i in range(10):
        stm = (
            tmp_path
            / "COSMOS"
            / f"ARM-{i}"
            / _stm_filename("COSMOS", f"ARM-{i}", "20100101", "20100723")
        )
        _write_stm(
            stm,
            network="COSMOS",
            station=f"ARM-{i}",
            lat=36.6 + i,
            lon=-97.4,
            rows=[("2010/07/22", "05:00", 0.171, "G")],
        )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = reader.grid
    with caplog.at_level("INFO", logger="next_qa4raster_convert.readers.ismn_stm"):
        reader.read(
            grid.gpis,
            grid.lons,
            grid.lats,
            (datetime(2010, 1, 1), datetime(2010, 12, 31)),
        )

    progress = [
        r.getMessage()
        for r in caplog.records
        if "read " in r.getMessage() or "read c" in r.getMessage()
    ]
    assert progress, "read emitted no progress"
    assert any("10/10" in m for m in progress), progress


def test_count_stm_files_matches_the_walk(tmp_path) -> None:
    """``_count_stm_files`` only exists to give ``grid`` a denominator;
    if it drifts from ``_iter_stm_files`` the percentage lies."""
    for net in ("COSMOS", "SMAPVEX"):
        for i in range(3):
            stm = tmp_path / net / f"ST-{i}" / _stm_filename(net, f"ST-{i}", "20100101", "20100723")
            _write_stm(
                stm,
                network=net,
                station=f"ST-{i}",
                lat=36.6 + i,
                lon=-97.4,
                rows=[("2010/07/22", "05:00", 0.171, "G")],
            )
    reader = IsmnStmReader(_make_dataset(tmp_path))
    assert reader._count_stm_files() == len(list(reader._iter_stm_files()))

    # ...and honours network_filter the same way.
    filtered = IsmnStmReader(_make_dataset(tmp_path, network_filter=["COSMOS"]))
    assert filtered._count_stm_files() == len(list(filtered._iter_stm_files())) == 3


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
    result: ReadResult = reader.read(gpis=[gpi], lons=[-97.48780], lats=[36.60540], period=period)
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
    result = reader.read(gpis=[gpi], lons=[-97.48780], lats=[36.60540], period=period)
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


# ---------------------------------------------------------------------------
# Quality-flag filter (rev H, per ADR-0042)
# ---------------------------------------------------------------------------

#: Good / dubious / good — the middle observation must not survive the
#: default filter, and must not leave a timestamp behind either.
_MIXED_ROWS = [
    ("2010/07/22", "05:00", 0.171, "G"),
    ("2010/07/22", "06:00", 0.169, "D"),
    ("2010/07/22", "07:00", 0.173, "G"),
]
_MIXED_PERIOD = (datetime(2010, 7, 22, 5, 0), datetime(2010, 7, 22, 7, 0))


def _write_mixed_tree(tmp_path) -> Path:
    """One station whose series mixes ``G`` and ``D`` quality flags."""
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=_MIXED_ROWS,
    )
    return stm


def test_quality_filter_defaults_to_g_only(tmp_path) -> None:
    """With no ``quality_flags`` option, only ``G`` observations survive.

    Per ``SPEC-convert.md`` rev H § Resolved Decisions #10 / ADR-0042:
    a non-accepted row is **dropped**, so it contributes neither a value
    nor a timestamp.
    """
    stm = _write_mixed_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    arr = result.data["soil_moisture"]
    assert arr.shape == (2, 1), (
        f"expected 2 of 3 rows kept (G-only), got shape {arr.shape} — "
        "the ismn_stm default is no longer G-only (ADR-0042)"
    )
    assert arr[:, 0].tolist() == pytest.approx([0.171, 0.173])
    # The rejected observation's timestamp is gone from the axis too.
    assert [ts.hour for ts in result.times] == [5, 7]


def test_quality_filter_null_accepts_every_flag(tmp_path) -> None:
    """``"quality_flags": null`` is the documented accept-all opt-out."""
    stm = _write_mixed_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, quality_flags=None))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    arr = result.data["soil_moisture"]
    assert arr.shape == (3, 1)
    assert arr[:, 0].tolist() == pytest.approx([0.171, 0.169, 0.173])
    assert [ts.hour for ts in result.times] == [5, 6, 7]


def test_quality_filter_accepts_a_custom_set_case_insensitively(tmp_path) -> None:
    """An explicit list is the accepted set, matched case-insensitively."""
    stm = _write_mixed_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, quality_flags=["g", "d"]))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    assert result.data["soil_moisture"].shape == (3, 1)


def test_quality_filter_accepts_a_bare_flag_string(tmp_path) -> None:
    """A one-flag string is treated as a one-flag list, not split into chars."""
    stm = _write_mixed_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, quality_flags="d"))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    arr = result.data["soil_moisture"]
    assert arr.shape == (1, 1)
    assert arr[0, 0] == pytest.approx(0.169)
    assert [ts.hour for ts in result.times] == [6]


def test_quality_filter_drops_rows_without_a_flag(tmp_path) -> None:
    """A row whose flag column is absent parses as ``""`` and is not ``G``.

    The parser tolerates a 3-token value line
    (``parser_ismn.iter_value_rows``), so a truncated or hand-built
    ``.stm`` yields an empty flag — which the default filter rejects.
    """
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    stm.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{'COSMOS':<14s}{'COSMOS':<14s}{'ARM-1':<18s}"
        f"{36.60540:9.5f} {-97.48780:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X\n"
    )
    stm.write_text(
        header + "2010/07/22 05:00 0.171\n2010/07/22 06:00 0.169 G\n",
        encoding="utf-8",
    )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    arr = result.data["soil_moisture"]
    assert arr.shape == (1, 1)
    assert arr[0, 0] == pytest.approx(0.169)
    assert [ts.hour for ts in result.times] == [6]


def test_quality_filter_all_rejected_keeps_parallel_station_row(tmp_path) -> None:
    """A station with no accepted observation keeps its N column and row.

    ``SPEC-convert.md`` rev D #8 / rev H: the station's
    ``.q4r/ismn_stations.json`` row stays 1:1 with ``lat``/``lon``/``gpi``,
    with ``original_timestamp_index = -1``, and the column is all-NaN.
    """
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[("2010/07/22", "05:00", 0.171, "D")],
    )

    reader = IsmnStmReader(_make_dataset(tmp_path))
    result = reader.read([stable_gpi(stm)], [-97.48780], [36.60540], _MIXED_PERIOD)

    assert result.data["soil_moisture"].shape == (0, 1)
    assert len(result.meta["gpi"]) == 1
    station_rows = result.ismn_stations
    assert station_rows is not None and len(station_rows) == 1
    # ``station_id`` is column 5 in the sensor-level layout
    # [land_pixel_id, network, depth_from, depth_to, sensor_type,
    #  station_id, lat, lon, original_timestamp_index] (rev I #12).
    assert station_rows[0][5] == "ARM-1"
    # No in-period observation → ``original_timestamp_index`` is -1.
    assert station_rows[0][8] == -1, (
        "a station whose only observations were quality-rejected must still "
        "carry a parallel row with original_timestamp_index = -1"
    )
