"""`AlignedPair` may name a different array in each input (SPEC-align.md §
Resolved Decisions 3).

`align` used to read `reference_zarr[variable]` and
`comparison_zarr[variable]` with one name, so the two sides had to call
the array the same thing. Rev-U `convert` output breaks that: SMAP's
pass-split arrays are `sm_am` / `sm_pm` (SPEC-convert.md rev U #15)
while NSMC and FY-3 call theirs `sm`.

These tests pin the resolution rules, including the two failure modes
that matter more than the happy path — that the *legacy* field still
governs when the new ones are unset, and that the freshness check does
not silently skip when a name is absent.
"""

from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster.align.core import AlignedPair, reference_driven
from next_qa4raster.align.writer import write_aligned_pair


def _store(path: Path, names: dict[str, np.ndarray], n: int) -> Path:
    g = zarr.open_group(path, mode="w")
    g.create_array("time", data=np.arange(len(next(iter(names.values()))), dtype="int64"))
    g.create_array("lat", data=np.linspace(-10, 10, n))
    g.create_array("lon", data=np.linspace(0, 360, n))
    g.create_array("gpi", data=np.arange(n, dtype="int64"))
    for name, values in names.items():
        g.create_array(name, data=values)
    g.store.close()
    return path


def test_variable_names_falls_back_to_legacy_field():
    """Neither new field set -> both sides use `variable`, as before."""
    pair = AlignedPair(
        reference=Path("r"), comparison=Path("c"), output=Path("o"), variable="sm"
    )
    assert pair.variable_names() == ("sm", "sm")


def test_variable_names_each_side_resolves_independently():
    """Only the comparison named: the reference still falls back."""
    pair = AlignedPair(
        reference=Path("r"),
        comparison=Path("c"),
        output=Path("o"),
        variable="sm",
        comparison_variable="sm_am",
    )
    assert pair.variable_names() == ("sm", "sm_am")


def test_variable_names_both_overrides_win():
    pair = AlignedPair(
        reference=Path("r"),
        comparison=Path("c"),
        output=Path("o"),
        variable="sm",
        reference_variable="ref_sm",
        comparison_variable="sm_pm",
    )
    assert pair.variable_names() == ("ref_sm", "sm_pm")


def test_default_keeps_legacy_behaviour():
    """The default `soil_moisture` must still resolve on both sides."""
    pair = AlignedPair(reference=Path("r"), comparison=Path("c"), output=Path("o"))
    assert pair.variable_names() == ("soil_moisture", "soil_moisture")


def test_aligns_when_the_two_sides_name_arrays_differently(tmp_path):
    """The case rev-U output actually needs: `sm` vs `sm_am`."""
    n, t = 6, 4
    ref = _store(tmp_path / "ref.zarr", {"sm": np.full((t, n), 0.30)}, n)
    cmp_ = _store(tmp_path / "cmp.zarr", {"sm_am": np.full((t, n), 0.42)}, n)
    out = tmp_path / "aligned.zarr"

    write_aligned_pair(
        reference_zarr=zarr.open_group(ref, mode="r"),
        comparison_zarr=zarr.open_group(cmp_, mode="r"),
        output=out,
        reference_variable="sm",
        comparison_variable="sm_am",
        window_hours=0.0,
    )
    root = zarr.open_group(out, mode="r")
    try:
        assert np.allclose(np.asarray(root["reference"][:]), 0.30)
        assert np.allclose(np.asarray(root["comparison"][:]), 0.42)
    finally:
        root.store.close()


def test_absent_name_raises_keyerror_naming_the_variable(tmp_path):
    """A wrong name must fail loudly, not align against the wrong array."""
    n, t = 6, 4
    ref = _store(tmp_path / "ref.zarr", {"sm": np.full((t, n), 0.30)}, n)
    cmp_ = _store(tmp_path / "cmp.zarr", {"sm_am": np.full((t, n), 0.42)}, n)

    with pytest.raises(KeyError, match="sm_pm"):
        write_aligned_pair(
            reference_zarr=zarr.open_group(ref, mode="r"),
            comparison_zarr=zarr.open_group(cmp_, mode="r"),
            output=tmp_path / "aligned.zarr",
            reference_variable="sm",
            comparison_variable="sm_pm",
            window_hours=0.0,
        )


def test_sidecar_records_both_names(tmp_path):
    """A result must be able to say which array each side came from."""
    n, t = 6, 4
    ref = _store(tmp_path / "ref.zarr", {"sm": np.full((t, n), 0.30)}, n)
    cmp_ = _store(tmp_path / "cmp.zarr", {"sm_am": np.full((t, n), 0.42)}, n)
    out = tmp_path / "aligned.zarr"

    write_aligned_pair(
        reference_zarr=zarr.open_group(ref, mode="r"),
        comparison_zarr=zarr.open_group(cmp_, mode="r"),
        output=out,
        reference_variable="sm",
        comparison_variable="sm_am",
        window_hours=0.0,
    )
    import json

    doc = json.loads((out / ".q4r" / "alignment.json").read_text(encoding="utf-8"))
    assert doc["reference_variable"] == "sm"
    assert doc["comparison_variable"] == "sm_am"
    # The legacy key still carries the comparison's name, so a consumer
    # that only ever read `variable` keeps seeing what it saw before.
    assert doc["variable"] == "sm_am"


def test_reference_driven_passes_both_names_through(tmp_path):
    """The pipeline-facing entry point, not just the writer."""
    n, t = 6, 4
    ref = _store(tmp_path / "ref.zarr", {"sm": np.full((t, n), 0.30)}, n)
    cmp_ = _store(tmp_path / "cmp.zarr", {"sm_am": np.full((t, n), 0.42)}, n)
    out = tmp_path / "aligned.zarr"

    written = reference_driven(
        [
            AlignedPair(
                reference=ref,
                comparison=cmp_,
                output=out,
                reference_variable="sm",
                comparison_variable="sm_am",
                window_hours=0.0,
            )
        ],
        overwrite=True,
    )
    assert len(written) == 1
    root = zarr.open_group(out, mode="r")
    try:
        assert np.allclose(np.asarray(root["comparison"][:]), 0.42)
    finally:
        root.store.close()


def test_flag_array_follows_the_comparison_name(tmp_path):
    """`<comparison_variable>_flag` is the convention, so it must track it."""
    n, t = 6, 4
    ref = _store(tmp_path / "ref.zarr", {"sm": np.full((t, n), 0.30)}, n)
    cmp_ = _store(
        tmp_path / "cmp.zarr",
        {
            "sm_am": np.full((t, n), 0.42),
            "sm_am_flag": np.full((t, n), 7, dtype=np.uint16),
        },
        n,
    )
    out = tmp_path / "aligned.zarr"

    write_aligned_pair(
        reference_zarr=zarr.open_group(ref, mode="r"),
        comparison_zarr=zarr.open_group(cmp_, mode="r"),
        output=out,
        reference_variable="sm",
        comparison_variable="sm_am",
        window_hours=0.0,
    )
    root = zarr.open_group(out, mode="r")
    try:
        assert np.all(np.asarray(root["comparison_flag"][:]) == 7)
    finally:
        root.store.close()
