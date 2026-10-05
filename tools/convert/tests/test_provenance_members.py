r"""Provenance hashes the members the reader read (SPEC-convert.md rev Q).

Task 105, following Task 104. The whole-file hash cost a full SMAP year
5 562 s (92.7 min) to assert something about 94% of each file that the
convert never opened. Measured on one 2018 source file:

    Soil_Moisture_Retrieval_Data_AM/soil_moisture   (1624, 3856)  25.0 MB
    Soil_Moisture_Retrieval_Data_AM/retrieval_qual_flag (1624,3856) 12.5 MB
    ---------------------------------------------------------------
    read by the convert                                          37.6 MB
                                                                  = 5.6%

The bytes are not read twice, so no I/O restructuring recovers them.
The lever is asserting less, and these tests pin exactly how much less
-- and make sure it is never *silently* less.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from next_qa4raster_convert import provenance, sidecars

h5py = pytest.importorskip("h5py")
np = pytest.importorskip("numpy")


def _h5(path: Path, members: dict[str, tuple[tuple[int, ...], object, object]]) -> Path:
    """Write a small HDF5 file with the given datasets."""
    with h5py.File(path, "w") as f:
        for name, (_shape, dtype, data) in members.items():
            f.create_dataset(name, data=np.array(data, dtype=dtype))
    return path


class TestMemberHashing:
    def test_hashes_each_named_member(self, tmp_path) -> None:
        p = _h5(
            tmp_path / "a.h5",
            {
                "g/sm": ((2, 2), np.float32, [[1.0, 2.0], [3.0, 4.0]]),
                "g/qual": ((2, 2), np.uint16, [[5, 6], [7, 8]]),
            },
        )
        got = provenance.hash_hdf5_members(p, ["g/sm", "g/qual"])
        assert set(got) == {"g/sm", "g/qual"}
        assert all(v.startswith("sha256:") for v in got.values())

    def test_digest_is_stable_across_calls(self, tmp_path) -> None:
        p = _h5(tmp_path / "a.h5", {"g/sm": ((3,), np.float32, [1.0, 2.0, 3.0])})
        a = provenance.hash_hdf5_members(p, ["g/sm"])
        b = provenance.hash_hdf5_members(p, ["g/sm"])
        assert a == b

    def test_changed_data_changes_the_digest(self, tmp_path) -> None:
        p = tmp_path / "a.h5"
        _h5(p, {"g/sm": ((3,), np.float32, [1.0, 2.0, 3.0])})
        before = provenance.hash_hdf5_members(p, ["g/sm"])
        _h5(p, {"g/sm": ((3,), np.float32, [1.0, 2.0, 4.0])})
        assert provenance.hash_hdf5_members(p, ["g/sm"]) != before

    def test_shape_is_part_of_the_preimage(self, tmp_path) -> None:
        """A reinterpretation of the same bytes must not collide."""
        a = _h5(tmp_path / "a.h5", {"g/sm": ((4,), np.uint8, [1, 2, 3, 4])})
        b = _h5(tmp_path / "b.h5", {"g/sm": ((2, 2), np.uint8, [[1, 2], [3, 4]])})
        assert provenance.hash_hdf5_members(a, ["g/sm"]) != provenance.hash_hdf5_members(
            b, ["g/sm"]
        )

    def test_dtype_is_part_of_the_preimage(self, tmp_path) -> None:
        """float32 and uint32 over the same bytes are different data."""
        a = _h5(tmp_path / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        b = _h5(tmp_path / "b.h5", {"g/sm": ((2,), np.uint32, [1, 2])})
        assert provenance.hash_hdf5_members(a, ["g/sm"]) != provenance.hash_hdf5_members(
            b, ["g/sm"]
        )

    def test_endianness_does_not_depend_on_the_host(self, tmp_path) -> None:
        """The digest must be byte-order stable, not native-order stable."""
        p = tmp_path / "a.h5"
        with h5py.File(p, "w") as f:
            f.create_dataset("g/sm", data=np.array([1.0, 2.0], dtype="<f4"))
        native = provenance.hash_hdf5_members(p, ["g/sm"])
        with h5py.File(p, "w") as f:
            f.create_dataset("g/sm", data=np.array([1.0, 2.0], dtype=">f4"))
        big = provenance.hash_hdf5_members(p, ["g/sm"])
        # Same numbers, opposite storage order: the *values* are identical,
        # so the canonical little-endian pre-image must agree.
        assert native == big

    def test_missing_member_raises(self, tmp_path) -> None:
        p = _h5(tmp_path / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        with pytest.raises(KeyError):
            provenance.hash_hdf5_members(p, ["g/absent"])


class TestScopeIsAllOrNothing:
    """A mixed record must never be labelled as the stronger guarantee."""

    def test_members_given_yields_read_members_scope(self, tmp_path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        f = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        hashes, scope = sidecars.source_file_hashes(
            str(src),
            root=tmp_path / "out.zarr",
            idempotency="mtime",
            files=[f],
            members={f.resolve().as_posix(): ["g/sm"]},
            fmt="hdf5_smap",
        )
        assert scope == provenance.SCOPE_READ_MEMBERS
        assert hashes[f.resolve().as_posix()]["g/sm"].startswith("sha256:")

    def test_no_members_falls_back_to_whole_file(self, tmp_path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        p = src / "a.bin"
        p.write_bytes(b"x" * 64)
        hashes, scope = sidecars.source_file_hashes(
            str(src), root=tmp_path / "out.zarr", idempotency="mtime", files=[p]
        )
        assert scope == provenance.SCOPE_WHOLE_FILE
        assert hashes[p.resolve().as_posix()] == {"": provenance.hash_whole_file(p)}

    def test_one_file_without_members_forces_whole_file_for_all(self, tmp_path) -> None:
        """The fallback is global, not per-file, and must be visible."""
        src = tmp_path / "src"
        src.mkdir()
        good = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        bad = src / "b.bin"
        bad.write_bytes(b"y" * 64)
        hashes, scope = sidecars.source_file_hashes(
            str(src),
            root=tmp_path / "out.zarr",
            idempotency="mtime",
            files=[good, bad],
            members={good.resolve().as_posix(): ["g/sm"]},
        )
        assert scope == provenance.SCOPE_WHOLE_FILE
        # The member-hashed file must NOT keep its narrow digest, or the
        # record would be mixed while claiming to be uniform.
        assert hashes[good.resolve().as_posix()] == {"": provenance.hash_whole_file(good)}

    def test_empty_member_list_is_treated_as_no_members(self, tmp_path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        p = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        _, scope = sidecars.source_file_hashes(
            str(src),
            root=tmp_path / "out.zarr",
            idempotency="mtime",
            files=[p],
            members={p.resolve().as_posix(): []},
        )
        assert scope == provenance.SCOPE_WHOLE_FILE


class TestUnreadableFilesAreExcluded:
    """rev R: a file that yielded no data must not downgrade the record.

    SMAP 2020.01.04 is truncated at 186 MB of 667 MB. Under rev Q that
    one file downgraded the whole year to `whole_file` and the run
    announced 241.51 GB with 12 h remaining.
    """

    def test_unreadable_file_is_not_hashed_and_scope_survives(self, tmp_path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        good = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        bad = src / "b.h5"
        bad.write_bytes(b"truncated")
        out = tmp_path / "o.zarr"

        hashes, scope = sidecars.source_file_hashes(
            str(src),
            root=out,
            idempotency="mtime",
            files=[good, bad],
            members={good.resolve().as_posix(): ["g/sm"]},
            fmt="hdf5_smap",
            unreadable=[bad],
        )
        assert scope == provenance.SCOPE_READ_MEMBERS
        assert set(hashes) == {good.resolve().as_posix()}

    def test_unreadable_file_is_reported_separately(self, tmp_path) -> None:
        """The omission must be visible, not inferred from a smaller map."""
        from .conftest import make_synthetic_config

        src = tmp_path / "src"
        src.mkdir()
        good = src / "a.bin"
        good.write_bytes(b"ok")
        bad = src / "b.bin"
        bad.write_bytes(b"truncated")

        out = tmp_path / "o.zarr"
        cfg = make_synthetic_config(out)
        sidecars.write_sidecars(
            out,
            cfg,
            n_pixels=4,
            n_timesteps=1,
            converter_version="test",
            files=[good, bad],
            unreadable=[bad],
        )
        src_json = json.loads((out / ".q4r" / "source.json").read_text(encoding="utf-8"))
        assert src_json["unreadable_files"] == [bad.resolve().as_posix()]
        assert bad.resolve().as_posix() not in src_json["source_file_hashes"]

    def test_field_is_present_even_when_empty(self, tmp_path) -> None:
        from .conftest import make_synthetic_config

        out = tmp_path / "o.zarr"
        cfg = make_synthetic_config(out)
        sidecars.write_sidecars(out, cfg, n_pixels=4, n_timesteps=1, converter_version="test")
        src_json = json.loads((out / ".q4r" / "source.json").read_text(encoding="utf-8"))
        assert src_json["unreadable_files"] == []

    def test_read_result_defaults_to_no_unreadable_files(self) -> None:
        from next_qa4raster_convert.readers.base import ReadResult

        assert ReadResult(times=[]).unreadable is None

    def test_mixed_scope_still_falls_back(self, tmp_path) -> None:
        """rev R must not weaken the rule that still applies.

        Excluding *unreadable* files is fine. A file that WAS read but
        cannot report its members is a different failure, and the record
        still has to say `whole_file`.
        """
        src = tmp_path / "src"
        src.mkdir()
        a = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        b = _h5(src / "b.h5", {"g/sm": ((2,), np.float32, [3.0, 4.0])})
        _, scope = sidecars.source_file_hashes(
            str(src),
            root=tmp_path / "o.zarr",
            idempotency="mtime",
            files=[a, b],
            members={a.resolve().as_posix(): ["g/sm"]},  # b contributes nothing
            fmt="hdf5_smap",
        )
        assert scope == provenance.SCOPE_WHOLE_FILE


class TestSchemaShape:
    def test_values_are_always_dicts(self, tmp_path) -> None:
        """Uniform shape across scopes; the `""` key is the whole-file case."""
        src = tmp_path / "src"
        src.mkdir()
        p = src / "a.bin"
        p.write_bytes(b"z" * 16)
        hashes, _ = sidecars.source_file_hashes(
            str(src), root=tmp_path / "o.zarr", idempotency="mtime", files=[p]
        )
        (only,) = hashes.values()
        assert isinstance(only, dict)
        assert list(only) == [""]

    def test_written_source_json_records_the_scope(self, tmp_path) -> None:
        """The scope must reach the artefact, not just the return value.

        A consumer reading a store has no other way to tell which
        guarantee its provenance satisfies.
        """
        from .conftest import make_synthetic_config

        cfg = make_synthetic_config(tmp_path / "out.zarr")
        sidecars.write_sidecars(
            tmp_path / "out.zarr",
            cfg,
            n_pixels=4,
            n_timesteps=1,
            converter_version="test",
        )
        src = json.loads(
            (tmp_path / "out.zarr" / ".q4r" / "source.json").read_text(encoding="utf-8")
        )
        assert src["hash_scope"] == provenance.SCOPE_WHOLE_FILE
        assert all(isinstance(v, dict) for v in src["source_file_hashes"].values())

    def test_read_result_default_has_no_members(self) -> None:
        from next_qa4raster_convert.readers.base import ReadResult

        r = ReadResult(times=[])
        assert r.members is None


class TestCacheStillWorks:
    def test_member_digests_round_trip_through_the_cache(self, tmp_path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        p = _h5(src / "a.h5", {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        out = tmp_path / "o.zarr"
        first, _ = sidecars.source_file_hashes(
            str(src),
            root=out,
            idempotency="mtime",
            files=[p],
            members={p.resolve().as_posix(): ["g/sm"]},
        )
        second, _ = sidecars.source_file_hashes(
            str(src),
            root=out,
            idempotency="mtime",
            files=[p],
            members={p.resolve().as_posix(): ["g/sm"]},
        )
        assert first == second
        cache = out / ".q4r" / sidecars.HASH_CACHE_NAME
        assert json.loads(cache.read_text(encoding="utf-8"))

    def test_changing_a_member_invalidates_the_cached_digest(self, tmp_path) -> None:
        """A changed file must re-hash.

        The cache is keyed on a **fingerprint** of `st_mtime_ns` and
        `st_size` (`sidecars.py:200-219`), so "the file changed" is not
        what this test gets to assert on its own — it must first
        establish that the *fingerprint* changed.

        It previously relied on the rewrite happening to land in a later
        mtime tick, which it usually did and occasionally did not, so
        the test failed roughly one full-suite run in three. Same byte
        count, so `st_size` could not break the tie. The precondition is
        now set explicitly with `os.utime`, and asserted, so a failure
        here means the cache is wrong rather than that the clock moved
        too little.
        """
        src = tmp_path / "src"
        src.mkdir()
        p = src / "a.h5"
        _h5(p, {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        out = tmp_path / "o.zarr"
        members = {p.resolve().as_posix(): ["g/sm"]}
        before, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=[p], members=members
        )
        fingerprint_before = p.stat().st_mtime_ns

        _h5(p, {"g/sm": ((2,), np.float32, [9.0, 9.0])})
        # Guarantee the fingerprint moved, rather than hoping it did.
        stamp = fingerprint_before + 1_000_000_000
        os.utime(p, ns=(stamp, stamp))
        assert p.stat().st_mtime_ns != fingerprint_before, (
            "precondition: the fingerprint must differ, or this test is "
            "measuring the clock rather than the cache"
        )

        after, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=[p], members=members
        )
        assert after != before

    def test_an_unchanged_fingerprint_serves_the_stale_digest(self, tmp_path) -> None:
        """Documents the fingerprint's limit, which was previously untested.

        If a file is rewritten to the **same size** and its mtime is put
        back, the fingerprint is identical and the cache is a hit — so
        the recorded digest describes content that no longer exists.

        This is inherent to `idempotency="mtime"`, which exists to avoid
        re-hashing terabytes, and `idempotency="off"` is the escape
        hatch. It is pinned here because the failure is otherwise
        invisible: provenance would confidently record a digest of the
        old bytes. The test makes the boundary a stated fact instead of
        an accident someone rediscovers.
        """
        src = tmp_path / "src"
        src.mkdir()
        p = src / "a.h5"
        _h5(p, {"g/sm": ((2,), np.float32, [1.0, 2.0])})
        out = tmp_path / "o.zarr"
        members = {p.resolve().as_posix(): ["g/sm"]}
        before, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=[p], members=members
        )

        fingerprint = p.stat().st_mtime_ns
        _h5(p, {"g/sm": ((2,), np.float32, [9.0, 9.0])})
        os.utime(p, ns=(fingerprint, fingerprint))  # same size, same mtime

        after, _ = sidecars.source_file_hashes(
            str(src), root=out, idempotency="mtime", files=[p], members=members
        )
        assert after == before, (
            "if this changed, the cache started re-hashing on content alone — "
            "which would be a performance regression on the 92.7-minute "
            "whole-file hash this design exists to avoid (see the module docstring)"
        )
