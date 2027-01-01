# Open-work triage — 18 tickets (`.scratch/open-work/spec.md`)

**Purpose.** One-line verdict per ticket: still possible, now impossible because the
2026-10-19 data-loss fact removed SMAP raw (`F:\DATA\smap`) and raw NSMC/FY-3
(`F:\DATA\数据集`), already done, or dropped. Written 2027-01-01 after reading
every ticket in `.scratch/open-work/issues/01-18` and confirming the `F:\DATA`
stores are still attached (read-only).

**Working tree state at triage.** Branch `triage/open-work-tickets` off `main`
(37bf7ed). Full suite `uv run pytest -q`: **395 passed, 3 skipped** (tests run
against local zarr fixtures only — none read raw HDF5/NetCDF/ISMN). No tags
exist; no `LICENSE` file committed; remote `zhu181/qa4raster_v2`.

---

## The data-loss fact (settled by measurement, 2026-10-19, re-confirmed read-only 2027-01-01)

`F:\DATA` holds exactly four directories:

| Path | Size | Contents | SMAP raw? |
|---|---:|---|---|
| `archive/` | 51.98 GB | 48 published slices (nsmc 23, fy3b 10, fy3c 8, fy3d 7) | — |
| `zarr/` | 102.29 GB | converted stores | — |
| `smap_qa_stores/` | 15.66 GB | 20 quarterly + 5 yearly + 1 static (+ json sidecars) | — |
| `Data_separate_files_header_…` | 41.38 GB | ISMN archive | — |
| `smap/` | — | **absent** — SMAP raw | ✗ gone |
| `数据集/` | — | **absent** — raw NSMC + FY-3 | ✗ gone |

Read-only check 2027-01-01: `zarr/` lists 64 stores (incl. `ismn_2010_2024.zarr`,
`ismn_cosmos.zarr`, `fy3b_mwri_*.zarr`, `fy3c_mwri_*.zarr`, `fy3d_mwri_*.zarr`);
`smap_qa_stores/` lists 54 entries (20 `smap_qa_YYYY[qN].zarr`, `smap_qa_YYYY.zarr`,
`build_summary.json`, `integrity.json`, `q1_rebuild.json`, …); `archive/` lists 4
product slice dirs. `F:\DATA\smap` and `F:\DATA\数据集` do not exist.

**The 15.66 GB of SMAP stores under `smap_qa_stores/` are the only surviving copy of
SMAP L3 for 2017–2021 at this resolution.** Treated strictly read-only in this
session: no write, no delete, no move, no backup taken by this agent (backup
confirmation is left to Leo — see "Left for Leo").

Three consequences of the data-loss fact, per `docs/STATUS.md` and the ticket files:

1. Ticket 01's two verification criteria — "spot-verified bit-identical to raw"
   and "bit-reproducible from the same granules" — **can no longer be met by any
   means**.
2. Ticket 02 — the raw side of the archive end-to-end parity comparison is gone;
   this was the last chance to establish NSMC/FY-3 raw parity.
3. Checkpoint I's escape clause ("SMAP's loss is an explicit human decision") was
   met **by fact rather than by choice**; that must be recorded as a fact, not a
   decision.

---

## Triage table

| # | Ticket | Verdict | One-line reason |
|---|---|---|---|
| 01 | Build and verify the SMAP QA and static stores | **ready-for-human** | Build complete & verified 2026-10-19 (20 quarterly + 5 yearly + 1 static, all dtypes/counts checked, 33-day gap + 7 degraded granules preserved), but the ticket's own Status is `ready-for-human` and its table still has three unchecked items (manifest, rev-U boundary, `presets/logs/smap_stores.md` report). Bit-identity-to-raw and bit-reproducibility are now **impossible** — raw gone. Human call: close with a loss record. |
| 02 | Re-run archive end-to-end parity re-run | **impossible as written** | Raw side (`F:\DATA\数据集` / `F:\DATA\smap`) gone — was the last chance for NSMC/FY-3 raw parity. An archive-vs-existing-zarr self-consistency check is a weaker claim and must not be reported as this ticket. Critical path for paper figures. |
| 03 | `VARIABLE_CODES` incomplete vs real ISMN archive | **do** | Measured 2026-10-05: 692 ISMN files carry 3 tokens outside `VARIABLE_CODES` (`sweq` 492, `tsf` 127, `su` 73). Ground truth needs ISMN data documentation (not inference); agentable once docs reached. |
| 04 | Record comparison identity + `ismn_aggregate_by` in `run.json` | **needs-triage** | Adding fields to `run.json` is a pub Rust surface change → AGENTS.md "Ask first" gate; human must approve the design before any code. Mechanical once approved. |
| 05 | Rename `tests/analysis_reader/` | **do** | Mechanical rename; update pytest config / CI / pyproject / guards; record before/after test counts. |
| 06 | Cross-package CI for the ADR-0050 seam | **do** | Add a CI job installing both packages that fails when `next_qa4raster_analysis` is absent (currently `importorskip` silently drops coverage). |
| 07 | NSMC year-by-year conversion disposition | **ready-for-human** | 15 stores built & verified, but criterion 3 (day count vs source `.img`) impossible — source retired; criterion 4 (peak RSS/year) unrecorded for 14 years. Human call: close with caveats or re-scope. |
| 08 | Mid-series gap years disposition | **ready-for-human** | 3 stores converted & valid but holes unfillable (archive short too, raw retired). Accept as "gap-year conversions" or re-scope to edge years — human call. |
| 09 | Canonical `chunk_hint_pixels` per FY-3 satellite | **ready-for-human** | 3 store/preset pairs disagree (4096 vs 256). Measure built stores' actual chunk shape, pick winner, delete loser, fix `KNOWN_CONFLICTS`. Human decision. |
| 10 | Full campaign execution disposition | **ready-for-human** | Campaign complete & runner expresses it (plan matches manifest), but never run end-to-end (~30 h). Human call: run it or accept stores + verified plan. |
| 11 | Checkpoint F spike verdict gate | **ready-for-human** | Gate superseded by Task 109's completed decoder-vendoring spike ("vendoring is CHEAP, ADR-0045 stands") — a finding, not a disposition already taken: the ticket's Status is `ready-for-human`, `specs/SPEC-archive.md` carries no Checkpoint F / "discharged" record, and the two mechanical criteria (ruff/pytest on `tools/archive/`, no v1 regression) are still unverified. Human call: re-verify them, then close and record the discharge in `SPEC-archive.md`. |
| 12 | Checkpoint D — Phase 11 complete | **blocked** (on 01) | First criterion is "both stores built, verified, reported" → ticket 01. Human sign-off required before Checkpoint 13 closes. |
| 13 | Checkpoint I — Phase 10 complete | **blocked** (on 01; fact answers core question) | Core question "can `F:` be retired / archive replace raw" answered by fact: NSMC/FY-3 raw gone. Blocks on ticket 01's disposition for its own closure. Do not authorize deletion. |
| 14 | `rust-core` never reads the chunk-hint sidecar | **needs-triage** | Spec says rust-core reads `.q4r/chunk_hint.json`; code doesn't. Implement hint consumption **or** amend ADR-0011 / `SPEC-rust-core.md` — human picks; spec change first. |
| 15 | Rayon pool not sized to physical cores | **needs-triage** | Spec says physical cores; code uses rayon default (logical). Add `ThreadPoolBuilder` + performance measurement **or** amend spec — human picks; no measurement exists yet. |
| 16 | `streaming_smoke` does not measure RSS | **needs-triage** | ADR-0010 / SPEC claim numeric RSS verification; test only asserts structural. Add platform RSS sampler **or** amend the two claims — narrow human call. |
| 17 | Intent headline performance claim unbenchmarked | **needs-info / blocked** | Needs `F:` back **and** a runnable `neo_qa4raster` on the same hardware; deprecation of `neo_qa4raster` is incomplete, so a clean comparison isn't available even in principle. Human picks benchmark/restate/defer. |
| 18 | Prose drift across README / STATUS / presets / SPEC-dist | **do** | Mechanical prose corrections against existing artefacts (A1–A9, B1–B4) + commit `LICENSE` (MIT) + third-party licence audit or explicit non-verifiable statement + lockfile (device mirror + `figures` extra). No design decision required. |

### Verdict summary
- **Done:** none → **0** (01 and 11 were marked done but both carry `ready-for-human` Status in their tickets and require a human disposition call)
- **Do (agentable, ready-for-agent):** 03, 05, 06, 18 → **4**
- **Ready-for-human (disposition call):** 01, 07, 08, 09, 10, 11 → **6**
- **Blocked on ticket 01:** 12, 13 → **2**
- **Needs-triage (human design decision, "Ask first"):** 04, 14, 15, 16 → **4**
- **Needs-info / blocked for human:** 17 → **1**
- **Impossible (raw gone):** 02 as written; plus the two verification criteria inside 01, criterion 3 inside 07, and the hole-filling goal inside 08.

0 + 4 + 6 + 2 + 4 + 1 + 1 = **18**.

---

## What I verified (read-only)

- `F:\DATA` still attached with all four directories; `zarr/` ~102 GB, `smap_qa_stores/` ~15.66 GB (20 quarterly + 5 yearly + 1 static SMAP stores) intact — the only copy of SMAP L3 2017–2021. **No write, delete, or move was made.** Backup not taken by this agent (left to Leo).
- `F:\DATA\smap` and `F:\DATA\数据集` absent — SMAP raw and raw NSMC/FY-3 both gone (re-confirmed 2027-01-01).
- `uv sync --frozen --extra dev` succeeds (lockfile resolves; `llvmlite` came down from the Tsinghua mirror in `uv.lock`).
- `uv run pytest -q`: **395 passed, 3 skipped** (tests use local zarr fixtures; none read raw files). Reference: `specs/SPEC-rust-core.md` § Acceptance criteria; `specs/SCHEMA.md` per-metric reference targets (10 pytesmo / 9 per-metric simpler-Python refs; no TBD cells).
- `git tag --list` empty; no `LICENSE` committed; all five `pyproject.toml` declare MIT but `LICENSE` is absent (ticket 18 C1).

---

## Left for Leo

1. **PyPI trusted-publisher setup + first tagged release** — v1 is feature-complete; release is blocked only on the manual PyPI trusted-publisher configuration (needs Leo's PyPI account — out of agent scope). No release tag was created by this session.
2. **F: store backup confirmation** — `smap_qa_stores/` (15.66 GB), the only copy of SMAP L3 2017–2021, must be backed up somewhere other than `F:` before anything is treated as "terminal". This agent took no backup (read-only constraint); confirm separately.
3. **Human disposition calls** — tickets 07, 08, 09, 10 (ready-for-human), 04/14/15/16 (needs-triage design decisions), 17 (needs-info), and the closure of 01/12/13 per the table above.
