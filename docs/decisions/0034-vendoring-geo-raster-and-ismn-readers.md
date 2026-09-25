---
status: ACCEPTED
date: 2026-09-22
source-of-truth: docs/intent/deprecate-neo_qa4raster.md
---

# ADR-0034: Vendoring `geo_raster_file` and adding an ISMN STM-direct reader close the SMAP / FY-3 / NSMC / ISMN gaps in `convert` v1

## Context

The intent doc
[`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
§ "Out of scope" item 1 and § "Success criteria" 5 currently call
SMAP, FY-3, NSMC, and ISMN **documented gaps** for `convert` v1.
The `convert` package is, per
[`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) § "Tech Stack"
and Resolved Decisions #0, limited to the vendored subset `synthetic`
+ `csv_stations`; everything else is a gap that the user is expected
to work around by installing the deprecated sibling
`D:/1_Sources/neo_qa4raster/` separately.

That gap list is not theoretical. Real datasets exist at `F:/DATA/`:

- **SMAP L3 SPL3SMP_E** — HDF5 files, EASE-Grid 2.0 9 km, ~700 MB/day
  × ~1,400 days.
- **FY-3B / FY-3C / FY-3D MWRI** — daily global GeoTIFF rasters
  (WGS-84, 3600×1800 float32, one strip per row) for ~2010–2024.
- **NSMC / ESA CCI** — ENVI binary (BSQ interleave, `.img` + `.hdr`
  sidecar).
- **ISMN** — 84 networks / 34,814 sensors / ~3,267 stations, data from
  1950 to 2025.

None of these can be ingested by `convert` today. The deprecated
sibling `D:/1_Sources/neo_qa4raster/` ships working reader code for
all three of the first four, plus a pyarrow-cached ISMN reader, that
prior audits would have closed the gap by vendoring. The
`examples/multi_comparison.json` references
(`nsmc_fy3d.zarr` / `nsmc_fy3e.zarr`) commit zarr outputs that are
only producible from sibling preset configs that this repo does not
own.

This ADR is the spec-level go-ahead for closing that gap by
vendoring the sibling's working reader code (where it exists) and by
writing a thin, dependency-light ISMN reader that does not require
the sibling's pyarrow cache path.

## Decision

Three changes land together:

1. **Vendor `geo_raster_file`** from the deprecated sibling at
   `D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/geo_raster.py`
   into
   `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py`.
   The vendored module covers three on-disk formats via separate
   branches inside one class:
   - `hdf5_smap` — SMAP L3 SPL3SMP_E HDF5 (EASE-Grid 2.0 9 km;
     primary dataset
     `Soil_Moisture_Retrieval_Data_AM/soil_moisture`).
   - `geotiff_strip` — FY-3B / FY-3C / FY-3D MWRI daily GeoTIFFs
     (WGS-84, 3600×1800 float32; one strip per row).
   - `envi_bsq` — NSMC / ESA CCI ENVI binary (BSQ interleave,
     `.img` + `.hdr` sidecar).
   Register the class in `READER_REGISTRY` as `"geo_raster_file"`
   (matching the sibling name so existing preset configs work
   unchanged).

2. **Vendor `ismn_header/parser.py` + `ismn_header/schema.py`** from
   the sibling (~150 LOC, no new dependency) and add a new
   `IsmnStmReader` (~400 LOC) under
   `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`.
   The reader walks `<root>/<Network>/<Station>/`, parses each
   `.stm` file with the vendored parser, and pivots the long format
   directly into the `(T, N)` `BaseReader` contract — **no parquet
   intermediate, no pyarrow dependency**. Register as `"ismn_stm"`
   in `READER_REGISTRY`.

3. **Add `h5py>=3.10`** to `tools/convert/pyproject.toml`
   `[project].dependencies` (gated on AGENTS.md "Ask first — adding
   a new dependency"; user confirmed for SMAP HDF5 reading). The
   `pyarrow` dep that the sibling's ISMN reader relies on is **not**
   added; the STM-direct path above avoids it.

Plus one plumbing change: `DatasetConfig` in
`tools/convert/src/next_qa4raster_convert/config.py:19-27` grows a
`reader_options: dict` field so per-reader configuration (SMAP grid
spec + HDF5 paths; FY-3 filename template + date regex; ISMN bbox
filter) can flow from the convert JSON into the vendored reader
constructors. The full `Dataset` dataclass already has
`reader_options` (`models.py:70`); only the convert-side plumbing
is missing.

## Alternatives considered

### Vendor `geo_raster_file` and write slim per-format readers

- Pros: smaller vendored surface; each reader is small and obvious;
  the convert package's reader list reads as a flat registry of
  peer modules instead of one vendored module covering three
  formats.
- Cons: duplicates work the sibling already pinned; future
  maintenance burden doubles (three readers to keep aligned, plus
  the vendored sibling if we ever re-vendor); the "column-slicing
  fast path" that the sibling uses across all three formats would
  have to be re-derived per reader instead of reused.
- Rejected: the sibling code is already there, already tested by
  the user, and the three formats genuinely share plumbing
  (~100 LOC of bbox + grid + flag handling). Vendoring keeps the
  one shared module; writing three readers throws that away.

### Vendor `geo_raster_file` but drop the NSMC branch

- Pros: smaller vendored surface; SMAP and FY-3 close the two
  most-asked-for gaps; NSMC is the least-used of the three
  formats in the user's real data.
- Cons: ~100 LOC of shared plumbing that gets used for free; NSMC
  is part of the documented gap list and not closing it leaves
  the intent doc § "Success criteria" 5 half-satisfied; makes the
  vendored module a less-faithful drop-in for the sibling's.
- Rejected: the user explicitly chose to keep NSMC in this
  vendoring. Closing three documented gaps in one vendoring pass
  is cheaper than closing two and scheduling a third.

### Use the sibling's pyarrow-based ISMN reader verbatim

- Pros: zero new code in this repo; the sibling's reader is
  tested against the user's real ISMN data already; ISMN closes
  for free in the same vendoring pass.
- Cons: AGENTS.md "Ask first" defers `pyarrow` (large dep, ~30–40
  MB wheel, transitive build-time cost); the sibling's reader
  caches intermediate parquet and would carry that cache-format
  expectation into this repo's design; ~1,300 LOC of vendored
  reader instead of ~400 LOC of new code we own outright + ~150
  LOC of vendored parser/schema.
- Rejected: the STM-direct path is leaner, owns its own walker
  logic, and avoids the pyarrow dependency entirely. The vendored
  parser.py + schema.py are pure Python and bring zero new deps.

### Punt on FY-3, vendor SMAP only

- Pros: smallest possible vendoring; SMAP alone closes the most
  cited single gap; defers FY-3-specific GeoTIFF I/O code that
  nobody has tested yet.
- Cons: FY-3 is the data the user has the most of (2010–2024,
  three satellites); the sibling has working code; vendoring is
  cheap once `geo_raster_file` is in the tree; the
  `examples/multi_comparison.json` references will not become
  producible.
- Rejected: the sibling's `geo_raster_file` already handles FY-3
  via the `geotiff_strip` branch. Skipping it to defer work is
  paying maintenance cost later to avoid zero cost now.

## Consequences

- **Positive:** SMAP, FY-3 (B / C / D), ISMN, and NSMC all become
  convertible in v1 — the four documented gaps in the intent doc §
  "Success criteria" 5 close.
- **Positive:** `examples/multi_comparison.json`'s
  `nsmc_fy3d.zarr` / `nsmc_fy3e.zarr` references (committed zarr,
  not user input) become producible from the sibling's preset
  configs unchanged, because the registered reader name
  (`geo_raster_file`) matches the sibling's.
- **Positive:** `h5py` is the only new runtime dependency; wheel
  size grows ~5 MB (versus ~30–40 MB if `pyarrow` were also added).
  The dependency surface stays small enough that the convert
  package remains a one-line `pip install -e tools/convert` setup.
- **Negative:** the vendored `geo_raster_file` carries the
  sibling's column-slicing fast path, parallel I/O, and LRU
  cache — ~1,000 LOC of new code in this repo. The vendoring
  provenance (which sibling commit, which license header) must
  land in `tools/convert/src/next_qa4raster_convert/readers/`'s
  top-level docstring and a `THIRD_PARTY` file. Maintenance owed.
- **Negative:** the ISMN STM-direct reader is ~400 LOC of new
  code (the sibling's parquet-cache path is off-limits). The
  vendored `parser.py` + `schema.py` are pure Python; we own the
  walker / pivoter logic and the bbox-filter behaviour.
- **Negative:** the intent doc § "Out of scope" item 1
  ("Reimplementing the full `neo_qa4raster` reader-plugin
  registry") is no longer fully accurate after this ADR — we
  are not reimplementing, we are vendoring, but the gap closure
  is real. A follow-up doc-refresh should rephrase the item to
  "the documented subset is now vendored; future reader additions
  are scoped per audit" so the intent doc reflects the post-0034
  state without contradicting it.

## Cross-references

- [`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
  § "Success criteria" 5 and § "Out of scope" item 1 — the
  upstream intent this ADR is the working-out of.
- [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) § "Tech
  Stack" and § "Resolved Decisions" #5 (added by this ADR) — the
  spec-level record of the new vendored reader list and the
  `DatasetConfig.reader_options` plumbing.
- `tools/convert/pyproject.toml` `[project].dependencies` (after
  this lands; gains `h5py>=3.10`).
- `tools/convert/src/next_qa4raster_convert/config.py:19-27` —
  the `DatasetConfig.reader_options` field plumbing.
- Deprecated sibling source:
  `D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/geo_raster.py`
  — vendored as
  `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py`.
- Deprecated sibling source:
  `D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/ismn_header/{parser,schema,convert,reader}.py`
  — `parser.py` + `schema.py` vendored; `convert.py` + `reader.py`
  NOT vendored; replaced by a new `IsmnStmReader` at
  `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`.