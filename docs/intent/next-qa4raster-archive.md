# next_qa4raster-archive — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2026-10-02.
> This document records **why** we're building this, not **how** —
> implementation details belong in the spec and architecture docs.
>
> Sibling of `docs/intent/next-qa4raster.md`, which covers the QA library
> itself. That intent is unchanged. This one covers a data-preservation
> tool that sits **upstream** of `convert`.

## Outcome

A standalone zarr v3 archive of the **raw** NSMC and FY-3 source data,
built by a new `tools/archive/` package. It is compressed and
**values-faithful** — the source grids, dtypes, values and day-lists are
preserved without resampling — and it carries a **versioned, documented
schema** plus a **per-file manifest** with checksums.

Both products are stored as daily **0.1° global grids** — 3600 × 1800,
`(U, 1800, 3600)` float32 — one shared layout. *(Revised 2026-10-02:
this was originally specified as "NSMC 0.25° grids + FY-3 native swath
strips, one array per strip/pass with its own geotransform". Task 109
measured the real files and both halves were wrong — the NSMC grid is
0.1°, not 0.25°, and FY-3 is already a regular gridded product, not a
swath. See `specs/SPEC-archive.md` § Measured source geometry.)*

## User

Whoever returns to the data — the author, or a colleague handed the
store — years from now, without this repository and without any memory
of the decisions made today.

## Why now

~430 GB of raw input data sits on `F:` (NSMC 2002–2024, 216 GB;
FY-3B 2010–2019, FY-3C 2013–2020, FY-3D 2018–2024, ~214 GB). It must
move to cheaper, faster storage while staying **re-processable**.

The existing QA zarr stores are not re-processable. `convert` bakes in
the bilinear regrid target, the FY-3 composite window, and the SMAP land
mask before writing. Those decisions cannot be revisited from a QA store
alone, so a second, lossless copy of the raw grids is the only way to
re-derive the science under different choices.

## Success

- Any QA store regenerates from the archive to **identical numbers**.
- Every source file is accounted for in the manifest, with checksums.
- "No data" remains distinguishable from a real zero.
- `F:` becomes deletable. The archive is the source of truth.

## Constraint

- **Values-faithful, not byte-identical.** Original dtype is preserved.
  The archive repacks; it does not re-encode into a different container
  format.
- The source's **sentinel is kept as zarr v3's native `fill_value`** and
  is never normalised to `NaN` at write time. zarr v3 yields both
  behaviours from one declaration: faithful reads that see the sentinel,
  and NaN-yielding reads for anyone who asks, because the store *knows*
  the sentinel. Normalising at write time would irreversibly destroy the
  distinction between "no observation" and a real reading — invisibly,
  because the array still looks plausible.
- **Quality / retrieval flags are stored raw and unscaled.** The bits are
  the information.
- **Native grids.** No regrid, no compositing, no sparsification.
- **Sliced per year**, to bound the damage from a single corrupt chunk.
- The Rust kernel and `align` **never** read the archive.
- **One-way dependency.** `convert` reads the archive *format*; the
  archiver never imports the reader; the two share no code.

## How next_qa4raster uses it

- A **new `convert` reader** over the archive format, registered in
  `readers/registry.py`. It applies `convert`'s **own** normalization
  (`fill → NaN`, regrid, composite), so the archive never makes a
  decision. The reader was an **Ask first** item per
  `specs/SPEC-convert.md` § Ask first; it is governed by ADR-0045,
  **accepted by the user on 2026-10-02**.
- A **provenance link** in `.q4r/source.json` naming the archive slice and
  manifest hash a QA store was built from.
- **Never** in the metric path.

## Out of scope

- The Rust kernel, `align`, and the metric path.
- Byte-identical re-packaging (e.g. `tar` / `7z` / `zstd` of the raw
  files). Considered and rejected — a byte-level archiver cannot be read
  by `convert`, and it cannot be laid out as typed arrays a reader can
  select from.
- The existing QA zarr stores.
- Any single multi-year store.
- SMAP and ISMN. Briefly considered; SMAP is 1,197 GB and ISMN is a point
  network with no grid, so neither fits the per-array schema without a
  second layout. Deferred, not rejected.
- **Expand / restore.** The archive is **not** reversible back to
  ENVI / GeoTIFF.

## Consequences of dropping expand/restore (accepted)

The archive becomes the **only** path back to the raw data. Therefore
the following are **mandatory**, not good practice:

- The per-file manifest with checksums.
- A **differential test**: a given slice converted through `envi_bsq` and
  through the archive reader must produce **bit-identical** stores. This
  is the correctness proof that the archive is faithful, and it is the
  only thing standing between a silent data loss and a discovered one.

The accepted cost: a colleague can read the archive but **cannot** obtain
the original `.img` / `.tif` files from it.

## Naming note

`presets/run_full_archive.ps1` already exists, and in this repo "archive"
means *the full raw sweep through `convert`* — the 216 GB / 24,797-file
table in `presets/README.md` is the raw source, i.e. the **input** to
that process. This project archives that same input, before `convert`
ever sees it. Same word, opposite side of the pipeline. The new tool is
named `archive` for the module id and `preserve` / `raw-archive` for the
CLI surface; `run_full_archive.ps1` is left alone.

## Storage location (decided 2026-10-02)

**`F:/DATA/archive/`**, with **one folder per satellite**:

```
F:/DATA/archive/
├── nsmc/                       ← F:/DATA/数据集/        (2002–2024)
│   ├── nsmc_2002.zarr … nsmc_2024.zarr
├── fy3b/                       ← F:/DATA/验证数据/卫星数据/FY3B/  (2010–2019)
│   ├── fy3b_2010_A.zarr … fy3b_2019_A.zarr
├── fy3c/                       ← …/FY3C/               (2013–2020)
│   └── fy3c_2013_D.zarr … fy3c_2020_D.zarr
└── fy3d/                       ← …/FY3D/               (2018–2024)
    └── fy3d_2018_A.zarr … fy3d_2024_A.zarr
```

Rationale:

- `F:` has **1 175 GB free** — the most of any attached volume (D: 892,
  C: 276). Measured 2026-10-02.
- Each satellite gets its **own folder**, so a slice never mixes
  platforms and a platform can be archived, verified or retired
  independently. This also keeps FY-3B / FY-3C / FY-3D — three distinct
  satellites with distinct year ranges and pass letters — from
  collapsing into one "fy3" bucket.
- The archive is a **sibling of `F:/DATA/zarr/`**, not inside it: the
  existing zarr dir holds QA stores (69.9 GB, 226 894 files) and mixing
  a different artifact class into it would make both harder to reason
  about.
- Slices are named `<product>_<year>[_<pass>].zarr`. The pass suffix is
  present only for FY-3, and only because the observed data has exactly
  one pass per platform per year.

**Source inventory, measured 2026-10-02 (not estimates).**

| Product | Source path | Years | Files | Size |
|---|---|---|---:|---:|
| NSMC | `F:/DATA/数据集/<year>/SmC_MERG_Day_<YYYYMMDD>_Global.img` | 2002–2024 | 8 124 | 196.11 GB |
| FY-3B | `F:/DATA/验证数据/卫星数据/FY3B/<year>/FY3B_MWRI_A_*.TIFF` | 2010–2019 | 3 200 | 77.28 GB |
| FY-3C | `…/FY3C/<year>/FY3C_MWRI_D_*.TIFF` | 2013–2020 | 2 272 | 54.87 GB |
| FY-3D | `…/FY3D/<year>/FY3D_MWRI_A_*.TIFF` | 2018–2024 | 2 498 | 60.33 GB |

**Total source: 16 094 files, 388.59 GB.** This is smaller than the
~430 GB figure carried in earlier docs, which counted whole `F:/DATA`
subtrees including files this archive does not read (`.jpg` previews,
ISMN, SMAP).

**NSMC year file counts are irregular and the archive must not "fix"
them.** 2002 has 196 files; 2003 has 358; 2004–2023 are 363–366; **2024
has 271** and is plainly a partial year. 2010 = 363 (the known Task 107
case). `U` per slice is the count of files actually present, never the
calendar day count. A partial year is a partial slice.

**Observed pass letters, measured:** FY3B → **A** throughout, FY3C →
**D** throughout, FY3D → **A** throughout. This contradicts the repo's
existing `presets/convert/fy3c_2017.json` assumption only in that the
pass is uniform rather than variable; the reader must still read it per
file rather than assume it, since the archive records what each file says.

## Slicing (decided 2026-10-02)

**Per calendar year**, confirmed. Slice = one (product, year, pass).


## Handoff

Downstream of this intent doc:

1. `spec-driven-development` → **two** specs, not one:
   - `specs/SPEC-archive.md` — the archiver, its schema, its manifest.
   - a revision to `specs/SPEC-convert.md` (rev T) — the new reader.
   Plus an ADR for the `convert` reader (Ask first) and an entry in the
   `specs/SPEC.md` capability map.
2. `planning-and-task-breakdown` → ordered task list, only after both
   specs are approved.
