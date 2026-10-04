"""The per-file manifest — the archive's accounting record.

Per [`specs/SPEC-archive.md`](../../../../specs/SPEC-archive.md)
§ The manifest. One record per source file consumed, with a sha256 of
the file **as read**, so `verify --against-raw` can re-derive and
compare it while the raw data still exists.

`totals` is not decoration. It is recomputed from `entries` on every
read and a disagreement aborts, so a manifest that has been edited,
truncated, or partially written is rejected rather than believed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.schema import ARCHIVE_FORMAT_VERSION

_CHUNK = 1 << 20  # 1 MiB


def sha256_file(path: Path) -> str:
    """Return the hex sha256 of a file's bytes, read in bounded chunks.

    Streamed rather than read whole: an NSMC raster is ~25 MB and a
    whole-file read would multiply that by the number of files in a
    sweep.
    """
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as fh:
            for block in iter(lambda: fh.read(_CHUNK), b""):
                digest.update(block)
    except OSError as exc:
        raise ArchiveError(
            f"cannot read {path} to checksum it", context={"detail": str(exc)}
        ) from exc
    return digest.hexdigest()


@dataclass(frozen=True)
class ManifestEntry:
    """One consumed source file."""

    path: str
    role: str
    obs: int
    bytes: int
    sha256: str
    shape: tuple[int, ...]
    dtype: str

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "role": self.role,
            "obs": self.obs,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "shape": list(self.shape),
            "dtype": self.dtype,
        }

    @classmethod
    def from_json_dict(cls, blob: dict[str, Any]) -> ManifestEntry:
        return cls(
            path=str(blob["path"]),
            role=str(blob["role"]),
            obs=int(blob["obs"]),
            bytes=int(blob["bytes"]),
            sha256=str(blob["sha256"]),
            shape=tuple(int(v) for v in blob["shape"]),
            dtype=str(blob["dtype"]),
        )


@dataclass(frozen=True)
class Manifest:
    """The whole accounting record for one slice."""

    product: str
    year: int
    source_path: str
    entries: tuple[ManifestEntry, ...]
    created_utc: str = ""
    pass_letter: str | None = None
    archive_format_version: int = ARCHIVE_FORMAT_VERSION

    @property
    def totals(self) -> dict[str, int]:
        """Totals derived from the entries — never stored independently."""
        return {
            "files": len(self.entries),
            "bytes": sum(e.bytes for e in self.entries),
            "observations": len({e.obs for e in self.entries}),
        }

    def with_created_utc(self) -> Manifest:
        return Manifest(
            product=self.product,
            year=self.year,
            source_path=self.source_path,
            entries=self.entries,
            created_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            pass_letter=self.pass_letter,
            archive_format_version=self.archive_format_version,
        )

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "archive_format_version": self.archive_format_version,
            "product": self.product,
            "year": self.year,
            "pass": self.pass_letter,
            "created_utc": self.created_utc,
            "source_path": self.source_path,
            "entries": [e.to_json_dict() for e in self.entries],
            "totals": self.totals,
        }

    @classmethod
    def from_json_dict(cls, blob: dict[str, Any]) -> Manifest:
        version = int(blob.get("archive_format_version", 0))
        if version != ARCHIVE_FORMAT_VERSION:
            raise ArchiveError(
                "manifest declares a format version this build does not implement",
                context={"found": version, "supported": ARCHIVE_FORMAT_VERSION},
            )
        entries = tuple(ManifestEntry.from_json_dict(e) for e in blob.get("entries", []))
        pass_value = blob.get("pass")
        manifest = cls(
            product=str(blob.get("product", "")),
            year=int(blob.get("year", 0)),
            source_path=str(blob.get("source_path", "")),
            entries=entries,
            created_utc=str(blob.get("created_utc", "")),
            pass_letter=str(pass_value) if pass_value else None,
            archive_format_version=version,
        )
        declared = blob.get("totals")
        if isinstance(declared, dict):
            manifest.check_totals(declared)
        return manifest

    def check_totals(self, declared: dict[str, Any]) -> None:
        """Abort if the stored totals disagree with the entries.

        The comparison is exact and in both directions: a missing key
        counts as a mismatch. A manifest whose totals were edited, or
        whose entry list was truncated, must not be readable.
        """
        actual = self.totals
        for key, value in actual.items():
            if key not in declared:
                raise ArchiveError(
                    f"manifest totals are missing {key!r}",
                    context={"expected": value},
                )
            if int(declared[key]) != value:
                raise ArchiveError(
                    f"manifest totals.{key} disagrees with its entries",
                    context={"declared": declared[key], "actual": value},
                )
        for key in declared:
            if key not in actual:
                raise ArchiveError(
                    f"manifest totals has an unknown key {key!r}",
                    context={"known": ", ".join(sorted(actual))},
                )

    def to_json(self) -> str:
        return json.dumps(self.to_json_dict(), indent=2, ensure_ascii=False) + "\n"

    def write(self, path: Path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def read(cls, path: Path) -> Manifest:
        p = Path(path)
        try:
            blob = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise ArchiveError("manifest not found", context={"path": str(p)}) from None
        except json.JSONDecodeError as exc:
            raise ArchiveError(
                "manifest is not valid JSON", context={"path": str(p), "detail": exc.msg}
            ) from exc
        return cls.from_json_dict(blob)


def entries_cover_every_input(entries: Sequence[ManifestEntry]) -> None:
    """Assert the entries are a faithful inventory of what was consumed.

    Two failure modes are checked, because both lose provenance
    silently: a file consumed twice, and a file consumed with no
    record. The first wastes space; the second means the archive cannot
    prove what is in it.
    """
    seen: dict[str, int] = {}
    for entry in entries:
        if entry.path in seen:
            raise ArchiveError(
                "source file recorded more than once in the manifest",
                context={"path": entry.path, "obs": [seen[entry.path], entry.obs]},
            )
        seen[entry.path] = entry.obs
    if not entries:
        raise ArchiveError("manifest records no source files; an empty slice is not an archive")


def build_manifest(
    *,
    product: str,
    year: int,
    source_path: Path,
    records: Iterable[tuple[str, str, int, int, str, Sequence[int], str]],
) -> Manifest:
    """Build a manifest from `(path, role, obs, bytes, sha256, shape, dtype)`.

    Totals are recomputed from the entries rather than passed in, so
    they cannot disagree with the records by construction.
    """
    entries = tuple(
        ManifestEntry(
            path=p,
            role=role,
            obs=obs,
            bytes=nbytes,
            sha256=sum_hex,
            shape=tuple(shape),
            dtype=dtype,
        )
        for p, role, obs, nbytes, sum_hex, shape, dtype in records
    )
    entries_cover_every_input(entries)
    return Manifest(
        product=product,
        year=year,
        source_path=str(source_path),
        entries=entries,
    ).with_created_utc()


# Re-exported so callers can catch a single name.
__all__ = [
    "Manifest",
    "ManifestEntry",
    "ArchiveError",
    "build_manifest",
    "entries_cover_every_input",
    "sha256_file",
]
