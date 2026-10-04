"""Config parsing and validation for the archiver.

The JSON config schema is owned by
[`specs/SPEC-archive.md`](../../../../specs/SPEC-archive.md)
§ Configuration. One product-year slice per config file.

Validated with plain `json` + frozen dataclasses and hand-written
checks, matching `tools/convert/src/next_qa4raster_convert/config.py`.
Deliberately **not** pydantic: ADR-0025's `extra="forbid"` is a
*behaviour*, and the archiver's dependency floor is zarr + numpy
(pinned by `tests/test_forbidden_imports.py`). `convert` sets the
precedent for the hand-rolled approach, so there is nothing new here.

**Unknown keys are rejected at every level.** A config that misspells
`fill_value` must not silently produce an archive whose sentinel was
never checked. That is the single most valuable check in this file.

**`fill_value` is required and has no default.** Guessing the sentinel
is the exact failure this module exists to prevent — and it is not
hypothetical: NSMC's headers declare no `data ignore value` at all,
while the pixels are NaN. Only the config knows.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.schema import (
    GRID_KIND_REGULAR_LATLON,
    PRODUCT_YEARS,
    PRODUCTS,
)

#: Fill values that mean "no data is a NaN" rather than a number.
_NAN_TOKENS = {"nan", "NaN", "NAN", "+nan", "-nan"}

_SUPPORTED_FORMATS = {"envi_bsq", "geotiff"}


def _forbid_unknown(blob: dict, allowed: set[str], *, where: str) -> None:
    unknown = sorted(set(blob) - allowed)
    if unknown:
        raise ArchiveError(
            f"{where} has unknown key(s): {', '.join(unknown)}",
            context={"allowed": ", ".join(sorted(allowed))},
        )


def _require(blob: dict, key: str, *, where: str) -> Any:
    if key not in blob:
        raise ArchiveError(f"{where}.{key} is required and has no default")
    if blob[key] is None:
        raise ArchiveError(f"{where}.{key} must not be null")
    return blob[key]


@dataclass(frozen=True)
class GridConfig:
    """The source's own grid, declared explicitly.

    Declared rather than inferred so the archive records the geometry
    it was built with, and so a mismatch against a source file is a
    detectable error rather than a silent difference.
    """

    kind: str
    nlat: int
    nlon: int
    lat0: float
    lon0: float
    dlat: float
    dlon: float
    crs: str

    def as_attrs(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "nlat": self.nlat,
            "nlon": self.nlon,
            "lat0": self.lat0,
            "lon0": self.lon0,
            "dlat": self.dlat,
            "dlon": self.dlon,
            "crs": self.crs,
        }


@dataclass(frozen=True)
class SourceConfig:
    """How to find the source files for one variable."""

    format: str
    pattern: str


@dataclass(frozen=True)
class VariableConfig:
    """One array to be written into the slice."""

    name: str
    dtype: str
    fill_value: float
    source: SourceConfig
    scaled: bool = False
    #: Manifest `role` for this variable's entries.
    role: str | None = None

    @property
    def manifest_role(self) -> str:
        return self.role or f"variable:{self.name}"


@dataclass(frozen=True)
class ArchiveConfig:
    """A validated product-year slice definition."""

    product: str
    year: int
    source_path: Path
    grid: GridConfig
    variables: tuple[VariableConfig, ...]
    #: FY-3 only, e.g. "A" or "D". Metadata, never an array axis.
    pass_letter: str | None = None

    #: Kept so provenance can echo exactly what was read from disk.
    raw: dict[str, Any] = field(default_factory=dict)


def parse_config(blob: dict[str, Any], *, source_path: Path | None = None) -> ArchiveConfig:
    """Validate an already-parsed config dict into an `ArchiveConfig`."""
    src_note = {"config": str(source_path)} if source_path else {}
    if not isinstance(blob, dict):
        raise ArchiveError("config must be a JSON object", context=src_note)

    _forbid_unknown(
        blob,
        {"product", "year", "source_path", "grid", "variables", "pass"},
        where="config",
    )

    product = str(_require(blob, "product", where="config"))
    if product not in PRODUCTS:
        raise ArchiveError(
            f"unknown product {product!r}", context={"supported": ", ".join(PRODUCTS)}
        )

    year = _require(blob, "year", where="config")
    if not isinstance(year, int) or isinstance(year, bool):
        raise ArchiveError("config.year must be an integer", context={"got": year})
    first, last = PRODUCT_YEARS[product]
    if not first <= year <= last:
        raise ArchiveError(
            f"year {year} is outside {product}'s measured range",
            context={"range": f"{first}-{last}"},
        )

    raw_source_path = _require(blob, "source_path", where="config")
    grid_blob = _require(blob, "grid", where="config")
    if not isinstance(grid_blob, dict):
        raise ArchiveError("config.grid must be an object")
    _forbid_unknown(
        grid_blob,
        {"kind", "nlat", "nlon", "lat0", "lon0", "dlat", "dlon", "crs"},
        where="config.grid",
    )
    kind = str(_require(grid_blob, "kind", where="config.grid"))
    if kind != GRID_KIND_REGULAR_LATLON:
        raise ArchiveError(
            f"unsupported grid kind {kind!r}",
            context={"supported": GRID_KIND_REGULAR_LATLON},
        )
    try:
        grid = GridConfig(
            kind=kind,
            nlat=int(_require(grid_blob, "nlat", where="config.grid")),
            nlon=int(_require(grid_blob, "nlon", where="config.grid")),
            lat0=float(_require(grid_blob, "lat0", where="config.grid")),
            lon0=float(_require(grid_blob, "lon0", where="config.grid")),
            dlat=float(_require(grid_blob, "dlat", where="config.grid")),
            dlon=float(_require(grid_blob, "dlon", where="config.grid")),
            crs=str(_require(grid_blob, "crs", where="config.grid")),
        )
    except (TypeError, ValueError) as exc:
        raise ArchiveError(
            "config.grid has a non-numeric or non-integer field", context={"detail": str(exc)}
        ) from exc
    if grid.nlat <= 0 or grid.nlon <= 0:
        raise ArchiveError(
            "config.grid nlat/nlon must be positive",
            context={"nlat": grid.nlat, "nlon": grid.nlon},
        )
    if grid.dlat >= 0 or grid.dlon <= 0:
        raise ArchiveError(
            "config.grid must decrease in latitude and increase in longitude (dlat < 0 < dlon)",
            context={"dlat": grid.dlat, "dlon": grid.dlon},
        )

    variables_blob = _require(blob, "variables", where="config")
    if not isinstance(variables_blob, list) or not variables_blob:
        raise ArchiveError("config.variables must be a non-empty list")

    variables: list[VariableConfig] = []
    seen: set[str] = set()
    for i, var_blob in enumerate(variables_blob):
        variables.append(_parse_variable(var_blob, index=i, seen=seen))

    pass_letter = blob.get("pass")
    is_fy3 = product != "nsmc"
    if is_fy3 and not pass_letter:
        raise ArchiveError(
            f"config.pass is required for {product}",
            context={"expected": "the pass letter parsed from the source filenames"},
        )
    if not is_fy3 and pass_letter:
        raise ArchiveError(
            "config.pass is only meaningful for FY-3 products; NSMC has no pass",
            context={"product": product},
        )

    return ArchiveConfig(
        product=product,
        year=year,
        source_path=Path(str(raw_source_path)),
        grid=grid,
        variables=tuple(variables),
        pass_letter=str(pass_letter) if pass_letter else None,
        raw=blob,
    )


def _parse_variable(var_blob: Any, *, index: int, seen: set[str]) -> VariableConfig:
    where = f"config.variables[{index}]"
    if not isinstance(var_blob, dict):
        raise ArchiveError(f"{where} must be an object")
    _forbid_unknown(
        var_blob,
        {"name", "dtype", "fill_value", "source", "scaled", "role"},
        where=where,
    )

    name = str(_require(var_blob, "name", where=where))
    if name in seen:
        raise ArchiveError(f"{where}.name {name!r} is duplicated", context={"seen": sorted(seen)})
    seen.add(name)

    dtype = str(_require(var_blob, "dtype", where=where))
    try:
        import numpy as np  # local import keeps the module import graph flat

        np.dtype(dtype)
    except Exception as exc:  # noqa: BLE001 - numpy raises several types
        raise ArchiveError(
            f"{where}.dtype {dtype!r} is not a valid numpy dtype", context={"detail": str(exc)}
        ) from exc

    # Mandatory, and checked by KEY PRESENCE as well as value. A
    # misspelled "fillvalues" must not fall through to a default.
    fill_blob = _require(var_blob, "fill_value", where=where)
    if isinstance(fill_blob, str):
        if fill_blob not in _NAN_TOKENS:
            raise ArchiveError(
                f"{where}.fill_value string must be a NaN token",
                context={"got": fill_blob, "allowed": "NaN"},
            )
        fill_value = math.nan
    elif isinstance(fill_blob, bool) or not isinstance(fill_blob, (int, float)):
        raise ArchiveError(
            f'{where}.fill_value must be a number or the string "NaN"',
            context={"got": repr(fill_blob)},
        )
    else:
        fill_value = float(fill_blob)

    source_blob = _require(var_blob, "source", where=f"{where}")
    if not isinstance(source_blob, dict):
        raise ArchiveError(f"{where}.source must be an object")
    _forbid_unknown(source_blob, {"format", "pattern"}, where=f"{where}.source")
    fmt = str(_require(source_blob, "format", where=f"{where}.source"))
    if fmt not in _SUPPORTED_FORMATS:
        raise ArchiveError(
            f"unsupported source format {fmt!r}",
            context={"supported": ", ".join(sorted(_SUPPORTED_FORMATS))},
        )
    source = SourceConfig(
        format=fmt,
        pattern=str(_require(source_blob, "pattern", where=f"{where}.source")),
    )

    scaled = var_blob.get("scaled", False)
    if scaled is not False:
        raise ArchiveError(
            f"{where}.scaled must be false in v1; the archive stores raw, unscaled values only",
            context={"got": repr(scaled)},
        )

    return VariableConfig(
        name=name,
        dtype=dtype,
        fill_value=fill_value,
        source=source,
        scaled=False,
        role=str(var_blob["role"]) if var_blob.get("role") else None,
    )


def load_config(path: str | Path) -> ArchiveConfig:
    """Load and validate an archive JSON config file.

    Raises `ArchiveError` on malformed or semantically invalid
    configuration.
    """
    p = Path(path)
    try:
        blob: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ArchiveError("config file not found", context={"path": str(p)}) from None
    except json.JSONDecodeError as exc:
        raise ArchiveError(
            "config is not valid JSON", context={"path": str(p), "detail": exc.msg}
        ) from exc
    return parse_config(blob, source_path=p)
