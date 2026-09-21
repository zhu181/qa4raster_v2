"""Integration tests for ``align.reference_driven``.

Task 13 (align ``reference_driven`` + writer + integration) acceptance
criterion (SPEC-align.md § Public Python Surface):

- ``reference_driven(pairs, *, overwrite=False)`` produces one
  pair-aligned zarr per pair, atomic (tmp + rename).
- Each output contains ``time``, ``lat``, ``lon``, ``gpi``,
  ``reference``, ``comparison``, optional ``comparison_flag``,
  ``.q4r/alignment.json``, ``.q4r/inherits-from/{reference,comparison}.txt``.
- ``n_matched_rows + n_unmatched_rows == T_reference`` (invariant;
  SPEC-align.md § Success Criteria 3).
- Skip-if-exists unless ``overwrite=True``.
- Returns ``list[Path]`` of outputs actually written, in input order.

The cross-tool smoke (``cargo test -p rust-core --test
cross_format_smoke`` against an aligned zarr) lives in the Task 13
verification checklist but is run by hand here; the integration
tests assert the *Python* side opens the output back through
``zarr-python`` (the spec's open-in-zarr-python requirement).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import numpy as np
import pytest
import zarr

from next_qa4raster.align import AlignedPair, reference_driven
from tests.align.conftest import read_alignment_json

# ---------------------------------------------------------------------------
# reference_driven basics
# ---------------------------------------------------------------------------


def test_reference_driven_is_public_symbol():
    """``reference_driven`` is a public symbol on the ``align`` package
    (SPEC-align.md § Public Python Surface)."""
    import next_qa4raster.align as align_mod

    assert hasattr(align_mod, "reference_driven")
    assert callable(align_mod.reference_driven)


def test_reference_driven_writes_one_output_per_pair(build_tiny_synthetic, tmp_path):
    """One ``AlignedPair`` per call → one output zarr returned."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)

    pair = AlignedPair(
        reference=ref,
        comparison=cmp,
        output=tmp_path / "aligned.zarr",
    )
    written = reference_driven([pair])

    assert written == [pair.output]
    assert pair.output.exists()
    g = zarr.open_group(pair.output, mode="r")
    # All SPEC § Aligned Zarr Shape arrays present.
    assert {"time", "lat", "lon", "gpi", "reference", "comparison"} <= set(g.array_keys())


def test_reference_driven_handles_three_pairs_in_order(build_tiny_synthetic, tmp_path):
    """Three pairs → three outputs returned in input order."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    # Three independent comparison stores sharing the ref grid.
    pairs = []
    for k in range(3):
        cmp_path = tmp_path / f"cmp_{k}.zarr"
        # Reuse the build_tiny_synthetic factory with a single
        # ref shared across all three; the factory builds the ref
        # afresh so we need three separate ref zarrs that share
        # values. Build by hand using _make_zarr-equivalent calls.
        from tests.align.conftest import _make_zarr  # type: ignore[attr-defined]

        _make_zarr(
            cmp_path,
            time_ns=time_cmp,
            lat=np.array([10.0, 20.0, 30.0], dtype=np.float64),
            lon=np.array([-10.0, 0.0, 10.0], dtype=np.float64),
            gpi=np.array([1, 2, 3], dtype=np.int64),
            values=np.full((time_cmp.shape[0], 3), 2.0 + k, dtype=np.float64),
        )
        pairs.append(
            AlignedPair(
                reference=ref,
                comparison=cmp_path,
                output=tmp_path / f"out_{k}.zarr",
            )
        )

    written = reference_driven(pairs)

    assert written == [p.output for p in pairs]
    for p in pairs:
        assert p.output.exists()
        info = read_alignment_json(p.output)
        assert info["n_reference_timesteps"] == 3
        assert info["n_matched_rows"] == 3
        assert info["n_unmatched_rows"] == 0


# ---------------------------------------------------------------------------
# Skip-if-exists + overwrite
# ---------------------------------------------------------------------------


def test_reference_driven_skips_existing_output_by_default(build_tiny_synthetic, tmp_path):
    """When the output already exists and ``overwrite=False``, the pair
    is skipped — no rewrite, no error, and the existing store is
    unchanged. Verified by stamping an out-of-band file inside the
    output dir and confirming it survives the second call."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"
    pair = AlignedPair(reference=ref, comparison=cmp, output=out)

    # First call writes.
    reference_driven([pair])
    assert out.exists()
    stamp = out / "stamp.txt"
    stamp.write_text("first-call", encoding="utf-8")

    # Second call without overwrite: same output, stamp survives.
    reference_driven([pair])
    assert stamp.read_text(encoding="utf-8") == "first-call"


def test_reference_driven_overwrite_rewrites_output(build_tiny_synthetic, tmp_path):
    """``overwrite=True`` re-runs the write and replaces the prior store."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"
    pair = AlignedPair(reference=ref, comparison=cmp, output=out)

    reference_driven([pair])
    stamp = out / "stamp.txt"
    stamp.write_text("first-call", encoding="utf-8")

    # overwrite=True: prior stamp inside the store dir is removed
    # by the atomic-write helper (the old store moves aside to
    # `.old` and is deleted after the new one is published).
    written = reference_driven([pair], overwrite=True)
    assert written == [out]
    assert not stamp.exists()


# ---------------------------------------------------------------------------
# Error surfaces
# ---------------------------------------------------------------------------


def test_reference_driven_missing_reference_raises_runtime_error(tmp_path):
    """A pair whose reference path does not exist raises
    ``RuntimeError`` with ``FileNotFoundError`` chained as the
    ``__cause__`` (SPEC-align.md § Public Python Surface —
    ``RuntimeError`` is the documented failure type; the original
    ``FileNotFoundError`` is preserved via ``__cause__``)."""
    pair = AlignedPair(
        reference=tmp_path / "no_such_ref.zarr",
        comparison=tmp_path / "no_such_cmp.zarr",
        output=tmp_path / "out.zarr",
    )
    with pytest.raises(RuntimeError) as excinfo:
        reference_driven([pair])
    assert isinstance(excinfo.value.__cause__, FileNotFoundError)
    assert list(excinfo.value.partial_outputs) == []


def test_reference_driven_grid_mismatch_raises_runtime_error_with_cause(
    build_tiny_synthetic, tmp_path
):
    """A pair with mismatched grids raises ``RuntimeError`` whose
    ``__cause__`` is the underlying ``ValueError`` (SPEC-align.md
    § Public Python Surface — RuntimeError on write failure, with
    the original exception chained for debuggability).

    The single-pair case still raises ``RuntimeError`` so callers
    have one uniform exception type to handle; ``partial_outputs`` is
    empty when no prior pairs were written.
    """
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    cmp_path = tmp_path / "cmp_mismatch.zarr"
    # Hand-build a cmp with a different lat grid.
    g = zarr.open_group(cmp_path, mode="w", zarr_format=3)
    g.create_array(
        "time",
        data=time_cmp,
        chunks=(time_cmp.shape[0],),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    g.create_array("lat", data=np.array([11.0, 21.0, 31.0], dtype=np.float64), chunks=(3,))
    g.create_array("lon", data=np.array([-10.0, 0.0, 10.0], dtype=np.float64), chunks=(3,))
    g.create_array("gpi", data=np.array([1, 2, 3], dtype=np.int64), chunks=(3,))
    g.create_array(
        "soil_moisture",
        data=np.ones((3, 3), dtype=np.float64),
        chunks=(3, 3),
    )

    pair = AlignedPair(
        reference=ref,
        comparison=cmp_path,
        output=tmp_path / "out.zarr",
    )
    with pytest.raises(RuntimeError) as excinfo:
        reference_driven([pair])

    # Original ValueError preserved via __cause__.
    assert isinstance(excinfo.value.__cause__, ValueError)
    assert "must share the same lat grid" in str(excinfo.value.__cause__)
    # Empty partial_outputs on first-pair failure.
    assert list(excinfo.value.partial_outputs) == []
    # Failed pair's output must NOT exist.
    assert not pair.output.exists()


def test_reference_driven_empty_pairs_returns_empty_list():
    """An empty pair list returns an empty list (no work to do)."""
    assert reference_driven([]) == []


def test_reference_driven_aligned_pair_is_frozen(build_tiny_synthetic, tmp_path):
    """``AlignedPair`` instances are frozen (regression: existing
    Task 12 contract — the orchestrator relies on this for safe
    partial-success reporting)."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    pair = AlignedPair(
        reference=ref,
        comparison=cmp,
        output=tmp_path / "out.zarr",
    )
    with pytest.raises(FrozenInstanceError):
        pair.window_hours = 6.0  # type: ignore[misc]


def test_reference_driven_invariant_matched_plus_unmatched_equals_T_ref(
    build_tiny_synthetic, tmp_path
):
    """For every pair, ``n_matched_rows + n_unmatched_rows == T_reference``
    (SPEC-align.md § Success Criteria 3)."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    # One cmp timestamp at ref[2]; the four others fall outside the
    # 12-hour window.
    time_cmp = np.array([time_ref[2]], dtype=np.int64)
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    pair = AlignedPair(reference=ref, comparison=cmp, output=tmp_path / "out.zarr")
    reference_driven([pair])

    info = read_alignment_json(pair.output)
    assert info["n_matched_rows"] + info["n_unmatched_rows"] == info["n_reference_timesteps"]


def test_reference_driven_skips_then_runs_full_list(build_tiny_synthetic, tmp_path):
    """A mix of skip-if-exists (the first pair's output already
    exists) and a fresh second pair: only the fresh one is rewritten;
    both end up in the returned list."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out0 = tmp_path / "out0.zarr"
    out1 = tmp_path / "out1.zarr"
    pair0 = AlignedPair(reference=ref, comparison=cmp, output=out0)
    pair1 = AlignedPair(reference=ref, comparison=cmp, output=out1)

    reference_driven([pair0])
    stamp0 = out0 / "stamp.txt"
    stamp0.write_text("first", encoding="utf-8")

    written = reference_driven([pair0, pair1])
    assert written == [out0, out1]
    # Skipped: stamp still present.
    assert stamp0.exists()
    # Written: realignment.json exists.
    assert (out1 / ".q4r" / "alignment.json").exists()


def test_reference_driven_input_pair_ordering_is_preserved(build_tiny_synthetic, tmp_path):
    """Returns outputs in the same order as ``pairs``."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    from tests.align.conftest import _make_zarr  # type: ignore[attr-defined]

    pairs = []
    for k in range(3):
        cmp_path = tmp_path / f"cmp_{k}.zarr"
        _make_zarr(
            cmp_path,
            time_ns=time_cmp,
            lat=np.array([10.0, 20.0, 30.0], dtype=np.float64),
            lon=np.array([-10.0, 0.0, 10.0], dtype=np.float64),
            gpi=np.array([1, 2, 3], dtype=np.int64),
            values=np.full((time_cmp.shape[0], 3), float(k), dtype=np.float64),
        )
        pairs.append(
            AlignedPair(
                reference=ref,
                comparison=cmp_path,
                output=tmp_path / f"out_{k}.zarr",
            )
        )

    # Reverse the input order — output order should follow.
    pairs_reversed = list(reversed(pairs))
    written = reference_driven(pairs_reversed)
    assert written == [p.output for p in pairs_reversed]
