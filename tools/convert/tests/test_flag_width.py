"""Flag arrays keep the source width, and a bitfield keeps its own name.

Implements `SPEC-convert.md` rev U Resolved Decision #14.

Two defects are pinned here.

**1. The `uint8` truncation.** `converter.py` coerced every flag to
`uint8` on both the one-shot and the read-back path. SMAP's
`surface_flag` is a **12-bit** bitfield, so that cast silently discards
bits 8–11 — and the loss is invisible in the output, because the
surviving bits still look like entirely plausible flags. A reader
inspecting the store sees a valid array and has no way to know four
flags went missing. (This is the same class of bug as the `uint8`
contract this revision removed.)

**2. The `_flag` suffix collision.** Flags are classified by name
ending in `_flag`, which was reasonable when the only such array was
`<variable>_flag`. But SMAP's `surface_flag` is a **product layer** —
a description of ambient surface conditions, not a quality annotation
of `soil_moisture`. It happens to end in `_flag`, so the suffix rule
files it under flags, strips its name to `soil_moisture_flag`'s
namespace, and truncates it to 8 bits. The name would also assert a
relationship the product does not make: that the flag describes the
moisture retrieval.

The discriminator is therefore **not** the suffix. An array is a flag
annotation iff its stem is a data variable; `soil_moisture_flag`
(stem `soil_moisture`, a variable) is a flag, `surface_flag` (stem
`surface`, not a variable) is its own array.
"""

from __future__ import annotations

import numpy as np
import zarr
from next_qa4raster_convert.converter import _read_back
from next_qa4raster_convert.writer import write_dataset_zarr

N_T, N_P = 4, 3


def _flags12() -> np.ndarray:
    """A (T, N) uint16 array exercising **all 12 bits**.

    Every bit 0..11 is set somewhere, so a truncation to 8 bits loses
    four of them and cannot pass this test.
    """
    data = np.zeros((N_T, N_P), dtype=np.uint16)
    for bit in range(12):
        data[0, 0] |= np.uint16(1 << bit)
    data[1, 1] = 0b1111_1111_1111  # all 12 at once
    data[2, 2] = 0b1010_1010_1010
    return data


def _store(tmp_path, values, flags=None):
    out = tmp_path / "flags.zarr"
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(N_T, dtype=np.int64) * 86_400_000_000_000,
        lat=np.linspace(-80.0, 80.0, N_P, dtype=np.float64),
        lon=np.linspace(-170.0, 170.0, N_P, dtype=np.float64),
        gpi=np.arange(N_P, dtype=np.int64),
        values=values,
        flags=flags,
    )
    return out


def _all_bits_survived(arr: np.ndarray) -> bool:
    """True iff every one of the 12 bits is present in `arr`."""
    present = {int(b) for b in range(16) if np.any((arr & np.uint16(1 << b)) != 0)}
    return all(b in present for b in range(12))


class _Cfg:
    """Minimal stand-in for ConvertConfig.

    `_read_back` only consults the config for the idempotency sidecars
    and the ismn table, so a bare object is enough and keeps this test
    from depending on a full config parse.
    """

    short_name = "demo"
    ismn = None


def test_a_12_bit_flag_keeps_every_bit(tmp_path) -> None:
    """The truncation test. Fails loudly on a `uint8` cast."""
    flags = _flags12()
    out = _store(tmp_path, {"sm": np.zeros((N_T, N_P), np.float32)}, {"sm_flag": flags})

    assert zarr.open_group(str(out), mode="r")["sm_flag"].dtype == np.uint16, (
        "the writer must not narrow a flag; source width is the contract"
    )

    back = _read_back(out, _Cfg())
    got = back.flags["sm_flag"]
    assert got.dtype == np.uint16, f"read-back narrowed the flag to {got.dtype}"
    assert _all_bits_survived(got), (
        "bits 8-11 were lost; a uint8 cast truncates them invisibly"
    )
    np.testing.assert_array_equal(got, flags)


def test_a_genuine_8_bit_flag_is_unaffected(tmp_path) -> None:
    """The ordinary case must not move. uint8 in, uint8 out."""
    flags = np.array([[0, 1, 255], [7, 128, 0], [3, 4, 5], [6, 7, 8]], dtype=np.uint8)
    out = _store(tmp_path, {"sm": np.zeros((N_T, N_P), np.float32)}, {"sm_flag": flags})

    back = _read_back(out, _Cfg())
    assert back.flags["sm_flag"].dtype == np.uint8
    np.testing.assert_array_equal(back.flags["sm_flag"], flags)


def test_a_bitfield_keeps_its_own_name(tmp_path) -> None:
    """`surface_flag` is a product layer, not a quality annotation.

    It must not be renamed into the `<variable>_flag` namespace: that
    would both lose its identity and assert a relationship to
    `soil_moisture` that the product does not make.

    It reads back into ``flags``, not ``values``. This test previously
    asserted ``values`` on the strength of the name-based routing, but
    that conflated the naming question with the placement one. Reading
    back, the **dtype** decides: #13 makes every measurement float32 and
    # #14 keeps bitfields at source width, so a ``uint16`` array is a
    bitfield whatever it is called. `surface_flag` is one — and under
    rev U it arrives named ``surface_flag_am`` / ``surface_flag_pm``,
    which no suffix heuristic can classify at all.
    """
    surface = _flags12()
    out = _store(tmp_path, {"sm": np.zeros((N_T, N_P), np.float32), "surface_flag": surface})

    back = _read_back(out, _Cfg())
    assert "soil_moisture_flag" not in back.values
    assert "soil_moisture_flag" not in back.flags
    assert "surface_flag" in back.flags, (
        "a uint16 bitfield is flag-shaped on read-back regardless of its name"
    )
    assert "surface_flag" not in back.values
    got = back.flags["surface_flag"]
    assert got.dtype == np.uint16, "a bit pattern must not be routed through float"
    assert _all_bits_survived(got), "bits 8-11 were lost"


def test_the_variable_flag_slot_still_works(tmp_path) -> None:
    """The `<variable>_flag` suffix remains available and still means 'flag'.

    The fix must not abolish the convention — it must stop the *suffix
    alone* from deciding.
    """
    flags = _flags12()
    out = _store(
        tmp_path,
        {"sm": np.zeros((N_T, N_P), np.float32)},
        {"sm_flag": flags},
    )
    back = _read_back(out, _Cfg())
    assert "sm_flag" in back.flags, "a real <variable>_flag must still classify as a flag"
    assert "sm_flag" not in back.values
    assert back.flags["sm_flag"].dtype == np.uint16


def test_flags_are_never_normalised_to_float32(tmp_path) -> None:
    """Task 123's float-only rule must extend to flags.

    A bit pattern is not a number: routed through `f64` it would be
    reinterpreted, and SMAP's 12 bits would not survive a float32
    round trip either.
    """
    flags = _flags12()
    out = _store(tmp_path, {"sm": np.zeros((N_T, N_P), np.float32)}, {"sm_flag": flags})
    stored = zarr.open_group(str(out), mode="r")["sm_flag"]
    assert not np.issubdtype(stored.dtype, np.floating), (
        f"a flag array was written as {stored.dtype}; a bit pattern is not a number"
    )


def test_negative_control_a_uint8_cast_would_lose_bits() -> None:
    """Confirms the fixture can actually detect the loss.

    Without this, a fixture that quietly stopped using 12 bits would
    make every test above pass for the wrong reason.
    """
    flags = _flags12()
    truncated = flags.astype(np.uint8)
    assert truncated.dtype == np.uint8
    assert not _all_bits_survived(truncated), (
        "the uint8 truncation must be detectable by this file's own check"
    )
