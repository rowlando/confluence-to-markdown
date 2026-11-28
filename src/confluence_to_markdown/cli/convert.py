"""``convert``: turn a local folder of Word/HTML files into Markdown."""

from __future__ import annotations

import argparse
from pathlib import Path

from confluence_to_markdown.cli.options import (
    add_output_options,
    add_reporting_options,
    reporter_for,
)
from confluence_to_markdown.convert.backends import BACKEND_NAMES, get_backend
from confluence_to_markdown.convert.document import STATUS_CONVERTED, convert_file
from confluence_to_markdown.convert.walk import find_inputs, output_path_for
from confluence_to_markdown.errors import EXIT_FAILURES, EXIT_SUCCESS, UsageError
from confluence_to_markdown.models import STATUS_FAILED, STATUS_SKIPPED

DEFAULT_OUTPUT = "./markdown-export"
DEFAULT_BACKEND = "markitdown"


def add_parser(subparsers) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "convert",
        help="Convert a local folder of Word documents to Markdown (offline).",
        description=(
            "Convert a directory of Word documents (including Confluence "
            "'Export to Word' MHTML .doc files) and HTML files into a mirrored "
            "tree of Markdown, extracting images into '<name>.assets/' folders. "
            "No network access is needed."
        ),
        epilog=(
            "Examples:\n"
            "  confluence-to-markdown convert ./confluence-export -o ./markdown\n"
            "  confluence-to-markdown convert ./docs --backend pandoc --flatten"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "input_dir", metavar="DOCS_DIR", help="Directory of documents to convert."
    )
    add_output_options(
        parser,
        default=DEFAULT_OUTPUT,
        overwrite_help="Replace existing Markdown and assets (default: skip them).",
    )
    parser.add_argument(
        "--backend",
        choices=BACKEND_NAMES,
        default=DEFAULT_BACKEND,
        help="HTML-to-Markdown converter (default: %(default)s).",
    )
    parser.add_argument(
        "--flatten",
        action="store_true",
        help="Write every .md in the output root instead of mirroring folders.",
    )
    add_reporting_options(parser)
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    if not input_dir.is_dir():
        raise UsageError(f"input directory not found: {input_dir}")
    output_dir = Path(args.output)
    backend = get_backend(args.backend)

    with reporter_for(args) as reporter:
        sources = find_inputs(input_dir)
        reporter.header(
            "Convert to Markdown",
            [
                ("Input", input_dir),
                ("Output", output_dir),
                ("Backend", args.backend),
                ("Documents found", len(sources)),
            ],
            {
                "inputDirectory": str(input_dir),
                "outputDirectory": str(output_dir),
                "backend": args.backend,
                "documentsFound": len(sources),
            },
        )

        counts = {STATUS_CONVERTED: 0, STATUS_SKIPPED: 0, STATUS_FAILED: 0}
        images = 0
        for source, output in _plan_outputs(sources, input_dir, output_dir, args):
            result = convert_file(source, output, backend, overwrite=args.overwrite)
            counts[result.status] += 1
            reporter.emit(
                {
                    "type": "result",
                    "source": str(source),
                    "output": str(output),
                    "status": result.status,
                    "images": result.images,
                    "error": result.error,
                }
            )
            if result.status == STATUS_CONVERTED:
                images += result.images
                extra = f" (+{result.images} image(s))" if result.images else ""
                reporter.say(f"{result.status:<11} {source.name} -> {output}{extra}")
            elif result.status == STATUS_SKIPPED:
                reporter.say(f"{result.status:<11} {source.name} (exists: {output})")
            else:
                reporter.say(
                    f"{result.status:<11} {source.name}: {result.error}", error=True
                )

        failed = counts[STATUS_FAILED]
        reporter.summary(
            "Conversion",
            bool(failed),
            [
                ("Converted", "converted", counts[STATUS_CONVERTED]),
                ("Skipped existing", "skipped", counts[STATUS_SKIPPED]),
                ("Failed", "failed", failed),
                ("Images", "images", images),
            ],
        )
    return EXIT_FAILURES if failed else EXIT_SUCCESS


def _plan_outputs(sources, input_dir, output_dir, args) -> list[tuple[Path, Path]]:
    """Compute (source, output) pairs, disambiguating flatten collisions."""
    plan: list[tuple[Path, Path]] = []
    claimed: dict[Path, int] = {}
    for source in sources:
        output = output_path_for(source, input_dir, output_dir, flatten=args.flatten)
        plan.append((source, _disambiguate(output, claimed)))
    return plan


def _disambiguate(output: Path, claimed: dict[Path, int]) -> Path:
    """Ensure two inputs never map to the same output path in one run."""
    if output not in claimed:
        claimed[output] = 1
        return output
    stem, suffix = output.stem, output.suffix
    while True:
        claimed[output] = claimed.get(output, 1) + 1
        candidate = output.with_name(f"{stem}-{claimed[output]}{suffix}")
        if candidate not in claimed:
            claimed[candidate] = 1
            return candidate
