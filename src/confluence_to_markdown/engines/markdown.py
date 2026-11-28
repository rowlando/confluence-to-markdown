"""Engine: Confluence's native Markdown representation of a page.

Mirrors Confluence's own "Export Markdown" UI action, which requests the v2
page body as Markdown and prepends an escaped title heading. Confluence omits
embedded images from this representation.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import requests

from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    DownloadResult,
)
from confluence_to_markdown.selection.hierarchy import PlacedPage

DEFAULT_TIMEOUT = (10, 120)
_TITLE_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|>])")


class MarkdownEngine:
    """Fetch and save native Markdown for one placed page."""

    def __init__(
        self,
        site_url: str,
        session: requests.Session,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.site_url = site_url.rstrip("/")
        self.session = session
        self.timeout = timeout

    def download(
        self, placed: PlacedPage, root: Path, *, overwrite: bool
    ) -> DownloadResult:
        page = placed.page
        target = placed.target(root, ".md")
        if target.exists() and not overwrite:
            return DownloadResult(page, STATUS_SKIPPED, target, None)
        if not page.id.isdigit():
            return DownloadResult(page, STATUS_FAILED, None, "invalid page ID")

        url = f"{self.site_url}/wiki/api/v2/pages/{page.id}"
        try:
            response = self.session.get(
                url,
                params={"body-format": "markdown"},
                headers={"Accept": "application/json"},
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            return DownloadResult(page, STATUS_FAILED, None, f"request error: {exc}")

        with response:
            if response.status_code in (401, 403):
                raise AuthError(
                    f"Markdown export authorisation failed (HTTP "
                    f"{response.status_code}) for page {page.id}."
                )
            if not 200 <= response.status_code < 300:
                reason = (
                    " (Markdown export may not be supported)"
                    if response.status_code == 400
                    else ""
                )
                return DownloadResult(
                    page, STATUS_FAILED, None, f"HTTP {response.status_code}{reason}"
                )
            try:
                data = response.json()
            except ValueError:
                return DownloadResult(
                    page, STATUS_FAILED, None, "invalid JSON response"
                )

        if not isinstance(data, dict):
            return DownloadResult(page, STATUS_FAILED, None, "invalid JSON response")
        body = data.get("body")
        markdown_body = body.get("markdown") if isinstance(body, dict) else None
        markdown = (
            markdown_body.get("value") if isinstance(markdown_body, dict) else None
        )
        if not isinstance(markdown, str) or not markdown:
            return DownloadResult(
                page, STATUS_FAILED, None, "missing or empty Markdown"
            )

        title = data.get("title")
        if not isinstance(title, str) or not title:
            title = page.title or "page"
        escaped_title = _TITLE_SPECIAL.sub(r"\\\1", title)
        content = f"# {escaped_title}\n\n{markdown}"

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            self._write_atomic(target, content)
        except OSError as exc:
            return DownloadResult(page, STATUS_FAILED, None, f"write error: {exc}")
        return DownloadResult(page, STATUS_DOWNLOADED, target, None)

    @staticmethod
    def _write_atomic(target: Path, content: str) -> None:
        fd, name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".part"
        )
        tmp = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(content)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
