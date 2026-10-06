"""The archive reader's regrid and normalisation — SPEC-convert.md rev V
defects 4 and 5.

Parity is the acceptance criterion for this whole file. The archive and
the raw reader must produce the same store from the same data, and three
things had to be true for that, none of which held:

- the same **axes** (defect 3, `5e34449` — half a source pixel apart);
- the same **values** (defect 4 — `valid_range` applied on one side only);
- the same **interpolation** (defect 5 — no regrid path existed at all).

Each is pinned separately here, because a test that only checks the final
store cannot say which of the three broke when it does.

The fixtures are the same 4x6 synthetic slice `test_archive_reader.py`
uses. It is far too small to be the shipped grid, but the contracts under
test are about *which* function runs and *with what arguments*, not about
magnitudes, and a real slice would make this file unreadable.
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster_convert.readers.archive_reader import SMAP_GRID_NAME, ArchiveReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

from .test_archive_reader import NLAT, NLON, _build_slice

VALID_RANGE = [0.0, 0.7]
# The synthetic slice has row 1 = 0..5, so values 0.7..5.0 are all out of
# range for a [0.0, 0.7] measurement, and every one of them is in range for
# the same array read as a flag.
OUT_OF_RANGE = (1.0, 2.0, 5.0)


def _regrid_reader(slice_path, **opts) -> ArchiveReader:
    options = {"archive_path": str(slice_path), "regrid_target_grid": SMAP_GRID_NAME}
    options.update(opts)
    return ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options=options,
        )
    )


# --- the raw reader's grid spec: signed step vs pixel size -------------------


def test_the_raw_grid_spec_rejects_a_negative_step() -> None:
    """`GridSpec.dx`/`dy` are pixel *sizes*, and a negative one mirrors the
    axis instead of erroring.

    `lons_lats` walks north to south by subtracting `(index + 0.5) * dy`, so
    `dy: -0.1` sends row 0 to 90.05 and the whole grid north — an array
    that still looks like data. Three fixtures in this suite spelled it
    `dy: -0.1`, copying the archive presets' `dlat`, and none of them
    noticed, because each was handed coordinates rather than computing
    them. Rejecting the value is the only place this can be caught.
    """
    from next_qa4raster_convert.readers.geo_raster_file import GridSpec

    with pytest.raises(ValueError, match="positive pixel size"):
        GridSpec(n_cols=2, n_rows=2, lon_origin=-180.0, lat_origin=90.0, dx=0.1, dy=-0.1)
    with pytest.raises(ValueError, match="positive pixel size"):
        GridSpec(n_cols=2, n_rows=2, lon_origin=-180.0, lat_origin=90.0, dx=-0.1, dy=0.1)


def test_the_raw_grid_spec_still_accepts_the_shipped_presets() -> None:
    """The guard must not break the presets that exist.

    Every shipped `reader_options.grid` uses a positive step — audited
    across `presets/convert/` — so this only guards against a future
    preset that assumes the signed-step convention.
    """
    from next_qa4raster_convert.readers.geo_raster_file import GridSpec

    spec = GridSpec(n_cols=3600, n_rows=1800, lon_origin=-180.0, lat_origin=90.0, dx=0.1, dy=0.1)
    lons, lats = spec.lons_lats()
    assert lons[0] == pytest.approx(-179.95)
    assert lats[0] == pytest.approx(89.95)
    assert lats[3599 * 1800] == pytest.approx(-89.95)


# --- defect 4: normalisation parity -----------------------------------------


def test_valid_range_masks_out_of_range_values(tmp_path) -> None:
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={
                "archive_path": str(_build_slice(tmp_path)),
                "valid_range": VALID_RANGE,
            },
        )
    )
    cube = reader._normalise("soil_moisture", np.array([[0.0, 1.0, 5.0]], dtype=np.float32))
    assert cube[0, 0] == 0.0  # in range
    assert np.isnan(cube[0, 1])  # 1.0 > 0.7
    assert np.isnan(cube[0, 2])  # 5.0 > 0.7


def test_without_valid_range_the_values_are_untouched(tmp_path) -> None:
    """The archive never makes a decision, so the default is no decision.

    This is the property that makes defect 4's fix a parity feature rather
    than a change of scientific meaning: an archive convert with no
    `valid_range` in its preset still keeps every value the archiver wrote.
    """
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": str(_build_slice(tmp_path))},
        )
    )
    src = np.array([[0.0, 1.0, 5.0]], dtype=np.float32)
    out = reader._normalise("soil_moisture", src)
    assert np.array_equal(np.nan_to_num(out, nan=-1.0), np.nan_to_num(src, nan=-1.0))


def test_valid_range_keeps_the_values_inside_it(tmp_path) -> None:
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={
                "archive_path": str(_build_slice(tmp_path)),
                "valid_range": VALID_RANGE,
            },
        )
    )
    src = np.array([[0.0, 0.2, 0.5, 0.7]], dtype=np.float32)
    out = reader._normalise("soil_moisture", src)
    assert np.array_equal(out, src), "in-range values must survive untouched"


def test_valid_range_never_touches_an_integer_flag_array(tmp_path) -> None:
    """A bit pattern is not a measurement, and has no valid range.

    `geo_raster_file._apply_extras_fill` treats extras as fill-only, and
    the two paths must agree or parity is unprovable in the other
    direction: a flag array clipped to [0, 0.7] would lose every bit above
    0.7, including the ones the QA flags exist to carry.
    """
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={
                "archive_path": str(_build_slice(tmp_path)),
                "valid_range": VALID_RANGE,
                "fill_value": -9999.0,
            },
        )
    )
    flags = np.array([[0, 1, 5]], dtype=np.uint16)
    out = reader._normalise("flags", flags)
    assert out.dtype == np.uint16
    assert list(out[0]) == [0, 1, 5]


def test_fill_value_is_applied_before_the_range(tmp_path) -> None:
    """Order matters: a sentinel outside the range is already NaN, but a
    sentinel *inside* it would otherwise survive."""
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={
                "archive_path": str(_build_slice(tmp_path)),
                "fill_value": 0.5,
                "valid_range": VALID_RANGE,
            },
        )
    )
    out = reader._normalise("soil_moisture", np.array([[0.5, 0.2]], dtype=np.float32))
    assert np.isnan(out[0, 0]), "the fill sentinel inside the range must still be masked"
    assert out[0, 1] == pytest.approx(0.2)


# --- defect 5: the regrid path -----------------------------------------------


def test_regrid_is_off_unless_the_option_is_armed(tmp_path) -> None:
    reader = ArchiveReader(
        Dataset(
            short_name="nsmc_2017",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": str(_build_slice(tmp_path))},
        )
    )
    assert reader._regrid_target is None
    assert len(reader.grid.gpis) == NLAT * NLON, "an unarmed reader keeps its own grid"


def test_an_armed_regrid_reports_the_smap_land_grid(tmp_path) -> None:
    """`grid` becomes the *destination*, which is what makes the converter's
    `select_gpis` return the land pixels for free.

    If `grid` kept reporting the 0.1 deg source here, the sparse output's N
    axis would be 6 480 000 instead of 1 608 531 and `align`'s grid-equality
    check would fail against every other dataset.
    """
    reader = _regrid_reader(_build_slice(tmp_path))
    grid = reader.grid
    assert len(grid.gpis) == 1_608_531
    assert len(grid.gpis) == len(grid.lons) == len(grid.lats)
    assert min(grid.lats) < 0.0 < max(grid.lats), "land pixels must straddle the equator"


def test_an_armed_regrid_selects_the_land_pixels_not_the_source(tmp_path) -> None:
    reader = _regrid_reader(_build_slice(tmp_path))
    gpis, lons, lats = reader.select([-90.0, -180.0, 90.0, 180.0])
    assert len(gpis) == 1_608_531
    assert len(lons) == len(gpis)


def test_the_source_axes_use_pixel_centres(tmp_path) -> None:
    """The regrid's source axis must carry defect 3's fix.

    `bilinear_regrid` derives its spacing from `src_lat[0] - src_lat[1]`, so
    an axis that started at the grid *edge* would be half a cell out — and
    that mistake is invisible in the returned array, showing only as a
    small systematic bias in every regridded value.
    """
    reader = _regrid_reader(_build_slice(tmp_path))
    lat, lon = reader._source_axes()
    assert lat[0] == pytest.approx(90.0 - 0.05)
    assert lon[0] == pytest.approx(-180.0 + 0.05)
    assert lat[0] - lat[1] == pytest.approx(0.1)


def test_a_regridded_read_returns_the_requested_width(tmp_path) -> None:
    reader = _regrid_reader(_build_slice(tmp_path))
    import datetime as dt

    period = (dt.datetime(2017, 1, 1), dt.datetime(2017, 1, 31))
    # A handful of land pixels, not all 1.6 M, to keep the test readable.
    gpis, lons, lats = reader.select([-90.0, -180.0, 90.0, 180.0])
    out = reader.read(gpis[:50], lons[:50], lats[:50], period)
    arr = out.data["soil_moisture"]
    assert arr.shape[1] == 50
    assert np.issubdtype(arr.dtype, np.floating)
    assert arr.dtype == np.float32, "rev U #13 keeps the regrid output at source width"
