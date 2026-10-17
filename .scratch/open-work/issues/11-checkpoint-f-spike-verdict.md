# 11: Checkpoint F — close or restate the spike verdict gate

**Migrated from:** `tasks/todo.md` L10925, "Checkpoint F — Spike verdict [PENDING]"

**What to decide:** this gate is superseded. Task 109's decoder-vendoring spike completed and returned a verdict, so the gate it was waiting on can no longer fire. Close it or restate it — don't leave an unowned gate in the ledger.

**Blocked by:** None.

**Status:** ready-for-human

**Specs:** `specs/SPEC-archive.md`
**ADRs:** ADR-0045 (accepted 2026-10-02)

## ⚠ This gate has no task files, and that is the finding

Reviewed 2026-10-05. It appears **superseded** by Task 109's completed
decoder-vendoring spike — the verdict was *"vendoring is CHEAP, ADR-0045
stands"*.

It should be closed or restated so the ledger stops carrying an unowned gate.
See `tasks/review-open-work.md`.

## The original criteria

- [ ] Task 109's verdict is recorded in `specs/SPEC-archive.md`.
- [ ] If vendoring is expensive, ADR-0045 is revised and Phase 10B is re-planned.
- [ ] `ruff` and `pytest` clean on `tools/archive/`.
- [ ] No v1 test regressed (`pytest tools/convert/tests/`).
- [ ] **Human review** — this gate can invalidate the plan.

## Disposition, read against what actually happened

| Criterion | State |
|---|---|
| Task 109's verdict recorded in `specs/SPEC-archive.md` | verify — the verdict was "vendoring is CHEAP", so the conditional does not fire |
| Vendoring expensive → revise ADR-0045 / re-plan Phase 10B | **does not apply** — verdict was cheap |
| `ruff` and `pytest` clean on `tools/archive/` | mechanical, verify |
| No v1 test regressed | mechanical, verify |
| Human review | discharged by the verdict |

Note that `tasks/todo.md`'s header still claims *"In flight: Phase 10
(Tasks 109–120, `[PENDING]`)"*. All twelve are `[DONE]`. The header is stale
on this exact question, which is presumably why the gate still looks open.

## Recommended disposition

**Close it, and record in `specs/SPEC-archive.md` that Task 109's verdict
discharged it** — that satisfies the first criterion as written and removes a
gate that can no longer do any work. Re-verify the two mechanical criteria
first so the closure is a measurement, not a formality.

## Comments
