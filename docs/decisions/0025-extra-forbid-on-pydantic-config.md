---
status: ACCEPTED
date: 2025-03-10
source-of-truth: tasks/todo.md — Task 16 Implementation Notes; specs/SPEC-analysis-reader.md § Code Style
---

# ADR-0025: `extra="forbid"` on every pydantic config model

## Context

The config schema is the contract between the user and the
pipeline. Three options for unknown-field handling:

1. **`extra="ignore"`** (pydantic default) — unknown fields
   are silently dropped. User typos go unnoticed.
2. **`extra="allow"`** — unknown fields are passed through.
   The schema is non-binding; users can add fields with no
   consequence.
3. **`extra="forbid"`** — unknown fields raise
   `ValidationError`. The schema is the contract; typos are
   caught at parse time.

`extra="forbid"` is the strict pydantic pattern. The cost is
that legacy `neo_qa4raster` configs (which have legacy fields
the new schema doesn't recognise) hit `ValidationError` on
load — handled by the deprecation adapter (ADR-0020 +
ADR-0026) which translates the legacy fields *before* the
schema validation runs.

## Decision

Every pydantic model in `src/next_qa4raster/config/schema.py`
(`ConfigDict`, `DatasetConfig`, `ComparisonConfig`,
`BBoxConfig`, `MetricsConfig`, `BootstrapConfig`) uses
`extra="forbid"`. The pydantic v2 loader
(`config/load.py:parse_config`) wraps any `ValidationError`
from `extra="forbid"` as a `ConfigError` (the documented
public exception).

User typos (`"comparision"` instead of `"comparison"`) raise
`ConfigError` immediately, with pydantic's standard error
message naming the offending field.

## Alternatives considered

### `extra="ignore"` (pydantic default)

- Pros: no surprises; legacy configs load.
- Cons: typos silently round-trip to `None`; the schema is
  not the contract.
- Rejected: defeats the point of having a schema.

### `extra="allow"` with a separate validation pass

- Pros: legacy configs can pass through; the schema is
  documented but not enforced.
- Cons: the validation pass has to be written; the contract
  is now in two places.
- Rejected: pydantic already has the right tool — use it.

### Deprecation-warn the unknown field but accept it

- Pros: legacy configs can pass through; the user gets a
  warning.
- Cons: mixes deprecation warnings (ADR-0020) with
  typo-detection; harder to debug.
- Rejected: deprecation warnings are for fields we
  *recognise* as legacy; unknown fields are typos and
  should fail.

## Consequences

- **Positive:** typos raise `ConfigError` at parse time;
  the user sees a clear error message naming the offending
  field.
- **Positive:** the schema is the contract; adding a field
  to a model is a deliberate code change, not a side-effect
  of accepting unknown input.
- **Positive:** legacy `neo_qa4raster` configs work through
  the deprecation adapter (ADR-0020), which translates
  legacy fields to the new schema *before* validation.
- **Negative:** a future user with a custom `neo_qa4raster`
  extension field hits `ConfigError` on load. Acceptable:
  v1.0 users with custom extensions aren't the target
  audience; the error is loud and points at the field.
- **Negative:** the loader has to wrap pydantic's
  `ValidationError` as `ConfigError` — a small but
  non-trivial code path.

## Cross-references

- `specs/SPEC-analysis-reader.md` § Code Style — the
  "extra=forbid" requirement.
- `tasks/todo.md` Task 16 Implementation Notes — the
  implementation.
- `src/next_qa4raster/config/schema.py` — every model
  declares `extra="forbid"`.
- `src/next_qa4raster/config/load.py` — the
  `ConfigError` wrapping.
- ADR-0020 — the deprecation adapter sits *before* the
  schema validation, so legacy fields are translated before
  `extra="forbid"` sees them.
- ADR-0026 — legacy fields are translated, not rejected;
  the policy.