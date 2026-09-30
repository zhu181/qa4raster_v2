"""Per-metric simpler-Python reference for ``tcol`` (snr, err_std, beta).

Implements the algorithm described in
[`ADR-0030`](../../docs/decisions/0030-tcol-err-std-beta-scaling.md)
(the tcol ``err_std * beta`` scaling convention):

- **SNR formula** is pytesmo-faithful (matches
  ``pytesmo.metrics.tcol.tcol`` as ported into
  ``crates/rust-core/src/metrics/tcol.rs``): for each dataset ``i``,
  ``snr[i] = 10 * log10(1 / |ratio - 1|)`` where
  ``ratio = (cov[i][i] * cov[j][k]) / (cov[i][j] * cov[i][k])``
  for the two other indices ``j, k``, with ``cov`` the 3×3 sample
  covariance matrix (``ddof = 1``). When ``|ratio - 1|`` is below
  machine epsilon the input is degenerate and SNR is ``+inf``
  (pytesmo's contract for the 0/0 case).

- **err_var / err_std** uses the same covariance matrix:
  ``err_var[i] = cov[i][i] - (cov[i][j] * cov[i][k]) / cov[j][k]``,
  clamped to ``>= 0`` to absorb floating-point round-off, then
  ``err_std[i] = sqrt(err_var[i])``.

- **beta** for ``ref_ind = 0`` (the reference series): ``beta[0] = 1.0``
  by definition (the regression of reference against itself = identity);
  for ``i in {1, 2}`` (the two comparison series),
  ``beta[i] = cov[ref][partner] / cov[i][partner]`` where ``partner``
  is the other non-reference index. ``beta[ref_ind]`` is therefore
  always exactly ``1.0`` — the load-bearing invariant for ADR-0030.

- **Scaled error std** is emitted to the ``err_std`` column:
  ``err_std_scaled = err_std * beta`` per
  ``crates/rust-core/src/metrics/tcol.rs::TcolResult.err_std_scaled``
  and the historical ``neo_qa4raster`` schema (preserved here for
  downstream compatibility). A **negative** ``beta`` yields NaN rather
  than a negative standard deviation (Task 108).

- **Not-well-posed triples yield NaN (Task 108).** Where the estimated
  error is at least as large as the whole signal — the noise-to-signal
  fraction ``|ratio - 1| > 1`` — ``snr`` is NaN rather than a negative dB
  value, and where ``beta < 0`` the scaled ``err_std`` is NaN. pytesmo
  returns the arithmetic result in both cases; on the real
  ISMN × SMAP × FY-3B 2017 Q3 run that produced ``snr`` down to -33.0 and
  ``err_std`` down to -0.166, neither of which is publishable. This is a
  deliberate, recorded divergence from pytesmo. The ``+inf`` SNR branch
  for a genuinely *answered* degenerate input (constant series) is
  **unchanged** — that is pytesmo's documented 0/0 contract, a
  categorically different thing from a violated well-posedness condition.

All-NaN result on degenerate inputs (fewer than ``_MIN_SAMPLES`` usable
triples, mismatched lengths, empty arrays), matching the Rust kernel's
``TcolResult::nan()`` guard.

**NaN handling (ADR-0038).** Unlike the pairwise family, ``tcol`` does
**not** propagate NaN. It drops every timestep at which *any* of the
three operands is NaN and computes on the surviving triples, requiring
at least ``_MIN_SAMPLES = 4`` of them. This is a deliberate divergence
from pytesmo, whose ``tcol`` runs ``np.cov`` and therefore propagates.

Two reasons, both load-bearing:

- ``tcol`` is a covariance *estimator* over a sample; its answer is a
  property of the distribution the triples were drawn from, so it is
  meaningful on however many complete triples exist. Propagating instead
  demands 100 % coverage of all three series, which yields exactly zero
  values on the real 2017-01-01..07 window (no pixel reaches 7 of 7
  co-valid timesteps) and gets strictly worse as the window grows.
- The 3×3 sample covariance with ``ddof = 1`` has rank at most
  ``m − 1``, so ``m ≥ 4`` is the smallest sample for which it can be full
  rank. Admitting ``m ∈ {2, 3}`` would divide by a structurally zero
  ``cov[j][k]`` and re-create the ``err_std == 0`` / ``snr == +inf``
  degeneracy that previously masqueraded as a result.

Note the ``+inf`` SNR branch for a genuinely *answered* but degenerate
input (constant series) is **unchanged** — that is pytesmo's documented
0/0 contract about degenerate *values*, categorically different from
missing data (ADR-0030).

The per-metric ref is the **scalar (ref-only) projection** of the
Rust kernel's ``TcolResult``: callers pass the per-pixel time series
``(reference, cmp1, cmp2)`` and get back the reference triple
``(snr[0], err_std_scaled[0], beta[0])``. The kernel iterates this over
every pixel; the per-metric ref makes the single-pixel case explicit
so unit tests can pin each branch of the algorithm without a
streaming fixture.
"""

from __future__ import annotations

import math

import numpy as np

# Position of the reference series in the input tuple. The per-metric
# ref signature pins ``(reference, cmp1, cmp2)`` and ``reference`` is
# always index 0 in the Rust kernel's ``tcol(x, y, z, ref_ind=0)`` call,
# matching pytesmo's default ``ref_ind = 0``.
_REF_IND = 0

# Minimum number of complete triples after the NaN drop. Mirrors
# ``TCOL_MIN_SAMPLES`` in ``crates/rust-core/src/metrics/tcol.rs``.
# 4 is the smallest sample for which a 3x3 covariance with ddof=1
# (rank <= m - 1) can be full rank. ADR-0038.
_MIN_SAMPLES = 4


def _cov_ddof1(a: np.ndarray, b: np.ndarray) -> float:
    """Sample covariance with ``ddof=1`` (matches ``numpy.cov(..., ddof=1)``).

    Returns a Python ``float`` so the downstream ``abs(...)`` and
    arithmetic don't carry dtype subtleties. ``n == 1`` would divide
    by zero — the caller's ``n < 2`` guard short-circuits before we
    reach here.
    """
    n = a.size
    return float(np.sum((a - a.mean()) * (b - b.mean())) / (n - 1))


def compute(
    reference: np.ndarray,
    cmp1: np.ndarray,
    cmp2: np.ndarray,
) -> tuple[float, float, float]:
    """Per-metric simpler-Python reference for tcol.

    Parameters
    ----------
    reference, cmp1, cmp2 : np.ndarray
        1-D arrays of equal length holding the per-pixel reference,
        first comparison, and second comparison series for one
        three-way tcol call.

    Returns
    -------
    tuple of (float, float, float)
        ``(snr, err_std_scaled, beta)`` — the 3-tuple the Rust kernel
        emits for the reference dataset per
        ``TcolResult.{snr, err_std_scaled, beta}[0]``.
        ``err_std_scaled`` is ``err_std * beta`` (the scaled convention
        matching the historical ``neo_qa4raster`` schema and
        ``specs/SCHEMA.md``); ``beta[ref_ind]`` is ``1.0`` exactly.

        Returns ``(nan, nan, nan)`` on degenerate inputs (fewer than
        ``_MIN_SAMPLES`` complete triples after the NaN drop, mismatched
        lengths, empty arrays), matching the Rust kernel's
        ``TcolResult::nan()`` guard.
    """
    reference = np.asarray(reference, dtype=np.float64).ravel()
    cmp1 = np.asarray(cmp1, dtype=np.float64).ravel()
    cmp2 = np.asarray(cmp2, dtype=np.float64).ravel()
    n = reference.size
    if n < 2 or cmp1.size != n or cmp2.size != n:
        return (float("nan"), float("nan"), float("nan"))

    # ADR-0038: drop every timestep where ANY operand is non-finite, then
    # require _MIN_SAMPLES survivors. `np.isfinite` also rejects +/-inf,
    # matching the Rust kernel's `is_finite` test — an infinite value is
    # not an observation either. (The real satellite/ISMN stores contain
    # no infinities, so this changes no measured count; it only closes the
    # gap where an `inf` would have entered the covariance as if it were
    # data.) This also keeps the rule identical to the pairwise
    # compaction in `stream::compact_finite_pairs` (ADR-0039).
    keep = np.isfinite(reference) & np.isfinite(cmp1) & np.isfinite(cmp2)
    m = int(np.count_nonzero(keep))
    if m < _MIN_SAMPLES:
        return (float("nan"), float("nan"), float("nan"))
    if m != n:
        reference = reference[keep]
        cmp1 = cmp1[keep]
        cmp2 = cmp2[keep]
        n = m

    cols = (reference, cmp1, cmp2)

    # 3x3 covariance matrix with ddof=1 (matches
    # ``crates/rust-core/src/metrics/tcol.rs::cov3`` and pytesmo).
    cov = [[_cov_ddof1(cols[i], cols[j]) for j in range(3)] for i in range(3)]

    # SNR: per-dataset signal-to-noise ratio. ``ratio`` is the
    # Gruber-formula covariance ratio (1.0 when the three datasets
    # share perfect signal); the ``+inf`` branch handles the literal
    # 0/0 case (degenerate / identical / constant datasets) the same
    # way the Rust kernel's ``absdiff > 1.0e-300`` guard does — in
    # Rust, ``0.0_f64 / 0.0_f64`` evaluates to NaN, the absdiff chain
    # yields NaN, and the ``NaN > 1.0e-300`` comparison is ``false``,
    # so the else branch fires ``f64::INFINITY``. Python raises
    # ``ZeroDivisionError`` on literal ``0.0 / 0.0`` so we replicate
    # the Rust behaviour explicitly: detect the degenerate branch
    # (denominator zero, ratio zero, or NaN) and emit ``+inf``.
    snr_out = [0.0, 0.0, 0.0]
    for i in range(3):
        other = [j for j in range(3) if j != i]
        denom = cov[i][other[0]] * cov[i][other[1]]
        numer = cov[i][i] * cov[other[0]][other[1]]
        if denom == 0.0 or numer == 0.0:
            # Degenerate: matches Rust's ``0/0 → NaN → +inf`` path.
            snr_out[i] = float("inf")
            continue
        ratio = numer / denom
        absdiff = abs(abs(ratio) - 1.0)
        if absdiff <= 1.0e-300:
            snr_out[i] = float("inf")
            continue
        v = 10.0 * math.log10(1.0 / absdiff)
        # Task 108: a negative SNR means the estimated error is at least
        # as large as the whole signal -- i.e. no valid three-way
        # decomposition exists for this triple. pytesmo returns the
        # arithmetic result (measured -33.0 dB on ISMN x SMAP x FY-3B,
        # 2017 Q3); we return NaN, matching the Rust kernel and
        # SPEC-rust-core Task 108. The ``+inf`` branch above is
        # pytesmo's documented 0/0 contract and is unchanged.
        snr_out[i] = float("nan") if v < 0.0 else v

    # err_var / err_std: variance of the regression residual when
    # regressing dataset i against the geometric mean of the other
    # two. Clamped at 0 to absorb floating-point round-off (a negative
    # ``err_var`` from round-off would make ``sqrt`` return NaN).
    err_var = [0.0, 0.0, 0.0]
    for i in range(3):
        other = [j for j in range(3) if j != i]
        denom = cov[other[0]][other[1]]
        if denom == 0.0:
            # Degenerate: ``0/0`` would be NaN; clamp to 0 (the
            # residual variance is undefined but the residual std
            # converges to 0 for a constant series anyway).
            err_var[i] = 0.0
        else:
            err_var[i] = cov[i][i] - (cov[i][other[0]] * cov[i][other[1]]) / denom
    err_std = [max(0.0, v) ** 0.5 for v in err_var]

    # beta: 1.0 for the reference series by construction; for the
    # comparison series, the OLS slope of (reference, partner)
    # covariance against (this, partner) covariance, where ``partner``
    # is the OTHER non-reference index. A near-zero denominator
    # returns NaN (matches the Rust kernel's ``denom.abs() < 1.0e-300``
    # guard).
    other_a = (_REF_IND + 1) % 3
    other_b = (_REF_IND + 2) % 3
    beta_out = [0.0, 0.0, 0.0]
    for i in range(3):
        if i == _REF_IND:
            beta_out[i] = 1.0
        else:
            partner = other_a if i == other_b else other_b
            denom = cov[i][partner]
            beta_out[i] = float("nan") if abs(denom) < 1.0e-300 else cov[_REF_IND][partner] / denom

    # Scaled error std per ADR-0030: emit ``err_std * beta`` to the
    # ``err_std`` column. NaN beta * finite err_std → NaN; that is
    # the documented behaviour for the degenerate 0/0 branch.
    #
    # Task 108 adds a second condition: ``err_std`` itself is clamped to
    # ``>= 0`` above, but ``beta`` is not, and a negative beta (an
    # anti-correlated pair of products) would turn a finite err_std into
    # a *negative* standard deviation -- measured -0.166 on the 2017 Q3
    # run, from ``beta = -24.68``. So a negative beta also yields NaN.
    # This matches the Rust kernel exactly (ADR-0029).
    err_scaled = [
        (
            float("nan")
            if (beta_out[i] != beta_out[i] or beta_out[i] < 0.0)
            else err_std[i] * beta_out[i]
        )
        for i in range(3)
    ]

    return (
        float(snr_out[_REF_IND]),
        float(err_scaled[_REF_IND]),
        float(beta_out[_REF_IND]),
    )
