"""Panel 5 -- what explains NSMC's disagreement with ISMN, and how much.

A random forest over station soil properties, predicting the station's
median NSMC-vs-ISMN correlation, with spatially blocked cross-validation.

**Three deviations from the agreed feature list, all because the files are
not on disk.** The list was fixed in an interview before anyone opened
the data; `build_ismn_feature_table.py` reports the full inventory, and
the short version is:

    clay / silt / sand / organic carbon    PRESENT   HWSD v1.1, IIASA, 30"
    saturation                             PRESENT   HWSD v1.1
    NDVI (MOD13A2061)                     ABSENT    no file anywhere on F:
    temperature + precipitation (ERA5-Land)   ABSENT   no file anywhere on F:
    roughness_trans (log10(roughness-1))  ABSENT    no file anywhere on F:

The three absent features are the ones a soil-moisture retrieval would
most plausibly depend on -- vegetation state and climate. Their absence
is not a footnote; it bounds what this panel can conclude, and the panel
says so on its face.

**Rows are aggregated to station-year before fitting.** The result store
has 8 079 sensor rows but only ~3 100 stations, and every sensor at a
station shares that station's soil. Fitting on sensor rows would treat
~3 correlated copies of each station as independent evidence, and a
random forest would happily exploit that. So the target is the station's
median r in that year, and the sample size drops accordingly.

**Folds are spatial blocks, not random.** ISMN clusters heavily in North
America and Europe; a random split puts a station's neighbours on both
sides and lets the model interpolate rather than extrapolate. Blocks are
10 degrees, grouped into 5 folds, so a held-out block is somewhere else
entirely. Out-of-fold R2 is compared against a target-shuffled null
under the same folds, because a weak-signal model still returns a
positive R2 and the null is what tells the two apart.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from next_qa4raster.analysis.figures import (  # noqa: E402
    apply_style,
    attribution_panel,
    state_the_window,
)

RESULTS = Path(r"F:\DATA\zarr\results")
STATIONS = Path(r"F:\DATA\zarr\ismn_2010_2024.zarr\.q4r\ismn_stations.json")
FEATURES = REPO / "outputs" / "ismn_station_features.csv"
YEARS = (2017, 2018, 2019, 2020, 2021)
OUT = Path(r"D:\1_Sources\nsmc-paper\figures")

#: The features that actually exist, in the units HWSD reports them.
FEATURE_COLS = {
    "clay fraction": "clay (%)",
    "sand fraction": "sand (%)",
    "silt fraction": "silt (%)",
    "organic carbon": "organic C (%)",
    "saturation": "saturation (m3/m3)",
}
BLOCK_DEGREES = 10.0
N_FOLDS = 5
SEED = 42


def load() -> pd.DataFrame:
    import zarr

    payload = json.loads(STATIONS.read_text(encoding="utf-8"))
    idx = {c: i for i, c in enumerate(payload["columns"])}
    meta = pd.DataFrame(
        {
            "station_id": [str(row[idx["station_id"]]) for row in payload["rows"]],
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
        block["r"] = np.asarray(g["pairwise_cmp0_pearson_r"][:], dtype=np.float64)
        frames.append(block)
    rows = pd.concat(frames, ignore_index=True)

    finite = int(np.isfinite(rows["r"]).sum())
    print(f"  sensor rows {len(rows):,}   finite r {finite:,} ({100 * finite / len(rows):.1f}%)")
    rows = rows[np.isfinite(rows["r"])].copy()

    # Sensor rows are not independent: collapse to station-year.
    n_sensors = rows.groupby(["station_id", "year"]).ngroups
    agg = (
        rows.groupby(["station_id", "year"])
        .agg(r=("r", "median"), lat=("lat", "first"), lon=("lon", "first"), n_sensors=("r", "size"))
        .reset_index()
    )
    print(
        f"  collapsed to {n_sensors:,} station-years across "
        f"{agg['station_id'].nunique():,} stations"
    )
    print(f"    (median {agg['n_sensors'].median():.0f} sensors per station-year)")
    return agg


def spatial_folds(lat: np.ndarray, lon: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """5 folds of whole 10-degree blocks, so no block spans train and test."""
    blocks = np.unique(
        np.stack([np.floor(lat / BLOCK_DEGREES), np.floor(lon / BLOCK_DEGREES)], axis=1),
        axis=0,
    )
    # Deterministic spread rather than a random split of block indices, so
    # two runs of this script produce the same folds.
    order = np.lexsort((blocks[:, 1], blocks[:, 0]))
    blocks = blocks[order]
    assignment = np.arange(len(blocks)) % N_FOLDS

    keys = np.stack([np.floor(lat / BLOCK_DEGREES), np.floor(lon / BLOCK_DEGREES)], axis=1)
    fold_of = {tuple(b): int(a) for b, a in zip(blocks, assignment, strict=True)}
    row_fold = np.array([fold_of[tuple(k)] for k in keys])

    folds = []
    for f in range(N_FOLDS):
        test = np.flatnonzero(row_fold == f)
        train = np.flatnonzero(row_fold != f)
        if test.size and train.size:
            folds.append((train, test))
    return folds


def cross_val_score(estimator, X, y, folds) -> tuple[float, np.ndarray]:
    from sklearn.base import clone
    from sklearn.metrics import r2_score

    preds = np.full(y.size, np.nan)
    for train, test in folds:
        fitted = clone(estimator).fit(X[train], y[train])
        preds[test] = fitted.predict(X[test])
    ok = np.isfinite(preds)
    return float(r2_score(y[ok], preds[ok])), preds


def main() -> int:
    apply_style()
    if not FEATURES.is_file():
        raise SystemExit(
            f"STOP: {FEATURES} is missing.\n"
            "       Run scripts/build_ismn_feature_table.py first -- it also\n"
            "       reports which of the specified features exist on disk."
        )

    print("loading station-year results ...")
    agg = load()
    feat = pd.read_csv(FEATURES)
    feat["station_id"] = feat["station_id"].astype(str)
    merged = agg.merge(feat, on="station_id", how="inner")
    print(
        f"  joined to features: {len(merged):,} station-years "
        f"({merged['station_id'].nunique():,} stations)"
    )

    complete = merged.dropna(subset=list(FEATURE_COLS)).copy()
    dropped = len(merged) - len(complete)
    if complete.empty:
        raise SystemExit("STOP: no station-year has a complete feature vector.")
    print(f"  dropped for a missing feature: {dropped:,}   kept {len(complete):,}")

    X = complete[list(FEATURE_COLS)].to_numpy(dtype=np.float64)
    y = complete["r"].to_numpy(dtype=np.float64)
    names = list(FEATURE_COLS.values())
    lat = complete["lat"].to_numpy(dtype=np.float64)
    lon = complete["lon"].to_numpy(dtype=np.float64)
    folds = spatial_folds(lat, lon)
    print(
        f"  spatial blocks: {BLOCK_DEGREES:g} deg, {N_FOLDS} folds, "
        f"test sizes {[int(t.size) for _, t in folds]}"
    )

    from sklearn.ensemble import RandomForestRegressor

    model = RandomForestRegressor(
        n_estimators=500, min_samples_leaf=5, random_state=SEED, n_jobs=-1
    )

    score, _ = cross_val_score(model, X, y, folds)
    print(f"\n  out-of-fold R2, real target      : {score:+.4f}")

    # The null is the point. A forest fits *something* to any target, so a
    # positive R2 means nothing until it is compared with the same folds
    # and a target with no relationship to the features.
    rng = np.random.default_rng(SEED)
    null_scores = []
    for _ in range(20):
        permuted = y[rng.permutation(y.size)]
        null_scores.append(cross_val_score(model, X, permuted, folds)[0])
    null_scores = np.array(null_scores)
    print(
        f"  out-of-fold R2, shuffled target  : {np.median(null_scores):+.4f} "
        f"(median of {null_scores.size}; "
        f"90% of null runs <= {np.quantile(null_scores, 0.9):+.4f})"
    )
    exceed = float((null_scores >= score).mean())
    print(f"  real R2 beats {100 * (1 - exceed):.0f}% of shuffled-target runs")

    if score <= np.quantile(null_scores, 0.9):
        print(
            "\n  VERDICT: the soil features do not explain NSMC's disagreement\n"
            "  with ISMN. The R2 is inside the range a shuffled target produces.\n"
            "  That is a real result about these features, not a failure of the\n"
            "  fit -- but it also cannot be read as 'nothing explains this',\n"
            "  because the three features that plausibly would (NDVI, ERA5\n"
            "  temperature and precipitation) are absent from disk."
        )

    fig = attribution_panel(
        model,
        X,
        y,
        feature_names=names,
        title="What explains NSMC's disagreement with ISMN?",
        folds=folds,
        random_state=SEED,
        cv_label=f"{N_FOLDS}-fold spatial-blocked ({BLOCK_DEGREES:g} deg blocks)",
    )
    ax = fig.axes[0]
    state_the_window(
        ax,
        window=f"{YEARS[0]}-{YEARS[-1]}",
        n_units=len(complete),
        unit="station-years",
        extra=f"out-of-fold R² {score:+.3f} vs shuffled-target null {np.median(null_scores):+.3f}",
    )

    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "panel5_random_forest_attribution.png"
    fig.savefig(out, dpi=300, bbox_inches="tight")
    print("\n  marginal correlations with r (unblocked, for reference):")
    for i, name in enumerate(names):
        print(f"    {name:22s} {np.corrcoef(X[:, i], y)[0, 1]:+.3f}")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
