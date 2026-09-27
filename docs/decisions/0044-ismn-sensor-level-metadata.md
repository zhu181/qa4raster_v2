---
status: ACCEPTED
date: 2026-09-27
source-of-truth: specs/SPEC-convert.md § Resolved Decisions #12 and rev I; specs/SPEC-analysis-reader.md § Resolved Decisions #6
---

# ADR-0044: the ISMN sidecar identifies the sensor, not the station

## Context

ISMN data is layered **network → station → sensor**. The raw
`data_separate_files_header_*` export has one directory per network, one
per station beneath it, and inside that **one `.stm` file per sensor**.
The filename *is* the identity:

```
<net>_<net>_<station>_<var>_<depth_from>_<depth_to>_<instrument>_<date1>_<date2>.stm
```

parsed strictly as nine `_`-separated parts
(`readers/schema_ismn.py:71-73`). A station with two sensors at the same
depth band but different instruments gets two files; so does a station
with one sensor spanning two depth bands — `COSMOS/Fox` carries both
`…_sm_0.000000_0.170000_Cosmic-ray-Probe_…` and
`…_sm_0.000000_0.440000_Cosmic-ray-Probe_…`.

**The unit of validation is the sensor**, so this is the level the output
must preserve.

### The data path is already sensor-level

Two things already hold, and it is worth being explicit because the
obvious reading of "move ISMN to sensor level" would be to rewrite them:

1. `SensorId` (`readers/schema_ismn.py:35-57`) carries every field the
   filename encodes — `network`, `station`, `variable`,
   `variable_short_name`, `depth_from`, `depth_to`, `instrument`, `gpi` —
   plus a `key` property composing the full six-field identity.
2. `IsmnStmReader.grid()` (`readers/ismn_stm.py:149-173`) walks the
   files and appends `stable_gpi(stm_path)` **once per `.stm` file**
   (`:169`). The N axis is therefore *already* one entry per sensor, and
   Resolved Decision #8's "no mean, no collapse" contract already holds.
   Multiple sensors of one station already keep distinct N entries.

No `align` change is required either. Sensors of one station share
coordinates, so `land_pixel_id` is many-to-one — but
`src/next_qa4raster/align/_spatial_join.py:52-56` documents that case
explicitly: *"when several entries of `ref_ids` share an id they all
resolve to that same column, which is what keeps two stations on one 9 km
pixel from collapsing."*

### The gap is the metadata sidecar

The reader keeps only a three-field subset of each `SensorId`:

```python
# readers/ismn_stm.py:281-285
station_meta[gpi] = (
    sensor_id.network,
    float(header.depth_from),
    sensor_id.station,
)
```

typed `dict[int, tuple[str, float, str]]` (`:264`), which
`_station_rows` (`:390`) flattens into the positional
`ISMN_STATIONS_COLUMNS` layout (`writer.py`):

```python
["land_pixel_id", "network", "depth_m", "station_id",
 "lat", "lon", "original_timestamp_index"]
```

`depth_to` and `instrument` are **dropped between `grid()` and the
sidecar**. `depth_m` holds `depth_from` — `_station_rows`' own docstring
says so ("the sensor's `depth_from`").

The result: two sensors of one station in the same depth band but with
different instruments are **indistinguishable in the output**. Their N
columns carry different series and their sidecar rows are byte-identical.
A sensor-level analysis cannot tell them apart, and cannot group by
instrument — a distinction the field routinely cares about, since
`Cosmic-ray-Probe`, `Theta-Probe` and capacitance sensors have different
footprints and different depth semantics.

Separately, every ISMN store built so far carries
`reader_options.network_filter: ["COSMOS"]` — 56 sensors out of roughly
7 800 in the archive (87 networks, ~3 278 station directories; ~3 000
sensors fall in 2010–2024). That is a configuration limit, not a code
limit.

## Decision

**Give `.q4r/ismn_stations.json` a complete, correctly-named sensor
identity, and widen the network filter in configuration rather than
code.**

- **`.q4r/ismn_stations.json` moves to a grouped nine-column layout:**

  ```
  [land_pixel_id, network, depth_from, depth_to, sensor_type,
   station_id, lat, lon, original_timestamp_index]
  ```

- **`depth_m` is renamed to `depth_from`.** The old name *held*
  `depth_from` without saying so — `_station_rows`' docstring had to
  explain it, which is the tell. Beside a `depth_to` column the omission
  becomes an active trap: a reader has no way to know which end of the
  band `depth_m` means. The new names mirror `SensorId.depth_from` and
  `SensorId.depth_to` exactly, so the sidecar and the code share one
  vocabulary instead of two.
- **The depth pair is grouped, not appended.** Appending would have kept
  positional offsets for the original seven columns — but the rename
  already breaks every consumer selecting `depth_m`, and a consumer
  reading by position breaks either way. With no compatibility left to
  buy, the readable grouping costs nothing further.
- **`sensor_type` carries the filename's instrument token**
  (`SensorId.instrument` — e.g. `Cosmic-ray-Probe`). It is deliberately
  *not* named `instrument`: this column is user-facing, analysts group by
  it, and "sensor type" is the domain term. It is the one column name
  that does not mirror `SensorId`, and the mapping is recorded here so
  the divergence is intentional rather than drift.
- `station_meta` widens from a 3-tuple to a 5-tuple carrying `depth_to`
  and `instrument`; `ISMN_STATIONS_COLUMNS` goes from 7 entries to 9, and
  the `len(...) != 7` layout guard in `_station_rows` moves to 9.
- **The sidecar filename stays `ismn_stations.json`.** Renaming it to
  `ismn_sensors.json` would break every existing consumer of a path that
  `SPEC-convert.md` documents as a contract, for a naming gain that the
  new columns already deliver semantically.
- **Widening past COSMOS is `reader_options.network_filter`, not a code
  change.** Dropping it admits all 87 networks through the identical,
  already-tested discovery path.

## Alternatives considered

### Keep `depth_m` and only append the two new columns

- Pros: nothing that works today breaks. A consumer selecting
  `"depth_m"` keeps working, and appending leaves every positional offset
  intact.
- Cons: the column would keep a name that does not say what it holds.
  Alone, `depth_m` was merely vague; **beside `depth_to` it becomes
  actively misleading**, reading as an upper bound, a midpoint or a
  thickness — none of which it is. Preserving the old name would mean
  preserving a misunderstanding that this very change introduces.
- **Rejected by the user.** The break is loud — a failed column lookup,
  not a silent wrong value — which is the failure mode worth having.

### Rename to `depth_from_m` / `depth_to_m`

- Pros: retains a unit suffix, matching the repo's habit elsewhere
  (e.g. `composite_window_hours`); unambiguous about units.
- Cons: `SensorId` already spells these `depth_from` and `depth_to` with
  no suffix, so a suffixed form creates a *third* vocabulary — filename
  tokens, `SensorId` fields, sidecar columns — where the point was to
  collapse two into one.
- Rejected in favour of mirroring `SensorId` exactly.

### Rename in place and append `depth_to`, rather than grouping the pair

- Pros: preserves positional offsets for the five columns after the
  renamed one (`station_id`, `lat`, `lon`, `original_timestamp_index`),
  which matters for a consumer reading rows positionally.
- Cons: `depth_from` and `depth_to` end up at opposite ends of a
  nine-element row, which is worse to read and easier to mis-index later.
  The rename already breaks name-based consumers, and positional
  consumers break regardless of which slot `depth_to` occupies — so the
  preserved offsets buy nothing real.
- Rejected: with compatibility already forfeit, the readable layout wins.

### Add a composed `sensor_id` string (e.g. `network:station:from:to:instr`)

- Pros: one unambiguous key; trivially usable as a groupby key; no
  ambiguity about which fields participate in identity.
- Cons: it duplicates information already present in the columns,
  introduces a parsing contract (delimiter, escaping, float formatting)
  that nothing else in the sidecar has, and `SensorId.key` already
  defines the identity in code — a string form would need to stay in
  sync with it.
- Rejected: the two structured columns carry the same information with no
  new contract.

### Write a separate `.q4r/ismn_sensors.json` and leave the old file alone

- Pros: strictly non-breaking; old consumers keep working untouched.
- Cons: two files describing the same N axis, which will drift. Every
  consumer then needs to know which one to join against, and a
  half-populated pair is worse than one widened file.
- Rejected: one sidecar per N axis is the contract worth preserving.

### Serialise the whole `SensorId` per row as JSON objects

- Pros: complete fidelity — `variable`, `variable_short_name` and `gpi`
  included; nothing to add next time.
- Cons: changes the row type from positional arrays to objects, which is
  a much larger format break, and duplicates `gpi`, which the zarr root
  already carries as its own array.
- Rejected: disproportionate. If more fields are needed later, append
  more columns.

### Change the N axis or its ordering

- Pros: none identified — a "sensor-level" axis was the apparent
  requirement.
- Cons: it is already per-sensor (`grid()`); changing it would break the
  rev-D #8 parallel-array contract for no behavioural gain.
- Rejected: **not needed.** This ADR's whole point is that the axis is
  correct and only the sidecar was lossy.

## Consequences

- Positive: **a sensor is fully identified in the output.** `network` +
  `station_id` + `depth_from` + `depth_to` + `sensor_type` reconstruct
  `SensorId.key` from the sidecar alone, so downstream analysis can group
  by instrument or by depth band without re-reading raw `.stm` files —
  which is the stated requirement.
- Positive: **the change is small.** One renamed column, two added, one
  widened tuple, one guard constant. No zarr schema change, no N-axis
  change, no `align` change, no Rust change, no new public Python
  surface.
- Positive: widening to all networks is a config edit, so the ~3 000
  in-window sensors arrive through a path that is already exercised by
  every existing ISMN test.
- Negative: **every existing ISMN store is invalidated.** `N` moves from
  56 to however many sensors `grid()` discovers — several thousand — and
  the land-pixel set grows with them. No ISMN figure produced before this
  ADR is comparable to one produced after, and the sidecar alone cannot
  bridge them.
- Negative: **the sidecar gets larger**, in rows and in width, and it is
  loaded as JSON. At ~3 000 rows this is negligible, but it is no longer
  a file anyone should expect to read by eye in a text editor.
- Negative: **the sidecar change is breaking, not additive.** `depth_m`
  is gone and the columns after it have moved. Any consumer selecting
  `"depth_m"` by name, or reading the row positionally, must be updated —
  including `SPEC-analysis-reader.md`'s documented re-bucketing on
  sidecar keys. It fails loudly at the lookup, which is why the break was
  judged acceptable, but it is a break.
- Negative: **there is no migration path.** A pre-change
  `ismn_stations.json` cannot be upgraded in place in any useful sense,
  because the N axis it describes is itself superseded (see below) —
  `depth_m` → `depth_from` renaming would be a pointless exercise on a
  sidecar whose sensor set is already wrong.
- Negative: `sensor_type` is the raw filename token, so its vocabulary is
  whatever ISMN wrote — `Cosmic-ray-Probe`, and so on. It is **not** a
  controlled vocabulary and this ADR does not make it one; grouping by it
  means grouping by raw string. The name is also the one column that does
  not mirror `SensorId` (which calls it `instrument`).
- Watch for: the identity of a "sensor" is the **file**, not the tuple.
  Two files with an identical
  `(network, station, variable, depth_from, depth_to, instrument)` key
  would be two rows with identical metadata and different `gpi` — the
  appended columns do not disambiguate that case, and `gpi` remains the
  only true key. Do not treat the metadata columns as a primary key.
- Watch for: `_station_rows`' `len(ISMN_STATIONS_COLUMNS) != 7` guard is
  a deliberate tripwire. It must be updated to 9 in the same change as
  the column list, or the reader raises on every ISMN convert.
- Watch for: this is metadata only. The **quality** filter
  (ADR-0042) still drops non-`G` rows before the pivot, so a sensor
  present in the sidecar may still have all-NaN data and
  `original_timestamp_index = -1`. Widening the network filter increases
  the number of such rows, because coverage varies enormously across
  networks.

- **This decision deliberately does not stop at `convert`.**
  `SPEC-analysis-reader.md` documents a public
  `aggregate_by_station(...)` / `aggregate_by_network(...)` surface and
  the bucketing keys behind them. Left alone, its
  `(land_pixel_id, network, depth_m, station_id)` key would **group two
  distinct sensors of one station into a single aggregate** —
  breaching the "no mean, no collapse" principle at the analysis layer
  immediately after `convert` had carefully preserved it. That spec
  therefore carries a matching revision in the same change (its
  Resolved Decision #6): the parameters become `depth_from=` /
  `depth_to=` / `sensor_type=`, the keys widen to the full sensor
  identity, and the network-level count column becomes `n_sensors`.
  Because this alters a documented public Python surface it is an
  AGENTS.md "Ask first" item, and was put to the user and approved
  before being made.
- Watch for: the analysis-layer method **names** are unchanged
  (`aggregate_by_station`, `aggregate_by_network`) even though each row
  is now one sensor. The grouping key, not the name, is the contract;
  renaming was judged a larger break than the accuracy gain justified.
  Treat the names as historical.
- Watch for: `n_stations` in `convert`'s sidecar still counts sensors,
  not stations. Left unchanged in rev I to avoid widening the break; it
  is a candidate for the same treatment. The *analysis* layer's count
  column was renamed to `n_sensors` because it is computed per result
  and had no compatibility to preserve.

## Cross-references

- `specs/SPEC-convert.md` § Resolved Decisions #12, and rev I
- `specs/SPEC-convert.md` § `.q4r/ismn_stations.json` — the column
  contract
- `specs/SPEC-analysis-reader.md` § Resolved Decisions #6 and its
  Changelog entry per this ADR — the analysis-layer half of the same
  decision
- `src/next_qa4raster/reader.py` — `ISMN_STATIONS_COLUMNS`,
  `_STATION_INDEX`, `_NETWORK_INDEX`, `_DEPTH_POS`, and the
  `aggregate_by_*` signatures that must follow the spec
- `docs/intent/full-archive-validation-campaign.md` — the campaign that
  requires sensor-level metadata
- `tools/convert/src/next_qa4raster_convert/readers/schema_ismn.py:35-73`
  — `SensorId` and the filename parser
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py:149-173`
  (`grid()`, already per-sensor), `:264` and `:281-285` (`station_meta`,
  the lossy tuple), `:390` (`_station_rows`)
- `tools/convert/src/next_qa4raster_convert/writer.py` —
  `ISMN_STATIONS_COLUMNS`
- `src/next_qa4raster/align/_spatial_join.py:52-56` — the many-to-one
  reference-id case that needs no change
- `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`
  #8 — the flat `(T, N)` ISMN contract and the parallel sidecar rows
- `docs/decisions/0042-ismn-convert-quality-g-only.md` — the quality
  filter that acts on the same series
