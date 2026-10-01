"""Verify source_file_hashes scoping end-to-end.

Builds a fake source dir with 100 files, then runs:
  - source_file_hashes(src) with no scope -> hashes all 100
  - source_file_hashes(src, files=[one file]) -> hashes only that one
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from next_qa4raster_convert import sidecars


def main() -> None:
    base = Path(os.environ.get("TEMP")) / f"q4r_hash_{os.getpid()}"
    base.mkdir(parents=True, exist_ok=True)
    src = base / "src"
    src.mkdir()
    out = base / "out.zarr"
    out.mkdir()

    # 100 small files
    files = []
    for i in range(100):
        p = src / f"f_{i:04d}.bin"
        p.write_bytes(b"x" * (1 << 16))  # 64 KB each
        files.append(p)

    # Full walk
    t0 = time.perf_counter()
    full = sidecars.source_file_hashes(str(src), root=out, idempotency="off")
    full_t = time.perf_counter() - t0
    print(f"full walk: {len(full)} hashes in {full_t * 1000:.1f}ms", flush=True)

    # Scoped to one file
    t0 = time.perf_counter()
    scoped = sidecars.source_file_hashes(str(src), root=out, idempotency="off", files=[files[0]])
    scoped_t = time.perf_counter() - t0
    print(f"scoped to 1 file: {len(scoped)} hashes in {scoped_t * 1000:.1f}ms", flush=True)
    print(
        f"hash matches full walk for that file: "
        f"{scoped[files[0].as_posix()] == full[files[0].as_posix()]}",
        flush=True,
    )

    # Scoped to 5 files
    t0 = time.perf_counter()
    scoped = sidecars.source_file_hashes(str(src), root=out, idempotency="off", files=files[:5])
    scoped_t = time.perf_counter() - t0
    print(f"scoped to 5 files: {len(scoped)} hashes in {scoped_t * 1000:.1f}ms", flush=True)


if __name__ == "__main__":
    main()
