"""Engine: Confluence's Word export, validated and saved atomically."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import requests

from confluence_to_markdown.confluence.urls import origin_of
from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    DownloadResult,
)
from confluence_to_markdown.selection.filenames import (
    extension_for_content_type,
    parse_content_disposition,
    split_extension,
)
from confluence_to_markdown.selection.hierarchy import PlacedPage

DEFAULT_TIMEOUT = (10, 120)  # (connect, read) seconds
# Responses smaller than this are almost certainly not a real Word document.
MIN_WORD_BYTES = 100
_HTML_SNIFF_LEN = 512
WORD_EXTENSIONS = (".doc", ".docx")


class InvalidWordResponse(Exception):
    """Raised when a download does not look like a genuine Word export."""


class WordEngine:
    """Downloads Confluence Word exports (MHTML ``.doc``, images embedded).

    Files are named from the page's hierarchy placement, exactly like the
    Markdown engine, so ``Page.doc`` converts to the same ``Page.md`` path a
    native export would write. Only the extension comes from the server.
    """

    def __init__(
        self,
        site_url: str,
        session: requests.Session,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.site_url = site_url.rstrip("/")
        self.session = session
        self.timeout = timeout
        self._origin = origin_of(self.site_url)

    def download(
        self, placed: PlacedPage, root: Path, *, overwrite: bool
    ) -> DownloadResult:
        """Download, validate, and atomically save one Word export."""
        page = placed.page
        if not overwrite:
            for ext in WORD_EXTENSIONS:
                existing = placed.target(root, ext)
                if existing.exists():
                    return DownloadResult(page, STATUS_SKIPPED, existing, None)

        target_dir = placed.target(root, "").parent
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return DownloadResult(
                page, STATUS_FAILED, None, f"cannot create {target_dir}: {exc}"
            )

        url = f"{self.site_url}/wiki/exportword"
        try:
            response = self.session.get(
                url,
                params={"pageId": page.id},
                timeout=self.timeout,
                allow_redirects=True,
                stream=True,
            )
        except requests.RequestException as exc:
            return DownloadResult(page, STATUS_FAILED, None, f"request error: {exc}")

        with response:
            self._check_redirect_host(response)

            if response.status_code in (401, 403):
                # Invalid credentials should abort the whole run.
                raise AuthError(
                    f"Word export authorisation failed (HTTP {response.status_code}) "
                    f"for page {page.id}."
                )
            if response.status_code >= 400:
                return DownloadResult(
                    page, STATUS_FAILED, None, f"HTTP {response.status_code}"
                )

            ext = _extension(
                response.headers.get("Content-Disposition"),
                response.headers.get("Content-Type"),
            )
            target_path = placed.target(root, ext)
            try:
                self._stream_to_file(response, target_path)
            except InvalidWordResponse as exc:
                return DownloadResult(page, STATUS_FAILED, None, str(exc))
            except OSError as exc:
                return DownloadResult(page, STATUS_FAILED, None, f"write error: {exc}")

        return DownloadResult(page, STATUS_DOWNLOADED, target_path, None)

    def _check_redirect_host(self, response: requests.Response) -> None:
        """Reject responses that came from another origin.

        The session already withholds credentials from any other origin; this
        stops the export from accepting content served by one.
        """
        for hop in list(response.history) + [response]:
            if origin_of(hop.url) != self._origin:
                raise AuthError(
                    "Refusing response: redirect left the Confluence site "
                    f"({self._origin[1]} -> {origin_of(hop.url)[1]})."
                )

    def _stream_to_file(self, response: requests.Response, target_path: Path) -> None:
        target_dir = target_path.parent
        first_chunk = b""
        fd, tmp_name = tempfile.mkstemp(
            dir=str(target_dir), suffix=".part", prefix="." + target_path.name + "."
        )
        tmp_path = Path(tmp_name)
        total = 0
        try:
            with os.fdopen(fd, "wb") as handle:
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    if not first_chunk:
                        first_chunk = chunk[:_HTML_SNIFF_LEN]
                        _reject_non_word(response, first_chunk)
                    handle.write(chunk)
                    total += len(chunk)
            if total < MIN_WORD_BYTES:
                raise InvalidWordResponse(
                    f"response too small to be a Word document ({total} bytes)"
                )
            os.replace(tmp_path, target_path)
        except BaseException:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            raise


def _extension(disposition: str | None, content_type: str | None) -> str:
    """Pick ``.doc`` or ``.docx`` from the response headers (default ``.doc``)."""
    server_name = parse_content_disposition(disposition)
    if server_name:
        ext = split_extension(server_name)[1].lower()
        if ext in WORD_EXTENSIONS:
            return ext
    return extension_for_content_type(content_type) or ".doc"


def _reject_non_word(response: requests.Response, head: bytes) -> None:
    content_type = (response.headers.get("Content-Type") or "").lower()
    if "text/html" in content_type or "application/json" in content_type:
        raise InvalidWordResponse(
            f"unexpected content type {content_type!r} (likely a login or error page)"
        )

    sniff = head.lstrip().lower()
    if sniff.startswith((b"<!doctype", b"<html", b"<?xml", b"{")):
        raise InvalidWordResponse(
            "response body looks like HTML/JSON, not a Word document"
        )
