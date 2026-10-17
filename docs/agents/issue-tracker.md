# Issue tracker: Local Markdown

Issues and specs for this repo live as markdown files in `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Implementation issues are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, never a single combined tickets file
- Triage state is recorded as a `Status:` line near the top of each issue file (see `triage-labels.md` for the role strings)
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/` (creating the directory if needed).

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the issue number directly.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a file with one **child** file per ticket.

- **Map**: `.scratch/<effort>/map.md` (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`, with the question in the body. A `Type:` line records the ticket type (`research`/`prototype`/`grilling`/`task`); a `Status:` line records `claimed`/`resolved`.
- **Blocking**: a `Blocked by: NN, NN` line near the top. A ticket is unblocked when every file it lists is `resolved`.
- **Frontier**: scan `.scratch/<effort>/issues/` for files that are open, unblocked, and unclaimed; first by number wins.
- **Claim**: set `Status: claimed` and save before any work.
- **Resolve**: append the answer under an `## Answer` heading, set `Status: resolved`, then append a context pointer (gist + link) to the map's Decisions-so-far in `map.md`.

---

## This repo: what stays where

This repo already had a spec registry and a task ledger before this convention
existed. **They are not deprecated. Do not relocate them.**

| Artefact | Canonical home | Do not |
| --- | --- | --- |
| Specs | `specs/` — `SPEC.md` is the capability map, `SPEC-<module-id>.md` per module, `SCHEMA.md` is the metric inventory | Don't move them into `.scratch/`. 118 files reference them by path, and `AGENTS.md` § "Always" makes the spec registry load-bearing. |
| ADRs | `docs/decisions/NNNN-<topic>.md` with an index at `docs/decisions/README.md` | Don't restart numbering. 50 ADRs exist. |
| Task history | `tasks/todo.md` — the ledger of record, 144 tasks | Don't rewrite, summarise or delete the 146 `[DONE]` entries. |
| Plans | `tasks/plan.md` | — |
| **Open work** | `.scratch/open-work/issues/` | — |
| **New work** | `.scratch/<feature-slug>/` | — |

`.scratch/` takes **new** work and the **open** items migrated out of
`tasks/todo.md`. It is tracked in git, not ignored: per `AGENTS.md` §
multi-agent protocol, the shared workspace is the durable memory.

### The boundary, stated as a rule

- A ticket in `.scratch/` **references** its spec by path
  (`specs/SPEC-align.md` § Spatial identity resolution). It does not
  restate, summarise or fork the spec.
- When a task changes a decision, the edit lands in `specs/SPEC-<module-id>.md`
  **first** (`AGENTS.md` § "Always"), then in the ADR if it is load-bearing,
  then the ticket is updated. A ticket is never the spec.
- `tasks/todo.md` remains readable history. When a migrated ticket closes,
  the ledger entry gets its checkbox and a pointer to the ticket — it does
  not get deleted.

### Migrated open work (2026-10-17)

The 13 open items from `tasks/todo.md` were extracted to
`.scratch/open-work/issues/` at `.scratch/open-work/spec.md`. Tasks 100 and
101 were **not** migrated: Task 101 is `[DONE]` and Task 100's remaining
`[PENDING]` was discharged by it.

## Migration note: stale status lines

`tasks/todo.md` accumulates stale `[IN-PROGRESS]` / `[PENDING]` status
lines, and the file's own header has been wrong about it at least twice. A
status line in that file is a **claim, not a measurement**. Before working
a ticket here, confirm the claim against the artefact:

- store existence and day counts — read the store, don't trust the ledger
- preset values — read the preset
- test counts — run the suite

`tasks/review-open-work.md` is the standing audit of exactly this. See also
the note at the top of `tasks/todo.md`, and treat the two as a matched set.
