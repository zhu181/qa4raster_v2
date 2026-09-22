---
status: ACCEPTED
date: 2025-03-10
source-of-truth: specs/SPEC-analysis-reader.md § v1 backwards-compatibility; tasks/todo.md — Task 16 Implementation Notes
---

# ADR-0026: Legacy deprecation warnings, not hard errors

## Context

`next_qa4raster` v1 has to accept `neo_qa4raster` v1 configs.
Two options for unknown legacy fields:

1. **Hard error on any legacy field** — refuse to load;
   force users to migrate their config before they can use
   `next_qa4raster` v1.
2. **Soft warning + translate** — emit a
   `DeprecationWarning` per legacy field (ADR-0020), then
   translate the legacy field to the new schema and load.

The `neo_qa4raster` config has 11 documented legacy fields
(per `SPEC-analysis-reader.md` § "v1 backwards-compatibility
with `neo_qa4raster` config"). The author is the only
contributor, but the user base includes future-self users who
have existing `neo_qa4raster` configs that they want to load
without rewriting everything.

The `extra="forbid"` rule (ADR-0025) means a *raw* legacy
config hits `ValidationError` on load. The deprecation
adapter sits *before* the schema validation in
`config/load.py:parse_config`, translates the legacy fields,
emits a warning, then validates against the new schema.

## Decision

Legacy `neo_qa4raster` config fields are translated by the
deprecation adapter (`adapt_legacy_to_new`) and emit one
`DeprecationWarning` per legacy field per session (see
ADR-0020). They are not hard errors.

Unknown legacy keys fall back to a generic "'X' is a legacy
field with no equivalent in next_qa4raster v1" message
(still one warning, still `stacklevel=2`).

The `extra="forbid"` schema rule (ADR-0025) still applies —
the adapter translates the legacy fields *before* the schema
sees them, so the schema never has to know about legacy
field names.

## Alternatives considered

### Hard error on any legacy field

- Pros: forces users to migrate; the schema is the contract.
- Cons: aggressive for a v1 release; the author has
  `neo_qa4raster` configs they want to load.
- Rejected: the author is the immediate user; deferring to a
  v2 "remove all legacy fields" cut is the right schedule.

### Silent translation (no warning)

- Pros: no warnings.
- Cons: users don't know their config has legacy fields;
  migration is invisible; future-self can't trace the
  history.
- Rejected: deprecation warnings are the standard Python
  convention.

### One warning per legacy config (not per legacy field)

- Pros: one warning per config load.
- Cons: users with 11 legacy fields get one message; they
  don't know which fields are legacy.
- Rejected: per-field granularity is more actionable.

## Consequences

- **Positive:** existing `neo_qa4raster` configs load on
  day one with deprecation warnings.
- **Positive:** the deprecation adapter is the single source
  of truth for legacy → new mapping; the schema layer
  (`extra="forbid"`) is unchanged.
- **Positive:** users know exactly which fields are legacy
  (one warning per field).
- **Negative:** the v2 "remove legacy fields" cut is a
  breaking change for users who haven't migrated. Documented
  in the deprecation messages.
- **Negative:** the adapter code path is non-trivial
  (`config/deprecations.py:adapt_legacy_to_new`); tested
  with 11 per-legacy-field tests + 4 end-to-end tests.

## Cross-references

- `specs/SPEC-analysis-reader.md` § v1 backwards-compatibility.
- `tasks/todo.md` Task 16 Implementation Notes — the
  `_LEGACY_FIELD_WARNINGS` table.
- `src/next_qa4raster/config/deprecations.py` —
  `adapt_legacy_to_new` + the warnings table.
- ADR-0020 — the per-field, per-session warning policy.
- ADR-0025 — the `extra="forbid"` schema rule the adapter
  sits on top of.