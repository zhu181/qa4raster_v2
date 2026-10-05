---
status: ACCEPTED
date: 2026-10-05
accepted-by: user (standing scope decision, confirmed in session; recorded per `AGENTS.md` § Ask first "Adding a new dependency" / `docs/decisions/README.md` § ADR template)
source-of-truth: specs/SPEC-archive.md § Products (NSMC, FY-3); docs/intent/smap-qa-stores.md
---

# ADR-0047: SMAP is out of scope for `tools/archive`, permanently

## Context

`tools/convert` can read SMAP. `tools/archive` cannot, and this ADR
says that will not change.

The distinction matters because the two tools do genuinely different
jobs. `convert` turns **one product's raw files** into a sparse zarr on
the shared M09 land-pixel grid — the grid everything downstream
validates against. `archive` builds a **values-faithful raw archive**:
dense, on each product's own native grid, no regridding, so that the
conversion can be redone later if the grid or the dtype contract
changes (ADR-0045, `SPEC-archive.md` rev T).

`convert` handles SMAP because a *regrid* path exists and is tested
against 1 793 real granules. `archive` has only the `envi_bsq` and
`tiff_strip` decoders, only the `nsmc` / `fy3` product modules, and
exactly one grid kind, `regular_latlon` — which `config.py` hard-rejects
for anything else. Adding SMAP is not a config change. It requires:

1. an `hdf5_ease` decoder for SMAP's HDF5/EASE-grid container,
2. a `smap.py` product module (pass split, fill sentinels, the
   `surface_flag` bitfield),
3. a **second grid kind** in the archive schema, since EASE-grid is not
   `regular_latlon`.

`SPEC-archive.md` § 639 gates "adding a product beyond NSMC and FY-3
(**in particular SMAP**)" as **Ask first**. The question was put and
answered: no.

### The cost of the obvious alternative

The alternative — build the SMAP archive path — is not small. It is a
new decoder, a new product module, and a schema extension, against a
1 114 GiB corpus, with the 25 MB/day memory profile the archiver's
writer already handles. It would buy reproducibility for a store that
**has already been verified against its raw source by other means**:
bit-identity was checked day-by-day against the raw HDF5, and a rebuild
was shown byte-identical (25 151 chunks, 0 differing).

So the reproducibility argument is already discharged by other means,
and the remaining value is keeping 1 114 GiB of raw alive. That is a
storage question, not an architecture one.

## Decision

**SMAP will never be added to `tools/archive`.** The SMAP QA stores are
converted from the raw granules on `F:\DATA\smap` by `convert` and are
**not** a candidate for archive-backed regeneration. This is a standing
scope decision, not a deferral, and revisiting it needs a new ADR that
supersedes this one.

## Alternatives considered

### Build the `hdf5_ease` decoder and the EASE grid kind
- Pros: SMAP stores would be regenerable from an archive; the 1 114 GiB
  could eventually be retired.
- Cons: three new components against a corpus with no existing test
  fixtures; the reproducibility benefit is already covered by the
  bit-identity and byte-reproducibility checks.
- Rejected: owner decision, 2026-10-05 — SMAP is out of archive scope.

### Keep the question open as a Checkpoint I blocker
- Pros: leaves the option alive.
- Cons: "later" is how the NSMC/FY-3 raw source ended up retired with
  its successor already written. A deferral with no owner and no date is
  indistinguishable from a no.
- Rejected: an explicit permanent answer records the reasoning, where a
  deferral records nothing.

### Archive SMAP but drop the raw granules immediately
- Pros: no net storage growth.
- Cons: the archive is a *reimplementation*; making it the sole copy of
  a 1 114 GiB corpus inverts the point of the values-faithful design
  (ADR-0045). This is precisely the failure mode NSMC/FY-3 hit.
- Rejected: it would trade a verified raw source for an unverified
  derived one.

## Consequences

- Positive: the archiver's product surface stays at two products and
  one grid kind, with no half-built EASE path. SMAP's stores are
  already verified against their source two independent ways, so the
  reproducibility gap is narrower than it looks.
- Negative: **the 8.03 GiB of SMAP stores are a terminal derived
  artefact.** The 1 114 GiB on `F:\DATA\smap` is their only source, and
  there is no regeneration path once it is removed. This is the single
  largest data risk in the project.
- Negative: any future `F:` retirement plan must treat SMAP as
  **irreversible** and NSMC/FY-3 as already irreversible for a
  *different* reason. The two cases are **not symmetric** and must not
  be batched together: NSMC/FY-3 lost its raw *with* an archive as
  successor; SMAP retains its raw with *no* successor by design.
- Positive: because the decision is recorded, a later agent finding SMAP
  absent from `archive` reads a decision rather than an oversight.

## Cross-references
- `specs/SPEC-archive.md` § 639 (adding a product beyond NSMC and FY-3
  is Ask first) and § Products
- `docs/intent/smap-qa-stores.md` — the SMAP store's own scope
- `specs/SPEC-convert.md` rev U — the rev-U convert contract SMAP
  stores are written to
- `tasks/todo.md` — Task 131 (SMAP store build), and
  `tasks/review-open-work.md` Finding 1
- `presets/logs/smap_stores.md` — the build/verification record,
  including the bit-identity and byte-reproducibility evidence
- Code that will surface this: `tools/convert/src/next_qa4raster_convert/readers/`
  has the SMAP reader; `tools/convert/src/next_qa4raster_convert/products/`
  (archive) has no `smap.py`, and `config.py` rejects any grid kind but
  `regular_latlon`
