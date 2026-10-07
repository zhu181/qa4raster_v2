"""Build a station x feature table for panel 5 from ISMN static variables.

Panel 5's feature list was fixed in an interview before anyone opened the
data, and three of the specified features are not on disk:

    clay / silt / sand / organic carbon   PRESENT  (HWSD, below)
    NDVI (MOD13A2061)                    ABSENT   no file on F:
    temperature + precipitation (ERA5-Land)  ABSENT   no file on F:
    roughness_trans (log10(roughness-1)) ABSENT   no file on F:

So this builds what exists rather than what was hoped for, and the panel
states the gap. What is here is good: the Harmonized World Soil Database
v1.1 at 30 arc-second resolution, with a named provider (IIASA) and a
recorded resolution, joined per station.

**Source.** `F:/DATA/Data_separate_files_header_*/<network>/<station>/
<net>_<net>_<station>_static_variables.csv`, 3 267 files.

Two file flavours share the name. 3 231 start with a `quantity_name` header
row; 36 are ESA CCI land-cover files whose first line is already data, so
`read_csv` would raise on them. Both are handled.

**Sentinels, which are the real hazard here.** The files carry `-99.90` as
a fill value for depth, and the value columns contain physical
impossibilities that are not sentinels and would poison a model if left
in: organic carbon reaches 7 000 %, clay goes to -0.01, saturation to 3.82.
Every feature is therefore range-filtered against physical bounds rather
than trusted, and how many rows that removed is reported -- a silently
truncated feature table would change the panel's conclusions.

**Depth.** HWSD entries are per depth band. The standard band is
0.00-0.30 m, which is the one that matches a satellite L-band footprint's
sensing depth; the shallowest valid band is used per station and which
band was used is counted.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(r"F:\DATA\Data_separate_files_header_19500101_20250801_12406_UABm_20250801")
OUT = Path(__file__).resolve().parents[1] / "outputs" / "ismn_station_features.csv"
HEADER = "quantity_name;unit;depth_from[m];depth_to[m];value"

#: Depth fill value used by ISMN for "no depth recorded".
DEPTH_SENTINEL = -99.90

#: Physical bounds. A value outside these is not a measurement, whatever
#: the file says. Organic carbon is the worst offender at 7 000 %.
BOUNDS = {
    "clay fraction": (0.0, 100.0),
    "sand fraction": (0.0, 100.0),
    "silt fraction": (0.0, 100.0),
    "organic carbon": (0.0, 100.0),
    "saturation": (0.0, 1.0),
    "permanent wilting point": (0.0, 1.0),
    "field capacity": (0.0, 1.0),
    "bulk density": (0.3, 2.5),
}

SOIL = list(BOUNDS)


def parse_static() -> pd.DataFrame:
    rows = []
    paths = sorted(ROOT.rglob("*_static_variables.csv"))
    headered = 0
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as fh:
            first = fh.readline()
        if first.startswith("quantity_name"):
            headered += 1
            df = pd.read_csv(path, sep=";", low_memory=False)
        else:
            df = pd.read_csv(path, sep=";", header=None, names=HEADER.split(";"), low_memory=False)
        if df.empty or "quantity_name" not in df.columns:
            continue
        df = df[df["quantity_name"].astype(str).str.strip().isin(SOIL)]
        if df.empty:
            continue
        df = df.assign(
            station_id=_station_id(path),
            network_id=path.parent.parent.name,
            value_num=pd.to_numeric(df["value"], errors="coerce"),
            depth_from=pd.to_numeric(df["depth_from[m]"], errors="coerce"),
            depth_to=pd.to_numeric(df["depth_to[m]"], errors="coerce"),
        )
        rows.append(
            df[["station_id", "network_id", "quantity_name", "value_num", "depth_from", "depth_to"]]
        )
    print(f"  files read: {len(paths):,} ({headered:,} with a header row)")
    return pd.concat(rows, ignore_index=True)


def _station_id(path: Path) -> str:
    """`<net>_<network>_<station>_static_variables.csv` -> station."""
    stem = path.name
    for marker in ("_static_variables.csv", ".csv"):
        if stem.endswith(marker):
            stem = stem[: -len(marker)]
    parts = stem.split("_")
    # <network>_<network>_<station>... -- station is the third field.
    return parts[2] if len(parts) >= 3 else stem


def main() -> int:
    print("reading ISMN static variables ...")
    raw = parse_static()
    print(f"  soil rows: {len(raw):,}  stations: {raw['station_id'].nunique():,}")

    # The depth fill value would otherwise become the shallowest "valid"
    # band and win every station's selection.
    bad_depth = int((raw["depth_from"] <= DEPTH_SENTINEL).sum())
    raw = raw[raw["depth_from"] > DEPTH_SENTINEL].copy()
    print(f"  rows dropped for depth sentinel ({DEPTH_SENTINEL}): {bad_depth:,}")

    kept = []
    for name, (lo, hi) in BOUNDS.items():
        block = raw[raw["quantity_name"] == name]
        n_total = len(block)
        n_bad = int((~block["value_num"].between(lo, hi)).sum())
        block = block[block["value_num"].between(lo, hi)]
        kept.append(block.assign(feature=name))
        print(
            f"  {name:26s} n={n_total:>6,}  outside [{lo:g}, {hi:g}]: "
            f"{n_bad:>5,} ({100 * n_bad / max(n_total, 1):.1f}%) "
            f"-> kept {len(block):,}"
        )

    long = pd.concat(kept, ignore_index=True)
    print(
        f"\n  after cleaning: {len(long):,} rows across {long['station_id'].nunique():,} stations"
    )

    # Shallowest valid depth per station x feature: the 0.00-0.30 m band
    # where present, else the next one down.
    long = long.sort_values(["station_id", "feature", "depth_from"])
    chosen = long.groupby(["station_id", "feature"], as_index=False).first()
    bands = chosen["depth_from"].round(3).value_counts().head(6).to_dict()
    print("  depth bands chosen: " + ", ".join(f"{k:g} m x{v:,}" for k, v in bands.items()))

    wide = chosen.pivot_table(
        index="station_id", columns="feature", values="value_num", aggfunc="first"
    )
    networks = raw.groupby("station_id")["network_id"].first()
    wide = wide.join(networks)
    wide.index.name = "station_id"
    wide = wide.reset_index()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wide.to_csv(OUT, index=False)
    print(f"\n  feature table: {len(wide):,} stations x {wide.shape[1] - 2} features")
    print(f"  wrote {OUT}")

    complete = wide[list(SOIL)].notna().all(axis=1)
    print(
        f"  stations with all {len(SOIL)} soil features: "
        f"{int(complete.sum()):,} ({100 * complete.mean():.1f}%)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
