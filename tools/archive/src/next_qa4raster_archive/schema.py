"""Archive schema constants — the single definition of the on-disk format.

This module owns every name and version that appears in an archive
store. It is the machine-readable half of
[`specs/SPEC-archive.md`](../../../../specs/SPEC-archive.md)
§ On-disk layout; the prose there is the human-readable half, and the
two must not drift.

Nothing here reads or writes data. Constants only, so that the writer,
the reader, the manifest, and the tests all agree on names by importing
the same object rather than by re-spelling string literals.
"""

from __future__ import annotations

from typing import Final, Literal

# ---------------------------------------------------------------------------
# Format version
# ---------------------------------------------------------------------------

#: Bumped whenever the on-disk layout changes in a way an older reader
#: cannot handle. Follows the same integer convention as
#: `.q4r/chunk_hint.json`'s `version` field
#: (`specs/SPEC-convert.md:400`), so the manifest and the store agree on
#: what they contain.
#:
#: A reader that sees a version it does not implement MUST raise, not
#: degrade: a silently best-effort read of a future archive is how a
#: dataset gets quietly wrong. Bumping this is an "Ask first" item
#: (`specs/SPEC-archive.md` § Boundaries) because every existing archive
#: must remain readable or be migrated.
ARCHIVE_FORMAT_VERSION: Final[int] = 1

#: Root-attribute key under which :data:`ARCHIVE_FORMAT_VERSION` is
#: written and read. The manifest carries the same key and the same
#: integer; the writer cross-checks they agree.
ARCHIVE_FORMAT_VERSION_KEY: Final[str] = "archive_format_version"

# ---------------------------------------------------------------------------
# Group layout
# ---------------------------------------------------------------------------

#: Observation time axis. 1-D ``int64`` of nanoseconds since the Unix
#: epoch, one entry per observation, in source order. Gaps are
#: preserved as gaps — `U` is the number of source observations
#: present, never the number of days in the calendar year.
TIME_ARRAY: Final[str] = "time"

#: Product-specific observation index (e.g. per-file provenance keys).
OBS_ARRAY: Final[str] = "obs"

#: Sidecar directory, matching `convert`'s `.q4r/` convention.
SIDECAR_DIR: Final[str] = ".q4r"

#: Per-file inventory with checksums. Written on every slice; it is what
#: makes the archive trustworthy after the source is gone.
MANIFEST_NAME: Final[str] = "manifest.json"

#: Suffix for the optional boolean no-data mask. Emitted ONLY when the
#: source cannot express its sentinel as a zarr v3 `fill_value`. Both
#: observed sources can, so in practice this array is absent.
FILL_MASK_SUFFIX: Final[str] = "_fill_mask"

#: Root-attribute keys. Mirrors the manifest's top-level keys so a slice
#: is self-describing even if `.q4r/manifest.json` is separated from it.
ATTR_PRODUCT: Final[str] = "product"
ATTR_YEAR: Final[str] = "year"
ATTR_SOURCE_PATH: Final[str] = "source_path"
ATTR_GRID: Final[str] = "grid"
#: FY-3 only. Read from each source file and recorded per slice; it is
#: metadata, not an array axis. Observed: FY3B "A", FY3C "D", FY3D "A".
ATTR_PASS: Final[str] = "pass"

# ---------------------------------------------------------------------------
# Source geometry
# ---------------------------------------------------------------------------

#: Both products ship a regular global 0.1-degree geographic grid.
#: Measured 2026-10-02 (Task 109) from
#: `F:/DATA/数据集/2017/SmC_MERG_Day_20170101_Global.hdr` (NSMC) and from
#: the GeoTIFF `ModelPixelScale` / `ModelTiepoint` tags (FY-3).
#:
#: The repo's `presets/README.md` and `docs/performance-envelope.md` call
#: the NSMC grid 0.25 degrees. That is wrong — the headers declare 3600
#: x 1800 at 0.1. It does not affect the QA pipeline, which regrids to
#: the SMAP 9 km M09 grid anyway, but the archive preserves the *native*
#: grid, so sizing the archive from 0.25 would under-size it.
GRID_KIND_REGULAR_LATLON: Final[str] = "regular_latlon"
N_LAT: Final[int] = 1800
N_LON: Final[int] = 3600
LAT0: Final[float] = 90.0
LON0: Final[float] = -180.0
DLAT: Final[float] = -0.1
DLON: Final[float] = 0.1
CRS: Final[str] = "WGS-84"

#: FY-3 TIFF structure, measured. `RowsPerStrip = 1` means 1 800 strips,
#: each exactly `N_LON * 4 = 14_400` bytes. The strips are a storage
#: detail the decoder consumes internally; the archive does not expose
#: them. Recorded here so the decoder's expectations are declared rather
#: than rediscovered.
FY3_ROWS_PER_STRIP: Final[int] = 1
FY3_STRIP_BYTES: Final[int] = N_LON * 4

# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------

Product = Literal["nsmc", "fy3b", "fy3c", "fy3d"]

PRODUCTS: Final[tuple[Product, ...]] = ("nsmc", "fy3b", "fy3c", "fy3d")

#: Products whose source declares its own no-data value. NSMC's ENVI
#: headers declare nothing, so its sentinel can only come from config.
SELF_DECLARING_SENTINEL: Final[frozenset[str]] = frozenset({"fy3b", "fy3c", "fy3d"})

#: Measured archive ranges, from the `F:` inventory of 2026-10-02.
#: Each platform is a separate product with its own years, so a sweep
#: never crosses into a year the platform does not cover.
PRODUCT_YEARS: Final[dict[str, tuple[int, int]]] = {
    "nsmc": (2002, 2024),
    "fy3b": (2010, 2019),
    "fy3c": (2013, 2020),
    "fy3d": (2018, 2024),
}

#: Measured FY-3 pass letters. Recorded per file by the archiver rather
#: than assumed from this table — the table documents what was observed,
#: and a source that disagrees is recorded as it actually is.
PRODUCT_PASS: Final[dict[str, str]] = {"fy3b": "A", "fy3c": "D", "fy3d": "A"}


def is_supported_product(product: str) -> bool:
    """Return whether `product` is one this schema version knows."""
    return product in PRODUCTS
