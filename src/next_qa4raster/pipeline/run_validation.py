"""``run_validation`` — the user-facing orchestration function.

Task 17 (``analysis-reader run_validation + ResultReader + CLI``)
populates this module per ``SPEC-analysis-reader.md`` § Public
Python Surface. The flow:

1. ``parse_config(config)`` — pydantic-validate the JSON config
   (``next_qa4raster.config.load``).
2. Build a per-pair ``AlignedPair`` list (one per comparison) and
   call ``align.reference_driven`` to produce pair-aligned zarrs.
3. Build a ``ValidationConfig`` from the parsed pydantic config,
   passing the **aligned zarrs** (not the per-dataset zarrs from
   ``convert``) into the ``DatasetRef`` paths.
4. Call ``next_qa4raster._native.run(native_cfg, output)`` — the
   streaming kernel + atomic output writer.
5. Return a ``RunResult(output_zarr, summary, config_hash)`` so the
   caller can open the result via ``result.open()`` to get a
   ``ResultReader``.

Errors propagate as ``ConfigError`` (parse failures, raised by
``parse_config``) or ``PipelineError`` (runtime failures, raised
here with the original exception chained via ``__cause__``). Both
inherit from ``next_qa4raster.errors.NextQ4RasterError``.

Per ``SPEC-analysis-reader.md`` § Boundaries:

- The CLI prints to stdout/stderr and returns documented exit codes
  (handled by ``__main__.py``, not here).
- Errors are surfaced via ``ConfigError`` / ``PipelineError``, never
  bare ``Exception``.
- ``logging`` only, no ``print``.
- The reader never writes to the result zarr; it only reads.
  (Out of scope for this module — see ``next_qa4raster.analysis``.)
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from next_qa4raster._native import (
    BootstrapConfig as NativeBootstrapConfig,
)
from next_qa4raster._native import (
    BootstrapMethod as NativeBootstrapMethod,
)
from next_qa4raster._native import (
    DatasetRef as NativeDatasetRef,
)
from next_qa4raster._native import (
    MetricScope as NativeMetricScope,
)
from next_qa4raster._native import (
    PairwiseMetric as NativePairwiseMetric,
)
from next_qa4raster._native import (
    RunSummary as NativeRunSummary,
)
from next_qa4raster._native import (
    ValidationConfig as NativeValidationConfig,
)
from next_qa4raster._native import (
    run as native_run,
)
from next_qa4raster.align import AlignedPair, reference_driven
from next_qa4raster.config import ConfigDict, MetricsConfig, parse_config
from next_qa4raster.errors import PipelineError

if TYPE_CHECKING:
    from next_qa4raster.analysis.reader import ResultReader

_LOGGER = logging.getLogger(__name__)

__all__ = ["RunResult", "run_validation"]


# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunResult:
    """Handle returned by ``run_validation``.

    Attributes:
        output_zarr: where the ``rust-core`` writer dropped the result zarr.
        summary: the per-pixel counts and timing returned by the Rust kernel.
        config_hash: a stable SHA-256 of the parsed config dict; useful for
            cache keys and reproducibility.
    """

    output_zarr: Path
    summary: NativeRunSummary
    config_hash: str

    def open(self) -> ResultReader:
        """Open the result zarr as a ``ResultReader``.

        Imported lazily so the ``analysis`` module's ``xarray`` /
        ``netCDF4`` import cost isn't paid by callers that only
        need ``RunResult.summary`` or ``output_zarr`` (e.g. CLI
        success paths that print a one-line summary).
        """
        from next_qa4raster.analysis.reader import ResultReader  # noqa: PLC0415

        return ResultReader(self.output_zarr, self.summary)


def run_validation(
    config: Path | dict,
    output: Path,
    *,
    dataset_cache: Path | None = None,
    overwrite: bool = False,
    log_level: str = "INFO",
) -> RunResult:
    """Drive the full pipeline: parse → align → run.

    Args:
        config: JSON config path or in-memory dict. Accepts the
            new canonical schema (``SPEC-analysis-reader.md`` §
            "JSON Config Schema") and the legacy
            ``neo_qa4raster`` ``validation_run`` shape (via the
            deprecation adapter in ``next_qa4raster.config``).
        output: where to write the result zarr. Must not already
            exist (``rust-core`` rejects overwrite to keep
            validation runs atomic — re-run with a fresh path or
            delete the old one).
        dataset_cache: directory where the ``convert``-produced
            per-dataset zarr live; defaults to
            ``output.parent / "datasets"``. Created if absent.
        overwrite: pass through to ``align.reference_driven`` —
            skip-if-exists is replaced by force-rewrite for
            already-aligned pairs. The output zarr itself is
            never overwritten by the kernel; see above.
        log_level: standard Python logging level name.

    Returns:
        ``RunResult`` pointing at the output zarr + ``RunSummary``
        + ``config_hash``. Call ``result.open()`` to get a
        ``ResultReader``.

    Raises:
        ConfigError: the config failed to parse / validate
            (propagated from ``parse_config``).
        PipelineError: the ``align`` or ``_native.run`` stage
            failed; the original exception is chained via
            ``__cause__`` and ``partial_state`` records which
            stages completed.
    """
    logging.basicConfig(level=log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    cfg = parse_config(config)  # type: ConfigDict
    cache = Path(dataset_cache) if dataset_cache else output.parent / "datasets"
    cache.mkdir(parents=True, exist_ok=True)

    # Step 1: align each comparison to the reference. The aligned
    # zarrs are written under ``output.parent / f"{output.stem}_aligned"``;
    # one file per comparison.
    aligned_dir = output.parent / f"{output.stem}_aligned"
    aligned_dir.mkdir(parents=True, exist_ok=True)

    # Per the SPEC: the pair-aligned zarr layout uses ``reference`` /
    # ``comparison`` as the variable names (the convention established
    # in ``align.writer.write_aligned_pair`` — the aligned store always
    # carries the reference value under ``reference`` and each
    # comparison's value under ``comparison``).
    #
    # The reference's own ``variable`` is passed through. It used to be
    # dropped, which meant a config could not align a reference calling
    # its array ``sm`` against a comparison calling its passes
    # ``sm_am`` / ``sm_pm`` -- see SPEC-align.md § Resolved Decisions
    # item 3. Every preset so far named both sides identically, so the
    # gap was unreachable.
    ref_var = cfg.reference.variable
    pairs: list[AlignedPair] = [
        AlignedPair(
            reference=Path(cfg.reference.dataset_zarr),
            comparison=Path(c.dataset_zarr),
            output=aligned_dir / f"{cfg.reference.short_name}_vs_{c.short_name}.zarr",
            reference_variable=ref_var,
            comparison_variable=c.variable,
            window_hours=c.window_hours,
        )
        for c in cfg.comparisons
    ]

    try:
        aligned_outputs = reference_driven(pairs, overwrite=overwrite)
    except RuntimeError as err:
        # ``reference_driven`` already wraps write-side failures as
        # RuntimeError with ``partial_outputs``. Re-raise under
        # ``PipelineError`` so callers can catch the family.
        raise PipelineError(
            f"align stage failed: {err}",
            partial_state={"cache": str(cache), "pairs": [str(p.output) for p in pairs]},
        ) from err

    _LOGGER.info("aligned %d pairs", len(aligned_outputs))

    # Step 2: build the Rust ValidationConfig. Per SPEC-pyo3-bindings.md
    # § Public Python Surface, the comparison variable name on the
    # wire is ``"comparison"`` (the field the aligned writer uses).
    # The reference variable name is ``"reference"``.
    native_cfg = NativeValidationConfig(
        reference=NativeDatasetRef(path=str(aligned_outputs[0]), variable="reference"),
        comparisons=[NativeDatasetRef(path=str(p), variable="comparison") for p in aligned_outputs],
        scope=_scope_from_metrics(cfg.metrics),
        pairwise=_pairwise_from_metrics(cfg.metrics),
        time_range=_time_range_tuple(cfg.time_range),
        bbox=_bbox_tuple(cfg.bbox),
        bootstrap=_bootstrap_from_metrics(cfg.metrics),
    )

    # Step 3: drive the Rust kernel.
    try:
        summary = native_run(native_cfg, str(output))
    except Exception as err:  # noqa: BLE001 — the binding maps everything; rewrap here.
        raise PipelineError(
            f"rust-core run failed: {err}",
            partial_state={
                "aligned_outputs": [str(p) for p in aligned_outputs],
                "output": str(output),
            },
        ) from err

    # Task 69: `error_pixels` is the complement of `ok_pixels`, not a
    # failure count — a pixel with insufficient co-valid observations is
    # counted there because its output slot is NaN. Logging it as "errors"
    # made a healthy sparse run read as a total failure (the first
    # satellite x satellite run printed "0/1608531 ok, 1608531 errors"
    # while 41232 pixels held correct metrics). Report it as "not fully
    # scorable" and mirror the `n_pixels_with_any_metric` field the kernel
    # writes into `.q4r/run.json`.
    _LOGGER.info(
        "run %s complete: %s/%s pixels fully scorable (%s with at least one metric), %.2fs",
        summary.run_id,
        summary.ok_pixels,
        summary.n_pixels,
        _pixels_with_any_metric(output),
        summary.duration_seconds,
    )

    # Step 4: record provenance into the result zarr, then pre-compute the
    # ISMN re-bucketing tables. Both are *written into the result store*
    # but neither modifies the metric arrays, so the kernel's output stays
    # the single source of truth.
    #
    # ADR-0032: the result zarr carries `inherits-from` pointers to the
    # aligned zarrs rather than copies of the upstream `.q4r` sidecars
    # (the ISMN station row table can be large, and ADR-0032 chose
    # "locate, don't copy"). `ResultReader.aggregate_by_*` walks these
    # pointers to find `.q4r/ismn_stations.json`.
    result_path = Path(output)
    try:
        _write_inherits_from_pointers(result_path, aligned_outputs)
        _write_ismn_aggregates(result_path, cfg, summary)
    except Exception as err:  # noqa: BLE001 — rewrap under the documented family.
        raise PipelineError(
            f"post-run sidecar stage failed: {err}",
            partial_state={
                "output": str(output),
                "aligned_outputs": [str(p) for p in aligned_outputs],
            },
        ) from err

    return RunResult(
        output_zarr=result_path,
        summary=summary,
        config_hash=hash_config(cfg),
    )


# ---------------------------------------------------------------------------
# Post-run sidecars: provenance pointers + ISMN aggregates (ADR-0032)
# ---------------------------------------------------------------------------

#: Absolute-path text pointers live under this directory in every q4r
#: zarr store (``align`` writes the same layout one hop down).
_INHERITS_FROM_RELPATH = Path(".q4r") / "inherits-from"

#: The ISMN station row table written by ``convert`` for ISMN inputs.
_ISMN_STATIONS_RELPATH = Path(".q4r") / "ismn_stations.json"

#: Per-metric aggregate tables, keyed by comparison index.
_ISMN_AGGREGATES_RELPATH = Path(".q4r") / "ismn_aggregates.json"


def _write_inherits_from_pointers(output: Path, aligned_outputs: list[Path]) -> None:
    """Write ``.q4r/inherits-from/`` into the freshly-written result zarr.

    ``reference.txt`` points at the first aligned zarr and
    ``comparison_<ci:02d>.txt`` at each comparison's aligned zarr. The
    paths are absolute and resolved, matching ``align``'s convention, so
    a reader can follow them from any working directory.

    ADR-0032 chose pointers over copies: the aligned zarrs already chain
    back to the ``convert`` outputs (``.q4r/inherits-from/
    comparison.txt``), so two hops reach the store that carries the ISMN
    station table.
    """
    inherits = output / _INHERITS_FROM_RELPATH
    inherits.mkdir(parents=True, exist_ok=True)
    resolved = [Path(p).resolve() for p in aligned_outputs]
    if resolved:
        (inherits / "reference.txt").write_text(str(resolved[0]) + "\n", encoding="utf-8")
    for ci, aligned in enumerate(resolved):
        (inherits / f"comparison_{ci:02d}.txt").write_text(str(aligned) + "\n", encoding="utf-8")
    _LOGGER.info("wrote %d inherits-from pointer(s) into %s", len(resolved) + 1, inherits)


def _ismn_comparison_indices(cfg: ConfigDict) -> list[int]:
    """Comparison indices whose ``convert`` output carries a station table.

    Detection is on the **configured** per-dataset zarr (the ``convert``
    output), not the aligned zarr: ``align`` deliberately does not copy
    ``.q4r/ismn_stations.json`` forward (ADR-0032).
    """
    found: list[int] = []
    for ci, comparison in enumerate(cfg.comparisons):
        if (Path(comparison.dataset_zarr) / _ISMN_STATIONS_RELPATH).is_file():
            found.append(ci)
    return found


def _pairwise_metric_names(output: Path, comparison_idx: int) -> list[str]:
    """Ascending metric names the kernel wrote for one comparison.

    Reads the result zarr's own array keys (``pairwise_cmp<ci>_<metric>``)
    so the sidecar covers exactly what was computed — no config
    re-derivation, which would drift when a metric silently errors out.
    Bootstrap CI arrays (``*_ci``) are excluded: they are per-metric
    distributions, not per-pixel values.
    """
    import zarr  # noqa: PLC0415 — only the sidecar path needs zarr here

    prefix = f"pairwise_cmp{comparison_idx}_"
    try:
        group = zarr.open_group(output, mode="r")
    except Exception:  # noqa: BLE001 — a store with no group has no metrics.
        return []
    return sorted(
        name[len(prefix) :]
        for name in group.array_keys()
        if name.startswith(prefix) and not name.endswith("_ci")
    )


def _json_scalar(value: Any) -> Any:
    """Coerce a pandas/numpy scalar to a strict-JSON value.

    Non-finite floats become ``None`` (``null``) — ``json.dumps`` would
    otherwise emit the non-standard ``NaN`` / ``Infinity`` tokens that
    the spec forbids in this sidecar.
    """
    if isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        as_float = float(value)
        return as_float if math.isfinite(as_float) else None
    if value is None:
        return None
    return value


def _frame_to_table(frame: Any) -> dict:
    """Render an aggregate ``DataFrame`` as the spec's table shape.

    ``{"columns": [index names..., data columns...], "records":
    [{column: value}, ...]}`` — a flat record list with explicit column
    names, no nested index tuples (SPEC-analysis-reader.md §
    ``.q4r/ismn_aggregates.json`` payload).
    """
    columns = [str(name) for name in frame.index.names] + [str(c) for c in frame.columns]
    records = []
    for index_value, row in zip(frame.index, frame.to_numpy(), strict=True):
        if not isinstance(index_value, tuple):
            index_value = (index_value,)
        values = [*index_value, *row]
        records.append(
            {column: _json_scalar(value) for column, value in zip(columns, values, strict=True)}
        )
    return {"columns": columns, "records": records}


def _write_ismn_aggregates(
    output: Path,
    cfg: ConfigDict,
    summary: NativeRunSummary,
) -> Path | None:
    """Pre-compute the ISMN re-bucketing tables into the result zarr.

    Writes ``.q4r/ismn_aggregates.json`` — one ``comparisons[]`` entry per
    ISMN-derived comparison, ``metrics[]`` ascending by name, and under
    each metric exactly the kinds named in ``cfg.ismn_aggregate_by``.

    Returns the sidecar path, or ``None`` when the config asks for no
    aggregation or no comparison is ISMN-derived (SPEC-analysis-reader.md
    § ISMN re-bucketing config: "This field has no effect on non-ISMN
    comparisons").

    The tables are produced by the *same* ``ResultReader`` methods users
    call, so the sidecar and an interactive ``result.open()`` can never
    disagree (pinned by
    ``tests/analysis_reader/test_ismn_aggregates.py``).
    """
    if not cfg.ismn_aggregate_by:
        return None
    ismn_indices = _ismn_comparison_indices(cfg)
    if not ismn_indices:
        _LOGGER.info("no ISMN-derived comparison; skipping .q4r/ismn_aggregates.json")
        return None

    from next_qa4raster.analysis.reader import ResultReader  # noqa: PLC0415

    reader = ResultReader(output, summary)
    comparisons: list[dict] = []
    for ci in ismn_indices:
        metrics: list[dict] = []
        for metric in _pairwise_metric_names(output, ci):
            aggregates: dict[str, dict] = {}
            for kind in cfg.ismn_aggregate_by:
                frame = getattr(reader, f"aggregate_by_{kind}")(metric)
                # The reader resolves the *lowest-index* ISMN comparison
                # (its signature has no comparison argument, per the
                # spec). Only emit a table when that resolution actually
                # landed on this comparison; otherwise the numbers would
                # describe a different dataset, which is worse than an
                # omission.
                if frame.attrs.get("comparison_index") != ci:
                    _LOGGER.warning(
                        "skipping ismn_aggregate_by=%r for comparison %d metric %r: "
                        "the reader resolved the station table to comparison %r",
                        kind,
                        ci,
                        metric,
                        frame.attrs.get("comparison_index"),
                    )
                    continue
                aggregates[kind] = _frame_to_table(frame)
            if aggregates:
                metrics.append({"metric": metric, "aggregates": aggregates})
        if metrics:
            comparisons.append(
                {
                    "index": ci,
                    "short_name": cfg.comparisons[ci].short_name,
                    "metrics": metrics,
                }
            )

    if not comparisons:
        return None

    sidecar = output / _ISMN_AGGREGATES_RELPATH
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "comparisons": comparisons}
    tmp = sidecar.with_name(sidecar.name + ".tmp")
    # ``sort_keys=True`` gives byte-identical output for identical inputs;
    # every value is already strict-JSON (see ``_json_scalar``).
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, sidecar)
    _LOGGER.info("wrote %s (%d comparison(s))", sidecar, len(comparisons))
    return sidecar


# ---------------------------------------------------------------------------
# Helpers — translate pydantic config into the pyo3 wire shape.
# ---------------------------------------------------------------------------


def _scope_from_metrics(metrics: MetricsConfig) -> NativeMetricScope:
    """Map the pydantic ``MetricsConfig.scope`` to the native enum.

    The pydantic model is a ``Literal["pairwise", "tcol", "stability",
    "all"]``; the native enum is a pyo3 ``#[pyclass]`` whose
    ``FromPyObject`` impl accepts the SCREAMING_SNAKE_CASE variant
    name (``PAIRWISE`` / ``T_COL`` / ``STABILITY`` / ``ALL``), not
    the lower-case value string. We translate here.
    """
    return {
        "pairwise": NativeMetricScope.PAIRWISE,
        "tcol": NativeMetricScope.T_COL,
        "stability": NativeMetricScope.STABILITY,
        "all": NativeMetricScope.ALL,
    }[metrics.scope]


def _pairwise_from_metrics(
    metrics: MetricsConfig,
) -> list[NativePairwiseMetric] | None:
    """Map ``metrics.pairwise`` (list of schema-key strings) to the
    native ``PairwiseMetric`` enum. Returns ``None`` when the user
    did not pin a subset (the binding treats ``None`` as "all 13").

    Unknown metric names raise ``ValueError`` at the binding layer
    (mapped to the documented Python exception by ``error.rs``).
    """
    if metrics.pairwise is None:
        return None
    out: list[NativePairwiseMetric] = []
    for name in metrics.pairwise:
        # Match the enum variant by its canonical schema key. We
        # iterate the documented set rather than guessing so an
        # unrecognised key is caught explicitly.
        match = next(
            (m for m in NativePairwiseMetric.variants() if str(m) == name),
            None,
        )
        if match is None:
            raise ValueError(
                f"unknown pairwise metric {name!r}; expected one of "
                f"{[str(m) for m in NativePairwiseMetric.variants()]}"
            )
        out.append(match)
    return out


def _time_range_tuple(time_range: tuple[date, date] | None) -> tuple[str, str] | None:
    """Render the pydantic ``time_range`` as ISO date strings for
    the binding's ISO parser. ``None`` propagates.

    ``date.isoformat()`` yields a bare ``YYYY-MM-DD``, which the binding
    expands to the **end of that day** for the end bound (ADR-0040), so
    ``["2017-01-01", "2017-01-07"]`` means the seven whole days. The
    start bound stays at midnight. Pass a full timestamp in the config to
    request an exact-instant boundary.
    """
    if time_range is None:
        return None
    start, end = time_range
    return (start.isoformat(), end.isoformat())


def _bbox_tuple(bbox: Any) -> tuple[float, float, float, float] | None:
    """Render the pydantic ``BBoxConfig`` as the
    ``(south, west, north, east)`` tuple the binding expects.

    ``None`` propagates; the pydantic validator already enforces
    ``south <= north`` and ``west <= east``.
    """
    if bbox is None:
        return None
    return (bbox.south, bbox.west, bbox.north, bbox.east)


def _pixels_with_any_metric(output: Path) -> str:
    """Read ``n_pixels_with_any_metric`` from the result's
    ``.q4r/run.json`` (Task 69).

    Returns the count as a string, or ``"?"`` when the sidecar or the
    field is absent — e.g. a store written by an older kernel. The log
    line must never fail because a *diagnostic* could not be read.
    """
    try:
        payload = json.loads((output / ".q4r" / "run.json").read_text(encoding="utf-8"))
        return str(payload["n_pixels_with_any_metric"])
    except (OSError, ValueError, KeyError, TypeError):
        return "?"


def _bootstrap_from_metrics(metrics: MetricsConfig) -> NativeBootstrapConfig | None:
    """Build the binding ``BootstrapConfig`` from
    ``MetricsConfig.bootstrap``. Returns ``None`` when no CI was
    requested."""
    if metrics.bootstrap is None:
        return None
    method_map = {
        "percentile": NativeBootstrapMethod.PERCENTILE,
        "basic": NativeBootstrapMethod.BASIC,
        "bca": NativeBootstrapMethod.BCA,
    }
    return NativeBootstrapConfig(
        n_resamples=metrics.bootstrap.n_resamples,
        method=method_map[metrics.bootstrap.method],
        seed=None,  # explicit None → rust-core DEFAULT_BOOTSTRAP_SEED
    )


def hash_config(cfg: ConfigDict) -> str:
    """Stable SHA-256 of a parsed ``ConfigDict``, for reproducibility
    / cache keys. Serialised via ``model_dump_json`` (pydantic v2)
    so the hash is independent of insertion order on dict fields.
    """
    if hasattr(cfg, "model_dump_json"):
        payload = cfg.model_dump_json()  # type: ignore[attr-defined]
    else:
        # Fallback for the pydantic-v1 era (we pin v2 in pyproject).
        payload = json.dumps(cfg.dict(), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
