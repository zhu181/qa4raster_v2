"""An integer layer survives the regrid at its source width.

**Why this file exists.** The regrid path in `_read_native` allocated
its `(T, N)` matrix unconditionally as float32. Two defects lived in
that one line, and **neither** was reachable from a test suite whose
every layer was a measurement:

1. `row[~in_range] = np.nan` raised `ValueError: cannot convert float
   NaN to integer` on a `uint16` `surface_flag` — found only when a real
   SMAP granule went through.
2. Even once that was fixed, the widening survived: a real QA store held
   `surface_flag_am` as **float32**, so #14's source-width contract could
   not be honoured by a writer that never saw an integer.

So the fixtures here are deliberately integer. `test_pass_arrays.py`
and `test_flag_width.py` do exercise 12-bit flags, but through
`write_dataset_zarr` with arrays handed to it directly — never through
the regrid, which is where the widening happened.

Measured on the real product: `surface_flag_am` is `uint16` and must
stay `uint16`; SMAP's flag fill is 2047, all twelve bits set.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.converter import build_reader

N_ROWS, N_COLS = 4, 5
N_PIXELS = N_ROWS * N_COLS
GROUP = "Soil_Moisture_Retrieval_Data_AM"

#: Exercises all 12 bits, as the real `surface_flag` does.
FLAG_12 = np.array(
    [[0, 1, 0b1111_1111_1111, 0b1010_1010_1010, 0]], dtype=np.uint16
)
#: A genuine index layer: values are positions, not measurements.
EASE_LIKE = np.arange(N_PIXELS, dtype=np.uint16).reshape(N_ROWS, N_COLS)
#: A measurement, which #13 says must arrive as float32.
SOIL = np.full((N_ROWS, N_COLS), 0.25, np.float32)

PATHS = {
    "surface_flag": f"{GROUP}/surface_flag",
    "soil_moisture": f"{GROUP}/soil_moisture",
    "EASE_row_index": f"{GROUP}/EASE_row_index",
}


def _h5(path, group_arrays):
    import h5py

    with h5py.File(path, "w") as f:
        g = f.create_group(GROUP)
        for name, arr in group_arrays.items():
            g.create_dataset(name, data=arr)
    return path


def _config(tmp_path, extras):
    # The `hdf5_smap` branch still requires an explicit `path` even for
    # the primary variable (recorded debt from Task 125), so the primary
    # is always supplied through `extras`.
    ro_extras = {"surface_flag": {"path": PATHS["surface_flag"]}}
    ro_extras.update(extras)
    return parse_config(
        {
            "dataset": {
                "short_name": "WIDTH",
                "reader": "geo_raster_file",
                "storage_path": str(tmp_path),
                "variable": "surface_flag",
                "bbox": [-90.0, -180.0, 90.0, 180.0],
                "reader_options": {
                    "format": "hdf5_smap",
                    "grid": {
                        "n_rows": N_ROWS,
                        "n_cols": N_COLS,
                        "lon_origin": 0.0,
                        "lat_origin": 0.0,
                        "dx": 1.0,
                        "dy": 1.0,
                        "crs": "EPSG:6933",
                    },
                    "path_template": str(tmp_path / "{year}.{month}.{day}.h5"),
                    "filename_glob": "*.h5",
                    "date_regex": r"(20\d{2})\.(\d{2})\.(\d{2})",
                    "date_groups": {"year": 1, "month": 2, "day": 3},
                    "date_format": "%Y.%m.%d",
                    "fill_value": -9999.0,
                    "valid_range": None,
                    "extras": ro_extras,
                },
            },
            "time_range": ["2020-01-01", "2020-01-01"],
            "output": str(tmp_path / "out.zarr"),
        }
    )


def _read(tmp_path, extras=None, *, gpi=None):
    """Read one day of one granule, optionally asking for a gpi past the end."""
    gpis = list(range(N_PIXELS) if gpi is None else gpi)
    reader = build_reader(_config(tmp_path, extras or {}))
    day = datetime(2020, 1, 1)
    return reader.read(gpis, [0.0] * len(gpis), [0.0] * len(gpis), (day, day))


def test_a_12_bit_flag_keeps_uint16_through_the_regrid(tmp_path) -> None:
    """The truncation test, at last reachable through the regrid."""
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12})
    got = _read(tmp_path).data["surface_flag"]
    assert got.dtype == np.uint16, f"widened to {got.dtype}"
    flat = got.reshape(-1)[:N_COLS]
    present = {b for b in range(16) if np.any((flat & np.uint16(1 << b)) != 0)}
    assert all(b in present for b in range(12)), "bits 8-11 were lost"


def test_an_index_layer_keeps_its_width(tmp_path) -> None:
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12, "EASE_row_index": EASE_LIKE})
    got = _read(tmp_path, {"EASE_row_index": {"path": PATHS["EASE_row_index"]}}).data[
        "EASE_row_index"
    ]
    assert got.dtype == np.uint16, f"widened to {got.dtype}"
    np.testing.assert_array_equal(got.reshape(-1)[: EASE_LIKE.size], EASE_LIKE.reshape(-1))


def test_a_measurement_still_arrives_as_float32(tmp_path) -> None:
    """The fix must not disturb the measurement path (#13)."""
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12, "soil_moisture": SOIL})
    got = _read(tmp_path, {"soil_moisture": {"path": PATHS["soil_moisture"]}}).data[
        "soil_moisture"
    ]
    assert got.dtype == np.float32


def test_a_float_layer_is_nan_where_the_gpi_is_out_of_range(tmp_path) -> None:
    """The float branch still marks unreachables, and only those."""
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12, "soil_moisture": SOIL})
    got = (
        _read(tmp_path, {"soil_moisture": {"path": PATHS["soil_moisture"]}}, gpi=[0, 1, 999999])
        .data["soil_moisture"]
        .reshape(-1)
    )
    assert np.isfinite(got[0]) and np.isfinite(got[1])
    assert np.isnan(got[2]), "an out-of-range gpi must be NaN for a measurement"


def test_an_out_of_range_gpi_does_not_crash_an_integer_layer(tmp_path) -> None:
    """The crash this file is named for: `NaN` into an integer row.

    A real granule's land pixels are inside the EASE array, so this was
    never hit in the wild for the QA store — but the regrid computes
    `in_range` for every requested gpi, and a config asking for one past
    the end of the grid would have raised.
    """
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12})
    got = _read(tmp_path, gpi=[0, 1, 999999]).data["surface_flag"].reshape(-1)
    assert got.dtype == np.uint16
    assert int(got[0]) == int(FLAG_12.reshape(-1)[0])


def test_an_absent_variable_falls_back_to_float32_and_stays_empty(tmp_path) -> None:
    """A variable no file yielded must not crash the dtype probe."""
    _h5(tmp_path / "2020.01.01.h5", {"surface_flag": FLAG_12})
    got = _read(tmp_path, {"EASE_row_index": {"path": PATHS["EASE_row_index"]}}).data[
        "EASE_row_index"
    ]
    assert got.dtype == np.float32
    assert np.isnan(got).all()
