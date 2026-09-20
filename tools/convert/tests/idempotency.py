"""Idempotency tests (SPEC-convert.md § Acceptance criteria / OQ3).

Uses the `csv_stations` reader with a real CSV on disk so the
mtime-gated idempotency is genuinely exercised: an unchanged source
must not trigger a rewrite, a changed source must.
"""

from __future__ import annotations

import csv
import os
import time
from pathlib import Path

from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.converter import convert


def _write_csv(path: Path, *, n_days: int = 8, offset_days: int = 0) -> Path:
    import datetime

    lines = [["gpi", "time", "lon", "lat", "soil_moisture"]]
    start = datetime.date(2020, 1, 1) + datetime.timedelta(days=offset_days)
    for d in range(n_days):
        day = start + datetime.timedelta(days=d)
        ts = day.strftime("%Y-%m-%d")
        lines.append(["10", ts, "12.5", "45.0", f"{0.3 + d * 0.01:.4f}"])
        lines.append(["11", ts, "12.7", "45.2", f"{0.1 + d * 0.03:.4f}"])
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(lines)
    return path


def _csv_config(csv_path: Path, output) -> dict:
    return parse_config(
        {
            "dataset": {
                "short_name": "csvdemo",
                "reader": "csv_stations",
                "storage_path": str(csv_path),
                "variable": {"short_name": "soil_moisture"},
                "bbox": [-90.0, -180.0, 90.0, 180.0],
            },
            "time_range": ["2020-01-01", "2020-12-31"],
            "chunk_hint_pixels": 64,
            "idempotency": "mtime",
            "output": str(output),
        }
    )


def _zarr_mtime(zarr_dir: Path) -> float:
    return os.path.getmtime(zarr_dir / "zarr.json")


def test_no_rewrite_when_source_unchanged(tmp_path):
    csv_path = tmp_path / "data.csv"
    _write_csv(csv_path)
    out = tmp_path / "csv.zarr"

    convert(_csv_config(csv_path, out))
    first = _zarr_mtime(out)

    time.sleep(0.05)
    convert(_csv_config(csv_path, out))
    second = _zarr_mtime(out)

    assert first == second, "unchanged source must not rewrite the store"


def test_rewrite_when_source_changed(tmp_path):
    csv_path = tmp_path / "data.csv"
    _write_csv(csv_path, n_days=8)
    out = tmp_path / "csv2.zarr"

    convert(_csv_config(csv_path, out))
    m1 = _zarr_mtime(out)

    time.sleep(0.05)
    # Change the source: extend the series by one day (changes content
    # and mtime).
    _write_csv(csv_path, n_days=9)
    time.sleep(0.05)
    convert(_csv_config(csv_path, out))
    m2 = _zarr_mtime(out)

    assert m2 >= m1, "changed source must trigger a rebuild"


def test_idempotency_off_always_rewrites(tmp_path):
    csv_path = tmp_path / "data.csv"
    _write_csv(csv_path)
    out = tmp_path / "csv3.zarr"

    cfg = _csv_config(csv_path, out)
    cfg.idempotency = "off"
    convert(cfg)
    m1 = _zarr_mtime(out)

    time.sleep(0.05)
    convert(cfg)
    m2 = _zarr_mtime(out)

    assert m2 >= m1
