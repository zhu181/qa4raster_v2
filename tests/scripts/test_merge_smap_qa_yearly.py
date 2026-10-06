"""`scripts/merge_smap_qa_yearly.py` refuses to write a bad merge.

The merge is a time-axis concatenation on a shared pixel axis, and its
one catastrophic failure mode is silent: `align` joins a point reference
to a raster **positionally**, and only when `lat`/`lon` are
bit-identical (`src/next_qa4raster/align/writer.py:81`). A merge that
reordered or re-rounded a single pixel would still open, still run, and
still print numbers — they would just pair every SMAP observation with
the wrong ISMN station. So the verification is the part worth testing,
not the concatenation.

Fixtures are tiny synthetic stores; the real ones are 1.6 M pixels and
live on `F:`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest
import zarr
from zarr.codecs import ZstdCodec

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "merge_smap_qa_yearly.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("merge_smap_qa_yearly", SCRIPT)
    assert spec and spec.loader, f"cannot load {SCRIPT}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


merge = _load_module()

N = 7  # pixels
STATIC = {
    "gpi": np.arange(N, dtype=np.int64) + 100,
    "land_pixel_id": np.arange(N, dtype=np.int64),
    # float64 on purpose: a float32 pixel axis would hide the bitwise
    # check this module exists to do.
    "lat": np.linspace(-80.0, 80.0, N).astype(np.float64),
    "lon": np.linspace(-170.0, 170.0, N).astype(np.float64),
}
TIME_VARYING = {
    "sm_am": np.float32,
    "sm_pm": np.float32,
    "surface_flag_am": np.uint16,
    "surface_flag_pm": np.uint16,
}


def _make_quarter(path: Path, first_day: int, steps: int) -> None:
    # Zstd like the real QA stores, so the codec-inheritance test has
    # something to inherit. The assertions never assume this name; they
    # compare against whatever the source array carries.
    cod = [ZstdCodec(level=0)]
    g = zarr.open_group(path, mode="w", zarr_format=3)
    for name, values in STATIC.items():
        g.create_array(
            name, shape=values.shape, chunks=values.shape, dtype=values.dtype, compressors=cod
        )
        g[name][...] = values
    t = (first_day + np.arange(steps)) * 86_400_000_000_000
    g.create_array("time", shape=(steps,), chunks=(steps,), dtype=np.int64, compressors=cod)
    g["time"][...] = t
    for name, dtype in TIME_VARYING.items():
        g.create_array(name, shape=(steps, N), chunks=(steps, N), dtype=dtype, compressors=cod)
        # Value encodes (quarter, step) so a misordered concat is visible.
        base = (first_day // 100) * 1000 + np.arange(steps)
        g[name][...] = (base[:, None] + np.arange(N)[None, :]).astype(dtype)


@pytest.fixture
def quarters(tmp_path, monkeypatch):
    """Four valid quarterly stores in a tmp dir the module will read."""
    qa = tmp_path / "qa"
    qa.mkdir()
    for i, steps in enumerate((3, 3, 2, 2), start=1):
        _make_quarter(qa / f"smap_qa_2017q{i}.zarr", first_day=20170100 + i * 100, steps=steps)
    monkeypatch.setattr(merge, "QA_DIR", qa)
    monkeypatch.setattr(merge, "OUT_DIR", qa)
    return qa


def test_a_valid_year_merges(quarters):
    facts = merge.merge_year(2017, force=True, dry_run=False)
    assert facts["total_timesteps"] == 10
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    assert out["sm_am"].shape == (10, N)
    assert sorted(out.array_keys()) == [
        "gpi",
        "land_pixel_id",
        "lat",
        "lon",
        "sm_am",
        "sm_pm",
        "surface_flag_am",
        "surface_flag_pm",
        "time",
    ]


def test_the_merge_is_ordered_not_just_concatenated(quarters):
    """3+3+2+2 in quarter order, not whatever the glob returned."""
    merge.merge_year(2017, force=True, dry_run=False)
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    times = np.asarray(out["time"])
    assert list(times) == sorted(times), "time axis is not ascending"
    # The first value of each quarter, which encodes its start day.
    firsts = [
        int(zarr.open_group(quarters / f"smap_qa_2017q{q}.zarr", mode="r")["sm_am"][0, 0])
        for q in (1, 2, 3, 4)
    ]
    # Offsets 0, 3, 6, 8 are where each quarter's first row lands.
    assert [int(out["sm_am"][i, 0]) for i in (0, 3, 6, 8)] == firsts


def test_dtypes_are_preserved(quarters):
    """float64 lat/lon matters: a float32 axis would break align's join."""
    merge.merge_year(2017, force=True, dry_run=False)
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    for name, expected in STATIC.items():
        assert out[name].dtype == expected.dtype, f"{name} became {out[name].dtype}"
    for name, expected in TIME_VARYING.items():
        assert out[name].dtype == np.dtype(expected), f"{name} became {out[name].dtype}"


def test_a_reordered_pixel_axis_is_refused(quarters):
    """The catastrophic case, and the reason this module verifies at all.

    Swapping two pixels in Q2 would not fail any shape check and would
    not fail any dtype check. It would silently mis-pair every SMAP
    observation with the wrong ISMN station.
    """
    q2 = zarr.open_group(quarters / "smap_qa_2017q2.zarr", mode="r+")
    swapped = np.asarray(q2["lat"])[::-1].copy()
    q2["lat"][...] = swapped

    with pytest.raises(ValueError, match="bit-identical"):
        merge.verify(2017, [quarters / f"smap_qa_2017q{q}.zarr" for q in (1, 2, 3, 4)])


def test_a_rounded_pixel_axis_is_refused(quarters):
    """A difference far below float64 precision is still a difference.

    `np.allclose` would pass this; the align join is exact, so it must
    fail.
    """
    q3 = zarr.open_group(quarters / "smap_qa_2017q3.zarr", mode="r+")
    lon = np.asarray(q3["lon"])
    lon[0] = np.nextafter(lon[0], np.inf)
    q3["lon"][...] = lon

    with pytest.raises(ValueError, match="bit-identical"):
        merge.verify(2017, [quarters / f"smap_qa_2017q{q}.zarr" for q in (1, 2, 3, 4)])


def test_a_differing_pixel_count_is_refused(quarters):
    """A quarter missing a pixel would mis-align every column after it."""
    q4 = zarr.open_group(quarters / "smap_qa_2017q4.zarr", mode="r+")
    gpi = np.asarray(q4["gpi"])
    del q4["gpi"]
    q4.create_array("gpi", shape=(N - 1,), chunks=(N - 1,), dtype=gpi.dtype)
    q4["gpi"][...] = gpi[:-1]

    with pytest.raises(ValueError, match="pixels"):
        merge.verify(2017, [quarters / f"smap_qa_2017q{q}.zarr" for q in (1, 2, 3, 4)])


def test_a_duplicate_timestamp_is_refused(quarters):
    """Two quarters claiming the same day would double-count a timestep."""
    q1_time = np.asarray(zarr.open_group(quarters / "smap_qa_2017q1.zarr", mode="r")["time"])
    q2 = zarr.open_group(quarters / "smap_qa_2017q2.zarr", mode="r+")
    q2["time"][...] = q1_time

    with pytest.raises(ValueError, match="strictly increasing|duplicate"):
        merge.verify(2017, [quarters / f"smap_qa_2017q{q}.zarr" for q in (1, 2, 3, 4)])


def test_a_missing_quarter_is_reported(quarters, tmp_path, monkeypatch):
    monkeypatch.setattr(merge, "QA_DIR", tmp_path / "empty")
    (tmp_path / "empty").mkdir()
    with pytest.raises(FileNotFoundError, match="missing quarterly store"):
        merge.merge_year(2017, force=True, dry_run=False)


def test_an_existing_merge_is_not_clobbered_without_force(quarters):
    merge.merge_year(2017, force=True, dry_run=False)
    again = merge.merge_year(2017, force=False, dry_run=False)
    assert again is None, "a second run overwrote the store without --force"


def test_the_merged_store_matches_the_quarterly_chunk_layout(quarters):
    """One chunk row over the whole time axis, 256 columns.

    The quarterly stores chunk as ``(T, 256)`` — a 90-day store has a
    *single* chunk row, 6 284 chunk files per array. Merging with a
    per-quarter chunk row would give 5 rows and 31 420 files per array;
    merging with a per-day row would give 2.3 M. Matching the source
    keeps the file count, and the whole-axis-then-slice access pattern
    the validate probe measured, identical.
    """
    merge.merge_year(2017, force=True, dry_run=False)
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    for name in merge.TIME_ARRAYS:
        assert out[name].chunks == (10, merge.CHUNK_COLS), f"{name} chunks {out[name].chunks}"


def test_the_merged_store_compresses_like_its_sources(quarters):
    """The codec is inherited, not hardcoded.

    SMAP retrieval is mostly fill, so the codec is the difference between
    ~7 GB and ~1.2 GB a year. A merged store that compresses differently
    from its sources is a silent 6x size regression, and hardcoding the
    codec here would be a second place to forget to retune it.
    """
    merge.merge_year(2017, force=True, dry_run=False)
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    q1 = zarr.open_group(quarters / "smap_qa_2017q1.zarr", mode="r")
    for name in merge.TIME_ARRAYS + merge.STATIC_ARRAYS + ("time",):
        got = [type(c).__name__ for c in out[name].compressors]
        want = [type(c).__name__ for c in q1[name].compressors]
        assert got == want, f"{name} compressors {got} != source {want}"


def test_the_provenance_names_every_source(quarters):
    """A merged store must say what it was merged from."""
    merge.merge_year(2017, force=True, dry_run=False)
    out = zarr.open_group(quarters / "smap_qa_2017.zarr", mode="r")
    assert list(out.attrs["merged_from"]) == [f"smap_qa_2017q{q}.zarr" for q in (1, 2, 3, 4)]
    import json

    recorded = json.loads((quarters / "smap_qa_2017.zarr" / ".q4r" / "merge.json").read_text())
    assert recorded["facts"]["total_timesteps"] == 10
    assert "product_metadata" in recorded["not_carried"]
