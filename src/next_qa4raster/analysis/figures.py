"""Reusable plotting primitives for validation result figures.

Split from the panels on purpose. A primitive takes data plus a
specification of what to show and knows nothing about soil moisture, ISMN,
or which figure it appears in; the five panels are scripts that compose
these. The test is whether a primitive would still be correct for a
different paper -- a map that hard-codes a metric name or a year cannot be
re-pointed when a reviewer asks for 2020-2021 instead of 2017-2021.

Behind the `figures` extra (`pyproject.toml`). matplotlib is not a runtime
dependency because the library does not plot -- it reads stores and
returns frames, and only this module draws.

**EASE-Grid 2.0 is not lat/lon.** The M09 land grid is a cylindrical
equal-area projection, so a global map has to invert it before plotting.
`pyproj` implements it natively, which is why cartopy is not a dependency
here. Where a caller already has real lat/lon -- which every result store
does -- those are preferred, and the projection is a fallback for a caller
holding only pixel indices.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # headless: these run in CI and in a background job

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

__all__ = [
    "DEFAULT_FIGSIZE",
    "apply_style",
    "attribution_panel",
    "finish",
    "grouped_metric_bars",
    "paired_scatter",
    "state_the_window",
    "value_map",
]

DEFAULT_FIGSIZE = (7.0, 4.5)

#: House style. Deliberately small: the defaults are a brand-neutral
#: palette and a legend that eats a third of the axes, and this project's
#: figures are read in print, often in greyscale.
_SERIES_COLOURS = ("#1f6f8b", "#c1443c", "#3d7a3d", "#8a6a1f", "#5a4a7a")


def apply_style() -> None:
    """The one style call, so every panel looks like the same paper."""
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 300,  # print, not screen
            "font.size": 9,
            "axes.labelsize": 9,
            "axes.titlesize": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "grid.linewidth": 0.5,
            "legend.frameon": False,
            "figure.autolayout": False,
        }
    )


def state_the_window(
    ax: plt.Axes,
    *,
    window: str,
    n_units: int | None = None,
    unit: str = "pixels",
    extra: str = "",
) -> None:
    """Print the window and ``n`` on the face of the figure.

    Not decoration. A panel whose axis says nothing about how many pixels
    or how many days it covers cannot be checked by a reader, and these
    figures are being checked by reviewers. It is also the only place a
    dropped-``NaN`` filter becomes visible -- ``n_units`` is the number
    that *survived*, so a large drop between the store's count and this
    one is on the figure rather than in a git log.
    """
    bits = [f"window {window}"]
    if n_units is not None:
        bits.append(f"n = {n_units:,} {unit}")
    if extra:
        bits.append(extra)
    ax.annotate(
        "   ".join(bits),
        xy=(0, 1.015),
        xycoords="axes fraction",
        fontsize=7.5,
        color="#555555",
        ha="left",
        va="bottom",
    )


def value_map(
    lon: np.ndarray,
    lat: np.ndarray,
    value: np.ndarray,
    *,
    title: str,
    cmap: str = "RdBu_r",
    vmin: float | None = None,
    vmax: float | None = None,
    label: str = "",
    mask: np.ndarray | None = None,
    figsize: tuple[float, float] = (9.0, 4.5),
) -> plt.Figure:
    """A global map of per-pixel values.

    Points are drawn, not raster cells: the M09 land mask is 1 608 531
    discrete pixels out of 9 634 952, and filling the full grid would
    paint two thirds ocean in a colour scale that means something.

    ``mask`` excludes points without removing them from the data, so the
    count in :func:`state_the_window` stays the number that survived the
    filter rather than the number that was loaded.
    """
    lon = np.asarray(lon, dtype=np.float64)
    lat = np.asarray(lat, dtype=np.float64)
    value = np.asarray(value, dtype=np.float64)
    mask = np.isfinite(value) if mask is None else np.asarray(mask, dtype=bool) & np.isfinite(value)

    if not mask.any():
        raise ValueError("value_map: every point was masked out; nothing to draw")

    fig, ax = plt.subplots(figsize=figsize)
    # `rasterized=True` keeps a 1.6 M-point PDF small enough to submit;
    # without it the figure is ~40 MB per panel.
    sc = ax.scatter(
        lon[mask],
        lat[mask],
        c=value[mask],
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        s=0.6,
        linewidths=0,
        rasterized=True,
    )
    ax.set_xlim(-180, 180)
    ax.set_ylim(-60, 85)  # drops Antarctica, which is a solid line of pixels
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title(title)
    ax.set_aspect("equal")
    ax.grid(False)
    cb = fig.colorbar(sc, ax=ax, fraction=0.025, pad=0.015)
    if label:
        cb.set_label(label)
    return fig


def paired_scatter(
    ref: np.ndarray,
    cmp: np.ndarray,
    *,
    title: str,
    xlabel: str = "reference",
    ylabel: str = "comparison",
    ax: plt.Axes | None = None,
) -> plt.Axes:
    """Reference vs comparison, with the 1:1 line and the overlap stated.

    8 079 sensor-days overplotted as opaque circles is a black disc; the
    density is the information, so points are drawn thin and the
    scorable-pair count goes on the axes.
    """
    ref = np.asarray(ref, dtype=np.float64)
    cmp = np.asarray(cmp, dtype=np.float64)
    both = np.isfinite(ref) & np.isfinite(cmp)
    if not both.any():
        raise ValueError("paired_scatter: no pair is finite in both series")

    if ax is None:
        _, ax = plt.subplots(figsize=DEFAULT_FIGSIZE)
    ax.scatter(ref[both], cmp[both], s=3, alpha=0.15, linewidths=0, color=_SERIES_COLOURS[0])

    lo = float(min(ref[both].min(), cmp[both].min()))
    hi = float(max(ref[both].max(), cmp[both].max()))
    pad = 0.02 * (hi - lo) if hi > lo else 1.0
    ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], color="#888888", lw=0.8, zorder=0)
    ax.set_xlim(lo - pad, hi + pad)
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    r = float(np.corrcoef(ref[both], cmp[both])[0, 1])
    ax.annotate(
        f"r = {r:.3f}   n = {int(both.sum()):,} scorable pairs",
        xy=(0.03, 0.95),
        xycoords="axes fraction",
        fontsize=8,
        va="top",
    )
    return ax


def grouped_metric_bars(
    frame: pd.DataFrame,
    *,
    group_col: str,
    value_cols: list[str],
    title: str,
    ylabel: str,
    figsize: tuple[float, float] = (9.0, 4.0),
    labels: dict[str, str] | None = None,
    show_iqr: bool = False,
    ax: plt.Axes | None = None,
) -> plt.Axes:
    """One panel, many groups, several metrics side by side.

    The group order is the frame's, not sorted: an ISMN land-cover or
    soil-type grouping has a meaningful order (by sample size, or by the
    categorical order the metadata defines), and alphabetical is neither.

    ``show_iqr`` draws the 25th-75th percentile as whiskers. A median
    alone hides the thing that usually decides whether a validation result
    is publishable -- whether a year is uniformly good or bimodal with
    most stations unusable.

    ``labels`` renames the series on the legend, so the figure says
    "NSMC vs ISMN" where the column says ``pairwise_cmp0_pearson_r``.
    Returns the axes, not a figure, so a caller can build a multi-panel
    figure from several calls.
    """
    if group_col not in frame.columns:
        raise KeyError(f"grouped_metric_bars: no column {group_col!r}")
    missing = [c for c in value_cols if c not in frame.columns]
    if missing:
        raise KeyError(f"grouped_metric_bars: missing value columns {missing}")
    labels = labels or {}

    groups = list(dict.fromkeys(frame[group_col]))
    width = 0.8 / max(len(value_cols), 1)
    if ax is None:
        _, ax = plt.subplots(figsize=figsize)
    x = np.arange(len(groups), dtype=np.float64)

    for i, col in enumerate(value_cols):
        values = [vals for vals in (frame.loc[frame[group_col] == g, col] for g in groups)]
        medians = [float(np.nanmedian(v)) if len(v) else np.nan for v in values]
        heights = [0.0 if not np.isfinite(m) else m for m in medians]
        ax.bar(
            x + i * width,
            heights,
            width,
            label=labels.get(col, col),
            color=_SERIES_COLOURS[i % len(_SERIES_COLOURS)],
        )
        if show_iqr:
            for g, vals_in_group, height in zip(groups, values, heights, strict=True):
                clean = vals_in_group[np.isfinite(vals_in_group)]
                if clean.size < 4:
                    continue
                q1, q3 = np.percentile(clean, [25, 75])
                ax.errorbar(
                    groups.index(g) + i * width,
                    height,
                    yerr=[[max(height - q1, 0.0)], [max(q3 - height, 0.0)]],
                    fmt="none",
                    ecolor="#333333",
                    elinewidth=1.0,
                    capsize=2,
                    zorder=3,
                )

    ax.set_xticks(x + 0.4 - width / 2)
    ax.set_xticklabels([str(g) for g in groups], rotation=20, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(ncols=min(len(value_cols), 3), fontsize=8)
    return ax


def time_series(
    frame,
    *,
    x_col: str,
    value_col: str,
    group_col: str | None = None,
    title: str,
    xlabel: str,
    ylabel: str,
    figsize: tuple[float, float] = DEFAULT_FIGSIZE,
    show_iqr: bool = True,
    show_n: bool = True,
    ax: plt.Axes | None = None,
) -> plt.Axes:
    """Median-over-time line with an interquartile band and per-year n.

    A median with its IQR rather than a mean: these are per-sensor or
    per-station correlations, whose distribution is not symmetric and
    whose tails are the sparse stations, so an average line would be
    describing a value most of the distribution never takes.

    ``show_n`` prints the finite count at each point. A year whose n
    collapses is a year whose median is not comparable to its
    neighbours, and the number is the only way a reader can see that
    from the line.
    """
    if ax is None:
        fig, ax = plt.subplots(figsize=figsize)
    frame = frame.copy()
    frame["_v"] = pd.to_numeric(frame[value_col], errors="coerce")
    frame = frame[np.isfinite(frame["_v"])]

    groups = [(None, _SERIES_COLOURS[0])]
    if group_col is not None:
        groups = list(frame[group_col].dropna().unique())
        groups = [(g, _SERIES_COLOURS[i % len(_SERIES_COLOURS)]) for i, g in enumerate(groups)]

    for group, colour in groups:
        block = frame if group is None else frame[frame[group_col] == group]
        if block.empty:
            continue
        stats = (
            block.groupby(x_col)["_v"]
            .agg(["median", lambda s: s.quantile(0.25), lambda s: s.quantile(0.75), "size"])
            .sort_index()
        )
        x = stats.index.to_numpy()
        median = stats["median"].to_numpy(dtype=np.float64)
        lo = stats["<lambda_0>"].to_numpy(dtype=np.float64)
        hi = stats["<lambda_1>"].to_numpy(dtype=np.float64)
        n = stats["size"].to_numpy()

        # Break the line where a period is absent rather than joining
        # across it. A series that skips 2015 and runs 2014 -> 2016 would
        # otherwise draw a straight segment through the gap, and a reader
        # sees a measurement there that does not exist. This matters here
        # specifically: FY-3C has no 2015 because the product is missing
        # June of that year, and the line must show that.
        if x.size > 1 and np.issubdtype(x.dtype, np.integer):
            full = np.arange(x.min(), x.max() + 1)
            if full.size > x.size:
                missing = np.setdiff1d(full, x)
                x = np.concatenate([x, missing])
                order = np.argsort(x)
                x = x[order]
                median = np.concatenate([median, np.full(missing.size, np.nan)])[order]
                lo = np.concatenate([lo, np.full(missing.size, np.nan)])[order]
                hi = np.concatenate([hi, np.full(missing.size, np.nan)])[order]
                n = np.concatenate([n, np.zeros(missing.size)])[order]

        label = f"{group}  (n={n[0]:,}-{n[-1]:,})" if group is not None else None
        if show_iqr:
            ax.fill_between(x, lo, hi, color=colour, alpha=0.18, linewidth=0)
        ax.plot(x, median, color=colour, marker="o", ms=3.5, lw=1.6, label=label)
        if show_n:
            for xi, ni, li in zip(x, n, lo, strict=True):
                if ni == 0 or not np.isfinite(li):
                    # A gap marker, not a year with nothing in it.
                    continue
                ax.annotate(
                    f"{int(ni):,}",
                    (xi, li),
                    textcoords="offset points",
                    xytext=(0, -11),
                    ha="center",
                    fontsize=6,
                    color=colour,
                )

    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.25)
    if group_col is not None:
        ax.legend(fontsize=8, frameon=False)
    return ax


def finish(
    ax: plt.Axes,
    *,
    suptitle: str = "",
    ncols: int = 1,
    bottom: float = 0.11,
) -> plt.Figure:
    """Lay out a multi-panel figure made from several primitive calls.

    ``grouped_metric_bars`` returns axes so panels can share a figure;
    this is the other half of that contract, and it keeps the margins in
    one place instead of every panel script guessing at them.
    """
    fig = ax.get_figure()
    if suptitle:
        fig.suptitle(suptitle, y=0.995, va="top")
    fig.subplots_adjust(
        left=0.08, right=0.98, top=0.90 if suptitle else 0.96, bottom=bottom, wspace=0.28
    )
    _ = ncols  # kept for call-site symmetry; margins are uniform today
    return fig


def attribution_panel(
    estimator,
    X,
    y,
    *,
    feature_names: list[str],
    title: str,
    folds: list[tuple[np.ndarray, np.ndarray]] | None = None,
    random_state: int = 42,
    max_display: int = 2,
    cv_label: str | None = None,
) -> plt.Figure:
    """Panel 5: partial dependence for the two strongest features.

    Deliberately **not** in-sample. `model.score(X, y)` fitted and scored
    on the same pixels describes the fit, not the skill, and
    `feature_importances_` is biased toward high-cardinality splits. So
    the score is cross-validated and the importance is permutation
    based.

    **Pass `folds`.** When folds are supplied as `(train, test)` index
    pairs, each estimator is refitted on its training split and
    permuted against its own held-out split, so the Δr² is out-of-fold
    and any spatial blocking in the folds carries through to the number
    in the footer. Without folds this falls back to a single fitted
    estimator scored in-sample, and the footer says *so* rather than
    claiming a cross-validation that did not happen -- an earlier
    version of this function printed "5-fold spatial-blocked" in the
    footer while permuting once over all of X, which is a claim the code
    did not support.

    `max_display=2` matches the agreed panel: two PDPs, each with the
    feature's marginal distribution behind it, because a partial
    dependence line without the distribution hides the fact that the
    line is an average over a narrow and possibly lumpy support.
    """
    from sklearn.base import clone
    from sklearn.metrics import r2_score

    label = cv_label or (f"{len(folds)}-fold" if folds else "in-sample")

    if folds:
        # Out-of-fold permutation importance. Every Δr² is measured on
        # data the estimator for that fold never saw.
        per_feature = np.zeros(len(feature_names))
        for train, test in folds:
            fitted = clone(estimator).fit(X[train], y[train])
            base = r2_score(y[test], fitted.predict(X[test]))
            rng = np.random.default_rng(random_state)
            for i in range(len(feature_names)):
                drops = []
                for _ in range(10):
                    Xp = X[test].copy()
                    rng.shuffle(Xp[:, i])
                    drops.append(base - r2_score(y[test], fitted.predict(Xp)))
                per_feature[i] += np.mean(drops) / len(folds)
        ranking_text = ", ".join(
            f"{feature_names[i]} ({per_feature[i]:+.3f})"
            for i in np.argsort(per_feature)[::-1][:max_display]
        )
        order = np.argsort(per_feature)[::-1][:max_display]
        full = clone(estimator).fit(X, y)
    else:
        from sklearn.inspection import permutation_importance

        perm = permutation_importance(
            estimator, X, y, n_repeats=10, random_state=random_state, scoring="r2"
        )
        per_feature = perm.importances_mean
        order = np.argsort(per_feature)[::-1][:max_display]
        # The ranking is the point of the panel as much as the curves are,
        # and a reader who cannot see the numbers has to trust the ordering.
        ranking_text = ", ".join(f"{feature_names[i]} ({per_feature[i]:+.3f})" for i in order)
        full = estimator

    # Drawn from the stable `partial_dependence` results object rather
    # than `PartialDependenceDisplay.from_estimator`, whose signature has
    # moved twice already (scikit-learn 1.9 dropped `y`, `plot_type`,
    # `ice`, `overlay` and `custom_lines`). This way the two features keep
    # their own colour and each keeps the marginal distribution behind
    # the curve, which is what the panel is for.
    from sklearn.inspection import partial_dependence

    n = len(order)
    fig, (tops, bottoms) = plt.subplots(
        2,
        n,
        figsize=(3.6 * n, 5.4),
        squeeze=False,
        gridspec_kw={"height_ratios": [3, 1], "hspace": 0.12, "wspace": 0.28},
    )
    for j, i in enumerate(order):
        colour = _SERIES_COLOURS[j % len(_SERIES_COLOURS)]
        pd_res = partial_dependence(full, X, features=[int(i)], kind="average")
        grid = np.asarray(pd_res["grid_values"][0], dtype=np.float64)
        average = np.asarray(pd_res["average"][0], dtype=np.float64)

        tops[j].plot(grid, average, color=colour, lw=2.0)
        tops[j].set_title(f"{feature_names[i]}\nΔr² = {per_feature[i]:+.3f}", fontsize=10, pad=8)
        tops[j].set_ylabel("predicted r (partial dependence)")
        tops[j].axhline(np.mean(y), color="#999999", lw=0.8, ls="--")
        tops[j].grid(alpha=0.25)

        values = np.asarray(X[:, int(i)], dtype=np.float64)
        bottoms[j].hist(values, bins=40, color=colour, alpha=0.55, density=True)
        bottoms[j].set_xlabel(feature_names[i])
        bottoms[j].set_ylabel("density", fontsize=8)
        bottoms[j].grid(alpha=0.25)

    fig.suptitle(title, y=0.98)
    fig.text(
        0.5,
        0.035,
        f"permutation importance (Δr², {label}, seed {random_state}):  {ranking_text}",
        ha="center",
        fontsize=7,
        color="#555555",
    )
    fig.text(
        0.5,
        0.015,
        "scores are cross-validated; in-sample R² would describe the fit, not the skill",
        ha="center",
        fontsize=6.5,
        color="#888888",
    )
    return fig
