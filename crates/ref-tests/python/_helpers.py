r"""Shared, importable utilities for the ref-tests Python suite.

Task 15 — the ref-tests Python tests (``test_matching_equivalence``,
``test_schema_compat``, ``test_pipeline_e2e``) share paths,
fixtures, and the tolerance mirror. They live here, not in
``conftest.py``, because pytest loads ``conftest.py`` via its
own conftest mechanism and the project also has
``tests/align/conftest.py`` — importing the bare name
``conftest`` from any ref-tests module would collide with that
unrelated conftest during a full ``pytest`` collection.

A plain helper module whose name does not start with ``test_``
and is not ``conftest.py`` is the cleanest fix: pytest ignores
it for collection, and Python's import resolution finds it via
the ref-tests test-dir basedir (which pytest prepends to
``sys.path``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import zarr

# ``crates/ref-tests/python/_helpers.py`` → repo root is four
# parents up (python → ref-tests → crates → workspace root).
REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "crates" / "ref-tests" / "fixtures"
EXPECTED = FIXTURES / "expected"


def write_zarr(
    path: Path,
    *,
    time_ns: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    gpi: np.ndarray,
    values: np.ndarray,
    variable: str = "soil_moisture",
) -> Path:
    """Write a convert-style zarr v3 group at ``path``.

    Array layout matches what ``tools/convert`` produces (and what
    ``align_one_pair`` and the rust-core ``DatasetStore`` read):
    ``time`` (int64 ns), ``lat`` / ``lon`` (float64 deg), ``gpi``
    (int64), and ``<variable>`` (the value array). NaN fill for the
    value array so partial-missing observations round-trip safely.
    Shared by the schema-compat and e2e tests to materialise
    convert-style input stores at test time.
    """
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    root = zarr.open_group(path, mode="w", zarr_format=3)
    root.create_array(
        "time",
        data=time_ns,
        chunks=(time_ns.shape[0],),
        attributes={"units": "nanoseconds since 1970-01-01T00:00:00Z"},
    )
    root.create_array("lat", data=lat, chunks=(lat.shape[0],))
    root.create_array("lon", data=lon, chunks=(lon.shape[0],))
    root.create_array("gpi", data=gpi, chunks=(gpi.shape[0],))
    n_t, n_p = values.shape
    var_chunks = (min(n_t, 365), min(n_p, 256))
    root.create_array(variable, data=values, chunks=var_chunks)
    root.attrs["q4r_role"] = "ref-tests-fixture"
    return path


# ---------------------------------------------------------------------------
# Tolerance table — Python mirror of crates/ref-tests/src/tolerance.rs.
#
# ``tolerance.rs`` is the authoritative source (per SPEC-ref-tests.md
# § Acceptance criteria: "Tolerance constants live in
# crates/ref-tests/src/tolerance.rs"); this mirror exists because the
# end-to-end pipeline test is Python-side and cannot import the Rust
# module. Every entry here carries the same documented justification
# as its Rust twin; the Rust unit tests pin the Rust table, and this
# mirror is exercised on the same committed fixture by the e2e
# pipeline test, so a one-sided change shows up as a failure in
# exactly one of the two suites.
# ---------------------------------------------------------------------------

#: AGENTS.md-mandated default: 1e-6 absolute / 1e-9 relative.
DEFAULT_TOLERANCE: tuple[float, float] = (1e-6, 1e-9)

_TOLERANCE_FOR: dict[str, tuple[float, float]] = {
    # Well-conditioned correlation; tight absolute bound (1e-8).
    "pearson_r": (1e-8, 1e-9),
    # torch.argsort tie-break vs scipy.rankdata — see tolerance.rs.
    "spearman_r": (5e-3, 5e-3),
    # scipy τ-b vs hand-rolled O(N²) concordance on tied ranks.
    "kendall_tau": (2e-2, 2e-2),
    # Simple reductions; tight bound.
    "bias": (1e-8, 1e-9),
    "aad": (1e-8, 1e-9),
    "msd": (1e-8, 1e-9),
    # torch.median vs hand-rolled median on even-length arrays.
    "mad": (1e-2, 1e-2),
    # Square-then-sqrt reductions; default.
    "rmsd": (1e-6, 1e-9),
    "ubrmsd": (1e-6, 1e-9),
    # Pearson-style correlation inside; default.
    "mse_decomposition": (1e-6, 1e-9),
    # Range division can be ill-conditioned; default.
    "nrmsd": (1e-6, 1e-9),
    # Ratios of sum-of-squares; tight bound.
    "nash_sutcliffe": (1e-8, 1e-9),
    "index_of_agreement": (1e-8, 1e-9),
    # Tcol beta: covariance division; relaxed absolute bound (1e-5).
    "beta": (1e-5, 1e-9),
    # Tcol snr / err_std on a non-degenerate triple; default.
    "snr": (1e-6, 1e-9),
    "err_std": (1e-6, 1e-9),
    # Stability (Theil-Sen) tie-break on even slope counts; default.
    "bulk|slopeR": (1e-6, 1e-9),
    "bulk|slopeBIAS": (1e-6, 1e-9),
    "bulk|slopeurmsd": (1e-6, 1e-9),
}


def tolerance_for(metric: str) -> tuple[float, float]:
    """Per-metric ``(abs_tol, rel_tol)``; unknown names get the default.

    Mirrors ``ref_tests::tolerance::tolerance_for`` — see the Rust
    module for the canonical documentation.
    """
    return _TOLERANCE_FOR.get(metric, DEFAULT_TOLERANCE)


def assert_close_or_both_nan(metric: str, ours: float, reference: float) -> None:
    """NaN-aware equivalence check mirroring the Rust-side helper.

    Passes when both values are NaN (the metric failed the same way
    in both implementations) or both are finite within the
    ``tolerance_for(metric)`` bound — the abs **or** rel bound, per
    AGENTS.md "1e-6 absolute or 1e-9 relative". One NaN + one finite
    fails with a diagnostic.
    """
    abs_tol, rel_tol = tolerance_for(metric)
    if np.isnan(ours) and np.isnan(reference):
        return
    if np.isnan(ours) != np.isnan(reference):
        pytest.fail(
            f"{metric}: one side is NaN (ours={ours!r}, reference={reference!r}) — "
            "the two implementations disagree on whether the metric fails."
        )
    diff = abs(ours - reference)
    rel = diff / abs(reference) if reference != 0 else float("inf")
    if diff > abs_tol and rel > rel_tol:
        pytest.fail(
            f"{metric}: ours={ours!r} vs reference={reference!r} exceeds tolerance "
            f"(abs diff {diff:.3e} > {abs_tol:.0e} and rel diff {rel:.3e} > {rel_tol:.0e})"
        )