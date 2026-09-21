"""Top-level exception hierarchy for ``next_qa4raster``.

Per ``SPEC-analysis-reader.md`` § Code Style:
- ``ConfigError`` for parse / validation failures.
- ``PipelineError`` for runtime failures (added in Task 17).
- Both inherit from ``NextQ4RasterError`` so callers can ``except
  NextQ4RasterError`` to catch the family.

The package's public surface (per ``SPEC-analysis-reader.md`` §
Public Python Surface) raises these for failure paths. Library
code never raises ``Exception`` bare.
"""

from __future__ import annotations


class NextQ4RasterError(Exception):
    """Base class for every ``next_qa4raster``-raised exception."""


class ConfigError(NextQ4RasterError):
    """The JSON config failed to parse or pydantic-validate.

    Raised by ``next_qa4raster.config.load.parse_config`` when the
    payload is not a dict, when the deprecation adapter cannot
    translate a known legacy field, or when pydantic validation
    fails after the adapter ran.
    """


class PipelineError(NextQ4RasterError):
    """A pipeline stage (align, run) failed at execution time.

    Added in Task 17 (``run_validation + ResultReader + CLI``).
    The exception's ``partial_state`` attribute records which
    stages completed successfully before the failure so callers
    can resume or clean up.
    """

    def __init__(self, message: str, partial_state: dict | None = None) -> None:
        super().__init__(message)
        self.partial_state = partial_state or {}
