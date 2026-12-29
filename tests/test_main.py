import main


def test_prints_legacy_file_with_node_ids(write, legacy, capsys):
    assert main.main([str(write(legacy))]) == 0
    out = capsys.readouterr().out
    assert "(a)" in out
    assert "1. Go -> b" in out


def test_bad_file_gives_message_and_exit_2(write, capsys):
    assert main.main([str(write("{oops"))]) == 2
    assert "invalid JSON" in capsys.readouterr().err


def test_missing_file_exit_2(tmp_path, capsys):
    assert main.main([str(tmp_path / "nope.json")]) == 2
    assert "File not found" in capsys.readouterr().err
