"""Computation of the ``.q4r/chunk_hint.json`` sidecar.

The chunk-hint tells `rust-core` (via `zarrs`) the recommended
pixel-batch size for the streaming runner. Format is locked in
`SPEC-convert.md` § Sidecar hint format. If absent, rust-core falls
back to its built-in default of 256.
"""

from __future__ import annotations

from typing import Any


def compute_chunk_hint(
    *,
    n_pixels: int,
    n_timesteps: int,
    pixels_per_chunk: int | None = None,
) -> dict[str, Any]:
    """Build the chunk_hint.json payload.

    ``pixels_per_chunk`` defaults to the config value (or the
    conventional 256 when omitted) and is exposed as the
    ``pixels_per_chunk`` hint rust-core consumes. A ``rationale`` is
    recorded for humans; rust-core ignores it.

    The ``overrides`` map stays empty in v1 — no metric family needs a
    smaller batch than the default on the fixtures we target. It exists
    so future memory-hungry families (e.g. large bootstrap with long
    series) can declare a smaller per-family batch without a format
    bump.
    """
    ppc = pixels_per_chunk if pixels_per_chunk and pixels_per_chunk > 0 else 256
    # Rough per-chunk footprint in MB of f64 data for the rationale.
    chunk_bytes = ppc * n_timesteps * 8.0
    mb = chunk_bytes / (1024.0 * 1024.0)

    return {
        "version": 1,
        "pixels_per_chunk": ppc,
        "rationale": (f"default; ~{mb:.1f} MiB f64 (T={n_timesteps}, {ppc} px) per pixel-batch"),
        "overrides": {},
    }
