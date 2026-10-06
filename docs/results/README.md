# `F:/DATA/zarr/results/` — what is here, and what may go

**Nothing in this directory is organised by folder.** There is one flat root of
54 directories accumulated across four campaigns, three of them with dangling
provenance. This file and [`results-registry.json`](results-registry.json) are
the index; both are regenerated, not hand-maintained.

```powershell
python scripts/scan_results.py          # rebuild the registry
```

The registry records, per directory: size, array count, which metric families
it carries, the `run.json` headline counts, its provenance pointers and whether
they still resolve, a content hash, a `status`, and a `removable` flag.

## Current shape

| status | n | size | what |
|---|---|---|---|
| `current` | 43 | 520.7 MB | the live record. **Not removable** — see below |
| `intermediate` | 5 | 483.5 MB | `*_qa_aligned/` pair-aligned scratch from the shape-2 runs |
| `quarantine` | 1 | 11.5 MB | the 5 pre-migration baselines, awaiting a removal decision |
| `legacy-pre-align` | 4 | 0.1 MB | n=56 stores from before the align fix (ADR-0036) |
| `empty` | 1 | 0 | `datasets/` |

**Why 43 of 54 are not removable.** The NSMC, FY-3 and satellite input stores
were built from raw granules that have since been retired
(`F:/DATA/数据集`, `F:/DATA/验证数据`, `F:/DATA/smap` — all gone). Those result
stores are not a cache of something rebuildable; they are the only copy of
those runs that will ever exist. "It is a large directory of old results" is
the wrong reading of this root. See [`presets/DEVICE-SPECIFIC.md`](../../presets/DEVICE-SPECIFIC.md).

## The pre-migration quarantine

On 2026-10-06 the 5 pre-migration shape-2 stores were **moved, not deleted**:

```
F:\DATA\zarr\results\_quarantine\pre-migration\
  ismn_vs_nsmc_smap_201{7,8,9}.zarr   ismn_vs_nsmc_smap_202{0,1}.zarr
  REMOVAL-MANIFEST.json
```

They are the only surviving output of the retired `F:/DATA/zarr/smap_spl3smpe_*`
pipeline, so before anything moved their full content was frozen per array —
SHA-256, shape, dtype, and min/median/max for every floating array — into
[`pre-migration-baseline-freeze.json`](pre-migration-baseline-freeze.json).

### What the freeze preserved

The migration audit's claims were only checkable against these stores. The
freeze settles them, and the result is sharper than the first report:

| year | shared arrays | bit-identical | what differs |
|---|---|---|---|
| 2017 | 13 | **13 / 13** | nothing; the baseline predates tcol, so the re-run *adds* 22 arrays |
| 2018 | 35 | **35 / 35** | nothing |
| 2019 | 35 | **35 / 35** | nothing |
| 2020 | 35 | 18 / 35 | 17 arrays: every `comparison_01` (SMAP) metric, plus all tcol and stability arrays |
| 2021 | 35 | **35 / 35** | nothing |

Two corrections to the record, both from this freeze:

1. The audit reported "9 of 10 pairwise rows are bit-identical". In fact
   **2018, 2019 and 2021 are bit-identical in their entirety** — all 35 arrays
   each, tcol included. The weaker figure understated the result.
2. 2020's difference is **not one row**. It is 17 arrays, and the split is
   diagnostic: `comparison_00` (NSMC) is bit-identical, while `comparison_01`
   (SMAP) and everything derived from it differs. That is exactly what a
   SMAP-input problem looks like and rules out an alignment cause —
   independently confirming the four missing days
   (2020-01-04, 2020-08-29, 2020-09-09, 2020-09-16) were the old store's, not
   the new pipeline's.

### Removing them, when you decide to

The guards run in this order, and the first one aborts the run:

1. **`scripts/freeze_baselines.py --verify`** re-reads every quarantined store
   and confirms it still matches the freeze. A digest mismatch means the store
   changed after the freeze, and the freeze is stale.
2. **The 10 `campaign-inventory.json` rows** that cite the baselines already
   carry `store_status`, `store_path` and `content_frozen_in`, so the record
   follows the stores to the quarantine. If you delete them, the rows stay
   valid as history — the numbers in them are the measured values, and the
   freeze keeps them re-checkable.

Then, to delete:

```powershell
Remove-Item -Recurse -Force F:\DATA\zarr\results\_quarantine
python scripts/scan_results.py          # registry reflects the removal
```

To restore instead, move each `quarantine_path` back to its `original_path`
from `REMOVAL-MANIFEST.json` — both paths are recorded per store, along with
the content hash the move was verified against.

**11.5 MB.** That is the entire cost of holding them, against the cost of
losing the only surviving record of the retired pipeline.

## Also candidates, deliberately not acted on

Found during the scan, not touched, because each is your call:

- **4 `legacy-pre-align` stores** (`fy3_all_vs_ismn`, `fy3b_vs_ismn`,
  `smap_fy3b_vs_ismn`, `smap_vs_ismn`) — all n=56, all predating the align fix
  that produced the n=8079 runs. Total 0.1 MB, so removing them buys nothing
  measurable. Note `fy3b_vs_ismn.zarr` is the documented output of
  `examples/from_F_DATA/validate_fy3b_ismn.json`.
- **`datasets/`** — empty.
- **5 `*_qa_aligned/` intermediates, 483.5 MB** — half the directory. Pair-
  aligned scratch consumed during the shape-2 runs. They are *not* free to
  remove: the `_qa` stores' provenance pointers resolve into them, and
  `aggregate_by_station` walks that chain (see the resolver bug below). They
  are also rebuildable from inputs that still exist, unlike the result stores
  themselves.

## Two things the scan exposed

**47 of 54 stores have dangling provenance.** Their `.q4r/inherits-from/`
pointers name an `_aligned` directory that has been deleted, so the chain back
to the input stores is broken. Only the 5 `_qa` shape-2 stores have an intact
chain. Consequence: `aggregate_by_station` / `aggregate_by_network` cannot work
for those 47, for a different reason than the bug below.

**`aggregate_by_station` could not work for an ISMN-as-reference config —
now fixed.** `src/next_qa4raster/analysis/reader.py` followed only
`comparison.txt` at hop 2, but `ismn_stations.json` hangs off `reference.txt`
— the ISMN reference. It therefore resolved only when ISMN was the
*comparison* (`nsmc_vs_ismn_*`) and failed for every shape-2 store.

The spec mandated the single pointer, so the code was faithful to a rule that
contradicted ADR-0032's own wording ("the nearest zarr that actually carries
the table… path-shape-agnostic"). Both pointer names are now tried, with
`comparison.txt` first so existing chains resolve identically. All five
campaign stores aggregate: 8079 sensor rows, 6137 network rows each, table
found in `ismn_2010_2024.zarr` in every case.

It survived a green test suite because **every** ISMN fixture put the table on
the `comparison.txt` side — the fixture encoded the same assumption the code
did. The fixture builder now takes `table_on=` to produce both shapes.

Note that 47 of the 54 stores still cannot aggregate, for the unrelated
dangling-provenance reason above.

## Reading the results

`ResultReader` is the surface; there is no CLI for it.

```python
from pathlib import Path
from next_qa4raster.analysis import ResultReader

r = ResultReader(Path(r"F:\DATA\zarr\results\ismn_vs_nsmc_smap_2018_qa.zarr"), None)

r.as_numpy("pearson_r", 0)     # (8079,) NSMC vs ISMN
r.as_numpy("tcol_snr")         # (8079, 3) -> [ismn, nsmc, smap]
r.as_xarray()                  # dims pixel x combination x metric, + lat/lon
r.aggregate_by_station("pearson_r")    # per sensor: 8079 rows, index = full identity
r.aggregate_by_network("pearson_r")    # per (pixel, network, depth, sensor): 6137
(r._output_zarr / ".q4r" / "run.json").read_text()   # headline counts
```

Both `aggregate_by_*` methods keep `land_pixel_id` in their index, so they
**label rather than collapse** — one observation per sensor. The final rollup
is yours:

```python
flat = r.aggregate_by_network("pearson_r").reset_index().dropna(subset=["mean"])
flat.groupby("network")["mean"].agg(n_sensors="count", median="median").sort_values(
    "median", ascending=False
)
```

In 2018 that is 43 networks: VDS +0.855, PTSMN +0.831, FLUXNET-AMERIFLUX +0.812
at the top; SNOTEL +0.065 and NVE -0.112 at the bottom. Only 2212 of 8079
sensors produced a scorable pair, so the per-network sample sizes vary from 1
to 506 — read `n_sensors` alongside `median`.

`ResultReader(path, None)` is fine for the metric path — those reads never
touch the summary. `aggregate_by_pixel` and `to_netcdf` do need a real
`NativeRunSummary`, which only exists inside `run_validation`; there is no
loader from disk yet.
