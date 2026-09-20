"""Writes the two `.q4r/` sidecar files for a converted dataset.

- ``chunk_hint.json`` — pixel-batch hint consumed by rust-core.
- ``source.json`` — provenance for human audit, with mtime-gated
  per-file SHA-256 hashes (SPEC-convert.md Resolved Decisions OQ3).

The on-disk layout and both JSON schemas are locked in
`SPEC-convert.md` § Sidecar hint format and § Provenance metadata.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from next_qa4raster_convert import chunk_hint as chunk_hint_mod
from next_qa4raster_convert.config import ConvertConfig

HASH_CACHE_NAME = ".hash_cache.json"
HASH_PREFIX = "sha256:"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return f"{HASH_PREFIX}{digest.hexdigest()}"


def _load_hash_cache(cache_path: Path) -> dict[str, str]:
    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_hash_cache(cache_path: Path, cache: dict[str, str]) -> None:
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


def source_file_hashes(
    source_path: str,
    *,
    root: Path,
    idempotency: str,
) -> dict[str, str]:
    """Compute mtime-gated SHA-256 hashes for every file under ``source_path``.

    Hashes are cached in ``<root>/.q4r/.hash_cache.json``. On re-runs,
    files whose (path, mtime, size) are unchanged are taken from the
    cache instead of re-hashed (SPEC-convert.md OQ3 = A). When
    ``idempotency == "off"``, no cache is read or written and every
    file is re-hashed fresh.
    """
    src = Path(source_path)
    if not src.exists():
        return {}
    # `storage_path` may be a single file (csv_stations) or a directory.
    files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file())
    if not files:
        return {}

    if idempotency != "off":
        cache_path = root / ".q4r" / HASH_CACHE_NAME
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache = _load_hash_cache(cache_path)

        # Fingerprint = mtime_ns + size; skip re-hash if unchanged.
        def fingerprint(p: Path) -> str:
            st = p.stat()
            return f"{st.st_mtime_ns}:{st.st_size}"

        result: dict[str, str] = {}
        changed = False
        for p in files:
            rel = p.as_posix()
            key = f"f:{rel}"
            fp = fingerprint(p)
            if idempotency == "mtime" and key in cache and cache[key].startswith(fp + " "):
                result[rel] = cache[key].split(" ", 1)[1]
                continue
            h = _sha256(p)
            result[rel] = h
            cache[key] = f"{fp} {h}"
            changed = True
        if changed:
            _save_hash_cache(cache_path, cache)
        return result

    # idempotency == "off": re-hash everything, no cache read/write.
    return {p.as_posix(): _sha256(p) for p in files}


def write_sidecars(
    output: Path,
    config: ConvertConfig,
    *,
    n_pixels: int,
    n_timesteps: int,
    converter_version: str,
) -> None:
    """Write ``chunk_hint.json`` and ``source.json`` under ``output/.q4r``."""
    q4r = output / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)

    hint = chunk_hint_mod.compute_chunk_hint(
        n_pixels=n_pixels,
        n_timesteps=n_timesteps,
        pixels_per_chunk=config.chunk_hint_pixels,
    )
    (q4r / "chunk_hint.json").write_text(json.dumps(hint, indent=2), encoding="utf-8")

    hashes = source_file_hashes(
        config.dataset.storage_path,
        root=output,
        idempotency=config.idempotency,
    )

    south, west, north, east = config.dataset.bbox
    provenance = {
        "version": 1,
        "short_name": config.dataset.short_name,
        "reader": config.dataset.reader,
        "source_path": config.dataset.storage_path,
        "variable": config.dataset.variable,
        "time_range": [config.time_range[0].isoformat(), config.time_range[1].isoformat()],
        "bbox": [south, west, north, east],
        "n_pixels": n_pixels,
        "n_timesteps": n_timesteps,
        "converted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "converter_version": converter_version,
        "source_file_hashes": hashes,
    }
    (q4r / "source.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True), encoding="utf-8"
    )


def read_sidecar_json(output: Path, name: str) -> dict[str, Any]:
    """Read a sidecar back for round-trip tests / tooling."""
    p = output / ".q4r" / name
    if not p.exists():
        raise FileNotFoundError(f"sidecar not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))
