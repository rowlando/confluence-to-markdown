"""Run an engine over a selection and summarise the results."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from confluence_to_markdown.engines.base import PageExporter
from confluence_to_markdown.errors import EXIT_FAILURES, EXIT_SUCCESS
from confluence_to_markdown.models import (
    OUTCOME_EXCLUDED,
    STATUS_DOWNLOADED,
    STATUS_EXCLUDED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    STATUS_UNSELECTED,
    DownloadResult,
)
from confluence_to_markdown.reporting import Reporter
from confluence_to_markdown.selection.hierarchy import PlacedPage
from confluence_to_markdown.selection.plan import Selection


def export_selection(
    selection: Selection,
    engine: PageExporter,
    root: Path,
    *,
    overwrite: bool,
    reporter: Reporter,
) -> list[DownloadResult]:
    """Export every selected page; report every page's outcome."""
    root_dir = Path(root) / selection.placed[selection.root_page.id].dir_path
    root_dir.mkdir(parents=True, exist_ok=True)

    results: list[DownloadResult] = []
    for page in selection.ordered():
        if page.is_folder:
            continue
        decision = selection.decisions.get(page.id)
        if decision is None or not decision.selected:
            reason = decision.reason if decision else "n/a"
            excluded = decision is not None and decision.outcome == OUTCOME_EXCLUDED
            status = STATUS_EXCLUDED if excluded else STATUS_UNSELECTED
            result = DownloadResult(page, status, None, None)
            reporter.result(result, reason=reason)
        else:
            result = engine.download(
                selection.placed[page.id], root, overwrite=overwrite
            )
            _report(reporter, result)
        results.append(result)
    return results


def export_placed(
    placed: Iterable[PlacedPage],
    engine: PageExporter,
    root: Path,
    *,
    overwrite: bool,
    reporter: Reporter,
) -> list[DownloadResult]:
    """Export pre-placed pages (e.g. read from ``list --format json``)."""
    results = []
    for item in placed:
        result = engine.download(item, root, overwrite=overwrite)
        _report(reporter, result)
        results.append(result)
    return results


def _report(reporter: Reporter, result: DownloadResult) -> None:
    if result.images is None:
        reporter.result(result)
    else:
        reporter.result(result, images=result.images)


def summarise(
    results: list[DownloadResult],
    reporter: Reporter,
    *,
    activity: str,
    selection: Selection | None = None,
    images: bool = False,
) -> int:
    """Print/emit the run summary and return the exit code."""

    def count(status: str) -> int:
        return sum(1 for r in results if r.status == status)

    failed = count(STATUS_FAILED)
    rows: list[tuple[str, str, int]] = []
    if selection is not None:
        rows += [
            ("Pages found", "discovered", selection.page_count),
            ("Selected", "matched", selection.selected_count),
        ]
    rows += [
        ("Exported", "downloaded", count(STATUS_DOWNLOADED)),
        ("Skipped existing", "skipped", count(STATUS_SKIPPED)),
    ]
    if selection is not None:
        rows += [
            ("Excluded", "excluded", count(STATUS_EXCLUDED)),
            ("Unselected", "unselected", count(STATUS_UNSELECTED)),
        ]
    rows.append(("Failed", "failed", failed))
    if images:
        rows.append(("Images", "images", sum(r.images or 0 for r in results)))
    reporter.summary(activity, bool(failed), rows)
    return EXIT_FAILURES if failed else EXIT_SUCCESS
