# Spec: ref-tests

> Module id: `ref-tests`
> Build order position: 5 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-rust-core.md`, `specs/SPEC-align.md`,
> `specs/SPEC-analysis-reader.md` (for output verification)
> Status: approved (open questions resolved: Q1=A local checkout, Q2=A commit-time only, Q3=A one-bbox/one-year/every-other-day)

## Objective

Provide the integration-gate test harness that pins `next_qa4raster`'s
output to the bug-for-bug ground truth in `neo_qa4raster`. Three
equivalence contracts are enforced, each backed by a test category:

1. **Metric semantics.** `rust-core` produces the same metric values
   as `neo_qa4raster`'s PyTorch path on the same input, within
   `1e-6` absolute or `1e-9` relative tolerance for floating-point
   metrics.
2. **Matching semantics.** `align.nearest_indices` produces identical
   output to `neo_qa4raster.adjustments.temporal_match._nearest_indices`
   on the same input.
3. **Schema compatibility.** Zarr stores produced by `convert`,
   `align`, and `rust-core` open cleanly in both `zarr-python` and
   `zarr-rs`.

`ref-tests` is not a runtime module. It lives under `crates/ref-tests/`
as a workspace member, runs in CI on every commit, and gates merges.

### Acceptance criteria

- `cargo test -p ref-tests` passes locally on Windows (MSVC) and
  Linux (glibc).
- The harness drives the **full pipeline end-to-end** on at least
  one real-data fixture: synthetic reference + ISMN-derived
  comparison, computed via `convert` → `align` → `rust-core` →
  `analysis-reader`, and the resulting metric values match
  `neo_qa4raster`'s PyTorch path on the same input data slice.
- Per-metric equivalence tests cover every metric in
  `neo_qa4raster/io/schema.py` (`PAIRWISE_METRICS`, `TCOL_METRICS`,
  `STABILITY_METRICS`).
- Per-matching equivalence tests cover the `nearest_indices`
  algorithm against a battery of edge cases (empty input, all
  out-of-window, exact match, ties, etc.).
- Schema compatibility tests verify that every output zarr
  (`convert` per-dataset, `align` pair-aligned, `rust-core`
  result) opens in both libraries.
- Fixture corpus is committed to the repo. Real SMAP/ISMN data
  fixtures are small (one bbox, one year) so the suite finishes
  in under five minutes on a developer laptop.
- Tolerance constants live in `crates/ref-tests/src/tolerance.rs`
  and are documented (per AGENTS.md "Always": `1e-6` abs / `1e-9`
  rel for floating-point metrics).

### Out of scope (for this module)

- Numerical equivalence with `pytesmo` directly. `ref-tests` checks
  against `neo_qa4raster` because that's the layer that's already
  pinned to pytesmo (per AGENTS.md "Authoritative external
  reference"). If `neo_qa4raster` ever drifts from pytesmo, the
  drift is caught by `neo_qa4raster`'s own test suite, not here.
- Performance benchmarking. `ref-tests` checks correctness only.
  Performance targets live in `SPEC-rust-core.md` § Success
  Criteria and are checked by ad-hoc benchmark scripts, not by
  this harness.
- New metrics. If `neo_qa4raster/io/schema.py` grows, this spec
  grows with it; that's a documented exception to the "no new
  metrics" rule for AGENTS.md "Ask first", because adding a
  metric to pytesmo IS adding a metric here.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Rust (the bulk of the harness) | The integration test driver is a Rust binary that owns the end-to-end pipeline and calls `rust-core` directly. |
| Python glue | `pyo3` + `maturin` (re-uses `pyo3-bindings`) | Some tests need to call `align.reference_driven` from Python to match the documented end-user workflow. |
| Test framework | `cargo test` for Rust-side tests; `pytest` for Python-side tests | Standard for each language. |
| Fixture data | Committed small zarr stores | No network in CI. Real-data fixtures generated once via a script and committed. |
| Tolerance | `1e-6` absolute / `1e-9` relative for float metrics (per AGENTS.md "Always") | Matches `neo_qa4raster/tests/test_metrics.py`'s `1e-8` tighter bound where possible; relaxes to `1e-6` only where the metric's numerical conditioning justifies it (documented per-metric). |
| Reference imports | `neo_qa4raster` is an optional dependency of `ref-tests` | The Python-side tests import `neo_qa4raster` for the matching equivalence test. The Rust-side tests don't import it. CI installs it. |

Workspace location (preview):

```
crates/ref-tests/                ← workspace member, depends on rust-core + pyo3-bindings
├── Cargo.toml
├── tests/                        # integration tests
│   ├── metric_equivalence.rs     # one test per PAIRWISE / TCOL / STABILITY metric
│   ├── matching_equivalence.rs   # _nearest_indices vs neo_qa4raster
│   ├── schema_compatibility.rs   # every output zarr opens in zarr-rs and zarr-python
│   └── end_to_end.rs             # full pipeline on a real-data fixture
├── python/                       # Python tests that drive the end-to-end pipeline
│   ├── test_pipeline_e2e.py
│   ├── test_matching_equivalence.py
│   └── conftest.py
├── fixtures/                     # committed small zarr stores
│   ├── tiny_synthetic.zarr/      # 10 pixels × 100 timesteps, hand-crafted
│   ├── smap_one_year.zarr/       # 1 bbox × 1 year of real SMAP
│   └── ismn_one_year.zarr/       # 1 bbox × 1 year of real ISMN
└── tolerance.rs                  # per-metric tolerance constants
```

## Test Categories

### 1. Metric equivalence (Rust-side, per-metric)

For each entry in `PAIRWISE_METRICS`, `TCOL_METRICS`, and
`STABILITY_METRICS`, run the metric in `rust-core` and in
`neo_qa4raster` on the same fixture and assert the result agrees
within tolerance. Tolerance constants live in
`crates/ref-tests/src/tolerance.rs`:

```rust
// crates/ref-tests/src/tolerance.rs

/// AGENTS.md-mandated default tolerance for floating-point
/// metrics: 1e-6 absolute or 1e-9 relative.
pub const DEFAULT_ABS_TOL: f64 = 1e-6;
pub const DEFAULT_REL_TOL: f64 = 1e-9;

/// Tighter tolerance for metrics whose pytesmo semantics are
/// numerically well-conditioned. Matches neo_qa4raster's own
/// test_metrics.py bounds.
pub const TIGHT_ABS_TOL: f64 = 1e-8;
pub const TIGHT_REL_TOL: f64 = 1e-8;

/// Per-metric tolerance table. Add entries as metrics are added
/// to neo_qa4raster/io/schema.py.
pub fn tolerance_for(metric: &str) -> (f64, f64) {
    match metric {
        // pearson_r / spearman_r / kendall_tau are well-conditioned;
        // match neo_qa4raster's tighter bound.
        "pearson_r" | "spearman_r" | "kendall_tau" => (TIGHT_ABS_TOL, TIGHT_REL_TOL),
        // Tcol beta involves a matrix inversion; relax to default.
        "beta" => (DEFAULT_ABS_TOL, DEFAULT_REL_TOL),
        // Everything else uses the default.
        _ => (DEFAULT_ABS_TOL, DEFAULT_REL_TOL),
    }
}
```

Test pattern, lifted from `neo_qa4raster/tests/test_metrics.py`:

```rust
// crates/ref-tests/tests/metric_equivalence.rs

use ref_tests::fixtures::tiny_synthetic;
use rust_core::api::{run, ValidationConfig, MetricScope, PairwiseMetric, DatasetRef};
use ref_tests::tolerance::tolerance_for;

#[test]
fn pearson_r_matches_pytororite_scipy() {
    let (ref_zarr, cmp_zarr) = tiny_synthetic::pair(seed=1234);
    let cfg = ValidationConfig {
        reference: DatasetRef { path: ref_zarr.into(), variable: "soil_moisture".into() },
        comparisons: vec![DatasetRef { path: cmp_zarr.into(), variable: "soil_moisture".into() }],
        metrics: MetricScope::Pairwise(vec![PairwiseMetric::PearsonR]),
        ..Default::default()
    };

    let output = tempfile::tempdir().unwrap();
    let summary = run(cfg, output.path()).unwrap();

    let ours = read_metric(output.path(), "pearson_r").unwrap();
    let (abs_tol, rel_tol) = tolerance_for("pearson_r");

    // Compare against neo_qa4raster's PyTorch path on the same
    // data slice. Reference value generated via:
    //   python -m neo_qa4raster validate --preset synthetic ...
    // and committed to tests/fixtures/expected/pearson_r.npy.
    let reference = read_reference("pearson_r").unwrap();

    for (o, r) in ours.iter().zip(reference.iter()) {
        assert!((o - r).abs() <= abs_tol || ((o - r) / r).abs() <= rel_tol,
            "pearson_r mismatch: ours={}, ref={}", o, r);
    }
}
```

The same pattern repeats for every metric. New metrics are added
by:

1. Adding an entry to `tolerance::tolerance_for`.
2. Adding a test in `metric_equivalence.rs` that follows the
   template above.
3. Committing the reference value (or regenerating via the
   `build_reference.py` script — see § "Reference value workflow").

### 2. Matching equivalence (Python-side, per-case)

Drive `align.nearest_indices` and
`neo_qa4raster.adjustments.temporal_match._nearest_indices` from
Python and assert the outputs are identical (not approximately —
identical) on a battery of inputs:

```python
# crates/ref-tests/python/test_matching_equivalence.py

import numpy as np
import pytest

from next_qa4raster.align._nearest_indices import nearest_indices as ours
from neo_qa4raster.adjustments.temporal_match import _nearest_indices as theirs


@pytest.mark.parametrize(
    "ref_ns,oth_ns,win_ns",
    [
        ("empty_other", ...),       # edge: oth_ns is empty
        ("all_out_of_window", ...),  # edge: nothing matches
        ("exact_match", ...),        # happy path: every ref_ns matches exactly
        ("ties", ...),               # edge: two candidates equidistant
        ("negative_drift", ...),     # comp lags ref
        ("positive_drift", ...),     # comp leads ref
    ],
)
def test_matching_equivalence(ref_ns, oth_ns, win_ns):
    expected = theirs(ref_ns, oth_ns, win_ns)
    got = ours(ref_ns, oth_ns, win_ns)
    np.testing.assert_array_equal(got, expected)
```

This test fails fast if anyone modifies the matching algorithm
without updating both `align` and `neo_qa4raster`.

### 3. Schema compatibility (Rust + Python, per-output)

Every zarr store this library produces must open in both
`zarr-python` and `zarr-rs`:

```rust
// crates/ref-tests/tests/schema_compatibility.rs

#[test]
fn convert_output_opens_in_zarr_python() {
    let zarr = fixtures::convert_output("smap_one_year.zarr");
    // Open with zarr-rs
    let store = zarr_rs::storage::ReadableStorage::new(&zarr).unwrap();
    let g = zarr_rs::Group::open(store).unwrap();
    assert!(g.array("time").is_ok());
    assert!(g.array("soil_moisture").is_ok());
    // ... verify shape, dtype
}

#[test]
fn convert_output_opens_in_zarr_python() {
    // Same zarr, opened via subprocess that imports zarr-python
    // and prints shape + dtype for each array. The Rust test
    // asserts on the printed output.
    let output = std::process::Command::new("python")
        .args(["-m", "ref_tests.zarr_inspector", &zarr.to_string_lossy()])
        .output()
        .unwrap();
    assert!(output.status.success());
}
```

(Or, equivalently, run a Python pytest that does the same thing
and is run alongside the Rust tests in CI. The cleanest
implementation depends on CI's test orchestration, which is owned
by `SPEC-dist.md`.)

### 4. End-to-end pipeline (Python-side)

A single pytest that runs the whole pipeline on a real fixture:

```python
# crates/ref-tests/python/test_pipeline_e2e.py

def test_full_pipeline_on_smap_ismn():
    # 1. Convert SMAP (already converted by fixture; fixture.zarr is committed)
    smap_zarr = FIXTURES / "smap_one_year.zarr"

    # 2. Convert ISMN (also committed)
    ismn_zarr = FIXTURES / "ismn_one_year.zarr"

    # 3. Align
    aligned = align.reference_driven([
        AlignedPair(
            reference=smap_zarr,
            comparison=ismn_zarr,
            output=TMP / "aligned.zarr",
            variable="soil_moisture",
            window_hours=12.0,
        ),
    ])

    # 4. Run metrics
    cfg = ValidationConfig(
        reference=DatasetRef(path=aligned[0], variable="reference"),
        comparisons=[DatasetRef(path=aligned[0], variable="comparison")],
        scope=MetricScope.PAIRWISE,
        pairwise=(PairwiseMetric.PEARSON_R,),
    )
    run(cfg, TMP / "result.zarr")

    # 5. Read result and compare against neo_qa4raster's reference
    #    value for the same data slice.
    ours = read_metric(TMP / "result.zarr", "pearson_r")
    theirs = np.load(FIXTURES / "expected" / "smap_ismn_pearson_r.npy")
    np.testing.assert_allclose(ours, theirs, atol=1e-6, rtol=1e-9)
```

This is the test that actually proves the v2 architecture
(convert → align → rust-core → analysis-reader) works
end-to-end. If it fails, something is broken somewhere in the
pipeline.

## Reference Value Workflow

The metric equivalence tests need reference values from
`neo_qa4raster`'s PyTorch path. Two options:

1. **Commit-time generation.** A `scripts/build_references.py`
   script runs `neo_qa4raster` against each fixture, writes the
   output zarr to `crates/ref-tests/fixtures/expected/`, and is
   run by humans before commit when a metric or fixture changes.
2. **CI-time generation.** The same script runs in CI as the
   first step; subsequent tests compare against the freshly
   generated values. (Slower but always-fresh.)

Lean: **(1) commit-time generation.** The values are tiny numpy
arrays — a few KB per metric — and committing them gives a clear
"what did we expect?" record in `git log`. CI-time generation
would mask drift; commit-time makes it visible.

## Commands

```bash
# Rust-side tests
cargo test -p ref-tests

# Python-side tests (requires maturin develop + pip install -e crates/ref-tests/python)
pytest crates/ref-tests/python/

# Both (CI)
cargo test -p ref-tests && pytest crates/ref-tests/python/

# Regenerate reference values when metrics or fixtures change
python scripts/build_references.py
```

## Testing Strategy

The four test categories above **are** this module's testing
strategy. `ref-tests` itself is the integration gate; it doesn't
have its own separate unit tests.

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Metric equivalence | Every schema entry matches `neo_qa4raster`'s PyTorch path | `crates/ref-tests/tests/metric_equivalence.rs` | `cargo test` |
| Matching equivalence | `align.nearest_indices` == `neo_qa4raster.adjustments.temporal_match._nearest_indices` | `crates/ref-tests/python/test_matching_equivalence.py` | `pytest` |
| Schema compatibility | Every output zarr opens in both libraries | `crates/ref-tests/tests/schema_compatibility.rs` + Python counterpart | both |
| End-to-end | Full pipeline on a real fixture produces metric values matching the `neo_qa4raster` reference | `crates/ref-tests/python/test_pipeline_e2e.py` | `pytest` |

## Boundaries

### Always

- Per-metric tolerance is `1e-6` absolute or `1e-9` relative per
  AGENTS.md "Always". Tighter tolerances are allowed per-metric
  (see `tolerance_for` table) but the default applies.
- Reference values are committed to the repo, not regenerated in
  CI. Drift is a feature of the record, not a bug.
- Fixtures are committed; no network in CI.
- Tests are deterministic (fixed seeds, fixed input data).

### Ask first

- Adding a new metric to the test suite. Must be paired with a
  matching entry in `neo_qa4raster/io/schema.py` (per AGENTS.md
  "Ask first: adding or removing a metric"). The new entry is
  added to `tolerance_for` and a new test is added to
  `metric_equivalence.rs`.
- Changing the tolerance for an existing metric. Looser tolerance
  hides real bugs; tighter tolerance may fail on legitimately
  equivalent implementations. Document the reason in
  `tolerance.rs` comments.
- Bumping fixture data. Any commit that changes a fixture must
  also rebuild the corresponding reference values via
  `scripts/build_references.py`.

### Never

- Modify `neo_qa4raster` to make `ref-tests` pass. If
  `neo_qa4raster` and `next_qa4raster` disagree, that's a real
  bug in one of them; investigate, don't paper over.
- Skip a failing test. If it's flaky, fix the flake (deterministic
  seed, larger tolerance, etc.) — don't `.skip()`.
- Use a non-deterministic seed. All test inputs are fixed.

## Success Criteria

The module is "done for v1" when:

1. `cargo test -p ref-tests` passes on Windows (MSVC) and Linux.
2. `pytest crates/ref-tests/python/` passes on both platforms.
3. The end-to-end test passes on the committed
   `smap_one_year.zarr` + `ismn_one_year.zarr` fixtures.
4. Every metric in `PAIRWISE_METRICS`, `TCOL_METRICS`,
   `STABILITY_METRICS` has at least one passing equivalence test.
5. The matching equivalence test passes for every parametrized
   edge case.
6. The schema compatibility tests pass for every output zarr
   (`convert` per-dataset, `align` pair-aligned, `rust-core`
   result).
7. CI runs the full suite on every PR; no merge is allowed with
   a failing test.

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **`neo_qa4raster` install in CI: local checkout.** `ref-tests`
   Python tests import `neo_qa4raster` from the local checkout
   at `D:/1_Sources/neo_qa4raster/` for the period during which
   `neo_qa4raster` is being actively developed alongside
   `next_qa4raster`. The CI workflow installs it editable from
   that path. Switch to PyPI install once both libraries
   stabilize and releases are cut. Documented as a transient
   decision; revisit before any v1 release.

2. **Reference value regeneration timing: commit-time only.**
   Reference values are committed to the repo, not regenerated
   in CI. `scripts/build_references.py` is a developer tool,
   owned by the `ref-tests` module, run by humans when a metric
   or fixture changes. It is **not** part of CI; CI consumes
   the committed values. Drift between `next_qa4raster` and
   the reference values is a visible signal in `git log`, not a
   silent CI failure.

3. **Real fixture size: one bbox, one year, every-other-day
   SMAP (≈ 180 timesteps).** Both `smap_one_year.zarr` and
   `ismn_one_year.zarr` are committed to the repo at a few MB
   each, compressed. Small enough to keep the full
   end-to-end test under 5 minutes on a developer laptop, large
   enough to exercise real matching and metric code paths. If
   the suite grows past 5 minutes, revisit by reducing
   timesteps before reducing bbox coverage.

## Open Questions

None at this revision. Future forks (PyPI install, CI-time
regeneration, larger fixtures) are v2+ considerations and should
be proposed as new decisions, not silently changed in place.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-analysis-reader.md` — the end-to-end test uses
  `analysis-reader` to load the output zarr.
- `specs/SPEC-dist.md` — owns the CI configuration that runs
  `ref-tests` on every PR.

If the tolerance constants change, every per-metric test must be
re-run and reference values re-committed.
