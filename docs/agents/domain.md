# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root, or
- **`GLOSSARY-MAP.md`** at the repo root if it exists: it points at one `GLOSSARY.md` per context. Read each one relevant to the topic.
- **`docs/decisions/`**: read ADRs that touch the area you're about to work in. 49 records, `0001`–`0050` (there is no `0004`), indexed by `docs/decisions/README.md`.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

Single-context repo (this one — no monorepo signals: one `crates/` workspace, one `src/`, no `package.json` or workspace manifest):

```
/
├── GLOSSARY.md              ← does not exist yet; created lazily
├── docs/
│   ├── decisions/           ← ADRs (50 and counting) + README.md index
│   │   ├── 0001-three-layer-architecture.md
│   │   ├── 0029-pytesmo-pinned-with-per-metric-references.md
│   │   ├── 0036-align-spatial-identity-resolution.md
│   │   └── ...
│   ├── intent/              ← confirmed project intent
│   └── STATUS.md            ← one-page snapshot
├── specs/                   ← the spec registry (see below)
├── tasks/                   ← todo.md is the ledger of record
└── src/, crates/
```

> **Adaptation, deliberate:** the generic template points at `docs/adr/`.
> This repo uses **`docs/decisions/`** and always has. Pointing the skills
> at a directory that doesn't exist would make every one of them silently
> skip all 49 ADRs, so the real path is written here instead.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_

---

## This repo's equivalents, until a `GLOSSARY.md` exists

Three files already do the job the template expects a glossary and specs to
do. Read them; they are not optional context.

- **`specs/SCHEMA.md`** is the authoritative **metric inventory**: every
  metric, its units, its NaN/tie-handling contract, and — per-metric —
  whether it is pinned to pytesmo or to a committed simpler-Python
  reference under `crates/ref-tests/references/`. Use its exact metric
  names (`pearson_r`, `ubrmsd`, `rkd`, `tcol`, …) in tickets, test names
  and figure code. There are 19 metrics and no TBD cells.

- **`specs/SPEC.md`** is the **capability map**: 8+ modules, their
  dependencies, and the authoritative index of every spec in the initiative.
  Module ids are stable — do not rename them. Read the per-module
  `specs/SPEC-<module-id>.md` in build order, not alphabetical order; the
  map's "Build order" section says which spec's contract the next one
  consumes.

- **`AGENTS.md`** holds this repo's own vocabulary — the three-layer
  architecture, the dependency boundaries, and the "Always / Ask first /
  Never" rule lists.

## Precedence

`AGENTS.md` outranks any skill on the rules of this repo. If a skill
proposes something its rule lists forbid, the rule wins and the conflict
gets surfaced, not silently resolved. The specific ones an agent hits most:

- **No spec, no code.** If no `specs/SPEC-<module-id>.md` covers what you're
  about to write, write the spec first, or stop and flag it.
- **Spec before code.** A decision that changes during implementation
  updates the spec first, then the code.
- **No `unsafe`, no panics** in library code; no raw HDF5/NetCDF/ISMN reads
  in Rust — those are `convert`'s job.
- **Ask first** before adding a dependency, changing a documented `pub`
  surface, adding or removing a metric, or bumping the ABI floor. Those
  gates map onto the `needs-triage` role in `docs/agents/triage-labels.md`.
- **Never hand-edit zarr fixtures** — regenerate them via the
  fixture-build script.

When a decision is load-bearing, it gets an ADR under `docs/decisions/` with
the next free number, a back-reference line in the relevant spec's
Changelog, and an entry in `docs/decisions/README.md`.
