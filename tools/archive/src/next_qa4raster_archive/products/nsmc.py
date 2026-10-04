"""The NSMC product — daily merged soil-moisture rasters.

Source: `F:/DATA/数据集/<year>/SmC_MERG_Day_<YYYYMMDD>_Global.img`, ENVI
Standard BSQ, float32, 3600 x 1800 at 0.1° (measured in Task 109, and
confirmed cell counts in Task 111: 5 059 089 of 6 480 000 pixels are
NaN, and the `.hdr` declares no `data ignore value`, which is why the
sentinel is mandatory in the config).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from next_qa4raster_archive.config import ArchiveConfig, VariableConfig
from next_qa4raster_archive.decoders.envi_bsq import read_envi_bsq
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.products import DatedSource, discover_dated_sources

PRODUCT = "nsmc"
DEFAULT_PATTERN = "SmC_MERG_Day_*_Global.img"
FORMAT = "envi_bsq"


def discover(config: ArchiveConfig) -> list[DatedSource]:
    """Find the primary variable's source files, in date order."""
    return discover_for(config, config.variables[0])


def discover_for(config: ArchiveConfig, variable: VariableConfig) -> list[DatedSource]:
    """Find one variable's source files, in observation-date order.

    Per-variable rather than per-slice, so that a config with more than
    one variable resolves each one's own pattern instead of silently
    pairing the first variable's files with the second variable's name.
    """
    return discover_dated_sources(config.source_path, variable.source.pattern, year=config.year)


def read(path: Path, config: ArchiveConfig | None = None) -> np.ndarray:
    """Read one source raster, exactly as stored.

    The decoder raises on a truncated or unreadable file. That is
    deliberate: a corrupt day must abort the slice rather than be
    skipped, because a skipped day would make `U` disagree with the
    manifest's `files` without anything looking wrong.

    `config` is accepted so every product's `read` has one signature;
    NSMC carries its grid in the `.hdr` and the writer's shape check
    covers it, so there is nothing further to verify here.
    """
    try:
        return read_envi_bsq(path)
    except ArchiveError:
        raise
    except OSError as exc:
        raise ArchiveError(
            "source file could not be read", context={"path": str(path), "detail": str(exc)}
        ) from exc
