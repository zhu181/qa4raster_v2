"""Transform specification dataclasses for the preprocess module.

Task 41 (preprocess CDF matching) — the frozen dataclasses per
SPEC-preprocess.md § Public Python Surface. They live in this
module (not ``__init__.py``) because ``core.py``'s pseudocode in
SPEC-preprocess.md § Code Style imports them via
``from .types import PreprocessSpec`` — and ``__init__.py`` re-exports
``apply_transforms`` from ``core``, which would make a dataclass
defined in ``__init__`` circular. ``__init__.py`` re-exports all
four names so the public surface matches the spec verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class CdfMatchSpec:
    """Empirical CDF matching: put the comparison's values onto
    the reference's training-period climatology, per-pixel.

    Attributes:
        enabled: Off by default.
        training_period: Half-open ``[start, stop)`` pair of ISO
            dates (or int64 ns since Unix epoch) delimiting the
            rows of the aligned zarr used to compute the
            reference's empirical CDF. The lookup is built from
            the reference values at those rows and applied to
            all comparison rows.
        n_bins: Quantile bins used to discretize the reference's
            empirical CDF. Default 100.
    """

    enabled: bool = False
    training_period: tuple[str, str] | tuple[int, int] = ("1970-01-01", "1970-01-02")
    n_bins: int = 100


@dataclass(frozen=True)
class SlidingWindowAnomalySpec:
    """Subtract a rolling baseline from the comparison values,
    per-pixel. Reference column passes through unchanged.

    Attributes:
        enabled: Off by default.
        window_size: Positive integer >= 1. Default 35.
        mode: ``"centered"`` (default) or ``"trailing"``.
            Trailing is causal (uses only rows ``<= current_row``).
    """

    enabled: bool = False
    window_size: int = 35
    mode: Literal["centered", "trailing"] = "centered"


@dataclass(frozen=True)
class PreprocessSpec:
    """The user-facing transform specification. Mirrors the
    ``preprocess`` sub-dict of the new ``ValidationConfig``
    schema in SPEC-analysis-reader.md. A no-op run is equivalent
    to passing all-disabled defaults.
    """

    cdf_match: CdfMatchSpec = field(default_factory=CdfMatchSpec)
    anomaly: SlidingWindowAnomalySpec = field(default_factory=SlidingWindowAnomalySpec)
