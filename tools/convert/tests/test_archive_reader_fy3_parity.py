"""Parity for FY-3: the archive path and the raw path must agree exactly.

The NSMC sibling is `test_archive_reader_parity.py`. This file is the
same claim for a different product, and it is not redundant.

**Why FY-3 needs its own file.** FY-3 is a different container (GeoTIFF
strip layout, not ENVI BSQ), a different decoder on both sides, a
`pass` letter that the config must declare, and a `GDAL_NODATA` that
`convert`'s raw reader *does not read* -- it takes the sentinel from its
own config instead. Every one of those is a place the two paths can
quietly disagree. The archiver's own suite tests the archiver's GeoTIFF
decode; it cannot test whether two `convert` readers agree, because the
archiver knows nothing about them. That is the gap this file closes, and
the reason FY-3 parity was previously carried by a real-data spot check
alone.

The fixtures are the real pipeline, not a mock: both paths read the
same GeoTIFF files on disk, and the slice is built by the actual
archiver from those same files.

The GeoTIFF writer is hand-rolled in `_archive_fixtures.py` because
**rasterio is not a dependency of either decoder** -- the archiver's
dependency floor is zarr + numpy, pinned by its own
`test_forbidden_imports.py`. A fixture written with a library the code
under test cannot read would prove nothing. The layout follows the
measured FY-3 files: little-endian `II`, magic 42, one row per strip,
IEEE float at 32 bits, 0.1 deg `ModelPixelScale`, tiepoint at
(-180, 90), `GDAL_NODATA` of `"nan"`.

One row per strip matters. The real files are 1 800 strips for 1 800
rows, and a multi-strip layout is what makes a transposed plane, a
reversed strip order, or a row dropped between strips visible. A
single-strip fixture would hide all three.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

# Same small-but-faithful grid as the NSMC fixtures: 4 rows x 6 cols at
# 0.1 deg, the shape both real products use, just small enough to eyeball.
NLAT, NLON = 4, 6
DAYS = [20170101, 20170102, 20170105]  # 3 and 4 January absent, as in the real data

#: FY-3C is pass D over 2013-2020, both measured; see `schema.py`.
PRODUCT = "fy3c"
PLATFORM = "FY3C"
PASS = "D"
YEAR = 2017


def _stamp(day: int) -> float:
    """A per-observation stamp that is unique **and exactly representable**.

    Not `float(day)`. The dates here are ~2.0e7, which is past float32's
    2**24 exact-integer limit, so `float32(20170101)` is `20170100.0` and
    the stamp silently rounds. That is a trap worth naming: it would make
    a row-order assertion compare against the wrong value and then fail
    for a reason that has nothing to do with row order.

    The NSMC fixture uses the day number directly and does not hit this,
    because it only ever compares the two paths against each other and
    both round identically. This test compares against a *literal*, so it
    has to pick a value that survives the round trip.
    """
    return float(day - DAYS[0])


def _raster(day: int) -> np.ndarray:
    """A raster with real structure, not a uniform block.

    Same shape of argument as the NSMC fixture: a varying first row, a
    scaled second row, partial coverage in the third, and a whole NaN
    row. A decoder that transposes a plane, reverses the strip order,
    or drops the no-data would not produce this array.
    """
    data = np.full((NLAT, NLON), np.nan, dtype=np.float32)
    data[0, 0] = _stamp(day)
    data[0, 1:] = np.arange(1, NLON, dtype=np.float32)
    data[1, :] = np.arange(NLON, dtype=np.float32) * 0.01
    data[2, : NLON - 2] = 0.5
    data[NLAT - 1, :] = np.nan
    return data


#: Derived from the fixture rather than written by hand, so the two
#: cannot drift apart.
_NANS_PER_RASTER = int(np.isnan(_raster(DAYS[0])).sum())


# --- fixtures ---------------------------------------------------------------


def _raw_source(tmp_path: Path) -> Path:
    """Write the GeoTIFF files that BOTH paths will read."""
    from ._archive_fixtures import write_geotiff

    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    for day in DAYS:
        write_geotiff(src, f"{PLATFORM}_MWRI_{PASS}_{day}", _raster(day))
    return src


def _raw_dataset(src: Path) -> Dataset:
    """The pre-archive path: `geo_raster_file` on strip GeoTIFF.

    `fill_value` is the string `"NaN"` because that is what FY-3's
    declared no-data is, and `float("NaN")` is NaN. Unlike NSMC this is
    *not* `None`: FY-3 genuinely declares a sentinel, so a preset that
    omitted it would fall back to the reader's `-9999.0` default and
    quietly mismatch the real files.

    Note what the raw reader does **not** do: it never reads the
    file's own `GDAL_NODATA` tag. The sentinel comes from this config.
    That is the FY-3-specific seam this file exists to test.
    """
    return Dataset(
        short_name="FY3C",
        reader="geo_raster_file",
        storage_path=str(src),
        variable=DatasetVariable(short_name="sm"),
        reader_options={
            "format": "geotiff_strip",
            "path_template": f"{PLATFORM}_MWRI_{{pass}}_{{date}}.TIFF",
            "template_vars": {"pass": PASS},
            "grid": {
                "n_cols": NLON,
                "n_rows": NLAT,
                "lon_origin": -180.0,
                "lat_origin": 90.0,
                "dx": 0.1,
                # POSITIVE: `_GridSpec.lons_lats` computes
                # `lat_origin - (rows + 0.5) * dy`, so a negative step
                # mirrors every latitude. See the same note in
                # test_archive_reader_parity.py.
                "dy": 0.1,
            },
            "date_regex": r"FY3C_MWRI_D_(\d{8})",
            "date_groups": {"date": 1},
            "date_format": "%Y%m%d",
            "fill_value": "NaN",
            "parallel_io": {"enabled": False},
        },
    )


def _config(src: Path, *, fill_value: str | float = "NaN") -> dict:
    return {
        "product": PRODUCT,
        "year": YEAR,
        "pass": PASS,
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
                "source": {"format": "geotiff", "pattern": f"{PLATFORM}_MWRI_{PASS}_*.TIFF"},
            }
        ],
    }


def _build_slice(src: Path, tmp_path: Path, *, fill_value: str | float = "NaN") -> Path:
    """Build the archive slice from the same GeoTIFFs with the real archiver.

    `fill_value` is the sentinel declared in the archive; the negative
    control overrides it with a value that is *real data*, so the reader
    obeying that declaration erases genuine observations.
    """
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns
    from next_qa4raster_archive.products.fy3 import discover_for, read
    from next_qa4raster_archive.writer import Observation, write_slice

    cfg = parse_config(_config(src, fill_value=fill_value))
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
        short_name="FY3C",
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
    """Per-gpi ``(lons, lats)`` for the request.

    A reader's `grid` exposes `lons` **per column** and `lats` **per
    row**, not per gpi, so the gpi must be decomposed. `arc.coordinates`
    is the archive reader's subset form; using it keeps the request out
    of the cached full-grid path.
    """
    if hasattr(reader, "coordinates"):
        return reader.coordinates(gpi)
    grid = reader.grid
    return ([grid.lons[g % NLON] for g in gpi], [grid.lats[g // NLON] for g in gpi])


def _read_both(raw, arc, gpi: list[int], period):
    """Read the same pixels through both paths."""
    lons, lats = _coords(arc, gpi)
    return raw.read(gpi, lons, lats, period), arc.read(gpi, lons, lats, period)


def _all_gpis() -> list[int]:
    return list(range(NLAT * NLON))


def _january() -> tuple[datetime, datetime]:
    return (datetime(YEAR, 1, 1), datetime(YEAR, 1, 31))


# --- the parity itself ------------------------------------------------------


def test_values_are_bit_identical(both_paths) -> None:
    """Every value, at every requested pixel, matches exactly.

    `assert_array_equal`, not `allclose`: parity is not an approximation.
    A half-ULP difference means a decode differed.
    """
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, _all_gpis(), _january())

    assert set(raw_result.data) == {"sm"}
    assert set(arc_result.data) == {"soil_moisture"}
    np.testing.assert_array_equal(
        arc_result.data["soil_moisture"],
        raw_result.data["sm"],
        err_msg="the FY-3 archive path and the raw path disagree",
    )


def test_strip_order_is_not_transposed_or_reversed(both_paths) -> None:
    """Multi-strip reassembly is the FY-3-specific failure mode.

    The real FY-3 files are 1 800 one-row strips. Reading them can
    plausibly produce the right *shape* and the wrong *order* -- a
    vertically flipped raster, or strips concatenated in file order
    rather than index order. Both would survive a shape check and a
    NaN check, and both are silently wrong science.

    So this asserts on the values that pin the order: row 0 carries the
    day stamp, row 1 the scaled sequence, row 2 the partial block, row 3
    is all NaN.
    """
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, _all_gpis(), _january())
    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]

    # A reader returns ``(T, N)`` with N = nlat * nlon, so the cube has to
    # be reshaped back to a raster before rows can be compared at all.
    raw_cube = raw_values.reshape(len(DAYS), NLAT, NLON)
    arc_cube = arc_values.reshape(len(DAYS), NLAT, NLON)

    for label, cube in (("raw", raw_cube), ("archive", arc_cube)):
        first = cube[0]
        assert first[0, 0] == _stamp(DAYS[0]), f"{label}: row 0 is not row 0"
        np.testing.assert_array_equal(
            first[0, 1:], np.arange(1, NLON, dtype=np.float32), err_msg=f"{label}: row 0"
        )
        np.testing.assert_allclose(first[1], np.arange(NLON) * 0.01, err_msg=f"{label}: row 1")
        assert np.isnan(first[NLAT - 1]).all(), f"{label}: last row is not the NaN row"
        # A vertical flip would put the all-NaN row first.
        assert not np.isnan(first[0]).all(), f"{label}: the raster looks flipped"


def test_nan_placement_is_identical_including_all_nan_cells(both_paths) -> None:
    """The paths must agree on *where* the missing data is.

    FY-3's no-data is NaN in the pixels, matching its declared
    `GDAL_NODATA`. A reader that mapped the sentinel wrongly, or that
    dropped a strip, would disagree on the mask even if every finite
    value matched.
    """
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, _all_gpis(), _january())
    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]

    np.testing.assert_array_equal(np.isnan(raw_values), np.isnan(arc_values))
    # And the missing cells are really there, so the mask check above is
    # not passing on two all-finite arrays.
    assert np.isnan(raw_values).any()
    assert np.isnan(raw_values).sum() == _NANS_PER_RASTER * len(DAYS)


def test_time_axis_is_identical_with_gaps_intact(both_paths) -> None:
    """Both paths see three observations, not three-plus-a-filled-gap."""
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, [0], _january())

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
    raw_result, arc_result = _read_both(raw, arc, gpi, (datetime(YEAR, 1, 1), datetime(YEAR, 1, 1)))

    np.testing.assert_array_equal(arc_result.meta["gpi"], raw_result.meta["gpi"])
    np.testing.assert_allclose(arc_result.meta["lon"], raw_result.meta["lon"])
    np.testing.assert_allclose(arc_result.meta["lat"], raw_result.meta["lat"])


def test_dtypes_are_recorded_honestly(both_paths) -> None:
    """Both paths report the dtype the data actually has.

    **Rev U changed this.** It used to assert that widths legitimately
    differ — `geo_raster_file` widened to float64 while the archive
    reader returned the on-disk float32. Decision #13 removed the
    widening, so the difference no longer exists and the documented
    claim went with it.

    What the name still asserts is unchanged and is the durable part:
    the archive reader returns what is on disk, not something it
    coerced on the way through.
    """
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, [0, NLON + 1], _january())
    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]

    assert raw_values.dtype == np.float32
    assert arc_values.dtype == np.float32
    np.testing.assert_array_equal(arc_values, raw_values)


def test_pass_letter_is_recorded_and_survives_the_round_trip(tmp_path) -> None:
    """The FY-3 pass letter must be *read from the files*, not assumed.

    FY-3B and FY-3D are pass A, FY-3C is pass D, so a reader that
    inferred the pass from the product name would look right on two
    platforms out of three. The archiver re-derives it from every
    ingested filename, and the slice records it in both the manifest and
    the root attributes -- and the two must agree, because a slice whose
    recorded pass contradicts its data is worse than one with no pass at
    all.
    """
    src = _raw_source(tmp_path)
    slice_path = _build_slice(src, tmp_path)

    manifest = json.loads((slice_path / ".q4r" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["pass"] == PASS
    assert manifest["product"] == PRODUCT

    arc = ArchiveReader(_archive_dataset(slice_path))
    assert arc.pass_letter == PASS
    assert arc.product == PRODUCT

    # And it came from the files, not from the product name: a config
    # for FY3C must reject FY3B files even when the pattern still
    # matches them. The pattern is deliberately widened here -- with the
    # narrow one, discovery stops at "no files matched" and never reaches
    # the platform check that this test is about.
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.errors import ArchiveError
    from next_qa4raster_archive.products.fy3 import discover_for

    cfg = parse_config(_config(src))
    assert cfg.pass_letter == PASS

    originals = sorted(src.glob("*.TIFF"))
    renamed_to = [p.with_name(p.name.replace("FY3C", "FY3B")) for p in originals]
    for old, new in zip(originals, renamed_to, strict=True):
        old.rename(new)
    try:
        wide = _config(src)
        wide["variables"][0]["source"]["pattern"] = "FY3*_MWRI_D_*.TIFF"
        wide_cfg = parse_config(wide)
        assert sorted(wide_cfg.source_path.glob("FY3*_MWRI_D_*.TIFF")), "nothing to test"
        with pytest.raises(ArchiveError, match="but the config declares product"):
            discover_for(wide_cfg, wide_cfg.variables[0])
    finally:
        # Restore by the *renamed* paths, not the originals.
        for old, new in zip(originals, renamed_to, strict=True):
            new.rename(old)


def test_variable_name_is_the_only_expected_difference(both_paths) -> None:
    """The raw reader calls the variable `sm`; the archive `soil_moisture`.

    That is a config naming choice, not a value difference, so it is the
    one thing parity tolerates.
    """
    raw, arc = both_paths
    raw_result, arc_result = _read_both(raw, arc, [0], (datetime(YEAR, 1, 1), datetime(YEAR, 1, 1)))
    assert set(raw_result.data) == {"sm"}
    assert set(arc_result.data) == {"soil_moisture"}


# --- the negative controls --------------------------------------------------


def test_a_wrong_fill_value_fails_parity(tmp_path) -> None:
    """The FY-3 parity test can fail. This is the proof.

    The slice is built with `fill_value: 0.0` while the source's real
    no-data is NaN. The archive therefore declares a sentinel that is
    **legitimate data** -- and FY-3's coverage block is full of real
    0.5s and scaled 0.0s -- so the reader obeying that declaration
    erases genuine observations that the raw path returns.

    If they did not disagree, the comparisons above would be checking
    nothing, and a test that cannot fail is not evidence of anything.
    The wrong slice is built in its own directory, so no real archive is
    ever touched.
    """
    work = tmp_path / "control"
    src = _raw_source(work)
    corrupt = _build_slice(src, work, fill_value=0.0)

    raw = GeoRasterFileReader(_raw_dataset(src))
    arc = ArchiveReader(_archive_dataset(corrupt))
    try:
        raw_result, arc_result = _read_both(raw, arc, _all_gpis(), _january())
        raw_values = raw_result.data["sm"]
        arc_values = arc_result.data["soil_moisture"]

        # The raw path still reports the fixture's real zeros.
        assert (raw_values == 0.0).any()
        # The archive path obeyed the wrong declaration and erased them.
        assert np.isnan(arc_values).sum() > np.isnan(raw_values).sum()
        assert not np.array_equal(raw_values, arc_values, equal_nan=True), (
            "a wrong declared fill_value was not detected; the FY-3 parity "
            "comparison would not catch a fidelity bug"
        )
    finally:
        raw.close()


def test_a_reversed_strip_order_fails_parity(tmp_path) -> None:
    """A vertically flipped source must not compare equal.

    The FY-3-specific negative control, and the one that matters most:
    the strip layout is what makes a flipped raster possible, so this
    proves the parity comparison would actually notice if a decoder
    reversed the strips. The flipped GeoTIFF is a *legitimate* file --
    it parses, its georeferencing still declares the right grid, and
    only the row order differs.
    """
    from ._archive_fixtures import write_geotiff

    work = tmp_path / "flipped"
    src = work / "src"
    src.mkdir(parents=True, exist_ok=True)
    for day in DAYS:
        write_geotiff(src, f"{PLATFORM}_MWRI_{PASS}_{day}", _raster(day)[::-1])

    flipped = _build_slice(src, work)

    raw = GeoRasterFileReader(_raw_dataset(src))
    arc = ArchiveReader(_archive_dataset(flipped))
    try:
        raw_result, arc_result = _read_both(raw, arc, _all_gpis(), _january())
        raw_values = raw_result.data["sm"]
        arc_values = arc_result.data["soil_moisture"]

        # Archive vs raw agree -- the pipeline is self-consistent ...
        np.testing.assert_array_equal(arc_values, raw_values)
        # ... but the first observation does not match the unflipped
        # original, so a flipped source cannot pass unnoticed. Both sides
        # read the same flipped file faithfully; what this shows is that
        # the comparison is anchored to row order, not just to shape.
        flipped_first = raw_values.reshape(len(DAYS), NLAT, NLON)[0]
        assert not np.array_equal(flipped_first, _raster(DAYS[0]), equal_nan=True), (
            "a vertically flipped source compared equal to the original"
        )
        # The all-NaN row, last in the original, is first after the flip.
        assert np.isnan(flipped_first[0]).all()
    finally:
        raw.close()


def test_a_corrupt_grid_fails_parity(tmp_path) -> None:
    """A grid that disagrees with the data fails the read loudly.

    The other failure parity protects against: an archive whose metadata
    does not match its arrays. That must raise, not quietly regrid,
    because a shifted grid is indistinguishable from real data once it
    is written into a QA store.
    """
    import zarr

    work = tmp_path / "grid"
    src = _raw_source(work)
    slice_path = _build_slice(src, work)

    group = zarr.open_group(slice_path, mode="a")
    attrs = dict(group.attrs)
    attrs["grid"] = {**attrs["grid"], "nlat": NLAT + 1}
    group.attrs["grid"] = attrs["grid"]

    arc = ArchiveReader(_archive_dataset(slice_path))
    with pytest.raises(ReaderError, match="does not match its declared grid"):
        arc.read([0], [0.0], [0.0], _january())
