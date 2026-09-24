"""Preprocess orchestrator: ``apply_transforms`` (Tasks 41 + 42).

Applies the optional CDF-matching + sliding-window-anomaly
transforms to one pair-aligned zarr and writes a new zarr that
``rust-core`` consumes. The output has the same ``(T, N)`` shape as
the input; only ``comparison``'s values change. The contract and
per-transform semantics are pinned in SPEC-preprocess.md
§ Public Python Surface, § Aligned Zarr Shape (after preprocess),
and § Transforms.

Execution order is fixed by SPEC-preprocess.md § Code Style: CDF
matching first (step 1), then the sliding-window anomaly on the
CDF-matched comparison values (step 2). Both may be enabled at once;
either may be disabled independently.

Two deliberate deviations from the spec's illustrative Code Style
(the prose contract wins; the pseudocode is explicitly labeled
"reference-of-record" for *algorithm*) — see the module docstring
of ``cdf_match.py`` for the first:

1. ``write_preprocess_sidecar`` takes an explicit
   ``transforms_applied`` list rather than the whole ``spec``. The
   orchestrator is the only place that knows the concrete training
   window (``n_training_rows``) and the applied-at timestamp, and
   ``tests/preprocess/test_sidecar.py`` pins that signature; the
   writer stays a pure serializer.
2. Parameter-validation failures raise ``ValueError``, missing
   inputs ``FileNotFoundError``, existing outputs
   ``FileExistsError``, and a partway write failure ``RuntimeError``
   with a ``partial_outputs`` attribute — exactly the raises block of
   SPEC-preprocess.md § Public Python Surface. The Code Style note
   naming ``PreprocessError`` / ``PipelineError`` is aspirational and
   not part of the pinned public surface.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import zarr

from .anomaly import anomaly_one_pixel
from .cdf_match import match_one_pixel
from .sidecar import write_preprocess_sidecar
from .types import PreprocessSpec
from .writer import write_preprocessed_zarr

__all__ = ["apply_transforms"]

_LOGGER = logging.getLogger(__name__)

#: Method tag recorded for CDF matching in the sidecar (spec-pinned).
_CDF_METHOD = "empirical_quantile_interp"


def _pkg_version() -> str:
    from next_qa4raster import __version__

    return __version__


def _ns_to_iso_z(ns: int) -> str:
    """Render int64 ns since epoch as ``YYYY-MM-DDTHH:MM:SSZ``."""
    return datetime.fromtimestamp(ns / 1e9, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_now_iso_z() -> str:
    """Render the current UTC time as ``YYYY-MM-DDTHH:MM:SSZ``.

    Shared by every ``transforms_applied`` entry's ``applied_at`` field
    (SPEC-preprocess.md § Aligned Zarr Shape), so all entries use one
    UTC-ISO-Z formatting.
    """
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_period_bound(value: str | int) -> int:
    """Coerce one ``training_period`` bound to int64 ns since epoch.

    Accepts an ISO date/datetime string (the common case, per
    SPEC-preprocess.md § Public Python Surface) or an int64 ns value.
    """
    if isinstance(value, str):
        return int(np.datetime64(value, "ns").astype(np.int64))
    return int(value)


def _parse_training_period(
    period: tuple[str, str] | tuple[int, int],
) -> tuple[int, int]:
    """Return ``(start_ns, stop_ns)`` for a half-open training period."""
    start_ns = _parse_period_bound(period[0])
    stop_ns = _parse_period_bound(period[1])
    return start_ns, stop_ns


def _cdf_sidecar_entry(
    *,
    start_ns: int,
    stop_ns: int,
    n_bins: int,
    n_training_rows: int,
) -> dict[str, Any]:
    """Build the ``transforms_applied`` entry for CDF matching."""
    return {
        "type": "cdf_match",
        "training_period": [_ns_to_iso_z(start_ns), _ns_to_iso_z(stop_ns)],
        "training_period_unix_ns": [int(start_ns), int(stop_ns)],
        "n_bins": int(n_bins),
        "n_training_rows": int(n_training_rows),
        "method": _CDF_METHOD,
        "applied_at": _utc_now_iso_z(),
        "preprocessor_version": "next_qa4raster " + _pkg_version(),
    }


def _anomaly_sidecar_entry(
    *,
    window_size: int,
    mode: str,
) -> dict[str, Any]:
    """Build the ``transforms_applied`` entry for the sliding-window anomaly.

    Schema pinned in SPEC-preprocess.md § Aligned Zarr Shape:
    ``{"type": "sliding_window_anomaly", "window_size", "mode",
    "applied_at", "preprocessor_version"}``.
    """
    return {
        "type": "sliding_window_anomaly",
        "window_size": int(window_size),
        "mode": mode,
        "applied_at": _utc_now_iso_z(),
        "preprocessor_version": "next_qa4raster " + _pkg_version(),
    }


def apply_transforms(
    aligned_zarr: Path,
    output: Path,
    spec: PreprocessSpec,
    *,
    overwrite: bool = False,
) -> Path:
    """Apply the optional CDF + anomaly transforms to ``aligned_zarr``
    and write a new zarr at ``output``.

    Output zarr carries the same arrays as the aligned input
    (``time``, ``lat``, ``lon``, ``gpi``, ``reference``,
    ``comparison``, ``comparison_flag``) with the same ``(T, N)``
    shape. Only the *values* of ``comparison`` are transformed; the
    sidecar ``.q4r/preprocess.json`` records exactly which transforms
    were applied. When both transforms are disabled, ``comparison`` is
    copied verbatim and the sidecar records
    ``"transforms_applied": []``.

    Args:
        aligned_zarr: Path to an aligned zarr from
            ``next_qa4raster.align.reference_driven`` (per
            ``SPEC-align.md``).
        output: Destination path; parent dir created if absent.
        spec: The transform specification.
        overwrite: Re-run even if output exists.

    Returns:
        The ``output`` path, on success.

    Raises:
        FileNotFoundError: ``aligned_zarr`` missing or not a zarr
            group.
        FileExistsError: output exists and ``overwrite=False``.
        ValueError: parameter-validation failure — empty
            ``training_period``, a training period selecting zero
            rows, ``n_bins < 2``, or ``window_size < 1``.
        RuntimeError: transform failed partway (the
            ``partial_outputs`` attribute lists files written before
            the failure); the tmp dir is cleaned up.
    """
    aligned_zarr = Path(aligned_zarr)
    output = Path(output)

    if not aligned_zarr.exists():
        raise FileNotFoundError(f"Aligned zarr not found: {aligned_zarr}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Preprocessed zarr already exists: {output}")

    # --- Parameter validation: happens before any transform runs
    # (SPEC-preprocess.md § Transforms → CDF matching, § Edge cases).
    if spec.anomaly.window_size < 1:
        raise ValueError(f"anomaly.window_size must be >= 1, got {spec.anomaly.window_size}")
    if spec.cdf_match.enabled and spec.cdf_match.n_bins < 2:
        raise ValueError(f"cdf_match.n_bins must be >= 2, got {spec.cdf_match.n_bins}")

    try:
        src = zarr.open_group(aligned_zarr, mode="r")
    except Exception as exc:  # not a zarr group / unreadable store
        raise FileNotFoundError(
            f"Aligned zarr not found or not a zarr group: {aligned_zarr}"
        ) from exc

    cmp_values = np.asarray(src["comparison"][:], dtype=np.float64)  # (T, N)
    cmp_flag = (
        np.asarray(src["comparison_flag"][:])
        if "comparison_flag" in set(src.array_keys())
        else None
    )
    ref_values = np.asarray(src["reference"][:], dtype=np.float64)  # unchanged
    time = np.asarray(src["time"][:]).astype("int64")
    lat = np.asarray(src["lat"][:])
    lon = np.asarray(src["lon"][:])
    gpi = np.asarray(src["gpi"][:])

    n_t, n_p = cmp_values.shape
    transforms_applied: list[dict[str, Any]] = []
    preprocess_warnings: list[dict[str, Any]] = []

    # 1. CDF matching (per-pixel) if enabled.
    if spec.cdf_match.enabled:
        start_ns, stop_ns = _parse_training_period(spec.cdf_match.training_period)
        if stop_ns <= start_ns:
            raise ValueError(
                "cdf_match.training_period must be a non-empty half-open "
                f"interval [start, stop); got start={_ns_to_iso_z(start_ns)} "
                f"stop={_ns_to_iso_z(stop_ns)}"
            )
        train_idx = np.where((time >= start_ns) & (time < stop_ns))[0]
        if train_idx.size == 0:
            raise ValueError(
                "cdf_match.training_period selects no training rows in the "
                f"aligned zarr (start={_ns_to_iso_z(start_ns)}, "
                f"stop={_ns_to_iso_z(stop_ns)})"
            )

        new_cmp = np.full((n_t, n_p), np.nan, dtype=np.float64)
        degenerate_gpis: list[int] = []
        for p in range(n_p):
            ref_train = ref_values[train_idx, p]
            cmp_train = cmp_values[train_idx, p]
            ref_finite = ref_train[np.isfinite(ref_train)]
            if ref_finite.size == 0:
                # SPEC-preprocess.md § Edge case reporting.
                degenerate_gpis.append(int(gpi[p]))
            new_cmp[:, p] = match_one_pixel(
                ref_train=ref_finite,
                cmp_train=cmp_train[np.isfinite(cmp_train)],
                cmp_values=cmp_values[:, p],
                n_bins=spec.cdf_match.n_bins,
            )
        cmp_values = new_cmp

        transforms_applied.append(
            _cdf_sidecar_entry(
                start_ns=start_ns,
                stop_ns=stop_ns,
                n_bins=spec.cdf_match.n_bins,
                n_training_rows=int(train_idx.size),
            )
        )
        if degenerate_gpis:
            preprocess_warnings.append(
                {
                    "kind": "cdf_match",
                    "reason": "no_finite_reference_in_training_window",
                    "n_pixels": len(degenerate_gpis),
                    "gpi_indices": degenerate_gpis,
                }
            )
            _LOGGER.warning(
                "CDF matching: %d pixel(s) had no finite reference values in "
                "the training window and were emitted as all-NaN: %s",
                len(degenerate_gpis),
                degenerate_gpis,
            )

    # 2. Sliding-window anomaly (per-pixel) if enabled. Runs on the
    # CDF-matched values, per SPEC-preprocess.md § Code Style ordering.
    if spec.anomaly.enabled:
        new_cmp = np.full((n_t, n_p), np.nan, dtype=np.float64)
        for p in range(n_p):
            new_cmp[:, p] = anomaly_one_pixel(
                cmp_values=cmp_values[:, p],
                window_size=spec.anomaly.window_size,
                mode=spec.anomaly.mode,
            )
        cmp_values = new_cmp

        transforms_applied.append(
            _anomaly_sidecar_entry(
                window_size=spec.anomaly.window_size,
                mode=spec.anomaly.mode,
            )
        )
        if spec.anomaly.window_size > n_t:
            # SPEC-preprocess.md § Transforms → Sliding-window anomaly,
            # § Edge cases: "window_size > T: every row's window is
            # incomplete; the transform emits an all-NaN column. Recorded
            # as a preprocess_warnings entry."
            #
            # The spec does NOT pin the `reason` string for this case (it
            # pins "no_finite_reference_in_training_window" for CDF but
            # leaves this one open). "window_size_exceeds_timesteps" is
            # this task's choice; the `kind` matches the transform's
            # sidecar `type` so the warning and the provenance entry pair
            # up by the same name the CDF warning uses.
            all_gpis = [int(g) for g in gpi]
            preprocess_warnings.append(
                {
                    "kind": "sliding_window_anomaly",
                    "reason": "window_size_exceeds_timesteps",
                    "n_pixels": int(n_p),
                    "gpi_indices": all_gpis,
                }
            )
            _LOGGER.warning(
                "Sliding-window anomaly: window_size (%d) exceeds the number "
                "of timesteps (%d); all %d pixel(s) were emitted as all-NaN",
                spec.anomaly.window_size,
                n_t,
                n_p,
            )

    # 3. Atomic write + sidecar.
    write_preprocessed_zarr(
        output,
        time=time,
        lat=lat,
        lon=lon,
        gpi=gpi,
        reference=ref_values,
        comparison=cmp_values,
        comparison_flag=cmp_flag,
    )
    write_preprocess_sidecar(
        output,
        aligned_zarr=aligned_zarr,
        transforms_applied=transforms_applied,
        preprocess_warnings=preprocess_warnings,
    )
    return output
