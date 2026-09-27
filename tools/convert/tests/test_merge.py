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

import pytest

from next_qa4raster_convert.errors import ConvertError

# ---------------------------------------------------------------------------
# Config envelope (SPEC-convert.md rev I #11 § Surface)
# ---------------------------------------------------------------------------

DAY_NS = 86_400_000_000_000
EPOCH_2020 = 1_577_836_800_000_000_000  # 2020-01-01T00:00:00Z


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
