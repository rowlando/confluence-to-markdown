"""The API token must only ever reach the site it was loaded for."""

import pytest
import requests
from requests.adapters import BaseAdapter

import confluence_to_markdown.cli.options as options
from confluence_to_markdown.cli import main
from confluence_to_markdown.confluence.auth import (
    build_session,
    scrubbed_environ,
)
from confluence_to_markdown.confluence.client import ConfluenceClient
from confluence_to_markdown.confluence.urls import origin_of, parse_root_url
from confluence_to_markdown.errors import RootDiscoveryError, UsageError
from confluence_to_markdown.models import Auth

SITE = "https://x.atlassian.net"
SECRET = "tok-SENTINEL"
AUTH = Auth("a@b.com", SECRET)


class RecordingAdapter(BaseAdapter):
    """Serves canned responses and records every request that reaches 'the wire'."""

    def __init__(self, routes):
        super().__init__()
        self.routes = routes  # url prefix -> (status, headers)
        self.sent = []

    def send(self, request, **kwargs):
        self.sent.append(request)
        status, headers = 200, {}
        for prefix, (s, h) in self.routes.items():
            if request.url.startswith(prefix):
                status, headers = s, h
        resp = requests.Response()
        resp.status_code = status
        resp.headers.update(headers)
        resp.url = request.url
        resp.request = request
        resp._content = b"{}"
        return resp

    def close(self):
        pass


def session_with(routes):
    session = build_session(AUTH, SITE)
    adapter = RecordingAdapter(routes)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session, adapter


class TestOriginBoundSession:
    def test_auth_sent_to_site(self):
        session, adapter = session_with({})
        session.get(SITE + "/wiki/x")
        assert adapter.sent[0].headers["Authorization"].startswith("Basic ")

    def test_auth_not_sent_to_other_host(self):
        session, adapter = session_with({})
        session.get("https://evil.example/wiki/x")
        assert "Authorization" not in adapter.sent[0].headers

    def test_auth_not_sent_to_other_port_or_scheme(self):
        session, adapter = session_with({})
        session.get("https://x.atlassian.net:8443/x")
        session.get("http://x.atlassian.net/x")
        assert all("Authorization" not in r.headers for r in adapter.sent)

    @pytest.mark.parametrize(
        "target", ["https://evil.example/f", "http://x.atlassian.net/f"]
    )
    def test_redirect_strips_auth(self, target):
        session, adapter = session_with({SITE + "/start": (302, {"Location": target})})
        session.get(SITE + "/start")
        assert "Authorization" in adapter.sent[0].headers
        assert "Authorization" not in adapter.sent[1].headers

    def test_same_origin_redirect_keeps_auth(self):
        session, adapter = session_with(
            {SITE + "/start": (302, {"Location": SITE + "/final"})}
        )
        session.get(SITE + "/start")
        assert "Authorization" in adapter.sent[1].headers

    def test_netrc_not_used_on_redirect(self, tmp_path, monkeypatch):
        netrc = tmp_path / ".netrc"
        netrc.write_text("machine evil.example login n password NETRC-SECRET\n")
        netrc.chmod(0o600)
        monkeypatch.setenv("NETRC", str(netrc))
        session, adapter = session_with(
            {SITE + "/start": (302, {"Location": "https://evil.example/f"})}
        )
        session.get(SITE + "/start")
        assert "Authorization" not in adapter.sent[1].headers


class FakeSession:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        resp = requests.Response()
        resp.status_code = 200
        resp.url = url
        resp._content = b'{"results": [], "_links": {}}'
        return resp


class TestClientLinks:
    @pytest.mark.parametrize(
        "link",
        [
            "https://evil.example/wiki/api/v2/pages/1/descendants",
            "http://x.atlassian.net/wiki/api/v2/pages/1/descendants",
            "https://x.atlassian.net.evil.example/x",
        ],
    )
    def test_off_site_link_is_refused_without_a_request(self, link):
        session = FakeSession({})
        client = ConfluenceClient(SITE, AUTH, session=session)
        with pytest.raises(RootDiscoveryError):
            client._get_json(link)
        assert session.calls == []

    def test_protocol_relative_path_stays_on_site(self):
        session = FakeSession({})
        client = ConfluenceClient(SITE, AUTH, session=session)
        client._get_json("//evil.example/x")
        assert session.calls[0][0].startswith(SITE + "/")

    def test_redirects_are_not_followed(self):
        session = FakeSession({})
        client = ConfluenceClient(SITE, AUTH, session=session)
        client._get_json("/wiki/api/v2/pages/1")
        assert session.calls[0][1]["allow_redirects"] is False


class TestUrlValidation:
    @pytest.mark.parametrize(
        "url",
        [
            "https://user:pw@x.atlassian.net/wiki/spaces/K/pages/1/T",
            "https://user@x.atlassian.net/wiki/spaces/K/pages/1/T",
            "https://x.atlassian.net.evil.example/wiki/spaces/K/pages/1/T",
            "https://x.atlassian.net:8443/wiki/spaces/K/pages/1/T",
            "https://.atlassian.net/wiki/spaces/K/pages/1/T",
            "https://evil.example@x.atlassian.net.evil.example/wiki/pages/1",
        ],
    )
    def test_rejected(self, url):
        with pytest.raises(UsageError):
            parse_root_url(url)

    def test_host_is_normalised(self):
        site, _, _ = parse_root_url("https://X.Atlassian.NET:443/wiki/pages/1")
        assert site == "https://x.atlassian.net"

    def test_origin_fills_default_ports(self):
        assert origin_of("https://a.b/x") == origin_of("https://A.B:443/y")
        assert origin_of("http://a.b") != origin_of("https://a.b")


class TestSecretHygiene:
    def test_repr_hides_token(self):
        assert SECRET not in repr(AUTH)
        assert "a@b.com" in repr(AUTH)

    def test_session_auth_repr_hides_token(self):
        session = build_session(AUTH, SITE)
        assert SECRET not in repr(session.auth)

    def test_child_environment_has_no_credentials(self, monkeypatch):
        monkeypatch.setenv("CONFLUENCE_API_TOKEN", SECRET)
        monkeypatch.setenv("CONFLUENCE_EMAIL", "a@b.com")
        monkeypatch.setenv("KEEP_ME", "1")
        env = scrubbed_environ()
        assert "CONFLUENCE_API_TOKEN" not in env
        assert "CONFLUENCE_EMAIL" not in env
        assert env["KEEP_ME"] == "1"

    def test_unexpected_error_hides_details_and_traceback(self, monkeypatch, capsys):
        def boom():
            raise RuntimeError(f"leaky {SECRET}")

        monkeypatch.delenv("CONFLUENCE_TO_MARKDOWN_DEBUG", raising=False)
        monkeypatch.setattr(options, "load_auth", boom)
        code = main(["list", "https://x.atlassian.net/wiki/spaces/K/pages/1/T"])
        err = capsys.readouterr().err
        assert code == 1
        assert SECRET not in err
        assert "Traceback" not in err
        assert "RuntimeError" in err

    def test_debug_env_reraises(self, monkeypatch):
        monkeypatch.setenv("CONFLUENCE_TO_MARKDOWN_DEBUG", "1")
        monkeypatch.setattr(
            options, "load_auth", lambda: (_ for _ in ()).throw(RuntimeError("x"))
        )
        with pytest.raises(RuntimeError):
            main(["list", "https://x.atlassian.net/wiki/spaces/K/pages/1/T"])

    def test_insecure_warning_mentions_token(self, capsys):
        import argparse

        args = argparse.Namespace(
            ca_bundle=None, insecure=True, system_certs=False, no_system_certs=False
        )
        options.configure_tls(args)
        assert "token" in capsys.readouterr().err
