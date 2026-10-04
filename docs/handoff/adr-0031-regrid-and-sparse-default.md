# Handoff: ADR-0031 regrid-in-convert + sparse land-pixel default + preprocess module + flat ISMN

> **Status:** Specs-only commit `53e0d5c` lands on `main` as of this
> handoff. No code changes in this commit. The architectural
> commitments are captured; the implementation work follows the
> standard skill chain: `planning-and-task-breakdown` →
> `incremental-implementation` + `test-driven-development`.

> **Anchor ADR:**
> [`docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`](../decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md)
> (PROPOSED → ACCEPTED when implementation lands).
>
> **Authoritative specs (all updated, all APPROVED):**
> - `specs/SPEC.md` v3 — capability map, 8 modules
> - `specs/SPEC-convert.md` rev D — regrid + sparse + flat ISMN
> - `specs/SPEC-align.md` rev B — grid-equality check passes trivially
> - `specs/SPEC-rust-core.md` rev per ADR-0031 — sparse land-pixel iteration
> - `specs/SPEC-analysis-reader.md` rev per ADR-0031 — ISMN re-bucketing
> - `specs/SPEC-preprocess.md` (new) — CDF matching + sliding-window anomaly

---

## What changed (one-paragraph summary)

The current `align.reference_driven` enforces strict grid equality
via `array_equal(lat)` / `array_equal(lon)`, which fails immediately
for every cross-dataset pair across the four real soil-moisture
datasets (SMAP L3 SPL3SMP_E on 9 km EASE-Grid 2.0, NSMC / ESA CCI on
0.1° lat/lon *(corrected 2026-10-02 from 0.25°; measured from the
source `.hdr` `map info` — see ADR-0031 § Context)*, FY-3 MWRI on
WGS-84 3600×1800 daily strips, ISMN on
a sparse point network). ADR-0031 commits to four architectural
moves that unblock cross-dataset validation: (1) `convert` re-grids
every output onto the fixed SMAP 9 km EASE-Grid 2.0 target grid; (2)
the new default output form is sparse over land pixels only
(~30% of the full grid), with a `.q4r/land_mask.json` sidecar;
(3) a new `preprocess` module (build order 5/8) between `align`
and `rust-core` provides optional run-time CDF matching and
sliding-window anomaly transforms; (4) ISMN keeps uniform
`(T, N)` shape — each station × network × depth becomes its own
N entry with metadata in `.q4r/ismn_stations.json`, no mean
anywhere, per-pixel/per-network aggregates computed by the analysis
layer via re-bucketing on the sidecar. Result: `align`'s grid check
passes trivially, the kernel iterates over real data only,
storage shrinks ~3.3×, and the kernel is not taught a new tensor
rank.

## What tests prove nothing yet

This commit is **specs + ADR only**. There are no test files in
this commit because no behavior changed yet — every existing test
should still pass against the existing fixtures (the changes are
forward-looking contract additions). The first proof point comes
when the implementation lands.

## What's next (in order)

Per the standard skill chain in `AGENTS.md`:

1. **`planning-and-task-breakdown`** against the approved specs.
   Produce `tasks/plan.md` + `tasks/todo.md` with thin-slice
   implementation tasks. Suggested first slice (one task):
   `ref-tests` integration test that demonstrates
   `convert → align → rust-core` end-to-end on a synthetic SMAP +
   ISMN pair, exercising the new sparse land-pixel form.

2. **Mark this ADR ACCEPTED** in `docs/decisions/README.md` and in
   the ADR front matter (status: ACCEPTED) once the first task
   lands and the integration test passes.

3. **`incremental-implementation` + `test-driven-development`**
   on each task in dependency order. The natural order, derived
   from the spec dependency graph, is:
   - `convert` rev D: implement regrid-to-SMAP-grid and
     sparse-land-pixel output for one vendored reader (recommend
     SMAP first, since it's the identity transform and exercises
     the land-mask infrastructure).
   - `convert` rev D: extend `geo_raster_file` for NSMC bilinear
     and FY-3 swath compositing.
   - `convert` rev D: extend `ismn_stm` for point-to-grid and
     `.q4r/ismn_stations.json` writing.
   - `align` rev B: verify grid-equality check passes trivially
     against the new sparse convert outputs (no code change, just
     a regression test).
   - `preprocess`: implement CDF matching first (more complex),
     then sliding-window anomaly.
   - `rust-core`: add internal `DatasetStore.land_pixel_id`
     field; thread through `.q4r/land_mask.json` reader; update
     result-store writer per ADR-0027.
   - `analysis-reader`: implement
     `ResultReader.aggregate_by_station` /
     `aggregate_by_network` / `aggregate_by_pixel` and the
     `ismn_aggregate_by` config field.

## Files changed in this commit (9 files, +1536 / −15)

| File | Change | Lines |
|---|---|---|
| `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md` | NEW (PROPOSED) | +327 |
| `docs/decisions/README.md` | Index entry for ADR-0031 | +2 / −0 |
| `specs/SPEC.md` | Capability map v3 (8 modules), build-order, changelog | +12 / −1 |
| `specs/SPEC-convert.md` | rev D: RD #6 #7 #8; sparse on-disk layout; sidecars; tech-stack row; boundaries | +128 / −14 |
| `specs/SPEC-align.md` | rev B: regrid-aware grid-equality note; `.q4r/land_mask.json` mirror | +38 / −15 |
| `specs/SPEC-rust-core.md` | rev per ADR-0031: optional `DatasetStore.land_pixel_id`; new sparse-form subsection; RD #10 #11 | +58 / −15 |
| `specs/SPEC-analysis-reader.md` | rev per ADR-0031: 4th Objective; 3 new `aggregate_by_*` methods; `ismn_aggregate_by`; RD #4 #5; Boundaries; Changelog | +113 / −15 |
| `specs/SPEC-preprocess.md` | NEW (full module spec) | +794 / −0 |
| `AGENTS.md` | Repo-layout 8 modules; "All 8 specs are approved" | +19 / −15 |

## Open questions (carried forward into implementation)

These were surfaced during the spec work and not resolved at the
ADR level. They are appropriate targets for the implementation
phase:

1. **`preprocess` CDF training-period scope (per-pair vs per-run).**
   Flagged in `SPEC-preprocess.md` § Open Questions. Recommended:
   per-pair (one CDF per comparison dataset) because it preserves
   flexibility when different comparisons have different
   reference periods. Implementation may reveal that per-run is
   simpler — defer the call to the first integration test that
   exercises both modes.

2. **Vendored-reader regrid-to-SMAP integration.**
   `SPEC-convert.md` rev D specifies the contract; ADR-0034's
   vendored `geo_raster_file` and `ismn_stm` readers need to
   learn the regrid step. The cross-vendoring-provenance
   paperwork (per ADR-0034 § Consequences) needs a follow-up
   update — flag it in the implementation task.

3. **Sparse dense-form legacy fixtures.**
   `rust-core` accepts both sparse and dense forms (per
   `DatasetStore.land_pixel_id: Vec<i64>` defaulting to empty).
   Existing `ref-tests` fixtures are dense. The first
   integration test should verify both paths produce identical
   metric values — if they don't, that's a regression to fix in
   the kernel, not in the convert layer.

## Out of scope (explicitly)

These came up during the interview-me round and were explicitly
rejected. They should not be silently re-introduced:

- CDF matching as a convert-time bias correction (rejected).
- Target-grid flexibility beyond SMAP 9 km EASE-Grid 2.0 (rejected).
- ISMN-as-target-grid (rejected).
- Dense full-grid output form (rejected; sparse is the new default).
- Multi-dimensional `(T, N, K, D)` shape for any dataset (rejected;
  the user explicitly confirmed "keep all even in same pixel" with
  no mean, which collapses any within-pixel aggregation that
  K × D would have expressed).
- Within-pixel mean / aggregation of any kind for ISMN or any
  other dataset (rejected; explicit user confirmation).
- Pair-of-pair or non-reference-driven alignment strategies
  (out of scope per `SPEC-align.md` § Out of scope).
- New metrics or any change to the pytesmo-pinning stance per
  ADR-0029.

## Reference for the next agent

- Intent restate: the conversation transcript in this session
  (2026-09-23 interview-me round, Q1–Q15).
- Anchor ADR: `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`.
- Specs: as listed above.
- Multi-agent protocol: `AGENTS.md` § "Multi-agent collaboration protocol".

## Unrelated work left in the worktree

This commit **does not** include the following pre-existing
modifications from other agents (preserved per AGENTS.md §
"Multi-agent collaboration protocol" rule 7):

- `examples/from_F_DATA/convert_*.json` (6 files, modified)
- `examples/workflow_multi_group.py` (untracked)
- `tools/convert/src/next_qa4raster_convert/{converter.py, readers/base.py, readers/geo_raster_file.py, sidecars.py, writer.py}` (5 files, modified)
- `tools/convert/tests/test_idempotency_perf.py` (untracked)
- `scripts/{verify_convert_perf.py, verify_hash_scoping.py, _zc_chunk_log.txt}` (2 untracked + 1 log)
- `docs/ideas/` (untracked directory)

These belong to other agents' in-flight work; their owners should
commit them separately. The most recent unrelated commit on `main`
was `c106d7c fix(convert): tolerate stale .tmp dirs on writer re-entry`.
