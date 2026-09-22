"""Per-metric simpler-Python reference for ``mad``.

Implements the algorithm described in
[`ADR-0014`](../../docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md):

- **R-type-7 quantile** (``method='linear'``, the NumPy default) of
  the per-pixel absolute deviations from the median — the
  interpolated median (i.e. ``numpy.quantile` with ``0.5``), not the
  lower-middle value that PyTorch's ``tensor.median()`` returns.

Encodes the divergence from pytesmo's documented behaviour (or, more
precisely, encodes the pytesmo behaviour the Rust kernel intentionally
matches per ADR-0014).

Task 21 creates this stub; Task 22 fills in the body.
"""

from __future__ import annotations

import numpy as np


def compute(x: np.ndarray, y: np.ndarray) -> float:
    """Median absolute deviation, R-type-7 quantile convention.

    Parameters
    ----------
    x, y : np.ndarray
        1-D arrays of equal length; the per-pixel reference and
        comparison series for one pairwise call.

    Returns
    -------
    float
        The median of ``|x - y|`` using the R-type-7 quantile
        (``method='linear'``, the NumPy default).
    """
    raise NotImplementedError("Task 22 will implement this")
