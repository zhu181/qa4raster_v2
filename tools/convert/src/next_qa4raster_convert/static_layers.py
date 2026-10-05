"""Collapse a `(T, N)` read into the static `(N,)` layers of rev U #16.

A layer is eligible for the static form when its value at a pixel does
not change across the converted window. The reader still produces
`(T, N)` for it — that is how the invariance gets *checked* — and this
module does the reduction, refusing anything that does not hold up.

**The check is the point.** Taking row 0 and calling it static would
freeze a layer that actually varies at whatever the first day happened
to be, and every consumer would read a value that was true for one day
out of 1 760. So for every pixel and every pair of timesteps that are
both valid, the values must agree. Measured SMAP AM/PM agreement is
exact (`max |diff| = 0` over 485 976 shared pixels), so the default
tolerance is zero.

**Validity is a mask, and it is a union, not a snapshot.** The values
are invariant but the daily processing footprint is not: SMAP's
footprint overlap is 97.6 % between 2017-07-01 and 2021-07-04 but only
34–56 % between adjacent days. A pixel belongs in the static store if it
was valid on *any* day of the window, and the value written is one that
was measured — not the first one encountered, which would be
order-dependent.

Two spec shapes are accepted per layer:

    "static_layers": {
      "soil_type":       {"source": "soil_type"},
      "EASE_row_index":  {"source": "EASE_row_index", "kind": "integer"},
      "soil_moisture":   {"pass_pair": ["sm_am", "sm_pm"]}
    }

``pass_pair`` is the #15 case: the two passes agree where they overlap, so
one value vector is written, and the passes differ only in *which*
pixels are populated — hence the per-pass ``_valid_<pass>`` masks.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .errors import ConvertError
from .writer import consolidate_passes


def _spec_of(raw: Any, name: str) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"source": raw}
    if not isinstance(raw, dict):
        raise ConvertError(
            f"static layer {name!r} must be a string or an object, got {type(raw).__name__}"
        )
    has_source = "source" in raw
    has_pair = "pass_pair" in raw
    if has_source and has_pair:
        raise ConvertError(
            f"static layer {name!r} declares both 'source' and 'pass_pair'; "
            "pick one"
        )
    if not has_source and not has_pair:
        raise ConvertError(
            f"static layer {name!r} declares neither 'source' nor 'pass_pair'"
        )
    if has_pair:
        pair = raw["pass_pair"]
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ConvertError(
                f"static layer {name!r} pass_pair must name exactly two "
                f"variables, got {pair!r}"
            )
    return dict(raw)


def _valid_mask(arr: np.ndarray, fill_value: float | None = None) -> np.ndarray:
    """Which entries are a real measurement, for any numeric dtype.

    A float layer uses NaN for "absent" (the reader fills with
    `fill_value`, then `valid_range` turns out-of-range into NaN). An
    integer layer has no NaN, so on its own it is valid **everywhere** —
    and that is wrong for the index layers SMAP actually has. Measured
    on the real product: `EASE_row_index` at a land pixel is 65535
    (the product's fill) on a day the satellite did not observe it, and
    a real row number on a day it did. Treating 65535 as a value makes
    the invariance check report a 65 526 "change" between two
    observations of the same, unmoved pixel.

    The fill is therefore taken from the config, per layer, and applies
    whatever the array's dtype — the regrid path has already widened the
    index layers to float by the time they arrive here, so an
    integer-only test would silently not fire on exactly the layers it
    was written for. Default `None` keeps the old "an integer is valid
    everywhere" rule, which is the right default for a true bitfield — a
    bit pattern has no sentinel, and inventing one would reject
    legitimate zeros.
    """
    if fill_value is not None:
        return np.isfinite(arr) & (arr != fill_value)
    if np.issubdtype(arr.dtype, np.floating):
        return np.isfinite(arr)
    return np.ones(arr.shape, dtype=bool)


def collapse_one(
    name: str,
    arr: np.ndarray,
    *,
    atol: float = 0.0,
    fill_value: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Reduce a ``(T, N)`` layer to ``(values, valid)``, both ``(N,)``.

    Raises when the layer is not actually time-invariant.
    """
    arr = np.asarray(arr)
    if arr.ndim != 2:
        raise ConvertError(
            f"static layer {name!r} must be 2-D (T, N) before collapsing, "
            f"got shape {arr.shape}"
        )
    n_t, n_p = arr.shape
    valid = _valid_mask(arr, fill_value)
    out_valid = valid.any(axis=0)

    # Each pixel takes the value from its *first* valid timestep, which is
    # also the reference the invariance check compares against.
    first = np.argmax(valid, axis=0)
    cols = np.arange(n_p)
    if np.issubdtype(arr.dtype, np.integer):
        # An index is an identity, not a measurement — same rule that
        # keeps a flag at source width (#14). `normalise_data_dtype` is
        # float-only for exactly this reason, so this mirrors it.
        values = np.where(out_valid, arr[first, cols], 0).astype(arr.dtype, copy=False)
    else:
        values = np.where(
            out_valid,
            arr[first, cols].astype(np.float64, copy=False),
            np.float64(np.nan),
        ).astype(np.float32, copy=False)

    if n_t >= 2 and out_valid.any():
        _assert_invariant(name, arr, valid, atol, first, cols, out_valid)
    return values, out_valid


def _assert_invariant(
    name: str,
    arr: np.ndarray,
    valid: np.ndarray,
    atol: float,
    first: np.ndarray,
    cols: np.ndarray,
    any_valid: np.ndarray,
) -> None:
    """Every co-valid timestep must agree with the first valid one.

    Compared against each pixel's first valid value rather than a running
    mean, so a single deviating day is reported at its own magnitude
    instead of being averaged away.
    """
    reference = np.where(
        any_valid, arr[first, cols].astype(np.float64, copy=False), np.float64(np.nan)
    )
    worst = 0.0
    worst_t = -1
    worst_px = -1
    for t in range(arr.shape[0]):
        both = valid[t] & any_valid
        if not both.any():
            continue
        delta = np.abs(arr[t].astype(np.float64, copy=False)[both] - reference[both])
        local = float(np.nanmax(delta))
        if local > worst:
            worst = local
            diff = np.where(
                both, np.abs(arr[t].astype(np.float64, copy=False) - reference), -np.inf
            )
            worst_t = t
            worst_px = int(np.argmax(diff))
    if worst > atol:
        raise ConvertError(
            f"static layer {name!r} is not time-invariant: a value at "
            f"timestep {worst_t}, pixel {worst_px} differs from the first valid "
            f"value by {worst:g} (tolerance {atol:g}). A layer that varies "
            "cannot be written in the static form — take it as a temporal "
            f"(T, N) variable instead, or use output_form 'temporal' for it.",
            context={"layer": name, "max_abs_diff": worst, "timestep": worst_t},
        )


def collapse_static_layers(
    arrays: dict[str, np.ndarray],
    spec: Any,
    *,
    atol: float = 0.0,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], set[str]]:
    """Apply a ``reader_options.static_layers`` block.

    Returns ``(layers, valid_masks, integer_layers)``, ready for
    :func:`next_qa4raster_convert.writer.write_static_dataset_zarr`.
    """
    if not isinstance(spec, dict) or not spec:
        raise ConvertError(
            "reader_options.static_layers must be a non-empty object mapping an "
            "output layer name to {\"source\": ...} or {\"pass_pair\": [a, b]}",
            context={"got": type(spec).__name__},
        )
    layers: dict[str, np.ndarray] = {}
    masks: dict[str, np.ndarray] = {}
    integer: set[str] = set()

    for name, raw in spec.items():
        entry = _spec_of(raw, name)
        if entry.get("kind") == "integer":
            integer.add(name)
        if "pass_pair" in entry:
            first_var, second_var = entry["pass_pair"]
            for var in (first_var, second_var):
                if var not in arrays:
                    raise ConvertError(
                        f"static layer {name!r} references {var!r}, which the "
                        f"reader did not produce (have: {sorted(arrays)})"
                    )
            pair_fill = entry.get("fill_value")
            first_values, first_valid = collapse_one(
                f"{name}[:am]", arrays[first_var], atol=atol, fill_value=pair_fill
            )
            second_values, second_valid = collapse_one(
                f"{name}[:pm]", arrays[second_var], atol=atol, fill_value=pair_fill
            )
            values, pair_masks = consolidate_passes(
                name,
                first_values,
                second_values,
                first_valid,
                second_valid,
                atol=atol,
            )
            layers[name] = values
            masks.update({f"{name}{k}": v for k, v in pair_masks.items()})
        else:
            source = entry["source"]
            if source not in arrays:
                raise ConvertError(
                    f"static layer {name!r} references {source!r}, which the "
                    f"reader did not produce (have: {sorted(arrays)})"
                )
            values, valid = collapse_one(
                name, arrays[source], atol=atol, fill_value=entry.get("fill_value")
            )
            layers[name] = values
            if not np.issubdtype(arrays[source].dtype, np.integer):
                # A flag has no absent marker, so a mask derived from it
                # is all-True and carries no information. Emitting it
                # anyway would be a second array that says nothing.
                masks[f"{name}_valid"] = valid

    return layers, masks, integer
