"""Mutation check: does the new test actually pin the split?

Reverts `write_aligned_pair` to the pre-rev-C behaviour (one shared
name used for both sides) and confirms the new tests fail. A test that
passes under the mutation is not testing anything.

The mutation is applied to a *copy* check: the script edits the real
file, runs pytest, and restores from a saved copy. It verifies the
restore by hashing before and after, because a mutation that fails to
apply is worse than no mutation -- it reads as a pass.
"""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

WRITER = Path("src/next_qa4raster/align/writer.py")
TARGET = "cmp_arr = comparison_zarr[comparison_variable]"
MUTATED = "cmp_arr = comparison_zarr[reference_variable]"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    before = sha(WRITER)
    backup = WRITER.with_suffix(".py.bak")
    shutil.copy2(WRITER, backup)
    try:
        src = WRITER.read_text(encoding="utf-8")
        if TARGET not in src:
            print(f"  MUTATION DID NOT APPLY: {TARGET!r} not found")
            return 1
        WRITER.write_text(src.replace(TARGET, MUTATED), encoding="utf-8")
        after = sha(WRITER)
        if after == before:
            print("  MUTATION DID NOT APPLY: file unchanged")
            return 1
        print(f"  mutation applied ({before[:12]} -> {after[:12]})")

        proc = subprocess.run(
            [
                sys.executable, "-m", "pytest",
                "tests/align/test_asymmetric_variable_names.py", "-q",
            ],
            capture_output=True, text=True,
        )
        tail = proc.stdout.strip().splitlines()[-1]
        print(f"  pytest: {tail}")
        caught = proc.returncode != 0
        print(f"  {'CAUGHT' if caught else 'NOT CAUGHT — the test is not pinning the split'}")
        return 0 if caught else 1
    finally:
        shutil.move(str(backup), str(WRITER))
        restored = sha(WRITER)
        print(f"  restored: {restored[:12]} {'OK' if restored == before else 'HASH MISMATCH'}")


if __name__ == "__main__":
    sys.exit(main())
