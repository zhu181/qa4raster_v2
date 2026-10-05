r"""Chunked column gather on the ``land_pixel_id`` path (SPEC-align.md rev D).

Task 99. Rev C computes the reference-column -> comparison-column index
and then reads the **entire** comparison array before subsetting it, so
a point reference pays for a full raster: 4.70 GB to score 2 877 ISMN
sensors against NSMC 2017. Rev D reads only the column-chunks the index
points at.

The saving is only observable if the fixtures make it observable, and
that is the trap this module is written around: the pre-existing
``_make_stores`` fixtures fill the comparison with a constant ``2.0``,
so every column holds identical data and *no* mis-mapped column can ever
fail an assertion. Every fixture here therefore gives each comparison
column a distinct, recognisable value.
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr

from next_qa4raster.align.writer import (
    SPATIAL_MODE_LAND_PIXEL_ID,
    _gather_columns,
    _n_column_chunks,
    _resolve_spatial_columns,
    write_aligned_pair,
)

NS = 3_600_000_000_000
#: Wide enough that ``_make_zarr``'s ``(min(T, 365), min(N, 256))``
#: chunking actually splits the column axis, which is what makes the
#: gather path -- rather than a single-slice read -- the one under test.
N_CMP = 600
CHUNK_COLS = 256


def _col_marks(n_cols: int, n_time: int = 3) -> np.ndarray:
    """``(T, N)`` where every column carries its own index.

    Column ``c`` holds ``c + 0.25``, so a column picked up by mistake is
    visible in the result instead of hiding inside a run of equal values.
    """
    return np.repeat((np.arange(n_cols) + 0.25).reshape(1, -1), n_time, axis=0).astype(np.float64)


def _pair(write_zarr, open_group, tmp_path, ref_ids, cmp_ids, *, n_cmp=N_CMP, same_grid=False):
    """A point-reference / raster-comparison pair with distinct values."""
    t = np.array([0, NS, 2 * NS], dtype="int64")
    n_ref = len(ref_ids)
    ref_vals = np.arange(n_ref, dtype=np.float64).reshape(1, -1).repeat(t.size, axis=0)
    ref = write_zarr(
        time_ns=t,
        lat=np.arange(n_ref, dtype=np.float64) + 0.5,
        lon=np.zeros(n_ref, dtype=np.float64),
        gpi=np.arange(n_ref, dtype=np.int64),
        values=ref_vals,
        land_pixel_id=np.asarray(ref_ids, dtype=np.int64),
    )
    # A different lat/lon grid on the comparison side is what forces the
    # id join; ``same_grid`` exercises the positional path instead.
    lat_cmp = (
        np.zeros(n_cmp, dtype=np.float64)
        if same_grid
        else (np.arange(n_cmp, dtype=np.float64) + 100.0)
    )
    cmp_path = write_zarr(
        time_ns=t,
        lat=lat_cmp,
        lon=np.zeros(n_cmp, dtype=np.float64),
        gpi=np.arange(n_cmp, dtype=np.int64),
        values=_col_marks(n_cmp),
        land_pixel_id=np.asarray(cmp_ids, dtype=np.int64),
    )
    return open_group(ref), open_group(cmp_path), t


class TestGatherColumnsUnit:
    """``_gather_columns`` in isolation."""

    def test_returns_requested_columns_in_given_order(self, tmp_path) -> None:
        arr = zarr.create_array(
            store=str(tmp_path / "a.zarr"),
            shape=(3, 600),
            chunks=(3, CHUNK_COLS),
            dtype="float64",
        )
        data = _col_marks(600)
        arr[:] = data

        need = np.array([0, 3, 255, 256, 599], dtype=np.int64)
        got = _gather_columns(arr, need)
        assert got.shape == (3, 5)
        # Bit-identical, not approximate: the whole point of reading
        # chunk-at-a-time is that the bytes are the same bytes.
        assert got.tobytes() == data[:, need].tobytes()

    def test_spans_multiple_chunks_and_keeps_order(self, tmp_path) -> None:
        arr = zarr.create_array(
            store=str(tmp_path / "b.zarr"),
            shape=(3, 600),
            chunks=(3, CHUNK_COLS),
            dtype="float64",
        )
        data = _col_marks(600)
        arr[:] = data

        # Deliberately unsorted-looking across chunk boundaries, and
        # including the final partial chunk.
        need = np.array([511, 0, 300, 2, 599], dtype=np.int64)
        assert _gather_columns(arr, need).tobytes() == data[:, need].tobytes()

    def test_preserves_dtype_for_integer_flags(self, tmp_path) -> None:
        arr = zarr.create_array(
            store=str(tmp_path / "c.zarr"),
            shape=(2, 600),
            chunks=(2, CHUNK_COLS),
            dtype="uint8",
        )
        data = (np.arange(600, dtype=np.uint8).reshape(1, -1)).repeat(2, axis=0)
        arr[:] = data
        need = np.array([1, 200, 500], dtype=np.int64)
        got = _gather_columns(arr, need)
        assert got.dtype == np.uint8
        assert got.tobytes() == data[:, need].tobytes()

    def test_column_chunk_count(self, tmp_path) -> None:
        arr = zarr.create_array(
            store=str(tmp_path / "d.zarr"),
            shape=(3, 600),
            chunks=(3, CHUNK_COLS),
            dtype="float64",
        )
        # 600 / 256 -> 3 chunks, the last one partial.
        assert _n_column_chunks(arr) == 3


class TestGatheredPairIsCorrect:
    """End-to-end through ``write_aligned_pair``."""

    def test_each_reference_column_takes_its_matched_comparison_column(
        self, write_zarr, open_group, tmp_path
    ) -> None:
        cmp_ids = np.arange(1000, 1000 + N_CMP, dtype=np.int64)
        # 5 reference stations, scattered across the comparison grid, and
        # deliberately out of comparison-column order so an accidental
        # positional read cannot coincide with the right answer.
        wanted_cols = [500, 3, 42, 599, 257]
        ref_ids = cmp_ids[wanted_cols]

        ref, cmp, _t = _pair(write_zarr, open_group, tmp_path, ref_ids, cmp_ids)
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(ref, cmp, out, "soil_moisture", "soil_moisture", 24.0)

        got = np.asarray(zarr.open_group(out, mode="r")["comparison"][:])
        expect = _col_marks(N_CMP)[:, wanted_cols]
        assert got.shape == expect.shape
        assert got.tobytes() == expect.tobytes()

    def test_gather_is_actually_taken_on_a_sparse_pair(
        self, write_zarr, open_group, tmp_path
    ) -> None:
        """Guard against the tests passing without exercising the new path.

        If the gate ever stops firing -- say a future refactor changes
        the chunk math -- every correctness test above would still pass
        while testing the old full-read code, and the 4.70 GB regression
        would return unnoticed.
        """
        cmp_ids = np.arange(1000, 1000 + N_CMP, dtype=np.int64)
        ref_ids = cmp_ids[[7, 8, 9]]
        ref, cmp, _t = _pair(write_zarr, open_group, tmp_path, ref_ids, cmp_ids)

        cmp_col, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == SPATIAL_MODE_LAND_PIXEL_ID

        need = np.unique(cmp_col[cmp_col >= 0])
        assert need.size == 3
        arr = cmp["soil_moisture"]
        assert need.size < arr.shape[1]
        touched = np.unique(need // int(arr.chunks[1])).size
        assert touched < _n_column_chunks(arr), "gather gate would not fire"

    def test_unmatched_reference_column_stays_nan(self, write_zarr, open_group, tmp_path) -> None:
        """Regression for the sentinel bug this change nearly shipped.

        Re-expressing the spatial index against gathered columns must
        keep ``-1`` for unmatched references. Mapping it through
        ``searchsorted`` would hand those columns whatever sits at
        gathered position 0 -- a real pixel's data, silently.
        """
        cmp_ids = np.arange(1000, 1000 + N_CMP, dtype=np.int64)
        # Three of four match; the last id is absent from the comparison.
        ref_ids = np.array([cmp_ids[10], cmp_ids[400], 777_777, cmp_ids[5]], dtype=np.int64)

        ref, cmp, _t = _pair(write_zarr, open_group, tmp_path, ref_ids, cmp_ids)
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(ref, cmp, out, "soil_moisture", "soil_moisture", 24.0)

        got = np.asarray(zarr.open_group(out, mode="r")["comparison"][:])
        marks = _col_marks(N_CMP)
        # The matched columns carry their own comparison column's value.
        assert got[0, 0] == marks[0, 10]
        assert got[0, 1] == marks[0, 400]
        assert got[0, 3] == marks[0, 5]
        # The unmatched one is NaN on every row, not a neighbour's value.
        assert np.isnan(got[:, 2]).all()
        # And specifically not column 0 of the gathered subset, which is
        # comparison column 5 here.
        assert got[0, 2] != marks[0, 5] or np.isnan(got[0, 2])

    def test_identical_grid_path_is_unaffected(self, write_zarr, open_group, tmp_path) -> None:
        """The positional path must still read in one call.

        With every reference column mapping to itself, ``need`` is every
        comparison column, so the gate cannot fire. This test pins the
        *result*; the memory behaviour is what the gate is for and is
        covered by the arithmetic above.
        """
        n = 40
        t = np.array([0, NS], dtype="int64")
        values = _col_marks(n, n_time=t.size)
        ref = write_zarr(
            time_ns=t,
            lat=np.arange(n, dtype=np.float64),
            lon=np.zeros(n, dtype=np.float64),
            gpi=np.arange(n, dtype=np.int64),
            values=values,
            land_pixel_id=np.arange(n, dtype=np.int64),
        )
        cmp_path = write_zarr(
            time_ns=t,
            lat=np.arange(n, dtype=np.float64),
            lon=np.zeros(n, dtype=np.float64),
            gpi=np.arange(n, dtype=np.int64),
            values=values,
            land_pixel_id=np.arange(n, dtype=np.int64),
        )
        ref_g, cmp_g = open_group(ref), open_group(cmp_path)
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(ref_g, cmp_g, out, "soil_moisture", "soil_moisture", 24.0)
        got = np.asarray(zarr.open_group(out, mode="r")["comparison"][:])
        assert got.tobytes() == values.tobytes()


@pytest.mark.parametrize("n_ref", [1, 2, 17, 33])
def test_clustered_and_spread_neighbours_agree(write_zarr, open_group, tmp_path, n_ref) -> None:
    """Whatever the column layout, the answer is the matched columns.

    Sweeping the reference size walks from fully clustered (neighbouring
    columns, one chunk) to spread (every column in its own chunk), which
    is where a chunk-boundary off-by-one would show up.
    """
    cmp_ids = np.arange(1000, 1000 + N_CMP, dtype=np.int64)
    wanted = (np.arange(n_ref) * (N_CMP // n_ref)).astype(np.int64)
    wanted = np.unique(wanted)[:n_ref]
    ref_ids = cmp_ids[wanted]

    ref, cmp, _t = _pair(write_zarr, open_group, tmp_path, ref_ids, cmp_ids)
    out = tmp_path / f"aligned_{n_ref}.zarr"
    write_aligned_pair(ref, cmp, out, "soil_moisture", "soil_moisture", 24.0)

    got = np.asarray(zarr.open_group(out, mode="r")["comparison"][:])
    assert got.tobytes() == _col_marks(N_CMP)[:, wanted].tobytes()
