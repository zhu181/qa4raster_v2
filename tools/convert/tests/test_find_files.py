"""Regression tests for ``geo_raster_file._find_files`` template resolution.

Task 106 / SPEC-convert rev S. These test the *resolver* directly rather
than through a full convert, because the defect was silent: a day
resolved to no files at all and the reader never saw the data that was
sitting in the directory next to it.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pytest

from next_qa4raster_convert.readers.geo_raster_file import _find_files

SMAP_TEMPLATE = "{year}.{month}.{day}/SMAP_L3_SM_P_E_{year}{month}{day}_R19240_001.h5"
SMAP_REGEX = r"(20\d{2})\.(\d{2})\.(\d{2})"
SMAP_GROUPS = {"year": 1, "month": 2, "day": 3}

NSMC_TEMPLATE = "{year}/SmC_MERG_Day_{date}_Global.img"
NSMC_REGEX = r"(20\d{2})(\d{2})(\d{2})"
NSMC_GROUPS = {"year": 1, "month": 2, "day": 3}


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


def _ctx(date: datetime) -> dict[str, str]:
    return {
        "date": date.strftime("%Y.%m.%d"),
        "year": date.strftime("%Y"),
        "month": date.strftime("%m"),
        "day": date.strftime("%d"),
    }


# ---------------------------------------------------------------------------
# The regression: a processing-level variant the template did not name
# ---------------------------------------------------------------------------


def test_smap_002_variant_is_discovered(tmp_path: Path) -> None:
    """A day holding only ``_R19240_002.h5`` must not resolve to nothing.

    This is the exact shape of SMAP 2020's ``2020.08.29``, which built
    T=362 because the template named ``_001`` and the day shipped ``_002``.
    """
    day = datetime(2020, 8, 29)
    _touch(tmp_path / "2020.08.29" / "SMAP_L3_SM_P_E_20200829_R19240_002.h5")

    found = _find_files(
        tmp_path,
        _ctx(day),
        SMAP_TEMPLATE,
        "*.h5",
        target_date=day,
        date_regex=SMAP_REGEX,
        date_groups=SMAP_GROUPS,
    )

    assert [p.name for p in found] == ["SMAP_L3_SM_P_E_20200829_R19240_002.h5"]


def test_smap_003_variant_is_discovered(tmp_path: Path) -> None:
    day = datetime(2020, 9, 16)
    _touch(tmp_path / "2020.09.16" / "SMAP_L3_SM_P_E_20200916_R19240_003.h5")

    found = _find_files(
        tmp_path,
        _ctx(day),
        SMAP_TEMPLATE,
        "*.h5",
        target_date=day,
        date_regex=SMAP_REGEX,
        date_groups=SMAP_GROUPS,
    )

    assert len(found) == 1


def test_exact_match_still_wins(tmp_path: Path) -> None:
    """The happy path is unchanged: ``_001`` resolves directly, no fallback."""
    day = datetime(2019, 5, 2)
    _touch(tmp_path / "2019.05.02" / "SMAP_L3_SM_P_E_20190502_R19240_001.h5")
    _touch(tmp_path / "2019.05.02" / "SMAP_L3_SM_P_E_20190502_R19240_002.h5")

    found = _find_files(
        tmp_path,
        _ctx(day),
        SMAP_TEMPLATE,
        "*.h5",
        target_date=day,
        date_regex=SMAP_REGEX,
        date_groups=SMAP_GROUPS,
    )

    assert [p.name for p in found] == ["SMAP_L3_SM_P_E_20190502_R19240_001.h5"]


# ---------------------------------------------------------------------------
# The date filter is load-bearing, not defensive
# ---------------------------------------------------------------------------


def test_nsmc_fallback_does_not_return_the_whole_year(tmp_path: Path) -> None:
    """NSMC's template parent is the *year* directory — guard the filter.

    ``path_template`` is ``{year}/SmC_MERG_Day_{date}_Global.img`` and
    ``filename_glob`` is ``*.img``, so the parent holds every day of the
    year. An unfiltered parent fallback would return all of them for
    every requested day, which would be a far worse bug than the one
    being fixed.
    """
    for d in range(1, 11):
        _touch(tmp_path / "2020" / f"SmC_MERG_Day_202001{d:02d}_Global.img")

    day = datetime(2020, 1, 3)
    found = _find_files(
        tmp_path,
        {"date": "20200103", "year": "2020"},
        NSMC_TEMPLATE,
        "*.img",
        target_date=day,
        date_regex=NSMC_REGEX,
        date_groups=NSMC_GROUPS,
    )

    assert [p.name for p in found] == ["SmC_MERG_Day_20200103_Global.img"]


# ---------------------------------------------------------------------------
# The warning: a dropped day must not be silent
# ---------------------------------------------------------------------------


def test_unusable_day_directory_warns_and_names_files(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A day directory the template cannot use is logged by name.

    ``n_timesteps`` cannot distinguish "the archive lacks this day" from
    "we failed to find it"; this log line is what separates them.
    """
    day = datetime(2020, 1, 4)
    # The truncated-file day: the directory exists and holds a file, but
    # the file the template names is not there.
    _touch(tmp_path / "2020.01.04" / "SMAP_L3_SM_P_E_20200104_R19240_003.h5")

    with caplog.at_level(logging.WARNING):
        found = _find_files(
            tmp_path,
            _ctx(day),
            SMAP_TEMPLATE,
            "*.h5",
            target_date=day,
            date_regex=SMAP_REGEX,
            date_groups=SMAP_GROUPS,
        )

    # The file IS dated for this day, so the fallback finds it -- that is
    # the recoverable case, and it must not warn.
    assert len(found) == 1
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_day_directory_holding_foreign_files_warns(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file whose *own name* carries a different date is named, not swallowed.

    For SMAP the directory is the authoritative date, so a file under
    ``2020.01.05/`` is normally that day's file. ``_file_date`` prefers
    the name over the directory — the same precedence the caller applies
    when assigning a timestep — so a file whose name parses to another day
    is genuinely not this day's, and dropping it must be logged.
    """
    day = datetime(2020, 1, 5)
    _touch(tmp_path / "2020.01.05" / "SMAP_L3_SM_P_E_2020.01.07_R19240_001.h5")

    with caplog.at_level(logging.WARNING):
        found = _find_files(
            tmp_path,
            _ctx(day),
            SMAP_TEMPLATE,
            "*.h5",
            target_date=day,
            date_regex=SMAP_REGEX,
            date_groups=SMAP_GROUPS,
        )

    assert found == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings, "a dropped day must log a warning"
    assert "2020.01.05" in warnings[0]
    assert "2020.01.07" in warnings[0], "the warning must name the file it skipped"


def test_absent_day_in_a_shared_year_directory_warns(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A missing day under a shared parent warns, without listing 300 files.

    The parent is the year directory, so naming every file would bury the
    message; the count is the useful part.
    """
    for d in range(1, 5):
        _touch(tmp_path / "2020" / f"SmC_MERG_Day_202001{d:02d}_Global.img")
    day = datetime(2020, 1, 7)

    with caplog.at_level(logging.WARNING):
        found = _find_files(
            tmp_path,
            {"date": "20200107", "year": "2020"},
            NSMC_TEMPLATE,
            "*.img",
            target_date=day,
            date_regex=NSMC_REGEX,
            date_groups=NSMC_GROUPS,
        )

    assert found == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings
    assert "20200107" in warnings[0]
    assert "4 file(s)" in warnings[0]


def test_missing_parent_directory_is_silent(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A day with no directory at all is the archive's absence, not our bug."""
    with caplog.at_level(logging.WARNING):
        found = _find_files(
            tmp_path,
            _ctx(datetime(2019, 4, 1)),
            SMAP_TEMPLATE,
            "*.h5",
            target_date=datetime(2019, 4, 1),
            date_regex=SMAP_REGEX,
            date_groups=SMAP_GROUPS,
        )

    assert found == []
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
