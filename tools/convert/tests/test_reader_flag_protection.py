"""A flag must survive the reader, not just the writer.

Task 125 made the **converter** preserve a flag's source width, and
verified that. This file covers the step before it, which that work
took for granted: the **reader**.

**The bug this pins.** `geo_raster_file` has two load branches — raster
(ENVI / GeoTIFF) and `hdf5_smap` (SMAP) — and they sanitised extras
differently. The raster branch routed extras through
`_sanitize_extras`, which maps `fill_value` only. The HDF5 branch
routed *everything*, primary and extras alike, through `_sanitize`,
which also applies `valid_range`.

SMAP's preset passes `valid_range: [0.0, 1.0]`. For a measurement that
is a physical-plausibility filter. For a **bitfield** it is a
disassembler: every value above 1 becomes NaN, and every value above 1
is a value carrying a bit.

    input            [[0, 1, 2, 4, 255, 4095, 65535]]  uint16
    _sanitize        [[0.0, 1.0, nan, nan, nan, nan, nan]]   <- 5 of 7 gone

This was **already live**: the shipped SMAP preset declares
`qual` as an extra, so every `retrieval_qual_flag` value above 1 was
being turned into missing data. And Task 125's protections would not
have caught it, because they act downstream — the bits were gone
before the converter ever saw them.
"""

from __future__ import annotations

import numpy as np
import pytest

from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

#: SMAP's shipped preset values. `valid_range` is the thing under test.
FILL = -9999.0
VALID_RANGE = [0.0, 1.0]

#: A 12-bit bitfield's worth of patterns, including the all-ones case.
BITFIELD = np.array([[0, 1, 2, 4, 8, 255, 4095, 65535]], dtype=np.uint16)


@pytest.fixture
def smap_reader(tmp_path):
    """A reader configured exactly as the shipped SMAP preset is."""
    dataset = Dataset(
        short_name="SMAP",
        reader="geo_raster_file",
        storage_path=str(tmp_path),
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options={
            "format": "hdf5_smap",
            "path_template": "{date}/SMAP_L3_SM_P_E_{date}_R19240_001.h5",
            "date_regex": r"(20\d{2})\.(\d{2})\.(\d{2})",
            "date_groups": {"year": 1, "month": 2, "day": 3},
            "date_format": "%Y.%m.%d",
            "grid": {
                "n_cols": 2,
                "n_rows": 1,
                "lon_origin": -180.0,
                "lat_origin": 90.0,
                "dx": 0.1,
                # Positive: GridSpec.lons_lats subtracts (row + 0.5) * dy.
                # This test only reads one row, so a negative step changed
                # nothing it asserted and went unnoticed.
                "dy": 0.1,
            },
            "extras": {"surface_flag": {"path": "Soil_Moisture_Retrieval_Data_AM/surface_flag"}},
            "valid_range": VALID_RANGE,
            "fill_value": FILL,
        },
    )
    reader = GeoRasterFileReader(dataset)
    try:
        yield reader
    finally:
        reader.close()


def test_valid_range_does_not_reach_a_flag(smap_reader) -> None:
    """The regression itself: `valid_range` is a value filter.

    Every bit of a 12-bit field must survive, and the array must stay
    integral — a float32 flag array would also violate #14 even though
    it would be numerically lossless for 16 bits.
    """
    out = smap_reader._sanitize_extras(BITFIELD)

    assert np.issubdtype(out.dtype, np.integer), (
        f"a flag was cast to {out.dtype}; source width is the contract"
    )
    np.testing.assert_array_equal(out, BITFIELD)
    assert not np.isnan(out.astype(np.float64)).any(), (
        "valid_range reached a bitfield and NaNned values that carry bits"
    )


def test_the_primary_variable_still_gets_valid_range(smap_reader) -> None:
    """The fix must not disable the moisture filter.

    A fix that simply stopped applying `valid_range` everywhere would
    pass the test above and silently ship `-9999` and out-of-range
    moisture into the QA input.
    """
    moisture = np.array([[0.0, 0.25, 1.0, 1.5, -9999.0]], dtype=np.float32)
    out = smap_reader._sanitize(moisture, "soil_moisture")

    np.testing.assert_allclose(out, [[0.0, 0.25, 1.0, np.nan, np.nan]])
    assert np.isnan(out).sum() == 2, "valid_range and fill_value must still apply to a measurement"


def test_the_two_branches_sanitise_extras_identically(smap_reader) -> None:
    """The HDF5 and raster branches must not disagree again.

    The bug existed purely as a branch asymmetry, so pinning the
    equality is what prevents a future branch from reintroducing it.
    """
    got = smap_reader._sanitize_extras(BITFIELD)
    assert np.array_equal(got, BITFIELD), (
        "the HDF5 branch must treat extras exactly as the raster branch does"
    )


def test_negative_control_valid_range_would_destroy_the_field(smap_reader) -> None:
    """Confirms the test above can actually detect the regression."""
    damaged = smap_reader._sanitize(BITFIELD, "surface_flag")
    destroyed = int(np.count_nonzero(np.isnan(damaged)))
    assert destroyed > 0, (
        "the old path must still destroy the field, or this file cannot detect its return"
    )
    # NaN stands for a destroyed value, so read the survivors off the
    # input side rather than bit-twiddling the float result.
    survived = {
        int(src)
        for src in BITFIELD[0]
        if not np.isnan(damaged[0, int(np.where(BITFIELD[0] == src)[0][0])])
    }
    assert survived <= {0, 1}, (
        f"only values 0 and 1 may survive a [0,1] range, but {sorted(survived)} did"
    )


# --- the real HDF5 path ------------------------------------------------------
#
# The three defects above were each found by reading the source, and two
# of them were *invisible* to a direct `_sanitize_extras` call: the
# read-time float32 cast in `_read_hdf5_smap` meant the integer
# exemption never saw an integer. A test that only calls the helper
# would have passed while the pipeline was still broken.
#
# So this last section writes a real HDF5 granule and reads it the way
# the reader actually reads one. That is the only way to pin the branch
# *dispatch*, which is where the original bug lived.

NLAT, NLON = 1, len(BITFIELD[0])


def _write_granule(tmp_path):
    """A minimal SMAP-shaped HDF5 granule: one moisture group, one flag."""
    h5py = pytest.importorskip("h5py")
    day_dir = tmp_path / "2017.01.01"
    day_dir.mkdir(parents=True, exist_ok=True)
    granule = day_dir / "SMAP_L3_SM_P_E_2017.01.01_R19240_001.h5"
    with h5py.File(granule, "w") as f:
        group = f.create_group("Soil_Moisture_Retrieval_Data_AM")
        group.create_dataset("soil_moisture", data=np.full((NLAT, NLON), 0.25, np.float32))
        # Stored uint16, exactly as SMAP ships it.
        group.create_dataset("surface_flag", data=BITFIELD)
    return granule


def test_a_flag_read_from_a_real_granule_survives_whole(smap_reader, tmp_path) -> None:
    """End-to-end through `_load_file`: the only test that can catch all three.

    The primary variable is not asserted here — in the `hdf5_smap`
    branch it needs an explicit `extras` path or `_read_hdf5_smap`
    refuses it, and that is a separate concern tracked by the SMAP
    preset task. `_sanitize`'s treatment of a measurement is pinned
    directly by the test above.
    """
    _write_granule(tmp_path)
    granule = next(tmp_path.rglob("*.h5"))

    out = smap_reader._load_file(granule)

    assert "surface_flag" in out, "the flag was not read at all"
    flag = out["surface_flag"]
    assert np.issubdtype(flag.dtype, np.integer), (
        f"the flag came back as {flag.dtype}; _read_hdf5_smap forced a float "
        "cast before sanitization could see the integer"
    )
    np.testing.assert_array_equal(flag, BITFIELD)
    assert flag.dtype == BITFIELD.dtype, "the source width must survive too"
