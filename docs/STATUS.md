# Status — `next_qa4raster`

> Single-page snapshot of where the project sits at this commit.
> For task-level progress, see `tasks/todo.md`. For release
> notes, see `CHANGELOG.md`. For design rationale, see
> `docs/decisions/`.

**Snapshot (updated 2026-10-05):** v1 is ready to ship. All **118**
implementation tasks in `tasks/todo.md` are `[DONE]` across Phases 1–11;
four remain open (Tasks 89, 97, 102, 121 — see § Open work) and Task 131
(SMAP store build) is complete pending human review. Test suites pass
locally on Windows; the Linux CI row is owned by the GitHub Actions
matrix. The release workflow (`.github/workflows/release.yml`) is in
place; the only manual owner-side step before the first tag is the PyPI
trusted-publisher configuration.

> **Phase 8 is DONE, not "in flight".** `align` rev C (spatial identity
> resolution, ADR-0036) landed and **all four
> `examples/from_F_DATA` validate presets now run** — the
> `ValueError: Reference and comparison must share the same lat grid`
> that previously blocked every ISMN point-reference pairing is gone.
> Satellite × ISMN, satellite × satellite pairwise, and triple
> collocation all produce real metrics. The 2026-09-25 note saying these
> presets "fail at the first pair" is **obsolete**; this line supersedes
> it. Design: `specs/SPEC-align.md` rev C +
> `docs/decisions/0036-align-spatial-identity-resolution.md`.

> **SMAP is converted and in the campaign's corner.** 20 quarterly QA
> stores (8.03 GiB) + a static store were built from the real 1 114 GiB
> of SMAP granules and validated end-to-end (NSMC vs SMAP AM/PM, 2017
> W01). SMAP is **not yet in the `tools/archive` pipeline** (adding it
> needs a `hdf5_ease` decoder, a `smap.py` product module, and a second
> grid kind — an "ask first" item per `SPEC-archive.md` § 639). See
> `tasks/review-open-work.md`.
>
> ⚠️ **The SMAP raw is gone (observed 2026-10-05).** `F:\DATA\smap` no
> longer exists. The 8.03 GiB of QA stores under `F:\DATA\smap_qa_stores`
> (and the 49 quarterly copies in `tasks/_task131_stores/`) are
> therefore **unregenerable today** — not "unregenerable once the raw is
> removed", which is what the retention note below used to say. This
> also cost the shape ② 2017 campaign year; see
> `presets/validate/shape2/README.md` § "2017 cannot be re-run".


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

## Open work (tracked in `tasks/todo.md`, reviewed and closed out 2026-10-05)

Full review with measurements in
[`tasks/review-open-work.md`](../tasks/review-open-work.md); the
closing dispositions are in its § "Dispositions after the closing pass".

- **Task 89** (campaign summary) — **`[DONE]`**. All eight criteria met;
  suites re-verified green (469 root / 545 convert).
- **Task 97** (`VARIABLE_CODES`) — still `[PENDING]`, genuinely blocked
  on an external reference for `sweq`/`tsf`/`su`. Premise re-measured
  and exact (492/127/73 files).
- **Task 102** (NSMC year-by-year) — **stays `[IN-PROGRESS]`**. All 15
  stores built and each day count agrees with `years.csv` (15/15), but
  two of four criteria are unmet: per-year peak RSS is recorded for 2010
  only, and "matches the source `.img` count" is no longer verifiable
  because the source is retired. Closing it with those caveats is the
  owner's call.
- **Task 121** (mid-series gap years) — **stays `[IN-PROGRESS]`**, and
  for a substantive reason. The three in-scope years are converted and
  validated, but the task's defining criterion — *"no hole in the
  middle"* — **fails for all three**: each store is still missing
  exactly the interior run the task set out to fill (2021-11-17..18,
  2015-05-31..07-10, 2018-03-25..31). The cause is the source, not the
  conversion: the archive itself is short those days, and the raw that
  would supply them is retired. Accept as gap-year conversions, or
  re-scope — owner's call.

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
   deferral. The 8.03 GiB of SMAP stores are a **terminal derived
   artefact**. As of 2026-10-05 this is no longer hypothetical: the raw
   granule directory `F:\DATA\smap` **has been removed**, so the stores
   have no source and no regeneration path *today*. The surviving NSMC
   / FY-3 raw (`F:\DATA\Data_separate_files_header_…`, 41.38 GiB) is a
   different matter — see #1.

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

## The NSMC/FY-3 half of the migration is blocked (2026-10-06)

`F:\DATA\archive` holds 48 published slices covering every NSMC and FY-3
year the campaign uses, and **none can feed a validate run yet**. Filed
as Task 137 rather than fixed here.

- `ArchiveReader.grid` builds `gpis` over the full 6 480 000-pixel cross
  product but `lons`/`lats` over one axis each, and `select_gpis` zips
  them with `strict=True` → `ValueError`. Reproduced by driving the real
  convert CLI. Never caught: the parity script calls
  `reader.coordinates()`, which is correct, and nothing else has run the
  archive through `convert`.
- More fundamentally, `regrid_target_grid` is implemented **only** in
  `geo_raster_file`. Neither `ArchiveReader` nor the converter regrids.
  Even with the first defect fixed, an archive convert emits a 0.1°
  global 6 480 000-pixel store rather than the 1 608 531-pixel M09 land
  grid every validate preset requires. `SPEC-archive.md:404` states the
  regrid remains `convert`'s work and "the archive changes nothing about
  it" — **the code does not match the spec.** Flagged rather than
  silently resolved, per AGENTS.md.

NSMC/FY-3 presets therefore stay on `F:/DATA/zarr/<prod>_<year>.zarr`.
Those stores work; they are simply not yet rebuildable from the archive.
Fixing this is a `pub` surface change either way (Option A extends one
reader, Option B moves shared code and must keep existing outputs
bit-identical), so it needs an owner decision.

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

> ⚠️ **`presets/` is git-ignored** (`.gitignore:74`, deliberately — the
> configs carry absolute machine paths), so none of the above is durable
> in git and CI cannot check it. This is also why the QA build's
> definition was untracked to begin with. Measured while fixing the
> preset tests: a fresh clone has zero presets, and the tracked
> `test_smap_presets.py` was **failing 20 tests** against files that
> were never there. That is now fixed (the list no longer contains
> phantom entries and skips when empty), but the policy question — should
> CI be able to check these presets, and where should the durable copy
> live — is filed as Task 136 and is **not** decided here. Treat the 21
> generated QA presets and the 7 repointed ones as living in this
> working tree only.


## What ships in v1

All **eight** modules in the capability map are implemented and
tested (`preprocess` was added as build order 5/8 by
[ADR-0031](decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md);
the capability map grew from 7 to 8 modules):

| Module          | Where                                       | Status |
|-----------------|---------------------------------------------|--------|
| `rust-core`     | `crates/rust-core/`                          | DONE   |
| `pyo3-bindings` | `crates/pyo3-bindings/`                      | DONE   |
| `convert`       | `tools/convert/`                             | DONE   |
| `align`         | `src/next_qa4raster/align/`                  | DONE   |
| `preprocess`    | `src/next_qa4raster/preprocess/`             | DONE   |
| `analysis-reader` | `src/next_qa4raster/` (analysis, config, pipeline) | DONE   |
| `ref-tests`     | `crates/ref-tests/` + `crates/ref-tests/python/` | DONE   |
| `dist`          | `.github/workflows/{ci,release}.yml`, `scripts/` | DONE   |

Each module's spec lives at `specs/SPEC-<id>.md`; each task
that implemented it is documented in `tasks/todo.md` with
acceptance criteria, verification steps, and implementation
notes.

## Test posture

**Re-measured 2026-10-05 on Windows** against the current tree. The
previous table (2026-09-25) is superseded. `pytest tests/` **includes**
`tests/analysis_reader/` and `tests/scripts/`, so those rows are
subsets, not additions. The root `testpaths` set is
`tests/ + pyo3 + ref-tests/python + ref-tests/references`
(329 + 43 + 27 + 70 = 469) — it is what CI's pytest steps sum to.

| Suite                                                | Tests  | Note |
|------------------------------------------------------|--------|------|
| `cargo test --workspace --exclude pyo3-bindings`      | ~160 across binaries | Streaming RSS bounded; `pyo3-bindings` needs the Python DLL on `PATH` (see note below) |
| `pytest tests/`                                       | 329    | align + nearest_indices + analysis_reader + scripts + preprocess |
| `pytest tests/align/`                                 | 123    | Includes the rev-C spatial-identity suite |
| `pytest tests/analysis_reader/`                       | 131    | Subset of the 329 above |
| `pytest tests/scripts/`                               | 5      | Subset of the 329 above |
| `pytest crates/pyo3-bindings/tests/`                  | 43     | One test per public surface element + concurrency smoke + error mapping |
| `pytest crates/ref-tests/python/`                     | 27, no skips | Matching equivalence + schema compat + sparse e2e + pipeline e2e |
| `pytest crates/ref-tests/references/tests/`           | 70     | Per-metric simpler-Python references, wired in by Task 55 |
| `pytest tools/convert/tests/`                         | **545**| Runs locally: `uv run --directory tools/convert --no-sync pytest tests/`. Grew from 88 through the Phase 11 dtype/flag/pass/static/unreadable work |
| **`uv run pytest` (root, `testpaths`)**               | **469**| 329 + 43 + 27 + 70. This is what CI's pytest steps sum to |

Local reproducer commands (Windows):

```bash
# Rust
cargo test --workspace --exclude pyo3-bindings
cargo clippy --workspace --exclude pyo3-bindings -D warnings
cargo fmt --all --check

# Python
uv run pytest                                     # 469 tests (CI's set)
uv run pytest tests/                              # 329
uv run pytest tests/align/                        # 123
uv run pytest crates/pyo3-bindings/tests/         # 43
uv run pytest crates/ref-tests/python/            # 27
uv run pytest crates/ref-tests/references/tests/  # 70
uv run pytest tests/analysis_reader/              # 131
uv run pytest tests/scripts/                      # 5

# Separate tool with its own venv
uv run --directory tools/convert --no-sync pytest tests/   # 545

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
- **"What's been done?"** — [`tasks/todo.md`](../tasks/todo.md)
  + [`tasks/plan.md`](../tasks/plan.md).
- **"What's in this version?"** — [`CHANGELOG.md`](../CHANGELOG.md).
- **"How do I run it?"** — [`README.md`](../README.md) (the
  install + quick-start) + [`examples/README.md`](../examples/README.md)
  (five ready-to-edit validate configs).
- **"How do agents work in this repo?"** —
  [`AGENTS.md`](../AGENTS.md) (the operating guide).

## Multi-agent collaboration

This repo is worked on by multiple agents in parallel (human
session + delegated subagents on Phase 3+ modules). Per
`AGENTS.md` § "Multi-agent collaboration protocol", every
agent follows the same hand-off contract. The current
status board is `tasks/todo.md`; every task heading carries
`[DONE]` / `[IN-PROGRESS]` / `[ ]` and a one-line owner tag.