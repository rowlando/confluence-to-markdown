"""``list``: preview which pages would be exported, and where."""

from __future__ import annotations

import argparse

from confluence_to_markdown.cli.options import (
    add_reporting_options,
    add_selection_options,
    add_tls_options,
    load_selection,
    reporter_for,
    selection_header,
)
from confluence_to_markdown.errors import EXIT_SUCCESS
from confluence_to_markdown.models import OUTCOME_EXCLUDED
from confluence_to_markdown.selection.plan import Selection


def add_parser(subparsers) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "list",
        help="Preview the pages an export would write, without downloading.",
        description=(
            "Discover a page hierarchy, apply filters, and show each selected "
            "page with its relative Markdown path. Nothing is downloaded.\n\n"
            "With --format json, each page is one JSON line that "
            "'fetch -' can read from stdin."
        ),
        epilog=(
            "Examples:\n"
            "  confluence-to-markdown list URL --exclude draft\n"
            "  confluence-to-markdown list URL --format json | jq -c 'select(...)'"
            " | confluence-to-markdown fetch -"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", metavar="URL", help="Confluence page or folder URL.")
    add_selection_options(parser)
    add_reporting_options(parser)
    add_tls_options(parser)
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    with reporter_for(args) as reporter:
        _conn, selection, ignore_used = load_selection(args)
        rows, event = selection_header(selection, args, ignore_used)
        reporter.header("Confluence pages", rows, event)
        listed = _emit_tree(selection, reporter)
        reporter.summary(
            "Listing",
            False,
            [
                ("Pages found", "discovered", selection.page_count),
                ("Would export", "matched", listed),
                ("Excluded", "excluded", selection.excluded_count),
                ("Unselected", "unselected", selection.unselected_count),
            ],
        )
    return EXIT_SUCCESS


def _emit_tree(selection: Selection, reporter) -> int:
    listed = 0
    for page in selection.ordered():
        placed = selection.placed[page.id]
        depth = len(placed.parent_dir.parts)
        decision = selection.decisions.get(page.id)
        indent = "  " * depth
        if page.is_folder:
            if decision is not None and decision.outcome == OUTCOME_EXCLUDED:
                continue
            reporter.emit(
                {
                    "type": "folder",
                    "site": selection.site_url,
                    "folderId": page.id,
                    "title": page.title,
                    "depth": depth,
                    "path": placed.dir_path.as_posix(),
                }
            )
            reporter.say(f"{indent}{page.title}/")
            continue
        if decision is None or not decision.selected:
            if reporter.verbose and decision is not None:
                reporter.say(f"{indent}{page.title}  [{decision.outcome.lower()}]")
            continue
        listed += 1
        reporter.emit(
            {
                "type": "page",
                "site": selection.site_url,
                "pageId": page.id,
                "title": page.title,
                "depth": depth,
                "path": placed.markdown_path.as_posix(),
            }
        )
        reporter.say(f"{indent}{page.title}  ->  {placed.markdown_path}")
    return listed
