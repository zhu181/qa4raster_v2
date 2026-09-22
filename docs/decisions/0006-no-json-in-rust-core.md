---
status: ACCEPTED
date: 2025-01-20
source-of-truth: specs/SPEC-pyo3-bindings.md Resolved Decisions #4
---

# ADR-0006: No JSON in `rust-core`; binding is JSON-blind

## Context

Configuration has to cross the Python → Rust boundary. Two
shape options:

1. **JSON string** — Python serialises a config dict to JSON,
   Rust deserialises it via `serde_json`, Rust sees typed
   fields.
2. **Typed `ValidationConfig` directly** — Python constructs
   the strongly-typed `ValidationConfig` object from
   `next_qa4raster._native`, Rust sees typed fields.

JSON is the obvious choice in a Python + Rust pipeline. But
the project already has a Python package that owns the JSON
schema (`next_qa4raster.config`, pydantic v2 models). And
`serde_json` is a non-trivial Rust dep (and a recurring supply-
chain target — every `Cargo audit` runs over it).

The Pydantic v2 + Rust crate split also makes a clear contract:
the Python package owns the schema, the deprecation adapter,
the legacy → new mapping; the Rust crate owns the metric kernel
+ streaming + I/O. The FFI is the typed contract.

## Decision

The `pyo3-bindings` crate never sees JSON. The contract is:

> **`pyo3-bindings` does not read JSON; `analysis-reader`
> does.**

`analysis-reader`'s `parse_config(path_or_dict)` returns a
strongly-typed `ConfigDict` (pydantic v2). `analysis-reader`'s
`run_validation(config, output, ...)` calls
`build_rust_config(config)` to convert the pydantic model into
the `next_qa4raster._native.ValidationConfig` (pyo3
`#[pyclass]`) that `rust-core` consumes.

`rust-core` itself never sees a JSON either; it only knows
about the `ValidationConfig` struct that pyo3 marshals
across.

## Alternatives considered

### JSON across the FFI

- Pros: classic Python ↔ Rust contract; Python can speak JSON
  natively; `serde_json` is mature.
- Cons: every Rust config change requires a `serde_json`
  schema migration; Python parsing errors come back across the
  FFI as opaque strings; the Pydantic schema already does
  better validation; extra dep on `serde_json`.
- Rejected: the Pydantic v2 layer already does the JSON
  parsing better, with native validation + deprecation
  warnings + a single `extra="forbid"` rule (ADR-0025). Adding
  `serde_json` on the Rust side duplicates that work.

### TOML across the FFI

- Pros: nicer config syntax for humans; comments allowed.
- Cons: extra dep on a Rust TOML parser; still a string at
  the FFI boundary; the same parsing duplication.
- Rejected: same as JSON, with worse tooling in the rest of
  the Python data-science ecosystem.

### Binary protocol (FlatBuffers, prost, etc.)

- Pros: faster marshal; richer schema.
- Cons: enormous scope creep for a config layer that is
  dominated by setup time, not marshal time; the schema
  already exists in Pydantic v2.
- Rejected: solves a non-problem.

## Consequences

- **Positive:** `serde_json` is not a Rust dep — smaller build
  graph, fewer supply-chain targets, faster cold compile.
- **Positive:** Pydantic v2 owns the schema; validation,
  deprecation, legacy mapping, and per-field typing all live
  in one place.
- **Positive:** the Rust crate's API surface stays small and
  strongly-typed — every field is a Rust-native type
  (`i64`, `f64`, `bool`, `Option<T>`, `Vec<T>`, enums).
- **Negative:** every Rust config field needs both a Pydantic
  mirror (for the schema layer) and a `#[pyclass]` /
  `FromPyObject` impl (for the FFI layer). The
  `analysis-reader` test suite catches schema drift; the
  `pyo3-bindings` test suite catches FFI-shape drift.
- **Negative:** `analysis-reader` has to know how to convert
  its Pydantic types into the pyo3 `ValidationConfig`. This is
  handled by `build_rust_config` in
  `src/next_qa4raster/pipeline/run_validation.py`.

## Cross-references

- `specs/SPEC-pyo3-bindings.md` Resolved Decisions #4 (JSON
  parsing = A).
- `specs/SPEC-pyo3-bindings.md` § Public Python Surface —
  documents the typed objects the binding exposes.
- `specs/SPEC-analysis-reader.md` § JSON Config Schema (new
  design) — the schema layer.
- `src/next_qa4raster/pipeline/run_validation.py` —
  `build_rust_config` is the conversion function.
- ADR-0025 — `extra="forbid"` on every pydantic model; the
  schema-side complement to this ADR.