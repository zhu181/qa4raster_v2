---
status: ACCEPTED
date: 2026-10-02
accepted-by: user (Ask-first sign-off, per `specs/SPEC-convert.md` § Ask first and AGENTS.md § Ask first)
source-of-truth: specs/SPEC-convert.md § The `archive` reader (rev T); specs/SPEC-archive.md
---

# ADR-0045: `convert` reads the archive by schema, not by code

## Context

The raw NSMC and FY-3 source data lives on `F:` (NSMC 2002–2024; FY-3B
2010–2019, FY-3C 2013–2020, FY-3D 2018–2024). It is being moved to a
values-faithful zarr v3 archive (`docs/intent/next-qa4raster-archive.md`,
`specs/SPEC-archive.md`) so the raw record survives on cheaper storage
and `F:` can be deleted.

> **Corrected after measurement (2026-10-02).** This section originally
> estimated "~430 GB", "NSMC 216 GB", "FY-3 ~214 GB". The measured
> inventory is **388.59 GB total across 16 094 files** — NSMC
> **196.11 GB** in 8 124 `.img` files, FY-3 the remaining
> **192.48 GB**. The conclusion is unchanged and the decision was taken
> on the estimate, but the numbers here should not be quoted onward.

Two decisions from the intent are load-bearing here:

1. **The archive is not reversible.** There is no expand/restore path.
   Accepted deliberately, on the grounds that per-strip arrays are more
   useful than re-materialised `.img` / `.tif` files, and that a
   byte-level restore would have to be a second, separate tool.
2. **`convert` from raw files remains fully supported.** The archive is
   an alternative source, not a replacement.

Together those two create the problem this ADR settles. Once `F:` is
deleted, `convert` has no input *unless* it can read the archive. And
because the archive is not reversible, the reader is the only way to
rebuild a QA store — every regrid / composite / mask decision made from
now on is made once, against archived bytes, permanently.

The obvious implementation is for `convert`'s new reader to import the
archiver's decoders, so there is one copy of the ENVI and TIFF parsing
code. That is the cheap answer and this ADR rejects it.

The constraint it collides with is `AGENTS.md` § Never: *"Import from
one module across its dependency boundary."* The two modules are
peers, and `convert` is a separate tool that is released independently
of the library. A code import would make the QA path's correctness
depend on a data-archival package's internal helpers — including their
defaults, such as `geo_raster_file.py:288`'s `fill_value: -9999.0`,
which is *wrong* for any source declaring a different sentinel.

## Decision

> **Accepted by the user on 2026-10-02.** This ADR discharges the
> Ask-first item in `specs/SPEC-convert.md` § Ask first ("Adding a new
> format reader") and the new-reader gate in `AGENTS.md` § Ask first.
> Task breakdown may proceed; implementation of the `archive` reader
> (Phase 10 Task 114) is unblocked.

`convert` gains a reader that reads the **published archive schema** and
nothing else. It does not import `next_qa4raster_archive`. The
dependency from `archive-reader` to `archive` is **by format, one-way,
carrying no code**, exactly as the arrow is drawn in the `specs/SPEC.md`
v4 capability map. The archiver, in turn, vendors its own minimal
decoders and shares none with `convert`.

The reader passes the archive's arrays and its declared `fill_value` into
`convert`'s **existing** normalization path unchanged. The sentinel→NaN
mapping, the bilinear regrid, and the FY-3 temporal compositing all
remain `convert`'s work, configured in the convert config, reproducible
from it. The archive stores; `convert` decides.

## Alternatives considered

### `convert` imports the archiver's decoders (shared code)
- Pros: one copy of the ENVI / TIFF parsing; a decode bug is fixed once.
- Cons: inverts the dependency arrow between two independently-released
  tools; couples the QA path's correctness to an archival package's
  helpers and their defaults; a converter refactor can break the
  archive, which is supposed to outlive the library.
- Rejected: it violates a `Never` rule in `AGENTS.md`, and the
  independence is worth more than the deduplication.

### The archive expands back to raw files, and `convert` is untouched
- Pros: zero change to `convert`; the archive is a pure transport
  format; readers stay as they are.
- Cons: to convert a slice you must first write the raw files back to
  disk and re-read them — 430 GB of round-trip I/O to produce a result
  the archive could have given directly. It also makes `F:` deletable
  only in a weaker sense: the guarantee becomes "we can reconstruct the
  originals", not "we can still run the science".
- Rejected: the intent explicitly dropped expand/restore. This ADR
  records why that decision does not also foreclose the reader.

### The archiver links `convert` as a library (dependency the other way)
- Pros: the archiver reuses `convert`'s tested readers directly.
- Cons: makes a one-off archival tool depend on the QA toolchain
  (`scipy`, `h5py`, the frozen M09 land grid asset), most of which it
  does not need; a converter refactor breaks archival.
- Rejected: heaviest coupling for the least benefit — the archiver needs
  the *reading*, not the *regridding*.

### The archiver depends on the reader; `convert` learns a new "raw" mode
- Pros: single implementation of the QA normalization.
- Cons: requires `convert` to accept a non-file source without
  restructuring its reader interface; `envi_bsq` already does this job.
- Rejected: the reader interface already abstracts the source, so a new
  reader is the smaller, more honest change.

## Consequences

- Positive: the two tools are independently releasable and
  independently breakable. A `convert` refactor cannot corrupt an
  archive, and an archive bug cannot silently alter a QA result.
- Positive: `convert` from raw files is untouched. Existing campaign
  presets keep working unchanged.
- Positive: the sentinel contract has exactly one owner. `SPEC-archive.md`
  says the sentinel is preserved; `SPEC-convert.md` rev T says `convert`
  maps it to NaN. Neither can drift into the other's territory.
- Positive: FY-3 needs no special-cased layout. Task 109 measured its
  IFDs and found it is a regular global 0.1° grid (3600 × 1800) — the
  same grid as NSMC — stored as 1 800 one-row TIFF strips of exactly
  14 400 bytes each. So the archive has **one** array shape for both
  products, and the reader has one code path.
- **Negative: the ENVI and TIFF decode logic exists twice.** ~165 lines
  by measurement (Task 109, 2026-10-02), not by estimate. This is the
  cost of independence and it is accepted deliberately.
- **Negative: the vendored decoder must be rewritten, not copied.**
  `geo_raster_file.py:402` and `:622` promote everything to `float32`,
  which is correct for `convert` and violates the archive's fidelity
  contract. Two latent endianness bugs (`:558-571` hardcodes a
  little-endian dtype regardless of the file's byte order; the ENVI
  `byte order` key is parsed at `:347-349` and never used) must be
  fixed in the vendored copy, because the archive is the last copy of
  this data.
- **Negative: a schema change is a coordination event.** Bumping
  `archive_format_version` requires the reader to be updated in step.
  This is why the version is an explicit integer checked on open, and
  why an unsupported version raises rather than degrading.
- **Negative: parity is a test burden, not a type system.** Nothing
  enforces that `archive-reader` and `envi_bsq` agree; only
  `tools/convert/tests/test_archive_reader_parity.py` does. That test is
  therefore mandatory, and it is the only thing that makes
  "values-faithful" a measurement rather than a claim.

## Measured outcome (2026-10-02, after implementation)

Recorded so this ADR states what was *measured*, not only what was
predicted. **The decision stands; nothing here revises it.**

- **The vendoring cost estimate held.** ~165 lines of decode logic, by
  measurement (Task 109) and independently by the implemented files.
- **The two latent defects named in Consequences were real, and both are
  fixed in the vendored copies.** `geo_raster_file.py:402` / `:622`
  promote to `float32`; the archiver's decoders preserve `float32`,
  `float64`, `int16` and `uint16` as written, pinned by
  `tools/archive/tests/fidelity.py::test_envi_does_not_promote_dtype`
  and its GeoTIFF twin. The endianness bugs are likewise covered.
- **The "one code path for both products" consequence is confirmed by
  measurement, not by assumption.** FY-3 is a regular global 0.1° grid
  (3 600 × 1 800) stored as 1 800 one-row TIFF strips of exactly
  14 400 bytes — the same array shape as NSMC. The reader has no
  per-product branch.
- **Parity holds, and it is a measurement.**
  `tools/convert/tests/test_archive_reader_parity.py` — 8 tests — proves
  the archive and raw paths agree cell-for-cell, NaN mask-for-NaN mask,
  time-axis-for-time-axis, on identical ENVI sources. Its **negative
  control** builds a slice declaring `fill_value: 0.0` where the real
  sentinel is NaN and requires the comparison to fail; without it,
  "parity holds" would be indistinguishable from "parity is unproven".
  Real-data spot check on `nsmc_2017.zarr` (9 pixels, all four
  quadrants, 3 March days): bit-identical to the raw ENVI path.
- **The compression is real.** NSMC 2017: 8.811 GB → 1.494 GB
  (**0.1696×**). FY3C 2017 pass D: 8.815 GB → 1.023 GB (**0.1161×**).
  Projected campaign: **~55–70 GB of 388.59 GB**.
- **The sentinel contract had exactly one owner in practice, as
  intended.** The NaN sentinel was the one place a reader could have
  silently destroyed the data — `np.where(arr == nan, np.nan, arr)`
  rewrites every real observation. It is called out and pinned by
  `tools/convert/tests/test_archive_reader.py::test_a_nan_sentinel_is_not_compared_for_equality`.

**One correction to a Consequence, in the ADR's disfavour.** This ADR
says "FY-3 needs no special-cased layout" — true for the *reader*, but
the *archiver* did need a separate product module (`products/fy3.py`)
for the GeoTIFF decode and the pass/platform checks. The claim holds
where it was written and fails one layer out; noted so nobody reads it
as "the two products are identical everywhere".

## Cross-references

- `specs/SPEC-archive.md` — owns the schema, the manifest, the fidelity
  contract, and the vendoring policy.
- `specs/SPEC-convert.md` rev T § The `archive` reader — the consumer
  contract, and the Ask-first entry.
- `specs/SPEC.md` v4 — the capability map rows and the schema-only arrow.
- `docs/intent/next-qa4raster-archive.md` — the intent, including the
  "not reversible" decision this ADR works around.
- `AGENTS.md` § Never — "Import from one module across its dependency
  boundary."
- `tools/convert/src/next_qa4raster_convert/readers/registry.py` — where
  the reader is wired in.
- `tools/convert/tests/test_archive_reader_parity.py` — the mandatory
  parity test.
