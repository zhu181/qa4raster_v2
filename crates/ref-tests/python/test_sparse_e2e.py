"""Sparse-form SMAP + ISMN end-to-end integration test.

Task 36 (``ref-tests integration test for sparse SMAP + ISMN
end-to-end``) — the first slice of Phase 7 in ``tasks/todo.md``,
which implements
[`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../../../docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
(ADR-0031, ``PROPOSED → ACCEPTED`` when the integration test passes).

This file started **RED-only** (Task 36): every test in it was
expected to fail against the v1 code, pinning down the new
contracts ADR-0031 adds on top of the v1
``convert → align → rust-core`` pipeline:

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

All five tests are **GREEN**, including the fourth acceptance
criterion of the Task 45 gate — a `.q4r/ismn_aggregates.json`
sidecar on an ISMN comparison, asserted by **Stage 8** of
``test_sparse_e2e_pipeline_full_round_trip``, which drives the
user-facing ``run_validation``. ADR-0031 is therefore **ACCEPTED**
(see its ``Status: ACCEPTED`` section).

A note on how test 5's fixtures changed at the gate (Task 45):
Tasks 37/39 landed with the synthetic reader producing **its own**
N, so a hand-built comparison store on an assumed 10×10 grid could
no longer align against the real convert output. The comparison
store is now built *on convert's grid* by reading convert's own
coordinate arrays back (``_build_ismn_store_on_grid``), and the
convert stage is followed by a real ``preprocess`` stage before the
kernel runs.

Test strategy
-------------

This file does **not** depend on real SMAP HDF5 or real ISMN STM
data. Per AGENTS.md "Never" the Rust core and Python binding do
not read raw HDF5/ISMN, and no real SMAP/ISMN extract exists in
the workspace. The test exercises the same code paths with
**synthetic** data:

* The **reference** store is produced by the **real**
  ``next_qa4raster_convert convert`` CLI on a tiny synthetic SMAP
  config. Its N axis length is therefore whatever the synthetic
  reader yields — the test reads it back and never assumes a
  pixel count.
* The **comparison** store (ISMN-like) is built directly with
  ``zarr-python`` on that same grid: it reuses convert's ``time``,
  ``lat``, ``lon``, ``gpi`` and ``land_pixel_id`` arrays verbatim,
  because ``align`` requires byte-identical lat/lon across the pair
  and the synthetic reader's N is its own (an assumed 10×10 grid
  cannot align against it). It carries a one-station-per-N-entry
  ``.q4r/ismn_stations.json`` table (one station × one network ×
  one depth per land pixel), which models the trivial ISMN case.
  Test 3 covers the *real* ISMN convert path and its sidecar.
* The store is built by hand only because the vendored ``ismn_stm``
  reader needs real STM files on disk; the on-disk layout mirrors
  convert rev D exactly.
* The pipeline then runs for real end to end:
  ``align.reference_driven`` →
  ``preprocess.apply_transforms`` (CDF matching enabled) →
  ``next_qa4raster._native.run``.

Test list
---------

1. ``test_convert_smap_emits_land_pixel_id_array`` — the sparse
   form's spine array.
2. ``test_convert_writes_land_mask_json_sidecar`` — the
   sparse→full-grid mapping sidecar.
3. ``test_convert_ismn_writes_ismn_stations_json_sidecar`` —
   the ISMN station table sidecar. Builds a small synthetic ISMN
   ``data_separate_files_header`` STM tree under tmp and invokes
   the real ``next_qa4raster_convert convert`` CLI against the
   vendored ``ismn_stm`` reader.
4. ``test_align_grid_equality_passes_on_sparse_form_inputs`` —
   exercises the spec's "grid-equality check passes trivially"
   note. Calls real convert twice on identical synthetic configs
   (same reader seed → same 5-GPI grid) and aligns the two
   rev D sparse outputs; asserts align succeeds, the aligned
   output carries ``.q4r/land_mask.json``, and the align
   invariant holds.
5. ``test_sparse_e2e_pipeline_full_round_trip`` — the full
   ``convert → align → preprocess → rust-core`` integration, and
   the ADR-0031 acceptance gate. Asserts the sparse convert form,
   the align invariant + ``land_mask.json`` carry, preprocess's
   ``(T, N)``/``reference`` invariance, the kernel's per-pixel
   summary on the sparse N axis, and the result zarr's
   full-grid ``lat``/``lon``/``gpi`` auxiliary arrays.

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
* SPEC-preprocess.md § Objective and § Aligned Zarr Shape (after
  preprocess) — identical ``(T, N)``, ``reference`` untouched.
* SPEC-rust-core.md § "Sparse land-pixel form (rev per ADR-0031)"
  and ADR-0027 — full-grid auxiliary coordinates in the result
  store.
* docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md
  — the decision this test gates (PROPOSED → ACCEPTED).
* tasks/todo.md § Task 36 (the test) and § Task 45 (the gate).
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
from next_qa4raster.pipeline import run_validation
from next_qa4raster.preprocess import CdfMatchSpec, PreprocessSpec, apply_transforms

# All synthetic data below uses a single fixed seed so the test is
# deterministic across runs and across machines (TDD discipline:
# tests must be deterministic, per SPEC-ref-tests.md § Boundaries).
SEED = 1729

#: CDF-matching training window for the preprocess stage. The
#: synthetic SMAP config's ``time_range`` is 2020-01-01..2020-01-30
#: (30 daily rows), so this selects the whole aligned time axis —
#: the exact half-open semantics are pinned in
#: ``tests/preprocess/test_integration.py``; here we only need a
#: non-empty window.
TRAINING_PERIOD = ("2020-01-01", "2020-02-01")

# The sparse N axis length is NOT a constant here. It is whatever
# the real ``convert`` SMAP invocation produces from the synthetic
# reader — the test reads it back from the convert output and aims
# the comparison store at that grid (see
# ``_build_ismn_store_on_grid``). The pre-Task-45 version hard-coded
# a 10x10 = 100-pixel subset, which stopped matching convert's own
# deterministic N once Task 37 landed.
N_TIMESTEPS = 30

# Lat/lon range chosen so the synthetic ISMN STM tree and the
# synthetic SMAP reader can coexist in the same bbox. The exact
# numbers are arbitrary; they only have to be a bbox the convert
# config validates.
_LAT_RANGE = (10.0, 20.0)
_LON_RANGE = (110.0, 120.0)


# ---------------------------------------------------------------------------
# Sparse-form store builders
# ---------------------------------------------------------------------------


def _implant_noncontiguous_land_mask(output_path: Path, *, seed: int) -> np.ndarray:
    """Replace a store's ``land_pixel_id`` + ``land_mask.json`` with a gapped mask.

    The synthetic SMAP reader emits a **contiguous placeholder**
    land mask (``land_pixel_ids == [0, 1, ..., N-1]``), which makes
    ``land_pixel_id`` indistinguishable from a plain sparse position
    index. That would make an assertion like "the result zarr's
    ``gpi`` equals ``land_pixel_id``" pass vacuously even if the
    sparse→full-grid mapping were dropped entirely.

    A real SMAP 9 km EASE-Grid 2.0 land mask is *non-contiguous* —
    that non-contiguity is the whole reason ``land_pixel_id`` exists
    (SPEC-convert.md § ".q4r/land_mask.json"). So this helper rewrites
    both the zarr array and the sidecar with a strictly ascending,
    gapped index set, leaving the store's own ``gpi`` array alone.
    The result is a fixture where ``gpi != land_pixel_id``, which is
    what makes the full-grid assertions meaningful.

    Returns the implanted ids.
    """
    root = zarr.open_group(output_path, mode="r+")
    n_p = int(root["land_pixel_id"].shape[0])
    rng = np.random.default_rng(seed + 2)
    # Strictly ascending with gaps of at least 3, starting at 7, so
    # the ids can never coincide with the sparse positions 0..N-1.
    new_ids = 7 + np.cumsum(rng.integers(low=3, high=50, size=n_p)).astype(np.int64)
    assert np.all(np.diff(new_ids) >= 3), new_ids

    root["land_pixel_id"][:] = new_ids

    sidecar_path = output_path / ".q4r" / "land_mask.json"
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    sidecar["land_pixel_ids"] = new_ids.tolist()
    sidecar["n_land_pixels"] = n_p
    sidecar_path.write_text(json.dumps(sidecar, indent=2, sort_keys=True), encoding="utf-8")
    return new_ids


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
    # The sparse N axis and the full-grid index array are one and the
    # same length by convert's contract
    # (SPEC-convert.md § "Sparse land-pixel layout (rev D)":
    # ``land_pixel_id`` has length N).
    assert land_pixel_ids.size == n_p, (land_pixel_ids.size, n_p)
    assert lat.size == n_p and lon.size == n_p and gpi.size == n_p, (
        lat.size,
        lon.size,
        gpi.size,
        n_p,
    )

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
        "n_full_pixels": int(n_full_pixels) if n_full_pixels is not None else n_p,
        "n_land_pixels": int(n_p),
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


def _build_ismn_store_on_grid(
    output_path: Path,
    *,
    seed: int,
    smap_output: Path,
) -> Path:
    """Build the sparse-form ISMN-like comparison zarr on ``smap_output``'s grid.

    Reads the *real* ``convert`` SMAP output at ``smap_output`` and
    mirrors its three coordinate axes byte-for-byte — ``time``,
    ``lat``, ``lon``, ``gpi`` and ``land_pixel_id`` — because
    ``align.reference_driven`` requires the pair's ``lat`` / ``lon``
    arrays to be identical (SPEC-align.md § Public Python Surface,
    ``_check_grid``).

    This replaces the pre-Task-45 approach of hard-coding a 10×10
    (100-pixel) synthetic grid: the ``synthetic`` convert reader is
    deterministic but yields its own N, so the comparison store has
    to be aimed at that grid rather than at an assumed 100 pixels.
    (Aligning a hand-built store on a *different* grid to a convert
    output raises ``ValueError("Reference and comparison must share
    the same lat grid")``; see the Task 40 note in ``tasks/todo.md``.)

    ``soil_moisture`` is the SMAP signal + a per-pixel bias + noise,
    so the kernel has a well-conditioned pair with a known
    systematic difference. Stations are 1:1 with land pixels (one
    station × one network × one depth per N entry), which models the
    trivial ISMN case: per SPEC-convert.md
    § ".q4r/ismn_stations.json" each station × network × depth is its
    own N entry. The row table column order matches the one declared
    in ``_write_sparse_zarr``:
    ``[land_pixel_id, network, depth_m, station_id, lat, lon,
    original_timestamp_index]``.
    """
    root = zarr.open_group(smap_output, mode="r")
    time_ns = np.asarray(root["time"][:], dtype=np.int64)
    lat = np.asarray(root["lat"][:], dtype=np.float64)
    lon = np.asarray(root["lon"][:], dtype=np.float64)
    gpi = np.asarray(root["gpi"][:], dtype=np.int64)
    land_pixel_ids = np.asarray(root["land_pixel_id"][:], dtype=np.int64)
    smap_signal = np.asarray(root["soil_moisture"][:], dtype=np.float64)
    n_p = int(land_pixel_ids.size)

    rng = np.random.default_rng(seed + 1)
    bias = rng.uniform(-0.05, 0.05, size=n_p)
    noise = rng.normal(scale=0.005, size=smap_signal.shape)
    ismn_signal = smap_signal + bias + noise

    stations: list[list] = [
        [
            int(land_pixel_ids[i]),
            "COSMOS",
            0.05,
            f"COSMOS-{i:04d}",
            float(lat[i]),
            float(lon[i]),
            0,  # original_timestamp_index — first observation
        ]
        for i in range(n_p)
    ]

    return _write_sparse_zarr(
        output_path,
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        land_pixel_ids=land_pixel_ids,
        soil_moisture=ismn_signal,
        ismn_stations=stations,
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
    #8, only for ISMN)": the sidecar is *sensor-level* (rev I #12,
    ADR-0044) — two same-band sensors of one station become two rows.
    The columns are
    ``(land_pixel_id, network, depth_from, depth_to, sensor_type,
    station_id, lat, lon, original_timestamp_index)``.

    We build a minimal synthetic ISMN ``data_separate_files_header``
    export under the test's tmp dir (3 stations × 1 sensor,
    deterministic locations inside the test bbox) and invoke the
    real ``next_qa4raster_convert convert`` CLI on the vendored
    ``ismn_stm`` reader. The writer emits ``.q4r/ismn_stations.json``
    for ISMN-shaped outputs and the assertion turns GREEN.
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
        "depth_from",
        "depth_to",
        "sensor_type",
        "station_id",
        "lat",
        "lon",
        "original_timestamp_index",
    ]
    assert data.get("columns") == expected_columns, (
        f"ismn_stations.json columns mismatch: got {data.get('columns')!r}, "
        f"expected {expected_columns!r} per SPEC-convert.md § "
        f"'.q4r/ismn_stations.json' (rev I #12 / ADR-0044)"
    )
    assert data.get("n_stations") == len(data.get("rows", [])), (
        f"ismn_stations.json n_stations={data.get('n_stations')} disagrees "
        f"with row count {len(data.get('rows', []))}"
    )


# ---------------------------------------------------------------------------
# Pipeline test: align + run on sparse-form inputs
# ---------------------------------------------------------------------------


def test_align_grid_equality_passes_on_sparse_form_inputs(tmp_path):
    """``align.reference_driven`` accepts two convert rev D sparse outputs.

    SPEC-align.md § "Note (rev B, per ADR-0031)": after convert
    rev D, every per-dataset output is on the SMAP 9 km
    EASE-Grid 2.0 sparse land-pixel grid, so the grid-equality
    check in ``align`` (``array_equal(lat)`` /
    ``array_equal(lon)``) passes trivially.

    The comparison is a **second real convert invocation** on an
    identical synthetic-reader config: the ``SyntheticReader`` is
    deterministic per seed, so both outputs share the same 5-GPI
    grid and lat/lon arrays — the "both inputs already on the SMAP
    sparse grid" case. (An earlier draft of this test built the
    comparison as a manually-written sparse zarr on the test's
    10×10 bbox; that store sits on a different grid than the
    convert output, so align raised
    ``ValueError("Reference and comparison must share the same lat
    grid")``. Per the task's own resolution the comparison is
    re-aimed at the convert grid via a second convert invocation,
    which also exercises the real rev D writer on both sides.)

    The aligned output must also carry ``.q4r/land_mask.json``
    copied from the reference (SPEC-align.md § "Sparse land-pixel
    form (rev B, per ADR-0031)").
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

    # --- Comparison: second real convert invocation (same synthetic
    #     reader seed → identical 5-GPI grid + lat/lon arrays) ---
    cmp_cfg = tmp_path / "smap_synthetic_cmp.json"
    cmp_output = tmp_path / "smap_synthetic_cmp.zarr"
    _write_smap_synthetic_convert_config(cmp_cfg, cmp_output)
    cmp_proc = _invoke_convert_cli(cmp_cfg)
    assert cmp_proc.returncode == 0, (
        f"comparison convert failed (rc={cmp_proc.returncode}): "
        f"stdout={cmp_proc.stdout} stderr={cmp_proc.stderr}"
    )

    aligned_path = tmp_path / "aligned_sparse.zarr"
    aligned = reference_driven(
        [
            AlignedPair(
                reference=smap_output,
                comparison=cmp_output,
                output=aligned_path,
            ),
        ],
        overwrite=True,
    )

    assert len(aligned) == 1, aligned
    assert Path(aligned[0]) == aligned_path, aligned

    # rev B: the aligned zarr carries the reference's land_mask.json.
    assert (aligned_path / ".q4r" / "land_mask.json").exists(), (
        "aligned zarr is missing .q4r/land_mask.json — SPEC-align.md § "
        "'Sparse land-pixel form (rev B, per ADR-0031)' requires the "
        "aligned zarr to carry the sidecar copied from the reference "
        "convert output."
    )

    sidecar = json.loads((Path(aligned[0]) / ".q4r" / "alignment.json").read_text(encoding="utf-8"))
    assert sidecar["n_matched_rows"] + sidecar["n_unmatched_rows"] == N_TIMESTEPS, (
        f"align invariant broken: n_matched_rows ({sidecar['n_matched_rows']}) "
        f"+ n_unmatched_rows ({sidecar['n_unmatched_rows']}) != T_reference "
        f"({N_TIMESTEPS}) — per SPEC-align.md § Aligned Zarr Shape the sum "
        f"must equal the reference's time axis length."
    )


def test_sparse_e2e_pipeline_full_round_trip(tmp_path):
    """Full sparse-form convert → align → preprocess → rust-core round-trip.

    The Task 36 integration gate (ADR-0031 is ACCEPTED now that this
    passes, including Stage 8's ``run_validation`` ISMN-aggregates
    check). It exercises the entire v2 architecture end to end
    on synthetic data:

        next_qa4raster_convert convert --config smap.json …
        align.reference_driven([AlignedPair(smap, ismn, …)])
        preprocess.apply_transforms(aligned, preprocessed, spec)
        next_qa4raster._native.run(ValidationConfig(…), output)

    Pipeline invariants asserted (per SPEC-ref-tests.md § "4.
    End-to-end pipeline", SPEC-align.md § Aligned Zarr Shape,
    SPEC-preprocess.md § Aligned Zarr Shape, and SPEC-rust-core.md
    § "Sparse land-pixel form"):

    * The convert output is the sparse land-pixel form:
      ``land_pixel_id`` present + ``.q4r/land_mask.json`` sidecar,
      with ``len(land_pixel_id) == N`` and N taken **from convert**,
      not assumed.
    * ``n_matched_rows + n_unmatched_rows == T_reference`` — the
      spec's mandatory invariant on every aligned output.
    * The aligned zarr carries ``.q4r/land_mask.json`` (rev B).
    * ``preprocess.apply_transforms`` preserves the ``(T, N)`` shape
      and the ``reference`` column byte-for-byte, so the kernel sees
      an unchanged layout (SPEC-preprocess.md § Objective).
    * The ``_native.run`` summary reports ``n_pixels == N`` (the
      sparse N axis length convert produced) and
      ``ok_pixels == n_pixels`` — every pixel produces a finite
      pairwise metric on a well-conditioned synthetic dataset.
    * The result zarr carries ``lat`` / ``lon`` / ``gpi`` auxiliary
      arrays of length N, with ``gpi`` holding the **full-grid**
      coordinates from ``land_pixel_id`` (SPEC-rust-core.md
      § "Sparse land-pixel form", ADR-0027).
    * ``run_validation`` on the same sparse pair writes
      ``.q4r/ismn_aggregates.json`` (plus the ``inherits-from``
      pointers) for the ISMN-derived comparison, and the sidecar's
      station table agrees row-for-row with
      ``ResultReader.aggregate_by_station`` — SPEC-analysis-reader.md
      § ISMN re-bucketing config, ADR-0032.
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
    smap_land_pixel_ids = np.asarray(smap_root["land_pixel_id"][:], dtype=np.int64)
    n_land_pixels = int(smap_land_pixel_ids.size)
    assert n_land_pixels > 0, "convert produced an empty sparse N axis"
    assert smap_root["soil_moisture"].shape[1] == n_land_pixels, (
        "the sparse N axis and `land_pixel_id` disagree: "
        f"soil_moisture N={smap_root['soil_moisture'].shape[1]}, "
        f"land_pixel_id len={n_land_pixels}"
    )

    # The synthetic reader's placeholder land mask is contiguous, so
    # `land_pixel_id` would equal the sparse positions and the
    # full-grid assertions below would be vacuous. Implant a gapped
    # mask (the shape a real SMAP land mask has) and keep the
    # convert-produced `gpi` (= sparse positions) as a control.
    smap_gpi = np.asarray(smap_root["gpi"][:], dtype=np.int64)
    smap_land_pixel_ids = _implant_noncontiguous_land_mask(smap_output, seed=SEED)
    assert not np.array_equal(smap_gpi, smap_land_pixel_ids), (
        "fixture is degenerate: the implanted land_pixel_id still equals the "
        "sparse-position gpi, so the full-grid assertions would prove nothing"
    )

    # --- Stage 3: alignable ISMN-like sparse zarr on convert's grid ---
    # Built by hand because the vendored ``ismn_stm`` reader needs
    # real STM files on disk (test 3 covers the real ISMN convert
    # path + its ``.q4r/ismn_stations.json`` sidecar). The store
    # mirrors convert rev D's sparse layout exactly, and — critically
    # — reuses convert's own time / lat / lon / gpi / land_pixel_id
    # arrays, because align requires byte-identical lat/lon across
    # the pair. A hand-built store on an *assumed* grid cannot work:
    # the synthetic reader's N is its own.
    ismn_output = _build_ismn_store_on_grid(
        tmp_path / "ismn_sparse.zarr",
        seed=SEED,
        smap_output=smap_output,
    )
    ismn_stations = json.loads(
        (ismn_output / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8")
    )
    assert len(ismn_stations["rows"]) == n_land_pixels, (
        f"ISMN station table has {len(ismn_stations['rows'])} rows, "
        f"expected one per sparse N entry ({n_land_pixels})"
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
    assert (aligned_path / ".q4r" / "land_mask.json").exists(), (
        "aligned zarr is missing .q4r/land_mask.json — SPEC-align.md § "
        "'Sparse land-pixel form (rev B, per ADR-0031)' requires the "
        "aligned zarr to carry the sidecar copied from the reference "
        "convert output."
    )
    aligned_sidecar = json.loads(
        (aligned[0] / ".q4r" / "alignment.json").read_text(encoding="utf-8")
    )
    assert aligned_sidecar["n_matched_rows"] + aligned_sidecar["n_unmatched_rows"] == N_TIMESTEPS, (
        f"align invariant broken: n_matched_rows ({aligned_sidecar['n_matched_rows']}) "
        f"+ n_unmatched_rows ({aligned_sidecar['n_unmatched_rows']}) != "
        f"T_reference ({N_TIMESTEPS}) — SPEC-align.md § Aligned Zarr Shape "
        f"requires the sum to equal the reference's time axis length."
    )

    # --- Stage 5: preprocess the aligned pair (both transforms) ---
    # Per SPEC-preprocess.md § Objective the output has the same
    # (T, N) shape and a byte-identical `reference` column, so the
    # kernel is not re-instrumented by this stage.
    preprocessed_path = tmp_path / "preprocessed_sparse.zarr"
    apply_transforms(
        aligned_path,
        preprocessed_path,
        PreprocessSpec(
            cdf_match=CdfMatchSpec(
                enabled=True,
                training_period=TRAINING_PERIOD,
            ),
        ),
    )
    aligned_root = zarr.open_group(aligned_path, mode="r")
    pre_root = zarr.open_group(preprocessed_path, mode="r")
    for name in ("time", "lat", "lon", "gpi", "reference", "comparison"):
        assert pre_root[name].shape == aligned_root[name].shape, (
            f"preprocess changed the `{name}` shape: "
            f"{pre_root[name].shape} != {aligned_root[name].shape} "
            f"(SPEC-preprocess.md § Objective requires an identical "
            f"(T, N) layout)"
        )
    np.testing.assert_array_equal(
        np.asarray(pre_root["reference"][:]),
        np.asarray(aligned_root["reference"][:]),
        err_msg=(
            "preprocess must leave `reference` byte-identical — "
            "only `comparison`'s values are transformed "
            "(SPEC-preprocess.md § Aligned Zarr Shape)"
        ),
    )
    preprocess_sidecar = json.loads(
        (preprocessed_path / ".q4r" / "preprocess.json").read_text(encoding="utf-8")
    )
    assert [t["type"] for t in preprocess_sidecar["transforms_applied"]] == ["cdf_match"], (
        preprocess_sidecar["transforms_applied"]
    )

    # The sparse→full-grid mapping must survive preprocess, exactly as
    # it survives align (SPEC-align.md § "Sparse land-pixel form (rev B,
    # per ADR-0031)"). `rust-core` reads `.q4r/land_mask.json` from
    # *its* input store — which is the preprocessed store, not the
    # aligned one — so a dropped sidecar silently reverts the result
    # zarr's auxiliary coordinates to sparse positions.
    assert (preprocessed_path / ".q4r" / "land_mask.json").exists(), (
        "preprocessed zarr is missing .q4r/land_mask.json — preprocess must "
        "carry the input aligned zarr's land_mask sidecar forward (mirroring "
        "align rev B), otherwise rust-core cannot emit the result zarr's "
        "full-grid auxiliary coordinates (ADR-0027 / ADR-0031)."
    )
    preprocessed_land_mask = json.loads(
        (preprocessed_path / ".q4r" / "land_mask.json").read_text(encoding="utf-8")
    )
    assert preprocessed_land_mask["land_pixel_ids"] == smap_land_pixel_ids.tolist(), (
        "the land_mask sidecar carried through preprocess does not match the aligned zarr's mapping"
    )

    # --- Stage 6: run the metric kernel on the preprocessed zarr ---
    result_path = tmp_path / "result_sparse.zarr"
    summary = native_run(
        ValidationConfig(
            reference=DatasetRef(str(preprocessed_path), "reference"),
            comparisons=[DatasetRef(str(preprocessed_path), "comparison")],
            scope=MetricScope.PAIRWISE,
        ),
        result_path,
    )
    assert summary.n_pixels == n_land_pixels, (
        f"_native.run summary n_pixels={summary.n_pixels}, expected "
        f"{n_land_pixels} (the sparse-form N axis length convert produced)"
    )
    assert summary.ok_pixels == n_land_pixels, (
        f"_native.run summary ok_pixels={summary.ok_pixels}, expected "
        f"{n_land_pixels} (every pixel must produce a finite pairwise "
        f"metric on the well-conditioned synthetic dataset). "
        f"error_pixels={summary.error_pixels}."
    )

    # --- Stage 7: the result zarr carries full-grid aux coordinates ---
    # SPEC-rust-core.md § "Sparse land-pixel form (rev per ADR-0031)":
    # when the input carries `.q4r/land_mask.json`, the per-pixel
    # full-grid coordinates are emitted in the result's auxiliary
    # arrays (ADR-0027 pins that lat/lon/gpi exist at all).
    result_root = zarr.open_group(result_path, mode="r")
    for name in ("lat", "lon", "gpi"):
        assert name in result_root.array_keys(), (
            f"result zarr is missing the `{name}` auxiliary array — "
            f"ADR-0027 / SPEC-rust-core.md § 'Sparse land-pixel form' "
            f"require lat/lon/gpi in the result store."
        )
        assert int(result_root[name].shape[0]) == n_land_pixels, (
            f"result `{name}` length {result_root[name].shape[0]} != sparse N {n_land_pixels}"
        )
    np.testing.assert_array_equal(
        np.asarray(result_root["gpi"][:], dtype=np.int64),
        smap_land_pixel_ids,
        err_msg=(
            "the result zarr's `gpi` must hold the FULL-GRID "
            "`land_pixel_id` coordinates, not the 0..N-1 sparse "
            "positions — SPEC-rust-core.md § 'Sparse land-pixel form "
            "(rev per ADR-0031)'."
        ),
    )

    # --- Stage 8: the ISMN aggregates sidecar, post ADR-0050 ---
    # Task 45 acceptance criterion 4, on the sparse form. The shape of
    # the assertion is unchanged: driving the user-facing orchestration
    # function must yield a store whose station table is the one the
    # reader re-buckets (SPEC-analysis-reader.md § ISMN re-bucketing
    # config; ADR-0032 locates the station table through the
    # `inherits-from` chain instead of copying it).
    #
    # What ADR-0050 changed is *who* writes the sidecar. `run_validation`
    # no longer does — producing the tables required `ResultReader`, and
    # that back-edge would have survived extracting the reader into
    # `next_qa4raster_analysis`. So this gate now runs the pipeline and
    # the analysis package in sequence, which is also the only place the
    # seam between them ("a pipeline-produced store is a store the
    # analysis package can annotate") can be checked at all.
    orchestrated = tmp_path / "orchestrated_sparse.zarr"
    orchestrated_result = run_validation(
        {
            "version": 1,
            "reference": {
                "short_name": "smap",
                "dataset_zarr": str(smap_output),
                "variable": "soil_moisture",
            },
            "comparisons": [
                {
                    "short_name": "ismn",
                    "dataset_zarr": str(ismn_output),
                    "variable": "soil_moisture",
                }
            ],
            "ismn_aggregate_by": ["station", "pixel"],
            "output": str(orchestrated),
        },
        orchestrated,
    )

    # The pipeline must NOT write it any more — that absence is the
    # contract ADR-0050 bought, and asserting only the positive case
    # would let a regression reintroduce the dependency silently.
    aggregates_path = orchestrated / ".q4r" / "ismn_aggregates.json"
    assert not aggregates_path.exists(), (
        "run_validation wrote .q4r/ismn_aggregates.json — the producer moved "
        "to next_qa4raster_analysis.write_ismn_aggregates per ADR-0050, and "
        "reintroducing it here re-creates the pipeline -> analysis dependency."
    )

    analysis = pytest.importorskip(
        "next_qa4raster_analysis",
        reason="ADR-0050: next_qa4raster_analysis not installed; "
        "the post-hoc sidecar producer cannot be exercised",
    )
    aggregates_path = analysis.write_ismn_aggregates(
        orchestrated,
        ["station", "pixel"],
        short_names={0: "ismn"},
        summary=orchestrated_result.summary,
    )
    assert aggregates_path is not None, (
        "write_ismn_aggregates wrote nothing for an ISMN-derived comparison "
        "on the sparse form — SPEC-analysis-reader.md § ISMN re-bucketing "
        "config (Task 45 acceptance criterion 4)."
    )

    aggregates = json.loads(aggregates_path.read_text(encoding="utf-8"))
    assert aggregates["version"] == 1
    assert [c["index"] for c in aggregates["comparisons"]] == [0]
    metrics = aggregates["comparisons"][0]["metrics"]
    assert [m["metric"] for m in metrics] == sorted(m["metric"] for m in metrics)
    for entry in metrics:
        assert set(entry["aggregates"]) == {"station", "pixel"}, entry
    station_sidecar = metrics[0]["aggregates"]["station"]
    station_frame = analysis.ResultReader(
        orchestrated, orchestrated_result.summary
    ).aggregate_by_station(metrics[0]["metric"])
    assert station_sidecar["columns"] == [
        "land_pixel_id",
        "network",
        "depth_from",
        "depth_to",
        "sensor_type",
        "station_id",
        "mean",
        "std",
        "count",
        "n_nan",
    ]
    assert len(station_sidecar["records"]) == len(station_frame) == n_land_pixels, (
        "the sidecar's station table and ResultReader.aggregate_by_station must "
        "agree row-for-row on the sparse form"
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
            # The synthetic stations sit at ~(12.5N, 112.5E) — the South
            # China Sea, i.e. hundreds of km from any M09 land pixel. The
            # reader snaps each station onto the frozen SMAP-derived land
            # set (SPEC-convert.md rev F) and treats "no pixel within the
            # radius" as a hard error, because silently inventing an id
            # would surface later as an `align` grid mismatch. This
            # fixture only exercises the ``ismn_stations.json`` sidecar
            # shape, so widen the radius rather than weaken the default.
            "reader_options": {"land_snap_radius_km": 5000.0},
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
