"""``confluence-to-markdown`` command-line entry point.

``confluence-to-markdown URL`` is shorthand for ``confluence-to-markdown export
URL``. The other subcommands are small, pipeable building blocks for power
users.
"""

from __future__ import annotations

import argparse
import os
import sys

from confluence_to_markdown import __version__
from confluence_to_markdown.cli import convert, export, fetch, listing
from confluence_to_markdown.errors import (
    EXIT_FAILURES,
    EXIT_INVALID_USAGE,
    ConfluenceToMarkdownError,
)

PROG = "confluence-to-markdown"
DEBUG_ENV_VAR = "CONFLUENCE_TO_MARKDOWN_DEBUG"
COMMANDS = {"export": export, "list": listing, "fetch": fetch, "convert": convert}
_TOP_LEVEL_FLAGS = {"-h", "--help", "--version"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        usage=f"{PROG} URL [options]\n       {PROG} COMMAND ...",
        description="Download a Confluence page hierarchy as a tree of Markdown files.",
        epilog=(
            "Examples:\n"
            f"  {PROG} URL                      # Markdown into ./markdown-export\n"
            f"  {PROG} URL --with-images        # keep images (slower)\n"
            f"  {PROG} URL --include security --exclude draft\n"
            f"  {PROG} list URL                 # preview what would be exported\n\n"
            f"Run '{PROG} export --help' for every export option.\n"
            "Credentials: CONFLUENCE_EMAIL plus a token from CONFLUENCE_API_TOKEN,\n"
            "CONFLUENCE_API_TOKEN_FILE, CONFLUENCE_CREDENTIAL_COMMAND or a prompt."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(
        dest="command", title="commands", metavar="COMMAND"
    )
    for module in COMMANDS.values():
        module.add_parser(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and argv[0] not in _TOP_LEVEL_FLAGS:
        argv = ["export", *argv]

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_INVALID_USAGE

    try:
        return args.handler(args)
    except ConfluenceToMarkdownError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:
        if os.environ.get(DEBUG_ENV_VAR):
            raise
        print(
            f"error: unexpected {type(exc).__name__}. Set {DEBUG_ENV_VAR}=1 "
            "to show the full traceback.",
            file=sys.stderr,
        )
        return EXIT_FAILURES
