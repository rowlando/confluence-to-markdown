"""Download Confluence's native Markdown representation of a page."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import requests

from confluence_word_export.auth import build_session
from confluence_word_export.errors import AuthError
from confluence_word_export.hierarchy import PlacedPage
from confluence_word_export.models import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    Auth,
    DownloadResult,
)

DEFAULT_TIMEOUT = (10, 120)
_TITLE_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|>])")


class MarkdownDownloader:
    """Fetch and save native Markdown for one placed page."""

    def __init__(
        self,
        site_url: str,
        auth: Auth,
        session: requests.Session | None = None,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.site_url = site_url.rstrip("/")
        self.session = session if session is not None else build_session(auth)
        self.timeout = timeout

    def download(self, placed: PlacedPage, *, overwrite: bool) -> DownloadResult:
        page = placed.page
        target = placed.parent_dir / f"{placed.base_name}.md"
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
