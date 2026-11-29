"""Core data models shared across confluence-to-markdown."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Auth:
    """HTTP Basic authentication credentials for Confluence Cloud.

    Credentials are loaded at startup (see ``confluence.auth``) and must never
    be logged, printed, or written by this tool.
    """

    email: str
    api_token: str = field(repr=False)

    def as_basic_auth(self) -> tuple[str, str]:
        """Return the ``(username, password)`` tuple for ``requests`` Basic auth."""
        return (self.email, self.api_token)


@dataclass(frozen=True)
class Page:
    """Metadata for a single Confluence page."""

    id: str
    title: str
    parent_id: str | None
    depth: int
    child_position: int | None
    content_type: str = "page"

    @property
    def is_folder(self) -> bool:
        """True for a Confluence folder (a directory-only node, no export)."""
        return self.content_type == "folder"


# Filter outcomes used by :class:`FilterDecision`.
OUTCOME_SELECTED = "SELECTED"
OUTCOME_EXCLUDED = "EXCLUDED"
"""Matched by an exclude term; prunes the page's whole subtree."""
OUTCOME_UNSELECTED = "UNSELECTED"
"""Matched no include term; the page's descendants are still considered."""


@dataclass(frozen=True)
class FilterDecision:
    """The outcome of applying title filters to a page."""

    outcome: str
    reason: str

    @property
    def selected(self) -> bool:
        """True when the page will be downloaded."""
        return self.outcome == OUTCOME_SELECTED


# Download status values used in reporting and :class:`DownloadResult`.
STATUS_DOWNLOADED = "DOWNLOADED"
STATUS_SKIPPED = "SKIPPED"
STATUS_EXCLUDED = "EXCLUDED"
STATUS_UNSELECTED = "UNSELECTED"
STATUS_FAILED = "FAILED"


@dataclass(frozen=True)
class DownloadResult:
    """The result of exporting one page."""

    page: Page
    status: str
    path: Path | None
    error: str | None
    images: int | None = None
    """Images extracted, when the export went through Word conversion."""
