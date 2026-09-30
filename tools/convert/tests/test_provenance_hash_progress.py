r"""Provenance hashing must be visible (SPEC-convert.md rev P).

Task 104. A full-year SMAP convert writes every data chunk and then
sits silent for ~95 min re-reading 246 GB of HDF5 to hash it. It looks
hung. It is not hung -- it is hashing, and nothing says so.

The cost model, measured on this machine (F: network-backed volume):

    one source file            674.2 MB
    first (cold) read          15.4 s  -> 42.7 MB/s
    second read                 1.5 s  -> 427.8 MB/s
    SHA-256 over 656 MB         1.5 s  -> ~428 MB/s
    8 files, 1 thread          117.5 s ->  43 MB/s
    8 files, 4 threads         123.2 s ->  42 MB/s

Two things follow, and only one of them is fixable here.

SHA-256 is nearly free. The cost is that hashing needs the *whole*
file while an HDF5-SMAP convert reads only a few subdatasets, so the
file is fetched a second time in full: 365 x 674 MB ~ 246 GB, and at
43 MB/s that is ~95 minutes against ~6 minutes of real conversion.

And the volume does not scale with concurrency -- 4 threads read at
exactly the same 42-43 MB/s as one. Parallelising the walk was
implemented, measured, and removed;
``TestTheWalkIsNotOversold`` records why, so nobody re-adds it on the
assumption that it helps.

So rev P reports the step. The 246 GB re-read itself is a change to
what provenance asserts and is deliberately out of scope.
"""

from __future__ import annotations

import inspect
import json
import logging
from pathlib import Path

import pytest

from next_qa4raster_convert import provenance, sidecars


def _make_files(root: Path, n: int, *, size: int = 4096) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        p = root / f"f{i:04d}.bin"
        p.write_bytes(bytes([i % 251]) * size)
        out.append(p)
    return out


class TestProgressIsReported:
    """A 95-minute step must never be indistinguishable from a hang."""

    def test_logs_file_count_and_bytes_before_hashing(self, tmp_path, caplog) -> None:
        src = tmp_path / "src"
        files = _make_files(src, 5)
        out = tmp_path / "hashed.zarr"

        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)

        announces = [
            r.getMessage() for r in caplog.records if "source_file_hashes" in r.getMessage()
        ]
        assert announces, caplog.text
        first = announces[0]
        assert "5 file" in first, first
        # Total bytes, so the operator can compute the expected runtime
        # rather than just being told to wait.
        assert "GB" in first, first

    def test_reports_progress_in_more_than_one_line_for_a_long_walk(self, tmp_path, caplog) -> None:
        """Progress must be periodic, not just a single start line.

        A start line alone still leaves the operator staring at a frozen
        screen for 95 minutes; that is the failure being fixed.
        """
        src = tmp_path / "src"
        # More files than the 64-file progress interval, so more than
        # one progress line is emitted.
        files = _make_files(src, 130)
        out = tmp_path / "hashed.zarr"

        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)

        progress = [r.getMessage() for r in caplog.records if "/130" in r.getMessage()]
        assert len(progress) >= 2, caplog.text
        assert any("elapsed" in m for m in progress), progress

    def test_progress_line_carries_a_time_estimate(self, tmp_path, caplog) -> None:
        """The operator's question is "wait or kill", which needs a time.

        A percentage answers "how far along" but not "how much longer",
        and those diverge badly on a slow volume: at 43 MB/s a full SMAP
        year is 95 minutes of looking at 3%.
        """
        src = tmp_path / "src"
        files = _make_files(src, 70)
        out = tmp_path / "hashed.zarr"

        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)

        msgs = [r.getMessage() for r in caplog.records if "/70" in r.getMessage()]
        assert msgs, caplog.text
        assert any("left" in m for m in msgs), msgs

    def test_cache_hit_run_still_announces_itself(self, tmp_path, caplog) -> None:
        """A second run does no hashing work, so it must say *that*."""
        src = tmp_path / "src"
        files = _make_files(src, 3)
        out = tmp_path / "hashed.zarr"
        sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)

        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)
        assert "cache hits" in caplog.text
        assert "nothing to read" in caplog.text

    def test_idempotency_off_announces_the_full_reread(self, tmp_path, caplog) -> None:
        """``idempotency: "off"`` is always a full re-read, so say so."""
        src = tmp_path / "src"
        files = _make_files(src, 3)
        out = tmp_path / "hashed.zarr"

        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            sidecars.source_file_hashes(str(src), root=out, idempotency="off", files=files)

        text = caplog.text
        assert "idempotency=off" in text
        assert "no cache will be written" in text

    def test_zero_length_walk_stays_quiet(self, tmp_path, caplog) -> None:
        """Nothing to hash should not produce a misleading progress line."""
        src = tmp_path / "src"
        src.mkdir()
        out = tmp_path / "hashed.zarr"
        with caplog.at_level("INFO", logger="next_qa4raster_convert.sidecars"):
            assert sidecars.source_file_hashes(str(src), root=out, idempotency="mtime") == (
                {},
                provenance.SCOPE_WHOLE_FILE,
            )
        assert "source_file_hashes" not in caplog.text


class TestTheWalkIsNotOversold:
    """Pin the measured reason there is no thread pool here."""

    def test_no_worker_count_is_claimed_or_configurable(self) -> None:
        """A `hash_workers` knob would invite re-tuning a settled question.

        Measured on the campaign volume: 1 thread = 117.5 s / 43 MB/s,
        4 threads = 123.2 s / 42 MB/s. The volume has a fixed bandwidth
        ceiling, so a concurrency knob there would be a promise the
        storage cannot keep. If this test fails, re-measure before
        assuming the old number still holds.
        """
        params = inspect.signature(sidecars.source_file_hashes).parameters
        assert "hash_workers" not in params, (
            "a concurrency knob was re-added; re-measure 1-vs-4 threads "
            "on the target volume before exposing it"
        )
        assert not hasattr(sidecars, "_HASH_WORKERS")


class TestProvenanceRecordUnchanged:
    """The *encoding* must not move, even though rev Q moved the shape.

    rev P was internal-only and left the sidecar contract alone. rev Q
    does change the contract — the value is now a member → digest map —
    but that was decided in the spec, not discovered here. What these
    tests hold is the part no revision is allowed to touch: a digest is
    still ``sha256:`` plus 64 hex characters, and it is still the digest
    of the bytes it claims to cover.
    """

    def test_schema_is_byte_identical_in_shape(self, tmp_path) -> None:
        src = tmp_path / "src"
        files = _make_files(src, 3)
        out = tmp_path / "hashed.zarr"
        hashes, scope = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=files
        )
        assert scope == provenance.SCOPE_WHOLE_FILE
        assert set(hashes) == {p.as_posix() for p in files}
        for v in hashes.values():
            (whole_file,) = v.values()
            assert list(v) == [provenance.WHOLE_FILE_MEMBER]
            assert whole_file.startswith("sha256:")
            assert len(whole_file) == len("sha256:") + 64

    def test_cache_round_trips_and_stays_valid(self, tmp_path) -> None:
        src = tmp_path / "src"
        files = _make_files(src, 4)
        out = tmp_path / "hashed.zarr"
        first, _ = sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)
        cache = out / ".q4r" / sidecars.HASH_CACHE_NAME
        assert cache.exists()
        assert json.loads(cache.read_text(encoding="utf-8"))

        second, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=files
        )
        assert first == second

    def test_changed_file_is_rehashed_not_trusted(self, tmp_path) -> None:
        """The cache is keyed on mtime+size, so an edit must invalidate."""
        src = tmp_path / "src"
        files = _make_files(src, 2)
        out = tmp_path / "hashed.zarr"
        before, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=files
        )
        target = files[0]
        target.write_bytes(b"different content entirely")
        after, _ = sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)
        assert after[target.as_posix()] != before[target.as_posix()]

    def test_visit_order_does_not_change_the_result(self, tmp_path) -> None:
        """The map is a pure function of the file set, not the order."""
        src = tmp_path / "src"
        files = _make_files(src, 12)
        a, _ = sidecars.source_file_hashes(
            str(src), root=tmp_path / "a.zarr", idempotency="off", files=files
        )
        b, _ = sidecars.source_file_hashes(
            str(src),
            root=tmp_path / "b.zarr",
            idempotency="off",
            files=list(reversed(files)),
        )
        assert a == b


class TestFailedHashDoesNotCorruptTheCache:
    def test_error_midway_publishes_no_cache(self, tmp_path, monkeypatch) -> None:
        """A half-finished walk must not publish a cache it cannot back up.

        The whole point of the cache is that a later run trusts it. If a
        walk that died on file 200 of 365 saved its partial results, the
        next run would read a cache that looks complete and is not.
        """
        src = tmp_path / "src"
        files = _make_files(src, 6)
        out = tmp_path / "fresh.zarr"

        real = provenance.hash_file
        calls = {"n": 0}

        def flaky(path: Path, **kw) -> dict[str, str]:
            calls["n"] += 1
            if calls["n"] == 3:
                raise OSError("simulated read failure mid-walk")
            return real(path, **kw)

        monkeypatch.setattr(provenance, "hash_file", flaky)
        with pytest.raises(OSError):
            sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)

        assert not (out / ".q4r" / sidecars.HASH_CACHE_NAME).exists()

    def test_a_failed_walk_does_not_damage_an_earlier_good_cache(
        self, tmp_path, monkeypatch
    ) -> None:
        src = tmp_path / "src"
        files = _make_files(src, 4)
        out = tmp_path / "hashed.zarr"
        first, _ = sidecars.source_file_hashes(str(src), root=out, idempotency="mtime", files=files)
        cache_path = out / ".q4r" / sidecars.HASH_CACHE_NAME
        good_cache = cache_path.read_text(encoding="utf-8")
        assert len(json.loads(good_cache)) == 4

        real = provenance.hash_file
        calls = {"n": 0}

        def flaky(path: Path, **kw) -> dict[str, str]:
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated read failure")
            return real(path, **kw)

        files[0].write_bytes(b"changed")
        extra = src / "extra.bin"
        extra.write_bytes(b"new file")
        monkeypatch.setattr(provenance, "hash_file", flaky)
        with pytest.raises(OSError):
            sidecars.source_file_hashes(
                str(src), root=out, idempotency="mtime", files=[*files, extra]
            )
        assert cache_path.read_text(encoding="utf-8") == good_cache
        assert first[files[1].as_posix()] == {"": sidecars._sha256(files[1])}


class TestTheCadenceIsNotCountOnly:
    """A count-only cadence is still a long silence over large files."""

    def test_reports_on_the_interval_with_few_files_done(self, monkeypatch, caplog) -> None:
        """The first progress line must not wait for file 64.

        A full SMAP year's 365 source files are ~658 MB each, so 64 of
        them is 42 GB -- about 16 minutes at this volume's 43 MB/s. With
        a count-only cadence the run prints its start line and then says
        nothing for 16 minutes, which is the failure rev P exists to
        prevent, just moved earlier. The live 2018 run is what showed it.
        """
        caplog.set_level(logging.INFO, logger="next_qa4raster_convert.sidecars")
        clock = [0.0]
        monkeypatch.setattr(sidecars.time, "monotonic", lambda: clock[0])

        rep = sidecars._ProgressReporter(total=365, total_bytes=365 * 658_000_000)

        for done in (1, 2):
            clock[0] += 0.5
            rep.tick(done, 658_000_000)
        assert not [r for r in caplog.records if "files," in r.getMessage()]

        clock[0] += 400.0
        rep.tick(3, 658_000_000)
        msgs = [r.getMessage() for r in caplog.records if "3/365" in r.getMessage()]
        assert msgs, caplog.text
        assert "left" in msgs[0]

    def test_completion_always_reports(self, monkeypatch, caplog) -> None:
        """A 2-file walk finishes inside one interval; it must still report."""
        caplog.set_level(logging.INFO, logger="next_qa4raster_convert.sidecars")
        clock = [0.0]
        monkeypatch.setattr(sidecars.time, "monotonic", lambda: clock[0])
        rep = sidecars._ProgressReporter(total=2, total_bytes=2000)
        clock[0] = 1.0
        rep.tick(1, 1000)
        assert not [r for r in caplog.records if "files," in r.getMessage()]
        clock[0] = 2.0
        rep.tick(2, 1000)
        assert [r for r in caplog.records if "2/2" in r.getMessage()]

    def test_does_not_spam_within_one_interval(self, monkeypatch, caplog) -> None:
        """The interval must bound the rate, not merely add a first tick."""
        clock = [0.0]
        monkeypatch.setattr(sidecars.time, "monotonic", lambda: clock[0])
        rep = sidecars._ProgressReporter(total=100, total_bytes=100_000)
        for done in range(1, 21):
            clock[0] += 0.1  # 2 s total, well inside one 120 s interval
            rep.tick(done, 1000)
        assert not [r for r in caplog.records if "files," in r.getMessage()]


class TestDurationFormatting:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [(0, "0s"), (45, "45s"), (90, "1m 30s"), (3600, "1h 00m"), (5700, "1h 35m")],
    )
    def test_humanise(self, seconds, expected) -> None:
        assert sidecars._humanise(seconds) == expected

    def test_unknown_rate_is_honest_not_wrong(self) -> None:
        """A zero elapsed time must not render a confident "0s left"."""
        assert "unknown" in sidecars._humanise(float("inf"))
