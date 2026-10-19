# Open work (migrated from `tasks/todo.md`)

**This file is a pointer, not a spec.** The specs live in `specs/` and they
stay there. Nothing in `.scratch/` supersedes them or forks them.

| What you want | Read |
| --- | --- |
| The capability map, module ids, build order | [`specs/SPEC.md`](../../specs/SPEC.md) |
| A module's contract | `specs/SPEC-<module-id>.md`, in **build order** |
| The metric inventory, units, per-metric reference target | [`specs/SCHEMA.md`](../../specs/SCHEMA.md) |
| Why a decision was made | [`docs/decisions/`](../../docs/decisions/README.md) (50 ADRs) |
| The rules of this repo | [`AGENTS.md`](../../AGENTS.md) |
| Full task history, 144 tasks | [`tasks/todo.md`](../../tasks/todo.md) |
| Plans | [`tasks/plan.md`](../../tasks/plan.md) |

## What this directory is

The 13 **open** items of `tasks/todo.md`, extracted 2026-10-17 into
one-file-per-ticket form so the frontier is legible without reading a
15 014-line file. The ledger keeps all 146 `[DONE]` tasks as history — that
record is the point of it and nothing was deleted.

Tickets `01`–`13` are that migration. Tickets **`14`–`18` were filed
2026-10-18**, not migrated: they came out of a code-vs-spec audit performed
while building `docs/next_qa4raster-design-figure.tex`. They are recorded here
because a status line is a claim, not a measurement, and three of them are
specifications asserting code that does not exist.

Tickets: [`issues/`](issues/), numbered `01`–`18`, blockers first.

## What was *not* migrated, and why

- **Tasks 100 and 101.** Task 101 is `[DONE]` — all three presets
  re-windowed, 26/56 and 10/56 scorable. Task 100's residual
  `[PENDING for the other three presets]` was discharged by Task 101. There
  is no remaining work.
- **Tasks 100–143 that are `[DONE]`** — 97 tasks carry a `[DONE]` marker
  and stay in the ledger only. See the migration summary below.
- **Phase 10's tasks (109–120).** The header of `tasks/todo.md` says
  *"In flight: Phase 10 (Tasks 109–120, `[PENDING]`)"*. That is **stale** —
  all twelve are `[DONE]`. The header needs correcting; no ticket exists
  because there is no work.

## Open work, at a glance

| # | Was | Ticket | Status | Blocked by |
| --- | --- | --- | --- | --- |
| 01 | Task 131 | Build and verify the SMAP QA and static stores | `ready-for-human` — **verified 2026-10-19** | — |
| 02 | Task 137 | Re-run the Task 116 end-to-end parity check | `ready-for-agent` — **raw side now gone** | — |
| 03 | Task 97 | `VARIABLE_CODES` incomplete vs the real ISMN archive | `ready-for-agent` | — |
| 04 | Task 141 | Record comparison identity + `ismn_aggregate_by` in `run.json` | `needs-triage` | — |
| 05 | Task 142 | Rename `tests/analysis_reader/` | `ready-for-agent` | — |
| 06 | Task 143 | Cross-package CI for the ADR-0050 seam | `ready-for-agent` | — |
| 07 | Task 102 | NSMC year-by-year conversion — disposition | `ready-for-human` | — |
| 08 | Task 121 | Mid-series gap years — disposition | `ready-for-human` | — |
| 09 | Task 135 | Canonical `chunk_hint_pixels` per FY-3 satellite | `ready-for-human` | — |
| 10 | Task 88 | Full campaign execution — disposition | `ready-for-human` | — |
| 11 | Checkpoint F | Spike verdict — close or restate | `ready-for-human` | — |
| 12 | Checkpoint D | Phase 11 complete | `ready-for-human` | 01 |
| 13 | Checkpoint I | Phase 10 complete | `ready-for-human` | 01 |
| 14 | *new* | `rust-core` never reads the chunk-hint sidecar | `needs-triage` | — |
| 15 | *new* | Rayon pool not sized to physical cores, contrary to SPEC | `needs-triage` | — |
| 16 | *new* | `streaming_smoke` does not measure RSS, contrary to ADR-0010 | `needs-triage` | — |
| 17 | *new* | Intent's headline performance claim never benchmarked | `needs-info` | 01 |
| 18 | *new* | Prose drift across README / STATUS / presets / SPEC-dist | `ready-for-agent` | — |

**Frontier:** 02, 03, 05, 06 are `ready-for-agent` and unblocked, and
**18 joins them** as of 2026-10-18. **02 is the critical path for the paper
figures** — and its *raw* side no longer exists, so read its warning before
running it. 01 is no longer a build ticket: the stores were verified on
2026-10-19 and only a disposition remains. 14–16 are `needs-triage` and
therefore **not** frontier: each is a choice between implementing what the spec
says and amending the spec, which `AGENTS.md` reserves for a human. 17 is
blocked on 01.

⚠️ **14–16 are the same shape of defect**: a specification asserting an
implementation that is absent. `docs/next_qa4raster-design-figure.tex` avoids
every one of them, deliberately, and says so on its face.

## ✅ Settled 2026-10-19: the raw data is gone

`F:\DATA` enumerated directly. It holds `archive/` (51.98 GB, 48 slices),
`zarr/` (102.29 GB), `smap_qa_stores/` (15.66 GB) and the 41.38 GB ISMN
archive. **`smap/` and `数据集/` are both absent.**

This resolves a contradiction the repo carried for two weeks, dated
2026-10-05 on both sides: `docs/STATUS.md` was **right**, `tasks/todo.md`
§ Checkpoint I's "SMAP's 1 114 GiB do still exist" was **wrong**.

**Permanently unmeetable, not merely open:** SMAP bit-identity to source,
SMAP bit-reproducible rebuild, and the raw side of the archive parity check.
Three tickets are affected (01, 02, 13) and each says so where it matters.

**Verified good on the same pass:** all 20 SMAP quarterly stores present and
correct (`float32`, 1 608 531 px, 1 793 timesteps), the static store complete
(19 arrays, 99.73 MB uncompressed), the 33-day 2019 gap **preserved exactly**
(2019-06-20 … 2019-07-22), and **exactly 7** degraded granules visible in
`surface_flag_am`. The stores are the last surviving copy of SMAP L3 for
2017–2021 at this resolution — irreplaceable, not disposable.

## Standing caveat

A status line in `tasks/todo.md` is a **claim, not a measurement**, and has
been wrong at least twice about at least this much work. `tasks/review-open-work.md`
is the standing audit of exactly that. Before starting a ticket, confirm the
claim against the artefact — read the store, read the preset, run the suite.
Each ticket records what was measured, when, and by which script.
