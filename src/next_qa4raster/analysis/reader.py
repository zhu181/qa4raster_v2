"""``ResultReader`` — open the ``rust-core`` output zarr as xarray / numpy.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
populates this module per ``SPEC-analysis-reader.md`` § Public
Python Surface.

The reader is the documented consumer-side surface for the
``rust-core`` output. Per the SPEC:

- ``as_xarray()`` returns an ``xarray.Dataset`` with named
  dimensions ``pixel`` / ``combination`` / ``metric`` and
  auxiliary ``lat`` / ``lon`` coords (OQ3 = A).
- ``as_numpy(metric, combination_idx)`` returns a flat
  ``numpy.ndarray`` (shape ``(N_pixels,)`` for scalar metrics,
  ``(N_pixels, 3)`` for tcol).
- ``to_netcdf(path)`` writes a single netCDF4 file with the
  same per-pixel variables as ``as_xarray()`` (best-effort;
  doesn't preserve every zarr-specific detail — see SPEC §
  Public Python Surface).
- ``summary`` exposes the ``RunSummary`` returned by the Rust
  run.

``xarray`` and ``netCDF4`` are imported lazily inside the methods
that need them (``as_xarray``, ``to_netcdf``). The rest of the
class is numpy + pathlib + zarr only.

The reader never writes to the result zarr (per SPEC § Boundaries
"Never: The reader never writes to the result zarr; it only
reads.").
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import zarr

if TYPE_CHECKING:
    import xarray as xr

    from next_qa4raster._native import RunSummary as NativeRunSummary

__all__ = ["ResultReader"]


# ---------------------------------------------------------------------------
# Naming conventions — mirrored from
# ``crates/rust-core/src/output/writer.rs``.
# ---------------------------------------------------------------------------


#: Pairwise array name template (``{cmp_label}_{metric_name}``).
PAIRWISE_TEMPLATE = "pairwise_{cmp_label}_{metric_name}"

#: Tcol array name template (no ``cmp_label`` — tcol is family-level).
TCOL_TEMPLATE = "tcol_{metric_name}"

#: Stability array name template. The kernel writes the
#: ``bulk|...`` prefix as ``_`` (per ``writer.rs`` line 318), so
#: the on-disk keys are ``stability_bulk_slopeR`` /
#: ``stability_bulk_slopeBIAS`` / ``stability_bulk_slopeurmsd``.
STABILITY_TEMPLATE = "stability_{key}"

#: The metric names carried under each tcol key on disk.
TCOL_KEYS = ("snr", "err_std", "beta")

#: The stability keys on disk (with the underscore form the
#: kernel writes; see ``writer.rs::write_stability_arrays``).
STABILITY_KEYS = (
    "bulk_slopeR",
    "bulk_slopeBIAS",
    "bulk_slopeurmsd",
)


class ResultReader:
    """Read a ``rust-core`` output zarr as xarray or numpy.

    Construct via ``ResultReader(output_zarr, summary)`` directly,
    or via the convenience ``RunResult.open()`` method on the
    handle returned by ``run_validation``.

    The constructor stores the path and the summary; the on-disk
    group is opened lazily by ``as_xarray`` / ``as_numpy`` /
    ``to_netcdf`` so callers that only need ``.summary`` don't pay
    any read cost.

    Per ``SPEC-analysis-reader.md`` § Boundaries "Never: Hold open
    file handles on the result zarr across calls. Each reader
    call opens fresh; caching is the caller's responsibility", we
    open the group per call rather than caching it.
    """

    def __init__(self, output_zarr: Path, summary: NativeRunSummary) -> None:
        self._output_zarr = Path(output_zarr)
        self._summary = summary

    @property
    def summary(self) -> NativeRunSummary:
        """The ``RunSummary`` returned by ``next_qa4raster._native.run``."""
        return self._summary

    @property
    def output_zarr(self) -> Path:
        """The path to the on-disk result zarr."""
        return self._output_zarr

    def as_xarray(self) -> xr.Dataset:
        """Open the result zarr as ``xarray.Dataset``.

        Per SPEC Resolved Decisions OQ3 = A, the returned dataset
        attaches ``lat`` / ``lon`` as auxiliary coordinates on the
        ``pixel`` dim so downstream users can
        ``result.sel(lat=..., lon=...)`` without re-deriving them.

        The dataset carries named dimensions ``pixel``,
        ``combination``, and ``metric``: the pairwise metrics are
        stacked into one ``pairwise`` variable with dims
        ``(combination, metric, pixel)``, so
        ``result["pairwise"].sel(combination=0, metric="pearson_r")``
        returns the per-tuple float64 array of shape ``(pixel,)``
        documented in the SPEC § Public Python Surface. Tcol metrics
        keep their per-metric variables (``tcol_snr`` / ...) with a
        trailing ``dataset_idx`` dim; stability metrics keep
        per-key variables (``stability_bulk_slopeR`` / ...).
        Bootstrap CI arrays (``*_ci``) are not part of the xarray
        view — read them with ``as_numpy("<full array name>")``.

        Per SPEC § Boundaries "Never: Hold open file handles on
        the result zarr across calls", this method opens the group
        fresh and releases it before returning.
        """
        import xarray as xr  # noqa: PLC0415 — lazy import (see module docstring)

        if not self._output_zarr.exists():
            raise FileNotFoundError(f"result zarr not found: {self._output_zarr}")

        # zarr v3 ``Group`` does not expose ``__enter__`` /
        # ``__exit__``; each ``open_group`` call returns a fresh
        # handle bound to its own store, and the handle is GC'd
        # when the function returns. Per SPEC § Boundaries
        # "Never: Hold open file handles on the result zarr across
        # calls", this is the right boundary: every call opens a
        # new view and releases it before the function returns.
        g = zarr.open_group(self._output_zarr, mode="r")

        # Pixel coord + auxiliary lat/lon. ``pixel`` is the dim of
        # ``lat`` / ``lon`` when those are present (length-N 1-D
        # arrays the kernel copies from the reference store).
        pixel_values = self._coord_pixel(g)
        aux_lat = self._maybe_aux_coord(g, "lat")
        aux_lon = self._maybe_aux_coord(g, "lon")

        def _base_coords() -> dict[str, xr.DataArray]:
            coords: dict[str, xr.DataArray] = {
                "pixel": xr.DataArray(pixel_values, dims=("pixel",), name="pixel"),
            }
            if aux_lat is not None:
                coords["lat"] = xr.DataArray(aux_lat, dims=("pixel",), name="lat")
            if aux_lon is not None:
                coords["lon"] = xr.DataArray(aux_lon, dims=("pixel",), name="lon")
            return coords

        # Discover the pairwise (combination, metric) grid from the
        # on-disk array names (``pairwise_cmp{ci}_{metric}``, CI
        # arrays excluded). The writer guarantees one array per
        # requested (comparison, metric) slot; a missing slot (a
        # non-rectangular store) degrades to NaN rather than a hard
        # error.
        entries: dict[tuple[int, str], tuple[np.ndarray, dict]] = {}
        combinations: set[int] = set()
        metric_names: set[str] = set()
        arrays: dict[str, xr.DataArray] = {}

        for name in g.array_keys():
            arr = g[name]
            data = np.asarray(arr[:], dtype=np.float64)
            arr_attrs = dict(arr.attrs)
            if name.startswith("pairwise_cmp") and not name.endswith("_ci"):
                ci_s, sep, metric = name[len("pairwise_cmp") :].partition("_")
                if not sep or not ci_s.isdigit():
                    continue
                ci = int(ci_s)
                entries[(ci, metric)] = (data, arr_attrs)
                combinations.add(ci)
                metric_names.add(metric)
            elif name.startswith("tcol_"):
                metric = name[len("tcol_") :]
                n_datasets = data.shape[1] if data.ndim > 1 else 1
                arrays[name] = xr.DataArray(
                    data,
                    dims=("pixel", "dataset_idx"),
                    coords={
                        **_base_coords(),
                        "dataset_idx": xr.DataArray(np.arange(n_datasets), dims=("dataset_idx",)),
                    },
                    name=name,
                    attrs={**arr_attrs, "metric_name": metric},
                )
            elif name.startswith("stability_"):
                key = name[len("stability_") :]
                arrays[name] = xr.DataArray(
                    data,
                    dims=("pixel",),
                    coords=_base_coords(),
                    name=name,
                    attrs={**arr_attrs, "metric_name": key},
                )

        if entries:
            combo_list = sorted(combinations)
            metric_list = sorted(metric_names)
            n_pixels = pixel_values.shape[0]
            stacked = np.full(
                (len(combo_list), len(metric_list), n_pixels), np.nan, dtype=np.float64
            )
            for (ci, metric), (data, _attrs) in entries.items():
                stacked[combo_list.index(ci), metric_list.index(metric), :] = data
            pairwise_attrs: dict = {}
            for (_ci, _m), (_d, attrs) in entries.items():
                pairwise_attrs.update(attrs)
                break  # attrs are shared across the grid; take the first
            arrays["pairwise"] = xr.DataArray(
                stacked,
                dims=("combination", "metric", "pixel"),
                coords={
                    **_base_coords(),
                    "combination": xr.DataArray(combo_list, dims=("combination",)),
                    "metric": xr.DataArray(metric_list, dims=("metric",)),
                },
                name="pairwise",
                attrs={
                    **pairwise_attrs,
                    "n_combinations": len(combo_list),
                    "n_metrics": len(metric_list),
                },
            )

        return xr.Dataset(arrays)

    def as_numpy(
        self,
        metric: str,
        combination_idx: int = 0,
    ) -> np.ndarray:
        """Return one metric as a flat ``float64`` ``numpy.ndarray``.

        Args:
            metric: the canonical metric name. Pairwise metrics are
                selected with their bare schema key (e.g.
                ``"pearson_r"``, ``"bias"``). Tcol and stability
                metrics accept either the bare key (e.g.
                ``"snr"``) or the family-prefixed key (e.g.
                ``"tcol_snr"``) — both are accepted for ergonomic
                reasons.
            combination_idx: zero-based comparison index (the
                position of the comparison in the config's
                ``comparisons`` list). Ignored for tcol /
                stability metrics (which are family-level).

        Returns:
            ``numpy.ndarray`` of shape ``(n_pixels,)`` for pairwise /
            stability metrics, or ``(n_pixels, 3)`` for tcol.

        Raises:
            KeyError: the requested metric is not present in the
                result zarr (e.g. the run did not include that
                family).
            FileNotFoundError: the result zarr is missing.
        """
        if not self._output_zarr.exists():
            raise FileNotFoundError(f"result zarr not found: {self._output_zarr}")

        array_name = self._resolve_array_name(metric, combination_idx)

        # zarr v3 ``Group`` does not expose ``__enter__`` /
        # ``__exit__``; ``open_group`` returns a fresh handle that
        # is GC'd on return. Per SPEC § Boundaries "Never: Hold
        # open file handles on the result zarr across calls."
        g = zarr.open_group(self._output_zarr, mode="r")
        if array_name not in g:
            raise KeyError(
                f"metric {metric!r} (combination_idx={combination_idx}) "
                f"not present in result zarr; expected array {array_name!r}"
            )
        return np.asarray(g[array_name][:], dtype=np.float64)

    def to_netcdf(self, path: Path) -> None:
        """Write the result zarr as a single netCDF4 file.

        Best-effort per SPEC § Public Python Surface. The output
        file has every per-pixel array ``as_xarray()`` would
        expose, plus the auxiliary ``lat`` / ``lon`` coords and a
        ``run_summary`` global attribute holding the RunSummary
        JSON-ish representation. Compression is left at the
        xarray default (zlib level 4); callers who care about
        file size can re-write with custom encoding.
        """
        ds = self.as_xarray()
        # Attach the RunSummary as a global attribute so
        # downstream tools (qa4sm-reader / netcdf viewers) can
        # surface the per-pixel counts without re-reading the
        # .q4r/run.json sidecar.
        ds.attrs["run_id"] = self._summary.run_id
        ds.attrs["n_pixels"] = int(self._summary.n_pixels)
        ds.attrs["ok_pixels"] = int(self._summary.ok_pixels)
        ds.attrs["error_pixels"] = int(self._summary.error_pixels)
        ds.attrs["duration_seconds"] = float(self._summary.duration_seconds)
        ds.to_netcdf(path)

    # -- private helpers --------------------------------------------------

    def _resolve_array_name(self, metric: str, combination_idx: int) -> str:
        """Translate a public metric name + combination index to the
        on-disk array name (matching ``rust-core`` ``writer.rs``).

        Bare schema keys are accepted for pairwise / tcol /
        stability metrics. The family-prefixed forms (``tcol_*``,
        ``stability_*``) are also accepted for ergonomic reasons.

        Unknown bare keys (e.g. ``"snr"`` without the ``tcol_``
        prefix) route to the tcol / stability family based on the
        known key set (see ``TCOL_KEYS`` / ``STABILITY_KEYS``).
        Anything else is treated as a pairwise metric — that's the
        common case (``pearson_r`` / ``bias`` / ``rmsd`` / ...),
        so the wrong-family ambiguity is rare in practice. Pairwise
        metrics with the explicit ``pairwise_cmp...`` prefix pass
        through unchanged.
        """
        # Already family-prefixed form (e.g. "tcol_snr", "stability_bulk_slopeR",
        # or fully-qualified "pairwise_cmp0_pearson_r").
        if metric.startswith("tcol_"):
            return metric
        if metric.startswith("stability_"):
            return metric
        if metric.startswith("pairwise_cmp"):
            return metric  # already fully qualified

        # Bare key — route by known family membership.
        if metric in TCOL_KEYS:
            return TCOL_TEMPLATE.format(metric_name=metric)
        if metric in STABILITY_KEYS:
            return STABILITY_TEMPLATE.format(key=metric)

        # Default: treat as a pairwise metric (the common case).
        # The ``combination_idx`` argument is required here.
        if combination_idx < 0:
            raise ValueError(
                f"pairwise metric {metric!r} requires combination_idx ≥ 0; got {combination_idx}"
            )
        return PAIRWISE_TEMPLATE.format(cmp_label=f"cmp{combination_idx}", metric_name=metric)

    def _coord_pixel(self, group: zarr.Group) -> np.ndarray:
        """Build the ``pixel`` coordinate (0..N-1) from the result zarr.

        Falls back to ``np.arange`` derived from the first pairwise
        array's shape if the group has no ``gpi`` array (the kernel
        writes ``gpi`` for completeness; this fallback keeps the
        reader usable on minimal result stores that omit it).
        """
        try:
            return np.asarray(group["gpi"][:], dtype=np.int64)
        except KeyError:
            # Fallback: derive from the first scalar pairwise array's
            # shape.
            for name in group.array_keys():
                if name.startswith("pairwise_cmp0_"):
                    arr = group[name]
                    return np.arange(arr.shape[0], dtype=np.int64)
            # Last resort: n_pixels from the RunSummary.
            return np.arange(int(self._summary.n_pixels), dtype=np.int64)

    def _maybe_aux_coord(self, group: zarr.Group, name: str) -> np.ndarray | None:
        """Return an auxiliary coord array or ``None`` if missing."""
        try:
            return np.asarray(group[name][:], dtype=np.float64)
        except KeyError:
            return None

    # -- magic -----------------------------------------------------------

    def __repr__(self) -> str:
        return f"ResultReader(output_zarr={self._output_zarr!s}, summary={self._summary!r})"
