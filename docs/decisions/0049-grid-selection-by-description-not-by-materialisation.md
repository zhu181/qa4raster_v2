---
status: ACCEPTED
date: 2026-10-06
source-of-truth: specs/SPEC-convert.md § The `archive` reader (rev T) and § Grid selection (rev V)
---

# ADR-0049: grid selection by description, not by materialisation

## Context

`F:/DATA/archive` holds 48 published slices — nsmc 2002-2024, fy3b
2010-2019 A, fy3c 2013-2020 D, fy3d 2018-2024 A — covering every NSMC and
FY-3 year the validation campaign uses. None of it is usable as a `convert`
input, for two independent reasons filed together as **Task 137**.

**1. `ArchiveReader.grid` returns mismatched sequences.**
`_build_grid_info` builds `gpis` over the full row-major cross product
(6 480 000 for a real slice) but `lons` and `lats` over one axis each
(3 600 / 1 800). `select_gpis` zips the three with `strict=True`:

```
ValueError: zip() argument 3 is shorter than arguments 1-2
```

`geo_raster_file` and `ismn_stm` both honour the implicit contract — three
equal-length, index-aligned sequences — so the archive reader was the sole
violator of a contract that already existed. The fix that conforms is
one line: tile `lons` and repeat `lats` out to 6 480 000.

**2. The archive reader has no regrid path.** `SPEC-convert.md` rev T says
the regrid happens in `convert` "exactly as [it does] for `envi_bsq` and
`geotiff_strip`". That is wrong about `envi_bsq`: `regrid_target_grid` is a
`geo_raster_file` reader option and no other reader has it. The sentence
described intent. Without a regrid the archive slice's dense 0.1° global
cube cannot become the `(T, 1608531)` sparse M09 land store that every
other reader produces.

**Why it was invisible.** The parity test reads `reader.coordinates(gpis)`,
which was correct from the first commit. The only test that exercised the
archive reader therefore never touched the broken surface. This is the
shape of failure AGENTS.md's TDD rule exists to prevent, and it took a
*different* user goal — plotting a paper — to surface, because the QA
pipeline was already built and nobody needed to convert an archive slice.

## Decision

**Grid selection is by grid description, not by materialisation.**

A reader must offer `select(bbox) -> (gpis, lons, lats)`, computing index
ranges arithmetically from its grid description (`lat0`, `lon0`, `dlat`,
`dlon`, `nlat`, `nlon`) and then taking coordinates through the existing
`coordinates(gpis)`. Conversion must not depend on `grid`.

`grid` keeps its meaning — "every grid point" — but becomes something
conversion never calls. `select_gpis` becomes a thin adapter over
`select`, with the bbox arithmetic in one place. Readers whose grid *is*
their point list (ISMN: a station per `stable_gpi`) keep working through an
enumeration fallback, which is correct and cheap for them.

The archive reader additionally regridds via the existing
`grids.regrid.bilinear_regrid` against the same sparse destination
`geo_raster_file` uses. Not a second implementation.

**Rejected: expand `lons`/`lats` to 6 480 000.** It conforms and it is the
obvious reading of the existing docstring. It is also the thing
`coordinates()` exists to prevent — the docstring already warns that the
natural way to use `grid` per-gpi costs "14 425 x 0.2 s, which is most of
an hour", and `select_gpis` would then walk 6 480 000 Python triples per
convert to keep the ~1.6 M the bbox actually selects. Trading an hour of
wall-clock per slice to avoid a two-line refactor is the wrong trade for a
pipeline whose purpose is re-running 48 slices.

**Rejected: fix only what blocks the current year.** The defect is in a
shared selection contract. A narrower fix would leave `select_gpis` with
two code paths and leave the next reader to choose wrong.

## Consequences

- **Positive:** the archive path becomes usable, which unblocks the NSMC
  paper figures ([`docs/intent/nsmc-paper-figures.md`](../../docs/intent/nsmc-paper-figures.md))
  — all five figure families, not only panel 2, because the provenance check
  showed the five existing `_qa` stores were built from the previous raw
  tree at `F:/DATA/数据集` rather than the archive.
- **Positive:** `coordinates()` stops being incidental and becomes the
  single coordinate path, so the surface conversion uses is the surface
  the tests exercise.
- **Positive:** selection cost becomes proportional to the **selected**
  region rather than the globe, which matters for the 48-slice re-run.
- **Negative:** `select` is a new reader-surface method. Ask-first under
  AGENTS.md; the user reviewed the recommendation on 2026-10-06 and
  accepted this route. It is additive, and every existing reader keeps its
  behaviour through the fallback.
- **Negative:** the parity obligation is now stricter — the archive must
  reach the same `(T, 1608531)` destination, so bit-identity against the raw
  reader becomes a real end-to-end check rather than a property of the
  subset call the old test made.
- **Negative:** a reader with an irregular or non-rectangular grid cannot
  use this contract. None exists today; the fallback keeps it honest rather
  than forcing a wrong implementation.

## Cross-references

- `specs/SPEC-convert.md` § Grid selection (rev V) — the contract
- `specs/SPEC-convert.md` § The `archive` reader (rev T) — what it claims,
  and the sentence rev V corrects
- `specs/SPEC-archive.md` — the provider of the slice this reader consumes
- `tasks/todo.md` — Task 137 (this ADR discharges its open decision), Task 135
- `tools/convert/src/next_qa4raster_convert/readers/archive_reader.py` —
  `_build_grid_info`, `coordinates`
- `tools/convert/src/next_qa4raster_convert/converter.py` — `select_gpis`
- `docs/intent/nsmc-paper-figures.md` — what this unblocks