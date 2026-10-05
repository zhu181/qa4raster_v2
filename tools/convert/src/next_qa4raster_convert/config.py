"""Config parsing and validation for `convert`.

The JSON config schema is owned by `SPEC-convert.md` § JSON Config
Schema. One dataset per config file; `convert` handles a single
dataset per invocation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from next_qa4raster_convert.errors import ConvertError


@dataclass
class DatasetConfig:
    """Subset of the JSON ``dataset`` block relevant to conversion."""

    short_name: str
    reader: str
    variable: str
    storage_path: str
    bbox: list[float]  # (south, west, north, east)
    reader_options: dict = field(default_factory=dict)
    #: ``"temporal"`` (default) or ``"static"``. ``"static"`` selects the
    #: rev U `(N,)` output form, which has no `time` array at all — see
    #: `SPEC-convert.md` § static contract. A separate invocation, not a
    #: mode of the temporal one: one dataset per invocation is
    #: § Boundaries → Never.
    output_form: str = "temporal"
    #: Path to the QA store a static output must agree with, element-wise,
    #: on its N axis. Required for ``output_form == "static"``; a mismatch
    #: is a `ConvertError`, never a silent reindex.
    n_axis_reference: str | None = None


OUTPUT_FORMS = ("temporal", "static")


@dataclass
class ConvertConfig:
    """Validated conversion configuration."""

    dataset: DatasetConfig
    time_range: tuple[datetime, datetime]
    chunk_hint_pixels: int
    idempotency: str  # "mtime" | "off"
    output: Path

    #: Field names kept so provenance can echo exactly what was used.
    raw: dict[str, Any] = field(default_factory=dict)


def _parse_time(value: str, *, field_name: str) -> datetime:
    s = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ConvertError(
        f"unparseable {field_name}", context={"value": value, "expected": "ISO-8601 date"}
    )


def _parse_bbox(values: Any) -> list[float]:
    if not isinstance(values, (list, tuple)) or len(values) != 4:
        raise ConvertError(
            "bbox must be a 4-element [south, west, north, east] list",
            context={"got": values},
        )
    south, west, north, east = (float(v) for v in values)
    if not (south <= north and west <= east):
        raise ConvertError(
            "bbox is inverted: require south<=north and west<=east",
            context={"bbox": [south, west, north, east]},
        )
    return [south, west, north, east]


def _reject_filters(filters: Any, src_note: dict[str, Any]) -> None:
    """Refuse a config that declares a ``dataset.filters`` pipeline.

    **Every** entry is refused, not only flag filters. No filter engine
    is implemented for any reader, so a narrower rule would still let
    `FIL_ALL_VALID_RANGE` through — and that one is documented as a
    value filter, so a caller would reasonably expect it to have run.

    A flag filter is called out separately because it is refused on
    policy as well as on implementation: even once a filter engine
    exists, `convert` must not apply a reject policy (#17). The
    reject decision belongs to validation, where the research question
    is known — and on SMAP it is not a cosmetic matter, since
    `radiometer_frozen_ground` alone is set on 42.6 % of valid land
    pixels.

    Refusing at parse time, before any file is opened, is what makes
    the error point at the config rather than at a symptom three stages
    downstream.
    """
    if not filters:
        return
    if isinstance(filters, str):
        names = [filters]
    elif isinstance(filters, (list, tuple)):
        names = [
            f if isinstance(f, str) else str((f or {}).get("name", f))
            for f in filters
        ]
    else:
        names = [type(filters).__name__]

    flag_ones = [n for n in names if "BITMASK" in n.upper() or "FLAG" in n.upper()]
    if flag_ones:
        why = (
            "a flag/reject policy is not convert's to apply (SPEC-convert.md #17); "
            "apply it in validation, where the research question is known"
        )
    else:
        why = "no filter engine is implemented for any reader"
    raise ConvertError(
        f"dataset.filters is not supported: {', '.join(names)} — {why}. "
        "Remove the key. reader_options.valid_range and reader_options.fill_value "
        "are value filters and remain in scope.",
        context={**src_note, "filters": names},
    )


def load_config(path: str | Path) -> ConvertConfig:
    """Load and validate a convert JSON config file.

    Raises :class:`ConvertError` on malformed or semantically
    invalid configuration.
    """
    p = Path(path)
    try:
        blob: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConvertError("config file not found", context={"path": str(p)}) from None
    except json.JSONDecodeError as exc:
        raise ConvertError(
            "config is not valid JSON", context={"path": str(p), "detail": exc.msg}
        ) from exc

    return parse_config(blob, source_path=p)


def parse_config(blob: dict[str, Any], *, source_path: Path | None = None) -> ConvertConfig:
    """Validate an already-parsed config dict into a :class:`ConvertConfig`."""
    src_note = {"config": str(source_path)} if source_path else {}

    dataset = blob.get("dataset")
    if not isinstance(dataset, dict):
        raise ConvertError("missing 'dataset' object", context=src_note)

    def _req(key: str, fallback: Any = None) -> Any:
        val = dataset.get(key, fallback)
        if val is None or val == "":
            raise ConvertError(f"dataset.{key} is required", context=src_note)
        return val

    variable = dataset.get("variable", {})
    var_name = variable.get("short_name") if isinstance(variable, dict) else variable
    if not var_name:
        raise ConvertError("dataset.variable.short_name is required", context=src_note)

    # `Dataset.filters` is a field nothing reads, and `FIL_BITMASK` /
    # `FIL_ALL_VALID_RANGE` exist only in a docstring that recommends
    # them. A config written to that documentation filtered nothing and
    # looked as though it had, so the key is rejected here rather than
    # dropped. See SPEC-convert.md rev U #17.
    _reject_filters(dataset.get("filters"), src_note)

    output_form = dataset.get("output_form", "temporal")
    if output_form not in OUTPUT_FORMS:
        raise ConvertError(
            f"dataset.output_form must be one of {list(OUTPUT_FORMS)}, "
            f"got {output_form!r}",
            context=src_note,
        )
    n_axis_reference = dataset.get("n_axis_reference")
    if output_form == "static" and not n_axis_reference:
        # Not merely recommended. Two stores with different N axes are
        # silently un-pairable: every downstream read would be
        # well-typed and wrong, and the N-axis check is the only thing
        # that can catch it before the data is used.
        raise ConvertError(
            "dataset.n_axis_reference is required when output_form is 'static': "
            "the static store's N axis must be checked against the QA store's, "
            "element-wise. A mismatch is a ConvertError, not a reindex.",
            context=src_note,
        )
    if output_form == "temporal" and n_axis_reference:
        raise ConvertError(
            "dataset.n_axis_reference only applies to output_form 'static'; "
            "a temporal store has no N axis to agree with a reference",
            context=src_note,
        )

    ds = DatasetConfig(
        short_name=str(_req("short_name")),
        reader=str(_req("reader")),
        variable=str(var_name),
        storage_path=str(_req("storage_path")),
        bbox=_parse_bbox(dataset.get("bbox")),
        reader_options=dict(dataset.get("reader_options") or {}),
        output_form=output_form,
        n_axis_reference=n_axis_reference,
    )

    tr = blob.get("time_range")
    if not isinstance(tr, (list, tuple)) or len(tr) != 2:
        raise ConvertError(
            "time_range must be a 2-element [start, end] ISO-8601 list",
            context=src_note,
        )
    start = _parse_time(str(tr[0]), field_name="time_range[0]")
    end = _parse_time(str(tr[1]), field_name="time_range[1]")
    if start > end:
        raise ConvertError(
            "time_range is inverted (start > end)",
            context={"start": start.isoformat(), "end": end.isoformat()},
        )

    chunk_hint_pixels = int(blob.get("chunk_hint_pixels", 256))
    if chunk_hint_pixels <= 0:
        raise ConvertError("chunk_hint_pixels must be > 0", context=src_note)

    idempotency = blob.get("idempotency", "mtime")
    if idempotency not in ("mtime", "off"):
        raise ConvertError(
            "idempotency must be 'mtime' or 'off'",
            context={"got": idempotency},
        )

    output = blob.get("output")
    if not output:
        raise ConvertError("output is required (zarr group path)", context=src_note)

    return ConvertConfig(
        dataset=ds,
        time_range=(start, end),
        chunk_hint_pixels=chunk_hint_pixels,
        idempotency=idempotency,
        output=Path(output),
        raw={"dataset": dataset, "time_range": [tr[0], tr[1]]},
    )
