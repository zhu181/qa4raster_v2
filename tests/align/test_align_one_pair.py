"""Unit + integration tests for ``align_one_pair`` and ``AlignedPair``.

Task 12 (align scaffold + matching algorithm) acceptance
criterion for ``align_one_pair``:

- checks grid compatibility, raises ``ValueError`` on mismatch
- returns the dict for ``.q4r/alignment.json``

That contract is enforced here with one test per behavior:

- ``test_aligned_pair_is_frozen_dataclass`` — the dataclass
  shape (frozen, fields, defaults) from SPEC-align.md § Public
  Python Surface.
- ``test_align_one_pair_writes_output_arrays`` — the output
  group carries every documented array (``time``, ``lat``,
  ``lon``, ``gpi``, ``reference``, ``comparison``, optional
  ``comparison_flag``) with the documented dtypes and shapes.
- ``test_align_one_pair_writes_alignment_sidecar`` — the
  ``.q4r/alignment.json`` is present and well-formed.
- ``test_align_one_pair_writes_inherits_from_provenance`` —
  the ``.q4r/inherits-from/{reference,comparison}.txt`` sidecars
  hold the absolute source paths.
- ``test_align_one_pair_grid_mismatch_raises_value_error`` —
  ``ValueError`` is raised with a clear message when the two
  inputs disagree on lat/lon.
- ``test_align_one_pair_returns_alignment_dict`` — the return
  value's keys and shapes match what the sidecar JSON reports.
- ``test_align_one_pair_unmatched_rows_are_nan`` — the
  invariant ``n_matched_rows + n_unmatched_rows == T_reference``
  (SPEC-align.md § Success Criteria 3) holds, and unmatched rows
  are NaN in the comparison array.
- ``test_align_one_pair_writes_comparison_flag_when_present``
  -- the optional ``comparison_flag`` array is written only when
  the comparison input had a matching ``<variable>_flag`` array.

The ``build_tiny_synthetic`` fixture from ``conftest.py`` builds
two convert-style zarr v3 stores sharing a 3-pixel grid; the
``write_diverging_grid`` helper builds a single store whose lat
differs from the reference, for the mismatch case.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, is_dataclass
from pathlib import Path

import numpy as np
import pytest
import zarr

from next_qa4raster.align import AlignedPair, align_one_pair
from tests.align.conftest import read_alignment_json

# ---------------------------------------------------------------------------
# AlignedPair dataclass shape
# ---------------------------------------------------------------------------


def test_aligned_pair_is_frozen_dataclass():
    """``AlignedPair`` is a frozen dataclass with the documented fields.

    Fields and defaults are pinned by SPEC-align.md § Public
    Python Surface.
    """
    assert is_dataclass(AlignedPair) and AlignedPair.__dataclass_params__.frozen

    field_names = {f.name for f in fields(AlignedPair)}
    assert field_names == {
        "reference",
        "comparison",
        "output",
        "variable",
        "reference_variable",
        "comparison_variable",
        "window_hours",
    }


def test_aligned_pair_defaults_match_spec():
    """Defaults: ``variable="soil_moisture"``, ``window_hours=12.0``."""
    pair = AlignedPair(
        reference=Path("ref.zarr"),
        comparison=Path("cmp.zarr"),
        output=Path("out.zarr"),
    )
    assert pair.variable == "soil_moisture"
    assert pair.window_hours == 12.0


def test_aligned_pair_is_immutable():
    """Frozen — assignment raises ``FrozenInstanceError``."""
    pair = AlignedPair(
        reference=Path("ref.zarr"),
        comparison=Path("cmp.zarr"),
        output=Path("out.zarr"),
    )
    with pytest.raises(FrozenInstanceError):
        pair.window_hours = 6.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# align_one_pair contract
# ---------------------------------------------------------------------------


def test_align_one_pair_returns_alignment_dict(build_tiny_synthetic, tmp_path):
    """The return value's keys match the ``alignment.json`` schema.

    Reference: SPEC-align.md § Aligned Zarr Shape.
    """
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = np.array(
        [
            time_ref[0],
            time_ref[1],
            time_ref[2],
            time_ref[4],  # skip index 3 → 1 unmatched
            time_ref[0] + 99 * 86_400_000_000_000,  # far outside window
        ],
        dtype=np.int64,
    )
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    info = align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    assert set(info) == {
        "n_reference_timesteps",
        "n_comparison_timesteps",
        "n_matched_rows",
        "n_unmatched_rows",
    }
    assert info["n_reference_timesteps"] == time_ref.shape[0]
    assert info["n_comparison_timesteps"] == time_cmp.shape[0]
    assert info["n_matched_rows"] == 4
    assert info["n_unmatched_rows"] == 1


def test_align_one_pair_writes_output_arrays(build_tiny_synthetic, tmp_path):
    """Output group contains every documented array with the
    documented dtype and shape (SPEC-align.md § Aligned Zarr Shape).
    """
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    g = zarr.open_group(out, mode="r")
    assert set(g.array_keys()) >= {
        "time",
        "lat",
        "lon",
        "gpi",
        "reference",
        "comparison",
    }
    assert g["time"].dtype == np.int64
    assert g["time"].shape == (5,)
    assert g["lat"].dtype == np.float64
    assert g["lat"].shape == (3,)
    assert g["lon"].dtype == np.float64
    assert g["lon"].shape == (3,)
    assert g["gpi"].dtype == np.int64
    assert g["gpi"].shape == (3,)
    assert g["reference"].dtype == np.float64
    assert g["reference"].shape == (5, 3)
    assert g["comparison"].dtype == np.float64
    assert g["comparison"].shape == (5, 3)


def test_align_one_pair_writes_alignment_sidecar(build_tiny_synthetic, tmp_path):
    """``.q4r/alignment.json`` is present and well-formed."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    payload = read_alignment_json(out)
    # rev C (per ADR-0036) bumped the sidecar to version 2 and added the
    # spatial keys. SPEC-align.md § Boundaries requires the bump.
    assert payload["version"] == 2
    assert payload["variable"] == "soil_moisture"
    assert payload["window_hours"] == 12.0
    assert payload["n_reference_timesteps"] == 5
    assert payload["n_comparison_timesteps"] == 5
    assert payload["n_matched_rows"] == 5
    assert payload["n_unmatched_rows"] == 0
    assert payload["aligner_version"].startswith("next_qa4raster ")
    # ISO-format aligned_at: parsable as a string.
    assert isinstance(payload["aligned_at"], str)

    # rev C spatial keys. This fixture is an identical-grid pair, so the
    # positional branch is taken and nothing can be missing. The spatial
    # counts describe the N (pixel) axis, not the T axis.
    assert payload["spatial_mapping"] == "identical-grid"
    assert payload["n_spatial_matched"] == 3
    assert payload["n_spatial_missing"] == 0
    n_pixels = zarr.open_group(str(out), mode="r")["lat"].shape[0]
    assert payload["n_spatial_matched"] + payload["n_spatial_missing"] == n_pixels


def test_align_one_pair_writes_inherits_from_provenance(build_tiny_synthetic, tmp_path):
    """``.q4r/inherits-from/{reference,comparison}.txt`` carry
    the absolute source paths so a human auditor can retrace the
    provenance (SPEC-align.md § Aligned Zarr Shape)."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    inherits = out / ".q4r" / "inherits-from"
    assert (inherits / "reference.txt").exists()
    assert (inherits / "comparison.txt").exists()
    assert str(Path(ref).resolve()) in (inherits / "reference.txt").read_text(encoding="utf-8")
    assert str(Path(cmp).resolve()) in (inherits / "comparison.txt").read_text(encoding="utf-8")


def test_align_one_pair_grid_mismatch_raises_value_error(build_tiny_synthetic, tmp_path):
    """Grid mismatch (different lat or lon) raises ``ValueError``.

    SPEC-align.md § Public Python Surface ("Raises: ValueError if
    a pair's reference and comparison have different spatial
    grids").
    """
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)

    # Build a divergent cmp on a different lat grid.
    cmp_path = tmp_path / "cmp.zarr"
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

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp_path, mode="r")
    out = tmp_path / "aligned.zarr"
    with pytest.raises(ValueError, match="must share the same lat grid"):
        align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)


def test_align_one_pair_grid_mismatch_on_lon(build_tiny_synthetic, tmp_path):
    """Same as the lat case but for lon, so we know both checks fire."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, _, _, _ = build_tiny_synthetic(time_ref, time_cmp)

    cmp_path = tmp_path / "cmp.zarr"
    g = zarr.open_group(cmp_path, mode="w", zarr_format=3)
    g.create_array("time", data=time_cmp, chunks=(time_cmp.shape[0],))
    g.create_array("lat", data=np.array([10.0, 20.0, 30.0], dtype=np.float64), chunks=(3,))
    # Different lon.
    g.create_array("lon", data=np.array([-11.0, 0.0, 11.0], dtype=np.float64), chunks=(3,))
    g.create_array("gpi", data=np.array([1, 2, 3], dtype=np.int64), chunks=(3,))
    g.create_array("soil_moisture", data=np.ones((3, 3), dtype=np.float64), chunks=(3, 3))

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp_path, mode="r")
    out = tmp_path / "aligned.zarr"
    with pytest.raises(ValueError, match="must share the same lon grid"):
        align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)


def test_align_one_pair_unmatched_rows_are_nan(build_tiny_synthetic, tmp_path):
    """Unmatched rows are NaN in ``comparison``; the matched rows
    carry the comparison's value. Also enforces the
    ``n_matched + n_unmatched == T_reference`` invariant
    (SPEC-align.md § Success Criteria 3)."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 5 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    # Only one cmp timestamp, exactly at time_ref[2]; the four
    # other ref rows fall outside the 12-hour window because they
    # are ±1, ±2, ±3 days away.
    time_cmp = np.array([time_ref[2]], dtype=np.int64)
    cmp_vals = np.array(
        [
            [100.0, 200.0, 300.0],
        ],
        dtype=np.float64,
    )
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp, cmp_values=cmp_vals)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    info = align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    assert info["n_matched_rows"] == 1
    assert info["n_unmatched_rows"] == 4
    assert info["n_matched_rows"] + info["n_unmatched_rows"] == info["n_reference_timesteps"]

    g = zarr.open_group(out, mode="r")
    comp = np.asarray(g["comparison"][:])
    # All rows except the matched one (index 2) must be NaN.
    assert np.isnan(comp[0]).all()
    assert np.isnan(comp[1]).all()
    assert np.array_equal(comp[2], cmp_vals[0])
    assert np.isnan(comp[3]).all()
    assert np.isnan(comp[4]).all()


def test_align_one_pair_writes_comparison_flag_when_present(build_tiny_synthetic, tmp_path):
    """``comparison_flag`` is written when the comparison input
    has a ``<variable>_flag`` array (SPEC-align.md § Aligned Zarr
    Shape — "optional ``comparison_flag``")."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    cmp_flags = np.array(
        [
            [1, 2, 3],
            [4, 5, 6],
            [7, 8, 9],
        ],
        dtype=np.uint8,
    )
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp, cmp_flags=cmp_flags)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    g = zarr.open_group(out, mode="r")
    assert "comparison_flag" in g.array_keys()
    flag = np.asarray(g["comparison_flag"][:])
    assert flag.dtype == np.uint8
    assert flag.shape == (3, 3)
    assert np.array_equal(flag, cmp_flags)


def test_align_one_pair_skips_comparison_flag_when_absent(build_tiny_synthetic, tmp_path):
    """When the comparison has no flag array, ``align_one_pair``
    does not synthesise one. Matches SPEC-align.md § Aligned
    Zarr Shape ("optional ``comparison_flag``")."""
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    time_cmp = time_ref.copy()
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)  # no cmp_flags
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    g = zarr.open_group(out, mode="r")
    assert "comparison_flag" not in g.array_keys()


def test_align_one_pair_picks_comparison_value_at_matched_index(build_tiny_synthetic, tmp_path):
    """For each matched ref row, the comparison row at the matched
    cmp index is the value copied into the aligned array. Confirms
    the matching is doing the right thing rather than just
    returning zeros.

    Note: the ``_nearest_indices`` algorithm uses
    ``np.searchsorted`` which requires ``oth_ns`` to be sorted
    ascending (the convert pipeline hands us chronologically-ordered
    timestamps, so this is always the case in production). The
    cmp-values array is laid out so the cmp-row at index ``k``
    carries the row that matches ``time_ref[k]``; the cmp-time
    axis is still sorted ascending.
    """
    time_ref = np.arange(
        1_577_836_800_000_000_000,
        1_577_836_800_000_000_000 + 3 * 86_400_000_000_000,
        86_400_000_000_000,
        dtype=np.int64,
    )
    # Cmp time axis is sorted ascending (required), but the
    # corresponding cmp value rows are scrambled so the aligned
    # output is non-trivially the value at the matched index.
    time_cmp = time_ref.copy()
    cmp_vals = np.array(
        [
            [10.0, 20.0, 30.0],  # cmp-row for time_ref[0]
            [40.0, 50.0, 60.0],  # cmp-row for time_ref[1]
            [70.0, 80.0, 90.0],  # cmp-row for time_ref[2]
        ],
        dtype=np.float64,
    )
    # Shuffle the cmp value rows to make the test meaningful:
    # the value that ends up at ref-row k must be the row whose
    # pre-shuffle index matched time_ref[k].
    shuffled = cmp_vals[[1, 2, 0]]
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp, cmp_values=shuffled)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    align_one_pair(g_ref, g_cmp, out, "soil_moisture", 12.0)

    g = zarr.open_group(out, mode="r")
    comp = np.asarray(g["comparison"][:])
    assert np.array_equal(comp[0], shuffled[0])  # ref[0] matched cmp[0]
    assert np.array_equal(comp[1], shuffled[1])  # ref[1] matched cmp[1]
    assert np.array_equal(comp[2], shuffled[2])  # ref[2] matched cmp[2]


def test_align_one_pair_zero_window_only_matches_exact(build_tiny_synthetic, tmp_path):
    """With ``window_hours=0``, only exact timestamp matches count
    (SPEC-align.md Resolved Decisions OQ2)."""
    time_ref = np.array([100, 200, 300], dtype=np.int64)
    time_cmp = np.array([100, 201, 305], dtype=np.int64)
    ref, cmp, _, _ = build_tiny_synthetic(time_ref, time_cmp)
    out = tmp_path / "aligned.zarr"

    g_ref = zarr.open_group(ref, mode="r")
    g_cmp = zarr.open_group(cmp, mode="r")
    info = align_one_pair(g_ref, g_cmp, out, "soil_moisture", 0.0)

    assert info["n_matched_rows"] == 1
    assert info["n_unmatched_rows"] == 2
