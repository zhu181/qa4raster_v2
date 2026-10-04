"""Generate the per-product-year archive configs (Tasks 118 / 119).

One config per product-year, written to `presets/archive/<product>_<year>.json`.
Generated rather than hand-written because 44 near-identical files is
exactly the case where a copy-paste typo lands in year 14 and is not
noticed for years.

The grid block is the **measured** source geometry (Task 111): 1800 x
3600 at 0.1 deg, the source's own `map info` / GeoTIFF tiepoint, not the
0.25 deg figure that still appears in older repo docs. Both products
share it, which is why the archive has one array shape for both.

`fill_value` is `NaN` for every product: NSMC's headers declare no
ignore value and the pixels are NaN; FY-3's `GDAL_NODATA` is `"nan"`.
The archiver has no default for it by design.

The year ranges and pass letters come from `schema.PRODUCT_YEARS` /
`PRODUCT_PASS` — the same measured tables the archiver validates
against — so a config can never claim a year the platform does not have.

Idempotent: re-running overwrites with identical content.
"""

from __future__ import annotations

import json
from pathlib import Path

from next_qa4raster_archive.schema import PRODUCT_PASS, PRODUCT_YEARS, PRODUCTS

REPO = Path(__file__).resolve().parents[3]
OUT_DIR = REPO / "presets" / "archive"

NSMC_ROOT = "F:/DATA/\u6570\u636e\u96c6"
FY3_ROOT = "F:/DATA/\u9a8c\u8bc1\u6570\u636e/\u536b\u661f\u6570\u636e"

GRID = {
    "kind": "regular_latlon",
    "nlat": 1800,
    "nlon": 3600,
    "lat0": 90.0,
    "lon0": -180.0,
    "dlat": -0.1,
    "dlon": 0.1,
    "crs": "WGS-84",
}


def config_for(product: str, year: int) -> dict:
    if product == "nsmc":
        return {
            "product": "nsmc",
            "year": year,
            "source_path": f"{NSMC_ROOT}/{year}",
            "grid": GRID,
            "variables": [
                {
                    "name": "soil_moisture",
                    "dtype": "float32",
                    "fill_value": "NaN",
                    # One file per day: SmC_MERG_Day_YYYYMMDD_Global.img
                    "source": {"format": "envi_bsq", "pattern": "SmC_MERG_Day_*_Global.img"},
                }
            ],
        }

    platform = product.upper()
    letter = PRODUCT_PASS[product]
    return {
        "product": product,
        "year": year,
        # The per-year directory under the platform's own folder, so a
        # config can never sweep a year the platform does not cover.
        "source_path": f"{FY3_ROOT}/{platform}/{year}",
        "pass": letter,
        "grid": GRID,
        "variables": [
            {
                "name": "soil_moisture",
                "dtype": "float32",
                "fill_value": "NaN",
                # FY3<BCD>_MWRI_<PASS>_<YYYYMMDD>.TIFF. The product
                # module re-checks platform and pass out of every matched
                # filename, so a pattern that is too broad still cannot
                # silently ingest the wrong satellite.
                "source": {
                    "format": "geotiff",
                    "pattern": f"{platform}_MWRI_{letter}_*.TIFF",
                },
            }
        ],
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = 0
    for product in PRODUCTS:
        first, last = PRODUCT_YEARS[product]
        for year in range(first, last + 1):
            path = OUT_DIR / f"{product}_{year}.json"
            path.write_text(
                json.dumps(config_for(product, year), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            written += 1
    print(f"wrote {written} config(s) to {OUT_DIR}")

    # Fail here rather than 20 minutes into a sweep: every config must
    # parse, and every year must exist on disk.
    from next_qa4raster_archive.config import parse_config

    bad: list[str] = []
    for path in sorted(OUT_DIR.glob("*.json")):
        try:
            cfg = parse_config(json.loads(path.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001 - reported below
            bad.append(f"{path.name}: config invalid: {exc}")
            continue
        if not cfg.source_path.is_dir():
            bad.append(f"{path.name}: source_path missing: {cfg.source_path}")
            continue
        matches = sorted(cfg.source_path.glob(cfg.variables[0].source.pattern))
        if not matches:
            bad.append(f"{path.name}: pattern matched no files: {matches}")
    if bad:
        print(f"PROBLEMS ({len(bad)}):")
        for line in bad:
            print("  " + line)
        return 1
    print(
        f"all {written} configs parse, their source paths exist, and every "
        f"pattern matches at least one file"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
