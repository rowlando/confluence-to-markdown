"""End-to-end tests of the ``confluence-to-markdown`` CLI against a fake site."""

import io
import json
import re
import tempfile
from pathlib import Path

import pytest

from confluence_to_markdown.cli import main
from confluence_to_markdown.engines import register_engine
from confluence_to_markdown.models import STATUS_DOWNLOADED, DownloadResult

from .fakes import FOLDER_URL, URL, patch_confluence

ROOT = Path("Acme Docs")
EXPECTED_MD = {
    ROOT / "Team wiki.md",
    ROOT / "Team wiki" / "Authentication.md",
    ROOT / "Draft notes.md",
    ROOT / "Archive" / "Old page.md",
}


def files(root: Path, pattern="*") -> set[Path]:
    return {p.relative_to(root) for p in root.rglob(pattern) if p.is_file()}


def summary_row(capsys, label: str) -> str:
    out = capsys.readouterr().out
    return re.search(rf"^{label}:\s+(\S+)$", out, re.MULTILINE).group(1)


def events(out: str) -> list[dict]:
    return [json.loads(line) for line in out.splitlines() if line]


class TestDispatch:
    def test_bare_url_means_export(self, monkeypatch, tmp_path, capsys):
        patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path)]) == 0
        assert "Export complete" in capsys.readouterr().out
        assert files(tmp_path) == EXPECTED_MD

    def test_explicit_export_is_equivalent(self, monkeypatch, tmp_path):
        patch_confluence(monkeypatch)
        assert main(["export", URL, "-o", str(tmp_path)]) == 0
        assert files(tmp_path) == EXPECTED_MD

    def test_no_arguments_shows_help(self, capsys):
        assert main([]) == 2
        assert "confluence-to-markdown URL" in capsys.readouterr().err

    def test_version(self, capsys):
        with pytest.raises(SystemExit) as exc:
            main(["--version"])
        assert exc.value.code == 0
        assert "confluence-to-markdown" in capsys.readouterr().out

    def test_missing_credentials_is_auth_error(self, monkeypatch, tmp_path, capsys):
        monkeypatch.delenv("CONFLUENCE_EMAIL", raising=False)
        monkeypatch.delenv("CONFLUENCE_API_TOKEN", raising=False)
        assert main([URL, "-o", str(tmp_path)]) == 3
        assert "CONFLUENCE_" in capsys.readouterr().err


class TestExportNative:
    def test_writes_only_markdown_and_never_word(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path)]) == 0
        assert files(tmp_path) == EXPECTED_MD
        assert session.word_exports == []
        assert sorted(session.markdown_exports) == ["111", "222", "333", "444"]
        md = (tmp_path / ROOT / "Draft notes.md").read_text()
        assert md == "# Page 333\n\ncontent"

    def test_exclude_prunes_subtree(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path), "--exclude", "wiki"]) == 0
        assert sorted(session.markdown_exports) == ["333", "444"]
        assert not (tmp_path / ROOT / "Team wiki").exists()

    def test_excluded_folder_is_pruned(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path), "--exclude", "archive"]) == 0
        assert "444" not in session.markdown_exports

    def test_rerun_skips_existing_and_overwrite_replaces(
        self, monkeypatch, tmp_path, capsys
    ):
        patch_confluence(monkeypatch)
        main([URL, "-o", str(tmp_path)])
        capsys.readouterr()
        session = patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path)]) == 0
        assert summary_row(capsys, "Skipped existing") == "4"
        assert session.markdown_exports == []
        assert main([URL, "-o", str(tmp_path), "--overwrite"]) == 0
        assert len(session.markdown_exports) == 4

    def test_include_root(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main([URL, "-o", str(tmp_path), "--include-root"]) == 0
        assert "100" in session.markdown_exports
        assert (tmp_path / "Acme Docs.md").is_file()

    def test_folder_root_is_never_exported(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main([FOLDER_URL, "-o", str(tmp_path), "--include-root"]) == 0
        assert "900" not in session.markdown_exports
        assert (tmp_path / "Infra" / "Archive" / "Old page.md").is_file()

    def test_failed_page_continues_and_exits_1(self, monkeypatch, tmp_path, capsys):
        session = patch_confluence(monkeypatch)
        session.fail_pages = {"111"}
        assert main([URL, "-o", str(tmp_path), "--format", "json"]) == 1
        evs = events(capsys.readouterr().out)
        failed = [e for e in evs if e.get("status") == "FAILED"]
        assert [e["pageId"] for e in failed] == ["111"]
        assert evs[-1]["failed"] == 1
        assert (tmp_path / ROOT / "Draft notes.md").is_file()

    def test_json_reports_every_page(self, monkeypatch, tmp_path, capsys):
        patch_confluence(monkeypatch)
        args = [URL, "-o", str(tmp_path), "--format", "json", "--include", "auth"]
        assert main(args) == 0
        evs = events(capsys.readouterr().out)
        assert evs[0]["type"] == "run_started"
        assert evs[0]["engine"] == "markdown" and evs[0]["withImages"] is False
        statuses = {e["pageId"]: e["status"] for e in evs if e["type"] == "result"}
        assert statuses == {
            "111": "UNSELECTED",
            "222": "DOWNLOADED",
            "333": "UNSELECTED",
            "444": "UNSELECTED",
        }
        assert evs[-1]["downloaded"] == 1 and evs[-1]["unselected"] == 3

    def test_manifest_alongside_text(self, monkeypatch, tmp_path, capsys):
        patch_confluence(monkeypatch)
        manifest = tmp_path / "run.jsonl"
        args = [URL, "-o", str(tmp_path / "out"), "--manifest", str(manifest)]
        assert main(args) == 0
        assert "DOWNLOADED" in capsys.readouterr().out
        types = [e["type"] for e in events(manifest.read_text())]
        assert types == ["run_started", *["result"] * 4, "summary"]

    def test_image_options_require_with_images(self, tmp_path, capsys):
        assert main([URL, "--keep-docs", str(tmp_path)]) == 2
        assert "--with-images" in capsys.readouterr().err


class TestExportWithImages:
    def test_same_markdown_paths_and_images_kept(self, monkeypatch, tmp_path, capsys):
        session = patch_confluence(monkeypatch)
        out = tmp_path / "out"
        assert main([URL, "-o", str(out), "--with-images"]) == 0
        assert {p for p in files(out, "*.md")} == EXPECTED_MD
        assert not files(out, "*.doc")
        assert sorted(session.word_exports) == ["111", "222", "333", "444"]
        assert session.markdown_exports == []
        assets = out / ROOT / "Draft notes.assets"
        assert len(list(assets.iterdir())) == 1
        assert summary_row(capsys, "Images") == "4"

    def test_temporary_docs_are_removed(self, monkeypatch, tmp_path):
        patch_confluence(monkeypatch)
        created = []
        real = tempfile.TemporaryDirectory

        def spy(*args, **kwargs):
            tmp = real(*args, **kwargs)
            created.append(Path(tmp.name))
            return tmp

        monkeypatch.setattr(tempfile, "TemporaryDirectory", spy)
        assert main([URL, "-o", str(tmp_path), "--with-images"]) == 0
        assert len(created) == 1 and not created[0].exists()

    def test_keep_docs_retains_and_reuses_word_files(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        docs, out = tmp_path / "docs", tmp_path / "out"
        args = [URL, "-o", str(out), "--with-images", "--keep-docs", str(docs)]
        assert main(args) == 0
        assert files(docs) == {p.with_suffix(".doc") for p in EXPECTED_MD}
        # A re-run with --overwrite re-converts, re-using the kept Word files.
        session.word_exports.clear()
        assert main([*args, "--overwrite"]) == 0
        assert len(session.word_exports) == 4

    def test_existing_markdown_skipped_without_download(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        main([URL, "-o", str(tmp_path)])
        assert main([URL, "-o", str(tmp_path), "--with-images"]) == 0
        assert session.word_exports == []


class TestList:
    def test_text_shows_tree_and_downloads_nothing(self, monkeypatch, tmp_path, capsys):
        session = patch_confluence(monkeypatch)
        assert main(["list", URL]) == 0
        out = capsys.readouterr().out.replace("\\", "/")
        assert "Archive/" in out
        assert "Authentication  ->  Acme Docs/Team wiki/Authentication.md" in out
        assert session.markdown_exports == session.word_exports == []

    def test_json_pages_and_folders(self, monkeypatch, capsys):
        patch_confluence(monkeypatch)
        assert main(["list", URL, "--format", "json"]) == 0
        evs = events(capsys.readouterr().out)
        pages = {e["pageId"]: e["path"] for e in evs if e["type"] == "page"}
        assert {Path(p) for p in pages.values()} == EXPECTED_MD
        folder = next(e for e in evs if e["type"] == "folder")
        assert folder["path"] == "Acme Docs/Archive"
        assert evs[0]["descendantFolders"] == 1 and evs[0]["descendantPages"] == 4
        assert evs[-1]["matched"] == 4

    def test_excluded_folder_hidden(self, monkeypatch, capsys):
        patch_confluence(monkeypatch)
        assert main(["list", URL, "--exclude", "archive"]) == 0
        out = capsys.readouterr().out
        assert "Archive" not in out and "Old page" not in out

    def test_folder_root(self, monkeypatch, capsys):
        session = patch_confluence(monkeypatch)
        assert main(["list", FOLDER_URL]) == 0
        assert "Old page" in capsys.readouterr().out
        assert any(u.endswith("/folders/900/descendants") for u in session.urls)


class TestFetch:
    def test_fetch_as_word_keeps_raw_docs(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        assert main(["fetch", URL, "--as", "word", "-o", str(tmp_path)]) == 0
        assert files(tmp_path) == {p.with_suffix(".doc") for p in EXPECTED_MD}
        assert session.markdown_exports == []

    def test_list_json_piped_to_fetch(self, monkeypatch, tmp_path, capsys):
        session = patch_confluence(monkeypatch)
        main(["list", URL, "--format", "json", "--include", "auth"])
        listing = capsys.readouterr().out
        monkeypatch.setattr("sys.stdin", io.StringIO(listing))
        assert main(["fetch", "-", "-o", str(tmp_path)]) == 0
        assert files(tmp_path) == {ROOT / "Team wiki" / "Authentication.md"}
        assert session.markdown_exports == ["222"]

    @pytest.mark.parametrize("path", ["/etc/x.md", "../escape.md", "a/../../b.md"])
    def test_stdin_rejects_unsafe_paths(self, monkeypatch, tmp_path, capsys, path):
        session = patch_confluence(monkeypatch)
        line = json.dumps(
            {"type": "page", "site": URL[:24], "pageId": "1", "path": path}
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(line + "\n"))
        assert main(["fetch", "-", "-o", str(tmp_path), "--format", "json"]) == 1
        assert "unsafe path" in capsys.readouterr().out
        assert session.markdown_exports == []
        assert not files(tmp_path)

    def test_stdin_rejects_selection_options(self, capsys):
        assert main(["fetch", "-", "--include", "x"]) == 2
        assert "filter the piped list" in capsys.readouterr().err

    def test_unknown_engine(self, capsys):
        assert main(["fetch", URL, "--as", "pdf"]) == 2
        assert "unknown engine" in capsys.readouterr().err

    def test_registered_engine_is_usable(self, monkeypatch, tmp_path):
        patch_confluence(monkeypatch)

        class TextEngine:
            def __init__(self, site_url, session):
                pass

            def download(self, placed, root, *, overwrite):
                target = placed.target(root, ".txt")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(placed.page.title)
                return DownloadResult(placed.page, STATUS_DOWNLOADED, target, None)

        register_engine("text", TextEngine)
        assert main(["fetch", URL, "--as", "text", "-o", str(tmp_path)]) == 0
        assert files(tmp_path) == {p.with_suffix(".txt") for p in EXPECTED_MD}


class TestTlsWiring:
    def test_ca_bundle_reaches_session(self, monkeypatch, tmp_path):
        session = patch_confluence(monkeypatch)
        bundle = tmp_path / "ca.pem"
        bundle.write_text("cert")
        assert main(["list", URL, "--ca-bundle", str(bundle)]) == 0
        assert session.verify == str(bundle)
