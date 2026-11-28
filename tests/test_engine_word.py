import pytest

from confluence_to_markdown.engines.word import WordEngine
from confluence_to_markdown.errors import AuthError
from confluence_to_markdown.models import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    Page,
)
from confluence_to_markdown.selection.hierarchy import build_hierarchy

SITE = "https://x.atlassian.net"
# A minimal OLE/DOC-ish body large enough to pass the size check.
WORD_BODY = b"\xd0\xcf\x11\xe0" + b"\x00" * 200


class FakeStreamResponse:
    def __init__(
        self,
        status=200,
        headers=None,
        body=b"",
        history=None,
        url=SITE + "/wiki/exportword",
    ):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self.history = history or []
        self.url = url

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeSession:
    def __init__(self, response):
        self._response = response
        self.calls = []

    def get(
        self, url, params=None, timeout=None, allow_redirects=True, stream=False, **kw
    ):
        self.calls.append((url, params))
        return self._response


def placed_for(pid, title):
    root = Page("100", "Root", None, 0, None)
    child = Page(pid, title, "100", 1, 0)
    return build_hierarchy(root, [child])[pid]


class TestDownloader:
    def test_successful_download_is_named_from_hierarchy(self, tmp_path):
        resp = FakeStreamResponse(
            headers={
                "Content-Type": "application/msword",
                "Content-Disposition": 'attachment; filename="Authentication guidance.doc"',
            },
            body=WORD_BODY,
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        result = d.download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_DOWNLOADED
        assert result.path == tmp_path / "Root" / "Authentication.doc"
        assert result.path.exists()
        assert result.path.read_bytes() == WORD_BODY

    def test_rejects_html_login(self, tmp_path):
        resp = FakeStreamResponse(
            headers={"Content-Type": "text/html"},
            body=b"<!DOCTYPE html><html><body>login</body></html>" + b" " * 200,
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        result = d.download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_FAILED
        # No .part or final file left behind.
        assert list(tmp_path.rglob("*.doc*")) == []

    def test_skips_existing(self, tmp_path):
        resp = FakeStreamResponse(
            headers={
                "Content-Type": "application/msword",
                "Content-Disposition": 'attachment; filename="Authentication.doc"',
            },
            body=WORD_BODY,
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        (tmp_path / placed.parent_dir).mkdir(parents=True, exist_ok=True)
        (tmp_path / placed.parent_dir / "Authentication.doc").write_bytes(b"existing")
        result = d.download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_SKIPPED
        assert (
            tmp_path / placed.parent_dir / "Authentication.doc"
        ).read_bytes() == b"existing"

    def test_overwrite_replaces(self, tmp_path):
        resp = FakeStreamResponse(
            headers={
                "Content-Type": "application/msword",
                "Content-Disposition": 'attachment; filename="Authentication.doc"',
            },
            body=WORD_BODY,
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        (tmp_path / placed.parent_dir).mkdir(parents=True, exist_ok=True)
        (tmp_path / placed.parent_dir / "Authentication.doc").write_bytes(b"old")
        result = d.download(placed, tmp_path, overwrite=True)
        assert result.status == STATUS_DOWNLOADED
        assert result.path.read_bytes() == WORD_BODY

    def test_fallback_filename_from_title(self, tmp_path):
        resp = FakeStreamResponse(
            headers={"Content-Type": "application/msword"},
            body=WORD_BODY,
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        result = d.download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_DOWNLOADED
        assert result.path.name == "Authentication.doc"

    def test_401_raises_auth_error(self, tmp_path):
        resp = FakeStreamResponse(status=401)
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        with pytest.raises(AuthError):
            d.download(placed, tmp_path, overwrite=False)

    def test_redirect_to_other_host_rejected(self, tmp_path):
        hop = FakeStreamResponse(url="https://evil.example.com/login")
        resp = FakeStreamResponse(
            headers={"Content-Type": "application/msword"},
            body=WORD_BODY,
            history=[hop],
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        with pytest.raises(AuthError):
            d.download(placed, tmp_path, overwrite=False)

    def test_too_small_response_fails(self, tmp_path):
        resp = FakeStreamResponse(
            headers={
                "Content-Type": "application/msword",
                "Content-Disposition": 'attachment; filename="tiny.doc"',
            },
            body=b"\xd0\xcf\x11\xe0",  # under MIN_WORD_BYTES
        )
        d = WordEngine(SITE, FakeSession(resp))
        placed = placed_for("222", "Authentication")
        result = d.download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_FAILED
        assert list(tmp_path.rglob("*.doc*")) == []

    def test_docx_content_type_sets_extension(self, tmp_path):
        resp = FakeStreamResponse(
            headers={
                "Content-Type": "application/vnd.openxmlformats-officedocument"
                ".wordprocessingml.document"
            },
            body=WORD_BODY,
        )
        d = WordEngine(SITE, FakeSession(resp))
        result = d.download(
            placed_for("222", "Authentication"), tmp_path, overwrite=False
        )
        assert result.path.name == "Authentication.docx"

    def test_existing_docx_skips_without_request(self, tmp_path):
        session = FakeSession(FakeStreamResponse(body=WORD_BODY))
        placed = placed_for("222", "Authentication")
        existing = placed.target(tmp_path, ".docx")
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"existing")
        result = WordEngine(SITE, session).download(placed, tmp_path, overwrite=False)
        assert result.status == STATUS_SKIPPED
        assert result.path == existing
        assert session.calls == []
