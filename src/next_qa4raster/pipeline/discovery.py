"""Per-dataset zarr discovery — resolve a ``dataset_zarr`` to a real path.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
introduces this helper per ``SPEC-analysis-reader.md`` § Workspace
location. The contract:

- A ``dataset_zarr`` that is a filesystem path (absolute or
  relative, exists or not) is returned as a ``pathlib.Path``
  unchanged.
- A ``dataset_zarr`` that is a bare name (no path separator and
  no ``.zarr`` suffix) is looked up under
  ``dataset_cache / f"{name}.zarr"``; the first hit is returned.
- Lookup never raises for "not found" — ``run_validation`` raises
  ``FileNotFoundError`` on the resulting ``Path`` so the
  documented failure mode (per
  ``SPEC-align.md`` § Public Python Surface: "missing reference /
  comparison raises ``FileNotFoundError``") holds for both the
  full-path and the bare-name case.

This is deliberately small: the v1 contract is "pass an explicit
``dataset_zarr`` path in your config". The bare-name convenience
exists so that a config can omit the cache root when one is
provided on the CLI (the spec's ``run_validation(..., *,
dataset_cache=...)`` API).

Convention: paths that already end in ``.zarr`` or contain a path
separator are treated as filesystem paths and returned unchanged.
Anything else is a ``short_name`` and triggers the cache lookup.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["resolve_dataset_zarr"]


def _is_filesystem_path(value: str) -> bool:
    """``True`` iff ``value`` looks like a filesystem path rather than
    a short name.

    A short name is a single path segment with no ``.zarr`` suffix
    and no path separator (``/`` / ``\\``). We also treat paths
    that already exist on disk as filesystem paths even if they
    match the bare-name shape (e.g. ``./smap.zarr``).
    """
    if not value:
        return False
    if "/" in value or "\\" in value:
        return True
    return value.endswith(".zarr")


def resolve_dataset_zarr(value: str | Path, dataset_cache: Path | None) -> Path:
    """Resolve a ``dataset_zarr`` config value to a ``pathlib.Path``.

    Args:
        value: the ``dataset_zarr`` field from the config — either
            an explicit path (``"F:/DATA/zarr/smap.zarr"``,
            ``"/tmp/smap.zarr"``, ``"./smap.zarr"``) or a bare
            short name (``"smap_spl3smpe"``).
        dataset_cache: optional cache directory where a bare
            ``short_name`` is looked up as ``cache / f"{name}.zarr"``.
            Ignored when ``value`` already looks like a filesystem
            path.

    Returns:
        A ``pathlib.Path`` ready to be opened by zarr. The path may
        not exist on disk; ``run_validation`` raises
        ``FileNotFoundError`` later if it doesn't.
    """
    text = str(value)
    if _is_filesystem_path(text):
        return Path(text)
    if dataset_cache is None:
        # Bare name with no cache → return the literal ``name.zarr``
        # path (relative to cwd). ``run_validation`` will fail with
        # the same ``FileNotFoundError`` it would for any other
        # missing path; we don't pretend to validate existence here.
        return Path(f"{text}.zarr")
    return Path(dataset_cache) / f"{text}.zarr"
