---
status: ACCEPTED
date: 2025-01-15
source-of-truth: specs/SPEC-dist.md Resolved Decisions #3 (OQ3 = A)
---

# ADR-0008: `abi3-py311`; Python 3.11-only CI matrix in v1

## Context

Two related questions:

1. **Which CPython version is the `abi3` stable ABI pinned to?**
   `abi3-pyXY` means the wheel is built once for the `pyXY`
   stable ABI and works on Python ≥ XY.
2. **Which Python versions does CI test on?**

For (1), the natural answer is the lowest supported version,
because `abi3` is forward-compatible (works on newer Pythons).
For (2), testing more Pythons costs CI minutes and reveals
more bugs but also destabilises CI on language upgrades.

The Python ecosystem currently lives in 3.9 – 3.13. The
author's dev machine is Windows + Python 3.11 (per
`.python-version`). The pyo3-bindings crate and its `maturin`
build configuration have to pick a version.

## Decision

- **`abi3-py311`.** The wheel is built once for the Python 3.11
  stable ABI; downstream users on Python 3.11, 3.12, 3.13 can
  install it. The build dep `requires-python = ">=3.11"` in
  `crates/pyo3-bindings/pyproject.toml` enforces the lower
  bound.
- **CI matrix: `[windows-latest, ubuntu-latest]` ×
  `[Python 3.11]`.** No 3.12 / 3.13 rows in v1. 3.12 is added
  in v2 once v1 stabilises.

## Alternatives considered

### `abi3-py39` (lower floor)

- Pros: larger installable audience; captures Python 3.9 /
  3.10 systems.
- Cons: Rust ecosystem dependency `zarrs` 0.23 may require
  newer; Python 3.9 is approaching EOL; the author's dev box
  is 3.11 — adds friction to catch.
- Rejected: no signal in the user base that 3.9 / 3.10 are
  load-bearing.

### `abi3-py312` (higher floor)

- Pros: matches the Python ecosystem's centre of mass; newer
  typing / match syntax available.
- Cons: excludes Python 3.11 users; the author's dev box is
  3.11.
- Rejected: author's dev box is 3.11; pick the lowest
  reasonable floor.

### `[windows, ubuntu] × [3.11, 3.12, 3.13]` CI matrix

- Pros: catches version-specific regressions; broader
  compatibility signal.
- Cons: ~3× the CI minutes; each new Python release is a CI
  outage window; v1 wants fast feedback.
- Rejected: v1 is greenfield; v2 widens the matrix.

### `abi3-py311` + per-version source builds

- Pros: keep the wheel universal; allow per-version source
  builds to capture version-specific bugs.
- Cons: extra build matrix; same CI cost as above.
- Rejected: same.

## Consequences

- **Positive:** `pip install` of the wheel Just Works on Python
  3.11, 3.12, 3.13 (the `abi3` guarantee).
- **Positive:** CI runs in 2 × 1 = 2 matrix cells; fast feedback
  on PRs.
- **Positive:** the build dep is one Rust toolchain + one
  Python; no Python-version-related build fiddling.
- **Negative:** Python 3.9 / 3.10 users cannot install the v1
  wheel. Acceptable — neither is in scope; the user's dev box
  is 3.11.
- **Negative:** 3.12 / 3.13 regressions that are not surfaced
  on 3.11 will not be caught by CI. The risk is low because
  the wheel is `abi3-py311` (forward-compatible by
  construction).
- **Negative:** v2 widening is a small follow-up; until then,
  the CI matrix is the canonical supported config.

## Cross-references

- `specs/SPEC-dist.md` Resolved Decisions #3.
- `.python-version` — pins 3.11 for the dev venv.
- `crates/pyo3-bindings/pyproject.toml` —
  `requires-python = ">=3.11"`, `abi3-py311`.
- `.github/workflows/ci.yml` — the 7-job matrix.