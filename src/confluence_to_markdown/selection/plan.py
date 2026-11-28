"""Discover a Confluence hierarchy and decide which pages to export.

This is the format-independent core shared by every subcommand: it knows
nothing about Word, Markdown, or any other export engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from confluence_to_markdown.confluence.client import ConfluenceClient
from confluence_to_markdown.models import (
    OUTCOME_EXCLUDED,
    OUTCOME_UNSELECTED,
    FilterDecision,
    Page,
)
from confluence_to_markdown.selection.filters import build_decisions
from confluence_to_markdown.selection.hierarchy import PlacedPage, build_hierarchy


@dataclass(frozen=True)
class Selection:
    """A discovered hierarchy with relative placement and filter decisions."""

    site_url: str
    root_page: Page
    descendants: list[Page]
    placed: dict[str, PlacedPage]
    decisions: dict[str, FilterDecision]
    include_root: bool

    @property
    def folder_count(self) -> int:
        return sum(1 for p in self.descendants if p.is_folder)

    @property
    def page_count(self) -> int:
        """Descendant pages, excluding folders."""
        return len(self.descendants) - self.folder_count

    def _page_decisions(self) -> list[FilterDecision]:
        return [
            d
            for pid, d in self.decisions.items()
            if not self.placed[pid].page.is_folder
        ]

    @property
    def selected_count(self) -> int:
        return sum(1 for d in self._page_decisions() if d.selected)

    @property
    def excluded_count(self) -> int:
        return sum(1 for d in self._page_decisions() if d.outcome == OUTCOME_EXCLUDED)

    @property
    def unselected_count(self) -> int:
        return sum(1 for d in self._page_decisions() if d.outcome == OUTCOME_UNSELECTED)

    def ordered(self) -> list[Page]:
        """Every node in readable depth-first order, root first if exportable."""
        children: dict[str, list[Page]] = {}
        ids = {p.id for p in self.descendants} | {self.root_page.id}
        for page in self.descendants:
            parent = page.parent_id if page.parent_id in ids else self.root_page.id
            children.setdefault(parent, []).append(page)
        for kids in children.values():
            kids.sort(
                key=lambda p: (
                    p.child_position if p.child_position is not None else 1 << 30,
                    self.placed[p.id].base_name.lower(),
                )
            )

        order: list[Page] = []
        if self.root_is_candidate:
            order.append(self.root_page)

        def walk(page: Page) -> None:
            for child in children.get(page.id, []):
                order.append(child)
                walk(child)

        walk(self.root_page)
        return order

    @property
    def root_is_candidate(self) -> bool:
        # A folder root has no content, so it is never exported.
        return self.include_root and not self.root_page.is_folder

    def visible_folders_and_selected_pages(self) -> list[Page]:
        """Nodes worth listing: non-excluded folders and selected pages."""
        result = []
        for page in self.ordered():
            decision = self.decisions.get(page.id)
            if decision is None:
                continue
            if page.is_folder:
                if decision.outcome != OUTCOME_EXCLUDED:
                    result.append(page)
            elif decision.selected:
                result.append(page)
        return result


def select(
    client: ConfluenceClient,
    site_url: str,
    root_id: str,
    root_type: str,
    *,
    include: list[str],
    exclude: list[str],
    include_root: bool,
) -> Selection:
    """Discover the hierarchy under ``root_id`` and apply title filters."""
    if root_type == "folder":
        root_page = client.get_folder(root_id)
    else:
        root_page = client.get_page(root_id)
    descendants = client.get_descendant_pages(root_id, root_type)

    placed = build_hierarchy(root_page, descendants, Path())

    candidates: list[Page] = list(descendants)
    if include_root and not root_page.is_folder:
        candidates = [root_page] + candidates
    decisions = build_decisions(candidates, include, exclude)

    return Selection(
        site_url=site_url,
        root_page=root_page,
        descendants=descendants,
        placed=placed,
        decisions=decisions,
        include_root=include_root,
    )
