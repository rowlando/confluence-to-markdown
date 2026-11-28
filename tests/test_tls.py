import argparse

import pytest

import confluence_to_markdown.cli.options as options
from confluence_to_markdown.errors import UsageError


def args(**kw):
    ns = argparse.Namespace(
        ca_bundle=None, insecure=False, system_certs=False, no_system_certs=False
    )
    for key, value in kw.items():
        setattr(ns, key, value)
    return ns


@pytest.fixture
def bundle(tmp_path):
    path = tmp_path / "ca.pem"
    path.write_text("cert", encoding="utf-8")
    return str(path)


class TestResolveVerify:
    def test_default_is_none(self):
        assert options._resolve_verify(args()) is None

    def test_insecure_returns_false(self):
        assert options._resolve_verify(args(insecure=True)) is False

    def test_ca_bundle_returns_path(self, bundle):
        assert options._resolve_verify(args(ca_bundle=bundle)) == bundle

    def test_ca_bundle_missing_raises(self, tmp_path):
        with pytest.raises(UsageError):
            options._resolve_verify(args(ca_bundle=str(tmp_path / "nope.pem")))

    def test_both_options_conflict(self, bundle):
        with pytest.raises(UsageError):
            options._resolve_verify(args(ca_bundle=bundle, insecure=True))


class TestConfigureTls:
    def test_default_enables_system_trust(self, monkeypatch):
        called = []
        monkeypatch.setattr(
            options, "enable_system_trust_store", lambda: called.append(1) or True
        )
        assert options.configure_tls(args()) is None
        assert called == [1]

    def test_no_system_certs_skips_trust_store(self, monkeypatch):
        called = []
        monkeypatch.setattr(
            options, "enable_system_trust_store", lambda: called.append(1) or True
        )
        assert options.configure_tls(args(no_system_certs=True)) is None
        assert called == []

    def test_system_certs_requires_truststore(self, monkeypatch):
        monkeypatch.setattr(options, "enable_system_trust_store", lambda: False)
        with pytest.raises(UsageError):
            options.configure_tls(args(system_certs=True))

    def test_insecure_returns_false_and_warns(self, capsys):
        assert options.configure_tls(args(insecure=True)) is False
        assert "disabled" in capsys.readouterr().err

    def test_ca_bundle_returns_path(self, bundle):
        assert options.configure_tls(args(ca_bundle=bundle)) == bundle

    def test_system_certs_conflicts_with_insecure(self):
        with pytest.raises(UsageError):
            options.configure_tls(args(system_certs=True, insecure=True))

    def test_system_and_no_system_conflict(self):
        with pytest.raises(UsageError):
            options._resolve_system_certs(args(system_certs=True, no_system_certs=True))
