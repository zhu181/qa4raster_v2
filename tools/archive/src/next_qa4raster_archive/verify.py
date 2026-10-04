"""Verification: is this archive still what it claims to be?

Two levels, and the difference is the whole point:

- `verify_slice(path)` checks the archive against **its own manifest**.
  It catches a truncated, edited, or partially-copied store, and it
  works forever — even after the raw data is gone.
- `verify_against_raw(path, source_dir)` additionally re-reads the
  **original source files** and compares cell for cell. It is the only
  check that detects a *silent* fidelity loss, because it compares
  against the truth rather than against the archive's own
  bookkeeping. It is runnable **only while the raw data still exists**,
  which makes it the pre-deletion gate (Task 120).

`verify` reports through `ArchiveError` deliberately. A silent verify
is worse than no verify.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import zarr

from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.manifest import Manifest, sha256_file
from next_qa4raster_archive.schema import (
    ARCHIVE_FORMAT_VERSION,
    ARCHIVE_FORMAT_VERSION_KEY,
    ATTR_PASS,
    ATTR_PRODUCT,
    ATTR_SOURCE_PATH,
    ATTR_YEAR,
    MANIFEST_NAME,
    OBS_ARRAY,
    SIDECAR_DIR,
    TIME_ARRAY,
)

#: How many pixels may differ before a comparison is reported as a
#: failure rather than a count. Exact equality is the contract; this
#: exists only to make the error message useful.
_MISMATCH_PREAMBLE = "archive values differ from the source"


@dataclass
class VerifyReport:
    """What a verification found."""

    output: Path
    entries: int
    observations: int
    cells_compared: int = 0
    against_raw: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def summary(self) -> str:
        head = (
            f"{'PASS' if self.ok else 'FAIL'}  {self.output}\n"
            f"  entries        : {self.entries}\n"
            f"  observations   : {self.observations}"
        )
        if self.against_raw:
            head += f"\n  cells compared : {self.cells_compared} (against raw sources)"
        if self.problems:
            head += "\n  problems       :\n" + "\n".join(f"    - {p}" for p in self.problems)
        return head


def _load(output: Path) -> tuple[zarr.Group, Manifest]:
    output = Path(output)
    if not output.is_dir():
        raise ArchiveError("archive not found", context={"path": str(output)})
    manifest_path = output / SIDECAR_DIR / MANIFEST_NAME
    manifest = Manifest.read(manifest_path)  # validates totals on read
    return zarr.open_group(output, mode="r"), manifest


def verify_slice(output: Path) -> VerifyReport:
    """Check a slice against its own manifest."""
    output = Path(output)
    group, manifest = _load(output)
    problems: list[str] = []

    version = group.attrs.get(ARCHIVE_FORMAT_VERSION_KEY)
    if version != ARCHIVE_FORMAT_VERSION:
        problems.append(
            f"root attr archive_format_version is {version!r}, expected {ARCHIVE_FORMAT_VERSION}"
        )
    for key, expected in (
        (ATTR_PRODUCT, manifest.product),
        (ATTR_YEAR, manifest.year),
        (ATTR_SOURCE_PATH, manifest.source_path),
        (ATTR_PASS, manifest.pass_letter),
    ):
        actual = group.attrs.get(key)
        if actual != expected:
            problems.append(f"root attr {key} is {actual!r}, manifest says {expected!r}")
    if manifest.pass_letter is None and ATTR_PASS in group.attrs:
        problems.append(
            f"root attr {ATTR_PASS} is {group.attrs[ATTR_PASS]!r}, but the manifest records no pass"
        )

    n_obs = manifest.totals["observations"]
    for name in (TIME_ARRAY, OBS_ARRAY):
        if name not in group:
            problems.append(f"missing required array {name!r}")
        elif group[name].shape[0] != n_obs:
            problems.append(f"{name} has {group[name].shape[0]} entries, manifest says {n_obs}")

    for entry in manifest.entries:
        for variable, role in _roles(manifest):
            if entry.role == role and variable not in group:
                problems.append(f"manifest references {variable!r}, which is not in the store")

    return VerifyReport(
        output=output,
        entries=manifest.totals["files"],
        observations=n_obs,
        problems=problems,
    )


def _roles(manifest: Manifest) -> list[tuple[str, str]]:
    """(variable name, manifest role) pairs present in this manifest."""
    roles = {entry.role for entry in manifest.entries}
    out = []
    for role in sorted(roles):
        if role.startswith("variable:"):
            out.append((role.split(":", 1)[1], role))
    return out


def verify_against_raw(
    output: Path,
    source_dir: Path,
    *,
    read_source: Callable[[Path], np.ndarray],
    limit: int | None = None,
) -> VerifyReport:
    """Re-read the original sources and compare cell for cell.

    Compares three things per file: the sha256 of the source as it is
    now, the source's geometry, and every value. `limit` caps how many
    observations are checked, for a quick spot-check of a full-year
    slice; the default checks all of them.
    """
    output = Path(output)
    group, manifest = _load(output)
    report = verify_slice(output)
    problems = list(report.problems)

    checked = 0
    cells = 0
    for entry in manifest.entries:
        if limit is not None and checked >= limit:
            break
        path = Path(entry.path)
        if not path.is_file():
            problems.append(f"source file listed in the manifest is gone: {path}")
            continue

        digest = sha256_file(path)
        if digest != entry.sha256:
            problems.append(
                f"sha256 mismatch for {path.name}: manifest {entry.sha256[:12]}… "
                f"vs source {digest[:12]}…"
            )
            continue

        try:
            source = read_source(path)
        except ArchiveError as exc:
            problems.append(f"could not re-read {path.name}: {exc.message}")
            continue

        if tuple(source.shape) != tuple(entry.shape):
            problems.append(
                f"{path.name}: source is now {tuple(source.shape)}, "
                f"manifest recorded {tuple(entry.shape)}"
            )
            continue

        for variable, role in _roles(manifest):
            if entry.role != role or variable not in group:
                continue
            stored = group[variable][entry.obs]
            if stored.shape != source.shape:
                problems.append(
                    f"{variable}[{entry.obs}] is {stored.shape}, source is {source.shape}"
                )
                continue
            if not _arrays_equal(stored, source):
                n_bad = int(np.count_nonzero(~_both_nan_equal(stored, source)))
                problems.append(
                    f"{_MISMATCH_PREAMBLE} for {variable}[{entry.obs}] ({path.name}): {n_bad} cells"
                )
            cells += int(np.prod(source.shape))
        checked += 1

    return VerifyReport(
        output=output,
        entries=manifest.totals["files"],
        observations=manifest.totals["observations"],
        cells_compared=cells,
        against_raw=True,
        problems=problems,
    )


def _both_nan_equal(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Elementwise equality where NaN matches NaN.

    `np.equal` reports NaN != NaN, which would flag every no-data pixel
    in the archive as a mismatch — turning the sentinel into a false
    positive on every single file.
    """
    a = np.asarray(a)
    b = np.asarray(b)
    eq = a == b
    both_nan = np.isnan(a) & np.isnan(b)
    return eq | both_nan


def _arrays_equal(a: np.ndarray, b: np.ndarray) -> bool:
    if a.dtype != b.dtype:
        return False
    return bool(np.all(_both_nan_equal(a, b)))


def require_ok(report: VerifyReport) -> None:
    """Raise if verification found anything, so `verify` exits non-zero."""
    if not report.ok:
        raise ArchiveError(
            "verification failed",
            context={"output": str(report.output), "problems": report.problems[:5]},
        )
