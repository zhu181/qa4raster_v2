# Full-archive validation campaign — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by the user on
> 2026-09-27. This document records **why** and **what**, not **how** —
> implementation details belong in the specs and ADRs.
>
> Related: [`next-qa4raster.md`](next-qa4raster.md) (the library's own
> intent). This document covers one workstream on top of it.

## Outcome

Four fixed, full-global validation shapes run to completion on a single
32 GB / 8-core workstation at moderate speed, producing metrics per land
pixel (satellite × satellite) or per ISMN **sensor** (ISMN shapes), with
full per-sensor metadata retained so separate analysis can work from the
result without re-reading raw ISMN files.

| # | Shape | Window |
|---|---|---|
| ① | NSMC × ISMN | 2010–2024 |
| ② | NSMC × ISMN + SMAP | 2017–2021 |
| ③ | NSMC × SMAP | 2017–2021 |
| ④ | FY-3B × ISMN | 2011–2018 (full calendar years only) |
| ④ | FY-3C × ISMN | 2014–2019 (full calendar years only) |
| ④ | FY-3D × ISMN | 2018–2023 (full calendar years only) |

"Full years only" drops partial years at each product's archive
boundaries: FY-3B spans 2010-11-11 .. 2019-08-19, FY-3C 2013-09-29 ..
2020-02-04, FY-3D 2018-01-01 .. 2024-11-04.

## User

The author, on the same Windows workstation as the library itself
(`F:/DATA`). The campaign is the reason the library exists — the metrics
are only interesting once they are computed over enough years and enough
of the globe to be a validation product rather than a wiring check.

## Why now

The pipeline works end-to-end today, but two stages hold an entire
`(T, N)` array in memory — `convert`'s readers and `align`'s writer — and
`convert` has neither an append mode nor a merge step. The result is that
spanning an archive is impossible regardless of how much disk is
available. That memory ceiling, not the metric code, is what blocks the
campaign.

Measured on this machine (`peak ≈ intercept + slope × T` MB, for
`N = 1 608 531` land pixels):

| product | model | peak at `T = 365` |
|---|---|---|
| NSMC (`envi_bsq`) | `936 + 74.2·T` | 28.0 GB |
| FY-3 (`geotiff_strip`) | `397 + 62.7·T` | 23.3 GB |
| SMAP (`hdf5_smap`) | `539 + 132.6·T` | 48.9 GB |

> **Correction (Task 104, 2026-09-30).** The SMAP row does not hold at
> `T = 365`: a full SMAP year **does** convert and publish on this
> machine, so "shape ② covers 2017 only" is superseded. The `T = 5`
> prediction is accurate to 0.4%, so the fit itself is sound — it is
> the extrapolation to a year that fails, because the cost at `T = 365`
> is the pair of dense output arrays rather than anything that keeps
> growing per day. What actually bounds a full SMAP year is wall time,
> ~1.8 h, of which ~95 min is provenance hashing 246 GB of HDF5.
> Measurements and the full corrections log:
> [`docs/performance-envelope.md`](../performance-envelope.md). The
> NSMC and FY-3 rows stand.

Against ~25 GB usable, so a plain *yearly* NSMC or SMAP convert does not
fit. Yearly **validation** does: a satellite × satellite `align` is
`(365, N)·9 B ≈ 5.3 GB`, and every ISMN-referenced `align` is
`(T_year, N_ISMN)` — roughly 0.24 GB.

## What changed the design

Three findings from the interview reshaped the plan:

1. **The ISMN reference was too narrow.** The store behind every ISMN
   shape used `network_filter: ["COSMOS"]` — 56 stations ending
   2020-03-29. The raw archive holds **87 networks** and ~3 278 station
   directories. Widening to all networks is what makes 2010–2024 real.
2. **ISMN is layered network → station → sensor, and the sensor is the
   unit.** ~7 800 sensors exist, ~3 000 fall in the campaign window.
   Each `.stm` file *is* a sensor, and its filename encodes the identity:
   `{network}_{network}_{station}_sm_{depth_from}_{depth_to}_{sensor_type}_{start}_{end}.stm`.
   Validation and metadata are to be produced at that level.
3. **Yearly-sliced validation is acceptable** for the ISMN shapes. That
   removes any need to stream `align`.

## Success

- Every year of every shape produces a result store.
- A merged yearly store is **indistinguishable to `align`/`validate`**
  from a one-shot convert of the same window — same layout, same
  sidecars, same grid identity.
- ISMN shapes yield **one row per sensor**, carrying `network`,
  `station_id`, depth band, sensor type, `lat`, `lon` and
  `land_pixel_id`.
- Satellite × satellite shapes yield one value per land pixel.
- The whole campaign runs on this workstation without swapping.

## Constraint

32 GB RAM, 8 cores. Convert's full-archive buffers are the binding limit,
not disk (`F:` has ~1 244 GB free) and not time.

The chosen approach: **convert in ~90-day slices, then merge slices along
the time axis into one yearly store.** Readers stay untouched and tested;
the slices are the unit of 8-way parallelism, which is where "moderate
speed" comes from. Rejected alternative: streaming/chunked readers that
write chunk-by-chunk and need no merge — simpler end state, but a
refactor of every reader, and it serialises each product's multi-year
convert into one process.

## Out of scope

- Streaming or chunked convert **readers** (merge replaces them).
- Changes to the align algorithm beyond tolerating a many-to-one
  `land_pixel_id` relationship.
- Any new metric.
- ISMN filtering beyond quality-`G` and the 0–0.2 m depth band.
- A cluster / distributed execution model. One machine.

## Consequences worth naming

- **Sensor-level identity makes `land_pixel_id` many-to-one.** Sensors of
  one station share coordinates. COSMOS already had 56 rows collapsing to
  51 unique pixels; at sensor level and 87 networks this becomes the norm,
  not an edge case.
- **The ISMN metadata schema changes shape.** The sidecar currently
  carries station-level rows; it becomes sensor-level. Both the sidecar
  and the "one row per …" result semantics move, so a downstream consumer
  written against station rows will read the wrong thing rather than fail
  loudly.
- **Recently-converted ISMN stores are invalidated** — widening the
  network filter and changing the identity unit both change `N` and the
  land-pixel set.
- **Convert stores built before the change are unaffected** for the
  raster products; only ISMN stores are invalidated.
- Shape ③ (NSMC × SMAP) needs **only** the merge capability — no ISMN
  work at all — which makes it the natural first proof of the merge
  contract.
