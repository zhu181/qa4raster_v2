#!/usr/bin/env python3
# check_env_contract.py — Phase 5 Task 18.
#
# Enforces the environment-variable contract documented in
# SPEC-dist.md § "Environment Variables (the full contract)".
#
# The contract is one table; every other spec that references a
# NEXT_Q4R_* env var must cite one of the entries in that table.
# This script reads both surfaces and asserts the union is closed
# (every referenced var is documented, every documented var is
# referenced at least once) so the contract cannot drift.
#
# Usage:
#     python scripts/check_env_contract.py [--repo-root <path>]
#
# Exit codes:
#     0 — contract is closed
#     1 — drift detected (see printed report)
#
# This script is intentionally dependency-free (only Python stdlib)
# so it can run in any CI step that has Python 3.11+ without
# pulling a uv cache or a venv. Per SPEC-dist § Code Style and
# the `dist` module's design intent, every check should be
# runnable without bespoke tooling.

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Matches `NEXT_Q4R_*` env var names with at least one trailing
# identifier character. Anchored on `\b` so it won't match partial
# substrings inside longer identifiers (none today, but cheap to
# guarantee).
ENV_VAR_RE = re.compile(r"\bNEXT_Q4R_[A-Z][A-Z0-9_]*\b")

# A row in SPEC-dist § "Environment Variables" table starts with
# `| ` `` `NEXT_Q4R_FOO` `` ` |` — backticks + leading-pipe. We
# only need to scan for the table rows; surrounding prose can be
# ignored. The leading `|` of the next row is what delimits each
# cell.
TABLE_ROW_RE = re.compile(
    r"^\s*\|\s*`?(NEXT_Q4R_[A-Z][A-Z0-9_]*)`?\s*\|",
    re.MULTILINE,
)


def find_repo_root(start: Path) -> Path:
    """Walk up until we find a directory containing both `specs/`
    and `SPEC-dist.md`. Used so the script works whether it's
    invoked from the repo root, from `scripts/`, or from CI."""
    cur = start.resolve()
    for parent in [cur, *cur.parents]:
        if (parent / "specs" / "SPEC-dist.md").is_file():
            return parent
    raise SystemExit(f"could not locate repo root (specs/SPEC-dist.md) starting from {start}")


def documented_vars(dist_spec: Path) -> set[str]:
    """Parse the env-var table from SPEC-dist.md and return the
    set of env var names that are documented as part of the
    contract."""
    text = dist_spec.read_text(encoding="utf-8")
    return {match.group(1) for match in TABLE_ROW_RE.finditer(text)}


def referenced_vars(specs_dir: Path, exclude: tuple[str, ...] = ("SPEC-dist.md",)) -> set[str]:
    """Scan every spec under `specs/` for `NEXT_Q4R_*` references
    and return the union. Excludes SPEC-dist itself (it's the
    table, not a consumer) and any caller-supplied excludes."""
    refs: set[str] = set()
    for spec in sorted(specs_dir.glob("SPEC-*.md")):
        if spec.name in exclude:
            continue
        text = spec.read_text(encoding="utf-8")
        refs.update(ENV_VAR_RE.findall(text))
    return refs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Enforce the env-var contract: every NEXT_Q4R_* referenced "
            "in any spec must be documented in SPEC-dist.md § Environment "
            "Variables."
        ),
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Path to the repo root (default: auto-detected from script location).",
    )
    args = parser.parse_args(argv)

    repo_root = args.repo_root or find_repo_root(Path(__file__).parent)
    dist_spec = repo_root / "specs" / "SPEC-dist.md"
    specs_dir = repo_root / "specs"

    documented = documented_vars(dist_spec)
    referenced = referenced_vars(specs_dir)

    # Contract invariant: every referenced var must be documented
    # (no orphan references that nobody owns). Documented vars
    # that are never referenced are also surfaced — they are
    # candidates for removal in the next minor release per SPEC-dist
    # § Environment Variables ("Variables that are unused are
    # removed in the next minor release").
    undocumented = sorted(referenced - documented)
    unused = sorted(documented - referenced)

    print(f"env-contract check: {len(documented)} documented, {len(referenced)} referenced")

    ok = True
    if undocumented:
        ok = False
        print("FAIL: env vars referenced in specs but NOT documented in SPEC-dist §", end="\n")
        print("  Environment Variables (the full contract):", end="\n")
        for name in undocumented:
            print(f"  - {name}")
        print(
            "  fix: add a row to the table in SPEC-dist.md, or remove the reference.",
            end="\n",
        )

    if unused:
        # Soft warning — not a failure. SPEC-dist says unused vars
        # are removed in the next minor release; we surface them
        # so the author can decide.
        print("WARN: env vars documented in SPEC-dist but not referenced anywhere:")
        for name in unused:
            print(f"  - {name}")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
