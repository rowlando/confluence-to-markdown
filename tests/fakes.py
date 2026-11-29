"""A fake Confluence site shared by the CLI tests."""

from __future__ import annotations

import confluence_to_markdown.cli.options as options
from confluence_to_markdown.models import Auth
from tests.convert.fixtures import PNG_BYTES, make_mhtml

SITE = "https://x.atlassian.net"
URL = SITE + "/wiki/spaces/TEAM/pages/100/Acme+Docs"
FOLDER_URL = SITE + "/wiki/spaces/TEAM/folder/900/Infra"

# An MHTML Word export with one embedded image.
WORD_BODY = make_mhtml(
    '<h1>Doc</h1><p>Body</p><img src="file:///C:/img.png">',
    [("file:///C:/img.png", PNG_BYTES, "image/png")],
)


def item(iid, parent, depth, typ="page", title=None):
    return {
        "id": iid,
        "title": title or iid,
        "type": typ,
        "parentId": parent,
        "depth": depth,
    }


# Acme Docs (100)
#   Team wiki (111)
#     Authentication (222)
#   Draft notes (333)
#   Archive/ (f) folder
#     Old page (444)
DESCENDANTS = [
    item("111", "100", 1, title="Team wiki"),
    item("222", "111", 2, title="Authentication"),
    item("333", "100", 1, title="Draft notes"),
    item("f", "100", 1, "folder", "Archive"),
    item("444", "f", 2, title="Old page"),
    item("555", "100", 1, "whiteboard", "Whiteboard"),
]


class FakeResp:
    def __init__(self, status=200, json_data=None, headers=None, body=b"", url=SITE):
        self.status_code = status
        self._json = json_data
        self.headers = headers or {}
        self._body = body
        self.history = []
        self.url = url

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConfluence:
    """Routes GETs to emulate the Confluence REST API and both export paths."""

    def __init__(self, descendants=DESCENDANTS):
        self.auth = None
        self.headers = {}
        self.verify = None
        self.descendants = descendants
        self.urls: list[str] = []
        self.markdown_exports: list[str] = []
        self.word_exports: list[str] = []
        self.fail_pages: set[str] = set()

    def get(self, url, params=None, **kw):
        self.urls.append(url)
        params = params or {}
        if url.endswith("/descendants"):
            return FakeResp(json_data={"results": self.descendants, "_links": {}})
        if "/api/v2/folders/" in url:
            return FakeResp(json_data={"id": "900", "title": "Infra", "type": "folder"})
        if "/api/v2/pages/" in url:
            pid = url.rsplit("/", 1)[-1]
            if params.get("body-format") == "markdown":
                self.markdown_exports.append(pid)
                if pid in self.fail_pages:
                    return FakeResp(status=400)
                return FakeResp(
                    json_data={
                        "title": f"Page {pid}",
                        "body": {"markdown": {"value": "content"}},
                    }
                )
            return FakeResp(json_data={"id": "100", "title": "Acme Docs"})
        if "/wiki/exportword" in url:
            pid = params["pageId"]
            self.word_exports.append(pid)
            if pid in self.fail_pages:
                return FakeResp(status=500, url=url)
            return FakeResp(
                headers={
                    "Content-Type": "application/msword",
                    "Content-Disposition": f'attachment; filename="page-{pid}.doc"',
                },
                body=WORD_BODY,
                url=url,
            )
        raise AssertionError(f"unexpected URL {url}")


def patch_confluence(monkeypatch, session=None) -> FakeConfluence:
    """Point the CLI at a fake Confluence instead of the network."""
    session = session or FakeConfluence()
    monkeypatch.setattr(options, "load_auth", lambda: Auth("a@b.com", "tok"))
    monkeypatch.setattr(options, "enable_system_trust_store", lambda: True)

    def build_session(auth, site_url, verify=None):
        session.verify = verify
        return session

    monkeypatch.setattr(options, "build_session", build_session)
    # Ignore any personal ignore file in the working directory.
    monkeypatch.setattr(options, "DEFAULT_IGNORE_FILE", "__no_such_ignore_file__")
    return session
