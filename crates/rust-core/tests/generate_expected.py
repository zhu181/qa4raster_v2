#!/usr/bin/env python
"""Generate expected metric values for cross-language verification.

Run via neo_qa4raster's venv:

    .venv/Scripts/python.exe crates/rust-core/tests/generate_expected.py

Writes `crates/rust-core/tests/expected/standard_pairwise.json` and
sibling files. The Rust test in `crates/rust-core/tests/ref_smoke.rs`
loads each JSON and asserts the Rust output matches within the
1e-6 / 1e-9 tolerance from SPEC-rust-core.md.

This is a one-shot, hand-recorded ground-truth generator. Re-run
only when the metric kernels or the fixture builder change.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import torch
import zarr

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


def to_tensor(arr: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(arr.astype(np.float64))


def pearson(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.pearson_r(x, y)


def spearman(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.spearman_r(x, y)


def kendall(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.kendall_tau(x, y)


def bias(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.bias(x, y)


def rmsd(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.rmsd(x, y)


def ubrmsd(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.ubrmsd(x, y)


def mse_decomposition(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    mse, _bias, _var, _corr = p.mse_decomposition(x, y)
    return float(mse)


def nrmsd(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.nrmsd(x, y)


def aad(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.aad(x, y)


def mad(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.mad(x, y)


def msd(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.msd(x, y)


def nash(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.nash_sutcliffe(x, y)


def ioa(x: torch.Tensor, y: torch.Tensor) -> float:
    from neo_qa4raster.indicators import pairwise as p
    return p.index_of_agreement(x, y)


def tcol(x: torch.Tensor, y: torch.Tensor, z: torch.Tensor, ref_ind: int = 0):
    from neo_qa4raster.indicators import tcol as t
    return t.tcol(x, y, z, ref_ind)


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
                x = to_tensor(ref[:, p])
                y = to_tensor(cmp[:, p])
                v = fn(x, y)
                per_pixel.append(v)
            cmp_out["metrics"][name] = per_pixel
        out["comparisons"].append(cmp_out)
    return out


def compute_tcol_expected(ref: np.ndarray, cmps: list[np.ndarray], ref_ind: int = 0) -> dict:
    """Compute triple-collocation expected values per (pair, dataset, pixel)."""
    if len(cmps) < 2:
        return {"n_pixels": int(ref.shape[1]), "pairs": []}
    T, N = ref.shape
    pairs = []
    for pair_idx in range(len(cmps) - 1):
        a = cmps[pair_idx]
        b = cmps[pair_idx + 1]
        snr_per_pixel = [[], [], []]
        err_per_pixel = [[], [], []]
        beta_per_pixel = [[], [], []]
        for p in range(N):
            x = to_tensor(ref[:, p])
            ya = to_tensor(a[:, p])
            yb = to_tensor(b[:, p])
            # neo_qa4raster.tcol returns (snr, err_std * beta, beta),
            # each a length-3 tensor indexed by dataset of the triple.
            snr_t, err_t, beta_t = tcol(x, ya, yb, ref_ind)
            for k in range(3):
                snr_per_pixel[k].append(float(snr_t[k]))
                err_per_pixel[k].append(float(err_t[k]))
                beta_per_pixel[k].append(float(beta_t[k]))
        pairs.append({
            "pair_index": pair_idx,
            "snr": snr_per_pixel,
            "err_std": err_per_pixel,
            "beta": beta_per_pixel,
        })
    return {"n_pixels": int(N), "pairs": pairs}


def decode_years_from_ns(ns: np.ndarray) -> list[float]:
    """Decode nanosecond timestamps into fractional calendar years.

    Mirrors `DatasetStore::decode_years` in rust-core: `1970 +
    epoch_seconds / 31_557_600`.
    """
    secs = ns.astype(np.float64) / 1.0e9
    return (1970.0 + secs / 31_557_600.0).tolist()


def compute_stability_expected(
    ref: np.ndarray, cmps: list[np.ndarray], time_ns: np.ndarray
) -> dict:
    """Compute per-comparison bulk-slope stability expected values.

    The Rust runner collapses across comparisons into one R/BIAS/urmsd
    triple per pixel using the first comparison that yields finite
    slopes. To match that exactly, this script mirrors the rule: take
    the first comparison whose (ref, cmp) series produces finite
    Theil-Sen slopes for all three series, and emit that triple.

    Years are decoded from the fixture's `time` array via the same
    formula as `DatasetStore::decode_years`.
    """
    from neo_qa4raster.indicators import stability as s
    import math

    def theil(values: list[float], ys: list[float]) -> float:
        return s.theil_sen_per_decade(values, ys)

    T, N = ref.shape
    years = decode_years_from_ns(time_ns)
    out = {"n_pixels": N, "series": []}
    for p in range(N):
        ref_p = ref[:, p].tolist()
        chosen = {"R": float("nan"), "BIAS": float("nan"), "urmsd": float("nan")}
        for cmp in cmps:
            cmp_p = cmp[:, p].tolist()
            slope_r = theil(ref_p, years)
            bias_series = [a - b for a, b in zip(ref_p, cmp_p)]
            slope_bias = theil(bias_series, years)
            baseline = sum(bias_series) / len(bias_series)
            urmsd_series = [(d - baseline) ** 2 for d in bias_series]
            slope_urmsd = theil(urmsd_series, years)
            if (math.isfinite(slope_r) and math.isfinite(slope_bias)
                    and math.isfinite(slope_urmsd)):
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