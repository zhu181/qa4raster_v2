"""Command-line entry point for `convert`.

Surface (SPEC-convert.md § Commands)::

    python -m next_qa4raster_convert convert --config <json> [--output <zarr>] [--dry-run]

`--dry-run` parses the config, reports what would be written, and does
no I/O.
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

    try:
        config = load_config(args.config)
    except ConvertError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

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
        return 1

    form = "dense" if args.dense else "sparse"
    print(
        f"wrote {config.output}: {data.n_timesteps} timesteps x "
        f"{data.n_pixels} pixels, form={form}, arrays={list(data.values)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
