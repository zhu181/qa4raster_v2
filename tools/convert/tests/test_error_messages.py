"""Friendly-error tests for non-vendored reader names (Task 33).

`convert` vendors a fixed subset of readers. Naming anything else —
`ismn_header`, `gridded_nc_ortho`, ... — must fail with the documented
`ConvertError` carrying a message that names the vendored subset and the
deprecated-sibling workaround, *not* a bare `KeyError` or a raw
`ReaderError` traceback.

Three layers are pinned here, because each is a different promise:

1. `readers.registry.get_reader` — the message itself (`ReaderError`).
2. `converter.build_reader` — the re-raise as `ConvertError` with
   structured `context`, which is what callers in this package catch
   (SPEC-convert.md § Code Style: one importable error type).
3. `cli.main` — the user-visible path: exit code 1 and `error: ...` on
   stderr, with no traceback.

This file was named as an acceptance criterion of Task 33 but was never
created; the friendly-error path had no coverage at all until now.
"""

from __future__ import annotations

import json

import pytest

from next_qa4raster_convert import cli
from next_qa4raster_convert.config import parse_config
from next_qa4raster_convert.converter import build_reader
from next_qa4raster_convert.errors import ConvertError
from next_qa4raster_convert.readers import ReaderError
from next_qa4raster_convert.readers.registry import get_reader, list_readers

#: A reader name that is deliberately *not* vendored. `ismn_header` is the
#: sibling's pyarrow/parquet-cached ISMN reader, which Task 31/ADR-0034
#: replaced with the STM-direct `ismn_stm` reader rather than vendoring.
NOT_VENDORED = "ismn_header"


def _config_blob(reader: str) -> dict:
    """A minimal valid config dict naming ``reader``."""
    return {
        "dataset": {
            "short_name": "probe",
            "reader": reader,
            "variable": {"short_name": "soil_moisture"},
            "storage_path": "synthetic://ignore",
            "bbox": [-90.0, -180.0, 90.0, 180.0],
        },
        "time_range": ["2017-01-01", "2017-01-02"],
        "output": "probe.zarr",
    }


# ---------------------------------------------------------------------------
# Layer 1 — the registry message
# ---------------------------------------------------------------------------


def test_get_reader_raises_reader_error_for_unknown_name():
    with pytest.raises(ReaderError) as excinfo:
        get_reader(NOT_VENDORED)

    message = str(excinfo.value)
    assert NOT_VENDORED in message
    # It must point at the workaround, and at the fact that the sibling is
    # deprecated and frozen — the whole reason `convert` vendors at all.
    assert "neo_qa4raster" in message
    assert "deprecated" in message


def test_get_reader_message_lists_every_vendored_reader():
    """The message enumerates the actual registry, not a hard-coded list.

    Task 33 was written when the vendored set was exactly
    ``{synthetic, csv_stations}``; Task 31/ADR-0034 grew it to four. The
    message must track the registry, which is what makes it useful.
    """
    with pytest.raises(ReaderError) as excinfo:
        get_reader(NOT_VENDORED)

    message = str(excinfo.value)
    vendored = list_readers()
    assert vendored == sorted(vendored)
    assert len(vendored) >= 2
    for name in vendored:
        assert name in message


def test_list_readers_reports_the_vendored_subset():
    assert "synthetic" in list_readers()
    assert "csv_stations" in list_readers()
    assert NOT_VENDORED not in list_readers()


# ---------------------------------------------------------------------------
# Layer 2 — build_reader re-raises as ConvertError
# ---------------------------------------------------------------------------


def test_build_reader_raises_convert_error_not_key_error():
    cfg = parse_config(_config_blob(NOT_VENDORED))

    with pytest.raises(ConvertError) as excinfo:
        build_reader(cfg)

    assert not isinstance(excinfo.value, KeyError)
    assert NOT_VENDORED in str(excinfo.value)


def test_build_reader_convert_error_carries_structured_context():
    """`context` is what the CLI renders; it must name reader + alternatives."""
    cfg = parse_config(_config_blob(NOT_VENDORED))

    with pytest.raises(ConvertError) as excinfo:
        build_reader(cfg)

    assert excinfo.value.context["reader"] == NOT_VENDORED
    assert "synthetic" in excinfo.value.context["available"]


def test_build_reader_succeeds_for_a_vendored_name(tmp_path):
    """The guard must not reject the readers that *are* vendored."""
    blob = _config_blob("synthetic")
    blob["dataset"]["storage_path"] = str(tmp_path)
    cfg = parse_config(blob)

    reader = build_reader(cfg)
    assert reader is not None


# ---------------------------------------------------------------------------
# Layer 3 — the CLI surface
# ---------------------------------------------------------------------------


def test_cli_exits_1_with_friendly_message_and_no_traceback(tmp_path, capsys):
    """A non-vendored reader is a clean error, not a stack trace."""
    config_path = tmp_path / "bad_reader.json"
    config_path.write_text(json.dumps(_config_blob(NOT_VENDORED)), encoding="utf-8")

    rc = cli.main(["convert", "--config", str(config_path)])

    captured = capsys.readouterr()
    assert rc == 1
    assert "error:" in captured.err
    assert NOT_VENDORED in captured.err
    assert "Traceback" not in captured.err


def test_cli_dry_run_does_not_resolve_the_reader(tmp_path, capsys):
    """`--dry-run` reports the plan without touching the reader registry.

    It must therefore succeed even for a non-vendored name — the failure
    belongs to the run, not to the plan. This pins the boundary so a
    future refactor cannot move reader resolution earlier.
    """
    config_path = tmp_path / "bad_reader.json"
    config_path.write_text(json.dumps(_config_blob(NOT_VENDORED)), encoding="utf-8")

    rc = cli.main(["convert", "--config", str(config_path), "--dry-run"])

    captured = capsys.readouterr()
    assert rc == 0
    assert "dry run" in captured.out


def test_cli_exits_2_on_an_unparseable_config(tmp_path, capsys):
    """A config error is exit 2 (distinct from a conversion failure's 1)."""
    config_path = tmp_path / "not_json.json"
    config_path.write_text("{ not json", encoding="utf-8")

    rc = cli.main(["convert", "--config", str(config_path)])

    captured = capsys.readouterr()
    assert rc == 2
    assert "error:" in captured.err
