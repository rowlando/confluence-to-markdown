import json
import re

import pytest

from confluence_to_markdown.cli import main
from tests.convert.fixtures import make_mhtml


def convert(*args):
    return main(["convert", *args])


def _make_tree(tmp_path):
    src_dir = tmp_path / "in"
    (src_dir / "sub").mkdir(parents=True)
    (src_dir / "One.doc").write_bytes(make_mhtml("<h1>One</h1>"))
    (src_dir / "sub" / "Two.doc").write_bytes(make_mhtml("<h1>Two</h1>"))
    return src_dir


class TestCli:
    def test_converts_tree_and_mirrors_structure(self, tmp_path, capsys):
        src_dir = _make_tree(tmp_path)
        out_dir = tmp_path / "out"

        code = convert(str(src_dir), "--output", str(out_dir))

        assert code == 0
        assert (out_dir / "One.md").is_file()
        assert (out_dir / "sub" / "Two.md").is_file()

    def test_skips_on_second_run(self, tmp_path, capsys):
        src_dir = _make_tree(tmp_path)
        out_dir = tmp_path / "out"

        assert convert(str(src_dir), "--output", str(out_dir)) == 0
        capsys.readouterr()
        assert convert(str(src_dir), "--output", str(out_dir)) == 0
        out = capsys.readouterr().out
        assert re.search(r"^Skipped existing:\s+2$", out, re.MULTILINE)

    def test_missing_input_dir_is_usage_error(self, tmp_path, capsys):
        code = convert(str(tmp_path / "nope"), "--output", str(tmp_path / "o"))
        assert code == 2
        assert "input directory not found" in capsys.readouterr().err

    def test_empty_dir_succeeds(self, tmp_path, capsys):
        src_dir = tmp_path / "empty"
        src_dir.mkdir()
        code = convert(str(src_dir), "--output", str(tmp_path / "o"))
        assert code == 0
        assert re.search(r"^Converted:\s+0$", capsys.readouterr().out, re.MULTILINE)

    def test_invalid_backend_rejected_by_argparse(self, tmp_path):
        src_dir = _make_tree(tmp_path)
        with pytest.raises(SystemExit) as exc:
            convert(str(src_dir), "--backend", "nope")
        assert exc.value.code == 2

    def test_format_json_emits_json_lines_and_nothing_else(self, tmp_path, capsys):
        src_dir = _make_tree(tmp_path)
        out_dir = tmp_path / "out"

        code = convert(str(src_dir), "--output", str(out_dir), "--format", "json")
        out = capsys.readouterr().out

        assert code == 0
        lines = [json.loads(line) for line in out.splitlines() if line]
        types = [line["type"] for line in lines]
        assert types == ["run_started", "result", "result", "summary"]
        assert lines[-1]["converted"] == 2
        result_lines = [line for line in lines if line["type"] == "result"]
        assert {line["status"] for line in result_lines} == {"CONVERTED"}

    def test_manifest_written_alongside_text_output(self, tmp_path, capsys):
        src_dir = _make_tree(tmp_path)
        out_dir = tmp_path / "out"
        manifest = tmp_path / "manifest.jsonl"

        code = convert(
            str(src_dir), "--output", str(out_dir), "--manifest", str(manifest)
        )
        out = capsys.readouterr().out

        assert code == 0
        # Human-readable text output is unaffected by --manifest.
        assert "CONVERTED" in out
        lines = [json.loads(line) for line in manifest.read_text().splitlines()]
        assert [line["type"] for line in lines] == [
            "run_started",
            "result",
            "result",
            "summary",
        ]
