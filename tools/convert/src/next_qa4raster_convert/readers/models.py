"""Dataclass models for the vendored reader subset.

Provenance: vendored from
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/core/models.py``
(sibling license: MIT). Only the symbols that `tools/convert`
actually exercises are carried over (``Dataset``, ``DatasetVariable``,
``GridInfo``); the run/combo/run-result surface from the sibling
is intentionally omitted because `convert` is a single-dataset
per-invocation tool (see SPEC-convert.md § Boundaries).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GridInfo:
    """Static description of the spatial grid covered by a dataset reader."""

    gpis: list[int] = field(default_factory=list)
    lons: list[float] = field(default_factory=list)
    lats: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Always materialize lists so downstream numpy conversion is cheap.
        self.gpis = list(self.gpis)
        self.lons = list(self.lons)
        self.lats = list(self.lats)

    def is_empty(self) -> bool:
        return len(self.gpis) == 0


@dataclass
class DatasetVariable:
    short_name: str
    pretty_name: str = ""
    unit: str = "n.a."
    min_value: float | None = None
    max_value: float | None = None
    help_text: str = ""

    def __post_init__(self) -> None:
        if not self.pretty_name:
            self.pretty_name = self.short_name


@dataclass
class Dataset:
    short_name: str
    reader: str
    storage_path: str
    version: str = ""
    variable: DatasetVariable = field(default_factory=lambda: DatasetVariable(""))
    filters: list = field(default_factory=list)  # FilterRule is sibling-only; keep loose

    is_spatial_reference: bool = False
    is_temporal_reference: bool = False
    is_scaling_reference: bool = False
    is_scattered_data: bool = False

    resolution_km: float | None = None
    pretty_name: str = ""
    detailed_description: str = ""
    source_reference: str = ""
    citation: str = ""

    # Free-form, reader-specific knobs (e.g. ISMN's parquet_cache_size).
    reader_options: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.pretty_name:
            self.pretty_name = self.short_name

    @property
    def resolution_in_m(self) -> float:
        # Default to 30 km (same fallback as local_qa4sm).
        if self.resolution_km is None:
            return 30e3
        return self.resolution_km * 1e3
