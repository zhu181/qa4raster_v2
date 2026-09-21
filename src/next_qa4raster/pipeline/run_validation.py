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
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    pairs: list[AlignedPair] = [
        AlignedPair(
            reference=Path(cfg.reference.dataset_zarr),
            comparison=Path(c.dataset_zarr),
            output=aligned_dir / f"{cfg.reference.short_name}_vs_{c.short_name}.zarr",
            variable=c.variable,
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

    _LOGGER.info(
        "run %s complete: %s/%s ok, %s errors, %.2fs",
        summary.run_id,
        summary.ok_pixels,
        summary.n_pixels,
        summary.error_pixels,
        summary.duration_seconds,
    )

    return RunResult(
        output_zarr=Path(output),
        summary=summary,
        config_hash=hash_config(cfg),
    )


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
    the binding's ISO parser. ``None`` propagates."""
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
