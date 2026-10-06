# SMAP QA stores — build and verification log

Task 131. Covers the rev-U convert layout for SPL3SMP_E, built from
`F:/DATA/smap` (**⚠ `F:` only**; 1 114.52 GiB, 1 793 granules).

## ⚠ rev-U boundary — read this before comparing anything

**Stores built before 2026-09-26 and these are not comparable.** rev U
changed the layout, not just the size:

| | pre-rev-U | rev U (these) |
|---|---|---|
| measurement arrays | `sm` | `sm_am`, `sm_pm` (#15) |
| flag arrays | `qual` | `surface_flag_am`, `surface_flag_pm` (#15) |
| dtype | mixed | `sm_*` float32 (#13), `surface_flag_*` uint16 (#14) |
| form | `(T, N)` only | `(T, N)` + a separate static `(N,)` store (#16) |
| flag filtering | some layers dropped | **none** — flags stored raw (#17) |
| size | ~3.68 GiB (5 yearly) | **8.03 GiB** (20 quarterly) |

**Do not compare a metric computed from a pre-rev-U store with one
computed from these.** The AM/PM split changes which retrievals are
present at all, and the pre-rev-U run reported `arrays=['sm', 'qual']`.

Pre-rev-U stores still on `F:/DATA/zarr/` (left in place, **not** a
task output):

```
smap_spl3smpe_2017.zarr    36.9 MiB   partial - a build that was cut short
smap_spl3smpe_2018.zarr   913.8 MiB
smap_spl3smpe_2019.zarr   833.5 MiB
smap_spl3smpe_2020.zarr   939.0 MiB
smap_spl3smpe_2021.zarr   954.6 MiB
```

## What was built

`tasks/_task131_stores/`, one store per calendar quarter.

- **QA store, 20 quarters, 8.03 GiB**, 1 608 531 M09 land pixels each.
  4 arrays: `sm_am`, `sm_pm` (float32), `surface_flag_am`,
  `surface_flag_pm` (uint16), plus `lat`/`lon`/`gpi`/`land_pixel_id`.
  `q4r_role='convert-per-dataset'`.
- **Static store, 2017-Q1**, 19 arrays, `q4r_role='convert-static'`,
  `q4r_has_time_axis=False`.

### The deliverable is quarterly, not one 1 760-timestep store

`convert` cannot build the full span in one invocation. Peak RSS grows
**linearly with the window** — measured at 10/20/31/90 days, fitted as
`peak ≈ 540 + 162 × days (MiB)`:

| window | peak RSS | fits in 23 GiB free? |
|---|---|---|
| 31 days (month) | 5.5 GiB | yes |
| **90 days (quarter)** | **14.7 GiB** | **yes, 3.7 GiB headroom** |
| 365 days (year) | ~59.6 GiB | **no** |
| 1 760 days | ~279 GiB | **no** |

Not fixable by streaming the source reads: the output arrays alone for
1 760 days are 34 GB, which already exceeds free RAM, because
`_read_native` materialises the whole `(T, N)` matrix before the writer
sees it. 20 quarters reproduce the full span in ~63 min.

## Verification

### Bit-identical to raw — passed

`tasks/task131_build_q1.py --verify-only`. Raw HDF5 re-read and indexed
by `gpi` into the native 1624×3856 array, compared against the store:

| day | `sm_am` | `surface_flag_am` |
|---|---|---|
| 2017-01-01 | 0 mismatches | 0 mismatches |
| 2017-02-15 | 0 mismatches | 0 mismatches |
| 2017-03-31 | 0 mismatches | 0 mismatches |

Across 1 608 531 pixels each. Manifest names all 90 granules, 0
unreadable, N and T matching the store.

### Bit-reproducible — passed

`tasks/task131_reproducible.py` rebuilt 2017-Q1 and compared:

```
chunk files: 25151 vs 25151   only in original: 0   only in rebuild: 0   differing: 0
arrays: 10  differing: 0
sidecars: all identical once `converted_at` is normalised away
```

`converted_at` is a wall-clock timestamp the spec requires; demanding
byte-identity in that field would mean deleting a required field. The
stored `zarr.json` codec metadata is covered by the chunk comparison,
so compressor changes cannot hide.

### The 33-day 2019 gap is preserved as a gap — passed

2019q2 = **80** days, 2019q3 = **70**, against 91 and 92 for an
unbroken quarter. 183 − 150 = **exactly 33**, matching
2019-06-20 → 2019-07-22. Nothing was synthesised.

## `F:` integrity — clean after replacing 2020-01-04

`tasks/task131_scan_integrity.py`, all 1 793 granules:

```
1793/1793 readable, 0 corrupt
total on disk 1114.96 GiB
INTEGRITY SCAN CLEAN
```

**One granule was corrupt and has been replaced.** Before the fix:

```
1792/1793 readable, 1 corrupt
BAD F:\DATA\smap\2020.01.04\SMAP_L3_SM_P_E_20200104_R19240_001.h5
    195 035 136 B  (expected 666 930 282 B — 29 % of its real size)
```

A partial download. It aborted 2020-Q1, because the reader recovered
correctly but the *write* phase reopened the same file to build
`product_metadata.json` and re-raised the error from there — the build
died in a phase that had already decided the file was unreadable.
Fixed by passing `unreadable` down so the metadata build skips what
the hashing walk already skipped (SPEC-convert.md rev U, amended).

The replacement was **verified before it was trusted**
(`tasks/task131_verify_20200104.py`), because a file of the right size
is not necessarily a file that is right:

| check | result |
|---|---|
| size matches HDF5's reported `stored_eof` | 666 930 282 B, exact |
| still the **R19240** version, like the other 1 792 | yes |
| opens with h5py; 4 rev-U members, right shapes/dtypes | yes |
| real retrievals, not an all-fill grid | 7.79 % finite and non-fill |
| `surface_flag` within the 12-bit range | max 2047 |

**R19240 specifically matters.** A newer SMAP release would have made
the archive internally inconsistent rather than recovering the day —
one granule from a different reprocessing among 1 792 from one.

After rebuilding, 2020-Q1 is **91 days** with 2020-01-04 carrying
**487 854** observed pixels — a real day, not a present-but-empty row —
`unreadable_files: []`, 91 hashed granules, 91 metadata rows.


## Findings that changed the design

| finding | consequence |
|---|---|
| `surface_flag` moves on **51.492 %** of the grid (max 2047 bits) between two granules 2.5 years apart | **not a static layer**; the collapse refused it. Belongs in the QA store, unfiltered (#17) |
| flag fill is **2047 = all 12 bits set** | an unobserved pixel reads as *every flag raised*. Mask before use |
| EASE index fill is **65534**, not 65535 | `static_layers` takes a per-layer `fill_value` |
| only **~25 %** of land pixels are observed on a typical day (200 895–516 312 of 1 608 531); **74 %** ever observed in a month | N is the M09 land mask, not the observable set |
| exactly **5** layers are time-invariant (AM); 46 vary | the static store has 5 layers; the "19" figure is 19 *arrays* (5 + 10 masks + 4 axes) |
| AM/PM validity masks overlap on only **40.3 %** of pixels | pass consolidation needs NaN for the other 59.7 %, so pass-pair layers are always float32 |

## Limitations

- Static-store invariance is checked over a **quarter**, not the
  campaign. The 5-year claim rests on the two-granule measurement
  (2017-01-01 vs 2019-07-23, `max |diff| = 0`) plus the invariance check
  at build time.
- **Pass-pair layers cannot hold source width.** `consolidate_passes`
  casts to float32 because NaN marks "neither pass". Fine for these
  five (all exactly representable), **not fine for a bitfield** — if a
  static bitfield is ever added, this path would silently widen it.
- `2020-01-04` was a hole in 2020-Q1 that was ours, not SMAP's.
  **Now recovered** — see the integrity section above.
- The 7 degraded granules were not separately enumerated here; they are
  visible in the store as flag-flagged days, not smoothed over (#17).

## Reproducing

```text
cd tools/convert
python ..\..\tasks\task131_batch.py        # 20 QA quarters
python ..\..\tasks\task131_build_static.py # static store
python ..\..\tasks\task131_build_q1.py --verify-only
python ..\..\tasks\task131_reproducible.py
python ..\..\tasks\task131_scan_integrity.py
```

Test suite at this commit: `tools/convert` **545 passed**; ruff clean on
all changed files.
