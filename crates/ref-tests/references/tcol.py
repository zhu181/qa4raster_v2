"""Per-metric simpler-Python reference for ``tcol`` (snr, err_std, beta).

Implements the algorithm described in
[`ADR-0030`](../../docs/decisions/0030-tcol-err-std-beta-scaling.md)
(the tcol ``err_std * beta`` scaling convention; ADR is in flight per
``docs/audits/per-metric-classification.md`` § "Flagged for new ADR"):

- SNR formula itself is pytesmo-faithful:
  ``10 * (1 / |reference - cmp|).log10()`` averaged over the relevant
  pairs (matches ``pytesmo.metrics.tcol``).
- ``beta[ref_ind] == 1.0`` by definition, matching pytesmo's
  "reference series has beta = 1 by definition" contract.
- **Scaled error std** is emitted to the ``err_std`` column:
  ``err_std_scaled = err_std * beta`` per
  ``crates/rust-core/src/metrics/tcol.rs::TcolResult.err_std_scaled``
  and the historical ``neo_qa4raster`` schema (preserved here for
  downstream compatibility).

Task 21 creates this stub; Task 24 fills in the body once ADR-0030
is filed.
"""

from __future__ import annotations

from typing import Tuple

import numpy as np


def compute(
    reference: np.ndarray,
    cmp1: np.ndarray,
    cmp2: np.ndarray,
) -> Tuple[float, float, float]:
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
        emits per (pixel, dataset) slot. ``err_std_scaled`` is
        ``err_std * beta`` (the scaled convention matching the
        historical ``neo_qa4raster`` schema and ``specs/SCHEMA.md``);
        ``beta[ref_ind]`` is ``1.0``.
    """
    raise NotImplementedError("Task 24 will implement this")
