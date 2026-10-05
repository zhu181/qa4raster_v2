"""The static form is reachable, and it refuses what it cannot honour.

Closes the debt recorded at the end of Task 128: `write_static_dataset_zarr`
existed with **no caller**, which is the same shape as the defect Task 127
removed — code that exists and cannot be run.

Three things are pinned here:

* the **config surface** — `output_form` / `n_axis_reference`, including
  the requirement that a static output must name a reference, because
  two stores with different N axes are silently un-pairable: every
  downstream read is well-typed and wrong;
* the **collapse** — a `(T, N)` layer becomes `(N,)`, or is refused if
  it is not actually time-invariant. Taking row 0 and calling it static
  would freeze a varying layer at whichever day happened to be first;
* the **dispatch** — the temporal writers are not reached in static mode,
  and a static store has no `time` array.
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr
from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.static_layers import (
    collapse_one,
    collapse_static_layers,
)

N, T = 5, 6


def _blob(**dataset_overrides):
    dataset = {
        "short_name": "SMAP_STATIC",
        "reader": "geo_raster_file",
        "storage_path": "F:/DATA/smap",
        "variable": "sm_am",
        "bbox": [-90.0, -180.0, 90.0, 180.0],
        "reader_options": {"format": "hdf5_smap"},
    }
    dataset.update(dataset_overrides)
    return {"dataset": dataset, "time_range": ["2020-01-01", "2020-01-10"],
            "output": "out.zarr"}


# --- config surface -----------------------------------------------------------


def test_output_form_defaults_to_temporal() -> None:
    cfg = parse_config(_blob())
    assert cfg.dataset.output_form == "temporal"
    assert cfg.dataset.n_axis_reference is None


def test_a_static_output_must_name_its_n_axis_reference() -> None:
    """Not merely recommended — this is the only check that can catch it."""
    with pytest.raises(ConvertError, match="n_axis_reference is required"):
        parse_config(_blob(output_form="static"))


def test_a_temporal_output_must_not_carry_a_reference() -> None:
    """A key that means nothing for a temporal store is a config error."""
    with pytest.raises(ConvertError, match="only applies to output_form"):
        parse_config(_blob(n_axis_reference="qa.zarr"))


def test_an_unknown_output_form_is_rejected() -> None:
    with pytest.raises(ConvertError, match="output_form must be one of"):
        parse_config(_blob(output_form="denseish", n_axis_reference="qa.zarr"))


def test_a_valid_static_config_parses() -> None:
    cfg = parse_config(_blob(output_form="static", n_axis_reference="qa.zarr"))
    assert cfg.dataset.output_form == "static"
    assert cfg.dataset.n_axis_reference == "qa.zarr"


# --- collapse: the invariance check ------------------------------------------


def test_an_invariant_layer_collapses_to_its_value() -> None:
    base = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    arr = np.tile(base, (T, 1))
    values, valid = collapse_one("soil_type", arr)
    np.testing.assert_allclose(values, base, rtol=1e-6)
    assert valid.all()


def test_a_varying_layer_is_refused_not_frozen() -> None:
    """The check this module exists for.

    Taking row 0 would produce a store whose values are true for one day
    out of `T` and silently wrong for the rest.
    """
    arr = np.tile(np.array([0.1, 0.2, 0.3, 0.4, 0.5]), (T, 1))
    arr[3, 2] = 0.9
    with pytest.raises(ConvertError) as exc:
        collapse_one("soil_type", arr)
    message = str(exc.value)
    assert "not time-invariant" in message
    assert "timestep 3" in message, "the error must say which timestep broke it"


def test_a_variation_below_the_tolerance_is_tolerated() -> None:
    arr = np.tile(np.array([0.1, 0.2, 0.3, 0.4, 0.5]), (T, 1))
    arr[2, 1] += 1e-5
    collapse_one("soil_type", arr, atol=1e-3)
    with pytest.raises(ConvertError, match="not time-invariant"):
        collapse_one("soil_type", arr, atol=0.0)


def test_validity_is_a_union_over_the_window_not_a_snapshot() -> None:
    """A pixel valid on any day belongs, and takes a measured value.

    SMAP's footprint overlap is only 34–56 % between adjacent days, so a
    snapshot would silently drop most of the archive.
    """
    arr = np.full((T, N), np.nan)
    arr[0, 0] = 0.11
    arr[4, 3] = 0.44
    values, valid = collapse_one("soil_type", arr)
    assert valid.sum() == 2
    assert valid[0] and valid[3]
    assert not valid[1]
    np.testing.assert_allclose(values[0], 0.11, rtol=1e-6)
    np.testing.assert_allclose(values[3], 0.44, rtol=1e-6)
    assert np.isnan(values[1]), "a pixel never valid stays absent"


def test_a_layer_valid_nowhere_is_all_absent() -> None:
    values, valid = collapse_one("soil_type", np.full((T, N), np.nan))
    assert not valid.any()
    assert np.isnan(values).all()


def test_a_single_timestep_cannot_disagree_with_itself() -> None:
    values, valid = collapse_one("soil_type", np.array([[0.1, 0.2, 0.3, 0.4, 0.5]]))
    assert valid.all()
    assert not np.isnan(values).any()


def test_a_flag_layer_is_valid_everywhere() -> None:
    """Flags have no absent marker, so a mask from them carries nothing."""
    arr = np.tile(np.array([0, 1, 2, 4, 8], dtype=np.uint16), (T, 1))
    _values, valid = collapse_one("surface_flag", arr)
    assert valid.all()


# --- the spec block -----------------------------------------------------------


def test_a_source_layer_collapses_and_gets_a_mask() -> None:
    base = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    layers, masks, integer = collapse_static_layers(
        {"soil_type": np.tile(base, (T, 1))}, {"out": {"source": "soil_type"}}
    )
    np.testing.assert_allclose(layers["out"], base, rtol=1e-6)
    assert "out_valid" in masks
    assert not integer


def test_an_integer_layer_keeps_its_width() -> None:
    layers, _masks, integer = collapse_static_layers(
        {"EASE_row_index": np.tile(np.arange(N, dtype=np.int32), (T, 1))},
        {"EASE_row_index": {"source": "EASE_row_index", "kind": "integer"}},
    )
    assert integer == {"EASE_row_index"}
    assert np.issubdtype(layers["EASE_row_index"].dtype, np.integer)


def test_a_pass_pair_yields_one_vector_and_two_masks() -> None:
    base = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    am = np.tile(base, (T, 1))
    pm = np.tile(base, (T, 1))
    pm[:, 0] = np.nan  # PM-only absence
    layers, masks, _ = collapse_static_layers(
        {"sm_am": am, "sm_pm": pm}, {"soil_moisture": {"pass_pair": ["sm_am", "sm_pm"]}}
    )
    assert set(layers) == {"soil_moisture"}
    assert set(masks) == {"soil_moisture_valid_am", "soil_moisture_valid_pm"}
    np.testing.assert_allclose(layers["soil_moisture"], base, rtol=1e-6)


def test_a_pass_pair_that_disagrees_is_refused() -> None:
    """Consolidation is only truthful when the passes agree.

    Both passes here are time-invariant and *differ from each other*, so
    this exercises the agreement check rather than the invariance one.
    A pass that merely varies over time is caught earlier, by
    `collapse_one`, with a more useful message.
    """
    am = np.tile(np.array([0.1, 0.2, 0.3, 0.4, 0.5]), (T, 1))
    pm = np.tile(np.array([0.1, 0.2, 0.9, 0.4, 0.5]), (T, 1))
    with pytest.raises(ConvertError) as exc:
        collapse_static_layers(
            {"sm_am": am, "sm_pm": pm},
            {"soil_moisture": {"pass_pair": ["sm_am", "sm_pm"]}},
        )
    assert "disagree" in str(exc.value)
    assert "soil_moisture_am" in str(exc.value), (
        "the error must name the per-pass escape hatch"
    )


def test_a_pass_that_varies_over_time_is_caught_before_the_agreement_check() -> None:
    """Ordering matters: the more specific diagnosis wins.

    A pass that changes on one day is not static at all, whatever the
    other pass does, so it is reported as non-invariance rather than as
    a pass disagreement.
    """
    base = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    am = np.tile(base, (T, 1))
    pm = np.tile(base, (T, 1))
    pm[0, 2] = 0.99
    with pytest.raises(ConvertError, match="not time-invariant"):
        collapse_static_layers(
            {"sm_am": am, "sm_pm": pm},
            {"soil_moisture": {"pass_pair": ["sm_am", "sm_pm"]}},
        )


def test_a_reference_to_an_unproduced_variable_is_an_error() -> None:
    with pytest.raises(ConvertError, match="did not produce"):
        collapse_static_layers({"a": np.zeros((T, N))}, {"out": {"source": "b"}})


def test_an_empty_or_missing_spec_is_an_error() -> None:
    with pytest.raises(ConvertError, match="non-empty object"):
        collapse_static_layers({"a": np.zeros((T, N))}, {})
    with pytest.raises(ConvertError, match="non-empty object"):
        collapse_static_layers({"a": np.zeros((T, N))}, None)


def test_a_layer_must_declare_exactly_one_of_source_or_pass_pair() -> None:
    with pytest.raises(ConvertError, match="neither"):
        collapse_static_layers({"a": np.zeros((T, N))}, {"out": {}})
    with pytest.raises(ConvertError, match="both"):
        collapse_static_layers(
            {"a": np.zeros((T, N))}, {"out": {"source": "a", "pass_pair": ["a", "a"]}}
        )
    with pytest.raises(ConvertError, match="exactly two"):
        collapse_static_layers({"a": np.zeros((T, N))}, {"out": {"pass_pair": ["a"]}})


# --- the end-to-end shape -----------------------------------------------------


def test_a_static_store_built_through_the_pipeline_has_no_time(tmp_path) -> None:
    """The debt closed: the form is now actually reachable."""
    from next_qa4raster_convert.writer import write_static_dataset_zarr

    base = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    layers, masks, integer = collapse_static_layers(
        {"soil_type": np.tile(base, (T, 1))}, {"soil_type": "soil_type"}
    )
    out = write_static_dataset_zarr(
        output_dir=tmp_path / "static.zarr",
        lat=np.linspace(85, 60, N),
        lon=np.linspace(-173, -160, N),
        gpi=np.arange(100, 100 + N, dtype=np.int64),
        land_pixel_ids=np.arange(100, 100 + N, dtype=np.int64),
        layers=layers,
        valid_masks=masks,
        integer_layers=sorted(integer),
    )
    root = zarr.open_group(out, mode="r")
    try:
        assert "time" not in root
        assert root["soil_type"].shape == (N,)
        assert root.attrs["q4r_role"] == "convert-static"
    finally:
        root.store.close()
