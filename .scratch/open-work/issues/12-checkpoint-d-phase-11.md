# 12: Checkpoint D — Phase 11 complete

**Migrated from:** `tasks/todo.md` L14178, "Checkpoint D — Phase 11 complete [PENDING]"

**What to decide:** whether Phase 11 (`rust-core` `float32` + the `convert` dtype and flag contract) is complete, and whether to sign off. **Human sign-off is required, and only then may Checkpoint 13 close.**

**Blocked by:** 01 (build and verify the SMAP QA and static stores) — this gate's first criterion is "both stores built, verified, and reported", and both stores are Task 131's deliverable.

**Status:** ready-for-human

**Specs:** `specs/SPEC-rust-core.md`, `specs/SPEC-convert.md` (rev U / dtype + flag contract)
**ADRs:** ADR-0046 (source precision and `rust-core` f32)
**Docs that must agree:** `docs/audits/smap-l3-layer-catalog.md`

## Acceptance criteria

- [ ] Both stores built, verified, and reported. *(→ ticket 01)*
- [ ] The store is bit-reproducible from raw. *(→ ticket 01)*
- [ ] All of these pass: `test_dtype_fidelity.py`, `test_flag_width.py`,
      `test_pass_arrays.py`, `test_no_flag_filtering.py`,
      `test_static_output.py`, `test_product_metadata.py`,
      `test_sentinel_before_cast.py`, and `dtype_parity.rs`.
- [ ] The 19-metric validation runs against the new stores **unchanged**
      (intent doc § Success).
- [ ] `docs/audits/smap-l3-layer-catalog.md`, both specs, ADR-0046,
      `CHANGELOG.md` and `README.md` agree with what was built.
- [ ] **Human sign-off, and only then may Checkpoint 13 close.**

## The criterion that will bite

*"The 19-metric validation runs against the new stores **unchanged**"* is the
load-bearing one. Phase 11 changed the dtype and the flag contract, and the
whole point of the per-metric reference apparatus (ADR-0029, ADR-0030,
`specs/SCHEMA.md`) is that a metric's value is pinned. If any of the 19 moves
when the store dtype changes, that is a finding, not a tolerance to widen.

Use `specs/SCHEMA.md`'s Reference column to know which metric is pinned to
pytesmo and which to a committed simpler-Python reference under
`crates/ref-tests/references/`. Both are load-bearing; neither is advisory.

## Ordering

Ticket 01 gates this gate. Ticket 02 (archive parity re-run) does not block
it, but is worth finishing first if the runs can overlap — it is much shorter
than 01 and it is on the paper-figures critical path.

## Comments
