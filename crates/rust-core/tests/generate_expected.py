#!/usr/bin/env python
"""Generate expected metric values for cross-language verification.

Per ``docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md``
(``ADR-0029``) and ``docs/audits/per-metric-classification.md``,
the canonical reference targets are:

- **pytesmo** (``pytesmo.metrics.pairwise``) for the 14 metrics
  where pytesmo's documented output matches the Rust kernel's
  contract.
- **Per-metric simpler-Python references** under
  ``crates/ref-tests/references/`` (importable as
  ``next_qa4raster_refs``) for the 5 documented divergences:
  ``spearman_r`` / ``kendall_tau`` / ``mad`` (ADR-0014),
  ``theil_sen_per_decade`` (ADR-0012), ``tcol`` covering
  ``snr`` / ``err_std`` / ``beta`` (ADR-0030).

Run via the workspace ``.venv`` (or any venv with ``pytesmo`` and
``next_qa4raster_refs`` installed)::

    .venv/Scripts/python.exe crates/rust-core/tests/generate_expected.py

Writes ``crates/rust-core/tests/expected/standard_*.json`` and
``crates/rust-core/tests/expected/tiny_pairwise_ref_vs_cmp.json``.
The Rust test in ``crates/rust-core/tests/ref_smoke.rs`` loads
each JSON and asserts the Rust output matches within the 1e-6
/ 1e-9 tolerance from SPEC-rust-core.md.

This is a one-shot, hand-recorded ground-truth generator. Re-run
only when the metric kernels or the fixture builder change.

# TODO(workspace-deps): ensure ``pytesmo`` is added to
# ``pyproject.toml`` (workspace root) and / or
# ``crates/ref-tests/references/pyproject.toml`` as a runtime
# dependency so this script can run in a fresh venv. The
# doc-refresh task owns this; per the brief for Tasks 25/26 the
# pyproject.toml edit is out of scope here.

# TODO(regen-output-shape): the tcol output block used to write
# a 3-element list of length N per (pair, metric) — one entry per
# dataset of the triple. The per-metric ref ``tcol_compute``
# (ADR-0030) returns the scalar ``ref_ind = 0`` projection, so
# the JSON structure collapses from ``[[v0, v1, ...], [v0, v1, ...],
# [v0, v1, ...]]`` (3 lists of length N) to ``[v0, v1, ...]`` (one
# list of length N). Task 27 (regen) will produce the new-shape
# JSON; ``ref_smoke.rs`` is expected to read the new shape too.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

# Per-metric simpler-Python references (ADR-0029). Pytesmo is
# the default reference target for the 14 pytesmo-faithful
# metrics; the 5 divergence metrics come from
# ``next_qa4raster_refs``.
import pytesmo.metrics.pairwise as _pt_pairwise
import zarr
from next_qa4raster_refs import (
    kendall_tau_compute,
    mad_compute,
    spearman_r_compute,
    tcol_compute,
    theil_sen_per_decade_compute,
)

# Locate fixtures and output dir relative to this script.
HERE = Path(__file__).resolve().parent
FIXTURE_ROOT = HERE / "fixtures"
EXPECTED_ROOT = HERE / "expected"


def load_pair(dataset: str, variable: str = "soil_moisture") -> np.ndarray:
    """Load a (T, N) array from a committed fixture."""
    group = zarr.open(FIXTURE_ROOT / dataset, mode="r")
    return np.asarray(group[variable])


def load_time_ns(dataset: str) -> np.ndarray:
    """Load the (T,) nanosecond time axis from a fixture."""
    group = zarr.open(FIXTURE_ROOT / dataset, mode="r")
    return np.asarray(group["time"])


def _col_as_pair(ref: np.ndarray, cmp_: np.ndarray, p: int) -> tuple[np.ndarray, np.ndarray]:
    """Slice pixel ``p`` from ``(T, N)`` arrays as float64 1-D
    columns. Replaces the old ``torch.as_tensor(...)`` round-trip
    so the committed JSON output is plain JSON serialisable
    (no numpy / torch scalars)."""
    return (
        np.asarray(ref[:, p], dtype=np.float64),
        np.asarray(cmp_[:, p], dtype=np.float64),
    )


def pearson(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.pearson_r(x, y))


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    return float(spearman_r_compute(x, y))


def kendall(x: np.ndarray, y: np.ndarray) -> float:
    return float(kendall_tau_compute(x, y))


def bias(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.bias(x, y))


def rmsd(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.rmsd(x, y))


def ubrmsd(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.ubrmsd(x, y))


def mse_decomposition(x: np.ndarray, y: np.ndarray) -> float:
    # Only the MSE is pinned here; the result zarr stores slot 0 of
    # pytesmo's `(mse, mse_corr, mse_bias, mse_var)` tuple (ADR-0033).
    mse, _corr, _bias, _var = _pt_pairwise.mse_decomposition(x, y)
    return float(mse)


def nrmsd(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.nrmsd(x, y))


def aad(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.aad(x, y))


def mad(x: np.ndarray, y: np.ndarray) -> float:
    return float(mad_compute(x, y))


def msd(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.msd(x, y))


def nash(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.nash_sutcliffe(x, y))


def ioa(x: np.ndarray, y: np.ndarray) -> float:
    return float(_pt_pairwise.index_of_agreement(x, y))


def tcol(x: np.ndarray, y: np.ndarray, z: np.ndarray):
    """Per-metric ref ``tcol_compute`` returns the scalar
    ``ref_ind = 0`` projection ``(snr[0], err_std_scaled[0],
    beta[0])`` per ADR-0030. The old ``neo_qa4raster`` tcol
    returned three length-3 tensors; the per-metric ref returns
    three scalars. Callers that need the full 3-vector must
    use ``pytesmo.metrics.tcol.tcol`` directly — see
    ``docs/audits/per-metric-classification.md`` for why we
    use the per-metric ref instead (the ADR-0030 scaling
    convention)."""
    return tcol_compute(x, y, z)


# Pairwise metric registry — name → callable.
PAIRWISE = {
    "pearson_r": pearson,
    "spearman_r": spearman,
    "kendall_tau": kendall,
    "bias": bias,
    "rmsd": rmsd,
    "ubrmsd": ubrmsd,
    "mse_decomposition": mse_decomposition,
    "nrmsd": nrmsd,
    "aad": aad,
    "mad": mad,
    "msd": msd,
    "nash_sutcliffe": nash,
    "index_of_agreement": ioa,
}


def compute_pairwise_expected(ref: np.ndarray, cmps: list[np.ndarray]) -> dict:
    """Compute pairwise metric values per (comparison, metric, pixel)."""
    T, N = ref.shape
    out: dict = {"n_pixels": N, "comparisons": []}
    for ci, cmp in enumerate(cmps):
        cmp_out: dict = {"comparison_index": ci, "metrics": {}}
        for name, fn in PAIRWISE.items():
            per_pixel = []
            for p in range(N):
                x, y = _col_as_pair(ref, cmp, p)
                v = fn(x, y)
                per_pixel.append(v)
            cmp_out["metrics"][name] = per_pixel
        out["comparisons"].append(cmp_out)
    return out


def compute_tcol_expected(ref: np.ndarray, cmps: list[np.ndarray], ref_ind: int = 0) -> dict:
    """Compute triple-collocation expected values per (pair, dataset, pixel).

    The per-metric ref ``tcol_compute`` returns the scalar
    ``ref_ind = 0`` projection per ADR-0030, so each (pair, pixel)
    slot stores one scalar per metric (not a 3-element list of
    per-dataset values, as the historical ``neo_qa4raster``-driven
    JSON had).
    """
    if len(cmps) < 2:
        return {"n_pixels": int(ref.shape[1]), "pairs": []}
    T, N = ref.shape
    pairs = []
    for pair_idx in range(len(cmps) - 1):
        a = cmps[pair_idx]
        b = cmps[pair_idx + 1]
        snr_per_pixel = []
        err_per_pixel = []
        beta_per_pixel = []
        for p in range(N):
            x, ya = _col_as_pair(ref, a, p)
            _, yb = _col_as_pair(ref, b, p)
            # Per-metric ref returns the reference triple:
            # (snr[0], err_std_scaled[0], beta[0]).
            snr_v, err_v, beta_v = tcol_compute(x, ya, yb)
            snr_per_pixel.append(float(snr_v))
            err_per_pixel.append(float(err_v))
            beta_per_pixel.append(float(beta_v))
        pairs.append(
            {
                "pair_index": pair_idx,
                "snr": snr_per_pixel,
                "err_std": err_per_pixel,
                "beta": beta_per_pixel,
            }
        )
    return {"n_pixels": int(N), "pairs": pairs}


def compute_stability_expected(
    ref: np.ndarray, cmps: list[np.ndarray], time_ns: np.ndarray
) -> dict:
    """Compute per-comparison bulk-slope stability expected values.

    The Rust runner collapses across comparisons into one R/BIAS/urmsd
    triple per pixel using the first comparison that yields finite
    slopes. To match that exactly, this script mirrors the rule: take
    the first comparison whose (ref, cmp) series produces finite
    Theil-Sen slopes for all three series, and emit that triple.

    The per-metric ref ``theil_sen_per_decade_compute`` takes the
    nanosecond time axis directly (ADR-0012), so this script
    passes ``time_ns`` straight through without the historical
    ``decode_years_from_ns`` step.
    """
    import math

    def theil(values: np.ndarray, ns: np.ndarray) -> float:
        return float(theil_sen_per_decade_compute(values, ns))

    T, N = ref.shape
    out = {"n_pixels": N, "series": []}
    for p in range(N):
        ref_p = ref[:, p]
        chosen = {"R": float("nan"), "BIAS": float("nan"), "urmsd": float("nan")}
        for cmp in cmps:
            cmp_p = cmp[:, p]
            slope_r = theil(ref_p, time_ns)
            bias_series = ref_p - cmp_p
            slope_bias = theil(bias_series, time_ns)
            baseline = float(bias_series.mean())
            urmsd_series = (bias_series - baseline) ** 2
            slope_urmsd = theil(urmsd_series, time_ns)
            if math.isfinite(slope_r) and math.isfinite(slope_bias) and math.isfinite(slope_urmsd):
                chosen = {
                    "R": slope_r,
                    "BIAS": slope_bias,
                    "urmsd": slope_urmsd,
                }
                break
        out["series"].append(chosen)
    return out


def main() -> int:
    EXPECTED_ROOT.mkdir(exist_ok=True)
    fixtures = ["tiny/ref", "tiny/cmp", "standard/ref", "standard/cmp", "standard/cmp_b"]
    # Standard pairwise: ref vs cmp.
    ref_std = load_pair("standard/ref")
    cmp_std = load_pair("standard/cmp")
    expected = compute_pairwise_expected(ref_std, [cmp_std])
    out_path = EXPECTED_ROOT / "standard_pairwise_ref_vs_cmp.json"
    out_path.write_text(json.dumps(expected, indent=2))
    print(f"wrote {out_path}")

    # Standard tcol: ref, cmp, cmp_b.
    ref_std = load_pair("standard/ref")
    cmp_a = load_pair("standard/cmp")
    cmp_b = load_pair("standard/cmp_b")
    expected = compute_tcol_expected(ref_std, [cmp_a, cmp_b])
    out_path = EXPECTED_ROOT / "standard_tcol_ref_cmp_cmp_b.json"
    out_path.write_text(json.dumps(expected, indent=2))
    print(f"wrote {out_path}")

    # Standard stability: ref, cmp.
    time_std = load_time_ns("standard/ref")
    expected = compute_stability_expected(ref_std, [cmp_a], time_std)
    out_path = EXPECTED_ROOT / "standard_stability_ref_vs_cmp.json"
    out_path.write_text(json.dumps(expected, indent=2))
    print(f"wrote {out_path}")

    # Tiny pairwise: ref vs cmp.
    ref_t = load_pair("tiny/ref")
    cmp_t = load_pair("tiny/cmp")
    expected = compute_pairwise_expected(ref_t, [cmp_t])
    out_path = EXPECTED_ROOT / "tiny_pairwise_ref_vs_cmp.json"
    out_path.write_text(json.dumps(expected, indent=2))
    print(f"wrote {out_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
