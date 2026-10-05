"""Dump the complete structure of a raw SMAP L3 HDF5 granule.

Exploration tool for the "dump the original data store entirely"
conversion. Answers, for one granule:

  * every group and dataset in the file (full tree, no sampling)
  * every HDF5 attribute on every node, decoded to plain Python
  * per-dataset storage layout (chunks / filters / fill value)
  * per-dataset data profile: value range, fill-fraction, and the
    distinct-value histogram for the small integer flag/QA layers

Usage::

    python scripts/inspect_smap_h5.py F:/DATA/smap/2017.07.01/SMAP_....h5
    python scripts/inspect_smap_h5.py <file> --json out.json
    python scripts/inspect_smap_h5.py <file> --profile-rows 4

Run with the ``tools/convert`` venv (the only one with ``h5py``)::

    & .\\tools\\convert\\.venv\\Scripts\\python.exe scripts\\inspect_smap_h5.py <file>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import h5py
import numpy as np

# Attributes that describe layout rather than content; still dumped,
# but flagged so a reader can tell them apart from science metadata.
_LAYOUT_KEYS = frozenset(
    {
        "REFERENCE-BAND",
        "REFERENCE-FLAGS",
        "REFERENCE-QUALITY",
        "REFERENCE-PRODUCT",
        "ANCILLARY-REVISION",
        "ADDITIONAL-ATTRIBUTES",
    }
)

# Value of the SMAP "no data" sentinel per layer, as documented in
# the NSIDC User Guide. Kept here only for cross-checking the observed
# histogram -- this tool never relies on it to classify a value.
_NODATA_CANDIDATES = (-1, -9999, -32768, -32767, -1.0e30)


def _decode(value: Any) -> Any:
    """Make an HDF5 attribute value JSON-safe and readable."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, np.ndarray):
        if value.dtype.kind in "SU":
            return [_decode(v) for v in value.ravel()[:64]]
        if value.size > 64:
            return {
                "__array__": True,
                "dtype": str(value.dtype),
                "shape": list(value.shape),
                "head": value.ravel()[:64].tolist(),
            }
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (list, tuple)):
        return [_decode(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _decode(v) for k, v in value.items()}
    return value


def _attrs(node: h5py.Group | h5py.Dataset) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in node.attrs.items():
        out[str(key)] = {
            "value": _decode(value),
            "layout_hint": str(key) in _LAYOUT_KEYS,
        }
    return out


def _layout(ds: h5py.Dataset) -> dict[str, Any]:
    """Storage layout: how the bytes are actually arranged on disk."""
    info: dict[str, Any] = {
        "chunks": list(ds.chunks) if ds.chunks else None,
        "compression": ds.compression,
        "compression_opts": ds.compression_opts,
        "shuffle": bool(ds.shuffle),
        "fletcher32": bool(ds.fletcher32),
        "scaleoffset": ds.scaleoffset,
        "storage_size_bytes": int(ds.id.get_storage_size()),
    }
    dcpl = ds.id.get_create_plist()
    if ds.chunks:
        # nfilters + filter ids; lets us see decompression plugins
        # (e.g. a scaleoffset+shuffle stack) that h5py hides.
        info["nfilters"] = dcpl.get_nfilters()
    try:
        info["layout"] = {i: dcpl.get_layout(i) for i in range(dcpl.get_nmembers())}
    except Exception:  # pragma: no cover - version dependent
        info["layout"] = None
    return info


def _profile(ds: h5py.Dataset, n_rows: int) -> dict[str, Any]:
    """Cheap data profile: a few rows/cols, not the whole array.

    A granule is ~700 MB; reading it whole just to describe it is
    wasted I/O. Everything here is derived from a bounded sample,
    except for the small (<2 M element) layers, which are read in
    full because their value histogram is the point.
    """
    prof: dict[str, Any] = {"sampled": True}
    shape = ds.shape
    try:
        if ds.size <= 2_000_000:
            arr = ds[...]
            prof["sampled"] = False
        else:
            if len(shape) == 2:
                arr = ds[: min(n_rows, shape[0]), :]
            elif len(shape) == 1:
                arr = ds[: min(n_rows * 64, shape[0])]
            else:
                sl = (slice(0, min(2, shape[0])),) + (slice(None),) * (len(shape) - 1)
                arr = ds[sl]
    except Exception as exc:  # pragma: no cover
        prof["error"] = f"{type(exc).__name__}: {exc}"
        return prof

    prof["sample_shape"] = list(np.shape(arr))
    if np.issubdtype(arr.dtype, np.number) and arr.size:
        a = arr.astype("float64", copy=False)
        finite = a[np.isfinite(a)]
        prof["n_sample"] = int(a.size)
        prof["n_finite"] = int(finite.size)
        if finite.size:
            prof["min"] = float(finite.min())
            prof["max"] = float(finite.max())
            prof["mean"] = float(finite.mean())
        else:
            prof["min"] = prof["max"] = prof["mean"] = None
        # A layer that is mostly one repeated value is a fill/mask
        # layer; the most-common value is the fill sentinel.
        vals, counts = np.unique(a, return_counts=True)
        order = np.argsort(counts)[::-1][:8]
        prof["top_values"] = [
            [float(vals[i]), int(counts[i]), round(100.0 * counts[i] / a.size, 3)]
            for i in order
        ]
    else:
        vals, counts = np.unique(arr, return_counts=True)
        order = np.argsort(counts)[::-1][:8]
        prof["top_values"] = [
            [_decode(vals[i]), int(counts[i]), round(100.0 * counts[i] / arr.size, 3)]
            for i in order
        ]
    return prof


def _walk(name: str, node: h5py.Group | h5py.Dataset, out: dict[str, Any], args) -> None:
    entry: dict[str, Any] = {"path": name, "attrs": _attrs(node)}
    if isinstance(node, h5py.Group):
        entry["kind"] = "group"
        out.append(entry)
        for child_name in node:
            _walk(f"{name}/{child_name}", node[child_name], out, args)
        return

    entry["kind"] = "dataset"
    entry["shape"] = list(node.shape)
    entry["dtype"] = str(node.dtype)
    entry["ndim"] = node.ndim
    entry["layout"] = _layout(node)
    if args.profile:
        entry["profile"] = _profile(node, args.profile_rows)
    out.append(entry)


def dump(path: Path, args) -> dict[str, Any]:
    with h5py.File(path, "r") as fh:
        result: dict[str, Any] = {
            "file": str(path),
            "size_bytes": path.stat().st_size,
            "root_attrs": _attrs(fh),
            "userblock": fh.userblock_size,
            "libver": fh.libver,
            "driver": fh.driver,
            "entries": [],
        }
        for name in fh:
            _walk(name, fh[name], result["entries"], args)
    return result


def _render(result: dict[str, Any]) -> str:
    lines: list[str] = []
    w = lines.append
    w(f"FILE  {result['file']}")
    w(f"      {result['size_bytes']:,} bytes   driver={result['driver']}")
    w("")
    w("ROOT ATTRIBUTES")
    for key, spec in result["root_attrs"].items():
        w(f"  @{key:<28} = {spec['value']!r}")
    w("")
    w(f"NODES ({len(result['entries'])})")
    for e in result["entries"]:
        depth = e["path"].count("/")
        w(f"{'  ' * depth}- {e['path'].split('/')[-1]}  [{e['kind']}]")
        if e["kind"] == "dataset":
            lay = e["layout"]
            w(
                f"{'  ' * (depth + 1)}shape={tuple(e['shape'])} dtype={e['dtype']}"
                f" chunks={lay['chunks']} comp={lay['compression']}"
                f"/{lay['compression_opts']} shuffle={lay['shuffle']}"
                f" on_disk={lay['storage_size_bytes']:,}B"
            )
        for key, spec in e["attrs"].items():
            flag = " *" if spec["layout_hint"] else ""
            w(f"{'  ' * (depth + 1)}@{key}{flag} = {spec['value']!r}")
        prof = e.get("profile")
        if prof:
            if "error" in prof:
                w(f"{'  ' * (depth + 1)}PROFILE ERROR {prof['error']}")
                continue
            w(
                f"{'  ' * (depth + 1)}sample={prof['sample_shape']}"
                f" finite={prof.get('n_finite')}/{prof.get('n_sample')}"
                f" min={prof.get('min')} max={prof.get('max')}"
                f" mean={_fmt(prof.get('mean'))}"
                f" (sampled={prof['sampled']})"
            )
            for v, n, pct in prof["top_values"]:
                w(f"{'  ' * (depth + 1)}  value {v!r:<24} x{n:<12} {pct:6.2f}%")
    return "\n".join(lines)


def _fmt(x: Any) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path, help="SMAP L3 .h5 granule")
    ap.add_argument("--json", type=Path, help="also write the dump as JSON")
    ap.add_argument("--profile", action="store_true", help="sample dataset values")
    ap.add_argument("--profile-rows", type=int, default=4, help="rows per sampled layer")
    args = ap.parse_args(argv)

    if not args.path.is_file():
        print(f"not a file: {args.path}", file=sys.stderr)
        return 2

    result = dump(args.path, args)
    print(_render(result))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
