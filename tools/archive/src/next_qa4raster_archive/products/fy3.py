"""The FY-3 product — MWRI soil-moisture, one global 0.1° raster per day.

Source: `F:/DATA/验证数据/卫星数据/<PLATFORM>/<year>/FY3<PLATFORM>_MWRI_<PASS>_<YYYYMMDD>.TIFF`,
GeoTIFF, float32, 3600 x 1800 at 0.1° — the **same** array shape as
NSMC.

That sameness is the whole design here. Task 109 measured these files
and the "native swath strips" framing in the repo was wrong: they are
a regular global grid stored as 1 800 one-row strips, each exactly
14 400 bytes. The strip structure is a *storage detail*. The reader
consumes it and the archive discards it, which is why this module
carries no array-shape logic of its own — only the GeoTIFF source
path, the filename-parsed pass letter, and the georeferencing check.

Two things are checked that NSMC does not need:

- **The pass letter in each filename must match the configured pass.**
  `FY3C_MWRI_D_*` under a config declaring `"pass": "D"` is a mixed
  folder, and quietly averaging ascending and descending passes into
  one time series would be a scientific error that no test downstream
  would catch.
- **The georeferencing in the TIFF must match the configured grid.**
  The grid is not hard-coded, but neither is it trusted: a file whose
  `ModelPixelScale` says 0.025° would otherwise be written into a
  slice labelled 0.1° and read back as a differently-spaced product
  forever.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np

from next_qa4raster_archive.config import ArchiveConfig, VariableConfig
from next_qa4raster_archive.decoders.tiff_strip import read_geotiff
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.products import DatedSource, discover_dated_sources

#: `FY3C_MWRI_D_20170101` → platform FY3C, pass D, date 2017-01-01.
_NAME_RE = re.compile(r"^(?P<platform>FY3[BCD])_MWRI_(?P<pass>[A-Z])_(?P<date>\d{8})$")

#: Relative tolerance for comparing declared pixel scales. The values
#: are written as decimal fractions in the file, so exact equality is
#: the wrong test and a loose one would hide a 0.1 vs 0.11 difference.
_SCALE_TOLERANCE = 1e-6

PRODUCTS = ("fy3b", "fy3c", "fy3d")
FORMAT = "geotiff"


def _platform_for(product: str) -> str:
    """`fy3c` -> `FY3C`."""
    return product.upper()


def _parse_name(path: Path) -> tuple[str, str]:
    """Return `(platform, pass)` parsed out of an FY-3 filename."""
    match = _NAME_RE.match(path.stem)
    if match is None:
        raise ArchiveError(
            "cannot parse the platform and pass out of this FY-3 filename",
            context={
                "file": path.name,
                "expected": "FY3<BCD>_MWRI_<PASS>_<YYYYMMDD>.TIFF",
            },
        )
    return match.group("platform"), match.group("pass")


def discover(config: ArchiveConfig) -> list[DatedSource]:
    """Find the primary variable's source files, in date order."""
    return discover_for(config, config.variables[0])


def discover_for(config: ArchiveConfig, variable: VariableConfig) -> list[DatedSource]:
    """Find one variable's source files, in observation-date order.

    Per-variable so that a config with more than one variable resolves
    each one's own pattern, rather than pairing the first variable's
    files with the second variable's name. Every match must come from
    the configured platform **and** pass. The date is parsed from the
    filename, as for NSMC, and a file whose name does not conform is an
    error rather than something to skip.
    """
    if config.product not in PRODUCTS:
        raise ArchiveError("not an FY-3 product", context={"product": config.product})
    sources = discover_dated_sources(config.source_path, variable.source.pattern, year=config.year)

    expected_platform = _platform_for(config.product)
    for src in sources:
        platform, found_pass = _parse_name(src.path)
        if platform != expected_platform:
            raise ArchiveError(
                f"{src.path.name} is a {platform} file, but the config declares "
                f"product {config.product} ({expected_platform})",
                context={"file": src.path.name, "found": platform},
            )
        if found_pass != config.pass_letter:
            raise ArchiveError(
                f"{src.path.name} is pass {found_pass}, but the config declares "
                f'pass "{config.pass_letter}"',
                context={
                    "file": src.path.name,
                    "found": found_pass,
                    "configured": config.pass_letter,
                },
            )
    return sources


def check_geometry(geometry: Any, config: ArchiveConfig, path: Path) -> None:
    """Verify the TIFF's own georeferencing against the configured grid.

    The grid comes from the config so the archive has one authority for
    it, but a file that disagrees is an error. A scale or tiepoint
    mismatch would be invisible afterwards: the values would look
    right, and every downstream user would be reading a mislabelled
    grid.
    """
    grid = config.grid
    if geometry.width != grid.nlon or geometry.height != grid.nlat:
        raise ArchiveError(
            f"{path.name} is {geometry.width}x{geometry.height}, but the config "
            f"declares {grid.nlon}x{grid.nlat}",
            context={"file": path.name},
        )

    scale = geometry.pixel_scale
    if scale is None or len(scale) < 2:
        raise ArchiveError(
            f"{path.name} has no ModelPixelScale tag; its grid cannot be verified",
            context={"file": path.name},
        )
    for axis, found, declared in (
        ("x", float(scale[0]), grid.dlon),
        ("y", float(scale[1]), abs(grid.dlat)),
    ):
        if abs(found - declared) > _SCALE_TOLERANCE * max(abs(declared), 1.0):
            raise ArchiveError(
                f"{path.name} has a ModelPixelScale of {found} on {axis}, but the "
                f"config declares {declared}",
                context={"file": path.name, "found": found, "configured": declared},
            )

    tie = geometry.tiepoint
    if tie is not None and len(tie) >= 6:
        # ModelTiepoint maps (i, j, k) -> (x, y, z). The raster origin
        # is the tiepoint's target; the first three are the model-space
        # coordinates it applies at.
        for axis, found, declared in (
            ("longitude", float(tie[3]), grid.lon0),
            ("latitude", float(tie[4]), grid.lat0),
        ):
            if abs(found - declared) > _SCALE_TOLERANCE * max(abs(declared), 1.0):
                raise ArchiveError(
                    f"{path.name} has a ModelTiepoint origin of {found} {axis}, "
                    f"but the config declares {declared}",
                    context={
                        "file": path.name,
                        "found": found,
                        "configured": declared,
                    },
                )


def read(path: Path, config: ArchiveConfig | None = None) -> np.ndarray:
    """Read one source raster, exactly as stored.

    1 800 one-row strips reassemble into the single 3600 x 1800 raster
    here; the caller never sees them. A truncated or unreadable file
    raises, which aborts the slice — the same rule as NSMC, because
    the failure is the same: an archive that skips a day lies about
    its own contents.
    """
    try:
        array, geometry = read_geotiff(path)
    except ArchiveError:
        raise
    except OSError as exc:
        raise ArchiveError(
            "source file could not be read", context={"path": str(path), "detail": str(exc)}
        ) from exc
    if config is not None:
        check_geometry(geometry, config, path)
    return array
