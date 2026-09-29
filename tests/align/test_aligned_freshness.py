r"""Reusing a stale aligned store is an error, not a silent skip.

Task 98, ``SPEC-align.md`` rev E. ``reference_driven`` skips an output
that already exists and recomputes only the metrics. That is a real
optimisation, and it was also how a run reported the *previous* run's
exact numbers against a superseded reference geometry and exited 0.

The governing fact is that **a path is not identity**: a store rebuilt
in place keeps its path. So the check is on shapes, recorded in the
aligned sidecar's ``reference_shape`` / ``comparison_shape``.
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import zarr

from next_qa4raster.align.core import AlignedPair, reference_driven

NS = 3_600_000_000_000


def _write_store(path, *, n_time: int, n_pix: int, lat_start: int = 0) -> None:
    """A convert-style store whose ``(T, N)`` is controllable.

    Both sides carry the same ``land_pixel_id`` values but different
    ``lat``, so the pair takes the id-join branch rather than the
    positional one -- which is what lets the two sides have different
    ``N`` without tripping the rev-B grid-mismatch error.
    """
    path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(str(path), mode="w", zarr_format=3)
    t = np.arange(n_time, dtype="int64") * NS
    root.create_array("time", data=t, chunks=(n_time,))
    lat = np.arange(n_pix, dtype="float64") + lat_start
    root.create_array("lat", data=lat, chunks=(n_pix,))
    root.create_array("lon", data=lat * 0.5, chunks=(n_pix,))
    root.create_array("gpi", data=np.arange(n_pix, dtype="int64"), chunks=(n_pix,))
    root.create_array("land_pixel_id", data=np.arange(n_pix, dtype="int64") + 1000, chunks=(n_pix,))
    vals = np.full((n_time, n_pix), 0.25, dtype=np.float64)
    root.create_array("soil_moisture", data=vals, chunks=(n_time, min(n_pix, 256)))


def _pair(tmp_path, ref, cmp, out_name="aligned.zarr"):
    return AlignedPair(
        reference=ref,
        comparison=cmp,
        output=tmp_path / out_name,
        variable="soil_moisture",
        window_hours=24.0,
    )


def _run(pair):
    return reference_driven([pair], overwrite=False)


class TestFreshAlignedStoreIsReused:
    def test_matching_inputs_are_reused_without_realigning(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)

        _run(pair)
        sidecar_path = tmp_path / "aligned.zarr" / ".q4r" / "alignment.json"
        stamp = json.loads(sidecar_path.read_text())
        stamp["aligned_at"] = "sentinel-not-rewritten"
        sidecar_path.write_text(json.dumps(stamp))

        # Second run must reuse, not rewrite: the sentinel survives.
        # (The sentinel, not mtime, is the proof -- a timestamp would only
        # prove the test did not touch the file itself.)
        _run(pair)
        after = json.loads(sidecar_path.read_text())
        assert after["aligned_at"] == "sentinel-not-rewritten"


class TestStaleAlignedStoreIsRefused:
    """The scenario that produced a wrong answer while reporting success."""

    def test_reference_rebuilt_at_a_new_shape_raises(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        # Rebuild the reference **in place**: same path, fewer columns.
        import shutil

        shutil.rmtree(ref)
        _write_store(ref, n_time=3, n_pix=25)

        with pytest.raises(RuntimeError, match="reference_shape"):
            _run(pair)

    def test_reference_rebuilt_at_a_new_time_length_raises(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        import shutil

        shutil.rmtree(ref)
        _write_store(ref, n_time=7, n_pix=40)

        with pytest.raises(RuntimeError, match="reference_shape"):
            _run(pair)

    def test_comparison_rebuilt_at_a_new_shape_raises(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        import shutil

        shutil.rmtree(cmp)
        _write_store(cmp, n_time=3, n_pix=99, lat_start=500)

        with pytest.raises(RuntimeError, match="comparison_shape"):
            _run(pair)

    def test_repointed_input_raises(self, tmp_path) -> None:
        """Same shapes, different store -- the path check earns its keep."""
        ref = tmp_path / "ref.zarr"
        other = tmp_path / "other_ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(other, n_time=3, n_pix=40, lat_start=500)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        _run(_pair(tmp_path, ref, cmp))

        with pytest.raises(RuntimeError, match="was aligned from"):
            _run(_pair(tmp_path, other, cmp))

    def test_error_names_both_geometries(self, tmp_path) -> None:
        """A staleness error that does not say what changed is a puzzle."""
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        import shutil

        shutil.rmtree(ref)
        _write_store(ref, n_time=3, n_pix=12)

        with pytest.raises(RuntimeError) as exc:
            _run(pair)
        msg = str(exc.value)
        # Both geometries, so the reader does not have to go and look.
        assert "reference_shape" in msg
        assert "(3, 40)" in msg, msg
        assert "(3, 12)" in msg, msg
        assert "overwrite=True" in msg, msg

    def test_overwrite_bypasses_the_check(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        import shutil

        shutil.rmtree(ref)
        _write_store(ref, n_time=3, n_pix=12)

        reference_driven([pair], overwrite=True)
        sidecar = json.loads((tmp_path / "aligned.zarr" / ".q4r" / "alignment.json").read_text())
        assert sidecar["reference_shape"] == [3, 12]


class TestPreRevEAlignedStore:
    """Back-compat: an aligned store written before rev E records no shapes."""

    def test_missing_shape_keys_warn_but_still_reuse(self, tmp_path, caplog) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)

        sidecar_path = tmp_path / "aligned.zarr" / ".q4r" / "alignment.json"
        sidecar = json.loads(sidecar_path.read_text())
        sidecar.pop("reference_shape")
        sidecar.pop("comparison_shape")
        sidecar_path.write_text(json.dumps(sidecar))

        # Rebuild the reference so a *shape* check would fire if it ran.
        import shutil

        shutil.rmtree(ref)
        _write_store(ref, n_time=3, n_pix=12)

        with caplog.at_level("WARNING", logger="next_qa4raster.align.core"):
            reference_driven([pair], overwrite=False)
        assert "predates the input-shape record" in caplog.text

    def test_absent_sidecar_is_tolerated(self, tmp_path) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        pair = _pair(tmp_path, ref, cmp)
        _run(pair)
        (tmp_path / "aligned.zarr" / ".q4r" / "alignment.json").unlink()

        # No sidecar to check against: reuse, do not explode.
        reference_driven([pair], overwrite=False)


class TestSidecarRecordsShapes:
    @pytest.mark.parametrize("n_ref, n_cmp", [(3, 40), (5, 17), (1, 2)])
    def test_recorded_shapes_match_the_inputs(self, tmp_path, n_ref, n_cmp) -> None:
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=n_ref, n_pix=40)
        _write_store(cmp, n_time=5, n_pix=n_cmp, lat_start=500)
        _run(_pair(tmp_path, ref, cmp))
        sidecar = json.loads((tmp_path / "aligned.zarr" / ".q4r" / "alignment.json").read_text())
        assert sidecar["reference_shape"] == [n_ref, 40]
        assert sidecar["comparison_shape"] == [5, n_cmp]

    def test_version_stays_two(self, tmp_path) -> None:
        """The rev E fields are additive; the rev C bump is for real breaks."""
        ref = tmp_path / "ref.zarr"
        cmp = tmp_path / "cmp.zarr"
        _write_store(ref, n_time=3, n_pix=40)
        _write_store(cmp, n_time=3, n_pix=40, lat_start=500)
        _run(_pair(tmp_path, ref, cmp))
        sidecar = json.loads((tmp_path / "aligned.zarr" / ".q4r" / "alignment.json").read_text())
        assert sidecar["version"] == 2
        assert "reference_shape" in sidecar
        assert "comparison_shape" in sidecar
