"""Command-line entry point: ``python -m next_qa4raster validate ...``.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
implements the single ``validate`` subcommand per
``SPEC-analysis-reader.md`` § Public Python Surface and §
Resolved Decisions OQ1 = A.

Documented exit codes (per SPEC):

- ``0`` — success.
- ``2`` — config error (``next_qa4raster.errors.ConfigError``).
- ``3`` — pipeline error (``next_qa4raster.errors.PipelineError``).
- ``130`` — interrupted (``KeyboardInterrupt``); mirrors the
  conventional shell exit code for SIGINT.

Anything else is treated as an internal error and exits ``1`` so
CI / shell scripts can distinguish documented failures from
unexpected ones.

The CLI never panics; every error path is caught, logged to
stderr, and returned as an exit code. The function returns an
``int`` so the test suite can drive it directly without spawning
a subprocess for every assertion.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from next_qa4raster.errors import ConfigError, PipelineError
from next_qa4raster.pipeline import run_validation

_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

#: Default exit codes per ``SPEC-analysis-reader.md`` § Public
#: Python Surface. Made module-level constants so the test suite
#: can import them without re-deriving the magic numbers.
EXIT_OK = 0
EXIT_CONFIG_ERROR = 2
EXIT_PIPELINE_ERROR = 3
EXIT_INTERRUPTED = 130
EXIT_INTERNAL_ERROR = 1


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the CLI arguments and dispatch to ``run_validation``.

    Returns the documented exit code (an ``int``); does not call
    ``sys.exit`` so callers (and the test suite) can drive it
    directly. ``python -m next_qa4raster``'s ``if __name__ ==
    "__main__"`` block is responsible for the actual
    ``sys.exit(main())`` call.
    """
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "validate":
        return _run_validate(args)
    # ``required=True`` on the subparsers means we never reach
    # here; the return keeps the type checker happy.
    return EXIT_INTERNAL_ERROR


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m next_qa4raster",
        description=(
            "Validate raster products against reference datasets. "
            "Per ``SPEC-analysis-reader.md``, this package exposes "
            "a single ``validate`` subcommand; ``convert`` is a "
            "separate tool (``python -m next_qa4raster_convert``) "
            "and ``align`` is a Python function only."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    val = sub.add_parser(
        "validate",
        help="Run a validation from a JSON config.",
        description=(
            "Parse a JSON config (new canonical schema or "
            "legacy ``neo_qa4raster`` ``validation_run`` shape), "
            "drive the full pipeline (``align`` → ``_native.run``), "
            "and write the result zarr at the requested path."
        ),
        epilog=(
            "time_range semantics: the range is inclusive at both ends, "
            "and a bare-date end bound means the END of that day, so "
            '["2017-01-01", "2017-01-07"] is the seven whole days. '
            "The start bound is midnight. A bound carrying a time "
            'component ("2017-01-07T06:00:00") keeps its exact-instant '
            "meaning. See ADR-0040."
        ),
    )
    val.add_argument(
        "config",
        type=Path,
        help="Path to JSON validation config (new or legacy shape).",
    )
    val.add_argument(
        "--output",
        "-o",
        type=Path,
        required=True,
        help="Output zarr path. Must not already exist.",
    )
    val.add_argument(
        "--dataset-cache",
        type=Path,
        default=None,
        help=(
            "Per-dataset zarr cache directory (the dir where "
            "``next_qa4raster_convert`` wrote its outputs). "
            "Defaults to ``<output.parent>/datasets``."
        ),
    )
    val.add_argument(
        "--overwrite",
        action="store_true",
        help=(
            "Re-run ``align`` even if the pair-aligned zarrs "
            "already exist. The output zarr itself is never "
            "overwritten by the kernel — pass a new path or "
            "delete the existing one."
        ),
    )
    val.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse + plan, no compute. Returns 0 if the config parses and the input paths exist.",
    )
    val.add_argument(
        "--log-level",
        default="INFO",
        choices=_LOG_LEVELS,
        help="Python logging level (default: INFO).",
    )

    return parser


def _run_validate(args: argparse.Namespace) -> int:
    """Drive the ``validate`` subcommand.

    Imported / tested separately from ``main()`` so the
    ``argparse.Namespace`` can be constructed directly in tests.
    """
    log_level = str(args.log_level)
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # Dry-run: parse the config + verify the per-dataset zarrs
    # exist on disk; don't run anything. Per
    # SPEC-analysis-reader.md § Public Python Surface:
    # "``--dry-run`` ... Parse + plan, no compute." A missing
    # input path is a ``PipelineError`` per the documented
    # failure mode (same as a real run).
    if args.dry_run:
        try:
            from next_qa4raster.config import parse_config  # noqa: PLC0415
            from next_qa4raster.pipeline.discovery import resolve_dataset_zarr  # noqa: PLC0415

            cfg = parse_config(args.config)
            cache = (
                Path(args.dataset_cache) if args.dataset_cache else args.output.parent / "datasets"
            )
            cache.mkdir(parents=True, exist_ok=True)
            missing = []
            ref = resolve_dataset_zarr(cfg.reference.dataset_zarr, cache)
            if not ref.exists():
                missing.append(str(ref))
            for c in cfg.comparisons:
                p = resolve_dataset_zarr(c.dataset_zarr, cache)
                if not p.exists():
                    missing.append(str(p))
            if missing:
                print(f"Dry-run: missing input datasets: {missing}", file=sys.stderr)
                return EXIT_PIPELINE_ERROR
            print(
                f"Dry-run ok: {len(cfg.comparisons)} comparison(s) "
                f"against {cfg.reference.short_name!r}, output → {args.output}"
            )
            return EXIT_OK
        except ConfigError as e:
            print(f"Config error: {e}", file=sys.stderr)
            return EXIT_CONFIG_ERROR
        except Exception as e:  # noqa: BLE001
            print(f"Pipeline error: {e}", file=sys.stderr)
            return EXIT_PIPELINE_ERROR

    try:
        result = run_validation(
            config=args.config,
            output=args.output,
            dataset_cache=args.dataset_cache,
            overwrite=args.overwrite,
            log_level=log_level,
        )
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    except PipelineError as e:
        print(f"Pipeline error: {e}", file=sys.stderr)
        if e.partial_state:
            print(f"Partial output: {e.partial_state}", file=sys.stderr)
        return EXIT_PIPELINE_ERROR
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception as e:  # noqa: BLE001 — last-resort handler.
        print(f"Internal error: {e!r}", file=sys.stderr)
        _LOGGER = logging.getLogger("next_qa4raster.__main__")
        _LOGGER.exception("unexpected error in validate subcommand")
        return EXIT_INTERNAL_ERROR

    s = result.summary
    # Task 69: `error_pixels` is the complement of `ok_pixels`, not a
    # failure count — a pixel with insufficient co-valid observations
    # lands there because its output slot is NaN. Printing it as "errors"
    # made a healthy sparse run read as a total failure ("0/1608531 ok,
    # 1608531 errors" while 41 232 pixels held correct metrics). Report
    # the fully-scorable count and the sidecar's "produced something"
    # counter instead.
    print(
        f"Run {s.run_id} complete: {s.ok_pixels}/{s.n_pixels} pixels fully scorable, "
        f"{s.duration_seconds:.1f}s"
    )
    print(f"Output: {result.output_zarr}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
