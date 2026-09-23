"""Sparse-form SMAP + ISMN end-to-end integration test.

Task 36 (``ref-tests integration test for sparse SMAP + ISMN
end-to-end``) — the first slice of Phase 7 in ``tasks/todo.md``,
which implements
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../../../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
(ADR-0031, ``PROPOSED → ACCEPTED`` when the integration test passes).

This file is **RED-only**: every test in it is expected to fail
against the v1 code. The failures pin down the four new contracts
ADR-0031 adds on top of the v1 ``convert → align → rust-core``
pipeline:

  1. ``convert`` emits the **sparse land-pixel** output form
     (SPEC-convert.md § "Sparse land-pixel layout (rev D)").
  2. ``convert`` writes a ``.q4r/land_mask.json`` sidecar that
     records the sparse→full-grid mapping.
  3. ``convert`` writes a ``.q4r/ismn_stations.json`` sidecar for
     ISMN inputs that lists each station × network × depth N
     entry.
  4. After (1)-(3), ``align.reference_driven``'s grid-equality
     check passes trivially (SPEC-align.md § "Note (rev B, per
     ADR-0031)") because every convert output is already on the
     SMAP 9 km EASE-Grid 2.0 sparse land-pixel grid.

When Tasks 37 (convert SMAP identity regrid + sparse output) and
39 (convert ISMN point-to-grid + flat 2-D) land, every test below
turns GREEN. When they all turn GREEN, the integration gate for
the whole ADR-0031 workstream has been crossed — Tasks 38, 40, 41,
42, 43, 44 land against a passing test rather than a moving target.

Test strategy
-------------

This file does **not** depend on real SMAP HDF5 or real ISMN STM
data. Per AGENTS.md "Never" the Rust core and Python binding do
not read raw HDF5/ISMN, and no real SMAP/ISMN extract exists in
the workspace. The test exercises the same code paths with
**synthetic** data:

* A 10×10 pixel "SMAP 9 km EASE-Grid 2.0 subset" (100 pixels,
  30 timesteps) is generated in-memory with ``numpy``.
* A handful of ISMN-style station N entries (one station × one
  network × one depth per land pixel) is generated on the same
  sparse grid.
* For the **real** ``convert`` portion of the pipeline (the
  sparse-form assertion), we invoke the
  ``next_qa4raster_convert convert`` CLI on a tiny synthetic
  config and assert its output carries the new sparse form. The
  CLI today emits the dense full-grid form (no ``land_pixel_id``
  array, no ``.q4r/land_mask.json``, no ``.q4r/ismn_stations.json``);
  the assertion fires RED.
* For the **align → run** portion (the integration portion that
  should work *after* Tasks 37/39 land), we construct the
  sparse-form SMAP and ISMN zarr stores directly with
  ``zarr-python`` — these stores mimic exactly what Task 37 + 39
  will produce — and drive the real
  ``align.reference_driven`` and the real
  ``next_qa4raster._native.run`` against them. The pipeline
  portion of the test currently runs because we built the
  sparse-form zarrs by hand; its assertions all hold GREEN. The
  test as a whole is RED because the *convert* assertions in the
  same file fail.

This split keeps the RED signal focused on the one thing that
has not landed yet (convert sparse form + sidecars) while
demonstrating that the rest of the pipeline is ready for the
implementation to drop in.

Test list
---------

1. ``test_convert_smap_emits_land_pixel_id_array`` — the sparse
   form's spine array. RED today (no ``land_pixel_id``).
2. ``test_convert_writes_land_mask_json_sidecar`` — the
   sparse→full-grid mapping sidecar. RED today (file missing).
3. ``test_convert_ismn_writes_ismn_stations_json_sidecar`` —
   the ISMN station table sidecar. RED today (file missing).
   Builds a small synthetic ISMN ``data_separate_files_header``
   STM tree under tmp and invokes the real
   ``next_qa4raster_convert convert`` CLI against the vendored
   ``ismn_stm`` reader.
4. ``test_align_grid_equality_passes_on_sparse_form_inputs`` —
   exercises the spec's "grid-equality check passes trivially"
   note. Calls real convert on a SMAP synthetic config and
   tries to align the dense output against a manually-built
   sparse-form zarr on a different grid; today align raises
   ``ValueError("Reference and comparison must share the same
   lat grid")`` (after Tasks 37 + 39 land, both convert outputs
   are on the SMAP grid → align succeeds).
5. ``test_sparse_e2e_pipeline_full_round_trip`` — the full
   convert-aligned-rust-core integration. Combines the convert
   assertions (RED) with the pipeline success invariants (GREEN
   once convert emits the sparse form).

References
----------

* SPEC-convert.md § "Sparse land-pixel layout (rev D, per ADR-0031
  #7)" — the sparse form + ``land_pixel_id`` array + chunking
  rules.
* SPEC-convert.md § ".q4r/land_mask.json (NEW, per ADR-0031 #7)".
* SPEC-convert.md § ".q4r/ismn_stations.json (NEW, per ADR-0031
  #8, only for ISMN)".
* SPEC-align.md § "Note (rev B, per ADR-0031)" — grid-equality
  passes trivially.
* tasks/todo.md § Task 36 — the task definition this test
  implements.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster._native import (
    DatasetRef,
    MetricScope,
    ValidationConfig,
)
from next_qa4raster._native import (
    run as native_run,
)
from next_qa4raster.align import AlignedPair, reference_driven

# All synthetic data below uses a single fixed seed so the test is
# deterministic across runs and across machines (TDD discipline:
# tests must be deterministic, per SPEC-ref-tests.md § Boundaries).
SEED = 1729

# A small SMAP 9 km EASE-Grid 2.0 subset: 10x10 pixels, 30 daily
# timesteps. The bbox is purely for human readability; we generate
# the lat/lon arrays directly so the test does not depend on the
# SMAP grid generator (which Task 37 introduces into the
# convert package).
N_LAND_PIXELS = 100  # 10x10 sparse land-pixel subset
N_TIMESTEPS = 30

# Lat/lon range chosen so synthetic stations and synthetic SMAP
# pixels can coexist in the same bbox without aliasing. The exact
# numbers are arbitrary — what matters is that every "land pixel"
# gets one SMAP N entry and one ISMN N entry (for the comparison
# station count we just pick one station per land pixel so the
# matching algorithm has uniform coverage).
_LAT_RANGE = (10.0, 20.0)  # 10 degrees of latitude → 10 rows
_LON_RANGE = (110.0, 120.0)  # 10 degrees of longitude → 10 cols


# ---------------------------------------------------------------------------
# Synthetic data builders
# ---------------------------------------------------------------------------


def _synthetic_smap_grid(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(lat, lon, land_pixel_id)`` for the small sparse SMAP subset.

    The lat/lon arrays are spaced evenly across the bbox; land
    pixel IDs are 0..N-1 (a contiguous slice of the full SMAP
    grid's land-pixel ordering — exactly the form convert rev D
    will emit per SPEC-convert.md § "Sparse land-pixel layout
    (rev D)").
    """
    lats_1d = np.linspace(_LAT_RANGE[0], _LAT_RANGE[1], 10, dtype=np.float64)
    lons_1d = np.linspace(_LON_RANGE[0], _LON_RANGE[1], 10, dtype=np.float64)
    lon_grid, lat_grid = np.meshgrid(lons_1d, lats_1d)
    lat = lat_grid.ravel()
    lon = lon_grid.ravel()
    assert lat.size == N_LAND_PIXELS, lat.size
    land_pixel_ids = np.arange(N_LAND_PIXELS, dtype=np.int64)
    return lat, lon, land_pixel_ids


def _synthetic_smap_signal(rng: np.random.Generator) -> np.ndarray:
    """Return ``(T, N)`` synthetic SMAP soil-moisture array."""
    phase = rng.uniform(0.0, 2 * np.pi, size=N_LAND_PIXELS)
    amp = rng.uniform(0.1, 0.3, size=N_LAND_PIXELS)
    t = np.linspace(0, 4 * np.pi, N_TIMESTEPS, dtype=np.float64)
    base = 0.25 + np.outer(np.sin(t), amp * np.ones(N_LAND_PIXELS))  # (T, N)
    # Per-pixel phase shift via broadcasting: shape (T, N)
    phase_signal = 0.05 * np.sin(np.add.outer(t, phase))
    noise = rng.normal(scale=0.01, size=(N_TIMESTEPS, N_LAND_PIXELS))
    return base + phase_signal + noise


def _synthetic_ismn_signal(rng: np.random.Generator, ref: np.ndarray) -> np.ndarray:
    """Return ``(T, N)`` synthetic ISMN signal: ref + known bias + noise.

    One station × one network × one depth per land pixel — the
    N entries are parallel to SMAP's N entries (same land_pixel_id
    ordering). Per SPEC-convert.md § ".q4r/ismn_stations.json" each
    station × network × depth is its own N entry; we model the
    trivial case of one station per land pixel for the test.
    """
    bias = rng.uniform(-0.05, 0.05, size=N_LAND_PIXELS)
    noise = rng.normal(scale=0.005, size=(N_TIMESTEPS, N_LAND_PIXELS))
    return ref + bias + noise


def _time_ns_array() -> np.ndarray:
    """Return ``(T,)`` int64 ns timestamps at daily spacing.

    Epoch starts 2020-01-01 UTC, one reading per day for 30 days.
    """
    base = np.datetime64("2020-01-01T00:00:00", "ns").astype(np.int64)
    return base + (np.arange(N_TIMESTEPS, dtype=np.int64) * 86_400 * 1_000_000_000)


def _write_sparse_zarr(
    root_path: Path,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    land_pixel_ids: np.ndarray,
    soil_moisture: np.ndarray,
    ismn_stations: list[list] | None = None,
    n_full_pixels: int | None = None,
) -> Path:
    """Write a sparse-form per-dataset zarr store matching SPEC-convert.md rev D.

    The layout (per SPEC-convert.md § "Sparse land-pixel layout"):
    ``time``, ``land_pixel_id``, ``lat``, ``lon``, ``gpi``,
    ``soil_moisture``, ``.q4r/land_mask.json``, and (for ISMN)
    ``.q4r/ismn_stations.json``.

    This mirrors what ``tools/convert`` will write once Tasks 37
    and 39 land; the test uses it directly so the align → run
    portion of the pipeline can be exercised without waiting for
    the convert regrid implementation.
    """
    root_path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(root_path, mode="w", zarr_format=3)

    n_t, n_p = soil_moisture.shape
    assert n_p == N_LAND_PIXELS, (n_p, N_LAND_PIXELS)

    root.create_array(
        "time",
        data=time_ns,
        chunks=(n_t,),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array(
        "land_pixel_id",
        data=land_pixel_ids,
        chunks=(n_p,),
        attributes={"units": "full_grid_pixel_index"},
    )
    root.create_array("lat", data=lat, chunks=(n_p,))
    root.create_array("lon", data=lon, chunks=(n_p,))
    root.create_array("gpi", data=gpi, chunks=(n_p,))
    root.create_array(
        "soil_moisture",
        data=soil_moisture,
        chunks=(min(n_t, 365), min(n_p, 256)),
    )

    q4r = root_path / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    land_mask = {
        "version": 1,
        "target_grid": "smap_9km_ease_grid_2",
        "n_full_pixels": int(n_full_pixels) if n_full_pixels is not None else N_LAND_PIXELS,
        "n_land_pixels": N_LAND_PIXELS,
        "land_pixel_ids": land_pixel_ids.tolist(),
    }
    (q4r / "land_mask.json").write_text(
        json.dumps(land_mask, indent=2, sort_keys=True), encoding="utf-8"
    )
    if ismn_stations is not None:
        stations = {
            "version": 1,
            "n_stations": len(ismn_stations),
            "columns": [
                "land_pixel_id",
                "network",
                "depth_m",
                "station_id",
                "lat",
                "lon",
                "original_timestamp_index",
            ],
            "rows": ismn_stations,
        }
        (q4r / "ismn_stations.json").write_text(
            json.dumps(stations, indent=2, sort_keys=True), encoding="utf-8"
        )

    root.attrs["q4r_role"] = "ref-tests-sparse-e2e-fixture"
    root.attrs["q4r_n_timesteps"] = n_t
    root.attrs["q4r_n_pixels"] = n_p
    return root_path


def _make_synthetic_smap_inputs(
    tmp_path: Path,
    *,
    seed: int,
) -> tuple[Path, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build the sparse-form SMAP-like zarr used as the reference.

    Returns ``(zarr_path, time_ns, lat, lon, gpi, soil_moisture)``
    so the caller can reuse the same arrays to derive the ISMN
    signal (so both stores are on the same grid + time axis).
    """
    rng = np.random.default_rng(seed)
    lat, lon, land_pixel_ids = _synthetic_smap_grid(rng)
    time_ns = _time_ns_array()
    soil_moisture = _synthetic_smap_signal(rng)
    gpi = np.arange(N_LAND_PIXELS, dtype=np.int64)
    zarr_path = tmp_path / "smap_sparse.zarr"
    _write_sparse_zarr(
        zarr_path,
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        land_pixel_ids=land_pixel_ids,
        soil_moisture=soil_moisture,
        n_full_pixels=N_LAND_PIXELS,
    )
    return zarr_path, time_ns, lat, lon, gpi, soil_moisture


def _make_synthetic_ismn_inputs(
    tmp_path: Path,
    *,
    seed: int,
    smap_lat: np.ndarray,
    smap_lon: np.ndarray,
    smap_time_ns: np.ndarray,
    smap_gpi: np.ndarray,
    smap_land_pixel_ids: np.ndarray,
    smap_signal: np.ndarray,
) -> Path:
    """Build the sparse-form ISMN-like zarr used as the comparison.

    Same grid and time axis as the SMAP zarr; ``soil_moisture`` is
    SMAP + bias + noise (per-pixel). Stations are 1:1 with land
    pixels (one station × one network × one depth per land
    pixel). The ``.q4r/ismn_stations.json`` row table matches the
    column order declared in ``_write_sparse_zarr``:
    ``[land_pixel_id, network, depth_m, station_id, lat, lon,
    original_timestamp_index]``.
    """
    rng = np.random.default_rng(seed + 1)
    ismn_signal = _synthetic_ismn_signal(rng, smap_signal)

    stations: list[list] = []
    for i in range(N_LAND_PIXELS):
        stations.append(
            [
                int(smap_land_pixel_ids[i]),
                "COSMOS",
                0.05,
                f"COSMOS-{i:04d}",
                float(smap_lat[i]),
                float(smap_lon[i]),
                0,  # original_timestamp_index — first observation
            ]
        )

    return _write_sparse_zarr(
        tmp_path / "ismn_sparse.zarr",
        time_ns=smap_time_ns,
        lat=smap_lat,
        lon=smap_lon,
        gpi=smap_gpi,
        land_pixel_ids=smap_land_pixel_ids,
        soil_moisture=ismn_signal,
        ismn_stations=stations,
        n_full_pixels=N_LAND_PIXELS,
    )


# ---------------------------------------------------------------------------
# Convert-CLI invocation helpers
# ---------------------------------------------------------------------------


def _invoke_convert_cli(cfg_path: Path) -> subprocess.CompletedProcess:
    """Invoke the real ``next_qa4raster_convert convert`` CLI in a subprocess.

    The v1 CLI lives in ``tools/convert/src/next_qa4raster_convert``,
    which the root ``pyproject.toml`` exposes for editable install.
    The ref-tests Python suite is a separate ``pytest`` collection
    tree from the convert package's own tests, so we set
    ``PYTHONPATH=tools/convert/src`` explicitly on the subprocess.

    Returns the ``CompletedProcess`` for caller inspection (the
    tests assert ``returncode == 0`` and then assert on the output
    store, not on the CLI's stdout/stderr).
    """
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "next_qa4raster_convert",
            "convert",
            "--config",
            str(cfg_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={**__import__("os").environ, "PYTHONPATH": "tools/convert/src"},
    )


def _write_smap_synthetic_convert_config(cfg_path: Path, output_path: Path) -> None:
    """Write a synthetic-reader JSON config that mimics a SMAP convert invocation.

    Uses the existing ``synthetic`` reader (no real HDF5 data
    needed) — what the test cares about is whether *convert*
    emits the sparse form + ``land_mask.json``, not whether the
    data came from real SMAP. After Task 37 lands, the same JSON
    shape is reusable against a real ``hdf5_smap`` reader with no
    test change.
    """
    cfg = {
        "dataset": {
            "short_name": "smap_synthetic",
            "reader": "synthetic",
            "storage_path": "synthetic://ignore",
            "variable": {"short_name": "soil_moisture"},
            # Use the synthetic reader's full default bbox (-60°..60° lat,
            # -180°..180° lon) so the deterministic 5-GPI grid always
            # produces non-empty input. ``n_gpis`` and ``seed`` are not
            # configurable through ``reader_options`` in the vendored
            # reader registry — see ``tools/convert/src/next_qa4raster_
            # convert/readers/samples.py`` for the constructor signature.
            # After Task 37 lands, the same JSON shape is reusable
            # against a real ``hdf5_smap`` reader with no test change.
            "bbox": [-60.0, -180.0, 60.0, 180.0],
        },
        "time_range": ["2020-01-01", "2020-01-30"],
        "chunk_hint_pixels": 256,
        "idempotency": "off",
        "output": str(output_path),
    }
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# RED tests: convert sparse form assertions
# ---------------------------------------------------------------------------


def test_convert_smap_emits_land_pixel_id_array(tmp_path):
    """``convert`` on a SMAP-like input emits a ``land_pixel_id`` array.

    SPEC-convert.md § "Sparse land-pixel layout (rev D, per
    ADR-0031 #7)": the new default output form adds a
    ``land_pixel_id`` 1-D int64 array indexing into the SMAP
    full grid. Today's ``convert`` writer (Task 9 / Task 14
    contract) writes ``time`` / ``lat`` / ``lon`` / ``gpi`` /
    ``<variable>`` only; no ``land_pixel_id`` exists.

    RED surface: today's writer writes neither ``land_pixel_id``
    nor a ``.q4r/land_mask.json`` sidecar; the assertion fires
    with a clear "sparse form not emitted" diagnostic.
    """
    cfg_path = tmp_path / "smap_synthetic.json"
    output_path = tmp_path / "smap_synthetic.zarr"
    _write_smap_synthetic_convert_config(cfg_path, output_path)

    proc = _invoke_convert_cli(cfg_path)
    assert proc.returncode == 0, (
        f"convert CLI failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    assert output_path.exists(), f"convert did not produce {output_path} (cwd={Path.cwd()})"

    root = zarr.open_group(output_path, mode="r")
    assert "land_pixel_id" in root.array_keys(), (
        "convert output is missing the `land_pixel_id` sparse-index array — "
        "SPEC-convert.md § 'Sparse land-pixel layout (rev D, per ADR-0031 #7)' "
        "requires it on every per-dataset output. Today's writer emits the "
        "dense full-grid form (only `time` / `lat` / `lon` / `gpi` / "
        "`soil_moisture`); Task 37 (convert rev D — SMAP identity regrid + "
        "sparse land-pixel output) is what produces this array."
    )


def test_convert_writes_land_mask_json_sidecar(tmp_path):
    """``convert`` writes ``.q4r/land_mask.json`` mapping sparse N → full grid.

    SPEC-convert.md § ".q4r/land_mask.json (NEW, per ADR-0031 #7)":
    the sidecar records ``n_full_pixels``, ``n_land_pixels``,
    and ``land_pixel_ids``. Today's writer writes only
    ``chunk_hint.json`` + ``source.json``; the assertion fires
    RED with a clear "sidecar missing" diagnostic.
    """
    cfg_path = tmp_path / "smap_synthetic.json"
    output_path = tmp_path / "smap_synthetic.zarr"
    _write_smap_synthetic_convert_config(cfg_path, output_path)

    proc = _invoke_convert_cli(cfg_path)
    assert proc.returncode == 0, (
        f"convert CLI failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )

    sidecar = output_path / ".q4r" / "land_mask.json"
    assert sidecar.exists(), (
        f"convert output is missing .q4r/land_mask.json ({sidecar}) — "
        "SPEC-convert.md § '.q4r/land_mask.json (NEW, per ADR-0031 #7)' "
        "requires the sparse→full-grid mapping sidecar on every per-dataset "
        "output. Today's writer emits only `chunk_hint.json` + `source.json`. "
        "Task 37 (convert rev D — SMAP identity regrid + sparse land-pixel "
        "output) is what adds this sidecar."
    )

    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data.get("target_grid") == "smap_9km_ease_grid_2", (
        f"land_mask.json target_grid is {data.get('target_grid')!r}, expected "
        f"'smap_9km_ease_grid_2' (the fixed target grid per SPEC-convert.md "
        f"§ Resolved Decisions #6)"
    )
    assert {"n_full_pixels", "n_land_pixels", "land_pixel_ids"} <= set(data), (
        f"land_mask.json is missing required keys; "
        f"got keys {sorted(data)}, expected at least "
        f"{{'n_full_pixels', 'n_land_pixels', 'land_pixel_ids'}}"
    )


def test_convert_ismn_writes_ismn_stations_json_sidecar(tmp_path):
    """``convert`` writes ``.q4r/ismn_stations.json`` for ISMN outputs.

    SPEC-convert.md § ".q4r/ismn_stations.json (NEW, per ADR-0031
    #8, only for ISMN)": each station × network × depth
    combination is its own N entry; the sidecar's ``rows`` table
    maps N index → ``(land_pixel_id, network, depth_m,
    station_id, lat, lon, original_timestamp_index)``.

    We build a minimal synthetic ISMN ``data_separate_files_header``
    export under the test's tmp dir (3 stations × 1 sensor,
    deterministic locations inside the test bbox) and invoke the
    real ``next_qa4raster_convert convert`` CLI on the vendored
    ``ismn_stm`` reader. Today the convert writer is the same for
    SMAP and ISMN — it writes ``time`` / ``lat`` / ``lon`` / ``gpi``
    / ``soil_moisture`` and the two existing sidecars
    (``chunk_hint.json`` + ``source.json``) but no
    ``ismn_stations.json``. After Task 39 lands, the writer emits
    ``.q4r/ismn_stations.json`` for ISMN-shaped outputs and the
    assertion turns GREEN.
    """
    ismn_root = tmp_path / "ismn_export"
    n_stations = _build_synthetic_ismn_stm_tree(ismn_root, seed=SEED)
    assert n_stations == 3, n_stations

    cfg_path = tmp_path / "ismn_synthetic.json"
    output_path = tmp_path / "ismn_synthetic.zarr"
    _write_ismn_convert_config(cfg_path, ismn_root=ismn_root, output_path=output_path)

    proc = _invoke_convert_cli(cfg_path)
    assert proc.returncode == 0, (
        f"convert CLI failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    assert output_path.exists(), f"convert did not produce {output_path}"

    sidecar = output_path / ".q4r" / "ismn_stations.json"
    assert sidecar.exists(), (
        f"ISMN convert output is missing .q4r/ismn_stations.json ({sidecar}) — "
        "SPEC-convert.md § '.q4r/ismn_stations.json (NEW, per ADR-0031 #8)' "
        "requires this sidecar for ISMN per-dataset outputs so the analysis "
        "layer can re-bucket by (network, depth_m, station_id). The sidecar "
        "is not written by today's convert writer; Task 39 (convert rev D — "
        "ISMN point-to-grid + flat 2-D) is what adds it."
    )

    data = json.loads(sidecar.read_text(encoding="utf-8"))
    expected_columns = [
        "land_pixel_id",
        "network",
        "depth_m",
        "station_id",
        "lat",
        "lon",
        "original_timestamp_index",
    ]
    assert data.get("columns") == expected_columns, (
        f"ismn_stations.json columns mismatch: got {data.get('columns')!r}, "
        f"expected {expected_columns!r} per SPEC-convert.md § "
        f"'.q4r/ismn_stations.json'"
    )
    assert data.get("n_stations") == len(data.get("rows", [])), (
        f"ismn_stations.json n_stations={data.get('n_stations')} disagrees "
        f"with row count {len(data.get('rows', []))}"
    )


# ---------------------------------------------------------------------------
# Pipeline test: align + run on sparse-form inputs
# ---------------------------------------------------------------------------


def test_align_grid_equality_passes_on_sparse_form_inputs(tmp_path):
    """``align.reference_driven`` accepts a real convert output + sparse-form ISMN.

    SPEC-align.md § "Note (rev B, per ADR-0031)": after convert
    rev D, every per-dataset output is on the SMAP 9 km
    EASE-Grid 2.0 sparse land-pixel grid, so the grid-equality
    check in ``align`` (``array_equal(lat)`` /
    ``array_equal(lon)``) passes trivially.

    Today the test fires RED: the SMAP synthetic reader emits 5
    random GPIs on a non-SMAP grid, and the manually-built ISMN
    sparse zarr is on the test's 10×10 SMAP bbox — different
    grids, so align raises ``ValueError("Reference and
    comparison must share the same lat grid")``. After Task 37
    + 39 land, both convert outputs are on the SMAP grid and
    align succeeds; the same manually-built ISMN sparse zarr is
    re-aimed at the convert SMAP grid (or replaced by a second
    convert invocation) and the test turns GREEN.
    """
    # --- Reference: real convert on a SMAP synthetic config ---
    smap_cfg = tmp_path / "smap_synthetic.json"
    smap_output = tmp_path / "smap_synthetic.zarr"
    _write_smap_synthetic_convert_config(smap_cfg, smap_output)
    smap_proc = _invoke_convert_cli(smap_cfg)
    assert smap_proc.returncode == 0, (
        f"convert failed (rc={smap_proc.returncode}): "
        f"stdout={smap_proc.stdout} stderr={smap_proc.stderr}"
    )

    # --- Comparison: manually-built sparse-form ISMN zarr on the
    #     test's 10x10 SMAP bbox (different from the real convert's
    #     5-GPI random grid) ---
    ismn_path = tmp_path / "ismn_sparse_bbox.zarr"
    _, smap_time_ns_manual, lat_manual, lon_manual, _, smap_signal_manual = (
        _make_synthetic_smap_inputs(tmp_path, seed=SEED)
    )
    _write_sparse_zarr(
        ismn_path,
        time_ns=smap_time_ns_manual,
        lat=lat_manual,
        lon=lon_manual,
        gpi=np.arange(N_LAND_PIXELS, dtype=np.int64),
        land_pixel_ids=np.arange(N_LAND_PIXELS, dtype=np.int64),
        soil_moisture=smap_signal_manual
        + np.random.default_rng(SEED + 1).normal(scale=0.01, size=smap_signal_manual.shape),
        n_full_pixels=N_LAND_PIXELS,
    )

    aligned_path = tmp_path / "aligned_sparse.zarr"
    try:
        aligned = reference_driven(
            [
                AlignedPair(
                    reference=smap_output,
                    comparison=ismn_path,
                    output=aligned_path,
                ),
            ],
            overwrite=True,
        )
    except (ValueError, RuntimeError) as exc:
        # ``reference_driven`` wraps per-pair ``ValueError`` (the
        # spec's "grids don't match" case) as ``RuntimeError`` with
        # ``partial_outputs`` attached; we accept either today.
        # After Tasks 37 + 39 land, both convert outputs are on the
        # SMAP grid and align succeeds (no exception).
        pytest.fail(
            "align raised on convert-output vs sparse-form zarr — "
            "this is the spec's grid-equality check failing because "
            "convert (today, dense) emits its own reader grid, not the SMAP "
            "sparse land-pixel grid. Per SPEC-align.md § 'Note (rev B, per "
            "ADR-0031)' this check must pass trivially after Tasks 37 + 39 "
            "land (both convert outputs on the SMAP 9 km EASE-Grid 2.0 "
            "sparse land-pixel grid). Underlying error: " + repr(exc)
        )

    assert len(aligned) == 1, aligned
    assert Path(aligned[0]) == aligned_path, aligned

    sidecar = json.loads((Path(aligned[0]) / ".q4r" / "alignment.json").read_text(encoding="utf-8"))
    assert sidecar["n_matched_rows"] + sidecar["n_unmatched_rows"] == N_TIMESTEPS, (
        f"align invariant broken: n_matched_rows ({sidecar['n_matched_rows']}) "
        f"+ n_unmatched_rows ({sidecar['n_unmatched_rows']}) != T_reference "
        f"({N_TIMESTEPS}) — per SPEC-align.md § Aligned Zarr Shape the sum "
        f"must equal the reference's time axis length."
    )


def test_sparse_e2e_pipeline_full_round_trip(tmp_path):
    """Full sparse-form convert → align → rust-core round-trip on synthetic data.

    Once Tasks 37 (convert SMAP) and 39 (convert ISMN) land, this
    test exercises the entire v2 architecture end to end:

        next_qa4raster_convert convert --config smap.json …
        next_qa4raster_convert convert --config ismn.json …
        align.reference_driven([AlignedPair(smap, ismn, …)])
        next_qa4raster._native.run(ValidationConfig(…), output)

    Today the test is RED because convert does not emit the
    sparse form. After Task 37 + 39 land, the test should pass:
    the convert assertions turn GREEN, the align + run assertions
    hold GREEN (the manually-built sparse zarrs already pass the
    pipeline), and the overall test reports GREEN.

    Pipeline invariants asserted (per SPEC-ref-tests.md § "4.
    End-to-end pipeline" + SPEC-align.md § Aligned Zarr Shape):

    * ``n_matched_rows + n_unmatched_rows == T_reference`` —
      the spec's mandatory invariant on every aligned output.
    * The ``_native.run`` summary reports
      ``ok_pixels == n_pixels`` — every metric produces a finite
      value on a well-conditioned synthetic dataset (no
      NaN-on-arrival failure modes that would silently drop
      pixels).
    """
    # --- Stage 1: real convert on a SMAP-like config ---
    smap_cfg = tmp_path / "smap_synthetic.json"
    smap_output = tmp_path / "smap_sparse.zarr"
    _write_smap_synthetic_convert_config(smap_cfg, smap_output)
    smap_proc = _invoke_convert_cli(smap_cfg)
    assert smap_proc.returncode == 0, (
        f"convert failed (rc={smap_proc.returncode}): "
        f"stdout={smap_proc.stdout} stderr={smap_proc.stderr}"
    )

    # --- Stage 2: assert convert output is sparse-form ---
    # This is the primary RED assertion. Today's writer emits
    # only `time` / `lat` / `lon` / `gpi` / `soil_moisture`; the
    # sparse-form contract adds `land_pixel_id` + the sidecars.
    smap_root = zarr.open_group(smap_output, mode="r")
    assert "land_pixel_id" in smap_root.array_keys(), (
        "convert output is missing `land_pixel_id` — see "
        "`test_convert_smap_emits_land_pixel_id_array` for the "
        "full ADR-0031 diagnostic."
    )
    assert (smap_output / ".q4r" / "land_mask.json").exists(), (
        "convert output is missing `.q4r/land_mask.json` — see "
        "`test_convert_writes_land_mask_json_sidecar` for the "
        "full ADR-0031 diagnostic."
    )

    # --- Stage 3: build ISMN-like sparse zarr directly ---
    # We construct the ISMN store by hand because the vendored
    # ``ismn_stm`` reader requires real STM files on disk. The
    # store mirrors exactly what convert rev D will produce
    # (Task 39), so the rest of the pipeline runs against the
    # same shape. After Task 39 lands, this stage can be replaced
    # by a second convert CLI invocation on an ISMN config.
    smap_lat = np.asarray(smap_root["lat"][:], dtype=np.float64)
    smap_lon = np.asarray(smap_root["lon"][:], dtype=np.float64)
    smap_gpi = np.asarray(smap_root["gpi"][:], dtype=np.int64)
    smap_signal = np.asarray(smap_root["soil_moisture"][:], dtype=np.float64)
    smap_time_ns = np.asarray(smap_root["time"][:], dtype=np.int64)
    ismn_output = _make_synthetic_ismn_inputs(
        tmp_path,
        seed=SEED,
        smap_lat=smap_lat,
        smap_lon=smap_lon,
        smap_time_ns=smap_time_ns,
        smap_gpi=smap_gpi,
        smap_land_pixel_ids=np.arange(N_LAND_PIXELS, dtype=np.int64),
        smap_signal=smap_signal,
    )

    # --- Stage 4: align the two sparse-form inputs ---
    aligned_path = tmp_path / "aligned_sparse.zarr"
    aligned = reference_driven(
        [
            AlignedPair(
                reference=smap_output,
                comparison=ismn_output,
                output=aligned_path,
            ),
        ],
        overwrite=True,
    )
    assert len(aligned) == 1, aligned
    aligned_sidecar = json.loads(
        (aligned[0] / ".q4r" / "alignment.json").read_text(encoding="utf-8")
    )
    assert aligned_sidecar["n_matched_rows"] + aligned_sidecar["n_unmatched_rows"] == N_TIMESTEPS, (
        f"align invariant broken: n_matched_rows ({aligned_sidecar['n_matched_rows']}) "
        f"+ n_unmatched_rows ({aligned_sidecar['n_unmatched_rows']}) != "
        f"T_reference ({N_TIMESTEPS}) — SPEC-align.md § Aligned Zarr Shape "
        f"requires the sum to equal the reference's time axis length."
    )

    # --- Stage 5: run the metric kernel on the aligned output ---
    result_path = tmp_path / "result_sparse.zarr"
    summary = native_run(
        ValidationConfig(
            reference=DatasetRef(str(aligned[0]), "reference"),
            comparisons=[DatasetRef(str(aligned[0]), "comparison")],
            scope=MetricScope.PAIRWISE,
        ),
        result_path,
    )
    assert summary.n_pixels == N_LAND_PIXELS, (
        f"_native.run summary n_pixels={summary.n_pixels}, expected "
        f"{N_LAND_PIXELS} (the sparse-form N axis length)"
    )
    assert summary.ok_pixels == N_LAND_PIXELS, (
        f"_native.run summary ok_pixels={summary.ok_pixels}, expected "
        f"{N_LAND_PIXELS} (every pixel must produce a finite pairwise "
        f"metric on the well-conditioned synthetic dataset). "
        f"error_pixels={summary.error_pixels}."
    )


# ---------------------------------------------------------------------------
# Synthetic ISMN STM tree (for the real-convert ISMN assertion)
# ---------------------------------------------------------------------------


def _build_synthetic_ismn_stm_tree(root: Path, *, seed: int) -> int:
    """Create a tiny ISMN ``data_separate_files_header`` export under ``root``.

    The layout mirrors the real ISMN export convention:

        <root>/<Network>/<Station>/<NETWORK>_<NETWORK>_<STATION>_sm_<from>_<to>_<instr>_<from_date>_<to_date>.stm

    Each ``.stm`` file has a one-line static header followed by one
    value row per day in the test's ``time_range``. The vendored
    ``ismn_stm`` reader + ``parser_ismn`` module parse this layout
    verbatim — no mock / stub.

    Returns the number of stations written (== number of ``.stm``
    files written). The locations are deterministic for a given
    ``seed``: 3 stations in a small bbox (10°-20° lat, 110°-120°
    lon) so the ISMN convert's bbox filter accepts them.

    STM value-line format: ``YYYY/MM/DD HH:MM <value> G`` — the
    parser uses ``%Y/%m/%d %H:%M`` (slash-separated) and rejects
    ISO dash-separated timestamps (see
    ``tools/convert/src/next_qa4raster_convert/readers/parser_ismn.
    py:iter_value_rows``).
    """
    rng = np.random.default_rng(seed + 2)
    n_stations = 0
    network = "COSMOS"
    # Build the daily timestamps as plain ISO strings with slashes
    # so the parser accepts them.
    base_day = np.datetime64("2020-01-01", "D")
    n_days = 30
    day_strings = [
        (base_day + np.timedelta64(d, "D")).astype("datetime64[D]").item().strftime("%Y/%m/%d")
        for d in range(n_days)
    ]

    # Spread 3 stations inside the test bbox so the ISMN convert's
    # bbox filter accepts them. Fixed positions for determinism
    # (the RNG only perturbs the soil-moisture values, not the
    # station locations).
    station_locs = [
        (12.5, 112.5),  # lat, lon
        (15.0, 115.0),
        (17.5, 117.5),
    ]

    for s_idx, (lat, lon) in enumerate(station_locs):
        station = f"Farm{s_idx + 1:02d}"
        station_dir = root / network / station
        station_dir.mkdir(parents=True, exist_ok=True)

        depth_from = 0.0
        depth_to = 0.05
        instrument = "ML2X"
        # Filename tokens follow the strict ISMN convention: 9
        # underscore-separated tokens with two YYYYMMDD date tokens
        # at the end and float-like "from"/"to" tokens in the
        # middle. ``parse_sensor_filename`` rejects any deviation.
        filename = (
            f"{network}_{network}_{station}_sm_"
            f"{depth_from:.4f}_{depth_to:.4f}_{instrument}_"
            f"20200101_20200130.stm"
        )
        stm_path = station_dir / filename
        # Deterministic synthetic soil moisture per station
        # (sinusoid + small noise, same shape as the SMAP signal so
        # the resulting convert output is meaningful for the
        # pipeline).
        amp = 0.2 + 0.05 * s_idx
        phase = 0.5 * s_idx
        values = 0.25 + amp * np.sin(np.linspace(0, 2 * np.pi, n_days) + phase)
        noise = rng.normal(scale=0.005, size=n_days)
        values = values + noise

        header = (
            f"{network}      {network}      {station}          "
            f"{lat:.5f} {lon:.5f}                 100.0 "
            f"{depth_from:.4f} {depth_to:.4f} {instrument}\n"
        )
        with stm_path.open("w", encoding="utf-8") as fh:
            fh.write(header)
            for day_str, value in zip(day_strings, values, strict=True):
                # STM line format: "YYYY/MM/DD HH:MM <value> G"
                fh.write(f"{day_str} 00:00 {value:.4f} G\n")
        n_stations += 1

    return n_stations


def _write_ismn_convert_config(cfg_path: Path, *, ismn_root: Path, output_path: Path) -> None:
    """Write a JSON config that invokes the real ``ismn_stm`` reader on ``ismn_root``."""
    cfg = {
        "dataset": {
            "short_name": "ismn_synthetic",
            "reader": "ismn_stm",
            "storage_path": str(ismn_root),
            "variable": {"short_name": "soil_moisture"},
            # Restrict to the test's small bbox so all 3 stations
            # are accepted; without a filter the reader would also
            # accept any other station present in the tree.
            "bbox": [_LAT_RANGE[0], _LON_RANGE[0], _LAT_RANGE[1], _LON_RANGE[1]],
        },
        "time_range": ["2020-01-01", "2020-01-30"],
        "chunk_hint_pixels": 256,
        "idempotency": "off",
        "output": str(output_path),
    }
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Cleanup: convert CLI scratchers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _cleanup_convert_scratchers(tmp_path):
    """Remove ``.tmp`` / ``.old`` sibling dirs after each test.

    On Windows the convert writer's atomic-publish helper
    (``tools/convert/src/next_qa4raster_convert/writer.py:_publish``)
    moves the previous store aside as ``<name>.old/`` before
    publishing the new one; if pytest's teardown races the
    final cleanup, the sibling dir can linger under the test's
    tmp dir. This is purely cosmetic; the test itself does not
    depend on it. ``pytest``'s own ``tmp_path`` cleanup handles
    the rest.
    """
    yield
    if not tmp_path.exists():
        return
    for sibling in list(tmp_path.glob("*.tmp")) + list(tmp_path.glob("*.old")):
        shutil.rmtree(sibling, ignore_errors=True)
