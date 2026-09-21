"""Tests for scripts/check_env_contract.py.

Phase 5 Task 18 — verifies both the happy path (contract closed)
and the failure path (orphan reference detected). Kept in the
Python tests/ tree so the test runner picks it up automatically;
the script itself is a stdlib-only module so it runs cleanly
without a venv dependency.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
import textwrap
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_env_contract.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_env_contract", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_happy_path_closed_contract(tmp_path):
    """A copy of the real specs/ should pass — all referenced
    NEXT_Q4R_* names are documented in SPEC-dist."""
    real_specs = Path(__file__).resolve().parents[2] / "specs"
    tmp_specs = tmp_path / "specs"
    shutil.copytree(real_specs, tmp_specs)
    # Add a fake SPEC that references an env var that IS in
    # the SPEC-dist table — the contract stays closed.
    (tmp_specs / "SPEC-fake.md").write_text(
        textwrap.dedent(
            """\
            # Fake spec

            Uses NEXT_Q4R_CHUNK_PIXELS as a documented env var.
            """
        ),
        encoding="utf-8",
    )
    mod = _load_module()
    rc = mod.main(["--repo-root", str(tmp_path)])
    assert rc == 0, "closed contract must exit 0"


def test_orphan_reference_fails(tmp_path):
    """An undocumented NEXT_Q4R_* reference must produce exit 1."""
    real_specs = Path(__file__).resolve().parents[2] / "specs"
    tmp_specs = tmp_path / "specs"
    shutil.copytree(real_specs, tmp_specs)
    # Add a fake SPEC that references an UNDOCUMENTED var.
    (tmp_specs / "SPEC-fake.md").write_text(
        textwrap.dedent(
            """\
            # Fake spec

            Uses NEXT_Q4R_DOES_NOT_EXIST.
            """
        ),
        encoding="utf-8",
    )
    mod = _load_module()
    rc = mod.main(["--repo-root", str(tmp_path)])
    assert rc == 1, "orphan reference must exit 1"


def test_documented_vars_parsed():
    """Spot-check that the documented-vars parser picks up the
    NEXT_Q4R_FOO entries that actually appear in the SPEC-dist
    table."""
    mod = _load_module()
    real_root = Path(__file__).resolve().parents[2]
    documented = mod.documented_vars(real_root / "specs" / "SPEC-dist.md")
    # Must include every documented var we know about.
    expected = {
        "NEXT_Q4R_CHUNK_PIXELS",
        "NEXT_Q4R_LOG_LEVEL",
        "NEXT_Q4R_LOG_FORMAT",
        "NEXT_Q4R_DATASET_CACHE",
        "NEXT_Q4R_NO_RESUME",
        "NEXT_Q4R_TEST_REF_INSTALL_PATH",
    }
    assert expected.issubset(documented), f"missing from SPEC-dist table: {expected - documented}"


def test_referenced_vars_excludes_dist_spec():
    """The referenced-vars scanner must exclude SPEC-dist itself
    (the table is the contract owner, not a consumer)."""
    mod = _load_module()
    real_root = Path(__file__).resolve().parents[2]
    referenced = mod.referenced_vars(real_root / "specs")
    # NEXT_Q4R_LOG_LEVEL etc. only appear in SPEC-dist; if we
    # didn't exclude it they'd show up as referenced.
    assert "NEXT_Q4R_LOG_LEVEL" not in referenced
    assert "NEXT_Q4R_LOG_FORMAT" not in referenced
    # NEXT_Q4R_CHUNK_PIXELS is in SPEC-convert, which IS a
    # consumer — should be present.
    assert "NEXT_Q4R_CHUNK_PIXELS" in referenced


def test_renaming_var_without_dist_update_fails(tmp_path):
    """The Verification AC: 'renaming an env var in any spec
    without updating SPEC-dist makes check_env_contract.py
    fail'. Simulates the rename in SPEC-convert and asserts the
    script returns 1."""
    real_specs = Path(__file__).resolve().parents[2] / "specs"
    tmp_specs = tmp_path / "specs"
    shutil.copytree(real_specs, tmp_specs)
    sp = tmp_specs / "SPEC-convert.md"
    sp.write_text(
        sp.read_text(encoding="utf-8").replace(
            "NEXT_Q4R_CHUNK_PIXELS", "NEXT_Q4R_REBRANDED_PIXELS"
        ),
        encoding="utf-8",
    )
    mod = _load_module()
    rc = mod.main(["--repo-root", str(tmp_path)])
    assert rc == 1, "rename-without-update must exit 1"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))  # type: ignore[name-defined] # noqa: F821
