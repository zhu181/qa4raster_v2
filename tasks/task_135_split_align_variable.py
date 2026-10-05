"""Add the duplicated shared variable to positional `write_aligned_pair` calls.

`write_aligned_pair` grew a per-side variable name, so the six-parameter
signature is now (ref, cmp, out, reference_variable, comparison_variable,
window_hours). The existing tests call it positionally with a single
shared name and a window, which now binds the window into
`comparison_variable`. This rewrites only lines that call it, and only
the trailing `"<name>", <float>)` shape.

The first attempt used a paren-free regex and matched 4 of 14 calls; the
rest wrap `open_group(...)`, whose parentheses the pattern could not
span. Line-wise matching is the robust form.
"""

import re
from pathlib import Path

TAIL = re.compile(r'("(?:[a-z_0-9]+)")(\s*,\s*[\d.]+\s*\)\s*)$')
FILES = [
    Path("tests/align/test_column_gather.py"),
    Path("tests/align/test_spatial_join.py"),
]


def main() -> int:
    total = 0
    for f in FILES:
        lines = f.read_text(encoding="utf-8").splitlines(keepends=True)
        n = 0
        for i, line in enumerate(lines):
            if "write_aligned_pair(" not in line:
                continue
            m = TAIL.search(line.rstrip("\n"))
            if not m:
                print(f"  UNMATCHED {f}:{i + 1}: {line.strip()[:90]}")
                continue
            lines[i] = line[: m.start()] + f'{m.group(1)}, {m.group(1)}{m.group(2)}' + "\n"
            n += 1
        f.write_text("".join(lines), encoding="utf-8")
        print(f"  {f}: {n} call(s) rewritten")
        total += n
    print(f"  total {total}")
    return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())
