"""Writes the `.q4r/` sidecar files for a converted dataset.

- ``chunk_hint.json`` — pixel-batch hint consumed by rust-core.
- ``source.json`` — provenance for human audit, with mtime-gated
  per-file SHA-256 hashes (SPEC-convert.md Resolved Decisions OQ3).
- ``product_metadata.json`` — the source product's own ISO-19139
  metadata, split by lifetime (rev U). Audit surface; rust-core and
  align do not read it.

The on-disk layout and the JSON schemas are locked in
`SPEC-convert.md` § Sidecar hint format, § Provenance metadata and
§ ".q4r/product_metadata.json".
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from next_qa4raster_convert import chunk_hint as chunk_hint_mod
from next_qa4raster_convert import product_metadata, provenance
from next_qa4raster_convert.config import ConvertConfig

_LOGGER = logging.getLogger(__name__)

HASH_CACHE_NAME = ".hash_cache.json"
HASH_PREFIX = "sha256:"

#: Progress cadence for the provenance walk. Both bounds apply, whichever
#: fires first. The file count keeps a small walk from spamming, and the
#: interval keeps a walk over *large* files from going quiet: a full SMAP
#: year's 365 files are ~658 MB each, so 64 of them is 42 GB and ~16
#: minutes at this volume's 43 MB/s. A count-only cadence would have left
#: the first 16 minutes silent, which is the failure this reporting
#: exists to prevent, just moved earlier in the run.
_HASH_PROGRESS_EVERY = 64
_HASH_PROGRESS_SECONDS = 120.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return f"{HASH_PREFIX}{digest.hexdigest()}"


class _ProgressReporter:
    """Emits a progress line for the provenance walk, on a dual cadence.

    Reports when the file count, the interval, or completion is reached,
    whichever comes first. See :data:`_HASH_PROGRESS_SECONDS` for why a
    count-only cadence is not enough over large files.
    """

    def __init__(self, total: int, total_bytes: int | None) -> None:
        self._total = total
        self._total_bytes = total_bytes
        self._done_bytes = 0
        self._started = time.monotonic()
        self._last = self._started

    def tick(self, done: int, file_bytes: int) -> None:
        now = time.monotonic()
        final = done >= self._total
        due = (
            final
            or done % _HASH_PROGRESS_EVERY == 0
            or (now - self._last) >= _HASH_PROGRESS_SECONDS
        )
        if not due:
            return
        self._last = now
        elapsed = now - self._started
        if self._total_bytes is None:
            # read_members: file size is not what is being read, so
            # reporting bytes would be a lie. Counts and elapsed only.
            _LOGGER.info(
                "source_file_hashes: %d/%d files, %.0fs elapsed",
                done,
                self._total,
                elapsed,
            )
            return
        self._done_bytes += file_bytes
        rate = self._done_bytes / elapsed if elapsed > 0 else 0.0
        remaining = self._total_bytes - self._done_bytes
        eta = remaining / rate if rate > 0 else float("inf")
        _LOGGER.info(
            "source_file_hashes: %d/%d files, %.2f/%.2f GB, %.0fs elapsed, %s left",
            done,
            self._total,
            self._done_bytes / 1e9,
            self._total_bytes / 1e9,
            elapsed,
            _humanise(eta),
        )


def _humanise(seconds: float) -> str:
    """Render a duration for a log line, e.g. ``1h 34m``."""
    if seconds == float("inf") or seconds != seconds:  # inf / NaN
        return "unknown time remaining"
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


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
    files: Sequence[Path] | None = None,
    members: dict[str, list[str]] | None = None,
    unreadable: Sequence[Path] | None = None,
    fmt: str | None = None,
) -> tuple[dict[str, dict[str, str]], str]:
    """Compute mtime-gated SHA-256 hashes for every file under ``source_path``.

    Returns ``(hashes, scope)``. ``hashes`` maps each file's posix path
    to a member-key → digest map; the value is always a dict, so the
    shape is uniform across both scopes (the ``""`` key is the whole-file
    case). ``scope`` is ``provenance.SCOPE_READ_MEMBERS`` or
    ``provenance.SCOPE_WHOLE_FILE`` -- see
    :func:`provenance.resolve_scope` for why it is all-or-nothing.

    Hashes are cached in ``<root>/.q4r/.hash_cache.json``. On re-runs,
    files whose (path, mtime, size) are unchanged are taken from the
    cache instead of re-hashed (SPEC-convert.md OQ3 = A). When
    ``idempotency == "off"``, no cache is read or written and every
    file is re-hashed fresh.

    When ``files`` is provided, only those paths are hashed (the caller
    passes the exact set of files the reader actually opened for the
    configured ``time_range``). This keeps the first-run cost bounded
    by what was actually read instead of the entire archive — on a
    1.2 TB SMAP archive with ~1800 HDF5 files, a 1-day convert's hash
    work drops from >10 min to <1 s. The ``source_file_hashes`` map in
    ``.q4r/source.json`` remains complete for the converted time range;
    files outside that range were never read, so nothing about them is
    being asserted in the provenance record. The cache is still keyed by
    absolute path, so a later run that *does* read a previously-skipped
    file will hash it on first encounter.

    ``unreadable`` (SPEC-convert.md rev R) names files the reader opened
    but got no data from. They are dropped from the walk and never
    hashed: one truncated file must not push the whole record onto the
    whole-file path. ``write_sidecars`` records them in
    ``unreadable_files`` so the omission stays visible.
    """
    src = Path(source_path)
    if not src.exists():
        return {}, provenance.SCOPE_WHOLE_FILE
    if files is not None:
        # Caller-supplied file list; sort for stable cache writes.
        resolved = sorted({Path(f).resolve() for f in files}, key=lambda p: p.as_posix())
        resolved = [p for p in resolved if p.is_file()]
    else:
        # `storage_path` may be a single file (csv_stations) or a directory.
        resolved = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file())
    if unreadable:
        skip = {Path(f).resolve() for f in unreadable}
        resolved = [p for p in resolved if p not in skip]
    files = resolved
    if not files:
        return {}, provenance.SCOPE_WHOLE_FILE

    # Decided once, over the whole walk, before any file is touched.
    scope = provenance.resolve_scope(files, fmt=fmt, members=members)

    if idempotency != "off":
        cache_path = root / ".q4r" / HASH_CACHE_NAME
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache = _load_hash_cache(cache_path)

        # Fingerprint = mtime_ns + size; skip re-hash if unchanged.
        def fingerprint(p: Path) -> str:
            st = p.stat()
            return f"{st.st_mtime_ns}:{st.st_size}"

        result: dict[str, dict[str, str]] = {}
        changed = False
        total_bytes = sum(p.stat().st_size for p in files)

        # Cache hits are separated out first so the announced count is
        # the number that will actually be read from disk, not the
        # number of files the run happens to touch.
        to_hash: list[Path] = []
        for p in files:
            rel = p.as_posix()
            key = f"f:{rel}"
            fp = fingerprint(p)
            if idempotency == "mtime" and key in cache and cache[key].startswith(fp + " "):
                payload = cache[key].split(" ", 1)[1]
                result[rel] = json.loads(payload)
                continue
            to_hash.append(p)

        if not to_hash:
            _LOGGER.info(
                "source_file_hashes: %d file(s), all cache hits, %.2f GB, nothing to read",
                len(files),
                total_bytes / 1e9,
            )
            return result, scope

        todo_bytes = sum(p.stat().st_size for p in to_hash)
        _LOGGER.info(
            "source_file_hashes: %s, hashing %d of %d file(s)%s",
            scope,
            len(to_hash),
            len(files),
            (
                ""
                if scope == provenance.SCOPE_READ_MEMBERS
                else f", {todo_bytes / 1e9:.2f} GB to read"
            ),
        )

        reporter = _ProgressReporter(
            len(to_hash),
            None if scope == provenance.SCOPE_READ_MEMBERS else todo_bytes,
        )
        for done, p in enumerate(to_hash, start=1):
            digests = provenance.hash_file(p, scope=scope, members=members)
            result[p.as_posix()] = digests
            cache[f"f:{p.as_posix()}"] = f"{fingerprint(p)} {json.dumps(digests)}"
            changed = True
            reporter.tick(done, p.stat().st_size)

        if changed:
            _save_hash_cache(cache_path, cache)
        return result, scope

    # idempotency == "off": re-hash everything, no cache read/write.
    # Reported for the same reason as the cached path -- this one is
    # always a full re-read, so silence here is at least as misleading.
    _LOGGER.info(
        "source_file_hashes: %s, idempotency=off, re-hashing %d file(s) (no cache will be written)",
        scope,
        len(files),
    )
    todo_bytes = sum(p.stat().st_size for p in files)
    out: dict[str, dict[str, str]] = {}
    reporter = _ProgressReporter(
        len(files),
        None if scope == provenance.SCOPE_READ_MEMBERS else todo_bytes,
    )
    for done, p in enumerate(files, start=1):
        out[p.as_posix()] = provenance.hash_file(p, scope=scope, members=members)
        reporter.tick(done, p.stat().st_size)
    return out, scope


def write_sidecars(
    output: Path,
    config: ConvertConfig,
    *,
    n_pixels: int,
    n_timesteps: int,
    converter_version: str,
    files: Sequence[Path] | None = None,
    members: dict[str, list[str]] | None = None,
    unreadable: Sequence[Path] | None = None,
) -> None:
    """Write ``chunk_hint.json`` and ``source.json`` under ``output/.q4r``.

    ``files`` (when supplied) scopes the ``source_file_hashes`` walk to
    the exact set the reader opened for this convert call — see
    :func:`source_file_hashes` for the cache contract.

    ``members`` maps each opened file's posix path to the members the
    reader consumed from it. The reader's format is taken from
    ``config``, and either the format or ``members`` being absent keeps
    the whole-file guarantee. The resolved ``hash_scope`` is written
    into ``source.json`` so the record never overstates itself.

    ``unreadable`` lists files the reader opened but got no data from
    (SPEC-convert.md rev R). They are excluded from the hash walk and
    written to ``unreadable_files``.
    """
    q4r = output / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)

    # Reused below: the hash walk and the product-metadata read are gated
    # on the same thing — whether the source has HDF5-internal structure.
    scope_fmt = provenance.reader_format(config)

    hint = chunk_hint_mod.compute_chunk_hint(
        n_pixels=n_pixels,
        n_timesteps=n_timesteps,
        pixels_per_chunk=config.chunk_hint_pixels,
    )
    (q4r / "chunk_hint.json").write_text(json.dumps(hint, indent=2), encoding="utf-8")

    hashes, scope = source_file_hashes(
        config.dataset.storage_path,
        root=output,
        idempotency=config.idempotency,
        files=files,
        members=members,
        unreadable=unreadable,
        fmt=scope_fmt,
    )

    south, west, north, east = config.dataset.bbox
    record = {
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
        "hash_scope": scope,
        "source_file_hashes": hashes,
        # rev R. Written even when empty: the omission from
        # source_file_hashes is what makes hash_scope true, so the two
        # fields only mean anything together.
        "unreadable_files": sorted(Path(f).resolve().as_posix() for f in (unreadable or ())),
    }
    # rev T. Omitted wholesale when the dataset was not built from an
    # archive slice — absent, never null (SPEC-convert.md § Archive
    # provenance link). Reading the slice's manifest here rather than
    # opening the store keeps the record's version and its hash coming
    # from the same published file.
    archive = provenance.archive_provenance(config.dataset)
    if archive:
        record.update(archive)
    (q4r / "source.json").write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")

    # rev U. `files` is the same ordered list the time axis was built
    # from, which is what makes `per_timestep.rows[k]` a description of
    # `time[k]`. Omitted entirely when the run had no source files, so
    # the file's presence means "this run had something to record".
    #
    # An audit surface only: rust-core and align do not read it, and must
    # not come to depend on it (SPEC-convert.md § product_metadata).
    product_metadata.write_product_metadata(
        output, files, reader_format=scope_fmt, unreadable=unreadable
    )


def read_sidecar_json(output: Path, name: str) -> dict[str, Any]:
    """Read a sidecar back for round-trip tests / tooling."""
    p = output / ".q4r" / name
    if not p.exists():
        raise FileNotFoundError(f"sidecar not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))
