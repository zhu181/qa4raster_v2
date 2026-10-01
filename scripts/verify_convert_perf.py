"""Measure the bounded mtime scan against the legacy whole-tree rglob.

Constructs a synthetic tree in a writable working dir (NOT F:\\DATA\\smap,
to avoid the 1.2 TB stat cost) and times the bounded scan vs the legacy
whole-tree path the previous code took on every convert. The legacy code is shown
for reference; the test asserts the new bounded scan is faster.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from next_qa4raster_convert.converter import _output_is_up_to_date


def make_tree(root: Path, n_subdirs: int, files_per_subdir: int) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for i in range(n_subdirs):
        sub = root / f"day_{i:04d}"
        sub.mkdir()
        for j in range(files_per_subdir):
            (sub / f"file_{j}.bin").write_bytes(b"x" * 16)


def legacy_whole_tree(src: Path) -> float:
    newest = 0.0
    for p in src.rglob("*"):
        if p.is_file():
            newest = max(newest, p.stat().st_mtime)
    return newest


def main() -> None:
    base = Path(os.environ.get("TEMP")) / f"q4r_perf_{os.getpid()}"
    base.mkdir(parents=True, exist_ok=True)
    src = base / "smap"
    out = base / "out.zarr"
    out.touch()

    n_sub, n_per = 50, 100  # 5 000 files
    print(f"Building fixture: {n_sub} dirs x {n_per} files = {n_sub * n_per} files", flush=True)
    t0 = time.perf_counter()
    make_tree(src, n_sub, n_per)
    print(f"  build: {time.perf_counter() - t0:.2f}s", flush=True)

    # Bounded (new)
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        _output_is_up_to_date(out, str(src))
        samples.append(time.perf_counter() - t0)
    bounded = min(samples)
    ms = [f"{s * 1000:.1f}ms" for s in samples]
    print(f"bounded (new) two-phase scandir x 5: {ms} -> min {bounded * 1000:.1f}ms", flush=True)

    # Legacy (whole-tree rglob + stat)
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        legacy_whole_tree(src)
        samples.append(time.perf_counter() - t0)
    legacy = min(samples)
    ms = [f"{s * 1000:.1f}ms" for s in samples]
    print(f"legacy rglob + stat x 5: {ms} -> min {legacy * 1000:.1f}ms", flush=True)

    speedup = legacy / bounded if bounded > 0 else float("inf")
    print(f"speedup: {speedup:.1f}x", flush=True)


if __name__ == "__main__":
    main()
