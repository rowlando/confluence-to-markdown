import json
import os
import subprocess
from pathlib import Path

import pytest
import requests

import confluence_word_export.cli as cli
import confluence_word_export.markdown_downloader as markdown_downloader
from confluence_word_export.errors import AuthError
from confluence_word_export.hierarchy import build_hierarchy
from confluence_word_export.markdown_cli import main
from confluence_word_export.markdown_downloader import MarkdownDownloader
from confluence_word_export.models import Auth, Page

from .test_cli import FakeResp

SITE = "https://x.atlassian.net"
URL = SITE + "/wiki/spaces/TEAM/pages/100/Root"
FOLDER_URL = SITE + "/wiki/spaces/TEAM/folder/900/Root"
AUTH = Auth("a@b.com", "token")


def placed(tmp_path):
    root = Page("100", "Root", None, 0, None)
    page = Page("111", "A+B", "100", 1, None)
    return build_hierarchy(root, [page], tmp_path)["111"]


class SingleSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def body(value="Hello", title="A *title*!"):
    return {"title": title, "body": {"markdown": {"value": value}}}


def test_native_request_heading_and_skip_overwrite(tmp_path):
    session = SingleSession(FakeResp(json_data=body()))
    downloader = MarkdownDownloader(SITE, AUTH, session)
    page = placed(tmp_path)
    result = downloader.download(page, overwrite=False)
    assert result.status == "DOWNLOADED"
    assert result.path.read_text() == "# A \\*title\\*\\!\n\nHello"
    assert session.calls == [
        (
            SITE + "/wiki/api/v2/pages/111",
            {
                "params": {"body-format": "markdown"},
                "headers": {"Accept": "application/json"},
                "timeout": (10, 120),
                "allow_redirects": False,
            },
        )
    ]
    assert downloader.download(page, overwrite=False).status == "SKIPPED"
    assert len(session.calls) == 1
    session.response = FakeResp(json_data=body("updated", "New"))
    assert downloader.download(page, overwrite=True).status == "DOWNLOADED"
    assert result.path.read_text() == "# New\n\nupdated"


def test_missing_title_uses_page_title_and_preserves_markdown(tmp_path):
    session = SingleSession(
        FakeResp(
            json_data={
                "body": {"markdown": {"value": "![x](https://example.test/x.png)"}}
            }
        )
    )
    result = MarkdownDownloader(SITE, AUTH, session).download(
        placed(tmp_path), overwrite=False
    )
    assert result.path.read_text() == "# A\\+B\n\n![x](https://example.test/x.png)"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (FakeResp(status=400), "HTTP 400"),
        (FakeResp(status=404), "HTTP 404"),
        (FakeResp(status=302), "HTTP 302"),
        (FakeResp(), "invalid JSON"),
        (FakeResp(json_data=[]), "invalid JSON"),
        (FakeResp(json_data={"body": []}), "missing or empty"),
        (FakeResp(json_data=body("")), "missing or empty"),
        (FakeResp(json_data=body(23)), "missing or empty"),
        (requests.ConnectionError("offline"), "request error"),
    ],
)
def test_failures_do_not_write_output(tmp_path, response, error):
    page = placed(tmp_path)
    result = MarkdownDownloader(SITE, AUTH, SingleSession(response)).download(
        page, overwrite=False
    )
    assert result.status == "FAILED"
    assert error in result.error
    assert not page.parent_dir.exists()


@pytest.mark.parametrize("status", [401, 403])
def test_authentication_aborts(tmp_path, status):
    downloader = MarkdownDownloader(SITE, AUTH, SingleSession(FakeResp(status=status)))
    with pytest.raises(AuthError):
        downloader.download(placed(tmp_path), overwrite=False)


def test_failed_atomic_replace_preserves_existing_file(tmp_path, monkeypatch):
    page = placed(tmp_path)
    page.parent_dir.mkdir(parents=True)
    target = page.parent_dir / "A+B.md"
    target.write_text("original")

    def fail_replace(*args):
        raise OSError("disk failure")

    monkeypatch.setattr(markdown_downloader.os, "replace", fail_replace)
    result = MarkdownDownloader(
        SITE, AUTH, SingleSession(FakeResp(json_data=body()))
    ).download(page, overwrite=True)
    assert result.status == "FAILED"
    assert "disk failure" in result.error
    assert target.read_text() == "original"
    assert list(page.parent_dir.iterdir()) == [target]


class HierarchySession:
    def __init__(self):
        self.exports = []

    def get(self, url, params=None, **kwargs):
        if params and params.get("body-format") == "markdown":
            page_id = url.rsplit("/", 1)[-1]
            self.exports.append(page_id)
            return FakeResp(json_data=body("content", f"Page {page_id}"))
        if url.endswith("/descendants"):
            return FakeResp(
                json_data={
                    "results": [
                        {
                            "id": "110",
                            "title": "Folder+One",
                            "type": "folder",
                            "parentId": "100",
                            "depth": 1,
                        },
                        {
                            "id": "111",
                            "title": "Keep+Me",
                            "type": "page",
                            "parentId": "110",
                            "depth": 2,
                        },
                        {
                            "id": "112",
                            "title": "Keep Me",
                            "type": "page",
                            "parentId": "110",
                            "depth": 2,
                        },
                        {
                            "id": "113",
                            "title": "Archive",
                            "type": "folder",
                            "parentId": "100",
                            "depth": 1,
                        },
                        {
                            "id": "114",
                            "title": "Keep hidden",
                            "type": "page",
                            "parentId": "113",
                            "depth": 2,
                        },
                    ]
                }
            )
        if url.endswith("/folders/900"):
            return FakeResp(json_data={"id": "100", "title": "Root"})
        return FakeResp(json_data={"id": "100", "title": "Root"})


def patch_cli(monkeypatch):
    session = HierarchySession()
    monkeypatch.setattr(cli, "load_auth", lambda: AUTH)
    monkeypatch.setattr(cli, "enable_system_trust_store", lambda: True)
    monkeypatch.setattr(cli, "build_session", lambda auth, verify=None: session)
    monkeypatch.setattr(cli, "DEFAULT_IGNORE_FILE", "__none__")
    return session


def test_native_hierarchy_filters_clean_names_and_reporting(
    tmp_path, monkeypatch, capsys
):
    session = patch_cli(monkeypatch)
    args = [
        URL,
        "--output",
        str(tmp_path),
        "--clean-names",
        "--include",
        "keep",
        "--exclude",
        "archive",
        "--format",
        "json",
    ]
    assert main(args) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert session.exports == ["111", "112"]
    directory = tmp_path / "Root" / "Folder One"
    assert (directory / "Keep Me.md").read_text() == "# Page 111\n\ncontent"
    assert (directory / "Keep Me - 112.md").read_text() == "# Page 112\n\ncontent"
    assert not (tmp_path / "Root" / "Archive").exists()
    assert (
        next(event for event in events if event["type"] == "summary")["downloaded"] == 2
    )


def test_native_page_file_cannot_collide_with_sibling_folder(tmp_path):
    root = Page("100", "Root", None, 0, None)
    page = Page("111", "Guide", "100", 1, 0)
    folder = Page("112", "Guide.md", "100", 1, 1, content_type="folder")
    child = Page("113", "Child", "112", 2, 0)
    nodes = build_hierarchy(root, [page, folder, child], tmp_path, markdown_paths=True)
    downloader = MarkdownDownloader(
        SITE, AUTH, SingleSession(FakeResp(json_data=body()))
    )
    assert downloader.download(nodes["111"], overwrite=False).status == "DOWNLOADED"
    assert downloader.download(nodes["113"], overwrite=False).status == "DOWNLOADED"
    assert nodes["112"].dir_path.name != "Guide.md"


def test_list_only_does_not_export_or_create_tree(tmp_path, monkeypatch):
    session = patch_cli(monkeypatch)
    output = tmp_path / "out"
    assert main([URL, "--list-only", "--output", str(output)]) == 0
    assert session.exports == []
    assert not output.exists()


def test_folder_root_is_not_exported(tmp_path, monkeypatch):
    session = patch_cli(monkeypatch)
    assert main([FOLDER_URL, "--include-root", "--output", str(tmp_path)]) == 0
    assert "100" not in session.exports
    assert set(session.exports) == {"111", "112", "114"}


def test_page_root_is_exported_when_requested(tmp_path, monkeypatch):
    session = patch_cli(monkeypatch)
    assert main([URL, "--include-root", "--output", str(tmp_path)]) == 0
    assert "100" in session.exports
    assert (tmp_path / "Root.md").read_text() == "# Page 100\n\ncontent"


def test_failed_page_is_reported_and_other_pages_continue(
    tmp_path, monkeypatch, capsys
):
    session = patch_cli(monkeypatch)
    get = session.get

    def failing_page(url, params=None, **kwargs):
        if url.endswith("/111") and params and params.get("body-format") == "markdown":
            return FakeResp(status=400)
        return get(url, params=params, **kwargs)

    session.get = failing_page
    assert main([URL, "--output", str(tmp_path), "--format", "json"]) == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    failed = next(
        e for e in events if e["type"] == "result" and e["status"] == "FAILED"
    )
    assert failed["pageId"] == "111"
    assert "HTTP 400" in failed["error"]
    assert next(e for e in events if e["type"] == "summary")["failed"] == 1
    assert (tmp_path / "Root" / "Folder+One" / "Keep Me.md").exists()


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "export-to-markdown.sh"


def run_script(tmp_path, args):
    log = tmp_path / "calls"
    for name in (
        "confluence-word-export",
        "word-to-markdown",
        "confluence-markdown-export",
    ):
        command = tmp_path / name
        command.write_text('#!/bin/bash\nprintf "%s\\n" "$0" "$@" >> "$CALLS"\n')
        command.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(log)}
    result = subprocess.run(
        ["bash", str(SCRIPT), *args], env=env, text=True, capture_output=True
    )
    return result, log.read_text().splitlines() if log.exists() else []


def test_orchestrator_selects_native_and_forwards_options(tmp_path):
    result, calls = run_script(
        tmp_path,
        [
            URL,
            "--export-format",
            "native",
            "--markdown",
            "native out",
            "--clean-names",
            "--overwrite",
            "--",
            "--include",
            "keep",
            "--list-only",
        ],
    )
    assert result.returncode == 0
    assert Path(calls[0]).name == "confluence-markdown-export"
    assert calls[1:] == [
        URL,
        "--output",
        "native out",
        "--clean-names",
        "--overwrite",
        "--include",
        "keep",
        "--list-only",
    ]


def test_orchestrator_defaults_to_word_pipeline(tmp_path):
    result, calls = run_script(tmp_path, [URL])
    assert result.returncode == 0
    assert [Path(call).name for call in calls if call.startswith(str(tmp_path))] == [
        "confluence-word-export",
        "word-to-markdown",
    ]


@pytest.mark.parametrize("option", ["--docs", "--backend"])
def test_orchestrator_rejects_word_options_in_native_mode(tmp_path, option):
    result, calls = run_script(
        tmp_path, [URL, "--export-format", "native", option, "x"]
    )
    assert result.returncode == 2
    assert "only valid" in result.stderr
    assert not calls
