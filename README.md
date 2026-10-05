# next_qa4raster

> Third-generation soil-moisture cross-validation library.
> Reads SMAP / NSMC / ISMN (and similar raster datasets), writes
> per-dataset zarr, aligns reference↔comparison pairs, runs a
> Rust metric kernel that mirrors `pytesmo` semantics, and
> returns an xarray-friendly result. Supersedes two prior Python
> implementations (`local_qa4sm`, `neo_qa4raster`).

```text
HDF5 / NetCDF / ISMN          neo_qa4raster readers
        │
        ▼
┌────────────────────────────┐
│  next_qa4raster_convert    │  Python; one-off
│  tools/convert/            │
└────────────┬───────────────┘
             │ per-dataset zarr v3
             ▼
┌────────────────────────────┐
│  next_qa4raster.align      │  Python; reference-driven
│  src/next_qa4raster/align/ │  temporal matching
└────────────┬───────────────┘
             │ pair-aligned zarr v3
             ▼
┌────────────────────────────┐
│  next_qa4raster._native    │  Rust; zarrs streaming
│  (rust-core + pyo3-bindings)│  + metric kernel
└────────────┬───────────────┘
             │ result zarr v3
             ▼
┌────────────────────────────┐
│  next_qa4raster (analysis) │  Python; xarray / numpy /
│  src/next_qa4raster/       │  netCDF4 result surface
└────────────────────────────┘
```

## Quick start

```bash
# 1. Sync Python deps into .venv/
uv sync --extra dev

# 2. Build + install the Rust binding into the active venv
maturin develop --release

# 3. Install the convert tool (one-off; only if you'll
#    convert raw HDF5 / NetCDF / ISMN into zarr)
uv pip install -e tools/convert

# 4. Convert a dataset (example — see tools/convert/examples/)
python -m next_qa4raster_convert convert \
    --config tools/convert/examples/synthetic.json \
    --output ./my_dataset.zarr

# 5. Run a validation against a config file
python -m next_qa4raster validate ./config.json
```

Example validate configs live under [`examples/`](examples/README.md):
`minimal_pairwise.json` (smallest valid config),
`smap_vs_ismn_full.json` (two comparisons + bbox + time range
+ percentile bootstrap), `tcol_with_bca_bootstrap.json`
(tcol + stability + BCa bootstrap — the most expensive path
through the kernel), `multi_comparison.json` (one reference,
four comparisons), and `legacy_neo_qa4raster.json` (legacy
config shape; exercises every deprecation adapter path).

The repo root already has:

- `rust-toolchain.toml` pinning Rust 1.91 (so `cargo build`
  uses the right toolchain without a manual `rustup` install
  per machine).
- `.python-version` pinning Python 3.11 (matches
  `requires-python = ">=3.11"` + `abi3-py311`).
- A `Cargo.lock` and `uv.lock`, both committed, so installs
  are reproducible.

## Install

```bash
pip install next_qa4raster          # the library + Rust binding
pip install next_qa4raster_convert # only if you'll convert raw data
```

Wheels are published for Windows + Linux on the
`cp311-abi3` stable ABI, so the same wheel installs on Python
3.11, 3.12, and 3.13. See [docs/STATUS.md](docs/STATUS.md) for
the current release state and the
[Trusted publishing ADR](docs/decisions/0007-trusted-publishing-from-day-one.md)
for how releases are gated.

If you want to install from source instead:

```bash
git clone https://github.com/zhu181/qa4raster_v2.git
cd qa4raster_v2
uv sync --extra dev
maturin develop --release
uv pip install -e tools/convert
```

## Commands

### Local development

```bash
# Rust
cargo build --workspace
cargo test --workspace --exclude pyo3-bindings  # 120 tests
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --all --check

# Python
pytest                                            # full suite
pytest tests/                                     # 130 tests
pytest crates/pyo3-bindings/tests/                # 43 tests
pytest crates/ref-tests/python/                   # matching + schema + e2e
pytest tests/analysis_reader/                     # 29 tests
pytest tests/scripts/                             # env-contract enforcer

# Env-var contract enforcement
python scripts/check_env_contract.py
```

`pyo3-bindings` is excluded from the local `cargo test
--workspace` because its test binary loads the CPython runtime
DLL at start-up and fails with `STATUS_DLL_NOT_FOUND` when no
Python is on PATH. End-to-end coverage of the pyo3 surface
goes through `maturin develop` + `pytest
crates/pyo3-bindings/tests/`. See `docs/STATUS.md` for the
rationale.

### Local wheel build

```bash
maturin build -p crates/pyo3-bindings --release --strip --out dist/
uv build --out dist/
uv build tools/convert --out dist/
# Result: dist/next_qa4raster-{version}-cp311-abi3-*.whl
#         dist/next_qa4raster-{version}-py3-none-any.whl  (pure-Python wrapper)
#         dist/next_qa4raster_convert-{version}-py3-none-any.whl
```

## Architecture

Three layers, one-way dependencies, on-disk zarr contracts at
the boundaries:

1. **`next_qa4raster_convert`** (Layer 1, `tools/convert/`) —
   reads SMAP HDF5 / NSMC / ISMN via its **vendored** reader
   modules (`readers/geo_raster_file.py`, `readers/ismn_stm.py`,
   per [ADR-0034](docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md))
   — no `neo_qa4raster` dependency; writes per-dataset zarr v3
   stores. One-off per dataset, reusable across many validation
   runs.

2. **`next_qa4raster.align`** (Layer 2 setup,
   `src/next_qa4raster/align/`) — takes one reference zarr +
   one or more comparison zarr and produces pair-aligned zarr
   with shape `(T_reference, N_pixels)`. Temporal matching
   lives here, not in the Rust kernel.

3. **`next_qa4raster._native`** (Layer 2 compute,
   `crates/rust-core/` + `crates/pyo3-bindings/`) — Rust
   metric kernel + zarr streaming loop. Reads pair-aligned
   zarr, writes result zarr. GIL released during compute
   (`pyo3::Python::allow_threads`); bounded peak RSS via
   per-pixel batching on a rayon thread pool.

4. **`next_qa4raster` analysis** (Layer 3,
   `src/next_qa4raster/analysis/`) — reads the result zarr
   as xarray / numpy / netCDF4. Carries the `lat` / `lon`
   auxiliary coords on the `pixel` dim for spatial selection.

The architecture is captured in
[ADR-0001](docs/decisions/0001-three-layer-architecture.md) +
[ADR-0002](docs/decisions/0002-rust-kernel-with-pyo3-surface.md).
The "why" of every other design choice is in
[`docs/decisions/`](docs/decisions/README.md).

## Configuration

`next_qa4raster` v1 accepts the new JSON schema documented in
[`specs/SPEC-analysis-reader.md`](specs/SPEC-analysis-reader.md)
§ "JSON Config Schema (new design)". Legacy `neo_qa4raster`
configs also load — the deprecation adapter translates legacy
fields and emits one `DeprecationWarning` per legacy field.
See
[ADR-0020](docs/decisions/0020-deprecation-warnings-one-per-field.md)
+ [ADR-0026](docs/decisions/0026-legacy-deprecation-warnings-no-hard-errors.md).

```bash
python -m next_qa4raster validate --help
```

CLI exit codes:

| Code | Meaning |
|------|---------|
| 0    | Success |
| 2    | Config error (parse / validation failure) |
| 3    | Pipeline error (alignment, convert, or run failure) |
| 130  | Interrupted (SIGINT) |

## Validation campaign

A four-shape campaign against in-situ networks has been run end to end:
**37 planned (shape, year) pairs, every one converted and validated, no
failures.**

| shape | comparison | years | stations | median `pearson_r` |
|---|---|---|---|---|
| ① | NSMC vs ISMN | 2010–2023 | 1 597–2 963 | 0.3254 – 0.5327 |
| ② | SMAP + NSMC vs ISMN | 2017–2021 | 2 064–2 952 | SMAP 0.5279 – 0.6692 |
| ③ | SMAP vs FY-3B (tcol) | 2017 | 56 (COSMOS) | — tcol |
| ④ | FY-3B/C/D vs ISMN | 2011–2023 | 1 919–3 027 | 0.3388 – 0.4953 |

Two results worth knowing before reading any single number:

- **ubrmsd does not discriminate between these products; `pearson_r`
  does.** ubrmsd spans 0.0493–0.0581 across every product and year
  (17 %), while median r spans 0.3254–0.6692 (103 %). A quality gate
  written on ubrmsd would pass all three.
- **Per-sensor, `pearson_r` spans −0.30 … +0.88** against a 0.44
  headline. Sensor type explains more variance than the product or the
  year does.

**ISMN figures here are not comparable with numbers from before
ADR-0044**, which moved ISMN identity from station to sensor. Earlier
station-keyed counts describe a different population.

Inventory: `docs/campaign-inventory.json`, regenerated by
`python scripts/campaign_inventory.py`. The campaign is driven by
`presets/run_full_archive.ps1 -Mode campaign` (see `presets/README.md`).

## Testing

The repo is pinned to `pytesmo` semantics via the
`crates/ref-tests/` integration gate, which compares every
metric output against `neo_qa4raster`'s PyTorch path on a
committed synthetic fixture
(`crates/ref-tests/fixtures/tiny_synthetic.zarr`,
`convert_synthetic.zarr`). Per-metric tolerances live in
`crates/ref-tests/src/tolerance.rs`; the table mirrors to
`crates/ref-tests/python/_helpers.py` for the Python-side
tests.

The matching algorithm
(`src/next_qa4raster/align/_nearest_indices.py`) is a
byte-equivalent port of
`neo_qa4raster.adjustments.temporal_match._nearest_indices`,
verified by 12 parametrized equivalence tests in
`tests/align/test_nearest_indices.py`. See
[ADR-0024](docs/decisions/0024-nearest-indices-verbatim-port.md).

## Documentation map

- [`docs/STATUS.md`](docs/STATUS.md) — single-page snapshot of
  where v1 sits, what's pending the owner, known limitations.
- [`docs/intent/next-qa4raster.md`](docs/intent/next-qa4raster.md)
  — the original interview-me intent (outcome, user, why,
  success, constraints, out-of-scope).
- [`docs/decisions/`](docs/decisions/README.md) — 27 ADRs
  covering every architectural choice that would be expensive
  to reverse. Start with 0001 → 0010 for the load-bearing
  decisions.
- [`specs/SPEC.md`](specs/SPEC.md) — capability map and
  per-module contract index.
- `specs/SPEC-<id>.md` — per-module contracts.
- [`tasks/plan.md`](tasks/plan.md) + [`tasks/todo.md`](tasks/todo.md)
  — implementation plan and status board.
- [`CHANGELOG.md`](CHANGELOG.md) — release notes (Keep A
  Changelog format).
- [`AGENTS.md`](AGENTS.md) — operating guide for AI agents
  and humans working in this repo.

## Contributing

Per `AGENTS.md` § "Rules agents must follow":

- **Read the relevant spec before writing code.** No spec →
  no code. If a spec doesn't exist for what you're about to
  write, write the spec first (or stop and flag it).
- **Update the spec before changing the code.** If a decision
  changes during implementation, update the relevant
  `SPEC-<module-id>.md` first, then implement. The spec is a
  living document.
- **Reference specs in commit messages.** Per the "Always"
  rule above.
- **Pin to pytesmo semantics.** Metric values must match
  `neo_qa4raster`'s PyTorch path (which itself is pinned to
  pytesmo). Numerical tolerance: `1e-6` absolute or `1e-9`
  relative for floating-point metrics.

PR process:

1. Branch from `main`. Branch name: `<topic>` or
   `<topic>-<issue-number>`.
2. Make the change; update the spec if you changed a
   decision.
3. Local verification: `cargo test --workspace --exclude
   pyo3-bindings` + `cargo clippy --workspace --all-targets
   -- -D warnings` + `cargo fmt --all --check` + `pytest` +
   `python scripts/check_env_contract.py`.
4. Open a PR. CI runs the same checks on Windows + Linux.
5. Update `tasks/todo.md` and the relevant spec's `Status:`
   line if the change moved the implementation forward.

## License

TBD (per `SPEC-dist.md` § "Repository Layout", the
`LICENSE` file is listed but not yet committed — see the v1
release checklist).