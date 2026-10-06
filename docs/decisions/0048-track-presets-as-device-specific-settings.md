---
status: ACCEPTED
date: 2026-10-06
source-of-truth: specs/SPEC-dist.md § Version control and ignored paths
---

# ADR-0048: track `presets/` as device-specific settings

## Context

`.gitignore` excluded `presets/*` on a stated reason: these are
per-machine run configs that hardcode absolute `F:/DATA/...` paths and
dataset ids, so "they are not intended to be shared". Only
`presets/README.md` was tracked, via an explicit negation.

That policy had a cost nobody measured until Task 136 did, and then it
turned out to be larger than the problem it was solving.

**1. It made the test suite lie in CI.** `tools/convert/tests/` is
tracked and asserts the presets exist. In a fresh clone `presets/` is
empty, so the preset tests either failed (20 did, on a bug where two
entries were literal paths rather than globs) or skipped (26 do). A
green CI run was therefore not evidence about the presets at all. The
tests are the *only* automated check on the binding between a convert
preset's output and the variable a validate preset reads from it — the
exact class of mismatch that destroyed `smap_spl3smpe_2017.zarr` on
2026-10-05.

**2. It made the record of completed work disposable.** The 2026-10-06
migration repointed 13 validate presets and rewrote 5 shape 2 configs.
`presets/*` is ignored, so none of that existed in git. AGENTS.md § 7
says "the shared workspace is the durable memory. Every commit is a
checkpoint" — and here a large chunk of the work had no checkpoint.
Task 136 put it plainly: a `git clean -xdf` would destroy the
definition of the 8.03 GiB SMAP QA build, the fix for the 2017
clobber, and the whole SMAP QA migration.

**3. The stated reason does not hold up.** The objection was that
absolute paths are machine-specific. They are. But they are not
*secret*: a scan of all 350 files found no credential, token or key of
any kind, only `F:/DATA/...` and `D:\1_Sources\...` paths. A path that
reveals a disk layout is not a secret; it is a **setting**, and
settings are exactly the thing a machine keeps and version control
records. The problem was never that the paths are device-specific. It
was that the files were **unversioned**, and the path thing was the
excuse.

## Decision

**`presets/` is tracked**, on a dedicated branch, as a body of
**device-specific settings** for the machine that produced them.

The device-specificity is not a caveat in a README that nobody reads.
It is stated in four places, because the failure mode is a future
reader assuming a preset is portable and silently running it against
the wrong store:

1. **The branch name** — `device-specific-presets`, so the branch itself
   is the first signal that its contents do not travel.
2. **`.gitignore`** — the exclusion is replaced by a comment recording
   what was decided and why, so the next person who finds a
   device-specific path has already read the answer.
3. **`presets/DEVICE-SPECIFIC.md`** — states what the presets describe,
   enumerates the absolute roots they assume, and says plainly that a
   different machine must edit them rather than run them.
4. **`presets/README.md`** — the first line, above the fold.

The paths stay absolute. Making them portable (an env-var reference, a
`*.local.json` overlay, a per-user template) was considered and is
**not** done here: it is a second change with its own migration, and it
would obscure the specific paths this repo's recorded measurements were
actually produced against. Portability is a follow-up, not a
precondition for tracking.

`presets/logs/` — 119 run logs, 120 KB — is included deliberately. They
are outputs rather than settings, but they are the evidence that the
recorded results came from the runs the presets describe, and at this
size excluding them would trade away provenance for nothing.

## Alternatives considered

### Keep ignoring `presets/*`; make CI generate its own fixtures
- Pros: no device paths in the repo at all; the published tree stays
  clean and portable.
- Cons: a generated fixture set is a *second* description of the same
  bindings, and it would drift from the real presets by construction —
  it cannot check the thing that actually broke. It also leaves the
  durability problem in place: the real presets stay disposable.
- Rejected: it treats the symptom (CI cannot see the files) while
  leaving both real costs in place.

### Track the presets and make them portable at the same time
- Pros: the ideal end state — tracked *and* runnable elsewhere.
- Cons: a much larger change touching 207 JSON files, needing a
  resolution order and an error message for "this path is not set on
  this machine", plus a decision about whether the recorded
  measurements still describe what the repo runs.
- Rejected for now, deliberately. It is a better end state and the
  right follow-up, but bundling it would have made this change hard to
  review and impossible to revert on its own. The durability problem
  is urgent; portability is not.

### Track them on `main`
- Pros: no branch to merge, available to everyone by default.
- Cons: makes device-specific settings indistinguishable from portable
  ones in the default branch, which is the ambiguity this ADR exists
  to prevent.
- Rejected: a branch makes the boundary visible.

## Consequences

- Positive: `presets/` becomes reviewable, diffable and CI-checkable.
  A preset migration is a commit like any other. The convert→validate
  binding test now runs against the real tree in a fresh clone rather
  than skipping 26 tests.

  **Verified, not asserted.** Cloned this branch to a temp directory
  (2026-10-06) and ran the two preset test modules there:

  | | before (Task 136) | after |
  |---|---|---|
  | `test_smap_presets.py` + `test_preset_path_collisions.py` | 26 skipped, 0 failed | **209 passed, 3 skipped** |
  | `presets/` present in a fresh clone | 0 files (only the tracked README) | 351 files, 207 JSON |

  All 3 remaining skips are correct: two need an SMAP HDF5 granule that
  was removed on 2026-10-05, and one is the collision test's
  `MISMATCHES` parameter set being **empty** — the good case, no convert
  preset breaks a validate preset's binding.

- Positive: the definition of the SMAP QA build, the 2017 fix and the
  QA migration become durable. `git clean -xdf` no longer destroys work.
- Positive: the `skipif` markers in `tools/convert/tests/` stop firing
  on the real tree. They stay — a clone on a machine with no `presets/`
  at all should still skip rather than fail.
- **Negative: the repository now contains paths to one machine's
  disks.** A reader on another machine who runs a preset unmodified
  will fail on a missing `F:/DATA/...`, and the failure is a
  filesystem error rather than a message explaining that presets are
  device-specific. This is the "wait, why is there a hardcoded `F:/` in
  git?" moment, and it is the accepted cost.
- **Negative: the preset tests now assert against tracked files, so
  editing a preset is a test-visible act.** That is the point, but it
  means a local experiment that edits a preset will show up in
  `git status` and may be committed by accident.
- Negative: the tracked tree now claims to describe device state, so it
  can go stale silently as the machine changes. Nothing in the pipeline
  compares the presets' paths against the disks that exist today.

## Cross-references

- `specs/SPEC-dist.md` § Version control and ignored paths
- `presets/DEVICE-SPECIFIC.md` — the device-specificity statement
- `presets/README.md` — the family documentation
- `tasks/todo.md` — Task 136 (the audit that forced this), Task 138
  (the migration whose output was unversioned)
- `tools/convert/tests/test_preset_path_collisions.py` — the binding
  test this policy un-skips
- `tools/convert/tests/test_smap_presets.py` — same
