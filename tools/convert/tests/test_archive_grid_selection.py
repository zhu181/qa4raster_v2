"""Grid selection for the archive reader — ADR-0049 / Task 137.

Two things are pinned here, and the second is the one that matters.

**The `GridInfo` contract.** `converter.select_gpis` zips `gpis`, `lons`
and `lats` together with ``strict=True``, so those three sequences must be
equal-length and index-aligned — one entry per grid point. `ArchiveReader`
was the only reader violating it: `gpis` covered the full row-major cross
product (6 480 000 for a real slice) while `lons`/`lats` were built over
one axis each (3 600 / 1 800). `GridInfo` had no validation, so the
mismatch was constructible and stayed silent until a real slice was driven
through `convert`.

**Selection must not materialise the grid.** Conversion selects a bbox —
for every shipped preset, the land mask, not the globe — so the selection
is computed arithmetically from the grid description. ``select`` derives
row/column index ranges from ``lat0``/``lon0``/``dlat``/``dlon``/``nlat``/
``nlon`` and then takes coordinates through ``coordinates()``, which was
already correct.

The tests assert that ``select`` never builds ``grid`` by checking the
cache stays empty. That is an identity assertion rather than a timing one,
so it is fast and not flaky — but it is also the only way to prove the
property that matters, because the expensive version *does* return correct
numbers.
"""

from __future__ import annotations

import pytest

from next_qa4raster_convert.converter import select_gpis
from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.models import GridInfo

from .test_archive_reader import NLAT, NLON, _build_slice, _reader

# The synthetic slice is NLAT x NLON over the same geometry the real
# archive uses: 0.1 deg, north-up (dlat negative), lon0 = -180, lat0 = 90.
BBOX_ALL = [-90.0, -180.0, 90.0, 180.0]


# --- the GridInfo contract ---------------------------------------------------


def test_grid_info_rejects_mismatched_lengths() -> None:
    """The defect was constructible, which is why it survived.

    A `GridInfo` whose three sequences disagree in length is not a grid
    description; it is a trap for whoever zips it later. Rejecting it at
    construction turns a runtime `zip()` error deep inside `convert` into
    an error at the point of the mistake.
    """
    with pytest.raises(ValueError, match="length"):
        GridInfo(gpis=[0, 1, 2], lons=[0.0, 1.0], lats=[0.0, 1.0, 2.0])


def test_grid_info_accepts_matching_lengths() -> None:
    grid = GridInfo(gpis=[0, 1, 2], lons=[0.0, 1.0, 2.0], lats=[0.0, 1.0, 2.0])
    assert len(grid.gpis) == 3


def test_grid_info_allows_an_empty_grid() -> None:
    """ISMN readers can legitimately have nothing to select yet."""
    grid = GridInfo()
    assert grid.is_empty()


# --- the coordinate convention -----------------------------------------------


def test_coordinates_are_pixel_centres_not_corners(tmp_path) -> None:
    """`lat0`/`lon0` are the grid's outer **edges**, so row 0's centre is
    half a step south of `lat0` — not `lat0` itself.

    This is not cosmetic. `geo_raster_file`, which built every store from
    raw, computes its source axis as `lat_origin - (rows + 0.5) * dy`. If
    the archive reader placed the same data half a pixel north, the
    regrid would sample the wrong cells and the bit-identity that
    SPEC-convert.md rev V promises would be unreachable by construction.

    Half a 0.1 deg step is ~5.5 km, which matters most exactly where soil
    moisture gradients are steep.
    """
    reader = _reader(_build_slice(tmp_path))
    g = reader._grid
    lons, lats = reader.coordinates([0])

    assert lats[0] == pytest.approx(g.lat0 + 0.5 * g.dlat)
    assert lons[0] == pytest.approx(g.lon0 + 0.5 * g.dlon)
    assert lats[0] != pytest.approx(g.lat0)
    assert lons[0] != pytest.approx(g.lon0)


def test_a_global_grid_is_symmetric_about_the_equator(tmp_path) -> None:
    """The invariant that catches the half-pixel without arithmetic.

    A 1800-row 0.1 deg global grid spans 1800 x 0.1 = 180 deg of latitude,
    so its row centres must run 89.95 down to -89.95 — symmetric, as a
    global grid must be. Reading ``lat0`` as the first *centre* instead
    gives 90.0 down to -89.9: the north pole in, the south pole out, which
    is geometrically impossible.

    The synthetic slice is only 4 rows, so the symmetry is checked against
    the real 1800-row geometry from the archive's own declared grid rather
    than against the fixture. That keeps the assertion about the shipped
    product and costs no data I/O.
    """
    reader = _reader(_build_slice(tmp_path))
    # Same geometry every real slice declares, at full size.
    object.__setattr__(
        reader,
        "_grid",
        type(reader._grid)(
            nlat=1800, nlon=3600, lat0=90.0, lon0=-180.0, dlat=-0.1, dlon=0.1, crs="WGS-84"
        ),
    )

    _, lats = reader.coordinates([0, (1800 - 1) * 3600])
    assert lats[0] == pytest.approx(89.95)
    assert lats[-1] == pytest.approx(-89.95)
    assert lats[0] == pytest.approx(-lats[-1])


def test_select_and_grid_agree_under_the_centre_convention(tmp_path) -> None:
    """The two surfaces must not drift onto different conventions."""
    reader = _reader(_build_slice(tmp_path))
    gpis, lons, lats = reader.select(BBOX_ALL)
    grid = reader.grid
    assert lons == [grid.lons[g] for g in gpis]
    assert lats == [grid.lats[g] for g in gpis]


# --- ArchiveReader.select ----------------------------------------------------


def test_select_returns_the_points_inside_the_bbox(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    gpis, lons, lats = reader.select([-90.0, -180.0, 90.0, 180.0])
    assert len(gpis) == NLAT * NLON
    assert len(lons) == len(gpis)
    assert len(lats) == len(gpis)


def test_select_is_three_sequences_of_one_length(tmp_path) -> None:
    """The actual Task 137 defect, asserted on the surface that replaces it."""
    reader = _reader(_build_slice(tmp_path))
    gpis, lons, lats = reader.select(BBOX_ALL)
    assert len(gpis) == len(lons) == len(gpis)
    assert len(lats) == len(gpis)


def test_select_agrees_with_filtering_the_full_grid(tmp_path) -> None:
    """`select` is an optimisation, so it must be an exact one.

    Compared against the definition it replaces — walk every gpi, keep the
    ones inside the bbox — with coordinates taken from `coordinates()`
    rather than re-derived here, so the test cannot pin a second copy of
    the pixel-centre convention.
    """
    reader = _reader(_build_slice(tmp_path))
    south, west, north, east = BBOX_ALL

    every = list(range(NLAT * NLON))
    all_lons, all_lats = reader.coordinates(every)

    got_gpis, got_lons, got_lats = reader.select(BBOX_ALL)
    want = [
        (g, lon, lat)
        for g, lon, lat in zip(every, all_lons, all_lats, strict=True)
        if south <= lat <= north and west <= lon <= east
    ]
    assert [g for g, _, _ in want] == got_gpis
    assert [lon for _, lon, _ in want] == got_lons
    assert [lat for _, _, lat in want] == got_lats


def test_select_never_builds_the_full_grid(tmp_path) -> None:
    """The property that justifies the whole change.

    A correct-but-materialising implementation would pass every other test
    here and still cost ~6.48 M Python floats per convert. The cache is
    left untouched, which is observable without timing anything.
    """
    reader = _reader(_build_slice(tmp_path))
    assert reader._grid_info is None, "precondition: grid not yet built"
    reader.select(BBOX_ALL)
    assert reader._grid_info is None, "select() built the full grid"


def test_select_is_ordered_row_major(tmp_path) -> None:
    """Same order `coordinates` and `read` expect: `gpi = row * nlon + col`."""
    reader = _reader(_build_slice(tmp_path))
    gpis, _, _ = reader.select(BBOX_ALL)
    assert gpis == sorted(gpis)
    assert gpis[0] == 0
    assert gpis[NLON] == NLON


def test_select_excludes_points_outside_the_bbox(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    # Fixture centres are 89.95 / 89.85 / 89.75 / 89.65, so lat >= 89.9
    # is the northernmost row only.
    gpis, lons, lats = reader.select([89.9, -180.0, 90.0, 180.0])
    assert sorted(set(lats)) == [pytest.approx(89.95)]
    assert len(gpis) == NLON
    assert min(lons) == pytest.approx(-179.95)
    assert max(lons) == pytest.approx(-179.45)  # col 5 of 6


def test_select_of_an_empty_region_is_empty_not_an_error(tmp_path) -> None:
    """An empty bbox is a legitimate answer; every shipped preset's land
    mask can be empty for a region with no ISMN coverage."""
    reader = _reader(_build_slice(tmp_path))
    assert reader.select([-90.0, -180.0, -89.0, -179.0]) == ([], [], [])


def test_select_handles_a_negative_dlat_north_up_grid(tmp_path) -> None:
    """The archive's latitude axis runs north to south (`dlat = -0.1`).

    Solving the index range against a reversed axis is the whole point:
    an implementation that ordered the two endpoint indices assuming an
    upward step would invert here and return nothing, which is
    indistinguishable from a genuinely empty bbox.

    Picked a band strictly inside the 4-row fixture grid, so a correct
    implementation selects exactly one row and a sign-blind one selects
    either nothing or the wrong one.
    """
    reader = _reader(_build_slice(tmp_path))
    assert reader._grid.dlat < 0, "precondition: the axis really is descending"

    # Centres: 89.95, 89.85, 89.75, 89.65.
    gpis, lons, lats = reader.select([89.8, -180.0, 89.9, 180.0])

    assert gpis == [1 * NLON + c for c in range(NLON)]
    assert lats == [pytest.approx(89.85)] * NLON
    assert len(lons) == NLON


# --- the converter adapter ---------------------------------------------------


def test_select_gpis_works_for_the_archive_reader(tmp_path) -> None:
    """The bug as production hit it.

    Reproduced by driving the real convert entry point's selection helper
    against a real slice: before this, `zip(strict=True)` raised
    `ValueError: zip() argument 3 is shorter than arguments 1-2`.
    """
    reader = _reader(_build_slice(tmp_path))
    gpis, lons, lats = select_gpis(reader, BBOX_ALL)
    assert len(gpis) == len(lons) == len(lats) == NLAT * NLON


def test_select_gpis_and_reader_select_agree(tmp_path) -> None:
    """`select_gpis` becomes an adapter, not a second implementation."""
    reader = _reader(_build_slice(tmp_path))
    via_adapter = select_gpis(reader, BBOX_ALL)
    via_reader = reader.select(BBOX_ALL)
    assert via_adapter == via_reader


def test_select_is_available_on_the_reader_type(tmp_path) -> None:
    """The contract is on the reader, not a converter special-case."""
    assert callable(ArchiveReader.select)
