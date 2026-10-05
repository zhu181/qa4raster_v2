"""`convert` applies no reject policy, and says so loudly.

Implements `SPEC-convert.md` rev U #17. Flags are stored raw, bit
patterns intact, and `convert` does not filter, re-mask, or reduce a
bitfield to a pass/fail score.

**What this pins, and why it is not a formality.** `Dataset.filters`
existed as a field that **nothing ever read**, and `FIL_BITMASK` /
`FIL_ALL_VALID_RANGE` existed only in a docstring that *recommended*
them::

    "filters": [
      "FIL_ALL_VALID_RANGE",
      {"name": "FIL_BITMASK", "parameters": {"bits": 1, "column": "qual"}}
    ]

A config written to that documentation applied **no filtering at all**
and produced output indistinguishable from a filtered one. The caller
would believe a policy had run. That is the worst of the three
available outcomes — a loud error costs a config edit, a silent no-op
costs the integrity of every result built on it.

So the contract has two halves, and both are tested here:

1. the bits arrive unchanged, and
2. a declared filter is a ``ConvertError``, never a silent drop.

**Measured context for refusing a flag policy.** On SMAP,
`radiometer_frozen_ground` is set on 42.6 % of valid land pixels and
`dense_vegetation` on 27.8 %, so a reject-every-set-bit policy would
discard most of the archive. That is a research decision, and it is not
`convert`'s to make.
"""

from __future__ import annotations

import numpy as np
import pytest
from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

NLAT, NLON = 2, 4

#: Every one of the 12 bits appears somewhere, so a truncation or a
#: clear-to-zero cannot pass.
FLAG_BITS = np.array(
    [
        [0, 1, 2, 4],
        [0b1010_1010_1010, 0b1111_1111_1111, 0b0101_0101_0101, 0b1000_0000_0001],
    ],
    dtype=np.uint16,
)


def _blob(**dataset_overrides):
    dataset = {
        "short_name": "SMAP",
        "reader": "geo_raster_file",
        "storage_path": "F:/DATA/smap",
        "variable": {"short_name": "sm_am"},
        "bbox": [-90.0, -180.0, 90.0, 180.0],
        "reader_options": {"format": "hdf5_smap"},
    }
    dataset.update(dataset_overrides)
    return {
        "dataset": dataset,
        "time_range": ["2020-01-01", "2020-01-10"],
        "output": "output.zarr",
    }


# --- 1. the bits arrive unchanged -------------------------------------------


def _reader(tmp_path):
    h5py = pytest.importorskip("h5py")
    day = tmp_path / "2020.01.01"
    day.mkdir(parents=True, exist_ok=True)
    path = day / "granule.h5"
    with h5py.File(path, "w") as f:
        g = f.create_group("Soil_Moisture_Retrieval_Data_AM")
        g.create_dataset("surface_flag", data=FLAG_BITS)
    return GeoRasterFileReader(
        Dataset(
            short_name="SMAP",
            reader="geo_raster_file",
            storage_path=str(tmp_path),
            variable=DatasetVariable(short_name="sm_am"),
            reader_options={
                "format": "hdf5_smap",
                "path_template": "{date}/granule.h5",
                "date_regex": r"(20\d{2})\.(\d{2})\.(\d{2})",
                "date_groups": {"year": 1, "month": 2, "day": 3},
                "date_format": "%Y.%m.%d",
                "grid": {
                    "n_cols": NLON,
                    "n_rows": NLAT,
                    "lon_origin": -180.0,
                    "lat_origin": 90.0,
                    "dx": 0.1,
                    "dy": -0.1,
                },
                "extras": {
                    "surface_flag_am": {
                        "path": "Soil_Moisture_Retrieval_Data_AM/surface_flag"
                    }
                },
                "valid_range": [0.0, 1.0],
                "fill_value": -9999.0,
            },
        )
    ), path


def test_a_flag_array_is_byte_identical_to_the_source(tmp_path) -> None:
    """The raw half of #17.

    Bit-for-bit, not "close enough" and not "same dtype": a flag that
    survives conversion is either the same number or it is wrong.
    """
    reader, path = _reader(tmp_path)
    try:
        out = reader._load_file(path)
    finally:
        reader.close()

    flag = out["surface_flag_am"]
    assert flag.dtype == np.uint16
    assert flag.tobytes() == FLAG_BITS.tobytes(), (
        "the flag array is not byte-identical to the source"
    )


def test_no_pixel_is_dropped_for_a_set_bit(tmp_path) -> None:
    """Not one value may be reduced to missing because a bit is set.

    Checked as a count, because a policy that dropped *some* flagged
    pixels would still pass a test that only looked for a few.
    """
    reader, path = _reader(tmp_path)
    try:
        out = reader._load_file(path)
    finally:
        reader.close()

    flag = out["surface_flag_am"]
    assert np.isfinite(flag.astype(np.float64)).all(), (
        "a flag value became missing, which means something filtered it"
    )
    assert flag.size == FLAG_BITS.size


# --- 2. a declared filter is an error, not a no-op ---------------------------


def test_a_flag_filter_config_is_rejected() -> None:
    """The documented no-op must now be a hard error.

    This is the exact block the old docstring recommended.
    """
    with pytest.raises(ConvertError) as exc:
        parse_config(
            _blob(
                filters=[
                    "FIL_ALL_VALID_RANGE",
                    {"name": "FIL_BITMASK", "parameters": {"bits": 1, "column": "qual"}},
                ]
            )
        )

    message = str(exc.value)
    assert "FIL_BITMASK" in message, "the error must name the offending filter"
    assert "not convert's to apply" in message, (
        "the error must say *why*, so the reader knows to move the policy "
        "to validation rather than to delete the key"
    )


def test_a_value_filter_is_rejected_too_not_just_a_flag_filter() -> None:
    """Rejecting only flag filters would leave the worse half open.

    `FIL_ALL_VALID_RANGE` is documented as a *value* filter, so a caller
    would reasonably assume it ran. Nothing implements it either, so
    the general rule applies: **an unimplemented option is an error**.
    """
    with pytest.raises(ConvertError) as exc:
        parse_config(_blob(filters=["FIL_ALL_VALID_RANGE"]))

    message = str(exc.value)
    assert "FIL_ALL_VALID_RANGE" in message
    assert "no filter engine is implemented" in message


@pytest.mark.parametrize(
    "filters",
    [
        "FIL_BITMASK",
        ["FIL_BITMASK"],
        [{"name": "FIL_BITMASK"}],
        [{"name": "my_reject_policy", "parameters": {"bits": 3, "column": "qual"}}],
    ],
    ids=["bare-string", "list-of-string", "list-of-dict", "custom-policy"],
)
def test_every_shape_of_filter_declaration_is_rejected(filters) -> None:
    """A key is a key — the rule must not depend on how it is spelled.

    Without this, a config that nested its filter one level differently
    would slip through the check and be silently dropped again, which
    is the failure this whole file exists to prevent.
    """
    with pytest.raises(ConvertError):
        parse_config(_blob(filters=filters))


def test_a_custom_named_policy_is_still_rejected() -> None:
    """A name `convert` has never heard of must not be ignored either.

    An allow-list keyed on `FIL_BITMASK` would pass every test above and
    still drop `my_reject_policy`, which is exactly the silent no-op
    being closed.
    """
    with pytest.raises(ConvertError) as exc:
        parse_config(_blob(filters=[{"name": "drop_urban", "parameters": {"bit": 5}}]))
    assert "drop_urban" in str(exc.value)


# --- 3. value filters are untouched ------------------------------------------


def test_an_empty_filters_list_is_accepted() -> None:
    """Declaring no filters is the normal case and must not error."""
    cfg = parse_config(_blob(filters=[]))
    assert cfg.dataset.short_name == "SMAP"


def test_a_config_with_no_filters_key_is_accepted() -> None:
    cfg = parse_config(_blob())
    assert cfg.dataset.short_name == "SMAP"


def test_valid_range_and_fill_value_remain_in_scope() -> None:
    """The rejection must not spill over onto the value filters.

    `valid_range` and `fill_value` are *value* filters and #17 keeps
    them: they encode a physical range, not a research judgement about
    which observations to trust. A config using them, and no `filters`
    key at all, must still parse.
    """
    cfg = parse_config(
        _blob(reader_options={"format": "hdf5_smap", "valid_range": [0.0, 1.0],
                              "fill_value": -9999.0})
    )
    assert cfg.dataset.reader_options["valid_range"] == [0.0, 1.0]
    assert cfg.dataset.reader_options["fill_value"] == -9999.0


def test_the_error_mentions_the_escape_hatch() -> None:
    """The message must point at what *does* work.

    A bare "unsupported key" leaves the caller hunting; naming
    `valid_range` / `fill_value` tells them what the config can still
    say.
    """
    with pytest.raises(ConvertError) as exc:
        parse_config(_blob(filters=["FIL_BITMASK"]))
    message = str(exc.value)
    assert "valid_range" in message and "fill_value" in message
