"""Command-line entry point for the beta native Markdown export."""

from confluence_word_export.cli import main as export_main


def main(argv: list[str] | None = None) -> int:
    return export_main(argv, native=True)


if __name__ == "__main__":
    raise SystemExit(main())
