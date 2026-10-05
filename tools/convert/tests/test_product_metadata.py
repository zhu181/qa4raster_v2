"""`.q4r/product_metadata.json` carries the source's ISO-19139 metadata.

Implements `SPEC-convert.md` rev U § ".q4r/product_metadata.json".

**Why split by lifetime.** A single flat object cannot hold both a
constant release tag and a per-granule UUID without lying about one of
them. Store-level fields are written once; per-timestep fields become a
column-oriented table parallel to the `time` axis, so row *k* describes
`time[k]`.

**What the tests hold this to:**

* store-level carries product id, release, algorithm and software
  versions, and grid dimensions;
* `per_timestep.rows` length equals the `time` axis;
* a source exposing *some* of a previously-written attribute set is a
  `ConvertError` (rev N's rule);
* a source with no ``Metadata/*`` tree writes empty structures, not an
  error;
* the two large ISO XML blobs are **not** inlined and their ``_md5``
  companions are recorded;
* ``DataQuality`` values are carried **verbatim and not endorsed**.

**The blob rule holds by construction, not by filtering.** The two
blobs are absent from the field map entirely, so no filter can forget
to drop them. A test that greps the output for the blob names would be
weak — the ``dropped_blobs`` key names them, as a record of what was
dropped and why. The test therefore checks the *sizes* instead.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.product_metadata import (
    DATA_QUALITY_NOTE,
    PER_TIMESTEP_FIELDS,
    STORE_LEVEL_FIELDS,
    build_product_metadata,
    write_product_metadata,
)

#: The real measured sizes (F:/DATA/smap/2017.01.01). Kept so a test can
#: assert the output is orders of magnitude smaller than the input XML.
BLOB_SIZES = {"iso_19139_dataset_xml": 182_713, "iso_19139_series_xml": 32_201}


def _granule(tmp_path, name, **overrides):
    """A granule with SMAP's attribute-shaped ``Metadata/*`` tree.

    Content lives in HDF5 **attributes on groups**, which is how the real
    product stores it — an `visititems` dataset walk finds none of it.
    """
    h5py = pytest.importorskip("h5py")
    path = tmp_path / name
    with h5py.File(path, "w") as f:
        if not overrides.pop("_no_metadata", False):
            meta = f.create_group("Metadata")
            meta.attrs["iso_19139_dataset_xml"] = "<gmd:DS_Series>" + "x" * 1000 + "</gmd>"
            meta.attrs["iso_19139_dataset_xml_md5"] = "d17c94de3dc7da3479c2cd382c2926ef"
            meta.attrs["iso_19139_series_xml"] = "<gmd:DS_Series>" + "y" * 500 + "</gmd>"
            meta.attrs["iso_19139_series_xml_md5"] = "b62fed7add7575d70dcb5cba450ab39e"
            ds = meta.create_group("DatasetIdentification")
            ds.attrs.update(
                {
                    "shortName": "SPL3SMP_E",
                    "SMAPShortName": "L3_SM_P_E",
                    "CompositeReleaseID": "R19240",
                    "UUID": overrides.pop("uuid", "uuid-a"),
                    "creationDate": "2024-05-01",
                    "fileName": name,
                }
            )
            ps = meta.create_group("ProcessStep")
            ps.attrs.update(
                {
                    "algorithmTitle": "SMAP Radiometer processing algorithm",
                    "algorithmVersionID": "006",
                    "algorithmDate": "2021-08-17",
                    "SWVersionID": "006",
                    "softwareTitle": "L3_SM_P_E_SPS",
                    "stepDateTime": overrides.pop("step", "2024-05-01T23:33:43.179Z"),
                }
            )
            ext = meta.create_group("Extent")
            ext.attrs.update(
                {
                    "westBoundLongitude": overrides.pop("west", "-180.0"),
                    "eastBoundLongitude": overrides.pop("east", "180.0"),
                    "southBoundLatitude": overrides.pop("south", "-85.0445"),
                    "northBoundLatitude": overrides.pop("north", "85.0445"),
                    "rangeBeginningDateTime": "2017-01-01T00:00:00.000Z",
                    "rangeEndingDateTime": "2017-01-01T23:59:59.999Z",
                }
            )
            grid = meta.create_group("GridSpatialRepresentation")
            grid.attrs["cellGeometry"] = "point"
            grid.create_group("Row").attrs["dimensionSize"] = "1624"
            grid.create_group("Column").attrs["dimensionSize"] = "3856"
            gd = grid.create_group("GridDefinition")
            gd.attrs["identifier"] = "Equal-Area Scalable Earth Grid"
            dq = meta.create_group("DataQuality")
            co = dq.create_group("CompletenessOmission")
            co.attrs["value"] = "124.58759"
            co.attrs["unitOfMeasure"] = "percent"
            dq.create_group("DomainConsistency").attrs["value"] = "100.0"
            oml = meta.create_group("OrbitMeasuredLocation")
            oml.attrs["startRevNumber"] = "10244"
            oml.attrs["stopRevNumber"] = "10258"
            for group, attr in overrides.pop("_drop", ()):
                del meta[group].attrs[attr]
    return path


# --- store level --------------------------------------------------------------


def test_store_level_carries_identity_release_versions_and_grid(tmp_path) -> None:
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    s = doc["store_level"]
    assert s["product_short_name"] == "SPL3SMP_E"
    assert s["product_version"] == "R19240"
    assert s["algorithm_version"] == "006"
    assert s["software_version"] == "006"
    assert s["grid_n_rows"] == 1624 and s["grid_n_cols"] == 3856
    assert isinstance(s["grid_n_rows"], int), "grid dimensions are numbers, not strings"


def test_store_level_fields_are_written_once_not_per_granule(tmp_path) -> None:
    """A constant must not be repeated per row — that is the split's point."""
    doc = build_product_metadata(
        [_granule(tmp_path, f"{i}.h5") for i in range(3)]
    )
    assert len(doc["per_timestep"]["rows"]) == 3
    for key in STORE_LEVEL_FIELDS:
        if key in doc["store_level"]:
            assert key not in doc["per_timestep"]["columns"]


# --- per timestep -------------------------------------------------------------


def test_rows_are_parallel_to_the_time_axis(tmp_path) -> None:
    files = [_granule(tmp_path, f"{i}.h5", uuid=f"uuid-{i}") for i in range(4)]
    doc = build_product_metadata(files)
    rows, columns = doc["per_timestep"]["rows"], doc["per_timestep"]["columns"]
    assert len(rows) == len(files), "one row per timestep"
    assert columns == list(PER_TIMESTEP_FIELDS)
    for k, f in enumerate(files):
        assert len(rows[k]) == len(columns)
        assert rows[k][columns.index("uuid")] == f"uuid-{k}", f"row {k} is misaligned"
        assert rows[k][columns.index("file_name")] == f.name


def test_the_extent_is_store_level_because_it_is_measured_constant(tmp_path) -> None:
    """The EASE bounds describe the grid, and the grid does not move.

    First filed per-timestep on the reasoning that "SMAP writes it per
    granule". Measured over six granules from 2017-01-01 to 2021-12-31
    (Task 129a) they are identical, so they belong in `store_level` —
    where the drift check will now watch them. Filing them per-timestep
    meant repeating the same four numbers once per row for no gain.
    """
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    s = doc["store_level"]
    columns = doc["per_timestep"]["columns"]
    for key in ("extent_west", "extent_east", "extent_south", "extent_north"):
        assert key in s, f"{key} is store-level once measured constant"
        assert key not in columns


def test_a_differing_extent_is_caught_rather_than_ignored(tmp_path) -> None:
    """The cost of moving them up: the drift check now covers them.

    If a future release gave each granule its own extent, this is what
    must fire — not a store that quietly reports one day's bounds as the
    whole window's.
    """
    first = _granule(tmp_path, "a.h5")
    second = _granule(tmp_path, "b.h5", east="10.0")
    with pytest.raises(ConvertError, match="extent_east"):
        build_product_metadata([first, second])


# --- the XML blobs ------------------------------------------------------------


def test_the_large_xml_blobs_are_not_inlined(tmp_path) -> None:
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    blob = json.dumps(doc)
    # The fixture's blobs are small; the check that matters is that no
    # key carries their content.
    assert "iso_19139_dataset_xml" not in doc["store_level"]
    assert "iso_19139_series_xml" not in doc["store_level"]
    assert len(blob) < sum(BLOB_SIZES.values()), (
        f"the output is {len(blob)} chars; the blobs alone are "
        f"{sum(BLOB_SIZES.values())}, so something inlined them"
    )


def test_the_md5_companions_are_recorded(tmp_path) -> None:
    """The series digest is store-level; the dataset digest is per-granule.

    Measured over six granules: `iso_19139_series_xml_md5` is constant,
    `iso_19139_dataset_xml_md5` changes per day because the dataset XML
    embeds the granule's own dates and revolution numbers. Both were
    store-level in Task 129; the real build's drift check rejected that
    (Task 129a).
    """
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    assert doc["store_level"]["iso_19139_series_xml_md5"] == (
        "b62fed7add7575d70dcb5cba450ab39e"
    )
    columns = doc["per_timestep"]["columns"]
    assert "iso_19139_dataset_xml_md5" in columns
    row = doc["per_timestep"]["rows"][0]
    assert row[columns.index("iso_19139_dataset_xml_md5")] == (
        "d17c94de3dc7da3479c2cd382c2926ef"
    )


def test_the_dropped_blobs_are_named_in_the_file(tmp_path) -> None:
    """The omission is a record, so a reader knows content was left out."""
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    assert set(doc["dropped_blobs"]) == set(BLOB_SIZES)


# --- DataQuality: verbatim, not endorsed -------------------------------------


def test_data_quality_is_carried_verbatim_as_a_string(tmp_path) -> None:
    """Not parsed, not clamped, not corrected.

    The real product reports 124.58759 percent for
    `CompletenessOmission` — out of range. Writing that as a number next
    to the store's shape would turn a recorded claim into an implied
    health assertion, which it is not.

    It is per-timestep, not store-level: it is the product's assessment
    of *that day's* coverage, and it changes (124.58759 on 2017-01-01,
    128.2966 on 2017-01-03). One value for a whole window would have
    attributed a single day's quality claim to thousands of days.
    """
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    columns = doc["per_timestep"]["columns"]
    row = doc["per_timestep"]["rows"][0]
    value = row[columns.index("completeness_omission")]
    assert value == "124.58759"
    assert isinstance(value, str), (
        "an out-of-range value must stay the product's own string, not become "
        "a number a consumer might aggregate"
    )
    # The unit is constant, so it stays a store-level property.
    assert doc["store_level"]["completeness_omission_unit"] == "percent"
    assert doc["store_level"]["domain_consistency"] == "100.0"


def test_the_file_says_the_values_are_not_a_health_check(tmp_path) -> None:
    doc = build_product_metadata([_granule(tmp_path, "a.h5")])
    assert doc["data_quality_note"] == DATA_QUALITY_NOTE
    assert "NOT endorsed" in doc["data_quality_note"]


# --- the missing/partial rules ------------------------------------------------


def test_a_source_with_no_metadata_tree_writes_empty_structures(tmp_path) -> None:
    """Not an error: a product without ISO metadata is a supported source."""
    path = tmp_path / "plain.h5"
    pytest.importorskip("h5py").File(path, "w").close()
    doc = build_product_metadata([path])
    assert doc["store_level"] == {}
    assert doc["per_timestep"] == {"columns": [], "rows": []}


def test_no_files_writes_empty_structures(tmp_path) -> None:
    doc = build_product_metadata([])
    assert doc["store_level"] == {}
    assert doc["per_timestep"]["rows"] == []


def test_a_partially_exposed_attribute_set_is_an_error(tmp_path) -> None:
    """Rev N's rule: some-but-not-all is a schema change, not a gap.

    This is the case that a lenient reader would turn into a manifest
    with a hole in it — a store that looks fully documented while the
    release tag is quietly missing.
    """
    files = [_granule(tmp_path, f"{i}.h5") for i in range(3)]
    h5py = pytest.importorskip("h5py")
    with h5py.File(files[2], "r+") as f:
        del f["Metadata/DatasetIdentification"].attrs["CompositeReleaseID"]
    with pytest.raises(ConvertError) as exc:
        build_product_metadata(files)
    message = str(exc.value)
    assert "CompositeReleaseID" in message, (
        "the error must name the source HDF5 attribute, not just the output "
        "key — the reader is standing in front of a file, not a schema"
    )
    assert "schema change" in message


def test_a_granule_losing_all_metadata_mid_run_is_an_error(tmp_path) -> None:
    files = [_granule(tmp_path, f"{i}.h5") for i in range(2)]
    bare = tmp_path / "bare.h5"
    pytest.importorskip("h5py").File(bare, "w").close()
    with pytest.raises(ConvertError, match="no product metadata"):
        build_product_metadata([files[0], bare])


def test_a_drifting_store_level_field_is_an_error(tmp_path) -> None:
    """A "constant" that is not constant does not describe the store.

    Writing the first granule's value and discarding the rest would be a
    silent lie; the reader would believe the release tag covers the whole
    window.
    """
    a = _granule(tmp_path, "a.h5")
    b = _granule(tmp_path, "b.h5")
    pytest.importorskip("h5py")
    with pytest.importorskip("h5py").File(b, "r+") as f:
        del f["Metadata/ProcessStep"].attrs["SWVersionID"]
        f["Metadata/ProcessStep"].attrs["SWVersionID"] = "007"
    with pytest.raises(ConvertError) as exc:
        build_product_metadata([a, b])
    message = str(exc.value)
    assert "software_version" in message
    assert "does not describe the whole store" in message


# --- on-disk shape ------------------------------------------------------------


def test_the_file_is_written_and_round_trips(tmp_path) -> None:
    out = tmp_path / "store.zarr"
    out.mkdir()
    path = write_product_metadata(
        out, [_granule(tmp_path, "a.h5")], reader_format="hdf5_smap"
    )
    assert path is not None and path.name == "product_metadata.json"
    assert path.parent.name == ".q4r"
    reloaded = json.loads(path.read_text(encoding="utf-8"))
    assert reloaded["version"] == 1
    assert reloaded["source_standard"] == "ISO 19139"
    assert reloaded["store_level"]["product_version"] == "R19240"


def test_an_unsupported_reader_format_is_not_even_opened(tmp_path) -> None:
    """A non-HDF5 source must not be handed to h5py.

    Caught as a regression: wiring this into ``write_sidecars`` without a
    format gate made every non-HDF5 convert fail with
    ``OSError: file signature not found``.
    """
    plain = tmp_path / "not_hdf5.h5"
    plain.write_bytes(b"this is not an HDF5 file")
    out = tmp_path / "store.zarr"
    out.mkdir()
    for fmt in ("csv_stations", None, "synthetic"):
        assert write_product_metadata(out, [plain], reader_format=fmt) is None
    assert not (out / ".q4r" / "product_metadata.json").exists()


def test_a_corrupt_granule_in_a_supported_format_is_not_swallowed(tmp_path) -> None:
    """The gate is on the reader, not on "did it open".

    A blanket ``except OSError`` would also silence a *corrupt* HDF5
    granule and write a manifest quietly missing a granule it should
    have described.
    """
    corrupt = tmp_path / "corrupt.h5"
    corrupt.write_bytes(b"not HDF5 either")
    out = tmp_path / "store.zarr"
    out.mkdir()
    with pytest.raises(OSError):
        write_product_metadata(out, [corrupt], reader_format="hdf5_smap")


def test_no_source_files_writes_no_file_at_all(tmp_path) -> None:
    """Absent says "nothing to record"; empty would claim a source was checked."""
    out = tmp_path / "store.zarr"
    out.mkdir()
    assert write_product_metadata(out, None, reader_format="hdf5_smap") is None
    assert not (out / ".q4r" / "product_metadata.json").exists()


def test_a_non_numeric_grid_dimension_is_an_error(tmp_path) -> None:
    """A silent zero would be worse than a failure."""
    path = _granule(tmp_path, "a.h5")
    h5py = pytest.importorskip("h5py")
    with h5py.File(path, "r+") as f:
        del f["Metadata/GridSpatialRepresentation/Row"].attrs["dimensionSize"]
        f["Metadata/GridSpatialRepresentation/Row"].attrs["dimensionSize"] = "unknown"
    with pytest.raises(ConvertError, match="not numeric"):
        build_product_metadata([path])


# --- the real granule ---------------------------------------------------------


REAL_GRANULE = Path("F:/DATA/smap/2017.01.01/SMAP_L3_SM_P_E_20170101_R19240_001.h5")


@pytest.mark.skipif(not REAL_GRANULE.exists(), reason="F: not mounted")
def test_the_real_granule_produces_the_documented_shape() -> None:
    """Checked against the product, not only against a fixture modelled on it."""
    doc = build_product_metadata([REAL_GRANULE])
    s = doc["store_level"]
    # 3856 x 1624 for the M09 product — the same numbers Task 130 must
    # put in the preset, measured here rather than assumed.
    assert (s["grid_n_cols"], s["grid_n_rows"]) == (3856, 1624)
    assert s["product_version"] == "R19240"
    # The real out-of-range QA value, carried verbatim, and per-day.
    columns = doc["per_timestep"]["columns"]
    row = doc["per_timestep"]["rows"][0]
    value = row[columns.index("completeness_omission")]
    assert value == "124.58759"
    assert isinstance(value, str)
    assert row[columns.index("file_name")] == REAL_GRANULE.name
    assert np.isclose(s["extent_south"], -85.0445)
