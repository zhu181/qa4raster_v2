"""Pydantic v2 models for the new JSON config schema.

Task 16 (``analysis-reader config + deprecation adapter``) wires
up the pydantic models whose JSON shape is documented in
``SPEC-analysis-reader.md`` § "JSON Config Schema (new design)".

Models:

- ``ConfigDict`` (top-level config).
- ``DatasetConfig`` / ``ComparisonConfig`` (per-dataset inputs;
  ``ComparisonConfig`` adds ``window_hours`` for the temporal
  matching window).
- ``BBoxConfig`` (geographic bbox with ``south ≤ north``,
  ``west ≤ east`` validator).
- ``MetricsConfig`` / ``BootstrapConfig`` (metric scope +
  optional bootstrap CI).
- ``time_range`` is modelled as ``tuple[date, date] | None``
  to match the spec JSON shape ``["2017-01-01", "2021-12-31"]``;
  pydantic coerces the ISO date strings.

All models use ``extra="forbid"`` (SPEC § Boundaries "Always:
the reader never writes to the result zarr" — extends to "the
config never silently accepts fields the user did not declare").
Validation errors raised here are caught by ``config.load`` and
re-raised as ``next_qa4raster.errors.ConfigError``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BBoxConfig(BaseModel):
    """Geographic bounding box ``(south, west, north, east)`` in
    degrees. Order matches the pyo3-bindings surface
    (``SPEC-pyo3-bindings.md`` Resolved Decisions OQ2 = B) and
    the canonical ``pytesmo`` convention.
    """

    model_config = ConfigDict(extra="forbid")
    south: float
    west: float
    north: float
    east: float

    @model_validator(mode="after")
    def _check_order(self) -> BBoxConfig:
        if self.south > self.north:
            raise ValueError(f"bbox.south ({self.south}) must be ≤ bbox.north ({self.north})")
        if self.west > self.east:
            raise ValueError(f"bbox.west ({self.west}) must be ≤ bbox.east ({self.east})")
        return self


class DatasetConfig(BaseModel):
    """One per-dataset reference for ``reference`` or
    ``comparisons[]``. ``dataset_zarr`` is the path to the
    already-converted zarr group (the convert CLI's output)."""

    model_config = ConfigDict(extra="forbid")
    short_name: str
    dataset_zarr: Path
    variable: Annotated[str, "default matches SPEC-convert.md § On-Disk Layout"] = "soil_moisture"


class ComparisonConfig(DatasetConfig):
    """``comparisons[]`` entry — a ``DatasetConfig`` plus the
    temporal matching window. Window of 0 is strict (only exact
    timestamp matches); negative is rejected."""

    window_hours: float = 12.0  # SPEC-align.md default

    @model_validator(mode="after")
    def _check_window_non_negative(self) -> ComparisonConfig:
        if self.window_hours < 0:
            raise ValueError(f"comparisons[].window_hours must be ≥ 0; got {self.window_hours}")
        return self


class BootstrapConfig(BaseModel):
    """Bootstrap CI config. ``n_resamples`` must be ≥ 1 and is
    capped at 10000 to keep wall-clock time reasonable (a higher
    cap is a follow-up; the cap is a v1 conservative default)."""

    model_config = ConfigDict(extra="forbid")
    n_resamples: int = Field(ge=1, le=10000)
    method: Literal["percentile", "bca", "basic"] = "percentile"


class MetricsConfig(BaseModel):
    """Which metric families the run computes. ``scope`` is the
    top-level switch (``pairwise`` / ``tcol`` / ``stability`` /
    ``all``); ``pairwise`` overrides the per-metric subset when
    ``scope == "pairwise"``. ``bootstrap`` only makes sense when
    the run includes at least one of ``tcol`` / ``stability``."""

    model_config = ConfigDict(extra="forbid")
    scope: Literal["pairwise", "tcol", "stability", "all"] = "pairwise"
    pairwise: list[str] | None = None
    tcol: bool = False
    stability: bool = False
    bootstrap: BootstrapConfig | None = None

    @model_validator(mode="after")
    def _check_bootstrap_requires_tcol_or_stability(self) -> MetricsConfig:
        if self.bootstrap is not None and not (self.tcol or self.stability):
            raise ValueError(
                "metrics.bootstrap is requested but neither metrics.tcol nor "
                "metrics.stability is enabled; bootstrap CIs are only emitted "
                "for tcol / stability metrics"
            )
        return self


class ConfigDict(BaseModel):
    """Top-level new-shape config — the canonical JSON shape."""

    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    reference: DatasetConfig
    comparisons: list[ComparisonConfig] = Field(min_length=1)
    metrics: MetricsConfig = Field(default_factory=MetricsConfig)
    time_range: tuple[date, date] | None = None
    bbox: BBoxConfig | None = None
    output: Path
    #: Which ISMN re-bucketing levels `run_validation` pre-computes into
    #: the result zarr's `.q4r/ismn_aggregates.json` sidecar
    #: (SPEC-analysis-reader.md § ISMN re-bucketing config, rev per
    #: ADR-0031). Default `["station"]`. Has no effect on non-ISMN
    #: comparisons — for SMAP / NSMC / FY-3 the per-pixel aggregate is
    #: just that pixel's metric value.
    ismn_aggregate_by: list[Literal["station", "network", "pixel"]] = Field(
        default_factory=lambda: ["station"],
        min_length=1,
    )

    @model_validator(mode="after")
    def _check_time_range_order(self) -> ConfigDict:
        if self.time_range is not None and self.time_range[0] > self.time_range[1]:
            raise ValueError(
                f"time_range start ({self.time_range[0]}) must be ≤ end ({self.time_range[1]})"
            )
        return self

    @model_validator(mode="after")
    def _check_ismn_aggregate_by(self) -> ConfigDict:
        """Reject an empty or duplicated ``ismn_aggregate_by``.

        An empty list would silently write no aggregation tables at all,
        which is indistinguishable from "this run had no ISMN
        comparison" — so it is a config error rather than a no-op. A
        duplicate would make `.q4r/ismn_aggregates.json` ambiguous.
        """
        kinds = self.ismn_aggregate_by
        if not kinds:
            raise ValueError(
                "ismn_aggregate_by must list at least one of "
                "'station', 'network', 'pixel' (an empty list would write "
                "no ISMN aggregates)"
            )
        if len(set(kinds)) != len(kinds):
            raise ValueError(f"ismn_aggregate_by must not contain duplicate entries; got {kinds}")
        return self
