"""ENVI Standard BSQ reader — the NSMC source path.

The measured NSMC files (`F:/DATA/数据集/<year>/SmC_MERG_Day_<YYYYMMDD>_Global.img`)
are ENVI Standard, `data type = 4` (float32), `interleave = bsq`, one
band, 3600 x 1800.

Three rules govern this module, all from
[`specs/SPEC-archive.md`](../../../../../specs/SPEC-archive.md)
§ The fidelity contract:

1. **Never promote the dtype.** A `float64` or `int16` source is
   returned as itself. `geo_raster_file.py:402` does
   `np.asarray(arr, dtype=np.float32)`; that is `convert`'s choice and
   it is not repeated here.
2. **Honour the file's byte order.** ENVI's `byte order = 0` is LSB,
   `= 1` is MSB. `geo_raster_file.py:347-349` parses this key and
   `_read_envi_bsq` then never uses it.
3. **Never interpret the sentinel.** `data ignore value` is reported as
   a number. Nothing is mapped to NaN — that is `convert`'s decision,
   applied later, in the reader.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from next_qa4raster_archive.errors import ArchiveError

#: ENVI `data type` code -> numpy base dtype, WITHOUT byte order.
#: Byte order is applied separately, from the `byte order` key.
_ENVI_DTYPES: dict[int, str] = {
    1: "uint8",
    2: "int16",
    3: "int32",
    4: "float32",
    5: "float64",
    6: "complex64",
    9: "complex128",
    12: "uint16",
    13: "uint32",
    14: "int64",
    15: "uint64",
}


@dataclass(frozen=True)
class EnviHeader:
    """The keys this archive cares about from an ENVI `.hdr`.

    Every field is optional except the geometry, because real headers
    vary. `data_ignore_value is None` means the source declared no
    sentinel at all — which is the measured NSMC case, and a fact worth
    preserving rather than defaulting to a number.
    """

    samples: int
    lines: int
    bands: int
    data_type: int
    interleave: str
    header_offset: int
    byte_order: int
    file_type: str = "ENVI Standard"
    description: str | None = None
    map_info: str | None = None
    data_ignore_value: float | None = None

    @property
    def shape(self) -> tuple[int, int]:
        """`(lines, samples)` — the raster as it is stored, row-major."""
        return (self.lines, self.samples)

    @property
    def is_little_endian(self) -> bool:
        return self.byte_order == 0


def _strip_braces(value: str) -> str:
    value = value.strip()
    if value.startswith("{") and value.endswith("}"):
        return value[1:-1].strip()
    return value


def parse_envi_header(path: Path) -> EnviHeader:
    """Parse an ENVI `.hdr` into an `EnviHeader`.

    Tolerates the whitespace variation real headers carry (`samples` vs
    `samples   `) by normalising keys.
    """
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ArchiveError(f"cannot read ENVI header {path}: {exc}") from exc

    fields: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        fields[key.strip().lower()] = _strip_braces(value)

    def require(key: str) -> str:
        if key not in fields:
            raise ArchiveError(f"ENVI header {path} is missing required key {key!r}")
        return fields[key]

    def optional_int(key: str, default: int) -> int:
        raw = fields.get(key)
        if raw is None or raw == "":
            return default
        try:
            return int(float(raw))
        except ValueError as exc:
            raise ArchiveError(f"ENVI header {path} has non-integer {key!r}: {raw!r}") from exc

    raw_ignore = fields.get("data ignore value")
    ignore: float | None = None
    if raw_ignore not in (None, ""):
        try:
            ignore = float(raw_ignore)  # type: ignore[arg-type]
        except ValueError:
            # Some producers write a non-numeric sentinel. Report it as
            # absent rather than guessing — guessing is a decision.
            ignore = None

    return EnviHeader(
        samples=optional_int("samples", 0),
        lines=optional_int("lines", 0),
        bands=optional_int("bands", 1),
        data_type=optional_int("data type", 4),
        interleave=fields.get("interleave", "bsq").strip().lower(),
        header_offset=optional_int("header offset", 0),
        byte_order=optional_int("byte order", 0),
        file_type=fields.get("file type", "ENVI Standard"),
        description=fields.get("description"),
        map_info=fields.get("map info"),
        data_ignore_value=ignore,
    )


def envi_dtype_to_numpy(data_type: int, byte_order: int = 0) -> np.dtype:
    """Map an ENVI `data type` code to a numpy dtype with byte order applied.

    ``byte_order`` 0 -> little-endian (``<``), 1 -> big-endian (``>``).
    The result keeps that byte order rather than being normalised to
    native, so the caller can see what the file actually said. The
    writer is responsible for normalising byte order when storing —
    that is an encoding detail, not a value change.
    """
    if data_type not in _ENVI_DTYPES:
        raise ArchiveError(f"unknown ENVI data type code {data_type}")
    base = np.dtype(_ENVI_DTYPES[data_type])
    if base.kind == "c":  # complex has no byte-order prefix semantics
        return base
    return base.newbyteorder("<" if byte_order == 0 else ">")


def read_envi_bsq(path: Path) -> np.ndarray:
    """Read an ENVI BSQ `.img` to a 2-D numpy array.

    The header is read from the sibling `.hdr`. The array is returned
    exactly as stored: original dtype, original byte order, original
    values including the sentinel. Nothing is rescaled, reordered, or
    substituted.

    Raises `ArchiveError` for an unsupported interleave, a truncated
    file, or a header whose declared size does not match its geometry.
    Silent zero-fill is never an option — an archive that quietly pads
    missing data is worse than one that fails.
    """
    img = Path(path)
    header = parse_envi_header(img.with_suffix(".hdr"))

    if header.interleave != "bsq":
        raise ArchiveError(
            f"{img.name}: interleave {header.interleave!r} is not supported; "
            "this archiver handles BSQ only (BIL/BIP would be a different "
            "pixel order, and reordering is not a faithful read)"
        )
    if header.bands != 1:
        raise ArchiveError(
            f"{img.name}: {header.bands} bands is not supported; this "
            "archiver handles single-band rasters only"
        )
    if header.samples <= 0 or header.lines <= 0:
        raise ArchiveError(f"{img.name}: header declares an empty raster")

    dtype = envi_dtype_to_numpy(header.data_type, header.byte_order)
    n_pixels = header.samples * header.lines
    expected = header.header_offset + n_pixels * dtype.itemsize

    try:
        size = img.stat().st_size
    except OSError as exc:
        raise ArchiveError(f"cannot stat {img}: {exc}") from exc
    if size < expected:
        raise ArchiveError(
            f"{img.name}: file is {size} bytes but its header declares "
            f"{expected} ({header.lines}x{header.samples} "
            f"{dtype.itemsize}-byte samples at offset {header.header_offset})"
        )

    with img.open("rb") as fh:
        values = np.fromfile(fh, dtype=dtype, count=n_pixels, offset=header.header_offset)

    if values.size != n_pixels:
        raise ArchiveError(f"{img.name}: read {values.size} samples, expected {n_pixels}")
    return values.reshape(header.shape)
