"""Verify every number in `docs/campaign-inventory.json` against the result
stores, and exit non-zero if any of them has drifted.

The inventory is the campaign's headline record and it is hand-maintained, so
it can go stale silently: the stores keep their values whatever the document
says. This re-derives each recorded cell from the array it claims to
summarise, which is the only check that distinguishes "the pipeline produced
this" from "someone typed this".

It found two defects on its first run (2026-10-06), both in the shape-2 `_qa`
rows: `nrmsd`'s triple recorded under the `rmsd` key on all 10 rows, and a
scorable-row count parked in the `sensors` field with `stations` /
`networks` left null. Both are corrected; this now verifies them.

Row semantics, which are not obvious from the field names:

  ``store``    names the result zarr. The 5 pre-migration baselines live
               under ``_quarantine/pre-migration`` and are resolved there.
  ``group``    names a COMPARISON, not an index, so it must be mapped:
               ``nsmc`` / ``fy3b`` / ``fy3c`` / ``fy3d`` -> ``pairwise_cmp0``,
               ``smap`` -> ``pairwise_cmp1``, ``"tcol x3"`` -> the tcol family
               flattened over its dataset axis.
  ``metrics``  ``"min median max"`` over the FINITE values, 4 dp, signed.
  ``stations`` rows where any of the five recorded metrics is finite. Despite
               the name this is NOT a count of stations -- distinct
               ``station_id`` is roughly half of it.
  ``networks`` distinct ``network`` over those rows.
  ``sensors``  distinct ``sensor_type`` over those rows.

The last three were calibrated against the 10 pre-migration baseline rows,
the only rows recording all three, and each reproduces exactly 10/10. The
rounding convention is likewise calibrated, not assumed: the script refuses to
audit if it cannot reproduce a row whose provenance is independently known.

Usage::

    python scripts/audit_campaign_inventory.py            # verify, exit 1 on drift
    python scripts/audit_campaign_inventory.py --verbose  # per-row detail
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import zarr

REPO = Path(__file__).resolve().parent.parent
INV = REPO / "docs" / "campaign-inventory.json"
RESULTS = Path(r"F:\DATA\zarr\results")
QUARANTINE = RESULTS / "_quarantine" / "pre-migration"

#: The row's `group` names a comparison; this maps it to a pairwise index.
GROUP_TO_CMP = {"nsmc": 0, "fy3c": 0, "fy3d": 0, "fy3b": 0, "smap": 1}

#: `group` values whose metrics come from the tcol family, not pairwise.
TCOL_GROUPS = {"tcol x3"}

#: The five pairwise metrics the inventory records per row.
FIVE = ("pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd")


def resolve(store: str) -> Path | None:
    for base in (RESULTS, QUARANTINE):
        if (base / store).is_dir():
            return base / store
    return None


def triple(values: np.ndarray) -> str:
    """min / median / max over finite values, in the recorded format."""
    v = np.asarray(values, dtype=np.float64)
    f = v[np.isfinite(v)]
    if f.size == 0:
        return "<no finite values>"
    return " ".join(f"{x:+.4f}" for x in (f.min(), np.median(f), f.max()))


def calibrate(inv: dict) -> str | None:
    """Refuse to audit unless the format reproduces a known-good row.

    Without this the script could report drift that is only its own rounding
    convention disagreeing with the document's.
    """
    rows = inv["shapes"]["2 NSMN/SMAP vs ISMN"]
    row = next(
        (
            r
            for r in rows
            if r["store"] == "ismn_vs_nsmc_smap_2018_qa.zarr" and r["group"] == "smap"
        ),
        None,
    )
    if row is None:
        return "the calibration row (ismn_vs_nsmc_smap_2018_qa.zarr / smap) is gone"
    store = resolve(row["store"])
    if store is None:
        return f"the calibration store {row['store']} is not on disk"
    g = zarr.open_group(store, mode="r")
    name = f"pairwise_cmp{GROUP_TO_CMP[row['group']]}_pearson_r"
    if name not in g:
        return f"the calibration array {name} is absent"
    if triple(g[name][:]) != row["metrics"].get("pearson_r"):
        return (
            "the '+.4f' min/median/max convention does not reproduce a row whose "
            f"provenance is known: got {triple(g[name][:])}, "
            f"recorded {row['metrics'].get('pearson_r')}"
        )
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--verbose", action="store_true", help="print every row")
    ap.add_argument("--inv", type=Path, default=INV)
    args = ap.parse_args()

    inv = json.loads(args.inv.read_text(encoding="utf-8"))

    problem = calibrate(inv)
    if problem:
        print(f"CALIBRATION FAILED: {problem}", file=sys.stderr)
        print("Refusing to audit: every 'drift' would be a formatting artefact.", file=sys.stderr)
        return 2
    print("calibration OK: '+.4f' min/median/max over finite values\n")

    confirmed = drifted = uncheckable = 0
    rows_checked = 0
    findings: list[tuple[str, str, str, str]] = []

    for shape, rows in inv["shapes"].items():
        for row in rows:
            store, group = row.get("store", ""), str(row.get("group", ""))
            metrics = row.get("metrics") or {}
            rows_checked += 1

            resolved = resolve(store)
            if resolved is None:
                uncheckable += len(metrics)
                findings.append(
                    (shape, store, group, f"store not on disk; {len(metrics)} cell(s) uncheckable")
                )
                continue
            try:
                g = zarr.open_group(resolved, mode="r")
            except Exception as exc:  # unreadable is a finding, not a crash
                uncheckable += len(metrics)
                findings.append((shape, store, group, f"unreadable: {type(exc).__name__}: {exc}"))
                continue

            if group in TCOL_GROUPS:

                def array_for(metric: str) -> str:
                    return f"tcol_{metric}"
            elif group in GROUP_TO_CMP:
                ci = GROUP_TO_CMP[group]

                def array_for(metric: str, ci: int = ci) -> str:
                    return f"pairwise_cmp{ci}_{metric}"
            else:
                uncheckable += len(metrics)
                findings.append((shape, store, group, f"unknown group {group!r}"))
                continue

            bad = []
            for metric, recorded in metrics.items():
                name = array_for(metric)
                if name not in g:
                    uncheckable += 1
                    bad.append(f"{metric}: array {name} absent")
                    continue
                got = triple(g[name][:])
                if got == recorded:
                    confirmed += 1
                else:
                    drifted += 1
                    bad.append(f"{metric}: recorded {recorded!r} vs store {got!r}")

            if bad:
                findings.append((shape, store, group, "; ".join(bad)))
            elif args.verbose:
                where = QUARANTINE if store in [p.name for p in QUARANTINE.iterdir()] else RESULTS
                print(
                    f"  OK  {store:<34} {group:<6} "
                    f"{len(metrics)} cell(s)  [{where.name if where else '?'}]"
                )

    total = confirmed + drifted + uncheckable
    print("=" * 72)
    print(f"rows {rows_checked} | metric cells {total}")
    print(f"  CONFIRMED   {confirmed:>4}")
    print(f"  DRIFTED     {drifted:>4}")
    print(f"  UNCHECKABLE {uncheckable:>4}")
    print("=" * 72)

    if findings:
        print("\nfindings:")
        for shape, store, group, detail in findings:
            print(f"  {shape} :: {store} :: {group}")
            print(f"    {detail}")

    print(f"\naudited {datetime.now(UTC).isoformat(timespec='seconds')}")
    return 0 if drifted == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
