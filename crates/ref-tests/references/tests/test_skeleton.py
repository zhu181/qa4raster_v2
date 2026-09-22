"""Tests for the per-metric simpler-Python references skeleton.

Task 21 — confirms each per-metric reference module exposes the
documented ``compute(...)`` function with the right signature and
that the stub raises ``NotImplementedError`` until Tasks 22-24 fill
in the bodies.

These tests do **not** test correctness — that's the implementing
task's job. They pin the surface so a future implementer knows what
shape to fill in and so a missing reference fails loudly during
CI rather than silently returning a wrong number.
"""

from __future__ import annotations

import inspect

import numpy as np
import pytest

from next_qa4raster_refs import (
    kendall_tau,
    mad,
    spearman_r,
    theil_sen_per_decade,
    tcol,
)


# --- signature pins ----------------------------------------------------


@pytest.mark.parametrize(
    "module,param_count",
    [
        (spearman_r, 2),
        (kendall_tau, 2),
        (mad, 2),
    ],
)
def test_pairwise_ref_compute_signature(module, param_count):
    """The pairwise per-metric refs take ``(x, y)`` (the same signature
    the Rust kernel calls)."""
    sig = inspect.signature(module.compute)
    assert len(sig.parameters) == param_count
    assert callable(module.compute)


def test_theil_sen_per_decade_signature():
    """The stability Theil-Sen ref takes ``(values, times_ns)``."""
    sig = inspect.signature(theil_sen_per_decade.compute)
    assert len(sig.parameters) == 2
    assert callable(theil_sen_per_decade.compute)


def test_tcol_signature():
    """The tcol ref takes ``(reference, cmp1, cmp2)`` and returns a
    3-tuple per the Rust kernel's ``TcolResult`` convention."""
    sig = inspect.signature(tcol.compute)
    assert len(sig.parameters) == 3
    assert callable(tcol.compute)


# --- Behaviour pins (Task 22 — pairwise refs are now implemented) ----


def test_pairwise_refs_return_finite_float_on_identity_input():
    """Pairwise refs are now implemented (Task 22). On a perfect-
    identity input (``x == y``) the three pairwise refs must return a
    finite ``float`` matching the documented scipy-style / R-type-7
    semantics:

    - ``spearman_r`` — 1.0 (Pearson on the averaged ranks).
    - ``kendall_tau`` — 1.0 (all pairs concordant).
    - ``mad`` — 0.0 (all per-element absolute differences are zero).

    These are the minimum behaviour pins for a working Task 22
    implementation; the algorithm-correctness tests in
    ``test_tie_handling.py`` cover the documented divergence from
    ``neo_qa4raster``'s PyTorch path (ADR-0014).
    """
    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    y = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    assert isinstance(spearman_r.compute(x, y), float)
    assert spearman_r.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)
    assert isinstance(kendall_tau.compute(x, y), float)
    assert kendall_tau.compute(x, y) == pytest.approx(1.0, abs=1.0e-12)
    assert isinstance(mad.compute(x, y), float)
    assert mad.compute(x, y) == pytest.approx(0.0, abs=1.0e-12)


def test_theil_sen_ref_returns_finite_float_on_linear_input():
    """Theil-Sen ref is now implemented (Task 23). On a perfect-linear
    input at one-year spacing the per-decade slope is exactly the
    per-year slope × 10.

    Per ADR-0012 the per-metric ref reproduces the Rust kernel's
    hand-rolled Julian-year axis (no ``chrono`` / ``time`` dep) and
    the median-of-pairwise-slopes + ×10 per-decade scaling. The
    minimum behaviour pin is a finite ``float`` matching
    ``scipy.stats.theilslopes`` semantics (which the Rust kernel
    targets per ``stats::theil_sen_per_decade``'s docstring). The
    algorithm-correctness tests live in ``test_theil_sen.py``.
    """
    values = np.array([0.1, 0.2, 0.3])
    # One Julian year = 31_557_600 s of ns = 31_557_600_000_000_000 ns.
    one_year_ns = 31_557_600 * 1_000_000_000
    times_ns = np.array([0, one_year_ns, 2 * one_year_ns], dtype=np.int64)
    got = theil_sen_per_decade.compute(values, times_ns)
    assert isinstance(got, float)
    # slope per year = 0.1; per-decade = 1.0.
    assert got == pytest.approx(1.0, abs=1.0e-12)


def test_tcol_ref_returns_three_tuple_with_beta_one_at_ref_ind():
    """Tcol ref is now implemented (Task 24). On a non-degenerate
    three-way input the per-metric ref returns ``(snr, err_std_scaled, beta)``
    for the reference dataset (``ref_ind = 0``), and the load-bearing
    invariant ``beta == 1.0`` holds — the per-metric ref encodes the
    ``err_std * beta`` scaling convention per
    [`ADR-0030`](../../docs/decisions/0030-tcol-err-std-beta-scaling.md)
    (the historical ``neo_qa4raster`` schema + ``specs/SCHEMA.md``).

    The minimum behaviour pin is a 3-tuple of ``float`` with
    ``beta[ref_ind] == 1.0`` exactly (within ``1e-12``). The full
    algorithm-correctness tests — including the
    ``err_std_scaled = err_std * beta`` ADR-0030 cross-check — live in
    ``test_tcol.py``.
    """
    ref = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    cmp1 = np.array([0.11, 0.21, 0.31, 0.41, 0.51])
    cmp2 = np.array([0.09, 0.19, 0.29, 0.39, 0.49])
    snr, err_std_scaled, beta = tcol.compute(ref, cmp1, cmp2)
    assert isinstance(snr, float)
    assert isinstance(err_std_scaled, float)
    assert isinstance(beta, float)
    # ``beta[ref_ind] == 1.0`` is the load-bearing ADR-0030 invariant.
    assert beta == pytest.approx(1.0, abs=1.0e-12)