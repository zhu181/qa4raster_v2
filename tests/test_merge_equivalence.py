r"""A merged store drives ``align`` + ``validate`` identically to a one-shot convert.

Task 77 (``tasks/todo.md``) acceptance criterion 3: "An ``align`` +
``validate`` run against the merged store produces a result identical to
the same run against the one-shot store."

This is the *root* tree's half of Task 77's proof. The convert package's
own suite proves the stores themselves are file-for-file identical
(``tools/convert/tests/test_merge.py`` § "One-shot equivalence"); this
module proves the consequence the campaign actually depends on — that the
downstream pipeline cannot tell the two stores apart.

Everything here is the **real** path, in subprocesses, following the
precedent set by ``tests/align/test_sparse_grid_equality.py`` and
``crates/ref-tests/python/test_sparse_e2e.py``:

* the real ``next_qa4raster_convert convert`` CLI builds the stores,
* the real ``next_qa4raster_convert merge`` CLI joins the halves,
* the real ``next_qa4raster.align`` + ``_native.run`` pipeline
  (``run_validation``) consumes them.

Why a CSV fixture rather than the ``synthetic`` reader: the synthetic
reader generates each window *relative to its own length*
(``np.linspace(0, 4*pi, t_len)``), so converting two halves of a window
does not reproduce the one-shot values and the equivalence claim would be
untestable through it. A CSV's values are a function of the absolute
timestamp, which is what every campaign product satisfies — and what the
merge contract is about.

Run: ``pytest tests/test_merge_equivalence.py``
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
import pytest
import zarr

REPO_ROOT = Path(__file__).resolve().parents[1]

#: The convert CLI lives in ``tools/convert/src`` and is not on the root
#: suite's path (the root project does not depend on it), so subprocess
#: invocations pass it explicitly — same as the ref-tests and align
#: suites.
_CONVERT_ENV = {**os.environ, "PYTHONPATH": "tools/convert/src"}

#: 2020-01-01..2020-01-12 daily, two stations.
_N_DAYS = 12
_SPLIT_DAY = 6
_STATIONS = (("10", 12.5, 45.0), ("11", 12.7, 45.2))
_CHUNK_HINT_PIXELS = 256


def _has_native() -> bool:
    """``True`` iff the compiled ``_native`` extension is importable."""
    try:
        import next_qa4raster._native  # noqa: F401

        return True
    except ImportError:
        return False


pytestmark = pytest.mark.skipif(
    not _has_native(),
    reason="the align/validate leg needs the compiled _native extension (maturin develop)",
)


@pytest.fixture
def tmp_path():
    r"""A plain ``$TEMP/q4r_merge_equiv_<uuid>`` dir the sandbox will allow.

    The root ``tests/`` tree has no top-level ``conftest.py``, and pytest's
    own basetemp sweep is denied under the agent sandbox (it
    ``os.scandir``\s a directory the harness restricts). The subpackage
    suites each override ``tmp_path`` for the same reason; this module
    does it locally rather than adding a shared conftest for one file.
    """
    base = Path(os.environ.get("TEMP", ".")) / f"q4r_merge_equiv_{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    yield base


# ---------------------------------------------------------------------------
# Fixtures: real convert + merge CLI invocations
# ---------------------------------------------------------------------------


def _write_csv(path: Path, *, offset: float, drift: float) -> Path:
    """Write a daily two-station CSV whose values depend on the absolute day.

    ``offset`` shifts the level and ``drift`` the day-to-day trend, so the
    "comparison" store is a different series on the *same* grid and time
    axis — a non-trivial validation pair.
    """
    rows = [["gpi", "time", "lon", "lat", "soil_moisture"]]
    for day in range(_N_DAYS):
        stamp = f"2020-01-{day + 1:02d}"
        for station, lon, lat in _STATIONS:
            value = 0.3 + offset + 0.04 * day + drift * (int(station) - 10)
            rows.append([station, stamp, str(lon), str(lat), f"{value:.6f}"])
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    return path


def _write_convert_config(path: Path, *, csv_path: Path, output: Path, window: tuple[str, str]):
    config = {
        "dataset": {
            "short_name": "csv_equiv",
            "reader": "csv_stations",
            "storage_path": str(csv_path),
            "variable": {"short_name": "soil_moisture"},
            "bbox": [-90.0, -180.0, 90.0, 180.0],
        },
        "time_range": list(window),
        "chunk_hint_pixels": _CHUNK_HINT_PIXELS,
        "idempotency": "off",
        "output": str(output),
    }
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path


def _run_cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "next_qa4raster_convert", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO_ROOT),
        env=_CONVERT_ENV,
    )


def _convert(cfg_path: Path) -> None:
    proc = _run_cli(["convert", "--config", str(cfg_path)])
    assert proc.returncode == 0, (
        f"convert failed (rc={proc.returncode}) for {cfg_path}:\n"
        f"stdout={proc.stdout}\nstderr={proc.stderr}"
    )


def _build_stores(tmp_path: Path) -> dict[str, Path]:
    """Convert the full window, both halves, and a comparison — via the CLI.

    The halves are handed to the merge in **reverse** chronological order
    so this leg also exercises input-order canonicalisation
    (acceptance criterion 5) rather than assuming it.
    """
    reference_csv = _write_csv(tmp_path / "reference.csv", offset=0.0, drift=0.01)
    comparison_csv = _write_csv(tmp_path / "comparison.csv", offset=0.25, drift=-0.02)
    stores = {
        "one_shot": tmp_path / "one_shot.zarr",
        "half_a": tmp_path / "half_a.zarr",
        "half_b": tmp_path / "half_b.zarr",
        "comparison": tmp_path / "comparison.zarr",
    }
    first = "2020-01-01"
    split = f"2020-01-{_SPLIT_DAY + 1:02d}"
    last = f"2020-01-{_N_DAYS:02d}"

    for name, (csv_path, window) in {
        "one_shot": (reference_csv, (first, last)),
        "half_a": (reference_csv, (first, split)),
        "half_b": (reference_csv, (f"2020-01-{_SPLIT_DAY + 2:02d}", last)),
        "comparison": (comparison_csv, (first, last)),
    }.items():
        cfg = _write_convert_config(
            tmp_path / f"{name}.json",
            csv_path=csv_path,
            output=stores[name],
            window=window,
        )
        _convert(cfg)

    merge_cfg = tmp_path / "merge.json"
    merge_cfg.write_text(
        json.dumps(
            {
                "version": 1,
                # Deliberately newest-first: resolution must canonicalise.
                "inputs": [str(stores["half_b"]), str(stores["half_a"])],
                "output": str(tmp_path / "merged.zarr"),
                "chunk_hint_pixels": _CHUNK_HINT_PIXELS,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    proc = _run_cli(["merge", "--config", str(merge_cfg)])
    assert proc.returncode == 0, (
        f"merge failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    stores["merged"] = tmp_path / "merged.zarr"
    return stores


def _arrays(path: Path) -> dict[str, np.ndarray]:
    group = zarr.open_group(path, mode="r")
    return {name: np.asarray(group[name][:]) for name in sorted(group.array_keys())}


# ---------------------------------------------------------------------------
# The store-level claim, through the CLI
# ---------------------------------------------------------------------------


def test_cli_merged_store_matches_the_cli_one_shot_store(tmp_path):
    """The two stores agree on every array and on the declared chunk hint.

    The convert package's suite proves this file-for-file in-process; this
    leg re-establishes it through the two CLIs, so the align/validate
    comparison below is genuinely between a merge output and a one-shot
    output rather than between two things a test helper built.
    """
    stores = _build_stores(tmp_path)
    one_shot, merged = _arrays(stores["one_shot"]), _arrays(stores["merged"])

    assert sorted(one_shot) == sorted(merged)
    assert "land_pixel_id" in merged, "expected the sparse form"
    for name, values in one_shot.items():
        np.testing.assert_array_equal(values, merged[name], err_msg=f"{name} differs")

    assert (stores["one_shot"] / ".q4r" / "chunk_hint.json").read_bytes() == (
        stores["merged"] / ".q4r" / "chunk_hint.json"
    ).read_bytes()

    left = zarr.open_group(stores["one_shot"], mode="r")
    right = zarr.open_group(stores["merged"], mode="r")
    for name in one_shot:
        assert left[name].metadata.chunks == right[name].metadata.chunks, (
            f"{name}: chunk shapes differ between one-shot and merged stores"
        )


# ---------------------------------------------------------------------------
# The pipeline claim (acceptance criterion 3)
# ---------------------------------------------------------------------------


def _validate(reference: Path, comparison: Path, out_dir: Path) -> tuple[Path, Path]:
    """Run the real pipeline and return ``(result_zarr, aligned_zarr)``."""
    from next_qa4raster.pipeline import run_validation

    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / "result.zarr"
    config = {
        "version": 1,
        "reference": {
            "short_name": "ref",
            "dataset_zarr": str(reference),
            "variable": "soil_moisture",
        },
        "comparisons": [
            {
                "short_name": "cmp",
                "dataset_zarr": str(comparison),
                "variable": "soil_moisture",
                "window_hours": 12.0,
            },
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "bias", "rmsd"],
            "tcol": False,
            "stability": False,
        },
        "output": str(output),
    }
    result = run_validation(config, output)
    aligned = out_dir / "result_aligned" / "ref_vs_cmp.zarr"
    assert aligned.exists(), f"expected the aligned store at {aligned}"
    return result.output_zarr, aligned


def test_merged_and_one_shot_stores_validate_identically(tmp_path):
    """AC 3: align + validate cannot tell the merged store from the one-shot.

    Compares the full result store (every metric array) and the aligned
    store (every paired array plus the carried ``land_mask.json``). The
    vacuity guard matters as much as the equality: a pipeline that
    produced no metric array, or an all-NaN one, would otherwise satisfy
    "the two runs agree" trivially.
    """
    stores = _build_stores(tmp_path)

    merged_result, merged_aligned = _validate(
        stores["merged"], stores["comparison"], tmp_path / "run_merged"
    )
    one_shot_result, one_shot_aligned = _validate(
        stores["one_shot"], stores["comparison"], tmp_path / "run_one_shot"
    )

    merged_arrays = _arrays(merged_result)
    one_shot_arrays = _arrays(one_shot_result)
    assert sorted(merged_arrays) == sorted(one_shot_arrays)
    assert merged_arrays, "the kernel wrote no arrays — the comparison would be vacuous"

    # Kernel naming convention is `pairwise_<cmp>_<metric>`, e.g.
    # `pairwise_cmp0_pearson_r`; the store also carries the aux
    # `gpi`/`lat`/`lon` arrays, which are compared with everything else.
    metric_arrays = [n for n in merged_arrays if n.startswith("pairwise_")]
    assert metric_arrays, f"no metric arrays in the result store: {sorted(merged_arrays)}"
    for name in metric_arrays:
        values = merged_arrays[name]
        assert values.size, f"{name} is empty"
        assert np.isfinite(values).any(), f"{name} is entirely non-finite: {values!r}"

    for name, values in one_shot_arrays.items():
        np.testing.assert_array_equal(
            values, merged_arrays[name], err_msg=f"result array {name} differs"
        )

    # The aligned store is where the sparse sidecars a merge carries
    # forward actually reach the pipeline, so check it too.
    aligned_merged = _arrays(merged_aligned)
    aligned_one_shot = _arrays(one_shot_aligned)
    assert sorted(aligned_merged) == sorted(aligned_one_shot)
    for name, values in aligned_one_shot.items():
        np.testing.assert_array_equal(
            values, aligned_merged[name], err_msg=f"aligned array {name} differs"
        )
    assert (merged_aligned / ".q4r" / "land_mask.json").read_bytes() == (
        one_shot_aligned / ".q4r" / "land_mask.json"
    ).read_bytes(), "the carried land_mask.json did not reach the aligned store intact"


def test_the_pipeline_result_depends_on_the_store_it_reads(tmp_path):
    """The negative control for the leg above.

    Merging a window with a missing day must change the metrics the kernel
    reports. Without this, the equality assertions in
    ``test_merged_and_one_shot_stores_validate_identically`` could hold
    because ``run_validation`` ignores its input — which is exactly the
    failure mode a "compare nothing" test would hide.
    """
    stores = _build_stores(tmp_path)

    # Same halves, but the first ends a day earlier: a genuine hole.
    reference_csv = tmp_path / "reference.csv"
    gapped_a = tmp_path / "gap_a.zarr"
    gapped_b = tmp_path / "gap_b.zarr"
    _convert(
        _write_convert_config(
            tmp_path / "gap_a.json",
            csv_path=reference_csv,
            output=gapped_a,
            window=("2020-01-01", "2020-01-05"),
        )
    )
    _convert(
        _write_convert_config(
            tmp_path / "gap_b.json",
            csv_path=reference_csv,
            output=gapped_b,
            window=("2020-01-07", "2020-01-12"),
        )
    )
    gap_cfg = tmp_path / "gap_merge.json"
    gap_cfg.write_text(
        json.dumps(
            {
                "version": 1,
                "inputs": [str(gapped_a), str(gapped_b)],
                "output": str(tmp_path / "gapped.zarr"),
                "chunk_hint_pixels": _CHUNK_HINT_PIXELS,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    proc = _run_cli(["merge", "--config", str(gap_cfg)])
    assert proc.returncode == 0, proc.stderr

    merged_result, _ = _validate(stores["merged"], stores["comparison"], tmp_path / "run_merged")
    gapped_result, _ = _validate(
        tmp_path / "gapped.zarr", stores["comparison"], tmp_path / "run_gapped"
    )

    merged_arrays = _arrays(merged_result)
    gapped_arrays = _arrays(gapped_result)
    assert sorted(merged_arrays) == sorted(gapped_arrays)
    metric_arrays = [n for n in merged_arrays if n.startswith("pairwise_")]
    assert metric_arrays, sorted(merged_arrays)
    differing = [
        name
        for name in metric_arrays
        if not np.array_equal(merged_arrays[name], gapped_arrays[name])
    ]
    assert differing, (
        "dropping a day from the merged window left every metric array unchanged — "
        "the equivalence comparison above proves nothing"
    )
