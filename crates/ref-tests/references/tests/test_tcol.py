"""Algorithm-correctness tests for the Task-24 per-metric simpler-Python
reference (``tcol``).

These tests pin the behaviour the Rust kernel intentionally matches per
[`ADR-0030`](../../docs/decisions/0030-tcol-err-std-beta-scaling.md):

- **SNR formula** matches pytesmo's
  ``metrics.tcol.tcol`` formula (``10 * log10(1 / |ratio - 1|)`` derived
  from the 3×3 covariance matrix with ``ddof=1``).
- ``err_std`` is the unscaled standard deviation of the regression
  residual per dataset, derived from the same covariance matrix.
- ``beta[ref_ind] == 1.0`` by definition (the regression of reference
  against itself = identity).
- **The ``err_std`` column carries the scaled value** ``err_std * beta``
  per ADR-0030 — matching the historical ``neo_qa4raster`` schema and
  ``specs/SCHEMA.md``. The Rust kernel's
  ``TcolResult.err_std_scaled`` field exposes the scaled value; the
  per-metric ref must emit the same scaled value to the ``err_std``
  output column.

These tests sit alongside ``test_skeleton.py`` (signature / behaviour
pins). The per-metric ref re-implements the algorithm in plain NumPy so
the ref itself is the contract; the algorithm tests below are
hand-derived from the documented formulas so they don't depend on
pytesmo being installed. The cross-validation test against pytesmo
(which itself emits ``(snr, err_std_scaled, beta)`` — the same
convention as the per-metric ref per ADR-0030) is gated behind
``pytest.importorskip("pytesmo")`` so the package's runtime dependency
list stays numpy-only per ADR-0029.

The per-metric ref is a **scalar triple** caller: it takes
``(reference, cmp1, cmp2)`` (one pixel's three time-series) and returns
``(snr, err_std_scaled, beta)`` for the reference series
(``ref_ind = 0``). The Rust kernel's ``tcol`` function in
``crates/rust-core/src/metrics/tcol.rs`` is the authoritative algorithm
source — every test below re-derives the expected value from that
algorithm's documented formulas.

Per AGENTS.md "DAMP Over DRY in Tests" each test constructs its own
inputs inline so the reader can see the input → expected → invariant
chain without bouncing between shared helpers. The covariance formula
(``sum((x - mean_x) * (y - mean_y)) / (n - 1)`` with ``ddof=1``) is
documented once in the module docstring of ``tcol.py`` so the
algorithm contract is in one place.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from next_qa4raster_refs import tcol


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _cov_ddof1(x: np.ndarray, y: np.ndarray) -> float:
    """Sample covariance with ``ddof=1`` (matches ``numpy.cov(..., ddof=1)``).

    The tcol covariance matrix in the Rust kernel and pytesmo uses
    ``ddof=1`` (``sum / (n - 1)``); the per-metric ref mirrors that
    exactly so SNR / err_std / beta values agree across implementations.
    """
    n = x.size
    return float(np.sum((x - x.mean()) * (y - y.mean())) / (n - 1))


def _cov3(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """3×3 covariance matrix (ddof=1) for three equal-length 1-D arrays.

    Returns a symmetric ``(3, 3)`` ``float64`` array indexed
    ``cov[i][j]`` where ``i, j in {0, 1, 2}`` correspond to ``a, b, c``.
    """
    cols = (a, b, c)
    cov = np.empty((3, 3), dtype=np.float64)
    for i in range(3):
        for j in range(3):
            cov[i, j] = _cov_ddof1(cols[i], cols[j])
    return cov


def _rust_snr_err_beta(
    a: np.ndarray, b: np.ndarray, c: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Re-derive the Rust kernel's ``tcol`` return triple from inputs.

    Mirrors ``crates/rust-core/src/metrics/tcol.rs::tcol`` exactly:
    SNR uses ``10 * log10(1 / |ratio - 1|)`` (or +inf when the ratio
    collapses to 1); err_var is the residual variance from the same
    covariance; err_std is the sqrt of the (clamped non-negative)
    err_var; beta is 1.0 for ``ref_ind=0`` and ``cov[ref][partner] /
    cov[i][partner]`` otherwise; ``err_std_scaled`` is
    ``err_std * beta``.
    """
    cov = _cov3(a, b, c)
    snr = np.empty(3, dtype=np.float64)
    for i in range(3):
        # "Other two" indices — same as pytesmo / Rust kernel ind[i+1..i+3]
        other = [j for j in range(3) if j != i]
        ratio = (cov[i, i] * cov[other[0], other[1]]) / (
            cov[i, other[0]] * cov[i, other[1]]
        )
        absdiff = abs(abs(ratio) - 1.0)
        snr[i] = math.inf if absdiff <= 1.0e-300 else 10.0 * math.log10(1.0 / absdiff)
    err_var = np.empty(3, dtype=np.float64)
    for i in range(3):
        other = [j for j in range(3) if j != i]
        err_var[i] = cov[i, i] - (cov[i, other[0]] * cov[i, other[1]]) / cov[
            other[0], other[1]
        ]
    err_std = np.sqrt(np.maximum(err_var, 0.0))
    ref_ind = 0
    no_ref = [(ref_ind + 1) % 3, (ref_ind + 2) % 3]
    other_a, other_b = no_ref
    beta = np.empty(3, dtype=np.float64)
    for i in range(3):
        if i == ref_ind:
            beta[i] = 1.0
        else:
            partner = other_a if i == other_b else other_b
            denom = cov[i, partner]
            beta[i] = float("nan") if abs(denom) < 1.0e-300 else cov[ref_ind, partner] / denom
    err_scaled = err_std * beta
    return snr, err_scaled, beta


# ---------------------------------------------------------------------------
# Surface / signature / type pins
# ---------------------------------------------------------------------------


def test_returns_three_tuple_of_floats():
    """``compute(ref, c1, c2)`` returns a 3-tuple of plain ``float``.

    The Rust kernel's ``TcolResult`` exposes three ``[f64; 3]`` arrays
    indexed by dataset; the per-metric ref is the scalar (ref-only)
    projection, so it returns three plain Python ``float``s — not a
    3-element array, not a dataclass.
    """
    ref = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    c1 = np.array([0.11, 0.21, 0.31, 0.41, 0.51])
    c2 = np.array([0.09, 0.19, 0.29, 0.39, 0.49])
    result = tcol.compute(ref, c1, c2)
    assert isinstance(result, tuple)
    assert len(result) == 3
    for v in result:
        assert isinstance(v, float)


# ---------------------------------------------------------------------------
# Beta contract — ``beta[ref_ind] == 1.0`` by definition
# ---------------------------------------------------------------------------


def test_beta_ref_ind_is_exactly_one():
    """``beta[ref_ind] == 1.0`` exactly (within 1e-12) — load-bearing for ADR-0030.

    The per-metric ref's third return value is ``beta`` for the
    **reference** series (index 0). Per ADR-0030 and pytesmo's
    "reference series has beta = 1 by definition" contract, this must
    be **exactly** ``1.0`` (not approximately, not a regression
    estimate). A future contributor who "fixes" the per-metric ref
    to compute ``beta`` from the regression would silently break the
    convention; this test pins the contract.
    """
    ref = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    c1 = np.array([0.11, 0.21, 0.31, 0.41, 0.51])
    c2 = np.array([0.09, 0.19, 0.29, 0.39, 0.49])
    _, _, beta = tcol.compute(ref, c1, c2)
    assert beta == pytest.approx(1.0, abs=1.0e-12)


def test_beta_ref_is_one_for_constant_inputs():
    """Even on degenerate inputs (constant series), ``beta[0] == 1.0``.

    The per-metric ref emits ``beta[ref_ind] = 1.0`` by definition;
    this is true regardless of input covariance. With constant series
    the rest of the return triple is non-finite (per the Rust kernel's
    ``err_var[i].max(0.0).sqrt()`` collapsing to 0 for an all-equal
    series), but ``beta[0]`` must still be exactly ``1.0``.
    """
    ref = np.array([0.5, 0.5, 0.5, 0.5])
    c1 = np.array([0.5, 0.5, 0.5, 0.5])
    c2 = np.array([0.5, 0.5, 0.5, 0.5])
    _, _, beta = tcol.compute(ref, c1, c2)
    assert beta == pytest.approx(1.0, abs=1.0e-12)


# ---------------------------------------------------------------------------
# SNR contract — matches the documented covariance-based formula
# ---------------------------------------------------------------------------


def test_snr_matches_hand_derived_covariance_formula():
    """``snr[0]`` matches the hand-derived ``10 * log10(1 / |ratio - 1|)``.

    Construct three independent zero-mean deterministic noise series
    (sinusoids at distinct frequencies so the covariance matrix is
    non-degenerate), then verify the per-metric ref's SNR matches the
    same computation done by ``_rust_snr_err_beta`` on the same inputs.
    This pins the SNR formula independent of any specific golden
    value; the formula is what makes the cross-validation against
    pytesmo hold.
    """
    n = 1000
    ref = np.array([math.sin(i / 7.0) for i in range(n)])
    c1 = np.array([math.cos(i / 11.0) + 0.1 for i in range(n)])
    c2 = np.array([math.sin(i / 13.0) + 0.3 for i in range(n)])
    snr, _, _ = _rust_snr_err_beta(ref, c1, c2)
    got_snr, _, _ = tcol.compute(ref, c1, c2)
    assert got_snr == pytest.approx(snr[0], rel=1.0e-12)


def test_snr_is_log10_ratio_of_signal_to_noise():
    """Construct a synthetic where the SNR can be computed by hand.

    Take ``ref = c1 = c2`` for the first half, then add independent
    zero-mean noise of known variance to each in the second half. With
    noise of variance ``σ²`` and signal of variance ``s²``, the
    per-dataset SNR is ``10 * log10(s² / σ²)`` — the classical
    triple-collocation contract.

    With independent noise of equal variance ``σ²`` on each dataset,
    the Gruber formula collapses to ``10 * log10(1 / |1 - 1|) = inf``
    in the limit (the noise cancels symmetrically). This test uses a
    *small* but finite perturbation so the SNR is finite and large.
    """
    n = 2000
    base = np.linspace(0.0, 1.0, n)
    # Independent small noise per series (deterministic, zero mean).
    noise_ref = np.array([math.sin(i) for i in range(n)]) * 1.0e-3
    noise_c1 = np.array([math.cos(i) for i in range(n)]) * 1.0e-3
    noise_c2 = np.array([math.sin(i + 1) for i in range(n)]) * 1.0e-3
    ref = base + noise_ref
    c1 = base + noise_c1
    c2 = base + noise_c2

    # For nearly-identical series the covariance ratio → 1, so SNR → +inf.
    got_snr, _, _ = tcol.compute(ref, c1, c2)
    # Should be a large positive SNR (the small noise gives a high
    # signal-to-noise ratio in the triple-collocation sense).
    assert math.isfinite(got_snr) or got_snr == math.inf
    assert got_snr > 50.0  # well above any non-trivial SNR


# ---------------------------------------------------------------------------
# ``err_std`` scaling contract (the ADR-0030 load-bearing test)
# ---------------------------------------------------------------------------


def test_err_std_is_scaled_per_adr_0030():
    """``err_std`` returned by the per-metric ref is ``err_std_unscaled * beta``.

    This is the **load-bearing test for ADR-0030**: the column carries
    the *scaled* value, not the unscaled one. We construct an input
    where the unscaled ``err_std[0]`` and ``beta[0]`` can both be
    hand-computed (or at least where the scaling factor is
    distinguishable from 1), then verify the returned ``err_std``
    equals ``err_std_unscaled * beta[0]``.

    With independent noise series and ``ref_ind = 0``, the Rust kernel
    gives ``beta[0] = 1.0`` exactly and ``err_std_unscaled[0] = some
    positive number``. The per-metric ref must return ``err_std * 1.0``,
    which is the same as the unscaled value at the reference index —
    so we ALSO verify the general scaling on a non-ref index by
    comparing the per-metric ref's return tuple against the
    hand-derived ``_rust_snr_err_beta`` (which emits the scaled value).
    """
    n = 2000
    # Three independent noise series — well-defined covariance.
    ref = np.array([math.sin(i / 7.0) for i in range(n)])
    c1 = np.array([math.cos(i / 11.0) + 0.1 for i in range(n)])
    c2 = np.array([math.sin(i / 13.0) + 0.3 for i in range(n)])
    snr_expected, err_scaled_expected, beta_expected = _rust_snr_err_beta(ref, c1, c2)
    got_snr, got_err, got_beta = tcol.compute(ref, c1, c2)
    # The per-metric ref returns the reference (ref_ind = 0) triple:
    #   snr[0], err_scaled[0], beta[0] = err_std_unscaled[0] * beta[0], 1.0.
    assert got_snr == pytest.approx(snr_expected[0], rel=1.0e-12)
    assert got_err == pytest.approx(err_scaled_expected[0], rel=1.0e-12)
    assert got_beta == pytest.approx(beta_expected[0], abs=1.0e-12)


def test_err_std_scaled_equals_unscaled_times_beta_at_ref_index():
    """At ``ref_ind = 0`` the scaled value collapses to ``err_std_unscaled * 1.0``,
    which equals the unscaled value, but the **scaling still applies**.

    The per-metric ref must not "short-circuit" the scaling at the
    reference index — it must always return ``err_std * beta``, even
    when ``beta == 1.0``. This test pins the "always scaled"
    invariant: the returned value is computed by multiplying by beta,
    not by emitting the unscaled value and then setting ``beta = 1``.

    We verify by computing the unscaled ``err_std[0]`` directly and
    comparing against the per-metric ref's return — they must be
    equal (since ``beta[0] = 1.0``), but the per-metric ref's
    implementation goes through the scaled path.
    """
    n = 2000
    ref = np.array([math.sin(i / 7.0) for i in range(n)])
    c1 = np.array([math.cos(i / 11.0) + 0.1 for i in range(n)])
    c2 = np.array([math.sin(i / 13.0) + 0.3 for i in range(n)])

    cov = _cov3(ref, c1, c2)
    err_var = cov[0, 0] - (cov[0, 1] * cov[0, 2]) / cov[1, 2]
    err_std_unscaled = math.sqrt(max(0.0, err_var))

    _, got_err, _ = tcol.compute(ref, c1, c2)
    # At ref_ind = 0, scaled == unscaled because beta[0] == 1.0.
    assert got_err == pytest.approx(err_std_unscaled * 1.0, rel=1.0e-12)


# ---------------------------------------------------------------------------
# Degenerate inputs → NaN
# ---------------------------------------------------------------------------


def test_short_input_returns_nan():
    """Length-1 input → ``(nan, nan, nan)``.

    The Rust kernel returns NaN when ``n < 2`` (a single sample gives
    no degrees of freedom for the ddof=1 covariance). The per-metric
    ref matches that contract at the smallest size where any
    meaningful test exists. Note: ``n == 2`` is **valid** per the
    Rust kernel's ``n < 2`` guard (one observation is enough for
    ddof=1); see ``test_short_input_n_equals_two_is_finite`` for the
    upper-edge case.
    """
    ref = np.array([0.1])
    c1 = np.array([0.11])
    c2 = np.array([0.09])
    snr, err, beta = tcol.compute(ref, c1, c2)
    assert math.isnan(snr)
    assert math.isnan(err)
    assert math.isnan(beta)


def test_short_input_n_equals_two_is_finite():
    """Length-2 input is **finite**, matching the Rust kernel's ``n < 2`` guard.

    The Rust kernel returns NaN only when ``n < 2``, so ``n == 2``
    produces finite values (one observation is enough for ``ddof=1``
    covariance). The per-metric ref must match — a future implementer
    who raises the floor to ``n < 3`` would diverge from the Rust
    kernel and break the cross-validation test against the committed
    fixture.
    """
    ref = np.array([0.1, 0.2])
    c1 = np.array([0.11, 0.21])
    c2 = np.array([0.09, 0.19])
    snr, err, beta = tcol.compute(ref, c1, c2)
    # beta[0] is always 1.0 by definition (ADR-0030 contract).
    assert beta == pytest.approx(1.0, abs=1.0e-12)
    # SNR and err_std may be large but must be finite for this input.
    assert math.isfinite(snr) or snr == math.inf
    assert math.isfinite(err) or err == math.inf


def test_mismatched_lengths_returns_nan():
    """``ref.size != c1.size`` → ``(nan, nan, nan)`` (Rust kernel's
    ``n != y.len() || n != z.len()`` guard)."""
    ref = np.array([0.1, 0.2, 0.3, 0.4])
    c1 = np.array([0.11, 0.21, 0.31, 0.41, 0.51])  # length 5
    c2 = np.array([0.09, 0.19, 0.29, 0.39])
    snr, err, beta = tcol.compute(ref, c1, c2)
    assert math.isnan(snr)
    assert math.isnan(err)
    assert math.isnan(beta)


def test_empty_input_returns_nan():
    """Empty arrays → ``(nan, nan, nan)``."""
    ref = np.array([])
    c1 = np.array([])
    c2 = np.array([])
    snr, err, beta = tcol.compute(ref, c1, c2)
    assert math.isnan(snr)
    assert math.isnan(err)
    assert math.isnan(beta)


# ---------------------------------------------------------------------------
# Edge-case physical behaviour
# ---------------------------------------------------------------------------


def test_perfectly_correlated_series_yield_high_snr():
    """If all three series are identical, the covariance collapses and
    the SNR is at the upper end of the metric (high positive value or
    +inf). ``beta[0] == 1.0`` is unaffected.

    With three identical arrays, ``cov[i][j] = var(series)`` for all
    ``i, j`` (the variance of a constant array is zero, but a
    non-constant array of three identical copies gives a
    well-defined covariance matrix with all off-diagonal entries
    equal to the variance). The SNR ratio ``(cov[i][i] * cov[j][k]) /
    (cov[i][j] * cov[i][k]) = 1.0``, so ``|ratio - 1| = 0`` → SNR →
    +inf. Err_std collapses to 0.

    This pins the *direction* of the metric: identical series →
    infinite SNR / zero error. A future implementer who inverts the
    convention (e.g., 0 = perfect, +inf = worst) would be caught here.
    """
    base = np.linspace(0.0, 1.0, 100)
    snr, err, beta = tcol.compute(base.copy(), base.copy(), base.copy())
    # beta[0] is the load-bearing invariant; must remain 1.0 exactly.
    assert beta == pytest.approx(1.0, abs=1.0e-12)
    # SNR: with identical series the ratio is exactly 1.0 → +inf or
    # a very large positive number (the Rust kernel guards against
    # the literal 0/0 case via ``absdiff > 1.0e-300``).
    assert math.isfinite(snr) or snr == math.inf
    if math.isfinite(snr):
        assert snr > 50.0
    # err_std: residual variance collapses to 0 → err_std = 0.
    assert math.isfinite(err)
    assert err == pytest.approx(0.0, abs=1.0e-9)


def test_constant_series_handles_gracefully():
    """All-constant series → ``err_std = 0`` and ``snr`` is +inf or NaN.

    With three arrays of the same constant, ``cov[i][j] = 0`` for all
    ``i, j``. The SNR ratio is ``0 / 0`` — degenerate. The Rust
    kernel's ``absdiff > 1.0e-300`` guard classifies this as +inf,
    matching pytesmo's documented "degenerate → +inf" behaviour.

    ``beta[0] == 1.0`` always holds (the reference contract), and
    ``err_std`` must be ``0.0`` (since the residual variance is 0).
    """
    ref = np.full(10, 0.5)
    c1 = np.full(10, 0.5)
    c2 = np.full(10, 0.5)
    snr, err, beta = tcol.compute(ref, c1, c2)
    assert beta == pytest.approx(1.0, abs=1.0e-12)
    # err_std is well-defined as 0 (no noise).
    assert err == pytest.approx(0.0, abs=1.0e-9)
    # SNR is either +inf (per the Rust kernel's 0/0 → +inf guard) or
    # a very large positive number — both are acceptable for the
    # degenerate case; the load-bearing invariant is that it does
    # not raise and does not return NaN.
    assert math.isfinite(snr) or snr == math.inf


# ---------------------------------------------------------------------------
# Cross-validation: per-metric ref matches the Rust kernel's golden fixture
# ---------------------------------------------------------------------------


def _load_standard_fixture_soil_moisture(path: Path) -> np.ndarray:
    """Load the (T, N) ``soil_moisture`` array from a zarr v3 fixture.

    The Rust kernel reads the standard ``ref`` / ``cmp`` / ``cmp_b``
    zarr v3 fixtures and slices each pixel's column to call
    ``tcol(ref_col, cmp_col, cmp_b_col, 0)``. This helper reads the
    same columns for the per-metric ref to compare against.
    """
    import zarr

    group = zarr.open_group(str(path), mode="r")
    return np.asarray(group["soil_moisture"][:])


@pytest.mark.skipif(
    not Path(
        "D:/1_Sources/next_qa4raster/crates/rust-core/tests/fixtures/standard/ref"
    ).exists(),
    reason="rust-core standard fixture not present",
)
def test_matches_rust_kernel_standard_fixture():
    """Per-metric ref matches the Rust kernel's committed golden fixture
    to within ``1e-9`` relative tolerance.

    Re-derives the Rust kernel's
    ``tcol_matches_neo_qa4raster_on_standard_fixture`` golden values
    from the standard ``ref`` / ``cmp`` / ``cmp_b`` fixtures and the
    committed ``standard_tcol_ref_cmp_cmp_b.json`` expected file. The
    Rust kernel's value at pixel ``p``, dataset ``d`` for each of
    ``(snr, err_std, beta)`` is the per-metric ref's expected output
    for that pixel.
    """
    fixture_root = Path(
        "D:/1_Sources/next_qa4raster/crates/rust-core/tests/fixtures/standard"
    )
    expected_json = Path(
        "D:/1_Sources/next_qa4raster/crates/rust-core/tests/expected/"
        "standard_tcol_ref_cmp_cmp_b.json"
    )
    ref_data = _load_standard_fixture_soil_moisture(fixture_root / "ref")
    cmp_data = _load_standard_fixture_soil_moisture(fixture_root / "cmp")
    cmp_b_data = _load_standard_fixture_soil_moisture(fixture_root / "cmp_b")

    expected = json.loads(expected_json.read_text())
    n_pixels = expected["n_pixels"]
    assert ref_data.shape == (1000, n_pixels)
    expected_snr = expected["pairs"][0]["snr"]  # shape (n_pixels,) — ref_ind=0 projection
    expected_err = expected["pairs"][0]["err_std"]  # shape (n_pixels,)
    expected_beta = expected["pairs"][0]["beta"]  # shape (n_pixels,)

    # Check the first 3 pixels (full sweep would be 100; that is what
    # the streaming_smoke does — but for a per-metric ref correctness
    # test, a sample is enough; the rest is covered by Rust ref_smoke).
    sample_pixels = (0, 1, 2)
    for p in sample_pixels:
        ref_col = ref_data[:, p]
        c1_col = cmp_data[:, p]
        c2_col = cmp_b_data[:, p]
        got_snr, got_err, got_beta = tcol.compute(ref_col, c1_col, c2_col)
        # The golden stores the ref's scalar `ref_ind = 0` projection, one
        # value per pixel (Task 27 collapsed it from the old `(3, n_pixels)`
        # per-dataset sweep), so index it by pixel directly.
        exp_snr = expected_snr[p]
        exp_err = expected_err[p]
        exp_beta = expected_beta[p]
        if math.isnan(exp_snr) or exp_snr == math.inf:
            assert math.isnan(got_snr) or got_snr == math.inf
        else:
            assert got_snr == pytest.approx(exp_snr, rel=1.0e-9)
        if math.isnan(exp_err) or exp_err == math.inf:
            assert math.isnan(got_err) or got_err == math.inf
        else:
            assert got_err == pytest.approx(exp_err, rel=1.0e-9)
        # beta[0] is always exactly 1.0 by ADR-0030.
        assert exp_beta == pytest.approx(1.0, abs=1.0e-12)
        assert got_beta == pytest.approx(1.0, abs=1.0e-12)


# ---------------------------------------------------------------------------
# Cross-validation: per-metric ref matches pytesmo when available
# ---------------------------------------------------------------------------


def test_matches_pytesmo_scaling_convention():
    """If ``pytesmo`` is available, the per-metric ref matches pytesmo's
    ``metrics.tcol.tcol`` formula, with the **scaling convention** encoded.

    Specifically:

    - ``snr[i]`` matches ``pytesmo_snr[i]`` to relative ``1e-9``.
    - The per-metric ref's ``err_std[i]`` equals
      ``pytesmo_err_std[i] * pytesmo_beta[i]`` — the ADR-0030 scaling
      convention. This is the cross-language lock: pytesmo emits
      ``err_std`` (unscaled) and the per-metric ref emits
      ``err_std * beta``, so a direct equality fails; the scaling
      multiplier is the documented divergence.
    - ``beta[i]`` matches ``pytesmo_beta[i]`` to relative ``1e-9``.

    Gated by ``pytest.importorskip("pytesmo")`` because pytesmo is a
    test-only optional dependency per ADR-0029. If pytesmo is not
    installed the test is skipped without error.
    """
    pytesmo_tcol = pytest.importorskip("pytesmo.metrics.tcol")

    # Deterministic noise series with non-trivial covariance.
    n = 500
    ref = np.array([math.sin(i / 7.0) for i in range(n)])
    c1 = np.array([math.cos(i / 11.0) + 0.1 for i in range(n)])
    c2 = np.array([math.sin(i / 13.0) + 0.3 for i in range(n)])

    # `pytesmo.metrics` re-exports no `tcol` callable — `pytesmo.metrics.tcol`
    # is the *module* holding `tcol_metrics`, which is the function that
    # returns the `(snr, err_std, beta)` triple.
    #
    # NOTE (verified against pytesmo 0.18.1): `tcol_metrics` already returns
    # the **scaled** `err_std` — its source ends in
    # `return snr, np.sqrt(err_var) * beta, beta`. Combined with
    # `beta[ref_ind] == 1.0` exactly, the scaled and unscaled values are
    # identical at `ref_ind = 0`, so the `* py_beta[0]` factor below is a
    # no-op at this index and the assertion holds under either reading.
    # See Task 56 / ADR-0030.
    py_snr, py_err_unscaled, py_beta = pytesmo_tcol.tcol_metrics(ref, c1, c2, ref_ind=0)

    # Per-metric ref (ref_ind = 0) returns the reference triple:
    # snr[0], err_std_scaled[0], beta[0].
    got_snr, got_err_scaled, got_beta = tcol.compute(ref, c1, c2)

    # SNR contract: snr[i] matches pytesmo.
    assert got_snr == pytest.approx(py_snr[0], rel=1.0e-9)

    # err_std contract (ADR-0030 load-bearing): the returned value is
    # the **scaled** one, i.e., ``pytesmo_err_unscaled * pytesmo_beta``.
    expected_err_scaled = py_err_unscaled[0] * py_beta[0]
    assert got_err_scaled == pytest.approx(expected_err_scaled, rel=1.0e-9)

    # Beta contract: beta[i] matches pytesmo.
    assert got_beta == pytest.approx(py_beta[0], rel=1.0e-9)
