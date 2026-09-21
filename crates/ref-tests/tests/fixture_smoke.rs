//! Smoke test: prove the committed `tiny_synthetic.zarr/`
//! opens cleanly via [`ref_tests::fixtures::AlignedFixture`]
//! and yields the expected shape.
//!
//! This is the **first integration test** for the ref-tests
//! crate. Task 15 adds the per-metric equivalence tests that
//! compare against `fixtures/expected/*.npy`; this file just
//! proves the fixture loader path works end-to-end so the
//! rest of the harness builds on top of a known-good round
//! trip.
//!
//! Per `specs/SPEC-ref-tests.md` § Acceptance criteria item 3,
//! "`fixtures/tiny_synthetic.zarr/` is committed". The
//! committed file is the 30-day × 4-pixel synthetic pair
//! produced by `tests/align/build_fixtures.py` + one
//! `align.reference_driven` call. If this test fails the
//! committed fixture is corrupt or the loader's path
//! resolution is wrong.

use ref_tests::fixtures::AlignedFixture;

#[test]
fn tiny_synthetic_fixture_loads_and_has_expected_shape() {
    let fx = AlignedFixture::open_tiny().expect("tiny_synthetic fixture should open");

    // 30 days × 4 pixels is the documented fixture shape
    // (see tests/align/build_fixtures.py N_DAYS=30, N_PIXELS=4).
    assert_eq!(fx.n_timesteps(), 30, "T");
    assert_eq!(fx.n_pixels(), 4, "N");

    // Every coord array has length N.
    assert_eq!(fx.lat.len(), 4);
    assert_eq!(fx.lon.len(), 4);
    assert_eq!(fx.gpi.len(), 4);

    // Time axis is monotonically increasing (the writer sorts;
    // the source reference.zarr had daily cadence starting at
    // 2020-01-01 UTC).
    assert_eq!(fx.time_ns.len(), 30);
    for w in fx.time_ns.windows(2) {
        assert!(w[1] > w[0], "time_ns must be strictly increasing");
    }

    // Each per-pixel column is length T and contains finite
    // floats (no NaN slots on the reference axis; the
    // comparison axis may have NaN for unmatched rows).
    for (i, col) in fx.reference.iter().enumerate() {
        assert_eq!(col.len(), 30, "ref column {i} length");
        for v in col {
            assert!(v.is_finite(), "ref column {i} has non-finite value {v}");
        }
    }
    for (i, col) in fx.comparison.iter().enumerate() {
        assert_eq!(col.len(), 30, "cmp column {i} length");
        // The comparison column may legitimately contain NaN
        // for unmatched rows (the build fixture drops every
        // other cmp timestep, so 15 of the 30 ref rows see no
        // comparison). Don't assert is_finite here — the
        // per-metric equivalence tests handle NaN slots in
        // Task 15.
        let _ = col;
    }
}
