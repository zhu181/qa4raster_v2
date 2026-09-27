"""Tests for FY-3 temporal compositing (``grids.regrid.temporal_composite``).

Per SPEC-convert.md Resolved Decisions #6 (ADR-0031), FY-3 MWRI daily
GeoTIFF strips are re-gridded onto the SMAP 9 km EASE-Grid 2.0 target
grid by temporal compositing: for each SMAP pixel and each target
timestamp, the mean of all swath observations whose footprint overlaps
the pixel and whose observation time falls inside the window. NaN where
no observations.
"""

from __future__ import annotations

import json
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

    def test_composites_mean_of_in_window_swaths(self, tmp_path):
        """Swaths inside the window contribute; composite is their mean."""
        tmpdir = tmp_path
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

    def test_window_filter_excludes_far_swaths(self, tmp_path):
        """Swaths outside the ±window never contribute to the composite."""
        tmpdir = tmp_path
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

    def test_unreadable_swath_files_are_skipped(self, tmp_path):
        """A swath file whose reader_fn raises contributes nothing."""
        tmpdir = tmp_path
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

    def test_footprint_radius_excludes_far_pixels(self, tmp_path):
        """Swath observations outside the spatial radius do not contribute."""
        tmpdir = tmp_path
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

    def test_kdtree_matches_bruteforce_haversine(self, tmp_path):
        """The KD-tree radius query is the haversine-radius test it replaced.

        The implementation swapped an O(n_dst × n_swath) dense haversine
        block for a radius query on 3-D unit vectors. Chord distance is
        monotonic in great-circle distance, so the *selected neighbour
        set* must be identical — and therefore the mean too. This pins
        that equivalence, including the 10 km boundary, against an
        independent brute-force haversine.
        """
        rng = np.random.default_rng(20260926)
        # A clump of swath pixels plus wide scatter, so some dst pixels
        # have neighbours and some do not.
        n_swath = 200
        swath_lat = rng.uniform(44.0, 48.0, n_swath)
        swath_lon = rng.uniform(-121.0, -117.0, n_swath)
        swath_data = rng.uniform(0.05, 0.45, n_swath)

        # Two dst pixels inside the clump, two far outside it.
        dst_lat = np.array([46.0, 46.01, 20.0, -30.0])
        dst_lon = np.array([-119.0, -119.01, 100.0, -60.0])

        base = datetime(2020, 1, 1, 12, 0)
        t_ns = int(base.timestamp() * 1e9)
        swath_file = tmp_path / "swath.tif"

        def reader_fn(path: Path):
            return swath_lat, swath_lon, swath_data

        out = temporal_composite(
            swath_files=[(t_ns, swath_file)],
            dst_lat=dst_lat,
            dst_lon=dst_lon,
            window_ns=WINDOW_NS,
            target_times_ns=np.array([t_ns], dtype=np.int64),
            reader_fn=reader_fn,
        )

        # Brute-force haversine reference, computed independently.
        radius_km = 6371.0
        expected = np.full(dst_lat.shape, np.nan, dtype=np.float64)
        for j in range(dst_lat.size):
            dlat = np.deg2rad(swath_lat - dst_lat[j])
            dlon = np.deg2rad(swath_lon - dst_lon[j])
            a = (
                np.sin(dlat / 2) ** 2
                + np.cos(np.deg2rad(dst_lat[j]))
                * np.cos(np.deg2rad(swath_lat))
                * np.sin(dlon / 2) ** 2
            )
            dist_km = radius_km * 2 * np.arcsin(np.sqrt(a))
            within = dist_km <= 10.0
            if within.any():
                expected[j] = swath_data[within].mean()

        np.testing.assert_allclose(out[0], expected, rtol=0, atol=0)
        # Sanity: the fixture actually exercises both branches.
        assert np.isfinite(expected[:2]).all()
        assert np.isnan(expected[2:]).all()


class TestFY3RegridConfig:
    """Test that FY-3 config with regrid options is valid."""

    def test_fy3_config_has_regrid(self):
        """Verify the example config includes regrid options."""
        config_path = Path(__file__).resolve().parents[1] / "examples" / "fy3_mwri.json"
        assert config_path.exists()
        with config_path.open() as f:
            config = json.load(f)
        opts = config["dataset"]["reader_options"]
        assert opts["regrid_target_grid"] == "smap_9km_ease_grid_2"
        assert opts["format"] == "geotiff_strip"
        assert opts["composite_window_hours"] == 12.0
        assert "template_vars" in opts


class TestCompositeWindowIsAHalfWidth:
    """ADR-0041: `composite_window_hours` is a half-width, and widening it
    composites across neighbouring days without changing `T`.

    Every swath's observation time is the *filename midnight*, so the 12 h
    default matched only the same day's file and the FY-3 path was a regrid
    rather than a composite. These tests pin the two properties the
    decision rests on: a 24 h half-width reaches the adjacent midnight, and
    the number of target timesteps does not change.
    """

    @staticmethod
    def _reader(lat_2d, lon_2d, value):
        def reader_fn(_path):
            return lat_2d, lon_2d, np.full(lat_2d.shape, value, dtype=np.float64)

        return reader_fn

    def test_twelve_hour_half_width_excludes_the_adjacent_midnight(self):
        """The pre-ADR-0041 default reaches only the same day."""
        lat_2d = np.array([[46.0]])
        lon_2d = np.array([[-119.5]])
        day0 = datetime(2020, 1, 1, 0, 0)
        t0 = int(day0.timestamp() * 1e9)
        day_ns = 24 * 3_600_000_000_000

        def reader_fn(path):
            value = 0.20 if Path(path).name == "same_day.tif" else 0.40
            return lat_2d, lon_2d, np.full((1, 1), value)

        out = temporal_composite(
            swath_files=[(t0, Path("same_day.tif")), (t0 - day_ns, Path("prev_day.tif"))],
            dst_lat=np.array([46.0]),
            dst_lon=np.array([-119.5]),
            window_ns=WINDOW_NS,
            target_times_ns=np.array([t0], dtype=np.int64),
            reader_fn=reader_fn,
        )
        np.testing.assert_allclose(out[0], [0.20], atol=1e-12)

    def test_twenty_four_hour_half_width_includes_the_adjacent_midnight(self):
        """ADR-0041's value reaches one day either side and averages them."""
        lat_2d = np.array([[46.0]])
        lon_2d = np.array([[-119.5]])
        day0 = datetime(2020, 1, 1, 0, 0)
        t0 = int(day0.timestamp() * 1e9)
        day_ns = 24 * 3_600_000_000_000

        def reader_fn(path):
            value = 0.20 if Path(path).name == "same_day.tif" else 0.40
            return lat_2d, lon_2d, np.full((1, 1), value)

        out = temporal_composite(
            swath_files=[(t0, Path("same_day.tif")), (t0 - day_ns, Path("prev_day.tif"))],
            dst_lat=np.array([46.0]),
            dst_lon=np.array([-119.5]),
            window_ns=24 * 3_600_000_000_000,
            target_times_ns=np.array([t0], dtype=np.int64),
            reader_fn=reader_fn,
        )
        np.testing.assert_allclose(out[0], [0.30], atol=1e-12)

    def test_widening_the_window_does_not_change_the_number_of_targets(self):
        """`T` is unchanged — compositing smooths within the axis, it does
        not collapse it. This is what keeps ADR-0039's five-pair floor
        satisfiable, so the two decisions do not contradict each other."""
        lat_2d = np.array([[46.0]])
        lon_2d = np.array([[-119.5]])
        day0 = datetime(2020, 1, 1, 0, 0)
        t0 = int(day0.timestamp() * 1e9)
        day_ns = 24 * 3_600_000_000_000
        targets = np.array([t0 + i * day_ns for i in range(7)], dtype=np.int64)

        for window_ns in (WINDOW_NS, 24 * 3_600_000_000_000, 48 * 3_600_000_000_000):
            out = temporal_composite(
                swath_files=[(int(t), Path(f"d{i}.tif")) for i, t in enumerate(targets)],
                dst_lat=np.array([46.0]),
                dst_lon=np.array([-119.5]),
                window_ns=window_ns,
                target_times_ns=targets,
                reader_fn=self._reader(lat_2d, lon_2d, 0.25),
            )
            assert out.shape == (7, 1), (
                f"window {window_ns} ns must leave T at 7; got shape {out.shape}"
            )


class TestFromFDataPresetsSetTheWindow:
    """The examples/from_F_DATA FY-3 presets set the window explicitly.

    Leaving it implicit was the root of the Task 71 confusion: a 12 h
    default against midnight-stamped filenames silently meant "the same
    day's file only", so the FY-3 path regridded instead of compositing.
    """

    PRESETS = ("convert_fy3b_2010.json", "convert_fy3c_2017.json", "convert_fy3d_2018.json")

    def test_every_fy3_preset_sets_composite_window_hours(self):
        base = Path(__file__).resolve().parents[3] / "examples" / "from_F_DATA"
        for name in self.PRESETS:
            cfg = json.loads((base / name).read_text(encoding="utf-8"))
            opts = cfg["dataset"]["reader_options"]
            assert opts["format"] == "geotiff_strip", name
            window = opts.get("composite_window_hours")
            assert window is not None, (
                f"{name} leaves composite_window_hours implicit; the 12 h "
                "default composites the same day's file only (ADR-0041)"
            )
            assert window > 12.0, f"{name} must widen past the same-day-only default"
            assert window == 24.0, f"{name}: 24 h is the measured knee (ADR-0041)"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
