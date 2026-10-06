"""Panel 1 -- a global map of NSMC against SMAP, 2017-2021.

The first figure, and the simplest, so it is the one that proves the
pipeline end to end: reader -> metric -> primitive -> file.

**What it shows.** A satellite-vs-satellite comparison has no ground
truth, so the question is not "who is right" but "where do the two
disagree". This is a map of the disagreement: the NSMC/SMAP difference at
every M09 land pixel, pooled over 2017-2021, so the figure answers
"where does the NSMC-from-SMAP product misbehave" rather than "what is
the correlation".

**Why the NSMC-from-SMAP product.** The paper's subject is NSMC data
quality. NSMC here is the SMAP algorithm run on FY-3/FY-4 thermal
observations, so comparing it to SMAP is comparing one retrieval to
another over the same land pixels -- the only ground-referenced
comparison in the set, and the one that can be mapped at full resolution
without a station network.

**Window 2017-2021**, per the figure spec. That is bounded by the
metadata horizon (ERA5-Land and MODIS NDVI both end in 2020), not by
NSMC: the product exists for 2002-2024. The figure says so on its face,
because a reader who assumed 2002-2024 would misread what is shown.

**No metadata, no random forest.** Those are panels 4 and 5.

**What the data supports today.** The only satellite-vs-satellite result
store is `sat_pairwise_2017w01.zarr` -- the right *shape* (1 608 531 land
pixels, per-pixel bias / rmsd / pearson_r) but a single week. The five
`ismn_vs_nsmc_smap_*_qa.zarr` stores are point-reference results: 8 079
ISMN sensor rows at 56 stations, which cannot make a global map. So this
script pools whatever satellite-vs-satellite windows exist and **states
the window it actually covered on the figure**, rather than labelling a
week of data as five years.

**Why one week cannot be read as a map.** `check_correlation_noise.py`
measures it: 2017w01 is seven days, and a per-pixel Pearson r from seven
points has a sampling sd of 1/sqrt(n-3) = 0.50. The observed r across
1 153 602 scorable pixels has sd 0.458 and quantiles that match a
simulated **true r of about 0.25-0.30** (SSE 0.028, against 0.502 for a
true r of zero). So the agreement signal is real but modest, the
observed median of +0.350 overstates it, and the map's spatial texture is
almost entirely sampling noise.

That is why the panel is not finished rather than merely re-scaled. The
uRMSD mapped here does not suffer the correlation's sign flips, but it is
built from the same seven days and one-pair pixels still collapse to
zero, so its geography is not trustworthy either until the window is
long. A 2017-2021 run takes r's sampling sd from 0.50 to 0.023.
"""

from __future__ import annotations

import re
import sys
import warnings
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from next_qa4raster.analysis.figures import (  # noqa: E402
    apply_style,
    state_the_window,
    value_map,
)

RESULTS = Path(r"F:\DATA\zarr\results")
REQUESTED = (2017, 2021)
OUT = Path(r"D:\1_Sources\nsmc-paper\figures")

#: Satellite-vs-satellite stores, named `sat_pairwise_<YYYY>w<WW>`. The
#: metric is named rather than positional: an index that silently means a
#: different dataset is the exact failure that would make this figure
#: wrong without looking wrong.
STORE_RE = re.compile(r"^sat_pairwise_(\d{4})w(\d{2})$")

#: uRMSD rather than RMSD. RMSD includes the bias component, so a region
#: where NSMC is consistently offset reads as error even though the
#: disagreement is constant and correctable; uRMSD isolates the random
#: part, which is what a data-quality map is about. `nrmsd` would be the
#: better-behaved choice (dimensionless, so wet and dry regions are
#: comparable), but the satellite-vs-satellite stores do not carry it --
#: only the 13-metric shape-2 point-reference stores do. When the
#: satellite path is run over 2017-2021 this should switch to `nrmsd`.
METRIC = "pairwise_cmp0_ubrmsd"

#: A pixel is mapped only if this is defined. `pearson_r` needs at least
#: two valid pairs; `uRMSD` does not, so a pixel with exactly one pair
#: gets `uRMSD == 0.0` — "perfect agreement" — while its correlation is
#: undefined. Measured on the 2017w01 store: all 5 166 zero-uRMSD pixels
#: are exactly the ones whose `pearson_r` is NaN. Plotting them would
#: paint the *lowest* error colour on 0.4% of the map for pixels that
#: are simply undersampled, which is the most misleading thing this
#: figure could do.
SCORABILITY = "pairwise_cmp0_pearson_r"


def available_windows() -> list[tuple[int, int]]:
    """Every satellite-vs-satellite window that exists on disk."""
    out = []
    for d in sorted(RESULTS.iterdir()):
        if not d.is_dir():
            continue
        # The stores are directories named `<stem>.zarr`; match the stem.
        m = STORE_RE.match(d.name.removesuffix(".zarr"))
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return out


def load_window(year: int, week: int) -> dict[str, np.ndarray]:
    import zarr

    path = RESULTS / f"sat_pairwise_{year}w{week:02d}.zarr"
    group = zarr.open_group(path, mode="r")
    if METRIC not in group.array_keys():
        raise KeyError(f"{path.name}: no {METRIC!r}. Available: {sorted(group.array_keys())}")
    value = np.asarray(group[METRIC][:], dtype=np.float64)
    if SCORABILITY not in group.array_keys():
        raise KeyError(
            f"{path.name}: no {SCORABILITY!r}, so pixels cannot be screened for "
            f"scorability. Available: {sorted(group.array_keys())}"
        )
    scorable = np.isfinite(np.asarray(group[SCORABILITY][:], dtype=np.float64))
    return {
        "value": value,
        "scorable": scorable,
        "lat": np.asarray(group["lat"][:], dtype=np.float64),
        "lon": np.asarray(group["lon"][:], dtype=np.float64),
    }


def main() -> int:
    apply_style()

    windows = available_windows()
    if not windows:
        print(
            f"STOP: no satellite-vs-satellite result store under {RESULTS}.\n"
            "       The ismn_vs_nsmc_smap_*_qa.zarr stores are point-reference\n"
            "       results (8 079 ISMN sensor rows) and cannot make a global map.\n"
            "       This panel needs a satellite-vs-satellite validation run.",
            file=sys.stderr,
        )
        return 1

    covered = sorted(windows)
    print(f"satellite-vs-satellite windows found: {[f'{y}w{w:02d}' for y, w in covered]}")
    if covered[-1][0] < REQUESTED[1]:
        print(
            f"\nNOTE: the figure spec asks for {REQUESTED[0]}-{REQUESTED[1]}. "
            f"Only {covered[0][0]}w{covered[0][1]:02d} exists so far.\n"
            "      The figure will state the window it actually covers, and the\n"
            "      run over 2017-2021 is still outstanding.",
            file=sys.stderr,
        )

    parts = [load_window(y, w) for y, w in covered]
    lat, lon = parts[0]["lat"], parts[0]["lon"]
    for (y, w), part in zip(covered, parts, strict=True):
        if not (np.array_equal(lat, part["lat"]) and np.array_equal(lon, part["lon"])):
            print(
                f"STOP: {y}w{w:02d}'s lat/lon axis differs from the first window's.\n"
                "      Pooling would compare different pixels under one colour scale.",
                file=sys.stderr,
            )
            return 1

    # Median across windows, so a single bad week cannot own the map.
    # A NaN in means a NaN out, which is what we want, but numpy warns
    # about the all-NaN slices it necessarily produces on the way there.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        warnings.filterwarnings("ignore", message="Mean of empty slice")
        pooled = np.nanmedian(np.stack([p["value"] for p in parts], axis=0), axis=0)
        scorable = np.logical_and.reduce([p["scorable"] for p in parts])

    masked = pooled.copy()
    masked[~scorable] = np.nan
    finite = np.isfinite(masked)
    n_finite = int(finite.sum())
    if n_finite == 0:
        print("STOP: no pixel is scorable in any window.", file=sys.stderr)
        return 1

    vals = masked[finite]
    lim = float(np.percentile(vals, 99))
    n_land = int(masked.size)
    print(f"\npooled over {len(parts)} window(s)")
    print(f"  M09 land pixels         : {n_land:,}")
    print(f"  mapped (scorable)       : {n_finite:,} ({100 * n_finite / n_land:.1f}%)")
    print(
        f"  excluded, too few pairs : {n_land - n_finite:,} "
        f"({100 * (n_land - n_finite) / n_land:.1f}%)"
    )
    print(
        f"  {METRIC}  min {vals.min():.4f}  median {np.median(vals):.4f}  "
        f"max {vals.max():.4f}   (colour clipped at p99 = {lim:.4f})"
    )

    window = ", ".join(f"{y}w{w:02d}" for y, w in covered)
    if len(covered) == 1 and covered[0][1] == 1:
        window = f"{covered[0][0]} week 1 (ONLY; spec asks {REQUESTED[0]}-{REQUESTED[1]})"

    fig = value_map(
        lon,
        lat,
        masked,
        title="NSMC vs SMAP disagreement, M09 land pixels",
        cmap="YlOrRd",
        vmin=0.0,
        vmax=lim,
        label="uRMSD (m$^3$ m$^{-3}$)",
        mask=finite,
    )
    ax = fig.axes[0]
    state_the_window(
        ax,
        window=window,
        n_units=n_finite,
        unit="land pixels",
        extra=(
            f"{100 * (n_land - n_finite) / n_land:.0f}% of M09 land omitted: too few valid pairs"
        ),
    )
    fig.subplots_adjust(left=0.06, right=0.90, top=0.86, bottom=0.10)

    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "panel1_nsmc_vs_smap_global.png"
    fig.savefig(out, dpi=300)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
