# Performance envelope

Where the memory and wall-time numbers for this campaign came from, what
they do and do not cover, and which of them have been overturned since
they were first written.

The authoritative sources for the *design* these numbers justify are
[ADR-0043](decisions/0043-convert-time-axis-merge.md) and
[`docs/intent/full-archive-validation-campaign.md`](intent/full-archive-validation-campaign.md).
This file is the measured record. Where the two disagree, this file is
newer and the disagreement is listed in [Corrections](#corrections).

## The machine

Every figure below was measured on one machine, and the models do not
transfer to another without re-measurement:

| | |
|---|---|
| RAM | 31.9 GB total, ~26 GB free at the start of a campaign |
| Data volume `F:` | network-backed, **~43 MB/s cold**, ~1 216 GB free |
| Source archive | SMAP L3 enhanced 9 km: 1 114.5 GB, 1 793 files, mean 636.5 MB |
| OS | Windows |

The `F:` bandwidth is the single most load-bearing fact on this page and
it is *not* something the models below capture. It is also fixed: see
[Concurrency does not help](#concurrency-does-not-help).

## Methodology: how peak RSS is measured

Every peak-RSS figure is **self-reported by the child process**,
via `PROCESS_MEMORY_COUNTERS`:

- `presets/run_convert.ps1`, `presets/run_validate.ps1` and the convert
  loop in `presets/run_full_archive.ps1` each generate a small
  `memrun.py` wrapper.
- The wrapper calls `GetProcessMemoryInfo(k32.GetCurrentProcess(), …)`
  from `psapi` and reads `PeakWorkingSetSize`, then prints
  `PEAK_RSS_MB=` and `WALL_S=` to stderr alongside the wrapped call.
- The module itself is invoked through `runpy.run_module`, so the
  measurement covers exactly the work being measured rather than a
  parent shell's approximation of it.

**Why not `Start-Process -PassThru`.** That pattern reads the *wrong
process*. `Start-Process -PassThru` returns a handle to the process it
launched — for a `pwsh` runner that is the shell, whose peak working set
is a few tens of MB and which is still alive at the moment you sample
it. Polling it yields the shell's memory, not the converter's, and the
shell typically exits before the peak is ever observed. The
self-report approach cannot drift from its subject because the subject
is the thing asking.

A consequence worth stating: **`PEAK_RSS_MB` is a peak, not a
resident set.** Where this document and the task log disagree about a
memory figure, check which one was being reported. The 2018 SMAP
figures in [Corrections](#corrections) are `resident`, taken by
sampling mid-run because the run had not finished.

## Convert: memory

Measured at `N = 1 608 531` land pixels (ADR-0035's frozen M09 grid),
`peak ≈ intercept + slope · T` MB:

| product | model | at `T = 365` | measured at `T = 365` |
|---|---|---|---|
| NSMC (`envi_bsq`) | `936 + 74.2·T` | 28.0 GB | 24.3 GB (over-predicts ~15%) |
| FY-3 (`geotiff_strip`) | `397 + 62.7·T` | 23.3 GB | **11.0 – 19.6 GB over 8 whole years (worst is 12% under the model)** |
| SMAP (`hdf5_smap`) | `539 + 132.6·T` | 48.9 GB | 24.5–28.1 GB across 5 years (**under**-predicts) |

**The SMAP row is wrong, and it is wrong in the useful direction.** See
[SMAP full-year](#smap-full-year-the-model-that-predicted-oom-is-wrong).

**The FY-3 row is now measured across 8 whole years, and the model
over-predicts — but by how much depends entirely on which year you
look at.** All eight self-reported `PEAK_RSS_MB` values (Task 85):

| year | 2012 | 2016 | 2011 | 2015 | 2018 | 2014 | 2017 | 2013 |
|---|---|---|---|---|---|---|---|---|
| peak (MB) | **11 041** | 15 871 | 15 696 | 19 534 | 19 584 | 19 617 | 19 620 | **19 622** |

Range **11.0 – 19.6 GB**, mean 17.6 GB, against the model's 22.3 GB at
`T = 365`. So the model over-predicts by **12% at the worst measured
year** and by **50% at the best**.

**A caution about reading this page's own earlier entry.** An earlier
draft of this file, and the commit that introduced it, recorded a
"30% over-prediction" from FY-3B 2011's 15 696 MB. 2011 is a real
measurement but it is *median-ish*, not the worst case, and quoting a
single year made the margin look both larger and more uniform than it
is. The peak is year-dependent by 78%, which the linear model does not
represent at all. Where a decision depends on headroom, budget to the
**worst measured year, not the mean and not the first one you run.**

The quarter that motivated the model's authority is the other half of
the story: at `T = 90` the model predicted 6 040 MB and measured
6 074 MB (+0.6%), so a fit that is essentially exact at 90 days is 12–50%
off at 365. The intercept is not a constant — at `T = 90` the 6 GB is
dominated by the read buffer, at `T = 365` by the writer's
fully-realised arrays. **Do not extrapolate a single slice to `T = 365`
and treat it as a budget.**

This is the same lesson as the SMAP row, in the opposite direction: the
model is not wrong so much as *not transferable between slice sizes*,
and both failures were only visible by measuring at the size in use.

### Why peak RSS is linear in `T`

`write_dataset_zarr` receives fully-realised arrays
(`tools/convert/src/next_qa4raster_convert/writer.py`), and the readers
hold every decoded timestep while they build them. Nothing streams, so
peak memory scales with the number of timesteps converted and is
independent of how much disk is free. That is the ceiling ADR-0043
exists to break, and `merge` (ADR-0043's decision) is the escape.

### `chunk_hint_pixels` changes the chunk *count*, not the array

`var_chunks = (min(T, T_CHUNK), min(N, chunk_hint_pixels))`, so the
number of chunk files per array is `ceil(N / chunk_hint_pixels)` —
**independent of `T`**:

| `chunk_hint_pixels` | chunks/array | files for `sm` + `qual` | on-disk size |
|---:|---:|---:|---:|
| 4096 (shipped example default) | 394 | 788 | 0.93 GB |
| 256 (NSMC campaign value) | 6 285 | 12 570 | 0.89 GB |

Both produce essentially the same store size, but 256 writes 16× more
files, and on a network volume **file-creation overhead dominates**: a
5-day SMAP convert at 256 spent 213 s of its 230 s creating and writing
those 12 570 files, against 8 s hashing. A full year writes the same
12 570 files, just 365× larger, so this is a fixed cost that the year
length does not amortise.

## SMAP full-year: the model that predicted OOM is wrong

The `539 + 132.6·T` model predicts 48.9 GB for a full year against
31.9 GB of RAM, and ADR-0043 plus the campaign intent both record the
conclusion that a yearly SMAP convert does not fit on this machine.
Task 104 tested that. **It fits — but only just, and not for the
reason this page first claimed.**

The model is a good fit at small `T` and badly wrong at large `T`:

| `T` | model predicts | observed | |
|---:|---|---|---|
| 5 | 1 202 MB | **1 207.2 MB** peak | 0.4% off — the model is sound |

At `T = 365` the model is off by roughly a factor of two, in the
*unsafe* direction, and the first correction written here understated
how close the run comes to the limit. An earlier version of this
section reported the year's peak as 9.4 GB, taken from a *sampling
observation mid-run* after the read phase had already released its
buffers — two dense `(365, 1 608 531)` float64 output arrays. That was
not the peak, and reporting it as one would have been the more
comfortable mistake.

The real peak occurs **during the read phase**, not the write. Five
consecutive full years, all self-reported, all at `T = 365`:

| year | T | wall | `PEAK_RSS_MB` | hash |
|---|---|---|---|---|
| 2017 | 365 | 714 s | **24 503.0** | 130 s |
| 2018 | 365 | 668 s | **27 519.4** | 130 s |
| 2019 | 332 | 599 s | **28 083.4** | 105 s |
| 2020 | 362 | 650 s | **26 577.0** | 128 s |
| 2021 | 365 | 650 s | **27 833.3** | 129 s |

**The peak model under-predicts.** It predicted ~23.8 GB for `T = 365`;
the five years came in at **24.5–28.1 GB**, and the largest is 2019 at
`T = 332`. So peak is not a clean function of `T` — 2019 has the *fewest*
timesteps and the *highest* peak. The 2018 figure of 23 762.3 MB that this
page originally carried was a single sample, and the other four years all
exceed it. Treat **28.1 GB as the working peak** for a SMAP year on this
box, not 23.8, and treat the fitted `T`-linear model as unreliable at
this scale.

The mechanism: the reader holds `sm` and `qual` as float32
`(365, 1 608 531)` matrices — 4.7 GB together — while decoding, and RSS
also carries the per-file decode buffers, the executor, and whatever the
store writer is holding. Free physical memory fell to **566 MB** during
the 2018 read.

So a full SMAP year needs **~28 GB**, and it fits a 31.9 GB machine with
under 4 GB to spare. Quoting 9.4 GB here would have been advice that
worked right up until the machine stopped responding; quoting 23.8 GB
would have been a 15% under-estimate. The consequence for the campaign is
unchanged: **one convert at a time**, no exceptions.

### What a full SMAP year actually costs

A full year re-reads **240.19 GB** during provenance, and that is now the
dominant cost, not memory.

| step | 5-day convert | full year (2018, completed) |
|---|---|---|
| read source | ~6 s | **485 s** |
| write 12 570 chunks | 213 s | **117 s** |
| **provenance hash** | **8 s** | **5 562 s (92.7 min)** |
| total | 230.1 s | **6 168.5 s (1.71 h)** |

The write step is *cheaper* for a full year than for 5 days, which is
counter-intuitive until you notice what it is: at
`chunk_hint_pixels: 256` the chunk count is 12 570 either way, so the
5-day store pays the same per-file cost for 2 KB chunks while a year
pays it for 748 KB ones. Per-file overhead, not bytes.

The hash step is the long pole, and its rate is measured rather than
guessed — the 2018 run's own progress output, at the 64-file mark:

```
23:03:12  64/365 files, 40.09/240.19 GB, 921s elapsed, 1h 16m left
```

40.09 GB in 921 s is **43.5 MB/s sustained**, and the run finished all
365 files in 5 562 s — 92.7 min at 43.2 MB/s. That is a real
measurement of a real year, not an extrapolation. The store published
complete: 365 × 1 608 531, all three sidecars, 365 provenance hash
entries, 6 285 chunks per variable array.

The hash step is the 95-minute one, and the reason it looks like a hang
is that it used to be **silent**. SHA-256 itself is nearly free
(~428 MB/s); the cost is that hashing needs the *whole* HDF5 file
while the convert reads only a few subdatasets, so every file is
fetched a second time in full. Whether that hurts depends entirely on
cache residency, which is why short probes are misleading:

| | |
|---|---|
| read, cold | 15.4 s per 674.2 MB → **42.7 MB/s** |
| read, warm (just read by the same convert) | 8 s per 3.21 GB → **400 MB/s** |

A 5-day convert's 3.21 GB is still cached when its hash runs, so the
hash costs 8 s and looks free. A full year's 240.19 GB cannot be cached on
a 32 GB box, so it is a cold read throughout: the completed 2018 run
hashed all 365 files in **5 562 s at 43.2 MB/s ≈ 93 minutes**.

SPEC-convert.md rev P makes this step report its file count, bytes,
elapsed and **time remaining**, precisely because "wait or kill" is the
question an operator has at minute 35 and a percentage does not answer
it. A run killed with no output for 35 minutes is what this page's
existence is a response to.

The reporting cadence is dual — 64 files *or* 120 s, whichever comes
first — and the interval half is load-bearing. A full year's 365 files
are ~658 MB each, so 64 of them is 42 GB and about 16 minutes at this
volume's rate. The live 2018 run demonstrated the failure directly: with
a count-only cadence it went **15.4 minutes** between its start line and
its first progress line. The fix is not "report more often", it is
"never go longer than 2 minutes without a line", which is a different
guarantee and the one an operator can actually rely on.

The same run also shows the ETA is worth having: at the 64-file mark the
reported remaining time was 1 h 16 m against an actual 92.7 min total,
so it was within a few minutes on a 93-minute step. An operator asking
"wait or kill" at minute 35 gets a usable answer.

**Not fixed, and the reason is sharper than "it re-reads".** Measured
on one 2018 source file:

| | |
|---|---|
| `Soil_Moisture_Retrieval_Data_AM/soil_moisture` (1624, 3856) | 25.0 MB |
| `Soil_Moisture_Retrieval_Data_AM/retrieval_qual_flag` (1624, 3856) | 12.5 MB |
| **subdatasets the convert actually reads** | **37.6 MB (5.6% of the file)** |
| whole-file SHA-256 needs | 674.2 MB (100%) |

So the 240.19 GB is **not** a double-read inefficiency. The convert
needs 5.6% of each file; the hash needs 100%. A perfect single-pass
read-and-hash — mmap the file, hash it once, let h5py read from the
same mapping — would save **6% of the bytes**, not 94%. No I/O
restructuring fixes this, because the bytes are not read twice; they
are read once *on purpose*, to prove something about the 94% that was
never used.

The only ways to spend less are to **prove less**, and each weakens
`source_file_hashes` differently:

| option | cost | what it still proves |
|---|---|---|
| whole-file SHA-256 (pre-rev Q) | 93 min/yr | every byte of all 365 files |
| hash the subdatasets read (rev Q) | ~43 s/yr | exactly the bytes that could have influenced the output — the rest provably did not |
| head+tail 1 MB fingerprint | ~0.4 s/yr | the right file, not truncated or reordered; misses corruption in the middle 99.7% |
| path + mtime + size only | free | which file, not what is in it |

**The second row shipped — SPEC-convert.md rev Q, Task 105.** Measured
on the real archive, 5 SMAP files totalling 1 886.4 MB:

| | 5 files | 365-file year, projected |
|---|---|---|
| whole-file hash | ~44 s | **5 562 s** |
| member hash | **0.59 s** | **~43 s** |
| | **74×** | ~130× |

The digest covers a canonical pre-image — shape, dtype, then the
dataset's bytes — not the raw byte stream, because the SMAP subdatasets
are gzip-compressed and chunked, so the on-disk bytes are not a stable
unit. Two archives compressed differently but holding identical science
hash identically, which is the more useful property for a provenance
record.

The cost is real and is stated in the spec rather than implied: a
`read_members` record does not detect a change confined to the 94% of
each file that was never read. `hash_scope` in `source.json` says which
guarantee a store satisfies, and the scope is **all-or-nothing** — if
any file cannot report its members the whole record falls back to
`whole_file` rather than quietly mixing strengths. Formats with no
member structure (ENVI, GeoTIFF, CSV) keep whole-file hashing, which is
stronger, and their record says so.

**Provenance is no longer the long pole.** At ~43 s it sits alongside
the read phase (485 s) and above the write (117 s), so a full-year SMAP
convert should fall from **6 168 s to roughly 10 minutes**. Peak RSS and
store size are unaffected; the 23.8 GB and 0.89 GB figures in this
section still stand.

### Concurrency does not help

`parallel_io.max_workers` applies to file *loading*; the provenance hash
runs after the data is written. Measured on 8 real SMAP files, cold,
with disjoint file sets so neither run inherits the other's cache:

| | |
|---|---|
| 8 files, 1 thread | 117.5 s → **43 MB/s** |
| 8 files, 4 threads | 123.2 s → **42 MB/s** |

The volume has a fixed bandwidth ceiling that does not scale with
concurrency, so a worker-count knob on the hash step would be a promise
the storage cannot keep. Parallel hashing was implemented, measured,
and removed. `TestTheWalkIsNotOversold` in
`tools/convert/tests/test_provenance_hash_progress.py` pins these
numbers so the idea is not re-added on intuition.

## Align: memory

`align` holds `(T, N)` on both sides, 9 bytes per element (float64
value + float64 reference + 1 byte of bookkeeping), so
`peak ≈ 9 B × T × N`:

| shape | `T` | `N` | peak |
|---|---:|---:|---:|
| satellite × satellite | 365 | 1 608 531 | **5.3 GB** |
| ISMN-referenced | 365 | 8 079 | **~0.24 GB** |

Both fit comfortably. This is why the campaign validates year-by-year
and does not need `align` to stream.

### `align` rev D: the gather is bounded by chunk width, not `N`

`align_one_pair` does not read the whole comparison array. When the
spatial identity is `land_pixel_id`, it reads one **column chunk** at a
time and keeps only the columns the reference actually references
(`align/writer.py::_gather_columns`). For the 15-year ISMN shape ①
pair:

| | |
|---|---|
| ISMN sensors matched | 8 079 / 8 079 comparison columns |
| distinct columns referenced | 2 044 |
| column chunks touched | 962 of 6 283 |
| full read | 4.70 GB |
| **gathered read** | **0.72 GB (−84.7%)** |
| measured peak RSS | **767 MB** (was 4 564.5 MB) |

The saving is **clustering, not sparsity**: the reference touches only
31% of the columns, but those cluster into 15% of the chunks, so
chunk-level granularity returns most of the benefit. A second
comparison on the same store costs ~3 MB more.

## Validate: wall time

`peak_wall ≈ 781 + 24·T` seconds. Across the 15-year shape ① campaign
the measured range was **35–54 s** per year at peak RSS 762–768 MB,
which is far below the model — the model was fitted on the heavier
pre-rev-D `align` path and validate now runs against the gathered read
above.

## Choosing a slice length

Two linear fits of the same quantity exist in this repo, they agree at
`T = 30`, and they disagree badly at `T = 365`. Use the peak model.

| fit | NSMC | at `T = 365` |
|---|---|---|
| peak model (`intercept + slope·T` MB) | `936 + 74.2·T` | 28.0 GB |
| slice formula (`400 MB + T·MB/day`) | `400 + 92.7·T` | 34.2 GB |

Both reproduce the measured 30-day NSMC peak of 3 181 MB exactly, which
is why the disagreement went unnoticed: they are two lines through one
point with different slopes, and the campaign only ever ran 30-day
slices while it was deciding. Against the 14-year campaign's actual
**24 304.9 MB** peak the peak model is ~15% conservative and the slice
formula ~41% conservative. The peak model wins because it errs less, and
because at large `T` a 41% over-estimate is the difference between a run
that fits and one that does not.

Inverting the peak model for a RAM budget `B` gives
`T ≤ (B − intercept) / slope`:

| product | model | `T` for 8 GB | for 16 GB | for 24 GB | `T = 365` |
|---|---|---:|---:|---:|---:|
| NSMC | `936 + 74.2·T` | 97 | 208 | 318 | 28.0 GB ✓ |
| FY-3 | `397 + 62.7·T` | 124 | 254 | 385 | 23.3 GB ✓ |
| SMAP | `539 + 132.6·T` | 57 | 119 | 181 | **48.9 GB ✗ — model invalid, see above** |

The SMAP row's large-`T` column should not be used: that model is the
one Task 104 disproved. A full SMAP year is known to need ~23.4 GB
(measured), so the honest SMAP entry is "a year fits at 8 GB of *slice*
budget only because a year is not a slice" — the real SMAP constraint
is that the year is indivisible here and peaks at 23.4 GB on the read.

**A 90-day (quarter) slice remains the safe default on this box** for
everything that goes through the full-archive slice path. That advice is
unaffected by the corrections above: slicing is about memory, and the
corrected SMAP finding is that a *year* fits too — it costs ~1.8 h of
wall time, which is a different budget question from a memory one.

## Corrections

Recorded so a future reader does not re-learn them.

| what was recorded | status | by |
|---|---|---|
| SMAP full-year convert does not fit (48.9 GB predicted vs 31.9 GB RAM) | **wrong** — it fits, at ~23–25 GB rather than 48.9 GB; the linear model does not hold to `T = 365` | Task 104 |
| "one chunk width OOMs and the other hangs" | **wrong** — 4096 OOMs materialising the dense output and never reaches the slow step; 256 was slow, not hung | Task 104 |
| a convert that writes every chunk then never returns | **wrong** — it was hashing, silently, for 92.7 min | Task 104 |
| a failed convert does not resume | **wrong but explainable** — the hash cache lives in the output tmp dir, which is deleted when the run does not finish | Task 104 |
| shape ② covers 2017 only on this machine | **superseded** — 2018–2021 are bounded by wall time and by not running two jobs at once, not by memory | Task 104 |
| NSMC costs `92.7 MB/day` (`presets/README.md`) | **superseded** — the measured model is `936 + 74.2·T` MB; the per-day form is from a different fit | Task 87 |
| parallel hashing would cut the provenance cost ~4× | **wrong** — 43 MB/s on 1 thread, 42 MB/s on 4; the volume is the bottleneck | Task 104 |
| a full SMAP year peaks at ~23.8 GB (from one 2018 sample) | **wrong, upward** — building all five years gave 24 503 / 27 519 / **28 083** / 26 577 / 27 833 MB. Every year exceeds the model, and the highest is 2019, which has the *fewest* timesteps. Peak is not a clean function of `T`; work to **~28 GB** | Task 84 |
| a full SMAP year costs ~93 min of provenance hashing | **fixed** — rev Q hashes only the members read: **105–130 s** per year, a 43× cut, verified across all five | Task 105 |
| only 2019's SMAP year has missing days | **wrong, and the check was too weak** — a presence-only survey missed that 2020 loses 3 *valid* days to a `path_template` bug (Task 106). One 2020 file is also genuinely truncated. Read-level integrity, not file count, is the check that matters | Task 106 |
| FY-3 whole-year at `T = 365` needs 22.3 GB, so quarter slices and merging are required | **wrong, upward** — measured across all 8 whole years at 11 041 – 19 622 MB, so the worst year is 12% under the model and the best is 50% under. Whole-year converts work fine, take ~2.0 h each, and avoid the ~6 thin days per year that quarter-merging costs. The quarter's `T = 90` peak had matched the model to 0.6%, which is exactly why the extrapolation was trusted | Task 85 |

### Four ways this page has already been wrong

Recorded because both were comfortable mistakes, and both were caught
only by going back to the measurement rather than reasoning about it.
1. **A sampling observation was reported as a peak.** The 2018 run was
   observed at 9 392 MB *resident, mid-run, after the read phase* — and
   that figure was written up as the year's peak before the self-report
   existed. The actual peak is the read phase, at roughly 2.5× that.
   Prefer the child's own `PEAK_RSS_MB` over a number sampled by an
   observer, which is the entire reason the self-report method exists.
2. **A speedup was claimed and then refuted by the same measurement that
   seemed to support it.** Parallel hashing first measured at 24× —
   because the first run had warmed the drive. Re-measured with disjoint
   file sets it was **1.0×**, and the code was removed. The contaminated
   run was not a fluke: it was faster in the direction the change was
   supposed to help, which is exactly when a measurement is most likely
   to be believed.
3. **A data-quality survey was run at the wrong depth, and its clean
   result was trusted.** "2019 has 33 missing days" came from counting
   files per day directory. Re-run at read level, the same survey said
   2020 was clean — while 2020 was in fact dropping 3 valid days to a
   `path_template` bug and carrying 1 truncated file. A presence check
   cannot see corruption and cannot see a lookup that silently returns
   nothing; both need an actual read.
4. **A one-sample measurement was generalised into a model.** The 23.8 GB
   SMAP peak came from a single year and was presented as the `T = 365`
   prediction. Five years later, all five exceed it, and the largest
   belongs to the year with the fewest timesteps — so the linear fit is
   not merely imprecise, the quantity it fits is not a function of `T`
   alone. Building a second sample was the only way to find that out.
