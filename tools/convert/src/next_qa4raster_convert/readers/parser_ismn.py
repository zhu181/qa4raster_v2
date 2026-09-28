"""Pure parsers for ISMN ``.stm`` files (no I/O beyond opening the file).

Vendored from the deprecated sibling
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/ismn_header/parser.py``
(sibling license: MIT). The only change from the sibling is the import
rewrite at the top of the file (``neo_qa4raster.readers.ismn_header.schema``
→ ``next_qa4raster_convert.readers.schema_ismn``); the parser logic itself
is preserved verbatim because it is pure stdlib + a vendored schema
module that has no further dependencies.

The format is documented inline. We split header parsing from value parsing
so the converter can stream large files without keeping the whole thing
in memory.

Public API:
    * :class:`StmHeader` — static header fields for one ``.stm`` file.
    * :class:`SensorRows` — a sensor + its parsed rows.
    * :func:`parse_header` — parse the first line of a ``.stm`` file.
    * :func:`iter_value_rows` — yield ``(timestamp, value, flag, orig_flag)``
      rows from data lines.
    * :func:`parse_stm_header` — header only, no value rows (grid discovery).
    * :func:`parse_stm_file` — parse one ``.stm`` file end-to-end.
"""

# Vendored from the sibling verbatim; docstring examples contain literal
# ISMN header lines that exceed the project's 100-column line limit.
# ruff: noqa: E501

from __future__ import annotations

import datetime as _dt
import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from next_qa4raster_convert.readers.schema_ismn import (
    SensorId,
    parse_sensor_filename,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class StmHeader:
    """Static header fields for one station's ``.stm`` file."""

    network: str
    station: str
    lat: float
    lon: float
    elevation: float
    depth_from: float
    depth_to: float
    instrument: str


@dataclass
class SensorRows:
    """A sensor and its parsed rows (one per timestamp).

    ``rows`` is a list of ``(timestamp, value, flag, orig_flag)`` tuples.
    ``flag`` is the ISMN flag (e.g. ``"G"`` for "good"); ``orig_flag`` is
    the provider's original flag. Both default to ``""`` when the source
    line omits them.
    """

    sensor: SensorId
    rows: list[tuple[_dt.datetime, float, str, str]] = field(default_factory=list)


# The first header line uses fixed-width tokens with ``>=1`` whitespace
# separators. The first three fields (network, network, station) may
# themselves contain spaces — we therefore scan from the right and split
# off the five numeric/short trailing tokens. The instrument may span
# several whitespace-separated tokens, so its token count must be derived
# from the filename (one `_`-separated token) — see ``parse_header`` below.


def parse_header(
    line: str,
    instrument_token_count: int | None = None,
    station_name: str | None = None,
) -> StmHeader:
    """Parse the first line of a ``.stm`` file.

    The line looks like (verbatim, may exceed 100 columns)::

        AACES      AACES      Farm01          -34.77682 143.66369                 72.0 0.0000 0.0500 ThetaProbe ML2X

    The numeric fields occupy 5 consecutive tokens somewhere after the
    station name. The instrument occupies whatever follows depth_to. We
    locate the numeric run by scanning for the first index where 5
    consecutive tokens parse cleanly as floats **and the sixth token
    after them does not** — that index is the position of ``lat``. The
    first 2 tokens are the doubled network prefix; everything between
    them and ``lat`` is the (possibly multi-token) station name.

    **Pass ``station_name`` whenever the filename is available.** Both
    ends of the numeric run can be ambiguous, and the run alone cannot
    disambiguate them:

    * a **numeric station name** (the HOBE network names its stations
      ``1.01``, ``1.02``, ...) extends the float run to the *left*, so a
      bare "first run of 5 floats" scan starts one token early and
      silently shifts lat/lon/elevation/depth/instrument;
    * a **numeric instrument** (the ROMPS network uses ``107``) extends
      it to the *right*, so taking the *last* 5 floats of the run starts
      one token late.

    Both produce a 6-float run, and the shape is identical, so the run
    carries no signal. The station name from the filename does: the
    correct ``lat_idx`` is the one where ``parts[2:i]`` rejoins to it.

    Without ``station_name`` this falls back to the "5 floats followed by
    a non-float" heuristic, which is correct for the ordinary case
    (alphabetic station, non-numeric instrument) that the vast majority
    of the archive uses.
    """
    parts = line.split()
    if len(parts) < 8:
        raise ValueError(f"Malformed .stm header: {line!r}")

    lat_idx = None
    if station_name is not None:
        # Authoritative: the filename's station name pins the start.
        for i in range(3, len(parts) - 4):
            if " ".join(parts[2:i]) != station_name:
                continue
            if all(_is_float(parts[i + j]) for j in range(5)):
                lat_idx = i
                break
    if lat_idx is None:
        # Heuristic fallback (see the docstring).
        for i in range(2, len(parts) - 5):
            if not all(_is_float(parts[i + j]) for j in range(5)):
                continue
            if _is_float(parts[i + 5]):
                # The float run continues past this index, so this is
                # not the tail -- the scan started early on a numeric
                # station name.
                continue
            lat_idx = i
            break
    if lat_idx is None:
        raise ValueError(f"Could not find numeric tail in: {line!r}")

    lat = float(parts[lat_idx])
    lon = float(parts[lat_idx + 1])
    elev = float(parts[lat_idx + 2])
    depth_from = float(parts[lat_idx + 3])
    depth_to = float(parts[lat_idx + 4])
    instrument = " ".join(parts[lat_idx + 5 :])

    network = parts[0]
    station = " ".join(parts[2:lat_idx])
    return StmHeader(
        network=network,
        station=station,
        lat=lat,
        lon=lon,
        elevation=elev,
        depth_from=depth_from,
        depth_to=depth_to,
        instrument=instrument,
    )


def _is_float(s: str) -> bool:
    try:
        float(s)
    except ValueError:
        return False
    return True


def iter_value_rows(
    lines: Iterable[str],
) -> Iterator[tuple[_dt.datetime, float, str, str]]:
    """Yield ``(timestamp, value, flag, orig_flag)`` rows from data lines.

    Tolerates any whitespace separator. Bad rows (wrong arity, unparsable
    numbers) are logged at WARNING and skipped — the converter must keep
    running over a corrupt .stm rather than aborting the whole station.
    """
    for lineno, raw in enumerate(lines, start=2):
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 3:
            _LOGGER.warning("Skipping malformed .stm row at line %d: %r", lineno, raw)
            continue
        try:
            ts = _dt.datetime.strptime(f"{parts[0]} {parts[1]}", "%Y/%m/%d %H:%M")
        except ValueError:
            _LOGGER.warning("Skipping unparseable timestamp at line %d: %r", lineno, raw)
            continue
        try:
            value = float(parts[2])
        except ValueError:
            _LOGGER.warning("Skipping unparseable value at line %d: %r", lineno, raw)
            continue
        flag = parts[3] if len(parts) >= 4 else ""
        orig_flag = parts[4] if len(parts) >= 5 else ""
        yield ts, value, flag, orig_flag


#: Canonical key format for :func:`iter_timestamp_keys`.
TIMESTAMP_KEY_FORMAT = "%Y/%m/%d %H:%M"

#: The UTC calendar day inside a :data:`TIMESTAMP_KEY_FORMAT` key. Keys are
#: fixed-width, so the day is always the first 10 characters — collapsing to
#: a day is a string slice, not a parse (rev M).
DAY_KEY_FORMAT = "%Y/%m/%d"
DAY_KEY_LENGTH = len("YYYY/MM/DD")


def iter_timestamp_keys(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """Yield ``(timestamp_key, flag)`` per data line, cheaply.

    A deliberately lazy sibling of :func:`iter_value_rows`: it builds
    **no** ``datetime`` and **no** ``float`` per row, so it costs a
    ``split`` and two string operations. ``timestamp_key`` is the raw
    ``"YYYY/MM/DD HH:MM"`` string.

    **Why the key is usable for period filtering.** Both components are
    fixed-width and zero-padded, so lexicographic order over the key
    string is chronological order. A caller can therefore filter to a
    period with two string comparisons and reserve ``strptime`` for the
    handful of rows it actually keeps.

    **Why it exists (Task 91).** :meth:`IsmnStmReader.read` needs the
    in-window timestamp *union* before it can size its output array, and
    computing that with :func:`iter_value_rows` meant paying
    ``strptime`` for every observation in the archive — hundreds of
    millions of them — purely to learn how many distinct timestamps
    exist. This iterator answers the same question for a fraction of the
    CPU.

    Rows with fewer than 3 fields are skipped, matching
    :func:`iter_value_rows`. An unparseable timestamp cannot be detected
    here without the ``strptime`` this function exists to avoid; such a
    row is dropped later by :func:`iter_value_rows` in the filling pass,
    so it never reaches the output either way.
    """
    for raw in lines:
        parts = raw.split()
        if len(parts) < 3:
            continue
        flag = parts[3] if len(parts) >= 4 else ""
        yield f"{parts[0]} {parts[1]}", flag


def _derive_header(path: Path, lines: list[str]) -> tuple[StmHeader | None, SensorId | None]:
    """Derive ``(header, sensor_id)`` from a ``.stm`` file's first line.

    Shared by :func:`parse_stm_header` (which passes only line 0) and
    :func:`parse_stm_file` (which passes every line). Keeping this in one
    place is what guarantees the two entry points agree on what a usable
    file is and on how the sensor id is stamped.

    ``lines`` may be a one-element list; only ``lines[0]`` is read.
    Returns ``(None, None)`` when the file is empty or the header will
    not parse — two of the three cases :func:`parse_stm_file` has always
    treated as "skip this file". (The third, a filename that does not
    match the ISMN convention, is checked by both callers *before* they
    open the file, so a bad name never costs an open.)
    """
    if not lines:
        return None, None

    sensor_id = parse_sensor_filename(path)
    if sensor_id is None:
        return None, None

    # The filename's station name pins where the numeric tail starts. It
    # is the only disambiguator for headers whose station name or
    # instrument is itself numeric -- see ``parse_header``.
    try:
        header = parse_header(lines[0], station_name=sensor_id.station)
    except ValueError as exc:
        _LOGGER.warning("Could not parse header in %s: %s", path, exc)
        return None, None

    # Stamp the in-header depth/instrument back into the SensorId (filename
    # is the source of truth for the variable, but depths/instrument may
    # have been auto-formatted slightly differently from the file).
    sensor_id = SensorId(
        network=sensor_id.network,
        station=sensor_id.station,
        variable=sensor_id.variable,
        variable_short_name=sensor_id.variable_short_name,
        depth_from=header.depth_from,
        depth_to=header.depth_to,
        instrument=header.instrument,
        gpi=sensor_id.gpi,
    )
    return header, sensor_id


def parse_stm_header(path: Path) -> tuple[StmHeader | None, SensorId | None]:
    """Parse only a ``.stm`` file's header -- **no value rows are read**.

    Returns ``(header, sensor_id)``, or ``(None, None)`` for a file that
    is not usable ISMN (bad filename, empty file, unparseable header) --
    exactly the files :func:`parse_stm_file` skips.

    **Why this exists (Task 85, after the measured Task 83 discovery
    cost).** ``IsmnStmReader.grid`` needs only the header: the sensor
    identity (for the depth / variable filters) and ``lat`` / ``lon``
    (for the bbox filter). It has no use for the value rows, yet it
    obtained them via :func:`parse_stm_file`, which ``readlines()`` the
    whole file and runs :func:`iter_value_rows` over every data line. On
    the all-networks ISMN archive that made grid discovery parse 100% of
    the data (tens of GB) purely to count files, and ``read()`` then
    parsed all of it a second time. This function reads line 0 and stops.

    The two entry points cannot disagree about a file's identity because
    both delegate to :func:`_derive_header`.
    """
    if parse_sensor_filename(path) is None:
        return None, None
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            first = fh.readline()
    except OSError as exc:
        _LOGGER.warning("Could not read %s: %s", path, exc)
        return None, None
    return _derive_header(path, [first] if first else [])


def parse_stm_file(path: Path) -> tuple[StmHeader | None, list[SensorRows]]:
    """Parse one ``.stm`` file.

    Returns ``(header, sensors)``. ``header`` is ``None`` if the file's
    filename does not match the ISMN convention (caller should skip the
    file). Each :class:`SensorRows` entry holds the parsed rows for one
    sensor. Multiple sensors may appear in one file (one row group per
    (variable, depth, instrument)); we return one entry per sensor so the
    converter can stream rows directly into a columnar table.
    """
    sensor_id = parse_sensor_filename(path)
    if sensor_id is None:
        return None, []

    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError as exc:
        _LOGGER.warning("Could not read %s: %s", path, exc)
        return None, []

    header, sensor_id = _derive_header(path, lines)
    if header is None or sensor_id is None:
        return None, []

    rows = list(iter_value_rows(lines[1:]))
    sensor_rows = SensorRows(sensor=sensor_id, rows=rows)
    return header, [sensor_rows]
