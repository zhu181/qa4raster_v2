# These presets are device-specific settings

**Everything in this directory describes one machine.** The configs hardcode
absolute paths to that machine's data drives. They are tracked so they
cannot be lost and so CI can check the bindings between them, not so they
can be run somewhere else.

On a different machine, **edit the paths before running anything.** A preset
pointing at a `F:/DATA/...` that does not exist fails with a filesystem
error, not with a message saying "this file is device-specific" — that is
the accepted cost of tracking them, and this file is the only warning you
get. See [ADR-0048](../../docs/decisions/0048-track-presets-as-device-specific-settings.md).

## Nothing here is a template

Every path is absolute and every one was typed by a run on this machine.
There is no env-var indirection, no `${DATA_ROOT}`, no per-user overlay.
Portability is a deliberate follow-up, not something already half-done —
ADR-0048 § Alternatives records why it was not bundled in.

## Which roots are real, and how many presets name them

Measured 2026-10-06 by extracting every path from all 207 JSON configs and
checking each root against the filesystem. The last column is how many
presets reference that root.

| root | what lives there | exists | referenced by |
|---|---|---|---|
| `F:/DATA/zarr/` | yearly per-day `sm`-layout stores, ISMN, results | yes | many |
| `F:/DATA/smap_qa_stores/` | 20 quarterly + 1 static SMAP QA store, plus the 5 yearly merges | yes | 9 (all `validate/`) |
| `F:/DATA/archive/` | 48 published NSMC / FY-3 archive slices | yes | **0** |
| `F:/DATA/Data_separate_files_header_..._20250801/` | ISMN raw, 41.38 GB | yes | 2 (all `convert/`) |
| `tasks/_task131_stores/` under this repo | git-ignored scratch copy of QA build outputs | yes | 6 |
| `F:/DATA/验证数据/` | FY-3 raw granules | **no** | 83 |
| `F:/DATA/数据集/` | NSMC raw granules | **no** | 42 |
| `F:/DATA/smap/` | SMAP raw granules | **no** | 41 |
| `F:/DATA/zarr/ismn_cosmos_full.zarr` | a store three presets expect | **no** | 3 |

**166 of 207 presets name a root that no longer exists.** That is the honest
shape of this tree: it is largely the record of builds that ran against raw
data since retired, which is much of why it is worth versioning at all.

A missing root is not a bug to fix by editing the path — there is nothing at
the other end. The preset's value is as the record of what was built.

`F:/DATA/archive/` is present but referenced by **no** preset. The NSMC/FY-3
half of the 2026-10-06 migration did not happen: the archive reader cannot
produce a 9 km store, so there was nothing to point a preset at yet. See
Task 137.

## Which presets still run

| family | status |
|---|---|
| `validate/shape2/`, `validate/*.json` | **run** against the merged SMAP QA store, variable `sm_am` |
| `validate/smap_qa/` | **run** against the quarterly QA store directly |
| `convert/smap_qa/` | record only — reads the removed SMAP raw |
| `convert/ismn/`, `convert/nsmc/`, `convert/fy3*` | record only — raw retired; NSMC/FY-3 additionally need the archive regrid (Task 137) |
| `archive/`, `slices/`, `merge/` | bounded-window slices of the above |
| `logs/` | run output; the evidence behind the numbers in `docs/campaign-inventory.json` |
| `*.ps1`, `*.py` at this level | driver and probe scripts for the runs that produced the logs |

## What "tracked" does and does not promise

**Does:** these files are versioned, so a change to a binding is a
reviewable commit, and `tools/convert/tests/test_preset_path_collisions.py`
checks in CI that no convert preset writes a store that a validate preset
reads with a variable it does not provide.

**Does not:** nothing here checks that the paths still exist, that the
stores they name are current, or that a preset suits the machine running
it. A tracked preset is a *record*, and a record can be wrong. The table
above is a snapshot dated 2026-10-06, not a live check.

## If you are on another machine

1. Read this file, then `presets/README.md` for what each family is.
2. Work out which roots exist on your machine and what they hold.
3. Edit the `storage_path` / `dataset_zarr` / `output` fields. Do not
   expect a resolution error to tell you which one is wrong.
4. Expect most `convert/` presets to be unrunnable regardless: they read
   raw granules that are gone from this machine too, and SMAP's raw is
   gone everywhere.
