"""Panel 4 -- NSMC and SMAP against ISMN, grouped by ISMN metadata.

Panel 3 answers "how well does NSMC do". This one answers "where is it
doing badly", which is the question a data-quality paper actually needs
answered, because an average hides a product that fails in one regime and
is excellent everywhere else.

**Two groupings, both from the station table.** The station table is
`ismn_2010_2024.zarr/.q4r/ismn_stations.json`, with exactly 8 079 rows --
the same count as the result store. The join is positional and was
verified exact (0 latitude and 0 longitude mismatches across all 8 079
rows), so no fuzzy coordinate matching is involved and no row can be
matched to the wrong metadata.

- (a) **Depth band.** Physically the strongest expectation available:
  a shallow probe tracks what the microwave L-band sensor sees, a 20 cm
  probe sees something else. Measured here, shallow (+0.612) does beat
  deep (+0.461), which is the direction theory predicts.
- (b) **Network.** 82 of them, so most are far too small to mean
  anything. Only networks with enough *finite* results are drawn, and the
  count of what was dropped is stated.

**SNOTEL is the interesting row.** It sits at a median r of +0.110, far
below every other network, and that is not a data-quality failure: SNOTEL
is a *snow* telemetry network. Its winter "soil moisture" is largely
snow water equivalent, which a thermal-infrared retrieval has no business
matching. Networks like this are why a global median is not the whole
story, and the panel keeps them visible rather than filtering them away.

**Land cover and soil type are not here.** They live in the
`python_metadata/*.csv` files that panel 5 needs; that assembly has not
been done. This panel therefore groups by what the station table
actually carries, and says so.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import matplotlib.pyplot as plt  # noqa: E402

from next_qa4raster.analysis.figures import (  # noqa: E402
    apply_style,
    finish,
    grouped_metric_bars,
    state_the_window,
)

RESULTS = Path(r"F:\DATA\zarr\results")
STATIONS = Path(r"F:\DATA\zarr\ismn_2010_2024.zarr\.q4r\ismn_stations.json")
YEARS = (2017, 2018, 2019, 2020, 2021)
OUT = Path(r"D:\1_Sources\nsmc-paper\figures")

#: A network needs this many *finite* correlations before its median is
#: drawn. Below it the "median" is a handful of points and the bar would
#: look like evidence.
MIN_FINITE = 20
MAX_NETWORKS = 12


def load() -> pd.DataFrame:
    """Results joined to station metadata, positionally and exactly."""
    import zarr

    payload = json.loads(STATIONS.read_text(encoding="utf-8"))
    columns = payload["columns"]
    idx = {c: i for i, c in enumerate(columns)}
    meta = pd.DataFrame(
        {
            "network": [row[idx["network"]] for row in payload["rows"]],
            "sensor_type": [row[idx["sensor_type"]] for row in payload["rows"]],
            "depth_to": [float(row[idx["depth_to"]]) for row in payload["rows"]],
            "lat": [float(row[idx["lat"]]) for row in payload["rows"]],
            "lon": [float(row[idx["lon"]]) for row in payload["rows"]],
        }
    )

    frames = []
    for year in YEARS:
        path = RESULTS / f"ismn_vs_nsmc_smap_{year}_qa.zarr"
        if not path.is_dir():
            continue
        g = zarr.open_group(path, mode="r")
        block = meta.copy()
        block["year"] = year
        for cmp_idx, name in ((0, "nsmc"), (1, "smap")):
            key = f"pairwise_cmp{cmp_idx}_pearson_r"
            if key in g.array_keys():
                block[f"{name}_vs_ismn_r"] = np.asarray(g[key][:], dtype=np.float64)
        frames.append(block)
    if not frames:
        raise SystemExit(f"STOP: no shape-2 stores under {RESULTS}")
    return pd.concat(frames, ignore_index=True)


def verify_join(frame: pd.DataFrame) -> None:
    """The positional join must be exact, or every grouping below is wrong."""
    import zarr

    g = zarr.open_group(RESULTS / f"ismn_vs_nsmc_smap_{YEARS[0]}_qa.zarr", mode="r")
    # Compare against the first year's block only -- the frame stacks all
    # five years, so the metadata columns repeat once per year.
    first = frame[frame["year"] == YEARS[0]]
    res_lat = np.asarray(g["lat"][:], dtype=np.float64)
    res_lon = np.asarray(g["lon"][:], dtype=np.float64)
    meta_lat = first["lat"].to_numpy(dtype=np.float64)
    meta_lon = first["lon"].to_numpy(dtype=np.float64)
    if meta_lat.size != res_lat.size:
        raise SystemExit(
            f"STOP: station table has {meta_lat.size:,} rows for {YEARS[0]} "
            f"but the result store has {res_lat.size:,}. The positional "
            "join cannot hold."
        )
    dlat = float(np.abs(res_lat - meta_lat).max())
    dlon = float(np.abs(res_lon - meta_lon).max())
    print(f"  row-order join check: max |dlat| {dlat:.2e}, max |dlon| {dlon:.2e}")
    if dlat > 1e-6 or dlon > 1e-6:
        raise SystemExit(
            f"STOP: station table and result store disagree by up to "
            f"{max(dlat, dlon):.3e} degrees on a positional join.\n"
            "       Every grouping in this figure would be attributing results\n"
            "       to the wrong station."
        )


def depth_band(depth_to: float) -> str:
    if depth_to <= 0.05:
        return "0-5 cm"
    if depth_to <= 0.10:
        return "5-10 cm"
    return "10-20 cm"


def main() -> int:
    apply_style()
    frame = load()
    verify_join(frame)
    print(f"rows: {len(frame):,}  years: {sorted(frame['year'].unique())}")

    frame["depth_band"] = frame["depth_to"].map(depth_band)
    n_finite = int(np.isfinite(frame["nsmc_vs_ismn_r"]).sum())
    print(f"finite NSMC-vs-ISMN r: {n_finite:,} ({100 * n_finite / len(frame):.1f}%)")

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.6))

    # (a) depth band -- few enough groups to keep the frame's natural order.
    order = ["0-5 cm", "5-10 cm", "10-20 cm"]
    present = [b for b in order if (frame["depth_band"] == b).any()]
    grouped_metric_bars(
        frame,
        group_col="depth_band",
        value_cols=["nsmc_vs_ismn_r", "smap_vs_ismn_r"],
        title="(a) by sensor depth",
        ylabel="median Pearson r vs ISMN",
        labels={"nsmc_vs_ismn_r": "NSMC vs ISMN", "smap_vs_ismn_r": "SMAP vs ISMN"},
        show_iqr=True,
        ax=axes[0],
    )
    axes[0].set_xticks(range(len(present)))
    axes[0].set_xticklabels(present)
    state_the_window(
        axes[0], window="2017-2021", n_units=n_finite, unit="sensor rows", extra="whiskers = IQR"
    )

    # (b) network, ranked. Only networks with enough finite results, and
    # the number left out is stated rather than silently dropped.
    counts = frame.groupby("network")["nsmc_vs_ismn_r"].apply(lambda s: int(np.isfinite(s).sum()))
    eligible = counts[counts >= MIN_FINITE]
    dropped = int((counts < MIN_FINITE).sum())
    top = eligible.sort_values(ascending=False).head(MAX_NETWORKS).index
    sub = frame[frame["network"].isin(top)].copy()
    medians = sub.groupby("network")["nsmc_vs_ismn_r"].median()
    sub["network"] = pd.Categorical(
        sub["network"], categories=medians.sort_values().index, ordered=True
    )
    grouped_metric_bars(
        sub,
        group_col="network",
        value_cols=["nsmc_vs_ismn_r", "smap_vs_ismn_r"],
        title="(b) by ISMN network",
        ylabel="median Pearson r vs ISMN",
        labels={"nsmc_vs_ismn_r": "NSMC vs ISMN", "smap_vs_ismn_r": "SMAP vs ISMN"},
        show_iqr=True,
        ax=axes[1],
    )
    state_the_window(
        axes[1],
        window="2017-2021",
        n_units=int(eligible.sum()),
        unit="scorable rows",
        extra=f"top {len(top)} of {len(eligible)} networks >= {MIN_FINITE} "
        f"finite; {dropped} too small omitted",
    )

    finish(axes[-1], suptitle="NSMC and SMAP against ISMN by ISMN metadata, 2017-2021", bottom=0.16)

    print("\nmedian r by depth band:")
    for band in present:
        sel = frame["depth_band"] == band
        n = int(np.isfinite(frame.loc[sel, "nsmc_vs_ismn_r"]).sum())
        print(
            f"  {band:9s} n={n:>6,}  NSMC {np.nanmedian(frame.loc[sel, 'nsmc_vs_ismn_r']):+.3f}"
            f"   SMAP {np.nanmedian(frame.loc[sel, 'smap_vs_ismn_r']):+.3f}"
        )
    print(
        f"\nnetworks: {len(counts)} total, {len(eligible)} with >= {MIN_FINITE} finite, "
        f"{dropped} omitted as too small"
    )
    print("lowest and highest eligible (NSMC vs ISMN):")
    for network in list(medians.sort_values().index[:4]) + list(
        medians.sort_values(ascending=False).index[:4]
    ):
        sel = frame["network"] == network
        n = int(np.isfinite(frame.loc[sel, "nsmc_vs_ismn_r"]).sum())
        print(f"  {network:16s} n={n:>5}  {np.nanmedian(frame.loc[sel, 'nsmc_vs_ismn_r']):+.3f}")

    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "panel4_nsmc_smap_vs_ismn_by_metadata.png"
    fig.savefig(out, dpi=300)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
