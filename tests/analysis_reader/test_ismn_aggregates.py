"""Config and pipeline-pointer tests for ISMN aggregates.

**What moved, and what this file now is.** ADR-0050 moved the ISMN
aggregate *producer* — `.q4r/ismn_aggregates.json` — out of
`run_validation` and into `next_qa4raster_analysis.write_ismn_aggregates`,
because the pipeline was importing `ResultReader` to produce it and that
back-edge would have survived the extraction of the reader into its own
package.

The aggregate *methods* (`aggregate_by_station` / `_network` / `_pixel`)
and their tests moved with the reader. So this file keeps only what is
genuinely the pipeline's business:

- how `ismn_aggregate_by` is parsed and validated, and
- that `run_validation` still writes the `.q4r/inherits-from/` pointers
  the sidecar writer chains through.

It no longer asserts that `run_validation` writes the sidecar, because
`run_validation` no longer does.

**The seam is now unproven by any single test.** That a
*pipeline-produced* store has the shape `write_ismn_aggregates` expects
requires both packages in one process, which the extraction makes
impossible by construction. Filed against `run.json` recording its
comparison names — see `tasks/todo.md`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from next_qa4raster.config import ConfigDict, parse_config
from next_qa4raster.errors import ConfigError
from next_qa4raster.pipeline import run_validation


def _has_native() -> bool:
    """``True`` iff the compiled ``_native`` extension is importable."""
    try:
        import next_qa4raster._native  # noqa: F401

        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# config: ismn_aggregate_by
# ---------------------------------------------------------------------------


def _static_config(aggregate_by=None) -> dict:
    cfg = {
        "version": 1,
        "reference": {
            "short_name": "smap",
            "dataset_zarr": "F:/DATA/zarr/smap.zarr",
            "variable": "soil_moisture",
        },
        "comparisons": [
            {
                "short_name": "ismn_header",
                "dataset_zarr": "F:/DATA/zarr/ismn.zarr",
                "variable": "soil_moisture",
                "window_hours": 12.0,
            }
        ],
        "metrics": {"scope": "pairwise", "pairwise": ["pearson_r"]},
        "output": "F:/DATA/runs/out.zarr",
    }
    if aggregate_by is not None:
        cfg["ismn_aggregate_by"] = aggregate_by
    return cfg


def test_ismn_aggregate_by_defaults_to_station():
    """SPEC § ISMN re-bucketing config: default ``["station"]``."""
    assert parse_config(_static_config()).ismn_aggregate_by == ["station"]


@pytest.mark.parametrize(
    "value",
    [
        ["station"],
        ["network", "pixel"],
        ["station", "network", "pixel"],
    ],
)
def test_ismn_aggregate_by_accepts_documented_literals(value):
    assert parse_config(_static_config(value)).ismn_aggregate_by == value


def test_ismn_aggregate_by_rejects_empty_list():
    """An empty list would silently disable the sidecar; reject it."""
    with pytest.raises((ValidationError, ConfigError), match="ismn_aggregate_by"):
        parse_config(_static_config([]))


def test_ismn_aggregate_by_rejects_unknown_literal():
    with pytest.raises((ValidationError, ConfigError), match="ismn_aggregate_by"):
        parse_config(_static_config(["station", "not_a_kind"]))


def test_ismn_aggregate_by_rejects_duplicates():
    with pytest.raises((ValidationError, ConfigError), match="duplicate"):
        parse_config(_static_config(["station", "station"]))


def test_ismn_aggregate_by_is_part_of_config_dict_surface():
    """The field lives on ``ConfigDict`` (not a sub-model) per the
    SPEC's example JSON, which places it after ``metrics``."""
    cfg = ConfigDict(**{**_static_config(["pixel"]), "metrics": {"scope": "pairwise"}})
    assert cfg.ismn_aggregate_by == ["pixel"]


def test_config_dict_still_forbids_extra_fields():
    """``extra="forbid"`` survives the new field (ADR-0025)."""
    bad = {**_static_config(), "ismn_aggregateby": ["station"]}
    with pytest.raises((ValidationError, ConfigError)):
        parse_config(bad)


# ---------------------------------------------------------------------------
# run_validation: inherits-from pointers + .q4r/ismn_aggregates.json
# ---------------------------------------------------------------------------


def _pipeline_config(inputs: dict, output: Path, aggregate_by=None) -> dict:
    cfg = {
        "version": 1,
        "reference": {
            "short_name": "smap",
            "dataset_zarr": str(inputs["reference"]),
            "variable": "soil_moisture",
        },
        "comparisons": [
            {
                "short_name": "ismn_header",
                "dataset_zarr": str(inputs["comparison"]),
                "variable": "soil_moisture",
                "window_hours": 12.0,
            }
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "bias", "rmsd"],
            "tcol": False,
            "stability": False,
        },
        "output": str(output),
    }
    if aggregate_by is not None:
        cfg["ismn_aggregate_by"] = aggregate_by
    return cfg


@pytest.mark.skipif(not _has_native(), reason="_native extension not built")
def test_run_validation_writes_inherits_from_pointers(ismn_pipeline_inputs, tmp_path: Path):
    """ADR-0032 #1: ``run_validation`` writes
    ``.q4r/inherits-from/reference.txt`` and
    ``.q4r/inherits-from/comparison_<ci:02d>.txt`` into the result
    zarr, holding absolute resolved paths of the aligned zarrs."""
    output = tmp_path / "ismn_out.zarr"
    run_validation(_pipeline_config(ismn_pipeline_inputs, output), output)

    inherits = output / ".q4r" / "inherits-from"
    reference_pointer = (inherits / "reference.txt").read_text(encoding="utf-8").strip()
    comparison_pointer = (inherits / "comparison_00.txt").read_text(encoding="utf-8").strip()

    expected_aligned = output.parent / f"{output.stem}_aligned" / "smap_vs_ismn_header.zarr"
    assert Path(reference_pointer) == expected_aligned.resolve()
    assert Path(comparison_pointer) == expected_aligned.resolve()
    assert Path(reference_pointer).is_absolute()
    assert Path(comparison_pointer).is_absolute()
    # The aligned zarr carries align's own comparison pointer at hop 2.
    hop2 = (expected_aligned / ".q4r" / "inherits-from" / "comparison.txt").read_text().strip()
    assert Path(hop2) == Path(ismn_pipeline_inputs["comparison"]).resolve()
