"""ISMN "Variables stored in separate files (Header+values)" filename schema.

Vendored from the deprecated sibling
``D:/1_Sources/neo_qa4raster/src/neo_qa4raster/readers/ismn_header/schema.py``
(sibling license: MIT). Pure-Python dataclasses + FNV-1a 64-bit hash —
no sibling-package imports, no new runtime deps. The on-disk filename
convention is documented inline.

Used by :mod:`.parser_ismn` (vendored) and :class:`.ismn_stm.IsmnStmReader`
(this repo's STM-direct reader, per ADR-0030).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

#: Maps the two-letter code baked into the filename to the ISMN short_name
#: used downstream.
VARIABLE_CODES: dict[str, str] = {
    "sm": "soil_moisture",
    "ts": "soil_temperature",
    "p": "precipitation",
    "ta": "air_temperature",
    "swe": "snow_water_equivalent",
    "sd": "snow_depth",
    "ssm": "soil_suction",
}

_DATE_RE = re.compile(r"^\d{8}$")
_FLOAT_RE = re.compile(r"^-?\d+\.\d+$")


@dataclass(frozen=True)
class SensorId:
    """Stable identity of one (network, station, sensor) tuple."""

    network: str
    station: str
    variable: str  # raw filename token (e.g. "sm")
    variable_short_name: str  # canonical short name (e.g. "soil_moisture")
    depth_from: float
    depth_to: float
    instrument: str
    gpi: int  # assigned by the converter (deterministic, see ``stable_gpi``)

    @property
    def key(self) -> tuple:
        return (
            self.network,
            self.station,
            self.variable,
            self.depth_from,
            self.depth_to,
            self.instrument,
        )


def parse_sensor_filename(path: Path) -> SensorId | None:
    """Return the :class:`SensorId` encoded in the filename, or ``None``.

    Returns ``None`` for any file we cannot interpret as a per-sensor data
    file (notably ``*_static_variables.csv`` and ``*.csv`` in general).
    """
    name = path.name
    if not name.endswith(".stm"):
        return None
    stem = name[: -len(".stm")]
    parts = stem.split("_")
    # Strict shape: <net>_<net>_<station>_<var>_<from>_<to>_<instr>_<date1>_<date2>
    if len(parts) != 9:
        return None
    if not (_DATE_RE.match(parts[-1]) and _DATE_RE.match(parts[-2])):
        return None
    if not (_FLOAT_RE.match(parts[4]) and _FLOAT_RE.match(parts[5])):
        return None
    variable = parts[3]
    if variable not in VARIABLE_CODES:
        return None
    return SensorId(
        network=parts[0],
        station=parts[2],
        variable=variable,
        variable_short_name=VARIABLE_CODES[variable],
        depth_from=float(parts[4]),
        depth_to=float(parts[5]),
        instrument=parts[6],
        gpi=-1,  # assigned later by the reader via stable_gpi()
    )


def stable_gpi(path: Path) -> int:
    """Compute a stable 64-bit integer gpi for a ``.stm`` file.

    Uses the FNV-1a 64-bit hash over the path string so the mapping is
    deterministic across machines and Python versions — important for
    cache stability. The result is mapped into the signed int64 range
    so it fits in Parquet's ``int64`` column type (and in numpy's
    ``int64`` dtype consumed by ``ReadResult.meta``).

    The sibling's ``stable_gpi`` took ``(network, station, sensor_key)``
    and concatenated them; here we hash the absolute path directly,
    which carries the network + station + variable + depth + instrument
    + start/end dates + sensor identity encoded in the filename. That
    collapses two function calls into one for the common case in
    ``IsmnStmReader._discover_stm_files``.
    """
    payload = str(path.resolve()).replace("\\", "/")
    h = 0xCBF29CE484222325
    for byte in payload.encode("utf-8"):
        h ^= byte
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    # Map [0, 2^64) → [-(2^63), 2^63 - 1] by subtracting 2^63 if needed.
    if h >= (1 << 63):
        h -= (1 << 64)
    return h