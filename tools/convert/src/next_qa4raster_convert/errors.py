"""Module-level exception raised by every fallible `convert` function.

Callers catching `ConvertError` get a single, importable error type
(SPEC-convert.md § Code Style). It is deliberately a plain `RuntimeError`
subclass so a top-level CLI handler can repr it without knowing subtype
details.
"""

from __future__ import annotations

from typing import Any


class ConvertError(RuntimeError):
    """Raised when a convert operation cannot honour its request.

    ``context`` carries structured detail (path, field, reader name) so
    the CLI can render a useful message.
    """

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.context = context or {}

    def __str__(self) -> str:
        if not self.context:
            return self.message
        detail = ", ".join(f"{k}={v!r}" for k, v in self.context.items())
        return f"{self.message} ({detail})"
