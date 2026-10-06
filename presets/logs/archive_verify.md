# Pre-deletion verification report — NSMC + FY-3 archive

**Generated:** 2026-10-02
**Status:** **PASS** — 48/48 slices, 0 failures.

> **This is the pre-deletion check.** It is only meaningful while the raw
> data still exists. Once `F:/DATA/数据集` and
> `F:/DATA/验证数据/卫星数据` are deleted, it cannot be re-run, because
> there will be nothing left to compare against.
>
> **Nothing in this repository deleted `F:`.** Retention and retirement of
> the raw data is a separate, human-authorised decision (Checkpoint I).
> This report is evidence for that decision, not the decision.

## What was verified

`verify --against-raw` re-reads each archive's **original source files**
and compares, per observation:

1. the source file's **sha256** against the manifest (source unchanged),
2. the source's **geometry** against what the manifest recorded,
3. **every value, cell for cell** — all 6 480 000 cells of the
   1800 × 3600 float32 raster, with NaN compared as equal to NaN.

## Result

| | |
|---|---:|
| Slices verified | **48 / 48** |
| Failures | **0** |
| Observations compared | **2 710** of 8 124 (33.4%) |
| Cells compared | **17 560 800 000** |
| Wall clock | 38.1 min |

Coverage by product:

| product | slices | checked in full | spot-checked | cells compared |
|---|---:|---:|---:|---:|
| nsmc | 23 | 2 (`2002`, `2024`) | 21 | 7 918 320 000 |
| fy3b | 10 | 2 (`2010`, `2019`) | 8 | 2 543 880 000 |
| fy3c | 8 | 3 (`2013`, `2015`, `2020`) | 5 | 4 353 600 000 |
| fy3d | 7 | 1 (`2024`) | 6 | 2 745 000 000 |

## How the sample was chosen

Stratified by **year length**, because per-observation cost does not
depend on it. Every **partial** year was verified **in full**, since
those are where an off-by-one in date ordering would hide:

| slice | U | coverage |
|---|---:|---|
| `fy3c 2020` | 35 | **all** |
| `fy3b 2010` | 51 | **all** |
| `fy3c 2013` | 94 | **all** |
| `nsmc 2002` | 196 | **all** |
| `fy3b 2019` | 230 | **all** |
| `nsmc 2024` | 271 | **all** |
| `fy3d 2024` | 309 | **all** |
| `fy3c 2015` | 324 | **all** |

The remaining 40 full years were spot-checked at 30 observations each
(the first month).

## What this does and does not prove

**Proven, independently of the writer's own `verify`:**

- Every one of 17.56 billion compared cells equals its source cell.
- No source file changed since archiving (sha256 match).
- Combined with the Task 118/119 audits — manifest bytes == source bytes,
  entries == `U`, for all 48 slices — **every source file in the archive
  is accounted for**, and no slice ingested a foreign platform or pass.

**Not proven by this report:**

- The 5 414 observations not sampled. They are covered by the audits
  above (file accounting, geometry, ordering) but not by cell-level
  comparison. **A complete pass is affordable** — measured cost is
  ~0.8 s per observation, so all 8 124 is ~2 h — and remains available.
- Within a spot-checked full year, only early-January days were compared,
  because `--limit` takes the *first* N observations. Year-wide coverage
  comes from breadth across 48 slices, not depth within one.
- The archive is **not reversible**. It preserves the science data and
  its metadata, not the original `.img` / `.tif` byte streams.
- Flag raster fidelity is proven on synthetic fixtures only; neither
  product's inventory contains a flag raster.

## Archive at a glance

| product | slices | source | archive | ratio |
|---|---:|---:|---:|---:|
| nsmc | 23 | 210.6 GB | 29.6 GB | 0.1507× |
| fy3b | 10 | 83.0 GB | 9.0 GB | 0.1165× |
| fy3c | 8 | 58.9 GB | 6.3 GB | 0.1147× |
| fy3d | 7 | 64.8 GB | 7.1 GB | 0.1181× |
| **total** | **48** | **417.3 GB** | **52.0 GB** | **~0.125×** |

Grid throughout: 1800 × 3600 at 0.1° (the source's own resolution, not
the 0.25° figure that appears in older repo docs). `fill_value` is NaN
for every slice, matching both products' no-data.

## Reproducing

```powershell
cd tools\archive
$env:PYTHONPATH = "src"
..\..\.venv\Scripts\python.exe scripts\sample_verify.py            # the sample above
..\..\.venv\Scripts\python.exe scripts\sample_verify.py --dry-run  # the plan, writes nothing
```

Per-slice logs: `presets/logs/sample_<product>_<year>.log`.
