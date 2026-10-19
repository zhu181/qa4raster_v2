# 13: Checkpoint I — Phase 10 complete, and whether the archive replaces the raw

**Migrated from:** `tasks/todo.md` L12195, "Checkpoint I — Phase 10 complete [PENDING]"

**What to decide:** whether `F:` can be retired — i.e. whether the `tools/archive` output at `archive_format_version: 1` is a sufficient replacement for the raw NSMC/FY-3 source it was built to preserve.

**Blocked by:** 01 (build and verify the SMAP QA and static stores) for its
*disposition*, not its build — the build is verified as of 2026-10-19.

**Status:** ready-for-human

**Specs:** `specs/SPEC-archive.md`, `specs/SPEC-convert.md` rev T
**ADRs:** ADR-0045 (accepted 2026-10-02), ADR-0047 (SMAP out of scope for archive)
**Intent:** `docs/intent/next-qa4raster-archive.md`
**Audit:** `tasks/review-open-work.md` Finding 1

## ✅ Resolved 2026-10-19 — the contradiction is settled, the loss is real

`F:` was re-attached on 2026-10-19 and its contents measured directly.
**The question this gate was written to answer has been answered by fact.**

`F:\DATA` holds exactly four directories:

| Path | Size | What it is |
|---|---:|---|
| `archive/` | 51.98 GB | **48 published slices** — nsmc 23, fy3b 10, fy3c 8, fy3d 7 |
| `zarr/` | 102.29 GB | the converted stores |
| `smap_qa_stores/` | 15.66 GB | 20 quarterly + 5 yearly + 1 static |
| `Data_separate_files_header_…` | 41.38 GB | the ISMN archive |
| ~~`smap/`~~ | — | **absent** |
| ~~`数据集/`~~ | — | **absent** |

**`docs/STATUS.md` was right and this gate's own note was wrong.** It
claimed (line 25, below's predecessor) that "SMAP's 1 114 GiB of raw
granules *do* still exist on `F:\DATA\smap`", dated 2026-10-05 — the same
date as STATUS.md's contrary claim. They are gone.

So the gate's escape clause — *"or SMAP's loss is an explicit human
decision"* — has been met **by fact rather than by decision**. That is a
real difference for the record: nothing was chosen, and nothing should be
written as though it were.

**What this gate now decides**, in order:

1. Is the archive at `archive_format_version: 1` a sufficient replacement
   for raw NSMC + FY-3? *(The successor exists. The subject is gone.)*
2. SMAP's loss is a **record**, not a decision still to be taken. Say so
   plainly.
3. Ticket 02's raw-parity re-run is now the **last** opportunity to
   establish NSMC/FY-3 raw parity, and it may be impossible. Settle it
   before this gate closes.
4. Ticket 12 (Checkpoint D) needs 01's disposition, which needs this.

**Do not use this gate to authorise deleting anything.** Both retentions
have already happened; nothing here is a retention decision any more.

## Superseded: the pre-2026-10-19 reading of this gate

The note this replaces said: *"The raw NSMC/FY-3 source `F:/DATA/数据集` no
longer exists… Only the derived dense-grid archive (~52 GiB) and the
converted stores survive. SMAP's 1 114 GiB of raw granules **do** still
exist on `F:\DATA\smap`."* The first half was right; the second half was
not. Kept because the error is instructive: a claim about data that no
longer exists cannot be re-checked from the ledger, only from the disk.

## The gate: this checkpoint does **not** protect SMAP

Added 2026-09-26. Checkpoint I originally protected the **NSMC/FY-3** archive
only. It does **not** protect SMAP, because `specs/SPEC-archive.md` § Ask
first lists *"adding a product beyond NSMC and FY-3 (in particular SMAP or
ISMN)"* as a gate — and ADR-0047 puts SMAP out of scope for `archive`.

**This is why ticket 01 blocks this gate.** SMAP's raw granules are the last
raw copy on this machine. Until Task 131 closes — or SMAP's loss is an
explicit human decision — `F:` must not be retired.

Ticket 01's own words: *"This task is what unblocks Checkpoint I. Until it is
`[DONE]` — or SMAP's loss is an explicit human decision — `F:` must not be
retired."*

Note the escape clause: **"or SMAP's loss is an explicit human decision."**
That is a legitimate outcome of this gate, and it should be recorded as a
decision rather than left as an open task.

## Acceptance criteria

The ledger's criteria are framed around a Phase 10 that Tasks 109–120 already
completed. Verify them against what was built rather than restating them:

- [ ] Task 120's `verify --against-raw` passed over the whole archive — and
      note that this was the **pre-deletion** check. `F:` NSMC/FY-3 raw is
      already gone, so the check cannot be re-run for those products. Its
      recorded result is now the only evidence.
- [ ] The archive at `archive_format_version: 1` is confirmed sufficient as
      the sole remaining copy of NSMC/FY-3.
- [ ] Ticket 01 closes, **or** SMAP's loss is recorded as an explicit human
      decision.
- [ ] Ticket 02's end-to-end parity re-run passes — a store written through
      `convert` from the archive must be bit-identical to the raw path's. If
      the raw is gone, this is the last chance to establish it at all, which
      is a strong reason to run it before any further retirement.
- [ ] **Human review.**

## Comments
