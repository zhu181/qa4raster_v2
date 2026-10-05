"""End-to-end ISMN quality-flag filtering at the ``convert`` boundary.

``SPEC-convert.md`` rev H § Resolved Decisions #10 (per ADR-0042): the
``ismn_stm`` reader keeps only ISMN quality-``G`` observations by
default, and ``reader_options.quality_flags`` overrides that set (with
an explicit ``null`` meaning "accept every flag").

The reader-level unit tests live in ``test_ismn_stm.py``. This module
pins the property the requirement is actually about — that a
non-``G`` observation is **absent from the written zarr**, not merely
absent from an intermediate array — so the guarantee survives any
future change to the reader→converter seam.
"""

from __future__ import annotations

import numpy as np

from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.converter import convert


def _write_stm(path, *, network: str, station: str, lat: float, lon: float, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{network:<14s}{network:<14s}{station:<18s}"
        f"{lat:9.5f} {lon:9.5f}                 300.0 0.0000 0.0500 ThetaProbe ML2X\n"
    )
    body = "\n".join(f"{d} {t} {v} {f}" for d, t, v, f in rows)
    path.write_text(header + body + "\n", encoding="utf-8")


def _build_mixed_tree(root) -> None:
    """One station: a ``G`` observation at 05:00, a ``D`` one at 06:00."""
    fname = "COSMOS_COSMOS_ARM-1_sm_0.0000_0.0500_ThetaProbe-ML2X_20100101_20100723.stm"
    _write_stm(
        root / "COSMOS" / "ARM-1" / fname,
        network="COSMOS",
        station="ARM-1",
        lat=36.60540,
        lon=-97.48780,
        rows=[
            ("2010/07/22", "05:00", 0.171, "G"),
            ("2010/07/22", "06:00", 0.169, "D"),
        ],
    )


def _config(output, ismn_root, *, quality_flags: object = ...):
    dataset = {
        "short_name": "ISMN_qc",
        "reader": "ismn_stm",
        "storage_path": str(ismn_root),
        "variable": {"short_name": "soil_moisture"},
        "bbox": [36.0, -98.0, 37.0, -96.0],
    }
    if quality_flags is not ...:
        dataset["reader_options"] = {"quality_flags": quality_flags}
    return parse_config(
        {
            "dataset": dataset,
            "time_range": ["2010-07-01", "2010-08-01"],
            "chunk_hint_pixels": 64,
            "idempotency": "off",
            "output": str(output),
        }
    )


def test_convert_default_drops_non_g_observations(tmp_path) -> None:
    """A ``D`` observation leaves no trace in the converted zarr.

    Both the value and its timestamp must be absent: the row is dropped
    before the pivot, not NaN-mapped inside a surviving timestamp
    (ADR-0042 § Decision).
    """
    import zarr

    ismn_root = tmp_path / "ismn_export"
    _build_mixed_tree(ismn_root)
    out = tmp_path / "ismn_gonly.zarr"

    convert(_config(out, ismn_root))

    root = zarr.open_group(out, mode="r")
    values = np.asarray(root["soil_moisture"][:], dtype=np.float64)
    time = np.asarray(root["time"][:], dtype=np.int64)

    assert values.shape == (1, 1), (
        f"default ISMN convert kept {values.shape[0]} timestep(s); the "
        "G-only default (ADR-0042) should keep exactly the one G row"
    )
    assert time.shape == (1,)
    # Stored at float32 (SPEC-convert.md rev U #13), so 0.171 comes back
    # as 0.17100000381469727 — float32 has ~7 significant digits and
    # 0.171 is not representable in it. That narrowing does not move any
    # metric value (SPEC-rust-core.md #12, proved by dtype_parity.rs),
    # but it does mean exact-equality assertions on *stored* values have
    # to become tolerance-based. The tolerance is float32 epsilon, not a
    # loose fudge: it still fails if a value is actually wrong.
    np.testing.assert_allclose(values[0, 0], np.float32(0.171), rtol=1e-6)
    assert np.float32(0.169) not in values.astype(np.float32)


def test_convert_quality_flags_null_keeps_non_g(tmp_path) -> None:
    """``"quality_flags": null`` restores the unfiltered series."""
    import zarr

    ismn_root = tmp_path / "ismn_export"
    _build_mixed_tree(ismn_root)
    out = tmp_path / "ismn_all.zarr"

    convert(_config(out, ismn_root, quality_flags=None))

    root = zarr.open_group(out, mode="r")
    values = np.asarray(root["soil_moisture"][:], dtype=np.float64)
    assert values.shape == (2, 1)
    # float32 storage — see the tolerance note in the sibling test.
    np.testing.assert_allclose(values[:, 0], [0.171, 0.169], rtol=1e-6)
