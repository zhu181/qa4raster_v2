"""Time-axis merge for per-dataset convert stores.

`convert` materialises one whole `(T, N)` array per variable before it
writes, and its readers hold the full `(T, H, W)` source cube, so peak
RSS grows linearly in `T` (measured: NSMC `936 + 74.2·T` MB at
`N = 1 608 531`). A yearly NSMC (28.0 GB) or SMAP (48.9 GB) convert
therefore does not fit a 32 GB machine, and there was no way to extend a
store once written — `write_dataset_zarr` replaces its output.

`merge` removes that ceiling by concatenating two or more *slices* of one
dataset along the time axis, copying data chunk tile by chunk tile, so
the slice size becomes a free parameter chosen purely to bound memory.
See `SPEC-convert.md` § Resolved Decisions #11 and
`docs/decisions/0043-convert-time-axis-merge.md`.

This module is the library surface (Task 75). The `merge` CLI
subcommand, the sidecar carry-over and the atomic publish discipline
land in Task 76.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import zarr

from next_qa4raster_convert import chunk_hint, timeaxis, writer
from next_qa4raster_convert.errors import ConvertError

#: The only merge config envelope this version understands. A versioned
#: envelope makes a future shape change detectable rather than silently
#: misread (SPEC-convert.md rev I #11).
MERGE_CONFIG_VERSION = 1

#: Coordinate arrays every convert store carries.
COORD_ARRAYS = ("time", "lat", "lon", "gpi")

#: Present only in the sparse land-pixel form; its presence is what
#: distinguishes the two output forms (SPEC-convert.md rev D #7).
SPARSE_INDEX_ARRAY = "land_pixel_id"

#: The rest of the spatial identity. A differing `lat`/`lon`/`gpi` (or
#: sparse index) means the caller mixed datasets, so it is an error
#: rather than a reindex (SPEC-convert.md rev I #11).
SPATIAL_ARRAYS = ("lat", "lon", "gpi")


@dataclass
class MergeConfig:
    """Validated merge configuration.

    ``chunk_hint_pixels`` is ``None`` when the envelope omitted it: the
    value is then resolved from the inputs' common
    ``.q4r/chunk_hint.json`` during :func:`resolve_merge`, which is why
    it cannot be defaulted here (SPEC-convert.md rev I #11 — a
    disagreement between inputs is an error, not a guess).
    """

    version: int
    inputs: tuple[Path, ...]
    output: Path
    chunk_hint_pixels: int | None = None

    #: The raw envelope, kept so provenance can echo what was asked for.
    raw: dict[str, Any] = field(default_factory=dict)


def load_merge_config(path: str | Path) -> MergeConfig:
    """Load and validate a merge JSON config file.

    Raises :class:`ConvertError` on a missing file, malformed JSON, or a
    semantically invalid envelope.
    """
    p = Path(path)
    try:
        blob: Any = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConvertError("merge config file not found", context={"path": str(p)}) from None
    except json.JSONDecodeError as exc:
        raise ConvertError(
            "merge config is not valid JSON",
            context={"path": str(p), "detail": exc.msg},
        ) from exc
    return parse_merge_config(blob, source_path=p)


def parse_merge_config(blob: dict[str, Any], *, source_path: Path | None = None) -> MergeConfig:
    """Validate an already-parsed merge config dict into a :class:`MergeConfig`."""
    src_note = {"config": str(source_path)} if source_path else {}
    if not isinstance(blob, dict):
        raise ConvertError("merge config must be a JSON object", context=src_note)

    version = blob.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version != MERGE_CONFIG_VERSION:
        raise ConvertError(
            "merge config version must be 1",
            context={**src_note, "got": version, "expected": MERGE_CONFIG_VERSION},
        )

    raw_inputs = blob.get("inputs")
    if not isinstance(raw_inputs, (list, tuple)):
        raise ConvertError(
            "merge config 'inputs' must be a list of store paths",
            context={**src_note, "got": type(raw_inputs).__name__},
        )
    if len(raw_inputs) < 2:
        raise ConvertError(
            "merge requires at least two inputs (a merge of one is a copy)",
            context={**src_note, "n_inputs": len(raw_inputs)},
        )
    inputs: list[Path] = []
    for i, item in enumerate(raw_inputs):
        if not isinstance(item, str) or not item.strip():
            raise ConvertError(
                "merge config 'inputs' entries must be non-empty strings",
                context={**src_note, "index": i, "got": item},
            )
        inputs.append(Path(item))

    raw_output = blob.get("output")
    if not isinstance(raw_output, str) or not raw_output.strip():
        raise ConvertError("merge config 'output' is required (zarr group path)", context=src_note)
    output = Path(raw_output)

    chunk_hint_pixels = blob.get("chunk_hint_pixels")
    if chunk_hint_pixels is not None:
        if isinstance(chunk_hint_pixels, bool) or not isinstance(chunk_hint_pixels, int):
            raise ConvertError(
                "chunk_hint_pixels must be an integer",
                context={**src_note, "got": chunk_hint_pixels},
            )
        if chunk_hint_pixels <= 0:
            raise ConvertError(
                "chunk_hint_pixels must be > 0", context={**src_note, "got": chunk_hint_pixels}
            )

    _check_output_is_separate(output, inputs, src_note=src_note)

    return MergeConfig(
        version=version,
        inputs=tuple(inputs),
        output=output,
        chunk_hint_pixels=chunk_hint_pixels,
        raw=dict(blob),
    )


def _check_output_is_separate(
    output: Path, inputs: list[Path], *, src_note: dict[str, Any]
) -> None:
    """Refuse an output that *is* an input or lives inside one.

    Writing the merged store over a slice would destroy the input the
    merge is reading from; writing it inside one would nest a zarr group
    in a zarr group. Both are caller mistakes the envelope can catch
    before any store is opened (SPEC-convert.md rev I #11).
    """
    out_key = Path(os.path.normcase(str(output.resolve())))
    for inp in inputs:
        in_key = Path(os.path.normcase(str(inp.resolve())))
        if out_key == in_key:
            raise ConvertError(
                "merge output must differ from every input",
                context={**src_note, "output": str(output), "input": str(inp)},
            )
        if in_key in out_key.parents:
            raise ConvertError(
                "merge output must not be nested inside an input",
                context={**src_note, "output": str(output), "input": str(inp)},
            )


@dataclass
class MergeInput:
    """One resolved input store: its identity, axes and data arrays.

    ``chunk_hint_pixels`` is ``None`` when the store has no
    ``.q4r/chunk_hint.json`` — tolerated only when the envelope supplied
    an explicit value.
    """

    path: Path
    form: str  # "dense" | "sparse"
    short_name: str
    time_ns: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    gpi: np.ndarray
    land_pixel_ids: np.ndarray | None
    data_names: tuple[str, ...]
    dtypes: dict[str, str]
    chunk_hint_pixels: int | None

    @property
    def n_pixels(self) -> int:
        return int(self.lat.shape[0])

    @property
    def n_timesteps(self) -> int:
        return int(self.time_ns.shape[0])


@dataclass
class MergePlan:
    """A validated merge: the merged axis plus how to gather it.

    ``owner``/``local`` map each merged time row back to the input it
    came from and the row index within that input. They exist because
    input list order is not significant and the slices need not be
    time-contiguous: the merged axis is the *sorted* concatenation of
    timestamps (SPEC-convert.md rev I #11), so a caller may list slices
    in any order, or interleave them, and still get one store.
    """

    config: MergeConfig
    inputs: tuple[MergeInput, ...]  # canonical order: by first timestamp
    time_ns: np.ndarray  # (n_t,) merged, strictly increasing
    owner: np.ndarray  # (n_t,) intp — index into `inputs`
    local: np.ndarray  # (n_t,) intp — row index within that input
    n_pixels: int
    form: str
    data_names: tuple[str, ...]
    dtypes: dict[str, str]
    chunk_hint_pixels: int
    var_chunks: tuple[int, int]

    @property
    def n_timesteps(self) -> int:
        return int(self.time_ns.shape[0])

    @property
    def time_windows(self) -> tuple[tuple[int, int], ...]:
        """``(first_ns, last_ns)`` of each input, in canonical order."""
        return tuple((int(inp.time_ns[0]), int(inp.time_ns[-1])) for inp in self.inputs)


def resolve_merge(config: MergeConfig) -> MergePlan:
    """Resolve, validate and plan a merge without writing anything.

    Every precondition from ``SPEC-convert.md`` rev I #11 § Contract is
    enforced here, each as a :class:`ConvertError` rather than a silent
    repair. This is also what a future ``--dry-run`` reports from, so it
    must not touch the output path at all.
    """
    inputs = [_read_input(Path(p)) for p in config.inputs]
    _check_one_dataset(inputs)
    _check_one_form(inputs)
    _check_spatial_axes(inputs)
    _check_variables_and_dtypes(inputs)
    _check_time_axes(inputs)

    # Canonical order is by first timestamp, so the plan — and therefore
    # the written store and its provenance — cannot depend on the order
    # the caller happened to list the slices in.
    inputs.sort(key=lambda inp: (int(inp.time_ns[0]), inp.path.name))

    n_pixels = inputs[0].n_pixels
    chunk_hint_pixels = _resolve_chunk_hint(config, inputs)

    offsets = np.cumsum([0] + [inp.n_timesteps for inp in inputs[:-1]], dtype=np.int64)
    all_times = np.concatenate([inp.time_ns for inp in inputs])
    all_owner = np.concatenate(
        [np.full(inp.n_timesteps, i, dtype=np.int64) for i, inp in enumerate(inputs)]
    )
    order = np.argsort(all_times, kind="stable")
    time_ns = all_times[order]
    owner = all_owner[order]
    local = order - offsets[owner]

    var_chunks = (
        min(int(time_ns.shape[0]), writer.VARIABLE_TIME_CHUNK),
        min(n_pixels, chunk_hint_pixels),
    )
    return MergePlan(
        config=config,
        inputs=tuple(inputs),
        time_ns=time_ns,
        owner=owner,
        local=local,
        n_pixels=n_pixels,
        form=inputs[0].form,
        data_names=inputs[0].data_names,
        dtypes=inputs[0].dtypes,
        chunk_hint_pixels=chunk_hint_pixels,
        var_chunks=var_chunks,
    )


def _read_input(path: Path) -> MergeInput:
    """Open one input store and read its identity, axes and array names."""
    if not path.exists() or not path.is_dir():
        raise ConvertError("merge input store not found", context={"path": str(path)})
    try:
        group = zarr.open_group(path, mode="r")
    except Exception as exc:  # noqa: BLE001 — any open failure is the same caller error
        raise ConvertError(
            "merge input is not a readable zarr store",
            context={"path": str(path), "detail": str(exc)},
        ) from exc

    keys = set(group.array_keys())
    missing = [name for name in COORD_ARRAYS if name not in keys]
    if missing:
        raise ConvertError(
            "merge input is not a convert store (missing coordinate arrays)",
            context={"path": str(path), "missing": missing},
        )
    form = "sparse" if SPARSE_INDEX_ARRAY in keys else "dense"

    time_ns = np.asarray(group["time"][:], dtype=np.int64)
    lat = np.asarray(group["lat"][:], dtype=np.float64)
    lon = np.asarray(group["lon"][:], dtype=np.float64)
    gpi = np.asarray(group["gpi"][:], dtype=np.int64)
    land_pixel_ids = (
        np.asarray(group[SPARSE_INDEX_ARRAY][:], dtype=np.int64) if form == "sparse" else None
    )

    if time_ns.size == 0:
        raise ConvertError("merge input has an empty time axis", context={"path": str(path)})

    data_names = tuple(sorted(keys - set(COORD_ARRAYS) - {SPARSE_INDEX_ARRAY}))
    return MergeInput(
        path=path,
        form=form,
        short_name=_read_short_name(path),
        time_ns=time_ns,
        lat=lat,
        lon=lon,
        gpi=gpi,
        land_pixel_ids=land_pixel_ids,
        data_names=data_names,
        dtypes={name: str(group[name].dtype) for name in data_names},
        chunk_hint_pixels=_read_chunk_hint(path),
    )


def _read_short_name(path: Path) -> str:
    """Read `dataset.short_name` from the input's `.q4r/source.json`."""
    sidecar = path / ".q4r" / "source.json"
    if not sidecar.exists():
        raise ConvertError(
            "merge input has no .q4r/source.json, so its dataset is unknown",
            context={"path": str(path)},
        )
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise ConvertError(
            "merge input has an unreadable .q4r/source.json",
            context={"path": str(path), "detail": str(exc)},
        ) from exc
    short_name = payload.get("short_name")
    if not short_name:
        raise ConvertError(
            "merge input's .q4r/source.json has no short_name",
            context={"path": str(path)},
        )
    return str(short_name)


def _read_chunk_hint(path: Path) -> int | None:
    """Read the store's `.q4r/chunk_hint.json` pixel hint, if present."""
    sidecar = path / ".q4r" / "chunk_hint.json"
    if not sidecar.exists():
        return None
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        value = int(payload["pixels_per_chunk"])
    except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError):
        return None
    return value if value > 0 else None


def _check_one_dataset(inputs: list[MergeInput]) -> None:
    names = {inp.short_name for inp in inputs}
    if len(names) != 1:
        raise ConvertError(
            "merge inputs belong to different datasets",
            context={
                "datasets": [
                    {"path": str(inp.path), "short_name": inp.short_name} for inp in inputs
                ]
            },
        )


def _check_one_form(inputs: list[MergeInput]) -> None:
    forms = {inp.form for inp in inputs}
    if len(forms) != 1:
        raise ConvertError(
            "merge cannot mix dense and sparse stores; every input to one merge "
            "must be the same output form",
            context={"forms": [{"path": str(inp.path), "form": inp.form} for inp in inputs]},
        )


def _check_spatial_axes(inputs: list[MergeInput]) -> None:
    """Every input's spatial axis must be element-wise equal to the first's."""
    first = inputs[0]
    names = list(SPATIAL_ARRAYS)
    if first.form == "sparse":
        names.insert(0, SPARSE_INDEX_ARRAY)
    for other in inputs[1:]:
        for name in names:
            mine = first.land_pixel_ids if name == SPARSE_INDEX_ARRAY else getattr(first, name)
            theirs = other.land_pixel_ids if name == SPARSE_INDEX_ARRAY else getattr(other, name)
            if mine.shape != theirs.shape or not np.array_equal(mine, theirs):
                raise ConvertError(
                    f"merge inputs have differing spatial axes ({name} differs); "
                    "they are slices of one dataset, so this is an error and not a reindex",
                    context={"array": name, "input_a": str(first.path), "input_b": str(other.path)},
                )


def _check_variables_and_dtypes(inputs: list[MergeInput]) -> None:
    first = inputs[0]
    for other in inputs[1:]:
        missing = sorted(set(first.data_names) - set(other.data_names))
        extra = sorted(set(other.data_names) - set(first.data_names))
        if missing or extra:
            raise ConvertError(
                "merge inputs carry different variables",
                context={
                    "input_a": str(first.path),
                    "input_b": str(other.path),
                    "missing_in_b": missing,
                    "extra_in_b": extra,
                },
            )
        for name in first.data_names:
            if first.dtypes[name] != other.dtypes[name]:
                raise ConvertError(
                    f"merge inputs have differing dtype for {name!r}",
                    context={
                        "array": name,
                        "input_a": first.dtypes[name],
                        "input_b": other.dtypes[name],
                    },
                )


def _check_time_axes(inputs: list[MergeInput]) -> None:
    """Each input sorted internally; no timestamp in two inputs."""
    for inp in inputs:
        diffs = np.diff(inp.time_ns)
        if diffs.size and not bool(np.all(diffs > 0)):
            raise ConvertError(
                "merge input's time axis is not strictly increasing",
                context={"path": str(inp.path)},
            )

    all_times = np.concatenate([inp.time_ns for inp in inputs])
    uniq, counts = np.unique(all_times, return_counts=True)
    if uniq.size != all_times.size:
        duplicated = int(uniq[counts > 1][0])
        raise ConvertError(
            "merge inputs overlap in time: a timestamp appears in two inputs, "
            "so their windows were not disjoint",
            context={"timestamp_ns": duplicated},
        )


def _resolve_chunk_hint(config: MergeConfig, inputs: list[MergeInput]) -> int:
    """The envelope's value, else the inputs' common sidecar value.

    A disagreement (or a missing sidecar) with no explicit value is an
    error rather than a guess (SPEC-convert.md rev I #11).
    """
    if config.chunk_hint_pixels is not None:
        return int(config.chunk_hint_pixels)
    hints = [inp.chunk_hint_pixels for inp in inputs]
    if any(hint is None for hint in hints) or len(set(hints)) != 1:
        raise ConvertError(
            "merge inputs disagree on chunk_hint_pixels and the config set none; "
            "pass chunk_hint_pixels explicitly",
            context={
                "chunk_hints": [
                    {"path": str(inp.path), "pixels_per_chunk": inp.chunk_hint_pixels}
                    for inp in inputs
                ]
            },
        )
    return int(hints[0])


@dataclass
class MergeResult:
    """What a completed merge wrote."""

    output: Path
    inputs: tuple[Path, ...]
    n_timesteps: int
    n_pixels: int
    form: str
    data_names: tuple[str, ...]
    dtypes: dict[str, str]
    chunk_hint_pixels: int
    var_chunks: tuple[int, int]
    time_windows: tuple[tuple[int, int], ...]


def merge_stores(config: MergeConfig, *, overwrite: bool = False) -> MergeResult:
    """Merge the configured slices into one store and publish it.

    Resolution and every precondition run first, so a rejected merge
    writes nothing. The copy then streams one
    ``(min(T, 365), chunk_hint_pixels)`` tile at a time out of each
    input and into the output's matching chunk, which is why peak memory
    does not scale with the merged ``T`` (rev I #11 § Memory).

    The store is staged under ``<output>.tmp`` and published with the
    writer's tmp→rename discipline, so a failure leaves the previous
    store (if any) intact and no partial one behind.

    Parameters
    ----------
    overwrite
        Replacing an existing ``output`` is an error unless this is
        ``True`` — the same refusal ``align``/``preprocess``/``validate``
        apply to their outputs (rev I #11: "required to replace an
        existing output"). The guard is here rather than only in the CLI
        so a library caller cannot clobber a store by accident.

    Raises
    ------
    FileExistsError
        ``output`` exists and ``overwrite`` is false.
    ConvertError
        Any precondition failure, or a mid-write failure.
    """
    output = Path(config.output)
    if output.exists() and not overwrite:
        raise FileExistsError(
            f"merge output already exists: {output} (pass overwrite=True to replace it)"
        )

    plan = resolve_merge(config)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    try:
        first = plan.inputs[0]
        root = zarr.open_group(tmp, mode="w", zarr_format=3)
        writer.create_coordinate_arrays(
            root,
            time_ns=plan.time_ns,
            lat=first.lat,
            lon=first.lon,
            gpi=first.gpi,
            land_pixel_ids=first.land_pixel_ids,
        )
        _create_data_arrays(root, plan)
        _copy_tiles(root, plan)
        writer.write_q4r_attrs(root, plan.n_timesteps, plan.n_pixels)
        _write_merge_sidecars(tmp, plan)
        _carry_forward_sidecars(tmp, plan)
        writer.publish_store(tmp, output)
    except Exception as exc:
        shutil.rmtree(tmp, ignore_errors=True)
        if isinstance(exc, ConvertError):
            raise
        raise ConvertError(
            "failed to write merged store",
            context={"output": str(output), "detail": str(exc)},
        ) from exc

    return MergeResult(
        output=output,
        inputs=tuple(inp.path for inp in plan.inputs),
        n_timesteps=plan.n_timesteps,
        n_pixels=plan.n_pixels,
        form=plan.form,
        data_names=plan.data_names,
        dtypes=plan.dtypes,
        chunk_hint_pixels=plan.chunk_hint_pixels,
        var_chunks=plan.var_chunks,
        time_windows=plan.time_windows,
    )


def _write_merge_sidecars(output: Path, plan: MergePlan) -> None:
    """Write the two sidecars a merge *owns*: chunk hint and provenance.

    ``chunk_hint.json`` is computed and serialised exactly as
    ``sidecars.write_sidecars`` does for a convert, so the merged store's
    hint is byte-identical to a one-shot convert of the same window.
    ``source.json`` is a merge provenance record (SPEC-convert.md rev I
    #11 § Sidecars) rather than a convert-shaped one: a merge read no raw
    files, so it must not claim a ``source_path`` or
    ``source_file_hashes``.
    """
    q4r = output / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)

    hint = chunk_hint.compute_chunk_hint(
        n_pixels=plan.n_pixels,
        n_timesteps=plan.n_timesteps,
        pixels_per_chunk=plan.chunk_hint_pixels,
    )
    (q4r / "chunk_hint.json").write_text(json.dumps(hint, indent=2), encoding="utf-8")

    sources = [
        {
            "path": str(inp.path),
            "time_range": [_iso_utc(inp.time_ns[0]), _iso_utc(inp.time_ns[-1])],
            "n_timesteps": inp.n_timesteps,
        }
        for inp in plan.inputs
    ]
    provenance = {
        "version": 1,
        "merged": True,
        "short_name": plan.inputs[0].short_name,
        "form": plan.form,
        "variables": list(plan.data_names),
        "time_range": [_iso_utc(plan.time_ns[0]), _iso_utc(plan.time_ns[-1])],
        "n_pixels": plan.n_pixels,
        "n_timesteps": plan.n_timesteps,
        "chunk_hint_pixels": plan.chunk_hint_pixels,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "converter_version": "next_qa4raster_convert " + _version(),
        "inputs": sources,
    }
    (q4r / "source.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True), encoding="utf-8"
    )


def _carry_forward_sidecars(output: Path, plan: MergePlan) -> None:
    """Copy the dataset-specific sidecars forward byte-for-byte.

    ``land_mask.json`` and ``ismn_stations.json`` describe the spatial
    axis the inputs share, so they are carried over unchanged after the
    spatial-equality check (rev I #11). A disagreement — or a sidecar
    present in some inputs and not others — is an error rather than a
    silent pick: either one means the caller's inputs are not slices of
    one store. `align` (rev B) and `preprocess` (Task 45a) copy
    ``land_mask.json`` forward the same way.
    """
    q4r = output / ".q4r"
    for name in (writer.LAND_MASK_FILENAME, writer.ISMN_STATIONS_FILENAME):
        sidecars = [inp.path / ".q4r" / name for inp in plan.inputs]
        present = [p for p in sidecars if p.is_file()]
        if not present:
            continue
        if len(present) != len(sidecars):
            raise ConvertError(
                f"merge inputs disagree on .q4r/{name}: present in "
                f"{len(present)} of {len(sidecars)} inputs",
                context={
                    "sidecar": name,
                    "present": [str(p) for p in present],
                    "missing": [str(p) for p in sidecars if not p.is_file()],
                },
            )
        blobs = [p.read_bytes() for p in present]
        if any(blob != blobs[0] for blob in blobs[1:]):
            raise ConvertError(
                f"merge inputs carry different .q4r/{name} payloads; they are "
                "slices of one dataset and must share it",
                context={"sidecar": name, "inputs": [str(p) for p in present]},
            )
        q4r.mkdir(parents=True, exist_ok=True)
        (q4r / name).write_bytes(blobs[0])


def _iso_utc(ns: int) -> str:
    """ISO-8601 UTC rendering of an int64-ns epoch timestamp."""
    return timeaxis.format_time_ns(ns)


def _version() -> str:
    from next_qa4raster_convert import __version__

    return __version__


def _create_data_arrays(root: zarr.Group, plan: MergePlan) -> None:
    """Create the empty ``(n_t, n_p)`` data arrays with the merged chunks.

    Chunking against the *merged* ``n_t`` is what makes the result
    identical to a direct convert of the same window (rev I #11).
    """
    for name in plan.data_names:
        root.create_array(
            name,
            shape=(plan.n_timesteps, plan.n_pixels),
            chunks=plan.var_chunks,
            dtype=np.dtype(plan.dtypes[name]),
        )


def _copy_tiles(root: zarr.Group, plan: MergePlan) -> None:
    """Copy every data array tile by tile, gathering rows from their input.

    Rows are grouped by owning input because ``plan.owner`` need not be
    monotonic: interleaved (non-contiguous) slices are legal, and the
    merged axis is the sorted concatenation of their timestamps.
    """
    if not plan.data_names:
        return
    sources = [
        {name: zarr.open_group(inp.path, mode="r")[name] for name in plan.data_names}
        for inp in plan.inputs
    ]

    tile_t = min(plan.n_timesteps, writer.VARIABLE_TIME_CHUNK)
    for name in plan.data_names:
        out = root[name]
        dtype = np.dtype(plan.dtypes[name])
        for t0 in range(0, plan.n_timesteps, tile_t):
            t1 = min(t0 + tile_t, plan.n_timesteps)
            seg_owner = plan.owner[t0:t1]
            seg_local = plan.local[t0:t1]
            for p0 in range(0, plan.n_pixels, plan.chunk_hint_pixels):
                p1 = min(p0 + plan.chunk_hint_pixels, plan.n_pixels)
                buf = np.empty((t1 - t0, p1 - p0), dtype=dtype)
                for owner in np.unique(seg_owner):
                    rows = np.nonzero(seg_owner == owner)[0]
                    buf[rows, :] = sources[int(owner)][name].oindex[seg_local[rows].tolist(), p0:p1]
                out[t0:t1, p0:p1] = buf
