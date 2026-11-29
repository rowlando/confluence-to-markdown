"""Option groups and setup shared by the subcommands."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import requests

from confluence_to_markdown.confluence.auth import (
    build_session,
    enable_system_trust_store,
    load_auth,
)
from confluence_to_markdown.confluence.client import ConfluenceClient
from confluence_to_markdown.confluence.urls import parse_root_url
from confluence_to_markdown.errors import UsageError
from confluence_to_markdown.reporting import Reporter
from confluence_to_markdown.selection.filters import load_ignore_terms
from confluence_to_markdown.selection.plan import Selection, select

DEFAULT_IGNORE_FILE = ".confluence-to-markdown-ignore"


def add_selection_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("page selection")
    group.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="TEXT",
        help="Only export pages whose titles contain TEXT (repeatable).",
    )
    group.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="TEXT",
        help="Skip pages whose titles contain TEXT, and everything beneath "
        "them (repeatable).",
    )
    group.add_argument(
        "--ignore-file",
        default=None,
        metavar="PATH",
        help="Extra exclude terms, one per line "
        f"(default: ./{DEFAULT_IGNORE_FILE} if present).",
    )
    group.add_argument(
        "--include-root",
        action="store_true",
        help="Also export the root page itself (folders have no content).",
    )


def add_output_options(
    parser: argparse.ArgumentParser, *, default: str, overwrite_help: str
) -> None:
    group = parser.add_argument_group("output")
    group.add_argument(
        "-o",
        "--output",
        default=default,
        metavar="DIR",
        help="Output directory (default: %(default)s).",
    )
    group.add_argument("--overwrite", action="store_true", help=overwrite_help)


def add_reporting_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("reporting")
    group.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="'json' writes one JSON object per line (JSON Lines) to stdout "
        "for piping (default: %(default)s).",
    )
    group.add_argument(
        "--manifest",
        default=None,
        metavar="PATH",
        help="Also write the JSON Lines record of the run to PATH.",
    )
    group.add_argument(
        "--verbose",
        action="store_true",
        help="Show extra detail, including excluded and unselected pages.",
    )


def add_tls_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group(
        "TLS (corporate proxies)",
        "Credentials: CONFLUENCE_EMAIL plus a token from CONFLUENCE_API_TOKEN, "
        "CONFLUENCE_API_TOKEN_FILE, CONFLUENCE_CREDENTIAL_COMMAND or a prompt.",
    )
    group.add_argument(
        "--ca-bundle",
        default=None,
        metavar="PATH",
        help="CA certificate bundle to trust (REQUESTS_CA_BUNDLE also honoured).",
    )
    group.add_argument(
        "--system-certs",
        action="store_true",
        help="Use the OS trust store (default when 'truststore' is installed).",
    )
    group.add_argument(
        "--no-system-certs",
        action="store_true",
        help="Use the bundled certifi CA list instead of the OS trust store.",
    )
    group.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification (not recommended).",
    )


def reporter_for(args: argparse.Namespace) -> Reporter:
    manifest = Path(args.manifest) if args.manifest else None
    return Reporter(args.format, manifest, verbose=args.verbose)


@dataclass(frozen=True)
class Connection:
    site_url: str
    session: requests.Session


def connect(args: argparse.Namespace, site_url: str) -> Connection:
    """Load credentials, apply the TLS strategy, and build a session."""
    auth = load_auth()
    verify = configure_tls(args)
    return Connection(site_url, build_session(auth, site_url, verify=verify))


def load_selection(args: argparse.Namespace) -> tuple[Connection, Selection, Path]:
    """Parse the root URL, connect, discover, and filter.

    Returns the connection, the selection, and the ignore file used (or None).
    """
    site_url, root_id, root_type = parse_root_url(args.url)
    conn = connect(args, site_url)

    if args.ignore_file is not None:
        ignore_path, explicit = Path(args.ignore_file), True
    else:
        ignore_path, explicit = Path(DEFAULT_IGNORE_FILE), False
    ignore_terms = load_ignore_terms(ignore_path, explicit=explicit)

    client = ConfluenceClient(site_url, None, session=conn.session)
    selection = select(
        client,
        site_url,
        root_id,
        root_type,
        include=list(args.include),
        exclude=list(args.exclude) + ignore_terms,
        include_root=args.include_root,
    )
    ignore_used = ignore_path if (ignore_terms or explicit) else None
    return conn, selection, ignore_used


def selection_header(
    selection: Selection,
    args: argparse.Namespace,
    ignore_used: Path | None,
    extra_rows: list[tuple[str, object]] = (),
    extra_event: dict | None = None,
) -> tuple[list[tuple[str, object]], dict]:
    rows: list[tuple[str, object]] = [
        ("Site", selection.site_url),
        ("Root", f"{selection.root_page.title} ({selection.root_page.id})"),
        ("Include root", "yes" if selection.root_is_candidate else "no"),
        ("Pages found", selection.page_count),
        ("Folders found", selection.folder_count),
        ("Selected", selection.selected_count),
        ("Excluded", selection.excluded_count),
        ("Unselected", selection.unselected_count),
        *extra_rows,
    ]
    if ignore_used is not None:
        rows.append(("Ignore file", ignore_used))
    event = {
        "site": selection.site_url,
        "rootPageId": selection.root_page.id,
        "rootPageTitle": selection.root_page.title,
        "includeRoot": args.include_root,
        "descendantPages": selection.page_count,
        "descendantFolders": selection.folder_count,
        "matchingPages": selection.selected_count,
        "excludedPages": selection.excluded_count,
        "unselectedPages": selection.unselected_count,
        "ignoreFile": str(ignore_used) if ignore_used is not None else None,
        **(extra_event or {}),
    }
    return rows, event


# -- TLS ---------------------------------------------------------------------


def _resolve_verify(args: argparse.Namespace) -> bool | str | None:
    if args.insecure:
        if args.ca_bundle:
            raise UsageError("Use either --ca-bundle or --insecure, not both.")
        return False
    if args.ca_bundle:
        path = Path(args.ca_bundle)
        if not path.is_file():
            raise UsageError(f"CA bundle not found: {path}")
        return str(path)
    return None


def _resolve_system_certs(args: argparse.Namespace) -> bool | None:
    if args.system_certs and args.no_system_certs:
        raise UsageError("Use either --system-certs or --no-system-certs, not both.")
    if args.system_certs:
        return True
    if args.no_system_certs:
        return False
    return None


def configure_tls(args: argparse.Namespace) -> bool | str | None:
    """Apply the TLS trust strategy and return the ``verify`` value for requests.

    Precedence: ``--insecure`` > ``--ca-bundle`` > OS trust store (default when
    available) > bundled certifi list.
    """
    verify = _resolve_verify(args)
    system_certs = _resolve_system_certs(args)

    if verify is False:
        if system_certs is True:
            raise UsageError("--system-certs cannot be combined with --insecure.")
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print(
            "warning: TLS certificate verification is disabled (--insecure); "
            "your API token can be intercepted.",
            file=sys.stderr,
        )
        return verify

    if verify is not None:
        if system_certs is True:
            raise UsageError("--system-certs cannot be combined with --ca-bundle.")
        return verify

    if system_certs is False:
        return None
    enabled = enable_system_trust_store()
    if system_certs is True and not enabled:
        raise UsageError(
            "--system-certs requires the 'truststore' package. "
            "Install it with `pip install truststore`, or use --ca-bundle."
        )
    return None
