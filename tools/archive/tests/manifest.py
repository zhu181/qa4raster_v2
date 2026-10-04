"""Manifest, config, and atomicity tests.

Named `manifest.py` per `specs/SPEC-archive.md` § Testing strategy and
listed in `pyproject.toml`'s `python_files` so pytest collects it.
Config validation lives here too, because the config's most important
property — `fill_value` is mandatory — is a manifest-adjacent concern:
both exist to make the archive's account of itself trustworthy.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster_archive.config import load_config, parse_config
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.manifest import (
    Manifest,
    ManifestEntry,
    build_manifest,
    sha256_file,
)
from next_qa4raster_archive.schema import (
    ARCHIVE_FORMAT_VERSION,
    MANIFEST_NAME,
    SIDECAR_DIR,
    TIME_ARRAY,
)
from next_qa4raster_archive.writer import Observation, write_slice
from tests.fixtures import single_variable_supplier, write_envi, write_geotiff


def _grid_dict() -> dict:
    return {
        "kind": "regular_latlon",
        "nlat": 4,
        "nlon": 6,
        "lat0": 90.0,
        "lon0": -180.0,
        "dlat": -0.1,
        "dlon": 0.1,
        "crs": "WGS-84",
    }


def _config(**overrides):
    blob = {
        "product": "nsmc",
        "year": 2017,
        "source_path": "F:/DATA/dataset/2017",
        "grid": _grid_dict(),
        "variables": [
            {
                "name": "soil_moisture",
                "dtype": "float32",
                "fill_value": "NaN",
                "source": {"format": "envi_bsq", "pattern": "SmC_*.img"},
            }
        ],
    }
    blob.update(overrides)
    return blob


# ---------------------------------------------------------------------------
# Config: extra="forbid" and the mandatory fill_value
# ---------------------------------------------------------------------------


def test_missing_declared_fill_value_is_an_error() -> None:
    """A config omitting `fill_value` is rejected.

    Not defaulted, not guessed. `geo_raster_file.py:288`'s `-9999.0` is
    wrong for every source in this campaign, and a silent default here
    would write 6 480 000 wrong values into an NSMC slice.
    """
    blob = _config()
    del blob["variables"][0]["fill_value"]
    with pytest.raises(ArchiveError, match="fill_value"):
        parse_config(blob)


def test_misspelled_fill_value_is_rejected_not_defaulted() -> None:
    """`fillvalues` must not fall through to a default.

    This is the whole reason unknown keys are refused: a typo in the
    one field that cannot be inferred would otherwise produce a
    perfectly-formed archive with a sentinel nobody chose.
    """
    blob = _config()
    del blob["variables"][0]["fill_value"]
    blob["variables"][0]["fillvalues"] = -9999.0
    with pytest.raises(ArchiveError, match="unknown key"):
        parse_config(blob)


@pytest.mark.parametrize("bad", [None, "", [], {}, True])
def test_null_or_non_numeric_fill_value_is_rejected(bad) -> None:
    """Nonsense is rejected — but a plain number, including 0, is not.

    `fill_value: 0` is a legitimate declaration and the archiver has no
    business second-guessing it. Only the *shape* of the value is
    checked, never its physical plausibility.
    """
    blob = _config()
    blob["variables"][0]["fill_value"] = bad
    with pytest.raises(ArchiveError):
        parse_config(blob)


def test_zero_is_a_valid_fill_value() -> None:
    blob = _config()
    blob["variables"][0]["fill_value"] = 0
    assert parse_config(blob).variables[0].fill_value == 0.0


def test_fill_value_nan_and_numeric_both_accepted() -> None:
    """Both are legal; neither is coerced into the other."""
    nan_cfg = parse_config(_config())
    assert math.isnan(nan_cfg.variables[0].fill_value)

    blob = _config()
    blob["variables"][0]["fill_value"] = -1234.5
    num_cfg = parse_config(blob)
    assert num_cfg.variables[0].fill_value == -1234.5


def test_unknown_top_level_key_is_rejected() -> None:
    with pytest.raises(ArchiveError, match="unknown key"):
        parse_config(_config(extra_setting=True))


def test_unknown_grid_and_source_keys_are_rejected() -> None:
    blob = _config()
    blob["grid"]["resampling"] = "bilinear"
    with pytest.raises(ArchiveError, match="unknown key"):
        parse_config(blob)

    blob = _config()
    blob["variables"][0]["source"]["cache"] = True
    with pytest.raises(ArchiveError, match="unknown key"):
        parse_config(blob)


def test_year_outside_measured_range_is_rejected() -> None:
    with pytest.raises(ArchiveError, match="outside"):
        parse_config(_config(year=1999))


def test_pass_required_for_fy3_and_forbidden_for_nsmc() -> None:
    blob = _config(product="fy3c", source_path="F:/DATA/fy3c/2017")
    with pytest.raises(ArchiveError, match="pass"):
        parse_config(blob)

    blob["pass"] = "D"
    assert parse_config(blob).pass_letter == "D"

    nsmc = _config()
    nsmc["pass"] = "A"  # `pass` is a keyword, so this cannot be a kwarg
    with pytest.raises(ArchiveError, match="only meaningful for FY-3"):
        parse_config(nsmc)


def test_scaled_true_is_rejected() -> None:
    blob = _config()
    blob["variables"][0]["scaled"] = True
    with pytest.raises(ArchiveError, match="scaled"):
        parse_config(blob)


def test_load_config_reports_missing_and_malformed_files(tmp_path) -> None:
    with pytest.raises(ArchiveError, match="not found"):
        load_config(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ArchiveError, match="not valid JSON"):
        load_config(bad)


# ---------------------------------------------------------------------------
# Manifest accounting
# ---------------------------------------------------------------------------


def _entry(path: str = "a.img", obs: int = 0) -> ManifestEntry:
    return ManifestEntry(
        path=path,
        role="variable:soil_moisture",
        obs=obs,
        bytes=100,
        sha256="ab" * 32,
        shape=(4, 6),
        dtype="float32",
    )


def test_accounts_for_every_input() -> None:
    """`totals` is recomputed from the entries, and a duplicate aborts."""
    m = Manifest(
        product="nsmc",
        year=2017,
        source_path="F:/x",
        entries=(_entry("a.img", 0), _entry("b.img", 1)),
    )
    assert m.totals == {"files": 2, "bytes": 200, "observations": 2}
    m.check_totals(m.totals)

    with pytest.raises(ArchiveError, match="more than once"):
        build_manifest(
            product="nsmc",
            year=2017,
            source_path=Path("F:/x"),
            records=[("a.img", "variable:soil_moisture", 0, 1, "ab" * 32, (4, 6), "float32")] * 2,
        )


def test_empty_manifest_is_rejected() -> None:
    with pytest.raises(ArchiveError, match="empty slice"):
        build_manifest(product="nsmc", year=2017, source_path=Path("F:/x"), records=[])


def test_totals_mismatch_aborts() -> None:
    m = Manifest(product="nsmc", year=2017, source_path="F:/x", entries=(_entry(),))
    with pytest.raises(ArchiveError, match="disagrees"):
        m.check_totals({"files": 99, "bytes": 100, "observations": 1})
    with pytest.raises(ArchiveError, match="missing"):
        m.check_totals({"bytes": 100})
    with pytest.raises(ArchiveError, match="unknown key"):
        m.check_totals({"files": 1, "bytes": 100, "observations": 1, "extra": 0})


def test_manifest_round_trips_through_json(tmp_path) -> None:
    m = Manifest(
        product="nsmc",
        year=2017,
        source_path="F:/x",
        entries=(_entry("a.img", 0), _entry("b.img", 1)),
        created_utc="2026-10-02T00:00:00Z",
    )
    p = tmp_path / "manifest.json"
    m.write(p)
    back = Manifest.read(p)
    assert back.entries == m.entries
    assert back.archive_format_version == ARCHIVE_FORMAT_VERSION


def test_tampered_totals_are_rejected_on_read(tmp_path) -> None:
    """A manifest whose totals were edited must not be readable."""
    m = Manifest(
        product="nsmc",
        year=2017,
        source_path="F:/x",
        entries=(_entry(), _entry("b.img", 1)),
        created_utc="2026-10-02T00:00:00Z",
    )
    p = tmp_path / "manifest.json"
    m.write(p)
    blob = json.loads(p.read_text(encoding="utf-8"))
    blob["totals"]["files"] = 1
    p.write_text(json.dumps(blob), encoding="utf-8")
    with pytest.raises(ArchiveError, match="disagrees"):
        Manifest.read(p)


def test_unknown_format_version_is_rejected(tmp_path) -> None:
    m = Manifest(product="nsmc", year=2017, source_path="F:/x", entries=(_entry(),))
    p = tmp_path / "manifest.json"
    m.write(p)
    blob = json.loads(p.read_text(encoding="utf-8"))
    blob["archive_format_version"] = 99
    p.write_text(json.dumps(blob), encoding="utf-8")
    with pytest.raises(ArchiveError, match="format version"):
        Manifest.read(p)


def test_checksum_detects_tampering(tmp_path) -> None:
    """Flipping one byte changes the digest — the basis of verify."""
    f = tmp_path / "a.img"
    f.write_bytes(b"0123456789")
    before = sha256_file(f)
    raw = bytearray(f.read_bytes())
    raw[4] ^= 0xFF
    f.write_bytes(bytes(raw))
    assert sha256_file(f) != before


# ---------------------------------------------------------------------------
# Writer: structure, dtype, fill_value, atomic publish
# ---------------------------------------------------------------------------


def _observations(tmp_path: Path, n: int = 3, fmt: str = "envi"):
    obs, times, paths = [], [], []
    for i in range(n):
        data = np.full((4, 6), np.nan, dtype=np.float32)
        data[0, 0] = float(i)
        if fmt == "envi":
            p = write_envi(tmp_path, f"d{i}", data)
        else:
            p = write_geotiff(tmp_path, f"d{i}", data, pixel_scale=None, tiepoint=None)
        paths.append(p)
        obs.append(Observation(source_path=p, role="variable:soil_moisture", obs=i, array=data))
        times.append(1_500_000_000_000_000_000 + i * 86_400_000_000_000)
    return obs, times, paths


def test_slice_structure_matches_the_schema(tmp_path) -> None:
    obs, times, _ = _observations(tmp_path)
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, obs), times)

    g = zarr.open_group(out, mode="r")
    assert g.attrs["archive_format_version"] == ARCHIVE_FORMAT_VERSION
    assert g.attrs["product"] == "nsmc"
    assert g.attrs["year"] == 2017
    assert g.attrs["grid"]["nlat"] == 4
    assert (out / SIDECAR_DIR / MANIFEST_NAME).is_file()

    arr = g["soil_moisture"]
    assert arr.shape == (3, 4, 6)
    assert arr.dtype == np.float32
    assert g[TIME_ARRAY].shape == (3,)


def test_values_and_sentinel_survive_the_write(tmp_path) -> None:
    """The NaN sentinel round-trips, and the data is untouched."""
    obs, times, _ = _observations(tmp_path)
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, obs), times)

    arr = zarr.open_group(out, mode="r")["soil_moisture"]
    for i, o in enumerate(obs):
        # assert_array_equal treats NaN as equal to NaN, which is the
        # behaviour we want: the sentinel must come back as NaN.
        np.testing.assert_array_equal(arr[i], o.array)


def test_manifest_accounts_for_the_written_slice(tmp_path) -> None:
    obs, times, paths = _observations(tmp_path)
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    manifest = write_slice(out, cfg, single_variable_supplier(cfg, obs), times)

    assert len(manifest.entries) == 3
    assert manifest.totals["files"] == 3
    assert manifest.totals["bytes"] == sum(p.stat().st_size for p in paths)
    on_disk = Manifest.read(out / SIDECAR_DIR / MANIFEST_NAME)
    assert on_disk.entries == manifest.entries


def test_interrupted_write_leaves_no_archive(tmp_path) -> None:
    """A failed slice must not be observable.

    Injects a failure by giving one observation the wrong shape, which
    the geometry check rejects mid-write.
    """
    obs, times, _ = _observations(tmp_path, n=2)
    obs[1] = Observation(
        source_path=obs[1].source_path,
        role="variable:soil_moisture",
        obs=1,
        array=np.zeros((9, 9), dtype=np.float32),
    )
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    with pytest.raises(ArchiveError, match="declared grid"):
        write_slice(out, cfg, single_variable_supplier(cfg, obs), times)

    assert not out.exists()
    assert not out.with_name(out.name + ".tmp").exists()


def test_existing_output_is_not_clobbered_by_default(tmp_path) -> None:
    obs, times, _ = _observations(tmp_path, n=1)
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, obs), times)
    marker = out / SIDECAR_DIR / "DO_NOT_DELETE"
    marker.write_text("x", encoding="utf-8")

    with pytest.raises(ArchiveError, match="already exists"):
        write_slice(out, cfg, single_variable_supplier(cfg, obs), times)
    assert marker.exists()


def test_overwrite_replaces_cleanly(tmp_path) -> None:
    obs, times, _ = _observations(tmp_path, n=1)
    cfg = parse_config(_config())
    out = tmp_path / "slice.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, obs), times)
    (out / SIDECAR_DIR / "DO_NOT_DELETE").write_text("x", encoding="utf-8")

    write_slice(out, cfg, single_variable_supplier(cfg, obs), times, overwrite=True)
    assert not (out / SIDECAR_DIR / "DO_NOT_DELETE").exists()
    assert (out / SIDECAR_DIR / MANIFEST_NAME).is_file()
    assert not out.with_name(out.name + ".retired").exists()


def test_empty_slice_is_refused(tmp_path) -> None:
    cfg = parse_config(_config())
    with pytest.raises(ArchiveError, match="empty slice"):
        write_slice(tmp_path / "x.zarr", cfg, [], [])


def test_fy3_slice_has_the_same_shape_and_records_pass(tmp_path) -> None:
    """FY-3 and NSMC go through one code path, so one shape.

    Task 109 measured both products to be the same 0.1-degree
    3600 x 1800 grid, which is why the archiver has a single array
    layout. This pins that: a FY-3 slice and an NSMC slice built from
    the same grid have identical array shape, and the pass letter is
    recorded as root metadata rather than as a structure axis.
    """
    fy3_blob = {
        "product": "fy3c",
        "year": 2017,
        "pass": "D",
        "source_path": "F:/DATA/fy3c/2017",
        "grid": _grid_dict(),
        "variables": [
            {
                "name": "soil_moisture",
                "dtype": "float32",
                "fill_value": "NaN",
                "source": {"format": "geotiff", "pattern": "FY3C_*.TIFF"},
            }
        ],
    }
    fy3_cfg = parse_config(fy3_blob)
    nsmc_cfg = parse_config(_config())

    data = np.arange(24, dtype=np.float32).reshape(4, 6)
    fy3_obs = [
        Observation(
            source_path=write_geotiff(tmp_path, f"f{i}", data),
            role="variable:soil_moisture",
            obs=i,
            array=data,
        )
        for i in range(2)
    ]
    nsmc_obs, nsmc_times, _ = _observations(tmp_path, n=2)
    # The two fixture sets share tmp_path, so give the ENVI files a
    # distinct prefix to keep the manifest's duplicate check happy.
    nsmc_obs = [
        Observation(source_path=p.source_path, role=p.role, obs=p.obs, array=p.array)
        for p in nsmc_obs
    ]

    fy3_out = tmp_path / "fy3.zarr"
    nsmc_out = tmp_path / "nsmc.zarr"
    write_slice(fy3_out, fy3_cfg, single_variable_supplier(fy3_cfg, fy3_obs), [1, 2])
    write_slice(nsmc_out, nsmc_cfg, single_variable_supplier(nsmc_cfg, nsmc_obs), nsmc_times)

    fy3_arr = zarr.open_group(fy3_out, mode="r")["soil_moisture"]
    nsmc_arr = zarr.open_group(nsmc_out, mode="r")["soil_moisture"]
    assert fy3_arr.shape == nsmc_arr.shape == (2, 4, 6)

    g = zarr.open_group(fy3_out, mode="r")
    assert g.attrs["pass"] == "D"
    assert "pass" not in zarr.open_group(nsmc_out, mode="r").attrs
    assert fy3_arr.dtype == nsmc_arr.dtype == np.float32


def test_declared_grid_disagreement_fails_before_publish(tmp_path) -> None:
    """A source whose geometry disagrees with the config is refused.

    The config is the declared truth; a file that does not match it is
    a discovery, not something to paper over by resizing an array.
    """
    cfg = parse_config(_config())
    bad = write_envi(tmp_path, "bad", np.zeros((5, 5), dtype=np.float32))
    obs = [
        Observation(
            source_path=bad,
            role="variable:soil_moisture",
            obs=0,
            array=np.zeros((5, 5), dtype=np.float32),
        )
    ]
    out = tmp_path / "slice.zarr"
    with pytest.raises(ArchiveError, match="declared grid"):
        write_slice(out, cfg, single_variable_supplier(cfg, obs), [1])
    assert not out.exists()
