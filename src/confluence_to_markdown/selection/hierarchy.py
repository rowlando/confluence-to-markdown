"""Reconstruct the Confluence hierarchy as relative local paths.

Hierarchy is built from page IDs and parent IDs only, never from titles or URL
structure. A page that has children is represented as both a file and a
directory sharing the same base name (``Page.md`` next to ``Page/``). Paths are
relative so the same placement can be written under any output root, by any
engine, and with any file extension.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from confluence_to_markdown.models import Page
from confluence_to_markdown.selection.filenames import (
    add_collision_suffix,
    sanitise_name,
)


@dataclass(frozen=True)
class PlacedPage:
    """A page positioned within the (relative) output tree."""

    page: Page
    base_name: str
    """Collision-resolved, sanitised segment derived from the page title."""
    parent_dir: Path
    """Relative directory in which this page's file is written."""
    dir_path: Path
    """Relative directory holding this page's children."""
    has_children: bool

    def target(self, root: Path, extension: str) -> Path:
        """Return this page's file path under ``root`` with ``extension``."""
        return Path(root) / self.parent_dir / f"{self.base_name}{extension}"

    @property
    def markdown_path(self) -> Path:
        """Relative path of this page's Markdown file."""
        return self.parent_dir / f"{self.base_name}.md"


def build_hierarchy(
    root_page: Page,
    descendants: list[Page],
    output_directory: Path = Path(),
) -> dict[str, PlacedPage]:
    """Return a mapping of page ID to :class:`PlacedPage`.

    The root page becomes the top-level directory beneath ``output_directory``
    (relative by default). The mapping includes the root page and every
    descendant.
    """
    output_directory = Path(output_directory)

    by_id: dict[str, Page] = {root_page.id: root_page}
    for page in descendants:
        by_id[page.id] = page

    # Pages whose parent is unknown attach to the root so nothing is lost.
    children: dict[str, list[Page]] = {}
    for page in descendants:
        parent = page.parent_id
        if parent is None or parent not in by_id or parent == page.id:
            parent = root_page.id
        children.setdefault(parent, []).append(page)

    has_children = {pid: bool(kids) for pid, kids in children.items()}

    root_base = _segment_names([root_page])[root_page.id]
    placed: dict[str, PlacedPage] = {
        root_page.id: PlacedPage(
            page=root_page,
            base_name=root_base,
            parent_dir=output_directory,
            dir_path=output_directory / root_base,
            has_children=has_children.get(root_page.id, False),
        )
    }

    # Breadth-first placement guarantees parents are placed before children.
    queue: list[str] = [root_page.id]
    while queue:
        parent_placed = placed[queue.pop(0)]
        kids = children.get(parent_placed.page.id, [])
        segments = _segment_names(kids)
        for child in kids:
            base = segments[child.id]
            placed[child.id] = PlacedPage(
                page=child,
                base_name=base,
                parent_dir=parent_placed.dir_path,
                dir_path=parent_placed.dir_path / base,
                has_children=has_children.get(child.id, False),
            )
            queue.append(child.id)

    return placed


def _segment_names(siblings: list[Page]) -> dict[str, str]:
    """Return collision-resolved sanitised names for a set of sibling pages.

    Deterministic: siblings are ordered by ``(child_position, id)``; the first
    page to claim a name keeps it and later colliding siblings get a page-ID
    suffix. A page's ``NAME.md`` file must not collide with a sibling directory
    literally named ``NAME.md`` either, so file names are claimed too.
    """
    ordered = sorted(
        siblings,
        key=lambda p: (
            p.child_position if p.child_position is not None else 1 << 30,
            _id_sort_key(p.id),
        ),
    )

    used: set[str] = set()
    used_files: set[str] = set()
    result: dict[str, str] = {}
    for page in ordered:
        candidate = sanitise_name(page.title)
        while (
            candidate.lower() in used
            or candidate.lower() in used_files
            or (not page.is_folder and f"{candidate}.md".lower() in used)
        ):
            candidate = add_collision_suffix(candidate, page.id)
        used.add(candidate.lower())
        if not page.is_folder:
            used_files.add(f"{candidate}.md".lower())
        result[page.id] = candidate
    return result


def _id_sort_key(page_id: str) -> tuple[int, str]:
    return (0, page_id.zfill(24)) if page_id.isdigit() else (1, page_id)
