"""Partial-success behavior for ``align.reference_driven``.

Task 13 (align ``reference_driven`` + writer + integration) acceptance
criterion (SPEC-align.md Resolved Decisions OQ1 + § Public Python
Surface):

- If ``reference_driven`` is given N pairs and pair K fails
  partway, the function returns the list of successfully written
  outputs (the K-1 outputs written before the failure) and raises
  with ``partial_outputs`` attached listing them.
- The already-written outputs are left in place.
- The failed pair's output must not exist (atomic write contract).

The contract is verified by injecting a deliberately-broken second
pair (mismatched lat grid → ``ValueError`` from
``align_one_pair``) after a successful first pair.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster.align import AlignedPair, reference_driven


def _ref_time():
    return np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )


def _make_cmp_with_lat(tmp_path: Path, time_cmp, lat: np.ndarray, suffix: str = "") -> Path:
    """Build a comparison zarr with a caller-supplied lat array.

    The path is namespaced with ``suffix`` so two fixtures in the
    same test don't collide on the hardcoded name ``cmp.zarr``
    (which would let the second call overwrite the first).
    """
    cmp_path = tmp_path / f"cmp{suffix}.zarr"
    g = zarr.open_group(cmp_path, mode="w", zarr_format=3)
    g.create_array(
        "time",
        data=time_cmp,
        chunks=(time_cmp.shape[0],),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    g.create_array("lat", data=lat, chunks=(lat.shape[0],))
    g.create_array("lon", data=np.array([-10.0, 0.0, 10.0], dtype=np.float64), chunks=(3,))
    g.create_array("gpi", data=np.array([1, 2, 3], dtype=np.int64), chunks=(3,))
    g.create_array(
        "soil_moisture",
        data=np.ones((time_cmp.shape[0], 3), dtype=np.float64),
        chunks=(3, 3),
    )
    return cmp_path


def test_partial_success_returns_partial_outputs_attr(build_tiny_synthetic, tmp_path):
    """Two pairs, second has mismatched lat → ``RuntimeError`` raised,
    ``partial_outputs`` contains the first pair's output path, and
    that path exists on disk. The bad pair's output must not exist."""
    time_ref = _ref_time()
    time_cmp = time_ref.copy()
    ref, cmp_good, _, _ = build_tiny_synthetic(time_ref, time_cmp)

    # First pair — will succeed.
    out_good = tmp_path / "out_good.zarr"
    pair_good = AlignedPair(reference=ref, comparison=cmp_good, output=out_good)

    # Second pair — lat grid divergent from reference.
    cmp_bad = _make_cmp_with_lat(
        tmp_path, time_cmp, np.array([11.0, 21.0, 31.0], dtype=np.float64), suffix="_bad"
    )
    out_bad = tmp_path / "out_bad.zarr"
    pair_bad = AlignedPair(reference=ref, comparison=cmp_bad, output=out_bad)

    with pytest.raises(RuntimeError) as excinfo:
        reference_driven([pair_good, pair_bad])

    assert hasattr(excinfo.value, "partial_outputs")
    assert list(excinfo.value.partial_outputs) == [out_good]
    assert out_good.exists()
    assert not out_bad.exists()


def test_partial_success_continues_to_run_remaining_pairs_when_skipped(
    build_tiny_synthetic, tmp_path
):
    """If the first pair's output already exists, it does not fail and
    the second pair runs normally. Both end up in the returned list —
    partial_success has nothing to attach because no failure occurred."""
    time_ref = _ref_time()
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out0 = tmp_path / "out0.zarr"
    out1 = tmp_path / "out1.zarr"
    pair0 = AlignedPair(reference=ref, comparison=cmp, output=out0)
    pair1 = AlignedPair(reference=ref, comparison=cmp, output=out1)

    # First call writes pair0.
    reference_driven([pair0])
    # Second call has pair0 (skip) and pair1 (write). No failure.
    written = reference_driven([pair0, pair1])
    assert written == [out0, out1]


def test_partial_success_first_pair_fails_leaves_nothing_written(build_tiny_synthetic, tmp_path):
    """When the very first pair fails, ``partial_outputs`` is empty.
    The exception is still ``RuntimeError`` so callers can rely on the
    type uniformly."""
    time_ref = _ref_time()
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    cmp_bad = _make_cmp_with_lat(
        tmp_path, time_cmp, np.array([11.0, 21.0, 31.0], dtype=np.float64), suffix="_first"
    )
    out_bad = tmp_path / "out_bad.zarr"
    pair_bad = AlignedPair(reference=ref, comparison=cmp_bad, output=out_bad)

    with pytest.raises(RuntimeError) as excinfo:
        reference_driven([pair_bad])

    assert list(excinfo.value.partial_outputs) == []
    assert not out_bad.exists()


def test_partial_success_third_pair_fails_leaves_two_outputs(build_tiny_synthetic, tmp_path):
    """Three pairs; third pair fails. ``partial_outputs`` lists the
    first two; the failed third's output does not exist."""
    time_ref = _ref_time()
    time_cmp = time_ref.copy()
    ref, cmp_good, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out0 = tmp_path / "out0.zarr"
    out1 = tmp_path / "out1.zarr"
    pair0 = AlignedPair(reference=ref, comparison=cmp_good, output=out0)
    pair1 = AlignedPair(reference=ref, comparison=cmp_good, output=out1)
    cmp_bad = _make_cmp_with_lat(
        tmp_path, time_cmp, np.array([11.0, 21.0, 31.0], dtype=np.float64), suffix="_third"
    )
    out_bad = tmp_path / "out_bad.zarr"
    pair_bad = AlignedPair(reference=ref, comparison=cmp_bad, output=out_bad)

    with pytest.raises(RuntimeError) as excinfo:
        reference_driven([pair0, pair1, pair_bad])

    assert list(excinfo.value.partial_outputs) == [out0, out1]
    assert out0.exists() and out1.exists()
    assert not out_bad.exists()
