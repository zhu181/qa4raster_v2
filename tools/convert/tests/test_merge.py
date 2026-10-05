"""Tests for the time-axis `merge` verb (SPEC-convert.md rev I #11, ADR-0043).

`merge` concatenates two or more per-dataset stores along the time axis
so an archive-spanning store can be built from memory-bounded slices.
The contract under test, in the order the module enforces it:

* the versioned config envelope (`{version, inputs, output,
  chunk_hint_pixels?}`), with `inputs` requiring two or more paths and
  `output` neither equal to nor nested inside an input;
* every precondition — one dataset, identical spatial axis, strictly
  disjoint individually-sorted time axes, identical variables and
  dtypes, one output form — raising a `ConvertError` rather than
  silently repairing;
* the merged store itself: sorted time axis, tile-by-tile copy whose
  peak allocation does not scale with the merged `T`, and chunk shapes
  recomputed from the merged `n_t` exactly as a direct convert would.

Task 75 is the library surface only; the CLI, sidecars and atomic
publish land in Task 76. Task 77 adds the adversarial one-shot
equivalence proof at the end of this file (`§ One-shot equivalence`),
which reuses the same real writers and compares two stores file by file.
`tests/test_merge_equivalence.py` carries the root-tree half of that
proof — an `align` + `validate` run over both stores.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.writer import write_dataset_zarr, write_sparse_dataset_zarr

# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

DAY_NS = 86_400_000_000_000
EPOCH_2020 = 1_577_836_800_000_000_000  # 2020-01-01T00:00:00Z


def _days(*offsets: int) -> np.ndarray:
    """Timestamps at the given day offsets from 2020-01-01, as int64 ns."""
    return EPOCH_2020 + np.asarray(offsets, dtype=np.int64) * DAY_NS


def _convert_config(path: Path, *, short_name: str, chunk_hint: int):
    """A minimal valid convert config, so the writer emits `source.json`."""
    return parse_config(
        {
            "dataset": {
                "short_name": short_name,
                "reader": "synthetic",
                "storage_path": "synthetic://ignore",
                "variable": {"short_name": "soil_moisture"},
                "bbox": [-90.0, -180.0, 90.0, 180.0],
            },
            "time_range": ["2020-01-01", "2020-12-31"],
            "chunk_hint_pixels": chunk_hint,
            "idempotency": "mtime",
            "output": str(path),
        }
    )


def _build_store(
    path: Path,
    *,
    times_ns: np.ndarray,
    n_p: int = 3,
    short_name: str = "demo",
    chunk_hint: int = 64,
    form: str = "sparse",
    var_dtype: np.dtype | type = np.float64,
    lat_offset: float = 0.0,
    extra_vars: tuple[str, ...] = (),
    with_flag: bool = False,
    with_source: bool = True,
    var_value: float = 1.5,
    var_values: np.ndarray | None = None,
    land_mask_tag: str = "test",
    ismn_rows: list[list] | None = None,
) -> Path:
    """Write a small convert-style store via the real writers.

    ``with_source=False`` builds a store with only the minimal sidecars
    (no `.q4r/source.json`), which is how the "missing dataset identity"
    precondition case is produced. ``land_mask_tag`` varies only the
    sidecar payload (never the arrays), for the carry-over
    disagreement case; ``ismn_rows`` writes `.q4r/ismn_stations.json`.

    ``var_values`` supplies explicit ``(T, N)`` values instead of a
    constant fill. The one-shot-equivalence tests slice one array across
    the halves, so a row landing in the wrong place shows up as a value
    difference rather than being masked by a constant.
    """
    t = int(times_ns.shape[0])
    lat = np.linspace(10.0, 20.0, n_p, dtype=np.float64) + lat_offset
    lon = np.linspace(110.0, 120.0, n_p, dtype=np.float64)
    gpi = np.arange(n_p, dtype=np.int64)
    land_pixel_ids = np.arange(1000, 1000 + n_p, dtype=np.int64)
    if var_values is None:
        values = {"soil_moisture": np.full((t, n_p), var_value, dtype=var_dtype)}
    else:
        supplied = np.asarray(var_values, dtype=var_dtype)
        assert supplied.shape == (t, n_p), (
            f"var_values shape {supplied.shape} does not match the store's (T, N)=({t}, {n_p})"
        )
        values = {"soil_moisture": supplied}
    for name in extra_vars:
        values[name] = np.zeros((t, n_p), dtype=np.float64)
    if with_flag:
        values["soil_moisture_flag"] = np.zeros((t, n_p), dtype=np.uint8)

    config = _convert_config(path, short_name=short_name, chunk_hint=chunk_hint)
    common = {
        "output_dir": path,
        "time_ns": times_ns,
        "lat": lat,
        "lon": lon,
        "gpi": gpi,
        "values": values,
        "chunk_hint_pixels": chunk_hint,
        "config": config if with_source else None,
    }
    if form == "sparse":
        write_sparse_dataset_zarr(
            **common,
            land_pixel_ids=land_pixel_ids,
            land_mask_payload={
                "version": 1,
                "target_grid": land_mask_tag,
                "n_full_pixels": 5000,
                "n_land_pixels": n_p,
                "land_pixel_ids": land_pixel_ids.tolist(),
            },
            ismn_stations=ismn_rows,
        )
    else:
        write_dataset_zarr(**common)
    return path


def _ismn_rows(n_p: int, tag: str) -> list[list]:
    """Opaque per-N rows of the right width, marked so they can be told apart."""
    from next_qa4raster_convert.writer import ISMN_STATIONS_COLUMNS

    return [[tag] + [i] * (len(ISMN_STATIONS_COLUMNS) - 1) for i in range(n_p)]


def _merge_config_for(tmp_path: Path, inputs, **overrides):
    from next_qa4raster_convert.merge import parse_merge_config

    blob = {
        "version": 1,
        "inputs": [str(p) for p in inputs],
        "output": str(tmp_path / "merged.zarr"),
    }
    blob.update(overrides)
    return parse_merge_config(blob)


# ---------------------------------------------------------------------------
# Config envelope (SPEC-convert.md rev I #11 § Surface)
# ---------------------------------------------------------------------------


def _merge_blob(tmp_path: Path, **overrides) -> dict:
    blob = {
        "version": 1,
        "inputs": [str(tmp_path / "a.zarr"), str(tmp_path / "b.zarr")],
        "output": str(tmp_path / "merged.zarr"),
    }
    blob.update(overrides)
    return blob


def _write_json(tmp_path: Path, blob: dict, name: str = "merge.json") -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(blob), encoding="utf-8")
    return p


def test_merge_config_parses_minimal_envelope(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    cfg = parse_merge_config(_merge_blob(tmp_path))
    assert cfg.version == 1
    assert [Path(p) for p in cfg.inputs] == [tmp_path / "a.zarr", tmp_path / "b.zarr"]
    assert cfg.output == tmp_path / "merged.zarr"
    assert cfg.chunk_hint_pixels is None


def test_merge_config_parses_optional_chunk_hint(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    cfg = parse_merge_config(_merge_blob(tmp_path, chunk_hint_pixels=64))
    assert cfg.chunk_hint_pixels == 64


def test_merge_config_loads_from_file(tmp_path):
    from next_qa4raster_convert.merge import load_merge_config

    cfg = load_merge_config(_write_json(tmp_path, _merge_blob(tmp_path)))
    assert cfg.output == tmp_path / "merged.zarr"


def test_merge_config_missing_file_raises(tmp_path):
    from next_qa4raster_convert.merge import load_merge_config

    with pytest.raises(ConvertError):
        load_merge_config(tmp_path / "nope.json")


def test_merge_config_bad_json_raises(tmp_path):
    from next_qa4raster_convert.merge import load_merge_config

    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConvertError):
        load_merge_config(p)


def test_merge_config_requires_version(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    blob = _merge_blob(tmp_path)
    del blob["version"]
    with pytest.raises(ConvertError):
        parse_merge_config(blob)


def test_merge_config_rejects_unknown_version(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, version=2))


def test_merge_config_rejects_a_non_integer_version(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    for bad in (1.0, "1", True):
        with pytest.raises(ConvertError):
            parse_merge_config(_merge_blob(tmp_path, version=bad))


def test_merge_config_requires_two_or_more_inputs(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, inputs=[str(tmp_path / "only.zarr")]))
    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, inputs=[]))


def test_merge_config_rejects_non_list_inputs(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, inputs="a.zarr,b.zarr"))


def test_merge_config_requires_output(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, output=""))


def test_merge_config_rejects_non_positive_chunk_hint(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    for bad in (0, -3):
        with pytest.raises(ConvertError):
            parse_merge_config(_merge_blob(tmp_path, chunk_hint_pixels=bad))


def test_merge_config_rejects_output_equal_to_input(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    same = str(tmp_path / "a.zarr")
    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, output=same))


def test_merge_config_rejects_output_nested_inside_input(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    nested = str(tmp_path / "a.zarr" / "inner.zarr")
    with pytest.raises(ConvertError):
        parse_merge_config(_merge_blob(tmp_path, output=nested))


def test_merge_config_preserves_input_order(tmp_path):
    from next_qa4raster_convert.merge import parse_merge_config

    cfg = parse_merge_config(
        _merge_blob(tmp_path, inputs=[str(tmp_path / "z.zarr"), str(tmp_path / "a.zarr")])
    )
    assert [Path(p).name for p in cfg.inputs] == ["z.zarr", "a.zarr"]


# ---------------------------------------------------------------------------
# Preconditions / resolution (SPEC-convert.md rev I #11 § Contract)
# ---------------------------------------------------------------------------


def test_resolve_reports_the_sorted_merged_time_axis(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4))
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b]))

    np.testing.assert_array_equal(plan.time_ns, _days(0, 1, 2, 3, 4))
    assert plan.n_pixels == 3
    assert plan.form == "sparse"
    assert plan.data_names == ("soil_moisture",)
    assert plan.var_chunks == (5, 3)


def test_resolve_is_invariant_to_input_order(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4))
    forward = resolve_merge(_merge_config_for(tmp_path, [a, b]))
    reverse = resolve_merge(_merge_config_for(tmp_path, [b, a]))

    np.testing.assert_array_equal(forward.time_ns, reverse.time_ns)
    np.testing.assert_array_equal(forward.owner, reverse.owner)
    np.testing.assert_array_equal(forward.local, reverse.local)
    assert forward.time_windows == reverse.time_windows


def test_resolve_maps_interleaved_time_axes_back_to_their_inputs(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 2, 4))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(1, 3, 5))
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b]))

    np.testing.assert_array_equal(plan.time_ns, _days(0, 1, 2, 3, 4, 5))
    # Canonical input order is by first timestamp, so `a` is owner 0.
    np.testing.assert_array_equal(plan.owner, [0, 1, 0, 1, 0, 1])
    np.testing.assert_array_equal(plan.local, [0, 0, 1, 1, 2, 2])


def test_resolve_recomputes_var_chunks_from_the_merged_t(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(*range(100)))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(*range(100, 220)))
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b]))

    # min(merged T, 365) x min(N, chunk_hint) — what a direct convert of
    # the same window would choose.
    assert plan.var_chunks == (220, 3)


def test_resolve_defaults_chunk_hint_from_the_inputs(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), chunk_hint=64)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), chunk_hint=64)
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b]))

    assert plan.chunk_hint_pixels == 64
    assert plan.var_chunks == (4, 3)


def test_resolve_rejects_disagreeing_chunk_hints_without_an_override(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), chunk_hint=64)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), chunk_hint=128)
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))
    # An explicit value resolves the disagreement without guessing.
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b], chunk_hint_pixels=32))
    assert plan.chunk_hint_pixels == 32


def test_resolve_rejects_a_missing_input_store(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    missing = tmp_path / "b.zarr"
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, missing]))


def test_resolve_rejects_a_store_that_is_not_a_convert_output(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    empty = tmp_path / "b.zarr"
    empty.mkdir()
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, empty]))


def test_resolve_rejects_a_store_without_dataset_identity(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), with_source=False)
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_two_datasets_in_one_merge(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), short_name="alpha")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), short_name="beta")
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


@pytest.mark.parametrize("axis", ["lat", "lon", "gpi", "land_pixel_id"])
def test_resolve_rejects_a_differing_spatial_axis(tmp_path, axis):
    """Every spatial array is checked, not just ``lat`` (ADR-0043).

    The perturbation is a *reversal*, so the two stores hold the same
    set of values in a different order — element-wise equality is the
    contract, and a permutation must not pass.
    """
    import zarr

    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    group = zarr.open_group(b, mode="a")
    group[axis][:] = np.asarray(group[axis][:])[::-1]

    with pytest.raises(ConvertError, match="spatial"):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_overlapping_time_axes(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_an_input_whose_time_axis_is_not_increasing(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 2, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4))
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_an_input_with_a_repeated_timestamp(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_differing_variable_sets(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), with_flag=True)
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_differing_dtypes(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    # NOTE: this case used to be `float64` vs `float32`, and stopped
    # exercising anything once SPEC-convert.md rev U #13 landed. The
    # writer now normalises every *floating* data array to float32, so
    # two stores built through `write_dataset_zarr` can no longer
    # disagree on a float width — `resolve_merge` no longer raises, and
    # asserting that it did would have been asserting a dead path.
    #
    # The mismatch is now expressed as `int16` vs `float32`. Integers are
    # deliberately NOT normalised (a bitfield or an integer layer must
    # keep its source width — see `normalise_data_dtype`), so this pair
    # still survives to the writer and still reaches the dtype check. The
    # test keeps testing what it means to test: merge refuses to combine
    # stores whose data arrays disagree.
    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), var_dtype=np.int16)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), var_dtype=np.float32)
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_rejects_mixing_dense_and_sparse_forms(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), form="sparse")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), form="dense")
    with pytest.raises(ConvertError):
        resolve_merge(_merge_config_for(tmp_path, [a, b]))


def test_resolve_accepts_a_dense_merge(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), form="dense")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), form="dense")
    plan = resolve_merge(_merge_config_for(tmp_path, [a, b]))

    assert plan.form == "dense"
    np.testing.assert_array_equal(plan.time_ns, _days(0, 1, 2, 3))


# ---------------------------------------------------------------------------
# The merged store (SPEC-convert.md rev I #11 § "A copy, not a recompute")
# ---------------------------------------------------------------------------


def _open(path: Path):
    import warnings

    import zarr

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return zarr.open_group(path, mode="r")


def test_merge_writes_values_in_the_sorted_time_order(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2), var_value=1.5)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4), var_value=2.5)
    result = merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert result.n_timesteps == 5
    assert result.n_pixels == 3
    assert result.form == "sparse"

    g = _open(tmp_path / "merged.zarr")
    np.testing.assert_array_equal(np.asarray(g["time"][:]), _days(0, 1, 2, 3, 4))
    values = np.asarray(g["soil_moisture"][:])
    np.testing.assert_array_equal(values[:3], np.full((3, 3), 1.5))
    np.testing.assert_array_equal(values[3:], np.full((2, 3), 2.5))
    # Coordinates are carried over untouched, not rebuilt.
    np.testing.assert_array_equal(
        np.asarray(g["land_pixel_id"][:]), np.arange(1000, 1003, dtype=np.int64)
    )


def test_merge_copies_flags_and_extra_variables(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(
        tmp_path / "a.zarr",
        times_ns=_days(0, 1),
        extra_vars=("quality",),
        with_flag=True,
    )
    b = _build_store(
        tmp_path / "b.zarr",
        times_ns=_days(2, 3),
        extra_vars=("quality",),
        with_flag=True,
    )
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    g = _open(tmp_path / "merged.zarr")
    assert set(g.array_keys()) == {
        "time",
        "lat",
        "lon",
        "gpi",
        "land_pixel_id",
        "soil_moisture",
        "quality",
        "soil_moisture_flag",
    }
    assert g["soil_moisture_flag"].dtype == np.uint8
    assert g["soil_moisture_flag"].shape == (4, 3)


def test_merge_places_interleaved_slices_in_the_sorted_rows(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 2, 4), var_value=1.5)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(1, 3, 5), var_value=2.5)
    # Listed out of order as well: the axis must come out sorted either way.
    merge_stores(_merge_config_for(tmp_path, [b, a]))

    g = _open(tmp_path / "merged.zarr")
    np.testing.assert_array_equal(np.asarray(g["time"][:]), _days(0, 1, 2, 3, 4, 5))
    values = np.asarray(g["soil_moisture"][:, 0])
    np.testing.assert_array_equal(values, np.array([1.5, 2.5, 1.5, 2.5, 1.5, 2.5]))


def test_merge_is_identical_whatever_the_input_order(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2), var_value=1.5)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4), var_value=2.5)
    merge_stores(_merge_config_for(tmp_path, [a, b], output=str(tmp_path / "forward.zarr")))
    merge_stores(_merge_config_for(tmp_path, [b, a], output=str(tmp_path / "reverse.zarr")))

    forward = _open(tmp_path / "forward.zarr")
    reverse = _open(tmp_path / "reverse.zarr")
    for name in forward.array_keys():
        np.testing.assert_array_equal(
            np.asarray(forward[name][:]), np.asarray(reverse[name][:]), err_msg=name
        )


def test_merge_writes_dense_form_for_dense_inputs(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), form="dense")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), form="dense")
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    g = _open(tmp_path / "merged.zarr")
    assert "land_pixel_id" not in g.array_keys()
    assert g["soil_moisture"].shape == (4, 3)


def test_merge_recomputes_chunks_and_metadata_like_a_direct_convert(tmp_path):
    """A merged store must be indistinguishable from a one-shot convert.

    Shape, dtype, chunk shape, per-array metadata (units included) and
    the root group attrs all have to match what
    ``write_sparse_dataset_zarr`` would have written for the same window
    — that is what lets every downstream stage treat a merged store as
    if it had been produced in one pass (rev I #11).
    """
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(*range(100)), chunk_hint=64)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(*range(100, 220)), chunk_hint=64)
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    n_p = 3
    land_pixel_ids = np.arange(1000, 1000 + n_p, dtype=np.int64)
    write_sparse_dataset_zarr(
        output_dir=tmp_path / "one_shot.zarr",
        time_ns=_days(*range(220)),
        lat=np.linspace(10.0, 20.0, n_p, dtype=np.float64),
        lon=np.linspace(110.0, 120.0, n_p, dtype=np.float64),
        gpi=np.arange(n_p, dtype=np.int64),
        land_pixel_ids=land_pixel_ids,
        values={"soil_moisture": np.zeros((220, n_p), dtype=np.float64)},
        chunk_hint_pixels=64,
        land_mask_payload={
            "version": 1,
            "target_grid": "test",
            "n_full_pixels": 5000,
            "n_land_pixels": n_p,
            "land_pixel_ids": land_pixel_ids.tolist(),
        },
    )

    merged = _open(tmp_path / "merged.zarr")
    one_shot = _open(tmp_path / "one_shot.zarr")
    assert set(merged.array_keys()) == set(one_shot.array_keys())
    for name in one_shot.array_keys():
        assert merged[name].chunks == one_shot[name].chunks, name
        assert merged[name].metadata.to_dict() == one_shot[name].metadata.to_dict(), name
    assert dict(merged.attrs) == dict(one_shot.attrs)


def test_merge_result_reports_the_input_windows(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4))
    result = merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert result.output == tmp_path / "merged.zarr"
    assert result.time_windows == (
        (int(_days(0)[0]), int(_days(2)[0])),
        (int(_days(3)[0]), int(_days(4)[0])),
    )
    assert result.data_names == ("soil_moisture",)
    assert result.var_chunks == (5, 3)


def test_merge_peak_allocation_does_not_scale_with_the_merged_t(tmp_path):
    """The data copy is tile-by-tile, so it is independent of merged `T`.

    A naive implementation materialises the whole merged `(T, N)` array
    before writing it; this one streams one
    `(min(T, 365), chunk_hint_pixels)` tile at a time. Measured with
    `tracemalloc`, which tracks numpy's data buffers.

    What remains O(T) is the merged time axis and the gather maps the
    plan has to hold — one `int64` per row each, the same order of
    magnitude as the merged `time` array itself. The assertion therefore
    bounds the *growth* by that unavoidable floor rather than by zero.

    Negative control (checked by hand, not asserted): replacing
    `_copy_tiles` with a version that materialises each full merged
    `(T, N)` array peaks at 16.0 MB for this fixture, so the first
    assertion fails loudly rather than passing on a technicality.
    """
    import tracemalloc

    from next_qa4raster_convert.merge import merge_stores

    n_p = 64
    small_rows = 1_000
    large_rows = 16_000

    def build(tag: str, days: int, offset: int) -> Path:
        return _build_store(
            tmp_path / f"{tag}.zarr",
            times_ns=_days(*range(offset, offset + days)),
            n_p=n_p,
            chunk_hint=64,
        )

    def peak_of(tag: str, first: Path, second: Path) -> int:
        cfg = _merge_config_for(
            tmp_path, [first, second], output=str(tmp_path / f"{tag}_merged.zarr")
        )
        tracemalloc.start()
        try:
            merge_stores(cfg)
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    small = peak_of("small", build("s1", 500, 0), build("s2", 500, 500))
    large = peak_of("large", build("l1", 8_000, 0), build("l2", 8_000, 8_000))

    # The merged (T, N) f64 array is 8 MiB for the large case; a naive
    # copy would allocate at least that, plus the input arrays.
    full_large_bytes = large_rows * n_p * 8
    # The plan's O(T) arrays: sizeable, but per row rather than per cell.
    axis_growth = (large_rows - small_rows) * 8 * 8
    assert large < full_large_bytes // 2, (small, large, full_large_bytes)
    assert large - small < axis_growth + (1 << 20), (small, large, axis_growth)


# ---------------------------------------------------------------------------
# Sidecars and the overwrite guard (SPEC-convert.md rev I #11 § Sidecars)
# ---------------------------------------------------------------------------


def test_merge_recomputes_chunk_hint_from_the_merged_shape(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), chunk_hint=64)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), chunk_hint=64)
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    hint = json.loads((tmp_path / "merged.zarr" / ".q4r" / "chunk_hint.json").read_text())
    assert hint["pixels_per_chunk"] == 64
    assert "T=4" in hint["rationale"]

    # Byte-identical to what a direct convert of the merged window writes:
    # same compute_chunk_hint call, same serialisation.
    n_p = 3
    write_sparse_dataset_zarr(
        output_dir=tmp_path / "one_shot.zarr",
        time_ns=_days(0, 1, 2, 3),
        lat=np.linspace(10.0, 20.0, n_p, dtype=np.float64),
        lon=np.linspace(110.0, 120.0, n_p, dtype=np.float64),
        gpi=np.arange(n_p, dtype=np.int64),
        land_pixel_ids=np.arange(1000, 1000 + n_p, dtype=np.int64),
        values={"soil_moisture": np.zeros((4, n_p), dtype=np.float64)},
        chunk_hint_pixels=64,
        land_mask_payload={
            "version": 1,
            "target_grid": "test",
            "n_full_pixels": 5000,
            "n_land_pixels": n_p,
            "land_pixel_ids": np.arange(1000, 1000 + n_p, dtype=np.int64).tolist(),
        },
    )
    assert (tmp_path / "merged.zarr" / ".q4r" / "chunk_hint.json").read_bytes() == (
        tmp_path / "one_shot.zarr" / ".q4r" / "chunk_hint.json"
    ).read_bytes()


def test_merge_source_json_records_inputs_and_windows(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2), with_flag=True)
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4), with_flag=True)
    # Listed in reverse: the provenance must come out canonical, not as given.
    merge_stores(_merge_config_for(tmp_path, [b, a]))

    src = json.loads((tmp_path / "merged.zarr" / ".q4r" / "source.json").read_text())
    assert src["merged"] is True
    assert src["short_name"] == "demo"
    assert src["form"] == "sparse"
    assert src["variables"] == ["soil_moisture", "soil_moisture_flag"]
    assert src["n_pixels"] == 3
    assert src["n_timesteps"] == 5
    assert src["chunk_hint_pixels"] == 64
    assert src["time_range"][0].startswith("2020-01-01T00:00:00")
    assert src["time_range"][1].startswith("2020-01-05T00:00:00")
    assert [Path(i["path"]).name for i in src["inputs"]] == ["a.zarr", "b.zarr"]
    assert [i["n_timesteps"] for i in src["inputs"]] == [3, 2]
    assert src["inputs"][0]["time_range"][0].startswith("2020-01-01T00:00:00")
    assert src["inputs"][1]["time_range"][0].startswith("2020-01-04T00:00:00")
    # A merge read no raw files, so it must not claim convert-shaped provenance.
    assert "source_path" not in src
    assert "source_file_hashes" not in src


def test_merge_copies_the_land_mask_sidecar_byte_for_byte(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert (tmp_path / "merged.zarr" / ".q4r" / "land_mask.json").read_bytes() == (
        a / ".q4r" / "land_mask.json"
    ).read_bytes()


def test_merge_copies_the_ismn_stations_sidecar_byte_for_byte(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), ismn_rows=_ismn_rows(3, "a"))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), ismn_rows=_ismn_rows(3, "a"))
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert (tmp_path / "merged.zarr" / ".q4r" / "ismn_stations.json").read_bytes() == (
        a / ".q4r" / "ismn_stations.json"
    ).read_bytes()


def test_dense_merge_writes_no_land_mask_sidecar(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), form="dense")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), form="dense")
    merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert not (tmp_path / "merged.zarr" / ".q4r" / "land_mask.json").exists()
    assert (tmp_path / "merged.zarr" / ".q4r" / "source.json").exists()


def test_merge_rejects_a_sidecar_present_in_only_some_inputs(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), ismn_rows=_ismn_rows(3, "a"))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    with pytest.raises(ConvertError):
        merge_stores(_merge_config_for(tmp_path, [a, b]))
    assert not (tmp_path / "merged.zarr").exists()


def test_merge_rejects_differing_land_mask_sidecars(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), land_mask_tag="grid_a")
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), land_mask_tag="grid_b")
    with pytest.raises(ConvertError):
        merge_stores(_merge_config_for(tmp_path, [a, b]))
    assert not (tmp_path / "merged.zarr").exists()


def test_merge_refuses_to_replace_an_existing_output(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    out = tmp_path / "merged.zarr"
    out.mkdir()
    (out / "sentinel").write_text("previous store", encoding="utf-8")

    with pytest.raises(FileExistsError):
        merge_stores(_merge_config_for(tmp_path, [a, b]))

    assert (out / "sentinel").read_text(encoding="utf-8") == "previous store"


def test_merge_replaces_an_existing_output_with_overwrite(tmp_path):
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    out = tmp_path / "merged.zarr"
    out.mkdir()
    (out / "sentinel").write_text("previous store", encoding="utf-8")

    merge_stores(_merge_config_for(tmp_path, [a, b]), overwrite=True)

    assert not (out / "sentinel").exists()
    assert (out / ".q4r" / "source.json").exists()


def test_failed_merge_leaves_the_previous_store_intact_and_no_tmp(tmp_path, monkeypatch):
    """The publish is atomic: a mid-write failure restores what was there."""
    from next_qa4raster_convert import writer as writer_mod
    from next_qa4raster_convert.merge import merge_stores

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    out = tmp_path / "merged.zarr"
    merge_stores(_merge_config_for(tmp_path, [a, b]))
    before = (out / ".q4r" / "source.json").read_bytes()

    def boom(*args, **kwargs):
        raise RuntimeError("injected failure")

    monkeypatch.setattr(writer_mod, "create_coordinate_arrays", boom)
    with pytest.raises(ConvertError):
        merge_stores(_merge_config_for(tmp_path, [a, b]), overwrite=True)

    assert not out.with_name(out.name + ".tmp").exists()
    assert (out / ".q4r" / "source.json").read_bytes() == before


# ---------------------------------------------------------------------------
# The CLI surface (SPEC-convert.md rev I #11 § Surface)
# ---------------------------------------------------------------------------


def _cli_main(argv):
    from next_qa4raster_convert import cli

    return cli.main(argv)


def test_cli_merge_is_a_sibling_of_convert(tmp_path):
    from next_qa4raster_convert.cli import _build_parser

    parser = _build_parser()
    subparsers = [
        action for action in parser._actions if hasattr(action, "choices") and action.choices
    ]
    commands = {name for action in subparsers for name in action.choices}
    assert {"convert", "merge"} <= commands


def test_cli_merge_writes_the_store(tmp_path, capsys):
    _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    config = _write_json(tmp_path, _merge_blob(tmp_path), "merge.json")

    rc = _cli_main(["merge", "--config", str(config)])

    captured = capsys.readouterr()
    assert rc == 0
    assert (tmp_path / "merged.zarr" / ".q4r" / "source.json").exists()
    assert str(tmp_path / "merged.zarr") in captured.out
    assert "T=4" in captured.out


def test_cli_merge_dry_run_writes_nothing_and_reports_the_plan(tmp_path, capsys):
    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(3, 4))
    config = _write_json(tmp_path, _merge_blob(tmp_path), "merge.json")

    rc = _cli_main(["merge", "--config", str(config), "--dry-run"])

    captured = capsys.readouterr()
    assert rc == 0
    assert "dry run" in captured.out
    assert "T=5" in captured.out
    assert "soil_moisture" in captured.out
    assert str(a) in captured.out
    assert str(b) in captured.out
    assert not (tmp_path / "merged.zarr").exists()
    assert not (tmp_path / "merged.zarr.tmp").exists()


def test_cli_merge_refuses_an_existing_output_without_overwrite(tmp_path, capsys):
    _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))
    config = _write_json(tmp_path, _merge_blob(tmp_path), "merge.json")
    (tmp_path / "merged.zarr").mkdir()

    rc = _cli_main(["merge", "--config", str(config)])

    captured = capsys.readouterr()
    assert rc == 2
    assert "overwrite" in captured.err
    assert "Traceback" not in captured.err

    rc = _cli_main(["merge", "--config", str(config), "--overwrite"])
    assert rc == 0
    assert (tmp_path / "merged.zarr" / ".q4r" / "source.json").exists()


def test_cli_merge_exits_2_on_an_unparseable_config(tmp_path, capsys):
    config = tmp_path / "not_json.json"
    config.write_text("{ not json", encoding="utf-8")

    rc = _cli_main(["merge", "--config", str(config)])

    captured = capsys.readouterr()
    assert rc == 2
    assert "error:" in captured.err


def test_cli_merge_reports_a_precondition_failure_as_exit_1(tmp_path, capsys):
    _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1, 2))
    _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3))  # overlaps a
    config = _write_json(tmp_path, _merge_blob(tmp_path), "merge.json")

    rc = _cli_main(["merge", "--config", str(config)])

    captured = capsys.readouterr()
    assert rc == 1
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
    assert not (tmp_path / "merged.zarr").exists()


# ---------------------------------------------------------------------------
# One-shot equivalence (SPEC-convert.md rev I #11, Task 77)
# ---------------------------------------------------------------------------
#
# #11's load-bearing claim is that a merged store is indistinguishable to
# `align`/`validate` from one written in a single pass. These tests prove
# it by construction rather than by inspection: the same data is written
# twice — once over the whole window, once as two halves that are then
# merged — and the two stores are compared **file by file**.
#
# The comparison is deliberately harsher than the acceptance criterion
# asks for. The AC names the arrays (time, lat, lon, gpi, land_pixel_id,
# every data array), the chunk shapes and `chunk_hint.json`; comparing
# every file in the store covers all of them at once *and* the per-array
# `zarr.json` metadata (dtype, fill_value, chunk shape, attributes) and
# the root attributes that `align`/`validate` actually read.
#
# Exactly one file is expected to differ: `.q4r/source.json`, because a
# merge writes a *merge*-shaped provenance record (#11 § Sidecars) and a
# convert writes a convert-shaped one. That is asserted explicitly rather
# than assumed, and `test_a_gapped_merge_is_detected_as_different` shows
# the comparison can fail — so these tests cannot pass by comparing
# nothing.

#: The one file a merge is expected to differ on, for a documented reason.
_PROVENANCE_SIDECAR = ".q4r/source.json"


def _store_files(path: Path) -> dict[str, bytes]:
    """Every file in a zarr store, keyed by its store-relative posix path."""
    return {
        f.relative_to(path).as_posix(): f.read_bytes()
        for f in sorted(path.rglob("*"))
        if f.is_file()
    }


def _assert_data_files_identical(one_shot: Path, merged: Path, *, note: str = "") -> None:
    """Assert two stores agree file-for-file apart from the provenance record.

    Raises ``AssertionError`` naming every disagreeing file, so a failure
    says *what* diverged (a value tile, a chunk shape, a sidecar) instead
    of only that the stores differ.
    """
    left, right = _store_files(one_shot), _store_files(merged)
    prefix = f"{note}: " if note else ""
    assert set(left) == set(right), (
        f"{prefix}store file sets differ: only in {one_shot}: "
        f"{sorted(set(left) - set(right))}; only in {merged}: "
        f"{sorted(set(right) - set(left))}"
    )
    differing = sorted(name for name, blob in left.items() if right[name] != blob)
    assert differing == [_PROVENANCE_SIDECAR], (
        f"{prefix}expected only {_PROVENANCE_SIDECAR} to differ between a one-shot "
        f"convert and a merge of the same window, but these files differ: {differing}"
    )


def _absolute_values(times_ns: np.ndarray, n_p: int) -> np.ndarray:
    """``(T, N)`` values that vary along both axes.

    A function of the *absolute* timestamp and the pixel index, which is
    what makes "two halves merged" a meaningful comparison against "one
    pass": every row is uniquely identifiable, so a mis-ordered or
    duplicated row cannot hide behind a constant or a repeating pattern.
    """
    rows = ((times_ns - EPOCH_2020) // DAY_NS).astype(np.float64)[:, None]
    cols = np.arange(n_p, dtype=np.float64)[None, :]
    return (0.3 + 0.01 * rows + 0.001 * cols).astype(np.float64)


def _equivalence_pair(tmp_path: Path, *, form: str = "sparse", split: int = 17):
    """Build a one-shot store and the halves that should merge into it.

    Returns ``(one_shot_path, [half_a, half_b], full_values)``. The
    halves are written by the *same* real writers as the one-shot, so the
    only thing that differs between the two sides is how the window was
    split.
    """
    times = _days(*range(40))
    n_p = 3
    full = _absolute_values(times, n_p)

    shared = {
        "n_p": n_p,
        "form": form,
        "extra_vars": ("soil_moisture_std",),
        "with_flag": True,
    }
    one_shot = _build_store(tmp_path / "one_shot.zarr", times_ns=times, var_values=full, **shared)
    half_a = _build_store(
        tmp_path / "half_a.zarr",
        times_ns=times[:split],
        var_values=full[:split],
        **shared,
    )
    half_b = _build_store(
        tmp_path / "half_b.zarr",
        times_ns=times[split:],
        var_values=full[split:],
        **shared,
    )
    return one_shot, [half_a, half_b], full


@pytest.mark.parametrize("form", ["sparse", "dense"])
def test_a_merged_store_is_file_for_file_a_one_shot_convert(tmp_path, form):
    """AC 1 + 2: one pass and two merged halves are the same store.

    Both forms are proven because both are supported output forms; the
    campaign path is sparse (`land_pixel_id` + `.q4r/land_mask.json`),
    and the legacy dense form must not drift.
    """
    from next_qa4raster_convert.merge import merge_stores

    one_shot, halves, full = _equivalence_pair(tmp_path, form=form)
    merged = tmp_path / "merged.zarr"
    merge_stores(_merge_config_for(tmp_path, halves, output=str(merged)))

    _assert_data_files_identical(one_shot, merged, note=form)

    # Spelled out on top of the file-level check, because these are the
    # exact things #11 names and a reader should not have to infer them
    # from "the bytes match".
    import zarr

    left = zarr.open_group(one_shot, mode="r")
    right = zarr.open_group(merged, mode="r")
    assert sorted(left.array_keys()) == sorted(right.array_keys())
    names = ["time", "lat", "lon", "gpi"] + (["land_pixel_id"] if form == "sparse" else [])
    names += ["soil_moisture", "soil_moisture_std", "soil_moisture_flag"]
    for name in names:
        a, b = left[name], right[name]
        assert a.metadata.chunks == b.metadata.chunks, f"{name}: chunk shapes differ"
        assert a.metadata.dtype == b.metadata.dtype, f"{name}: dtypes differ"
        np.testing.assert_array_equal(np.asarray(a[:]), np.asarray(b[:]), err_msg=f"{name} differs")
    # The values are time-varying, so "the arrays match" is a real claim.
    assert not np.allclose(full, full[0, 0]), "fixture values are constant — weak test"

    # The declared chunk hint agrees too (AC 2), both with the one-shot
    # store and with the merged shape.
    assert (one_shot / ".q4r" / "chunk_hint.json").read_bytes() == (
        merged / ".q4r" / "chunk_hint.json"
    ).read_bytes()

    # ...and the single intended difference is the provenance record: a
    # merge did not read raw files, so it must not claim a source.
    assert (one_shot / _PROVENANCE_SIDECAR).read_bytes() != (
        merged / _PROVENANCE_SIDECAR
    ).read_bytes()
    provenance = json.loads((merged / _PROVENANCE_SIDECAR).read_text(encoding="utf-8"))
    assert provenance["merged"] is True
    assert "source_path" not in provenance and "source_file_hashes" not in provenance


def test_a_gapped_merge_is_detected_as_different(tmp_path):
    """AC 4: the comparison has discriminating power.

    The negative control keeps ``T``, ``N``, the dtypes, the chunk shapes
    and the file *set* identical to the one-shot store — everything a
    structural comparison would look at — and differs only in the
    timestamps and values, because one day was dropped and another
    appended. If the equivalence assertion above were vacuous, this test
    would fail.
    """
    from next_qa4raster_convert.merge import merge_stores

    full_times = _days(*range(40))
    n_p = 3
    full = _absolute_values(full_times, n_p)
    one_shot = _build_store(tmp_path / "one_shot.zarr", times_ns=full_times, var_values=full)

    # 17 days + 23 days, but the halves skip day 17 and end on day 40, so
    # the merged T is still 40. The window has a genuine hole.
    left_times = _days(*range(0, 17))
    right_times = _days(*range(18, 41))
    left = _build_store(
        tmp_path / "gap_a.zarr", times_ns=left_times, var_values=_absolute_values(left_times, n_p)
    )
    right = _build_store(
        tmp_path / "gap_b.zarr",
        times_ns=right_times,
        var_values=_absolute_values(right_times, n_p),
    )
    gapped = tmp_path / "gapped.zarr"
    merge_stores(_merge_config_for(tmp_path, [left, right], output=str(gapped)))

    import zarr

    merged_times = np.asarray(zarr.open_group(gapped, mode="r")["time"][:])
    merged_values = np.asarray(zarr.open_group(gapped, mode="r")["soil_moisture"][:])
    assert merged_times.shape == full_times.shape, "control must keep T identical"
    assert not np.array_equal(merged_times, full_times), (
        "the gapped merge has the one-shot time axis — the control proves nothing"
    )
    assert not np.array_equal(merged_values, full)

    # And the equivalence comparator rejects it, naming what diverged.
    with pytest.raises(AssertionError, match="differ"):
        _assert_data_files_identical(one_shot, gapped, note="gapped control")


def test_merge_input_order_does_not_change_the_store(tmp_path):
    """AC 5: the same slices in either order produce the same store.

    Resolution canonicalises inputs by their first timestamp, so the
    merged arrays, chunking and sidecars are order-independent. The only
    permitted difference is the provenance record's ``created_at``.
    """
    from next_qa4raster_convert.merge import merge_stores

    one_shot, halves, _ = _equivalence_pair(tmp_path)
    forward = tmp_path / "forward.zarr"
    reverse = tmp_path / "reverse.zarr"
    merge_stores(_merge_config_for(tmp_path, halves, output=str(forward)))
    merge_stores(_merge_config_for(tmp_path, list(reversed(halves)), output=str(reverse)))

    left, right = _store_files(forward), _store_files(reverse)
    assert set(left) == set(right)
    differing = sorted(name for name, blob in left.items() if right[name] != blob)
    # `created_at` is wall-clock, so the provenance record may differ
    # byte-wise; everything else — including its `inputs` list, which is
    # canonicalised — must not.
    assert differing in ([], [_PROVENANCE_SIDECAR]), differing
    forward_prov = json.loads(left[_PROVENANCE_SIDECAR].decode("utf-8"))
    reverse_prov = json.loads(right[_PROVENANCE_SIDECAR].decode("utf-8"))
    assert forward_prov["inputs"] == reverse_prov["inputs"], (
        "reversing the input list changed the canonical input order"
    )
    assert [i["path"] for i in reverse_prov["inputs"]] == [str(p) for p in halves]

    # Reversing the order must not have changed the data relative to the
    # one-shot store either.
    _assert_data_files_identical(one_shot, reverse, note="reversed order")
