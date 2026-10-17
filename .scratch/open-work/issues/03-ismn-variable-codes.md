# 03: `VARIABLE_CODES` is incomplete against the real ISMN archive

**Migrated from:** `tasks/todo.md` L10638, "Task 97: `VARIABLE_CODES` is incomplete against the real ISMN archive [PENDING]" — filed from Task 96.

**What to build:** `schema_ismn.VARIABLE_CODES` currently accepts 7 tokens; the ISMN archive contains 692 files carrying 3 more. Either the reader accepts the real tokens, or the repo records why the vendored spelling is retained. Either way the warning and the tests follow the decision.

**Blocked by:** None (can start immediately). Task 96 is `[DONE]`.

**Status:** ready-for-agent

**Specs:** `specs/SPEC-convert.md` (ISMN reader, ADR-0042 / ADR-0044 sensor-level metadata)
**ADRs:** ADR-0032 (ISMN station provenance), ADR-0034 (vendored readers), ADR-0042, ADR-0044

## Acceptance criteria

- [ ] Determine what each of `sweq`, `tsf`, `su` denotes — **ground truth from the ISMN data documentation, not inference from the names.**
- [ ] Either extend `VARIABLE_CODES` with the real tokens, or record why the vendored spelling is retained.
- [ ] The unresolvable-filter warning names whatever the final set is.
- [ ] A test pins the mapping for every token the reader will accept.

## Measured 2026-10-05 — the premise holds and the counts are exact

All 34 823 `.stm` files in
`F:\DATA\Data_separate_files_header_19500101_20250801_12406_UABm_20250801`
searched directly by filename:

| token | files |
| --- | --- |
| `sweq` | **492** |
| `tsf` | **127** |
| `su` | **73** |

`VARIABLE_CODES` ships 7 entries, so 692 files carry tokens outside it.
`parse_sensor_filename` rejects all 692, plus 11 malformed
`..._20250801.stm` files = **703 rejected** in total.

Today: a config asking for `swe` or `ssm` matches nothing; asking for
`sweq` now warns and matches nothing.

## ⚠ The measurement trap — this is the easy way to get this wrong

Counting these tokens *through `parse_sensor_filename`* returns
**"0 unmatched"**. The parser rejects the unknown tokens, so they never
reach the counter, and the instrument reports the bug is absent.

**Use a direct filename search, not the component under test, to count what
it cannot parse.** This is the same shape of error as Task 88's manifest
crying wolf and Task 137's self-comparing fixture: an instrument that
measures the wrong thing and reports success.

Reproduction: `tasks/review_task97.py` prints the false "0 missing";
`tasks/review_task97b.py` prints the real counts.

## Estimated scope

S — schema plus tests — **but it needs an external reference.** The ISMN
data documentation is the authority here. If it can't be reached, that is
`needs-info`, not a licence to guess from the token names.

## Comments
