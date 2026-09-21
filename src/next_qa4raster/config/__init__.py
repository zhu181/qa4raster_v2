"""``next_qa4raster.config`` — JSON config schema, loader, and
legacy-``neo_qa4raster`` deprecation adapter.

Per ``SPEC-analysis-reader.md`` § Workspace location the package
holds:

- ``schema`` — pydantic v2 models for the new JSON schema
  (``ConfigDict``, ``MetricsConfig``, ``BootstrapConfig``,
  ``BBoxConfig``, ``DatasetConfig``, ``ComparisonConfig``).
- ``load`` — ``parse_config(Path | dict) -> ConfigDict``; the
  single entry point that ties the deprecation adapter to the
  pydantic validator and wraps validation failures in
  ``next_qa4raster.errors.ConfigError``.
- ``deprecations`` — ``adapt_legacy_to_new(dict) -> dict``;
  translates a legacy ``neo_qa4raster`` ``validation_run`` shape
  to the new schema, emitting one ``DeprecationWarning`` per
  legacy field encountered (SPEC Resolved Decisions OQ2 = A).

The deprecation adapter is **stable**: every legacy field listed
in ``SPEC-analysis-reader.md`` § "v1 backwards-compatibility"
is supported, and unknown legacy keys are accepted with a
warning (not a hard error) so v1.0 users with custom
neo_qa4raster extensions do not break on load. v2 will remove
the adapter (spec § Out of scope).

Public re-exports below mirror the test suite's import surface
(``tests/analysis_reader/test_config.py``).
"""

from __future__ import annotations

from next_qa4raster.config.deprecations import adapt_legacy_to_new
from next_qa4raster.config.load import parse_config
from next_qa4raster.config.schema import (
    BBoxConfig,
    BootstrapConfig,
    ComparisonConfig,
    ConfigDict,
    DatasetConfig,
    MetricsConfig,
)

__all__ = [
    "BBoxConfig",
    "BootstrapConfig",
    "ComparisonConfig",
    "ConfigDict",
    "DatasetConfig",
    "MetricsConfig",
    "adapt_legacy_to_new",
    "parse_config",
]
