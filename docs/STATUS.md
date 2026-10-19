# Status — `next_qa4raster`

> Single-page snapshot of where the project sits at this commit.
> For open work, see [`.scratch/open-work/spec.md`](../.scratch/open-work/spec.md)
> (18 tickets). For the full task history, see `tasks/todo.md`. For release
> notes, see `CHANGELOG.md`. For design rationale, see `docs/decisions/`.

## ✅ The data situation, settled by measurement (2026-10-19)

`F:` was unattached on 2026-10-17 and re-attached on 2026-10-19.
`F:\DATA` was then enumerated directly. **This resolves a contradiction this
file previously flagged rather than adjudicated.**

| Path | Size | What it is |
|---|---:|---|
| `archive/` | 51.98 GB | **48 published slices** — nsmc 23, fy3b 10, fy3c 8, fy3d 7 |
| `zarr/` | 102.29 GB | the converted stores |
| `smap_qa_stores/` | 15.66 GB | 20 quarterly + 5 yearly + 1 static |
| `Data_separate_files_header_…` | 41.38 GB | the ISMN archive |
| ~~`smap/`~~ | — | **absent — SMAP raw is gone** |
| ~~`数据集/`~~ | — | **absent — raw NSMC + FY-3, retired earlier** |

**This file was right; `tasks/todo.md` § Checkpoint I was wrong.** Both were
dated 2026-10-05. Checkpoint I claimed "SMAP's 1 114 GiB of raw granules
**do still exist** on `F:\DATA\smap`". They do not.

Three consequences, all permanent:

1. **Ticket 01** — "spot-verified bit-identical to raw" and "bit-reproducible
   from the same granules" **can no longer be met by any means.** Its other
   four build criteria are verified and met; see the ticket.
2. **Ticket 02** — the raw side of the archive parity comparison is gone.
   This was the last chance to establish NSMC/FY-3 raw parity.
3. **The 15.66 GB of SMAP stores are the only surviving copy of SMAP L3 for
   2017–2021 at this resolution.** `docs/intent/nsmc-paper-figures.md` reads
   them. Treat them as irreplaceable, not "terminal".

The loss was never a decision on 2026-10-19 — it was already a fact. Checkpoint
I's escape clause ("or SMAP's loss is an explicit human decision") was met
**by fact rather than by choice**, and the record should say so.

---

**Snapshot (last full review 2026-10-05; open-work index rebuilt
2026-10-17):** v1 is ready to ship, pending the manual PyPI
trusted-publisher configuration + first tagged release. Phases 1–11 are
complete: `tasks/todo.md` holds **144 task headings**, 135 carrying a
`[DONE]`/`[RESOLVED]` marker, 7 open, 3 unmarked (83, 90, 91 — implemented
per `SPEC-convert.md` revs J/K but never marked, so treat 135 as a floor).
The 18 open items are indexed in [`.scratch/open-work/`](../.scratch/open-work/).

> **Phase 8 is DONE, not "in flight".** `align` rev C (spatial identity
> resolution, ADR-0036) landed and the `examples/from_F_DATA` validate
> presets run — the
> `ValueError: Reference and comparison must share the same lat grid`
> that previously blocked every ISMN point-reference pairing is gone.
> Satellite × ISMN, satellite × satellite pairwise, and triple
> collocation all produce real metrics. There are now **7 convert + 7
> validate** presets in that directory; Tasks 63–64 re-windowed the ones
> Phase 8 unblocked, and Tasks 100/101 re-windowed the rest onto
> growing-season windows with measured non-zero scores (24/56, 26/56,
> 10/56). The 2026-09-25 note saying these presets "fail at the first
> pair" is **obsolete**; this line supersedes it. Design:
> `specs/SPEC-align.md` rev C +
> `docs/decisions/0036-align-spatial-identity-resolution.md`.

> **SMAP was converted and is in the campaign's corner.** 20 quarterly QA
> stores + 5 yearly merges + 1 static store (15.66 GB total, verified
> 2026-10-19) were built from SMAP granules and validated end-to-end (NSMC
> vs SMAP AM/PM, 2017 W01). SMAP is **not** in the `tools/archive` pipeline
> (adding it needs a `hdf5_ease` decoder, a `smap.py` product module, and a
> second grid kind — an "ask first" item per `SPEC-archive.md`). See
> `tasks/review-open-work.md`.
>
> ✅ **Verified directly on 2026-10-19.** All 20 quarterly stores present,
> `float32`, 1 608 531 px, 9 arrays each, 1 793 timesteps. Static store
> complete: 19 arrays, correct dtypes, 99.73 MB uncompressed. **The 33-day
> 2019 gap is preserved exactly** (2019-06-20 … 2019-07-22; every other year
> complete). **Exactly 7 degraded granules** are visible in
> `surface_flag_am`, not smoothed over. The raw they came from is gone, so
> the two *verification* criteria — bit-identity to source, bit-reproducible
> rebuild — can never be met now. Ticket 01.


**Read this before trusting any test count below:** the per-metric
reference package `crates/ref-tests/references/` (import name
`next_qa4raster_refs`) was **not declared in the project's dependency
graph, and its 65 tests were collected by nothing** — not by
`[tool.pytest.ini_options] testpaths`, not by any CI step — and two of
those tests were in fact *failing* until 2026-09-25, having been broken
since they were written. **That is now fixed** (Task 55): the package is
a `dev`-extra dependency with a path source, its suite is in `testpaths`
and in an explicit CI step, and the root `uv run pytest` therefore
collects it (**469** today; 465 before Task 132; 381 at the time of
Task 55, 316 before).
The package had never actually
been installable — its `build-backend` named `hatchling` instead of
`hatchling.build` — which is why it had only ever existed as a
hand-copied tree.

**Next concrete action** (owner): configure the PyPI trusted
publisher for this repo + the `release.yml` workflow + the
`publish-pypi` environment (see
`SPEC-dist.md` § "Versioning and Release" + Task 19
Implementation Notes), then push `v0.0.1-rc.1` as a test
tag.

---

## What this is

`next_qa4raster` is the third-generation soil-moisture
cross-validation library. It supersedes two prior Python
implementations (`local_qa4sm`, `neo_qa4raster`); the third
generation moves the metric kernel + zarr streaming loop into
Rust and keeps config, format conversion, and post-run
analysis in Python. The full intent is in
[`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md);
the architectural decisions are in
[`docs/decisions/`](decisions/README.md); the contracts are in
[`specs/SPEC.md`](../specs/SPEC.md).

## Open work (tracked in `.scratch/open-work/`, re-indexed 2026-10-17)

**18 tickets, `01`-`18`, one file per ticket**, extracted from
`tasks/todo.md` so the frontier is legible without reading a 15 000-line
file. The ledger remains the record of all 144 tasks and their history;
nothing was deleted. Index: [`.scratch/open-work/spec.md`](../.scratch/open-work/spec.md).
Full review with measurements:
[`tasks/review-open-work.md`](../tasks/review-open-work.md).

| # | Was | Ticket | Status |
|---|-----|--------|--------|
| 01 | Task 131 | Build and verify the SMAP QA and static stores | `ready-for-human` — build verified; raw-relative criteria unmeetable |
| 02 | Task 137 | Re-run the Task 116 end-to-end parity check | `ready-for-agent` — raw side now gone, read the ticket first |
| 03 | Task 97 | `VARIABLE_CODES` incomplete vs the real ISMN archive | `ready-for-agent` |
| 04 | Task 141 | Record comparison identity in `run.json` | `needs-triage` — ask-first gate |
| 05 | Task 142 | Rename `tests/analysis_reader/` | `ready-for-agent` |
| 06 | Task 143 | Cross-package CI for the ADR-0050 seam | `ready-for-agent` |
| 07 | Task 102 | NSMC year-by-year disposition | `ready-for-human` |
| 08 | Task 121 | Mid-series gap-years disposition | `ready-for-human` |
| 09 | Task 135 | Canonical `chunk_hint_pixels` per FY-3 | `ready-for-human` |
| 10 | Task 88 | Campaign execution disposition | `ready-for-human` |
| 11 | Checkpoint F | Spike verdict — superseded, close or restate | `ready-for-human` |
| 12 | Checkpoint D | Phase 11 complete — needs 01 | blocked |
| 13 | Checkpoint I | Phase 10 complete — needs 01 | blocked |

Tasks 100 and 101 were **not** migrated: 101 is `[DONE]` and discharged
100's residual `[PENDING]`.

**Two disposition calls are genuinely the owner's**, and both turn on the
same fact — the source no longer exists:

- **Task 102** (ticket 07). All 15 NSMC year stores built, day counts agree
  with `years.csv` (15/15). Two of four criteria unmet: per-year peak RSS is
  recorded for 2010 only, and "matches the source `.img` count" is no
  longer verifiable because the source is retired.
- **Task 121** (ticket 08). The three in-scope years are converted and
  validated, but the task's defining criterion — *"no hole in the middle"* —
  **fails for all three**: each store is still missing exactly the interior
  run the task set out to fill (2021-11-17..18, 2015-05-31..07-10,
  2018-03-25..31). The cause is the source, not the conversion.

**Data-retention decisions (owner-confirmed 2026-10-05).** Two standing
decisions, recorded so they are not re-litigated:

1. **The raw NSMC/FY-3 source (`F:\DATA\数据集`) was retired
   deliberately and the loss is accepted.** Only the derived dense-grid
   archive (~52 GiB, `archive_format_version: 1`) and the converted
   stores survive; the direct-convert presets that named the source are
   permanently dead. **Task 102's "day count matches source" criterion
   can no longer be re-checked** — only store-vs-`years.csv`
   agreement remains.
2. **SMAP will never enter `tools/archive`** — a scope decision, not a
   deferral. ⚠️ **Confirmed 2026-10-19:** the SMAP raw is **gone**
   (`F:\DATA\smap` absent), so the 15.66 GB of SMAP stores are a terminal
   derived artefact with no regeneration path. This file's earlier claim on
   that point was right; `tasks/todo.md` § Checkpoint I contradicted it and
   was wrong. **They are irreplaceable, not disposable** — the paper figures
   read them.

These were **not symmetric** while both raws existed, and the asymmetry
has now partly resolved against SMAP: NSMC/FY-3 lost its raw *with* an
archive as successor, whereas SMAP's raw is gone with **no** successor.
Full write-up: `tasks/review-open-work.md` Finding 1.

## Validation results: shape ② now carries tcol (2026-10-05)

The five `presets/validate/shape2/` presets (ISMN reference vs NSMC +
SMAP, 2017–2021) were pairwise-only. They now run `scope: "all"`, which
adds **triple colocation** and stability alongside the pairwise family.
2018–2021 were re-run and verified: zero negative `tcol_snr`, zero
negative `tcol_err_std`, `beta[0]` exactly `1.0` or `NaN`. The five
previously-documented pairwise medians reproduce to 4 dp, so the
widening is a lossless superset.

**2017 could not be re-run** and is frozen pairwise-only: its SMAP
input, `smap_spl3smpe_2017.zarr`, was overwritten by the Task 131 QA
rebuild into the per-pass AM/PM layout and no longer has an `sm`
variable, and the raw is gone. Details and the path-collision that
caused it: `presets/validate/shape2/README.md`.

> **Superseded 2026-10-06.** The 2017 freeze is **lifted**. The convert
> presets no longer write the yearly namespace, and the 2017 *quarterly*
> QA stores exist, so the yearly store is rebuildable from them. See
> "Validate presets migrated to the SMAP QA store" below.

## Validate presets migrated to the SMAP QA store (2026-10-06)

All thirteen validate presets reading a SMAP comparison now read
`F:/DATA/smap_qa_stores/smap_qa_<year>.zarr` with `variable: "sm_am"`.
The stores they left — `F:/DATA/zarr/smap_spl3smpe_<year>.zarr` — were
built from raw granules that no longer exist, so they could be neither
rebuilt nor re-checked: a second source of truth with no way to audit
it.

`scripts/merge_smap_qa_yearly.py` produces the yearly face of the
quarterly QA family by concatenating each year's four quarters, so the
campaign keeps its annual shape. Five stores built: 2017 T=365, 2018
T=365, 2019 T=332, 2020 T=366, 2021 T=365, ~1.5 GB each. It is a
concatenation, not a conversion — same grid, same arrays, source dtypes
kept.

**Two properties are not negotiable**, and both are tested:

- The pixel axis is verified **bit-for-bit** across quarters. `align`
  joins a point reference to a raster *positionally*, and only on
  bit-identical `lat`/`lon` (`align/writer.py:81`). A merge that
  reordered one pixel would still run and still print numbers, paired
  with the wrong ISMN station.
- Codec and chunk layout are **inherited** from the sources, not
  restated. Restating them wrong cost one build: an uncompressed first
  attempt produced 264 218 chunk files and 7 GB a year against the
  25 158 files and 1.5 GB the sources use.

**AM only**, by decision: it keeps shape ② a three-dataset triple
(ISMN reference, NSMC, SMAP), the shape `tcol` is defined over. A second
`sm_pm` comparison would make it four datasets and silently change which
pair `tcol` decomposes.

**Every recorded SMAP median is now stale** and will move — different
source, different pixel population. The shape ② tcol table is kept as a
labelled pre-migration baseline; the five shape ② years have not been
re-run yet.

## The NSMC/FY-3 half of the migration was blocked — **that is fixed; one step remains**

`F:\DATA\archive` holds 48 published slices covering every NSMC and FY-3
year the campaign uses. This section originally read "**none can feed a
validate run yet**". **Both defects it listed are fixed** (commit
`72ec05f`, ADR-0049):

- `ArchiveReader.grid` built `gpis` over the full 6 480 000-pixel cross
  product but `lons`/`lats` over one axis each, and `select_gpis` zipped
  them with `strict=True` → `ValueError`. Fixed by restating grid selection
  as *by description* — `reader.select(bbox)` solving index ranges
  arithmetically — with `select_gpis` reduced to a one-line adapter.
  `coordinates()` is now the load-bearing path, which is what avoids
  materialising 6 480 000 Python floats per axis. `SPEC-convert.md` rev V.
- `regrid_target_grid` was implemented only in `geo_raster_file`. The
  archive reader now has it, reusing `grids.regrid.bilinear_regrid` rather
  than a second implementation. **Verified bit-identical to the raw path**:
  max abs difference `0.000e+00` over 59 994 finite values, NaN patterns
  included.

Two more surfaced during that work and are also closed: the archive's
coordinates were half a source pixel off (`lat0` is a grid *edge*; a row's
centre is `lat0 + (i + 0.5) * dlat` — this made rev V's bit-parity
requirement unreachable *by construction*, not merely unmet), and two parity
fixtures were **vacuous**: they handed both readers the same coordinate
list, so `test_pixel_metadata_is_identical` compared the archive to itself.

> ✅ **What remains** is one step — ticket **02**: re-run the Task 116
> end-to-end parity check **on a written store**. Every component is
> verified; the whole-pipeline comparison is not. It is on the critical path
> for `docs/intent/nsmc-paper-figures.md` panel 2, and it is blocked on `F:`
> (see the top of this file). If the raw NSMC/FY-3 is genuinely gone, that
> changes what the check can prove — record that as a limitation rather than
> reporting a weaker check as the same one.

NSMC/FY-3 presets therefore still read `F:/DATA/zarr/<prod>_<year>.zarr`.
Those stores work; they are not yet rebuildable from the archive, because
the whole-pipeline check has not been re-run.

> **A result zarr records only which build wrote it.** A kernel fix
> changes code, not stores already on disk, and nothing in the pipeline
> enforced re-running the affected presets — `sat_tcol_2017w01.zarr`
> sat for a day holding the exact negative-SNR defect Task 108 had
> fixed. Check a store's mtime against the fix date before trusting it.

## Presets: SMAP QA tracked, and the yearly-namespace trap closed (2026-10-05)

Two things about the SMAP presets were true and were not written down
anywhere.

**The QA store family's definition was untracked.** The 21 convert
configs that built the 8.03 GiB of SMAP QA stores lived as loose JSON on
`F:\DATA\smap_qa_stores` plus a git-ignored working copy — the only
record of the build, invisible to CI. They are now generated by
`scripts/gen_smap_qa_quarters.py` into `presets/convert/smap_qa/` and
covered by tests.

**Seven convert presets could destroy a store a validate preset reads.**
They wrote the yearly `sm` namespace (`smap_spl3smpe_<year>.zarr`,
eleven validate-preset reads) while providing only the per-pass QA
layout, which has no `sm` array. That is what destroyed 2017; 2018–2021
were one run away. All seven now write `_qa` names outside the yearly
namespace. `tools/convert/tests/test_preset_path_collisions.py` fails if
the pattern returns, for any dataset. The same test found **three
content-conflicting pairs in the FY-3 family** — filed as Task 135, not
fixed, because they describe already-built stores.

> ✅ **Superseded 2026-10-05 by ADR-0048: `presets/` is now TRACKED.** This
> block previously said `presets/` was git-ignored and its contents "not
> durable in git". That is no longer true. The configs carry absolute
> machine paths and dataset ids, but "a path is not a secret" — a scan of
> all 350 files found no credential, token or key, and excluding them made
> a fresh clone fail 20 preset tests while putting 8.03 GiB of build
> definition out of reach of `git clean -xdf`. The tree is tracked on the
> `device-specific-presets` branch, `presets/DEVICE-SPECIFIC.md` states the
> device-specificity in the tree itself, and the collision guard above runs
> in CI. The measurement that motivated it is kept above because it still
> describes a fresh clone on a different machine.


## What ships in v1

All **nine** module specs are approved and implemented. Eight live in this
repository; `analysis-reader` shipped as a separate distribution
(ADR-0050). `preprocess` was added as build order 5/8 by
[ADR-0031](decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md);
`archive` was added later by ADR-0045.

| Module          | Where                                       | Status |
|-----------------|---------------------------------------------|--------|
| `convert`       | `tools/convert/`                             | DONE, **rev V** |
| `archive`       | `tools/archive/`                             | DONE, rev A (ADR-0045) |
| `rust-core`     | `crates/rust-core/`                          | DONE |
| `pyo3-bindings` | `crates/pyo3-bindings/`                      | DONE |
| `align`         | `src/next_qa4raster/align/`                  | DONE, rev C |
| `preprocess`    | `src/next_qa4raster/preprocess/`             | DONE, rev C |
| `ref-tests`     | `crates/ref-tests/` + `crates/ref-tests/python/` | DONE |
| `dist`          | `.github/workflows/{ci,release}.yml`, `scripts/` | DONE |
| `analysis-reader` | **`next_qa4raster_analysis`, external** (`D:/1_Sources/next_qa4raster_analysis`) | DONE — see ADR-0050 |

The analysis reader has **no compiled extension** — its only import of
`_native` is under `if TYPE_CHECKING:` — which is what lets a reader install
it without a Rust toolchain. It depends on this repository's **output**, not
its code. `specs/SPEC-analysis-reader.md` stays in this tree because it
still pins the on-disk contract this repo produces.

Each module's spec lives at `specs/SPEC-<id>.md`; each task
that implemented it is documented in `tasks/todo.md` with
acceptance criteria, verification steps, and implementation
notes; open work is tracked in `.scratch/open-work/issues/`.

## Test posture

**Re-measured 2026-10-17** by `--collect-only` against the current tree.
The previous table (2026-10-05) said **469** root / **545** convert; both are
now stale. The root drop is explained by ADR-0050, which moved the analysis
surface out of this repo.

| Suite                                                | Tests  | Note |
|------------------------------------------------------|--------|------|
| `cargo test --workspace --exclude pyo3-bindings`      | ~160 across binaries | Streaming RSS bounded; `pyo3-bindings` needs the Python DLL on `PATH` (see note below) |
| `pytest tests/`                                       | 257    | align + preprocess + analysis_reader + scripts |
| `pytest tests/align/`                                 | 123    | Includes the rev-C spatial-identity suite |
| `pytest tests/preprocess/`                            | 67     | |
| `pytest tests/analysis_reader/`                       | 47     | **Was 131.** Down 84 after ADR-0050 moved the reader to `next_qa4raster_analysis`; what remains is the config/CLI/pipeline surface that stays here |
| `pytest tests/scripts/`                               | 17     | |
| `pytest tests/test_merge_equivalence.py`              | 3      | |
| `pytest crates/pyo3-bindings/tests/`                  | 43     | One test per public surface element + concurrency smoke + error mapping |
| `pytest crates/ref-tests/python/`                     | 27, no skips | Matching equivalence + schema compat + sparse e2e + pipeline e2e |
| `pytest crates/ref-tests/references/tests/`           | 70     | Per-metric simpler-Python references, wired in by Task 55 |
| `pytest tools/convert/tests/`                         | **684**| **Was 545.** Runs locally: `uv run --directory tools/convert --no-sync pytest tests/` |
| **`uv run pytest` (root, `testpaths`)**               | **397**| 257 + 43 + 27 + 70. This is what CI's pytest steps sum to |

Both figures above are **collection counts**, not pass results — this pass
measured `--collect-only`. Run the suites before quoting a green number.

Local reproducer commands (Windows):

```bash
# Rust
cargo test --workspace --exclude pyo3-bindings
cargo clippy --workspace --exclude pyo3-bindings -D warnings
cargo fmt --all --check

# Python
uv run pytest                                     # 397 tests (CI's set)
uv run pytest tests/                              # 257
uv run pytest tests/align/                        # 123
uv run pytest tests/preprocess/                   # 67
uv run pytest tests/analysis_reader/              # 47
uv run pytest tests/scripts/                      # 17
uv run pytest crates/pyo3-bindings/tests/         # 43
uv run pytest crates/ref-tests/python/            # 27
uv run pytest crates/ref-tests/references/tests/  # 70

# Separate tool with its own venv
uv run --directory tools/convert --no-sync pytest tests/   # 684

# Env-var contract
python scripts/check_env_contract.py
```

`cargo test --workspace` (including `pyo3-bindings`) needs the CPython
runtime DLL on `PATH` on Windows or the lib test binary fails with
`STATUS_DLL_NOT_FOUND`; point `PYO3_PYTHON` and `PATH` at a real
interpreter (the workspace `.venv` is a shim without `python3.dll`
beside it). `--exclude pyo3-bindings` sidesteps it. CI covers the pyo3
surface end-to-end via `maturin-develop` + `python-test`.

## What's pending (manual, owner-side)

Two items are not covered by `cargo test` / `pytest`; both require a
human with credentials:

1. **PyPI trusted-publisher configuration** — one-time setup
   in the PyPI web UI: configure the `next_qa4raster` project
   to accept OIDC tokens from this GitHub repo + the
   `release.yml` workflow + the `publish-pypi` environment.
   See `SPEC-dist.md` § "Versioning and Release" and Task 19
   Implementation Notes. **Failure mode is loud** — the
   `pypa/gh-action-pypi-publish` action raises
   `EnvironmentProtectionRule`-style errors when OIDC isn't
   configured. Per
   [ADR-0007](decisions/0007-trusted-publishing-from-day-one.md).

2. **First tagged release `v0.0.1-rc.1`** — once the trusted
   publisher is configured, push a test tag to verify the
   wheel build + TestPyPI upload + install-smoke step all
   pass end-to-end.

Everything else in the release path is automated. The `tools/convert`
reader-vendoring item that used to be listed here as a third "pending"
entry was no such thing — it was a description of finished work, and
listing it under "requires a human with credentials" was wrong. It is
**done**: the readers are vendored under
`tools/convert/src/next_qa4raster_convert/readers/`
(`synthetic`, `csv_stations`, plus `geo_raster_file` and
`ismn_stm` per [ADR-0034](decisions/0034-vendoring-geo-raster-and-ismn-readers.md)),
`registry.py` raises a friendly error naming
`docs/intent/deprecate-neo_qa4raster.md` for any reader that
was *not* vendored, the end-to-end convert run succeeds with
no `neo_qa4raster` installed, and all **545** tests in that suite
pass locally. (The two CWD-relative example-path failures once
recorded here were fixed by `tasks/todo.md` Task 50.)

## Records items closed 2026-09-25

Two items were filed on 2026-09-25 by the Phase 6 records reconciliation.
Both were resolved the same day; neither blocks the release. The full
write-ups are in `tasks/todo.md`.

1. **Task 55 — wire `crates/ref-tests/references/` into the build and
   CI. DONE.** The `next_qa4raster_refs` package was absent from
   `uv.lock` and from any workspace/path-source declaration, and its 65
   tests were in no `testpaths` and no CI step, so on a clean machine
   nothing installed it and both reference-generation scripts
   (`scripts/build_references.py`,
   `crates/rust-core/tests/generate_expected.py`) could only run where a
   stray unmanaged copy existed. The dependency-graph change was approved
   by the user and applied: `dev`-extra dependency + `[tool.uv.sources]`
   path source, suite added to `testpaths` and to a CI step.
   Two further defects surfaced while doing it and were fixed — the
   package's `build-backend` was `"hatchling"` rather than
   `"hatchling.build"` (it had therefore *never* been installable), and
   its wheel was malformed: the flat `packages = ["."]` layout put
   `__init__.py`, the five ref modules and `tests/` at the wheel *root*,
   so installing it wrote those straight into `site-packages/` — the
   top-level `tests` package among them then shadowed this repo's own
   suite and broke collection. The modules now live in a
   `next_qa4raster_refs/` package directory, the wheel contains only that
   package, the reinstall removed the venv's stray top-level files, and
   an explicit `tests/__init__.py` guards the root suite against any
   future `tests` package. Root suite **316 → 381**.
2. **Task 56 — ADR-0030's pytesmo premise. DONE — classification kept.**
   [ADR-0030](decisions/0030-tcol-err-std-beta-scaling.md) justified the
   tcol per-metric reference on the grounds that pytesmo emits *unscaled*
   `err_std`. Against the pinned pytesmo 0.18.1 that is not true —
   `pytesmo.metrics.tcol.tcol_metrics` ends in
   `return snr, np.sqrt(err_var) * beta, beta`, i.e. it emits the
   *scaled* value. Because `beta[ref_ind] == 1.0`, the distinction is
   unobservable at `ref_ind = 0`, which is the only index the ref
   returns. The decision was to **keep** the tcol rows as "per-metric ref
   + ADR-0030" and correct the ADR's § Context instead, because a genuine
   divergence remains: the ref supplies the scalar `ref_ind = 0`
   projection that pytesmo's 3-vector output cannot. `specs/SCHEMA.md` is
   unchanged; ADR-0030 now carries a § Verification note rather than a
   § Caveat.

## Known limitations

These are documented inline in the relevant spec + ADR; they
are *not* bugs but design decisions worth being aware of:

- **Per-metric cross-language tolerances for Spearman,
  Kendall, MAD** — Rust matches `pytesmo` (the ground truth),
  not `neo_qa4raster` (which has known tie-handling drift).
  See [ADR-0014](decisions/0014-tie-handling-rust-averages-pytorch-does-not.md)
  and `crates/ref-tests/src/tolerance.rs`.
- **`align` does not harmonize units / fill values /
  coordinate transforms** — that's `convert`'s job or a
  future `harmonize` module. See `SPEC-align.md` § "Resolved
  Decisions #3".
- **Stability CIs are not emitted in v1** — see
  [ADR-0013](decisions/0013-bootstrap-ci-tuple-shape.md) and
  `SPEC-rust-core.md` § "Resolved Decisions #6".
- **`pyo3-bindings` `cargo test --lib` needs the Python runtime
  DLL on `PATH` on Windows** — resolved by adding the workspace
  interpreter's directory to `PATH`; CI also covers the surface
  via `maturin-develop` + `python-test`. See `tasks/todo.md`
  Task 15 notes.
- **Real-data SMAP×ISMN fixtures are deferred** — the
  committed ref-tests fixture is a synthetic stand-in
  (`tiny_synthetic.zarr`, `convert_synthetic.zarr`). See
  `tasks/todo.md` Task 14 / 15 Implementation Notes.

## Pointers into the rest of the docs

- **"Why is this project shaped this way?"** —
  [`docs/intent/next-qa4raster.md`](intent/next-qa4raster.md)
  + [`docs/decisions/README.md`](decisions/README.md) (the
  index reads in order 0001 → 0010 for the load-bearing
  decisions).
- **"What does each module do?"** —
  [`specs/SPEC.md`](../specs/SPEC.md) (capability map) +
  `specs/SPEC-<module-id>.md` (per-module contracts).
- **"What's been done?"** — [`tasks/todo.md`](../tasks/todo.md) (the full
  ledger of 144 tasks) + [`tasks/plan.md`](../tasks/plan.md).
- **"What's left to do?"** —
  [`.scratch/open-work/spec.md`](../.scratch/open-work/spec.md) (13
  tickets, the frontier, and what was *not* migrated and why).
- **"How do agents work in this repo?"** —
  [`docs/agents/`](../docs/agents/) (issue tracker, triage labels, domain
  docs) + [`AGENTS.md`](../AGENTS.md) (the operating guide).
- **"What's in this version?"** — [`CHANGELOG.md`](../CHANGELOG.md).
- **"How do I run it?"** — [`README.md`](../README.md) (the
  install + quick-start) + [`examples/README.md`](../examples/README.md)
  (ready-to-edit validate configs).

## Multi-agent collaboration

This repo is worked on by multiple agents in parallel (human
session + delegated subagents). Per `AGENTS.md` § "Multi-agent
collaboration protocol", every agent follows the same hand-off contract.

**The status board for open work is `.scratch/open-work/issues/`** — one
file per ticket, each carrying a `Status:` line
(`needs-triage` / `needs-info` / `ready-for-agent` / `ready-for-human` /
`wontfix`) and a one-line owner tag. `tasks/todo.md` remains the ledger of
record for the 144 historical tasks. See
[`docs/agents/issue-tracker.md`](agents/issue-tracker.md) and
[`docs/agents/triage-labels.md`](agents/triage-labels.md).

`needs-triage` is the one that binds to `AGENTS.md` § "Ask first": a ticket
carrying an undischarged ask-first gate stays `needs-triage` until a human
approves the design. Ticket 04 is the worked example.

⚠️ **A status line is a claim, not a measurement.** Verify before relying
on one — read the store, read the preset, run the suite.
`tasks/review-open-work.md` is the standing audit, and both this file and
the ledger's own header have been wrong about it. The test counts in § Test
posture were re-measured on 2026-10-17 for exactly this reason, and had
drifted by 72 tests.