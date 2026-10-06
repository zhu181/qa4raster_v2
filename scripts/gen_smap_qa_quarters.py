"""Generate the SMAP L3 QA convert presets — 20 quarterly + 1 static.

The SMAP QA store family was built on 2026-09-26/10-05 by 21 convert
configs that were never tracked: they live as loose JSON next to the
output on `F:\\DATA\\smap_qa_stores` and as a git-ignored copy under
`tasks/_task131_stores/`. Per AGENTS.md "the shared workspace is the
durable memory", a build whose definition lives only on a data drive is
one `rm` away from being unexplainable. These presets are that
definition, in the repo.

Hand-writing 21 presets is a transcription error waiting to happen, so
they are generated from one builder — the same approach
`scripts/gen_fy3_quarters.py` takes for the FY-3 quarters.

Field-for-field, these reproduce the configs that actually built the
8.03 GiB. Two deliberate differences, both documented in
`presets/convert/smap_qa/README.md`:

1. **``short_name`` is per-slice.** Every one of the 21 build configs
   said ``smap_spl3smpe_2017`` — including the 2018, 2019, 2020 and
   2021 ones. A copy-paste slip that put a 2017 label in the
   ``.q4r/product_metadata.json`` of all 20 stores. The built stores
   still carry it; these presets do not repeat it.
2. **The static store is built once**, from 2017-Q1, because static
   layers do not vary in time. That matches the build
   (``n_axis_reference`` pointed at ``smap_qa_2017q1.zarr``).

Usage::

    python scripts/gen_smap_qa_quarters.py --years 2017-2021
    python scripts/gen_smap_qa_quarters.py --dry-run

.. warning::
   ``F:/DATA/smap`` — the raw granule directory these read — **no
   longer exists** (observed 2026-10-05). These presets are the
   *record* of how the QA stores were built and cannot currently be
   re-run. See ``docs/STATUS.md``.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "presets" / "convert" / "smap_qa"

# Where the built stores live, and where these presets point. This is
# the same path the Task 131 build used; it is git-ignored
# (`tasks/_*/`), so the 8.03 GiB durable copy is the one on
# `F:\DATA\smap_qa_stores`, not this one.
STORE_DIR = r"D:\1_Sources\next_qa4raster\tasks\_task131_stores"

# The quarter the static store is derived from. Static layers have no
# time axis (`SPEC-convert.md` rev U #16), so one quarter is enough.
STATIC_FROM = (2017, 1)

# SMAP L3 SPL3SMP_E (R19240) grid, as measured from the product's own
# Metadata/GridSpatialRepresentation: Row=1624, Column=3856. The
# earlier 1624 x 2436 was neither the right dimensions nor the right
# order, and 2436 is not the row count of any SMAP product.
SMAP_GRID = {
    "n_cols": 3856,
    "n_rows": 1624,
    "lon_origin": -173.675,
    "lat_origin": 85.044,
    "dx": 0.22125,
    "dy": 0.22125,
    "crs": "EPSG:6933",
}

# The four time-varying arrays. The AM and PM half-orbit passes are
# separate arrays per SPEC-convert.md rev U #15, and
# retrieval_qual_flag is dropped per #18: the store keeps
# surface_flag with every bit unfiltered, for a validator to apply.
MEASUREMENT_EXTRAS = {
    "sm_am": {
        "path": "Soil_Moisture_Retrieval_Data_AM/soil_moisture",
        "kind": "measurement",
    },
    "sm_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/soil_moisture_pm",
        "kind": "measurement",
    },
    "surface_flag_am": {"path": "Soil_Moisture_Retrieval_Data_AM/surface_flag"},
    "surface_flag_pm": {"path": "Soil_Moisture_Retrieval_Data_PM/surface_flag_pm"},
}

# The 19 static layers, as 5 AM/PM pass pairs. Spelled out in full
# rather than templated: the PM members are _pm-suffixed in the
# product itself, and a templated path that guessed the suffix wrong
# would silently read the AM layer twice.
STATIC_EXTRAS = {
    "EASE_column_index": {
        "path": "Soil_Moisture_Retrieval_Data_AM/EASE_column_index",
        "kind": "flag",
    },
    "EASE_column_index_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/EASE_column_index_pm",
        "kind": "flag",
    },
    "EASE_row_index": {
        "path": "Soil_Moisture_Retrieval_Data_AM/EASE_row_index",
        "kind": "flag",
    },
    "EASE_row_index_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/EASE_row_index_pm",
        "kind": "flag",
    },
    "grid_surface_status": {
        "path": "Soil_Moisture_Retrieval_Data_AM/grid_surface_status",
        "kind": "flag",
    },
    "grid_surface_status_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/grid_surface_status_pm",
        "kind": "flag",
    },
    "soil_moisture_error": {
        "path": "Soil_Moisture_Retrieval_Data_AM/soil_moisture_error",
        "kind": "measurement",
    },
    "soil_moisture_error_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/soil_moisture_error_pm",
        "kind": "measurement",
    },
    "tb_time_seconds": {
        "path": "Soil_Moisture_Retrieval_Data_AM/tb_time_seconds",
        "kind": "measurement",
    },
    "tb_time_seconds_pm": {
        "path": "Soil_Moisture_Retrieval_Data_PM/tb_time_seconds_pm",
        "kind": "measurement",
    },
}

STATIC_LAYERS = {
    "EASE_column_index": {
        "pass_pair": ["EASE_column_index", "EASE_column_index_pm"],
        "kind": "integer",
        "fill_value": 65534,
    },
    "EASE_row_index": {
        "pass_pair": ["EASE_row_index", "EASE_row_index_pm"],
        "kind": "integer",
        "fill_value": 65534,
    },
    "grid_surface_status": {
        "pass_pair": ["grid_surface_status", "grid_surface_status_pm"],
        "kind": "integer",
        "fill_value": 65534,
    },
    "soil_moisture_error": {
        "pass_pair": ["soil_moisture_error", "soil_moisture_error_pm"],
        "kind": "float",
    },
    "tb_time_seconds": {
        "pass_pair": ["tb_time_seconds", "tb_time_seconds_pm"],
        "kind": "float",
    },
}

# 256, not the 4096 the yearly presets use. Measured during the Task
# 131 build: a quarter is ~91 x 1 608 531 float32, and at 4096 the
# converter's peak RSS left no headroom on a 31.9 GB box. These
# quarterly stores are the ones that had to fit.
CHUNK_HINT_PIXELS = 256

# "off", not "mtime". The Task 131 build re-ran 2020-Q1 deliberately
# (2020-01-04 was re-downloaded and replaced), and an mtime-keyed
# build would have skipped it as up to date.
IDEMPOTENCY = "off"

DOC = (
    "SMAP L3 passive soil moisture (SPL3SMP_E, R19240), one quarter, "
    "to the M09 9 km EASE-Grid 2.0 QA store. rev U: the grid is "
    "3856 x 1624 as measured from the product's own "
    "Metadata/GridSpatialRepresentation (Row=1624, Column=3856). The AM "
    "and PM half-orbit passes are four separate arrays (sm_am, sm_pm, "
    "surface_flag_am, surface_flag_pm) per decision #15, and "
    "retrieval_qual_flag is dropped per #18 -- the store keeps "
    "surface_flag, and every flag bit is preserved unfiltered for a "
    "validator to apply later. COMPARABILITY: a store built from this "
    "preset is NOT comparable with one gated on `FIL_BITMASK bits=1` "
    "on retrieval_qual_flag, because the set of retained pixels and "
    "the set of retained variables both differ. NOTE: this store has "
    "no `sm` array, so it is NOT a drop-in input for a validate preset "
    "that asks for `sm` -- see presets/convert/smap_qa/README.md."
)


def _quarters(year: int) -> list[tuple[str, date, date]]:
    """Calendar quarters, as (label, start, end)."""
    out = []
    for q in range(4):
        first = date(year, 3 * q + 1, 1)
        nxt = date(year + 1, 1, 1) if q == 3 else date(year, 3 * q + 4, 1)
        out.append((f"q{q + 1}", first, nxt - timedelta(days=1)))
    return out


def _reader_options(static: bool) -> dict:
    opts = {
        "format": "hdf5_smap",
        "grid": dict(SMAP_GRID),
        "regrid_target_grid": "smap_9km_ease_grid_2",
        "path_template": "{year}.{month}.{day}/SMAP_L3_SM_P_E_{year}{month}{day}_R19240_001.h5",
        "filename_glob": "*.h5",
        "date_regex": r"(20\d{2})\.(\d{2})\.(\d{2})",
        "date_groups": {"year": 1, "month": 2, "day": 3},
        "date_format": "%Y.%m.%d",
        "extras": dict(MEASUREMENT_EXTRAS),
        "valid_range": [0.0, 1.0],
        "fill_value": -9999.0,
        "parallel_io": {"enabled": True, "max_workers": 4},
    }
    if static:
        # The static store reads the AM/PM index and status layers too,
        # then folds each pair into one (N,) array.
        opts["extras"].update(STATIC_EXTRAS)
        opts["static_layers"] = {k: dict(v) for k, v in STATIC_LAYERS.items()}
    return opts


def build_quarter(year: int, label: str, start: date, end: date) -> dict:
    """One quarterly QA convert config."""
    name = f"smap_qa_{year}{label}"
    return {
        "_doc": DOC,
        "dataset": {
            "short_name": name,
            "reader": "geo_raster_file",
            "storage_path": "F:/DATA/smap",
            "variable": "sm_am",
            "bbox": [-90.0, -180.0, 90.0, 180.0],
            "reader_options": _reader_options(static=False),
        },
        "time_range": [start.isoformat(), end.isoformat()],
        "chunk_hint_pixels": CHUNK_HINT_PIXELS,
        "idempotency": IDEMPOTENCY,
        "output": f"{STORE_DIR}\\{name}.zarr",
    }


def build_static(year: int, label: str, start: date, end: date) -> dict:
    """The static ``(N,)`` store, derived from one quarter's store.

    ``n_axis_reference`` pins the pixel axis to a specific quarterly
    store so the (N,) arrays are guaranteed to be the same length and
    ordering as the (T, N) arrays they sit beside.
    """
    ref = f"smap_qa_{year}{label}.zarr"
    cfg = build_quarter(year, label, start, end)
    cfg["_doc"] = (
        "SMAP L3 static layer store, (N,) with no time axis "
        "(`SPEC-convert.md` rev U #16). A (T, N) array would assert a "
        "temporal variation that does not exist -- these 19 layers are "
        "the documented assumptions behind every retrieval, and they go "
        "to their own output form for that reason, not to save bytes. "
        "Each AM/PM pair below is folded into one array via "
        "`static_layers`. `n_axis_reference` pins the pixel axis to "
        f"{ref}."
    )
    cfg["dataset"]["reader_options"] = _reader_options(static=True)
    cfg["dataset"]["output_form"] = "static"
    cfg["dataset"]["n_axis_reference"] = f"{STORE_DIR}\\{ref}"
    cfg["output"] = f"{STORE_DIR}\\smap_static_{year}{label}.zarr"
    return cfg


def parse_years(spec: str) -> list[int]:
    if "-" in spec:
        lo, hi = (int(x) for x in spec.split("-", 1))
        return list(range(lo, hi + 1))
    return [int(x) for x in spec.split(",") if x]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--years",
        default="2017-2021",
        help="e.g. 2017-2021 or 2017,2019 (default: 2017-2021)",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would be written, write nothing",
    )
    args = ap.parse_args()

    years = parse_years(args.years)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for year in years:
        for label, start, end in _quarters(year):
            cfg = build_quarter(year, label, start, end)
            path = OUT_DIR / f"smap_qa_{year}{label}.json"
            if args.dry_run:
                print(f"would write {path.relative_to(REPO_ROOT)}")
            else:
                path.write_text(
                    json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                written.append(path)
            print(f"  smap_qa_{year}{label}  {start} .. {end}  -> {cfg['output']}")

    # One static store, from the first quarter of the first year.
    sy, sq = STATIC_FROM
    label = f"q{sq}"
    start, end = _quarters(sy)[sq - 1][1], _quarters(sy)[sq - 1][2]
    cfg = build_static(sy, label, start, end)
    path = OUT_DIR / f"smap_static_{sy}{label}.json"
    if args.dry_run:
        print(f"would write {path.relative_to(REPO_ROOT)}")
    else:
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    print(f"  smap_static_{sy}{label}  {start} .. {end}  -> {cfg['output']}")

    if not args.dry_run:
        print(f"\nwrote {len(written)} presets to {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
