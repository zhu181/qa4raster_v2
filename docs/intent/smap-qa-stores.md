# SMAP QA + static stores — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2026-09-26.
> This document records **why** these stores have the contents they have,
> not **how** they are written — implementation belongs in
> [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md).
>
> Every claim below is **measured against the real archive** at
> `F:/DATA/smap` (1 793 granules, 2017-01-01 … 2021-12-31,
> 1 196.71 GB), not inferred from documentation. The measurements, and
> the scripts that produce them, are catalogued in
> [`docs/audits/smap-l3-layer-catalog.md`](../audits/smap-l3-layer-catalog.md).
> Where a statement is a recommendation rather than a measurement it is
> marked as such.

## Outcome

Two zarr v3 stores produced by `convert`, replacing the current SMAP
output.

**1. QA store** — DCA `soil_moisture` and `surface_flag`, **AM + PM**,
2017-01-01 … 2021-12-31, sparse over the 1 608 531 frozen M09 land
pixels, 1 760 timesteps, at **source precision** (float32 / uint16,
not the float64 the existing stores use). **~3.44 GB.**

`surface_flag` is stored **raw and unfiltered**. The reject policy is
chosen at validation / analysis time, where the research question is
known — not baked into the conversion.

**2. Static store** — the 19 time-invariant layers as `(N,)` vectors
with a per-pass validity mask. **~0.13 GB.** AM and PM value vectors
are stored once because their values agree bit-exactly (`max |diff| = 0`
across all 485 976 shared pixels); the masks are kept separate because
they overlap only **40.3 %** — AM is the daylight pass, PM the night
pass, and they have different footprints.

**Metadata.** The 152 ISO-19139 attributes are carried, split by
lifetime: constant ones (product spec, algorithm and software
versions, series description) as store attributes; per-granule ones
(`UUID`, `creationDate`, `fileName`, `stepDateTime`, `Extent` bounds)
as a per-timestep table keyed to the time axis.

## User

The author running soil-moisture cross-validation, and a colleague
handed the stores years later with no access to `F:` or to this
repository. Not a public service.

## Why now

[`ADR-0045`](../decisions/0045-convert-reads-archive-by-schema-not-code.md)
makes the values-faithful archive the eventual replacement for the raw
source files. Once `F:` is reclaimed, the QA stores are the only
surviving copy — so what goes into them is a **one-way decision** made
today, against a 1.2 TB archive that is about to be compressed and
possibly deleted.

This is deliberately **not** a second copy of the satellite product. It
is the smallest store from which this research can still be run.

## Success

- Both stores are **bit-reproducible** from the raw granules, with a
  manifest recording every granule consumed.
- The existing 19-metric validation runs against them **unchanged**.
- Total **under 4 GB** — smaller than today's 4.58 GB store, which
  holds `sm` and `qual` as float64 where the source ships float32 and
  uint16 (2× and 4× waste).
- The stored `surface_flag` is **sufficient** for a validation-time
  quality policy to be expressed without returning to the raw data.
- The 33-day 2019 gap and the seven degraded granules are visible in
  the store, not smoothed over.

## Constraints

- **Land pixels only.** The store is sparse over the frozen M09 land
  set. That asset is verified sound: 100 % of a granule's retrievals
  fall inside it, and lat/lon agree **bit-exactly** (max |Δ| = 0).
- **Source precision, not float64.** Widening the dtype is a silent
  lie about the measurement. Refined during spec authoring: data arrays
  are **`float32` uniformly** rather than "whatever the source ships",
  because every satellite read already returns `float32` and a uniform
  dtype gives consumers one case instead of three. This narrows only
  where a source is `float64` — in practice ISMN and the synthetic
  fixture, both re-derivable. **SMAP, NSMC and FY-3 are all `float32`
  already, so for the data this store exists to serve, nothing is
  lost.** Coordinate and id arrays stay `float64` / `int64`, because
  `align` compares them bit-identically.
- **Values-faithful.** The `-9999.0` / `65534` sentinels are the
  product's, and the absence of a value is information.
- **The filter is not a conversion concern.** `convert` stores flags;
  validation and analysis decide what to reject.

### Why these layers were excluded

Three measurements drove the exclusions.

**`retrieval_qual_flag` — its documented semantics are contradicted by
its own data.** The four documented bits behave as follows over the land
set, split by whether a soil-moisture value exists:

| bit | documented meaning | set where a value **exists** | set where it **does not** |
|---|---|---:|---:|
| 0 | `Retrieval_recommended` | 48.5 % | 100 % |
| 1 | `Retrieval_attempted` | **0.0 %** | 99.3 % |
| 2 | `Retrieval_success` | **9.5 %** | 100 % |
| 3 | `FT_retrieval_success` | 38.3 % | 1.1 % |

`Retrieval_success` is set on essentially every pixel that has **no**
soil moisture. A gate built on these bits would run backwards. The
correct mapping cannot be recovered from the archive — it needs the
R19240 ATBD — so the layer is excluded rather than guessed at. **This
also means the current convert, which reads this layer as its `qual`
extra and filters on bit 0, is filtering on a bit that is set over ~93 %
of the whole globe including ocean.** That filter is not a data gate,
and fixing it is a consequence of this decision, not an optional extra.

**All 8 `tb_*` and acquisition-time layers — the retrieval's physics
input.** The brightness temperatures and the soil/terrain parameters
are the inputs to DCA and SCA. They are dropped because they are
useless *to this research*, and the cost of that is named below.

Within that, `tb_time_utc` alone was **20.6 % of the full store** — a
`|S24` fixed-width ASCII rendering (`2017-07-01T21:39:43.470Z`) of the
same instant already held as a float in `tb_time_seconds`, at
millisecond precision that float64 preserves exactly. It was
redundant, not merely large.

**SCA-H / SCA-V retrievals.** `soil_moisture_scah` and
`soil_moisture_scav` are *different answers to the same question*, not
supplements to the DCA answer. Excluded as out of research scope.

### What this forecloses — accepted

This is a deliberate loss. Once the raw archive is deleted:

- **The retrieval cannot be re-run.** DCA, SCA-H and SCA-V are
  published algorithms, but their inputs are gone.
- **`retrieval_qual_flag`'s true semantics stay unresolved** unless the
  ATBD is consulted first.
- **The polar half-orbits stay unused.** They are *additional*
  observations of the same land cells, not duplicates — 98.7 % of
  sampled valid polar pixels find a global-group retrieval at the same
  location (median 4.4 km), yet the values **disagree 82 % of the
  time**. So a real quantity of independent data is being left behind.

Accepted on the grounds that these layers are useless to this research.
Recorded here so the cost is not rediscovered as a surprise.

**Note on NSMC and FY-3.** Both are now served from the zarr v3 archive
rather than raw files
([`ADR-0045`](../decisions/0045-convert-reads-archive-by-schema-not-code.md)),
so the archive — not `F:` — is their source of truth. That does not change
this store's scope, but it does make those two products the reference
implementation any SMAP change should be checked against: their dtype,
decode and sentinel contracts are already settled and tested by
ADR-0045's parity suite, and SMAP now has to live up to them.

## Out of scope

- **The polar half-orbit groups.** A different 2000 × 2000 grid with
  its own index space (indices to 1993/1986, against M09's declared
  0–1623 / 0–3855). It is not a second geography and not a duplicate —
  it is additional observations, and deciding to use them is a separate
  piece of work.
- **The values-faithful archive** ([`SPEC-archive.md`](../../specs/SPEC-archive.md)).
  That module archives the *input*; this intent is about the *output*.
  The two are opposite sides of the pipeline and must not be confused.
  SMAP remains deferred there, on the separate grounds that it would
  need its own layout and an `h5py` dependency.
- **Any regrid, temporal composite, or quality filtering** inside
  `convert`.
- **Changing the metric kernel, `align`, or the 19 metrics.** The
  stores exist to feed them, unchanged.

## Handoff

1. **`spec-driven-development`** → a `SPEC-convert.md` revision
   covering: the two-store layout, the static `(N,)` array kind, the
   deferred-filter contract, the constant-vs-per-timestep metadata
   split, and the uniform-`float32` data rule. **Written: rev U, with
   Resolved Decisions #13–#18.** Its `rust-core` half is governed by
   [`ADR-0046`](../decisions/0046-convert-source-precision-and-rust-core-f32.md)
   (accepted 2026-09-26) and specified in
   [`SPEC-rust-core.md`](../../specs/SPEC-rust-core.md) rev per
   ADR-0046 — Resolved Decision #12 and § Data-array dtype acceptance.
   **Both spec gates are closed; only implementation remains.**
2. **`planning-and-task-breakdown`** → ordered tasks from that spec,
   including the two new convert tests that make ADR-0046 a
   measurement rather than a claim
   (`test_dtype_fidelity.py`, `test_sentinel_before_cast.py`) and the
   preset fix that drops the `retrieval_qual_flag` request and corrects
   the stale `n_rows`.
3. Update [`docs/audits/smap-l3-layer-catalog.md`](../audits/smap-l3-layer-catalog.md)
   § 9, which currently records the drop set as still open, and
   § 8, whose hazard 3 describes the `FIL_BITMASK bits=1` behaviour
   this decision supersedes.

The layer catalogue is the document the spec will cite, so it should
not contradict this one.
