"""Command-line interface.

Two verbs, per [`specs/SPEC-archive.md`](../../../../specs/SPEC-archive.md)
§ Commands:

- ``preserve`` — build one product-year slice from raw source files.
- ``verify``   — check a slice. Against its own manifest by default;
                 against the **original source files** with
                 ``--against-raw``, which is the check that actually
                 proves the archive is still faithful.

The verb is ``preserve``, not ``archive``, on purpose. In this repo
"archive" already means the full raw sweep *through `convert`*
(`presets/run_full_archive.ps1`), and this tool archives that sweep's
*input*. See the intent doc § Naming note.

This module is the Task 110 scaffold: the argument surface is complete
and pinned by tests, but `preserve` and `verify` are not implemented
until Tasks 111-113. They raise rather than silently doing nothing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from next_qa4raster_archive import products
from next_qa4raster_archive.errors import ArchiveError
from next_qa4raster_archive.schema import ARCHIVE_FORMAT_VERSION, ATTR_PRODUCT, PRODUCTS

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Split out from `main` so tests can assert the *contract* — required
    arguments, defaults, verb names — without executing anything. The
    argument surface is part of the spec, so it is worth pinning
    before there is an implementation behind it.
    """
    parser = argparse.ArgumentParser(
        prog="next-qa4raster-archive",
        description=(
            "Build and verify a values-faithful zarr v3 archive of the raw "
            "NSMC and FY-3 source data. This tool stores; it never decides. "
            "Regridding, compositing and masking are convert's job."
        ),
        epilog=(
            "Supported products: " + ", ".join(PRODUCTS) + ". "
            f"Archive format version: {ARCHIVE_FORMAT_VERSION}."
        ),
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="print the archive format version and exit",
    )

    sub = parser.add_subparsers(dest="command", metavar="{preserve,verify}")

    preserve = sub.add_parser(
        "preserve",
        help="build one product-year slice from raw source files",
        description=(
            "Read raw ENVI (NSMC) or GeoTIFF (FY-3) source files and write "
            "one product-year slice as a zarr v3 archive. Publishes "
            "atomically: a failed slice leaves no partial archive."
        ),
    )
    preserve.add_argument(
        "--config",
        required=True,
        type=Path,
        help="path to the slice's JSON config",
    )
    preserve.add_argument(
        "--output",
        required=True,
        type=Path,
        help=("path of the slice to write, e.g. F:/DATA/archive/nsmc/nsmc_2017.zarr"),
    )
    preserve.add_argument(
        "--dry-run",
        action="store_true",
        help="parse the config, enumerate the inputs, report the plan, write nothing",
    )
    preserve.add_argument(
        "--overwrite",
        action="store_true",
        help="replace an existing slice; the old one is retired only after the new one lands",
    )

    verify = sub.add_parser(
        "verify",
        help="check a slice against its manifest, or against the original files",
        description=(
            "By default, re-check a slice's own .q4r/manifest.json "
            "(structure, accounting, internal consistency). With "
            "--against-raw, additionally compare the archive's values to "
            "the ORIGINAL source files. The second form is the one that "
            "detects a silent fidelity loss, and it only works while the "
            "raw data still exists."
        ),
    )
    verify.add_argument(
        "--output",
        required=True,
        type=Path,
        help="path of the slice to verify",
    )
    verify.add_argument(
        "--against-raw",
        type=Path,
        default=None,
        metavar="SOURCE_DIR",
        help=(
            "also compare against the original source files. Only "
            "runnable while the raw data still exists — this is the "
            "pre-deletion check (tasks/todo.md Task 120)."
        ),
    )
    verify.add_argument(
        "--limit",
        type=int,
        default=None,
        help="with --against-raw, check at most this many observations (spot-check a full year)",
    )

    return parser


def _cmd_preserve(args) -> int:
    from next_qa4raster_archive.config import load_config
    from next_qa4raster_archive.products import date_to_ns, summarise
    from next_qa4raster_archive.writer import Observation, write_slice

    config = load_config(args.config)
    product = products.for_product(config.product)
    sources = product.discover(config)
    plan = summarise(sources)
    times_ns = [date_to_ns(s.day) for s in sources]

    if args.dry_run:
        total = plan["bytes"]
        print(f"DRY RUN — nothing written\n  config        : {args.config}")
        print(f"  product / year: {config.product} {config.year}")
        if config.pass_letter:
            print(f"  pass          : {config.pass_letter}")
        print(f"  source        : {config.source_path}")
        print(f"  grid          : {config.grid.nlat} x {config.grid.nlon} at {config.grid.dlon}")
        print(f"  output        : {args.output}")
        print(f"  files (U)     : {plan['files']}")
        print(f"  date range    : {plan['first']} .. {plan['last']}")
        print(f"  source bytes  : {total:,}")
        print(
            f"  missing days  : {len(plan['days_missing'])}"
            + (
                f" ({', '.join(plan['days_missing'][:5])}"
                f"{' …' if len(plan['days_missing']) > 5 else ''})"
                if plan["days_missing"]
                else ""
            )
        )
        for variable in config.variables:
            fill = variable.fill_value
            shown = "NaN" if fill != fill else repr(fill)  # noqa: PLR0124 - NaN test
            print(f"  variable      : {variable.name} {variable.dtype} fill_value={shown}")
        return 0

    # One source list per variable, each found by that variable's own
    # pattern. Both products have exactly one variable today, but the
    # writer's contract is a mapping of role -> reading, so building it
    # this way makes adding a second variable a config change rather
    # than a redesign.
    per_variable = [(v, product.discover_for(config, v)) for v in config.variables]
    sources = per_variable[0][1]
    times_ns = [date_to_ns(s.day) for s in sources]
    for variable, found in per_variable:
        if len(found) != len(sources):
            raise ArchiveError(
                f"variable {variable.name!r} has {len(found)} source files but "
                f"{config.variables[0].name!r} has {len(sources)}; a slice's "
                "variables must have the same number of observations",
                context={"variable": variable.name},
            )

    def supply(i: int):
        return {
            variable.manifest_role: Observation(
                source_path=found[i].path,
                role=variable.manifest_role,
                obs=i,
                array=product.read(found[i].path, config),
            )
            for variable, found in per_variable
        }

    manifest = write_slice(args.output, config, supply, times_ns, overwrite=args.overwrite)
    print(f"wrote {args.output}")
    print(f"  observations : {manifest.totals['observations']}")
    print(f"  source bytes : {manifest.totals['bytes']:,}")
    if plan["days_missing"]:
        print(f"  missing days : {len(plan['days_missing'])} (preserved as gaps)")
    return 0


def _cmd_verify(args) -> int:
    from next_qa4raster_archive.verify import (
        require_ok,
        verify_against_raw,
        verify_slice,
    )

    if args.against_raw is None:
        report = verify_slice(args.output)
    else:
        product = products.for_product(_product_name_of(args.output))
        report = verify_against_raw(
            args.output,
            args.against_raw,
            read_source=product.read,
            limit=args.limit,
        )
    print(report.summary())
    require_ok(report)
    return 0


def _product_name_of(output: Path) -> str:
    """Read the product name from a slice's own root attributes.

    Taken from the store rather than the config so `verify` works
    without needing the config file at all — which is the situation
    that matters once `F:` is gone.
    """
    import zarr

    try:
        attrs = zarr.open_group(Path(output), mode="r").attrs
    except Exception as exc:  # noqa: BLE001 - surface as our own error type
        raise ArchiveError(
            "cannot read the slice's attributes",
            context={"path": str(output), "detail": str(exc)},
        ) from exc
    return str(attrs.get(ATTR_PRODUCT, "nsmc"))


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"archive format version: {ARCHIVE_FORMAT_VERSION}")
        return 0

    if args.command is None:
        parser.print_help()
        return 2

    if args.command == "preserve":
        return _cmd_preserve(args)
    return _cmd_verify(args)


if __name__ == "__main__":  # pragma: no cover - exercised via the CLI
    sys.exit(main())
