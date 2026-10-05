"""The shipped SMAP presets match the rev-U decisions.

Implements `SPEC-convert.md` rev U #15, #17 and #18, and the
acceptance criteria of `tasks/todo.md` Task 130.

**These are config assertions, so they are cheap and total.** Every SMAP
preset is checked, not a hand-picked few. The failure this guards
against is not a wrong number in one file — it is a preset that quietly
retains a pre-rev-U array, which produces a store that looks fine and is
missing a variable, or one gated on a flag set nobody can reproduce.

**The grid numbers are measured, not remembered.** `3856 x 1624` comes
from the granule's own `Metadata/GridSpatialRepresentation` attributes:
`Row/dimensionSize = 1624`, `Column/dimensionSize = 3856`. The previous
`n_cols: 1624, n_rows: 2436` had both the wrong dimensions and the wrong
order, and `2436` is not the row count of any SMAP product — it has
been carried since the `geo_raster_file` docstring.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

SMAP_PRESETS = sorted(
    [
        *(ROOT / "presets" / "convert" / "smap").glob("*.json"),
        ROOT / "presets" / "convert" / "smap_2017.json",
        ROOT / "presets" / "convert" / "smap_2017q3.json",
        *(ROOT / "presets" / "slices").glob("smap_*.json"),
    ]
)

#: The four arrays #15 and #18 call for, and nothing else.
EXPECTED_EXTRAS = {"sm_am", "sm_pm", "surface_flag_am", "surface_flag_pm"}


def _ids(preset: Path) -> str:
    return preset.relative_to(ROOT).as_posix()


def test_smap_presets_exist() -> None:
    """A glob that matches nothing passes every test below vacuously."""
    assert len(SMAP_PRESETS) == 11, (
        f"expected 11 SMAP presets, found {len(SMAP_PRESETS)}: "
        f"{[_ids(p) for p in SMAP_PRESETS]}"
    )


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_preset_is_valid_json(preset: Path) -> None:
    json.loads(preset.read_text(encoding="utf-8"))


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_no_retrieval_qual_flag_path_in_the_preset(preset: Path) -> None:
    """#18 removes the array — not by emptying it.

    Checked against the **paths**, not the bare word. The preset's
    `_doc` deliberately names `retrieval_qual_flag` to record that it
    was dropped and why; a test that forbade the word would have forced
    that record to be deleted, which is the opposite of what the task
    asks for. A `"qual": {}` left behind would still be a request for a
    variable the store no longer defines.
    """
    extras = json.loads(preset.read_text(encoding="utf-8"))["dataset"]["reader_options"][
        "extras"
    ]
    offending = {
        name: spec
        for name, spec in extras.items()
        if isinstance(spec, dict) and "retrieval_qual_flag" in str(spec.get("path", ""))
    }
    assert not offending, f"{_ids(preset)} still requests {sorted(offending)}"
    assert "qual" not in extras, (
        f"{_ids(preset)} still has a 'qual' entry; an emptied one is still a "
        "request for an array the store no longer defines"
    )


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_grid_is_3856_by_1624(preset: Path) -> None:
    grid = json.loads(preset.read_text(encoding="utf-8"))["dataset"]["reader_options"]["grid"]
    assert grid["n_cols"] == 3856, f"{_ids(preset)}: n_cols is {grid['n_cols']}"
    assert grid["n_rows"] == 1624, f"{_ids(preset)}: n_rows is {grid['n_rows']}"


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_preset_requests_the_four_rev_u_arrays_and_no_others(
    preset: Path,
) -> None:
    extras = json.loads(preset.read_text(encoding="utf-8"))["dataset"]["reader_options"][
        "extras"
    ]
    assert set(extras) == EXPECTED_EXTRAS, (
        f"{_ids(preset)} requests {sorted(extras)}, expected {sorted(EXPECTED_EXTRAS)}"
    )


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_moisture_pair_declares_measurement_and_the_flags_do_not(
    preset: Path,
) -> None:
    """`kind` is load-bearing, and its default is the dangerous one.

    A moisture left as the default `"flag"` silently loses `valid_range`,
    so out-of-range values survive into a QA store; a flag declared
    `"measurement"` loses its bits to it. Either is a wrong store that
    still opens.
    """
    extras = json.loads(preset.read_text(encoding="utf-8"))["dataset"]["reader_options"][
        "extras"
    ]
    for name in ("sm_am", "sm_pm"):
        assert extras[name].get("kind") == "measurement", (
            f"{_ids(preset)}: {name} must declare kind=measurement to keep valid_range"
        )
    for name in ("surface_flag_am", "surface_flag_pm"):
        assert "kind" not in extras[name], (
            f"{_ids(preset)}: {name} must not declare kind; a flag declared as a "
            "measurement has its bits NaNed by valid_range"
        )


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_pm_flag_path_is_the_irregular_one(preset: Path) -> None:
    """The reason there is no `passes` group shorthand (Task 126).

    SMAP's PM group holds a dataset literally named `surface_flag_pm`
    while its AM counterpart is `surface_flag`. A group template would
    have resolved the PM flag to a path that does not exist — and a
    missing path is a warning and an absent array, not an error.
    """
    extras = json.loads(preset.read_text(encoding="utf-8"))["dataset"]["reader_options"][
        "extras"
    ]
    assert extras["surface_flag_am"]["path"].endswith("_AM/surface_flag")
    assert extras["surface_flag_pm"]["path"].endswith("_PM/surface_flag_pm")


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_no_polar_group_is_requested(preset: Path) -> None:
    """Polar is out of scope, and its disagreement with the global passes is
    large (98.7 % spatially). Requesting it would change the store's meaning."""
    assert "Polar" not in preset.read_text(encoding="utf-8")


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_preset_records_the_comparability_break(preset: Path) -> None:
    """A store gated on `FIL_BITMASK bits=1` used a different pixel set.

    Both the retained variables and the retained pixels differ, so a
    result computed across that boundary mixes two populations. The
    record has to be in the preset, where whoever runs it will see it.
    """
    doc = json.loads(preset.read_text(encoding="utf-8")).get("_doc", "")
    assert "FIL_BITMASK" in doc, f"{_ids(preset)} does not record the FIL_BITMASK break"
    assert "not comparable" in doc.lower(), (
        f"{_ids(preset)} does not say the results are not comparable"
    )
    assert "2436" in doc, (
        f"{_ids(preset)} does not record what the grid correction was, so the "
        "change cannot be audited later"
    )


@pytest.mark.parametrize("preset", SMAP_PRESETS, ids=_ids)
def test_the_preset_declares_no_filter_pipeline(preset: Path) -> None:
    """Task 127 turned `dataset.filters` into a hard error.

    This is a guard on the presets, not on `parse_config`: a preset
    carrying the key would now fail at load time, and the failure would
    point at the preset rather than at the rule.
    """
    blob = json.loads(preset.read_text(encoding="utf-8"))
    assert "filters" not in blob.get("dataset", {})


def test_the_convert_presets_agree_with_each_other() -> None:
    """Five year-presets must not drift apart one line at a time.

    They are copies differing only in short name, dates and output; if
    one gains an array the others do not, the stores it produces are not
    comparable and nothing would say so.
    """

    def skeleton(path: Path) -> str:
        blob = json.loads(path.read_text(encoding="utf-8"))
        dataset = blob["dataset"]
        for volatile in ("short_name",):
            dataset.pop(volatile)
        blob.pop("time_range", None)
        blob.pop("output", None)
        blob.pop("_doc", None)
        return json.dumps(blob, sort_keys=True)

    year_presets = sorted((ROOT / "presets" / "convert" / "smap").glob("*.json"))
    assert len(year_presets) == 5
    reference = skeleton(year_presets[0])
    for p in year_presets[1:]:
        assert skeleton(p) == reference, (
            f"{_ids(p)} has drifted from {year_presets[0].name}"
        )


# --- against the real product -------------------------------------------------


REAL_GRANULE = Path(
    "F:/DATA/smap/2017.01.01/SMAP_L3_SM_P_E_20170101_R19240_001.h5"
)

#: Every dataset name in the PM group carries the `_pm` suffix. Measured:
#: the group holds `soil_moisture_pm`, `surface_flag_pm`,
#: `EASE_row_index_pm`, `latitude_pm` and **no** unsuffixed `soil_moisture`.
PM_GROUP = "Soil_Moisture_Retrieval_Data_PM"


@pytest.mark.skipif(not REAL_GRANULE.exists(), reason="F: not mounted")
def test_every_preset_path_resolves_in_a_real_granule() -> None:
    """The check that catches a wrong path, which nothing else can.

    `hdf5_smap` treats a missing member as a **warning plus an absent
    array**, so a wrong path does not fail the convert — it produces a
    store that is quietly missing a variable. The `sm_pm` path shipped
    wrong for exactly this reason: the example at
    `SPEC-convert.md:215-217` says `.../PM/soil_moisture`, and the real
    group only has `soil_moisture_pm`.
    """
    h5py = pytest.importorskip("h5py")
    with h5py.File(REAL_GRANULE, "r") as f:
        groups = {"/".join(p.split("/")[:2]) for p in _all_paths(f)}
        members = set(_all_paths(f))

    for preset in SMAP_PRESETS:
        extras = json.loads(preset.read_text(encoding="utf-8"))["dataset"][
            "reader_options"
        ]["extras"]
        for name, spec in extras.items():
            path = spec["path"]
            assert path in members, (
                f"{_ids(preset)}: {name} -> {path} does not exist in the real "
                f"granule (top-level groups are {sorted(groups)})"
            )


def _all_paths(f) -> list[str]:
    """Every ``group/dataset`` path in the file, both passes."""
    out = []
    for group in f:
        if group == "Metadata":
            continue
        for member in f[group]:
            out.append(f"{group}/{member}")
    return out


@pytest.mark.skipif(not REAL_GRANULE.exists(), reason="F: not mounted")
def test_the_pm_group_has_no_unsuffixed_soil_moisture() -> None:
    """Why `sm_pm`'s path has a `_pm` in it.

    Written because the natural spelling — copy the AM path and swap the
    group name — is wrong, and looks right. If a future product release
    adds an unsuffixed member, this test tells us the assumption changed
    rather than the preset silently becoming right or wrong.
    """
    h5py = pytest.importorskip("h5py")
    with h5py.File(REAL_GRANULE, "r") as f:
        pm = set(f[PM_GROUP])
        am = set(f["Soil_Moisture_Retrieval_Data_AM"])
    assert "soil_moisture_pm" in pm
    assert "soil_moisture" not in pm, (
        "the PM group now has an unsuffixed member; the _pm-suffixed paths in "
        "the presets need revisiting"
    )
    assert "surface_flag_pm" in pm and "surface_flag" not in pm
    assert "soil_moisture" in am and "soil_moisture_pm" not in am
