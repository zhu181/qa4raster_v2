"""Fixture builder for `rust-core/tests/fixtures/`.

Generates the committed zarr stores that the rust-core smoke /
streaming / bootstrap tests consume. Per `specs/SPEC-rust-core.md` §
Testing Strategy:

- `tiny/`  — 1 pixel × 100 timesteps, used for one metric family per fixture.
- `standard/` — 100 pixels × 1000 timesteps, used for streaming + bootstrap.

Each fixture is a zarr v3 store with no sharding and no compression,
chosen so both `zarr-python` (3.x) and `zarrs` 0.23 can open it without
contention. v3 packs each chunk's metadata + data into one file per
chunk, which keeps the fixture tree shallow (one `zarr.json` per array
plus one chunk blob per chunk — about half the file count of v2).
Deterministic RNG (seed `42`) so test outcomes are stable.

Schema (mirrors what `tools/convert/` will produce for real datasets):

- `time`  (T,) int64 — nanoseconds since Unix epoch.
- `lat`   (N,) float64 — per-pixel latitude.
- `lon`   (N,) float64 — per-pixel longitude.
- `gpi`   (N,) int64 — per-pixel grid-point identifier.
- `soil_moisture` (T, N) float64 — the variable of interest, NaN for
  invalid timesteps.

Data is constructed deterministically so that every smoke test has
known reference values:

- Reference is a sinusoid + linear drift.
- Each comparison adds a known bias + noise so Pearson, RMSD, etc.
  have closed-form checks available to the rust-core tests.

Run from repo root with the dev env active:

    uv run python crates/rust-core/tests/fixtures/build.py
    # or:
    python crates/rust-core/tests/fixtures/build.py

Hand-editing the generated fixtures is forbidden by AGENTS.md
"Never: hand-edit zarr fixtures" — always re-run this script.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import zarr

# Fixed RNG seed so fixtures are byte-stable across regenerations.
SEED = 42

# Default `soil_moisture` variable name, matching the convention in
# SPEC-rust-core.md § Public Rust API.
VARIABLE = "soil_moisture"


def _generate_signal(n_timesteps: int, base_phase: float) -> np.ndarray:
    """Sinusoid + linear drift, clipped to [0, 1] (volumetric soil moisture)."""
    t = np.arange(n_timesteps, dtype=np.float64)
    raw = 0.2 + 0.3 * np.sin(2.0 * np.pi * t / 365.25 + base_phase) + 0.0005 * t
    # Clip to the physically meaningful range — soil moisture is a
    # volumetric fraction in [0, 1].
    return np.clip(raw, 0.0, 1.0)


def write_dataset(
    root: Path,
    n_pixels: int,
    n_timesteps: int,
    *,
    rng: np.random.Generator,
    data_dtype: str = "<f8",
    values: np.ndarray | None = None,
) -> None:
    """Write one dataset zarr group at `root`.

    The group contains: `time`, `lat`, `lon`, `gpi`, and one variable
    (`soil_moisture`) with the documented dtype + shape.

    `data_dtype` and `values` exist for the dtype-parity fixtures
    (see `write_dtype_parity`). Both default to the historical
    float64 behaviour, so the committed `tiny/` and `standard/`
    fixtures are byte-identical to before this parameter was added.
    """
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    # Time axis: ns since epoch, daily cadence starting 2020-01-01 UTC.
    start_ns = np.datetime64("2020-01-01T00:00:00", "ns").astype(np.int64)
    time_ns = start_ns + np.arange(n_timesteps, dtype=np.int64) * 86_400_000_000_000

    # Geo coordinates: simple 10×10 lat/lon grid; with n_pixels != 100 we
    # fall back to a linear ramp so the fixture still has well-defined
    # lat/lon arrays.
    lat = np.linspace(-89.0, 89.0, n_pixels, dtype=np.float64)
    lon = np.linspace(-179.0, 179.0, n_pixels, dtype=np.float64)
    gpi = np.arange(n_pixels, dtype=np.int64)

    # Reference: per-pixel phase offset so each pixel sees a different
    # sinusoid — Pearson r between pixels stays high but not 1.0.
    base_phases = rng.uniform(0.0, 2.0 * np.pi, size=n_pixels)
    ref_signal = np.stack(
        [_generate_signal(n_timesteps, float(p)) for p in base_phases],
        axis=1,
    )
    if values is not None:
        ref_signal = values

    # The fixture group holds only the reference. Comparison fixtures
    # are generated separately so per-test bias / noise are stable.
    # zarr_format=3 packs each chunk's metadata + data into one file
    # per chunk, halving the per-array file count vs v2.
    group = zarr.open_group(
        str(root),
        mode="w",
        zarr_format=3,
    )
    group.create_array(
        name="time",
        shape=(n_timesteps,),
        dtype="<i8",
        chunks=(n_timesteps,),
        fill_value=0,
    )
    group.create_array(
        name="lat",
        shape=(n_pixels,),
        dtype="<f8",
        chunks=(n_pixels,),
        fill_value=0.0,
    )
    group.create_array(
        name="lon",
        shape=(n_pixels,),
        dtype="<f8",
        chunks=(n_pixels,),
        fill_value=0.0,
    )
    group.create_array(
        name="gpi",
        shape=(n_pixels,),
        dtype="<i8",
        chunks=(n_pixels,),
        fill_value=0,
    )
    group.create_array(
        name=VARIABLE,
        shape=(n_timesteps, n_pixels),
        dtype=data_dtype,
        # Chunk by time so each pixel's column is recoverable
        # without reading the whole (T, N) tensor — matches the
        # rust-core streaming contract.
        chunks=(min(n_timesteps, 100), n_pixels),
        fill_value=np.float64("nan"),
    )

    group["time"][:] = time_ns
    group["lat"][:] = lat
    group["lon"][:] = lon
    group["gpi"][:] = gpi
    group[VARIABLE][:] = ref_signal


def write_tiny(out_root: Path) -> None:
    """Tiny fixture: 1 pixel × 100 timesteps, used by per-metric smoke tests."""
    rng = np.random.default_rng(SEED)
    write_dataset(
        out_root / "tiny" / "ref",
        n_pixels=1,
        n_timesteps=100,
        rng=rng,
    )
    write_dataset(
        out_root / "tiny" / "cmp",
        n_pixels=1,
        n_timesteps=100,
        rng=rng,
    )


def write_standard(out_root: Path) -> None:
    """Standard fixture: 100 pixels × 1000 timesteps, used by streaming tests."""
    rng = np.random.default_rng(SEED)
    write_dataset(
        out_root / "standard" / "ref",
        n_pixels=100,
        n_timesteps=1000,
        rng=rng,
    )
    # Comparison datasets: one for pairwise, two more for tcol.
    write_dataset(
        out_root / "standard" / "cmp",
        n_pixels=100,
        n_timesteps=1000,
        rng=rng,
    )
    write_dataset(
        out_root / "standard" / "cmp_b",
        n_pixels=100,
        n_timesteps=1000,
        rng=rng,
    )
    write_dataset(
        out_root / "standard" / "cmp_c",
        n_pixels=100,
        n_timesteps=1000,
        rng=rng,
    )


def write_dtype_parity(out_root: Path) -> None:
    """Two stores carrying **bit-identical values** at different widths.

    Added for `SPEC-rust-core.md` rev per ADR-0046, Resolved Decision
    #12: `convert` writes `float32` data arrays, and the reader widens
    them to `f64` at the read boundary. The claim that this widening is
    *exact* — and therefore cannot move a pinned metric value — is only
    meaningful if the two stores hold the same numbers. If the `f64`
    store carried extra precision the test would be measuring something
    else entirely.

    So both stores are seeded from values that have been **rounded
    through `float32` first** (`astype(f32).astype(f64)`). Every value
    in the `f64` store is exactly representable in `f32`, which makes
    storage width the *only* difference between the two trees.
    """
    rng = np.random.default_rng(SEED)
    n_pixels, n_timesteps = 10, 200

    base_phases = rng.uniform(0.0, 2.0 * np.pi, size=n_pixels)
    ref = np.stack(
        [_generate_signal(n_timesteps, float(p)) for p in base_phases], axis=1
    )
    # A correlated comparison: bias + small noise, so every metric is
    # finite and non-degenerate (a constant comparison would make
    # pearson_r 0/0 and the parity assertion vacuous).
    cmp = ref + 0.02 + rng.normal(0.0, 0.01, size=ref.shape)

    # Round-trip through float32 so both trees hold the same numbers.
    ref = ref.astype(np.float32).astype(np.float64)
    cmp = cmp.astype(np.float32).astype(np.float64)

    for sub, dtype, values in (
        ("f32", "<f4", (ref, cmp)),
        ("f64", "<f8", (ref, cmp)),
    ):
        write_dataset(
            out_root / "parity" / sub / "ref",
            n_pixels=n_pixels,
            n_timesteps=n_timesteps,
            rng=rng,
            data_dtype=dtype,
            values=values[0],
        )
        write_dataset(
            out_root / "parity" / sub / "cmp",
            n_pixels=n_pixels,
            n_timesteps=n_timesteps,
            rng=rng,
            data_dtype=dtype,
            values=values[1],
        )


def main() -> None:
    here = Path(__file__).resolve().parent
    write_tiny(here)
    write_standard(here)
    write_dtype_parity(here)
    print(f"Wrote fixtures to {here}")


if __name__ == "__main__":
    main()