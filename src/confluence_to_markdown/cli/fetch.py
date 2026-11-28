"""``fetch``: download selected pages with one specific engine."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from confluence_to_markdown.cli.options import (
    add_output_options,
    add_reporting_options,
    add_selection_options,
    add_tls_options,
    connect,
    load_selection,
    reporter_for,
    selection_header,
)
from confluence_to_markdown.engines import create_engine, engine_names
from confluence_to_markdown.errors import UsageError
from confluence_to_markdown.exporting import (
    export_placed,
    export_selection,
    summarise,
)
from confluence_to_markdown.models import STATUS_FAILED, DownloadResult, Page
from confluence_to_markdown.selection.hierarchy import PlacedPage

DEFAULT_OUTPUT = "./confluence-export"


def add_parser(subparsers) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "fetch",
        help="Download pages in a raw engine format (e.g. Word) for piping.",
        description=(
            "Download each selected page with a single export engine and no "
            "post-processing. Pass '-' instead of a URL to read the pages "
            "from 'list --format json' on stdin."
        ),
        epilog=(
            "Examples:\n"
            "  confluence-to-markdown fetch URL --as word -o ./docs\n"
            "  confluence-to-markdown list URL --format json"
            " | confluence-to-markdown fetch - --as markdown"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "url",
        metavar="URL|-",
        help="Confluence page or folder URL, or '-' to read pages from stdin.",
    )
    parser.add_argument(
        "--as",
        dest="engine",
        default="markdown",
        metavar="ENGINE",
        help=f"Export engine: {', '.join(engine_names())} (default: %(default)s).",
    )
    add_output_options(
        parser,
        default=DEFAULT_OUTPUT,
        overwrite_help="Replace existing files (default: skip them).",
    )
    add_selection_options(parser)
    add_reporting_options(parser)
    add_tls_options(parser)
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    output = Path(args.output)
    if args.engine not in engine_names():
        raise UsageError(
            f"unknown engine {args.engine!r} (choose from: {', '.join(engine_names())})"
        )
    if args.url == "-":
        if args.include or args.exclude or args.ignore_file or args.include_root:
            raise UsageError(
                "selection options apply to a URL; filter the piped list instead."
            )
        return _run_stdin(args, output)

    with reporter_for(args) as reporter:
        conn, selection, ignore_used = load_selection(args)
        rows, event = selection_header(
            selection,
            args,
            ignore_used,
            extra_rows=[("Output", output), ("Engine", args.engine)],
            extra_event={"outputDirectory": str(output), "engine": args.engine},
        )
        reporter.header("Confluence fetch", rows, event)
        engine = create_engine(args.engine, conn.site_url, conn.session)
        results = export_selection(
            selection, engine, output, overwrite=args.overwrite, reporter=reporter
        )
        return summarise(results, reporter, activity="Fetch", selection=selection)


def _run_stdin(args: argparse.Namespace, output: Path) -> int:
    with reporter_for(args) as reporter:
        reporter.header(
            "Confluence fetch",
            [("Input", "stdin"), ("Output", output), ("Engine", args.engine)],
            {"input": "stdin", "outputDirectory": str(output), "engine": args.engine},
        )
        results: list[DownloadResult] = []
        engines: dict[str, object] = {}
        for site, placed, error in _read_pages(sys.stdin):
            if error is not None:
                result = DownloadResult(placed.page, STATUS_FAILED, None, error)
                reporter.result(result)
                results.append(result)
                continue
            if site not in engines:
                conn = connect(args, site)
                engines[site] = create_engine(args.engine, site, conn.session)
            results += export_placed(
                [placed],
                engines[site],
                output,
                overwrite=args.overwrite,
                reporter=reporter,
            )
        return summarise(results, reporter, activity="Fetch")


def _read_pages(stream) -> Iterator[tuple[str, PlacedPage, str | None]]:
    """Yield ``(site, placed, error)`` for each ``page`` line in ``stream``."""
    for number, line in enumerate(stream, start=1):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise UsageError(f"stdin line {number}: invalid JSON ({exc})") from None
        if not isinstance(event, dict) or event.get("type") != "page":
            continue
        try:
            site, page_id = event["site"], str(event["pageId"])
            title, raw_path = event.get("title") or page_id, event["path"]
        except KeyError as exc:
            raise UsageError(f"stdin line {number}: missing {exc}") from None

        page = Page(page_id, title, None, int(event.get("depth", 0)), None)
        rel = PurePosixPath(raw_path)
        error = None
        if rel.is_absolute() or ".." in rel.parts or not rel.name:
            error = f"unsafe path: {raw_path}"
            rel = PurePosixPath(page_id)
        base = rel.name[: -len(".md")] if rel.name.endswith(".md") else rel.name
        parent = Path(*rel.parent.parts) if rel.parent.parts else Path()
        placed = PlacedPage(page, base, parent, parent / base, False)
        yield site, placed, error
