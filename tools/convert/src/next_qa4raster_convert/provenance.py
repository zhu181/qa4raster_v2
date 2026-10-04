r"""Content hashing for convert provenance (SPEC-convert.md rev Q).

Task 105, following Task 104. Task 104 measured a full SMAP year's
provenance step at **5 562 s (92.7 min)** hashing 240.19 GB, and found
the cause: a whole-file SHA-256 over files the convert reads only
**5.6%** of. The bytes are not read twice -- the hash reads all of each
file once, on purpose -- so no I/O restructuring recovers them. The
lever is to assert less: hash the members the reader actually read.

What a digest covers
--------------------
A *member* is a unit the reader consumed. For ``hdf5_smap`` that is one
configured ``variable.path`` per file. For formats with no internal
structure (ENVI, GeoTIFF, CSV) a member is the whole file, under the
member key ``""`` -- identical to the pre-rev-Q behaviour.

The digest is SHA-256 over a canonical pre-image, not the raw byte
stream: shape, then the dtype's byte order and width as text, then the
dataset's bytes.

The pre-image exists for two reasons. The SMAP subdatasets are
**gzip-compressed and chunked** (``layout=2``, ``chunks=(1, 3856)``), so
the on-disk compressed bytes are not a stable unit -- ``get_raw_data()``
does not apply and this h5py does not expose it. And the decoded array
is the better provenance subject regardless: two archives compressed
differently but holding identical science hash identically. Shape and
dtype go in so a reinterpretation of the same bytes cannot collide, and
the byte order is pinned so the digest does not depend on the host's
endianness.

Strength
--------
A ``read_members`` record does not detect a change confined to the part
of a file that was never read. That is a real reduction in strength, and
it is the right trade only because unread bytes cannot have changed the
output. :data:`SCOPE_WHOLE_FILE` remains correct for anything that
cannot enumerate its members.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

#: Only the members the reader consumed were hashed.
SCOPE_READ_MEMBERS = "read_members"

#: Every byte of each file was hashed. The member key is ``""``.
SCOPE_WHOLE_FILE = "whole_file"

#: Member key standing for "the whole file" under SCOPE_WHOLE_FILE.
WHOLE_FILE_MEMBER = ""

_CHUNK = 1024 * 1024


def hash_whole_file(path: Path) -> str:
    """SHA-256 of the entire file, as ``sha256:<hex>``."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(_CHUNK):
            h.update(block)
    return f"sha256:{h.hexdigest()}"


def _digest_array(arr: np.ndarray) -> str:
    """SHA-256 over ``(shape, dtype, bytes)`` with byte order pinned.

    h5py hands back arrays in the dataset's stored order, so a
    big-endian file arrives big-endian here. Normalising to little
    endian makes the digest a property of the *values* rather than of
    how the producer happened to write them.
    """
    arr = np.ascontiguousarray(arr)
    canonical = arr.astype(arr.dtype.newbyteorder("<"), copy=False)
    h = hashlib.sha256()
    h.update(json.dumps({"shape": list(arr.shape), "dtype": str(canonical.dtype)}).encode())
    h.update(canonical.tobytes(order="C"))
    return f"sha256:{h.hexdigest()}"


def hash_hdf5_members(path: Path, members: Sequence[str]) -> dict[str, str]:
    """Digest each named HDF5 dataset in ``path``.

    Raises ``KeyError`` if a member is absent -- a member the reader
    claims to have read but that is not in the file means the reader and
    the file disagree, and silently hashing the rest would produce a
    record that looks complete and is not.
    """
    import h5py

    with h5py.File(path, "r") as f:
        for member in members:
            if member not in f:  # h5py membership test, avoids materialising
                raise KeyError(f"{path}: member {member!r} is not in the file")
        return {member: _digest_array(f[member][...]) for member in members}


def reader_format(config: object) -> str | None:
    """The reader's ``format`` option, which decides the hash scope.

    ``geo_raster_file`` is the only reader whose sources have internal
    structure worth hashing member-wise; everything else has no member
    enumeration and keeps whole-file hashing, which is stronger.
    """
    dataset = getattr(config, "dataset", None)
    return (getattr(dataset, "reader_options", None) or {}).get("format")


def resolve_scope(
    files: Sequence[Path],
    *,
    fmt: str | None,
    members: dict[str, list[str]] | None,
) -> str:
    """Decide which guarantee this record can honestly make.

    **All or nothing, deliberately.** If *any* file in the walk cannot
    report its members, the whole record is :data:`SCOPE_WHOLE_FILE`. A
    per-file mixture is not representable in the schema, and a record
    that quietly hashed some files weakly while labelling itself
    ``read_members`` would be worse than either alternative -- it would
    be wrong in the direction that looks like strength.
    """
    if fmt != "hdf5_smap" or not members:
        return SCOPE_WHOLE_FILE
    for p in files:
        if not members.get(p.as_posix()):
            return SCOPE_WHOLE_FILE
    return SCOPE_READ_MEMBERS


def hash_file(
    path: Path,
    *,
    scope: str,
    members: dict[str, list[str]] | None = None,
) -> dict[str, str]:
    """Digest one source file according to an already-resolved ``scope``.

    ``scope`` must come from :func:`resolve_scope` over the *whole* walk;
    this function does not second-guess it, because deciding per file is
    exactly the inconsistency the resolver exists to prevent.
    """
    if scope == SCOPE_READ_MEMBERS:
        assert members is not None  # guaranteed by resolve_scope
        return hash_hdf5_members(path, members[path.as_posix()])
    return {WHOLE_FILE_MEMBER: hash_whole_file(path)}


# --- archive provenance (SPEC-convert.md rev T) -----------------------------

#: Sidecar path of the slice manifest, relative to the slice root.
ARCHIVE_MANIFEST_RELPATH = (".q4r", "manifest.json")

#: The reader name that consumes a published archive slice.
ARCHIVE_READER = "archive"


def archive_provenance(dataset: object) -> dict[str, Any] | None:
    """The three archive keys for ``source.json``, or ``None``.

    Per `SPEC-convert.md` rev T § Archive provenance link, a store built
    from an archive slice records which slice it came from, which format
    version that slice declares, and the SHA-256 of the slice's
    manifest. Together they make any QA store on disk traceable to the
    exact archive bytes that produced it — which is the point of the
    archive existing at all, and the only thing that survives after the
    raw data is deleted.

    Returns ``None`` — meaning *omit every key* — when the reader is not
    ``archive``. Absent, never null: a null would claim the question was
    asked and answered "no archive", when the truth is "this dataset was
    never built from one". The existing convention in this record is that
    optional blocks are omitted rather than emptied.

    Everything is read from the **manifest file alone**, never by opening
    the zarr group. The manifest is the published record; re-deriving
    the version from a second source would create a second answer to a
    question that should have exactly one.
    """
    if getattr(dataset, "reader", None) != ARCHIVE_READER:
        return None
    options = getattr(dataset, "reader_options", None) or {}
    raw_path = options.get("archive_path")
    if not raw_path:
        # The reader would have refused to open without it, so reaching
        # here means the sidecar is being written by a path that never
        # read the slice. Record nothing rather than guess.
        return None

    slice_path = Path(str(raw_path))
    manifest_path = slice_path.joinpath(*ARCHIVE_MANIFEST_RELPATH)
    if not manifest_path.is_file():
        # A slice without a manifest is anomalous, and the archive
        # reader treats it as readable. Here it is not: claiming
        # traceability we cannot evidence would be worse than having
        # none, so the hash is simply omitted.
        return {"archive_slice": slice_path.resolve().as_posix()}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"archive_slice": slice_path.resolve().as_posix()}

    return {
        "archive_slice": slice_path.resolve().as_posix(),
        "archive_format_version": manifest.get("archive_format_version"),
        "archive_manifest_sha256": hash_whole_file(manifest_path),
    }
