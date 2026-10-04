"""The module-level error type.

Mirrors `next_qa4raster_convert.errors.ConvertError`: one exception
type for everything this package raises, so a caller can catch a single
class and does not have to enumerate failure modes.
"""

from __future__ import annotations

from typing import Any


class ArchiveError(Exception):
    """Raised for any archiver failure.

    Every error this package raises is an `ArchiveError`. A missing
    source file, a truncated raster, a config that omits a mandatory
    `fill_value`, a manifest whose totals disagree with its entries, a
    checksum mismatch: all of them are the same kind of thing to a
    caller — the archive could not be built, or could not be trusted.

    `verify` reports through this type too, deliberately. A silent
    verify is worse than no verify.

    `context` carries the structured detail (`path`, `got`, `expected`)
    that makes a failure diagnosable without re-running under a
    debugger, and is rendered into the message so it still shows up in
    a plain traceback.
    """

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        self.message = message
        self.context = dict(context or {})
        super().__init__(self._render())

    def _render(self) -> str:
        if not self.context:
            return self.message
        detail = ", ".join(f"{k}={v!r}" for k, v in self.context.items())
        return f"{self.message} [{detail}]"
