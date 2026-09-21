#!/usr/bin/env python3
"""Build the committed ``crates/ref-tests/fixtures/tiny_synthetic.zarr/``.

This script is the commit-time companion to
``scripts/build_references.py``: it writes the pair-aligned
zarr that the per-metric equivalence tests read, and the
reference script then computes the ``neo_qa4raster`` reference
values on the same input.

Why a separate script (and not just ``tests/align/build_fixtures.py``):

- The ``tests/align/build_fixtures.py`` output exercises the
  *unmatched-rows* path of ``align.reference_driven`` — half
  the comparison timesteps are dropped on purpose so the
  per-row NaN-for-unmatched behaviour is covered. That's the
  right thing for ``align``'s own unit tests, but the metric
  kernels would just propagate the NaN and the per-metric
  equivalence test would be a no-op.
- For the metric equivalence test we want a fixture where
  **every ref row has a matched comparison row** so the
  kernels produce finite values the tolerance check can
  compare.

The committed ``tiny_synthetic.zarr/`` is therefore a
pair-aligned store with:

- 30 days × 4 pixels (matching the build_fixtures defaults
  so the documented fixture shape stays the same).
- A 6-hour positive drift on the comparison so the matching
  algorithm still gets exercised (every ref row's cmp row is
  at ref[k] + 6h, well inside the 12-hour window).
- No dropped rows — the comparison has a value at every
  reference timestep.

Hand-editing the produced zarr is forbidden by AGENTS.md
"Never: hand-edit zarr fixtures" — regenerate via this
script if a metric, the writer, or the matching algorithm
changes.

Usage::

    python scripts/build_ref_fixture.py
    python scripts/build_ref_fixture.py --output /tmp/foo.zarr
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import zarr

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "crates" / "ref-tests" / "fixtures" / "tiny_synthetic.zarr"

# Match the shape constants in tests/align/build_fixtures.py so
# the committed fixture's documented shape stays in sync with
# what the unit tests expect.
N_DAYS = 30
N_PIXELS = 4
VARIABLE = "soil_moisture"
DAY_NS = 86_400_000_000_000
EPOCH_NS = 1_577_836_800_000_000_000  # 2020-01-01T00:00:00Z


def _build_pair(work_root: Path, *, drift_hours: float = 6.0) -> tuple[Path, Path]:
    """Write the (ref, cmp) zarr pair into ``work_root`` and
    return ``(ref_path, cmp_path)``.

    The reference is a per-pixel sinusoid (different phase per
    pixel) so every metric kernel — Pearson, Spearman, Kendall,
    Nash-Sutcliffe, tcol — sees a non-degenerate signal. The
    comparison is the reference plus a known bias and Gaussian
    noise so the metrics have realistic, well-conditioned
    inputs.

    Same shape / cadence as the align unit-test fixtures; with
    every comparison row present (no ``drop_every_other``).
    """
    ref_path = work_root / "reference.zarr"
    cmp_path = work_root / "comparison.zarr"

    time_ref = np.arange(EPOCH_NS, EPOCH_NS + N_DAYS * DAY_NS, DAY_NS, dtype=np.int64)
    drift_ns = int(drift_hours * 3_600_000_000_000)
    time_cmp = (time_ref + drift_ns).astype(np.int64)

    lat = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)[:N_PIXELS]
    lon = np.array([-10.0, 0.0, 10.0, 20.0], dtype=np.float64)[:N_PIXELS]
    gpi = np.arange(N_PIXELS, dtype=np.int64)

    # Reference: per-pixel sinusoid. Different phase per pixel so
    # the per-pixel Pearson r is non-trivial (close to 1 but not
    # exactly), Spearman ranks vary, Kendall has concordant
    # pairs. Amplitude / baseline inside [0, 1] (volumetric soil
    # moisture).
    t = np.arange(N_DAYS, dtype=np.float64)
    ref_values = np.empty((N_DAYS, N_PIXELS), dtype=np.float64)
    for p in range(N_PIXELS):
        phase = p * (np.pi / N_PIXELS)
        ref_values[:, p] = np.clip(
            0.5 + 0.3 * np.sin(2.0 * np.pi * t / N_DAYS + phase),
            0.0,
            1.0,
        )

    # Comparison: reference + known bias + Gaussian noise. The
    # bias is large enough that ``bias`` is finite; the noise
    # std is small enough that ``pearson_r`` stays > 0.99 so the
    # metric kernels see a clean signal.
    rng = np.random.default_rng(seed=42)
    bias_per_pixel = np.array([0.05, 0.10, 0.15, 0.20], dtype=np.float64)[:N_PIXELS]
    noise = rng.normal(loc=0.0, scale=0.01, size=(N_DAYS, N_PIXELS))
    cmp_values = np.clip(ref_values + bias_per_pixel + noise, 0.0, 1.0)

    for path, t, v in (
        (ref_path, time_ref, ref_values),
        (cmp_path, time_cmp, cmp_values),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.rmtree(path)
        g = zarr.open_group(path, mode="w", zarr_format=3)
        g.create_array(
            "time",
            data=t,
            chunks=(t.shape[0],),
            attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
        )
        g.create_array("lat", data=lat, chunks=(lat.shape[0],))
        g.create_array("lon", data=lon, chunks=(lon.shape[0],))
        g.create_array("gpi", data=gpi, chunks=(gpi.shape[0],))
        g.create_array(
            VARIABLE,
            data=v,
            chunks=(min(t.shape[0], 365), N_PIXELS),
        )
        g.attrs["q4r_role"] = "ref-tests-fixture"
    return ref_path, cmp_path


def _align_to(ref_path: Path, cmp_path: Path, out_path: Path) -> Path:
    """Drive ``align.reference_driven`` on the (ref, cmp) pair
    and return the resulting pair-aligned zarr path."""
    # Import inside the function so the script's ``--help``
    # works without the package on PYTHONPATH.
    sys.path.insert(0, str(REPO_ROOT / "src"))
    import next_qa4raster.align as align

    aligned = align.reference_driven(
        [
            align.AlignedPair(
                reference=ref_path,
                comparison=cmp_path,
                output=out_path,
                variable=VARIABLE,
                window_hours=12.0,
            ),
        ],
    )
    return aligned[0]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Path to the committed fixture (default: {DEFAULT_OUTPUT.relative_to(REPO_ROOT)})",
    )
    p.add_argument(
        "--drift-hours",
        type=float,
        default=6.0,
        help=(
            "Positive drift on the comparison (hours). Default 6.0 — "
            "well inside the 12-hour window."
        ),
    )
    args = p.parse_args(argv)

    if args.output.exists():
        shutil.rmtree(args.output)

    # Sandbox-friendly: skip the stdlib `tempfile` cleanup path
    # entirely — the harness sandbox refuses `os.chmod` on the
    # `\\?\`-prefixed basetemp. We pick a deterministic
    # `target/test-output/ref-tests-fixture-build/` subdir and
    # rm-rf it ourselves at the end (the existing
    # `tests/align/build_fixtures.py` uses the same pattern).
    import uuid

    sandbox_work = REPO_ROOT / "target" / "test-output" / "ref-tests-fixture-build"
    if sandbox_work.exists():
        shutil.rmtree(sandbox_work, ignore_errors=True)
    sandbox_work.mkdir(parents=True, exist_ok=True)
    work_root = sandbox_work / uuid.uuid4().hex
    work_root.mkdir(parents=True, exist_ok=True)
    try:
        ref, cmp_ = _build_pair(work_root, drift_hours=args.drift_hours)
        aligned = _align_to(ref, cmp_, args.output)
    finally:
        shutil.rmtree(sandbox_work, ignore_errors=True)

    print(f"wrote: {aligned}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
