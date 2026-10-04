"""zarr v3 writer with atomic publish.

Per [`specs/SPEC-archive.md`](../../../../specs/SPEC-archive.md)
§ On-disk layout. Three responsibilities, and it holds itself to all
three:

1. **Write the source's own values.** No promotion, no rescaling, no
   sentinel substitution. `fill_value` is the *declared* value, passed
   to zarr as its native `fill_value` and nothing more.
2. **Publish atomically.** The slice is built at `<output>.tmp` and
   renamed into place. A failed, interrupted, or cancelled slice leaves
   no observable archive — because a half-written archive that looks
   complete is the worst possible outcome.
3. **Account for everything.** The manifest is written last and its
   totals are recomputed from the entries, not carried alongside them.

The writer is deliberately not clever. It takes a list of already-read
`Observation`s and puts them where the schema says; deciding *which*
files to read, and what they mean, belongs to the product layer
(`products/nsmc.py`, `products/fy3.py`).
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import zarr
from zarr.codecs import ZstdCodec

from next_qa4raster_archive.config import ArchiveConfig, GridConfig
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.manifest import (
    Manifest,
    ManifestEntry,
    entries_cover_every_input,
    sha256_file,
)
from next_qa4raster_archive.schema import (
    ARCHIVE_FORMAT_VERSION,
    ARCHIVE_FORMAT_VERSION_KEY,
    ATTR_GRID,
    ATTR_PASS,
    ATTR_PRODUCT,
    ATTR_SOURCE_PATH,
    ATTR_YEAR,
    MANIFEST_NAME,
    OBS_ARRAY,
    SIDECAR_DIR,
    TIME_ARRAY,
)

#: zstd level for archive chunks. Not a tunable knob in v1: the
#: archive is written once and read for decades, so the trade favours
#: size over write speed.
ZSTD_LEVEL = 3


#: Chunk shape: one observation per chunk, full spatial extent.
#: Observations are independent daily rasters, so a chunk boundary on
#: the time axis means a reader touching one day never decompresses
#: another.
def chunk_shape(grid: GridConfig) -> tuple[int, int, int]:
    return (1, grid.nlat, grid.nlon)


@dataclass(frozen=True)
class Observation:
    """One source file, already read, ready to be written.

    `array` is the source's raster exactly as the decoder returned it:
    original dtype, original values, sentinel included.
    """

    #: Path as recorded in the manifest — the source file, not the .zarr.
    source_path: Path
    role: str
    obs: int
    array: np.ndarray
    #: sha256 of the source file as read.
    sha256: str | None = None
    nbytes: int | None = None


def _codec_pipeline() -> list:
    """The chunk codec pipeline: zstd, v3-native.

    `zarr.codecs.ZstdCodec`, **not** `zarr.codecs.Zstd`. The latter is
    the numcodecs-backed shim, and using it makes zarr warn
    "Numcodecs codecs are not in the Zarr version 3 specification and
    may not be supported by other zarr implementations". An archive
    meant to outlive this repository and be read by tools written later
    should be readable by those tools, so the spec-compliant codec is
    the only acceptable choice here.

    `checksum=True` costs almost nothing and turns a truncated or
    corrupted chunk into a loud error instead of silently wrong pixels.
    """
    return [ZstdCodec(level=ZSTD_LEVEL, checksum=True)]


def open_slice(path: Path, config: ArchiveConfig) -> zarr.Group:
    """Create the slice's root group with its provenance attributes.

    The attributes mirror the manifest's top-level keys so a slice is
    self-describing even if `.q4r/manifest.json` is separated from it
    or lost.
    """
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    group = zarr.open_group(path, mode="w", zarr_format=3)
    group.attrs[ARCHIVE_FORMAT_VERSION_KEY] = ARCHIVE_FORMAT_VERSION
    group.attrs[ATTR_PRODUCT] = config.product
    group.attrs[ATTR_YEAR] = config.year
    group.attrs[ATTR_SOURCE_PATH] = str(config.source_path)
    group.attrs[ATTR_GRID] = config.grid.as_attrs()
    if config.pass_letter:
        group.attrs[ATTR_PASS] = config.pass_letter
    return group


def _create_array(
    group: zarr.Group,
    name: str,
    *,
    n_obs: int,
    grid: GridConfig,
    dtype: Any,
    fill_value: Any,
) -> zarr.Array:
    return group.create_array(
        name=name,
        shape=(n_obs, grid.nlat, grid.nlon),
        dtype=dtype,
        fill_value=fill_value,
        chunks=chunk_shape(grid),
        compressors=_codec_pipeline(),
        overwrite=True,
    )


def write_time_axis(group: zarr.Group, times_ns: Sequence[int]) -> zarr.Array:
    """Write the observation time axis.

    `times_ns` is nanoseconds since the Unix epoch, one per
    observation, **in source order** with gaps preserved as gaps. `U`
    is the number of observations present, never the calendar day
    count: a partial year is a partial slice.
    """
    if len(times_ns) == 0:
        raise ArchiveError("cannot write a slice with no observations")
    arr = group.create_array(
        name=TIME_ARRAY,
        shape=(len(times_ns),),
        dtype="int64",
        fill_value=-1,
        overwrite=True,
    )
    arr[...] = np.asarray(times_ns, dtype="int64")
    return arr


def write_obs_axis(group: zarr.Group, obs_keys: Sequence[str]) -> zarr.Array:
    """Write the per-observation provenance keys (source filenames)."""
    arr = group.create_array(
        name=OBS_ARRAY,
        shape=(len(obs_keys),),
        dtype=str,
        overwrite=True,
    )
    arr[...] = np.asarray(list(obs_keys), dtype=str)
    return arr


def _entries_from_observations(
    observations: Sequence[Observation],
) -> list[ManifestEntry]:
    entries: list[ManifestEntry] = []
    for obs in observations:
        digest = obs.sha256 or sha256_file(obs.source_path)
        nbytes = obs.nbytes if obs.nbytes is not None else obs.source_path.stat().st_size
        entries.append(
            ManifestEntry(
                path=str(obs.source_path),
                role=obs.role,
                obs=obs.obs,
                bytes=nbytes,
                sha256=digest,
                shape=tuple(int(v) for v in obs.array.shape),
                dtype=str(obs.array.dtype),
            )
        )
    entries_cover_every_input(entries)
    return entries


def _check_geometry(array: np.ndarray, grid: GridConfig, *, name: str, obs: int) -> None:
    if array.shape != (grid.nlat, grid.nlon):
        raise ArchiveError(
            f"observation {obs} of {name} is {array.shape}, but the declared "
            f"grid is ({grid.nlat}, {grid.nlon})",
            context={"source": "source file geometry disagrees with the config"},
        )


def _entry_from_observation(obs: Observation) -> ManifestEntry:
    return ManifestEntry(
        path=str(obs.source_path),
        role=obs.role,
        obs=obs.obs,
        bytes=obs.nbytes if obs.nbytes is not None else obs.source_path.stat().st_size,
        sha256=obs.sha256 or sha256_file(obs.source_path),
        shape=tuple(int(v) for v in obs.array.shape),
        dtype=str(obs.array.dtype),
    )


def write_slice(
    output: Path,
    config: ArchiveConfig,
    supply: Callable[[int], Mapping[str, Observation]],
    times_ns: Sequence[int],
    *,
    overwrite: bool = False,
) -> Manifest:
    """Build one product-year slice and publish it atomically.

    `supply(i)` returns the readings for observation `i` as a mapping of
    **manifest role → Observation**, so a slice with several variables
    gets one reading per variable, each with its own source file.

    It is a callable rather than a sequence because a full year is
    ~8.8 GB of float32: a sequence holds every day in memory at once,
    while a callable lets each raster be read, written, and released in
    turn, keeping peak memory near one day's worth. It is a mapping
    rather than a single observation because one observation is not
    enough — with a single-element supply every variable would receive
    the same raster, which is the kind of mistake that produces a
    plausible-looking archive of the wrong data.

    Returns the manifest that was written. On any failure the temporary
    directory is removed and `output` is left exactly as it was — the
    archive is either complete and correct, or absent.
    """
    output = Path(output)
    if len(times_ns) == 0:
        raise ArchiveError("refusing to write an empty slice")
    n_obs = len(times_ns)

    if output.exists() and not overwrite:
        raise ArchiveError(
            "output already exists; pass overwrite to replace it",
            context={"path": str(output)},
        )

    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)

    try:
        group = open_slice(tmp, config)
        write_time_axis(group, times_ns)

        arrays = [
            (
                variable,
                _create_array(
                    group,
                    variable.name,
                    n_obs=n_obs,
                    grid=config.grid,
                    dtype=variable.dtype,
                    fill_value=variable.fill_value,
                ),
            )
            for variable in config.variables
        ]
        obs_array = group.create_array(
            name=OBS_ARRAY,
            shape=(n_obs,),
            dtype=str,
            overwrite=True,
        )
        wanted = {variable.manifest_role for variable in config.variables}

        entries: list[ManifestEntry] = []
        for i in range(n_obs):
            readings = supply(i)
            missing = wanted - set(readings)
            if missing:
                raise ArchiveError(
                    f"observation {i} supplied no reading for {sorted(missing)}",
                    context={"observation": i, "expected_roles": sorted(wanted)},
                )
            extra = set(readings) - wanted
            if extra:
                raise ArchiveError(
                    f"observation {i} supplied unknown role(s) {sorted(extra)}",
                    context={"observation": i, "known_roles": sorted(wanted)},
                )

            for variable, array in arrays:
                reading = readings[variable.manifest_role]
                _check_geometry(reading.array, config.grid, name=variable.name, obs=i)
                if str(reading.array.dtype) != variable.dtype:
                    raise ArchiveError(
                        "source dtype disagrees with the config",
                        context={
                            "variable": variable.name,
                            "file": reading.source_path.name,
                            "source": str(reading.array.dtype),
                            "config": variable.dtype,
                        },
                    )
                # Straight assignment. No astype, no where, no
                # rescale — see SPEC-archive.md § Code Style.
                array[i, :, :] = reading.array

            # The obs axis records the primary variable's source file:
            # the one a consumer would open to see what this day is.
            primary = config.variables[0]
            obs_array[i] = str(readings[primary.manifest_role].source_path)
            for variable in config.variables:
                entries.append(_entry_from_observation(readings[variable.manifest_role]))
            del readings
        if not entries:
            raise ArchiveError("no manifest entries were produced; refusing to publish")

        manifest = Manifest(
            product=config.product,
            year=config.year,
            source_path=str(config.source_path),
            entries=tuple(entries),
            pass_letter=config.pass_letter,
        ).with_created_utc()
        manifest.check_totals(manifest.totals)

        sidecar = tmp / SIDECAR_DIR
        sidecar.mkdir(parents=True, exist_ok=True)
        manifest.write(sidecar / MANIFEST_NAME)

        _publish(tmp, output)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return manifest


def _publish(tmp: Path, output: Path) -> None:
    """Rename `tmp` onto `output`, replacing an existing slice if asked.

    A directory rename cannot replace a non-empty directory on Windows,
    so an existing slice is moved aside first and only deleted once the
    new one is in place. If the swap fails the old slice is restored.
    """
    if not output.exists():
        tmp.rename(output)
        return

    retired = output.with_name(output.name + ".retired")
    if retired.exists():
        shutil.rmtree(retired)
    output.rename(retired)
    try:
        tmp.rename(output)
    except BaseException:
        retired.rename(output)  # put the old slice back
        raise
    shutil.rmtree(retired, ignore_errors=True)
