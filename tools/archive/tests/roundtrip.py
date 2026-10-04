"""Round-trip: the archive reads back exactly what the source held.

Named `roundtrip.py` per `specs/SPEC-archive.md` § Testing strategy.
This is the suite that answers the only question that matters about an
archive: are the values still the values?

It goes one step past the unit tests. `fidelity.py` checks the
decoders; `roundtrip.py` checks the **whole path** — decode, write,
publish, re-read, re-verify — against the original bytes, and asserts
that `verify --against-raw` independently agrees.

The real-data test at the bottom is opt-in via `Q4R_ARCHIVE_SOURCE` and
`Q4R_ARCHIVE_OUT`. It is skipped by default because it needs the `F:`
volume, but when it runs it is the most valuable test in the
repository: it proves the fidelity contract on the actual data the
archive exists to preserve.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster_archive.cli import main
from next_qa4raster_archive.config import parse_config
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.products import date_to_ns, discover_dated_sources
from next_qa4raster_archive.schema import MANIFEST_NAME, SIDECAR_DIR, TIME_ARRAY
from next_qa4raster_archive.verify import (
    verify_against_raw,
    verify_slice,
)
from next_qa4raster_archive.writer import Observation, write_slice
from tests.fixtures import single_variable_supplier, write_envi

#: Set to a real NSMC year directory to run the live round-trip.
#: Unset by default: the suite must pass on a machine without `F:`.
LIVE_SOURCE_DIR = os.environ.get("Q4R_ARCHIVE_SOURCE", "")


# ---------------------------------------------------------------------------
# Synthetic round-trip
# ---------------------------------------------------------------------------


def _make_year(directory: Path, days: list[int], *, shape=(4, 6)) -> list[Path]:
    paths = []
    for day in days:
        data = np.full(shape, np.nan, dtype=np.float32)
        data[0, 0] = float(day)
        data[1, :] = np.arange(shape[1], dtype=np.float32)
        paths.append(write_envi(directory, f"SmC_MERG_Day_{day}_Global", data))
    return paths


def _config_for(directory: Path, *, year: int = 2017) -> dict:
    return {
        "product": "nsmc",
        "year": year,
        "source_path": str(directory),
        "grid": {
            "kind": "regular_latlon",
            "nlat": 4,
            "nlon": 6,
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
                "source": {"format": "envi_bsq", "pattern": "SmC_MERG_Day_*_Global.img"},
            }
        ],
    }


def _build(directory: Path, out: Path, days: list[int]):
    from next_qa4raster_archive.products import nsmc

    cfg = parse_config(_config_for(directory))
    sources = discover_dated_sources(directory, cfg.variables[0].source.pattern, year=cfg.year)
    times = [date_to_ns(s.day) for s in sources]

    def supply(i: int):
        return {
            cfg.variables[0].manifest_role: Observation(
                source_path=sources[i].path,
                role=cfg.variables[0].manifest_role,
                obs=i,
                array=nsmc.read(sources[i].path, cfg),
            )
        }

    return write_slice(out, cfg, supply, times), sources


def test_round_trip_is_cell_for_cell_identical(tmp_path) -> None:
    """Every cell of every day comes back unchanged, sentinel included."""
    days = [20170101, 20170102, 20170103]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    paths = _make_year(src_dir, days)

    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    stored = zarr.open_group(out, mode="r")["soil_moisture"]
    assert stored.shape == (3, 4, 6)
    for i, path in enumerate(paths):
        from next_qa4raster_archive.decoders.envi_bsq import read_envi_bsq

        np.testing.assert_array_equal(stored[i], read_envi_bsq(path))


def test_time_axis_is_ordered_and_exact(tmp_path) -> None:
    """Nanosecond timestamps, ordered, with gaps left as gaps."""
    # Non-contiguous on purpose: 2 and 4 January are absent.
    days = [20170101, 20170103, 20170105]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)

    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    t = zarr.open_group(out, mode="r")[TIME_ARRAY][...]
    assert t.shape == (3,)
    assert list(t) == sorted(t)
    assert t[1] - t[0] == 2 * 86_400 * 10**9  # a real two-day gap
    assert t[0] // 10**9 == 1_483_228_800  # 2017-01-01T00:00:00Z


def test_u_is_the_number_of_files_present_not_calendar_days(tmp_path) -> None:
    """A partial year is a partial slice, never padded."""
    days = [20170101, 20170102, 20170103]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    out = tmp_path / "slice.zarr"
    manifest, sources = _build(src_dir, out, days)

    assert manifest.totals["observations"] == 3
    assert manifest.totals["files"] == 3
    assert zarr.open_group(out, mode="r")["soil_moisture"].shape[0] == 3
    # Calendar January has 31 days; the slice has 3.
    assert len(sources) == 3


def test_verify_against_raw_passes_on_a_good_slice(tmp_path) -> None:
    days = [20170101, 20170102, 20170103]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    from next_qa4raster_archive.products import nsmc

    report = verify_against_raw(out, src_dir, read_source=nsmc.read)
    assert report.ok, report.problems
    assert report.cells_compared == 3 * 4 * 6

    self_check = verify_slice(out)
    assert self_check.ok, self_check.problems


def test_verify_detects_the_two_records_of_a_pass_disagreeing(tmp_path) -> None:
    """Root attrs and the manifest must not tell different stories.

    Regression test for a real event: `pass` was added to the manifest
    in Task 114 *after* an FY-3 slice had already been written, so that
    slice carried `pass: "D"` in its root attributes and nothing in its
    manifest. `verify` caught it, and the slice had to be rebuilt.

    The bug it guards is not the missing field — it is the existence of
    two records of one fact with nothing reconciling them. A slice
    whose pass reads `D` from the attributes and `null` from the
    manifest is a slice a consumer cannot reason about.
    """
    import json

    import zarr

    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, fy3
    from next_qa4raster_archive.schema import ATTR_PASS, MANIFEST_NAME, SIDECAR_DIR
    from next_qa4raster_archive.writer import Observation, write_slice
    from tests.fixtures import write_geotiff

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    days = [20170101, 20170102]
    for day in days:
        data = np.full((4, 6), np.nan, dtype=np.float32)
        data[0, 0] = float(day)
        write_geotiff(src_dir, f"FY3C_MWRI_D_{day}", data, gdal_nodata="nan", extension=".TIFF")

    cfg = parse_config(
        {
            "product": "fy3c",
            "year": 2017,
            "pass": "D",
            "source_path": str(src_dir),
            "grid": {
                "kind": "regular_latlon",
                "nlat": 4,
                "nlon": 6,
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
                    "source": {"format": "geotiff", "pattern": "FY3C_MWRI_D_*.TIFF"},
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
            array=fy3.read(sources[i].path, cfg),
        )

    out = tmp_path / "fy3.zarr"
    write_slice(out, cfg, single_variable_supplier(cfg, observation), times)

    # Consistent to start with.
    assert verify_slice(out).ok
    assert zarr.open_group(out, mode="r").attrs[ATTR_PASS] == "D"

    # Now reproduce the real defect: the manifest loses the pass while
    # the root attributes keep it.
    manifest_path = out / SIDECAR_DIR / MANIFEST_NAME
    blob = json.loads(manifest_path.read_text(encoding="utf-8"))
    del blob["pass"]
    manifest_path.write_text(json.dumps(blob), encoding="utf-8")

    report = verify_slice(out)
    assert not report.ok
    assert any("pass" in p for p in report.problems)


def test_verify_against_raw_detects_a_single_flipped_byte(tmp_path) -> None:
    """The load-bearing negative control: corruption must be caught."""
    days = [20170101, 20170102, 20170103]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    paths = _make_year(src_dir, days)
    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    from next_qa4raster_archive.products import nsmc

    # Corrupt one pixel of one source file, keeping the length identical.
    target = paths[1]
    raw = bytearray(target.read_bytes())
    raw[8] ^= 0x01
    target.write_bytes(bytes(raw))

    report = verify_against_raw(out, src_dir, read_source=nsmc.read)
    assert not report.ok
    assert any("sha256 mismatch" in p for p in report.problems)


def test_verify_against_raw_detects_a_value_change_that_keeps_the_size(
    tmp_path,
) -> None:
    """A rewrite that preserves byte count must still be caught.

    Overwriting a source with different values of the same shape is the
    scenario a checksum alone would be expected to catch; this pins
    that the check is wired to run at all, rather than asserting a
    particular mechanism.
    """
    days = [20170101]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    from next_qa4raster_archive.products import nsmc

    replacement = np.zeros((4, 6), dtype=np.float32)
    replacement[0, 0] = 999.0
    write_envi(src_dir, "SmC_MERG_Day_20170101_Global", replacement)

    report = verify_against_raw(out, src_dir, read_source=nsmc.read)
    assert not report.ok
    joined = " ".join(report.problems)
    assert "sha256 mismatch" in joined or "differ from the source" in joined


def test_multi_variable_slice_keeps_each_dtype_and_its_bits(tmp_path) -> None:
    """A soil-moisture and a flag array in one slice, both unaltered.

    The real NSMC and FY-3 sources carry only `soil_moisture`, so the
    multi-variable write path is not exercised by any real archive.
    That is exactly where a dtype promotion would hide: `convert` does
    `.astype(np.float32)` in two places, and a second array in the same
    slice is the case most likely to inherit it by accident.

    The flags are checked bit-for-bit, including values that a
    rescale would silently change — 65535 must stay 65535, and 1 must
    stay 1 rather than becoming 1/255.
    """

    import zarr

    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.decoders.envi_bsq import read_envi_bsq
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, nsmc
    from next_qa4raster_archive.writer import Observation, write_slice

    days = [20170101, 20170102]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    sm_paths, flag_paths = [], []
    for day in days:
        sm = np.full((4, 6), np.nan, dtype=np.float32)
        sm[0, 0] = float(day)
        sm_paths.append(write_envi(src_dir, f"SmC_MERG_Day_{day}_Global", sm))
        # 65535 and 1 are the two values a rescale would wreck.
        flags = np.array(
            [
                [0, 1, 2, 65535, 3, 4],
                [7, 8, 9, 10, 11, 12],
                [13, 14, 15, 16, 17, 18],
                [19, 20, 21, 22, 23, 24],
            ],
            dtype=np.uint16,
        )
        flag_paths.append(write_envi(src_dir, f"flags_{day}", flags))

    cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(src_dir),
            "grid": {
                "kind": "regular_latlon",
                "nlat": 4,
                "nlon": 6,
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
                },
                {
                    "name": "flags",
                    "dtype": "uint16",
                    "fill_value": 65535,
                    "source": {"format": "envi_bsq", "pattern": "flags_*.img"},
                },
            ],
        }
    )

    sm_src = discover_dated_sources(src_dir, "SmC_*.img", year=cfg.year)
    flag_src = discover_dated_sources(src_dir, "flags_*.img", year=cfg.year)
    times = [date_to_ns(s.day) for s in sm_src]
    per_variable = [
        (cfg.variables[0], sm_src),
        (cfg.variables[1], flag_src),
    ]

    out = tmp_path / "multi.zarr"

    def supply(i: int):
        return {
            variable.manifest_role: Observation(
                source_path=found[i].path,
                role=variable.manifest_role,
                obs=i,
                array=nsmc.read(found[i].path, cfg),
            )
            for variable, found in per_variable
        }

    manifest = write_slice(out, cfg, supply, times)

    group = zarr.open_group(out, mode="r")
    assert set(group.array_keys()) >= {"soil_moisture", "flags"}
    assert group["soil_moisture"].dtype == np.float32
    assert group["flags"].dtype == np.uint16

    for i in range(len(days)):
        np.testing.assert_array_equal(group["soil_moisture"][i], read_envi_bsq(sm_paths[i]))
        np.testing.assert_array_equal(group["flags"][i], read_envi_bsq(flag_paths[i]))
    # Explicit: the values a rescale or a promotion would destroy.
    assert int(group["flags"][0][0, 3]) == 65535
    assert int(group["flags"][0][0, 1]) == 1

    # Every source file is accounted for: two variables x two days.
    assert manifest.totals["files"] == 4
    assert manifest.totals["observations"] == 2
    assert {e.role for e in manifest.entries} == {v.manifest_role for v, _ in per_variable}


def test_write_slice_rejects_a_variable_with_no_reading(tmp_path) -> None:
    """A missing variable is an error, not a silently unfilled array.

    This is the failure the mapping-based supply exists to prevent: an
    array that was never written reads back as fill_value, which for
    flags is a valid-looking bit pattern.
    """
    from next_qa4raster_archive.config import parse_config
    from next_qa4raster_archive.products import date_to_ns, discover_dated_sources, nsmc
    from next_qa4raster_archive.writer import Observation, write_slice

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    for day in (20170101,):
        write_envi(src_dir, f"SmC_MERG_Day_{day}_Global", np.full((4, 6), 1.0, np.float32))
        write_envi(
            src_dir,
            f"flags_{day}",
            np.ones((4, 6), np.uint16),
        )
    cfg = parse_config(
        {
            "product": "nsmc",
            "year": 2017,
            "source_path": str(src_dir),
            "grid": {
                "kind": "regular_latlon",
                "nlat": 4,
                "nlon": 6,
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
                },
                {
                    "name": "flags",
                    "dtype": "uint16",
                    "fill_value": 65535,
                    "source": {"format": "envi_bsq", "pattern": "flags_*.img"},
                },
            ],
        }
    )
    sources = discover_dated_sources(src_dir, "SmC_*.img", year=cfg.year)
    times = [date_to_ns(s.day) for s in sources]
    out = tmp_path / "multi.zarr"

    def supply(i: int):
        # Deliberately forget the flags variable.
        return {
            cfg.variables[0].manifest_role: Observation(
                source_path=sources[i].path,
                role=cfg.variables[0].manifest_role,
                obs=i,
                array=nsmc.read(sources[i].path, cfg),
            )
        }

    with pytest.raises(ArchiveError, match="no reading for"):
        write_slice(out, cfg, supply, times)
    assert not out.exists()


def test_verify_flags_a_tampered_manifest(tmp_path) -> None:
    days = [20170101]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    out = tmp_path / "slice.zarr"
    _build(src_dir, out, days)

    manifest_path = out / SIDECAR_DIR / MANIFEST_NAME
    blob = manifest_path.read_text(encoding="utf-8").replace('"files": 1', '"files": 7')
    manifest_path.write_text(blob, encoding="utf-8")
    with pytest.raises(ArchiveError, match="disagrees"):
        verify_slice(out)


def test_corrupt_source_aborts_the_whole_slice(tmp_path) -> None:
    """A missing day is normal; a corrupt day is fatal.

    If a corrupt file were skipped, `U` would silently disagree with
    the manifest's `files` — an archive that miscounts its own
    contents, which is the failure this whole module is designed to
    avoid.
    """
    days = [20170101, 20170102]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    paths = _make_year(src_dir, days)

    raw = bytearray(paths[1].read_bytes())
    paths[1].write_bytes(bytes(raw[: len(raw) // 2]))  # truncate

    out = tmp_path / "slice.zarr"
    with pytest.raises(ArchiveError):
        _build(src_dir, out, days)
    assert not out.exists()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_preserve_and_verify(tmp_path, capsys) -> None:
    import json

    days = [20170101, 20170102, 20170103]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    cfg_path = tmp_path / "c.json"
    cfg_path.write_text(json.dumps(_config_for(src_dir)), encoding="utf-8")

    out = tmp_path / "slice.zarr"
    assert main(["preserve", "--config", str(cfg_path), "--output", str(out)]) == 0
    assert out.is_dir()
    assert main(["verify", "--output", str(out)]) == 0
    assert main(["verify", "--output", str(out), "--against-raw", str(src_dir)]) == 0
    assert "PASS" in capsys.readouterr().out


def test_cli_dry_run_writes_nothing(tmp_path, capsys) -> None:
    days = [20170101, 20170102]
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    _make_year(src_dir, days)
    cfg_path = tmp_path / "c.json"
    import json

    cfg_path.write_text(json.dumps(_config_for(src_dir)), encoding="utf-8")
    out = tmp_path / "slice.zarr"
    assert main(["preserve", "--config", str(cfg_path), "--output", str(out), "--dry-run"]) == 0
    assert not out.exists()
    text = capsys.readouterr().out
    assert "DRY RUN" in text
    assert "files (U)     : 2" in text


# ---------------------------------------------------------------------------
# Real data (opt-in)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not LIVE_SOURCE_DIR, reason="set Q4R_ARCHIVE_SOURCE to a real year dir")
def test_real_nsmc_round_trip() -> None:
    """The whole path against the actual data the archive exists for."""
    source = Path(LIVE_SOURCE_DIR)
    if not source.is_dir():
        pytest.skip(f"{source} is not present on this machine")
    year = int(source.name)
    out = Path(os.environ.get("Q4R_ARCHIVE_OUT", "")) / f"nsmc_{year}.zarr"
    if not out.parent.is_dir():
        pytest.skip("Q4R_ARCHIVE_OUT is not set to a writable directory")

    cfg_blob = _config_for(source, year=year)
    cfg_blob["grid"] = {
        "kind": "regular_latlon",
        "nlat": 1800,
        "nlon": 3600,
        "lat0": 90.0,
        "lon0": -180.0,
        "dlat": -0.1,
        "dlon": 0.1,
        "crs": "WGS-84",
    }
    cfg = parse_config(cfg_blob)
    sources = discover_dated_sources(source, cfg.variables[0].source.pattern, year=year)
    assert sources, "no source files found"

    from next_qa4raster_archive.products import nsmc

    def observation(i: int):
        return Observation(
            source_path=sources[i].path,
            role=cfg.variables[0].manifest_role,
            obs=i,
            array=nsmc.read(sources[i].path),
        )

    times = [date_to_ns(s.day) for s in sources]
    write_slice(out, cfg, single_variable_supplier(cfg, observation), times, overwrite=True)

    report = verify_against_raw(out, source, read_source=nsmc.read, limit=8)
    assert report.ok, report.problems
    # `--limit` caps how many observations are re-read, so the expected
    # cell count is min(limit, available) rather than the limit itself.
    assert report.cells_compared == min(8, len(sources)) * 1800 * 3600

    # The grid really is 0.1 degrees, not the 0.25 the repo docs claim.
    stored = zarr.open_group(out, mode="r")["soil_moisture"]
    assert stored.shape == (len(sources), 1800, 3600)
    assert stored.dtype == np.float32
    # And the sentinel really is NaN, not -9999. Task 111 measured
    # 5 059 089 NaN pixels in a real 2017 raster.
    sample = stored[0]
    assert int(np.isnan(sample).sum()) > 0
