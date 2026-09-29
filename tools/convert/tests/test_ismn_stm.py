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

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from next_qa4raster_convert.readers import (
    READER_REGISTRY,
    GridInfo,
    IsmnStmReader,
    ReaderError,
    ReadResult,
    parser_ismn,
    stable_gpi,
)
from next_qa4raster_convert.readers import ismn_stm as ismn_stm_module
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
    land_snap: str | None = None,
    time_aggregation: str | None = None,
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
    if land_snap is not None:
        options["land_snap"] = land_snap
    if time_aggregation is not None:
        options["time_aggregation"] = time_aggregation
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


# ---------------------------------------------------------------------------
# O(T x N) memory instead of O(observations) (rev K, Task 91)
#
# Pre-rev-K, ``read`` appended one Python dict per observation and pivoted
# at the end. Measured on the all-networks archive: 21 GB at 10% of the
# files, projecting to ~200 GB -- the convert could not complete on a
# 32 GB box. The cost scaled with the number of observations rather than
# with the output shape, so no constant factor saved it.
#
# These tests pin the *complexity*, not a byte count, by growing the
# observation count and asserting the retained size stays flat.
# ---------------------------------------------------------------------------


def _build_long_stm(
    root: Path,
    n_stations: int,
    n_hours: int,
    *,
    n_rejected: int = 0,
) -> None:
    """One sensor per station, each with ``n_hours`` hourly observations.

    Hours are laid out on a real calendar (``2010-07-22 00:00`` onward) so
    every emitted timestamp is valid -- hour 24 is not a time.

    ``n_rejected`` appends rows carrying quality flag ``D``, which the
    reader parses and then discards. They are the lever for growing the
    *parsed row count* while holding ``T`` and ``N`` fixed, which is how
    the memory test below isolates the two.
    """
    base = datetime(2010, 7, 22, 0, 0)
    for i in range(n_stations):
        stm = (
            root
            / "COSMOS"
            / f"ST-{i:03d}"
            / _stm_filename("COSMOS", f"ST-{i:03d}", "20100101", "20100723")
        )
        rows = []
        for h in range(n_hours):
            ts = base + timedelta(hours=h)
            rows.append(
                (
                    f"{ts.year:04d}/{ts.month:02d}/{ts.day:02d}",
                    f"{ts.hour:02d}:{ts.minute:02d}",
                    0.15 + 0.001 * h,
                    "G",
                )
            )
        # Same timestamps, flag D: parsed, then dropped by the
        # quality-flag filter (rev H). They widen the parsed row count
        # without adding a timestamp or a non-NaN cell.
        rows += [
            ("2010/07/22", f"{h % 24:02d}:{h // 24 % 60:02d}", 0.9, "D") for h in range(n_rejected)
        ]
        _write_stm(
            stm,
            network="COSMOS",
            station=f"ST-{i:03d}",
            lat=36.6 + i * 1e-4,
            lon=-97.4,
            rows=rows,
        )


def _read_root(root: Path, period):
    reader = IsmnStmReader(_make_dataset(root))
    grid = reader.grid
    return reader.read(grid.gpis, grid.lons, grid.lats, period)


def test_read_memory_does_not_scale_with_observation_count(tmp_path) -> None:
    """Parsed rows must not drive what ``read`` retains.

    Both fixtures have 4 sensors x 24 hourly timestamps, so ``T`` and
    ``N`` -- and therefore the output shape and its byte count -- are
    identical. The second fixture has 20x the *parsed rows*, because each
    file also carries 480 quality-``D`` rows that the reader parses and
    then discards.

    Under the old dict-per-row design the second read retained 20x more.
    Under ``O(T x N)`` the two results are byte-for-byte the same size,
    which is the invariant that makes an all-networks convert feasible.
    """
    lean, fat = tmp_path / "lean", tmp_path / "fat"
    _build_long_stm(lean, n_stations=4, n_hours=24)
    _build_long_stm(fat, n_stations=4, n_hours=24, n_rejected=480)

    period = (datetime(2010, 1, 1), datetime(2010, 12, 31))
    r_lean = _read_root(lean, period)
    r_fat = _read_root(fat, period)

    a, b = r_lean.data["soil_moisture"], r_fat.data["soil_moisture"]
    # Same output shape: T (24 distinct hours) and N (4 sensors) unchanged.
    assert a.shape == b.shape == (24, 4)
    # Same retained bytes, despite 20x the rows having been parsed.
    assert a.nbytes == b.nbytes == 24 * 4 * 8
    # And identical content -- the rejected rows really were discarded
    # rather than smuggled in.
    np.testing.assert_array_equal(np.isnan(a), np.isnan(b))
    np.testing.assert_allclose(a[~np.isnan(a)], b[~np.isnan(b)])
    assert int(np.count_nonzero(~np.isnan(b))) == 96


def test_read_returns_dense_output_not_long_format(tmp_path) -> None:
    """The (T, N) dense array is built directly, with no pivot step.

    Structural proof that the long-format intermediate is gone: the
    reader exposes no row list, and the result is the dense array the
    writer expects.
    """
    _build_long_stm(tmp_path, n_stations=3, n_hours=48)
    result = _read_root(tmp_path, (datetime(2010, 1, 1), datetime(2010, 12, 31)))
    arr = result.data["soil_moisture"]
    assert arr.ndim == 2
    assert arr.shape == (48, 3)
    assert len(result.times) == 48
    assert result.times.is_monotonic_increasing
    # Columns follow the caller's gpi order, 1:1 with the station rows.
    assert len(result.meta["gpi"]) == 3
    assert result.ismn_stations is not None and len(result.ismn_stations) == 3


def test_timestamp_scan_does_not_build_datetimes_per_row(tmp_path, monkeypatch) -> None:
    """Pass 1 must stay cheap: one ``strptime`` per *distinct* timestamp,
    not per row. A regression to the old cost is invisible in the output,
    so it is pinned here by counting ``strptime`` calls.
    """
    _build_long_stm(tmp_path, n_stations=2, n_hours=120)
    root = tmp_path

    calls = {"n": 0}
    real_strptime = datetime.strptime

    class _CountingDT(datetime):
        @classmethod
        def strptime(cls, s, fmt):  # noqa: N802 - matching datetime's API
            calls["n"] += 1
            return real_strptime(s, fmt)

    monkeypatch.setattr(ismn_stm_module, "datetime", _CountingDT)
    _read_root(root, (datetime(2010, 1, 1), datetime(2010, 12, 31)))

    # 120 distinct hours -> 120 strptime calls when materialising `times`.
    # The old design would have made one per row (2 sensors x 120 = 240)
    # in the scan alone, plus 240 more in the fill pass.
    assert calls["n"] == 120, calls["n"]


# ---------------------------------------------------------------------------
# ``land_snap``: error (default) vs skip (rev L, Task 92)
#
# Measured on the all-networks archive: 297 of 15 873 sensors across 6 of
# 86 networks sit on open water and cannot be placed on the frozen M09
# land set at any defensible radius (257 remain unplaceable even at
# 500 km). "error" keeps rev F's hard failure; "skip" drops the sensor's
# whole column and names it in the log.
# ---------------------------------------------------------------------------

#: Mid-ocean, ~600 km from the nearest land -- the HOBE 1.01 class of
#: station that made the all-networks convert fail.
_OCEAN = (1.0100, 56.0193)
#: Central Oklahoma, comfortably on land.
_LAND = (36.60540, -97.48780)


def _write_ocean_and_land_stm(root: Path) -> tuple[Path, Path]:
    """One unplaceable (ocean) sensor and one placeable (land) sensor."""
    ocean = (
        root
        / "HOBE"
        / "1.01"
        / _stm_filename("HOBE", "1.01", "20100101", "20100723").replace("soil_moisture", "sm")
    )
    _write_stm(
        ocean,
        network="HOBE",
        station="1.01",
        lat=_OCEAN[0],
        lon=_OCEAN[1],
        rows=[("2010/07/22", "05:00", 0.31, "G")],
    )
    land = root / "COSMOS" / "ARM-1" / _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    _write_stm(
        land,
        network="COSMOS",
        station="ARM-1",
        lat=_LAND[0],
        lon=_LAND[1],
        rows=[("2010/07/22", "05:00", 0.171, "G")],
    )
    return ocean, land


def test_parse_header_handles_a_numeric_station_name() -> None:
    """A station name that is itself a number must not shift the fields.

    The ISMN ``HOBE`` network names its stations ``1.01``, ``1.02``, ...
    A bare "first run of 5 floats" scan matches the *station name* as
    ``lat`` and shifts every later field by one, so the header would
    report lat == lon == 1.01, an empty station, and the elevation /
    depth / instrument read from the wrong tokens. Found via the
    all-networks convert, where those sensors landed in the Gulf of
    Guinea and failed the land snap.
    """
    line = (
        f"{'HOBE':<14s}{'HOBE':<14s}{'1.01':<18s}"
        f"{1.0100:9.5f} {56.0193:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X"
    )
    header = parser_ismn.parse_header(line)
    assert header.network == "HOBE"
    assert header.station == "1.01"
    assert header.lat == pytest.approx(1.0100)
    assert header.lon == pytest.approx(56.0193)
    assert header.elevation == pytest.approx(300.0)
    assert header.depth_from == pytest.approx(0.0)
    assert header.depth_to == pytest.approx(0.05)
    assert header.instrument == "ThetaProbe ML2X"


def test_parse_header_still_handles_a_alphabetic_station_name() -> None:
    """The ordinary case is unchanged by the numeric-name fix."""
    line = (
        f"{'COSMOS':<14s}{'COSMOS':<14s}{'ARM-1':<18s}"
        f"{36.60540:9.5f} {-97.48780:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X"
    )
    header = parser_ismn.parse_header(line)
    assert header.station == "ARM-1"
    assert header.lat == pytest.approx(36.60540)
    assert header.lon == pytest.approx(-97.48780)
    assert header.depth_to == pytest.approx(0.05)


def test_parse_header_handles_a_numeric_instrument() -> None:
    """A numeric instrument must not push the numeric tail one token late.

    The other end of the same ambiguity as the numeric station name: the
    ISMN ``ROMPS`` network's instrument is the token ``107``, so the
    float run is six long from the right. Taking the *last* five floats
    of the run would report ``lat = 70.639`` instead of ``41.99651``.
    Only the filename's station name distinguishes the two.
    """
    line = (
        f"{'ROMPS':<14s}{'ROMPS':<14s}{'Maydantal':<18s}"
        f"{41.99651:9.5f} {70.63916:9.5f}                 1446.7 0.4000 0.4000 107"
    )
    header = parser_ismn.parse_header(line, station_name="Maydantal")
    assert header.station == "Maydantal"
    assert header.lat == pytest.approx(41.99651)
    assert header.lon == pytest.approx(70.63916)
    assert header.elevation == pytest.approx(1446.7)
    assert header.depth_from == pytest.approx(0.4)
    assert header.depth_to == pytest.approx(0.4)
    assert header.instrument == "107"


def test_parse_header_station_name_mismatch_falls_back(tmp_path) -> None:
    """A station name that is not in the header falls back to the
    heuristic rather than silently parsing the wrong offsets."""
    line = (
        f"{'COSMOS':<14s}{'COSMOS':<14s}{'ARM-1':<18s}"
        f"{36.60540:9.5f} {-97.48780:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X"
    )
    header = parser_ismn.parse_header(line, station_name="SOME-OTHER-STATION")
    assert header.lat == pytest.approx(36.60540)
    assert header.lon == pytest.approx(-97.48780)


def test_land_snap_error_is_the_default_and_still_raises(tmp_path) -> None:
    """rev F's hard error is unchanged when the option is not set."""
    _write_ocean_and_land_stm(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = reader.grid
    with pytest.raises(ReaderError, match="snap radius"):
        reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)


def test_land_snap_skip_drops_the_unplaceable_column(tmp_path) -> None:
    """``land_snap="skip"`` removes the sensor from the N axis entirely."""
    ocean, land = _write_ocean_and_land_stm(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, land_snap="skip"))
    grid = reader.grid
    assert len(grid.gpis) == 2, "both sensors should be discovered"

    result = reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)
    assert result.data["soil_moisture"].shape[1] == 1
    # The survivor is the land sensor, and it kept its value.
    assert result.meta["gpi"].tolist() == [stable_gpi(land)]
    assert stable_gpi(ocean) not in result.meta["gpi"].tolist()
    assert result.data["soil_moisture"][0, 0] == pytest.approx(0.171)


def test_land_snap_skip_keeps_station_rows_parallel(tmp_path) -> None:
    """The sidecar stays 1:1 with the N axis after a drop."""
    _write_ocean_and_land_stm(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, land_snap="skip"))
    grid = reader.grid
    result = reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)
    rows = result.ismn_stations
    assert rows is not None
    assert len(rows) == 1
    assert len(rows) == len(result.meta["gpi"]) == result.data["soil_moisture"].shape[1]
    assert rows[0][1] == "COSMOS"
    assert rows[0][5] == "ARM-1"


def test_land_snap_skip_names_the_dropped_sensors(tmp_path, caplog) -> None:
    """The log must say *which* sensors were dropped, not just how many."""
    _write_ocean_and_land_stm(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, land_snap="skip"))
    grid = reader.grid
    with caplog.at_level("WARNING", logger="next_qa4raster_convert.readers.ismn_stm"):
        reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)
    messages = "\n".join(r.getMessage() for r in caplog.records)
    assert "land_snap=skip" in messages
    assert "dropping 1 sensor" in messages
    assert "HOBE" in messages and "1.01" in messages


def test_land_snap_raises_before_reading_any_values(tmp_path, monkeypatch) -> None:
    """The failure must be immediate, not 2 h 53 m in.

    Land pixels are resolved before the data is read, so an unplaceable
    station costs a header parse rather than a full archive pass. This is
    what makes the option usable at all on the all-networks archive.
    """
    _write_ocean_and_land_stm(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = reader.grid

    def _boom(*args, **kwargs):
        raise AssertionError("land_snap must resolve before any value rows are parsed")

    monkeypatch.setattr(ismn_stm_module, "iter_timestamp_keys", _boom)
    with pytest.raises(ReaderError, match="snap radius"):
        reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)


def test_land_snap_rejects_an_unknown_mode(tmp_path) -> None:
    """A typo in the option is a config error, not a silent fallback."""
    _write_ocean_and_land_stm(tmp_path)
    with pytest.raises(ReaderError, match="land_snap must be"):
        IsmnStmReader(_make_dataset(tmp_path, land_snap="nope"))


def test_land_snap_skip_is_a_noop_when_everything_places(tmp_path) -> None:
    """With nothing unplaceable, "skip" behaves exactly like "error"."""
    fname = _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    stm = tmp_path / "COSMOS" / "ARM-1" / fname
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=_LAND[0],
        lon=_LAND[1],
        rows=[("2010/07/22", "05:00", 0.171, "G")],
    )
    reader = IsmnStmReader(_make_dataset(tmp_path, land_snap="skip"))
    grid = reader.grid
    result = reader.read(grid.gpis, grid.lons, grid.lats, _MIXED_PERIOD)
    assert result.data["soil_moisture"].shape == (1, 1)
    assert result.data["soil_moisture"][0, 0] == pytest.approx(0.171)


# ---------------------------------------------------------------------------
# ``time_aggregation: daily`` (rev M, Task 94)
#
# NSMC, SMAP and FY-3 are all already daily; ISMN hourly was the only
# mismatch. Collapsing ISMN to a daily mean of its accepted (quality-G)
# observations puts every campaign product on one cadence, and cuts the
# dense output from 16.7 GB to ~687 MB.
# ---------------------------------------------------------------------------


def _write_daily_fixture(root: Path) -> Path:
    """Three days x 4 hours for one sensor, plus a bad-flag row and a
    sentinel row that must both stay out of the mean."""
    stm = root / "COSMOS" / "ARM-1" / _stm_filename("COSMOS", "ARM-1", "20100101", "20100723")
    rows = [
        # 2010-07-22: 0.10, 0.20, 0.30 -> mean 0.20
        ("2010/07/22", "00:00", 0.10, "G"),
        ("2010/07/22", "06:00", 0.20, "G"),
        ("2010/07/22", "12:00", 0.30, "G"),
        # 2010-07-23: a sentinel (not a measurement) and a bad flag.
        # Only 0.50 is an accepted observation -> mean 0.50.
        ("2010/07/23", "00:00", -9999.0, "G"),
        ("2010/07/23", "06:00", 0.50, "G"),
        ("2010/07/23", "12:00", 9.99, "D"),
        # 2010-07-24: a single accepted observation, no coverage floor.
        ("2010/07/24", "00:00", 0.70, "G"),
    ]
    _write_stm(
        stm,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=rows,
    )
    return stm


_DAY_PERIOD = (datetime(2010, 1, 1), datetime(2010, 12, 31))


def _read_daily(root: Path):
    reader = IsmnStmReader(_make_dataset(root, time_aggregation="daily"))
    grid = reader.grid
    return reader.read(grid.gpis, grid.lons, grid.lats, _DAY_PERIOD)


def test_daily_collapses_hours_into_one_row_per_day(tmp_path) -> None:
    """8 hourly rows over 3 days become 3 daily rows."""
    _write_daily_fixture(tmp_path)
    result = _read_daily(tmp_path)
    arr = result.data["soil_moisture"]
    assert arr.shape == (3, 1)
    # Midnight UTC of each day, sorted.
    assert list(result.times) == [
        pd.Timestamp("2010-07-22"),
        pd.Timestamp("2010-07-23"),
        pd.Timestamp("2010-07-24"),
    ]


def test_daily_mean_uses_only_accepted_observations(tmp_path) -> None:
    """The mean is over quality-G, non-sentinel values only.

    Day 1: (0.10 + 0.20 + 0.30) / 3 = 0.20
    Day 2: 0.50 alone -- the -9999 sentinel is not a measurement and the
           9.99 row is quality-D, so neither is averaged in.
    Day 3: 0.70 alone -- there is no coverage floor.
    """
    _write_daily_fixture(tmp_path)
    arr = _read_daily(tmp_path).data["soil_moisture"]
    assert arr[0, 0] == pytest.approx(0.20)
    assert arr[1, 0] == pytest.approx(0.50)
    assert arr[2, 0] == pytest.approx(0.70)


def test_daily_excludes_non_g_rows_of_an_accepted_day(tmp_path) -> None:
    """A non-G row must not be averaged in just because its day is
    present on the time axis.

    This is the bug the daily union key would introduce: the day is in
    the pass-1 union because *some* row of it was accepted, so a union
    membership test alone would let the 9.99 quality-D row through and
    day 2's mean would be 3.4967 instead of 0.50.
    """
    _write_daily_fixture(tmp_path)
    arr = _read_daily(tmp_path).data["soil_moisture"]
    assert arr[1, 0] == pytest.approx(0.50)
    assert arr[1, 0] < 1.0, "the quality-D value leaked into the daily mean"


def test_daily_hourly_and_daily_agree_on_the_time_axis(tmp_path) -> None:
    """Daily is a collapse of the same data, not a different dataset."""
    _write_daily_fixture(tmp_path)
    hourly_reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = hourly_reader.grid
    hourly = hourly_reader.read(grid.gpis, grid.lons, grid.lats, _DAY_PERIOD)
    daily = _read_daily(tmp_path)

    # Every daily timestamp is midnight of a date the hourly axis covers.
    hourly_days = {ts.normalize() for ts in hourly.times}
    assert set(daily.times).issubset(hourly_days)

    # And the mean equals the mean of that day's hourly values. Group the
    # hourly array by normalised date -- ``.loc`` would be a label lookup
    # and would return only the midnight row, not the day.
    normalised = pd.Series(hourly.times).dt.normalize()
    hourly_by_day = (
        pd.DataFrame(hourly.data["soil_moisture"], index=normalised).groupby(level=0).mean()
    )
    for i, ts in enumerate(daily.times):
        expected = hourly_by_day.loc[ts].iloc[0]
        assert daily.data["soil_moisture"][i, 0] == pytest.approx(expected)


def test_daily_original_timestamp_index_points_at_the_daily_axis(tmp_path) -> None:
    """The sidecar indexes the *daily* axis, so the first accepted
    observation is day 0 rather than the first hour of day 0."""
    _write_daily_fixture(tmp_path)
    result = _read_daily(tmp_path)
    rows = result.ismn_stations
    assert rows is not None
    assert rows[0][8] == 0


def test_daily_rejects_an_unknown_aggregation(tmp_path) -> None:
    _write_daily_fixture(tmp_path)
    with pytest.raises(ReaderError, match="time_aggregation must be"):
        IsmnStmReader(_make_dataset(tmp_path, time_aggregation="weekly"))


def test_hourly_remains_the_default(tmp_path) -> None:
    """Omitting the option keeps the pre-rev-M hourly behaviour."""
    _write_daily_fixture(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = reader.grid
    result = reader.read(grid.gpis, grid.lons, grid.lats, _DAY_PERIOD)
    # The fixture has 7 in-window rows; the quality-D one is rejected, so
    # 6 timestamps reach the axis. The sentinel keeps its timestamp and
    # surfaces as NaN.
    assert len(result.times) == 6
    assert result.data["soil_moisture"].shape[0] == 6
    # The sentinel hour is present on the axis but holds NaN.
    sentinel_at = list(result.times).index(pd.Timestamp("2010-07-23 00:00"))
    assert np.isnan(result.data["soil_moisture"][sentinel_at, 0])


# ---------------------------------------------------------------------------
# ``variable_filter`` actually filters (rev O, Task 96)
#
# A filter is only tested by a file it must *reject*. Every other fixture
# in this module uses an ``sm`` filename, so "filtered" and "unfiltered"
# give the same answer -- which is exactly why the broken filter went
# unnoticed: it silently accepted every variable in the archive.
# ---------------------------------------------------------------------------


def _write_mixed_variable_tree(root: Path) -> dict[str, int]:
    """One station per ISMN variable, all at 0.0-0.0 m depth.

    Soil temperature at 0 m passes the 0-0.2 m depth filter, so a
    depth-only config cannot be defended against this -- only the
    variable filter can.
    """
    expected = {"sm": 1, "ts": 1, "ta": 1, "p": 1, "sd": 1}
    for variable in expected:
        # Station names carry no underscore: ISMN filenames are parsed
        # positionally, so "st_sm" would shift the variable token.
        station = f"st{variable}"
        stm = (
            root
            / "MIXED"
            / station
            / (f"MIXED_MIXED_{station}_{variable}_0.000000_0.000000_Probe_20100101_20241231.stm")
        )
        _write_stm(
            stm,
            network="MIXED",
            station=station,
            lat=36.60540,
            lon=-97.48780,
            rows=[("2020/06/01", "06:00", 0.25 if variable == "sm" else 18.0, "G")],
        )
    return expected


# Named distinctly from the 2010-based ``_MIXED_PERIOD`` further down this
# module: a module-level rebind of that name would silently retarget
# these tests to the wrong year.
_VAR_2020_PERIOD = (datetime(2020, 1, 1), datetime(2020, 12, 31))


def test_variable_filter_rejects_other_variables(tmp_path) -> None:
    """``variable: "sm"`` must drop the ts/ta/p/sd files.

    Regression for rev O. The token form ``"sm"`` did not resolve, the
    filter silently became "accept everything", and 48.4% of the
    resulting store was not soil moisture.
    """
    _write_mixed_variable_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path))
    grid = reader.grid
    assert len(grid.gpis) == 1, "only the sm file may survive the variable filter"

    result = reader.read(grid.gpis, grid.lons, grid.lats, _VAR_2020_PERIOD)
    arr = result.data["soil_moisture"]
    assert arr.shape[1] == 1
    # The surviving value is the sm one (0.25), not a temperature (18.0).
    assert arr[0, 0] == pytest.approx(0.25)
    assert result.ismn_stations[0][5] == "stsm"


def test_variable_filter_accepts_the_long_form_too(tmp_path) -> None:
    """``"soil_moisture"`` must filter identically to ``"sm"``.

    The long form is what ``dataset.variable.short_name`` carries, so it
    is the other half of the same contract.
    """
    _write_mixed_variable_tree(tmp_path)
    reader = IsmnStmReader(_make_dataset(tmp_path, variable_filter="soil_moisture"))
    assert len(reader.grid.gpis) == 1


def test_long_form_and_token_form_select_the_same_files(tmp_path) -> None:
    """The two spellings must not drift apart."""
    _write_mixed_variable_tree(tmp_path)
    token_form = IsmnStmReader(_make_dataset(tmp_path, variable_filter="sm"))
    long_form = IsmnStmReader(_make_dataset(tmp_path, variable_filter="soil_moisture"))
    assert token_form.grid.gpis == long_form.grid.gpis


def test_short_name_to_token_resolves_both_spellings() -> None:
    assert ismn_stm_module._short_name_to_token("sm") == "sm"
    assert ismn_stm_module._short_name_to_token("soil_moisture") == "sm"
    assert ismn_stm_module._short_name_to_token("ts") == "ts"
    assert ismn_stm_module._short_name_to_token("soil_temperature") == "ts"
    # Genuinely unknown stays unknown.
    assert ismn_stm_module._short_name_to_token("nonsense") is None


def test_unknown_variable_filter_warns_rather_than_silently_matching_all(tmp_path, caplog) -> None:
    """An unresolvable filter must be visible in the log.

    "Silently no filter" is the defect; a warning is the minimum honest
    behaviour. It is a warning, not an error, because
    ``VARIABLE_CODES`` is incomplete against the real archive (it lists
    ``swe``/``ssm`` where the files use ``sweq``/``tsf``/``su``) -- see
    Task 97.
    """
    _write_mixed_variable_tree(tmp_path)
    with caplog.at_level("WARNING", logger="next_qa4raster_convert.readers.ismn_stm"):
        reader = IsmnStmReader(_make_dataset(tmp_path, variable_filter="nonsense"))
    assert "matches no known ISMN variable" in caplog.text
    # And it really is unfiltered -- documented, not accidental.
    assert len(reader.grid.gpis) == 5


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
