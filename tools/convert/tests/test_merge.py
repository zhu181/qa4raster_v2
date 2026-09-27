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
publish land in Task 76.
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
) -> Path:
    """Write a small convert-style store via the real writers.

    ``with_source=False`` builds a store with only the minimal sidecars
    (no `.q4r/source.json`), which is how the "missing dataset identity"
    precondition case is produced.
    """
    t = int(times_ns.shape[0])
    lat = np.linspace(10.0, 20.0, n_p, dtype=np.float64) + lat_offset
    lon = np.linspace(110.0, 120.0, n_p, dtype=np.float64)
    gpi = np.arange(n_p, dtype=np.int64)
    land_pixel_ids = np.arange(1000, 1000 + n_p, dtype=np.int64)
    values = {"soil_moisture": np.full((t, n_p), var_value, dtype=var_dtype)}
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
                "target_grid": "test",
                "n_full_pixels": 5000,
                "n_land_pixels": n_p,
                "land_pixel_ids": land_pixel_ids.tolist(),
            },
        )
    else:
        write_dataset_zarr(**common)
    return path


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


def test_resolve_rejects_a_differing_spatial_axis(tmp_path):
    from next_qa4raster_convert.merge import resolve_merge

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1))
    b = _build_store(tmp_path / "b.zarr", times_ns=_days(2, 3), lat_offset=0.5)
    with pytest.raises(ConvertError):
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

    a = _build_store(tmp_path / "a.zarr", times_ns=_days(0, 1), var_dtype=np.float64)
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
