"""SMAP's two half-orbit passes become two pairs of arrays.

Implements `SPEC-convert.md` rev U #15 and #18. SMAP L3 ships four
half-orbit groups — `AM`, `PM`, `Polar_AM`, `Polar_PM`. The QA store
keeps the two global passes as four separate `(T, N)` arrays:
`sm_am`, `sm_pm`, `surface_flag_am`, `surface_flag_pm`.

**Why a name suffix and not a pass axis.** A `(T, P, N)` array is more
compact, and rejected because `rust-core`'s `DatasetStore` reads 2-D
`(T, N)`. A pass axis is a `pub` Rust API change to carry two values.

**Why the passes are declared as four named variables, not a
`{"passes": {...}}` group shorthand.** SMAP's member naming is not
regular enough for a group template to be honest: the PM flag is
`Soil_Moisture_Retrieval_Data_PM/surface_flag_pm` while its AM
counterpart is `Soil_Moisture_Retrieval_Data_AM/surface_flag`. Same
group, different dataset name. A group template would resolve the PM
flag to a path that does not exist — and a missing path is a **warning
and an absent array**, not an error (Task 133). The explicit form also
puts all 92 distinct source paths in front of a reviewer, who can count
them, rather than 46 with a template that happens to be wrong for one
of them.

**`kind` is load-bearing and its default is the dangerous one.** A
`"measurement"` takes `fill_value` *and* `valid_range`; a `"flag"` takes
`fill_value` only and keeps its source width. SMAP's moisture must stay
`valid_range`-filtered (#17 keeps it in scope), so the moisture pair
declares `"measurement"` explicitly. `VarSpec` defaults to `"flag"`, so
a spec that forgets `kind` loses a plausibility filter — visible in the
data — rather than destroying flag bits, which is not.

**The fixture carries an out-of-range moisture value on purpose.** It
is what makes the `kind` switch observable in *both* directions: the
correctly-declared config NaNs it via `valid_range`, and a config that
misdeclares the moisture as a flag keeps it. Without such a value, a
moisture misdeclaration would be invisible — a float input passes
through `_sanitize_extras` as a float either way, so the dtype and
shape checks cannot see it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable


def _bits(arr: np.ndarray) -> set[int]:
    """Which of the 16 bit positions carry a set bit somewhere in `arr`.

    Tolerates a float array, because a bitfield misdeclared as a
    measurement arrives as float32 with NaN holes — and reading the
    surviving bits is exactly what the misdeclaration test needs to do.
    """
    if not np.issubdtype(arr.dtype, np.integer):
        arr = np.nan_to_num(arr.astype(np.float64), nan=0.0).astype(np.uint16)
    return {int(b) for b in range(16) if np.any((arr & np.uint16(1 << b)) != 0)}


NLAT, NLON = 2, 5
FILL = -9999.0
VALID_RANGE = [0.0, 1.0]

#: Column 4 is deliberately out of range, so `valid_range` has something
#: to act on. See the module docstring.
AM_MOISTURE = np.array([[0.10, 0.20, 0.30, 0.40, 1.50]], dtype=np.float32)
PM_MOISTURE = np.array([[0.55, 0.65, 0.75, 0.85, 0.05]], dtype=np.float32)

#: All 12 bits are represented across these two arrays, so a truncation
#: to 8 bits cannot pass. 0b1010_1010_1010 and 0b1111_1111_1111 are the
#: two patterns that catch it at the top end.
AM_FLAG = np.array([[0, 1, 2, 0b1010_1010_1010, 0]], dtype=np.uint16)
PM_FLAG = np.array([[0b1111_1111_1111, 3, 0, 2048, 1024]], dtype=np.uint16)

#: The exact bit set each flag array must preserve, **derived** from the
#: fixture rather than hand-written, so the expectation cannot drift from
#: the data it is checking. (An earlier hand-computed set claimed bit 2
#: for the AM array, which no value in it actually sets.)
AM_FLAG_BITS = _bits(AM_FLAG)
PM_FLAG_BITS = _bits(PM_FLAG)

AM_FLAG_PATH = "Soil_Moisture_Retrieval_Data_AM/surface_flag"
#: The PM group holds a dataset literally named `surface_flag_pm`. This
#: irregularity is the reason there is no group-template shorthand.
PM_FLAG_PATH = "Soil_Moisture_Retrieval_Data_PM/surface_flag_pm"
#: The same suffix applies to the *moisture*, which this file originally
#: spelled `.../PM/soil_moisture`. That member does not exist: the whole
#: PM group is `_pm`-suffixed. A real granule check in Task 130 found it,
#: and the shipped presets had carried the wrong path until then. See the
#: erratum at SPEC-convert.md #15.
PM_MOISTURE_PATH = "Soil_Moisture_Retrieval_Data_PM/soil_moisture_pm"

SMAP_EXTRAS = {
    "sm_am": {
        "path": "Soil_Moisture_Retrieval_Data_AM/soil_moisture",
        "kind": "measurement",
    },
    "sm_pm": {"path": PM_MOISTURE_PATH, "kind": "measurement"},
    "surface_flag_am": {"path": AM_FLAG_PATH},
    "surface_flag_pm": {"path": PM_FLAG_PATH},
}

_POLAR = 0.99  # a value that appears only in the polar groups


def _reader(tmp_path, extras):
    return GeoRasterFileReader(
        Dataset(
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
                    "n_cols": NLON,
                    "n_rows": NLAT,
                    "lon_origin": -173.675,
                    "lat_origin": 85.044,
                    "dx": 0.22125,
                    "dy": 0.22125,
                },
                "extras": extras,
                "valid_range": VALID_RANGE,
                "fill_value": FILL,
            },
        )
    )


def _load(tmp_path, granule, extras):
    reader = _reader(tmp_path, extras)
    try:
        return reader._load_file(granule)
    finally:
        reader.close()


@pytest.fixture
def granule(tmp_path):
    """A SMAP-shaped granule holding both global passes, and the polars."""
    h5py = pytest.importorskip("h5py")
    day = tmp_path / "2017.01.01"
    day.mkdir(parents=True, exist_ok=True)
    path = day / "SMAP_L3_SM_P_E_2017.01.01_R19240_001.h5"
    with h5py.File(path, "w") as f:
        am = f.create_group("Soil_Moisture_Retrieval_Data_AM")
        am.create_dataset("soil_moisture", data=np.tile(AM_MOISTURE, (NLAT, 1)))
        am.create_dataset("surface_flag", data=np.tile(AM_FLAG, (NLAT, 1)))
        pm = f.create_group("Soil_Moisture_Retrieval_Data_PM")
        pm.create_dataset("soil_moisture_pm", data=np.tile(PM_MOISTURE, (NLAT, 1)))
        pm.create_dataset("surface_flag_pm", data=np.tile(PM_FLAG, (NLAT, 1)))
        # The polar groups exist in the file and must be ignored.
        for name in (
            "Soil_Moisture_Retrieval_Data_Polar_AM",
            "Soil_Moisture_Retrieval_Data_Polar_PM",
        ):
            f.create_group(name).create_dataset(
                "soil_moisture", data=np.full((NLAT, NLON), _POLAR, np.float32)
            )
    return path


def test_all_four_pass_arrays_are_produced(tmp_path, granule) -> None:
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    assert set(out) == {"sm_am", "sm_pm", "surface_flag_am", "surface_flag_pm"}, (
        f"expected the two pass pairs, got {sorted(out)}"
    )
    for name, arr in out.items():
        assert arr.shape == (NLAT, NLON), f"{name} is {arr.shape}, not (T, N) 2-D"


def test_the_moisture_pair_is_float32_and_the_flag_pair_is_uint16(
    tmp_path, granule
) -> None:
    """The shape contract other readers rely on, and #14's width rule."""
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    for name in ("sm_am", "sm_pm"):
        assert out[name].dtype == np.float32, f"{name} is {out[name].dtype}"
    for name in ("surface_flag_am", "surface_flag_pm"):
        assert out[name].dtype == np.uint16, (
            f"{name} is {out[name].dtype}; a bitfield must keep its source width"
        )


def test_the_two_passes_carry_different_data(tmp_path, granule) -> None:
    """The anti-copy/paste check.

    Two passes of one product are **not** duplicates. A test that only
    compared shapes and dtypes would pass if the reader wired both names
    to the same member, so this asserts each pass carries the values it
    actually shipped and that the pairs are not mirrors.
    """
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    np.testing.assert_array_equal(out["surface_flag_am"], np.tile(AM_FLAG, (NLAT, 1)))
    np.testing.assert_array_equal(out["surface_flag_pm"], np.tile(PM_FLAG, (NLAT, 1)))
    # In-range moisture is identical to the source; the out-of-range
    # column is NaN by `valid_range` and is checked separately.
    np.testing.assert_allclose(out["sm_am"][0, :4], AM_MOISTURE[0, :4])
    np.testing.assert_allclose(out["sm_pm"][0], PM_MOISTURE[0])

    assert not np.array_equal(out["sm_am"][0, :4], out["sm_pm"][0, :4])
    assert not np.array_equal(out["surface_flag_am"], out["surface_flag_pm"])


def test_the_polar_groups_are_not_read(tmp_path, granule) -> None:
    """Polar is out of scope (intent doc § Out of scope).

    The polar groups are present in the fixture, so a reader that swept
    the whole HDF5 tree would pick them up. The polar moisture is a
    distinct value, which would show up if it did.
    """
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    for name, arr in out.items():
        assert not np.any(np.isclose(arr, _POLAR)), (
            f"a polar value leaked into {name}"
        )


def test_every_bit_of_both_flag_arrays_survives(tmp_path, granule) -> None:
    """All 12 bits, asserted bit-by-bit rather than by dtype alone."""
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    assert _bits(out["surface_flag_am"]) == AM_FLAG_BITS, (
        "the AM flag lost bits — a valid_range of [0, 1] has reached a bitfield"
    )
    assert _bits(out["surface_flag_pm"]) == PM_FLAG_BITS, "the PM flag lost bits"


def test_moisture_keeps_valid_range(tmp_path, granule) -> None:
    """`kind: "measurement"` is what buys the plausibility filter (#17).

    Column 4 of `sm_am` is 1.50, outside `[0.0, 1.0]`, so it must be NaN.
    """
    out = _load(tmp_path, granule, SMAP_EXTRAS)

    assert np.isnan(out["sm_am"][0, 4]), (
        "valid_range was not applied to a declared measurement; the filter is "
        "the reason `kind` exists"
    )
    assert not np.isnan(out["sm_pm"]).any(), "every PM value is in range"
    assert not np.isnan(out["sm_am"][0, :4]).any(), "in-range values must survive"


def test_misdeclared_kind_is_caught_in_both_directions(tmp_path, granule) -> None:
    """A wrong `kind` must be visible, in both directions.

    Without this, `kind` could be inert — a key that parses and is
    ignored, which is the failure mode a defaulted enum invites.

    * a **flag** declared `"measurement"` loses its bits to `valid_range`;
    * a **moisture** declared `"flag"` keeps its out-of-range value.

    The second direction is the one a shape or dtype assertion cannot
    see, because a float input passes through `_sanitize_extras` as a
    float either way. Only the out-of-range fixture column reveals it.
    """
    swapped = dict(SMAP_EXTRAS)
    swapped["sm_am"] = {**SMAP_EXTRAS["sm_am"], "kind": "flag"}
    swapped["surface_flag_am"] = {**SMAP_EXTRAS["surface_flag_am"], "kind": "measurement"}

    out = _load(tmp_path, granule, swapped)

    # A bitfield sanitised as a measurement: only 0 and 1 survive [0, 1].
    assert _bits(out["surface_flag_am"]) <= {0, 1}, (
        "a bitfield declared as a measurement should have been destroyed by "
        "valid_range; if it survived, `kind` is being ignored"
    )
    # A measurement sanitised as a flag keeps the out-of-range value.
    assert out["sm_am"][0, 4] == pytest.approx(1.50), (
        "a moisture value declared as a flag should have escaped valid_range; "
        "if it did not, `kind` is being ignored"
    )


def test_a_single_pass_source_keeps_its_unsuffixed_name(tmp_path) -> None:
    """The suffix must not be forced on FY-3, NSMC or ISMN.

    Those products have no passes, and a forced suffix would rename
    every array they produce. Here the one variable is the ordinary
    unsuffixed primary, declared through ``extras`` because the
    `hdf5_smap` branch requires an explicit path for it (Task 133).
    """
    h5py = pytest.importorskip("h5py")
    day = tmp_path / "2017.01.01"
    day.mkdir(parents=True, exist_ok=True)
    path = day / "single.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("soil_moisture", data=np.full((NLAT, NLON), 0.3, np.float32))

    out = _load(tmp_path, path, {"soil_moisture": {"path": "soil_moisture",
                                                   "kind": "measurement"}})

    assert list(out) == ["soil_moisture"], (
        f"a single-pass source must keep its plain name, got {sorted(out)}"
    )
    assert out["soil_moisture"].dtype == np.float32


def test_omitting_kind_defaults_to_flag_not_measurement(tmp_path) -> None:
    """The default is the safety-critical choice, so it is pinned.

    `VarSpec.kind` defaults to `"flag"`, which is the direction to be
    wrong in safely: a spec that forgets `kind` loses a plausibility
    filter — visible as out-of-range values in the data — rather than
    destroying flag bits, which leaves an array that still looks like
    data. The reverse default would make the most common config mistake
    the catastrophic one.

    Flipping the default to `"measurement"` passes every other test in
    this file, because the SMAP extras all declare `kind` explicitly.
    This is the only test that notices.
    """
    h5py = pytest.importorskip("h5py")
    day = tmp_path / "2017.01.01"
    day.mkdir(parents=True, exist_ok=True)
    path = day / "undeclared.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("flags", data=np.tile(AM_FLAG, (NLAT, 1)))

    # No `kind` anywhere.
    out = _load(tmp_path, path, {"undeclared": {"path": "flags"}})

    assert out["undeclared"].dtype == np.uint16, (
        "an undeclared variable came back as "
        f"{out['undeclared'].dtype}; the default must be 'flag'"
    )
    assert _bits(out["undeclared"]) == AM_FLAG_BITS, (
        "an undeclared variable lost bits; the default must be 'flag'"
    )


def test_an_invalid_kind_is_rejected_at_config_time(tmp_path) -> None:
    """A typo must fail loudly, not silently fall back to ``"flag"``."""
    with pytest.raises(ValueError, match="kind must be"):
        _reader(Path(tmp_path), {"sm": {"path": "x/y", "kind": "measurment"}})
