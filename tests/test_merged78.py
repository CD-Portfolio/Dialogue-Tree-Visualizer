"""Merged stage 7-8 edge cases: engine escaping, paste, panel, limits."""

import json
from dataclasses import replace

import pytest

from core.dialogue_tree import (
    Choice,
    DialogueNode,
    DialogueTree,
    save_dialogue_to_json,
    tree_to_dict,
)
from core.editing import copy_subgraph, paste_subgraph
from core.exporter import ExportError, _ink_text, _yarn_text, export_tree
from core.exporter import main as export_main
from core.logic import LogicError, apply_effects, evaluate_condition, names_used
from core.playtest import PlaytestSession
from core.session import PanelError, PanelState, apply_panel

STATE = {"coins": 4, "met": False, "hero": "Ada"}


def inn():
    tree = DialogueTree(title="Inn", variables=dict(STATE))
    tree.add_node(DialogueNode("door", "Inn:keeper", "Rooms #2 {best} [warm] <now>", [
        Choice("Pay [coins]", "room", "coins >= 2 and not met",
               ["coins -= 2", "met = true"]),
        Choice("Ask for Ada", "door", "hero == 'Ada'"),
        Choice("Leave", "street"),
    ]))
    tree.add_node(DialogueNode("room", "", "- quiet", is_ending=True))
    tree.add_node(DialogueNode("street", "", "Bye", is_ending=True))
    tree.set_start("door")
    return tree


# -- expression bounds -------------------------------------------------------

@pytest.mark.parametrize("source", [
    "(" * 80 + "met" + ")" * 80,
    "not " * 80 + "met",
    "-" * 80 + "coins == 4",
    "coins == " + "9" * 40,
    "coins == 1" + " + 1" * 900,
])
def test_hostile_expressions_fail_cleanly(source):
    with pytest.raises(LogicError):
        evaluate_condition(source, STATE)


def test_integer_overflow_is_an_error_not_a_wrap():
    with pytest.raises(LogicError, match="32-bit"):
        apply_effects(["coins += 1"], {"coins": 2**31 - 1})
    with pytest.raises(LogicError, match="32-bit"):
        apply_effects(["coins = coins * coins"], {"coins": 100000})


def test_names_used_ignores_strings_and_keywords():
    assert names_used("coins > 1 and hero == 'met'", ["met = true"]) == {
        "coins", "hero", "met"}


# -- copy/paste and panel ----------------------------------------------------

def test_paste_brings_missing_variables_but_keeps_existing_values():
    clipboard = copy_subgraph(inn(), {}, ["door"])
    target = DialogueTree(variables={"coins": 99})
    paste_subgraph(target, {}, clipboard)
    assert target.variables == {"coins": 99, "met": False, "hero": "Ada"}
    target.nodes["door"].choices[0].effects.append("coins += 1")
    assert inn().nodes["door"].choices[0].effects == ["coins -= 2", "met = true"]


def _panel(tree, node_id):
    node = tree.nodes[node_id]
    return PanelState(node_id, node.speaker, node.text, tuple(
        (c.text, c.next_node_id, c.condition, "; ".join(c.effects))
        for c in node.choices), node.is_ending)


def test_panel_logic_only_row_is_not_silently_dropped():
    tree = inn()
    loaded = _panel(tree, "door")
    rows = loaded.rows + (("", "", "met", ""),)
    with pytest.raises(PanelError, match="no text or target"):
        apply_panel(tree, "door", loaded, replace(loaded, rows=rows))
    assert tree == inn()


def test_panel_untouched_row_keeps_its_exact_spacing():
    tree = inn()
    tree.nodes["door"].choices[0].effects = ["  coins -= 2 "]
    loaded = _panel(tree, "door")
    rows = (loaded.rows[0], ("Ask", "door", "met", "coins += 1"), loaded.rows[2])
    apply_panel(tree, "door", loaded, replace(loaded, rows=rows))
    assert tree.nodes["door"].choices[0].effects == ["  coins -= 2 "]
    assert tree.nodes["door"].choices[1].condition == "met"


def test_playtest_reports_stuck():
    tree = inn()
    tree.nodes["door"].choices = [Choice("Pay", "room", "coins >= 99")]
    session = PlaytestSession(tree)
    assert session.stuck and "coins >= 99" in session.locked_reason(0)


# -- export escaping and engine shapes ---------------------------------------

@pytest.mark.parametrize("text, ink, yarn", [
    ("- rest", "\\- rest", "- rest"),
    ("= rest", "\\= rest", "= rest"),
    ("]] rest", "\\]\\] rest", "]\\] rest"),
    ("=== rest", "\\=== rest", '{"="}== rest'),
    ("/*note*/", "\\/\\*note\\*\\/", "\\/*note*\\/"),
    ("TODO: rest", "\\TODO: rest", "TODO: rest"),
    ("a {0} b", "a \\{0\\} b", "a \\{0\\} b"),
])
def test_engine_escaping(text, ink, yarn):
    assert _ink_text(text) == ink
    assert _yarn_text(text) == yarn


def test_yarn_placeholder_collision_is_refused():
    with pytest.raises(ExportError, match="cannot also contain"):
        _yarn_text("=== {0}")


def test_scripts_escape_text_and_use_engine_syntax():
    yarn = export_tree(inn(), "yarn").text
    assert "Inn\\:keeper: Rooms \\#2 \\{best\\} \\[warm\\] \\<now\\>" in yarn
    assert "-> Pay \\[coins\\] <<if $coins >= 2 and not $met>>" in yarn
    assert "<<set $coins to $coins - (2)>>" in yarn
    ink = export_tree(inn(), "ink").text
    assert "+ { coins >= 2 and not met } [Pay \\[coins\\]]" in ink
    assert "~ coins = coins - (2)" in ink
    assert "\\- quiet" in ink


@pytest.mark.parametrize("condition, ink, yarn", [
    ("not met", "{ not met }", "<<if not $met>>"),
    ("(not met) == met", "{ (not met) == met }", "<<if (not $met) == $met>>"),
    ("-coins < 0", "{ (-coins) < 0 }", "<<if (-$coins) < 0>>"),
    ("not (met or true)", "{ not (met or true) }", "<<if not ($met or true)>>"),
    ("coins + 1 * 2 == 6", "{ coins + 1 * 2 == 6 }", "<<if $coins + 1 * 2 == 6>>"),
])
def test_script_expression_rendering(condition, ink, yarn):
    tree = inn()
    tree.nodes["door"].choices = [Choice("Go", "room", condition),
                                  Choice("Leave", "street")]
    assert ink in export_tree(tree, "ink").text
    assert yarn in export_tree(tree, "yarn").text


def test_ink_fallback_when_every_choice_is_conditional():
    tree = inn()
    assert "+ -> END" not in export_tree(tree, "ink").text
    tree.nodes["door"].choices = [Choice("Pay", "room", "met")]
    result = export_tree(tree, "ink")
    assert "+ -> END" in result.text
    assert any("fallback" in w for w in result.warnings)
    yarn = export_tree(tree, "yarn")
    assert any("get stuck" in w for w in yarn.warnings)


def test_ending_choices_are_reported_as_omitted():
    tree = inn()
    tree.nodes["room"].choices.append(Choice("Again", "door"))
    for fmt in ("yarn", "ink"):
        assert any("omitted" in w for w in export_tree(tree, fmt).warnings)


@pytest.mark.parametrize("variables", [{"hero": 'A"da'}, {"VAR": 1}, {"door": 1}])
def test_ink_refuses_what_it_cannot_express(variables):
    tree = inn()
    tree.variables.update(variables)
    with pytest.raises(ExportError, match="Ink"):
        export_tree(tree, "ink")


def test_line_list_id_collision_is_refused():
    tree = inn()
    tree.add_node(DialogueNode("door__choice_1", "S", "Clash", is_ending=True))
    for fmt in ("qa", "localisation"):
        with pytest.raises(ExportError, match="not unique"):
            export_tree(tree, fmt)


def test_cli_never_overwrites_its_input(tmp_path):
    source = save_dialogue_to_json(inn(), tmp_path / "inn.json")
    before = source.read_text(encoding="utf-8")
    assert export_main([str(source), "--format", "qa", "-o", str(source),
                        "--force"]) == 2
    assert source.read_text(encoding="utf-8") == before
    out = tmp_path / "inn.yarn"
    assert export_main([str(source), "--format", "yarn", "-o", str(out)]) == 0
    assert not list(tmp_path.glob("*.tmp"))
    assert json.loads(json.dumps(tree_to_dict(inn())))["schema_version"] == 2
