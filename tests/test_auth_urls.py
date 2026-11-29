import io
import os
import sys

import pytest

from confluence_to_markdown.confluence import auth as auth_mod
from confluence_to_markdown.confluence.auth import load_auth
from confluence_to_markdown.confluence.urls import parse_page_url
from confluence_to_markdown.errors import AuthError, UsageError


class TestParsePageUrl:
    def test_spaces_pages_url(self):
        site, page_id = parse_page_url(
            "https://example.atlassian.net/wiki/spaces/TEAM/pages/4547346548/Acme+Docs"
        )
        assert site == "https://example.atlassian.net"
        assert page_id == "4547346548"

    def test_short_pages_url(self):
        site, page_id = parse_page_url("https://example.atlassian.net/wiki/pages/999")
        assert site == "https://example.atlassian.net"
        assert page_id == "999"

    def test_legacy_viewpage_url(self):
        site, page_id = parse_page_url(
            "https://example.atlassian.net/wiki/pages/viewpage.action?pageId=42"
        )
        assert page_id == "42"

    def test_rejects_http(self):
        with pytest.raises(UsageError):
            parse_page_url("http://example.atlassian.net/wiki/spaces/X/pages/1/T")

    def test_rejects_space_home(self):
        with pytest.raises(UsageError):
            parse_page_url("https://example.atlassian.net/wiki/spaces/LTA/overview")

    def test_rejects_unsupported_host(self):
        with pytest.raises(UsageError):
            parse_page_url("https://evil.example.com/wiki/spaces/X/pages/1/T")

    def test_rejects_malformed(self):
        with pytest.raises(UsageError):
            parse_page_url("not a url")

    def test_rejects_empty(self):
        with pytest.raises(UsageError):
            parse_page_url("")


class TestLoadAuth:
    def test_loads_from_env(self):
        auth = load_auth(
            {"CONFLUENCE_EMAIL": "a@b.com", "CONFLUENCE_API_TOKEN": "secret"}
        )
        assert auth.email == "a@b.com"
        assert auth.api_token == "secret"
        assert auth.as_basic_auth() == ("a@b.com", "secret")

    def test_missing_email(self):
        with pytest.raises(AuthError) as exc:
            load_auth({})
        assert "CONFLUENCE_EMAIL" in str(exc.value)

    def test_missing_token(self, monkeypatch):
        monkeypatch.setattr("sys.stdin", io.StringIO(""))
        with pytest.raises(AuthError):
            load_auth({"CONFLUENCE_EMAIL": "a@b.com"})

    def test_token_not_in_repr(self):
        auth = load_auth(
            {"CONFLUENCE_EMAIL": "a@b.com", "CONFLUENCE_API_TOKEN": "supersecret"}
        )
        assert "supersecret" not in repr(auth)


class TestTokenSources:
    EMAIL = {"CONFLUENCE_EMAIL": "a@b.com"}

    @pytest.fixture(autouse=True)
    def _no_tty(self, monkeypatch):
        monkeypatch.setattr("sys.stdin", io.StringIO(""))

    def test_env_beats_file_and_command(self, tmp_path, capsys):
        f = tmp_path / "t"
        f.write_text("file-token")
        f.chmod(0o600)
        env = {
            **self.EMAIL,
            "CONFLUENCE_API_TOKEN": "env-token",
            "CONFLUENCE_API_TOKEN_FILE": str(f),
            "CONFLUENCE_CREDENTIAL_COMMAND": "false",
        }
        assert load_auth(env).api_token == "env-token"
        err = capsys.readouterr().err
        assert "CONFLUENCE_API_TOKEN" in err and "env-token" not in err

    def test_file_with_crlf(self, tmp_path):
        f = tmp_path / "t"
        f.write_bytes(b"file-token\r\n")
        f.chmod(0o600)
        env = {**self.EMAIL, "CONFLUENCE_API_TOKEN_FILE": str(f)}
        assert load_auth(env).api_token == "file-token"

    @pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
    def test_file_group_readable_rejected(self, tmp_path):
        f = tmp_path / "t"
        f.write_text("x")
        f.chmod(0o640)
        with pytest.raises(AuthError, match="chmod 600"):
            load_auth({**self.EMAIL, "CONFLUENCE_API_TOKEN_FILE": str(f)})

    @pytest.mark.skipif(os.name != "posix", reason="POSIX symlinks")
    def test_file_symlink_rejected(self, tmp_path):
        real = tmp_path / "real"
        real.write_text("x")
        real.chmod(0o600)
        link = tmp_path / "link"
        link.symlink_to(real)
        with pytest.raises(AuthError):
            load_auth({**self.EMAIL, "CONFLUENCE_API_TOKEN_FILE": str(link)})

    def test_broken_file_does_not_fall_back(self, tmp_path):
        env = {
            **self.EMAIL,
            "CONFLUENCE_API_TOKEN_FILE": str(tmp_path / "missing"),
            "CONFLUENCE_CREDENTIAL_COMMAND": f"{sys.executable} -c \"print('x')\"",
        }
        with pytest.raises(AuthError, match="Cannot read"):
            load_auth(env)

    def test_command_output_used(self):
        cmd = f"{sys.executable} -c \"print('cmd-token')\""
        env = {**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd}
        assert load_auth(env).api_token == "cmd-token"

    def test_command_failure_empty_and_missing(self):
        for cmd, msg in [
            (f'{sys.executable} -c "import sys; sys.exit(3)"', "exit code 3"),
            (f'{sys.executable} -c "pass"', "no token"),
            ("definitely-not-a-real-command-xyz", "not found"),
        ]:
            with pytest.raises(AuthError, match=msg):
                load_auth({**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd})

    def test_command_is_not_run_through_a_shell(self, tmp_path):
        marker = tmp_path / "pwned"
        cmd = f"{sys.executable} -c pass; touch {marker}"
        try:
            load_auth({**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd})
        except AuthError:
            pass
        assert not marker.exists()

    def test_split_command_handles_windows_paths(self, monkeypatch):
        monkeypatch.setattr("os.name", "nt")
        parts = auth_mod._split_command(r'"C:\Program Files\op\op.exe" read x')
        assert parts == [r"C:\Program Files\op\op.exe", "read", "x"]

    def test_piped_stdin_never_prompts(self):
        with pytest.raises(AuthError, match="Missing API token"):
            load_auth(self.EMAIL)

    def test_tty_prompt(self, monkeypatch, capsys):
        class Tty(io.StringIO):
            def isatty(self):
                return True

        monkeypatch.setattr("sys.stdin", Tty(""))
        monkeypatch.setattr("sys.stderr", Tty())
        monkeypatch.setattr("getpass.getpass", lambda *a, **k: " typed \n")
        assert load_auth(self.EMAIL).api_token == "typed"

    def test_email_required_independently(self):
        with pytest.raises(AuthError, match="CONFLUENCE_EMAIL"):
            load_auth({"CONFLUENCE_API_TOKEN": "t"})

    def test_empty_and_missing_file(self, tmp_path):
        empty = tmp_path / "empty"
        empty.write_text("\n")
        empty.chmod(0o600)
        with pytest.raises(AuthError, match="is empty"):
            load_auth({**self.EMAIL, "CONFLUENCE_API_TOKEN_FILE": str(empty)})
        with pytest.raises(AuthError, match="Cannot read"):
            load_auth(
                {**self.EMAIL, "CONFLUENCE_API_TOKEN_FILE": str(tmp_path / "nope")}
            )

    def test_command_timeout(self, monkeypatch):
        monkeypatch.setattr(auth_mod, "_COMMAND_TIMEOUT_SECONDS", 1)
        cmd = f'{sys.executable} -c "import time; time.sleep(30)"'
        with pytest.raises(AuthError, match="did not finish"):
            load_auth({**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd})

    def test_command_output_cap(self, monkeypatch):
        monkeypatch.setattr(auth_mod, "_MAX_TOKEN_BYTES", 10)
        cmd = f"{sys.executable} -c \"print('x' * 50)\""
        with pytest.raises(AuthError, match="too much output"):
            load_auth({**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd})

    def test_file_beats_command_and_reports_source(self, tmp_path, capsys):
        f = tmp_path / "t"
        f.write_text("file-token")
        f.chmod(0o600)
        env = {
            **self.EMAIL,
            "CONFLUENCE_API_TOKEN_FILE": str(f),
            "CONFLUENCE_CREDENTIAL_COMMAND": f"{sys.executable} -c \"print('c')\"",
        }
        assert load_auth(env).api_token == "file-token"
        assert "CONFLUENCE_API_TOKEN_FILE" in capsys.readouterr().err

    def test_command_source_reported_without_value(self, capsys):
        cmd = f"{sys.executable} -c \"print('cmd-secret')\""
        load_auth({**self.EMAIL, "CONFLUENCE_CREDENTIAL_COMMAND": cmd})
        err = capsys.readouterr().err
        assert "CONFLUENCE_CREDENTIAL_COMMAND" in err
        assert "cmd-secret" not in err

    def test_cli_reports_credential_error_without_traceback(
        self, monkeypatch, capsys, tmp_path
    ):
        from confluence_to_markdown.cli import main

        for name in (
            "CONFLUENCE_API_TOKEN",
            "CONFLUENCE_API_TOKEN_FILE",
            "CONFLUENCE_CREDENTIAL_COMMAND",
        ):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("CONFLUENCE_EMAIL", "a@b.com")
        monkeypatch.setenv("CONFLUENCE_API_TOKEN_FILE", str(tmp_path / "nope"))
        code = main(["list", "https://x.atlassian.net/wiki/spaces/K/pages/1/T"])
        err = capsys.readouterr().err
        assert code != 0
        assert "Cannot read CONFLUENCE_API_TOKEN_FILE" in err
        assert "Traceback" not in err
