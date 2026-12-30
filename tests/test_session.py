"""Dirty state, panel rules, close decision and autosave. No display needed."""

from dataclasses import replace

import pytest

from core.dialogue_tree import Choice, DialogueFormatError, DialogueNode, DialogueTree
from core.session import (
    Autosave,
    DocumentState,
    PanelError,
    PanelState,
    apply_panel,
    may_discard,
    read_draft,
    snapshot,
)


def make_tree():
    tree = DialogueTree(title="T")
    tree.add_node(DialogueNode("a", "S", "Hi", [Choice("go", "b"), Choice("again", "a")]))
    tree.add_node(DialogueNode("b", "S", "Bye"))
    tree.set_start("a")
    return tree


def panel(tree, nid):
    node = tree.nodes[nid]
    rows = tuple((c.text, c.next_node_id) for c in node.choices)
    return PanelState(nid, node.speaker, node.text, rows, node.is_ending)


def test_dirty_follows_content_and_clears_on_revert():
    tree, doc = make_tree(), DocumentState()
    assert doc.is_dirty(snapshot(tree, {}))  # nothing saved yet
    doc.mark_saved(snapshot(tree, {}), "x.json")
    assert not doc.is_dirty(snapshot(tree, {}))
    tree.nodes["a"].speaker = "New"
    assert doc.is_dirty(snapshot(tree, {}))
    tree.nodes["a"].speaker = "S"
    assert not doc.is_dirty(snapshot(tree, {}))


@pytest.mark.parametrize("change", ["is_ending", "position", "start"])
def test_every_kind_of_change_is_dirty(change):
    tree, doc = make_tree(), DocumentState()
    positions = {"a": {"x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0}}
    doc.mark_saved(snapshot(tree, positions), None)
    if change == "is_ending":
        tree.nodes["b"].is_ending = True
    elif change == "position":
        positions["a"]["x1"] = 5.0
    else:
        tree.start_node_id = "b"
    assert doc.is_dirty(snapshot(tree, positions))


@pytest.mark.parametrize("row, message", [
    (("text only", ""), "no target"),
    (("", "b"), "no text"),
    (("text", "   "), "no target"),
])
def test_incomplete_choice_row_blocks_and_changes_nothing(row, message):
    tree = make_tree()
    loaded = panel(tree, "a")
    current = replace(loaded, speaker="Changed", rows=loaded.rows + (row,))
    with pytest.raises(PanelError, match=message):
        apply_panel(tree, "a", loaded, current)
    assert tree == make_tree()


def test_blank_row_is_dropped_and_untouched_fields_are_kept():
    tree = make_tree()
    tree.nodes["a"].text = "  spaced  "
    loaded = panel(tree, "a")
    apply_panel(tree, "a", loaded, replace(loaded, rows=loaded.rows + (("", " "),)))
    assert len(tree.nodes["a"].choices) == 2 and tree.nodes["a"].text == "  spaced  "


def test_existing_empty_choice_text_from_a_file_does_not_block_other_edits():
    tree = make_tree()
    tree.nodes["a"].choices[0].text = ""
    loaded = panel(tree, "a")
    apply_panel(tree, "a", loaded, replace(loaded, speaker="New"))
    assert tree.nodes["a"].speaker == "New" and tree.nodes["a"].choices[0].text == ""


def test_rename_updates_self_loop_and_start():
    tree = make_tree()
    loaded = panel(tree, "a")
    assert apply_panel(tree, "a", loaded, replace(loaded, node_id="z")) == "z"
    assert [c.next_node_id for c in tree.nodes["z"].choices] == ["b", "z"]
    assert tree.start_node_id == "z"


@pytest.mark.parametrize("new_id, message", [("b", "already exists"), ("  ", "empty")])
def test_bad_ids_are_refused(new_id, message):
    tree = make_tree()
    loaded = panel(tree, "a")
    with pytest.raises(PanelError, match=message):
        apply_panel(tree, "a", loaded, replace(loaded, node_id=new_id))


def test_is_ending_can_be_set_but_not_together_with_choices():
    tree = make_tree()
    loaded = panel(tree, "b")
    apply_panel(tree, "b", loaded, replace(loaded, is_ending=True))
    assert tree.nodes["b"].is_ending
    loaded = panel(tree, "a")
    with pytest.raises(PanelError, match="ending"):
        apply_panel(tree, "a", loaded, replace(loaded, is_ending=True))


@pytest.mark.parametrize("dirty, answer, saved, proceed", [
    (False, None, False, True),
    (True, None, True, False),   # cancel
    (True, False, False, True),  # discard
    (True, True, True, True),    # save worked
    (True, True, False, False),  # save cancelled or failed
])
def test_close_decision(dirty, answer, saved, proceed):
    assert may_discard(dirty, lambda: answer, lambda: saved) is proceed


def test_autosave_round_trip_keeps_invalid_panel_values(tmp_path):
    tree = make_tree()
    pending = replace(panel(tree, "a"), rows=(("half typed", ""),))
    saver = Autosave(tmp_path)
    saver.write(snapshot(tree, {}), "doc.json", pending, "a")
    draft = read_draft(saver.path)
    assert draft.tree == tree and draft.panel == pending
    assert (draft.document_path, draft.panel_node_id) == ("doc.json", "a")
    assert list(tmp_path.iterdir()) == [saver.path]
    assert Autosave(tmp_path).other_drafts() == [saver.path]
    saver.clear()
    saver.clear()
    assert not saver.path.exists()


def test_failed_autosave_keeps_previous_draft(tmp_path, monkeypatch):
    saver = Autosave(tmp_path)
    saver.write(snapshot(make_tree(), {}))
    before = saver.path.read_bytes()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("core.session.os.replace", fail)
    with pytest.raises(OSError):
        saver.write(snapshot(DialogueTree(), {}))
    assert saver.path.read_bytes() == before and list(tmp_path.iterdir()) == [saver.path]


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"dtv_autosave": 99}', "\udcff"])
def test_corrupt_draft_is_an_error(tmp_path, content):
    path = tmp_path / "draft-x.json"
    path.write_bytes(content.encode("utf-8", "surrogateescape"))
    with pytest.raises(DialogueFormatError):
        read_draft(path)
