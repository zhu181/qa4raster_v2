# 04: Record comparison identity + `ismn_aggregate_by` in `run.json`

**Migrated from:** `tasks/todo.md` L14972, "Task 141 [PENDING]" — ADR-0050 follow-on.

**What to build:** `.q4r/run.json` carries enough metadata to reproduce the ISMN aggregates sidecar from the result store alone. Today it does not, which undercuts the reason ADR-0050 made the sidecar post-hoc.

**Blocked by:** None mechanically — but see the gate below.

**Status:** needs-triage

**Specs:** `specs/SPEC-rust-core.md`, `specs/SPEC-pyo3-bindings.md` (both pin `run.json`)
**ADRs:** ADR-0050 (extract the analysis surface into `next_qa4raster_analysis`)

## The gate: this is "Ask first"

Adding fields to `run.json` is a **`pub` surface change touching Rust**.
`AGENTS.md` § "Ask first" covers it, so this ticket stays `needs-triage`
until a human approves the design. It is not `ready-for-human` either — the
human owes a *decision* here, not the implementation. Once approved, the
implementation is mechanical.

Nothing else blocks it. The gate is procedural.

## The problem

ADR-0050 moved the sidecar producer (`write_ismn_aggregates`) out of
`run_validation` and into `next_qa4raster_analysis`, so the pipeline no
longer depends on the analysis surface. The payload still carries a
`short_name` per comparison — and the store cannot supply it.

`run.json` records only:

```
run_id, n_pixels, ok_pixels, error_pixels,
n_pixels_with_any_metric, duration_seconds
```

That metadata lived in the pipeline's `ConfigDict`. So today
`write_ismn_aggregates` takes `short_names=` from the caller, and the sidecar
is **not reproducible from the store alone**.

## Acceptance criteria

- [ ] `run.json` records comparison identity (at minimum the per-comparison
      `short_name`) and the `ismn_aggregate_by` setting.
- [ ] `specs/SPEC-rust-core.md` and `specs/SPEC-pyo3-bindings.md` are
      updated **first** — `AGENTS.md` § "Always": spec before code. Both pin
      `run.json`, so this is a two-spec change plus the Rust writer plus the
      binding.
- [ ] `write_ismn_aggregates` can be driven from the store alone, with no
      `short_names=` argument from the caller.
- [ ] A test builds a store, drops the process, and regenerates the sidecar
      from the store — proving reproducibility rather than asserting it.
- [ ] Any new field is exercised by at least one real store on disk.

## Deliberately not done inside the ADR-0050 extraction

The sidecar had never been produced by any store on disk as of 2026-10-07:
zero `*_qa.zarr` carried `.q4r/ismn_aggregates.json`. Its only evidence was
synthetic fixtures.

Extending a kernel-owned spec to serve an unexercised path is the wrong order
of operations, so this was filed rather than done. **That argument weakens
the moment a real store exists** — if any `_qa.zarr` produced since
2026-10-07 carries the sidecar, measure first and let that change the scope.

## Comments
