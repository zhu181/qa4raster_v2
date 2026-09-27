"""Command-line entry point for `convert`.

Surface (SPEC-convert.md § Commands)::

    python -m next_qa4raster_convert convert --config <json> [--output <zarr>] [--dry-run]
    python -m next_qa4raster_convert merge --config <json> [--dry-run] [--overwrite]

`--dry-run` parses the config, reports what would be written, and does
no I/O. Exit codes follow the convert convention: `2` for a config-level
refusal (unparseable config, or an existing output without
`--overwrite`), `1` for a failure during the run.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from next_qa4raster_convert import __version__
from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.merge import (
    MergePlan,
    load_merge_config,
    merge_stores,
    resolve_merge,
)
from next_qa4raster_convert.timeaxis import format_time_ns

#: Exit code for a request refused before any work (config error, or an
#: output that would be clobbered without `--overwrite`).
EXIT_REFUSED = 2

#: Exit code for a failure during the run itself.
EXIT_FAILED = 1

MERGE_DRY_RUN_PREFIX = "dry run"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="next_qa4raster_convert",
        description="Convert one raw soil-moisture dataset to a per-dataset zarr v3 store.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    conv = sub.add_parser("convert", help="convert one dataset config to zarr")
    conv.add_argument("--config", required=True, help="path to a convert JSON config")
    conv.add_argument("--output", help="override output zarr dir from the config")
    conv.add_argument(
        "--dry-run",
        action="store_true",
        help="parse config and report what would be written (no I/O)",
    )
    conv.add_argument(
        "--dense",
        action="store_true",
        help=(
            "write the legacy dense full-grid form (no `land_pixel_id` "
            "array, no `.q4r/land_mask.json`). The default is the sparse "
            "land-pixel form per SPEC-convert.md rev D / ADR-0031 #7. "
            "The `--dense` flag is for legacy / debugging only — every "
            "downstream consumer expects the sparse form."
        ),
    )

    merge = sub.add_parser(
        "merge",
        help="merge two or more stores of one dataset along the time axis",
        description=(
            "Concatenate the time axes of two or more per-dataset convert "
            "stores into one store, copying data chunk tile by tile so peak "
            "memory is independent of the merged T (SPEC-convert.md rev I #11)."
        ),
    )
    merge.add_argument("--config", required=True, help="path to a merge JSON config")
    merge.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "resolve every input, run every precondition, report the merged "
            "shape and per-input windows, and write nothing"
        ),
    )
    merge.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the output store if it already exists (refused without this flag)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    # Wire up the stdlib logging channel so the converter's progress
    # checkpoints (commit 4d605cf) reach the terminal. Without this,
    # Python's logging module has no handler attached and the INFO
    # log lines are silently dropped. INFO level by default; the
    # final summary stays on stdout via print() below.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "merge":
        return _run_merge(args)
    return _run_convert(args)


def _run_convert(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_REFUSED

    if args.output:
        config.output = Path(args.output)

    if args.dry_run:
        form = "dense" if args.dense else "sparse (default)"
        print(
            "dry run: would read "
            f"reader={config.dataset.reader} variable={config.dataset.variable} "
            f"bbox={config.dataset.bbox} time_range="
            f"[{config.time_range[0].isoformat()}, {config.time_range[1].isoformat()}] "
            f"into {config.output} (form={form})"
        )
        return 0

    try:
        data = convert(config, dense=args.dense)
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED

    form = "dense" if args.dense else "sparse"
    print(
        f"wrote {config.output}: {data.n_timesteps} timesteps x "
        f"{data.n_pixels} pixels, form={form}, arrays={list(data.values)}"
    )
    return 0


def _run_merge(args: argparse.Namespace) -> int:
    try:
        config = load_merge_config(args.config)
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_REFUSED

    try:
        plan = resolve_merge(config)
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED

    if args.dry_run:
        _report_merge_plan(plan, existing=config.output.exists())
        return 0

    if config.output.exists() and not args.overwrite:
        print(
            f"error: merge output already exists: {config.output} (pass --overwrite to replace it)",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    try:
        result = merge_stores(config, overwrite=args.overwrite)
    except FileExistsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED

    print(
        f"merged {len(result.inputs)} inputs into {result.output}: "
        f"T={result.n_timesteps}, N={result.n_pixels}, form={result.form}, "
        f"arrays={list(result.data_names)}, chunks={result.var_chunks}"
    )
    return 0


def _report_merge_plan(plan: MergePlan, *, existing: bool) -> None:
    """Print what a merge would do. Reads only; writes nothing."""
    print(
        f"{MERGE_DRY_RUN_PREFIX}: would merge {len(plan.inputs)} inputs into "
        f"{plan.config.output} (form={plan.form}, T={plan.n_timesteps}, "
        f"N={plan.n_pixels}, variables={list(plan.data_names)}, "
        f"chunk_hint_pixels={plan.chunk_hint_pixels}, chunks={plan.var_chunks})"
    )
    for inp, window in zip(plan.inputs, plan.time_windows, strict=True):
        print(
            f"  input {inp.path}: T={inp.n_timesteps}, "
            f"window=[{format_time_ns(window[0])}, {format_time_ns(window[1])}]"
        )
    if existing:
        print(
            f"  note: {plan.config.output} already exists and would be replaced "
            "(requires --overwrite)"
        )


if __name__ == "__main__":
    raise SystemExit(main())
