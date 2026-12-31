"""Stage 5 editor helpers and stage 6 playtest (core + GUI)."""

import os

import pytest

from core.dialogue_tree import Choice, DialogueNode, DialogueTree
from core.editing import copy_subgraph, nodes_in_rect, paste_subgraph, valid_node_id
from core.playtest import PlaytestSession
from core.session import PanelState, panel_problems


def sample_tree():
    tree = DialogueTree(title="T")
    tree.add_node(DialogueNode("start", "A", "Hi", [
        Choice("go", "mid"), Choice("broken", "missing")]))
    tree.add_node(DialogueNode("mid", "B", "Mid", [Choice("end", "end")]))
    tree.add_node(DialogueNode("end", "B", "Bye", is_ending=True))
    tree.set_start("start")
    return tree


@pytest.mark.parametrize("value, ok", [
    ("node_1", True), ("a-b", True), ("1node", False),
    ("has space", False), ("", False), ("узел", False),
])
def test_node_id_format(value, ok):
    assert valid_node_id(value) is ok


def test_panel_rejects_invalid_new_id_but_not_unchanged_legacy_id():
    tree = sample_tree()
    loaded = PanelState("start", "A", "Hi", (), False)
    bad = PanelState("bad id", "A", "Hi", (), False)
    assert any("Invalid node ID" in p for p in panel_problems(tree, "start", loaded, bad))
    legacy = PanelState("legacy id", "A", "Hi", (), False)
    tree.nodes["legacy id"] = tree.nodes.pop("start")
    tree.nodes["legacy id"].node_id = "legacy id"
    assert panel_problems(tree, "legacy id", legacy, legacy) == []


def test_nodes_in_rect_intersects():
    positions = {
        "a": {"x1": 0, "y1": 0, "x2": 100, "y2": 50},
        "b": {"x1": 300, "y1": 300, "x2": 400, "y2": 350},
    }
    assert nodes_in_rect(positions, 90, 40, -10, -10) == {"a"}


def test_copy_paste_subgraph_renames_and_remaps_internal_links():
    tree = sample_tree()
    positions = {nid: {"x1": i * 10, "y1": 0, "x2": i * 10 + 5, "y2": 5}
                 for i, nid in enumerate(tree.nodes)}
    clipboard = copy_subgraph(tree, positions, {"start", "mid"})
    mapping = paste_subgraph(tree, positions, clipboard)
    assert mapping == {"start": "start_copy", "mid": "mid_copy"}
    assert tree.nodes["start_copy"].choices[0].next_node_id == "mid_copy"
    # External/broken targets are preserved, start is unchanged.
    assert tree.nodes["start_copy"].choices[1].next_node_id == "missing"
    assert tree.start_node_id == "start"
    assert positions["start_copy"]["x1"] == positions["start"]["x1"] + 40
    mapping2 = paste_subgraph(tree, positions, clipboard, offset=80)
    assert mapping2["start"] == "start_copy2"


def test_playtest_walk_back_restart_and_stats():
    session = PlaytestSession(sample_tree())
    assert session.current_id == "start"
    assert session.choose(0) and session.current_id == "mid"
    assert session.choose(0) and session.at_ending
    assert session.stats == {"visited": 3, "total": 3, "endings": 1, "steps": 2}
    assert session.back() and session.current_id == "mid"
    assert session.restart() and session.current_id == "start"
    assert session.history == ["start"]
    assert session.stats["visited"] == 3  # cumulative across restart


def test_playtest_broken_link_is_error_not_crash():
    session = PlaytestSession(sample_tree())
    assert session.choose(1) is False
    assert session.current_id == "start"
    assert "missing" in session.error
    assert session.choose(99) is False


def test_playtest_missing_start():
    tree = DialogueTree(title="Empty")
    session = PlaytestSession(tree)
    assert session.current is None and "start node is missing" in session.error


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


def act(editor, name, *args):
    return editor._ui_actions[name](*args)


@pytest.mark.gui
def test_gui_multi_select_group_move_copy_paste_delete(editor, monkeypatch):
    act(editor, "set_selected_ids", {"node_003", "node_004"})
    assert act(editor, "get_selected") == {"node_003", "node_004"}
    before = dict(editor.node_positions["node_003"])
    assert act(editor, "move_selected", 10, 5)
    assert editor.node_positions["node_003"]["x1"] == before["x1"] + 10
    assert act(editor, "copy_selection")
    mapping = act(editor, "paste_selection")
    assert set(mapping.values()) == {"node_003_copy", "node_004_copy"}
    assert act(editor, "get_selected") == set(mapping.values())
    monkeypatch.setattr(editor.messagebox, "askyesno", lambda *a, **k: True)
    assert act(editor, "delete_selected", True)
    assert "node_003_copy" not in editor.tree.nodes


@pytest.mark.gui
def test_gui_choice_dropdown_search_and_create_link(editor):
    act(editor, "set_selected", "node_002")
    row = editor.choice_rows[0]
    assert "node_003" in row["target_box"].cget("values")
    row["next_var"].set("node_00")
    assert set(row["target_box"].cget("values")) >= {"node_003", "node_004"}
    new_id = act(editor, "create_and_link", row["next_var"])
    assert new_id in editor.tree.nodes
    assert row["next_var"].get() == new_id
    assert act(editor, "save_node")
    assert editor.tree.nodes["node_002"].choices[0].next_node_id == new_id


@pytest.mark.gui
def test_gui_invalid_id_blocked_and_keyboard_actions(editor, monkeypatch):
    act(editor, "set_selected", "node_003")
    editor.node_id_var.set("bad id")
    editor.window.update()
    assert "invalid ID" in editor.panel_status.cget("text")
    monkeypatch.setattr(editor.messagebox, "showerror", lambda *a, **k: None)
    assert act(editor, "save_node") is False
    act(editor, "revert_panel")
    editor.canvas.focus_set()
    editor.window.event_generate("<Right>")
    editor.window.event_generate("<Home>")
    editor.window.update()
    assert editor.cam["scale"] <= 3.0


@pytest.mark.gui
def test_gui_playtest_window_and_broken_link(editor):
    act(editor, "set_selected", "node_start")
    editor.choice_rows[0]["next_var"].set("missing_node")
    assert act(editor, "save_node")
    act(editor, "open_playtest")
    editor.window.update()
    state = act(editor, "playtest_state")
    assert state["current"] == "node_start"
    assert act(editor, "playtest_choose", 0) is False
    state = act(editor, "playtest_state")
    assert "missing_node" in state["error"]
    assert act(editor, "playtest_restart")
    for child in editor.window.winfo_children():
        if child.winfo_class() == "Toplevel":
            child.destroy()
    editor.window.update()
    assert act(editor, "playtest_state") is None


@pytest.mark.gui
def test_gui_shift_click_and_marquee_events(editor):
    editor.window.update()
    def centre(nid):
        pos = editor.node_positions[nid]
        return (int((pos["x1"] + pos["x2"]) / 2 * editor.cam["scale"]
                    + editor.cam["offset_x"]),
                int((pos["y1"] + pos["y2"]) / 2 * editor.cam["scale"]
                    + editor.cam["offset_y"]))
    x, y = centre("node_003")
    editor.canvas.event_generate("<Button-1>", x=x, y=y)
    editor.canvas.event_generate("<ButtonRelease-1>", x=x, y=y)
    x, y = centre("node_004")
    editor.canvas.event_generate("<Button-1>", x=x, y=y, state=0x0001)
    editor.canvas.event_generate("<ButtonRelease-1>", x=x, y=y, state=0x0001)
    editor.window.update()
    assert act(editor, "get_selected") == {"node_003", "node_004"}
    # Marquee over the whole canvas selects everything.
    w = editor.canvas.winfo_width() - 2
    h = editor.canvas.winfo_height() - 2
    editor.canvas.event_generate("<Button-1>", x=1, y=1)
    editor.canvas.event_generate("<B1-Motion>", x=w, y=h)
    editor.canvas.event_generate("<ButtonRelease-1>", x=w, y=h)
    editor.window.update()
    assert act(editor, "get_selected") == set(editor.tree.nodes)
