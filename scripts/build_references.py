#!/usr/bin/env python3
"""Generate the committed reference values for the ref-tests harness.

Task 14 (``ref-tests scaffold + fixtures + tolerance``) wires up the
integration-gate test harness. The harness compares the
``rust-core`` metric outputs against the reference values the
canonical upstream produces on the same input data; this script is
the developer tool that regenerates those reference values when a
metric, the fixture, or the tolerance changes.

Per ``docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md``
(``ADR-0029``) and ``docs/audits/per-metric-classification.md``, the
canonical upstream is:

- **pytesmo** (``pytesmo.metrics.<family>.<metric>``) for the 14 metrics
  where pytesmo's documented output matches the Rust kernel's
  contract (``pearson_r``, ``bias``, ``rmsd``, ``ubrmsd``,
  ``mse_decomposition``, ``nrmsd``, ``aad``, ``msd``,
  ``nash_sutcliffe``, ``index_of_agreement``).
- **Per-metric simpler-Python references** under
  ``crates/ref-tests/references/`` (importable as
  ``next_qa4raster_refs``) for the 5 documented divergences:
  ``spearman_r`` / ``kendall_tau`` / ``mad`` (ADR-0014),
  ``theil_sen_per_decade`` (ADR-0012), ``tcol`` covering
  ``snr`` / ``err_std`` / ``beta`` (ADR-0030).

Per ``specs/SPEC-ref-tests.md`` § "Reference Value Workflow" the script
is a developer tool (commit-time only, **not** run by CI). Drift
between ``next_qa4raster`` and the committed reference values is a
feature of the record, not a bug — the human diffs
``fixtures/expected/*.npy`` in ``git log`` to spot schema drift.

Usage::

    python scripts/build_references.py
    python scripts/build_references.py --fixture path/to/other.zarr
    python scripts/build_references.py --output-dir crates/ref-tests/fixtures/expected

Outputs (one ``.npy`` per metric scope):

- ``pearson_r.npy``, ``spearman_r.npy``, ``kendall_tau.npy``
- ``bias.npy``, ``rmsd.npy``, ``ubrmsd.npy``
- ``mse_decomposition.npy`` — shape (N, 4)
- ``nrmsd.npy``, ``aad.npy``, ``mad.npy``, ``msd.npy``
- ``nash_sutcliffe.npy``, ``index_of_agreement.npy``
- ``tcol_snr.npy``, ``tcol_err_std.npy``, ``tcol_beta.npy``
  — each shape (N,) (the per-metric ref ``tcol_compute`` returns the
  scalar ``ref_ind = 0`` projection per ADR-0030, so one call per
  pixel produces one scalar per output file)
- ``stability_bulk_slopeR.npy``, ``stability_bulk_slopeBIAS.npy``,
  ``stability_bulk_slopeurmsd.npy``

Each file holds the per-pixel reference value the corresponding
``rust-core`` kernel is expected to produce on the same input.
The Rust-side ``tests/metric_equivalence.rs`` (Task 15) loads
each ``.npy`` and asserts the rust-core value lies within the
``tolerance_for(metric)`` bound documented in
``crates/ref-tests/src/tolerance.rs``.

The fixture this script reads is the committed
``crates/ref-tests/fixtures/tiny_synthetic.zarr/`` group. A
synthetic-only path is fine here — Task 15's e2e pipeline test
on real SMAP×ISMN data is a follow-up once those fixtures are
sourced. The script supports ``--fixture`` to regenerate from
an arbitrary pair-aligned zarr (e.g. a freshly-built real-data
fixture), which is how the commit-time workflow looks once real
data lands.

Requires ``pytesmo`` and ``next_qa4raster_refs`` importable on
``PYTHONPATH``. ``pytesmo`` is the canonical upstream (ADR-0029);
``next_qa4raster_refs`` lives at ``crates/ref-tests/references/``
and is path-installable (``pip install -e crates/ref-tests/references``
from the workspace root).

# TODO(workspace-deps): ensure ``pytesmo`` is added to
# ``pyproject.toml`` (workspace root) and / or
# ``crates/ref-tests/references/pyproject.toml`` as a runtime
# dependency so this script can run in a fresh venv. The
# doc-refresh task owns this; per the brief for Tasks 25/26 the
# pyproject.toml edit is out of scope here.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

# Per-metric simpler-Python references (ADR-0029). ``pytesmo`` is
# the default reference target for the 14 pytesmo-faithful metrics;
# the 5 divergence metrics come from ``next_qa4raster_refs``.
# See ``docs/audits/per-metric-classification.md``.
import pytesmo.metrics.pairwise as _pt_pairwise
import zarr
from next_qa4raster_refs import (
    kendall_tau_compute,
    mad_compute,
    spearman_r_compute,
    tcol_compute,
    theil_sen_per_decade_compute,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURE = REPO_ROOT / "crates" / "ref-tests" / "fixtures" / "tiny_synthetic.zarr"
DEFAULT_OUTPUT = REPO_ROOT / "crates" / "ref-tests" / "fixtures" / "expected"


def _open_pair(fixture: Path) -> tuple[np.ndarray, np.ndarray]:
    """Read ``reference`` and ``comparison`` arrays from a
    pair-aligned zarr; return as ``(T, N)`` float64 ndarrays."""
    g = zarr.open_group(str(fixture), mode="r")
    ref = np.asarray(g["reference"][:], dtype=np.float64)
    cmp_ = np.asarray(g["comparison"][:], dtype=np.float64)
    if ref.shape != cmp_.shape:
        raise SystemExit(
            f"fixture {fixture}: reference shape {ref.shape} != comparison shape {cmp_.shape}"
        )
    return ref, cmp_


def _open_time_ns(fixture: Path) -> np.ndarray:
    """Read the int64 nanosecond time axis from a pair-aligned zarr.

    Returns ``(T,)`` int64. The synthetic fixture carries a 30-day
    axis (2020-01-01 UTC + 30 days) under ``time`` with attribute
    ``units = "nanoseconds since 1970-01-01T00:00:00Z"``.
    """
    g = zarr.open_group(str(fixture), mode="r")
    return np.asarray(g["time"][:], dtype=np.int64)


def _per_pixel(metric_fn, ref: np.ndarray, cmp_: np.ndarray) -> np.ndarray:
    """Apply a 1-D ``metric_fn(ref[:, p], cmp_[:, p])`` to every
    pixel column of a ``(T, N)`` array pair. Returns shape
    ``(N,)``.

    Pytesmo's metric family (``pytesmo.metrics.pairwise``) takes
    plain NumPy arrays — no ``torch`` round-trip is needed, so the
    downstream ``.npy`` files are written directly as NumPy arrays.
    """
    n = ref.shape[1]
    out = np.empty(n, dtype=np.float64)
    for p in range(n):
        x = np.asarray(ref[:, p], dtype=np.float64)
        y = np.asarray(cmp_[:, p], dtype=np.float64)
        out[p] = float(metric_fn(x, y))
    return out


def _per_pixel_tuple4(metric_fn, ref: np.ndarray, cmp_: np.ndarray) -> np.ndarray:
    """For ``mse_decomposition`` which returns a 4-tuple per
    pixel. Returns shape ``(N, 4)``.

    Pytesmo's ``mse_decomposition(x, y)`` returns the
    ``(mse, mse_corr, mse_bias, mse_var)`` 4-tuple directly (no
    tensor adapter needed). The slots are written through verbatim, so
    the committed ``.npy`` carries pytesmo's component order — the same
    order the Rust kernel emits (ADR-0033).
    """
    n = ref.shape[1]
    out = np.empty((n, 4), dtype=np.float64)
    for p in range(n):
        x = np.asarray(ref[:, p], dtype=np.float64)
        y = np.asarray(cmp_[:, p], dtype=np.float64)
        m = metric_fn(x, y)
        for k in range(4):
            out[p, k] = float(m[k])
    return out


def _tcol_synthetic(ref: np.ndarray, cmp_a: np.ndarray, cmp_b: np.ndarray) -> dict[str, np.ndarray]:
    """Compute all three tcol outputs in a single pass so the
    per-pixel ref/cmp slices are consistent across the three
    outputs.

    The per-metric ref ``tcol_compute(reference, cmp1, cmp2)``
    (ADR-0030) returns the scalar ``ref_ind = 0`` projection
    ``(snr[0], err_std_scaled[0], beta[0])`` — three floats. Each
    pixel therefore contributes one scalar per output file; the
    committed ``.npy`` files have shape ``(N,)``.

    The output shape change ``(N, 3) → (N,)`` is intentional: the
    per-metric ref is the scalar projection the Rust kernel emits
    to the ``err_std`` column per the ADR-0030 scaling convention.
    Task 27 (regen) will produce the new-shape ``.npy`` files;
    downstream ref-tests that previously read column 0 of the
    full 3-vector now read the single scalar directly.
    """
    n = ref.shape[1]
    snr = np.empty(n, dtype=np.float64)
    err = np.empty(n, dtype=np.float64)
    beta = np.empty(n, dtype=np.float64)
    for p in range(n):
        x = np.asarray(ref[:, p], dtype=np.float64)
        a = np.asarray(cmp_a[:, p], dtype=np.float64)
        b = np.asarray(cmp_b[:, p], dtype=np.float64)
        snr_v, err_v, beta_v = tcol_compute(x, a, b)
        snr[p] = float(snr_v)
        err[p] = float(err_v)
        beta[p] = float(beta_v)
    return {"tcol_snr": snr, "tcol_err_std": err, "tcol_beta": beta}


def _stability_synthetic(
    ref: np.ndarray,
    cmp_: np.ndarray,
    times_ns: np.ndarray,
) -> dict[str, np.ndarray]:
    """Compute the three stability series (R, BIAS, urmsd) per
    pixel. Mirrors the ``stream::run`` stability block.

    The per-metric ref ``theil_sen_per_decade_compute(values,
    times_ns)`` (ADR-0012) takes the value series and the
    nanosecond time axis directly and reproduces the Rust
    kernel's hand-rolled Julian-year axis internally.
    """
    n = ref.shape[1]
    out = defaultdict(lambda: np.empty(n, dtype=np.float64))
    for p in range(n):
        ref_col = ref[:, p]
        cmp_col = cmp_[:, p]
        # R: stability of the reference itself.
        out["stability_bulk_slopeR"][p] = float(theil_sen_per_decade_compute(ref_col, times_ns))
        # BIAS: stability of the per-timestep bias.
        bias_series = ref_col - cmp_col
        out["stability_bulk_slopeBIAS"][p] = float(
            theil_sen_per_decade_compute(bias_series, times_ns)
        )
        # urmsd: stability of the unbiased RMSD.
        baseline = float(bias_series.mean())
        urmsd_series = (bias_series - baseline) ** 2
        out["stability_bulk_slopeurmsd"][p] = float(
            theil_sen_per_decade_compute(urmsd_series, times_ns)
        )
    return dict(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help=f"Pair-aligned zarr to read (default: {DEFAULT_FIXTURE.name})",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Where to write .npy files (default: {DEFAULT_OUTPUT.relative_to(REPO_ROOT)})",
    )
    p.add_argument(
        "--years-mode",
        choices=("decoded", "indices"),
        default="decoded",
        help=(
            "How to build the time axis for stability metrics. "
            "`decoded` uses the fixture's `time` array (int64 ns "
            "since the Unix epoch) directly — the same axis the "
            "Rust kernel's `DatasetStore::decode_years` decodes "
            "internally. `indices` synthesises a daily-step ns axis "
            "from `np.arange(T) * 86_400 * 1e9` — useful for "
            "synthetic fixtures with fake or missing timestamps. "
            "Default: decoded."
        ),
    )
    args = p.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)

    ref, cmp_ = _open_pair(args.fixture)

    # Time axis for stability metrics. ``decoded`` reads the
    # fixture's int64 ns axis; ``indices`` synthesises a daily-step
    # ns axis from integer step indices. The per-metric ref
    # ``theil_sen_per_decade_compute`` consumes ``int64`` ns and
    # encodes the Julian-year axis itself (ADR-0012).
    if args.years_mode == "decoded":
        times_ns = _open_time_ns(args.fixture)
    else:
        times_ns = np.arange(ref.shape[0], dtype=np.int64) * 86_400 * 1_000_000_000

    # Pairwise metrics — one row per metric, one .npy per
    # metric (or 2-D for mse_decomposition). The 14
    # pytesmo-faithful metrics come from ``pytesmo.metrics.pairwise``
    # (ADR-0029 default reference target); the 3 divergence
    # metrics (``spearman_r``, ``kendall_tau``, ``mad``) come from
    # ``next_qa4raster_refs`` (ADR-0014).
    pairwise_outputs: dict[str, np.ndarray] = {
        "pearson_r": _per_pixel(_pt_pairwise.pearson_r, ref, cmp_),
        "spearman_r": _per_pixel(spearman_r_compute, ref, cmp_),
        "kendall_tau": _per_pixel(kendall_tau_compute, ref, cmp_),
        "bias": _per_pixel(_pt_pairwise.bias, ref, cmp_),
        "rmsd": _per_pixel(_pt_pairwise.rmsd, ref, cmp_),
        "ubrmsd": _per_pixel(_pt_pairwise.ubrmsd, ref, cmp_),
        "mse_decomposition": _per_pixel_tuple4(_pt_pairwise.mse_decomposition, ref, cmp_),
        "nrmsd": _per_pixel(_pt_pairwise.nrmsd, ref, cmp_),
        "aad": _per_pixel(_pt_pairwise.aad, ref, cmp_),
        "mad": _per_pixel(mad_compute, ref, cmp_),
        "msd": _per_pixel(_pt_pairwise.msd, ref, cmp_),
        "nash_sutcliffe": _per_pixel(_pt_pairwise.nash_sutcliffe, ref, cmp_),
        "index_of_agreement": _per_pixel(_pt_pairwise.index_of_agreement, ref, cmp_),
    }

    # Triple-collocation needs three series. The committed
    # fixture only has one comparison; we treat the comparison
    # and a zero-offset clone as the triple. This is the same
    # identity the rust-core streaming runner uses when only
    # one comparison is supplied — the tcol block runs only
    # with ``n_comparisons >= 2``. For the reference-script we
    # accept this synthetic stand-in so the tcol reference
    # .npy files exist; Task 15's per-metric test reads them
    # through the matching kernels.
    cmp_a = cmp_
    cmp_b = np.roll(cmp_, 1, axis=0)
    tcol_outputs = _tcol_synthetic(ref, cmp_a, cmp_b)

    # Stability uses one series (R), bias (BIAS), urmsd
    # (urmsd) per pixel. Built off the reference + comparison
    # columns like the streaming runner's stability block.
    stability_outputs = _stability_synthetic(ref, cmp_, times_ns)

    # Write everything.
    written: list[Path] = []
    for name, arr in pairwise_outputs.items():
        path = args.output_dir / f"{name}.npy"
        np.save(path, arr)
        written.append(path)
    for name, arr in tcol_outputs.items():
        path = args.output_dir / f"{name}.npy"
        np.save(path, arr)
        written.append(path)
    for name, arr in stability_outputs.items():
        path = args.output_dir / f"{name}.npy"
        np.save(path, arr)
        written.append(path)

    print(f"reference values written ({len(written)} files):")
    for p in sorted(written):
        print(f"  {p.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
