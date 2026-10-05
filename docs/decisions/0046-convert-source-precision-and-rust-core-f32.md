---
status: ACCEPTED
date: 2026-09-26
accepted-by: user (Ask-first sign-off, per `AGENTS.md` § Ask first "Changing a `pub` Rust API" and `docs/decisions/README.md` § ADR template)
source-of-truth: specs/SPEC-convert.md rev U Resolved Decisions #13, #14, #17, #18
---

# ADR-0046: `convert` writes `float32` data arrays, and `rust-core` learns to read them

## Context

This ADR is the cross-module consequence of
[`docs/intent/smap-qa-stores.md`](../intent/smap-qa-stores.md), which
scopes the SMAP QA store to two layers. That scoping is
`convert`-local and uncontroversial on its own. The decision recorded
here is the one that escapes the module boundary.

### The defect being fixed

`convert` widens every data array to `float64` on the way to zarr.
Measured against the shipped store
`F:/DATA/zarr/smap_spl3smpe_2017.zarr`:

| Array | Stored dtype | Source dtype | Overhead |
|---|---|---|---|
| `sm` | `float64` | `float32` | 2× |
| `qual` | `float64` | `uint16` | **4×** |

Five years, two arrays, AM only: **4.575 GB**. The widening is not
free at any horizon, and it is *most* expensive exactly when it
matters — ADR-0045 makes the values-faithful archive the replacement
for the raw files, so the QA store becomes the last copy and every
gratuitous byte is permanent.

**The widening is a single line.**
`tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py:1339`
builds the `(T, N)` matrix as `float32`; `:1383` casts every variable
to `float64` in one dict comprehension. Every satellite read already
returns `float32` — ENVI `:402` / `:449`, GeoTIFF `:622`, SMAP HDF5
`:694`, regrid source cube `:1559`. Removing the widening is therefore
deleting a cast, not designing a policy.

### The constraint it collides with

Removing the widening was assumed to be a `convert`-local change. It is
not. `crates/rust-core/src/dataset/reader.rs:204` reads a data array by
copying raw bytes into a `Vec<f64>`:

```rust
fn read_f64(array: &Array<dyn ReadableStorageTraits>, n: u64, name: &str) -> CoreResult<Vec<f64>> {
    let bytes = array.retrieve_array_subset(&full_subset(array))...;
    let mut out = vec![0.0_f64; n as usize];
    copy_bytes(&bytes, &mut out)?;
```

and `copy_bytes` (`:222`) length-checks against
`size_of_val(out) == n * 8`. `FromBytes` is implemented for `i64` and
`f64` only (`:260-272`) — **there is no `f32` impl.**

So a `float32` data array fails today. The failure is *clean, not a
panic* — the length guard at `:233` returns
`CoreError::Internal("byte buffer too small: 6_434_124 < 12_868_248")`
before any reinterpretation — but the message is **actively
misleading**: it describes a buffer problem when the real problem is a
32-bit dtype. Someone hitting this will debug the wrong thing.

### A second constraint, easy to miss

`align` decides a positional join only when `lat` and `lon` are
**bit-identical** (`src/next_qa4raster/align/writer.py:81`). SMAP's
granules carry `latitude` / `longitude` as `float32`; NSMC and FY-3 are
regridded onto the shared grid as `float64`. Widening SMAP's
*coordinates* to `float64` is therefore **load-bearing, not lazy** — it
is what makes `SPEC-convert.md` rev D #7's claim that "the `align`
grid-equality check passes trivially" true. A blanket "everything is
`float32`" rule would break every SMAP × NSMC and SMAP × FY-3 pair.

### The third constraint, and the subtlest

`archive_reader.py:388` maps a sentinel to NaN **only for floating
arrays**:

```python
if not np.issubdtype(matrix.dtype, np.floating):
    return matrix
```

An integer archive array passes through with its bit patterns intact —
deliberately, because a flag or count that legitimately equals the
sentinel must not become "missing". Normalising dtype to `float32`
*before* that check flips the guard from `False` to `True` and rewrites
genuine integers into NaN, which is the exact data destruction
`SPEC-archive.md` exists to prevent. **Dtype normalisation is therefore a
writer step, after the reader's sentinel mapping has run.**

### The quality half

The same intent removes `convert`'s quality gate. The current SMAP
preset filters on `FIL_BITMASK bits=1`, which is bit 0 of
`retrieval_qual_flag` — `Retrieval_recommended`, measured set on ~93 %
of the **entire global grid, ocean included**. It is not a data gate.
Worse, the layer's own documented semantics are contradicted by its
values: over the land set, `Retrieval_success` is set on **100 %** of
the pixels that have *no* soil moisture and 9.5 % of those that do, and
`Retrieval_attempted` is set on **zero** pixels that have a value.

`surface_flag` replaces it, stored raw at `uint16` (it is 12 bits; the
spec's `uint8` flag pin would truncate it). `convert` applies no reject
policy — the policy belongs to validation, where the research question
is known. This is defensible on its own; the measured reason it matters
is that of the valid land pixels in a granule, `radiometer_frozen_ground`
is set on 42.6 % and `dense_vegetation` on 27.8 %, so a reject-all
policy would discard most of the archive.

## Decision

> **Accepted by the user on 2026-09-26.** This discharges the
> `AGENTS.md` § Ask first item ("Changing a `pub` Rust API") for the
> `rust-core` reader change, and makes the `SPEC-rust-core.md` revision
> a required deliverable rather than an optional one. Both halves are
> now unblocked: `convert` may write `float32`, and `rust-core` is
> expected to read it.
>
> **The `SPEC-rust-core.md` revision is now written** — Resolved
> Decision #12 and § Data-array dtype acceptance. The spec gate is
> closed. What remains is implementation, and the open question about
> fixture scope is settled in that spec: fixtures keep writing
> `float64` and the reader accepts both.

`convert` writes **uniform `float32` data arrays** — not "whatever the
source ships", and not `float64`.

| Array class | Dtype | Why |
|---|---|---|
| `<variable>` | `float32`, uniform | one case for every consumer; the kernel computes in `f64`, so `f32 → f64` at read is lossless |
| `<variable>_flag` | source width | a bitfield is not a measurement; `surface_flag` is 12 bits, an 8-bit flag padded to 16 is 2× waste |
| `time` | `int64` ns | the `DatasetStore.time_ns` contract |
| `lat`, `lon` | `float64` | `align`'s bit-identical grid check |
| `gpi`, `land_pixel_id` | `int64` | grid identity, not measurement |

Uniform beats source-precision for one reason that matters: a consumer
that must handle `float32`, `float64` *and* "whatever this slice
declared" is worse than one handling a single case — and
`archive_reader.py:285` deliberately returns the archive's own dtype, so
a source-precision rule would have inherited a second dtype policy from a
module that has no business owning one.

**Narrowing is real but bounded, and it does not touch the data this
decision exists for.** `float64` sources are `ismn_stm.py:420` and the
synthetic fixture at `samples.py:79`; both are re-derivable.
**SMAP, NSMC and FY-3 are all `float32` already.** This is not
losslessness and the ADR does not claim it.

**Precondition:** `rust-core`'s dataset reader gains `float32` support
— an `impl FromBytes for f32` plus dtype dispatch in `read_f64` (renamed
to reflect that it is no longer `f64`-only) — **and its misleading
`byte buffer too small` error is replaced with one that names the actual
mismatch.** This is a `SPEC-rust-core.md` revision, not a detail of
`convert`.

**Ordering constraint:** dtype normalisation happens in the writer,
**after** the reader's sentinel mapping. See Context, third constraint.

`convert` stores `surface_flag` raw and applies no reject policy. The
`retrieval_qual_flag` slot is removed from the SMAP store rather than
left empty.

### Why the kernel's numerics do not change

Worth stating because it is the natural objection to touching
`rust-core`. The metric kernel already computes in `f64`. Reading a
`float32` array and widening it to `f64` at the boundary is a
**lossless** conversion — every `f32` is exactly representable as `f64`.
So the pinned pytesmo comparisons, the per-metric reference targets, and
every tolerance in `SPEC-rust-core.md` § Acceptance criteria are
unaffected. The change is **storage-side only**. That is what makes it
cheap, and it is a statement to be *verified by test*, not assumed.

### NSMC and FY-3 are now served from the archive

Both products live in the zarr v3 archive
([`ADR-0045`](0045-convert-reads-archive-by-schema-not-code.md)), so the
archive — not `F:` — is their source of truth. Both archive as
`float32`, so the uniform rule is a no-op for them. The consequence worth
recording is directional: **their dtype, decode and sentinel contracts
are already settled and pinned by ADR-0045's parity suite, so SMAP now
has to conform to a standard that already exists** rather than setting
one. That is why the third constraint above is phrased as a hazard
rather than an open question — ADR-0045 already got it right for
integer arrays, and this decision must not undo it.

## Alternatives considered

### Keep data arrays at `float64`; fix only the flag arrays
- Pros: no `rust-core` change, no `SPEC-rust-core.md` revision, no
  Ask-first gate. `qual`'s 4× waste is fixed for free, because nothing
  in the Rust core reads a flag array at all.
- Cons: leaves the largest array in the store 2× wider than the
  measurement, permanently, as the last copy.
- Rejected: it fixes the cheap half and leaves the expensive half, and
  the expensive half is the one the last-copy framing makes
  irreversible. Recorded because it remains the correct answer if the
  `rust-core` reader change turns out to cost materially more than the
  `f32` impl and a dispatch branch — in which case re-open this ADR
  rather than shipping a half-measure.

### Source precision rather than uniform `float32`
- Pros: never lossy in principle; the store mirrors whatever each
  product ships, which reads as maximal fidelity.
- Cons: a consumer must handle `float32`, `float64` and "whatever this
  archive slice declared"; `archive_reader.py:285` preserves the
  archive's dtype, so this rule imports a dtype policy from a module
  that has no business owning one; and it makes the cross-dataset
  comparison of contracts — the thing ADR-0045's parity suite exists to
  guarantee — impossible to state in one sentence.
- Rejected: measured, it buys nothing for SMAP, NSMC or FY-3, all of
  which are `float32`. It only adds a consumer obligation.

### Widen `float32` → `float64` inside `convert` deliberately
- Pros: zero downstream change; the kernel contract holds.
- Cons: this is the status quo. It is re-derivable from the source at
  any time, so storing it is storing an assertion, not a fact.
- Rejected: it is the defect. The point of the archive is to keep what
  cannot be recomputed; this is fully recomputable and is the cheapest
  thing to give up.

### Normalise dtype in the reader, before sentinel mapping
- Pros: one place; the writer stays simple.
- Cons: silently rewrites genuine integers equal to the sentinel into
  NaN, because `archive_reader.py:388`'s `issubdtype(floating)` guard
  flips. This is the data destruction `SPEC-archive.md` was written to
  prevent, reintroduced through a dtype change.
- Rejected: rejected on the same grounds ADR-0045 was — a converter
  convenience that can destroy an archival value is never worth the
  simplicity.

### Add `f32` to `rust-core` (chosen)
- Pros: exact (§ above); halves the dominant array; no numerics change;
  the `byte buffer too small` message stops misleading people.
- Cons: a `pub` Rust surface change requiring `SPEC-rust-core.md`
  revision and sign-off; a new test surface; `read_f64`'s name becomes
  wrong and callers need auditing.
- Chosen because the numerics argument makes the regression surface
  genuinely small, and because a wrong error message in the read path is
  a real maintenance cost independent of this project.

### Make `rust-core` read `zarrs::ArrayData` generically
- Pros: the correct long-term shape; no per-dtype impls at all.
- Cons: touches every read path in the kernel, including the streaming
  loop and the `try_into` sites; a much larger diff against a
  correctness-pinned core.
- Rejected: strictly more correct and strictly larger. Not this change.
  Worth revisiting if a third dtype appears.

### Cast in `align` instead
- Pros: leaves both `convert` and `rust-core` alone.
- Cons: makes the *pair writer* widen, so the aligned store is `float64`
  and the saving is paid once, downstream, for a different module. Moves
  the cost rather than removing it.
- Rejected: the widening has exactly one correct home, and it is not in
  the module that has to widen.

## Consequences

- Positive: the SMAP QA store is **smaller while carrying more**. It
  goes from 2 arrays, AM only, `float64` to 4 arrays (AM + PM ×
  `soil_moisture` + `surface_flag`) at source precision. Projected
  **3.44 GB** against today's **4.575 GB** — a projection from the
  measured per-array cost, not yet a measurement of a built store.
- Positive: "last copy" becomes defensible. The store no longer claims
  precision the instrument lacks, and no longer carries a flag whose
  documented semantics are known to be wrong.
- Positive: the quality policy becomes an explicit, testable,
  swappable analysis decision instead of a constant buried in a preset
  JSON — where `FIL_BITMASK bits=1` was invisible to anyone reading the
  store.
- **Negative: every existing `convert` output is invalid under #13** and
  must be re-converted. Coordinates are unaffected (already `float64`),
  so existing pairs still align; the data arrays must be rebuilt.
- **Negative: any SMAP QA result gated on `FIL_BITMASK bits=1` is not
  comparable to a post-rev-U result** and must be recomputed. This is
  the single most dangerous consequence, because the old gate was
  effectively a no-op: results produced under it look valid and are
  gated on nothing. Recorded here and in `SPEC-convert.md` #18 so it is
  not discovered later as an unexplained change in a published number.
- Negative: the coordinate exception looks arbitrary unless you know
  about `align`'s bit-identical check. A future agent "tidying" the
  dtype rule into a blanket `float32` would silently break every
  cross-dataset pair. The `SPEC-convert.md` #13 table exists to prevent
  that, and the rule has two escape hatches (`float64` coordinates,
  source-width flags) that must not be closed.
- **Negative: the narrowing is permanent for `float64` sources.** In
  practice that is ISMN and the synthetic fixture, both re-derivable —
  but the rule is general, and a future `float64` science product would
  be narrowed without a decision being taken. That is the accepted
  shape of this decision, stated here so it is a choice on the record
  rather than a surprise.
- **Negative: dtype normalisation becomes order-dependent.** The writer
  must run it *after* sentinel mapping. Nothing in the type system
  enforces that ordering, so it is a test burden — and it is the kind of
  bug that reads as plausible output rather than as a crash.
- Negative: `convert` gains two output forms (QA and static) that must
  agree on the N axis, kept in sync by a check rather than by a type.
- Negative: a `pub` Rust change lands in a core whose numerics are
  pinned to pytesmo. The lossless-widening argument is the reason this
  is acceptable, and it is therefore the thing most worth a test.

## Follow-on work this decision requires

- **`SPEC-rust-core.md` must be revised** to specify the `f32` read
  path, the renamed accessor, and the corrected error message. Until
  that revision lands, `AGENTS.md` § Always ("read the relevant spec
  before writing code") blocks the implementation. The Ask-first gate
  is discharged; the spec is not.
  **Done 2026-09-26** — Resolved Decision #12 and § Data-array dtype
  acceptance, including the fixture-scope decision this ADR had left
  open. The Ask-first gate and the spec gate are both closed;
  implementation is the remaining work.
- **Re-measure the scope of the reader change.** The "one line plus a
  dispatch branch" expectation for `read_f64` is an estimate from
  reading the code, not a measurement. `read_full` and `read_range`
  (`dataset/mod.rs:203`, `:284`) also allocate `f64` buffers and go
  through the same `copy_bytes`, so the change is plausibly three call
  sites rather than one. Record the measured figure when it lands, the
  way ADR-0045 did.

  **MEASURED 2026-09-26 (Task 122).** The estimate was wrong twice:

  - **Four call sites, not three.** `read_pixel_column`,
    `read_full`, `for_each_pixel_chunk` and `read_pixel_column_chunk`
    each allocated a `Vec<f64>` and called `copy_bytes` directly. They
    now all call one `decode_numeric` helper, so the *logic* lives in a
    single place and the four edits are mechanical one-liners. This is
    precisely why `SPEC-rust-core.md` #12 requires the dispatch at the
    primitive: per-caller branches would have been four chances to
    diverge.
  - **A new `CoreError` variant was required, and it is not
    crate-local.** `error.rs` states that new variants are added only
    via a spec update with a matching Python exception, and
    `crates/pyo3-bindings/src/error.rs` maps the enum in a **total**
    match — omitting the arm is a compile error, not a silent
    fallthrough. The change therefore spans `rust-core/src/error.rs`,
    `pyo3-bindings/src/error.rs`, and `SPEC-pyo3-bindings.md` § Error
    mapping (`UnsupportedDtype` → `ValueError`).

  **Verdict: larger than estimated, not a redesign.** The extra work is
  mechanical, already specified, and buys a typed error instead of a
  misleading string. The "fix the flag arrays only" fallback is **not**
  taken — that alternative exists to avoid a width change, not to avoid
  a two-crate error mapping.

  A third, smaller correction: `read_f64` was **not** renamed. The
  `float32` case is a widening inside `decode_numeric`, so no accessor
  became misnamed, and renaming it would have churned two coordinate
  call sites for no clarity gain.
- **`tools/convert/tests/test_sentinel_before_cast.py` and
  `test_dtype_fidelity.py`** are the tests that make this decision a
  measurement rather than a claim. They are specified in
  `SPEC-convert.md` rev U § Testing strategy and are not yet written.
- **`presets/convert/smap/smap_spl3smpe_2017.json`** must stop
  requesting `retrieval_qual_flag` and must have its stale grid
  corrected (`n_rows: 2436` for a 3856 × 1624 product) in the same
  pass, since both are consequences of this decision.

## Open questions

- Whether the `rust-core` change stays as small as the code suggests.
  If it does not, the "fix the flag arrays only" alternative above
  becomes live and this ADR should be reopened rather than worked
  around.
- ~~Whether `SPEC-rust-core.md`'s fixture builder writes `float32` data
  arrays after this change, or keeps writing `float64` with only the
  reader taught to accept both.~~ **Settled 2026-09-26 in
  `SPEC-rust-core.md` rev per ADR-0046:** fixtures keep writing
  `float64`, the reader accepts both, and a `float32` fixture is added
  alongside. The lower-risk option, chosen so this change does not move
  two variables at once in a correctness-pinned core.

## Cross-references

- `docs/intent/smap-qa-stores.md` — the confirmed intent, including the
  accepted cost (no re-running of DCA/SCA; flag semantics stay
  unresolved; the polar half-orbits stay unused).
- `specs/SPEC-convert.md` rev U — Resolved Decisions #13, #14, #17, #18;
  § Static `(N,)` output form; § `.q4r/product_metadata.json`.
- `docs/audits/smap-l3-layer-catalog.md` — the measured layer inventory,
  cost model, and the 10 conversion hazards this decision acts on.
- `src/next_qa4raster/align/writer.py:81` — the bit-identical
  `lat`/`lon` check that forces the coordinate exemption.
- `crates/rust-core/src/dataset/reader.rs:204,222,260-272` — the `f64`-only
  read path, the length guard, and the absent `f32` impl.
- `presets/convert/smap/smap_spl3smpe_2017.json` — the `FIL_BITMASK
  bits=1` gate and the `retrieval_qual_flag` request this removes; also
  carries a stale grid (`n_rows: 2436` for a 3856 × 1624 product) that
  should be fixed in the same pass.
- `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md` —
  the sparse-grid decision whose "grid-equality check passes trivially"
  claim the coordinate exemption protects.
