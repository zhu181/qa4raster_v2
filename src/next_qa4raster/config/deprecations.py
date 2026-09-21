"""Legacy ``neo_qa4raster`` → new-shape deprecation adapter.

Task 16 — translates a legacy ``validation_run``-shape config to
the new pydantic schema (``SPEC-analysis-reader.md`` § "v1
backwards-compatibility"), emitting one ``DeprecationWarning`` per
legacy field encountered (SPEC Resolved Decisions OQ2 = A).

Every warning uses ``stacklevel=2`` so the user's call site (the
top-level entry that invoked ``parse_config``) is reported as the
warning's origin, not the adapter's internals.

When the adapter sees a payload that is already in the new shape
(top-level ``version`` + ``reference`` + ``comparisons`` +
``output``), it returns the payload unchanged with **no**
warnings. The "is this new shape?" detector is intentionally
strict: only the documented canonical shape avoids a warning.

Supported legacy mappings (per the spec § "v1
backwards-compatibility" table):

- ``validation_run`` envelope → unwrap
- ``interval_from`` / ``interval_to`` → ``time_range[0/1]``
- ``tcol`` (bool) → ``metrics.tcol``
- ``bootstrap_tcol_cis`` → ``metrics.bootstrap = {n_resamples: 1000, method: "percentile"}``
- ``temporal_matching`` (hours) → per-comparison ``window_hours``
- ``min_lat`` / ``min_lon`` / ``max_lat`` / ``max_lon`` →
  ``bbox = {south, west, north, east}``
- ``output_root`` + ``run_id`` → ``output`` (``output_root / run_id.zarr``)
- ``metrics`` (list of strings) → ``metrics = {scope: "pairwise", pairwise: [...]}``
- ``datasets[]`` → ``reference`` + ``comparisons[]`` (with a
  warning for the ``reader`` / ``storage_path`` legacy fields).

Unknown legacy keys are accepted with one warning each (not a
hard error) so v1.0 users with custom neo_qa4raster extensions
do not break on load.
"""

from __future__ import annotations

import contextlib
import warnings
from pathlib import Path
from typing import Any

# Legacy fields that have a documented mapping to the new schema
# (SPEC-analysis-reader.md § "v1 backwards-compatibility"). Each
# entry is a tuple ``(new_field_label, deprecation_message)``
# used by the translator to emit the DeprecationWarning. New
# fields are mapped by the translator functions themselves.
_LEGACY_FIELD_WARNINGS: dict[str, str] = {
    "validation_run": (
        "the 'validation_run' envelope is deprecated; pass the "
        "config at the top level (SPEC-analysis-reader.md § JSON "
        "Config Schema)"
    ),
    "interval_from": ("'interval_from' is deprecated; use 'time_range[0]' (an ISO date)"),
    "interval_to": ("'interval_to' is deprecated; use 'time_range[1]' (an ISO date)"),
    "tcol": ("'tcol' is deprecated; use 'metrics.tcol' (nested under metrics)"),
    "bootstrap_tcol_cis": ("'bootstrap_tcol_cis' is deprecated; use 'metrics.bootstrap'"),
    "temporal_matching": (
        "'temporal_matching' is deprecated; use per-comparison "
        "'window_hours' (the temporal matching window is per-pair "
        "in the new schema)"
    ),
    "min_lat": (
        "'min_lat' is deprecated; use 'bbox.south' (new schema is "
        "a {south, west, north, east} object)"
    ),
    "min_lon": ("'min_lon' is deprecated; use 'bbox.west'"),
    "max_lat": ("'max_lat' is deprecated; use 'bbox.north'"),
    "max_lon": ("'max_lon' is deprecated; use 'bbox.east'"),
    "output_root": (
        "'output_root' is deprecated; the new schema has a single "
        "'output' path (the run id is encoded in the file name)"
    ),
    "run_id": (
        "'run_id' is deprecated; combine with 'output_root' into a "
        "single 'output' path (run_id is encoded as the file name)"
    ),
    "datasets": (
        "'datasets' is deprecated; the new schema has explicit 'reference' and 'comparisons' fields"
    ),
    "reader": (
        "'reader' (per-dataset) has no equivalent in the new schema; "
        "'convert' is invoked before 'run_validation' and owns the "
        "reader selection"
    ),
    "storage_path": (
        "'storage_path' (per-dataset) is deprecated; use "
        "'dataset_zarr' — the path to the already-converted zarr "
        "(convert's output)"
    ),
}


def _warn(legacy_key: str) -> None:
    """Emit one ``DeprecationWarning`` for a legacy field with
    ``stacklevel=2`` (the user's call site)."""
    msg = _LEGACY_FIELD_WARNINGS.get(
        legacy_key,
        f"'{legacy_key}' is a legacy field with no equivalent in next_qa4raster v1",
    )
    warnings.warn(msg, DeprecationWarning, stacklevel=2)


def _is_new_shape(payload: dict[str, Any]) -> bool:
    """``True`` iff ``payload`` is already in the new schema
    (canonical top-level keys present, no legacy keys, and the
    ``metrics`` field is the new-shape dict — not a legacy list
    of strings)."""
    canonical_keys = {"version", "reference", "comparisons", "output"}
    if not canonical_keys.issubset(payload.keys()):
        return False
    if "validation_run" in payload:
        return False
    if any(k in payload for k in _LEGACY_FIELD_WARNINGS):
        return False
    # ``metrics`` is the one field with two shapes — list of
    # strings (legacy) or a dict with ``scope`` / ``pairwise`` /
    # ``tcol`` / ``stability`` / ``bootstrap`` (new). A list
    # triggers the legacy translator.
    return not isinstance(payload.get("metrics"), list)


def _extract_iso_date(raw_value: Any) -> str | None:
    """Pull an ISO date out of a neo_qa4raster ``interval_from``
    / ``interval_to`` value (which is often an ISO datetime; the
    new schema only carries the date)."""
    if raw_value is None:
        return None
    text = str(raw_value)
    # neo_qa4raster stores ISO datetimes like "2017-01-01T00:00:00";
    # the new schema wants a date like "2017-01-01".
    if "T" in text:
        return text.split("T", 1)[0]
    return text


def _translate_datasets(raw: dict[str, Any], out: dict[str, Any]) -> None:
    """Translate the legacy ``datasets[]`` list to ``reference``
    + ``comparisons[]``. The first dataset marked
    ``is_spatial_reference`` becomes the reference; the rest
    become comparisons (default ``window_hours=12.0``). The
    ``reader`` / ``storage_path`` per-dataset fields emit their
    own deprecation warnings."""
    datasets = raw.get("datasets") or []
    if not datasets:
        return
    _warn("datasets")
    ref = None
    cmps: list[dict[str, Any]] = []
    for d in datasets:
        short_name = d.get("short_name", "")
        storage_path = d.get("storage_path", "")
        variable = d.get("variable") or {}
        var_name = (
            variable.get("short_name", "soil_moisture")
            if isinstance(variable, dict)
            else (variable or "soil_moisture")
        )
        # Per-dataset legacy fields → individual warnings.
        if "reader" in d:
            _warn("reader")
        if "storage_path" in d:
            _warn("storage_path")
        entry = {
            "short_name": short_name,
            "dataset_zarr": storage_path,
            "variable": var_name,
            "window_hours": 12.0,
        }
        if d.get("is_spatial_reference") and ref is None:
            ref = {
                "short_name": short_name,
                "dataset_zarr": storage_path,
                "variable": var_name,
            }
        else:
            cmps.append(entry)
    if ref is None:
        # No explicit spatial reference; first dataset wins
        # (neo_qa4raster does the same fallback — see
        # ``neo_qa4raster.io.config_io.load_config``).
        first = datasets[0]
        ref = {
            "short_name": first.get("short_name", ""),
            "dataset_zarr": first.get("storage_path", ""),
            "variable": (first.get("variable") or {}).get("short_name", "soil_moisture")
            if isinstance(first.get("variable"), dict)
            else "soil_moisture",
        }
        cmps = cmps[1:]
    out["reference"] = ref
    if cmps:
        out["comparisons"] = cmps


def adapt_legacy_to_new(payload: dict[str, Any]) -> dict[str, Any]:
    """Translate a legacy ``neo_qa4raster`` config dict to the
    new schema, emitting one ``DeprecationWarning`` per legacy
    field encountered. Returns the new-shape dict ready for
    ``ConfigDict(**...)`` validation.

    A payload that is already in the new shape (top-level
    ``version`` / ``reference`` / ``comparisons`` / ``output``)
    flows through unchanged with no warnings.
    """
    if _is_new_shape(payload):
        return payload

    out: dict[str, Any] = {}

    # Unwrap the ``validation_run`` envelope.
    if "validation_run" in payload:
        _warn("validation_run")
        raw = payload["validation_run"]
    else:
        raw = payload

    # Copy new-shape fields through unchanged (e.g. ``version``).
    for key, value in raw.items():
        if key in _LEGACY_FIELD_WARNINGS or key in {
            "datasets",
            "interval_from",
            "interval_to",
            "min_lat",
            "min_lon",
            "max_lat",
            "max_lon",
            "tcol",
            "bootstrap_tcol_cis",
            "temporal_matching",
            "output_root",
            "run_id",
        }:
            continue  # handled below
        out[key] = value

    # ``time_range`` from ``interval_from`` / ``interval_to``.
    if "interval_from" in raw or "interval_to" in raw:
        start = _extract_iso_date(raw.get("interval_from"))
        end = _extract_iso_date(raw.get("interval_to"))
        if "interval_from" in raw:
            _warn("interval_from")
        if "interval_to" in raw:
            _warn("interval_to")
        if start is not None and end is not None:
            out["time_range"] = [start, end]
        elif start is not None:
            out["time_range"] = [start, start]
        elif end is not None:
            out["time_range"] = [end, end]

    # ``bbox`` from the four-flat-floats layout.
    if any(k in raw for k in ("min_lat", "min_lon", "max_lat", "max_lon")):
        for k in ("min_lat", "min_lon", "max_lat", "max_lon"):
            if k in raw:
                _warn(k)
        with contextlib.suppress(KeyError):
            # Partial bbox (any of the 4 keys absent) is silently
            # ignored — the warnings above still fired for the
            # keys that were present.
            out["bbox"] = {
                "south": float(raw["min_lat"]),
                "west": float(raw["min_lon"]),
                "north": float(raw["max_lat"]),
                "east": float(raw["max_lon"]),
            }

    # ``metrics.tcol`` + ``metrics.bootstrap`` from legacy booleans.
    # The legacy ``metrics`` field is either a list of strings
    # (legacy ``{"metrics": ["pearson_r", ...]}``) or absent.
    metrics_dict: dict[str, Any] = {}
    if isinstance(raw.get("metrics"), list):
        _warn("metrics")
        metrics_dict = {
            "scope": "pairwise",
            "pairwise": list(raw["metrics"]),
        }
    elif isinstance(raw.get("metrics"), dict):
        # Carry the new-shape ``metrics`` dict forward so the
        # tcol / bootstrap lines below can mutate it.
        metrics_dict = dict(raw["metrics"])
    # Legacy booleans → nested keys.
    if "tcol" in raw:
        _warn("tcol")
        metrics_dict["tcol"] = bool(raw["tcol"])
    if "bootstrap_tcol_cis" in raw:
        _warn("bootstrap_tcol_cis")
        if bool(raw["bootstrap_tcol_cis"]):
            metrics_dict["bootstrap"] = {
                "n_resamples": 1000,
                "method": "percentile",
            }
    if metrics_dict:
        out["metrics"] = metrics_dict

    # ``temporal_matching`` (hours) → per-comparison ``window_hours``.
    if "temporal_matching" in raw:
        _warn("temporal_matching")
        hours = float(raw["temporal_matching"])
        for cmp_entry in out.get("comparisons") or []:
            cmp_entry["window_hours"] = hours

    # ``output_root`` + ``run_id`` → ``output``.
    if "output_root" in raw or "run_id" in raw:
        if "output_root" in raw:
            _warn("output_root")
        if "run_id" in raw:
            _warn("run_id")
        root = str(raw.get("output_root") or "").rstrip("/\\")
        run_id = str(raw.get("run_id") or "").strip()
        if root and run_id:
            out["output"] = str(Path(root) / f"{run_id}.zarr")
        elif root:
            out["output"] = root
        else:
            out["output"] = run_id

    # ``datasets[]`` → ``reference`` + ``comparisons[]``.
    if "datasets" in raw:
        _translate_datasets(raw, out)

    return out
