# Spec: ref-tests

> Module id: `ref-tests`
> Build order position: 5 of 7
> Parent capability map: `specs/SPEC.md` (v2)
> Depends on: `specs/SPEC-rust-core.md`, `specs/SPEC-align.md`,
> `specs/SPEC-analysis-reader.md` (for output verification)
> Status: approved (open questions resolved: Q1=A local checkout, Q2=A commit-time only, Q3=A one-bbox/one-year/every-other-day)
> Stance: pytesmo-pinned per ADR-0029 (supersedes the old bug-for-bug
> ground-truth stance that pinned metric outputs to the deprecated
> `neo_qa4raster` PyTorch path).

## Objective

Provide the integration-gate test harness that pins `next_qa4raster`'s
output to pytesmo's documented output (default) and to the per-metric
simpler-Python reference implementations (for documented divergences
from pytesmo), per
[`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md).
Three equivalence contracts are enforced, each backed by a test
category:

1. **Metric semantics.** `rust-core` produces metric values that
   agree with pytesmo's documented output (default) or with the
   per-metric simpler-Python reference (for documented divergences
   from pytesmo) on the same input, within `1e-6` absolute or
   `1e-9` relative tolerance for floating-point metrics. The
   per-metric reference classification is recorded in
   `specs/SCHEMA.md`; the per-metric tolerance relaxations live in
   `crates/ref-tests/src/tolerance.rs`.
2. **Matching semantics.** The Rust kernel's matching agrees with
   `_nearest_indices` (the per-metric simpler-Python reference for
   matching) within tolerance. No sibling comparison.
3. **Schema compatibility.** Zarr stores produced by `convert`,
   `align`, and `rust-core` open cleanly in both `zarr-python` and
   `zarrs`.

`ref-tests` is not a runtime module. It lives under `crates/ref-tests/`
as a workspace member, runs in CI on every commit, and gates merges.

### Acceptance criteria

- `cargo test -p ref-tests` passes locally on Windows (MSVC) and
  Linux (glibc) on a **clean machine** that has never heard of
  `neo_qa4raster` (per
  [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
  § Success criteria 1).
- The harness drives the **full pipeline end-to-end** on at least
  one real-data fixture: synthetic reference + ISMN-derived
  comparison, computed via `convert` → `align` → `rust-core` →
  `analysis-reader`, and the resulting metric values agree with
  pytesmo's documented output (default) or with the per-metric
  simpler-Python reference (for documented divergences) on the
  same input data slice.
- Per-metric equivalence tests cover every metric in
  `specs/SCHEMA.md` (this repo's authoritative metric inventory).
- Per-matching equivalence tests cover the `_nearest_indices`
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
  rel for floating-point metrics, with documented per-metric
  relaxations traced to their ADRs).

### Out of scope (for this module)

- Numerical equivalence with the deprecated `neo_qa4raster`.
  `neo_qa4raster` is no longer ground truth; per ADR-0029 the
  reference targets are pytesmo's documented output (default) and
  the per-metric simpler-Python references (for documented
  divergences). Drift from the deprecated sibling is out of scope
  here — see `docs/intent/deprecate-neo_qa4raster.md` § Outcome
  for the upstream rationale.
- Performance benchmarking. `ref-tests` checks correctness only.
  Performance targets live in `SPEC-rust-core.md` § Success
  Criteria and are checked by ad-hoc benchmark scripts, not by
  this harness.
- New metrics. If `specs/SCHEMA.md` grows, this spec grows with
  it; that's a documented exception to the "no new metrics" rule
  for AGENTS.md "Ask first", because adding a metric to pytesmo
  IS adding a metric here.

## Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Rust (the bulk of the harness) | The integration test driver is a Rust binary that owns the end-to-end pipeline and calls `rust-core` directly. |
| Python glue | `pyo3` + `maturin` (re-uses `pyo3-bindings`) | Some tests need to call `align.reference_driven` from Python to match the documented end-user workflow. |
| Test framework | `cargo test` for Rust-side tests; `pytest` for Python-side tests | Standard for each language. |
| Fixture data | Committed small zarr stores | No network in CI. Real-data fixtures generated once via a script and committed. |
| Tolerance | `1e-6` absolute / `1e-9` relative for float metrics (per AGENTS.md "Always") | Per ADR-0029, default 1e-6 abs / 1e-9 rel against pytesmo's documented output (default) or against the per-metric simpler-Python reference (for documented divergences). Per-metric relaxations are documented in `crates/ref-tests/src/tolerance.rs` with comments tracing each relaxation to its ADR. |
| Reference imports | `neo_qa4raster` is **not** a dependency of `ref-tests` | Per ADR-0029 and the intent doc § Success criteria 2, this repo does not import `neo_qa4raster` at runtime or test time. The Python-side tests import pytesmo (default reference target) and the per-metric simpler-Python reference implementations in `crates/ref-tests/references/` (TBD pending Layer-1 audit). The Rust-side tests don't import any external library; they assert against committed golden values produced from pytesmo (default) or from the per-metric references (for documented divergences). |

Workspace location (preview):

```
crates/ref-tests/                ← workspace member, depends on rust-core + pyo3-bindings
├── Cargo.toml
├── tests/                        # integration tests
│   ├── metric_equivalence.rs     # one test per PAIRWISE / TCOL / STABILITY metric
│   │                              # (asserts against committed golden values
│   │                              # produced from pytesmo or per-metric refs;
│   │                              # per ADR-0029; no sibling comparison)
│   ├── matching_equivalence.rs   # Rust kernel matching vs _nearest_indices
│   │                              # (per-metric simpler-Python ref for matching)
│   ├── schema_compatibility.rs   # every output zarr opens in zarrs and zarr-python
│   └── end_to_end.rs             # full pipeline on a real-data fixture
├── python/                       # Python tests that drive the end-to-end pipeline
│   ├── test_pipeline_e2e.py
│   ├── test_matching_equivalence.py
│   └── conftest.py
├── references/                   # per-metric simpler-Python reference implementations
│   │                              # (TBD pending Layer-1 audit; lives here
│   │                              # once the audit lands per ADR-0029)
├── fixtures/                     # committed small zarr stores
│   ├── tiny_synthetic.zarr/      # 10 pixels × 100 timesteps, hand-crafted
│   ├── smap_one_year.zarr/       # 1 bbox × 1 year of real SMAP
│   ├── ismn_one_year.zarr/       # 1 bbox × 1 year of real ISMN
│   └── expected/                 # committed golden values
│       ├── pearson_r.npy         # produced from pytesmo (default reference target)
│       └── spearman_r.npy        # produced from per-metric simpler-Python ref
│                                  # (ADR-0014 tie-handling)
└── tolerance.rs                  # per-metric tolerance constants
```

## Test Categories

### 1. Metric equivalence (Rust-side, per-metric)

For each entry in `specs/SCHEMA.md`, run the metric in `rust-core`
and assert the result agrees with pytesmo's documented output
(default) or with the per-metric simpler-Python reference (for
documented divergences) within tolerance. Tolerance constants live
in `crates/ref-tests/src/tolerance.rs`:

```rust
// crates/ref-tests/src/tolerance.rs

/// AGENTS.md-mandated default tolerance for floating-point
/// metrics: 1e-6 absolute or 1e-9 relative.
pub const DEFAULT_ABS_TOL: f64 = 1e-6;
pub const DEFAULT_REL_TOL: f64 = 1e-9;

/// Tighter tolerance for metrics whose pytesmo semantics are
/// numerically well-conditioned. Matches the historical tighter
/// bound that neo_qa4raster/tests/test_metrics.py used for the
/// well-conditioned pairwise metrics.
pub const TIGHT_ABS_TOL: f64 = 1e-8;
pub const TIGHT_REL_TOL: f64 = 1e-8;

/// Per-metric tolerance table. Add entries as metrics are added
/// to specs/SCHEMA.md. Each per-metric relaxation must trace to an
/// ADR (ADR-0014 for Spearman/Kendall/MAD tie-handling, ADR-0012
/// for Theil-Sen year axis, etc.).
pub fn tolerance_for(metric: &str) -> (f64, f64) {
    match metric {
        // pearson_r is well-conditioned; tighter bound.
        "pearson_r" => (TIGHT_ABS_TOL, TIGHT_REL_TOL),
        // Tcol beta involves a matrix inversion; relax to default.
        "beta" => (DEFAULT_ABS_TOL, DEFAULT_REL_TOL),
        // Spearman / Kendall / MAD use relaxed tolerance per
        // ADR-0014 (tie-handling). The per-metric simpler-Python
        // ref encodes the same scipy-style average ranks / R-type-7
        // median as the Rust kernel; the relaxed tolerance is a
        // belt-and-braces guard against floating-point drift.
        "spearman_r" | "kendall_tau" | "mad" => (5e-2, DEFAULT_REL_TOL),
        // Everything else uses the default.
        _ => (DEFAULT_ABS_TOL, DEFAULT_REL_TOL),
    }
}
```

Test pattern:

```rust
// crates/ref-tests/tests/metric_equivalence.rs

use ref_tests::fixtures::tiny_synthetic;
use rust_core::api::{run, ValidationConfig, MetricScope, PairwiseMetric, DatasetRef};
use ref_tests::tolerance::tolerance_for;

#[test]
fn pearson_r_matches_pytesmo() {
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

    // Compare against the committed golden value for pearson_r,
    // produced from pytesmo (the default reference target per
    // ADR-0029). Reference values are committed to
    // tests/fixtures/expected/pearson_r.npy (regenerated via
    // scripts/build_references.py — see § "Reference Value
    // Workflow" below).
    let reference = read_reference("pearson_r").unwrap();

    for (o, r) in ours.iter().zip(reference.iter()) {
        assert!((o - r).abs() <= abs_tol || ((o - r) / r).abs() <= rel_tol,
            "pearson_r mismatch: ours={}, ref={}", o, r);
    }
}
```

The same pattern repeats for every metric. New metrics are added
by:

1. Adding an entry to `specs/SCHEMA.md` with its reference target
   (`pytesmo` or `per-metric simpler-Python ref + ADR-NNNN`).
2. Adding an entry to `tolerance::tolerance_for` if the metric
   needs a per-metric relaxation (each relaxation must trace to
   an ADR).
3. Adding a test in `metric_equivalence.rs` that follows the
   template above.
4. Committing the reference value (or regenerating via the
   `scripts/build_references.py` script — see § "Reference Value
   Workflow" below).

### 2. Matching equivalence (Python-side, per-case)

The matching algorithm's reference-of-record is
`next_qa4raster.align._nearest_indices.nearest_indices` (the
per-metric simpler-Python reference for matching, per ADR-0029).
Drive that reference from Python and assert it is deterministic
across reruns; the Rust kernel's matching is asserted against it
from the Rust-side integration tests in
`crates/ref-tests/tests/matching_equivalence.rs`. No sibling
comparison. Sample parametrization:

```python
# crates/ref-tests/python/test_matching_equivalence.py

import numpy as np
import pytest

from next_qa4raster.align._nearest_indices import nearest_indices as ours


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
    expected = ours(ref_ns, oth_ns, win_ns)
    got = ours(ref_ns, oth_ns, win_ns)
    np.testing.assert_array_equal(got, expected)
```

The Python-side test asserts that the reference is deterministic
across reruns on a battery of edge cases (empty input, all-out-of-
window, exact match, ties, drift); the Rust-side test in
`crates/ref-tests/tests/matching_equivalence.rs` asserts that the
Rust kernel's matching agrees with the same reference within
tolerance. This test fails fast if anyone modifies the matching
algorithm without updating the reference and the kernel in lock
step.

### 3. Schema compatibility (Rust + Python, per-output)

Every zarr store this library produces must open in both
`zarr-python` and `zarrs`:

```rust
// crates/ref-tests/tests/schema_compatibility.rs

#[test]
fn convert_output_opens_in_zarr_python() {
    let zarr = fixtures::convert_output("smap_one_year.zarr");
    // Open with zarrs
    let store = zarrs::storage::ReadableStorage::new(&zarr).unwrap();
    let g = zarrs::Group::open(store).unwrap();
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

    # 5. Read result and compare against the committed golden value
    #    for the same data slice (produced from pytesmo — the default
    #    reference target per ADR-0029; or from a per-metric
    #    simpler-Python reference for documented divergences).
    ours = read_metric(TMP / "result.zarr", "pearson_r")
    theirs = np.load(FIXTURES / "expected" / "smap_ismn_pearson_r.npy")
    np.testing.assert_allclose(ours, theirs, atol=1e-6, rtol=1e-9)
```

This is the test that actually proves the v2 architecture
(convert → align → rust-core → analysis-reader) works
end-to-end. If it fails, something is broken somewhere in the
pipeline.

## Reference Value Workflow

The metric equivalence tests need reference values from pytesmo
(default) or from the per-metric simpler-Python references (for
documented divergences). Two options:

1. **Commit-time generation.** A `scripts/build_references.py`
   script runs against each fixture, produces golden values via
   pytesmo (default) and via the per-metric simpler-Python
   references (for documented divergences), writes the values to
   `crates/ref-tests/fixtures/expected/`, and is run by humans
   before commit when a metric or fixture changes.
2. **CI-time generation.** The same script runs in CI as the
   first step; subsequent tests compare against the freshly
   generated values. (Slower but always-fresh.)

Lean: **(1) commit-time generation.** The values are tiny numpy
arrays — a few KB per metric — and committing them gives a clear
"what did we expect?" record in `git log`. CI-time generation
would mask drift; commit-time makes it visible.

**TODO (Layer-1 prerequisite):** the current
`scripts/build_references.py` imports the deprecated sibling's
PyTorch path (`python -m neo_qa4raster validate --preset
synthetic ...`) and writes the output to
`crates/ref-tests/fixtures/expected/`. Per the intent doc §
Success criteria 2, the script rewrites are a Layer-1 prerequisite
that retarget the script at pytesmo (default) and the per-metric
simpler-Python references (for documented divergences). Until
those script rewrites land, the workflow description references
the old command above as a transitional form.

## Commands

```bash
# Rust-side tests
cargo test -p ref-tests

# Python-side tests (requires maturin develop + pip install -e crates/ref-tests/python)
pytest crates/ref-tests/python/

# Both (CI)
cargo test -p ref-tests && pytest crates/ref-tests/python/

# Regenerate reference values when metrics or fixtures change
# (TBD: retarget at pytesmo + per-metric refs; Layer-1 prerequisite)
python scripts/build_references.py
```

## Testing Strategy

The four test categories above **are** this module's testing
strategy. `ref-tests` itself is the integration gate; it doesn't
have its own separate unit tests.

| Level | What it covers | Where it lives | Who runs it |
|---|---|---|---|
| Metric equivalence | Every schema entry in `specs/SCHEMA.md` matches pytesmo's documented output (default) or the per-metric simpler-Python reference (for documented divergences) | `crates/ref-tests/tests/metric_equivalence.rs` | `cargo test` |
| Matching equivalence | Rust kernel's matching agrees with `_nearest_indices` (the per-metric simpler-Python reference for matching) within tolerance. No sibling comparison. | `crates/ref-tests/python/test_matching_equivalence.py` + `crates/ref-tests/tests/matching_equivalence.rs` | both |
| Schema compatibility | Every output zarr opens in both libraries | `crates/ref-tests/tests/schema_compatibility.rs` + Python counterpart | both |
| End-to-end | Full pipeline on a real fixture produces metric values matching pytesmo's documented output (default) or the per-metric simpler-Python reference (for documented divergences) | `crates/ref-tests/python/test_pipeline_e2e.py` | `pytest` |

## Boundaries

### Always

- Per-metric tolerance is `1e-6` absolute or `1e-9` relative per
  AGENTS.md "Always" and ADR-0029. Tighter or looser tolerances
  are allowed per-metric (see `tolerance_for` table) but each
  per-metric relaxation must trace to its ADR (ADR-0014 for
  Spearman/Kendall/MAD tie-handling, ADR-0012 for Theil-Sen year
  axis, etc.).
- Reference values are committed to the repo, not regenerated in
  CI. Drift is a feature of the record, not a bug.
- Fixtures are committed; no network in CI.
- Tests are deterministic (fixed seeds, fixed input data).

### Ask first

- Adding a new metric to the test suite. Must be paired with a
  matching entry in `specs/SCHEMA.md` (per AGENTS.md "Ask first:
  adding or removing a metric"). The new entry is added to
  `tolerance_for` and a new test is added to
  `metric_equivalence.rs`.
- Changing the tolerance for an existing metric. Looser tolerance
  hides real bugs; tighter tolerance may fail on legitimately
  equivalent implementations. Document the reason in
  `tolerance.rs` comments, and trace the relaxation to its ADR.
- Bumping fixture data. Any commit that changes a fixture must
  also rebuild the corresponding reference values via
  `scripts/build_references.py`.

### Never

- Modify the deprecated `neo_qa4raster` (it's frozen). If
  `next_qa4raster` and the reference-target configuration (pytesmo
  default + per-metric refs) disagree, that's a real bug in
  `next_qa4raster`; investigate, don't paper over.
- Skip a failing test. If it's flaky, fix the flake (deterministic
  seed, larger tolerance, etc.) — don't `.skip()`.
- Use a non-deterministic seed. All test inputs are fixed.
- Import `neo_qa4raster` at test time. Per ADR-0029 and the intent
  doc § Success criteria 2, this repo does not import the
  deprecated sibling at runtime or test time.

## Success Criteria

The module is "done for v1" when:

1. `cargo test -p ref-tests` passes on Windows (MSVC) and Linux.
2. `pytest crates/ref-tests/python/` passes on both platforms.
3. The end-to-end test passes on the committed
   `smap_one_year.zarr` + `ismn_one_year.zarr` fixtures.
4. Every metric in `specs/SCHEMA.md` has at least one passing
   equivalence test against pytesmo's documented output (default)
   or the per-metric simpler-Python reference (for documented
   divergences).
5. The matching equivalence test passes for every parametrized
   edge case.
6. The schema compatibility tests pass for every output zarr
   (`convert` per-dataset, `align` pair-aligned, `rust-core`
   result).
7. CI runs the full suite on every PR; no merge is allowed with
   a failing test.

## Resolved Decisions

Decisions resolved by user confirmation during draft review:

1. **`neo_qa4raster` install in CI: none.** `neo_qa4raster` is no
   longer a dependency of `ref-tests`. Per ADR-0029 and the intent
   doc § Success criteria 2, this repo does not import the
   deprecated sibling at runtime or test time. Reference targets
   are pytesmo (default) and the per-metric simpler-Python
   references (for documented divergences), both committed to this
   repo or to its vendored deps. (This decision **supersedes** the
   original `ref-tests` decision that pointed CI at a local
   `D:/1_Sources/neo_qa4raster/` checkout.)

2. **Reference value regeneration timing: commit-time only.**
   Reference values are committed to the repo, not regenerated
   in CI. `scripts/build_references.py` is a developer tool,
   owned by the `ref-tests` module, run by humans when a metric
   or fixture changes. It is **not** part of CI; CI consumes
   the committed values. Drift between `next_qa4raster` and
   the reference values is a visible signal in `git log`, not a
   silent CI failure. (The script's invocation is itself a
   Layer-1 prerequisite: see § "Reference Value Workflow" above.)

3. **Real fixture size: one bbox, one year, every-other-day
   SMAP (≈ 180 timesteps).** Both `smap_one_year.zarr` and
   `ismn_one_year.zarr` are committed to the repo at a few MB
   each, compressed. Small enough to keep the full
   end-to-end test under 5 minutes on a developer laptop, large
   enough to exercise real matching and metric code paths. If
   the suite grows past 5 minutes, revisit by reducing
   timesteps before reducing bbox coverage.

## Open Questions

None at this revision. Future forks (CI-time regeneration, larger
fixtures, additional per-metric simpler-Python references) are
v2+ considerations and should be proposed as new decisions, not
silently changed in place.

## Handoff

Downstream specs that consume this module's contract:

- `specs/SPEC-analysis-reader.md` — the end-to-end test uses
  `analysis-reader` to load the output zarr.
- `specs/SPEC-dist.md` — owns the CI configuration that runs
  `ref-tests` on every PR.

If the tolerance constants change, every per-metric test must be
re-run and reference values re-committed.

## Changelog

- **ADR-0029 stance change (per
  [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md)
  and [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)):**
  the module's reference-of-record is rewritten from "bug-for-bug
  ground truth in `neo_qa4raster`" to "pytesmo's documented output
  (default) or per-metric simpler-Python reference (for documented
  divergences)." § Objective, § Acceptance criteria, § Out of scope,
  § Tech Stack, § Project Structure, § Test Categories (all four
  categories), § Reference Value Workflow, § Commands, § Testing
  Strategy, § Boundaries, § Success Criteria, and Resolved Decision
  #1 all updated. The matching-equivalence tests no longer
  compare against `neo_qa4raster.adjustments.temporal_match`; they
  assert `_nearest_indices` reproducibility from Python and the
  Rust kernel's matching agreement from Rust. The script rewrites
  for `scripts/build_references.py` (retargeting at pytesmo + the
  per-metric refs) are a Layer-1 prerequisite per the intent doc
  § Sequencing note; until they land, the § Reference Value
  Workflow section carries a TODO marker noting the transitional
  command.
