"""``parse_config`` — the single entry point that ties the
deprecation adapter to the pydantic validator.

Task 16 — accepts a JSON file path or a Python dict; runs the
legacy-shape adapter; then validates via the pydantic v2 schema;
wraps every failure as ``next_qa4raster.errors.ConfigError``.

Per ``SPEC-analysis-reader.md`` § Code Style: errors propagate as
``ConfigError``, never bare ``Exception``. The caller can ``except
NextQ4RasterError`` to catch the family.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from next_qa4raster.config.deprecations import adapt_legacy_to_new
from next_qa4raster.config.schema import ConfigDict
from next_qa4raster.errors import ConfigError


def parse_config(config: Path | dict) -> ConfigDict:
    """Parse a JSON config (path or dict) into a ``ConfigDict``.

    Args:
        config: Path to a JSON file, or an in-memory dict already
            matching the new schema or a legacy
            ``neo_qa4raster`` ``validation_run`` shape.

    Returns:
        The validated ``ConfigDict`` ready for
        ``run_validation`` (Task 17) to consume.

    Raises:
        ConfigError: ``config`` is not a ``Path`` or ``dict``;
            the JSON could not be read; or pydantic validation
            failed after the deprecation adapter ran.
    """
    if isinstance(config, Path):
        try:
            raw = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ConfigError(f"could not read JSON config from {config}: {e}") from e
    elif isinstance(config, dict):
        raw = dict(config)  # shallow copy so callers can reuse the dict
    else:
        raise ConfigError(
            f"unsupported config source: expected Path or dict, got {type(config).__name__}"
        )

    adapted = adapt_legacy_to_new(raw)

    try:
        return ConfigDict(**adapted)
    except PydanticValidationError as e:
        raise ConfigError(str(e)) from e
