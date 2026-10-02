"""Campaign result inventory: shapes, years, counts, metric ranges.

Task 89's first criterion: "The result inventory is summarized: shapes,
years, pixel/sensor counts, and metric ranges."

This is the durable record, so it is written to run unattended over
every result store rather than assembled by hand from terminal output.
Hand-assembling a table of 37 stores is exactly how a number ends up
wrong, and one already did (a 32/37 miscount, corrected in Task 88).

Three things it has to get right that a naive read would not:

* **Shape 2 has two comparison groups.** `ismn_vs_nsmc_smap_<year>`
  pairs one ISMN reference against *two* comparisons (nsmc and smap),
  so it carries `pairwise_cmp0_*` and `pairwise_cmp1_*`. Reporting only
  cmp0 would silently present NSMC's numbers as if they were the shape's.
* **Shape 3 is a different metric family.** The satellite x satellite
  run emits tcol, not the pairwise set, so it cannot share a table with
  shapes 1, 2 and 4.
* **Counts are per group, not per store.** A store with two groups has
  two station populations, and reporting the store's row count as if it
  were one population overstates what was compared.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path("F:/DATA/zarr/results")
ISMN = Path("F:/DATA/zarr/ismn_2010_2024.zarr")
ISMN_COSMOS = Path("F:/DATA/zarr/ismn_cosmos.zarr")
PAIRWISE = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]
TCOL = ["snr", "beta", "err_std"]

# shape -> (result glob, what each pairwise_cmp index is)
GROUPS = {
    "1 NSMC vs ISMN": ("nsmc_vs_ismn_20*.zarr", {0: "nsmc"}),
    "2 NSMN/SMAP vs ISMN": ("ismn_vs_nsmc_smap_20*.zarr", {0: "nsmc", 1: "smap"}),
    "3 SMAP vs FY-3B": ("smap_fy3b_vs_ismn.zarr", {}),
    "4 FY-3B vs ISMN": ("fy3b_vs_ismn_20*.zarr", {0: "fy3b"}),
    "4 FY-3C vs ISMN": ("fy3c_vs_ismn_20*.zarr", {0: "fy3c"}),
    "4 FY-3D vs ISMN": ("fy3d_vs_ismn_20*.zarr", {0: "fy3d"}),
}


def sidecar(path: Path) -> dict:
    side = json.loads((path / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    ci = {c: i for i, c in enumerate(side["columns"])}
    rows = side["rows"]
    return {
        "network": np.asarray([r[ci["network"]] for r in rows]),
        "sensor": np.asarray([r[ci["sensor_type"]] for r in rows]),
    }


def pick_sidecar(n_rows: int, cache: dict) -> tuple[str, dict]:
    """Choose the sidecar whose row count matches the result store.

    Not a convenience. Shape 3 is a satellite x satellite run against
    the **COSMOS** reference (56 stations), while shapes 1, 2 and 4 use
    the all-networks reference (8079). Assuming one sidecar for the
    whole campaign would either crash on shape 3 or, worse, silently
    mislabel its 56 COSMOS stations as rows of the 8079-station store.
    Selecting by row count and refusing when nothing matches is the
    honest version; the caller reports sensor counts only when a
    sidecar was actually identified.
    """
    for name, path in (
        ("ismn_2010_2024", ISMN),
        ("ismn_cosmos", ISMN_COSMOS),
    ):
        if name not in cache:
            cache[name] = sidecar(path)
        if cache[name]["network"].shape[0] == n_rows:
            return name, cache[name]
    raise ValueError(
        f"{n_rows} rows matches no known ISMN sidecar "
        f"({ISMN.name}, {ISMN_COSMOS.name}) -- inspect the store rather than guess"
    )


def stats(v: np.ndarray) -> str:
    v = v[np.isfinite(v)]
    if v.size == 0:
        return "--"
    return f"{v.min():+.4f} {np.median(v):+.4f} {v.max():+.4f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    cache: dict = {}
    out: dict = {"shapes": {}}

    for shape, (pat, groups) in GROUPS.items():
        stores = sorted(RESULTS.glob(pat))
        if not stores:
            continue
        print(f"\n{'=' * 96}\n{shape}  ({len(stores)} store(s))")
        if groups:
            hdr = (
                f"{'store':<26}{'grp':>5}{'reference':>20}{'stations':>10}{'nets':>6}{'sensors':>9}"
                + "".join(f"{m:>26}" for m in PAIRWISE)
            )
            print(hdr)
            print("-" * len(hdr))
            print(
                f"{'':<26}{'':>5}{'':>20}{'':>10}{'':>6}{'':>9}"
                + "".join(f"{'min med max':>26}" for _ in PAIRWISE)
            )
        else:
            hdr = (
                f"{'store':<26}{'reference':>20}{'stations':>10}"
                + "".join(f"{m:>26}" for m in TCOL)
            )
            print(hdr)
            print("-" * len(hdr))
            print(f"{'':<26}{'':>20}{'':>10}" + "".join(f"{'min med max':>26}" for _ in TCOL))

        rows_out = []
        for p in stores:
            g = zarr.open(str(p), mode="r")
            keys = set(g.array_keys())
            gpi = np.asarray(g["gpi"][:])
            # The result rows are in the sidecar's own order -- established
            # by row count, not assumed. Task 85 got the join wrong by
            # treating gpi as an index and silently dropping one of each
            # shared pixel pair.
            ref_name, side = pick_sidecar(gpi.shape[0], cache)
            pos = np.arange(gpi.shape[0])
            if groups:
                for idx, label in sorted(groups.items()):
                    m = {}
                    for k in PAIRWISE:
                        key = f"pairwise_cmp{idx}_{k}"
                        if key in keys:
                            m[k] = np.asarray(g[key][:])
                    if not m:
                        continue
                    ok = np.isfinite(np.vstack(list(m.values()))).any(axis=0)
                    sc = np.zeros(len(side["network"]), bool)
                    sc[pos] = ok
                    line = (
                        f"{p.name:<26}{label:>5}{ref_name:>20}{int(ok.sum()):>10}"
                        f"{len(set(side['network'][sc])):>6}"
                        f"{len(set(side['sensor'][sc])):>9}"
                    )
                    for k in PAIRWISE:
                        line += f"{stats(m[k][ok]) if k in m else '--':>26}"
                    print(line)
                    rows_out.append(
                        {
                            "store": p.name,
                            "group": label,
                            "reference": ref_name,
                            "stations": int(ok.sum()),
                            "networks": len(set(side["network"][sc])),
                            "sensors": len(set(side["sensor"][sc])),
                            "metrics": {k: stats(m[k][ok]) for k in PAIRWISE if k in m},
                        }
                    )
            else:
                # tcol is emitted as (n_stations, n_groups): the
                # satellite x satellite run has 3 comparison groups, not
                # a scalar per station. Stats are over the flattened
                # array, and the group count is reported so a reader
                # knows the n behind them.
                m = {k: np.asarray(g[f"tcol_{k}"][:]) for k in TCOL if f"tcol_{k}" in keys}
                ngroups = m[next(iter(m))].shape[1] if m[next(iter(m))].ndim == 2 else 1
                # Scorability is per STATION, so collapse the group axis
                # first; flattening first would ask which of 168
                # station-group cells is scorable and mis-shape the mask.
                per_station = np.vstack(
                    [v.any(axis=1) if v.ndim == 2 else np.isfinite(v) for v in m.values()]
                )
                ok = per_station.any(axis=0)
                flat = {k: v.ravel() for k, v in m.items()}
                sc = np.zeros(len(side["network"]), bool)
                sc[pos] = ok
                line = f"{p.name:<26}{ref_name:>20}{int(ok.sum()):>10}"
                for k in TCOL:
                    line += f"{stats(flat[k]) if k in flat else '--':>26}"
                print(line)
                rows_out.append(
                    {
                        "store": p.name,
                        "group": f"tcol x{ngroups}",
                        "reference": ref_name,
                        "stations": int(ok.sum()),
                        "networks": len(set(side["network"][sc])),
                        "sensors": len(set(side["sensor"][sc])),
                        "metrics": {k: stats(flat[k]) for k in TCOL if k in flat},
                    }
                )
        out["shapes"][shape] = rows_out

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
