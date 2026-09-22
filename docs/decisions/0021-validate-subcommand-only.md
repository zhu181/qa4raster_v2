---
status: ACCEPTED
date: 2025-03-15
source-of-truth: specs/SPEC-analysis-reader.md Resolved Decisions #1 (OQ1 = A)
---

# ADR-0021: Single `validate` subcommand in v1

## Context

`python -m next_qa4raster ...` is the user-facing CLI entry
point. Subcommand choices:

- **No subcommand** — just `python -m next_qa4raster
  --config ...`. Simple; couples the analysis-reader package
  to the metric validation flow.
- **Single `validate` subcommand** — `python -m next_qa4raster
  validate --config ...`. Standard argparse pattern; leaves
  room for future subcommands without breaking.
- **Multiple subcommands in v1** — `validate`, `convert`,
  `align`, `inspect-result`, etc. Most surface; one per module.

The pipeline is actually three separate tools:

1. `next_qa4raster_convert` (Layer 1) — has its own CLI
   (`python -m next_qa4raster_convert convert`).
2. `next_qa4raster.align` (Layer 2 setup) — a Python
   function, no CLI in v1.
3. `next_qa4raster` (Layer 2 + Layer 3 orchestration) — the
   metric validation run.

The metric validation is the user-facing entry point;
`convert` and `align` are intermediate steps the user calls
explicitly or the orchestration calls internally.

## Decision

`analysis-reader` owns `python -m next_qa4raster validate`.
That's the only subcommand in v1. `convert` is invoked via
its own `python -m next_qa4raster_convert` (separate tool,
separate spec). `align` is a Python function, not a CLI in
v1.

New subcommands (`convert`, `align`, `inspect-result`, ...)
are v2+ additions and should be proposed as new decisions,
not silently added.

## Alternatives considered

### No subcommand

- Pros: simplest.
- Cons: leaves no room for future subcommands without a
  breaking change; couples the package to the validation
  flow.
- Rejected: the analysis-reader package will grow (result
  inspection, sweep orchestration, etc.); the subcommand
  structure is cheap insurance.

### `convert`, `align`, `validate`, `inspect-result` in v1

- Pros: full pipeline from one CLI.
- Cons: doubles the CLI surface; the `convert` subcommand
  duplicates `python -m next_qa4raster_convert`; the
  `align` subcommand wraps a function that's already a
  one-liner from Python.
- Rejected: most of the value is in `validate`; the
  other stages have better entry points.

### `validate` as the default (no subcommand) + future
subcommands

- Pros: simple v1; room for v2.
- Cons: forces a breaking change when v2 adds a non-default
  subcommand; the user's config-loading flow changes.
- Rejected: subcommands now; cheap insurance.

## Consequences

- **Positive:** the CLI surface is small — one subcommand,
  one config, one entry point.
- **Positive:** `convert` and `align` keep their existing
  entry points; no CLI duplication.
- **Positive:** the v2 surface is additive (new
  subcommands don't break v1 invocations).
- **Negative:** users with one-shot `validate` invocations
  have to type `validate` instead of nothing. Marginal.
- **Negative:** the exit-code contract (0 success, 2 config
  error, 3 pipeline error, 130 interrupted) is one
  subcommand's contract; v2 has to keep the contract per
  subcommand.

## Cross-references

- `specs/SPEC-analysis-reader.md` Resolved Decisions #1.
- `src/next_qa4raster/__main__.py` — the argparse setup.
- `tests/analysis_reader/test_cli.py` — the exit-code
  contract tests.
- ADR-0028 — the `netCDF4` runtime dep that
  `to_netcdf` brings in alongside the `validate`
  subcommand.