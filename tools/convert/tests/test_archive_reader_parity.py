"""Parity: the archive path and the raw path must agree exactly.

Per `SPEC-convert.md` rev T § Parity requirement and
[`ADR-0045`](../../../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md),
reading a slice with `reader: "archive"` must be **indistinguishable**
from reading the original ENVI / GeoTIFF files with `reader:
"geo_raster_file"`. This file is the thing that makes that a fact
rather than a claim — it is the only thing standing between a silent
fidelity loss and one discovered years later, after the raw data has
been deleted.

**What is compared.** Values, dtypes, the time axis (including gaps),
the `gpi` / `lat` / `lon` metadata, and the variable list. A
difference in any of them is a parity failure, and each has its own
test so the failure names the thing that broke.

**Why these tests are not vacuous.** `test_a_wrong_fill_value_fails_parity`
is the negative control: it corrupts the archive's declared sentinel
and requires the comparison to notice. A test that cannot fail is not
evidence of anything, and the most likely way for this file to rot is
for its assertions to become tautologies.

**The fixtures are the real pipeline, not a mock.** Both paths read
the same ENVI files on disk, and the archive is built by the actual
archiver from those same files. The comparison is therefore
"archive vs raw" rather than "archive vs a stored copy of the answer".
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

# A small but structurally faithful grid: 4 rows x 6 cols, 0.1 deg,
# the same shape NSMC and FY-3 use, just small enough to eyeball.
NLAT, NLON = 4, 6
DAYS = [20170101, 20170102, 20170105]  # 3 and 4 January absent, as in the real data


def _raster(day: int) -> np.ndarray:
    """A raster with real structure: a varying top row, a scaled second
    row, partial coverage in the third, and a whole NaN row.

    The NaNs are placed deliberately so that a decoder which
    transposes a plane, zeroes a row, or drops the no-data would not
    accidentally produce the same array. A uniform block would make
    several of those errors invisible.
    """
    data = np.full((NLAT, NLON), np.nan, dtype=np.float32)
    data[0, 0] = float(day)
    data[0, 1:] = np.arange(1, NLON, dtype=np.float32)
    data[1, :] = np.arange(NLON, dtype=np.float32) * 0.01
    data[2, : NLON - 2] = 0.5
    data[NLAT - 1, :] = np.nan
    return data


#: Derived from the fixture rather than written by hand, so the two
#: cannot drift apart. `test_nan_placement...` asserts against this.
_NANS_PER_RASTER = int(np.isnan(_raster(DAYS[0])).sum())


# --- fixtures ---------------------------------------------------------------


def _write_envi(directory: Path, name: str, array: np.ndarray) -> Path:
    from ._archive_fixtures import write_envi

    return write_envi(directory, name, array)


def _raw_source(tmp_path: Path) -> Path:
    """Write the ENVI files that BOTH paths will read."""
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    for day in DAYS:
        _write_envi(src, f"SmC_MERG_Day_{day}_Global", _raster(day))
    return src


def _raw_dataset(src: Path) -> Dataset:
    """The pre-archive path: `geo_raster_file` on ENVI BSQ.

    `fill_value` is None because the measured NSMC headers declare no
    no-data; the sentinel is NaN in the pixels themselves. This
    matches what the real raw reader is configured with.
    """
    return Dataset(
        short_name="NSMC",
        reader="geo_raster_file",
        storage_path=str(src),
        variable=DatasetVariable(short_name="sm"),
        reader_options={
            "format": "envi_bsq",
            "path_template": "SmC_MERG_Day_{date}_Global.img",
            "grid": {
                "n_cols": NLON,
                "n_rows": NLAT,
                "lon_origin": -180.0,
                "lat_origin": 90.0,
                "dx": 0.1,
                # POSITIVE, as in presets/convert/nsmc_2017.json.
                # `_GridSpec.lons_lats` computes `lat_origin - (rows + 0.5)
                # * dy`, so it assumes a positive step and silently mirrors
                # the latitudes if handed a negative one. This fixture used
                # `dy: -0.1`, copying the archive presets' `dlat`, and
                # nothing caught it: the two readers were handed one
                # reader's coordinates, so the raw reader's own grid was
                # never compared against the archive's.
                "dy": 0.1,
            },
            "date_regex": r"SmC_MERG_Day_(\d{8})",
            "date_groups": {"date": 1},
            "date_format": "%Y%m%d",
            "fill_value": None,
            "parallel_io": {"enabled": False},
        },
    )


def _build_slice(src: Path, tmp_path: Path, *, fill_value: str | float = "NaN") -> Path:
    """Build the archive slice from the same ENVI files with the real archiver.

    ``fill_value`` is the sentinel declared in the archive. It defaults
    to NaN, which is what both NSMC and FY-3 actually carry. The
    negative control overrides it with a value that is *real data*, to
    show the reader and the raw path part ways.
    """
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns
    from next_qa4raster_archive.products.nsmc import discover_for, read
    from next_qa4raster_archive.writer import Observation, write_slice

    cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(src),
            "grid": {
                "kind": "regular_latlon",
                "nlat": NLAT,
                "nlon": NLON,
                "lat0": 90.0,
                "lon0": -180.0,
                "dlat": -0.1,
                "dlon": 0.1,
                "crs": "WGS-84",
            },
            "variables": [
                {
                    "name": "soil_moisture",
                    "dtype": "float32",
                    "fill_value": fill_value,
                    "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
                }
            ],
        }
    )
    sources = discover_for(cfg, cfg.variables[0])
    times = [date_to_ns(s.day) for s in sources]
    role = cfg.variables[0].manifest_role

    def supply(i: int):
        return {
            role: Observation(
                source_path=sources[i].path, role=role, obs=i, array=read(sources[i].path, cfg)
            )
        }

    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, supply, times)
    return out


def _archive_dataset(slice_path: Path) -> Dataset:
    return Dataset(
        short_name="NSMC",
        reader="archive",
        storage_path="",
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options={"archive_path": str(slice_path)},
    )


@pytest.fixture
def both_paths(tmp_path):
    """Yield ``(raw_reader, archive_reader)`` over identical source data."""
    src = _raw_source(tmp_path)
    slice_path = _build_slice(src, tmp_path)

    raw = GeoRasterFileReader(_raw_dataset(src))
    arc = ArchiveReader(_archive_dataset(slice_path))
    try:
        yield raw, arc
    finally:
        raw.close()


def _coords(reader, gpi: list[int]) -> tuple[list[float], list[float]]:
    """Per-gpi ``(lons, lats)`` for the request, read from ``grid``.

    Indexed **per point** — ``grid.lons[g]``, not ``grid.lats[g // NLON]``.
    That is the `GridInfo` contract: three equal-length, index-aligned
    sequences, one entry per grid point.

    This helper used to index per axis, and it worked only by accident:
    the archive reader's `grid` was per-axis (one lat per row), so
    `g // NLON` happened to give the right row, while `geo_raster_file`'s
    was already per-point. When the archive was corrected to per-point
    (`5e34449`), `g // NLON` silently began returning row 0's latitude for
    every row — and because the *same* wrong list was handed to both
    readers, `test_pixel_metadata_is_identical` went on comparing that
    value to itself and stayed green. A guard that quietly stops guarding
    is worse than a failure, so the convention is now asserted directly in
    `test_the_two_readers_agree_on_pixel_coordinates` rather than being an
    accident of a helper.
    """
    grid = reader.grid
    return [grid.lons[g] for g in gpi], [grid.lats[g] for g in gpi]


def _read_both(raw, arc, gpi: list[int], period):
    """Read the same pixels through both paths."""
    lons, lats = _coords(arc, gpi)
    return raw.read(gpi, lons, lats, period), arc.read(gpi, lons, lats, period)


# --- the coordinates themselves ----------------------------------------------


def test_the_two_readers_agree_on_pixel_coordinates(both_paths) -> None:
    """Each reader's own `grid` must place the same gpi at the same place.

    This is the contract defect 3 was about, pinned at parity level rather
    than inside one reader. The archive used to put row ``i`` at
    ``lat0 + i*dlat`` (the grid *edge*) while `geo_raster_file` put it at
    ``lat_origin - (i + 0.5)*dy`` (the pixel *centre*), so the two paths
    placed identical data half a source pixel -- about 5.5 km -- apart.

    Each reader is asked for its own coordinates rather than being handed
    one reader's answer, so a regression in either is visible. Sharing a
    single coordinate list, as this file's helper used to, compares a value
    with itself and cannot fail.
    """
    raw, arc = both_paths
    gpi = [0, NLON, 2 * NLON + 1, (NLAT - 1) * NLON + NLON - 1]

    raw_lons, raw_lats = _coords(raw, gpi)
    arc_lons, arc_lats = _coords(arc, gpi)

    np.testing.assert_allclose(arc_lons, raw_lons, err_msg="lon disagrees between paths")
    np.testing.assert_allclose(arc_lats, raw_lats, err_msg="lat disagrees between paths")

    # And the values are centres, not edges: 4 rows of 0.1 deg from 90.0
    # put row 0 at 89.95. An edge reading would give 90.0. (This fixture
    # covers only 0.4 deg from the pole, so it cannot speak to symmetry;
    # the full 1800-row check lives in test_archive_grid_selection.py.)
    assert arc_lats[0] == pytest.approx(89.95)
    assert arc_lats[-1] == pytest.approx(89.65)  # row 3 of the 4-row fixture
    assert arc_lons[0] == pytest.approx(-179.95)


# --- the parity itself ------------------------------------------------------


def test_values_are_bit_identical(both_paths) -> None:
    """Every value, at every requested pixel, matches exactly.

    ``assert_array_equal`` rather than ``allclose``: parity is not an
    approximation. A half-ULP difference means a decode differed, and
    a decode that differs today will differ differently after the next
    codec change.
    """
    raw, arc = both_paths
    gpi = list(range(NLAT * NLON))
    period = (datetime(2017, 1, 1), datetime(2017, 1, 31))

    raw_result, arc_result = _read_both(raw, arc, gpi, period)

    assert set(raw_result.data) == {"sm"}
    assert set(arc_result.data) == {"soil_moisture"}
    np.testing.assert_array_equal(
        arc_result.data["soil_moisture"],
        raw_result.data["sm"],
        err_msg="the archive path and the raw path disagree",
    )


def test_nan_placement_is_identical_including_all_nan_cells(both_paths) -> None:
    """The two paths must agree on *where* the missing data is, not just
    on the finite values.

    This is the test that a flipped sentinel comparison would break
    first: if the archive reader mapped NaN to NaN incorrectly, or the
    raw reader dropped the whole NaN row, the *masks* would differ
    even when every finite value matched.
    """
    raw, arc = both_paths
    gpi = list(range(NLAT * NLON))
    period = (datetime(2017, 1, 1), datetime(2017, 1, 31))

    raw_result, arc_result = _read_both(raw, arc, gpi, period)
    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]

    np.testing.assert_array_equal(np.isnan(raw_values), np.isnan(arc_values))
    # And the missing cells are actually there, so the test above is
    # not passing on two all-finite arrays.
    assert np.isnan(raw_values).any()
    assert np.isnan(raw_values).sum() == _NANS_PER_RASTER * len(DAYS)


def test_dtypes_are_recorded_honestly(both_paths) -> None:
    """Both paths report the dtype the data actually has.

    **Rev U changed this.** It used to assert the two paths
    *legitimately differ in width* — `geo_raster_file` widened to
    float64 while the archive reader returned the on-disk float32 — and
    that was a deliberate, documented claim. Decision #13 removed the
    widening, so the difference no longer exists and the test that
    documented it had to go with it. Keeping it would have left the
    suite asserting a fact about the pipeline that is no longer true.

    The honest-reporting claim survives intact and is the point of the
    name: the archive reader returns what is on disk, not something it
    coerced on the way through.
    """
    raw, arc = both_paths
    gpi = [0, NLON + 1]
    period = (datetime(2017, 1, 1), datetime(2017, 1, 31))

    raw_result, arc_result = _read_both(raw, arc, gpi, period)
    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]

    assert raw_values.dtype == np.float32
    assert arc_values.dtype == np.float32
    # The source ENVI is float32 and both paths now preserve that, so
    # the values are comparable directly — no cast needed.
    np.testing.assert_array_equal(arc_values, raw_values)


def test_time_axis_is_identical_with_gaps_intact(both_paths) -> None:
    """Both paths see three observations, not three-plus-a-filled-gap."""
    raw, arc = both_paths
    period = (datetime(2017, 1, 1), datetime(2017, 1, 31))
    raw_result, arc_result = _read_both(raw, arc, [0], period)

    raw_times = raw_result.times
    arc_times = arc_result.times

    assert len(raw_times) == len(arc_times) == len(DAYS)
    np.testing.assert_array_equal(
        arc_times.to_numpy(dtype="datetime64[ns]"),
        raw_times.to_numpy(dtype="datetime64[ns]"),
    )
    # The 3-day gap is preserved as a gap, not closed.
    assert (arc_times[2] - arc_times[1]).days == 3


def test_pixel_metadata_is_identical(both_paths) -> None:
    """Same pixels means the same `gpi` / `lat` / `lon`, in the same order."""
    raw, arc = both_paths
    gpi = [0, NLON, 2 * NLON + 1]
    period = (datetime(2017, 1, 1), datetime(2017, 1, 1))

    raw_result, arc_result = _read_both(raw, arc, gpi, period)

    np.testing.assert_array_equal(arc_result.meta["gpi"], raw_result.meta["gpi"])
    np.testing.assert_allclose(arc_result.meta["lon"], raw_result.meta["lon"])
    np.testing.assert_allclose(arc_result.meta["lat"], raw_result.meta["lat"])


def test_variable_name_is_the_only_expected_difference(both_paths) -> None:
    """The raw reader calls the variable `sm`; the archive `soil_moisture`.

    That difference is a *config* naming choice, not a value difference,
    so it is the one thing parity tolerates. The values behind the two
    names are equal, proven in `test_values_are_bit_identical`.
    """
    raw, arc = both_paths
    period = (datetime(2017, 1, 1), datetime(2017, 1, 1))
    raw_result, arc_result = _read_both(raw, arc, [0], period)
    assert set(raw_result.data) == {"sm"}
    assert set(arc_result.data) == {"soil_moisture"}


# --- the negative controls --------------------------------------------------


def test_a_wrong_fill_value_fails_parity(tmp_path) -> None:
    """The parity test can fail. This is the proof.

    The slice is built with `fill_value: 0.0` while the source's real
    no-data is NaN. So the archive declares a sentinel that is
    **legitimate data**, and the reader obeying that declaration will
    erase every real 0.0. The raw reader, which never sees the
    declaration, returns 0.0 as 0.0. The two must therefore disagree.

    If they did not, the comparisons above would be checking nothing —
    and a test that cannot fail is not evidence of anything. This is
    the difference between "parity holds" and "parity is unproven".

    The wrong slice is built in its own directory, so no real archive is
    ever touched.
    """
    work = tmp_path / "control"
    src = _raw_source(work)
    # A slice whose declared sentinel is a value that occurs in the data.
    corrupt = _build_slice(src, work, fill_value=0.0)

    raw = GeoRasterFileReader(_raw_dataset(src))
    arc = ArchiveReader(_archive_dataset(corrupt))
    try:
        gpi = list(range(NLAT * NLON))
        period = (datetime(2017, 1, 1), datetime(2017, 1, 31))
        raw_result, arc_result = _read_both(raw, arc, gpi, period)
        raw_values = raw_result.data["sm"]
        arc_values = arc_result.data["soil_moisture"]

        # The raw path still reports the fixture's real zeros.
        assert (raw_values == 0.0).any()
        # The archive path obeyed the wrong declaration and erased them.
        assert np.isnan(arc_values).sum() > np.isnan(raw_values).sum()
        assert not np.array_equal(raw_values, arc_values, equal_nan=True), (
            "a wrong declared fill_value was not detected; the parity "
            "comparison would not catch a fidelity bug"
        )
    finally:
        raw.close()


def test_a_corrupt_grid_fails_parity(tmp_path) -> None:
    """A grid that disagrees with the data fails the read loudly.

    Covers the other failure parity protects against: an archive whose
    metadata does not match its arrays. That must raise, not quietly
    regrid, because a shifted grid is indistinguishable from real data
    once it is written into a QA store.
    """
    src = _raw_source(tmp_path / "grid")
    slice_path = _build_slice(src, tmp_path / "grid")

    import zarr

    group = zarr.open_group(slice_path, mode="a")
    attrs = dict(group.attrs)
    attrs["grid"] = {**attrs["grid"], "nlat": NLAT + 1}
    group.attrs["grid"] = attrs["grid"]

    arc = ArchiveReader(_archive_dataset(slice_path))
    with pytest.raises(ReaderError, match="does not match its declared grid"):
        arc.read([0], [0.0], [0.0], (datetime(2017, 1, 1), datetime(2017, 1, 31)))
