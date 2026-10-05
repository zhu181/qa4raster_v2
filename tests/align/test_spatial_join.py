"""Unit + integration tests for spatial identity resolution.

Task 57 (``spatial_index``, the pure helper) is covered here; Tasks
58–61 append the mode-detection, write-path, regression, and
point-vs-raster integration cases to this same file.

The contract under test is ``SPEC-align.md`` rev C § "Spatial identity
resolution: the algorithm" (per ADR-0036): an **exact** integer join on
``land_pixel_id``, order-agnostic on both sides, with ``-1`` marking a
reference id that has no counterpart. It is deliberately *not* a
nearest-neighbour search — the id was already resolved to a pixel by
``convert``, and re-deriving it here could silently disagree with the
recorded answer.
"""

from __future__ import annotations

import numpy as np
import pytest
import zarr

from next_qa4raster.align._spatial_join import spatial_index
from next_qa4raster.align.writer import _resolve_spatial_columns, write_aligned_pair
from tests.align.conftest import read_alignment_json


class TestSpatialIndex:
    """``spatial_index(ref_ids, cmp_ids) -> np.ndarray``."""

    def test_exact_matches_in_scrambled_order(self):
        ref = np.array([10, 20, 30], dtype=np.int64)
        cmp_ids = np.array([30, 10, 20], dtype=np.int64)
        np.testing.assert_array_equal(
            spatial_index(ref, cmp_ids), np.array([1, 2, 0], dtype=np.int64)
        )

    def test_is_order_agnostic_on_the_comparison(self):
        """The ISMN store is in station order; satellite stores are
        ascending. The *ids pointed at* must be identical either way.
        """
        ref = np.array([5, 7, 9], dtype=np.int64)
        unsorted = np.array([9, 5, 7, 11], dtype=np.int64)
        permuted = np.array([7, 11, 9, 5], dtype=np.int64)
        for cmp_ids in (unsorted, permuted, np.sort(unsorted)):
            got = spatial_index(ref, cmp_ids)
            np.testing.assert_array_equal(
                cmp_ids[got], ref, err_msg=f"wrong ids for cmp={cmp_ids!r}"
            )

    def test_no_nearest_neighbour_fallback(self):
        """An id that is merely *close* must not match. This is the
        test that fails if someone swaps the exact join for a
        ``searchsorted``-as-nearest lookup.
        """
        ref = np.array([100], dtype=np.int64)
        cmp_ids = np.array([99, 101], dtype=np.int64)
        np.testing.assert_array_equal(spatial_index(ref, cmp_ids), np.array([-1], dtype=np.int64))

    def test_absent_id_is_minus_one(self):
        ref = np.array([1, 999, 3], dtype=np.int64)
        cmp_ids = np.array([1, 2, 3], dtype=np.int64)
        np.testing.assert_array_equal(
            spatial_index(ref, cmp_ids), np.array([0, -1, 2], dtype=np.int64)
        )

    def test_duplicate_ids_resolve_to_the_first_occurrence(self):
        ref = np.array([42], dtype=np.int64)
        cmp_ids = np.array([7, 42, 42, 9], dtype=np.int64)
        np.testing.assert_array_equal(spatial_index(ref, cmp_ids), np.array([1], dtype=np.int64))

    def test_duplicate_reference_ids_all_resolve(self):
        """Two stations on the same pixel (56 COSMOS stations -> 51
        unique M09 pixels) must BOTH resolve to that pixel.
        """
        ref = np.array([42, 42, 7], dtype=np.int64)
        cmp_ids = np.array([7, 42], dtype=np.int64)
        np.testing.assert_array_equal(
            spatial_index(ref, cmp_ids), np.array([1, 1, 0], dtype=np.int64)
        )

    def test_empty_comparison_gives_all_minus_one(self):
        ref = np.array([1, 2], dtype=np.int64)
        out = spatial_index(ref, np.array([], dtype=np.int64))
        np.testing.assert_array_equal(out, np.array([-1, -1], dtype=np.int64))
        assert out.dtype == np.int64

    def test_empty_reference_gives_empty_result(self):
        out = spatial_index(np.array([], dtype=np.int64), np.array([1, 2], dtype=np.int64))
        assert out.shape == (0,)
        assert out.dtype == np.int64

    def test_single_element_both_sides(self):
        np.testing.assert_array_equal(
            spatial_index(np.array([5], dtype=np.int64), np.array([5], dtype=np.int64)),
            np.array([0], dtype=np.int64),
        )
        np.testing.assert_array_equal(
            spatial_index(np.array([5], dtype=np.int64), np.array([6], dtype=np.int64)),
            np.array([-1], dtype=np.int64),
        )

    def test_result_length_always_matches_the_reference(self):
        """Reference-driven: the spatial axis is the reference's, never
        the comparison's (SPEC-align.md § Acceptance criteria).
        """
        ref = np.array([1, 2, 3, 4, 5], dtype=np.int64)
        cmp_ids = np.array([3, 3, 3, 3, 3, 1], dtype=np.int64)
        assert spatial_index(ref, cmp_ids).shape == ref.shape

    def test_inputs_are_not_mutated(self):
        ref = np.array([3, 1, 2], dtype=np.int64)
        cmp_ids = np.array([2, 3, 1], dtype=np.int64)
        ref_before, cmp_before = ref.copy(), cmp_ids.copy()
        spatial_index(ref, cmp_ids)
        np.testing.assert_array_equal(ref, ref_before)
        np.testing.assert_array_equal(cmp_ids, cmp_before)

    def test_read_only_inputs_are_accepted(self):
        """The comparison ids come straight off a zarr array; nothing
        here may require a writable buffer.
        """
        ref = np.array([3, 1, 2], dtype=np.int64)
        cmp_ids = np.array([2, 3, 1], dtype=np.int64)
        ref.flags.writeable = False
        cmp_ids.flags.writeable = False
        # ref 3 -> cmp[1]; ref 1 -> cmp[2]; ref 2 -> cmp[0]
        np.testing.assert_array_equal(
            spatial_index(ref, cmp_ids), np.array([1, 2, 0], dtype=np.int64)
        )

    def test_negative_and_zero_ids_are_ordinary_values(self):
        """``-1`` is the *sentinel in the result*, never a special id in
        the inputs. A real id of 0 must join normally.
        """
        ref = np.array([0, -5], dtype=np.int64)
        cmp_ids = np.array([-5, 0], dtype=np.int64)
        np.testing.assert_array_equal(spatial_index(ref, cmp_ids), np.array([1, 0], dtype=np.int64))

    def test_scale_with_unsorted_station_ids_against_a_long_axis(self):
        """Shape of the real pair: ~5% of a long ascending axis, drawn
        out of order, with every station landing on a real pixel.
        """
        rng = np.random.default_rng(20170101)
        cmp_ids = np.arange(31750, 31750 + 2000, dtype=np.int64)
        station_ids = np.sort(rng.choice(cmp_ids, size=56, replace=False))
        rng.shuffle(station_ids)

        got = spatial_index(station_ids, cmp_ids)

        assert (got >= 0).all(), "every station should land on a pixel"
        np.testing.assert_array_equal(cmp_ids[got], station_ids)


# --- Task 58: three-branch spatial-mode resolver ----------------------

_LAT_A = np.array([10.0, 20.0, 30.0], dtype=np.float64)
_LON_A = np.array([-10.0, 0.0, 10.0], dtype=np.float64)
# A raster-shaped comparison: same ids hanging off a *different* grid,
# which is exactly the satellite-store-vs-ISMN-store situation.
_LAT_B = np.array([10.5, 20.5, 30.5, 40.5], dtype=np.float64)
_LON_B = np.array([-10.5, 0.5, 10.5, 20.5], dtype=np.float64)


def _make_stores(
    write_zarr,
    open_group,
    *,
    lat=("A", "A"),
    lon=("A", "A"),
    land_pixel_id=("A", "A"),
    ref_ids=None,
    cmp_ids=None,
):
    """Build a (ref_group, cmp_group) pair from grid/array descriptors.

    ``lat``/``lon``/``land_pixel_id`` are 2-tuples of ``"A"``/``"B"``
    (which grid to use) or ``None`` (omit the array entirely).
    """
    grids_lat = {"A": _LAT_A, "B": _LAT_B}
    grids_lon = {"A": _LON_A, "B": _LON_B}
    la_ref, la_cmp = (None if g is None else grids_lat[g] for g in lat)
    lo_ref, lo_cmp = (None if g is None else grids_lon[g] for g in lon)

    ref_lp = None if land_pixel_id[0] is None else _ids_for(land_pixel_id[0], ref_ids)
    cmp_lp = None if land_pixel_id[1] is None else _ids_for(land_pixel_id[1], cmp_ids)

    t_ref = np.array([0, 3_600_000_000_000], dtype="int64")
    t_cmp = np.array([0, 3_600_000_000_000], dtype="int64")

    ref = write_zarr(
        time_ns=t_ref,
        lat=la_ref,
        lon=lo_ref,
        gpi=np.arange(la_ref.shape[0], dtype=np.int64),
        values=np.ones((2, la_ref.shape[0]), dtype=np.float64),
        land_pixel_id=ref_lp,
    )
    cmp_path = write_zarr(
        time_ns=t_cmp,
        lat=la_cmp,
        lon=lo_cmp,
        gpi=np.arange(la_cmp.shape[0], dtype=np.int64),
        values=np.full((2, la_cmp.shape[0]), 2.0, dtype=np.float64),
        land_pixel_id=cmp_lp,
    )
    return open_group(ref), open_group(cmp_path)


def _ids_for(grid: str, override):
    if override is not None:
        return np.asarray(override, dtype=np.int64)
    return (
        np.array([100, 200, 300], dtype=np.int64)
        if grid == "A"
        else np.array([300, 100, 200, 999], dtype=np.int64)
    )


class TestSpatialModeResolution:
    """``_resolve_spatial_columns(_, _) -> (cmp_col, mode)``.

    Three exhaustive branches, per ``SPEC-align.md`` rev C § Spatial
    identity resolution.
    """

    def test_identical_grids_select_positional(self, write_zarr, open_group):
        ref, cmp = _make_stores(write_zarr, open_group, lat=("A", "A"), lon=("A", "A"))
        cols, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == "identical-grid"
        np.testing.assert_array_equal(cols, np.arange(_LAT_A.shape[0]))

    def test_identical_grids_ignore_contradictory_ids(self, write_zarr, open_group):
        """The adversarial case: identical grids but ids that would
        produce a *different* mapping. Positional must win, so the
        satellite x satellite path cannot be perturbed by rev C.
        """
        ref, cmp = _make_stores(
            write_zarr,
            open_group,
            lat=("A", "A"),
            lon=("A", "A"),
            land_pixel_id=("A", "A"),
            ref_ids=[100, 200, 300],
            cmp_ids=[999, 999, 999, 999],  # nothing matches anything
        )
        cols, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == "identical-grid"
        np.testing.assert_array_equal(cols, np.arange(3))

    def test_differing_grids_join_on_land_pixel_id(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "B"), lon=("A", "B"), land_pixel_id=("A", "B")
        )
        cols, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == "land_pixel_id"
        # ref ids [100,200,300] against cmp ids [300,100,200,999]
        np.testing.assert_array_equal(cols, np.array([1, 2, 0], dtype=np.int64))

    def test_differing_lon_only_still_joins(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "A"), lon=("A", "B"), land_pixel_id=("A", "B")
        )
        cols, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == "land_pixel_id"
        np.testing.assert_array_equal(cols, np.array([1, 2, 0], dtype=np.int64))

    def test_differing_lat_without_ids_raises_lat_message(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "B"), lon=("A", "A"), land_pixel_id=(None, None)
        )
        with pytest.raises(ValueError, match="must share the same lat grid"):
            _resolve_spatial_columns(ref, cmp)

    def test_differing_lon_without_ids_raises_lon_message(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "A"), lon=("A", "B"), land_pixel_id=(None, None)
        )
        with pytest.raises(ValueError, match="must share the same lon grid"):
            _resolve_spatial_columns(ref, cmp)

    @pytest.mark.parametrize("present_on", ["reference", "comparison"])
    def test_one_sided_land_pixel_id_falls_back_to_the_error(
        self, write_zarr, open_group, present_on
    ):
        """Both sides must carry the key, or the pair takes the rev-B
        error path rather than guessing.
        """
        ids = ("A", None) if present_on == "reference" else (None, "A")
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "B"), lon=("A", "B"), land_pixel_id=ids
        )
        with pytest.raises(ValueError, match="must share the same lat grid"):
            _resolve_spatial_columns(ref, cmp)

    def test_missing_pixel_yields_minus_one_column_not_an_error(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr,
            open_group,
            lat=("A", "B"),
            lon=("A", "B"),
            ref_ids=[100, 555, 300],  # 555 exists nowhere in the comparison
            cmp_ids=[300, 100, 200, 999],
        )
        cols, mode = _resolve_spatial_columns(ref, cmp)
        assert mode == "land_pixel_id"
        np.testing.assert_array_equal(cols, np.array([1, -1, 0], dtype=np.int64))

    def test_returned_index_is_always_valid_for_the_comparison_axis(self, write_zarr, open_group):
        ref, cmp = _make_stores(
            write_zarr, open_group, lat=("A", "B"), lon=("A", "B"), land_pixel_id=("A", "B")
        )
        cols, _ = _resolve_spatial_columns(ref, cmp)
        assert cols.shape == (_LAT_A.shape[0],)
        assert (cols < _LAT_B.shape[0]).all()


# --- Task 60: the positional path must not be perturbed ---------------


class TestPositionalPathIsNotPerturbed:
    """The highest-risk property of rev C.

    Satellite x satellite pairs are bit-identical grids, so they must
    keep taking the positional branch and be **unaffected** by rev C.
    These tests are adversarial rather than snapshot-based: the inputs
    are constructed so that the id-join would produce a *different,
    wrong* answer, which means the test cannot pass by luck if the
    positional branch is ever skipped or reordered.
    """

    def test_contradictory_ids_do_not_change_an_identical_grid_pair(
        self, write_zarr, open_group, tmp_path
    ):
        t = np.array([0, 86_400_000_000_000], dtype="int64")
        # Identical grids on both sides.
        ref = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]),
            land_pixel_id=[100, 200, 300],
        )
        # The comparison's ids match NOTHING in the reference. If the
        # spatial step were consulted, every column would become NaN.
        cmp_path = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.array([[10.0, 20.0, 30.0], [40.0, 50.0, 60.0]]),
            land_pixel_id=[999, 999, 999],
        )
        out = tmp_path / "aligned.zarr"

        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)

        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison"][:])
        expected = np.array([[10.0, 20.0, 30.0], [40.0, 50.0, 60.0]])
        assert np.array_equal(got, expected, equal_nan=True), (
            "identical-grid pair was perturbed by the rev-C spatial step"
        )

    def test_identical_grid_pair_records_positional_mode(self, write_zarr, open_group, tmp_path):
        t = np.array([0], dtype="int64")
        ref = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.ones((1, 3)),
            land_pixel_id=[100, 200, 300],
        )
        cmp_path = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.full((1, 3), 2.0),
            land_pixel_id=[999, 999, 999],
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)

        payload = read_alignment_json(out)
        assert payload["spatial_mapping"] == "identical-grid"
        assert payload["n_spatial_missing"] == 0
        assert payload["n_spatial_matched"] == 3

    def test_identical_grid_pair_without_any_land_pixel_id_still_aligns(
        self, write_zarr, open_group, tmp_path
    ):
        """The legacy dense form carries no ``land_pixel_id`` at all and
        must keep working (it is what ``--dense`` and pre-rev-D stores
        look like).
        """
        t = np.array([0], dtype="int64")
        ref = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.ones((1, 3)),
        )
        cmp_path = write_zarr(
            time_ns=t,
            lat=_LAT_A,
            lon=_LON_A,
            gpi=np.arange(3, dtype=np.int64),
            values=np.full((1, 3), 7.0),
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)

        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison"][:])
        assert np.array_equal(got, np.full((1, 3), 7.0), equal_nan=True)
        assert read_alignment_json(out)["spatial_mapping"] == "identical-grid"


# --- Task 61: point-vs-raster end to end ------------------------------


class TestPointVsRasterIntegration:
    """An ISMN-shaped reference (few unsorted station rows) against a
    satellite-shaped comparison (many ascending pixel columns).

    Every comparison column carries a *distinct constant*, so a
    column shift of even one position is visible — this is what makes
    a spatial/temporal index-order bug detectable rather than silent.
    """

    @staticmethod
    def _pair(write_zarr, *, ref_ids, cmp_ids, ref_time=None, cmp_time=None, with_flags=False):
        # Station-shaped reference: 3 rows, unsorted pixel ids.
        n_st = len(ref_ids)
        lat_st = np.array([10.0, 20.0, 30.0])[:n_st]
        lon_st = np.array([-10.0, 0.0, 10.0])[:n_st]
        t_ref = np.array([0], dtype="int64") if ref_time is None else ref_time
        t_cmp = np.array([0], dtype="int64") if cmp_time is None else cmp_time
        # Raster-shaped comparison: 4 columns, ascending ids.
        lat_rs = np.array([10.5, 20.5, 30.5, 40.5])
        lon_rs = np.array([-10.5, 0.5, 10.5, 20.5])
        cmp_vals = np.arange(1, 5, dtype=np.float64)[None, :] * 100.0
        ref = write_zarr(
            time_ns=t_ref,
            lat=lat_st,
            lon=lon_st,
            gpi=np.arange(n_st, dtype=np.int64),
            values=np.zeros((t_ref.shape[0], n_st), dtype=np.float64),
            land_pixel_id=ref_ids,
        )
        cmp_path = write_zarr(
            time_ns=t_cmp,
            lat=lat_rs,
            lon=lon_rs,
            gpi=np.arange(4, dtype=np.int64),
            values=np.repeat(cmp_vals, t_cmp.shape[0], axis=0) if t_cmp.shape[0] != 1 else cmp_vals,
            flags=np.repeat(np.array([[1, 2, 3, 4]], dtype=np.uint8), t_cmp.shape[0], axis=0)
            if with_flags
            else None,
            land_pixel_id=cmp_ids,
        )
        return ref, cmp_path

    def test_station_rows_are_paired_with_their_own_pixel(self, write_zarr, open_group, tmp_path):
        # cmp ids ascending [100,200,300,999] -> constants 100,200,300,400
        ref, cmp_path = self._pair(
            write_zarr, ref_ids=[300, 100, 200], cmp_ids=[100, 200, 300, 999]
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)

        grp = zarr.open_group(str(out), mode="r")
        got = np.asarray(grp["comparison"][:])
        # Station 0 has pixel 300 -> cmp col 2 -> 300.0
        # Station 1 has pixel 100 -> cmp col 0 -> 100.0
        # Station 2 has pixel 200 -> cmp col 1 -> 200.0
        assert got.shape == (1, 3), "the N axis must be the reference's"
        np.testing.assert_allclose(got[0], [300.0, 100.0, 200.0])

    def test_reference_is_the_master_axis_not_the_comparison(
        self, write_zarr, open_group, tmp_path
    ):
        ref, cmp_path = self._pair(
            write_zarr, ref_ids=[100, 200, 300], cmp_ids=[100, 200, 300, 999]
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)
        grp = zarr.open_group(str(out), mode="r")
        assert grp["comparison"].shape[1] == 3  # N_ref, not N_cmp (4)
        assert grp["reference"].shape[1] == 3

    def test_duplicate_stations_on_one_pixel_both_get_that_pixel(
        self, write_zarr, open_group, tmp_path
    ):
        """56 COSMOS stations land on 51 M09 pixels. Both stations must
        keep their own row (rev-D #8) and receive that pixel's values.
        """
        ref, cmp_path = self._pair(
            write_zarr, ref_ids=[300, 300, 100], cmp_ids=[100, 200, 300, 999]
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)
        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison"][:])
        assert got.shape == (1, 3), "duplicate stations must not be collapsed"
        np.testing.assert_allclose(got[0], [300.0, 300.0, 100.0])

    def test_missing_pixel_becomes_nan_and_does_not_raise(self, write_zarr, open_group, tmp_path):
        # Station 1 has pixel 555, which exists nowhere in the comparison.
        ref, cmp_path = self._pair(
            write_zarr, ref_ids=[300, 555, 200], cmp_ids=[100, 200, 300, 999]
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)

        grp = zarr.open_group(str(out), mode="r")
        got = np.asarray(grp["comparison"][:])
        assert np.isnan(got[0, 1]), "a missing pixel must be a NaN column"
        # The other two stations are unaffected.
        np.testing.assert_allclose(got[0, [0, 2]], [300.0, 200.0])

        payload = read_alignment_json(out)
        assert payload["spatial_mapping"] == "land_pixel_id"
        assert payload["n_spatial_missing"] == 1
        assert payload["n_spatial_matched"] == 2
        assert payload["n_spatial_matched"] + payload["n_spatial_missing"] == 3, (
            "spatial counts must sum to N_reference"
        )

    def test_flag_is_remapped_through_the_same_index(self, write_zarr, open_group, tmp_path):
        ref, cmp_path = self._pair(
            write_zarr,
            ref_ids=[300, 555, 200],
            cmp_ids=[100, 200, 300, 999],
            with_flags=True,
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)
        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison_flag"][:])
        # Flags are 1,2,3,4 by comparison column; station 0 -> col 2 -> 3,
        # station 1 missing -> 0 (not another pixel's flag), station 2 -> col 1 -> 2.
        np.testing.assert_array_equal(got[0], np.array([3, 0, 2], dtype=np.uint8))

    def test_unmatched_timestamp_still_gives_a_nan_row(self, write_zarr, open_group, tmp_path):
        """The two absences stay independent: no pixel -> NaN column;
        no timestamp in the window -> NaN row.
        """
        ref_ts = np.array([0, 999_999_999_999_999], dtype="int64")
        cmp_ts = np.array([0], dtype="int64")
        ref, cmp_path = self._pair(
            write_zarr,
            ref_ids=[300, 200, 100],
            cmp_ids=[100, 200, 300, 999],
            ref_time=ref_ts,
            cmp_time=cmp_ts,
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)
        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison"][:])
        assert got.shape == (2, 3)
        # ids [300,200,100] -> cmp cols [2,1,0] -> constants [300,200,100]
        np.testing.assert_allclose(got[0], [300.0, 200.0, 100.0])
        assert np.isnan(got[1]).all(), "out-of-window row must be all NaN"

        payload = read_alignment_json(out)
        assert payload["n_matched_rows"] == 1
        assert payload["n_unmatched_rows"] == 1
        assert payload["n_spatial_missing"] == 0

    def test_missing_pixel_and_missing_timestamp_combine_as_nan(
        self, write_zarr, open_group, tmp_path
    ):
        ref_ts = np.array([0, 999_999_999_999_999], dtype="int64")
        cmp_ts = np.array([0], dtype="int64")
        ref, cmp_path = self._pair(
            write_zarr,
            ref_ids=[555, 200, 100],
            cmp_ids=[100, 200, 300, 999],
            ref_time=ref_ts,
            cmp_time=cmp_ts,
        )
        out = tmp_path / "aligned.zarr"
        write_aligned_pair(open_group(ref), open_group(cmp_path), out, "soil_moisture", "soil_moisture", 12.0)
        got = np.asarray(zarr.open_group(str(out), mode="r")["comparison"][:])
        assert np.isnan(got[:, 0]).all()


if __name__ == "__main__":  # pragma: no cover - convenience only
    pytest.main([__file__, "-q"])
