"""Merged stage 3-4 features: rich CLI, strict drafts, new/open/validate UI."""

import json
import os
import tkinter as tk

import pytest

from core import validate
from core.dialogue_tree import (
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    load_dialogue_from_json,
)
from core.session import Autosave, PanelState, read_draft, snapshot


def doc(*nodes, start="a"):
    return {"schema_version": 1, "title": "t", "start_node_id": start,
            "nodes": list(nodes)}


def node(nid, **extra):
    return {"node_id": nid, "speaker": "S", "text": "T", "choices": [], **extra}


# -- CLI: several files and --json, Claude exit semantics --------------------

def test_cli_multiple_files_all_checked(write, capsys):
    good = write(doc(node("a", is_ending=True)), "good.json")
    bad = write(doc(node("a")), "bad.json")  # dead_end warning
    assert validate.main([str(good), str(bad)]) == 1
    out = capsys.readouterr().out
    assert "good.json" in out and "bad.json" in out and "2 file(s)" in out


def test_cli_load_failure_outranks_issues(write, tmp_path, capsys):
    bad = write(doc(node("a")), "bad.json")
    assert validate.main([str(bad), str(tmp_path / "none.json")]) == 2
    captured = capsys.readouterr()
    assert "INVALID" in captured.out and "Error:" in captured.err


def test_cli_json_report(write, capsys):
    good = write(doc(node("a", is_ending=True)), "good.json")
    bad = write(doc(node("a", choices=[{"text": "x", "next_node_id": "zz"}])),
                "bad.json")
    assert validate.main(["--json", str(good), str(bad)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert [f["valid"] for f in report["files"]] == [True, False]
    assert report["files"][1]["issues"][0]["code"] == "broken_link"
    assert report["summary"] == {"files": 2, "errors": 1, "warnings": 0,
                                  "info": 0, "load_errors": 0}


def test_cli_json_load_error_and_crash_exit_2(write, tmp_path, capsys, monkeypatch):
    good = write(doc(node("a", is_ending=True)), "good.json")
    assert validate.main(["--json", str(good), str(tmp_path / "none.json")]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["load_errors"][0]["path"].endswith("none.json")

    def boom(tree):
        raise RuntimeError("bug")
    monkeypatch.setattr(validate, "validate_tree", boom)
    assert validate.main(["--json", str(good)]) == 2
    assert "unexpectedly" in json.loads(capsys.readouterr().out)["load_errors"][0]["error"]


# -- strict draft reading -----------------------------------------------------

def _draft_payload(tmp_path):
    tree = DialogueTree(title="T")
    tree.add_node(DialogueNode("a", "S", "Hi", is_ending=True))
    tree.set_start("a")
    saver = Autosave(tmp_path)
    saver.write(snapshot(tree, {}), "doc.json",
                PanelState("a", "S", "Hi", (), True), "a")
    return saver.path, json.loads(saver.path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(extra=1),                       # unknown wrapper field
    lambda d: d.pop("saved_at"),                       # missing field
    lambda d: d.update(document_path=5),               # wrong type, no coercion
    lambda d: d.update(saved_at="yesterday"),
    lambda d: d.update(saved_at=True),
    lambda d: d.update(panel_node_id=None),            # panel without node id
    lambda d: d["panel"].update(extra=1),              # unknown panel field
    lambda d: d["panel"].update(is_ending="yes"),      # no bool() coercion
    lambda d: d["panel"].update(rows=[["only-text"]]),
    lambda d: d["panel"].update(rows=[[1, "a"]]),
    lambda d: d.update(tree=[]),
])
def test_strict_draft_rejects_malformed(tmp_path, mutate):
    path, payload = _draft_payload(tmp_path)
    mutate(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DialogueFormatError):
        read_draft(path)


def test_strict_draft_rejects_duplicate_keys_and_accepts_bom(tmp_path):
    path, payload = _draft_payload(tmp_path)
    text = json.dumps(payload)
    path.write_text('{"dtv_autosave": 1, ' + text[1:], encoding="utf-8")
    with pytest.raises(DialogueFormatError):
        read_draft(path)
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    assert read_draft(path).document_path == "doc.json"


# -- GUI ----------------------------------------------------------------------

@pytest.fixture
def editor(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        if os.environ.get("DTV_REQUIRE_GUI"):
            raise RuntimeError("DTV_REQUIRE_GUI=1 but no DISPLAY")
        pytest.skip("no display (run under Xvfb)")
    import ui.main_window as module
    monkeypatch.setattr(module, "DATA_FILE", str(tmp_path / "no-demo.json"))
    window = module.main(start_mainloop=False, autosave_dir=tmp_path / "drafts")
    window.update()
    yield module
    try:
        window.destroy()
    except Exception:
        pass


@pytest.fixture
def dialogs(editor, monkeypatch):
    log, answers = [], {}

    def stub(name):
        def show(title, message, **kwargs):
            log.append(name)
            return answers.get(name)
        return show
    for name in ("showerror", "showwarning", "askyesno", "askyesnocancel"):
        monkeypatch.setattr(editor.messagebox, name, stub(name))
    return log, answers


def act(editor, name, *args):
    return editor._ui_actions[name](*args)


@pytest.mark.gui
def test_new_dialogue_and_ctrl_n(editor, dialogs):
    _, answers = dialogs
    act(editor, "add_node")
    answers["askyesnocancel"] = False  # discard
    assert act(editor, "new_dialogue") is True
    assert list(editor.tree.nodes) == ["node_start"]
    assert editor.tree.nodes["node_start"].is_ending
    assert editor.doc.path is None and not act(editor, "is_dirty")
    editor.window.event_generate("<Control-n>")
    editor.window.update()
    assert list(editor.tree.nodes) == ["node_start"]


@pytest.mark.gui
def test_open_loads_before_asking_and_broken_file_never_asks(
        editor, dialogs, monkeypatch, write, legacy):
    log, answers = dialogs
    act(editor, "add_node")  # dirty: 5 nodes
    broken = write("{oops", "broken.json")
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(broken))
    assert act(editor, "open_json") is False
    assert len(editor.tree.nodes) == 5
    assert "askyesnocancel" not in log  # no discard question for a broken file

    good = write(legacy, "good.json")
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(good))
    answers["askyesnocancel"] = None  # cancel after successful load
    assert act(editor, "open_json") is False
    assert len(editor.tree.nodes) == 5
    answers["askyesnocancel"] = False
    assert act(editor, "open_json") is True
    assert list(editor.tree.nodes) == ["a", "b"]


@pytest.mark.gui
def test_close_save_writes_current_path_without_dialog(
        editor, dialogs, monkeypatch, write, legacy):
    _, answers = dialogs
    path = write(legacy)
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(path))
    assert act(editor, "open_json") is True
    act(editor, "add_node")
    monkeypatch.setattr(editor.filedialog, "asksaveasfilename",
                        lambda **kw: pytest.fail("must not ask for a known path"))
    answers["askyesnocancel"] = True  # Yes: save, then close
    assert act(editor, "request_close") is True
    assert len(load_dialogue_from_json(path).nodes) == 3


@pytest.mark.gui
def test_validation_listbox_and_live_highlights(editor, monkeypatch, write, legacy):
    path = write(legacy)
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(path))
    assert act(editor, "open_json") is True
    report = act(editor, "run_validation")
    assert [i.node_id for i in report["warnings"] if i.code == "dead_end"] == ["b"]
    assert "b" in editor._error_nodes  # live highlight without opening validate

    act(editor, "open_validate")
    editor.window.update()
    listboxes = []

    def collect(widget):
        if isinstance(widget, tk.Listbox):
            listboxes.append(widget)
        for child in widget.winfo_children():
            collect(child)
    collect(editor.window)
    assert listboxes
    items = listboxes[-1].get(0, tk.END)
    assert any("warning dead_end [b]" in item for item in items)
    for child in editor.window.winfo_children():
        if isinstance(child, tk.Toplevel):
            child.destroy()

    # fixing the dead end clears the highlight live
    act(editor, "set_selected", "b")
    editor.ending_var.set(True)
    assert act(editor, "save_node") is True
    assert "b" not in editor._error_nodes
