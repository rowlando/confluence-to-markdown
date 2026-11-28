"""Markdown with images: Word export followed by local conversion.

Confluence's native Markdown omits images, so ``--with-images`` composes the
Word engine with the Word-to-Markdown converter. It satisfies the same
:class:`~confluence_to_markdown.engines.base.PageExporter` contract, writing
the same ``.md`` paths as the native engine.
"""

from __future__ import annotations

from pathlib import Path

from confluence_to_markdown.convert.backends import Backend
from confluence_to_markdown.convert.document import convert_file
from confluence_to_markdown.engines.base import PageExporter
from confluence_to_markdown.models import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    DownloadResult,
)
from confluence_to_markdown.selection.hierarchy import PlacedPage


class WordToMarkdownEngine:
    def __init__(self, word: PageExporter, docs_root: Path, backend: Backend):
        self.word = word
        self.docs_root = Path(docs_root)
        self.backend = backend

    def download(
        self, placed: PlacedPage, root: Path, *, overwrite: bool
    ) -> DownloadResult:
        page = placed.page
        target = placed.target(root, ".md")
        if target.exists() and not overwrite:
            return DownloadResult(page, STATUS_SKIPPED, target, None)

        doc = self.word.download(placed, self.docs_root, overwrite=overwrite)
        if doc.status == STATUS_FAILED or doc.path is None:
            return doc

        converted = convert_file(doc.path, target, self.backend, overwrite=True)
        if converted.error is not None:
            return DownloadResult(
                page, STATUS_FAILED, None, f"conversion failed: {converted.error}"
            )
        return DownloadResult(
            page, STATUS_DOWNLOADED, target, None, images=converted.images
        )
