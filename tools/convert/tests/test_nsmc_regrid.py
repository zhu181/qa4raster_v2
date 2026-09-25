"""Smoke test for NSMC bilinear regrid to SMAP grid."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_convert.grids.regrid import bilinear_regrid


class TestBilinearRegrid:
    """Test the bilinear_regrid helper function."""

    def test_bilinear_regrid_identity(self):
        """Test bilinear regrid from source grid to same grid points (identity)."""
        # Create a simple 2D field that we can interpolate exactly
        src_h, src_w = 10, 20
        src_lat = np.linspace(50, 40, src_h)  # descending
        src_lon = np.linspace(-10, 10, src_w)  # ascending

        # Source values: simple gradient that bilinear can represent exactly
        x, y = np.meshgrid(src_lon, src_lat)
        src_values = x + y  # (10, 20)

        # Destination = 5 diagonal points from the source grid
        dst_lat = src_lat[:5]
        dst_lon = src_lon[:5]

        # Add time dimension
        src_cube = src_values[np.newaxis, :, :]  # (1, 10, 20)

        out = bilinear_regrid(src_cube, src_lat, src_lon, dst_lat, dst_lon)
        assert out.shape == (1, 5)  # 5 destination points
        # For identity with diagonal points, we should get the exact values
        expected = src_values.diagonal()[:5]  # (0,0), (1,1), (2,2), (3,3), (4,4)
        np.testing.assert_allclose(out[0], expected, rtol=1e-5)

    def test_bilinear_regrid_to_fewer_points(self):
        """Test bilinear regrid from dense grid to sparser points."""
        src_h, src_w = 10, 20
        src_lat = np.linspace(50, 40, src_h)
        src_lon = np.linspace(-10, 10, src_w)

        # Simple linear field
        src_values = np.arange(src_h * src_w, dtype=np.float32).reshape(src_h, src_w)
        src_cube = src_values[np.newaxis, :, :]

        # Destination: 5 arbitrary points within the source grid
        dst_lat = np.array([49.0, 47.0, 45.0, 43.0, 41.0])
        dst_lon = np.array([-8.0, -4.0, 0.0, 4.0, 8.0])

        out = bilinear_regrid(src_cube, src_lat, src_lon, dst_lat, dst_lon)
        assert out.shape == (1, 5)
        # Values should be interpolated (not all NaN)
        assert not np.all(np.isnan(out))

    def test_bilinear_regrid_multiple_timesteps(self):
        """Test bilinear regrid with multiple timesteps."""
        src_h, src_w = 5, 5
        src_lat = np.linspace(50, 40, src_h)
        src_lon = np.linspace(-10, 10, src_w)

        # 3 timesteps with different values
        src_cube = np.stack(
            [
                np.ones((src_h, src_w)),
                2 * np.ones((src_h, src_w)),
                3 * np.ones((src_h, src_w)),
            ]
        )  # (3, 5, 5)

        dst_lat = np.array([49.0, 45.0, 41.0])
        dst_lon = np.array([-8.0, 0.0, 8.0])

        out = bilinear_regrid(src_cube, src_lat, src_lon, dst_lat, dst_lon)
        assert out.shape == (3, 3)
        np.testing.assert_allclose(out[0], 1.0)
        np.testing.assert_allclose(out[1], 2.0)
        np.testing.assert_allclose(out[2], 3.0)

    def test_bilinear_regrid_invalid_dims(self):
        """Test that bilinear_regrid validates input dimensions."""
        src_values = np.ones((10, 20))  # 2D instead of 3D
        src_lat = np.linspace(50, 40, 10)
        src_lon = np.linspace(-10, 10, 20)
        dst_lat = np.linspace(49, 45, 5)
        dst_lon = np.linspace(-8, 8, 5)

        with pytest.raises(ValueError, match="3-D"):
            bilinear_regrid(src_values, src_lat, src_lon, dst_lat, dst_lon)

    def test_bilinear_regrid_lat_order(self):
        """Test that bilinear_regrid requires descending lat (dy > 0)."""
        src_values = np.ones((1, 5, 5))
        src_lat = np.linspace(40, 50, 5)  # ascending (wrong)
        src_lon = np.linspace(-10, 10, 5)
        dst_lat = np.array([49.0, 45.0])
        dst_lon = np.array([-8.0, 0.0])

        with pytest.raises(ValueError, match="lat decreasing"):
            bilinear_regrid(src_values, src_lat, src_lon, dst_lat, dst_lon)

    def test_bilinear_regrid_mismatched_dst(self):
        """Test that bilinear_regrid requires dst_lat and dst_lon to have same length."""
        src_values = np.ones((1, 5, 5))
        src_lat = np.linspace(50, 40, 5)
        src_lon = np.linspace(-10, 10, 5)
        dst_lat = np.array([49.0, 45.0, 41.0])  # 3 points
        dst_lon = np.array([-8.0, 0.0])  # 2 points (mismatch)

        with pytest.raises(ValueError, match="same shape"):
            bilinear_regrid(src_values, src_lat, src_lon, dst_lat, dst_lon)


class TestNSMCRegridConfig:
    """Test that NSMC config with regrid_target_grid is valid."""

    def test_nsmc_config_has_regrid(self):
        """Verify the example config includes regrid options."""
        config_path = Path(__file__).resolve().parents[1] / "examples" / "nsmc_cci.json"
        assert config_path.exists()
        with config_path.open() as f:
            config = json.load(f)
        opts = config["dataset"]["reader_options"]
        assert opts["regrid_target_grid"] == "smap_9km_ease_grid_2"
        assert opts["format"] == "envi_bsq"
        assert opts["grid"]["dx"] == 0.25
        assert opts["grid"]["dy"] == 0.25


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
