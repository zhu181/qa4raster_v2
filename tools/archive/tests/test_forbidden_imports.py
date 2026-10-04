"""The archiver must not import the QA toolchain.

`AGENTS.md` § Never: *"Import from one module across its dependency
boundary."* And ADR-0045 (accepted 2026-10-02) makes this specific for
this package: the dependency between `archive` and `archive-reader` is
by **published format, not by code**. If this package ever imports
`next_qa4raster_convert`, the arrow inverts, a converter refactor can
break the archive, and an archive bug can silently alter a QA result.

This test is therefore load-bearing rather than decorative. It is
written to fail the moment an import appears, not to report one later.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

#: Modules this package must never import, and why.
FORBIDDEN = {
    "next_qa4raster_convert": (
        "ADR-0045: the archive-reader -> archive arrow is schema-only. "
        "An import here inverts it and couples the QA path's correctness "
        "to an archival package's internals."
    ),
    "neo_qa4raster": (
        "AGENTS.md § Never: the sibling is deprecated and frozen, and "
        "`convert` is already self-contained without it."
    ),
    "next_qa4raster": (
        "The library proper consumes zarr but never imports the tools. "
        "`archive` writes data for the library, it is not part of it."
    ),
}


def _package_files() -> list[Path]:
    root = Path(__file__).resolve().parent.parent / "src" / "next_qa4raster_archive"
    return sorted(p for p in root.rglob("*.py"))


def _imported_modules(path: Path) -> set[str]:
    """Return every top-level module name imported by `path`.

    Parsed with `ast` rather than grepped, so a mention of a name in a
    docstring or a comment — of which there are many, and several of
    them explain this very rule — is not mistaken for an import.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            # `level > 0` is a relative import within this package, which
            # is fine. Only absolute imports can cross the boundary.
            names.add(node.module.split(".")[0])
    return names


def test_package_is_discoverable() -> None:
    """Guard: a broken glob would make every test below vacuous."""
    files = _package_files()
    assert len(files) >= 4, f"expected the scaffold modules, found {files}"


@pytest.mark.parametrize("module", sorted(FORBIDDEN))
def test_no_forbidden_import(module: str) -> None:
    offenders = [
        p.relative_to(_package_files()[0].parents[3])
        for p in _package_files()
        if module in _imported_modules(p)
    ]
    assert not offenders, (
        f"`{module}` must not be imported by the archiver "
        f"({FORBIDDEN[module]}). Offending files: {offenders}"
    )


def test_only_approved_third_party_dependencies() -> None:
    """The archiver's runtime deps are zarr and numpy. Nothing else.

    Measured in Task 109: both source formats decode with numpy alone.
    A new dependency is an "Ask first" item
    (`specs/SPEC-archive.md` § Boundaries), so the floor is pinned here
    rather than left to review.
    """
    allowed = {"next_qa4raster_archive", "zarr", "numpy", "__future__"}
    seen: set[str] = set()
    for path in _package_files():
        seen |= _imported_modules(path)
    # Only third-party names matter; stdlib and local modules pass.
    third_party = seen - allowed - set(_STDLIB)
    assert not third_party, f"unexpected third-party imports: {sorted(third_party)}"


# Names the scaffold legitimately touches. Kept explicit rather than
# computed, so adding a stdlib import is a deliberate act.
_STDLIB = {
    "argparse",
    "ast",
    "collections",
    "contextlib",
    "dataclasses",
    "datetime",
    "hashlib",
    "json",
    "math",
    "pathlib",
    "re",
    "shutil",
    "struct",
    "sys",
    "typing",
}
