"""Tests for the ``archive`` reader (`SPEC-convert.md` rev T).

The reader's whole justification is that it is a *consumer* of the
published archive schema and nothing else. Two of these tests guard
that property directly, and one of them guards the property that makes
it safe rather than merely tidy: that an unsupported format version is
refused instead of read on a best-effort basis.

The slices here are **built by the archiver**, not hand-written, so the
tests exercise the real published layout. Building them uses
`next_qa4raster_archive` — which is legitimate, because the *test* is
allowed to know both sides. The *reader* is not, and
`test_reader_does_not_import_the_archiver` is what keeps that true.
"""

from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.readers.archive_reader import (
    SUPPORTED_ARCHIVE_FORMAT_VERSIONS,
    ArchiveReader,
)
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.registry import READER_REGISTRY, build_reader

# --- building real slices ---------------------------------------------------

NLAT, NLON = 4, 6
DAYS = [20170101, 20170102, 20170105]  # 3 and 4 January deliberately absent


def _source_raster(day: int) -> np.ndarray:
    data = np.full((NLAT, NLON), np.nan, dtype=np.float32)
    data[0, 0] = float(day)
    data[1, :] = np.arange(NLON, dtype=np.float32)
    return data


def _build_slice(tmp_path: Path, *, dtype: str = "float32", fill="NaN") -> Path:
    """Build a real archive slice with the archiver, and return its path."""
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns
    from next_qa4raster_archive.products.nsmc import discover_for, read
    from next_qa4raster_archive.writer import Observation, write_slice

    from ._archive_fixtures import write_envi

    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    for day in DAYS:
        write_envi(src, f"SmC_MERG_Day_{day}_Global", _source_raster(day))

    cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(src),
            "grid": {
                "kind": "regular_latlon",
                "nlat": NLAT,
                "nlon": NLON,
                "lat0": 90.0,
                "lon0": -180.0,
                "dlat": -0.1,
                "dlon": 0.1,
                "crs": "WGS-84",
            },
            "variables": [
                {
                    "name": "soil_moisture",
                    "dtype": dtype,
                    "fill_value": fill,
                    "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
                }
            ],
        }
    )
    sources = discover_for(cfg, cfg.variables[0])
    times = [date_to_ns(s.day) for s in sources]
    role = cfg.variables[0].manifest_role

    def supply(i: int):
        return {
            role: Observation(
                source_path=sources[i].path, role=role, obs=i, array=read(sources[i].path, cfg)
            )
        }

    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, supply, times)
    return out


def _dataset(slice_path: Path, *, variable: str = "soil_moisture") -> Dataset:
    return Dataset(
        short_name="nsmc_2017",
        reader="archive",
        storage_path="",
        variable=DatasetVariable(short_name=variable),
        reader_options={"archive_path": str(slice_path)},
    )


def _reader(slice_path: Path, **kw) -> ArchiveReader:
    return ArchiveReader(_dataset(slice_path, **kw))


# --- ADR-0045: the boundary --------------------------------------------------


def test_reader_does_not_import_the_archiver() -> None:
    """The dependency is one-way and by format only (ADR-0045).

    If this ever imports `next_qa4raster_archive`, the `specs/SPEC.md`
    v4 arrow is inverted: the archiver's internals would become a
    runtime dependency of the converter, and slices already written
    would need regenerating whenever the archiver refactored. That is
    the exact coupling the module split exists to prevent.
    """
    path = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "next_qa4raster_convert"
        / "readers"
        / "archive_reader.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders = [
        ast.dump(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if "next_qa4raster_archive" in alias.name
    ]
    offenders += [
        ast.dump(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and "next_qa4raster_archive" in (node.module or "")
    ]
    assert not offenders, f"the archive reader imports the archiver: {offenders}"


def test_reader_is_registered() -> None:
    assert READER_REGISTRY["archive"] is ArchiveReader
    assert "archive" in READER_REGISTRY


def test_convert_package_has_no_archiver_dependency() -> None:
    """The whole convert package must stay free of the archiver.

    Wider than the reader: a helper in the converter could import it
    just as easily, and the arrow would be inverted the same way.
    """
    root = Path(__file__).resolve().parents[1] / "src" / "next_qa4raster_convert"
    offenders = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "next_qa4raster_archive" not in text:
            continue
        # A mention in prose is fine; an import is not.
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                offenders += [
                    f"{path.name}: {a.name}"
                    for a in node.names
                    if "next_qa4raster_archive" in a.name
                ]
            elif isinstance(node, ast.ImportFrom) and "next_qa4raster_archive" in (
                node.module or ""
            ):
                offenders.append(f"{path.name}: {node.module}")
    assert not offenders, f"convert imports the archiver: {offenders}"


def test_neither_the_library_nor_the_crates_can_reach_the_archive() -> None:
    """No path from `rust-core` or `align` to the archive (ADR-0045).

    `convert` is the **only** consumer. The library consumes convert's
    output and the Rust kernel consumes zarr, so if either learned to
    read a slice the archive would stop being a storage boundary and
    become part of the metric path — which is the dependency the whole
    module split exists to prevent.

    Scanned for the **identifiers**, not the English word: the package
    name, the reader's module and class, and the reader name as a
    config value. A path could open as any of those. The bare word is
    not used, because `crates/ref-tests/references/pyproject.toml` says
    "archive root" about a tarball — a real word in a real file that
    would make a word-match test fail for the wrong reason.
    """
    repo = Path(__file__).resolve().parents[3]
    tokens = (
        "next_qa4raster_archive",
        "archive_reader",
        "ArchiveReader",
        "readers.archive",
    )

    offenders = []
    for relative in ("src", "crates"):
        root = repo / relative
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix not in (".py", ".rs", ".toml"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for token in tokens:
                if token in text:
                    offenders.append(f"{path.relative_to(repo)}: {token}")
    assert not offenders, f"the library or the crates reach the archive: {offenders}"


def test_no_reader_other_than_convert_is_named_archive() -> None:
    """`"archive"` as a *reader name* appears only in convert.

    Catches the dependency arriving the easy way — someone wiring a
    slice path into the library as a new source kind — without the
    package ever being imported.
    """
    repo = Path(__file__).resolve().parents[3]
    reader_token = '"archive"'
    offenders = []
    for relative in ("src", "crates"):
        root = repo / relative
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            if reader_token in path.read_text(encoding="utf-8", errors="ignore"):
                offenders.append(str(path.relative_to(repo)))
    assert not offenders, f"the library names the archive reader: {offenders}"


def test_the_library_does_not_even_depend_on_the_archive_package() -> None:
    """The archiver is not a dependency of the library at all.

    Belt-and-braces to the scan above: even a *declaration* would be a
    path, and a package that nobody imports is a package nobody
    should have taken a dependency on.
    """
    pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8").lower()
    assert "next_qa4raster_archive" not in text
    assert "next_qa4raster_convert" not in text


# --- configuration ----------------------------------------------------------


def test_archive_path_is_required(tmp_path) -> None:
    dataset = Dataset(
        short_name="x",
        reader="archive",
        storage_path="",
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options={},
    )
    with pytest.raises(ReaderError, match="archive_path is required"):
        ArchiveReader(dataset)


def test_missing_archive_path_raises_rather_than_searching(tmp_path) -> None:
    """No auto-discovery: guessing which slice is authoritative is how
    the wrong data gets validated."""
    with pytest.raises(ReaderError, match="not a directory"):
        _reader(tmp_path / "does-not-exist.zarr")


# --- version gate -----------------------------------------------------------


def test_unsupported_format_version_is_refused_not_guessed(tmp_path) -> None:
    """A best-effort read of an unknown layout produces wrong values
    silently, so an unknown version must raise."""
    slice_path = _build_slice(tmp_path)
    import zarr

    group = zarr.open_group(slice_path, mode="a")
    group.attrs["archive_format_version"] = 999
    with pytest.raises(ReaderError, match="unsupported archive format version"):
        _reader(slice_path)


def test_a_store_without_a_version_is_not_an_archive(tmp_path) -> None:
    import zarr

    slice_path = _build_slice(tmp_path)
    group = zarr.open_group(slice_path, mode="a")
    del group.attrs["archive_format_version"]
    with pytest.raises(ReaderError, match="no archive_format_version"):
        _reader(slice_path)


def test_supported_version_is_exactly_one() -> None:
    assert frozenset({1}) == SUPPORTED_ARCHIVE_FORMAT_VERSIONS


# --- reading ----------------------------------------------------------------


def test_grid_is_built_once_not_on_every_access(tmp_path) -> None:
    """`grid` is cached. Accessing it per-gpi must not rebuild it.

    The full grid is 6 480 000 gpis for a real slice and takes ~0.2 s
    to materialise. The idiomatic subset access
    ``[reader.grid.lons[g] for g in gpis]`` evaluates the property once
    per gpi, which measured at 14 425 x 0.2 s — most of an hour. This
    was found by running the parity check at real scale
    (`scripts/check_archive_parity.py`), not by a test.

    The assertion is identity, not timing: a cached property returns
    the *same* object, an uncached one returns an equal-but-new one.
    That makes the test fast and non-flaky.
    """
    reader = _reader(_build_slice(tmp_path))
    first = reader.grid
    second = reader.grid
    assert first is second, "grid rebuilt on second access"


def test_coordinates_matches_the_full_grid_without_building_it(tmp_path) -> None:
    """`coordinates(gpis)` is the subset form and must agree exactly.

    It is what a caller should use, so it needs to be provably
    equivalent to indexing the full grid -- otherwise a caller trading
    speed for a subset silently gets different coordinates.

    Indexed per-point (`grid.lons[g]`), not per-axis. `GridInfo` requires
    the three sequences to be equal-length and index-aligned, and
    `select_gpis` zips them with `strict=True`; `ArchiveReader` used to
    build `lons`/`lats` over one axis each, which is what this assertion
    once encoded. See ADR-0049 and Task 137.
    """
    reader = _reader(_build_slice(tmp_path))
    gpi = [0, NLON, 2 * NLON + 1, (NLAT - 1) * NLON + NLON - 1]
    lons, lats = reader.coordinates(gpi)

    grid = reader.grid
    assert lons == [grid.lons[g] for g in gpi]
    assert lats == [grid.lats[g] for g in gpi]


def test_grid_is_the_slice_own_grid_on_the_shared_gpi_convention(tmp_path) -> None:
    """`gpi = row * nlon + col`, the same convention the raw readers use.

    The parity test (Task 116) reads the same gpis through both paths,
    so a different convention here would make it compare the wrong
    pixels rather than fail.
    """
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    assert len(grid.gpis) == NLAT * NLON
    assert grid.gpis[0] == 0
    assert grid.gpis[NLON] == NLON  # first column of row 1
    # One entry per grid point, in row-major order: index `i` is
    # (row = i // NLON, col = i % NLON).
    assert len(grid.gpis) == len(grid.lons) == len(grid.lats)
    assert grid.lons[0] == pytest.approx(-179.95)  # row 0, col 0 centre
    assert grid.lons[1] == pytest.approx(-179.85)  # row 0, col 1 centre
    assert grid.lats[0] == pytest.approx(89.95)  # row 0 centre
    assert grid.lats[NLON] == pytest.approx(89.85)  # row 1 centre


def test_values_come_back_exactly_as_stored(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 31))
    )
    assert result.data["soil_moisture"].shape == (3, NLAT * NLON)
    assert result.data["soil_moisture"].dtype == np.float32
    # Row 1 of each raster is 0..5; the sentinel is already NaN.
    np.testing.assert_array_equal(
        result.data["soil_moisture"][:, NLON : 2 * NLON],
        np.tile(np.arange(NLON, dtype=np.float32), (3, 1)),
    )
    assert np.isnan(result.data["soil_moisture"][:, 1]).all()


def test_time_comes_from_the_archive_with_gaps_intact(tmp_path) -> None:
    """3 and 4 January are absent from the source and must be absent
    here too. Nothing is interpolated to make the axis look regular.
    """
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 31))
    )
    assert len(result.times) == 3
    assert [t.strftime("%Y-%m-%d") for t in result.times] == [
        "2017-01-01",
        "2017-01-02",
        "2017-01-05",
    ]
    # The gap is visible as a gap, not closed.
    assert (result.times[2] - result.times[1]).days == 3


def test_period_selects_a_subset_without_reshaping_it(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 2), datetime(2017, 1, 2))
    )
    assert len(result.times) == 1
    assert result.times[0].strftime("%Y-%m-%d") == "2017-01-02"


def test_a_period_with_no_observations_returns_empty_not_an_error(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2018, 1, 1), datetime(2018, 12, 31))
    )
    assert result.is_empty()


def test_requested_pixels_come_back_in_the_requested_order(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    # Deliberately out of row-major order.
    order = [2 * NLON, 0, NLON + 1, 5]
    lons = [grid.lons[g % NLON] for g in order]
    lats = [grid.lats[g // NLON] for g in order]
    result = reader.read(order, lons, lats, (datetime(2017, 1, 1), datetime(2017, 1, 1)))
    row = result.data["soil_moisture"][0]
    # gpi 2*NLON is row 2 -> NaN; gpi 0 is row 0 col 0 -> the day stamp.
    assert np.isnan(row[0])
    assert row[1] == pytest.approx(20170101.0)
    assert row[2] == pytest.approx(1.0)  # row 1, col 1
    assert np.isnan(row[3])  # row 0, col 5


def test_meta_carries_gpi_lon_lat(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 1))
    )
    assert set(result.meta) == {"gpi", "lon", "lat"}
    np.testing.assert_array_equal(result.meta["gpi"], np.asarray(grid.gpis))


def test_gpi_outside_the_grid_is_an_error_not_a_wrap(tmp_path) -> None:
    reader = _reader(_build_slice(tmp_path))
    with pytest.raises(ReaderError, match="outside the slice's grid"):
        reader.read([NLAT * NLON + 5], [0.0], [0.0], (datetime(2017, 1, 1), datetime(2017, 1, 31)))


def test_unknown_variable_is_a_clear_error(tmp_path) -> None:
    """A typo must not become an empty column of NaN in the QA store.

    Raised at construction rather than at `read`: a mistyped variable is
    a config error, and the earlier it surfaces the less chance it is
    discovered three pipeline stages later.
    """
    with pytest.raises(ReaderError, match="not in the slice"):
        _reader(_build_slice(tmp_path), variable="soil_mositure")


def test_provenance_points_at_the_slice_and_its_variable(tmp_path) -> None:
    slice_path = _build_slice(tmp_path)
    reader = _reader(slice_path)
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 31))
    )
    assert result.files == [slice_path]
    assert result.members == {slice_path.as_posix(): ["soil_moisture"]}


# --- provenance accessors (Task 117 consumes these) -------------------------


def test_manifest_and_metadata_are_readable_for_provenance(tmp_path) -> None:
    slice_path = _build_slice(tmp_path)
    reader = _reader(slice_path)
    assert reader.archive_format_version == 1
    assert reader.product == "nsmc"
    assert reader.year == 2017
    assert reader.pass_letter is None
    manifest = reader.manifest()
    assert manifest is not None
    assert manifest["product"] == "nsmc"
    assert manifest["totals"]["observations"] == 3


# --- the sentinel rule ------------------------------------------------------


def test_a_nan_sentinel_is_not_compared_for_equality(tmp_path) -> None:
    """`np.where(arr == nan, nan, arr)` would erase every real value.

    The single most dangerous line this reader could contain, so it is
    pinned by a test that would fail if the comparison came back.
    """
    reader = _reader(_build_slice(tmp_path))
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 1))
    )
    values = result.data["soil_moisture"]
    # Every real observation survived; only the declared no-data is NaN.
    assert values[0, 0] == pytest.approx(20170101.0)
    assert np.isfinite(values[:, NLON : 2 * NLON]).all()
    assert np.isnan(values[:, 1]).all()


def test_a_numeric_sentinel_is_mapped_to_nan(tmp_path) -> None:
    """A source whose sentinel is a number still normalises the way
    `geo_raster_file` does — the one decision this reader applies."""
    slice_path = _build_slice(tmp_path, fill=-9999.0)
    import zarr

    group = zarr.open_group(slice_path, mode="a")
    array = group["soil_moisture"]
    # Rewrite as if the source had carried a numeric no-data.
    data = array[...]
    data[0, 0] = -9999.0
    array[...] = data

    reader = _reader(slice_path)
    grid = reader.grid
    result = reader.read(
        grid.gpis, grid.lons, grid.lats, (datetime(2017, 1, 1), datetime(2017, 1, 1))
    )
    assert np.isnan(result.data["soil_moisture"][0, 0])


# --- build_reader plumbing --------------------------------------------------


def test_build_reader_constructs_the_archive_reader(tmp_path) -> None:
    reader = build_reader(_dataset(_build_slice(tmp_path)))
    assert isinstance(reader, ArchiveReader)
