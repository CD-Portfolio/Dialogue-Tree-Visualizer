"""Editor safety behaviour in a real window (CI runs these under Xvfb)."""

import os

import pytest

from core.dialogue_tree import load_dialogue_from_json
from core.session import read_draft

pytestmark = pytest.mark.gui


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
    except Exception:  # already closed by the test
        pass


@pytest.fixture
def dialogs(editor, monkeypatch):
    """Record dialogs and answer them from ``answers``."""
    log, answers = [], {}

    def stub(name):
        def show(title, message, **kwargs):
            log.append((name, message))
            return answers.get(name)
        return show

    for name in ("showerror", "showwarning", "askyesno", "askyesnocancel"):
        monkeypatch.setattr(editor.messagebox, name, stub(name))
    return log, answers


def act(editor, name, *args):
    return editor._ui_actions[name](*args)


def alive(editor):
    try:
        return bool(editor.window.winfo_exists())
    except Exception:
        return False


def add_row(editor, text="", target=""):
    editor.add_ch_btn.event_generate("<Button-1>")
    editor.window.update()
    row = editor.choice_rows[-1]
    row["text_var"].set(text)
    row["next_var"].set(target)


def save_to(editor, monkeypatch, path):
    monkeypatch.setattr(editor.filedialog, "asksaveasfilename", lambda **kw: str(path))


def test_typing_marks_dirty_and_title_shows_it(editor):
    assert not act(editor, "is_dirty")
    act(editor, "set_selected", "node_003")
    assert not act(editor, "is_dirty")
    editor.speaker_var.set("Edited")
    assert act(editor, "is_dirty")
    editor.window.after(250, editor.window.quit)
    editor.window.mainloop()
    assert editor.window.title().startswith("* ")


def test_switching_node_applies_pending_edits(editor):
    act(editor, "set_selected", "node_003")
    editor.text_entry.insert("end", " More.")
    act(editor, "jump_to_node", "node_004")
    assert editor.tree.nodes["node_003"].text.endswith(" More.")
    assert editor.selected_node_id == "node_004"
    act(editor, "undo")
    assert not editor.tree.nodes["node_003"].text.endswith(" More.")
    assert not act(editor, "is_dirty")


@pytest.mark.parametrize("text, target", [("no target", ""), ("", "node_002")])
def test_incomplete_row_is_surfaced_and_kept(editor, dialogs, text, target):
    log, _ = dialogs
    act(editor, "set_selected", "node_003")
    add_row(editor, text, target)
    act(editor, "save_node")
    act(editor, "jump_to_node", "node_004")
    act(editor, "undo")
    assert editor.selected_node_id == "node_003" and len(editor.choice_rows) == 1
    assert editor.choice_rows[0]["text_var"].get() == text
    assert editor.tree.nodes["node_003"].choices == []
    assert [name for name, _ in log] == ["showerror"] * 3
    assert act(editor, "is_dirty")


def test_is_ending_checkbox_clears_dead_end(editor, monkeypatch, tmp_path):
    act(editor, "add_node")
    new_id = list(editor.tree.nodes)[-1]
    act(editor, "set_selected", new_id)
    assert new_id in str(act(editor, "run_validation")["dead_ends"])
    editor.ending_check.invoke()  # a real click on the checkbox
    act(editor, "save_node")
    assert editor.tree.nodes[new_id].is_ending
    assert act(editor, "run_validation")["dead_ends"] == []
    save_to(editor, monkeypatch, tmp_path / "e.json")
    assert act(editor, "save_json")
    assert load_dialogue_from_json(tmp_path / "e.json").nodes[new_id].is_ending


def test_save_clears_dirty_and_ctrl_s_reuses_the_path(editor, monkeypatch, tmp_path):
    act(editor, "add_node")
    path = tmp_path / "doc.json"
    save_to(editor, monkeypatch, path)
    act(editor, "quick_save")
    assert not act(editor, "is_dirty")
    monkeypatch.setattr(editor.filedialog, "asksaveasfilename",
                        lambda **kw: pytest.fail("must not ask again"))
    act(editor, "add_node")
    act(editor, "quick_save")
    assert len(load_dialogue_from_json(path).nodes) == 6 and not act(editor, "is_dirty")


def test_failed_save_stays_dirty_and_open(editor, dialogs, monkeypatch, tmp_path):
    _, answers = dialogs
    act(editor, "add_node")
    save_to(editor, monkeypatch, tmp_path)  # a directory cannot be written
    answers["askyesnocancel"] = True
    assert act(editor, "request_close") is False
    assert alive(editor) and act(editor, "is_dirty")


def test_close_clean_does_not_ask(editor, dialogs):
    log, _ = dialogs
    assert act(editor, "request_close") is True
    assert log == [] and not alive(editor)


def test_close_cancel_then_discard(editor, dialogs):
    log, answers = dialogs
    act(editor, "add_node")
    act(editor, "autosave_now")
    draft = editor.autosave.path
    answers["askyesnocancel"] = None
    assert act(editor, "request_close") is False
    assert alive(editor) and draft.exists()
    answers["askyesnocancel"] = False
    assert act(editor, "request_close") is True
    assert not alive(editor) and not draft.exists() and len(log) == 2


def test_close_with_invalid_panel_edit_asks_first(editor, dialogs):
    log, answers = dialogs
    act(editor, "set_selected", "node_003")
    add_row(editor, "half")
    answers["askyesno"] = False
    assert act(editor, "request_close") is False
    assert alive(editor) and editor.choice_rows[0]["text_var"].get() == "half"
    answers["askyesno"] = True
    assert act(editor, "request_close") is True
    assert [name for name, _ in log] == ["askyesno", "askyesno"]


def test_open_is_guarded_and_resets_history(editor, dialogs, monkeypatch, write, legacy):
    _, answers = dialogs
    path = write(legacy)
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(path))
    act(editor, "add_node")
    answers["askyesnocancel"] = None
    act(editor, "open_json")
    assert len(editor.tree.nodes) == 5
    answers["askyesnocancel"] = False
    act(editor, "open_json")
    assert list(editor.tree.nodes) == ["a", "b"] and not act(editor, "is_dirty")
    act(editor, "undo")  # must not bring the previous document back
    assert list(editor.tree.nodes) == ["a", "b"]


def test_autosave_and_recovery(editor, dialogs, tmp_path):
    _, answers = dialogs
    act(editor, "autosave_now")
    assert not editor.autosave.path.exists()  # nothing to protect yet
    act(editor, "set_selected", "node_003")
    add_row(editor, "half typed")
    act(editor, "autosave_now")
    crashed = editor.autosave.path
    assert read_draft(crashed).panel.rows == (("half typed", "", "", ""),)

    editor.window.destroy()  # simulated crash: no close handling
    editor.main(start_mainloop=False, autosave_dir=tmp_path / "drafts")
    answers["askyesnocancel"] = True
    assert act(editor, "offer_recovery") is True
    assert editor.selected_node_id == "node_003"
    assert editor.choice_rows[0]["text_var"].get() == "half typed"
    assert act(editor, "is_dirty") and editor.doc.path is None
    assert not crashed.exists() and editor.autosave.path.exists()


@pytest.mark.parametrize("answer, remains", [(None, True), (False, False)])
def test_declined_draft_is_kept_or_deleted(editor, dialogs, tmp_path, answer, remains):
    _, answers = dialogs
    act(editor, "add_node")
    act(editor, "autosave_now")
    draft = editor.autosave.path
    editor.window.destroy()
    editor.main(start_mainloop=False, autosave_dir=tmp_path / "drafts")
    answers["askyesnocancel"] = answer
    assert act(editor, "offer_recovery") is False
    assert draft.exists() is remains and len(editor.tree.nodes) == 4


def test_clicking_a_node_on_the_canvas_keeps_edits(editor):
    act(editor, "jump_to_node", "node_003")
    editor.speaker_var.set("Clicked away")
    editor.window.update()
    box = editor.node_positions["node_004"]
    x = int((box["x1"] + box["x2"]) / 2 + editor.cam["offset_x"])
    y = int((box["y1"] + box["y2"]) / 2 + editor.cam["offset_y"])
    editor.canvas.event_generate("<Motion>", x=x, y=y)
    editor.canvas.event_generate("<Button-1>", x=x, y=y)
    editor.canvas.event_generate("<ButtonRelease-1>", x=x, y=y)
    editor.window.update()
    assert editor.selected_node_id == "node_004"
    assert editor.tree.nodes["node_003"].speaker == "Clicked away"


def test_inline_rename_text_is_a_tracked_edit(editor):
    act(editor, "jump_to_node", "node_003")
    editor.node_id_var.set("renamed")  # the inline box shares this variable
    assert act(editor, "is_dirty")
    act(editor, "jump_to_node", "node_004")
    assert "renamed" in editor.tree.nodes and "node_003" not in editor.tree.nodes
    targets = [c.next_node_id for c in editor.tree.nodes["node_002"].choices]
    assert targets == ["renamed", "node_004"]
