"""Named selectors for common metric queries on a result zarr.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
introduces this module per ``SPEC-analysis-reader.md`` § Public
Python Surface — the package layout has
``analysis/{__init__, reader, selectors}.py``. The selectors are
thin convenience wrappers over ``ResultReader.as_numpy``; they
exist so user code can write ``selectors.pairwise_pearson_r(result,
0)`` instead of remembering the array-name template
``f"pairwise_cmp{comparison_idx}_{metric_name}"``.

Convention: every selector accepts a ``ResultReader`` and returns
a flat ``numpy.ndarray`` of shape ``(n_pixels,)``. Pairwise /
tcol / stability selectors follow the same template so a user can
swap one for another with no other changes.

Selectors are intentionally read-only (per
``SPEC-analysis-reader.md`` § Boundaries "Never"). They never
write to the result zarr.
"""

from __future__ import annotations

from next_qa4raster.analysis.reader import ResultReader

__all__ = [
    "pairwise_metric",
    "tcol_metric",
    "stability_metric",
]


def pairwise_metric(
    reader: ResultReader,
    metric_name: str,
    comparison_idx: int = 0,
) -> object:  # actually ``numpy.ndarray``; the lazy import is inside ResultReader.
    """Flat ``float64`` array of one pairwise metric.

    Args:
        reader: an open ``ResultReader`` over the result zarr.
        metric_name: the canonical schema key, e.g. ``"pearson_r"``,
            ``"spearman_r"``, ``"bias"``, ``"rmsd"``, ``"ubrmsd"``,
            ``"mse_decomposition"``, ``"nrmsd"``, ``"aad"``, ``"mad"``,
            ``"msd"``, ``"nash_sutcliffe"``, ``"index_of_agreement"``.
        comparison_idx: zero-based comparison index (matches the
            position of the comparison in the config's
            ``comparisons`` list).
    """
    return reader.as_numpy(metric_name, combination_idx=comparison_idx)


def _strip_family_prefix(name: str, prefix: str) -> str:
    """Strip ``prefix`` from ``name`` if it's already there."""
    if name.startswith(prefix):
        return name[len(prefix) :]
    return name


def tcol_metric(
    reader: ResultReader,
    metric_name: str,
) -> object:
    """Flat ``float64`` array of one tcol metric, shape ``(n_pixels, 3)``.

    The trailing axis corresponds to the three datasets of the
    triple-collocation triple. Accepts both the bare schema key
    (``"snr"``) and the family-prefixed form (``"tcol_snr"``)
    for ergonomic reasons.

    Args:
        reader: an open ``ResultReader``.
        metric_name: the tcol key, with or without the ``tcol_``
            prefix.
    """
    bare = _strip_family_prefix(metric_name, "tcol_")
    return reader.as_numpy(bare)


def stability_metric(
    reader: ResultReader,
    metric_name: str,
) -> object:
    """Flat ``float64`` array of one stability metric.

    Accepts both the bare schema key (``"bulk_slopeR"``) and the
    family-prefixed form (``"stability_bulk_slopeR"``).

    Args:
        reader: an open ``ResultReader``.
        metric_name: the stability key, with or without the
            ``stability_`` prefix.
    """
    bare = _strip_family_prefix(metric_name, "stability_")
    return reader.as_numpy(bare)
