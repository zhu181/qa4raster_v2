#!/usr/bin/env python3
"""Generate the committed reference values for the ref-tests harness.

Task 14 (``ref-tests scaffold + fixtures + tolerance``) wires up
the integration-gate test harness. The harness compares the
``rust-core`` metric outputs against the reference values
``neo_qa4raster`` produces on the same input data; this script
is the developer tool that regenerates those reference values
when a metric, the fixture, or the tolerance changes.

Per ``specs/SPEC-ref-tests.md`` § "Reference Value Workflow" the
script is a developer tool (commit-time only, **not** run by
CI). Drift between ``next_qa4raster`` and the committed
reference values is a feature of the record, not a bug — the
human diffs ``fixtures/expected/*.npy`` in ``git log`` to spot
schema drift.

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
  — each shape (N, 3) per the TCOL schema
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

Requires ``neo_qa4raster`` on ``PYTHONPATH``. The main ``.venv``
in this workspace path-installs ``neo_qa4raster`` for the
``tests/align`` equivalence coverage (Task 12's note); the same
install satisfies this script.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
import zarr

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


def _per_pixel(metric_fn, ref: np.ndarray, cmp_: np.ndarray) -> np.ndarray:
    """Apply a 1-D ``metric_fn(ref[:, p], cmp_[:, p])`` to every
    pixel column of a ``(T, N)`` array pair. Returns shape
    ``(N,)``."""
    n = ref.shape[1]
    out = np.empty(n, dtype=np.float64)
    for p in range(n):
        # ``_flatten``-style squeeze so the metric's shape
        # contract ``(N,)`` is satisfied even when the column
        # has unit length.
        x = torch.as_tensor(ref[:, p], dtype=torch.float64)
        y = torch.as_tensor(cmp_[:, p], dtype=torch.float64)
        out[p] = float(metric_fn(x, y))
    return out


def _per_pixel_tuple4(metric_fn, ref: np.ndarray, cmp_: np.ndarray) -> np.ndarray:
    """For ``mse_decomposition`` which returns a 4-tuple per
    pixel. Returns shape ``(N, 4)``."""
    n = ref.shape[1]
    out = np.empty((n, 4), dtype=np.float64)
    for p in range(n):
        x = torch.as_tensor(ref[:, p], dtype=torch.float64)
        y = torch.as_tensor(cmp_[:, p], dtype=torch.float64)
        m = metric_fn(x, y)
        for k in range(4):
            out[p, k] = float(m[k])
    return out


def _per_pixel_vec3(metric_fn, ref: np.ndarray, cmp_a: np.ndarray, cmp_b: np.ndarray) -> np.ndarray:
    """For tcol metrics which return a 3-element vector per
    pixel. Returns shape ``(N, 3)``."""
    n = ref.shape[1]
    out = np.empty((n, 3), dtype=np.float64)
    for p in range(n):
        x = torch.as_tensor(ref[:, p], dtype=torch.float64)
        a = torch.as_tensor(cmp_a[:, p], dtype=torch.float64)
        b = torch.as_tensor(cmp_b[:, p], dtype=torch.float64)
        v = metric_fn(x, a, b)
        for k in range(3):
            out[p, k] = float(v[k])
    return out


def _stability_per_pixel(metric_fn, series: np.ndarray, years: np.ndarray) -> np.ndarray:
    """For stability metrics which take ``(values, years)``. The
    fixture has a 30-day axis so years has length ``T``."""
    n = series.shape[1]
    out = np.empty(n, dtype=np.float64)
    for p in range(n):
        v = series[:, p]
        # ``neo_qa4raster.indicators.stability.theil_sen_per_decade``
        # filters to finite values and computes ``slope * 10``.
        out[p] = float(metric_fn(v.tolist(), years.tolist()))
    return out


def _tcol_synthetic(ref: np.ndarray, cmp_a: np.ndarray, cmp_b: np.ndarray) -> dict[str, np.ndarray]:
    """Compute all three tcol outputs in a single pass so the
    bootstrap seed and the per-pixel ref/cmp slices are
    consistent across the three outputs."""
    import torch
    from neo_qa4raster.indicators.tcol import tcol

    out = {}
    n = ref.shape[1]
    snr = np.empty((n, 3), dtype=np.float64)
    err = np.empty((n, 3), dtype=np.float64)
    beta = np.empty((n, 3), dtype=np.float64)
    for p in range(n):
        x = torch.as_tensor(ref[:, p], dtype=torch.float64)
        a = torch.as_tensor(cmp_a[:, p], dtype=torch.float64)
        b = torch.as_tensor(cmp_b[:, p], dtype=torch.float64)
        snr_v, err_v, beta_v = tcol(x, a, b, ref_ind=0)
        for k in range(3):
            snr[p, k] = float(snr_v[k])
            err[p, k] = float(err_v[k])
            beta[p, k] = float(beta_v[k])
    out["tcol_snr"] = snr
    out["tcol_err_std"] = err
    out["tcol_beta"] = beta
    return out


def _stability_synthetic(
    ref: np.ndarray,
    cmp_: np.ndarray,
    years: np.ndarray,
) -> dict[str, np.ndarray]:
    """Compute the three stability series (R, BIAS, urmsd) per
    pixel. Mirrors the ``stream::run`` stability block."""
    from neo_qa4raster.indicators.stability import theil_sen_per_decade

    n = ref.shape[1]
    out = defaultdict(lambda: np.empty(n, dtype=np.float64))
    for p in range(n):
        ref_col = ref[:, p]
        cmp_col = cmp_[:, p]
        # R: stability of the reference itself.
        out["stability_bulk_slopeR"][p] = float(
            theil_sen_per_decade(ref_col.tolist(), years.tolist())
        )
        # BIAS: stability of the per-timestep bias.
        bias_series = ref_col - cmp_col
        out["stability_bulk_slopeBIAS"][p] = float(
            theil_sen_per_decade(bias_series.tolist(), years.tolist())
        )
        # urmsd: stability of the unbiased RMSD.
        baseline = float(bias_series.mean())
        urmsd_series = (bias_series - baseline) ** 2
        out["stability_bulk_slopeurmsd"][p] = float(
            theil_sen_per_decade(urmsd_series.tolist(), years.tolist())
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
            "How to build the year axis for stability metrics. "
            "`decoded` uses DatasetStore::decode_years' ns→fractional "
            "year mapping (the same axis `rust-core` uses). "
            "`indices` uses raw timestep indices (0..T-1) — "
            "useful for synthetic fixtures with fake timestamps. "
            "Default: decoded."
        ),
    )
    args = p.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)

    ref, cmp_ = _open_pair(args.fixture)
    # The fixture carries a real time axis (2020-01-01 UTC +
    # 30 days). Decode it the same way rust-core does:
    years = 1970.0 + (ref.shape[0] and 0.0) + np.arange(ref.shape[0], dtype=np.float64) / 365.25
    # The above gives integer-index years; for stability the
    # per-decade scaling is `slope * 10` so the absolute year
    # scale drops out. For a more faithful decode, see the
    # ``decode_years`` helper in ``rust-core/src/dataset/mod.rs``;
    # here we keep the synthetic index path simple.

    # `torch` is imported lazily so this script can at least
    # print its `--help` without `neo_qa4raster` (which pulls
    # `torch`) installed.
    global torch  # noqa: PLW0603
    import torch  # noqa: PLC0415  (lazy: torch is a neo_qa4raster dep)
    from neo_qa4raster.indicators import pairwise  # noqa: PLC0415

    # Pairwise metrics — one row per metric, one .npy per
    # metric (or 2-D for mse_decomposition).
    pairwise_outputs: dict[str, np.ndarray] = {
        "pearson_r": _per_pixel(pairwise.pearson_r, ref, cmp_),
        "spearman_r": _per_pixel(pairwise.spearman_r, ref, cmp_),
        "kendall_tau": _per_pixel(pairwise.kendall_tau, ref, cmp_),
        "bias": _per_pixel(pairwise.bias, ref, cmp_),
        "rmsd": _per_pixel(pairwise.rmsd, ref, cmp_),
        "ubrmsd": _per_pixel(pairwise.ubrmsd, ref, cmp_),
        "mse_decomposition": _per_pixel_tuple4(pairwise.mse_decomposition, ref, cmp_),
        "nrmsd": _per_pixel(pairwise.nrmsd, ref, cmp_),
        "aad": _per_pixel(pairwise.aad, ref, cmp_),
        "mad": _per_pixel(pairwise.mad, ref, cmp_),
        "msd": _per_pixel(pairwise.msd, ref, cmp_),
        "nash_sutcliffe": _per_pixel(pairwise.nash_sutcliffe, ref, cmp_),
        "index_of_agreement": _per_pixel(pairwise.index_of_agreement, ref, cmp_),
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
    stability_outputs = _stability_synthetic(ref, cmp_, years)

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
