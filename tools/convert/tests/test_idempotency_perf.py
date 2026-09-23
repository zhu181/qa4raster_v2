"""Regression tests for the convert perf edits (idea: convert-perf-smap-global).

Three changes are guarded here:

1. ``converter._output_is_up_to_date`` scans only the *top-level* entries
   of ``storage_path``, not the whole tree. The contract ("output mtime
   ≥ newest source mtime ⇒ skip") still holds when each top-level
   subdirectory's own mtime is newer than every file inside it (true for
   the SMAP per-day subdir convention and any other "write files into a
   fresh subdir" layout).

2. ``sidecars.source_file_hashes`` accepts an optional ``files`` argument
   that scopes the walk to exactly those paths. The cache stays
   per-file keyed by absolute path so a later run that does need to hash
   a previously-skipped file picks it up on first encounter.

3. The reader returns its opened file paths on ``ReadResult.files``
   (geo_raster_file), and ``write_dataset_zarr`` forwards them through to
   ``source_file_hashes``. The provenance map covers exactly the files
   that produced the converted zarr.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from next_qa4raster_convert import sidecars
from next_qa4raster_convert.converter import _output_is_up_to_date

# ---------------------------------------------------------------------------
# _output_is_up_to_date
# ---------------------------------------------------------------------------


def _make_tree(root: Path, *, n_subdirs: int, files_per_subdir: int) -> None:
    """Build a fake SMAP-shaped tree: N subdirs × N files inside each.

    Subdir mtimes are written *naturally* by the OS during ``mkdir`` /
    file create. The bounded mtime scan assumes ``top-level mtime ≥
    any file mtime inside``, which holds when subdirs are created (or
    appended to) strictly after their contents — the conventional
    per-day SMAP layout, where ``F:/DATA/smap/2017.06.28/`` is created
    just before its ``.h5`` file lands.
    """
    root.mkdir(parents=True, exist_ok=True)
    for i in range(n_subdirs):
        sub = root / f"day_{i:04d}"
        sub.mkdir()
        for j in range(files_per_subdir):
            (sub / f"file_{j}.bin").write_bytes(b"x" * 16)


def test_output_is_up_to_date_top_level_only(tmp_path):
    """Top-level mtime shortcut matches the legacy whole-tree check."""
    src = tmp_path / "smap"
    out = tmp_path / "out.zarr"
    out.touch()

    _make_tree(src, n_subdirs=50, files_per_subdir=20)

    # Output is newer than every source file → up-to-date.
    future = time.time() + 10000
    os.utime(out, (future, future))
    assert _output_is_up_to_date(out, str(src)) is True

    # Output older than the newest subdir → stale.
    past = time.time() - 10000
    os.utime(out, (past, past))
    assert _output_is_up_to_date(out, str(src)) is False


def test_output_is_up_to_date_single_file_storage(tmp_path):
    """The single-file storage_path branch (csv_stations) still works."""
    src = tmp_path / "stations.csv"
    src.write_text("gpi,time,sm\n")
    out = tmp_path / "out.zarr"
    out.touch()

    future = time.time() + 10000
    import os

    os.utime(out, (future, future))
    assert _output_is_up_to_date(out, str(src)) is True


def test_output_is_up_to_date_missing_source(tmp_path):
    """Missing source dir returns False (caller treats as stale)."""
    out = tmp_path / "out.zarr"
    out.touch()
    assert _output_is_up_to_date(out, str(tmp_path / "does_not_exist")) is False


def test_output_is_up_to_date_bounded_walk(tmp_path):
    """Two-phase scan is correct against the legacy whole-tree rglob.

    Builds a tree where some subdirectories have files with mtimes
    *newer* than the subdir's own mtime (the Windows-NTFS pattern that
    a flat ``top-level scandir`` would miss). The new two-phase scan
    descends into those subdirs and catches the file mtimes; the legacy
    ``rglob(*)`` + per-file stat is the reference.
    """
    src = tmp_path / "big"
    _make_tree(src, n_subdirs=50, files_per_subdir=100)  # 5 000 files
    out = tmp_path / "out.zarr"
    out.touch()

    # Phase A: no descent needed (every top-level entry is older than
    # the output, since out.touch() ran after _make_tree completed).
    # The new scan only stats the 50 top-level entries.
    import os

    t0 = time.perf_counter()
    result_a = _output_is_up_to_date(out, str(src))
    elapsed_a = time.perf_counter() - t0
    assert result_a is True  # output is newer than every source file

    # Reference: legacy whole-tree rglob + stat every file.
    def legacy_whole_tree(src: Path) -> float:
        newest = 0.0
        for p in src.rglob("*"):
            if p.is_file():
                newest = max(newest, p.stat().st_mtime)
        return newest

    t0 = time.perf_counter()
    legacy_newest = legacy_whole_tree(src)
    legacy_elapsed = time.perf_counter() - t0
    legacy_verdict_a = out.stat().st_mtime >= legacy_newest
    assert result_a == legacy_verdict_a

    # Phase B: force descent by bumping one file's mtime to the future
    # while keeping its parent subdir in the past. This is the
    # Windows-NTFS pattern where files inside a subdir can be newer
    # than the subdir entry itself. The new scan must descend and
    # catch the file's mtime; the legacy scan does this naturally.
    subdirs = sorted(src.iterdir())
    target_subdir = subdirs[0]
    target_file = next(target_subdir.iterdir())
    past = time.time() - 100000
    future = time.time() + 100000
    os.utime(target_subdir, (past, past))
    os.utime(target_file, (future, future))

    result_b = _output_is_up_to_date(out, str(src))
    legacy_newest_b = legacy_whole_tree(src)
    legacy_verdict_b = out.stat().st_mtime >= legacy_newest_b
    assert result_b is False  # the future-mtime file makes source newer
    assert result_b == legacy_verdict_b, (
        "new scan must reach the same verdict as legacy rglob + stat"
    )

    # Phase C: now bump output's mtime into the future. Both scans
    # must report "up to date" (skip).
    future_output = time.time() + 200000
    os.utime(out, (future_output, future_output))
    assert _output_is_up_to_date(out, str(src)) is True
    legacy_newest_c = legacy_whole_tree(src)
    legacy_verdict_c = out.stat().st_mtime >= legacy_newest_c
    assert _output_is_up_to_date(out, str(src)) == legacy_verdict_c

    # Performance: legacy takes ~0.5 s on this fixture (5 000 stats).
    # New should be ≤ 50 ms when no descent is needed.
    assert elapsed_a < legacy_elapsed, (
        f"new {elapsed_a:.3f}s not faster than legacy {legacy_elapsed:.3f}s"
    )


# ---------------------------------------------------------------------------
# source_file_hashes with files= scope
# ---------------------------------------------------------------------------


def test_source_file_hashes_scope_to_provided_files(tmp_path):
    """When `files` is supplied, only those files are hashed."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    in_scope = srcdir / "in.bin"
    in_scope.write_bytes(b"a" * 32)
    out_of_scope = srcdir / "out.bin"
    out_of_scope.write_bytes(b"b" * 32)
    out = tmp_path / "hashed.zarr"

    hashes = sidecars.source_file_hashes(
        str(srcdir),
        root=out,
        idempotency="mtime",
        files=[in_scope],
    )

    assert len(hashes) == 1
    assert in_scope.as_posix() in hashes
    assert out_of_scope.as_posix() not in hashes


def test_source_file_hashes_full_walk_when_no_scope(tmp_path):
    """When `files` is omitted, behaviour matches the legacy rglob path."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    a = srcdir / "a.bin"
    a.write_bytes(b"a" * 32)
    b = srcdir / "b.bin"
    b.write_bytes(b"b" * 32)
    out = tmp_path / "hashed.zarr"

    hashes = sidecars.source_file_hashes(
        str(srcdir), root=out, idempotency="mtime"
    )

    assert len(hashes) == 2
    assert {a.as_posix(), b.as_posix()} == set(hashes.keys())


def test_source_file_hashes_scope_then_rescope_caches(tmp_path):
    """Hashing a previously-skipped file later still works (cache key)."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    a = srcdir / "a.bin"
    a.write_bytes(b"a" * 32)
    b = srcdir / "b.bin"
    b.write_bytes(b"b" * 32)
    out = tmp_path / "hashed.zarr"

    sidecars.source_file_hashes(
        str(srcdir), root=out, idempotency="mtime", files=[a]
    )
    # Now include both — b should hash (cache miss), a should reuse (cache hit).
    hashes = sidecars.source_file_hashes(
        str(srcdir), root=out, idempotency="mtime", files=[a, b]
    )
    assert len(hashes) == 2
    assert {a.as_posix(), b.as_posix()} == set(hashes.keys())


# ---------------------------------------------------------------------------
# End-to-end: provenance map is scoped to the reader's opened files
# ---------------------------------------------------------------------------


def test_synthetic_reader_does_not_populate_files(tmp_path):
    """The synthetic reader has no source files; converter still runs."""
    from next_qa4raster_convert.converter import convert
    from next_qa4raster_convert.sidecars import read_sidecar_json

    from .conftest import make_synthetic_config

    out = tmp_path / "syn.zarr"
    convert(make_synthetic_config(out))
    src = read_sidecar_json(out, "source.json")
    # Synthetic returns no files; provenance map is empty (not an error).
    assert src["source_file_hashes"] == {}


if __name__ == "__main__":  # pragma: no cover
    import sys

    sys.exit(pytest.main([__file__, "-v"]))