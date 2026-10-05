"""`.q4r/product_metadata.json` — the source product's own ISO-19139 metadata.

Implements `SPEC-convert.md` rev U § ".q4r/product_metadata.json". The
purpose is auditability: once the raw granules are gone, the store must
still say what produced it.

**Attributes are split by lifetime, because one flat object cannot hold
both without lying about one of them.** A product identifier, a release
tag and an algorithm version are constant across a converted window and
are written once. A UUID, a creation date, a file name and the granule's
extent differ per granule and are written as a column-oriented table
parallel to the `time` axis, so row *k* describes `time[k]`.

**The field maps are explicit rather than discovered.** Walking the
`Metadata/*` tree and copying whatever is found would make the output
shape a property of whichever granule happened to be read first, and
would silently change if the product changed. An explicit map means:

* the output has a stable, reviewable shape;
* the "exposes some but not all" rule below is well defined — it is
  measured against a known set rather than against whatever appeared;
* the two large XML blobs are **absent by construction**, not excluded
  by a filter that could be forgotten. They are not in the map at all;
  only their ``_md5`` companions are.

**Measured on the real product** (`F:/DATA/smap/2017.01.01`,
`SMAP_L3_SM_P_E_20170101_R19240_001.h5`, 650.6 MB):

* the ``Metadata/*`` tree stores its content as **HDF5 attributes on
  groups**, not as datasets — an HDF5 ``visititems`` walk finds none of
  it, so a reader that looks for datasets silently collects nothing;
* ``iso_19139_dataset_xml`` is 182 713 chars and
  ``iso_19139_series_xml`` is 32 201 — 215 KB of XML per granule;
* ``GridSpatialRepresentation/Row/dimensionSize`` is ``1624`` and
  ``.../Column/dimensionSize`` is ``3856``;
* ``DataQuality/CompletenessOmission/value`` is ``124.58759`` percent
  on that granule — **out of range**, and carried as the product's own
  claim, not as a health check.

**The DataQuality rule.** Values are copied **verbatim and not
endorsed**. ``CompletenessOmission`` reporting 124.6 % is the
product's own quality statement; parsing it into a number and writing it
next to the store's shape would turn a recorded claim into an implied
health assertion, which it is not. The strings stay strings, and
``data_quality_note`` says so in the file itself.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .errors import ConvertError

SCHEMA_VERSION = 1
SOURCE_STANDARD = "ISO 19139"

#: Where the store lives in the ``Metadata/*`` tree. An empty group name
#: means an attribute on ``Metadata`` itself.
STORE_LEVEL_FIELDS: dict[str, tuple[str, str]] = {
    "product_short_name": ("DatasetIdentification", "shortName"),
    "product_long_name": ("DatasetIdentification", "SMAPShortName"),
    "product_version": ("DatasetIdentification", "CompositeReleaseID"),
    "algorithm_title": ("ProcessStep", "algorithmTitle"),
    "algorithm_version": ("ProcessStep", "algorithmVersionID"),
    "algorithm_date": ("ProcessStep", "algorithmDate"),
    "software_version": ("ProcessStep", "SWVersionID"),
    "software_title": ("ProcessStep", "softwareTitle"),
    "grid_n_rows": ("GridSpatialRepresentation/Row", "dimensionSize"),
    "grid_n_cols": ("GridSpatialRepresentation/Column", "dimensionSize"),
    "grid_cell_geometry": ("GridSpatialRepresentation", "cellGeometry"),
    "grid_definition": ("GridSpatialRepresentation/GridDefinition", "identifier"),
    # The EASE grid's global bounds. Measured constant across six granules
    # spanning 2017-01-01 to 2021-12-31 (Task 129a), so they describe the
    # store, not a day. They were first filed per-timestep.
    "extent_west": ("Extent", "westBoundLongitude"),
    "extent_east": ("Extent", "eastBoundLongitude"),
    "extent_south": ("Extent", "southBoundLatitude"),
    "extent_north": ("Extent", "northBoundLatitude"),
    # Recorded but not inlined: see the module docstring. The *series*
    # digest is constant; the *dataset* one is not (see PER_TIMESTEP).
    "iso_19139_series_xml_md5": ("", "iso_19139_series_xml_md5"),
    "completeness_omission_unit": ("DataQuality/CompletenessOmission", "unitOfMeasure"),
    "domain_consistency": ("DataQuality/DomainConsistency", "value"),
}

#: Ordered: this is the `per_timestep.columns` order in the output.
#:
#: The `completeness_omission` / `iso_19139_dataset_xml_md5` entries were
#: first filed as store-level. They are **per-granule**: the completeness
#: statement is the product's own assessment of that day's coverage
#: (measured 124.58759 % on 2017-01-01 and 128.2966 % on 2017-01-03, both
#: above 100 % because it counts omissions against a nominal extent), and
#: the dataset XML embeds the granule's own dates and revolution numbers,
#: so its digest changes with the day. Writing one value for a whole
#: window would have put a single day's quality claim next to a store
#: spanning thousands — the `build_product_metadata` drift check caught it
#: on the first real build (Task 129a).
PER_TIMESTEP_FIELDS: dict[str, tuple[str, str]] = {
    "uuid": ("DatasetIdentification", "UUID"),
    "creation_date": ("DatasetIdentification", "creationDate"),
    "file_name": ("DatasetIdentification", "fileName"),
    "step_date_time": ("ProcessStep", "stepDateTime"),
    "range_beginning": ("Extent", "rangeBeginningDateTime"),
    "range_ending": ("Extent", "rangeEndingDateTime"),
    "start_rev_number": ("OrbitMeasuredLocation", "startRevNumber"),
    "stop_rev_number": ("OrbitMeasuredLocation", "stopRevNumber"),
    # Carried verbatim as strings — see the DataQuality rule above.
    "completeness_omission": ("DataQuality/CompletenessOmission", "value"),
    "iso_19139_dataset_xml_md5": ("", "iso_19139_dataset_xml_md5"),
}

#: Numeric casts, and only these. Grid dimensions and bounding-box
#: coordinates are genuinely numeric and are stored as numbers.
#: ``DataQuality`` values are deliberately absent from this map.
_NUMERIC_FIELDS = frozenset(
    {
        "grid_n_rows",
        "grid_n_cols",
        "extent_west",
        "extent_east",
        "extent_south",
        "extent_north",
    }
)

#: Carried into every file so the values cannot be mistaken for a verdict.
DATA_QUALITY_NOTE = (
    "Values are copied verbatim from the product and are NOT endorsed. "
    "A DataQuality value is the product's own claim about itself; a value "
    "outside its stated unit (e.g. CompletenessOmission above 100 percent) "
    "is recorded as-is, not corrected, and must not be read as a health "
    "check on this store."
)

#: The two blobs, named so the omission is deliberate and auditable.
DROPPED_BLOBS = (
    "iso_19139_dataset_xml",
    "iso_19139_series_xml",
)


def _as_text(value: Any) -> str:
    """HDF5 attributes come back as bytes, str, or numpy scalars."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, str):
        return value
    return str(value)


def _read_field(root: Any, group: str, attr: str) -> str | None:
    node = root if group == "" else root.get(group)
    if node is None:
        return None
    if attr not in node.attrs:
        return None
    return _as_text(node.attrs[attr])


def _coerce(key: str, raw: str) -> Any:
    if key not in _NUMERIC_FIELDS:
        return raw
    try:
        return int(raw) if key.startswith("grid_") else float(raw)
    except ValueError as exc:
        raise ConvertError(
            f"product metadata {key!r} is not numeric: {raw!r}",
            context={"key": key, "raw": raw},
        ) from exc


def read_granule(path: Path | str) -> tuple[dict[str, Any], list[Any]]:
    """Read one granule's metadata into ``(store_level, per_timestep_row)``.

    Returns empty containers when the file exposes no ``Metadata/*``
    tree at all — a source that has none is a supported source, not a
    failure. A file that exposes **some** fields and omits others it
    would otherwise have is a schema change, and raises; see
    :func:`build_product_metadata` for the run-level version of that
    rule.
    """
    import h5py

    with h5py.File(Path(path), "r") as f:
        if "Metadata" not in f:
            return {}, []
        meta = f["Metadata"]
        store = {
            key: _coerce(key, raw)
            for key, (group, attr) in STORE_LEVEL_FIELDS.items()
            if (raw := _read_field(meta, group, attr)) is not None
        }
        row = [
            _coerce(key, raw)
            for key, (group, attr) in PER_TIMESTEP_FIELDS.items()
            if (raw := _read_field(meta, group, attr)) is not None
        ]
    return store, row


def _partial_field_error(key: str, present: int, expected: int) -> ConvertError:
    return ConvertError(
        f"granule exposes {present} of {expected} product-metadata fields, "
        f"but not {key!r} — a partial Metadata tree is a schema change, not "
        "a gap. The rule is the same as rev N's `meta` size mismatch: a "
        "source that has none of these fields writes empty structures, and "
        "a source that has some must have all of them.",
        context={"field": key, "present": present, "expected": expected},
    )


def build_product_metadata(files: Sequence[Path | str]) -> dict[str, Any]:
    """Build the ``product_metadata.json`` document for a run.

    ``files`` must be the **same, ordered** list the store's time axis
    was built from, because ``per_timestep.rows[k]`` is defined to
    describe ``time[k]``.

    Store-level fields are taken from the first granule that has any and
    then **verified identical** on every later granule. They are
    documented as constant; if one varies, writing the first and
    discarding the rest would be a silent lie, so it is an error.
    """
    files = list(files)
    empty = {
        "version": SCHEMA_VERSION,
        "source_standard": SOURCE_STANDARD,
        "store_level": {},
        "per_timestep": {"columns": [], "rows": []},
    }
    if not files:
        return empty

    store_level: dict[str, Any] = {}
    rows: list[list[Any]] = []
    started = False
    previous_granule: Path | str = files[0]

    for path in files:
        store, row = read_granule(path)
        if not store and not row:
            # A granule with no Metadata tree at all.
            if started:
                raise ConvertError(
                    f"granule {Path(path).name} exposes no product metadata, "
                    f"but earlier granules do — a partial Metadata tree is a "
                    "schema change, not a gap.",
                    context={"file": str(path)},
                )
            continue
        if not store and not started:
            # First informative granule.
            started = True
            store_level = store
            rows.append(row)
            previous_granule = path
            continue

        if not started:
            started = True
            store_level = store
            rows.append(row)
            previous_granule = path
            continue

        # Consistency of the store-level set.
        missing = set(store_level) - set(store)
        if missing:
            # Name the source attribute as well as the output key: someone
            # debugging this is standing in front of an HDF5 file, and
            # `product_version` alone does not tell them what to look for.
            sources = {
                key: f"{STORE_LEVEL_FIELDS[key][0]}/{STORE_LEVEL_FIELDS[key][1]}"
                if STORE_LEVEL_FIELDS[key][0]
                else STORE_LEVEL_FIELDS[key][1]
                for key in sorted(missing)
            }
            raise ConvertError(
                f"granule {Path(path).name} omits store-level product metadata "
                f"{sources} that {Path(previous_granule).name} provides — a "
                "partial Metadata tree is a schema change, not a gap.",
                context={"file": str(path), "missing": sorted(missing)},
            )
        drifted = {
            k: (v, store[k]) for k, v in store_level.items() if k in store and store[k] != v
        }
        if drifted:
            first = sorted(drifted)[0]
            raise ConvertError(
                f"store-level product metadata {first!r} differs between "
                f"granules ({drifted[first][0]!r} vs {drifted[first][1]!r}); "
                "these fields are documented as constant across a window, so "
                "one does not describe the whole store.",
                context={"drifted": sorted(drifted)},
            )
        rows.append(row)
        previous_granule = path

    if not started:
        return empty

    return {
        "version": SCHEMA_VERSION,
        "source_standard": SOURCE_STANDARD,
        "store_level": store_level,
        "per_timestep": {
            "columns": list(PER_TIMESTEP_FIELDS),
            "rows": rows,
        },
        "data_quality_note": DATA_QUALITY_NOTE,
        "dropped_blobs": list(DROPPED_BLOBS),
    }


#: Reader formats whose sources can carry ISO-19139 metadata. Gating on
#: the reader rather than sniffing each file is deliberate: sniffing
#: would mean opening a source to find out whether it is the right kind
#: of file, so a synthetic, ISMN or NSMC source would fail with an
#: ``OSError`` from h5py on a store that never wanted metadata in the
#: first place.
SUPPORTED_FORMATS = frozenset({"hdf5_smap"})


def write_product_metadata(
    output: Path,
    files: Sequence[Path | str] | None,
    *,
    reader_format: str | None = None,
    unreadable: Sequence[Path | str] | None = None,
) -> Path | None:
    """Write ``.q4r/product_metadata.json``; return its path, or ``None``.

    ``files`` is ``None`` when a convert run had no source files to
    attribute (a synthetic store, or a test fixture). The file is not
    written at all in that case, rather than written empty — an absent
    file says "this run had nothing to record", which is true, whereas
    an empty one would claim a source was checked and had no metadata.

    ``reader_format`` gates the whole thing. A source whose reader is not
    in :data:`SUPPORTED_FORMATS` is not opened at all.

    ``unreadable`` names granules the reader already failed on (rev R).
    They are **excluded** rather than opened, because opening one
    re-raises the same error the reader already recovered from — a
    truncated HDF5 then takes down a build it had no part in. The
    exclusion is not silent: these paths are recorded in
    ``.q4r/source.json`` ``unreadable_files``, so a consumer can tell a
    granule that would not open from one the product stopped publishing.

    **Gating, rather than catching an open error, is still the point.**
    A blanket ``except OSError`` would swallow a *corrupt* granule that
    the reader had not already flagged and write a manifest quietly
    missing a granule it should have described — the silent-degradation
    shape this project keeps rejecting (Task 127). Only a file that is
    not already known-unreadable still propagates. Inside a supported
    format, such a granule is a real failure.
    """
    if files is None or reader_format not in SUPPORTED_FORMATS:
        return None
    if unreadable:
        skip = {Path(f).resolve() for f in unreadable}
        files = [f for f in files if Path(f).resolve() not in skip]
        if not files:
            return None
    doc = build_product_metadata(files)
    q4r = Path(output) / ".q4r"
    q4r.mkdir(parents=True, exist_ok=True)
    path = q4r / "product_metadata.json"
    path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    return path
