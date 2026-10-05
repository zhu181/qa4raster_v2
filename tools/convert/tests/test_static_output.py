"""Time-invariant layers get a static `(N,)` output form.

Implements `SPEC-convert.md` rev U #16 and the acceptance rules at
§ "static contract" (line 455 onwards), plus Resolved Decision #8.

**Why the split is semantic, not economic.** Measured on the SMAP land
set, 19 of 46 canonical layers are time-invariant and together they
cost 0.225 GB across five years — **0.3 %** of the budget. A `(T, N)`
array asserts a temporal variation that does not exist, and that
assertion is what is being removed.

**The rules this pins:**

* a static output has **no `time` array**;
* layers are `(N,)`; data layers `float32`, index layers
  (`EASE_row_index`, `EASE_column_index`) keep their source width;
* AM/PM **values are written once** (measured `max |diff| = 0` across
  all 485 976 shared pixels) with a per-pass `_valid_<pass>` boolean
  mask, because the masks overlap only **40.3 %**;
* a static store whose N axis differs from its QA store's is a
  `ConvertError`, not a silent reindex;
* validity is a **mask, not a fill**;
* it is a **separate `convert` invocation**, not a second group inside
  the QA store (one dataset per invocation is § Boundaries → Never).
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
import zarr
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.writer import (
    consolidate_passes,
    write_static_dataset_zarr,
)


@contextmanager
def _group(path):
    """Open a zarr group for reading.

    zarr 3.4's sync `Group` implements neither `__enter__` nor
    `__exit__`, so `with zarr.open_group(...)` raises
    `TypeError: does not support the context manager protocol`. This
    supplies the protocol without asking every test to unwrap by hand.
    """
    root = zarr.open_group(Path(path), mode="r")
    try:
        yield root
    finally:
        root.store.close()


N = 6
LAT = np.linspace(85.0, 60.0, N)
LON = np.linspace(-173.675, -160.0, N)
GPI = np.arange(100, 100 + N, dtype=np.int64)
LAND_IDS = np.array([5, 17, 23, 42, 61, 88], dtype=np.int64)


def _write(tmp_path, **overrides):
    kwargs = {
        "output_dir": tmp_path / "static.zarr",
        "lat": LAT,
        "lon": LON,
        "gpi": GPI,
        "land_pixel_ids": LAND_IDS,
        "layers": {"soil_type": np.arange(N, dtype=np.float64)},
    }
    kwargs.update(overrides)
    return write_static_dataset_zarr(**kwargs)


# --- the shape of the store ---------------------------------------------------


def test_a_static_store_has_no_time_array(tmp_path) -> None:
    """The defining property. A `time` array here is the defect itself."""
    out = _write(tmp_path)
    with _group(out) as root:
        assert "time" not in root, (
            "a static store must have no time array; a consumer would "
            "otherwise read the layer as time-varying"
        )
        assert root.attrs["q4r_has_time_axis"] is False
        assert root.attrs["q4r_role"] == "convert-static"


def test_every_layer_is_one_dimensional_of_length_n(tmp_path) -> None:
    out = _write(
        tmp_path,
        layers={
            "soil_type": np.arange(N, dtype=np.float64),
            "topography": np.linspace(0.0, 1.0, N),
        },
    )
    with _group(out) as root:
        for name in ("soil_type", "topography", "lat", "lon", "gpi", "land_pixel_id"):
            arr = root[name]
            assert arr.shape == (N,), f"{name} is {arr.shape}, not (N,)"
            assert arr.ndim == 1


def test_every_array_is_a_single_chunk(tmp_path) -> None:
    """Read whole, so splitting buys nothing — the same argument as `time`."""
    out = _write(tmp_path)
    with _group(out) as root:
        for name in ("soil_type", "lat", "lon", "gpi", "land_pixel_id"):
            assert root[name].chunks == (N,), f"{name} is chunked {root[name].chunks}"


# --- dtypes -------------------------------------------------------------------


def test_a_data_layer_is_float32(tmp_path) -> None:
    """#13 applies to the static form too; the rule is not a dense-only one."""
    out = _write(tmp_path, layers={"soil_type": np.arange(N, dtype=np.float64)})
    with _group(out) as root:
        assert root["soil_type"].dtype == np.float32


def test_an_index_layer_keeps_its_source_width(tmp_path) -> None:
    """`EASE_row_index` is an identity, not a measurement.

    Same rule that keeps a flag array at source width (#14): an index
    cast to float32 would lose exactness above 2^24 and turn an
    identifier into a number you cannot look up.
    """
    rows = np.array([0, 1, 200, 5000, 3855, 3855], dtype=np.int32)
    out = _write(
        tmp_path,
        layers={"EASE_row_index": rows},
        integer_layers=["EASE_row_index"],
    )
    with _group(out) as root:
        assert root["EASE_row_index"].dtype == np.int32
        np.testing.assert_array_equal(root["EASE_row_index"][...], rows)


def test_an_integer_layer_keeps_its_width_even_when_undeclared(tmp_path) -> None:
    """Why `integer_layers` is documentation, not a switch that changes width.

    An earlier version of this test asserted that an *undeclared*
    integer layer comes back `float32`, on the premise that declaring
    the layer is what preserves the width. That premise is false:
    `normalise_data_dtype` is **float-only**, so an integer array
    passes through at source width whether or not it is declared.

    The width exemption therefore rests on the float-only rule — the
    same finding as Task 123, where the ordering constraint and the
    float-only rule turned out to overlap. `integer_layers` is still
    worth declaring: it records that the preservation is *intended*
    for this layer rather than incidental, and it would catch a future
    change that made normalisation reach integers.
    """
    rows = np.array([0, 1, 200, 5000, 3855, 3855], dtype=np.int32)
    out = _write(tmp_path, layers={"EASE_row_index": rows})
    with _group(out) as root:
        assert root["EASE_row_index"].dtype == np.int32
        np.testing.assert_array_equal(root["EASE_row_index"][...], rows)


def test_a_float_data_layer_is_normalised_regardless(tmp_path) -> None:
    """The #13 rule still bites on the static form, which is the point of it."""
    out = _write(tmp_path, layers={"soil_type": np.linspace(0, 1, N)})
    with _group(out) as root:
        assert root["soil_type"].dtype == np.float32


def test_integer_layers_naming_an_absent_layer_is_an_error(tmp_path) -> None:
    """A typo in the exemption list must fail, not pass unnoticed."""
    with pytest.raises(ConvertError, match="not present"):
        _write(tmp_path, integer_layers=["EASE_colum_index"])


# --- validity is a mask, not a fill ------------------------------------------


def test_a_validity_mask_is_written_as_boolean(tmp_path) -> None:
    valid = np.array([True, False, True, True, False, True])
    out = _write(tmp_path, valid_masks={"_valid_am": valid})
    with _group(out) as root:
        assert root["_valid_am"].dtype == np.bool_
        np.testing.assert_array_equal(root["_valid_am"][...], valid)


def test_a_non_boolean_mask_is_rejected(tmp_path) -> None:
    """The whole point of the mask rule.

    "No static value here" is not "the value equals the sentinel".
    Coercing a 0.0/1.0 float mask would put the two back together, and a
    real value that happens to equal the fill would become
    indistinguishable from an absent one.
    """
    with pytest.raises(ConvertError, match="must be boolean"):
        _write(tmp_path, valid_masks={"_valid_am": np.array([1.0, 0.0] * 3)})


def test_a_mask_of_the_wrong_length_is_rejected(tmp_path) -> None:
    with pytest.raises(ConvertError, match="must have length"):
        _write(tmp_path, valid_masks={"_valid_am": np.array([True, False])})


# --- the N axis ---------------------------------------------------------------


def _qa_store(tmp_path, land_ids=LAND_IDS, name="qa.zarr"):
    """A minimal store standing in for the QA store, N axis only."""
    import shutil

    path = tmp_path / name
    tmp = tmp_path / (name + ".tmp")
    root = zarr.open_group(tmp, mode="w", zarr_format=3)
    root.create_array("land_pixel_id", data=np.asarray(land_ids, dtype=np.int64))
    root.create_array("time", data=np.array([0], dtype=np.int64))
    del root
    shutil.move(str(tmp), str(path))
    return path


def test_a_matching_n_axis_is_accepted(tmp_path) -> None:
    ref = _qa_store(tmp_path)
    out = _write(tmp_path, n_axis_reference=ref)
    assert out.exists()


def test_a_different_land_set_is_an_error_not_a_reindex(tmp_path) -> None:
    """#8. The pairing is the whole reason the static form needs a N axis."""
    ref = _qa_store(tmp_path)
    other = LAND_IDS.copy()
    other[3] = 999  # same length, different pixel
    with pytest.raises(ConvertError, match="differs from the reference"):
        _write(tmp_path, n_axis_reference=ref, land_pixel_ids=other)


def test_a_different_length_is_an_error(tmp_path) -> None:
    ref = _qa_store(tmp_path)
    shorter = LAND_IDS[:-1]
    with pytest.raises(ConvertError, match="differs from the reference"):
        _write(
            tmp_path,
            n_axis_reference=ref,
            land_pixel_ids=shorter,
            lat=LAT[:-1],
            lon=LON[:-1],
            gpi=GPI[:-1],
            layers={"soil_type": np.arange(N - 1, dtype=np.float64)},
        )


def test_the_n_axis_check_compares_every_element_not_just_the_count(
    tmp_path,
) -> None:
    """A length check alone would pass two different land sets of equal size."""
    ref = _qa_store(tmp_path)
    same_length_different = LAND_IDS[::-1].copy()
    with pytest.raises(ConvertError) as exc:
        _write(tmp_path, n_axis_reference=ref, land_pixel_ids=same_length_different)
    assert str(exc.value).count("position") or "position" in str(exc.value)


def test_a_missing_reference_is_an_error(tmp_path) -> None:
    with pytest.raises(ConvertError, match="does not exist"):
        _write(tmp_path, n_axis_reference=tmp_path / "nope.zarr")


def test_a_dense_reference_without_land_pixel_id_is_rejected(tmp_path) -> None:
    """The check must not silently pass on a store it cannot read."""
    import shutil

    tmp = tmp_path / "dense.zarr.tmp"
    root = zarr.open_group(tmp, mode="w", zarr_format=3)
    root.create_array("time", data=np.array([0, 1], dtype=np.int64))
    root.create_array("gpi", data=np.arange(N, dtype=np.int64))
    del root
    dense = tmp_path / "dense.zarr"
    shutil.move(str(tmp), str(dense))
    with pytest.raises(ConvertError, match="no 'land_pixel_id'"):
        _write(tmp_path, n_axis_reference=dense)


# --- shape validation ---------------------------------------------------------


def test_a_two_dimensional_layer_is_rejected(tmp_path) -> None:
    """A `(T, N)` array here is exactly the assert-the-wrong-thing error."""
    with pytest.raises(ConvertError, match="must be 1-D"):
        _write(tmp_path, layers={"soil_type": np.zeros((3, N))})


def test_a_layer_shorter_than_the_coordinate_axis_is_rejected(tmp_path) -> None:
    with pytest.raises(ConvertError, match="but the coordinate axis has"):
        _write(tmp_path, layers={"soil_type": np.zeros(N - 1)})


def test_no_layers_is_an_error(tmp_path) -> None:
    with pytest.raises(ConvertError, match="no static layers"):
        _write(tmp_path, layers={})


# --- AM/PM consolidation ------------------------------------------------------


def test_agreeing_passes_collapse_to_one_value_vector_and_two_masks() -> None:
    """The measured SMAP case: `max |diff| = 0` on shared pixels."""
    am = np.array([0.10, 0.20, np.nan, np.nan, 0.50, np.nan])
    pm = np.array([np.nan, 0.20, 0.30, np.nan, 0.50, 0.60])
    valid_am = np.array([True, True, False, False, True, False])
    valid_pm = np.array([False, True, True, False, True, True])

    values, masks = consolidate_passes("soil_type", am, pm, valid_am, valid_pm)

    # Union of the two passes; NaN where neither is valid.
    np.testing.assert_allclose(values[:2], [0.10, 0.20], rtol=1e-6)
    assert values[2] == pytest.approx(0.30, rel=1e-6)
    assert np.isnan(values[3]), "no pass is valid here, so the value must be absent"
    np.testing.assert_allclose(values[4:], [0.50, 0.60], rtol=1e-6)
    np.testing.assert_array_equal(masks["_valid_am"], valid_am)
    np.testing.assert_array_equal(masks["_valid_pm"], valid_pm)


def test_passes_that_disagree_are_an_error_not_a_silent_pick() -> None:
    """The safety property: consolidation is only truthful if they agree.

    A silent collapse would write a value right for one pass and wrong
    for the other, with nothing downstream able to tell. The spec sends
    a disagreeing layer to separate `<layer>_<pass>` arrays instead.
    """
    am = np.array([0.10, 0.20, 0.30, 0.40, 0.50, 0.60])
    pm = np.array([0.10, 0.20, 0.30, 0.40, 0.50, 0.99])
    valid = np.ones(N, dtype=bool)

    with pytest.raises(ConvertError) as exc:
        consolidate_passes("soil_type", am, pm, valid, valid)

    message = str(exc.value)
    assert "disagree" in message
    assert "soil_type_am" in message, (
        "the error must name the escape hatch — separate per-pass arrays"
    )


def test_a_disagreement_under_a_nonzero_tolerance_is_tolerated() -> None:
    """`atol` is a deliberate widening, and it still has a boundary."""
    am = np.array([0.10, 0.20, 0.30, 0.40, 0.50, 0.60])
    pm = am + 1e-4
    valid = np.ones(N, dtype=bool)
    values, _ = consolidate_passes("soil_type", am, pm, valid, valid, atol=1e-3)
    assert not np.isnan(values).any()

    with pytest.raises(ConvertError, match="disagree"):
        consolidate_passes("soil_type", am, pm, valid, valid, atol=1e-9)


def test_a_collapsed_layer_round_trips_through_the_store(tmp_path) -> None:
    """End to end: masks and values land in the store correctly."""
    am = np.array([0.10, 0.20, np.nan, np.nan, 0.50, np.nan])
    pm = np.array([np.nan, 0.20, 0.30, np.nan, 0.50, 0.60])
    valid_am = np.array([True, True, False, False, True, False])
    valid_pm = np.array([False, True, True, False, True, True])

    values, masks = consolidate_passes("soil_type", am, pm, valid_am, valid_pm)
    out = _write(tmp_path, layers={"soil_type": values}, valid_masks=masks)

    with _group(out) as root:
        assert root["soil_type"].dtype == np.float32
        np.testing.assert_array_equal(root["_valid_am"][...], valid_am)
        np.testing.assert_array_equal(root["_valid_pm"][...], valid_pm)
        assert np.isnan(root["soil_type"][3]), "the absent pixel stays absent"


# --- separate invocation, not a group in the QA store --------------------------


def test_a_static_store_is_not_written_inside_the_qa_store(tmp_path) -> None:
    """One dataset per invocation is § Boundaries → Never."""
    ref = _qa_store(tmp_path)
    out = _write(tmp_path, n_axis_reference=ref)

    assert out != ref
    assert out.parent == ref.parent  # siblings, not a group inside
    with _group(out) as static_root:
        assert "time" not in static_root
    with _group(ref) as qa_root:
        assert "time" in qa_root, "the QA store is untouched by the static write"


def test_the_qa_store_keeps_its_time_axis_after_a_static_write(tmp_path) -> None:
    ref = _qa_store(tmp_path)
    _write(tmp_path, n_axis_reference=ref)
    with _group(ref) as qa_root:
        assert "time" in qa_root
        assert "land_pixel_id" in qa_root
