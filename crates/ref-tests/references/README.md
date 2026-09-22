# Per-metric simpler-Python references

This package implements
[ADR-0029](../../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md):
per-metric correctness in `next_qa4raster` is tested against pytesmo's
documented output (default) or against committed per-metric
simpler-Python reference implementations (for documented divergences
from pytesmo). This directory holds those committed reference
implementations.

The 19 metrics in [`specs/SCHEMA.md`](../../specs/SCHEMA.md) split as:

- **14 pytesmo targets** — pinned directly against pytesmo on a
  documented fixture. No entry here.
- **5 per-metric simpler-Python refs** — one module per metric, the
  five committed under this directory. Each cites the ADR that
  documents the divergence.

The five per-metric refs, with their ADR:

| Module                       | Metric                                     | ADR                                                                       |
|------------------------------|--------------------------------------------|---------------------------------------------------------------------------|
| `spearman_r.py`              | `spearman_r` (pairwise)                    | [ADR-0014](../../docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md) |
| `kendall_tau.py`             | `kendall_tau` (pairwise)                   | ADR-0014                                                                  |
| `mad.py`                     | `mad` (pairwise)                           | ADR-0014                                                                  |
| `theil_sen_per_decade.py`    | `bulk\|slopeR`, `bulk\|slopeBIAS`, `bulk\|slopeurmsd` (stability) | [ADR-0012](../../docs/decisions/0012-handrolled-theil-sen-year-axis.md)   |
| `tcol.py`                    | `snr`, `err_std`, `beta` (tcol)            | ADR-0030 (in flight per the per-metric-classification audit)              |

The full audit, including per-metric rationale for each row, lives at
[`docs/audits/per-metric-classification.md`](../../docs/audits/per-metric-classification.md).

## Layout

```
crates/ref-tests/references/
├── __init__.py             # Re-exports compute from each metric module
├── pyproject.toml          # Tiny package metadata (numpy-only)
├── README.md               # This file
├── spearman_r.py           # Task 22 (ADR-0014)
├── kendall_tau.py          # Task 22 (ADR-0014)
├── mad.py                  # Task 22 (ADR-0014)
├── theil_sen_per_decade.py # Task 23 (ADR-0012)
├── tcol.py                 # Task 24 (ADR-0030)
└── tests/
    └── test_skeleton.py    # Signature + NotImplementedError pins (Task 21)
```

## Convention: stubs raise `NotImplementedError` until filled in

Until Tasks 22, 23, or 24 implement a given metric, its
`compute(...)` function body is `raise NotImplementedError("Task NN
will implement this")`. This means:

- A missing reference fails loudly and obviously (`ImportError` or
  `NotImplementedError`) rather than silently returning a wrong
  number.
- The package is importable today, so ref-tests + the build_references
  script can be wired up without blocking on Tasks 22-24.
- Tests under `tests/test_skeleton.py` confirm each `compute(...)`
  exists with the right signature and that the stub raises
  `NotImplementedError`.

## How to add a new per-metric reference

1. Add a new module `<metric>.py` exposing a single
   `compute(...)` function with the signature the Rust kernel calls.
2. Re-export `compute` from `__init__.py` as `<metric>_compute`.
3. Add an entry in
   [`docs/audits/per-metric-classification.md`](../../docs/audits/per-metric-classification.md)
   (or a successor audit) citing the ADR that documents the
   divergence from pytesmo.
4. Update `specs/SCHEMA.md`'s Reference column for the new metric
   to point at this module.
5. Add a test in `tests/test_skeleton.py` pinning the new module's
   signature.

## Importing

After installing this package (`uv pip install -e
crates/ref-tests/references` or equivalent), callers can do:

```python
from next_qa4raster_refs import spearman_r_compute, tcol_compute
```

Or import the module directly:

```python
from next_qa4raster_refs import spearman_r
spearman_r.compute(x, y)
```

The re-export pattern in `__init__.py` exists so callers don't need
to know which module a given metric lives in — they import the
`<metric>_compute` symbol by name.
