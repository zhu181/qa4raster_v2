"""Task 16 — analysis-reader config + deprecation adapter tests.

SPEC-analysis-reader.md § Acceptance criteria for the config layer
(per `tasks/todo.md` Task 16 AC 4):

- One test per field type (the pydantic schema's per-field
  validators).
- One test per legacy field (the
  ``neo_qa4raster``-shape → new-shape adapter's deprecation
  warnings).

Per SPEC-analysis-reader.md § Resolved Decisions OQ2 = A,
each legacy field emits exactly one ``DeprecationWarning`` per
session via ``warnings.warn(stacklevel=2)``. The
``warnings.catch_warnings(record=True)`` context with
``simplefilter("always")`` collects every warning, and we
filter on ``DeprecationWarning`` and assert the count + that the
expected legacy key appears in the message.

The tests use only the documented public surface
(``parse_config``, ``ConfigError``, the pydantic models) — they
do not import from ``next_qa4raster._native`` (the binding is
Task 17's concern).
"""

from __future__ import annotations

import json
import warnings
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from next_qa4raster.config import (
    BBoxConfig,
    BootstrapConfig,
    ComparisonConfig,
    ConfigDict,
    DatasetConfig,
    MetricsConfig,
    adapt_legacy_to_new,
    parse_config,
)
from next_qa4raster.errors import ConfigError, NextQ4RasterError

# A minimal-but-complete new-shape config used as a base for
# the per-field tests and as the "good" path through parse_config.
NEW_SHAPE = {
    "version": 1,
    "reference": {
        "short_name": "smap",
        "dataset_zarr": "F:/DATA/zarr/smap.zarr",
        "variable": "soil_moisture",
    },
    "comparisons": [
        {
            "short_name": "ismn",
            "dataset_zarr": "F:/DATA/zarr/ismn.zarr",
            "variable": "soil_moisture",
            "window_hours": 12.0,
        },
    ],
    "metrics": {
        "scope": "pairwise",
        "pairwise": ["pearson_r", "bias", "rmsd"],
        "tcol": False,
        "stability": False,
    },
    "time_range": ["2017-01-01", "2021-12-31"],
    "bbox": {"south": 33.0, "west": 110.0, "north": 38.0, "east": 115.0},
    "output": "F:/DATA/runs/smap_vs_ismn.zarr",
}


def _deprecations(recorded: list[warnings.WarningMessage]) -> list[warnings.WarningMessage]:
    """Filter ``warnings.catch_warnings(record=True)`` output to
    only ``DeprecationWarning``s — pytest's own machinery (and
    ``simplefilter("always")``) also captures unrelated warnings."""
    return [w for w in recorded if issubclass(w.category, DeprecationWarning)]


# --- one test per field type (schema validation) ----------------------


def test_dataset_config_validates_short_name_and_path():
    cfg = DatasetConfig(
        short_name="ismn",
        dataset_zarr=Path("F:/DATA/zarr/ismn.zarr"),
        variable="soil_moisture",
    )
    assert cfg.short_name == "ismn"
    assert cfg.dataset_zarr == Path("F:/DATA/zarr/ismn.zarr")
    assert cfg.variable == "soil_moisture"
    # The default variable name matches the convert CLI's documented
    # default ("soil_moisture"); SPEC-convert.md § On-Disk Layout.
    assert (
        DatasetConfig(
            short_name="x",
            dataset_zarr=Path("/tmp/x.zarr"),
        ).variable
        == "soil_moisture"
    )


def test_dataset_config_rejects_unknown_extra_field():
    with pytest.raises(ValidationError):
        DatasetConfig(
            short_name="ismn",
            dataset_zarr=Path("/tmp/ismn.zarr"),
            pretty_name="ISMN header data",  # not in the new schema
        )


def test_comparison_config_default_window_hours_is_twelve():
    cfg = ComparisonConfig(short_name="x", dataset_zarr=Path("/tmp/x.zarr"))
    assert cfg.window_hours == 12.0  # SPEC-align.md default


def test_comparison_config_rejects_negative_window_hours():
    with pytest.raises(ValidationError):
        ComparisonConfig(
            short_name="x",
            dataset_zarr=Path("/tmp/x.zarr"),
            window_hours=-1.0,
        )


def test_bbox_config_rejects_south_greater_than_north():
    with pytest.raises(ValidationError, match="south.*north"):
        BBoxConfig(south=10.0, west=0.0, north=5.0, east=10.0)


def test_bbox_config_rejects_west_greater_than_east():
    with pytest.raises(ValidationError, match="west.*east"):
        BBoxConfig(south=0.0, west=10.0, north=5.0, east=5.0)


def test_time_range_tuple_accepts_two_iso_strings_in_order():
    # ``time_range`` is modelled as ``tuple[date, date] | None``
    # to match the spec JSON shape `["2017-01-01", "2021-12-31"]`.
    cfg = parse_config({**NEW_SHAPE})
    assert cfg.time_range == (date(2017, 1, 1), date(2021, 12, 31))


def test_config_dict_validator_rejects_time_range_start_after_end():
    bad = {**NEW_SHAPE, "time_range": ["2021-12-31", "2017-01-01"]}
    with pytest.raises(ConfigError, match="time_range.*start.*end"):
        parse_config(bad)


def test_metrics_config_default_scope_is_pairwise():
    cfg = MetricsConfig()
    assert cfg.scope == "pairwise"
    assert cfg.tcol is False
    assert cfg.stability is False
    assert cfg.bootstrap is None


def test_metrics_config_rejects_bootstrap_without_tcol_or_stability():
    with pytest.raises(ValidationError, match="bootstrap.*tcol|stability"):
        MetricsConfig(
            scope="pairwise",
            bootstrap=BootstrapConfig(n_resamples=1000, method="percentile"),
        )


def test_bootstrap_config_rejects_zero_resamples():
    with pytest.raises(ValidationError):
        BootstrapConfig(n_resamples=0)


def test_config_dict_requires_at_least_one_comparison():
    bad = {**NEW_SHAPE, "comparisons": []}
    with pytest.raises(ConfigError, match="comparisons"):
        parse_config(bad)


def test_config_dict_rejects_unknown_version():
    bad = {**NEW_SHAPE, "version": 2}
    with pytest.raises(ConfigError, match="version"):
        parse_config(bad)


def test_parse_config_accepts_new_shape_dict():
    cfg = parse_config(NEW_SHAPE)
    assert isinstance(cfg, ConfigDict)
    assert cfg.version == 1
    assert cfg.reference.short_name == "smap"
    assert len(cfg.comparisons) == 1
    assert cfg.comparisons[0].window_hours == 12.0
    assert cfg.metrics.scope == "pairwise"
    assert cfg.metrics.pairwise == ["pearson_r", "bias", "rmsd"]
    assert cfg.time_range == (date(2017, 1, 1), date(2021, 12, 31))
    assert cfg.bbox is not None and cfg.bbox.south == 33.0
    assert cfg.output == Path("F:/DATA/runs/smap_vs_ismn.zarr")


def test_parse_config_accepts_json_path(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps(NEW_SHAPE), encoding="utf-8")
    cfg = parse_config(p)
    assert cfg.reference.short_name == "smap"


def test_parse_config_wraps_validation_error_in_config_error():
    """Validation errors raise ``ConfigError`` (the documented
    public surface), not ``pydantic.ValidationError``."""
    with pytest.raises(ConfigError):
        parse_config({**NEW_SHAPE, "comparisons": []})


def test_config_error_is_a_next_qa4raster_error():
    """``ConfigError`` inherits from the package's base error so
    callers can ``except NextQ4RasterError`` and catch the
    analysis-reader error family."""
    assert issubclass(ConfigError, NextQ4RasterError)


# --- one test per legacy field (deprecation adapter) -----------------


def test_legacy_validation_run_envelope_is_unwrapped_and_warned():
    raw = {"validation_run": NEW_SHAPE}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("validation_run" in str(w.message) for w in deprecations)
    assert out["version"] == 1
    assert out["reference"]["short_name"] == "smap"


def test_legacy_interval_from_maps_to_time_range_start_and_warns():
    raw = {**NEW_SHAPE, "interval_from": "2017-01-01T00:00:00"}
    raw.pop("time_range", None)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("interval_from" in str(w.message) for w in deprecations)
    assert out["time_range"][0] == "2017-01-01"


def test_legacy_interval_to_maps_to_time_range_end_and_warns():
    raw = {**NEW_SHAPE, "interval_to": "2021-12-31T23:59:59"}
    raw.pop("time_range", None)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("interval_to" in str(w.message) for w in deprecations)
    assert out["time_range"][1] == "2021-12-31"


def test_legacy_min_lat_lon_max_lat_lon_maps_to_bbox_object_and_warns():
    raw = {**NEW_SHAPE, "min_lat": 33.0, "min_lon": 110.0, "max_lat": 38.0, "max_lon": 115.0}
    raw.pop("bbox", None)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    # Each of the 4 legacy bbox keys gets its own warning.
    bbox_warnings = [
        w
        for w in deprecations
        if "min_lat" in str(w.message)
        or "min_lon" in str(w.message)
        or "max_lat" in str(w.message)
        or "max_lon" in str(w.message)
    ]
    assert len(bbox_warnings) >= 4
    assert out["bbox"] == {"south": 33.0, "west": 110.0, "north": 38.0, "east": 115.0}


def test_legacy_tcol_bool_maps_to_metrics_tcol_and_warns():
    raw = {**NEW_SHAPE, "tcol": True}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("tcol" in str(w.message) for w in deprecations)
    assert out["metrics"]["tcol"] is True


def test_legacy_bootstrap_tcol_cis_maps_to_metrics_bootstrap_and_warns():
    raw = {**NEW_SHAPE, "bootstrap_tcol_cis": True, "tcol": True}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("bootstrap_tcol_cis" in str(w.message) for w in deprecations)
    assert out["metrics"]["bootstrap"] == {
        "n_resamples": 1000,
        "method": "percentile",
    }


def test_legacy_temporal_matching_maps_to_per_comparison_window_hours_and_warns():
    raw = {**NEW_SHAPE, "temporal_matching": 6.0}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("temporal_matching" in str(w.message) for w in deprecations)
    assert out["comparisons"][0]["window_hours"] == 6.0


def test_legacy_output_root_plus_run_id_maps_to_output_and_warns():
    raw = {**NEW_SHAPE, "output_root": "F:/DATA/runs", "run_id": "smap_v1"}
    raw.pop("output", None)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("output_root" in str(w.message) for w in deprecations)
    assert any("run_id" in str(w.message) for w in deprecations)
    assert out["output"].endswith("smap_v1.zarr")


def test_legacy_metrics_list_maps_to_metrics_pairwise_and_warns():
    raw = {**NEW_SHAPE, "metrics": ["pearson_r", "bias", "rmsd"]}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("metrics" in str(w.message) for w in deprecations)
    assert out["metrics"]["scope"] == "pairwise"
    assert out["metrics"]["pairwise"] == ["pearson_r", "bias", "rmsd"]


def test_legacy_datasets_list_maps_to_reference_and_comparisons_and_warns():
    raw = {
        "version": 1,
        "datasets": [
            {
                "short_name": "smap",
                "reader": "smap_h5",
                "storage_path": "smap.h5",
                "variable": {"short_name": "soil_moisture"},
                "is_spatial_reference": True,
            },
            {
                "short_name": "ismn",
                "reader": "ismn_header",
                "storage_path": "ismn.csv",
                "variable": {"short_name": "soil_moisture"},
            },
        ],
        "metrics": ["pearson_r"],
        "output": "F:/DATA/runs/smap_vs_ismn.zarr",
    }
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(raw)
    deprecations = _deprecations(captured)
    assert any("datasets" in str(w.message) for w in deprecations)
    assert any("reader" in str(w.message) for w in deprecations)
    assert any("storage_path" in str(w.message) for w in deprecations)
    assert out["reference"]["short_name"] == "smap"
    assert out["reference"]["dataset_zarr"].endswith("smap.h5")
    assert out["comparisons"][0]["short_name"] == "ismn"
    assert out["comparisons"][0]["window_hours"] == 12.0  # default


def test_adapt_legacy_passthrough_when_already_new_shape():
    """A payload that matches the new schema flows through
    unchanged with **no** DeprecationWarning."""
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        out = adapt_legacy_to_new(NEW_SHAPE)
    assert _deprecations(captured) == []
    assert out == NEW_SHAPE


def test_parse_config_dispatches_to_adapter_and_loads_legacy_field():
    """End-to-end: a legacy-shape dict goes through the adapter
    and then the pydantic validator, landing in ``ConfigDict``."""
    raw = {
        "validation_run": {
            "datasets": [
                {
                    "short_name": "smap",
                    "reader": "smap_h5",
                    "storage_path": "F:/DATA/smap.h5",
                    "variable": {"short_name": "soil_moisture"},
                    "is_spatial_reference": True,
                },
                {
                    "short_name": "ismn",
                    "reader": "ismn_header",
                    "storage_path": "F:/DATA/ismn.csv",
                    "variable": {"short_name": "soil_moisture"},
                },
            ],
            "interval_from": "2017-01-01T00:00:00",
            "interval_to": "2021-12-31T23:59:59",
            "metrics": ["pearson_r"],
            "min_lat": 33.0,
            "min_lon": 110.0,
            "max_lat": 38.0,
            "max_lon": 115.0,
            "tcol": True,
            "bootstrap_tcol_cis": True,
            "temporal_matching": 12.0,
            "output_root": "F:/DATA/runs",
            "run_id": "smap_v1",
        }
    }
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        cfg = parse_config(raw)
    assert isinstance(cfg, ConfigDict)
    assert cfg.reference.short_name == "smap"
    assert cfg.comparisons[0].short_name == "ismn"
    assert cfg.comparisons[0].window_hours == 12.0
    assert cfg.metrics.tcol is True
    assert cfg.metrics.bootstrap is not None
    assert cfg.metrics.bootstrap.n_resamples == 1000
    assert cfg.time_range == (date(2017, 1, 1), date(2021, 12, 31))
    assert cfg.bbox is not None and cfg.bbox.south == 33.0
    assert cfg.output.name == "smap_v1.zarr"
