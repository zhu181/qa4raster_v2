"""Merge the four quarterly SMAP QA stores of a year into one yearly store.

The SMAP QA store family is quarterly (Task 131) — 20 stores of ~90 days
each — while every campaign preset is annual. This bridges the two so the
campaign keeps its yearly shape, its ``years.csv``, and the ISMN + NSMC +
SMAP **triple** that `tcol` is defined over (`SPEC-rust-core.md` § tcol).
Reading quarters directly would make every preset four runs and would
turn the shape 2 triple into a different dataset pairing.

**Why AM only, and why the merged store has no `sm`.** The QA store is
the per-pass layout: `sm_am` / `sm_pm` / `surface_flag_am` /
`surface_flag_pm` (`SPEC-convert.md` rev U #15). There is no plain `sm`
and this merge does not invent one. Presets ask for `sm_am`; `sm_pm`
travels in the same store for a follow-up that compares the passes.

**The pixel axis is checked bit-for-bit before anything is written.**
`align` joins a point reference to a raster *positionally*, and only when
`lat` and `lon` are bit-identical
(`src/next_qa4raster/align/writer.py:81`). A merge that reordered or
re-rounded even one pixel would still open, still run, and still produce
numbers — it would just pair every SMAP observation with the wrong ISMN
station. So `lat`/`lon` are compared as raw `uint64` bit patterns, not
with `np.allclose`, and a mismatch aborts the year.

Usage::

    python scripts/merge_smap_qa_yearly.py --years 2017-2021 --dry-run
    python scripts/merge_smap_qa_yearly.py --years 2017-2021

Writes ``F:/DATA/smap_qa_stores/smap_qa_<year>.zarr`` by default. It
refuses to overwrite an existing store unless ``--force``.
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import zarr

#: Where the quarterly QA stores live.
QA_DIR = Path(r"F:\DATA\smap_qa_stores")

#: Where the yearly merges go. Deliberately beside the quarterly stores
#: rather than under `F:/DATA/zarr`: that directory holds the yearly
#: `sm`-layout stores the NSMC/FY-3 side still reads, and mixing the two
#: namespaces in one folder is how the 2017 store was lost (Task 134).
OUT_DIR = QA_DIR

#: Per-pixel axes. `lat`/`lon` must match the source bit-for-bit.
STATIC_ARRAYS = ("gpi", "land_pixel_id", "lat", "lon")

#: Time-varying arrays, concatenated along axis 0.
TIME_ARRAYS = ("sm_am", "sm_pm", "surface_flag_am", "surface_flag_pm")

#: Columns per chunk. 256 is what the Task 131 build used, and the
#: quarterly stores' chunk row spans their **whole** time axis (a
#: 90-day store has one chunk row), so the yearly equivalent is one
#: chunk row over all 365 days: 6 284 chunk files per array rather than
#: the 2.3 M that a per-day chunk row would produce. The same
#: whole-axis-then-slice access pattern is what the existing validate
#: probe measured at 9.9 s, so this is the shape to keep.
CHUNK_COLS = 256

#: The codec is **copied from the source array** rather than named here.
#: SMAP retrieval is mostly fill, so `ZstdCodec(level=0)` is the
#: difference between ~7 GB and ~1.2 GB a year; a merged store that
#: compressed differently from its sources would be a silent 6x size
#: regression. Inheriting also means the merge cannot drift from the
#: Task 131 build the next time its codec is retuned.

#: Copied verbatim from the first quarter, since all four share the
#: pixel axis. `product_metadata.json` is NOT copied: it is a
#: per-granule ISO-19139 tree with one row per source file, and a
#: merged store has 365 rows from 4 files' worth of provenance. A
#: synthesised copy would claim per-timestep metadata it does not have.
CARRIED = ("land_mask.json", "chunk_hint.json")


def _bitwise_equal(a: np.ndarray, b: np.ndarray) -> bool:
    """Exact equality, including for float64.

    ``np.array_equal`` treats ``0.0`` and ``-0.0`` as equal and ``NaN``
    as unequal; comparing the raw bit pattern is what "bit-identical"
    has to mean for the align join.
    """
    if a.dtype == np.float64 and b.dtype == np.float64:
        return bool(np.array_equal(a.view("uint64"), b.view("uint64")))
    if a.dtype == np.float32 and b.dtype == np.float32:
        return bool(np.array_equal(a.view("uint32"), b.view("uint32")))
    return bool(np.array_equal(a, b))


def verify(year: int, stores: list[Path]) -> dict:
    """Check the quarters can be concatenated, or raise.

    Returns the facts the caller needs to log. Raises ``ValueError`` with
    a message naming the quarter, because a merge that silently reorders
    pixels is far worse than one that refuses to run.
    """
    groups = [zarr.open_group(s, mode="r") for s in stores]
    ref = groups[0]
    n = ref["gpi"].shape[0]

    for name in STATIC_ARRAYS:
        base = np.asarray(ref[name])
        for q, g in enumerate(groups[1:], start=2):
            other = np.asarray(g[name])
            if other.shape[0] != n:
                raise ValueError(f"{year} Q{q}: {name} has {other.shape[0]} pixels, Q1 has {n}")
            if not _bitwise_equal(base, other):
                raise ValueError(
                    f"{year} Q{q}: {name} is not bit-identical to Q1. align() joins "
                    f"positionally on bit-identical lat/lon "
                    f"(src/next_qa4raster/align/writer.py:81), so a merge here "
                    f"would pair every SMAP value with the wrong ISMN station."
                )

    for name in TIME_ARRAYS:
        shapes = [g[name].shape for g in groups]
        dtypes = {str(g[name].dtype) for g in groups}
        if len(dtypes) != 1:
            raise ValueError(f"{year}: {name} dtype differs across quarters: {dtypes}")
        if any(s[1] != n for s in shapes):
            raise ValueError(f"{year}: {name} pixel axis is not {n} in every quarter")

    times = [np.asarray(g["time"]) for g in groups]
    allt = np.concatenate(times)
    if not bool(np.all(np.diff(allt) > 0)):
        raise ValueError(f"{year}: the merged time axis is not strictly increasing")
    if len(np.unique(allt)) != len(allt):
        raise ValueError(f"{year}: the merged time axis has duplicate timestamps")

    return {
        "n_pixels": n,
        "timesteps": [int(t.shape[0]) for t in times],
        "total_timesteps": int(allt.shape[0]),
        "first_ns": int(allt[0]),
        "last_ns": int(allt[-1]),
        "dtypes": {name: str(groups[0][name].dtype) for name in TIME_ARRAYS},
    }


def merge_year(year: int, *, force: bool, dry_run: bool) -> dict | None:
    stores = [QA_DIR / f"smap_qa_{year}q{q}.zarr" for q in (1, 2, 3, 4)]
    missing = [s for s in stores if not s.is_dir()]
    if missing:
        raise FileNotFoundError(f"{year}: missing quarterly store(s): {[m.name for m in missing]}")

    facts = verify(year, stores)
    out = OUT_DIR / f"smap_qa_{year}.zarr"
    if out.exists() and not force:
        print(f"  {year}: {out.name} exists, skipping (use --force to rebuild)")
        return None
    if dry_run:
        print(
            f"  {year}: would write {out.name} "
            f"T={facts['total_timesteps']} N={facts['n_pixels']} "
            f"(from {facts['timesteps']})"
        )
        return facts

    groups = [zarr.open_group(s, mode="r") for s in stores]
    n = facts["n_pixels"]
    t_total = facts["total_timesteps"]

    dest = zarr.open_group(out, mode="w", zarr_format=3)
    dest.attrs.update(
        {
            "merged_from": [s.name for s in stores],
            "merge_year": year,
            "merge_time_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "merge_tool": "scripts/merge_smap_qa_yearly.py",
            "smap_grid": "smap_9km_ease_grid_2 (M09 land, 1 608 531 px)",
            "note": (
                "Time concatenation of four quarterly QA stores on an identical "
                "pixel axis. Per-pass layout: no plain `sm` array. Full "
                "per-granule ISO-19139 metadata stays in the four source stores."
            ),
        }
    )

    for name in STATIC_ARRAYS:
        arr = groups[0][name]
        dest.create_array(
            name,
            shape=arr.shape,
            chunks=arr.shape,
            dtype=arr.dtype,
            compressors=list(arr.compressors),
        )
        dest[name][...] = arr[...]

    src_time = groups[0]["time"]
    dest.create_array(
        "time",
        shape=(t_total,),
        chunks=src_time.shape,
        dtype=src_time.dtype,
        compressors=list(src_time.compressors),
    )
    dest["time"][...] = np.concatenate([np.asarray(g["time"]) for g in groups])

    for name in TIME_ARRAYS:
        src = groups[0][name]
        dest.create_array(
            name,
            shape=(t_total, n),
            chunks=(t_total, CHUNK_COLS),
            dtype=src.dtype,
            compressors=list(src.compressors),
        )
        offset = 0
        for g in groups:
            k = g[name].shape[0]
            dest[name][offset : offset + k, :] = g[name][...]
            offset += k
        assert offset == t_total, f"{year}: wrote {offset} of {t_total} timesteps for {name}"

    q4r = out / ".q4r"
    q4r.mkdir(exist_ok=True)
    for name in CARRIED:
        src_file = stores[0] / ".q4r" / name
        if src_file.is_file():
            shutil.copy2(src_file, q4r / name)
    (q4r / "merge.json").write_text(
        json.dumps(
            {
                "merged_from": [str(s) for s in stores],
                "year": year,
                "facts": facts,
                "pixel_axis_verified": "bit-identical lat/lon/gpi/land_pixel_id across quarters",
                "carried_from_q1": list(CARRIED),
                "not_carried": (
                    "product_metadata.json — per-granule ISO-19139 rows do not "
                    "compose into a merged store; it stays in the sources"
                ),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        f"  {year}: wrote {out.name} T={t_total} N={n} "
        f"({', '.join(str(s) for s in facts['timesteps'])})"
    )
    return facts


def parse_years(spec: str) -> list[int]:
    """``2017-2021`` or ``2019,2020``."""
    if "-" in spec:
        lo, hi = (int(x) for x in spec.split("-", 1))
        return list(range(lo, hi + 1))
    return [int(x) for x in spec.split(",") if x]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--years", default="2017-2021", help="e.g. 2017-2021 or 2019,2020")
    ap.add_argument("--force", action="store_true", help="overwrite an existing merge")
    ap.add_argument("--dry-run", action="store_true", help="verify only, write nothing")
    args = ap.parse_args()

    print(f"SMAP QA quarterly -> yearly  (source {QA_DIR}, output {OUT_DIR})")
    for year in parse_years(args.years):
        merge_year(year, force=args.force, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
