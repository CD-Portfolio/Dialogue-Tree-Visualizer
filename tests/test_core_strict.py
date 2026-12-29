"""Strictness tests merged from the parallel implementation.

Unknown fields and repeated JSON keys are errors (re-saving would silently
drop them), a UTF-8 BOM is accepted, stale legacy canvas positions are
ignored while schema-v1 positions stay strict, and saving validates the
in-memory tree fully before touching the file.
"""

import json
import os
import stat

import pytest

from core.dialogue_tree import (
    Choice,
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    load_dialogue_from_json,
    save_dialogue_to_json,
)


def node(**extra):
    return {"node_id": "a", "speaker": "s", "text": "t", "choices": [], **extra}


def doc(*nodes, **extra):
    return {"schema_version": 1, "title": "t", "start_node_id": "a",
            "nodes": list(nodes) or [node()], **extra}


def test_empty_tree_and_bom(write, tmp_path):
    out = save_dialogue_to_json(DialogueTree(), tmp_path / "e.json")
    assert load_dialogue_from_json(out).nodes == {}
    assert load_dialogue_from_json(write(doc(), encoding="utf-8-sig")).start_node_id == "a"


def test_stale_legacy_positions_are_ignored(write, legacy):
    legacy["positions"].update({"deleted": legacy["positions"]["a"], "b": {}})
    assert list(load_dialogue_from_json(write(legacy)).positions) == ["a"]


@pytest.mark.parametrize("data, message", [
    (doc(node(), node(text="other")), "duplicate node_id 'a'"),
    (doc({"id": "a"}, {"node_id": "a"}), "duplicate node_id 'a'"),
    (doc(node(id="z")), "conflicting"),
    ('{"nodes": [], "nodes": []}', "duplicate key 'nodes'"),
    (doc(node(condition="flag")), "unknown field"),
    (doc(extra=1), "unknown field"),
    (doc(node(choices=[{"text": "x", "next_node_id": "a", "weight": 1}])), "unknown field"),
    (doc(layout={"positions": {}, "zoom": 2}), "unknown field"),
    (doc(layout={"positions": {"a": {"x1": 0, "y1": 0, "x2": 1, "y2": 1, "z": 0}}}),
     "unknown field"),
    (doc(node(choices=[{"text": "x"}])), "next_node_id is required"),
    (doc(node(choices=[{"text": "x", "next_node_id": ""}])), "non-empty"),
    (doc(node(speaker=5)), "speaker must be a string"),
    (doc(node(text="\ud800")), "surrogate"),
    (doc(node(), 123), r"nodes\[1\] must be an object"),
    (doc(start_node_id="zz"), "does not match"),
    (doc(schema_version=2), "unsupported schema_version"),
    (doc(layout={"positions": {"zz": {}}}), "unknown node"),
    (doc(layout={"positions": {"a": {"x1": 10**400, "y1": 0, "x2": 1, "y2": 1}}}), "finite"),
    ({"title": "t"}, "nodes is required"),
    ([], "top level"),
    ("{oops", "invalid JSON"),
    ("[" * 100000, "nested too deeply"),
])
def test_bad_files_are_rejected_as_a_whole(tmp_path, data, message):
    path = tmp_path / "bad.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    with pytest.raises(DialogueFormatError, match=message):
        load_dialogue_from_json(path)


def test_failed_save_leaves_existing_file_untouched(write):
    path = write(doc())
    before = path.read_bytes()
    tree = load_dialogue_from_json(path)
    tree.nodes["a"].choices.append(Choice("x", ""))
    with pytest.raises(DialogueFormatError):
        save_dialogue_to_json(tree, path)
    assert path.read_bytes() == before
    assert os.listdir(path.parent) == [path.name]


@pytest.mark.parametrize("mutate", [
    lambda tree: setattr(tree.nodes["a"], "is_ending", "yes"),
    lambda tree: tree.nodes["a"].choices.append(Choice("x", 123)),
    lambda tree: setattr(tree, "title", "\ud800"),
    lambda tree: setattr(tree.nodes["a"], "speaker", None),
])
def test_save_validates_in_memory_tree(write, mutate):
    path = write(doc())
    before = path.read_bytes()
    tree = load_dialogue_from_json(path)
    mutate(tree)
    with pytest.raises(DialogueFormatError):
        save_dialogue_to_json(tree, path)
    assert path.read_bytes() == before


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_save_keeps_file_permissions(write):
    path = write(doc())
    path.chmod(0o644)
    save_dialogue_to_json(load_dialogue_from_json(path), path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


def test_add_node_refuses_duplicate_and_keeps_original():
    tree = DialogueTree()
    tree.add_node(DialogueNode("a", text="first"))
    with pytest.raises(DialogueFormatError, match="duplicate"):
        tree.add_node(DialogueNode("a", text="second"))
    assert tree.nodes["a"].text == "first"
