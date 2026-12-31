"""Stage 7 (variables/conditions/effects) and stage 8 (export) tests."""

import json

import pytest

from core.dialogue_tree import (
    Choice,
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    tree_from_dict,
    tree_to_dict,
)
from core.editing import copy_subgraph, paste_subgraph
from core.exporter import ExportError, export_tree, main as export_main
from core.logic import (
    LogicError,
    apply_effects,
    evaluate_condition,
    format_variables,
    parse_variable_declarations,
    split_effects,
)
from core.playtest import PlaytestSession
from core.session import PanelState, apply_panel, panel_problems
from core.validation import validate_tree

STATE = {"gold": 5, "has_key": False, "name": "Mira", "trust": 0}


def make_tree():
    tree = DialogueTree(title="Shop", variables=dict(STATE))
    tree.add_node(DialogueNode("start", "Trader", "Buy?", [
        Choice("Buy key", "end", "gold >= 3 and not has_key",
               ["gold -= 3", "has_key = true"]),
        Choice("Chat", "start", "", ["trust += 1"]),
        Choice("Leave", "end"),
    ]))
    tree.add_node(DialogueNode("end", "Trader", "Bye.", is_ending=True))
    tree.set_start("start")
    return tree


# -- expression language ----------------------------------------------------

@pytest.mark.parametrize("source, expected", [
    ("", True),
    ("has_key", False),
    ("not has_key", True),
    ("gold >= 3", True),
    ("gold + 1 == 6", True),
    ("gold * 2 - 1 > 8", True),
    ("name == \"Mira\"", True),
    ("name + \"!\" == 'Mira!'", True),
    ("gold < 3 or trust == 0", True),
    ("(gold > 10 or has_key) and trust == 0", False),
    ("-gold < 0", True),
])
def test_conditions(source, expected):
    assert evaluate_condition(source, dict(STATE)) is expected


@pytest.mark.parametrize("source", [
    "unknown_var", "gold", "gold and has_key", "gold == true",
    "name > 3", "has_key < true", "gold ==", "gold >== 3",
    "__import__('os')", "gold.__class__", "gold / 2 == 2", "1.5 > 1",
    "gold >= 3; trust = 1", "not gold",
])
def test_bad_conditions_are_rejected(source):
    with pytest.raises(LogicError):
        evaluate_condition(source, dict(STATE))


def test_effects_apply_in_order_and_atomically():
    state = apply_effects(["gold -= 3", "trust = gold", "name = name + \"!\""],
                          dict(STATE))
    assert state == {"gold": 2, "has_key": False, "name": "Mira!", "trust": 2}
    with pytest.raises(LogicError):
        apply_effects(["gold = 99", "nope = 1"], dict(STATE))
    assert STATE["gold"] == 5  # original untouched


@pytest.mark.parametrize("effect", [
    "gold = true", "has_key += 1", "gold += \"x\"", "unknown = 1",
    "gold == 3", "= 3", "gold = gold / 2",
])
def test_bad_effects_are_rejected(effect):
    with pytest.raises(LogicError):
        apply_effects([effect], dict(STATE))


def test_split_effects_respects_strings():
    assert split_effects('name = "a;b"; gold += 1;') == ['name = "a;b"', "gold += 1"]


def test_variable_declarations_round_trip():
    text = format_variables(STATE)
    assert parse_variable_declarations(text) == STATE
    assert parse_variable_declarations("debt = -3\n# note\nflag = true") == {
        "debt": -3, "flag": True}
    with pytest.raises(LogicError):
        parse_variable_declarations("x = 1\nx = 2")
    with pytest.raises(LogicError):
        parse_variable_declarations("and = true")


# -- schema v2 and migration --------------------------------------------------

def test_v1_and_legacy_migrate_to_v2():
    v1 = {"schema_version": 1, "title": "t", "start_node_id": "a",
          "nodes": [{"node_id": "a", "speaker": "S", "text": "hi",
                     "choices": [{"text": "go", "next_node_id": "a"}]}]}
    tree = tree_from_dict(v1)
    assert tree.loaded_version == 1 and tree.variables == {}
    saved = tree_to_dict(tree)
    assert saved["schema_version"] == 2 and saved["variables"] == {}
    assert "condition" not in saved["nodes"][0]["choices"][0]

    legacy = {"title": "t", "start_node_id": "a",
              "nodes": [{"id": "a", "speaker": "S", "text": "hi", "choices": []}]}
    assert tree_from_dict(legacy).loaded_version == 1


def test_v2_round_trip_keeps_logic():
    tree = make_tree()
    restored = tree_from_dict(tree_to_dict(tree))
    assert restored.variables == STATE
    choice = restored.nodes["start"].choices[0]
    assert choice.condition == "gold >= 3 and not has_key"
    assert choice.effects == ["gold -= 3", "has_key = true"]


@pytest.mark.parametrize("data", [
    {"schema_version": 2, "title": "t", "start_node_id": "a",
     "variables": {"gold": 1.5}, "nodes": [{"node_id": "a"}]},
    {"schema_version": 2, "title": "t", "start_node_id": "a",
     "variables": {"bad-name": 1}, "nodes": [{"node_id": "a"}]},
    {"schema_version": 1, "title": "t", "start_node_id": "a",
     "variables": {}, "nodes": [{"node_id": "a"}]},
    {"schema_version": 1, "title": "t", "start_node_id": "a",
     "nodes": [{"node_id": "a", "choices": [
         {"text": "x", "next_node_id": "a", "condition": "true"}]}]},
    {"schema_version": 2, "title": "t", "start_node_id": "a",
     "nodes": [{"node_id": "a", "choices": [
         {"text": "x", "next_node_id": "a", "effects": "gold = 1"}]}]},
])
def test_v2_strictness(data):
    with pytest.raises(DialogueFormatError):
        tree_from_dict(data)


# -- validation and playtest ----------------------------------------------------

def test_validation_reports_logic_problems():
    tree = make_tree()
    tree.nodes["start"].choices[0].condition = "silver > 1"
    tree.nodes["start"].choices[1].effects = ["trust = true"]
    codes = {i.code for i in validate_tree(tree)}
    assert {"invalid_condition", "invalid_effect"} <= codes


def test_validation_all_conditional_warning():
    tree = make_tree()
    for choice in tree.nodes["start"].choices:
        choice.condition = "has_key"
    assert "all_conditional" in {i.code for i in validate_tree(tree)}


def test_playtest_conditions_effects_and_back():
    tree = make_tree()
    session = PlaytestSession(tree)
    assert [row[2] for row in session.choice_status()] == [True, True, True]
    assert session.choose(0)
    assert session.current_id == "end"
    assert session.state["gold"] == 2 and session.state["has_key"] is True
    assert tree.variables["gold"] == 5  # initial values never mutated
    assert session.back()
    assert session.current_id == "start"
    assert session.state == STATE  # effects rolled back


def test_playtest_unavailable_choice_is_refused():
    tree = make_tree()
    tree.variables["gold"] = 1
    session = PlaytestSession(tree)
    index, _choice, available, reason = session.choice_status()[0]
    assert not available and "gold >= 3" in reason
    assert not session.choose(index)
    assert "not available" in session.error
    assert session.current_id == "start"


def test_playtest_restart_resets_state():
    session = PlaytestSession(make_tree())
    session.choose(1)  # chat: trust += 1, back to start
    session.choose(1)
    assert session.state["trust"] == 2
    session.restart()
    assert session.state == STATE


# -- panel and copy/paste ---------------------------------------------------------

def test_panel_rows_carry_logic():
    tree = make_tree()
    loaded = PanelState("start", "Trader", "Buy?",
                        tuple((c.text, c.next_node_id, c.condition,
                               "; ".join(c.effects))
                              for c in tree.nodes["start"].choices), False)
    rows = list(loaded.rows)
    rows[1] = ("Chat", "start", "trust < 3", "trust += 2")
    current = PanelState("start", "Trader", "Buy?", tuple(rows), False)
    assert panel_problems(tree, "start", loaded, current) == []
    apply_panel(tree, "start", loaded, current)
    assert tree.nodes["start"].choices[1].condition == "trust < 3"
    assert tree.nodes["start"].choices[1].effects == ["trust += 2"]

    bad = PanelState("start", "Trader", "Buy?",
                     (("Chat", "start", "nope", ""),), False)
    assert panel_problems(tree, "start", loaded, bad)


def test_old_two_cell_panel_rows_still_work():
    state = PanelState("a", "S", "hi", (("go", "a"),), False)
    assert state.rows == (("go", "a", "", ""),)


def test_copy_paste_keeps_logic():
    tree = make_tree()
    clipboard = copy_subgraph(tree, {}, {"start"})
    mapping = paste_subgraph(tree, {}, clipboard)
    copied = tree.nodes[mapping["start"]].choices[0]
    assert copied.condition == "gold >= 3 and not has_key"
    assert copied.effects == ["gold -= 3", "has_key = true"]


# -- export -----------------------------------------------------------------------

def test_export_qa_and_localisation_shapes():
    qa = json.loads(export_tree(make_tree(), "qa").text)
    assert qa["entries"][0] == {"id": "start", "speaker": "Trader",
                                "text": "Buy?", "context": "node start"}
    assert any(e["id"] == "start__choice_1" for e in qa["entries"])

    loc = json.loads(export_tree(make_tree(), "localisation").text)
    assert loc["metadata"]["title"] == "Shop"
    line = loc["lines"][0]
    assert line["original_text"] == "Buy?" and line["status"] == "untranslated"


def test_export_yarn_and_ink_carry_logic():
    yarn = export_tree(make_tree(), "yarn").text
    assert "<<declare $gold = 5>>" in yarn
    assert "-> Buy key <<if $gold >= 3 and not $has_key>>" in yarn
    assert "<<set $gold to $gold - (3)>>" in yarn
    assert "<<jump end>>" in yarn

    ink = export_tree(make_tree(), "ink").text
    assert "VAR gold = 5" in ink
    assert "+ { gold >= 3 and not has_key } [Buy key]" in ink
    assert "~ gold = gold - (3)" in ink
    assert "-> END" in ink


def test_export_scripts_refuse_broken_tree_but_qa_does_not():
    tree = make_tree()
    tree.nodes["start"].choices[0].next_node_id = "missing"
    with pytest.raises(ExportError):
        export_tree(tree, "yarn")
    assert export_tree(tree, "qa").text  # line list still works


def test_export_renames_bad_ids_with_warning():
    tree = make_tree()
    tree.nodes["start"].choices[2].next_node_id = "end"
    tree.add_node(DialogueNode("odd-id!", "S", "Hi", is_ending=True))
    result = export_tree(tree, "ink")
    assert "=== odd_id_ ===" in result.text
    assert any("renamed" in w for w in result.warnings)


def test_export_cli(tmp_path, capsys):
    source = tmp_path / "story.json"
    source.write_text(json.dumps(tree_to_dict(make_tree())), encoding="utf-8")
    out = tmp_path / "story.yarn"
    assert export_main([str(source), "--format", "yarn", "-o", str(out)]) == 0
    assert "title: start" in out.read_text(encoding="utf-8")
    # refuses to overwrite without --force
    assert export_main([str(source), "--format", "yarn", "-o", str(out)]) == 2
    assert export_main([str(source), "--format", "yarn", "-o", str(out),
                        "--force"]) == 0
    assert export_main([str(tmp_path / "nope.json"), "--format", "qa"]) == 2
    assert export_main([str(source), "--format", "qa"]) == 0
    assert '"entries"' in capsys.readouterr().out


@pytest.mark.gui
def test_gui_variables_export_and_playtest(tmp_path):
    import os
    if not os.environ.get("DISPLAY"):
        if os.environ.get("DTV_REQUIRE_GUI"):
            raise RuntimeError("DTV_REQUIRE_GUI=1 but no DISPLAY")
        pytest.skip("no display (run under Xvfb)")
    import ui.main_window as editor

    window = editor.main(start_mainloop=False)
    try:
        window.update()
        assert editor._ui_actions["apply_variables_text"]("gold = 5\nhas_key = false")
        assert editor.tree.variables == {"gold": 5, "has_key": False}
        out = tmp_path / "story.yarn"
        assert editor._ui_actions["export_to"]("yarn", str(out))
        assert "<<declare $gold = 5>>" in out.read_text(encoding="utf-8")
        editor._ui_actions["open_playtest"]()
        state = editor._ui_actions["playtest_state"]()
        assert state["state"] == {"gold": 5, "has_key": False}
    finally:
        window.destroy()
