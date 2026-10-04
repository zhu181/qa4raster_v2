"""Product-specific source discovery and reading.

One module per product, each responsible for two things: finding the
source files for a slice, and reading one of them. Everything else —
the layout, the time axis, the manifest, the atomic publish — is
shared, because Task 109 measured NSMC and FY-3 to be the same 0.1°
3600 x 1800 grid and there is no reason to have two of everything.

**The three rules that apply to every product:**

1. **Sort by the date parsed out of the filename.** Directory
   enumeration order is filesystem-dependent and will silently produce
   a time-scrambled archive on a different machine.
2. **`U` is the number of files present**, never the calendar day
   count. NSMC's years are irregular — 2002 has 196 days, 2024 has 271
   — and a partial year is a partial slice, not a padded one.
3. **A missing day and a corrupt day are different things.** A day
   absent from the source is normal and is recorded by its absence. A
   day present but unreadable aborts the slice: a silently skipped file
   is an archive that lies about its own contents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from next_qa4raster_archive.errors import ArchiveError

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def date_to_ns(day: date) -> int:
    """Convert a date to nanoseconds since the Unix epoch, exactly.

    Built from `timedelta` components rather than
    `timestamp() * 1e9`: 1.5e18 nanoseconds exceeds float64's exact
    integer range (~9e15), so the float path would silently shift
    timestamps by a few hundred nanoseconds.
    """
    delta = datetime(day.year, day.month, day.day, tzinfo=UTC) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000_000


@dataclass(frozen=True)
class DatedSource:
    """One source file, with the observation date taken from its name."""

    path: Path
    day: date

    @property
    def size(self) -> int:
        return self.path.stat().st_size


def _parse_yyyymmdd(text: str, *, path: Path) -> date:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError as exc:
        raise ArchiveError(
            "source filename does not contain a valid YYYYMMDD date",
            context={"file": path.name, "got": text},
        ) from exc


def discover_dated_sources(
    source_dir: Path,
    pattern: str,
    *,
    year: int | None = None,
) -> list[DatedSource]:
    """Find the source files in `source_dir` and order them by date.

    Ordering is by the date parsed from each filename, never by glob
    order. A file matching the glob whose name does not yield a date is
    an error rather than something to skip — an archive that silently
    drops a file it could not interpret is worse than one that stops.
    """
    directory = Path(source_dir)
    if not directory.is_dir():
        raise ArchiveError("source_path is not a directory", context={"path": str(directory)})

    found = sorted(directory.glob(pattern))
    if not found:
        raise ArchiveError(
            "no source files matched the configured pattern",
            context={"path": str(directory), "pattern": pattern},
        )

    sources: list[DatedSource] = []
    for path in found:
        if not path.is_file():
            continue
        match = re.search(r"(\d{8})", path.stem)
        if match is None:
            raise ArchiveError(
                "cannot determine the observation date from this filename",
                context={"file": path.name},
            )
        day = _parse_yyyymmdd(match.group(1), path=path)
        if year is not None and day.year != year:
            raise ArchiveError(
                f"{path.name} is dated {day.isoformat()}, which is not in the "
                f"configured year {year}",
                context={"file": path.name},
            )
        sources.append(DatedSource(path=path, day=day))

    # Sort by date, then by name so equal dates are deterministic.
    sources.sort(key=lambda s: (s.day, s.path.name))

    seen: dict[date, Path] = {}
    for src in sources:
        if src.day in seen:
            raise ArchiveError(
                "two source files claim the same observation date",
                context={"date": src.day.isoformat(), "files": [seen[src.day].name, src.path.name]},
            )
        seen[src.day] = src.path
    return sources


def summarise(sources: list[DatedSource]) -> dict:
    """A plan summary for `--dry-run` and for logging."""
    return {
        "files": len(sources),
        "bytes": sum(s.size for s in sources),
        "first": sources[0].day.isoformat(),
        "last": sources[-1].day.isoformat(),
        "days_missing": _missing_days(sources),
    }


def _missing_days(sources: list[DatedSource]) -> list[str]:
    """Days absent between the first and last source file.

    Reported, never padded. A 363-day year is a 363-day slice; the gap
    is information about the source, and filling it in would be a
    fabrication.
    """
    if len(sources) < 2:
        return []
    present = {s.day for s in sources}
    out: list[str] = []
    cursor = sources[0].day
    last = sources[-1].day
    while cursor <= last:
        if cursor not in present:
            out.append(cursor.isoformat())
        cursor = date.fromordinal(cursor.toordinal() + 1)
    return out


def for_product(name: str) -> Any:
    """Return the product module handling `name`.

    Imported lazily so that adding a product does not make every
    command pay for it, and so a missing module surfaces as a clear
    error at the point of use.
    """
    if name == "nsmc":
        from next_qa4raster_archive.products import nsmc

        return nsmc
    if name in ("fy3b", "fy3c", "fy3d"):
        from next_qa4raster_archive.products import fy3

        return fy3
    raise ArchiveError("no product module for this product", context={"product": name})
