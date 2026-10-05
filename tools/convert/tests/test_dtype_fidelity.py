"""Data arrays are written as ``float32``; coordinates stay ``float64``.

Implements `SPEC-convert.md` rev U Resolved Decision #13 and
`ADR-0046`. `convert` writes uniform ``float32`` data arrays, with
coordinates and ids exempt at ``float64`` / ``int64``.

The exemption is the part worth pinning. It exists because
`src/next_qa4raster/align/writer.py:81` compares ``lat`` / ``lon``
**bit-identically** between datasets. SMAP ships ``float32``
coordinates; storing them as ``float32`` would fail every SMAP x
NSMC / FY-3 pair's grid check, so the coordinate rule is independent of
the data rule and has to be asserted separately.

The **ordering** rule is asserted in ``test_archive_reader_parity.py``
(Task 124), not here: dtype normalisation happens in the writer, after
any reader-level sentinel mapping has already run, so it cannot rewrite
genuine integers into NaN. This module asserts the dtype itself.
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr
from next_qa4raster_convert.writer import write_dataset_zarr

N_T, N_P = 12, 5


def _signal(dtype) -> np.ndarray:
    """A (T, N) array with values that are exactly float32-representable.

    The values are rounded through float32 *before* being cast to
    `dtype`. That matters for the float64 case: without it, the stored
    f64 values would carry precision the f32 case cannot hold, and
    asserting value equality between the two would be asserting
    something false rather than testing the dtype contract.
    """
    raw = np.linspace(0.1, 0.9, N_T * N_P, dtype=np.float32).reshape(N_T, N_P)
    return raw.astype(dtype)


def _write(tmp_path, data_dtype, *, name="sm"):
    out = tmp_path / f"store_{data_dtype.__name__}"
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(N_T, dtype=np.int64) * 86_400_000_000_000,
        lat=np.linspace(-80.0, 80.0, N_P, dtype=np.float64),
        lon=np.linspace(-170.0, 170.0, N_P, dtype=np.float64),
        gpi=np.arange(N_P, dtype=np.int64),
        values={name: _signal(data_dtype)},
    )
    return zarr.open_group(str(out), mode="r")


@pytest.mark.parametrize("source", [np.float32, np.float64])
def test_data_array_lands_as_float32(tmp_path, source):
    """Whatever width the reader hands us, the store holds float32.

    Both cases matter: `geo_raster_file` already produces float32, but
    `ismn_stm` and `samples` genuinely produce float64 and must not be
    a way to reintroduce float64 data arrays.
    """
    root = _write(tmp_path, source)
    assert root["sm"].dtype == np.float32, (
        f"data array dtype is {root['sm'].dtype} for a {source.__name__} input; "
        "SPEC-convert.md rev U #13 requires float32"
    )


def test_values_survive_the_narrowing(tmp_path):
    """float32 is a narrowing cast, so values must still match.

    Guards the opposite failure: a test that only checked ``dtype`` would
    pass even if the writer truncated or reordered the data on its way
    to the store.
    """
    root = _write(tmp_path, np.float64)
    written = root["sm"][:]
    expected = _signal(np.float64).astype(np.float32)
    np.testing.assert_array_equal(written, expected)


def test_coordinates_stay_float64_and_ids_stay_int64(tmp_path):
    """The exemption, pinned.

    `align` compares `lat` / `lon` bit-identically, so the data rule
    must not leak into the coordinate arrays — even when the *source*
    handed us float32 coordinates, which is exactly the SMAP case.
    """
    root = _write(tmp_path, np.float32)
    assert root["lat"].dtype == np.float64, "lat must stay float64 for align's bit-identical check"
    assert root["lon"].dtype == np.float64, "lon must stay float64 for align's bit-identical check"
    assert root["gpi"].dtype == np.int64, "gpi must stay int64"
    assert root["time"].dtype == np.int64, "time must stay int64"


def test_float32_source_coordinates_are_widened_not_truncated(tmp_path):
    """The SMAP case specifically.

    SMAP ships `latitude` / `longitude` as float32. If the writer
    honoured the source width for coordinates, every SMAP x NSMC / FY-3
    pair would fail the grid check in `align/writer.py:81` — a failure
    that would surface much later, as a validation run that cannot pair
    at all, with no obvious link back to a dtype decision here.
    """
    out = tmp_path / "smap_like"
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(N_T, dtype=np.int64) * 86_400_000_000_000,
        # Deliberately float32, as SMAP's EASE-Grid coordinates are.
        lat=np.linspace(-80.0, 80.0, N_P, dtype=np.float32),
        lon=np.linspace(-170.0, 170.0, N_P, dtype=np.float32),
        gpi=np.arange(N_P, dtype=np.int64),
        values={"sm": _signal(np.float32)},
    )
    root = zarr.open_group(str(out), mode="r")
    assert root["sm"].dtype == np.float32, "data stays float32"
    assert root["lat"].dtype == np.float64, (
        "SMAP's float32 coordinates must be widened to float64, not stored as float32"
    )
    assert root["lon"].dtype == np.float64, (
        "SMAP's float32 coordinates must be widened to float64, not stored as float32"
    )


def test_nan_no_data_survives(tmp_path):
    """NaN is the missing-data marker and must not be sanitised away.

    If normalisation were implemented as a non-finite filter rather than
    a cast, this is the test that would catch it.
    """
    out = tmp_path / "with_nan"
    values = _signal(np.float64)
    values[0, 0] = np.nan
    values[3, 2] = np.nan
    write_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(N_T, dtype=np.int64) * 86_400_000_000_000,
        lat=np.linspace(-80.0, 80.0, N_P, dtype=np.float64),
        lon=np.linspace(-170.0, 170.0, N_P, dtype=np.float64),
        gpi=np.arange(N_P, dtype=np.int64),
        values={"sm": values},
    )
    root = zarr.open_group(str(out), mode="r")
    arr = root["sm"][:]
    assert np.isnan(arr[0, 0]) and np.isnan(arr[3, 2]), "NaN no-data markers must survive"
    assert np.isfinite(arr).sum() == values.size - 2
