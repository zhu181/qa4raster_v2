# 09: Decide the canonical `chunk_hint_pixels` per FY-3 satellite

**Migrated from:** `tasks/todo.md` L14472, "Task 135: three FY-3 convert preset pairs disagree on `chunk_hint_pixels` [PENDING]" — filed 2026-10-05 by Task 134, out of its scope.

**What to decide:** three stores are each written by two presets that disagree in exactly one field, so whichever ran last decided the store's chunking. Pick the winner per satellite, then delete or repoint the loser.

**Blocked by:** None.

**Status:** ready-for-human

**Specs:** `specs/SPEC-convert.md` (chunking)
**ADRs:** ADR-0011 (sidecar chunk hint, not builtin)
**Guard:** `test_no_two_convert_presets_claim_the_same_output` in `tools/convert/tests/test_preset_path_collisions.py`

## The conflict

| store | preset A (`presets/convert/fy3/`) | preset B (top level) |
|---|---|---|
| `fy3b_mwri_2017.zarr` | `fy3b_mwri_2017.json` — **4096** | `fy3b_2017.json` — **256** |
| `fy3c_mwri_2017.zarr` | `fy3c_mwri_2017.json` — **4096** | `fy3c_2017.json` — **256** |
| `fy3d_mwri_2018.zarr` | `fy3d_mwri_2018.json` — **4096** | `fy3d_2018.json` — **256** |

`fy3b_2017q3.json` and `fy3/fy3b_mwri_2017q3.json` also share a path but are
byte-identical, so that duplicate is harmless.

## Acceptance criteria

- [ ] Decide the canonical `chunk_hint_pixels` per satellite.
- [ ] Delete the loser of each pair, or repoint it as Task 134 did for SMAP.
- [ ] Remove the three entries from `KNOWN_CONFLICTS` in
      `tools/convert/tests/test_preset_path_collisions.py`. **The test
      asserts the list is not stale, so this is enforced, not advisory** — it
      will fail until the entries go.
- [ ] Check whether the built FY-3 stores' chunking matches either preset. The
      store's actual chunk shape is the only record of which one ran.

## Why this is not mechanical

The ledger's words: *"Owner decision needed — this one is not mechanical."*

The evidence points at **256**: the `smap/` family uses 256 for exactly this
reason — a quarter at 4096 left no headroom on a 31.9 GB box. But FY-3
composites and peaks differently, so the SMAP precedent is suggestive rather
than decisive.

The last criterion is what settles it: **measure the chunk shape of the
built stores before choosing**, then make the presets agree with reality
rather than the other way round.

## Context worth knowing

`presets/` is now **tracked** (ADR-0048), so this decision is durable in git
— a precondition that did not hold when several of these tasks were filed.
Ticket 10 carries a related stale caveat about the runner script.

## Comments
