"""``.q4r/ismn_stations.json`` sidecar tests (Task 39).

The sidecar is ISMN-only per ``SPEC-convert.md`` §
".q4r/ismn_stations.json (NEW, per ADR-0031 #8, only for ISMN)":
each station × network × depth combination is its own N entry and
the sidecar's ``rows`` table maps N index → ``(land_pixel_id,
network, depth_m, station_id, lat, lon, original_timestamp_index)``,
parallel to the ``lat`` / ``lon`` / ``gpi`` arrays in the zarr root.

This module pins the on-disk shape at the writer boundary (same
layer as ``test_land_mask_sidecar.py`` does for ``land_mask.json``).
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.writer import (
    ISMN_STATIONS_COLUMNS,
    ISMN_STATIONS_FILENAME,
    write_sparse_dataset_zarr,
)

from .conftest import make_synthetic_config

# ---------------------------------------------------------------------------
# Fixture builders (same STM shape as test_ismn_stm.py)
# ---------------------------------------------------------------------------


def _write_stm(
    path,
    network: str,
    station: str,
    lat: float,
    lon: float,
    rows: list[tuple[str, str, float, str]],
    instrument: str = "ThetaProbe ML2X",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{network:<14s}{network:<14s}{station:<18s}"
        f"{lat:9.5f} {lon:9.5f}                 300.0 0.0000 0.0500 {instrument}\n"
    )
    body = "\n".join(f"{d} {t} {v} {f}" for d, t, v, f in rows)
    path.write_text(header + body + "\n", encoding="utf-8")


def _stm_filename(network: str, station: str, start: str, end: str) -> str:
    return f"{network}_{network}_{station}_sm_0.0000_0.0500_ThetaProbe-ML2X_{start}_{end}.stm"


def _stm_filename_with_instrument(
    network: str, station: str, instrument: str, start: str, end: str
) -> str:
    """A per-instrument variant: same band, same variable, same station."""
    return f"{network}_{network}_{station}_sm_0.0000_0.0500_{instrument}_{start}_{end}.stm"


def _build_ismn_tree(root, stations: list[tuple[str, float, float]]) -> int:
    for name, lat, lon in stations:
        fname = _stm_filename("COSMOS", name, "20100101", "20100723")
        _write_stm(
            root / "COSMOS" / name / fname,
            network="COSMOS",
            station=name,
            lat=lat,
            lon=lon,
            rows=[
                ("2010/07/22", "05:00", 0.171, "G"),
                ("2010/07/22", "06:00", 0.169, "G"),
            ],
        )
    return len(stations)


def _make_ismn_config(output, ismn_root):
    from next_qa4raster_convert.config import parse_config

    # The config-level ``bbox`` (required by the schema) is what
    # ``select_gpis`` filters on — it covers both fixture stations.
    # The reader's own ``reader_options.bbox`` stays unset so only
    # the config bbox filters (matches the e2e gate's config shape).
    return parse_config(
        {
            "dataset": {
                "short_name": "ISMN_test",
                "reader": "ismn_stm",
                "storage_path": str(ismn_root),
                "variable": {"short_name": "soil_moisture"},
                "bbox": [36.0, -98.0, 37.0, -96.0],
            },
            "time_range": ["2010-07-01", "2010-08-01"],
            "chunk_hint_pixels": 64,
            "idempotency": "off",
            "output": str(output),
        }
    )


# ---------------------------------------------------------------------------
# ``land_snap: "skip"`` at the converter boundary (rev L + rev N, Task 95)
#
# The reader-level skip tests in test_ismn_stm.py stop at ``ReadResult``.
# These go through ``convert()`` and the writer, because the rev L bug was
# only ever visible here: the reader returned a correctly *shortened* N
# while ``converter._meta_tensor`` silently substituted the unfiltered
# input grid, and the mismatch only surfaced at the writer's length
# check.
# ---------------------------------------------------------------------------

# Open Pacific and inland Oklahoma. The ocean station is unplaceable on
# the M09 land set at the 25 km default; the land one is not.
_PACIFIC = (36.60540, -160.0)
_OKLAHOMA = (36.60540, -97.48780)


def _make_skip_config(output, ismn_root, **reader_options):
    from next_qa4raster_convert.config import parse_config

    return parse_config(
        {
            "dataset": {
                "short_name": "ISMN_test",
                "reader": "ismn_stm",
                "storage_path": str(ismn_root),
                "variable": {"short_name": "soil_moisture"},
                "bbox": [0.0, -180.0, 90.0, 90.0],
                "reader_options": reader_options,
            },
            "time_range": ["2010-07-01", "2010-08-01"],
            "chunk_hint_pixels": 64,
            "idempotency": "off",
            "output": str(output),
        }
    )


def test_land_snap_skip_converts_end_to_end(tmp_path):
    """A skipped sensor shrinks N, and the convert still writes a store.

    Regression for rev N. Pre-rev-N this raised
    ``land_pixel_ids length must match the N axis
    (land_pixel_ids_len=2, n_p=1)``: the reader correctly dropped the
    ocean station, but ``_meta_tensor`` threw its filtered ``gpi``/``lon``/
    ``lat``/``land_pixel_ids`` away and substituted the 2-pixel input
    grid.
    """
    root = tmp_path / "ismn"
    _build_ismn_tree(root, [("Okla", _OKLAHOMA[0], _OKLAHOMA[1])])
    _build_ismn_tree(root, [("Pac", _PACIFIC[0], _PACIFIC[1])])
    out = tmp_path / "out.zarr"

    convert(_make_skip_config(out, root, land_snap="skip"))

    payload = json.loads((out / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    # The unplaceable sensor is gone from the sidecar *and* from the arrays.
    assert len(payload["rows"]) == 1
    assert payload["rows"][0][ISMN_STATIONS_COLUMNS.index("station_id")] == "Okla"

    import zarr

    g = zarr.open_group(out, mode="r")
    assert g["soil_moisture"].shape[1] == 1
    assert g["gpi"].shape[0] == 1
    assert g["lat"].shape[0] == 1
    assert g["lon"].shape[0] == 1
    assert g["land_pixel_id"].shape[0] == 1


def test_land_snap_skip_keeps_meta_parallel_to_the_shrunk_axis(tmp_path):
    """Every stored array is parallel to the *filtered* N, not the input
    grid -- so the surviving sensor's own coordinates are what is stored.
    """
    root = tmp_path / "ismn"
    _build_ismn_tree(root, [("Okla", _OKLAHOMA[0], _OKLAHOMA[1])])
    _build_ismn_tree(root, [("Pac", _PACIFIC[0], _PACIFIC[1])])
    out = tmp_path / "out.zarr"

    convert(_make_skip_config(out, root, land_snap="skip"))

    import zarr

    g = zarr.open_group(out, mode="r")
    # Oklahoma's longitude, not the Pacific's: proves the unfiltered grid
    # was not silently substituted for the reader's meta.
    assert float(g["lon"][0]) == pytest.approx(_OKLAHOMA[1], abs=1e-3)
    assert float(g["lat"][0]) == pytest.approx(_OKLAHOMA[0], abs=1e-3)


def test_reader_meta_must_be_parallel_to_its_own_output():
    """A reader returning meta of the wrong length now fails loudly.

    This is the rev N contract: silence here is how a store ends up
    claiming one set of pixel ids over another's data.
    """
    from next_qa4raster_convert.converter import _meta_tensor

    meta = {"gpi": np.arange(3, dtype=np.int64)}
    with pytest.raises(ConvertError, match="parallel to its own output"):
        _meta_tensor(meta, "gpi", np.arange(5, dtype=np.int64), expected_size=5)

    # The fallback path is validated too: a reader that supplies no meta
    # and changes N is caught here rather than at the writer.
    with pytest.raises(ConvertError, match="from the input grid"):
        _meta_tensor({}, "gpi", np.arange(5, dtype=np.int64), expected_size=3)

    # And the normal case still resolves meta over the fallback.
    got = _meta_tensor(meta, "gpi", np.arange(5, dtype=np.int64), expected_size=3)
    assert got.tolist() == [0, 1, 2]


def test_land_snap_skip_sidecar_rows_match_the_stored_n(tmp_path):
    """Sidecar rows, gpi, lat and lon all describe the same N."""
    root = tmp_path / "ismn"
    _build_ismn_tree(root, [("Okla", _OKLAHOMA[0], _OKLAHOMA[1])])
    _build_ismn_tree(root, [("Pac", _PACIFIC[0], _PACIFIC[1])])
    out = tmp_path / "out.zarr"

    convert(_make_skip_config(out, root, land_snap="skip"))

    payload = json.loads((out / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    assert len(payload["rows"]) == payload["n_stations"] == 1


# ---------------------------------------------------------------------------
# Convert-level sidecar tests
# ---------------------------------------------------------------------------


def test_convert_ismn_writes_ismn_stations_sidecar(tmp_path):
    """``convert()`` on an ISMN config writes ``.q4r/ismn_stations.json``.

    SPEC-convert.md § ".q4r/ismn_stations.json (NEW, per ADR-0031 #8,
    only for ISMN)": the sidecar records ``version``, ``n_stations``,
    the declared ``columns``, and one ``rows`` entry per station.
    """
    stations = [("ARM-1", 36.60540, -97.48780), ("ARM-2", 36.10000, -97.00000)]
    ismn_root = tmp_path / "ismn_export"
    _build_ismn_tree(ismn_root, stations)

    out = tmp_path / "ismn_sidecar.zarr"
    convert(_make_ismn_config(out, ismn_root))

    sidecar_path = out / ".q4r" / ISMN_STATIONS_FILENAME
    assert sidecar_path.exists(), (
        f"ISMN convert did not write the sidecar at {sidecar_path} — "
        "SPEC-convert.md § '.q4r/ismn_stations.json (NEW, per ADR-0031 #8)' "
        "requires it for ISMN per-dataset outputs."
    )

    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["columns"] == ISMN_STATIONS_COLUMNS
    assert payload["n_stations"] == len(payload["rows"]) == 2


def test_sidecar_rows_parallel_to_zarr_arrays(tmp_path):
    """``rows`` is parallel to the zarr root's ``land_pixel_id``/``lat``/``lon``.

    Row K corresponds to ``land_pixel_id[K]``, ``lat[K]``, ``lon[K]``,
    ``gpi[K]``, and the N-th axis column of ``soil_moisture`` per
    ``SPEC-convert.md`` § ".q4r/ismn_stations.json".
    """
    import zarr

    stations = [("ARM-1", 36.60540, -97.48780), ("ARM-2", 36.10000, -97.00000)]
    ismn_root = tmp_path / "ismn_export"
    _build_ismn_tree(ismn_root, stations)

    out = tmp_path / "ismn_parallel.zarr"
    convert(_make_ismn_config(out, ismn_root))

    root = zarr.open_group(out, mode="r")
    lat = np.asarray(root["lat"][:], dtype=np.float64)
    lon = np.asarray(root["lon"][:], dtype=np.float64)
    land_pixel_id = np.asarray(root["land_pixel_id"][:], dtype=np.int64)

    payload = json.loads((out / ".q4r" / ISMN_STATIONS_FILENAME).read_text(encoding="utf-8"))
    rows = payload["rows"]
    assert len(rows) == lat.shape[0] == lon.shape[0] == land_pixel_id.shape[0]
    for k, row in enumerate(rows):
        assert row[0] == land_pixel_id[k], (
            f"row {k} land_pixel_id {row[0]} != zarr root land_pixel_id[{k}] "
            f"{land_pixel_id[k]} — the parallel-array contract per "
            "SPEC-convert.md § '.q4r/ismn_stations.json' is broken"
        )
        assert row[6] == pytest.approx(lat[k])
        assert row[7] == pytest.approx(lon[k])


def test_original_timestamp_index_points_into_time(tmp_path):
    """``original_timestamp_index`` is a valid index into the ``time`` array.

    Per the spec: it points into the ``time`` array for each
    station's first observation; subsequent observations follow the
    time axis.
    """
    stations = [("ARM-1", 36.60540, -97.48780)]
    ismn_root = tmp_path / "ismn_export"
    _build_ismn_tree(ismn_root, stations)

    out = tmp_path / "ismn_tsidx.zarr"
    convert(_make_ismn_config(out, ismn_root))

    payload = json.loads((out / ".q4r" / ISMN_STATIONS_FILENAME).read_text(encoding="utf-8"))
    n_t = len(payload.get("rows", []))  # placeholder; real T from zarr below
    payload_rows = payload["rows"]
    assert all(len(r) == len(ISMN_STATIONS_COLUMNS) for r in payload_rows)

    import zarr

    root = zarr.open_group(out, mode="r")
    time = np.asarray(root["time"][:], dtype=np.int64)
    n_t = time.shape[0]
    assert n_t >= 1
    for row in payload_rows:
        idx = row[8]
        assert isinstance(idx, int)
        assert 0 <= idx < n_t, (
            f"original_timestamp_index {idx} out of range [0, {n_t}) — "
            "it must point into the time array per SPEC-convert.md § "
            "'.q4r/ismn_stations.json'"
        )


def test_two_same_band_sensors_of_one_station_produce_two_rows(tmp_path):
    """Two same-band sensors of one station become two distinguishable rows.

    This is the regression the sensor-level layout (rev I #12 /
    ADR-0044) exists to prevent. The N axis has always been per-``grid``
    entry, so two ``.stm`` files for the same station differing only in
    instrument produce two distinct rows and frequently share a
    ``land_pixel_id``; ``align`` handles the duplicate land-pixel id by
    design (``SPEC-align.md`` rev C).
    """
    ismn_root = tmp_path / "ismn_export"
    # Same station, same depth band, same variable — two different
    # instruments. The parser overrides the filename's value with the
    # header's (``parser_ismn.py``), so the STM header must carry the
    # instrument too.
    for instrument in ("ThetaProbe ML2X", "TDR-310H"):
        fname = _stm_filename_with_instrument(
            "COSMOS", "ARM-1", instrument.replace(" ", "-"), "20100101", "20100723"
        )
        _write_stm(
            ismn_root / "COSMOS" / "ARM-1" / fname,
            network="COSMOS",
            station="ARM-1",
            lat=36.60540,
            lon=-97.48780,
            rows=[("2010/07/22", "05:00", 0.171, "G")],
            instrument=instrument,
        )

    out = tmp_path / "ismn_two_sensors.zarr"
    convert(_make_ismn_config(out, ismn_root))

    payload = json.loads((out / ".q4r" / ISMN_STATIONS_FILENAME).read_text(encoding="utf-8"))
    rows = payload["rows"]
    # Two ``.stm`` files → two rows (N = 2).
    assert payload["n_stations"] == len(rows) == 2
    # The rows agree on network / station_id / depth / lat / lon …
    for k in (1, 5, 2, 3, 6, 7):
        assert rows[0][k] == rows[1][k], (
            f"rows differ at column {k}: {rows[0][k]!r} vs {rows[1][k]!r}; "
            "two same-band sensors of one station should share every field "
            "except sensor_type"
        )
    # …and the only difference is the sensor_type.
    assert rows[0][4] != rows[1][4], (
        f"two same-band sensors of one station produced the same sensor_type "
        f"({rows[0][4]!r}); the sensor-level layout cannot tell them apart"
    )
    assert {rows[0][4], rows[1][4]} == {"ThetaProbe ML2X", "TDR-310H"}
    # Both rows still carry a valid ``original_timestamp_index`` (the
    # readers are in-window for both, so first_seen is set).
    assert all(rows[k][8] >= 0 for k in (0, 1))


def test_sidecar_not_written_for_non_ismn(tmp_path):
    """The sidecar is ISMN-only: a non-ISMN convert writes no ``ismn_stations.json``.

    SPEC-convert.md § ".q4r/ismn_stations.json (NEW, per ADR-0031 #8,
    only for ISMN)" — the ``only for ISMN`` qualifier is pinned so
    the SMAP / NSMC / FY-3 outputs stay sidecar-minimal.
    """
    out = tmp_path / "syn_no_ismn.zarr"
    convert(make_synthetic_config(out))
    assert not (out / ".q4r" / ISMN_STATIONS_FILENAME).exists()


# ---------------------------------------------------------------------------
# Writer-level sidecar tests
# ---------------------------------------------------------------------------


def _write_sparse(out, *, n=3, ismn_stations=None):
    return write_sparse_dataset_zarr(
        output_dir=out,
        time_ns=np.arange(4, dtype=np.int64),
        lat=np.zeros(n, dtype=np.float64),
        lon=np.zeros(n, dtype=np.float64),
        gpi=np.arange(n, dtype=np.int64),
        land_pixel_ids=np.arange(n, dtype=np.int64),
        values={"soil_moisture": np.zeros((4, n), dtype=np.float64)},
        ismn_stations=ismn_stations,
    )


def test_writer_ismn_stations_param_writes_sidecar(tmp_path):
    """``write_sparse_dataset_zarr(ismn_stations=...)`` writes the sidecar.

    Row layout (rev I #12 / ADR-0044):
    ``[land_pixel_id, network, depth_from, depth_to, sensor_type,
    station_id, lat, lon, original_timestamp_index]``.
    """
    out = tmp_path / "writer_sidecar.zarr"
    rows = [
        [10, "COSMOS", 0.0, 0.05, "ThetaProbe-ML2X", "COSMOS-001", -33.61, 150.74, 0],
        [11, "SCAN", 0.0, 0.10, "TDR-310H", "SCAN-002", -33.62, 150.75, 1],
    ]
    _write_sparse(out, n=2, ismn_stations=rows)
    payload = json.loads((out / ".q4r" / ISMN_STATIONS_FILENAME).read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["columns"] == ISMN_STATIONS_COLUMNS
    assert payload["n_stations"] == 2
    assert payload["rows"] == rows


def test_writer_rejects_rows_not_parallel_to_n(tmp_path):
    """Rows whose length differs from the N axis raise ``ConvertError``.

    The parallel-array contract (``SPEC-convert.md`` §
    ".q4r/ismn_stations.json": rows parallel to ``lat``/``lon``) is
    enforced at the writer boundary.
    """
    out = tmp_path / "writer_mismatch.zarr"
    rows = [
        [10, "COSMOS", 0.0, 0.05, "ThetaProbe-ML2X", "COSMOS-001", -33.61, 150.74, 0]
    ]  # 1 row, N=3
    with pytest.raises(ConvertError):
        _write_sparse(out, n=3, ismn_stations=rows)


def test_writer_coerces_numpy_scalars(tmp_path):
    """Rows carrying numpy scalars serialise cleanly (no ``TypeError``)."""
    out = tmp_path / "writer_numpy.zarr"
    rows = [
        [
            np.int64(10),
            "COSMOS",
            np.float64(0.0),
            np.float64(0.05),
            "ThetaProbe-ML2X",
            "COSMOS-001",
            np.float64(-33.61),
            np.float64(150.74),
            np.int64(0),
        ],
    ]
    _write_sparse(out, n=1, ismn_stations=rows)
    payload = json.loads((out / ".q4r" / ISMN_STATIONS_FILENAME).read_text(encoding="utf-8"))
    assert payload["rows"] == [
        [10, "COSMOS", 0.0, 0.05, "ThetaProbe-ML2X", "COSMOS-001", -33.61, 150.74, 0]
    ]
