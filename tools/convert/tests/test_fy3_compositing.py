"""Tests for FY-3 temporal compositing (``grids.regrid.temporal_composite``).

Per SPEC-convert.md Resolved Decisions #6 (ADR-0031), FY-3 MWRI daily
GeoTIFF strips are re-gridded onto the SMAP 9 km EASE-Grid 2.0 target
grid by temporal compositing: for each SMAP pixel and each target
timestamp, the mean of all swath observations whose footprint overlaps
the pixel and whose observation time falls inside the window. NaN where
no observations.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.grids.regrid import temporal_composite

#: Window half-width: 12 hours in nanoseconds (SPEC default).
WINDOW_NS = 12 * 3_600_000_000_000


class TestTemporalComposite:
    """Test the ``temporal_composite`` helper function."""

    def test_no_swath_files_returns_all_nan(self):
        """No swath files → every (T, N) cell is NaN."""
        target_times = np.array(
            [1_600_000_000_000_000_000, 1_600_086_400_000_000_000], dtype=np.int64
        )
        dst_lat = np.array([45.0, 46.0, 47.0])
        dst_lon = np.array([-120.0, -119.0, -118.0])

        out = temporal_composite(
            swath_files=[],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=target_times,
            reader_fn=lambda path: (_ for _ in ()).throw(AssertionError("never called")),
        )
        assert out.shape == (2, 3)
        assert np.isnan(out).all()

    def test_composites_mean_of_in_window_swaths(self):
        """Swaths inside the window contribute; composite is their mean."""
        tmpdir = Path("target/test-output/tmp")
        tmpdir.mkdir(parents=True, exist_ok=True)
        base = datetime(2020, 1, 1, 12, 0)
        # Two swath files inside the window with values 0.30 and 0.40.
        # The synthetic swath grid has pixels within the 10 km footprint
        # radius of both dst pixels, so both files contribute → mean 0.35.
        swath1 = tmpdir / "swath_030.tif"
        swath2 = tmpdir / "swath_040.tif"

        def reader_fn(path: Path):
            value = float(path.stem.split("_")[1]) / 100.0
            lat_2d = np.array([[46.05], [46.0], [45.95]])
            lon_2d = np.array([[-119.5], [-119.5], [-119.5]])
            data = np.full((3, 1), value, dtype=np.float64)
            return lat_2d, lon_2d, data

        target_times = np.array([int(base.timestamp() * 1e9)], dtype=np.int64)
        dst_lat = np.array([46.0, 45.95])
        dst_lon = np.array([-119.5, -119.5])

        out = temporal_composite(
            swath_files=[
                (int((base - timedelta(hours=1)).timestamp() * 1e9), swath1),
                (int((base + timedelta(hours=2)).timestamp() * 1e9), swath2),
            ],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=target_times,
            reader_fn=reader_fn,
        )
        assert out.shape == (1, 2)
        np.testing.assert_allclose(out[0], [0.35, 0.35], atol=1e-6)

    def test_window_filter_excludes_far_swaths(self):
        """Swaths outside the ±window never contribute to the composite."""
        tmpdir = Path("target/test-output/tmp")
        tmpdir.mkdir(parents=True, exist_ok=True)
        base = datetime(2020, 1, 1, 12, 0)
        # One swath 20h before the target (outside 12h window, value
        # 0.30) and one 10h after (inside, value 0.50). Only the
        # inside-window observation may contribute → composite 0.50.
        early = tmpdir / "swath_030.tif"
        inside = tmpdir / "swath_050.tif"

        def reader_fn(path: Path):
            value = float(path.stem.split("_")[1]) / 100.0
            lat_2d = np.array([[46.0]])
            lon_2d = np.array([[-119.5]])
            data = np.full((1, 1), value, dtype=np.float64)
            return lat_2d, lon_2d, data

        target_times = np.array([int(base.timestamp() * 1e9)], dtype=np.int64)
        dst_lat = np.array([46.0])
        dst_lon = np.array([-119.5])

        out = temporal_composite(
            swath_files=[
                (int((base - timedelta(hours=20)).timestamp() * 1e9), early),
                (int((base + timedelta(hours=10)).timestamp() * 1e9), inside),
            ],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=target_times,
            reader_fn=reader_fn,
        )
        assert out.shape == (1, 1)
        np.testing.assert_allclose(out[0], [0.50], atol=1e-6)

    def test_unreadable_swath_files_are_skipped(self):
        """A swath file whose reader_fn raises contributes nothing."""
        tmpdir = Path("target/test-output/tmp")
        tmpdir.mkdir(parents=True, exist_ok=True)
        base = datetime(2020, 1, 1, 12, 0)
        bad = tmpdir / "swath_bad.tif"
        good = tmpdir / "swath_040.tif"

        def reader_fn(path: Path):
            if "bad" in path.stem:
                raise ValueError("unreadable swath")
            lat_2d = np.array([[46.0]])
            lon_2d = np.array([[-119.5]])
            data = np.full((1, 1), 0.40, dtype=np.float64)
            return lat_2d, lon_2d, data

        target_times = np.array([int(base.timestamp() * 1e9)], dtype=np.int64)
        dst_lat = np.array([46.0])
        dst_lon = np.array([-119.5])

        out = temporal_composite(
            swath_files=[
                (int(base.timestamp() * 1e9), bad),
                (int(base.timestamp() * 1e9), good),
            ],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=target_times,
            reader_fn=reader_fn,
        )
        assert out.shape == (1, 1)
        np.testing.assert_allclose(out[0], [0.40], atol=1e-6)

    def test_footprint_radius_excludes_far_pixels(self):
        """Swath observations outside the spatial radius do not contribute."""
        tmpdir = Path("target/test-output/tmp")
        tmpdir.mkdir(parents=True, exist_ok=True)
        base = datetime(2020, 1, 1, 12, 0)
        # Swath pixel ~5 deg away from the dst pixel (>> 10 km radius):
        # it must not contribute, so the composite stays NaN.
        swath = tmpdir / "swath_040.tif"

        def reader_fn(path: Path):
            lat_2d = np.array([[41.0]])  # ~5 deg south of dst
            lon_2d = np.array([[-119.5]])
            data = np.full((1, 1), 0.40, dtype=np.float64)
            return lat_2d, lon_2d, data

        target_times = np.array([int(base.timestamp() * 1e9)], dtype=np.int64)
        dst_lat = np.array([46.0])
        dst_lon = np.array([-119.5])

        out = temporal_composite(
            swath_files=[(int(base.timestamp() * 1e9), swath)],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=target_times,
            reader_fn=reader_fn,
        )
        assert out.shape == (1, 1)
        assert np.isnan(out[0]).all()

    def test_dst_lat_lon_length_mismatch_raises(self):
        """dst_lat and dst_lon must have the same size."""
        target_times = np.array([1_600_000_000_000_000_000], dtype=np.int64)
        with pytest.raises(ValueError, match="same size"):
            temporal_composite(
                swath_files=[],
                dst_lat=np.array([45.0, 46.0]),
                dst_lon=np.array([-120.0]),
                window_ns=WINDOW_NS,
                target_times_ns=target_times,
                reader_fn=lambda path: None,
            )


class TestFY3RegridConfig:
    """Test that FY-3 config with regrid options is valid."""

    def test_fy3_config_has_regrid(self):
        """Verify the example config includes regrid options."""
        import json

        config_path = Path("tools/convert/examples/fy3_mwri.json")
        assert config_path.exists()
        with config_path.open() as f:
            config = json.load(f)
        opts = config["dataset"]["reader_options"]
        assert opts["regrid_target_grid"] == "smap_9km_ease_grid_2"
        assert opts["format"] == "geotiff_strip"
        assert opts["composite_window_hours"] == 12.0
        assert "template_vars" in opts


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
