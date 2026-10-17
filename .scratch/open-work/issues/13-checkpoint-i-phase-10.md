# 13: Checkpoint I — Phase 10 complete, and whether the archive replaces the raw

**Migrated from:** `tasks/todo.md` L12195, "Checkpoint I — Phase 10 complete [PENDING]"

**What to decide:** whether `F:` can be retired — i.e. whether the `tools/archive` output at `archive_format_version: 1` is a sufficient replacement for the raw NSMC/FY-3 source it was built to preserve.

**Blocked by:** 01 (build and verify the SMAP QA and static stores), and by
**`F:` being attached at all** — see below.

**Status:** ready-for-human

**Specs:** `specs/SPEC-archive.md`, `specs/SPEC-convert.md` rev T
**ADRs:** ADR-0045 (accepted 2026-10-02), ADR-0047 (SMAP out of scope for archive)
**Intent:** `docs/intent/next-qa4raster-archive.md`
**Audit:** `tasks/review-open-work.md` Finding 1

## ⚠ Largely pre-empted by a data-retention fact (2026-10-05)

The raw NSMC/FY-3 source `F:/DATA/数据集` **no longer exists** on `F:`. Only
the derived dense-grid archive (`F:\DATA\archive`, ~52 GiB,
`archive_format_version: 1`) and the converted stores survive. The
direct-convert presets that named it can no longer be re-run, and **the
archive is the sole remaining copy.**

SMAP's 1 114 GiB of raw granules *do* still exist on `F:\DATA\smap`, but SMAP
is not yet in the `tools/archive` pipeline.

So `F:` retirement is already done for **two of three products**. What
remains open is narrower than the gate's framing suggests: **is the archive at
version 1 a sufficient replacement?**

## ⛔ `F:` is not attached (observed 2026-10-17)

This gate exists to decide whether `F:` can be retired. As of 2026-10-17
**`F:` is not attached to the machine at all** — absent as a volume, no
`subst` entry, no network mapping, and the data has not been relocated to
`D:` or `E:`.

So the question this gate was written to answer has been overtaken: the
drive is not in a state where "retire it" is a decision anyone can take.
**Re-establish what `F:` holds before deciding anything here.**

The repo contradicts itself on what was already lost. Both accounts are dated
2026-10-05:

| Source | Claim |
| --- | --- |
| `docs/STATUS.md` | SMAP raw **removed**; the 8.03 GiB of QA stores are "unregenerable **today**" and are a "terminal derived artefact" |
| `tasks/todo.md` § Checkpoint I (this gate) | SMAP's 1 114 GiB of raw granules **"do still exist"** on `F:\DATA\smap` |
| `tasks/todo.md` § Task 131 | `F:` present, 1 506 GiB free (2026-09-26 sizing run) |

One of these is wrong, and the direction matters: if the raw is gone, the
stores are terminal and this gate closes on a loss record rather than a
verification. **Do not resolve this by picking the more convenient source.**

One fact is consistent everywhere: **`F:/DATA/数据集` (raw NSMC + FY-3) was
retired deliberately**, with the ~52 GiB archive as its successor.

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
