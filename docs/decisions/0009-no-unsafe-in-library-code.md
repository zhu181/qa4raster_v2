---
status: ACCEPTED
date: 2025-01-15
source-of-truth: AGENTS.md § Rules agents must follow — Never
---

# ADR-0009: No `unsafe` in library code

## Context

Rust's `unsafe` is the only way to do certain operations
(raw pointer arithmetic, FFI, inline assembly, mutable
statics). It's also a known source of memory-safety bugs.

The project is a research library, not a systems-programming
target where `unsafe` is unavoidable. The metric kernel does
no FFI in `rust-core`; the pyo3-binding crate is the only
crate that touches FFI and pyo3 has safe wrappers for almost
everything. The few `unsafe` blocks pyo3 itself emits
(`#[pyclass]`, `#[pyfunction]`) are inside the `pyo3`
proc-macro output, not in our source.

The author is the only long-term maintainer (per
`docs/intent/next-qa4raster.md` § User). Optimising for
"easy to reason about correctness" beats "fast +
maybe-misaligned".

## Decision

`unsafe` is forbidden in `rust-core` and `pyo3-bindings`
library code (`src/`). `unsafe` is allowed in test code
(`tests/`, `#[cfg(test)]` modules) for fixture setup, with an
inline `// SAFETY:` comment justifying each use.

Panics are likewise forbidden in library code; library code
returns `Result<T, CoreError>` (Rust) or raises documented
Python exceptions (binding). Tests may panic.

## Alternatives considered

### `unsafe` allowed everywhere

- Pros: full power; some operations are slightly more elegant.
- Cons: increases the audit surface; future contributors can
  silently add `unsafe` without review; the project is a
  research library where the cost of an `unsafe` bug is a
  debug session, not a CVE.
- Rejected: the rule pays for itself the first time a future
  agent silently introduces an `unsafe` block.

### `unsafe` allowed in `pyo3-bindings` (FFI is unavoidable)

- Pros: matches the practical reality; pyo3 internally has
  some `unsafe`.
- Cons: most pyo3 binding work has safe wrappers; the
  exceptions are rare and well-documented.
- Rejected: in practice the binding code can be written
  without `unsafe`. The few macro-generated `unsafe` blocks
  are in the `pyo3` proc-macro expansion, not in our source.

### Use `clippy::unwrap_used`, `clippy::expect_used`, `clippy::panic_in_result_fn` lints

- Pros: catches the actual footguns.
- Cons: these are good practice but don't address `unsafe`.
- Rejected as a complete answer: we keep these lints anyway,
  on top of the `unsafe` rule.

## Consequences

- **Positive:** every line of library code is auditable by
  Rust's borrow checker with full strictness.
- **Positive:** future contributors who reach for `unsafe`
  to fix a borrow-check error are forced to stop and ask (the
  "Ask first" rule in AGENTS.md covers this).
- **Positive:** the audit surface for a security review is
  small; every `unsafe` in the dependency graph is in a
  pinned external crate.
- **Negative:** some operations require a small amount of
  pattern-matching boilerplate to stay safe (e.g. `match`
  instead of `unwrap` on a `Result`).
- **Negative:** this is a *frozen* rule — the cost of lifting
  it later is the precedent it sets. Worth the cost.

## Cross-references

- `AGENTS.md` § "Rules agents must follow" — Never: Use
  `unsafe` in Rust library code; Never: Panic in library
  code.
- `AGENTS.md` § "Ask first" — Adding a new dependency
  (especially anything with `unsafe` story, large binary
  impact, or build-time cost).