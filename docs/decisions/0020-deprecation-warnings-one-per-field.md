---
status: ACCEPTED
date: 2025-03-15
source-of-truth: specs/SPEC-analysis-reader.md Resolved Decisions #2 (OQ2 = A)
---

# ADR-0020: One `DeprecationWarning` per legacy field per session

## Context

`next_qa4raster` has to accept `neo_qa4raster` v1 configs
for the v1 release. The deprecation adapter translates legacy
fields to the new schema. Warning emission options:

1. **One warning per legacy field per call** — every
   `parse_config` call emits a fresh warning per legacy
   field. Loud; redundant on every call.
2. **One warning per legacy field per session** — Python's
   `warnings` module does this automatically ("once per call
   site" by default). The adapter sets `stacklevel=2` so the
   message points at the user's call site.
3. **No warnings, hard errors** — refuse to load legacy
   configs. Forces users to fix everything on upgrade.

The `pytesmo`-style "tell me once" is the modern Python
convention. The user's call site should be in the warning
text. Hard errors are too aggressive for a v1 release that
intentionally accepts legacy configs.

## Decision

Python's `warnings` module rate-limiting ("once per call
site") applies. The adapter emits one `DeprecationWarning`
per legacy field with `stacklevel=2`, so the message points
at the user's call site, not the adapter.

Tests exercise the adapter and filter `DeprecationWarning`,
asserting each legacy field produced exactly one warning
across the test session.

The legacy field warning messages live in
`_LEGACY_FIELD_WARNINGS` (a constant table in
`src/next_qa4raster/config/deprecations.py`); the translator
functions emit one `warnings.warn(stacklevel=2)` per legacy
key encountered. Unknown legacy keys fall back to a generic
"'X' is a legacy field with no equivalent in next_qa4raster
v1" message (still one warning, still stacklevel=2).

## Alternatives considered

### One warning per call (no rate-limiting)

- Pros: no surprises; users see the warning every time.
- Cons: noisy; the call site is the same on every call.
- Rejected: Python's default rate-limiting is the right
  behavior; matches user expectations.

### No warnings, hard errors

- Pros: forces users to migrate.
- Cons: aggressive; v1 is intentionally a back-compat release.
- Rejected: defers to a v2+ "remove all legacy fields" cut.

### Print warnings to stderr

- Pros: visible; bypasses the `warnings` module's
  configuration.
- Cons: not the Python convention; mixes logging and
  user-facing output.
- Rejected: use the standard `warnings` module.

### One warning per legacy field per legacy field name (global)

- Pros: maximum rate-limiting.
- Cons: a user with two legacy fields sees one warning per
  field on the *first* call only — useless for users who
  load multiple configs in one session.
- Rejected: per-call-site is the right granularity.

## Consequences

- **Positive:** the user sees the warning at their call
  site, not buried in the adapter.
- **Positive:** Python's default rate-limiting means
  well-behaved users see each warning once per call site,
  not on every load.
- **Positive:** the `_LEGACY_FIELD_WARNINGS` table is the
  single source of truth — adding a new legacy field is a
  one-line change.
- **Negative:** unknown legacy fields get a generic warning
  message; users with custom `neo_qa4raster` extensions
  don't see a field-specific message. Acceptable: v1.0 users
  with custom extensions aren't the target audience.

## Cross-references

- `specs/SPEC-analysis-reader.md` Resolved Decisions #2.
- `src/next_qa4raster/config/deprecations.py` —
  `_LEGACY_FIELD_WARNINGS` + `adapt_legacy_to_new`.
- `tests/analysis_reader/test_config.py` — the
  per-legacy-field test.
- ADR-0025 — `extra="forbid"` on every pydantic model; the
  contract that the deprecation adapter sits on top of.
- ADR-0026 — legacy deprecation is a soft warning, not a
  hard error; the related v1 policy.