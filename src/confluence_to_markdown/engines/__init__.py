"""Per-page export engines.

* ``markdown`` — Confluence's native Markdown representation (fast, no images).
* ``word``     — Confluence's Word export (MHTML ``.doc``, includes images).
"""

from confluence_to_markdown.engines.base import (
    PageExporter,
    create_engine,
    engine_names,
    register_engine,
)
from confluence_to_markdown.engines.markdown import MarkdownEngine
from confluence_to_markdown.engines.word import WordEngine

register_engine("markdown", MarkdownEngine)
register_engine("word", WordEngine)

__all__ = [
    "MarkdownEngine",
    "PageExporter",
    "WordEngine",
    "create_engine",
    "engine_names",
    "register_engine",
]
