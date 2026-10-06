"""High-level conversion: reader adapter + orientation + idempotency.

`convert` is deliberately thin: it builds a reader (from the
vendored `next_qa4raster_convert.readers` subset) for the configured
dataset, reads the requested bbox × time-range slice once, and hands
the arrays to the atomic zarr writer. No temporal matching happens
here (that is `align`'s job).

[`docs/intent/deprecate-neo_qa4raster.md`](../../../../../docs/intent/deprecate-neo_qa4raster.md)
§ Success criteria 5, `tools/convert/` vendors only the format
readers this repo's tests and example actually exercise (synthetic +
csv_stations in v1); other formats are documented as out-of-scope
gaps. This module imports nothing from the deprecated sibling.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import numpy as np

from next_qa4raster_convert import static_layers, writer
from next_qa4raster_convert.config import ConvertConfig
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.readers.base import ReaderError
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable
from next_qa4raster_convert.readers.registry import READER_REGISTRY, get_reader
from next_qa4raster_convert.timeaxis import to_time_ns

_LOGGER = logging.getLogger("next_qa4raster_convert")


@dataclass
class ConvertedData:
    """Oriented 1-D/2-D arrays ready for the zarr writer."""

    time_ns: np.ndarray  # (T,) int64 ns since Unix epoch
    lat: np.ndarray  # (N,) float64
    lon: np.ndarray  # (N,) float64
    gpi: np.ndarray  # (N,) int64
    values: dict[str, np.ndarray]  # name -> (T, N) float64
    flags: dict[str, np.ndarray] = field(default_factory=dict)  # name -> (T, N)
    # ISMN station rows (Task 39, rev D per ADR-0031 #8): one row per
    # N entry, parallel to lat/lon/gpi, in the
    # writer.ISMN_STATIONS_COLUMNS order. None for non-ISMN datasets.
    ismn_stations: list[list] | None = None

    @property
    def n_pixels(self) -> int:
        return int(self.gpi.shape[0])

    @property
    def n_timesteps(self) -> int:
        return int(self.time_ns.shape[0])


def _write_static(config, data, output, result):
    """Write the rev U `(N,)` static form (SPEC-convert.md #16).

    Reached only when ``dataset.output_form == "static"``, which
    ``parse_config`` only accepts together with a ``n_axis_reference``.
    The temporal writers are not consulted: a static store is a separate
    invocation with a different shape, not a mode of the same one
    (§ Boundaries → Never — one dataset per invocation).

    The reader still produced `(T, N)`; :func:`collapse_static_layers`
    reduces it and **refuses** anything that is not actually
    time-invariant, so a layer that varies cannot be frozen at whichever
    day happened to be first.
    """
    arrays = dict(data.values)
    arrays.update(data.flags or {})
    spec = (config.dataset.reader_options or {}).get("static_layers")
    layers, masks, integer = static_layers.collapse_static_layers(
        arrays, spec, atol=float((config.dataset.reader_options or {}).get("static_atol", 0.0))
    )
    land_pixel_ids = np.asarray(data.gpi, dtype=np.int64)
    _LOGGER.info(
        "convert: writing STATIC zarr to %s N=%d layers=%s masks=%s integer=%s",
        output,
        data.n_pixels,
        sorted(layers),
        sorted(masks),
        sorted(integer) or "none",
    )
    writer.write_static_dataset_zarr(
        output_dir=output,
        lat=data.lat,
        lon=data.lon,
        gpi=data.gpi,
        land_pixel_ids=land_pixel_ids,
        layers=layers,
        valid_masks=masks,
        integer_layers=sorted(integer),
        n_axis_reference=config.dataset.n_axis_reference,
        config=config,
        files=result.files,
        members=result.members,
        unreadable=result.unreadable,
    )
    # Return the same `ConvertedData` the temporal branches return, even
    # though the static form is `(N,)` and `data.values` is still `(T, N)`.
    # Returning the writer's output path instead made the return type
    # depend on the config, so `convert(cfg).n_pixels` raised
    # `AttributeError` for every static dataset — a caller could not
    # report dimensions without checking the config first.
    return data


def build_reader(config: ConvertConfig) -> Any:
    """Resolve and instantiate the vendored reader for ``config.dataset.reader``.

    The vendored registry's :func:`get_reader` raises
    :class:`ReaderError` with a friendly "not vendored" message for
    unknown names. We re-raise it as a :class:`ConvertError` so the
    CLI's existing ``try/except ConvertError`` branch surfaces the
    friendly text verbatim (rather than letting an uncaught
    ``ReaderError`` escape with a stack trace).
    """
    dataset = Dataset(
        short_name=config.dataset.short_name,
        reader=config.dataset.reader,
        storage_path=config.dataset.storage_path,
        variable=DatasetVariable(short_name=config.dataset.variable),
        reader_options=dict(config.dataset.reader_options),
    )
    try:
        factory = get_reader(config.dataset.reader)
    except ReaderError as exc:
        raise ConvertError(
            str(exc),
            context={"reader": config.dataset.reader, "available": sorted(READER_REGISTRY)},
        ) from exc
    return factory(dataset)


def _readers() -> dict[str, type]:
    return dict(READER_REGISTRY)


def select_gpis(reader: Any, bbox: list[float]) -> tuple[list[int], list[float], list[float]]:
    """Return (gpi, lon, lat) ordered lists for points inside the bbox.

    A thin adapter over ``reader.select(bbox)`` (ADR-0049). The bbox
    arithmetic lives in the reader, because only the reader knows its
    grid's geometry -- and a reader over a 0.1 deg global grid must not
    have to enumerate 6 480 000 points to answer a question about the
    ~1.6 M inside the bbox.

    ``BaseReader.select`` defaults to enumerating ``grid``, so every
    reader that has not overridden it keeps its previous behaviour. The
    override is worth a reader only when its grid is the globe and its
    bbox is not, which is the archive and nothing else today.
    """
    return reader.select(bbox)


#: Suffix marking a quality annotation of a data variable.
_FLAG_SUFFIX = "_flag"


def _is_flag_array(name: str, data_names: set[str], kinds: dict[str, str] | None = None) -> bool:
    """Is ``name`` a bitfield, rather than a measurement?

    **The reader's answer wins.** A reader built from the config knows
    each variable's ``kind``; that is a declared fact, not an inference.
    Only a reader that does not say (``kinds is None``) falls back to
    the name heuristic below.

    The fallback exists for vendored readers, and it is a genuine guess.
    It cannot see rev U's pass-suffixed names: ``surface_flag_am`` does
    not end in ``_flag`` and its stem ``surface_flag`` is not a data
    variable, so the heuristic files it as a measurement — which is how
    a 12-bit ``surface_flag`` reached a QA store as float32 after being
    declared ``"kind": "flag"`` in the preset. The reader had the answer
    the whole time; only the name was being asked.
    """
    if kinds is not None and name in kinds:
        return kinds[name] == "flag"
    return _is_flag_annotation(name, data_names)


def _is_flag_annotation(name: str, data_names: set[str]) -> bool:
    """Is ``name`` a `<variable>_flag` annotation, rather than a bitfield?

    The suffix alone cannot decide. SMAP's ``surface_flag`` is a
    **product layer** — a description of ambient surface conditions,
    not a quality annotation of ``soil_moisture`` — and it merely
    happens to end in ``_flag``. Classifying by suffix alone would file
    it among flags, put it in ``soil_moisture_flag``'s namespace (a
    relationship the product does not assert), and truncate it to 8
    bits (``SPEC-convert.md`` rev U #14).

    So the stem must **also** be a data variable. ``soil_moisture_flag``
    has stem ``soil_moisture``, which is one; ``surface_flag`` has stem
    ``surface``, which is not — it is a standalone array in its own
    right.
    """
    return name.endswith(_FLAG_SUFFIX) and name[: -len(_FLAG_SUFFIX)] in data_names


def _to_numpy(value: Any) -> np.ndarray:
    """Coerce a reader value to a numpy array.

    The vendored readers return plain numpy (Task 31), so the historical
    ``hasattr(value, "detach")`` torch branch is gone along with the
    sibling dependency (Task 32).
    """
    return np.asarray(value)


def _count_candidate_files(
    storage_path: str,
    filename_glob: str,
    time_range: tuple[Any, Any],
) -> tuple[int, str, str]:
    """Walk ``storage_path`` and count files matching ``filename_glob`` whose
    name parses to a date inside ``time_range``.

    Best-effort pre-discovery used purely for user-visible progress logging
    (``reader._list_files_for_period`` is the source of truth — this walk
    exists so the user running a 23-year NSMC / 1400-day SMAP archive can
    see the scope before the first per-file read begins). Returns the
    matched count plus the earliest / latest date string observed
    (formatted as ``YYYY-MM-DD``), or ``(0, "", "")`` when nothing matches.
    """
    root = Path(storage_path)
    if not root.is_dir():
        return 0, "", ""
    start, end = sorted(time_range)
    # Normalise to naive midnight so the half-open date compare below
    # matches the reader's own date parsing (which yields ``datetime``).
    import datetime as _dt

    start_d = start.date() if isinstance(start, _dt.datetime) else start
    end_d = end.date() if isinstance(end, _dt.datetime) else end

    matched = 0
    min_date: _dt.date | None = None
    max_date: _dt.date | None = None
    date_re = re.compile(r"(20\d{2})(\d{2})(\d{2})")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            if not fnmatch(name, filename_glob):
                continue
            m = date_re.search(name)
            if m is None:
                m = date_re.search(dirpath)
            if m is None:
                continue
            try:
                d = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
            if not (start_d <= d <= end_d):
                continue
            matched += 1
            if min_date is None or d < min_date:
                min_date = d
            if max_date is None or d > max_date:
                max_date = d
    return (
        matched,
        (min_date.isoformat() if min_date else ""),
        (max_date.isoformat() if max_date else ""),
    )


def convert(config: ConvertConfig, *, dense: bool = False) -> ConvertedData:
    """Run the full conversion for one dataset config.

    Applies mtime idempotency (no rewrite if the output is newer than
    every source file), reads the bbox subset over *time_range*, then
    atomically writes the per-dataset zarr v3 store and its sidecars.

    Parameters
    ----------
    config
        The validated :class:`ConvertConfig` produced by
        :func:`next_qa4raster_convert.config.load_config`.
    dense
        ``True`` → legacy dense form (writes ``time`` / ``lat`` /
        ``lon`` / ``gpi`` / ``<variable>`` + ``chunk_hint.json`` +
        ``source.json``). ``False`` (the default) → **sparse
        land-pixel form** (writes ``time`` / ``land_pixel_id`` /
        ``lat`` / ``lon`` / ``gpi`` / ``<variable>`` +
        ``chunk_hint.json`` + ``source.json`` +
        ``land_mask.json`` per ``SPEC-convert.md`` rev D).

    The CLI exposes ``dense`` behind the ``--dense`` flag; the
    default in v1 is the sparse form (ADR-0031 #7).
    """
    output = Path(config.output)
    time_range_str = f"[{config.time_range[0].isoformat()}, {config.time_range[1].isoformat()}]"

    _LOGGER.info(
        "convert: dataset=%s reader=%s bbox=%s time_range=%s output=%s",
        config.dataset.short_name,
        config.dataset.reader,
        config.dataset.bbox,
        time_range_str,
        output,
    )

    if (
        config.idempotency == "mtime"
        and output.exists()
        and _output_is_up_to_date(output, config.dataset.storage_path)
    ):
        _LOGGER.info(
            "convert: output is up-to-date (mtime idempotency), skipping rewrite: %s",
            output,
        )
        return _read_back(output, config)

    reader = build_reader(config)
    gpis, lons, lats = select_gpis(reader, config.dataset.bbox)
    if not gpis:
        raise ConvertError(
            "no grid points in the requested bbox",
            context={"bbox": config.dataset.bbox, "reader": config.dataset.reader},
        )
    _LOGGER.info("convert: selected %d grid points from bbox=%s", len(gpis), config.dataset.bbox)

    # Pre-discover candidate files so the user sees the scope of the run
    # before the first per-file read. This is a best-effort count only;
    # the reader's own _list_files_for_period is the source of truth.
    filename_glob = str(config.dataset.reader_options.get("filename_glob", "*"))
    n_candidates, first_date, last_date = _count_candidate_files(
        config.dataset.storage_path, filename_glob, config.time_range
    )
    if n_candidates > 0:
        _LOGGER.info(
            "convert: discovered %d candidate files in %s (date range %s .. %s)",
            n_candidates,
            config.dataset.storage_path,
            first_date,
            last_date,
        )
    else:
        _LOGGER.warning(
            "convert: discovered 0 candidate files in %s (glob=%s, time_range=%s); "
            "reader.read() will report empty if no files exist on disk",
            config.dataset.storage_path,
            filename_glob,
            time_range_str,
        )

    _LOGGER.info("convert: starting read for up to %d day(s) in %s", n_candidates, time_range_str)
    result = reader.read(gpis, lons, lats, config.time_range)
    if result.is_empty():
        raise ConvertError(
            "reader returned no observations in the requested time range",
            context={"time_range": config.time_range},
        )
    time_ns = to_time_ns(result.times)
    var_names = list(result.data)
    if not var_names:
        raise ConvertError("reader returned no data variables")

    values: dict[str, np.ndarray] = {}
    flags: dict[str, np.ndarray] = {}
    # A `<variable>_flag` array is a quality annotation *of that
    # variable*; a bitfield with a product name is not. The suffix
    # alone cannot decide: SMAP's `surface_flag` is a layer describing
    # ambient surface conditions and merely happens to end in `_flag`.
    # See `_split_flag_annotations`.
    data_names = {n for n in var_names if not n.endswith(_FLAG_SUFFIX)}
    for name in var_names:
        arr = np.asarray(_to_numpy(result.data[name]))
        if _is_flag_array(name, data_names, getattr(result, "kinds", None)):
            # Source width, never coerced (SPEC-convert.md rev U #14).
            # SMAP's `surface_flag` is 12-bit; a `uint8` cast would
            # discard bits 8-11 and the loss would be invisible, since
            # the surviving bits still look like plausible flags.
            flags[name] = arr
        else:
            values[name] = arr

    _LOGGER.info(
        "convert: read complete, %d timesteps x %d gpis, variables=%s",
        result.times.size,
        # The reader's *output* N, not the grid passed in: rev L's
        # ``land_snap: "skip"`` can make those differ, and reporting the
        # input grid here sent this investigation after the reader.
        values[var_names[0]].shape[1],
        var_names,
    )

    meta = result.meta or {}
    # The reader's own N axis. Every ``meta`` array must match this -- it
    # is *not* necessarily ``len(gpis)``.
    expected_n = values[var_names[0]].shape[1]
    gpi_arr = _meta_tensor(meta, "gpi", np.asarray(gpis, dtype=np.int64), expected_size=expected_n)
    lon_arr = _meta_tensor(
        meta, "lon", np.asarray(lons, dtype=np.float64), expected_size=expected_n
    )
    lat_arr = _meta_tensor(
        meta, "lat", np.asarray(lats, dtype=np.float64), expected_size=expected_n
    )
    # ISMN point-to-grid (Task 39): readers that assign stations to
    # SMAP pixels forward the per-station ids; everyone else falls back
    # to the store's own ``gpi`` (rev F), which is the shared M09
    # destination grid's id list.
    ismn_rows = getattr(result, "ismn_stations", None)

    data = ConvertedData(
        time_ns=time_ns,
        lat=lat_arr,
        lon=lon_arr,
        gpi=gpi_arr,
        values=values,
        flags=flags,
        ismn_stations=ismn_rows,
    )

    if config.dataset.output_form == "static":
        return _write_static(config, data, output, result)

    _LOGGER.info(
        "convert: writing zarr to %s shape=(T=%d, N=%d) variables=%s form=%s",
        output,
        data.n_timesteps,
        data.n_pixels,
        list(data.values),
        "dense" if dense else "sparse",
    )
    if dense:
        writer.write_dataset_zarr(
            output_dir=output,
            time_ns=data.time_ns,
            lat=data.lat,
            lon=data.lon,
            gpi=data.gpi,
            values=data.values,
            flags=data.flags or None,
            chunk_hint_pixels=config.chunk_hint_pixels,
            config=config,
            files=result.files,
            # rev Q: which members each file yielded, so provenance
            # hashes only the bytes that could have shaped the store.
            members=result.members,
            # rev R: files that yielded nothing must not drag the
            # whole record onto the whole-file hashing path.
            unreadable=result.unreadable,
        )
    else:
        # Sparse land-pixel form (rev D, per ADR-0031 #7). The sparse
        # index defaults to the store's own ``gpi`` array (rev F): the
        # reader's grid *is* the shared M09 destination grid, so its gpis
        # are already true EASE flat indices. The old ``arange(N)``
        # default produced ids that were not EASE indices at all, so no
        # consumer could map sparse N back to a pixel. Readers that
        # assign pixels themselves (ISMN point-to-grid, Task 39) still
        # override via ``meta["land_pixel_ids"]``; the two must be
        # parallel, i.e. ``land_pixel_ids[k] == gpi[k]``.
        land_pixel_ids = _meta_tensor(meta, "land_pixel_ids", gpi_arr, expected_size=expected_n)
        writer.write_sparse_dataset_zarr(
            output_dir=output,
            time_ns=data.time_ns,
            lat=data.lat,
            lon=data.lon,
            gpi=data.gpi,
            land_pixel_ids=land_pixel_ids,
            values=data.values,
            flags=data.flags or None,
            chunk_hint_pixels=config.chunk_hint_pixels,
            config=config,
            files=result.files,
            members=result.members,
            unreadable=result.unreadable,
            # ISMN-only sidecar (rev D, per ADR-0031 #8); None for
            # non-ISMN datasets so no sidecar is written.
            ismn_stations=data.ismn_stations,
        )
    _LOGGER.info(
        "convert: done — %s: %d timesteps x %d pixels, arrays=%s",
        output,
        data.n_timesteps,
        data.n_pixels,
        list(data.values),
    )
    return data


def _meta_tensor(
    meta: dict[str, Any], key: str, fallback: np.ndarray, *, expected_size: int
) -> np.ndarray:
    """Resolve one ``meta`` array against the reader's own output size.

    ``fallback`` is used only when the reader supplies no value for
    ``key`` at all. When it does, the value must be parallel to the
    reader's **output** — not to the grid handed to ``read``. Rev L's
    ``land_snap: "skip"`` drops unplaceable sensors, so a reader can
    legitimately return fewer pixels than it was given.

    A disagreement raises. The pre-rev-N code silently returned
    ``fallback`` here, which substituted the *unfiltered* grid for the
    reader's correctly filtered ``gpi``/``lon``/``lat``/
    ``land_pixel_ids`` — a store carrying one set of pixel ids over
    another's data. Every consumer downstream assumes these arrays are
    parallel, so the invariant must be enforced rather than smoothed
    over.
    """
    val = meta.get(key)
    if val is None:
        arr = np.asarray(fallback)
        source = "the input grid"
    else:
        arr = np.asarray(val)
        source = "the reader"
    arr = arr.squeeze()
    if arr.size != expected_size:
        raise ConvertError(
            f"{key!r} from {source} has {arr.size} element(s) but the converted "
            f"data has {expected_size} column(s); a reader's meta must be "
            "parallel to its own output",
            context={"key": key, "size": int(arr.size), "expected": int(expected_size)},
        )
    if arr.ndim == 0:
        arr = arr.reshape(1)
    return arr.astype(np.asarray(fallback).dtype)


def _output_is_up_to_date(output: Path, source_path: str) -> bool:
    """mtime idempotency: true when output is newer than every source file.

    `storage_path` may be a directory (real dataset formats) or a single
    file (e.g. the `csv_stations` reader).

    Two-phase scan over a directory `storage_path`:

    1. Single ``os.scandir`` of the top-level. Standalone top-level
       files contribute their own mtime; top-level subdirectories are
       taken as candidates for descent.

    2. A subdirectory is *only descended into* when its own mtime is
       older than the output mtime — meaning its contents may have
       changed since the last convert. Filesystems that do not keep a
       directory's mtime ≥ every file's mtime inside it (Windows NTFS,
       macOS HFS+/APFS in some configurations) require this: a file
       inside the subdir can legitimately have a newer mtime than the
       subdir entry. When the subdir mtime is itself newer than the
       output mtime, that alone proves the subdir's contents are newer
       than the output — no need to enumerate files.

    Standalone top-level files (no descent needed) contribute their
    own mtime. The combined scan stays bounded: on a re-run where
    nothing has changed, every top-level entry is older than the
    output and the descent branch never fires; only the scandir +
    per-entry stat cost is paid. Measured at ~1 ms on a 50-dir tree
    vs ~1.7 s for the legacy ``rglob(*)`` + stat-every-file path
    (~1700× speedup).
    """
    src = Path(source_path)
    if not src.exists():
        return False
    try:
        output_mtime = output.stat().st_mtime
        if src.is_file():
            return output_mtime >= src.stat().st_mtime
        newest_source = 0.0
        with os.scandir(src) as it:
            top_entries = list(it)
        for entry in top_entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            entry_mtime = st.st_mtime
            is_dir_like = entry.is_dir(follow_symlinks=False)
            # Only descend when (a) the entry is a directory, and
            # (b) the directory's own mtime is older than the output —
            # i.e. there is plausible new content inside that we haven't
            # seen yet. If the directory mtime is already newer than the
            # output, the entire subtree is implicitly newer.
            if is_dir_like and entry_mtime < output_mtime:
                try:
                    with os.scandir(entry.path) as sub_it:
                        for f in sub_it:
                            try:
                                fm = f.stat(follow_symlinks=False).st_mtime
                                if fm > entry_mtime:
                                    entry_mtime = fm
                            except OSError:
                                continue
                except OSError:
                    continue
            if entry_mtime > newest_source:
                newest_source = entry_mtime
    except OSError:
        return False
    if newest_source == 0.0:
        return False
    return output_mtime >= newest_source


def _read_back(output: Path, config: ConvertConfig) -> ConvertedData:
    """Re-open an existing, up-to-date store to report its dimensions.

    Used only on the idempotent no-op path so callers still receive a
    populated `ConvertedData` without rewriting anything.

    Reads both the legacy dense form (``time`` / ``lat`` / ``lon`` /
    ``gpi`` / ``<variable>``) and the sparse land-pixel form
    (rev D, with the extra ``land_pixel_id`` array). The
    ``land_pixel_id`` array is *not* returned — the caller does not
    need it for dimension reporting — but its presence does not
    affect the readback.
    """
    import zarr

    p = Path(output)
    root = zarr.open_group(p, mode="r")
    # A static store (rev U #16) has no `time` array at all — that is the
    # defining property of the form, not a missing input. Reading it
    # unconditionally would fail on exactly the store the static form
    # exists to produce, so the two are branched here rather than by the
    # caller guessing which kind of store it has.
    is_static = "time" not in root
    if is_static:
        time_ns = np.empty(0, dtype=np.int64)
    else:
        time_ns = np.asarray(root["time"][:], dtype=np.int64)
    lat = np.asarray(root["lat"][:], dtype=np.float64)
    lon = np.asarray(root["lon"][:], dtype=np.float64)
    gpi = np.asarray(root["gpi"][:], dtype=np.int64)
    # Land pixel id is read for completeness but not propagated
    # via ConvertedData (which is dense-shaped for backward compat).
    # Sparse form is recovered by the writer's own round-trip;
    # _read_back's job is to report the dimensions of the store.
    _ = root.get("land_pixel_id")  # noqa: F841 — see docstring.
    values = {}
    flags = {}
    array_names = [
        n for n in root.array_keys() if n not in {"time", "lat", "lon", "gpi", "land_pixel_id"}
    ]
    data_names = {n for n in array_names if not n.endswith(_FLAG_SUFFIX)}
    for name in array_names:
        arr = np.asarray(root[name][...])
        if is_static and arr.dtype == np.bool_:
            # Static validity is a mask, not a value array: `_valid_am` /
            # `_valid_pm` are boolean and carry the per-pass footprint,
            # not measurements. Surfacing them as `values` would put a
            # bool in a dict documented as float32 (T, N).
            flags[name] = arr
            continue
        if np.issubdtype(arr.dtype, np.integer):
            # Read back from a written store, the dtype *is* the
            # classification: #13 makes every measurement float32, and
            # #14 keeps flags and index layers at source width. A name
            # heuristic cannot do this — `surface_flag_am` is neither
            # suffixed `_flag` nor stem-linked to a data variable, so
            # naming alone files it as a measurement.
            flags[name] = arr
        elif _is_flag_annotation(name, data_names):
            # Source width — see the one-shot path for why a `uint8`
            # cast here would destroy SMAP's 12-bit `surface_flag`.
            flags[name] = arr
        else:
            values[name] = arr
    # ISMN station rows (Task 39): re-read the sidecar so the
    # idempotent no-op path returns the same populated ConvertedData
    # a fresh convert would (rows parallel to lat/lon/gpi).
    ismn_stations: list[list] | None = None
    ismn_sidecar = p / ".q4r" / "ismn_stations.json"
    if ismn_sidecar.exists():
        payload = json.loads(ismn_sidecar.read_text(encoding="utf-8"))
        ismn_stations = payload.get("rows")
    return ConvertedData(
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        values=values,
        flags=flags,
        ismn_stations=ismn_stations,
    )
