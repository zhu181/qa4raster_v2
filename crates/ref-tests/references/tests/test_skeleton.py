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


# --- NotImplementedError pins -----------------------------------------


def test_pairwise_refs_raise_not_implemented():
    """Pairwise stubs raise ``NotImplementedError`` until Task 22
    fills in scipy-style average ranks (Spearman, Kendall) and
    R-type-7 quantile (MAD)."""
    x = np.array([1.0, 2.0, 3.0])
    y = np.array([1.0, 2.0, 3.0])
    for module in [spearman_r, kendall_tau, mad]:
        with pytest.raises(NotImplementedError):
            module.compute(x, y)


def test_theil_sen_ref_raises_not_implemented():
    """Theil-Sen stub raises ``NotImplementedError`` until Task 23
    fills in the hand-rolled Julian-year axis + median-of-pairwise-
    slopes + per-decade scaling (per ADR-0012)."""
    values = np.array([0.1, 0.2, 0.3])
    times_ns = np.array(
        [0, 86_400 * 1_000_000_000, 86_400 * 2_000_000_000],
        dtype=np.int64,
    )
    with pytest.raises(NotImplementedError):
        theil_sen_per_decade.compute(values, times_ns)


def test_tcol_ref_raises_not_implemented():
    """Tcol stub raises ``NotImplementedError`` until Task 24 fills
    in the ``(snr, err_std * beta, beta)`` convention per ADR-0030."""
    ref = np.array([0.1, 0.2, 0.3])
    cmp1 = np.array([0.11, 0.21, 0.31])
    cmp2 = np.array([0.09, 0.19, 0.29])
    with pytest.raises(NotImplementedError):
        tcol.compute(ref, cmp1, cmp2)
