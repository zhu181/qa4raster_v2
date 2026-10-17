# 01: Build and verify the SMAP QA and static stores

**Migrated from:** `tasks/todo.md` L13758, "Task 131: build and verify the SMAP QA and static stores [M] [IN-PROGRESS]"

**What to build:** the SMAP L3 QA store for 2017–2021 as 20 quarterly stores, and the static store, both verified against the raw granules on `F:\DATA\smap`. This is the long pole of the open work: it gates checkpoints 12 and 13, and `F:` must not be retired before it closes.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

**Specs:** `specs/SPEC-archive.md`, `specs/SPEC-convert.md` (rev U, rev V)
**ADRs:** ADR-0031, ADR-0046
**Requires:** `F:` to still exist (1 506 GiB free at the last check).

## Restated acceptance criteria (2026-09-26, human decision)

- [ ] The QA store is built for 2017–2021 as **20 quarterly stores**, 4 arrays each, 1 608 531 land pixels, **~6.65 GiB total**.
      *Was: one store of 1 760 timesteps, ~3.44 GB — both figures were wrong.*
- [ ] The static store is built, 19 layers, ~0.13 GB.
- [ ] The 33-day 2019 gap is **preserved as a gap**, not synthesised.
- [ ] The 7 degraded granules are visible, not smoothed over.
- [ ] A manifest records every granule consumed.
- [ ] Spot-verified against raw: for a sample of granules, the stored `soil_moisture` values are **bit-identical** to the source at the land pixels, and `surface_flag` is byte-identical.
- [ ] The stored 33-day gap and the degraded granules are confirmed present in the built store.
- [ ] The campaign log records **the rev-U boundary**, so a pre-rev-U result is never compared against a post-rev-U one.
- [ ] `presets/logs/smap_stores.md` — the report, following the shape of `presets/logs/archive_verify.md`.
- [ ] The store is **bit-reproducible**: a rebuild from the same granules produces identical bytes.

## Why quarterly, from a measured fit

`tasks/task131_quarter_fit.py`, a real 2017-Q1 build:

| | |
|---|---|
| timesteps | 90 |
| peak RSS | **15 099 MiB** (14.7 GiB) |
| headroom | 3 743 MiB (budget = 80 % of 23 GiB free) |
| wall clock | 187 s |
| on disk | 319.5 MiB (**3.55 MiB/day**) |
| verdict | **FITS** |

Per-year (365 days) extrapolates from the same fit to **~59.6 GiB** — over
the 23 GiB free. Per-year cannot complete, so quarterly is the largest safe
granularity measured and 20 of them reproduce the full span.

## Why it is still open

`convert` cannot build the 1 760-timestep store in one invocation on this
machine. The deliverable was restated as 20 quarterly stores at a
human decision on 2026-09-26, and no quarterly store has been recorded as
built in the ledger. Confirm which, if any, exist before starting — the
ledger's `[IN-PROGRESS]` is a claim, not a measurement.

## Notes carried forward

- This is the only task that protects **SMAP's raw granules**. NSMC and FY-3
  raw are already retired (`F:/DATA/数据集` gone); SMAP's 1 114 GiB on
  `F:\DATA\smap` are the last raw copy. Checkpoint I does **not** protect
  them — `specs/SPEC-archive.md` § Ask first lists "adding a product beyond
  NSMC and FY-3 (in particular SMAP or ISMN)" as a gate.
- Related: `docs/audits/smap-l3-layer-catalog.md` must agree with whatever
  gets built (this is checkpoint 12's criterion).

## Comments
