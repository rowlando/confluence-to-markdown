"""``export``: the default command — a Confluence hierarchy to Markdown."""

from __future__ import annotations

import argparse
import tempfile
from contextlib import nullcontext
from pathlib import Path

from confluence_to_markdown.cli.options import (
    add_output_options,
    add_reporting_options,
    add_selection_options,
    add_tls_options,
    load_selection,
    reporter_for,
    selection_header,
)
from confluence_to_markdown.convert.backends import BACKEND_NAMES, get_backend
from confluence_to_markdown.engines import create_engine
from confluence_to_markdown.engines.word_markdown import WordToMarkdownEngine
from confluence_to_markdown.errors import UsageError
from confluence_to_markdown.exporting import export_selection, summarise

DEFAULT_OUTPUT = "./markdown-export"
DEFAULT_BACKEND = "markitdown"


def add_parser(subparsers) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "export",
        help="Export a page hierarchy as Markdown (default; the command name "
        "can be omitted).",
        description=(
            "Export a Confluence page (or folder) and everything beneath it "
            "as a tree of Markdown files.\n\n"
            "By default this uses Confluence's native Markdown, which is fast "
            "but has no images. --with-images uses each page's Word export "
            "instead and converts it locally, keeping images (about 2x slower)."
        ),
        epilog=(
            "Examples:\n"
            "  confluence-to-markdown URL\n"
            "  confluence-to-markdown URL -o ./docs --with-images\n"
            "  confluence-to-markdown URL --include security --exclude draft"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", metavar="URL", help="Confluence page or folder URL.")
    add_output_options(
        parser,
        default=DEFAULT_OUTPUT,
        overwrite_help="Replace existing Markdown files (default: skip them).",
    )
    images = parser.add_argument_group("images")
    images.add_argument(
        "--with-images",
        action="store_true",
        help="Keep images by exporting via Confluence's Word export.",
    )
    images.add_argument(
        "--keep-docs",
        metavar="DIR",
        help="With --with-images: keep the downloaded Word files in DIR and "
        "reuse them on later runs (default: a temporary directory).",
    )
    images.add_argument(
        "--backend",
        choices=BACKEND_NAMES,
        default=None,
        help=f"With --with-images: HTML-to-Markdown converter "
        f"(default: {DEFAULT_BACKEND}).",
    )
    add_selection_options(parser)
    add_reporting_options(parser)
    add_tls_options(parser)
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    if not args.with_images and (args.keep_docs or args.backend):
        raise UsageError("--keep-docs and --backend require --with-images.")
    backend = get_backend(args.backend or DEFAULT_BACKEND) if args.with_images else None
    output = Path(args.output)

    with reporter_for(args) as reporter:
        conn, selection, ignore_used = load_selection(args)
        engine_name = "word" if args.with_images else "markdown"
        rows, event = selection_header(
            selection,
            args,
            ignore_used,
            extra_rows=[
                ("Output", output),
                ("Images", "yes (via Word export)" if args.with_images else "no"),
            ],
            extra_event={
                "outputDirectory": str(output),
                "engine": engine_name,
                "withImages": args.with_images,
            },
        )
        reporter.header("Confluence to Markdown", rows, event)

        if args.with_images:
            docs = (
                nullcontext(args.keep_docs)
                if args.keep_docs
                else tempfile.TemporaryDirectory(prefix="confluence-to-markdown-")
            )
            with docs as docs_root:
                word = create_engine("word", conn.site_url, conn.session)
                engine = WordToMarkdownEngine(word, Path(docs_root), backend)
                results = export_selection(
                    selection,
                    engine,
                    output,
                    overwrite=args.overwrite,
                    reporter=reporter,
                )
        else:
            engine = create_engine("markdown", conn.site_url, conn.session)
            results = export_selection(
                selection, engine, output, overwrite=args.overwrite, reporter=reporter
            )

        return summarise(
            results,
            reporter,
            activity="Export",
            selection=selection,
            images=args.with_images,
        )
