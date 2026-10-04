# SPEC-archive — Values-Faithful Raw Archive

> **Status:** approved (rev A). Module id `archive`, added to the
> `specs/SPEC.md` capability map in v4. Per
> [`docs/intent/next-qa4raster-archive.md`](../docs/intent/next-qa4raster-archive.md).
> The consumer-side reader is specified in
> [`SPEC-convert.md`](SPEC-convert.md) rev T § The `archive` reader; that
> section **depends on** the schema defined here and may not contradict it.
> That reader is governed by
> [`ADR-0045`](../docs/decisions/0045-convert-reads-archive-by-schema-not-code.md)
> (**accepted** 2026-10-02), which records why the dependency is by
> format and never by code import.
>
> **Naming.** "Archive" in this module means *the raw source data,
> preserved*. It is **not** `presets/run_full_archive.ps1`, which is the
> full raw sweep **through `convert`**. This module archives the **input**
> to that process. The CLI verb is `preserve` to keep the two apart in
> shell history and logs.

## Objective

Build a standalone, compressed, **values-faithful** zarr v3 archive of the
raw NSMC and FY-3 source data, so that the raw record survives on cheaper
storage **and remains re-processable** — that is, so a QA store can be
re-derived later under *different* regrid / composite / mask choices than
the ones baked in today.

**Who.** The author, or a colleague handed the store, years later, with no
access to this repository.

**Acceptance criteria.**

1. Every source file in a slice is recorded in the manifest with a
   checksum, and the manifest accounts for 100 % of the inputs the slice
   claims to cover.
2. A QA store built from an archive slice is **bit-identical** to the same
   QA store built from the raw files, for the same `convert` config.
3. The source "no data" sentinel is retrievable from the archive as a
   distinct value, never conflated with a real measurement.
4. The Rust kernel and `align` have no code path that reads the archive.

**Non-goal.** The archive is **not** reversible. There is no `expand` /
`restore` command, and none is planned. See § Consequences of no expand.

## The fidelity contract

This is the whole point of the module. Everything else is mechanism.

| Aspect | Rule |
|---|---|
| Grid | **Native.** Both products ship as a **regular global 0.1° geographic grid, 3600 × 1800** (measured — see § Measured source geometry). No regridding, no resampling, no snapping to the SMAP M09 grid. |
| Dtype | **Original.** Whatever the ENVI `data type` or TIFF sample format declares. Not promoted to `float64`. |
| Sentinel | The source's declared "no data" value is written as **zarr v3's native `fill_value`** and is **never** normalised to `NaN` at write time. |
| Quality flags | Stored **raw and unscaled**, in their own arrays. The bits are the information. |
| Time | The source's own day list, one entry per observation, in order. Gaps are preserved as gaps. |

### Why the sentinel is never written as `NaN`

zarr v3 yields both behaviours from a single declaration. A store whose
`fill_value` is `-9999` gives a reader that sees `-9999` by default, and
gives NaN to a reader that asks for NaN — because the store **knows** the
sentinel. That is the same property `convert` already relies on for
`chunk_hint.json`'s `version` and that `geo_raster_file.py:1076` relies
on when it declines to rescale flag arrays.

Normalising to `NaN` at write time would destroy the distinction between
"no observation" and a real reading **irrecoverably and invisibly**,
because the resulting array still looks scientifically plausible. No
checksum can catch that later. It is the single most expensive mistake
available in this module, which is why it is a rule and not a default.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Matches the rest of the Python surface. |
| zarr I/O | `zarr-python` v3 | One format across the project (ADR-0005). The `fill_value` semantics above are a zarr v3 feature. |
| Numeric | `numpy` | Only numpy is needed: ENVI BSQ is a flat `np.fromfile` (`geo_raster_file.py:400`) and the TIFF strip reader hand-parses IFD + strip offsets with `np.fromfile` / `np.frombuffer` (`geo_raster_file.py:595-664`). |
| New dependencies | **None** | Both source formats are readable with numpy alone. No `rasterio`, no `h5py`, no `pyarrow`. If a real file forces a new dependency, that is an **Ask first** item. |
| Packaging | Standalone package `next_qa4raster_archive`, at `tools/archive/`, installed `pip install -e tools/archive` | Mirrors `tools/convert/`. Released independently; not part of the runtime library. |
| Config | JSON, one product-slice per file | Same convention as `convert`, so the two configs read alike. |
| CLI | `argparse` | Same as `convert`. |

### Project structure

```
tools/archive/
├── pyproject.toml
├── README.md
├── src/
│   └── next_qa4raster_archive/
│       ├── __init__.py
│       ├── __main__.py            # python -m next_qa4raster_archive
│       ├── cli.py                 # `preserve`, `verify`
│       ├── config.py              # ArchiveConfig (pydantic, extra=forbid)
│       ├── writer.py              # zarr v3 + manifest, streaming, atomic publish
│       ├── manifest.py            # per-file inventory + checksums
│       ├── verify.py              # self-check and verify-against-raw
│       ├── config.py              # JSON config + validation (fill_value mandatory)
│       ├── errors.py              # ArchiveError
│       ├── decoders/
│       │   ├── __init__.py
│       │   ├── envi_bsq.py        # vendored, minimal — see below
│       │   └── tiff_strip.py      # vendored, minimal — see below
│       ├── products/
│       │   ├── __init__.py        # dated discovery, date->ns, for_product
│       │   ├── nsmc.py            # daily grid layout
│       │   └── fy3.py             # same (U, 1800, 3600) grid layout as nsmc.py
│       └── schema.py              # ARCHIVE_FORMAT_VERSION, layout constants
├── examples/
│   ├── nsmc_2017.json
│   └── fy3c_2017.json
└── tests/
    ├── smoke.py
    ├── fidelity.py                # sentinel / dtype / flag preservation
    ├── manifest.py                # config validation + accounting + checksums
    ├── roundtrip.py               # value-faithful re-read, end to end
    ├── fixtures.py                # ENVI + TIFF builders (byte-level)
    └── test_forbidden_imports.py  # ADR-0045 boundary, dependency floor
```

### Vendoring policy (assumption 2, **measured** in Task 109)

`archive` vendors a **minimal** copy of the ENVI and TIFF decoders. It
does **not** import from `next_qa4raster_convert`, and does not import
`neo_qa4raster` (`AGENTS.md` § Never).

The reason is independence, not duplication: an archive meant to outlive
the library must not be broken by a converter refactor, and must not
inherit `convert`'s opinionated defaults (e.g. `fill_value: -9999.0` is a
*default* in `geo_raster_file.py:288`, which is wrong for a source that
declares a different sentinel — and, per the measurements below, **both**
observed sources do).

**Measured 2026-10-02 (Task 109). The estimate was correct: vendoring is
cheap.** The self-contained decode surface in `geo_raster_file.py` is
~165 lines with **zero** dependencies on the QA path:

| Function | Lines | QA-path dependency |
|---|---:|---|
| `_parse_envi_header` | 30 | none (needs only `ReaderError`) |
| `_envi_dtype_to_numpy` | 10 | none (pure lookup) |
| `_read_envi_bsq` | 35 | none |
| `_parse_geotiff_ifd` | 60 | none |
| `_read_geotiff_strip` | 30 | none |
| **total vendored** | **~165** | — |

`_read_envi_bsq_columns` and `_read_geotiff_strip_columns` are **not**
vendored: they exist to let the regrid gather a column subset without
materialising a full raster, which is a QA-path concern. The archive
reads whole rasters, so it does not need them.

**ADR-0045 stands.** No revision required.

**The vendored decoder must be written, not copy-pasted.** Three
defects in the existing code are *correct for `convert`* (which wants
`float32` everywhere) and *wrong for the archive*:

1. `geo_raster_file.py:402` — `np.asarray(arr, dtype=np.float32)`
   promotes dtype **unconditionally**. Violates the fidelity contract.
2. `geo_raster_file.py:622` — `.astype(np.float32, copy=False)` does the
   same on the TIFF path.
3. `geo_raster_file.py:558-571` — the `np_dtype` map hardcodes a
   little-endian `<` prefix **regardless of the file's byte order**.
   Strip offsets honour `endian` (`:579`) but pixel data does not, so a
   big-endian TIFF would silently yield garbage. Latent, not active:
   the observed FY-3 files are `II*` (little-endian), confirmed by
   reading the first 4 bytes.
4. `geo_raster_file.py:347-349` parses `byte order` from the ENVI
   header, but `_read_envi_bsq` **never uses it**. Also latent — the
   observed NSMC headers declare `byte order = 0`.

Items 1 and 2 are the fidelity contract in code form. Items 3 and 4 are
latent endianness bugs that the vendored decoder should get right on the
first try, because the archive is the last copy of this data.

## Commands

```bash
# Install (editable)
pip install -e tools/archive

# Build one product-year slice (per calendar year, per satellite folder)
python -m next_qa4raster_archive preserve \
    --config tools/archive/examples/nsmc_2017.json \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr

# FY-3 slices carry the pass letter in the store name
python -m next_qa4raster_archive preserve \
    --config tools/archive/examples/fy3c_2017.json \
    --output F:/DATA/archive/fy3c/fy3c_2017_D.zarr

# Dry-run: parse config, enumerate inputs, report the plan, no writes
python -m next_qa4raster_archive preserve --config ... --dry-run

# Replace an existing slice (the old one is retired only after the new lands)
python -m next_qa4raster_archive preserve --config ... --output ... --overwrite

# Verify an existing slice against its own manifest (checksums + accounting)
python -m next_qa4raster_archive verify \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr

# Verify against the ORIGINAL files, i.e. prove the archive is still faithful
python -m next_qa4raster_archive verify \
    --output F:/DATA/archive/nsmc/nsmc_2017.zarr \
    --against-raw F:/DATA/数据集/2017
```

`verify --against-raw` is the one that matters. It is the only check that
detects a *silent* fidelity loss, because it compares the archive's
values against the sources rather than against the archive's own
bookkeeping. Add `--limit N` to spot-check a full-year slice instead of
re-reading all 365 days.

Two details in that comparison are load-bearing:

- **NaN matches NaN.** `np.equal` reports `NaN != NaN`, which would flag
  every no-data pixel in the archive as a mismatch — roughly 78% of an
  NSMC raster, on every single file. Without this, `--against-raw`
  would report a failure on a perfectly good archive.
- **The checksum is checked before the values.** A single flipped byte
  anywhere in a 25 MB file changes its sha256, so the cheap check runs
  first and the expensive cell-by-cell comparison only runs on files
  that are provably unchanged.

## Configuration

```json
{
  "product": "nsmc",
  "year": 2017,
  "source_path": "F:/DATA/数据集/2017",
  "grid": {
    "kind": "regular_latlon",
    "nlat": 1800,
    "nlon": 3600,
    "lat0": 90.0,
    "lon0": -180.0,
    "dlat": -0.1,
    "dlon": 0.1,
    "crs": "WGS-84"
  },
  "variables": [
    {
      "name": "soil_moisture",
      "dtype": "float32",
      "fill_value": "NaN",
      "source": {"format": "envi_bsq", "pattern": "SmC_MERG_Day_*_Global.img"}
    }
  ]
}
```

**The grid above is measured, not assumed** (2026-10-02, from
`F:/DATA/数据集/2017/SmC_MERG_Day_20170101_Global.hdr`):

```
samples = 3600        lines   = 1800       bands   = 1
data type = 4         byte order = 0       interleave = bsq
map info = {Geographic Lat/Lon, 1.0, 1.0, -180.0, 90.0, 0.1, 0.1,
            WGS-84, units=Degrees}
```

> **Correction to earlier repo documentation.** The `0.25°` NSMC grid
> asserted in `presets/README.md` and `docs/performance-envelope.md` is
> **not** what these files declare — the real NSMC archive is **0.1°**,
> 3600 × 1800. This does not invalidate the QA pipeline, which regrids
> to the SMAP 9 km M09 grid anyway, but it **does** matter here: the
> archive preserves the *native* grid, so its arrays are 16× the cell
> count the 0.25° figure implies. Anyone sizing the archive from the
> 0.25° assumption will under-size it. The `0.25°` claim appears to
> describe a different (ESA CCI) product that shares the reader.
>
> Consequence for sizing: NSMC source is 196.11 GB for 8 124 daily
> 3600 × 1800 float32 rasters, i.e. ~24.7 MB/file. The archive holds the
> same cells uncompressed-equivalent, so expect the compressed archive
> to land well under 196 GB but **not** at the 0.442× the sparse QA
> store achieves — the archive is dense, not sparsified.

- `fill_value` is **required and explicit** for every variable. There is
  no default. A config that omits it is a config error, because guessing
  the sentinel is exactly the failure this module exists to prevent.
  **Note:** the observed NSMC `.hdr` files declare **no** `data ignore
  value` key, so the sentinel for these files comes from the
  configuration, not the header. That is a real gap in the source and
  is why `fill_value` is mandatory rather than inherited.
- `scaled: false` is the only permitted value in v1; it is recorded
  explicitly so the reader never has to infer flag semantics.
- **Unknown keys are rejected at every level** — top level, `grid`,
  `variables[]`, and `variables[].source`. This is not pedantry: a
  config that misspells `fill_value` as `fillvalues` would otherwise
  produce a perfectly-formed archive whose sentinel was never checked,
  which is the single worst failure this module can have. Pinned by
  `manifest.py::misspelled_fill_value_is_rejected_not_defaulted`.
- **Validation is hand-rolled** (`json` + frozen dataclasses), matching
  `tools/convert/src/next_qa4raster_convert/config.py`. ADR-0025's
  `extra="forbid"` is a *behaviour*, not a library; implementing it with
  pydantic would add a third-party dependency to a package whose
  dependency floor is deliberately zarr + numpy. `convert` sets the
  precedent, so this costs nothing in novelty.
- `fill_value: 0` is legal. The archiver checks the *shape* of the
  value, never its physical plausibility — a sentinel of 0 is a
  legitimate declaration and not the archiver's business to question.
- FY-3 configs use `"product": "fy3b" | "fy3c" | "fy3d"`, a `pass`
  field, and the **same** `"grid"` block as NSMC (`"kind":
  "regular_latlon"`, 1800 × 3600, 0.1/0.1, −180/90). The FY-3
  `fill_value` is **`NaN`**, because that is what
  `GDAL_NODATA = "nan"` declares — not `-9999`.

## On-disk layout

### Group structure (zarr v3)

```
/                               root group
├── time                        int64[U]  — one entry per observation, ns since epoch
├── obs                         product-specific observation index
├── <variable>                  (U, 1800, 3600)  — the values
├── <variable>_fill_mask?       bool       — only if the source cannot express the
│                                            sentinel natively (see below)
└── .q4r/
    ├── manifest.json           per-file inventory + checksums + format version
    └── land_mask.json          absent — the archive has no land mask
```

Root attributes carry `archive_format_version` (integer), `product`,
`year`, `source_path`, `grid` (a JSON-encoded object), and — for FY-3 —
`pass`.

**One layout for both products.** NSMC and FY-3 differ in container
format and in how they declare their sentinel, but **not** in on-disk
shape: both are `(U, 1800, 3600)` float32 on the source's 0.1° grid. The
schema therefore has one array shape to document, version, and read.

### NSMC layout (regular grid)

`soil_moisture` is `(U, nlat, nlon)` in the source's own row/column
order, unchanged — for the observed NSMC archive, `(U, 1800, 3600)`.
`time` is `(U,)`. U is the number of source days **present** — **not**
the number of days in the calendar year. The measured year file counts
are irregular: 2002 = 196, 2003 = 358, 2004–2023 = 363–366, **2024 =
271** (a partial year), and 2010 = 363 (the two absent days documented
in `tasks/todo.md` Task 107). The archive records what is there and the
gap stays visible rather than interpolated. A partial year yields a
partial slice.

### FY-3 layout (regular grid — **revised 2026-10-02**)

> **This section replaces the earlier "per strip / pass" swath layout.**
> The swath design was carried from the repo's own framing
> (`cKDTree over the swath`, `W=24`) without checking the files. Task
> 109 measured the IFDs and found FY-3 is **already gridded**. Details
> in § Measured source geometry below.

FY-3 uses **the same layout as NSMC**: one regular `(U, 1800, 3600)`
array per product, on the source's own 0.1° grid.

```
/                               root group
├── time                        int64[U]  — one entry per observation, ns since epoch
├── obs                          product-specific observation index
├── soil_moisture               (U, 1800, 3600) float32
└── .q4r/
    └── manifest.json
```

Root attributes additionally carry `pass` (`"A"` or `"D"`), read from
each file and recorded per slice. It is metadata, not structure: the
observed data has exactly one pass per platform per year (FY3B → A,
FY3C → D, FY3D → A), so it does not need its own array axis.

**The pass and platform are verified, not assumed.** The letters are
parsed out of each filename (`FY3C_MWRI_D_20170101`) and compared
against the config, in both directions:

- A file whose pass differs from the configured pass **aborts the
  slice**. Merging ascending and descending passes into one time
  series would be a scientific error, and one that no downstream test
  would catch — the result would simply be a plausible-looking array.
- A file from a different platform aborts the slice for the same
  reason. `fy3b` and `fy3d` both use pass `A`, so a mixed folder is
  easy to produce by accident.

**The georeferencing is verified too.** The grid is not hard-coded in
the product module, but it is not trusted either: each file's
`ModelPixelScale` and `ModelTiepoint` are compared against the
configured grid, and a disagreement aborts the slice. The failure this
guards against is silent and permanent — a 0.025° file written into a
slice labelled 0.1° reads back as plausible values on a mislabelled
grid, and nothing downstream would ever notice.

**What was dropped and why.** The earlier design gave each TIFF strip
its own array with its own geotransform, on the premise that FY-3 is a
swath product. It is not. Every observed strip is **exactly 14 400
bytes** — one row of 3600 float32 — and all 1 800 strips share a single
`ModelPixelScale` / `ModelTiepoint`. There is no raggedness to preserve
and no per-strip geometry. The TIFF strip structure is a storage
detail of the file format, not a property of the data.

**What this buys.** One layout for both products instead of two, so
the reader has a single code path and the schema has one shape to
document and version. FY-3 is no longer a special case.

**What `convert` still does.** The regrid from the 0.1° source grid to
the SMAP 9 km M09 grid, and the FY-3 temporal compositing, remain
`convert`'s work (ADR-0031 #6, ADR-0041). The archive changes nothing
about them.

### Measured source geometry (Task 109, 2026-10-02)

Both products, read from real files on `F:`:

| | NSMC | FY-3B / FY-3C / FY-3D |
|---|---|---|
| Container | ENVI `.img` + `.hdr`, BSQ | single-band GeoTIFF, `II*` little-endian |
| Grid | `map info` → 3600 × 1800, 1.0/1.0 ref, −180/90 origin, 0.1/0.1 | `ModelPixelScale` 0.1, 0.1, 0; `ModelTiepoint` (0,0,0) → (−180, 90, 0) |
| dtype | `data type = 4` (float32) | `BitsPerSample` 32, `SampleFormat` 3 (IEEE float) |
| Strips | n/a | `RowsPerStrip` 1, 1 800 strips, **all exactly 14 400 bytes** |
| Declared no-data | **none** — the `.hdr` has no `data ignore value` | `GDAL_NODATA = "nan"` |
| Actual no-data in the pixels | **NaN** — 5 059 089 of 6 480 000 | **NaN** — 6 273 754 of 6 480 000 |
| Pass letter | n/a | in the filename: `FY3B_MWRI_A_*`, `FY3C_MWRI_D_*`, `FY3D_MWRI_A_*` |
| Source path | `F:/DATA/数据集/<year>/` | `F:/DATA/验证数据/卫星数据/<PLATFORM>/<year>/` — **note the per-year subdirectory** |

**`-9999` is wrong for both, and the two are closer than they look.**
FY-3 declares NaN as its no-data. NSMC declares *nothing at all* in its
header — but Task 111 read a real NSMC raster and found the pixels are
themselves NaN (5 059 089 of 6 480 000, ~78%). So **both products use
NaN** as their `fill_value`, and the "faithful sentinel" path and the
"NaN" path coincide rather than compete.

This does **not** weaken the rule that `fill_value` is mandatory in the
config with no default. It strengthens the reason for it: NSMC's
header genuinely does not say what its no-data is, and the only reason
we know it is NaN is that we measured the pixels. An inferred sentinel
is the exact failure this module exists to prevent, and inference from
`convert`'s `-9999` default would have written 6 480 000 wrong
`fill_value` values into the NSMC archive.

**The FY-3 source tree has a per-year subdirectory** —
`…/卫星数据/FY3B/2010/`, not `…/卫星数据/FY3B/`. The earlier inventory
recorded the platform directory only, so file discovery must resolve
the year segment. Pinned as a Task 113 acceptance criterion.

zarr v3 expresses both: a float array may declare `NaN` as its native
`fill_value`, and a reader that wants NaN semantics gets them, while a
reader that wants the literal declared sentinel still has it recorded
in the manifest.

## The manifest

`manifest.json` is the accounting record. It is the reason the archive
can be trusted after `F:` is gone.

```json
{
  "archive_format_version": 1,
  "product": "nsmc",
  "year": 2017,
  "pass": null,
  "created_utc": "2026-10-02T09:14:22Z",
  "source_path": "F:/DATA/数据集/2017",
  "entries": [
    {
      "path": "SmC_MERG_Day_20170101_Global.img",
      "role": "variable:soil_moisture",
      "obs": 0,
      "bytes": 25902656,
      "sha256": "…",
      "shape": [1800, 3600],
      "dtype": "float32"
    }
  ],
  "totals": {"files": 365, "bytes": 9451469440, "observations": 365}
}
```

- `pass` is the FY-3 orbit pass (`"A"` / `"D"`), or `null` for NSMC.
  It appears in **both** the manifest and the root attributes. The root
  attribute is what a zarr reader gets for free; the manifest is the
  authoritative record, and a consumer that reads only `manifest.json`
  must still be able to tell which pass a slice holds. The pass is
  derivable from the recorded filenames, but recording it explicitly
  means no consumer has to re-derive it.

- One `entries` record per **source file consumed**, matching how
  `convert` already defines a provenance "member" (`.q4r/source.json`).
- `sha256` is of the **source file as read**, so `verify --against-raw`
  can re-derive it and compare.
- `totals` is cross-checked at write time; a mismatch aborts the write.
  The store is published atomically (`<output>.tmp` → rename), matching
  `convert`'s behaviour, so a failed slice leaves no partial archive.
- `totals` is **derived from `entries` at read time**, never trusted as
  stored. A manifest whose totals were edited, or whose entry list was
  truncated, is rejected on read rather than believed.
- Chunks are compressed with **`zarr.codecs.ZstdCodec`**, the
  v3-spec-native codec, not `zarr.codecs.Zstd` — the latter is the
  numcodecs-backed shim, and zarr warns it "may not be supported by
  other zarr implementations". An archive meant to outlive this
  repository and be read by tools written later must be readable by
  those tools. `checksum=True` turns a corrupted chunk into a loud
  error rather than silently wrong pixels.
- Chunk shape is `(1, nlat, nlon)` — one observation per chunk, full
  spatial extent. Observations are independent daily rasters, so a
  reader touching one day never decompresses another.

**Schema changes within a version, and what they cost.** `pass` was
added to the manifest in Task 114 while `ARCHIVE_FORMAT_VERSION` was
still `1` and no archive had been published. That was legitimate — the
format is unreleased — but it is not free, and the consequence is worth
recording:

- A slice written **before** the change has `pass` in its root
  attributes but not in its manifest, and `verify` correctly reports it
  as inconsistent. The FY3C 2017 slice had to be rebuilt.
- A slice written **after** the change is consistent, and reading is
  backward compatible either way: `Manifest.from_json_dict` treats a
  missing `pass` as `null`, so an older manifest still loads.

The rule this establishes: **once any archive is published, changing
what a version-1 archive contains requires a version bump.** The
check that made the inconsistency visible is
`verify.py::verify_slice` comparing `ATTR_PASS` against
`manifest.pass`; a format whose two records of the same fact can
disagree is a format waiting to be corrupted.

**The writer's contract: one reading per variable, not one per day.**
`write_slice` takes `supply(i) -> {manifest role: Observation}`. An
earlier version took a single `Observation` per observation index and
wrote it to *every* variable — which is harmless for the one variable
both products actually have, and silently wrong the moment a second
variable is configured. Every variable would receive the same raster,
and the result would look like a working archive. The mapping makes
that failure impossible to express, and a variable with no reading is
an error rather than an array that reads back as `fill_value` — which,
for a flag array, is a valid-looking bit pattern.

The manifest follows: **one entry per source file consumed**, so a
two-variable slice of 365 days has `files: 730` and
`observations: 365`. `totals.observations` counts distinct `obs`
indices, so the two numbers mean different things and both are
reported.

## Code style

The archiver is a **dumb, faithful copier**. It never decides anything.
The single most important line of style guidance is that a decision that
belongs to the consumer must not leak in here.

```python
# CORRECT — the source's sentinel is recorded, not interpreted.
z = zarr.open_array(
    path=variable_path,
    shape=(n_obs, 1800, 3600),         # the source's own grid
    dtype=source_dtype,                # original dtype, not promoted
    fill_value=declared_sentinel,      # as the config declares it
    chunks=chunk_shape,
    zarr_format=3,
)
z[:] = raw                            # raw values, unmodified

# WRONG — this is convert's decision, not the archive's.
z[:] = np.where(raw == declared_sentinel, np.nan, raw)

# WRONG — copied from geo_raster_file.py, and it breaks the fidelity
# contract. That file promotes to float32 because convert wants
# float32 everywhere; the archive must not.
z[:] = np.asarray(raw, dtype=np.float32)
```

Conventions: `ruff` with the same configuration as
`tools/convert/pyproject.toml` (line-length 100, `E,F,I,B,UP,SIM`); type
hints on every public function; `extra="forbid"` on the config model, per
ADR-0025.

## Testing strategy

`pytest`, at `tools/archive/tests/`, using the fixture-build approach
already established for `convert` (never hand-edit a fixture).

| Level | Test | Proves |
|---|---|---|
| Unit | `manifest.py::missing_declared_fill_value_is_an_error` | A config omitting `fill_value` is rejected. |
| Unit | `manifest.py::misspelled_fill_value_is_rejected_not_defaulted` | A typo in the one field that cannot be inferred does **not** fall through to a default — the reason unknown keys are refused at every level. |
| Unit | `manifest.py::accounts_for_every_input` | `totals` is recomputed from the entries; a duplicate source file aborts. |
| Unit | `manifest.py::totals_mismatch_aborts` | A manifest whose stored `totals` disagree with its entries is unreadable. |
| Unit | `manifest.py::checksum_detects_tampering` | Flipping one byte in a source file changes the digest — the basis of `verify --against-raw`. |
| Unit | `manifest.py::interrupted_write_leaves_no_archive` | A slice that fails mid-write leaves neither `<output>.zarr` nor `.tmp`. |
| Unit | `fidelity.py::envi_does_not_promote_dtype` | `float64` and `int16` sources arrive as themselves, not `float32`. |
| Unit | `fidelity.py::envi_honours_byte_order` | ENVI `byte order = 1` (MSB) is read correctly — the bug `geo_raster_file.py:347-349` has. |
| Unit | `fidelity.py::geotiff_honours_byte_order` | A `MM` file is not read as `II` — the bug `geo_raster_file.py:558-571` has. |
| Unit | `fidelity.py::geotiff_handles_non_contiguous_strips` | Strips are located by offset, never assumed contiguous (the real FY-3B file is not). |
| Unit | `fidelity.py::geotiff_reports_gdal_nodata_as_declared` | `GDAL_NODATA = "nan"` is reported verbatim, not applied to the values. |
| Unit | `fidelity.py::test_envi_reports_declared_sentinel_without_mapping_it` | A declared sentinel is surfaced as a number; nothing becomes NaN. |
| Unit | `fidelity.py::test_fy3_strips_reassemble_into_one_raster` | 1 800 one-row strips reassemble into a single `(1800, 3600)` raster — the strip layout is a storage detail the archive discards. |
| Unit | `fidelity.py::test_fy3_pass_mismatch_is_rejected` | A file whose filename pass disagrees with the config aborts the slice. The glob is deliberately widened so the guard is reached rather than bypassed by "no files matched". |
| Unit | `fidelity.py::test_fy3_platform_mismatch_is_rejected` | A file from a different platform aborts the slice. |
| Unit | `fidelity.py::test_fy3_geometry_disagreement_is_rejected` | A `ModelPixelScale` of 0.025° in a file the config labels 0.1° aborts the slice. |
| Unit | `fidelity.py::test_fy3_tiepoint_disagreement_is_rejected` | A wrong `ModelTiepoint` origin aborts the slice, as a wrong pixel size does. |
| Unit | `fidelity.py::test_fy3_pass_is_recorded_in_both_the_manifest_and_root_attrs` | The pass reaches both records of the slice, so neither reader is left guessing. |
| Unit | `fidelity.py::test_nsmc_slice_records_no_pass` | NSMC grows no spurious pass attribute or manifest field. |
| Integration | `fidelity.py::test_fy3_grid_matches_nsmc_grid` | An FY-3 slice and an NSMC slice built from the *same* data are **cell-for-cell identical** — the structural proof that there is one layout, not two. |
| Integration | `roundtrip.py::test_round_trip_is_cell_for_cell_identical` | Every cell of every day comes back unchanged, sentinel included, after decode → write → publish → re-read. |
| Integration | `roundtrip.py::test_u_is_the_number_of_files_present_not_calendar_days` | A partial year is a partial slice, never padded. |
| Integration | `roundtrip.py::test_verify_against_raw_passes_on_a_good_slice` | The whole path verifies clean, and the self-check agrees. |
| Integration | `roundtrip.py::test_verify_against_raw_detects_a_single_flipped_byte` | **Negative control.** One flipped bit in one source file fails verification. |
| Integration | `roundtrip.py::test_verify_detects_the_two_records_of_a_pass_disagreeing` | **Regression test for a real event.** Root attributes and `manifest.json` must never tell different stories about the same fact. |
| Integration | `roundtrip.py::test_multi_variable_slice_keeps_each_dtype_and_its_bits` | A `float32` soil-moisture and a `uint16` flag array in one slice, both unaltered — `65535` stays `65535`, `1` stays `1`. The real sources have one variable each, so this path is covered by no real archive. |
| Integration | `roundtrip.py::test_write_slice_rejects_a_variable_with_no_reading` | A variable with no reading is an error, not an array silently left at `fill_value`. |
| Integration | `roundtrip.py::test_corrupt_source_aborts_the_whole_slice` | A missing day is normal; a corrupt day is fatal, and leaves no archive behind. |
| Integration | `roundtrip.py::test_real_nsmc_round_trip` | The whole path against **real `F:` data**. Opt-in via `Q4R_ARCHIVE_SOURCE` / `Q4R_ARCHIVE_OUT`; skipped when `F:` is absent. |
| Boundary | `test_forbidden_imports.py` | ADR-0045: the archiver imports neither `next_qa4raster_convert` nor `neo_qa4raster`, and its third-party floor stays zarr + numpy. |
| **Differential** | `tests/test_archive_reader_parity.py` | **The load-bearing test.** A given slice converted via `archive-reader` and via `envi_bsq` produces **bit-identical** QA stores. Lives in `tools/convert/tests/` because it exercises both modules. |

Config validation tests live in the `manifest.py` suite rather than a
separate one: a config's most important property is that it accounts
for the sentinel, which is a manifest-adjacent concern. The two suites
together cover § The fidelity contract and § The manifest.

The differential test is mandatory, not optional. It is the only proof
that the archive is faithful, and it is the direct consequence of having
dropped expand/restore.

## Boundaries

### Always

- Record the source's declared sentinel; never infer one.
- Preserve original dtype, grid, and time list.
- Publish atomically; a partial slice must not be observable.
- Cross-check manifest totals before publishing.
- Keep the schema versioned and bump it on any layout change.

### Ask first

- Adding any dependency (expected: none; see § Tech Stack).
- Bumping `archive_format_version` — every existing archive must remain
  readable or be migrated, mirroring the `chunk_hint.json` `version`
  rule (`SPEC-convert.md:564-566`).
- Adding a product beyond NSMC and FY-3 (in particular SMAP or ISMN, both
  of which would need their own layout).
- Any change that would make the archive import from `convert`, or that
  would reverse the `archive-reader` → `archive` arrow. ADR-0045
  **accepted** 2026-10-02; superseding it needs a new ADR.

### Never

- Normalise the sentinel to `NaN` at write time.
- Regrid, composite, or sparsify. Not even as an option flag.
- Promote dtypes.
- Add an `expand` / `restore` command.
- Import `next_qa4raster_convert` or `neo_qa4raster`.
- Add a code path from `rust-core` or `align` to the archive.

## Resolved Decisions

1. **Values-faithful, not byte-identical.** (Intent, confirmed.) A
   byte-level archiver (`tar`/`7z`/`zstd`) is simpler and smaller, but it
   cannot be read by `convert`, cannot be laid out as typed arrays a
   reader can select from, and would forfeit the `archive-reader` path
   entirely. Rejected: the convenience is not worth losing
   re-processability.
2. **The sentinel is preserved, not normalised.** See § The fidelity
   contract. Rejected: NaN-at-write-time, because it is invisible and
   irreversible.
3. **New package at `tools/archive/`, not a mode inside `convert`.**
   `SPEC-convert.md`'s contract is "read raw, then decide"; the
   archiver's is "read raw, then *not* decide". A `--preserve-everything`
   flag inside an opinionated tool is a flag someone eventually flips by
   accident. Rejected: `tools/archive/`.
4. **Native grids — and one layout for both products** (revised
   2026-10-02). Originally "native grids, including ragged FY-3
   strips", on the premise that FY-3 is a swath product. Task 109
   measured the IFDs and it is not: FY-3 is a regular global 0.1°
   3600 × 1800 grid, identical to NSMC, stored as 1 800 one-row TIFF
   strips of exactly 14 400 bytes each. There is no raggedness and no
   per-strip geometry. Both products therefore share the single
   `(U, 1800, 3600)` layout. Still rejected: binning to a common grid
   *other than the source's own* — that would be a resampling decision,
   and an irreversible one.
5. **Vendored decoders, shared schema, no code import.** See § Vendoring
   policy.
6. **No expand/restore.** Accepted cost: a colleague can read the
   archive but cannot obtain the original `.img` / `.tif` files.
7. **Per-year slices, one folder per satellite.** Confirmed by the user
   2026-10-02. Root is `F:/DATA/archive/` (1 175 GB free, the most of
   any attached volume), with `nsmc/`, `fy3b/`, `fy3c/`, `fy3d/` as
   siblings. Bounds the damage from one corrupt chunk, matches the
   natural QA-store granularity, and lets a platform be archived,
   verified or retired independently. `F:` becomes deletable slice by
   slice rather than all at once.
8. **Manifest at file granularity with SHA-256.** Affordable only because
   expand/restore was dropped, which is what makes `F:` deletable. A
   coarser manifest would not detect a single bad file.
9. **FY-3 platforms are separate products, not one `fy3` product.**
   FY-3B (2010–2019, pass A), FY-3C (2013–2020, pass D) and FY-3D
   (2018–2024, pass A) are distinct satellites with distinct archives,
   year ranges and pass letters. The reader still reads the pass per
   file rather than assuming it, because the archive records what each
   file declares.

## Consequences of no expand

Because the archive is the **only** path back to the raw data:

- `manifest.json` with per-file checksums is **mandatory**, not
  best-effort. It is the only record that a file was ever consumed.
- The differential test is **mandatory**. It is the only thing standing
  between a silent fidelity loss and one discovered years later.
- `verify --against-raw` must exist and must be runnable **while `F:`
  still exists**. Once the raw is gone, the archive is unverifiable
  against anything but itself — so the verification window is now,
  before deletion, not later.

## Cross-references

- [`docs/intent/next-qa4raster-archive.md`](../docs/intent/next-qa4raster-archive.md) — the confirmed intent.
- [`SPEC-convert.md`](SPEC-convert.md) rev T § The `archive` reader — the consumer, which may not contradict this schema.
- [`SPEC.md`](SPEC.md) v4 — the capability map row and the schema-only dependency arrow.
- `docs/decisions/0005-zarr-v3-not-v2.md` — zarr v3, which is what makes the `fill_value` contract expressible.
- `docs/decisions/0025-extra-forbid-on-pydantic-config.md` — the config model's `extra="forbid"`.
- `presets/README.md` § Measured convert cost — the per-day convert figures the parity test must reproduce.
- `tasks/todo.md` Task 107 — NSMC 2010 is 363/365 days, the concrete case for gaps staying visible.
