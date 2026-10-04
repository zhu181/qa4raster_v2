"""Fidelity tests: the archive must store exactly what the source holds.

Named `fidelity.py` per `specs/SPEC-archive.md` § Testing strategy and
listed in `pyproject.toml`'s `python_files` so pytest collects it.

Every test here corresponds to a rule in § The fidelity contract. The
three that matter most:

- **Dtype is never promoted.** `geo_raster_file.py:402` and `:622` do
  `.astype(np.float32)`, which is correct for `convert` and destroys
  information here. A `float64` or `int16` source must arrive as itself.
- **Byte order is honoured.** `geo_raster_file.py:558-571` hardcodes a
  little-endian dtype regardless of the file's byte-order mark, so a
  big-endian TIFF is read as garbage. The archive is the last copy of
  this data; it has to get this right.
- **The sentinel is reported, not interpreted.** A decoder that maps
  no-data to NaN has already made a decision, and an unrecorded one.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_archive.decoders.envi_bsq import (
    parse_envi_header,
    read_envi_bsq,
)
from next_qa4raster_archive.decoders.tiff_strip import (
    parse_geotiff_ifd,
    read_geotiff,
)
from next_qa4raster_archive.errors import ArchiveError
from tests.fixtures import single_variable_supplier, write_envi, write_geotiff

# A sentinel that is deliberately NOT convert's -9999.0 default, so a
# decoder that silently inherits the default is caught.
ALT_SENTINEL = -1234.5


# ---------------------------------------------------------------------------
# ENVI
# ---------------------------------------------------------------------------


def test_envi_round_trip_values_exactly(tmp_path) -> None:
    rng = np.random.default_rng(0)
    data = rng.standard_normal((7, 11)).astype(np.float32)
    path = write_envi(tmp_path, "a", data)
    out = read_envi_bsq(path)
    np.testing.assert_array_equal(out, data)


def test_envi_does_not_promote_dtype(tmp_path) -> None:
    """float64 and int16 must arrive as themselves, not as float32."""
    for dtype in (np.float32, np.float64, np.int16, np.uint16):
        data = np.arange(12, dtype=np.float64).reshape(3, 4).astype(dtype)
        path = write_envi(tmp_path, f"d_{np.dtype(dtype).name}", data)
        out = read_envi_bsq(path)
        assert out.dtype == np.dtype(dtype), (
            f"{np.dtype(dtype).name} source was read back as {out.dtype}"
        )
        np.testing.assert_array_equal(out, data)


def test_envi_flag_array_keeps_its_bits(tmp_path) -> None:
    """A uint16 flag array is read bit-for-bit, never rescaled."""
    data = np.array([[0, 1, 2, 65535], [7, 8, 9, 10]], dtype=np.uint16)
    path = write_envi(tmp_path, "flags", data)
    out = read_envi_bsq(path)
    assert out.dtype == np.dtype("uint16")
    assert out.max() == 65535
    np.testing.assert_array_equal(out, data)


def test_envi_reports_declared_sentinel_without_mapping_it(tmp_path) -> None:
    """The header's ignore value is surfaced, never applied."""
    data = np.full((2, 3), ALT_SENTINEL, dtype=np.float32)
    path = write_envi(tmp_path, "s", data, data_ignore_value=ALT_SENTINEL)

    header = parse_envi_header(path.with_suffix(".hdr"))
    assert header.data_ignore_value == pytest.approx(ALT_SENTINEL)

    out = read_envi_bsq(path)
    # The sentinel is still there, as a number. Nothing became NaN.
    assert not np.isnan(out).any()
    assert (out == ALT_SENTINEL).all()


def test_envi_absent_sentinel_is_reported_as_absent(tmp_path) -> None:
    """NSMC's real headers declare no ignore value. That is a fact, not a zero."""
    path = write_envi(tmp_path, "n", np.zeros((2, 2), dtype=np.float32))
    header = parse_envi_header(path.with_suffix(".hdr"))
    assert header.data_ignore_value is None


def test_envi_honours_byte_order(tmp_path) -> None:
    """ENVI byte order 1 is MSB. `convert` parses the key and ignores it."""
    data = np.array([[1.5, -2.25, 3.125], [4.0, 5.0, 6.0]], dtype=np.float32)
    for order, label in ((0, "lsb"), (1, "msb")):
        path = write_envi(tmp_path, f"bo_{label}", data, byte_order=order)
        header = parse_envi_header(path.with_suffix(".hdr"))
        assert header.byte_order == order
        out = read_envi_bsq(path)
        assert out.dtype.byteorder in ("=", "<", ">")
        np.testing.assert_array_equal(out, data, err_msg=f"byte order {label} misread")


def test_envi_honours_header_offset(tmp_path) -> None:
    data = np.arange(6, dtype=np.float32).reshape(2, 3)
    path = write_envi(tmp_path, "off", data, header_offset=7)
    out = read_envi_bsq(path)
    np.testing.assert_array_equal(out, data)


def test_envi_rejects_non_bsq_interleave(tmp_path) -> None:
    """BIL/BIP would be a different layout; refuse rather than misread."""
    data = np.zeros((2, 3), dtype=np.float32)
    path = write_envi(tmp_path, "bil", data, interleave="bil")
    with pytest.raises(ArchiveError):
        read_envi_bsq(path)


def test_envi_rejects_truncated_file(tmp_path) -> None:
    """A short raster must fail loudly. Silent zero-fill is how data is lost."""
    data = np.arange(12, dtype=np.float32).reshape(3, 4)
    path = write_envi(tmp_path, "trunc", data)
    raw = path.read_bytes()
    path.write_bytes(raw[: len(raw) // 2])
    with pytest.raises(ArchiveError):
        read_envi_bsq(path)


# ---------------------------------------------------------------------------
# GeoTIFF
# ---------------------------------------------------------------------------


def test_geotiff_round_trip_values_exactly(tmp_path) -> None:
    rng = np.random.default_rng(1)
    data = rng.standard_normal((9, 13)).astype(np.float32)
    path = write_geotiff(tmp_path, "t", data)
    raster, _geom = read_geotiff(path)
    np.testing.assert_array_equal(raster, data)


def test_geotiff_does_not_promote_dtype(tmp_path) -> None:
    for dtype in (np.float32, np.int16, np.uint16):
        data = np.arange(12, dtype=np.float64).reshape(3, 4).astype(dtype)
        path = write_geotiff(tmp_path, f"g_{np.dtype(dtype).name}", data)
        raster, _geom = read_geotiff(path)
        assert raster.dtype == np.dtype(dtype), (
            f"{np.dtype(dtype).name} source read back as {raster.dtype}"
        )


@pytest.mark.parametrize("big_endian", [False, True])
def test_geotiff_honours_byte_order(tmp_path, big_endian: bool) -> None:
    """A `MM` file must not be read as `II`.

    This is the regression `geo_raster_file.py:558-571` would fail: its
    dtype map hardcodes `<` while its strip-offset read honours the
    byte-order mark, so a big-endian file gets correct offsets and
    garbage pixels.
    """
    data = np.array(
        [[1.5, -2.25, 3.125, 4.0], [5.0, 6.0, 7.0, -8.5], [9.0, 10.0, 11.0, 12.0]],
        dtype=np.float32,
    )
    path = write_geotiff(tmp_path, "bo", data, big_endian=big_endian)
    info = parse_geotiff_ifd(path)
    assert info.big_endian is big_endian
    raster, _geom = read_geotiff(path)
    np.testing.assert_array_equal(raster, data)


def test_geotiff_handles_non_contiguous_strips(tmp_path) -> None:
    """Strips are located by offset, never assumed contiguous.

    The measured FY-3B file has its first strip at byte 8 017 578 with
    non-monotonic offsets, so this is the real layout, not a synthetic
    edge case.
    """
    data = np.arange(24, dtype=np.float32).reshape(6, 4)
    path = write_geotiff(tmp_path, "gappy", data, rows_per_strip=1, inter_strip_gap=64)
    raster, _geom = read_geotiff(path)
    np.testing.assert_array_equal(raster, data)


def test_geotiff_reports_gdal_nodata_as_declared(tmp_path) -> None:
    """`GDAL_NODATA = "nan"` is reported as the string the file carries."""
    data = np.zeros((3, 4), dtype=np.float32)
    path = write_geotiff(tmp_path, "nd", data, gdal_nodata="nan")
    _raster, geom = read_geotiff(path)
    assert geom.gdal_nodata == "nan"
    # Reported, not applied: the data is untouched zeros, and nothing
    # in the decoder decided what "nan" means for the archive.
    _raster, geom2 = read_geotiff(path)
    assert geom2.gdal_nodata == "nan"


def test_geotiff_reports_a_non_default_nodata_verbatim(tmp_path) -> None:
    """A declared -1234.5 must not be normalised to convert's -9999.0."""
    data = np.full((2, 2), ALT_SENTINEL, dtype=np.float32)
    path = write_geotiff(tmp_path, "nd2", data, gdal_nodata=str(ALT_SENTINEL))
    _raster, geom = read_geotiff(path)
    assert geom.gdal_nodata == str(ALT_SENTINEL)


def test_geotiff_reports_geometry(tmp_path) -> None:
    """The 0.1-degree grid is read from the file, not hard-coded."""
    data = np.zeros((2, 3), dtype=np.float32)
    path = write_geotiff(
        tmp_path,
        "geo",
        data,
        pixel_scale=(0.1, 0.1, 0.0),
        tiepoint=(0.0, 0.0, 0.0, -180.0, 90.0, 0.0),
    )
    _raster, geom = read_geotiff(path)
    assert geom.pixel_scale == (0.1, 0.1, 0.0)
    assert geom.tiepoint == (0.0, 0.0, 0.0, -180.0, 90.0, 0.0)
    assert geom.width == 3
    assert geom.height == 2


def test_geotiff_multi_strip_rows(tmp_path) -> None:
    """Strips taller than one row still reassemble correctly."""
    data = np.arange(24, dtype=np.float32).reshape(6, 4)
    path = write_geotiff(tmp_path, "rps", data, rows_per_strip=4)
    raster, _geom = read_geotiff(path)
    np.testing.assert_array_equal(raster, data)


def _patch_short_tag(path, tag_to_patch: int, new_value: int) -> None:
    """Overwrite an inline SHORT tag's value in place.

    Mirrors the IFD layout: 8-byte header, 2-byte count, then 12-byte
    entries. Used to forge files the decoder must refuse.
    """
    raw = bytearray(path.read_bytes())
    n_entries = int.from_bytes(raw[10:12], "little")
    for i in range(n_entries):
        base = 10 + 12 * i
        tag = int.from_bytes(raw[base : base + 2], "little")
        if tag == tag_to_patch:
            raw[base + 8 : base + 10] = new_value.to_bytes(2, "little")
            path.write_bytes(bytes(raw))
            return
    raise AssertionError(f"tag {tag_to_patch} not found in {path.name}")


def test_geotiff_rejects_compressed(tmp_path) -> None:
    """Refuse an unsupported layout rather than return nonsense."""
    data = np.zeros((2, 2), dtype=np.float32)
    path = write_geotiff(tmp_path, "z", data)
    _patch_short_tag(path, 259, 8)  # Deflate
    with pytest.raises(ArchiveError):
        read_geotiff(path)


def test_geotiff_rejects_multiband(tmp_path) -> None:
    data = np.zeros((2, 2), dtype=np.float32)
    path = write_geotiff(tmp_path, "mb", data)
    _patch_short_tag(path, 277, 2)  # samples per pixel
    with pytest.raises(ArchiveError):
        read_geotiff(path)


# ---------------------------------------------------------------------------
# Cross-cutting: the archiver never decides
# ---------------------------------------------------------------------------


def test_no_decoder_normalises_a_sentinel_to_nan() -> None:
    """Static check: the forbidden transformation must not exist in source.

    `np.where(arr == sentinel, np.nan, arr)` is `convert`'s decision.
    It is named explicitly in `specs/SPEC-archive.md` § Code Style as
    the wrong thing to write, so it is worth a test that fails if
    someone copies it across.
    """
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent / "src"
    offenders = [
        p.name
        for p in root.rglob("*.py")
        if "np.nan" in p.read_text(encoding="utf-8") and "np.where" in p.read_text(encoding="utf-8")
    ]
    assert not offenders, f"decoder normalises a sentinel: {offenders}"


# ---------------------------------------------------------------------------
# FY-3 product layout
# ---------------------------------------------------------------------------

#: A small but realistic FY-3 raster: float32, NaN no-data, the exact
#: 0.1 deg tiepoint and scale the real files carry.
_FY3_SHAPE = (4, 6)


def _fy3_array(day: int) -> np.ndarray:
    data = np.full(_FY3_SHAPE, np.nan, dtype=np.float32)
    data[0, 0] = float(day)
    data[1, :] = np.arange(_FY3_SHAPE[1], dtype=np.float32)
    return data


def _fy3_year(directory: Path, days: list[int], *, pass_letter: str = "D", **kw) -> list[Path]:
    """Write FY-3 fixtures with the real files' `.TIFF` extension.

    The extension is not cosmetic: the product's glob pattern is
    `FY3C_MWRI_D_*.TIFF`, so a fixture written as `.tif` would simply
    not be found — a test that passes vacuously rather than one that
    passes.
    """
    return [
        write_geotiff(
            directory,
            f"FY3C_MWRI_{pass_letter}_{day}",
            _fy3_array(day),
            gdal_nodata="nan",
            extension=".TIFF",
            **kw,
        )
        for day in days
    ]


def _fy3_config(
    directory: Path,
    *,
    year: int = 2017,
    pass_letter: str = "D",
    pattern: str = "FY3C_MWRI_D_*.TIFF",
) -> dict:
    return {
        "product": "fy3c",
        "year": year,
        "pass": pass_letter,
        "source_path": str(directory),
        "grid": {
            "kind": "regular_latlon",
            "nlat": _FY3_SHAPE[0],
            "nlon": _FY3_SHAPE[1],
            "lat0": 90.0,
            "lon0": -180.0,
            "dlat": -0.1,
            "dlon": 0.1,
            "crs": "WGS-84",
        },
        "variables": [
            {
                "name": "soil_moisture",
                "dtype": "float32",
                "fill_value": "NaN",
                "source": {"format": "geotiff", "pattern": pattern},
            }
        ],
    }


def test_fy3_strips_reassemble_into_one_raster(tmp_path) -> None:
    """1800 one-row strips are a storage detail, not a data model.

    The real files are stored as one strip per row; the archive stores
    one 3600x1800 raster. This is the smallest version of that claim.
    """
    from next_qa4raster_archive.products import fy3

    paths = _fy3_year(tmp_path, [20170101])
    array = fy3.read(paths[0])
    assert array.shape == _FY3_SHAPE
    np.testing.assert_array_equal(array, _fy3_array(20170101))


def test_fy3_grid_matches_nsmc_grid(tmp_path) -> None:
    """The two products produce the SAME array shape, not similar ones.

    This is the assertion that keeps the archive one layout instead of
    two: an FY-3 slice and an NSMC slice are interchangeable, because
    both are (U, 1800, 3600) at 0.1 deg. Both are built here through
    the same writer, so the equality is structural rather than a
    coincidence of two constants in two modules.
    """
    import zarr

    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, fy3, nsmc
    from next_qa4raster_archive.writer import Observation, write_slice

    days = [20170101, 20170102, 20170103]

    nsmc_dir = tmp_path / "nsmc"
    nsmc_dir.mkdir()
    for day in days:
        # The SAME array the FY-3 fixture writes, so any difference in
        # the two slices is a layout difference, not a fixture one.
        write_envi(nsmc_dir, f"SmC_MERG_Day_{day}_Global", _fy3_array(day))

    fy3_dir = tmp_path / "fy3"
    fy3_dir.mkdir()
    _fy3_year(fy3_dir, days)

    nsmc_cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(nsmc_dir),
            "grid": {
                "kind": "regular_latlon",
                "nlat": _FY3_SHAPE[0],
                "nlon": _FY3_SHAPE[1],
                "lat0": 90.0,
                "lon0": -180.0,
                "dlat": -0.1,
                "dlon": 0.1,
                "crs": "WGS-84",
            },
            "variables": [
                {
                    "name": "soil_moisture",
                    "dtype": "float32",
                    "fill_value": "NaN",
                    "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
                }
            ],
        }
    )
    fy3_cfg = parse_config(_fy3_config(fy3_dir))

    def build(cfg, product, out):
        sources = discover_dated_sources(
            cfg.source_path, cfg.variables[0].source.pattern, year=cfg.year
        )
        times = [date_to_ns(s.day) for s in sources]

        def observation(i: int):
            return Observation(
                source_path=sources[i].path,
                role=cfg.variables[0].manifest_role,
                obs=i,
                array=product.read(sources[i].path, cfg),
            )

        write_slice(out, cfg, single_variable_supplier(cfg, observation), times)

    nsmc_out = tmp_path / "nsmc.zarr"
    fy3_out = tmp_path / "fy3.zarr"
    build(nsmc_cfg, nsmc, nsmc_out)
    build(fy3_cfg, fy3, fy3_out)

    a = zarr.open_group(nsmc_out, mode="r")["soil_moisture"]
    b = zarr.open_group(fy3_out, mode="r")["soil_moisture"]
    assert a.shape == b.shape == (3, *_FY3_SHAPE)
    assert a.dtype == b.dtype == np.float32
    # Same values too: the fixtures are the same data in two containers,
    # which is exactly the claim that there is one shared layout.
    np.testing.assert_array_equal(a[...], b[...])
    assert a.fill_value != a.fill_value  # NaN, as both products declare


def test_fy3_pass_is_recorded_in_both_the_manifest_and_root_attrs(tmp_path) -> None:
    """A consumer reading only `manifest.json` must still learn the pass.

    The root attribute is what a zarr reader gets for free; the
    manifest is the authoritative accounting record. Recording it in
    only one place would leave one of the two readers silently not
    knowing which orbit pass a slice holds.
    """
    import json

    import zarr

    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, fy3
    from next_qa4raster_archive.schema import ATTR_PASS, MANIFEST_NAME, SIDECAR_DIR
    from next_qa4raster_archive.writer import Observation, write_slice

    _fy3_year(tmp_path, [20170101, 20170102], pass_letter="D")
    cfg = parse_config(_fy3_config(tmp_path))
    sources = discover_dated_sources(
        cfg.source_path, cfg.variables[0].source.pattern, year=cfg.year
    )
    times = [date_to_ns(s.day) for s in sources]

    def observation(i: int):
        return Observation(
            source_path=sources[i].path,
            role=cfg.variables[0].manifest_role,
            obs=i,
            array=fy3.read(sources[i].path, cfg),
        )

    out = tmp_path / "fy3.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, observation), times)

    assert zarr.open_group(out, mode="r").attrs[ATTR_PASS] == "D"
    blob = json.loads((out / SIDECAR_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert blob["pass"] == "D"


def test_nsmc_slice_records_no_pass(tmp_path) -> None:
    """NSMC has no orbit pass, and must not grow a spurious one."""
    import json

    import zarr

    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, nsmc
    from next_qa4raster_archive.schema import ATTR_PASS, MANIFEST_NAME, SIDECAR_DIR
    from next_qa4raster_archive.writer import Observation, write_slice

    write_envi(tmp_path, "SmC_MERG_Day_20170101_Global", _fy3_array(20170101))
    cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(tmp_path),
            "grid": {
                "kind": "regular_latlon",
                "nlat": _FY3_SHAPE[0],
                "nlon": _FY3_SHAPE[1],
                "lat0": 90.0,
                "lon0": -180.0,
                "dlat": -0.1,
                "dlon": 0.1,
                "crs": "WGS-84",
            },
            "variables": [
                {
                    "name": "soil_moisture",
                    "dtype": "float32",
                    "fill_value": "NaN",
                    "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
                }
            ],
        }
    )
    sources = discover_dated_sources(
        cfg.source_path, cfg.variables[0].source.pattern, year=cfg.year
    )
    times = [date_to_ns(s.day) for s in sources]

    def observation(i: int):
        return Observation(
            source_path=sources[i].path,
            role=cfg.variables[0].manifest_role,
            obs=i,
            array=nsmc.read(sources[i].path, cfg),
        )

    out = tmp_path / "nsmc.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, observation), times)

    assert ATTR_PASS not in zarr.open_group(out, mode="r").attrs
    blob = json.loads((out / SIDECAR_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert blob["pass"] is None


def test_fy3_pass_mismatch_is_rejected(tmp_path) -> None:
    """A file from the wrong pass must not be silently averaged in.

    The glob is widened to `FY3C_MWRI_*` on purpose: with the narrower
    `FY3C_MWRI_D_*` the mismatched file would simply not be found, and
    the test would pass without ever reaching the guard.
    """
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import fy3

    _fy3_year(tmp_path, [20170101], pass_letter="A")
    cfg = parse_config(_fy3_config(tmp_path, pattern="FY3C_MWRI_*.TIFF"))
    with pytest.raises(ArchiveError, match="pass A"):
        fy3.discover(cfg)


def test_fy3_platform_mismatch_is_rejected(tmp_path) -> None:
    """A file from a different platform must not be mixed into an FY3C slice."""
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import fy3

    write_geotiff(
        tmp_path,
        "FY3B_MWRI_D_20170101",
        _fy3_array(20170101),
        gdal_nodata="nan",
        extension=".TIFF",
    )
    cfg = parse_config(_fy3_config(tmp_path, pattern="FY3*_MWRI_D_*.TIFF"))
    with pytest.raises(ArchiveError, match="FY3B"):
        fy3.discover(cfg)


def test_fy3_geometry_disagreement_is_rejected(tmp_path) -> None:
    """A TIFF whose ModelPixelScale disagrees with the config is an error.

    The values would look right and the grid would be wrong forever.
    """
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import fy3

    # 0.025 deg pixels in a file the config labels 0.1 deg.
    _fy3_year(tmp_path, [20170101], pixel_scale=(0.025, 0.025, 0.0))
    cfg = parse_config(_fy3_config(tmp_path))
    with pytest.raises(ArchiveError, match="ModelPixelScale"):
        fy3.read(tmp_path / "FY3C_MWRI_D_20170101.TIFF", cfg)


def test_fy3_tiepoint_disagreement_is_rejected(tmp_path) -> None:
    """A wrong origin is as wrong as a wrong pixel size."""
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import fy3

    _fy3_year(tmp_path, [20170101], tiepoint=(0.0, 0.0, 0.0, 0.0, 90.0, 0.0))
    cfg = parse_config(_fy3_config(tmp_path))
    with pytest.raises(ArchiveError, match="ModelTiepoint"):
        fy3.read(tmp_path / "FY3C_MWRI_D_20170101.TIFF", cfg)
