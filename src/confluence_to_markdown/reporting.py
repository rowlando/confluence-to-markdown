"""Shared progress reporting: human-readable text and/or JSON Lines events.

Every subcommand reports through one :class:`Reporter`:

* ``--format text`` (default) prints readable progress to the terminal;
* ``--format json`` prints one JSON object per line to stdout instead, so the
  output can be piped into ``jq``, ``xargs`` or another subcommand;
* ``--manifest PATH`` additionally writes the same JSON Lines to a file,
  regardless of ``--format``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from confluence_to_markdown.errors import UsageError
from confluence_to_markdown.models import (
    STATUS_DOWNLOADED,
    STATUS_EXCLUDED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    STATUS_UNSELECTED,
    DownloadResult,
)

SENSITIVITY_NOTE = "Note: exported files inherit the sensitivity of their source pages."


class Reporter:
    def __init__(
        self, fmt: str = "text", manifest: Path | None = None, *, verbose=False
    ):
        self.fmt = fmt
        self.verbose = verbose
        self._handle = None
        if manifest is not None:
            try:
                self._handle = Path(manifest).open("w", encoding="utf-8")
            except OSError as exc:
                raise UsageError(f"cannot write manifest {manifest}: {exc}") from exc

    @property
    def text(self) -> bool:
        return self.fmt != "json"

    def __enter__(self) -> Reporter:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def emit(self, event: dict) -> None:
        """Record a JSON event (stdout in json mode, and/or the manifest)."""
        line = json.dumps(event, default=str)
        if not self.text:
            print(line, flush=True)
        if self._handle is not None:
            self._handle.write(line + "\n")

    def say(self, message: str = "", *, error: bool = False) -> None:
        """Print a human-readable line (text mode only)."""
        if self.text:
            print(message, file=sys.stderr if error else sys.stdout)

    def header(self, title: str, rows: list[tuple[str, object]], event: dict) -> None:
        """Emit a ``run_started`` event and print a titled key/value block."""
        self.emit({"type": "run_started", **event})
        if not self.text:
            return
        self.say(title)
        width = max(len(label) for label, _ in rows) + 2
        for label, value in rows:
            self.say(f"  {label + ':':<{width}}{value}")
        self.say(f"  {SENSITIVITY_NOTE}")
        self.say()

    def result(
        self,
        result: DownloadResult,
        *,
        reason: str | None = None,
        **extra: object,
    ) -> None:
        """Emit and print the outcome for one page."""
        self.emit(
            {
                "type": "result",
                "pageId": result.page.id,
                "title": result.page.title,
                "status": result.status,
                "path": str(result.path) if result.path else None,
                "error": result.error,
                "reason": reason,
                **extra,
            }
        )
        status, title = result.status, result.page.title
        if status == STATUS_DOWNLOADED:
            images = extra.get("images")
            suffix = f" (+{images} image(s))" if images else ""
            self.say(f"{status:<11} {title} -> {result.path}{suffix}")
        elif status == STATUS_SKIPPED:
            self.say(f"{status:<11} {title} (exists: {result.path})")
        elif status == STATUS_FAILED:
            self.say(f"{status:<11} {title}: {result.error}", error=True)
        elif status in (STATUS_EXCLUDED, STATUS_UNSELECTED) and self.verbose:
            self.say(f"{status:<11} {title} ({reason})")

    def summary(
        self, activity: str, failed: bool, rows: list[tuple[str, str, int]]
    ) -> None:
        """Emit a ``summary`` event and print ``(label, json_key, value)`` rows."""
        self.emit({"type": "summary", **{key: value for _, key, value in rows}})
        if not self.text:
            return
        self.say()
        self.say(
            f"{activity} finished with failures" if failed else f"{activity} complete"
        )
        self.say()
        width = max(len(label) for label, _, _ in rows) + 2
        for label, _, value in rows:
            self.say(f"{label + ':':<{width}}{value}")
