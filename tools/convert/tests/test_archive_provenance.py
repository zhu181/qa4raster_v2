"""The archive provenance link in `.q4r/source.json` (rev T).

`SPEC-convert.md` § Archive provenance link requires that a store built
from an archive slice record which slice it came from, which format
version that slice declares, and the SHA-256 of the slice's manifest.

**The case that matters most is the negative one.** A store built from
raw files must contain *none* of the three keys — absent, not null. A
`null` would claim the question was asked and answered "no archive",
when the truth is that the dataset was never built from one. A record
that overstates what it knows about its own origin is worse than one
that says nothing, because the overstatement is invisible in a diff.

These tests write real slices with the real archiver, so the manifest
being hashed is the real published record.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from next_qa4raster_convert import provenance, sidecars
from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

NLAT, NLON = 3, 4
DAYS = [20170101, 20170102]


def _write_envi(directory: Path, name: str, array: np.ndarray) -> Path:
    from ._archive_fixtures import write_envi

    return write_envi(directory, name, array)


def _build_slice(tmp_path: Path) -> Path:
    """A real archive slice, with its real `.q4r/manifest.json`."""
    from next_qa4raster_archive.config import parse_config as parse_archive_config
    from next_qa4raster_archive.products import date_to_ns
    from next_qa4raster_archive.products.nsmc import discover_for, read
    from next_qa4raster_archive.writer import Observation, write_slice

    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    for day in DAYS:
        raster = np.full((NLAT, NLON), np.nan, dtype=np.float32)
        raster[0, 0] = float(day)
        _write_envi(src, f"SmC_MERG_Day_{day}_Global", raster)

    cfg = parse_archive_config(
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
                    "dtype": "float32",
                    "fill_value": "NaN",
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


def _archive_convert_config(output: Path, slice_path: Path):
    """A `convert` config whose dataset reads an archive slice."""
    return parse_config(
        {
            "dataset": {
                "short_name": "nsmc_2017",
                "reader": "archive",
                "storage_path": str(slice_path),
                "variable": {"short_name": "soil_moisture"},
                "reader_options": {"archive_path": str(slice_path)},
                "bbox": [-90.0, -180.0, 90.0, 180.0],
            },
            "time_range": ["2017-01-01", "2017-01-02"],
            "chunk_hint_pixels": 64,
            "idempotency": "mtime",
            "output": str(output),
        }
    )


def _write_and_read(out: Path, cfg) -> dict:
    sidecars.write_sidecars(out, cfg, n_pixels=4, n_timesteps=2, converter_version="test")
    return json.loads((out / ".q4r" / "source.json").read_text(encoding="utf-8"))


# --- the present case -------------------------------------------------------


def test_archive_store_records_all_three_keys(tmp_path) -> None:
    slice_path = _build_slice(tmp_path)
    out = tmp_path / "o.zarr"
    record = _write_and_read(out, _archive_convert_config(out, slice_path))

    assert record["archive_slice"] == slice_path.resolve().as_posix()
    assert record["archive_format_version"] == 1
    assert record["archive_manifest_sha256"].startswith("sha256:")


def test_the_hash_is_the_manifest_and_really_changes_with_it(tmp_path) -> None:
    """The hash must be the manifest's, and must be *sensitive*.

    A digest that does not move when the file changes is a constant
    dressed up as a guarantee, so the test edits the manifest and
    requires a different answer.
    """
    slice_path = _build_slice(tmp_path)
    out = tmp_path / "o.zarr"
    cfg = _archive_convert_config(out, slice_path)
    first = _write_and_read(out, cfg)["archive_manifest_sha256"]

    # The recorded hash equals a direct hash of the file on disk.
    manifest = slice_path / ".q4r" / "manifest.json"
    assert first == provenance.hash_whole_file(manifest)

    blob = json.loads(manifest.read_text(encoding="utf-8"))
    blob["totals"]["observations"] = 999
    manifest.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    second = _write_and_read(out, cfg)["archive_manifest_sha256"]
    assert second != first


def test_the_version_comes_from_the_manifest_not_a_constant(tmp_path) -> None:
    """A slice stamped with a different version must be reported as such."""
    slice_path = _build_slice(tmp_path)
    manifest = slice_path / ".q4r" / "manifest.json"
    blob = json.loads(manifest.read_text(encoding="utf-8"))
    blob["archive_format_version"] = 7
    manifest.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    out = tmp_path / "o.zarr"
    record = _write_and_read(out, _archive_convert_config(out, slice_path))
    assert record["archive_format_version"] == 7


# --- the absent case --------------------------------------------------------


def test_a_raw_store_contains_none_of_the_three_keys(tmp_path) -> None:
    """The load-bearing negative test.

    `make_synthetic_config` is a raw-file dataset, so all three keys
    must be **absent from the dict entirely** — not present with a null
    value. `assert "archive_slice" not in record` is the whole claim;
    a `record.get(...) is None` would pass either way and prove nothing.
    """
    from .conftest import make_synthetic_config

    out = tmp_path / "o.zarr"
    record = _write_and_read(out, make_synthetic_config(out))

    for key in (
        "archive_slice",
        "archive_format_version",
        "archive_manifest_sha256",
    ):
        assert key not in record, f"{key} must be absent, not null"
        assert key not in json.dumps(record), f"{key} leaked into the record"


def test_every_raw_reader_is_absent_not_just_the_synthetic_one(tmp_path) -> None:
    """Guard the rule across readers, not one config.

    The omission is a property of "not built from an archive", and a
    single passing case would not survive someone adding a reader.
    """
    for reader in ("geo_raster_file", "ismn_stm", "csv_stations"):
        cfg = parse_config(
            {
                "dataset": {
                    "short_name": f"demo_{reader}",
                    "reader": reader,
                    "storage_path": "synthetic://ignore",
                    "variable": {"short_name": "soil_moisture"},
                    "bbox": [-90.0, -180.0, 90.0, 180.0],
                },
                "time_range": ["2020-01-01", "2020-01-02"],
                "chunk_hint_pixels": 64,
                "idempotency": "mtime",
                "output": str(tmp_path / f"{reader}.zarr"),
            }
        )
        record = provenance.archive_provenance(cfg.dataset)
        assert record is None, f"{reader} must contribute no archive keys"


# --- unit-level edge cases --------------------------------------------------


def test_non_archive_dataset_returns_none() -> None:
    dataset = Dataset(
        short_name="x",
        reader="geo_raster_file",
        storage_path="synthetic://ignore",
        variable=DatasetVariable(short_name="sm"),
    )
    assert provenance.archive_provenance(dataset) is None


def test_archive_reader_without_a_path_returns_none() -> None:
    """Defensive: the reader would have refused, so record nothing.

    Reaching this means the sidecar is written by a path that never read
    the slice. Guessing a slice would be worse than recording nothing.
    """
    dataset = Dataset(
        short_name="x",
        reader="archive",
        storage_path="",
        variable=DatasetVariable(short_name="sm"),
        reader_options={},
    )
    assert provenance.archive_provenance(dataset) is None


def test_a_slice_without_a_manifest_records_the_slice_but_no_hash(tmp_path) -> None:
    """Partial evidence is recorded as partial.

    A slice with no manifest is anomalous. The reader tolerates it; the
    provenance record must not, because a hash we cannot compute is a
    claim we cannot back. `archive_slice` still names what was read.
    """
    slice_path = _build_slice(tmp_path)
    (slice_path / ".q4r" / "manifest.json").unlink()
    out = tmp_path / "o.zarr"
    record = _write_and_read(out, _archive_convert_config(out, slice_path))

    assert record["archive_slice"] == slice_path.resolve().as_posix()
    assert "archive_manifest_sha256" not in record
    assert "archive_format_version" not in record


def test_an_unreadable_manifest_does_not_abort_the_write(tmp_path) -> None:
    """An unreadable manifest degrades provenance, not fidelity.

    The values were read successfully; refusing to write the sidecar
    would discard a good conversion over a metadata problem. The
    returned record is partial and says so by omission.
    """
    slice_path = _build_slice(tmp_path)
    (slice_path / ".q4r" / "manifest.json").write_text("{ not json", encoding="utf-8")
    out = tmp_path / "o.zarr"
    record = _write_and_read(out, _archive_convert_config(out, slice_path))
    assert record["archive_slice"] == slice_path.resolve().as_posix()
    assert "archive_manifest_sha256" not in record


def test_the_existing_record_is_untouched_by_the_archive_keys(tmp_path) -> None:
    """Adding provenance must not disturb the provenance that was there."""
    slice_path = _build_slice(tmp_path)
    out = tmp_path / "o.zarr"
    record = _write_and_read(out, _archive_convert_config(out, slice_path))

    for key in (
        "version",
        "short_name",
        "reader",
        "source_path",
        "time_range",
        "n_pixels",
        "hash_scope",
        "unreadable_files",
        "converted_at",
    ):
        assert key in record, f"the archive change dropped {key}"
    assert record["reader"] == "archive"


def test_the_reader_and_the_record_agree_on_the_slice(tmp_path) -> None:
    """The recorded path is the one the reader actually opened.

    These are two separate code paths — `ArchiveReader` resolves it at
    construction, `archive_provenance` at write time — and a
    disagreement would make the record point at a slice that was never
    read.
    """
    from next_qa4raster_convert.readers.archive_reader import ArchiveReader

    slice_path = _build_slice(tmp_path)
    out = tmp_path / "o.zarr"
    cfg = _archive_convert_config(out, slice_path)
    record = _write_and_read(out, cfg)

    # Readers receive a `Dataset`, not the raw config: `converter`
    # wraps `config.dataset.variable` in a `DatasetVariable` before
    # building any reader, exactly as it does for the other four.
    reader = ArchiveReader(
        Dataset(
            short_name=cfg.dataset.short_name,
            reader=cfg.dataset.reader,
            storage_path=cfg.dataset.storage_path,
            variable=DatasetVariable(short_name=cfg.dataset.variable),
            reader_options=dict(cfg.dataset.reader_options),
        )
    )

    assert record["archive_slice"] == reader.archive_path.resolve().as_posix()
    assert record["archive_format_version"] == reader.archive_format_version
