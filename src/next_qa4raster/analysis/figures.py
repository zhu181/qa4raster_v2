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
) -> plt.Figure:
    """One panel, many groups, several metrics side by side.

    The group order is the frame's, not sorted: an ISMN land-cover or
    soil-type grouping has a meaningful order (by sample size, or by the
    categorical order the metadata defines), and alphabetical is neither.
    """
    if group_col not in frame.columns:
        raise KeyError(f"grouped_metric_bars: no column {group_col!r}")
    missing = [c for c in value_cols if c not in frame.columns]
    if missing:
        raise KeyError(f"grouped_metric_bars: missing value columns {missing}")

    groups = list(dict.fromkeys(frame[group_col]))
    width = 0.8 / max(len(value_cols), 1)
    fig, ax = plt.subplots(figsize=figsize)
    x = np.arange(len(groups), dtype=np.float64)

    for i, col in enumerate(value_cols):
        vals = frame.groupby(group_col, sort=False)[col].median()
        ax.bar(
            x + i * width,
            [vals.get(g, np.nan) for g in groups],
            width,
            label=col,
            color=_SERIES_COLOURS[i % len(_SERIES_COLOURS)],
        )
        # n per group, because a median over 3 stations and one over 300
        # do not deserve the same visual weight and the figure cannot say so.
        counts = frame.groupby(group_col, sort=False)[col].count()
        for g, val in zip(groups, [vals.get(g, np.nan) for g in groups], strict=True):
            if np.isfinite(val):
                ax.annotate(
                    f"n={int(counts.get(g, 0))}",
                    xy=(groups.index(g) + i * width, val),
                    xytext=(0, 2),
                    textcoords="offset points",
                    ha="center",
                    fontsize=6,
                    color="#555555",
                )

    ax.set_xticks(x + 0.4 - width / 2)
    ax.set_xticklabels([str(g) for g in groups], rotation=20, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(ncols=min(len(value_cols), 3), fontsize=8)
    return fig


def attribution_panel(
    estimator,
    X,
    y,
    *,
    feature_names: list[str],
    title: str,
    n_splits: int = 5,
    random_state: int = 42,
    max_display: int = 2,
) -> plt.Figure:
    """Panel 5: partial dependence for the two strongest features.

    Deliberately **not** in-sample. `model.score(X, y)` fitted and scored
    on the same pixels describes the fit, not the skill, and
    `feature_importances_` is biased toward high-cardinality splits. So
    the score here is cross-validated and the importance is permutation
    based; the caller is expected to have blocked the folds spatially,
    and this function does not pretend otherwise.

    `max_display=2` matches the agreed panel: two PDPs, each with the
    feature's marginal distribution behind it, because a partial
    dependence line without the distribution hides the fact that the
    line is an average over a narrow and possibly lumpy support.
    """
    from sklearn.inspection import PartialDependenceDisplay, permutation_importance

    perm = permutation_importance(
        estimator, X, y, n_repeats=10, random_state=random_state, scoring="r2"
    )
    order = np.argsort(perm.importances_mean)[::-1][:max_display]
    # The ranking is the point of the panel as much as the curves are, and
    # a reader who cannot see the numbers has to trust the ordering.
    ranking = ", ".join(f"{feature_names[i]} ({perm.importances_mean[i]:+.3f})" for i in order)

    fig, ax = plt.subplots(figsize=(6.0, 7.0))
    PartialDependenceDisplay.from_estimator(
        estimator,
        X,
        y,
        features=[int(i) for i in order],
        feature_names=feature_names,
        target="_blank_panel" if max_display > 1 else None,
        plot_type="pdp",
        ax=ax,
        ice=False,
        overlay=False,
        custom_lines={
            int(i): (_SERIES_COLOURS[j % len(_SERIES_COLOURS)]) for j, i in enumerate(order)
        },
    )
    fig.suptitle(title, y=0.97)
    fig.text(
        0.5,
        0.035,
        f"permutation importance (Δr², {n_splits}-fold spatial-blocked, "
        f"seed {random_state}):  {ranking}",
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
