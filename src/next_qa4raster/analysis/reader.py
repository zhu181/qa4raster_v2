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

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import zarr

if TYPE_CHECKING:
    import pandas as pd
    import xarray as xr

    from next_qa4raster._native import RunSummary as NativeRunSummary

__all__ = ["ResultReader"]


def _pd():
    """Import ``pandas`` on first use.

    The ISMN re-bucketing methods are the only part of this module that
    need pandas, so it is imported lazily — the same pattern the module
    already uses for ``xarray`` (``as_xarray``) and ``netCDF4``
    (``to_netcdf``). ``import next_qa4raster.analysis`` therefore does
    not pull pandas in.
    """
    import pandas as pd  # noqa: PLC0415 — lazy import, see docstring

    return pd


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


# ---------------------------------------------------------------------------
# ISMN re-bucketing layout (rev per ADR-0031, resolution per ADR-0032)
# ---------------------------------------------------------------------------

#: The ``.q4r`` sidecar directory inside every q4r zarr store.
Q4R_DIRNAME = ".q4r"

#: Absolute-path text pointers live here (``reference.txt`` /
#: ``comparison.txt`` / ``comparison_<ci:02d>.txt``).
INHERITS_FROM_DIRNAME = "inherits-from"

#: The ISMN station row table written by ``convert`` for ISMN inputs.
ISMN_STATIONS_FILENAME = "ismn_stations.json"

#: Pointer names tried at hop 2, in resolution order.
#:
#: ``convert`` writes ``ismn_stations.json`` into whichever input store is
#: the ISMN one, and **ISMN is not always the comparison**. When it is the
#: reference — every ``ismn_vs_nsmc_smap_*`` run, i.e. the whole shape-2
#: campaign — the table hangs off ``reference.txt``, so a walk that follows
#: only ``comparison.txt`` can never resolve it even though the evidence is
#: present and correct in the chain.
#:
#: ``comparison.txt`` comes first so a chain carrying the table on both sides
#: resolves exactly as it did before, which keeps the tie-break a documented
#: choice rather than an accident of dictionary ordering. Restoring both is
#: what ADR-0032 actually decided ("the nearest zarr that actually carries
#: ``.q4r/ismn_stations.json``… path-shape-agnostic"); an earlier narrowing
#: of this section to ``comparison.txt`` alone was the defect.
HOP2_POINTER_NAMES = ("comparison.txt", "reference.txt")

#: The sparse→full-grid mapping, used for full-grid corroboration only.
LAND_MASK_FILENAME = "land_mask.json"

#: ADR-0032 bounds the provenance walk at two hops
#: (``result → aligned → convert``).
MAX_PROVENANCE_HOPS = 2

#: ``.q4r/ismn_stations.json`` column order (SPEC-convert.md rev I per
#: ADR-0044 — sensor-level identity; depth pair grouped with the rest
#: of the sensor identity, lat/lon under station location).
ISMN_STATIONS_COLUMNS = (
    "land_pixel_id",
    "network",
    "depth_from",
    "depth_to",
    "sensor_type",
    "station_id",
    "lat",
    "lon",
    "original_timestamp_index",
)

#: Column positions inside a station-table row.
_PIXEL_ID_POS = 0
_NETWORK_POS = 1
_DEPTH_FROM_POS = 2
_DEPTH_TO_POS = 3
_SENSOR_TYPE_POS = 4
_STATION_POS = 5

#: Index / column contracts of the three aggregation levels
#: (SPEC-analysis-reader.md § Public Python Surface, rev per
#: ADR-0044). Every grouping key is the full sensor identity: two
#: sensors of one station sharing a depth band must remain distinct
#: rows — the key is what stops a silent collapse (regression this
#: layout rev rev was written to prevent).
_STATION_INDEX = (
    "land_pixel_id",
    "network",
    "depth_from",
    "depth_to",
    "sensor_type",
    "station_id",
)
_NETWORK_INDEX = (
    "land_pixel_id",
    "network",
    "depth_from",
    "depth_to",
    "sensor_type",
)
_PIXEL_INDEX = ("land_pixel_id",)

_STATION_COLUMNS = ("mean", "std", "count", "n_nan")
_NETWORK_COLUMNS = ("mean", "std", "count", "n_nan", "n_sensors")
_PIXEL_COLUMNS = ("mean", "std", "count", "n_nan", "n_sensors", "n_networks")


def _nan_stats(values: np.ndarray) -> list:
    """``[mean, std, count, n_nan]`` over the finite values only.

    ``mean`` / ``std`` use ``nanmean`` / ``nanstd(ddof=0)`` semantics —
    a single finite value has ``std == 0.0``. ``count`` is the number of
    finite values and ``n_nan`` counts everything non-finite (NaN **or**
    ±inf, which is why this does not use pandas' NaN-only ``count``). An
    all-non-finite group yields ``mean = std = NaN`` and ``count = 0``.
    """
    finite_mask = np.isfinite(values)
    n_finite = int(finite_mask.sum())
    n_nan = int(values.size - n_finite)
    if n_finite == 0:
        return [np.nan, np.nan, 0, n_nan]
    finite = values[finite_mask]
    return [float(finite.mean()), float(finite.std(ddof=0)), n_finite, n_nan]


def _make_index(keys: list[tuple], names: tuple[str, ...]):
    """Build the frame index for an aggregation level.

    A single-level aggregation (``aggregate_by_pixel``) gets a plain
    ``Index`` rather than a one-level ``MultiIndex``: ``df.loc[3,
    "mean"]`` is unambiguous on the former and returns a Series on the
    latter, and the spec's index is simply ``land_pixel_id``.
    """
    pd = _pd()  # noqa: PLC0415 — lazy import, see module helper
    if len(names) == 1:
        return pd.Index([key[0] for key in keys], name=names[0])
    return pd.MultiIndex.from_tuples(keys, names=list(names))


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_station_table(path: Path) -> tuple[list[list], tuple[str, ...]]:
    """Read ``.q4r/ismn_stations.json`` into ``(rows, columns)``.

    The sidecar's own ``columns`` list wins when present, so a future
    ``convert`` rev that reorders the row table does not silently
    mis-index it; the spec-pinned order is the fallback.
    """
    payload = _read_json(path)
    rows = [list(row) for row in payload.get("rows", [])]
    columns = tuple(payload.get("columns") or ISMN_STATIONS_COLUMNS)
    return rows, columns


def _read_land_mask_near(store: Path) -> dict | None:
    """Read the nearest ``.q4r/land_mask.json`` at or above ``store``.

    Used only for the full-grid corroboration recorded in
    ``DataFrame.attrs``; the station row table does not depend on it.
    """
    for candidate in (store,):
        path = candidate / Q4R_DIRNAME / LAND_MASK_FILENAME
        if path.is_file():
            try:
                payload = _read_json(path)
            except (OSError, ValueError):
                return None
            return payload if isinstance(payload, dict) else None
    return None


@dataclass(frozen=True)
class _StationTable:
    """A resolved ISMN station table plus where it came from."""

    path: Path
    store: Path
    rows: list[list]
    columns: tuple[str, ...]
    comparison_index: int
    land_mask: dict | None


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
            elif name.startswith("tcol_") and not name.endswith("_ci"):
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
            elif name.startswith("stability_") and not name.endswith("_ci"):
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

    # -- ISMN re-bucketing (rev per ADR-0031, resolved per ADR-0032) -------

    def aggregate_by_station(
        self,
        metric: str,
        *,
        network: str | None = None,
        depth_from: float | None = None,
        depth_to: float | None = None,
        sensor_type: str | None = None,
    ) -> pd.DataFrame:
        """Per-sensor aggregation of ``metric`` (rev per ADR-0044).

        Index: ``(land_pixel_id, network, depth_from, depth_to,
        sensor_type, station_id)``. Columns: ``mean`` / ``std`` /
        ``count`` / ``n_nan``.

        The grouping key is the full sensor identity, not the station:
        two sensors of one station that share a network and a depth
        band appear as two distinct rows and are never collapsed —
        ``aggregate_by_network`` is the level that does the
        collapsing. The method name is carried over from the
        station-level era; the grouping key, not the name, is the
        contract.

        The ISMN station table is located through the result zarr's
        ``.q4r/inherits-from/`` chain (bounded at two hops) rather than
        copied into the result store, per ADR-0032 — so this method
        needs the upstream inputs to still be in place.

        Args:
            metric: A pairwise metric name (``"pearson_r"``, ``"bias"``, ...).
            network: Restrict to one station network (exact string match).
            depth_from: Restrict to one ``depth_from`` value (exact
                match — no tolerance, no band reconciliation).
            depth_to: Restrict to one ``depth_to`` value (exact match).
            sensor_type: Restrict to one sensor type (exact match on
                the sidecar's ``sensor_type``, which mirrors
                ``SensorId.instrument``; see ``SPEC-convert.md``
                rev I #12 / ADR-0044).

        Returns:
            A DataFrame sorted by the index columns, with the resolution
            provenance recorded on ``.attrs``.

        Raises:
            KeyError: no comparison has a resoluble ISMN station table.
                The message names every hop tried and why it was rejected.
        """
        table, attempts = self._resolve_station_table(metric)
        if table is None:
            raise KeyError(self._no_station_table_message(metric, attempts))
        frame = self._aggregate_pairs(
            self._station_pairs(
                table,
                metric,
                network=network,
                depth_from=depth_from,
                depth_to=depth_to,
                sensor_type=sensor_type,
            ),
            indices=_STATION_INDEX,
            columns=_STATION_COLUMNS,
            extra_key_names=(),
        )
        frame.attrs = self._provenance_attrs(table)
        return frame

    def aggregate_by_network(
        self,
        metric: str,
        *,
        depth_from: float | None = None,
        depth_to: float | None = None,
        sensor_type: str | None = None,
    ) -> pd.DataFrame:
        """Per-network aggregation of ``metric`` (rev per ADR-0044).

        Index: ``(land_pixel_id, network, depth_from, depth_to,
        sensor_type)`` — the same as the station index without
        ``station_id``. Columns: ``mean`` / ``std`` / ``count`` /
        ``n_nan`` / ``n_sensors`` (the number of distinct sensor
        identities collapsed into the row).

        The key is widened to the full sensor identity for the same
        reason as :meth:`aggregate_by_station`: without ``depth_to``
        and ``sensor_type``, two distinct sensors would share a row
        and their values would be silently combined. The count
        column is ``n_sensors`` (not ``n_stations``) because the unit
        is the sensor, not the station.

        Same station-table resolution as :meth:`aggregate_by_station`.
        ``network`` is a grouping key here, so it is not a parameter.
        """
        table, attempts = self._resolve_station_table(metric)
        if table is None:
            raise KeyError(self._no_station_table_message(metric, attempts))
        frame = self._aggregate_pairs(
            self._station_pairs(
                table,
                metric,
                network=None,
                depth_from=depth_from,
                depth_to=depth_to,
                sensor_type=sensor_type,
            ),
            indices=_NETWORK_INDEX,
            columns=_NETWORK_COLUMNS,
            extra_key_names=("n_sensors",),
        )
        frame.attrs = self._provenance_attrs(table)
        return frame

    def aggregate_by_pixel(self, metric: str) -> pd.DataFrame:
        """Per-``land_pixel_id`` aggregation of ``metric``.

        Index: ``land_pixel_id``. Columns: ``mean`` / ``std`` /
        ``count`` / ``n_nan`` / ``n_sensors`` / ``n_networks``
        (rev per ADR-0044 — ``n_stations`` was the count of
        station ids, but the unit is now the sensor, so the column
        tracks the count of distinct sensor identities collapsed
        into the row).

        Unlike the other two, this works for **every** comparison. When
        no ISMN station table is resoluble it falls back to comparison 0
        and the raw per-pixel metric value: ``land_pixel_id`` is the
        result zarr's own pixel coordinate (the auxiliary ``gpi`` array
        when present, else the ``pixel`` index), ``mean`` is the value,
        ``std`` is ``0.0`` for a finite value and ``NaN`` otherwise,
        ``count`` is 1 / 0, and ``n_sensors`` / ``n_networks`` are 1.
        """
        table, attempts = self._resolve_station_table(metric)
        if table is None:
            frame = self._aggregate_raw_pixels(metric)
            frame.attrs = self._provenance_attrs(None, attempts=attempts)
            return frame
        frame = self._aggregate_pairs(
            self._station_pairs(
                table,
                metric,
                network=None,
                depth_from=None,
                depth_to=None,
                sensor_type=None,
            ),
            indices=_PIXEL_INDEX,
            columns=_PIXEL_COLUMNS,
            extra_key_names=("n_sensors", "n_networks"),
        )
        frame.attrs = self._provenance_attrs(table)
        return frame

    # -- station-table resolution (ADR-0032) ------------------------------

    def _comparison_pointer_indices(self) -> list[int]:
        """Ascending comparison indices that have an ``inherits-from`` pointer.

        Falls back to ``[0]`` so a result zarr with no chain at all still
        produces a message naming ``comparison_00.txt`` (the hop the
        resolution would have needed) rather than an empty hop list.
        """
        inherits = self._output_zarr / Q4R_DIRNAME / INHERITS_FROM_DIRNAME
        found: list[int] = []
        if inherits.is_dir():
            for path in inherits.iterdir():
                name = path.name
                if not name.startswith("comparison_") or not name.endswith(".txt"):
                    continue
                digits = name[len("comparison_") : -len(".txt")]
                if digits.isdigit():
                    found.append(int(digits))
        return sorted(found) if found else [0]

    def _resolve_station_table(self, metric: str) -> tuple[_StationTable | None, list[str]]:
        """Locate the station table for the lowest-index ISMN comparison.

        Walks ``comparison_<ci:02d>.txt`` at hop 1, then that zarr's
        ``comparison.txt`` **and** ``reference.txt`` at hop 2 (bounded,
        per ADR-0032), and uses the first zarr carrying a
        ``.q4r/ismn_stations.json`` whose row count matches the
        metric array's length.

        Both hop-2 pointer names are tried because ``convert`` writes the
        table into whichever input store is the ISMN one, and ISMN is the
        reference — not the comparison — in every ``ismn_vs_nsmc_smap_*``
        run. ``comparison.txt`` is still tried first, so a chain with the
        table on both sides resolves as it always did.

        Returns:
            ``(table_or_None, attempts)``. ``attempts`` is the audit
            trail used to build the ``KeyError`` message: one entry per
            hop that was tried and rejected, in order.
        """
        attempts: list[str] = []
        for ci in self._comparison_pointer_indices():
            pointer = (
                self._output_zarr / Q4R_DIRNAME / INHERITS_FROM_DIRNAME / f"comparison_{ci:02d}.txt"
            )
            if not pointer.is_file():
                attempts.append(f"hop 1: pointer file missing at {pointer}")
                continue
            hop1 = Path(pointer.read_text(encoding="utf-8").strip())
            chain: list[tuple[str, Path]] = [("hop 1", hop1)]
            # Both pointer names at hop 2 — see HOP2_POINTER_NAMES. Following
            # only `comparison.txt` left every ISMN-as-reference store
            # unresolvable, which is every shape-2 result in the campaign.
            for pointer_name in HOP2_POINTER_NAMES:
                hop2_pointer = hop1 / Q4R_DIRNAME / INHERITS_FROM_DIRNAME / pointer_name
                if hop2_pointer.is_file():
                    chain.append(
                        (
                            f"hop 2 [{pointer_name}]",
                            Path(hop2_pointer.read_text(encoding="utf-8").strip()),
                        )
                    )
                else:
                    attempts.append(f"hop 2: pointer file missing at {hop2_pointer}")

            metric_len = self._metric_length(metric, ci)
            for label, store in chain:
                sidecar = store / Q4R_DIRNAME / ISMN_STATIONS_FILENAME
                if not sidecar.is_file():
                    attempts.append(f"{label}: no {ISMN_STATIONS_FILENAME} in {store}")
                    continue
                rows, columns = _read_station_table(sidecar)
                if metric_len is not None and len(rows) != metric_len:
                    attempts.append(
                        f"{label}: {ISMN_STATIONS_FILENAME} in {store} has "
                        f"{len(rows)} rows but the metric array has {metric_len}"
                    )
                    continue
                return (
                    _StationTable(
                        path=sidecar,
                        store=store,
                        rows=rows,
                        columns=columns,
                        comparison_index=ci,
                        land_mask=_read_land_mask_near(store),
                    ),
                    attempts,
                )
        return None, attempts

    def _metric_length(self, metric: str, combination_idx: int) -> int | None:
        """Length of the on-disk metric array, or ``None`` if absent."""
        name = self._resolve_array_name(metric, combination_idx)
        try:
            group = zarr.open_group(self._output_zarr, mode="r")
            return int(group[name].shape[0])
        except (KeyError, FileNotFoundError, ValueError):
            return None

    def _no_station_table_message(self, metric: str, attempts: list[str]) -> str:
        """Build the not-ISMN ``KeyError`` text (ADR-0032)."""
        tried = "\n".join(f"  - {line}" for line in attempts) or "  - (no hops found)"
        return (
            f"No comparison in {self._output_zarr} has a resoluble ISMN "
            f"station table ({ISMN_STATIONS_FILENAME}) for metric {metric!r}, "
            f"so it cannot be re-bucketed by station or network. "
            f"aggregate_by_station / aggregate_by_network require an "
            f"ISMN-derived comparison; use aggregate_by_pixel for per-pixel "
            f"values. Hops tried:\n{tried}"
        )

    # -- aggregation helpers ----------------------------------------------

    def _metric_values(self, metric: str, comparison_idx: int, n: int) -> np.ndarray:
        """Read the per-N metric values for ``comparison_idx``.

        A missing array is a NaN column rather than an error: the kernel
        guarantees one array per requested (comparison, metric) slot, and
        a non-rectangular store degrades to NaN elsewhere in this class
        too (see ``as_xarray``).
        """
        name = self._resolve_array_name(metric, comparison_idx)
        try:
            group = zarr.open_group(self._output_zarr, mode="r")
            return np.asarray(group[name][:], dtype=np.float64).reshape(-1)
        except KeyError:
            return np.full(n, np.nan, dtype=np.float64)

    def _station_pairs(
        self,
        table: _StationTable,
        metric: str,
        *,
        network: str | None,
        depth_from: float | None,
        depth_to: float | None,
        sensor_type: str | None,
    ) -> list[tuple[list, float]]:
        """Zip the station rows with their metric values, then filter.

        Values are position-parallel to ``table.rows`` (both describe the
        same N entries), so the filter has to be applied to the pairs —
        filtering rows alone would misalign the values.

        All three depth-side filters (``depth_from``, ``depth_to``,
        ``sensor_type``) are exact-match on the corresponding sidecar
        column. There is no band reconciliation between ``depth_from``
        and ``depth_to`` — the sidecar's value is the contract.
        """
        values = self._metric_values(metric, table.comparison_index, len(table.rows))
        pairs = [(row, float(value)) for row, value in zip(table.rows, values, strict=True)]
        if network is not None:
            pairs = [pair for pair in pairs if pair[0][_NETWORK_POS] == network]
        if depth_from is not None:
            pairs = [pair for pair in pairs if pair[0][_DEPTH_FROM_POS] == depth_from]
        if depth_to is not None:
            pairs = [pair for pair in pairs if pair[0][_DEPTH_TO_POS] == depth_to]
        if sensor_type is not None:
            pairs = [pair for pair in pairs if pair[0][_SENSOR_TYPE_POS] == sensor_type]
        return pairs

    def _aggregate_pairs(
        self,
        pairs: list[tuple[list, float]],
        *,
        indices: tuple[str, ...],
        columns: tuple[str, ...],
        extra_key_names: tuple[str, ...],
    ) -> pd.DataFrame:
        """Group ``(row, value)`` pairs and apply nan-aware statistics.

        Grouping is manual (a dict keyed by the index tuple) rather than
        ``DataFrame.groupby`` so the sort order is plain tuple order and
        mixed numpy/python scalars cannot change the grouping dtype. The
        result is sorted by the index columns, per the spec.
        """
        pd = _pd()  # noqa: PLC0415 — lazy import, see module helper
        positions = [indices.index(name) for name in indices]
        groups: dict[tuple, list[tuple[list, float]]] = {}
        for row, value in pairs:
            key = tuple(row[p] for p in positions)
            groups.setdefault(key, []).append((row, value))

        keys = sorted(groups)
        records: list[list] = []
        for key in keys:
            group = groups[key]
            stats = _nan_stats(np.array([value for _row, value in group], dtype=np.float64))
            # ``n_sensors`` is the number of distinct sensors collapsed
            # into the row. A sensor's identity here is its full
            # ``(land_pixel_id, network, depth_from, depth_to,
            # sensor_type)`` tuple — but the grouping key already pins
            # five of those columns, so what remains at the network
            # level is the count of distinct ``station_id``s (the only
            # sensor-identity column not in the network index). The
            # pixel level counts distinct ``station_id``s *and*
            # distinct ``network``s in the group.
            if "n_sensors" in extra_key_names:
                stats.append(len({row[_STATION_POS] for row, _v in group}))
            if "n_networks" in extra_key_names:
                stats.append(len({row[_NETWORK_POS] for row, _v in group}))
            # Only the statistic columns go in the frame body: the key
            # columns are the (Multi)Index.
            records.append(stats)

        index = _make_index(keys, indices)
        return pd.DataFrame(records, index=index, columns=list(columns))

    def _aggregate_raw_pixels(self, metric: str) -> pd.DataFrame:
        """Non-ISMN fallback: the raw per-pixel metric value per pixel."""
        pd = _pd()  # noqa: PLC0415 — lazy import, see module helper
        group = zarr.open_group(self._output_zarr, mode="r")
        values = self._metric_values(metric, 0, int(self._summary.n_pixels))
        pixels = self._coord_pixel(group)[: values.shape[0]]

        records: list[list] = []
        for value in values:
            finite = bool(np.isfinite(value))
            records.append(
                [
                    float(value) if finite else np.nan,
                    0.0 if finite else np.nan,
                    1 if finite else 0,
                    0 if finite else 1,
                    # Non-ISMN fallback: one value per pixel, no sensor
                    # grouping to track. ``n_sensors = n_networks = 1``
                    # is the documented value (SPEC-analysis-reader.md §
                    # ISMN re-bucketing config, ADR-0044).
                    1,
                    1,
                ]
            )
        index = _make_index([(int(p),) for p in pixels], _PIXEL_INDEX)
        return pd.DataFrame(records, index=index, columns=list(_PIXEL_COLUMNS))

    def _provenance_attrs(
        self,
        table: _StationTable | None,
        *,
        attempts: list[str] | None = None,
    ) -> dict:
        """The resolution provenance recorded on ``DataFrame.attrs``."""
        attrs: dict = {
            "comparison_index": None if table is None else table.comparison_index,
            "ismn_stations_path": None if table is None else str(table.path),
            "land_mask_target_grid": None,
            "n_full_pixels": None,
            "n_land_pixels": None,
            "land_pixel_ids_in_land_mask": None,
        }
        if attempts is not None:
            attrs["resolution_attempts"] = list(attempts)
        if table is None:
            return attrs
        attrs["comparison_index"] = table.comparison_index
        if table.land_mask is not None:
            attrs["land_mask_target_grid"] = table.land_mask.get("target_grid")
            attrs["n_full_pixels"] = table.land_mask.get("n_full_pixels")
            attrs["n_land_pixels"] = table.land_mask.get("n_land_pixels")
            known = set(table.land_mask.get("land_pixel_ids") or [])
            attrs["land_pixel_ids_in_land_mask"] = all(
                row[_PIXEL_ID_POS] in known for row in table.rows
            )
        return attrs

    # -- magic -----------------------------------------------------------

    def __repr__(self) -> str:
        return f"ResultReader(output_zarr={self._output_zarr!s}, summary={self._summary!r})"
