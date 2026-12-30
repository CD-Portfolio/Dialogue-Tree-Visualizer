"""Editor wiring tests merged from the parallel implementation.

Need a display (CI runs them under Xvfb with DTV_REQUIRE_GUI=1 so they
cannot silently skip there). Adapted to our ``main(start_mainloop=False)``
wrapper: importing ui.main_window creates no window.
"""

import os

import pytest

from core.dialogue_tree import load_dialogue_from_json

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module")
def editor():
    if not os.environ.get("DISPLAY"):
        if os.environ.get("DTV_REQUIRE_GUI"):
            raise RuntimeError("DTV_REQUIRE_GUI=1 but no DISPLAY")
        pytest.skip("no display (run under Xvfb)")
    import ui.main_window as module

    window = module.main(start_mainloop=False)
    window.update()
    yield module
    window.destroy()


@pytest.fixture(autouse=True)
def clean_document(editor):
    """The window is shared: drop pending panel edits and unsaved state between tests."""
    editor._ui_actions["revert_panel"]()
    editor.doc.mark_saved(editor.snapshot(editor.tree, editor.node_positions), None)


@pytest.fixture
def errors(editor, monkeypatch):
    shown = []
    monkeypatch.setattr(editor.messagebox, "showerror",
                        lambda title, msg, **kw: shown.append(msg))
    return shown


def open_file(editor, monkeypatch, path):
    monkeypatch.setattr(editor.messagebox, "askyesnocancel", lambda *a, **kw: False)  # discard
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(path))
    editor._ui_actions["open_json"]()


def test_open_legacy_edit_save_reload(editor, errors, monkeypatch, write, legacy, tmp_path):
    open_file(editor, monkeypatch, write(legacy))
    editor._ui_actions["jump_to_node"]("a")
    editor.speaker_var.set("New")
    editor._ui_actions["save_node"]()
    editor._ui_actions["add_node"]()
    out = tmp_path / "out.json"
    monkeypatch.setattr(editor.filedialog, "asksaveasfilename", lambda **kw: str(out))
    editor._ui_actions["save_json"]()
    saved = load_dialogue_from_json(out)
    assert errors == [] and len(saved.nodes) == 3
    assert saved.nodes["a"].speaker == "New" and saved.positions["a"]["x1"] == 10


def test_bad_file_keeps_current_tree(editor, errors, monkeypatch, write, legacy):
    open_file(editor, monkeypatch, write(legacy))
    before = editor.tree
    legacy["nodes"].insert(1, 123)
    open_file(editor, monkeypatch, write(legacy, "bad.json"))
    assert editor.tree is before and list(editor.tree.nodes) == ["a", "b"]
    assert len(errors) == 1 and "nodes[1]" in errors[0]


def test_rename_to_existing_id_changes_nothing(editor, errors, monkeypatch, write, legacy):
    open_file(editor, monkeypatch, write(legacy))
    editor._ui_actions["jump_to_node"]("a")
    editor.node_id_var.set("b")
    editor.speaker_var.set("must not apply")
    editor._ui_actions["save_node"]()
    assert list(editor.tree.nodes) == ["a", "b"]
    assert editor.tree.nodes["a"].speaker != "must not apply"
    assert "already exists" in errors[0]


def test_delete_then_undo_and_validate(editor, errors, monkeypatch, write, legacy):
    open_file(editor, monkeypatch, write(legacy))
    editor._ui_actions["jump_to_node"]("b")
    editor._ui_actions["delete_node"]()
    assert list(editor.tree.nodes) == ["a"]
    editor._ui_actions["undo"]()
    assert [c.next_node_id for c in editor.tree.nodes["a"].choices] == ["b"]
    editor._ui_actions["rename_node_id"]("b", "c")
    editor._ui_actions["jump_to_node"]("c")
    editor._ui_actions["undo"]()  # selected node disappears: used to raise AttributeError
    assert editor.selected_node_id is None and list(editor.tree.nodes) == ["a", "b"]
    report = editor._ui_actions["run_validation"]()
    assert [i.node_id for i in report["_issues"] if i.code == "dead_end"] == ["b"]
    assert errors == []
