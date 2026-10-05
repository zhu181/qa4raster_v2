"""Collect-only counts per suite, for the STATUS.md test table.

STATUS.md carries a per-suite test table. The previous numbers were
measured 2026-09-25 and are a month stale, and one of them (88 in
tools/convert) is now 545. Rather than transcribe, collect each suite
and read the number pytest reports.
"""

import subprocess
import sys
from pathlib import Path

SUITES = [
    ("pytest tests/", "tests"),
    ("pytest tests/analysis_reader/", "tests/analysis_reader"),
    ("pytest tests/scripts/", "tests/scripts"),
    ("pytest tests/align/", "tests/align"),
    ("pytest crates/pyo3-bindings/tests/", "crates/pyo3-bindings/tests"),
    ("pytest crates/ref-tests/python/", "crates/ref-tests/python"),
    ("pytest crates/ref-tests/references/tests/", "crates/ref-tests/references/tests"),
]

ROOT = Path(r"D:\1_Sources\next_qa4raster")


def main() -> int:
    for label, path in SUITES:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", path, "-q", "--collect-only"],
            cwd=ROOT, capture_output=True, text=True,
        )
        out = proc.stdout
        n = "?"
        for line in reversed(out.splitlines()):
            if "collected" in line:
                # "5 tests collected in 0.34s" or "1 warning, 5 tests collected"
                head = line.split(" collected")[0].split()
                digits = [w for w in head if w.isdigit()]
                if digits:
                    n = digits[-1] + " collected"
                break
        err = "ERROR" if proc.returncode else ""
        print(f"  {label:45s} {n:>18s} {err}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
