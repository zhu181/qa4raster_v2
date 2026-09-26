"""Build tiny synthetic zarr v3 fixtures for align module tests.

Task 12 (align scaffold + matching algorithm) provides this
script so the next task (``ref-tests`` Task 14) and the
cross-format smoke test (``crates/rust-core/tests/cross_format_smoke.rs``)
can regenerate fixtures on demand. ``SPEC-align.md`` § Testing
Strategy names this script as the canonical fixture generator.

Usage::

    python -m tests.align.build_fixtures --output target/test-output/align/fixtures

By default the script writes into ``target/test-output/align/fixtures``
because the harness sandbox reliably allows writes into ``target/``
(the cargo build dir). Output paths inside the workspace tree may
fail under the sandbox; pass ``--output`` to redirect.

Generated layout::

    fixtures/
    ├── reference.zarr/    # 30-day daily grid, 4 pixels
    ├── comparison.zarr/   # 30-day daily grid, 4 pixels, ±6 h drift, half missing
    ├── stations.zarr/     # rev C: ISMN-shaped point store, unsorted pixel ids
    └── raster.zarr/       # rev C: satellite-shaped store, different grid, ascending ids

The two stores share a 4-pixel grid so ``align_one_pair`` accepts
them (grid-mismatch check). The half-missing design exercises the
NaN-for-unmatched path in ``align_one_pair``. The drift is
within ``±12 h`` so all ref rows match (within the default
``window_hours=12``).

``stations.zarr`` / ``raster.zarr`` are the rev-C point-vs-raster
pair (``SPEC-align.md`` rev C, per ADR-0036): the two sides have
**different** ``lat``/``lon`` and are joined by exact
``land_pixel_id``, which is the one path the shared-grid pair above
cannot exercise.

This script is **not** called by the unit tests in
``tests/align/test_*``; those build their inputs inline via the
``build_tiny_synthetic`` conftest fixture because the sandbox
denies pytest's tmp-path cleanup. Use this script when you need a
persistent fixture you can inspect by hand or feed to ``zarrs``.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
import zarr

# Default output root (sandbox-friendly).
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "target" / "test-output" / "align" / "fixtures"

#: 1 day in nanoseconds.
DAY_NS = 86_400_000_000_000

#: Number of days in the synthetic reference's time axis.
N_DAYS = 30

#: Number of pixels in the shared grid.
N_PIXELS = 4

#: Variable name (matches ``AlignedPair.variable`` default).
VARIABLE = "soil_moisture"


def _epoch_anchor() -> int:
    """2020-01-01T00:00:00Z in ns — same anchor as convert's
    ``TIME_UNITS``."""
    return 1_577_836_800_000_000_000


def build_reference(path: Path, *, n_days: int = N_DAYS, n_pixels: int = N_PIXELS) -> Path:
    """Write a deterministic reference zarr with daily timesteps."""
    path.mkdir(parents=True, exist_ok=True)
    time_ns = np.arange(
        _epoch_anchor(),
        _epoch_anchor() + n_days * DAY_NS,
        DAY_NS,
        dtype=np.int64,
    )
    lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)[:n_pixels]
    lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)[:n_pixels]
    gpi = np.arange(n_pixels, dtype=np.int64)
    values = np.tile(np.arange(1, n_pixels + 1, dtype=np.float64), (n_days, 1))

    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.create_array(
        "time",
        data=time_ns,
        chunks=(time_ns.shape[0],),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array("lat", data=lat, chunks=(n_pixels,))
    root.create_array("lon", data=lon, chunks=(n_pixels,))
    root.create_array("gpi", data=gpi, chunks=(n_pixels,))
    root.create_array(VARIABLE, data=values, chunks=(min(n_days, 365), n_pixels))
    root.attrs["q4r_role"] = "test-fixture-reference"
    return path


def build_comparison(
    path: Path,
    *,
    n_days: int = N_DAYS,
    n_pixels: int = N_PIXELS,
    drift_hours: float = 6.0,
    drop_every_other: bool = True,
) -> Path:
    """Write a deterministic comparison zarr with a ±drift_hours
    offset and (optionally) half its rows dropped so the
    aligned output exercises the NaN-for-unmatched path.

    The drift is always added (never subtracted) so cmp-row k
    sits at ``time_ref[k] + drift_hours``; the matching is still
    inside the default 12 h window.
    """
    path.mkdir(parents=True, exist_ok=True)
    drift_ns = int(drift_hours * 3_600_000_000_000)
    base = _epoch_anchor() + drift_ns
    if drop_every_other:
        # Keep every other day — index 0, 2, 4, ...
        keep = np.arange(0, n_days, 2)
        time_ns = (base + keep * DAY_NS).astype(np.int64)
    else:
        time_ns = np.arange(base, base + n_days * DAY_NS, DAY_NS, dtype=np.int64)

    lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)[:n_pixels]
    lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)[:n_pixels]
    gpi = np.arange(n_pixels, dtype=np.int64)
    values = np.full((time_ns.shape[0], n_pixels), 99.0, dtype=np.float64)

    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.create_array("time", data=time_ns, chunks=(time_ns.shape[0],))
    root.create_array("lat", data=lat, chunks=(n_pixels,))
    root.create_array("lon", data=lon, chunks=(n_pixels,))
    root.create_array("gpi", data=gpi, chunks=(n_pixels,))
    root.create_array(VARIABLE, data=values, chunks=(min(time_ns.shape[0], 365), n_pixels))
    root.attrs["q4r_role"] = "test-fixture-comparison"
    return path


def build_fixtures(output_root: Path, *, force: bool = False) -> tuple[Path, Path]:
    """Write both halves of the synthetic pair into ``output_root``.

    Returns ``(reference_path, comparison_path)``. If ``force`` is
    True, any pre-existing fixture at the target paths is
    deleted first; otherwise existing fixtures are left in place
    (idempotent — same as ``convert``'s mtime-idempotency).
    """
    ref_path = output_root / "reference.zarr"
    cmp_path = output_root / "comparison.zarr"
    if force:
        shutil.rmtree(ref_path, ignore_errors=True)
        shutil.rmtree(cmp_path, ignore_errors=True)
    build_reference(ref_path)
    build_comparison(cmp_path)
    return ref_path, cmp_path


#: Station-side pixel ids for the point-vs-raster fixture. Deliberately
#: **unsorted** and with a **duplicate**, mirroring the real pair: the
#: ISMN store is in station order, and 56 COSMOS stations land on only
#: 51 unique M09 pixels (ADR-0036 § Context).
PVR_STATION_IDS = np.array([300, 100, 300, 200], dtype=np.int64)

#: Raster-side pixel ids: ascending, with one pixel (999) that no
#: station references and — via station id 555 in the tests — one
#: station pixel the raster lacks.
PVR_RASTER_IDS = np.array([100, 200, 300, 999], dtype=np.int64)


def build_point_vs_raster_pair(
    output_root: Path, *, force: bool = False
) -> tuple[Path, Path]:
    """Write the rev-C point-vs-raster pair (``SPEC-align.md`` rev C
    § Spatial identity resolution, per ADR-0036).

    Returns ``(stations_path, raster_path)``. This is the persistent
    counterpart of the inline pair the integration tests build: an
    ISMN-shaped reference (few rows, unsorted ``land_pixel_id``,
    duplicate pixels, its **own** station coordinates) against a
    satellite-shaped comparison (ascending ``land_pixel_id`` on a
    different grid, 4 pixels).

    Every raster column carries a **distinct constant** (100/200/300/400)
    so a one-column mis-index is visible in the aligned output rather
    than hiding behind equal values — the same design the in-test pair
    uses. The raster also carries a ``soil_moisture_flag`` array so the
    flag-remap path can be exercised from the committed fixture.
    """
    st_path = output_root / "stations.zarr"
    rs_path = output_root / "raster.zarr"
    if force:
        shutil.rmtree(st_path, ignore_errors=True)
        shutil.rmtree(rs_path, ignore_errors=True)

    # Station side: 4 rows, station-shaped coordinates, unsorted ids.
    n_st = int(PVR_STATION_IDS.shape[0])
    st_time = np.array([_epoch_anchor()], dtype=np.int64)
    st_lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)[:n_st]
    st_lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)[:n_st]
    st = zarr.open_group(st_path, mode="w", zarr_format=3)
    st.create_array("time", data=st_time, chunks=(st_time.shape[0],))
    st.create_array("lat", data=st_lat, chunks=(n_st,))
    st.create_array("lon", data=st_lon, chunks=(n_st,))
    st.create_array("gpi", data=np.arange(n_st, dtype=np.int64), chunks=(n_st,))
    st.create_array(
        "land_pixel_id", data=PVR_STATION_IDS, chunks=(n_st,)
    )
    st.create_array(
        VARIABLE,
        data=np.zeros((1, n_st), dtype=np.float64),
        chunks=(1, n_st),
    )
    st.attrs["q4r_role"] = "test-fixture-stations"

    # Raster side: a DIFFERENT grid, ascending ids, distinct constants.
    n_rs = int(PVR_RASTER_IDS.shape[0])
    rs_time = st_time.copy()
    rs_lat = np.array([10.5, 20.5, 30.5, 40.5], dtype=np.float64)[:n_rs]
    rs_lon = np.array([-10.5, 0.5, 10.5, 20.5], dtype=np.float64)[:n_rs]
    rs = zarr.open_group(rs_path, mode="w", zarr_format=3)
    rs.create_array("time", data=rs_time, chunks=(rs_time.shape[0],))
    rs.create_array("lat", data=rs_lat, chunks=(n_rs,))
    rs.create_array("lon", data=rs_lon, chunks=(n_rs,))
    rs.create_array("gpi", data=np.arange(n_rs, dtype=np.int64), chunks=(n_rs,))
    rs.create_array("land_pixel_id", data=PVR_RASTER_IDS, chunks=(n_rs,))
    rs.create_array(
        VARIABLE,
        data=np.arange(1, n_rs + 1, dtype=np.float64)[None, :] * 100.0,
        chunks=(1, n_rs),
    )
    rs.create_array(
        "soil_moisture_flag",
        data=np.arange(1, n_rs + 1, dtype=np.uint8)[None, :],
        chunks=(1, n_rs),
    )
    rs.attrs["q4r_role"] = "test-fixture-raster"
    return st_path, rs_path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output root directory (default: {DEFAULT_OUTPUT})",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Delete pre-existing fixtures before writing",
    )
    args = p.parse_args(argv)

    ref, cmp = build_fixtures(args.output, force=args.force)
    print(f"reference:  {ref}")
    print(f"comparison: {cmp}")
    st, rs = build_point_vs_raster_pair(args.output, force=args.force)
    print(f"stations:   {st}")
    print(f"raster:     {rs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
