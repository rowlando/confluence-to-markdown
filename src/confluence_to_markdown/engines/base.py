"""The per-page export engine contract and registry.

An engine turns one placed page into one local file. Everything else
(discovery, filtering, placement, reporting) is shared and engine-agnostic, so
adding a format means writing one engine and registering it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import requests

from confluence_to_markdown.errors import UsageError
from confluence_to_markdown.models import DownloadResult
from confluence_to_markdown.selection.hierarchy import PlacedPage


class PageExporter(Protocol):
    """Fetches one page and writes it beneath an output root."""

    def download(
        self, placed: PlacedPage, root: Path, *, overwrite: bool
    ) -> DownloadResult: ...


EngineFactory = Callable[[str, requests.Session], PageExporter]
"""Builds an engine from a site URL and an authenticated session."""

_REGISTRY: dict[str, EngineFactory] = {}


def register_engine(name: str, factory: EngineFactory) -> None:
    _REGISTRY[name] = factory


def engine_names() -> list[str]:
    return sorted(_REGISTRY)


def create_engine(name: str, site_url: str, session: requests.Session) -> PageExporter:
    try:
        factory = _REGISTRY[name]
    except KeyError:
        raise UsageError(
            f"unknown engine {name!r} (choose from: {', '.join(engine_names())})"
        ) from None
    return factory(site_url, session)
