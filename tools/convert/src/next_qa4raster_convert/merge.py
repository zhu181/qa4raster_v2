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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from next_qa4raster_convert.errors import ConvertError

#: The only merge config envelope this version understands. A versioned
#: envelope makes a future shape change detectable rather than silently
#: misread (SPEC-convert.md rev I #11).
MERGE_CONFIG_VERSION = 1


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
    if isinstance(version, bool) or version != MERGE_CONFIG_VERSION:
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
