import pytest
import requests

import confluence_to_markdown.engines.markdown as markdown_engine
from confluence_to_markdown.engines.markdown import MarkdownEngine
from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import Page
from confluence_to_markdown.selection.hierarchy import build_hierarchy

from .fakes import SITE, FakeResp


def placed():
    root = Page("100", "Root", None, 0, None)
    page = Page("111", "A+B", "100", 1, None)
    return build_hierarchy(root, [page])["111"]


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


def test_request_heading_skip_and_overwrite(tmp_path):
    session = SingleSession(FakeResp(json_data=body()))
    engine = MarkdownEngine(SITE, session)
    page = placed()
    result = engine.download(page, tmp_path, overwrite=False)
    assert result.status == "DOWNLOADED"
    assert result.path == tmp_path / "Root" / "A+B.md"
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
    assert engine.download(page, tmp_path, overwrite=False).status == "SKIPPED"
    assert len(session.calls) == 1
    session.response = FakeResp(json_data=body("updated", "New"))
    assert engine.download(page, tmp_path, overwrite=True).status == "DOWNLOADED"
    assert result.path.read_text() == "# New\n\nupdated"


def test_missing_title_uses_page_title_and_preserves_markdown(tmp_path):
    session = SingleSession(
        FakeResp(json_data={"body": {"markdown": {"value": "![x](https://e.test/x)"}}})
    )
    result = MarkdownEngine(SITE, session).download(placed(), tmp_path, overwrite=False)
    assert result.path.read_text() == "# A\\+B\n\n![x](https://e.test/x)"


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
    engine = MarkdownEngine(SITE, SingleSession(response))
    result = engine.download(placed(), tmp_path, overwrite=False)
    assert result.status == "FAILED"
    assert error in result.error
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("status", [401, 403])
def test_authentication_aborts(tmp_path, status):
    engine = MarkdownEngine(SITE, SingleSession(FakeResp(status=status)))
    with pytest.raises(AuthError):
        engine.download(placed(), tmp_path, overwrite=False)


def test_failed_atomic_replace_preserves_existing_file(tmp_path, monkeypatch):
    page = placed()
    target = page.target(tmp_path, ".md")
    target.parent.mkdir(parents=True)
    target.write_text("original")

    def fail_replace(*args):
        raise OSError("disk failure")

    monkeypatch.setattr(markdown_engine.os, "replace", fail_replace)
    engine = MarkdownEngine(SITE, SingleSession(FakeResp(json_data=body())))
    result = engine.download(page, tmp_path, overwrite=True)
    assert result.status == "FAILED"
    assert "disk failure" in result.error
    assert target.read_text() == "original"
    assert list(target.parent.iterdir()) == [target]


def test_page_file_cannot_collide_with_sibling_folder(tmp_path):
    root = Page("100", "Root", None, 0, None)
    page = Page("111", "Guide", "100", 1, 0)
    folder = Page("112", "Guide.md", "100", 1, 1, content_type="folder")
    child = Page("113", "Child", "112", 2, 0)
    nodes = build_hierarchy(root, [page, folder, child])
    engine = MarkdownEngine(SITE, SingleSession(FakeResp(json_data=body())))
    assert engine.download(nodes["111"], tmp_path, overwrite=False).status == (
        "DOWNLOADED"
    )
    assert engine.download(nodes["113"], tmp_path, overwrite=False).status == (
        "DOWNLOADED"
    )
    assert nodes["112"].dir_path.name != "Guide.md"
