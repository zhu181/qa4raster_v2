"""Unit tests for config parsing / validation (SPEC-convert.md § JSON Config Schema)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from next_qa4raster_convert.config import load_config, parse_config
from next_qa4raster_convert.errors import ConvertError

VALID = {
    "dataset": {
        "short_name": "synthetic_demo",
        "reader": "synthetic",
        "storage_path": "synthetic://ignore",
        "variable": {"short_name": "soil_moisture"},
        "bbox": [-90.0, -180.0, 90.0, 180.0],
    },
    "time_range": ["2020-01-01", "2020-01-10"],
    "chunk_hint_pixels": 256,
    "idempotency": "mtime",
    "output": "F:/DATA/zarr/synthetic_demo.zarr",
}


def _write(tmp_path: Path, blob: dict) -> Path:
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(blob), encoding="utf-8")
    return p


def test_valid_config_roundtrip(tmp_path):
    cfg = load_config(_write(tmp_path, VALID))
    assert cfg.dataset.short_name == "synthetic_demo"
    assert cfg.dataset.reader == "synthetic"
    assert cfg.dataset.variable == "soil_moisture"
    assert cfg.dataset.bbox == [-90.0, -180.0, 90.0, 180.0]
    assert cfg.chunk_hint_pixels == 256
    assert cfg.idempotency == "mtime"
    assert cfg.time_range[0].isoformat() == "2020-01-01T00:00:00"


def test_missing_dataset_raises(tmp_path):
    with pytest.raises(ConvertError):
        load_config(_write(tmp_path, {"time_range": [], "output": "x"}))


def test_missing_required_dataset_field_raises(tmp_path):
    blob = json.loads(json.dumps(VALID))
    del blob["dataset"]["reader"]
    with pytest.raises(ConvertError):
        load_config(_write(tmp_path, blob))


def test_inverted_bbox_raises(tmp_path):
    blob = json.loads(json.dumps(VALID))
    blob["dataset"]["bbox"] = [10.0, -180.0, -10.0, 180.0]  # south > north
    with pytest.raises(ConvertError):
        load_config(_write(tmp_path, blob))


def test_inverted_time_range_raises(tmp_path):
    blob = json.loads(json.dumps(VALID))
    blob["time_range"] = ["2020-12-31", "2020-01-01"]
    with pytest.raises(ConvertError):
        load_config(_write(tmp_path, blob))


def test_bad_idempotency_raises(tmp_path):
    blob = json.loads(json.dumps(VALID))
    blob["idempotency"] = "always"
    with pytest.raises(ConvertError):
        load_config(_write(tmp_path, blob))


def test_bad_json_raises(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConvertError):
        load_config(p)


def test_parse_config_accepts_dict(tmp_path):
    cfg = parse_config(json.loads(json.dumps(VALID)))
    assert cfg.output.name.endswith(".zarr")
    assert cfg.chunk_hint_pixels == 256
