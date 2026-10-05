"""Sentinel mapping must run BEFORE dtype normalisation.

Implements `SPEC-convert.md` rev U Resolved Decision #13 and
`ADR-0046`'s ordering constraint. `convert` writes uniform `float32`
data arrays, and `readers/archive_reader.py` maps a declared
`fill_value` to NaN **only** when the array is floating-point:

    if not np.issubdtype(matrix.dtype, np.floating):
        return matrix

That guard is load-bearing for **integers**. A flag bit pattern is not
missing data, and an integer array whose legitimate values happen to
equal the declared fill value must survive untouched.

So the order is not a style preference. Normalising dtype *first* would
turn an `int16` array into `float32`, flip `issubdtype` to true, and let
`np.where(matrix == value, np.nan, matrix)` rewrite every legitimate
integer equal to the fill value into NaN — silently, leaving output that
still looks like plausible data. That is the destruction
`SPEC-archive.md` exists to prevent.

`Task 123` made normalisation a **writer** step, which is what makes the
order structural: the writer runs after every reader has finished its own
sentinel work. This file is the proof, not the mechanism.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import zarr
from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.writer import normalise_data_dtype, write_dataset_zarr

# Same small regular-latlon grid the sibling parity tests use.
NLAT, NLON = 4, 6
DAYS = [20170101, 20170102]
#: The declared fill. **0 is a legitimate value in the fixture data**, so
#: a mapping that runs on an integer array destroys real observations.
FILL = 0


def _int_raster(day: int) -> np.ndarray:
    """An int16 raster in which the fill value is also real data.

    Row 0 is the interesting one: it contains genuine zeros alongside
    non-zero values. If the sentinel mapping fires on this array, the
    zeros vanish and the test fails — which is the point.
    """
    data = np.zeros((NLAT, NLON), dtype=np.int16)
    data[0, :] = np.arange(NLON, dtype=np.int16)  # includes 0 and 1..5
    data[1, :] = np.arange(1, NLON + 1, dtype=np.int16) * 10
    data[2, :] = np.arange(NLON, dtype=np.int16) + 100
    data[3, :] = np.arange(NLON, dtype=np.int16) * 3
    return data


def _build_int_slice(tmp_path: Path) -> Path:
    """Build a minimal `int16` archive slice, directly.

    Deliberately **not** built with `next_qa4raster_archive`. That
    package is uncommitted in-flight Phase 10 work and is not installed
    in this venv, so depending on it would make this file unrunnable —
    and a test that cannot run is not evidence of anything. What is
    under test is the composition `ArchiveReader._normalise` →
    `normalise_data_dtype` → `write_dataset_zarr`; the slice is only
    input to it, and this reproduces the layout the archiver writes
    (`archive_format_version`, the `grid` attribute, `time`, `obs`, and
    the variable with its declared `fill_value`).

    The archiver-backed parity test is the sibling file's job — see the
    report accompanying Task 124, which found that file cannot even
    import.
    """
    from next_qa4raster_convert.readers.archive_reader import (
        _ATTR_GRID,
        _ATTR_PRODUCT,
        _ATTR_VERSION,
        _ATTR_YEAR,
        OBS_ARRAY,
        TIME_ARRAY,
    )

    root = zarr.open_group(str(tmp_path / "int_slice.zarr"), mode="w", zarr_format=3)
    root.attrs.update(
        {
            _ATTR_VERSION: 1,
            _ATTR_PRODUCT: "nsmc",
            _ATTR_YEAR: 2017,
            _ATTR_GRID: {
                "kind": "regular_latlon",
                "nlat": NLAT,
                "nlon": NLON,
                "lat0": 90.0,
                "lon0": -180.0,
                "dlat": -0.1,
                "dlon": 0.1,
                "crs": "WGS-84",
            },
        }
    )

    time_ns = np.array(
        [
            np.datetime64(f"2017-01-0{d + 1}", "ns").astype(np.int64)
            for d in range(len(DAYS))
        ]
    )
    root.create_array(
        name=TIME_ARRAY, data=time_ns, chunks=(len(DAYS),), attributes={"units": "nanoseconds"}
    )
    planes = np.stack([_int_raster(day) for day in DAYS]).astype(np.int16)
    root.create_array(
        name=OBS_ARRAY,
        data=planes,
        chunks=(1, NLAT, NLON),
        fill_value=FILL,
        attributes={"units": "1"},
    )
    # The variable the reader actually returns, carrying the declared
    # sentinel. `fill_value=FILL` is the load-bearing part: it is what
    # `_normalise` reads.
    root.create_array(
        name="soil_moisture",
        data=planes,
        chunks=(1, NLAT, NLON),
        fill_value=FILL,
        attributes={"units": "1"},
    )
    return tmp_path / "int_slice.zarr"


@pytest.fixture
def int_slice(tmp_path):
    path = _build_int_slice(tmp_path)
    return ArchiveReader(
        Dataset(
            short_name="NSMC",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": str(path)},
        )
    )


def _read_all(reader) -> np.ndarray:
    grid = reader.grid
    lons = [grid.lons[g % NLON] for g in range(NLAT * NLON)]
    lats = [grid.lats[g // NLON] for g in range(NLAT * NLON)]
    return reader.read(
        list(range(NLAT * NLON)), lons, lats, (datetime(2017, 1, 1), datetime(2017, 1, 31))
    ).data["soil_moisture"]


def test_the_fixture_really_contains_the_fill_value(int_slice) -> None:
    """Guards the two tests below from passing vacuously.

    If the fixture ever stopped containing a legitimate `0`, the
    sentinel test would have nothing to protect and would pass for the
    wrong reason.
    """
    values = _read_all(int_slice)
    assert np.issubdtype(values.dtype, np.integer), (
        f"the archive reader must hand back integers, got {values.dtype}"
    )
    assert (values == FILL).any(), (
        "fixture must contain legitimate values equal to the declared "
        "fill, or this file proves nothing"
    )


def test_integer_values_equal_to_the_fill_survive_the_round_trip(int_slice, tmp_path) -> None:
    """Reader -> writer: the integers are not rewritten to NaN.

    This is the end-to-end composition that `Task 123` had to get right.
    """
    values = _read_all(int_slice)

    out = tmp_path / "int_store.zarr"
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.array(
            [np.datetime64(f"2017-01-0{d + 1}", "ns").astype(np.int64) for d in range(len(DAYS))]
        ),
        lat=np.linspace(10.0, 10.0 + (NLAT - 1) * 0.1, NLAT, dtype=np.float64),
        lon=np.linspace(-180.0, -180.0 + (NLON - 1) * 0.1, NLON, dtype=np.float64),
        gpi=np.arange(NLAT * NLON, dtype=np.int64),
        values={"soil_moisture": values},
    )

    stored = zarr.open_group(str(out), mode="r")["soil_moisture"][:]
    assert np.issubdtype(stored.dtype, np.integer), (
        f"an integer array must not be widened to {stored.dtype} — that is "
        "what would let a sentinel mapping fire on it later"
    )
    assert not np.isnan(stored.astype(np.float64)).any(), (
        "genuine integers equal to the declared fill were rewritten to NaN"
    )
    np.testing.assert_array_equal(stored, values)


def test_the_hazard_is_real_if_normalisation_is_unconditional(int_slice) -> None:
    """The negative control: prove the hazard, not just the absence of it.

    With an **unconditional** cast — the first version of `Task 123`,
    which normalised every array in `values` — an integer array becomes
    `float32` before the sentinel mapping runs, `issubdtype` flips to
    true, and every legitimate value equal to the declared fill is
    rewritten to NaN.

    Run explicitly, because otherwise this is a hazard nobody can
    demonstrate and everybody has to take on trust.
    """
    matrix = _read_all(int_slice)
    assert (matrix == FILL).any(), "precondition: the array holds the fill value"

    damaged = int_slice._normalise("soil_moisture", matrix.astype(np.float32))

    assert (damaged == FILL).sum() == 0, (
        "an unconditional cast before the sentinel mapping should have "
        "destroyed every legitimate fill-valued integer; if it did not, "
        "this control proves nothing"
    )
    assert np.isnan(damaged).sum() == (matrix == FILL).sum(), (
        "the damage should be exactly the fill-valued cells becoming NaN"
    )


def test_the_shipped_rule_blocks_the_hazard_by_dtype_not_by_ordering(int_slice) -> None:
    """**Finding from Task 124:** the two defences overlap.

    `normalise_data_dtype` is **float-only** (Task 123 narrowed it after
    a uint8 flag came back float32). So an integer array passes through
    it unchanged and premature normalisation is *harmless* — the hazard
    above cannot occur even with the ordering wrong.

    That means the ordering constraint and the float-only rule are
    belt-and-braces, and **the float-only rule is the stronger of the
    two**: it holds regardless of where normalisation sits, whereas the
    ordering only holds while normalisation stays in the writer.

    Pinned deliberately. If someone later widens the rule back to
    "normalise everything", this test starts failing — which is exactly
    when the ordering constraint would become load-bearing again.
    """
    matrix = _read_all(int_slice)
    assert (matrix == FILL).any(), "precondition: the array holds the fill value"

    # Premature normalisation, in the wrong order, is still safe.
    premature = normalise_data_dtype(matrix)
    assert np.issubdtype(premature.dtype, np.integer), (
        "normalise_data_dtype widened an integer array; the float-only rule "
        "is what makes the ordering constraint redundant"
    )
    damaged = int_slice._normalise("soil_moisture", premature)
    assert (damaged == FILL).sum() == (matrix == FILL).sum()
    assert not np.isnan(damaged.astype(np.float64)).any()
