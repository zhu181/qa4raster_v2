---
status: ACCEPTED
date: 2026-09-27
source-of-truth: specs/SPEC-convert.md § Resolved Decisions #10 and rev H
---

# ADR-0042: the ISMN convert keeps only quality-`G` observations

## Context

Every ISMN `.stm` value line is
`YYYY/MM/DD HH:MM <value> <ismn_flag> <provider_flag>`. The flag column
is ISMN's per-observation quality class; `G` is the "good" class, and a
station's series routinely mixes classes. The vendored parser
(`readers/parser_ismn.py:140`) already extracts it — `iter_value_rows`
yields `(timestamp, value, ismn_flag, orig_flag)` and
`IsmnStmReader.read` copies `ismn_flag` into a `"flag"` DataFrame column
(`readers/ismn_stm.py:246-257`).

**Nothing then reads it.** The pivot that builds the `(T, N)` array is
`df.pivot_table(..., values="value")` (`ismn_stm.py:287`), so the `flag`
column is discarded, `orig_flag` is discarded at parse time, and the
reader never populates the `data["soil_moisture_flag"]` slot that
`converter.py:281` would have written. The resulting `ismn_*.zarr`
therefore carries **no quality information at all**: a non-`G`
observation is byte-identical to a `G` one. Measured, not inferred: the
`ismn_cosmos.zarr` root has no `*_flag` array.

Nothing downstream can compensate. `align` carries only
`comparison_flag`, and only from the *comparison* store — the
ISMN-as-reference direction (all four `examples/from_F_DATA/validate_*_
ismn.json` presets) has no `reference_flag` array in the aligned schema,
and its `comparison_flag` is documented as a matched/unmatched marker,
not a quality flag (`SPEC-preprocess.md` § Resolved Decisions #2).
`rust-core` reads no flag array at all: its only mask is
`compact_finite_pairs` (`stream/mod.rs:87`, `is_finite` on both sides,
then ADR-0039's available-case floor). So today every finite ISMN
observation enters a metric regardless of its quality class.

The project's own requirement is that **only `G`-class ISMN data is used
in validation**. The predecessor `local_qa4sm` implemented exactly that
as `FIL_ISMN_GOOD`, masking on `("soil_moisture_flag", "==", "G")`
(`validator/filters.py:356-358`, with the variable pulled in at
`:111-113`). That filter was not carried across the rewrite.

## Decision

**Apply the `G`-only filter at conversion time, in the reader, and make
it the default for every `ismn_stm` convert.**

- `IsmnStmReader` gains a `reader_options.quality_flags` knob. It is the
  set of accepted ISMN quality flags.
- **Absent → `("G",)`.** A convert that says nothing gets `G`-only.
  This is deliberately not an opt-in: the requirement is the library
  default, so a preset cannot silently opt out by omission.
- **`"quality_flags": null` → accept every flag.** The documented
  escape hatch, for a caller who wants the unfiltered series (to
  re-adjudicate quality later, or to audit the filter's effect).
- **A list → exactly those flags**, matched case-insensitively.
- **Non-accepted observations are dropped before the pivot**, not
  NaN-mapped: the row never enters `first_seen`, never enters the
  DataFrame, and its timestamp does not enter the output `time` axis
  unless some accepted observation on another station holds it. A
  station whose every in-period observation is filtered out keeps its
  N column and its `.q4r/ismn_stations.json` row with
  `original_timestamp_index = -1` — the row stays parallel to
  `lat`/`lon`/`gpi`, which is the ADR-0031 #8 contract.
- The filter is **per observation, not per station**: the station
  discovery path (`grid()`) parses headers only and is unchanged, so a
  station with mixed-quality data still appears in the store with NaN
  where its non-`G` observations were.

## Alternatives considered

### NaN-map the non-`G` value instead of dropping the row

- Pros: symmetric with the existing `-9999.0` sentinel handling
  (`ismn_stm.py:283`); keeps the observation timestamps on the time axis.
- Cons: the time axis then advertises observations the store deliberately
  refuses to score, and `original_timestamp_index` would point at a
  timestamp whose value is always NaN. The sentinel is *ISMN saying
  "no measurement"*; a quality flag is *ISMN saying "measurement, but not
  good enough"*. Different facts, different treatment.
- **Rejected by the user in favour of dropping the row.** The chosen
  semantics is the stronger one: filtered observations leave no trace in
  `time`.

### Keep accepting all flags by default; set `["G"]` in the presets

- Pros: no behaviour change for any existing config or test; the policy
  is visible at the config site, matching ADR-0041's habit of documenting
  a lever where it is set.
- Cons: the requirement is "only `G` is used in validation", and a
  default that accepts everything means every *future* ISMN preset must
  remember to opt in. A correctness default should not depend on every
  caller remembering it.
- **Rejected by the user.** The library default is `G`-only; a preset
  opts *out* with `null` if it truly wants everything.

### Propagate the flag through the pipeline and filter in `rust-core`

- Pros: keeps the full series in the zarr, so quality policy stays
  revisable without re-converting; `rust-core` already has a masking
  concept (`compact_finite_pairs`).
- Cons: it is the largest change on the table. It needs a
  `soil_moisture_flag` array from the reader, a new `reference_flag`
  array in the aligned schema (the ISMN-as-reference direction has no
  flag channel today), propagation through `preprocess`, a new masking
  input to the Rust streaming loop, and a `SPEC-rust-core.md` public
  surface change — every one of them an AGENTS.md "Ask first" item.
- Rejected for now, not permanently. If a future run needs to
  re-adjudicate quality without re-running `convert`, this is the shape
  it takes, and it should be argued as a new ADR against this one.

### Filter at analysis time

- Pros: no convert change; the store stays complete.
- Cons: still requires the flag to reach the store (so it inherits the
  whole cost of the option above), and it makes the *validation result*
  depend on a post-hoc step rather than on the input the pipeline
  actually consumed. `ResultReader` reads the run's zarr, not the ISMN
  store, so the flag would have to survive `convert → align →
  preprocess → run` intact.
- Rejected: highest cost, weakest guarantee.

### Make the accepted set a `convert`-level config field rather than a reader option

- Pros: filters are conceptually cross-dataset, and `convert` already has
  a top-level `variable` / `bbox` surface.
- Cons: `reader_options` exists precisely for per-reader configuration
  (`SPEC-convert.md` Resolved Decision #5), and a quality-flag vocabulary
  is reader-specific — SMAP's `retrieval_qual_flag` is an integer
  bitfield (`readers/geo_raster_file.py`), not ISMN's letter class. A
  shared field would have to be heterogeneous.
- Rejected: `reader_options` is the specified home for this.

## Consequences

- Positive: **the stated requirement is met by construction.** A caller
  cannot accidentally validate against dubious ISMN observations; they
  would have to write `"quality_flags": null` to do so.
- Positive: it is the cheapest possible implementation. The flag is
  already parsed; the change is one predicate in the row loop. No zarr
  schema change, no `align` change, no Rust change, no public Python
  surface outside `reader_options`.
- Positive: the resulting `ismn_*.zarr` is smaller — non-`G` rows are
  gone from both `soil_moisture` and `time`.
- Negative: **the filter is lossy and irreversible without a
  re-convert.** The excluded observations are not recoverable from the
  zarr; `"quality_flags": null` requires re-reading the source export.
- Negative: **it changes every ISMN result.** `ismn_cosmos.zarr` must be
  re-converted before the four `shape 2` presets reflect it; station
  counts, per-station sample sizes, and therefore every metric over
  SMAP × ISMN and FY-3 × ISMN will move. No pinned ISMN number from
  before this ADR survives unchanged, by design.
- Negative: **`time` shrinks.** The ISMN store is the *reference* in
  every current ISMN preset, and the reference defines the aligned time
  axis (`SPEC-align.md` § Aligned Zarr Shape). A station that reported
  only non-`G` data in the window drops out of `time` entirely, so
  `n_reference_timesteps` in `.q4r/alignment.json` falls. That is the
  intended reading — those were not usable observations — but it makes
  before/after alignment figures non-comparable.
- Negative: a row whose flag column is absent or empty parses as `""`
  (`parser_ismn.py:167`) and is **not** `G`, so it is dropped by
  default. Real `data_separate_files_header` exports always write the
  flag; a hand-built or truncated `.stm` will now convert to an empty
  store, and the converter's "reader returned no observations" error is
  the diagnostic. Callers with such files must pass
  `"quality_flags": null`.
- Watch for: the accepted set is matched case-insensitively and
  whitespace-stripped, but ISMN flags are single uppercase letters —
  do not extend the vocabulary speculatively.
- Watch for: this filter is about *quality class*, not the `-9999.0`
  sentinel. Both act on the same series and both end up as absent data,
  but only the sentinel is mapped to NaN inside a surviving timestamp
  (dropped rows remove the timestamp). Keep the two code paths distinct.

## Cross-references

- `specs/SPEC-convert.md` § Resolved Decisions #10 and rev H
- `docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md` — the
  reader this decision configures
- `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`
  #8 — the flat `(T, N)` ISMN contract and the parallel station sidecar
  that this decision preserves
- `docs/decisions/0039-pairwise-available-case-min-five.md` — the floor
  the filtered series is scored under
- `D:/1_Sources/local_qa4sm/validator/filters.py` — the predecessor
  `FIL_ISMN_GOOD` filter this restores
