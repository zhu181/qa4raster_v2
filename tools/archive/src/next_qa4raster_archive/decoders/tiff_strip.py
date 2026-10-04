"""GeoTIFF strip reader — the FY-3 source path.

The measured FY-3 files (`FY3B_MWRI_A_20101111.TIFF` and siblings) are
single-band, uncompressed, little-endian (`II*`), float32,
3600 x 1800, `RowsPerStrip = 1` — 1 800 strips of exactly 14 400 bytes
each. Task 109 measured this; the earlier belief that FY-3 was a
swath with per-strip geometry was wrong.

Strips are located by their offset table and are **not** assumed
contiguous. The measured FY-3B file's first strip begins at byte
8 017 578 and its `StripOffsets` are not monotonic, so a decoder that
computes offsets arithmetically reads the wrong bytes.

The same three fidelity rules as `envi_bsq` apply: no dtype promotion,
byte order honoured end to end, and the declared no-data value is
reported rather than interpreted.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from next_qa4raster_archive.errors import ArchiveError

# --- TIFF tags this decoder needs -----------------------------------------
_TAG_IMAGE_WIDTH = 256
_TAG_IMAGE_LENGTH = 257
_TAG_BITS_PER_SAMPLE = 258
_TAG_COMPRESSION = 259
_TAG_STRIP_OFFSETS = 273
_TAG_SAMPLES_PER_PIXEL = 277
_TAG_ROWS_PER_STRIP = 278
_TAG_STRIP_BYTE_COUNTS = 279
_TAG_PLANAR_CONFIG = 284
_TAG_SAMPLE_FORMAT = 339
_TAG_MODEL_PIXEL_SCALE = 33550
_TAG_MODEL_TIEPOINT = 33922
_TAG_GDAL_NODATA = 42113

# --- Field types -> (numpy kind char, itemsize) ---------------------------
_TYPE_INFO: dict[int, tuple[str, int]] = {
    1: ("u", 1),  # BYTE
    3: ("u", 2),  # SHORT
    4: ("u", 4),  # LONG
    6: ("i", 1),  # SBYTE
    7: ("u", 1),  # UNDEFINED
    8: ("i", 2),  # SSHORT
    9: ("i", 4),  # SLONG
    11: ("f", 4),  # FLOAT
    12: ("f", 8),  # DOUBLE
    13: ("u", 4),  # IFD
}

#: TIFF `SampleFormat`: unsigned / signed / IEEE float.
_SAMPLE_FORMAT = {1: "u", 2: "i", 3: "f"}

_COMPRESSION_NONE = 1
_PLANAR_CHUNKY = 1


@dataclass(frozen=True)
class TiffInfo:
    """The IFD fields this archive needs."""

    big_endian: bool
    width: int
    height: int
    bits_per_sample: int
    sample_format: int
    rows_per_strip: int
    strip_offsets: tuple[int, ...]
    strip_byte_counts: tuple[int, ...]
    compression: int = _COMPRESSION_NONE
    samples_per_pixel: int = 1
    planar_config: int = _PLANAR_CHUNKY
    pixel_scale: tuple[float, ...] | None = None
    tiepoint: tuple[float, ...] | None = None
    gdal_nodata: str | None = None

    @property
    def endian_prefix(self) -> str:
        return ">" if self.big_endian else "<"

    @property
    def dtype(self) -> np.dtype:
        """The numpy dtype of the stored samples, byte order included.

        Derived from the file's own `BitsPerSample` and `SampleFormat`
        rather than assumed to be float32.
        """
        if self.sample_format not in _SAMPLE_FORMAT:
            raise ArchiveError(f"unsupported TIFF SampleFormat {self.sample_format}")
        if self.bits_per_sample % 8:
            raise ArchiveError(
                f"unsupported TIFF BitsPerSample {self.bits_per_sample}; "
                "sub-byte samples are not handled"
            )
        kind = _SAMPLE_FORMAT[self.sample_format]
        size = self.bits_per_sample // 8
        if (kind, size) not in {
            ("f", 4),
            ("f", 8),
            ("u", 1),
            ("u", 2),
            ("u", 4),
            ("i", 1),
            ("i", 2),
            ("i", 4),
        }:
            raise ArchiveError(f"unsupported TIFF sample layout {kind}{size}")
        return np.dtype(f"{self.endian_prefix}{kind}{size}")


@dataclass(frozen=True)
class TiffGeometry:
    """What the file says about where it sits on the globe.

    Carried through untouched. Deciding what a `ModelPixelScale` means
    for a downstream grid is a consumer's job; recording what the file
    declared is the archive's.
    """

    width: int
    height: int
    pixel_scale: tuple[float, ...] | None
    tiepoint: tuple[float, ...] | None
    gdal_nodata: str | None


def _read_tag_values(
    fh, *, type_: int, count: int, value_field: bytes, endian: str, file_size: int
) -> list:
    """Decode one IFD entry's values, inline or from its offset."""
    if type_ == 2:  # ASCII
        size = count
        raw = value_field[:4] if size <= 4 else _read_at(fh, _as_uint(value_field, endian), size)
        return [raw.split(b"\x00")[0].decode("ascii", errors="replace")]

    if type_ == 5:  # RATIONAL: unsigned long / unsigned long pairs
        raw = _values_bytes(fh, type_, count, value_field, endian, file_size)
        nums = np.frombuffer(raw, dtype=f"{endian}u4", count=count * 2)
        return [(float(nums[i * 2]), float(nums[i * 2 + 1])) for i in range(count)]

    if type_ not in _TYPE_INFO:
        raise ArchiveError(f"unsupported TIFF field type {type_}")

    raw = _values_bytes(fh, type_, count, value_field, endian, file_size)
    kind, size = _TYPE_INFO[type_]
    return np.frombuffer(raw, dtype=f"{endian}{kind}{size}", count=count).tolist()


def _values_bytes(fh, type_, count, value_field, endian, file_size) -> bytes:
    kind, size = _TYPE_INFO[type_] if type_ != 2 else ("u", 1)
    total = size * count
    if total <= 4:
        return value_field[:total]
    return _read_at(fh, _as_uint(value_field, endian), total)


def _as_uint(value_field: bytes, endian: str) -> int:
    return int(struct.unpack(f"{endian}I", value_field)[0])


def _read_at(fh, offset: int, nbytes: int) -> bytes:
    if offset < 0:
        raise ArchiveError(f"negative file offset {offset}")
    fh.seek(offset)
    data = fh.read(nbytes)
    if len(data) != nbytes:
        raise ArchiveError(
            f"file ends at {fh.tell()} but {nbytes} bytes were expected "
            f"from offset {offset}; the file is truncated"
        )
    return data


def parse_geotiff_ifd(path: Path) -> TiffInfo:
    """Parse the first IFD of a TIFF and return the fields the archive needs.

    Handles both byte orders. The measured FY-3 files are `II`
    (little-endian), but a decoder that assumes so is a decoder that
    will one day read a `MM` file as plausible-looking garbage.
    """
    path = Path(path)
    try:
        fh = path.open("rb")
    except OSError as exc:
        raise ArchiveError(f"cannot open {path}: {exc}") from exc

    with fh:
        file_size = path.stat().st_size
        header = fh.read(8)
        if len(header) < 8:
            raise ArchiveError(f"{path.name}: too short to be a TIFF")
        if header[:2] == b"II":
            big_endian = False
        elif header[:2] == b"MM":
            big_endian = True
        else:
            raise ArchiveError(
                f"{path.name}: byte-order mark {header[:2]!r} is neither "
                "'II' nor 'MM'; not a classic TIFF"
            )
        endian = ">" if big_endian else "<"
        magic, ifd_offset = struct.unpack(f"{endian}HI", header[2:8])
        if magic != 42:
            raise ArchiveError(f"{path.name}: TIFF magic is {magic}, expected 42")

        count = struct.unpack(f"{endian}H", _read_at(fh, ifd_offset, 2))[0]
        tags: dict[int, tuple[int, int, bytes]] = {}
        for i in range(count):
            entry = _read_at(fh, ifd_offset + 2 + 12 * i, 12)
            tag, type_, n = struct.unpack(f"{endian}HHI", entry[:8])
            tags[tag] = (type_, n, entry[8:12])

        def get(tag: int, default=None):
            if tag not in tags:
                return default
            type_, n, field = tags[tag]
            return _read_tag_values(
                fh,
                type_=type_,
                count=n,
                value_field=field,
                endian=endian,
                file_size=file_size,
            )

        def first(tag: int, default=None):
            values = get(tag)
            return values[0] if values else default

        offsets = tuple(int(v) for v in get(_TAG_STRIP_OFFSETS, []))
        byte_counts = tuple(int(v) for v in get(_TAG_STRIP_BYTE_COUNTS, []))
        if not offsets or not byte_counts:
            raise ArchiveError(f"{path.name}: no strip offset / byte-count table")
        if len(offsets) != len(byte_counts):
            raise ArchiveError(
                f"{path.name}: {len(offsets)} strip offsets but {len(byte_counts)} byte counts"
            )

        nodata = get(_TAG_GDAL_NODATA)
        scale = get(_TAG_MODEL_PIXEL_SCALE)
        tie = get(_TAG_MODEL_TIEPOINT)

        return TiffInfo(
            big_endian=big_endian,
            width=int(first(_TAG_IMAGE_WIDTH, 0)),
            height=int(first(_TAG_IMAGE_LENGTH, 0)),
            bits_per_sample=int(first(_TAG_BITS_PER_SAMPLE, 8)),
            sample_format=int(first(_TAG_SAMPLE_FORMAT, 1)),
            rows_per_strip=int(first(_TAG_ROWS_PER_STRIP, 1 << 30)),
            strip_offsets=offsets,
            strip_byte_counts=byte_counts,
            compression=int(first(_TAG_COMPRESSION, _COMPRESSION_NONE)),
            samples_per_pixel=int(first(_TAG_SAMPLES_PER_PIXEL, 1)),
            planar_config=int(first(_TAG_PLANAR_CONFIG, _PLANAR_CHUNKY)),
            pixel_scale=tuple(float(v) for v in scale) if scale else None,
            tiepoint=tuple(float(v) for v in tie) if tie else None,
            gdal_nodata=str(nodata[0]) if nodata else None,
        )


def read_geotiff(path: Path) -> tuple[np.ndarray, TiffGeometry]:
    """Read a single-band uncompressed GeoTIFF.

    Returns the raster and the geometry the file declared. The raster
    keeps its stored dtype and byte order; the geometry is reported
    as-is. Neither the declared `GDAL_NODATA` nor anything else is
    applied to the values.

    Raises `ArchiveError` for a compressed, multi-band, or planar file:
    those are different layouts, and quietly mis-reading one is worse
    than refusing it.
    """
    info = parse_geotiff_ifd(path)
    if info.compression != _COMPRESSION_NONE:
        raise ArchiveError(
            f"{Path(path).name}: compression {info.compression} is not "
            "supported; this archiver handles uncompressed rasters only"
        )
    if info.samples_per_pixel != 1:
        raise ArchiveError(
            f"{Path(path).name}: {info.samples_per_pixel} samples per pixel "
            "is not supported; this archiver handles single-band rasters only"
        )
    if info.planar_config != _PLANAR_CHUNKY:
        raise ArchiveError(
            f"{Path(path).name}: planar config {info.planar_config} is not supported"
        )
    if info.width <= 0 or info.height <= 0:
        raise ArchiveError(f"{Path(path).name}: IFD declares an empty raster")

    dtype = info.dtype
    expected = info.width * info.height * dtype.itemsize
    if sum(info.strip_byte_counts) != expected:
        raise ArchiveError(
            f"{Path(path).name}: strip byte counts total "
            f"{sum(info.strip_byte_counts)}, but {info.width}x{info.height} "
            f"{dtype} samples is {expected}"
        )

    rows_per_strip = max(1, info.rows_per_strip)
    chunks: list[np.ndarray] = []
    with Path(path).open("rb") as fh:
        for i, (offset, nbytes) in enumerate(
            zip(info.strip_offsets, info.strip_byte_counts, strict=True)
        ):
            raw = _read_at(fh, offset, nbytes)
            rows_here = min(rows_per_strip, info.height - i * rows_per_strip)
            want = rows_here * info.width
            chunk = np.frombuffer(raw, dtype=dtype, count=want)
            chunks.append(chunk.reshape(rows_here, info.width))

    raster = np.concatenate(chunks, axis=0) if chunks else np.empty((0, 0), dtype)
    if raster.shape != (info.height, info.width):
        raise ArchiveError(
            f"{Path(path).name}: reassembled {raster.shape}, expected {(info.height, info.width)}"
        )

    geometry = TiffGeometry(
        width=info.width,
        height=info.height,
        pixel_scale=info.pixel_scale,
        tiepoint=info.tiepoint,
        gdal_nodata=info.gdal_nodata,
    )
    return raster, geometry
