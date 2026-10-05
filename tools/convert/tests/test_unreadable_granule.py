"""An unreadable granule is excluded from product metadata, not fatal.

**Why this file exists.** A 29 %-complete download on `F:` (the
2020.01.04 SMAP granule, 195 035 136 B against an expected
666 930 282 B) aborted a whole quarter's build. The reader recovered
correctly — it logged the failure, skipped the file, and would have
recorded it in `unreadable_files` — and then the *write* phase reopened
the same file to build `product_metadata.json` and re-raised the error
from there. The build died in a phase that had already decided the file
was unreadable.

The fix passes `unreadable` down so the metadata build skips the same
files the hashing walk already skipped (SPEC-convert.md rev U, amended
2026-09-26).

**What must stay true.** The fix must not become the blanket
`except OSError` that Task 127 rejected: a granule the reader had *not*
already flagged, which then fails to open, must still propagate. If it
did not, a corrupt granule would vanish from the manifest with nothing
recording that it was ever there.
"""

from pathlib import Path

import pytest
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.product_metadata import write_product_metadata


def _valid_h5(path: Path) -> Path:
    """A real (empty) HDF5 container, so h5py can actually open it.

    A file of junk bytes is *also* unopenable, which would make the
    "good" granule indistinguishable from the truncated one and let the
    first test pass for the wrong reason.
    """
    import h5py

    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w"):
        pass
    return path


def _unopenable(path: Path) -> Path:
    """Something h5py refuses — stands in for the truncated download."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89HDF\r\n\x1a\n truncated before the superblock")
    return path


def test_a_known_unreadable_granule_is_not_opened(tmp_path) -> None:
    """The whole point: the unreadable file is excluded, not opened."""
    good = _valid_h5(tmp_path / "good.h5")
    bad = _unopenable(tmp_path / "bad" / "truncated.h5")

    # Both would fail if opened; only `bad` is *known* unreadable. If the
    # exclusion were not applied this raises OSError.
    out = write_product_metadata(
        tmp_path / "store.zarr",
        [good, bad],
        reader_format="hdf5_smap",
        unreadable=[bad],
    )
    assert out is not None, "metadata was not written at all"
    assert out.exists()


def test_a_granule_the_reader_did_not_flag_still_propagates(tmp_path) -> None:
    """The guard rail. Without this, the fix is silent degradation."""
    good = _valid_h5(tmp_path / "good.h5")
    also_bad = _unopenable(tmp_path / "also_bad.h5")

    with pytest.raises((ConvertError, OSError, ValueError, RuntimeError)):
        write_product_metadata(
            tmp_path / "store.zarr",
            [good, also_bad],
            reader_format="hdf5_smap",
            unreadable=[],
        )


def test_every_granule_unreadable_writes_nothing(tmp_path) -> None:
    """Nothing left to describe means no file — not an empty one."""
    bad = _unopenable(tmp_path / "only" / "truncated.h5")
    out = write_product_metadata(
        tmp_path / "store.zarr",
        [bad],
        reader_format="hdf5_smap",
        unreadable=[bad],
    )
    assert out is None, "wrote a manifest with no granule behind it"
    assert not (tmp_path / "store.zarr" / ".q4r" / "product_metadata.json").exists()


def test_an_unsupported_format_is_still_gated(tmp_path) -> None:
    """rev U's format gate must survive the new parameter."""
    f = _valid_h5(tmp_path / "x.img")
    assert (
        write_product_metadata(
            tmp_path / "s.zarr", [f], reader_format="envi_bsq", unreadable=[f]
        )
        is None
    )


def test_exclusion_matches_equivalent_absolute_spellings(tmp_path) -> None:
    """`.resolve()` is what makes a redundant path segment still match.

    A *bare* relative path is deliberately not supported: resolving it
    would mean resolving against the process CWD, so the same argument
    could denote two different files depending on where convert was run
    from. Both lists carry absolute paths in practice, and the benefit
    `.resolve()` actually buys is that `a/sub/../b.h5` and `a/b.h5` are
    recognised as the same file.
    """
    good = _valid_h5(tmp_path / "good.h5")
    bad = _unopenable(tmp_path / "a" / "b.h5")
    roundabout = tmp_path / "a" / ".." / "a" / "b.h5"
    assert roundabout != bad, "the spelling should differ textually"

    out = write_product_metadata(
        tmp_path / "store.zarr",
        [str(good), str(bad)],
        reader_format="hdf5_smap",
        unreadable=[str(roundabout)],
    )
    assert out is not None
