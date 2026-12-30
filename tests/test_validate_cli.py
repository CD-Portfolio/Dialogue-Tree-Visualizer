import subprocess
import sys
from pathlib import Path

import pytest

from core import validate

ROOT = Path(__file__).resolve().parent.parent


def doc(*nodes, start="a"):
    return {"schema_version": 1, "title": "t", "start_node_id": start, "nodes": list(nodes)}


def node(nid, **extra):
    return {"node_id": nid, "speaker": "S", "text": "T", "choices": [], **extra}


def test_valid_file_exit_0(write, capsys):
    assert validate.main([str(write(doc(node("a", is_ending=True))))]) == 0
    assert "valid - 1 nodes, 0 errors" in capsys.readouterr().out


def test_info_only_is_still_valid(write, capsys):
    loop = node("a", choices=[{"text": "again", "next_node_id": "a"}])
    assert validate.main([str(write(doc(loop)))]) == 0
    assert "self_loop" in capsys.readouterr().out


@pytest.mark.parametrize("bad, code", [
    (node("a"), "dead_end"),
    (node("a", choices=[{"text": "x", "next_node_id": "zz"}]), "broken_link"),
])
def test_issues_exit_1(write, capsys, bad, code):
    assert validate.main([str(write(doc(bad)))]) == 1
    out = capsys.readouterr().out
    assert f"{code} [a]" in out and "INVALID" in out


@pytest.mark.parametrize("content", [
    "{oops", "[]", '{"nodes": 5}',
    '{"start_node_id": "a", "nodes": [{"node_id": "a"}, {"node_id": "a"}]}',
])
def test_format_errors_exit_2(write, capsys, content):
    assert validate.main([str(write(content))]) == 2
    assert "Error:" in capsys.readouterr().err


def test_missing_file_and_directory_exit_2(tmp_path):
    assert validate.main([str(tmp_path / "none.json")]) == 2
    assert validate.main([str(tmp_path)]) == 2


def test_unexpected_crash_is_not_reported_as_issues(write, monkeypatch):
    def boom(tree):
        raise RuntimeError("bug")

    monkeypatch.setattr(validate, "validate_tree", boom)
    assert validate.main([str(write(doc(node("a"))))]) == 2


@pytest.mark.parametrize("args, code", [
    (["data/example_dialogue.json"], 0),
    ([], 2),
    (["--nope"], 2),
    (["missing.json"], 2),
])
def test_real_command_exit_codes(args, code):
    result = subprocess.run([sys.executable, "-m", "core.validate", *args],
                            cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == code, result.stderr
    assert "Warning" not in result.stderr and "Traceback" not in result.stderr
