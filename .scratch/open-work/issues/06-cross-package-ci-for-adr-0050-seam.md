# 06: Cross-package CI for the ADR-0050 seam

**Migrated from:** `tasks/todo.md` L15007, "Task 143 [PENDING]" — ADR-0050 follow-on.

**What to build:** a CI job that fails when `next_qa4raster_analysis` is absent. Today the only assertion of the seam between the two packages uses `pytest.importorskip`, so CI silently loses that coverage instead of failing.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

**Specs:** `specs/SPEC-dist.md` (CI matrix, env contract)
**ADRs:** ADR-0050

## Acceptance criteria

- [ ] A CI job installs **both** `next_qa4raster` and `next_qa4raster_analysis`.
- [ ] The job **fails** when the sibling package is absent — verified by
      running it once with the package uninstalled, not by inspection.
- [ ] `crates/ref-tests/python/test_sparse_e2e.py` is covered by it. That
      test runs the pipeline and then `write_ismn_aggregates`, and it is the
      **only** place the seam is asserted.

## The failure mode this closes

`pytest.importorskip` is the right tool for an *optional* dependency and the
wrong tool for a *mandatory* one. ADR-0050 made
`next_qa4raster_analysis` mandatory for the sidecar path, so the skip turned
a hard contract into a soft one: a green CI run could be reporting that the
test never ran.

Same shape as ticket 03's measurement trap — an instrument that reports
success while measuring nothing.

## Note

`specs/SPEC-dist.md` is approved and this is inside its scope, so no new
spec is needed. But the CI matrix is a documented surface: check whether
`SPEC-dist.md` § CI matrix needs the new job named before writing it, per
`AGENTS.md` § "Always".

## Comments
