"""Per-metric simpler-Python references for ``next_qa4raster``'s Rust metric kernel.

This package implements ADR-0029
(``docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md``):
``next_qa4raster`` is the canonical, pytesmo-pinned implementation.
Per-metric correctness is tested against pytesmo's documented output
(by default) or against committed per-metric simpler-Python reference
implementations (for documented divergences from pytesmo).

The five per-metric simpler-Python references that live here cover
the documented divergences identified in
``docs/audits/per-metric-classification.md``:

- ``spearman_r`` — ADR-0014 (scipy-style average ranks for ties).
- ``kendall_tau`` — ADR-0014 (Kendall τ-b, scipy-style tie handling).
- ``mad`` — ADR-0014 (R-type-7 interpolated median, not lower-middle).
- ``theil_sen_per_decade`` — ADR-0012 (hand-rolled Julian-year axis
  ``1970 + epoch_seconds / 31_557_600``; median of pairwise slopes
  scaled by 10).
- ``tcol`` — ADR-0030 (tcol ``err_std * beta`` scaling convention;
  the per-metric ref returns ``(snr, err_std_scaled, beta)``).

Every other metric (``pearson_r``, ``bias``, ``rmsd``, ``ubrmsd``,
``mse_decomposition``, ``nrmsd``, ``aad``, ``msd``, ``nash_sutcliffe``,
``index_of_agreement``) is pytesmo-faithful and has no entry here;
ref-tests pin those directly against pytesmo.

Each module exposes a single ``compute(...)`` function with the same
signature the Rust kernel uses. Until the corresponding Task (22, 23,
or 24) fills in the body, ``compute(...)`` raises ``NotImplementedError``
so a missing reference fails loudly and obviously.

Layout::

    crates/ref-tests/references/
    ├── __init__.py             # re-exports `compute` from each metric
    ├── pyproject.toml          # tiny package metadata
    ├── README.md               # this file (purpose, layout, conventions)
    ├── spearman_r.py           # Task 22 (ADR-0014)
    ├── kendall_tau.py          # Task 22 (ADR-0014)
    ├── mad.py                  # Task 22 (ADR-0014)
    ├── theil_sen_per_decade.py # Task 23 (ADR-0012)
    └── tcol.py                 # Task 24 (ADR-0030)

Adding a new per-metric reference:

1. Add a new module ``<metric>.py`` exposing ``compute(...)`` with the
   signature the Rust kernel calls.
2. Re-export ``compute`` from this ``__init__.py`` as
   ``<metric>_compute``.
3. Add a per-metric reference entry in
   ``docs/audits/per-metric-classification.md`` (or a successor audit)
   and cite the ADR that documents the divergence from pytesmo.
4. Add a test in ``tests/test_skeleton.py`` (or the task's
   implementation PR) that confirms the new module's
   ``compute(...)`` exists with the right signature.

Relationship to ``specs/SCHEMA.md``: the SCHEMA's "Reference" column
for every metric with a documented divergence points at the
corresponding module in this package. The Rust kernel
(``crates/rust-core/src/dataset/schema.rs``) is the authoritative
schema spec; this package is the per-metric reference spec.

Convention: stubs raise ``NotImplementedError("Task NN will implement
this")`` until the implementation task lands. Tests under
``crates/ref-tests/references/tests/`` pin the signatures so a future
implementer knows what to fill in.
"""

from __future__ import annotations

from next_qa4raster_refs.kendall_tau import compute as kendall_tau_compute
from next_qa4raster_refs.mad import compute as mad_compute
from next_qa4raster_refs.spearman_r import compute as spearman_r_compute
from next_qa4raster_refs.theil_sen_per_decade import compute as theil_sen_per_decade_compute
from next_qa4raster_refs.tcol import compute as tcol_compute

__all__ = [
    "kendall_tau_compute",
    "mad_compute",
    "spearman_r_compute",
    "theil_sen_per_decade_compute",
    "tcol_compute",
]
