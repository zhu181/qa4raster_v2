"""Sidecar round-trip tests (SPEC-convert.md § Testing strategy).

Opens the produced `.q4r/chunk_hint.json` and `.q4r/source.json` and
verifies they match the documented JSON schema.
"""

from __future__ import annotations

from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.sidecars import read_sidecar_json

from .conftest import make_synthetic_config


def test_chunk_hint_schema(tmp_path):
    out = tmp_path / "syn.zarr"
    convert(make_synthetic_config(out))

    hint = read_sidecar_json(out, "chunk_hint.json")
    assert set(hint) == {"version", "pixels_per_chunk", "rationale", "overrides"}
    assert hint["version"] == 1
    assert isinstance(hint["pixels_per_chunk"], int)
    assert isinstance(hint["rationale"], str)
    assert hint["overrides"] == {}


def test_source_schema(tmp_path):
    out = tmp_path / "syn.zarr"
    convert(make_synthetic_config(out))

    src = read_sidecar_json(out, "source.json")
    assert src["version"] == 1
    assert isinstance(src["short_name"], str)
    assert src["reader"] == "synthetic"
    assert isinstance(src["source_path"], str)
    assert len(src["time_range"]) == 2
    assert len(src["bbox"]) == 4
    assert int(src["n_pixels"]) > 0
    assert int(src["n_timesteps"]) > 0
    assert isinstance(src["converted_at"], str)
    assert isinstance(src["converter_version"], str)
    # hashes key present; synthetic has no real source files -> {}.
    assert isinstance(src["source_file_hashes"], dict)


def test_hash_cache_populated_for_real_files(tmp_path):
    """With a real source dir the source_file_hashes map is populated."""
    import csv

    srcdir = tmp_path / "src"
    srcdir.mkdir()
    f = srcdir / "obs.csv"
    with f.open("w", newline="") as fh:
        csv.writer(fh).writerows([["gpi", "time", "soil_moisture"], ["1", "2020-01-01", "0.3"]])
    # a hash cache dir gets written under .q4r
    out = tmp_path / "hashsrc.zarr"
    from next_qa4raster_convert import sidecars

    hashes, scope = sidecars.source_file_hashes(str(srcdir), root=out, idempotency="mtime")
    assert hashes
    assert scope == "whole_file"  # csv has no internal members to hash
    key = next(iter(hashes))
    (digest,) = hashes[key].values()  # the whole file is keyed ""
    assert digest.startswith("sha256:")
    assert (out / ".q4r" / ".hash_cache.json").exists()
