"""Stage 9 behaviour in a real window (CI runs these under Xvfb)."""

import itertools
import os

import pytest

from core.dialogue_tree import load_dialogue_from_json, save_dialogue_to_json
from core.synthetic import synthetic_tree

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
    window.geometry("1400x860")
    window.update()
    yield module
    window.destroy()


def act(editor, name, *args):
    return editor._ui_actions[name](*args)


def open_big(editor, monkeypatch, tmp_path, size=600):
    path = save_dialogue_to_json(synthetic_tree(size), tmp_path / "big.json")
    monkeypatch.setattr(editor.filedialog, "askopenfilename", lambda **kw: str(path))
    act(editor, "open_json")
    editor.window.update()
    return editor.canvas


def send(editor, sequence, x, y, state=0):
    editor.canvas.event_generate(sequence, x=x, y=y, state=state)
    editor.window.update_idletasks()


def centre(editor, nid):
    p = editor.node_positions[nid]
    s, cam = editor.cam["scale"], editor.cam
    return (int((p["x1"] + p["x2"]) / 2 * s + cam["offset_x"]),
            int((p["y1"] + p["y2"]) / 2 * s + cam["offset_y"]))


def drag(editor, nid, steps=5, dx=12, dy=6):
    x, y = centre(editor, nid)
    send(editor, "<Motion>", x, y)
    send(editor, "<Button-1>", x, y)
    for i in range(1, steps + 1):
        send(editor, "<B1-Motion>", x + dx * i, y + dy * i, 0x100)
    send(editor, "<ButtonRelease-1>", x + dx * steps, y + dy * steps, 0x100)


def test_dragging_a_node_follows_every_step(editor):
    # regression: item bindings were lost when the press redrew the canvas
    before = dict(editor.node_positions["node_003"])
    drag(editor, "node_003")
    after = editor.node_positions["node_003"]
    assert (after["x1"] - before["x1"], after["y1"] - before["y1"]) == (60, 30)
    assert act(editor, "is_dirty")
    act(editor, "undo")
    assert editor.node_positions["node_003"] == before


def test_only_the_visible_part_is_drawn(editor, monkeypatch, tmp_path):
    canvas = open_big(editor, monkeypatch, tmp_path)
    drawn = len(canvas.find_withtag("node"))
    assert 0 < drawn < 600
    assert canvas.find_all()


def test_panning_far_away_draws_what_comes_into_view(editor, monkeypatch, tmp_path):
    canvas = open_big(editor, monkeypatch, tmp_path)
    send(editor, "<Button-2>", 600, 300)
    for step in range(1, 30):
        send(editor, "<B2-Motion>", 600, 300 - 150 * step, 0x200)
    send(editor, "<ButtonRelease-2>", 600, -4050)
    texts = {canvas.itemcget(i, "text") for i in canvas.find_withtag("node")
             if canvas.type(i) == "text"}
    on_screen = [nid for nid, p in editor.node_positions.items()
                 if 0 < centre(editor, nid)[0] < 1000 and 0 < centre(editor, nid)[1] < 700]
    assert on_screen and set(on_screen) <= texts


def test_redraws_do_not_create_tcl_commands(editor):
    act(editor, "draw_all")
    editor.window.update()
    before = len(editor.window.tk.call("info", "commands"))
    for _ in range(20):
        act(editor, "draw_all")
    editor.window.update()
    assert len(editor.window.tk.call("info", "commands")) <= before + 2


def test_zoomed_far_out_uses_plain_boxes(editor, monkeypatch, tmp_path):
    canvas = open_big(editor, monkeypatch, tmp_path)
    act(editor, "fit_to_view")
    assert editor.cam["scale"] < 0.3
    assert {canvas.type(i) for i in canvas.find_withtag("node")} == {"rectangle"}
    assert len(canvas.find_withtag("node")) >= 600  # everything fits, so all is drawn
    assert len(canvas.find_withtag("grid")) < 300


def test_auto_layout_is_undoable_and_saved(editor, monkeypatch, tmp_path):
    before = {k: dict(v) for k, v in editor.node_positions.items()}
    editor.node_positions["node_004"] = dict(editor.node_positions["node_003"])
    assert act(editor, "auto_layout") and act(editor, "is_dirty")
    assert editor.node_positions["node_004"] != editor.node_positions["node_003"]
    path = tmp_path / "out.json"
    monkeypatch.setattr(editor.filedialog, "asksaveasfilename", lambda **kw: str(path))
    assert act(editor, "save_json")
    assert load_dialogue_from_json(path).positions == editor.node_positions
    act(editor, "undo")
    assert editor.node_positions["node_004"] == editor.node_positions["node_003"]
    assert editor.node_positions["node_start"] == before["node_start"]


def test_new_nodes_do_not_cover_old_ones(editor):
    for _ in range(3):
        act(editor, "add_node")
    act(editor, "set_selected_ids", ["node_002", "node_003"])
    act(editor, "copy_selection")
    act(editor, "paste_selection")
    act(editor, "paste_selection")
    boxes = editor.node_positions.values()
    assert not [1 for p, q in itertools.combinations(boxes, 2)
                if p["x1"] < q["x2"] and q["x1"] < p["x2"]
                and p["y1"] < q["y2"] and q["y1"] < p["y2"]]
