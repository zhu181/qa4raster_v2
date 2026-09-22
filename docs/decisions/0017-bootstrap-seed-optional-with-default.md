---
status: ACCEPTED
date: 2025-02-20
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #2 (OQ2 = B)
---

# ADR-0017: `BootstrapConfig.seed: Option<u64>` with `0xC0FFEE` default

## Context

The bootstrap block produces a confidence interval per metric
via random resampling. Three seed-handling options:

1. **Required seed** — every caller has to pick one; tests
   pass a fixed value, users pass `time.time_ns()`. Burdens
   casual users; ref-tests have to know what to pass.
2. **Optional seed, fixed default** — `Option<u64>`. When
   `None`, the kernel uses a fixed default. Reproducible
   without forcing every caller to think about seeds.
3. **No seed** — kernel picks its own. Reproducible across
   `rust-core` versions but not across runs if the kernel
   changes its picker.

Reproducibility matters for `ref-tests` and for anyone
comparing two runs of the same config. Reproducibility does
*not* matter for production users who want a fresh sample.

## Decision

`BootstrapConfig.seed` is `Option<u64>`. When `None`, the
kernel uses a fixed default of `0xC0FFEE`. This makes
`ref-tests` reproducible without forcing every caller to
think about seeds. Users who want their own seed pass
`Some(n)`.

The default is documented in the API contract as
`pub const DEFAULT_BOOTSTRAP_SEED: u64 = 0xC0FFEE;`.

`pyo3-bindings`'s `BootstrapConfig.seed: int | None` accepts
a Python `int` and raises `OverflowError` for out-of-range
`u64` (per ADR-0016 / `SPEC-pyo3-bindings.md` Resolved
Decisions #3).

## Alternatives considered

### Required seed

- Pros: explicit; forces the user to think.
- Cons: burdens casual users; the `ref-tests` fixture
  generator would have to pick a seed for every test run.
- Rejected: the natural default is "just compute a CI", not
  "configure a RNG".

### No seed, kernel picks

- Pros: zero-config.
- Cons: ref-tests are not reproducible across `rust-core`
  versions; future readers can't re-run a historical
  bootstrap CI and get the same number.
- Rejected: reproducibility is a property the kernel should
  guarantee.

### Optional seed, `None` means "fresh per call"

- Pros: matches user intent — production users get a fresh
  sample; tests pass a seed for reproducibility.
- Cons: tests must always pass a seed; no default means the
  `ref-tests` corpus has more ceremony.
- Rejected: a fixed default is a clearer contract; tests can
  still override per-call.

## Consequences

- **Positive:** the `ref-tests` corpus gets a reproducible
  bootstrap CI by default; no seed wiring in the fixture
  generator.
- **Positive:** production users who want a fresh sample pass
  `Some(time.time_ns())` (or omit `seed` from the config
  entirely and let the default hold — same effect, less
  ceremony).
- **Positive:** the fixed default is a single `pub const`
  that future readers can find.
- **Negative:** the default is `0xC0FFEE`; if a user
  *intentionally* wants the default, they have to know the
  magic number. The constant is the answer — document it.
- **Negative:** the `int | None` Python type means a `None`
  passes as the default; passing `0` passes as a real seed
  of zero. Tested in `crates/pyo3-bindings/tests/test_error_mapping.py`.

## Cross-references

- `specs/SPEC-rust-core.md` Resolved Decisions #2.
- `specs/SPEC-pyo3-bindings.md` Resolved Decisions #3 —
  Python-side type and overflow handling.
- `crates/rust-core/src/api.rs` — `DEFAULT_BOOTSTRAP_SEED`
  constant.
- `crates/rust-core/src/metrics/bootstrap.rs` — the seed
  consumer.