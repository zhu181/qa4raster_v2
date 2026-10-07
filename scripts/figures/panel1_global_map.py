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

**What the data supports.** The five `ismn_vs_nsmc_smap_*_qa.zarr` stores
are point-reference results -- 8 079 ISMN sensor rows at 56 stations,
which cannot make a global map. Satellite-vs-satellite land-pixel stores
are `sat_pairwise_<Y>_qa.zarr`, one per year, written by
`scripts/run_sat_pairwise_2017_2021.py`. A `sat_pairwise_<Y>w<WW>` store
is a single week and is used only for a year with no full-year store.

**Why the window length decided whether this panel means anything.**
A per-pixel r from seven points has a sampling sd of 1/sqrt(n-3) = 0.50.
Over `sat_pairwise_2017_seasonal_jan` the observed r across scorable
pixels had sd 0.377 -- 0.75x the null, so at a week the map's spread is
indistinguishable from noise. Over a full year the null sd falls to
0.053 while the observed sd is 0.175, a ratio of 3.33, and no single
true correlation explains the quantiles -- which is the evidence that
the true correlation genuinely varies from pixel to pixel. Same metric,
same code, opposite conclusions, purely because of the window.

**The +0.350 this panel was first built on was the wrong column.** An
earlier version compared the full year against the legacy
`sat_pairwise_2017w01` store, and that store's `pairwise_cmp0_*` is NSMC
vs **FY-3C**, not NSMC vs SMAP: its config lists fy3c first and smap
second. NSMC vs SMAP over the identical 2017-01-01..07 window is
**+0.896** on 8 711 scorable pixels, not +0.350 on 1 162 091, and
`seasonal_trace.py` shows +0.896 is the *highest* of four seasonal
windows rather than the lowest. The seasonal weakness this docstring
used to describe was a comparison-index error, not a season.

The +0.864 over the year and the +0.896 over a January week are the
same quantity within the noise of both, and the figure uses the year.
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

#: Two store shapes, same metric. `sat_pairwise_<Y>_qa` covers the full
#: year; `sat_pairwise_<Y>w<WW>` is a single week, built as the
#: adversarial regression test. The long window is what makes this panel
#: readable (see `check_correlation_noise.py`), so a weekly store is used
#: only for a year that has no full-year one.
FULL_YEAR_RE = re.compile(r"^sat_pairwise_(\d{4})_qa$")
WEEK_RE = re.compile(r"^sat_pairwise_(\d{4})w(\d{2})$")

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


def available_windows() -> list[tuple[str, str, int]]:
    """Every satellite-vs-satellite window on disk, as (key, stem, days).

    A full-year store supersedes that year's weekly one. The two cannot be
    pooled: the median would give one January week the same weight as 365
    days, and the weekly store is a deliberately harsh winter slice, so it
    would drag the map toward a condition that is not annual.
    """
    stems = {d.name.removesuffix(".zarr") for d in RESULTS.iterdir() if d.is_dir()}
    full_years = {m.group(1) for m in (FULL_YEAR_RE.match(s) for s in stems) if m}

    out = []
    for stem in sorted(stems):
        m = FULL_YEAR_RE.match(stem)
        if m:
            year = int(m.group(1))
            out.append((str(year), stem, 366 if year % 4 == 0 else 365))
            continue
        m = WEEK_RE.match(stem)
        if m and m.group(1) not in full_years:
            out.append((f"{m.group(1)}w{m.group(2)}", stem, 7))
    return out


def load_window(stem: str) -> dict[str, np.ndarray]:
    import zarr

    path = RESULTS / f"{stem}.zarr"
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

    covered = available_windows()
    print(
        "satellite-vs-satellite windows found: "
        + ", ".join(f"{key} ({days}d)" for key, _, days in covered)
    )
    total_days = sum(days for _, _, days in covered)
    years = sorted({int(key) for key, _, _ in covered})
    if (years[0], years[-1]) != REQUESTED:
        print(
            f"\nNOTE: the figure spec asks for {REQUESTED[0]}-{REQUESTED[1]}; "
            f"stores cover {years[0]}-{years[-1]} ({total_days} days).\n"
            "      The figure states the window it actually covered.",
            file=sys.stderr,
        )

    parts = [load_window(stem) for _, stem, _ in covered]
    lat, lon = parts[0]["lat"], parts[0]["lon"]
    for (key, _, _), part in zip(covered, parts, strict=True):
        if not (np.array_equal(lat, part["lat"]) and np.array_equal(lon, part["lon"])):
            print(
                f"STOP: {key}'s lat/lon axis differs from the first window's.\n"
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
    print(f"\npooled over {len(parts)} window(s), {total_days} days")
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

    window = f"{years[0]}-{years[-1]} ({total_days} days)"
    if (years[0], years[-1]) != REQUESTED:
        window += f"  PARTIAL -- spec asks {REQUESTED[0]}-{REQUESTED[1]}"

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
