"""Stage 11: Yarn/Ink import, edge routing, large example."""

import time
from pathlib import Path

import pytest

from core.dialogue_tree import load_dialogue_from_json
from core.exporter import export_ink, export_yarn
from core.importer import ImportFailure, import_ink, import_script, import_yarn
from core.routing import label_point, route_edge, route_hits
from core.validation import validate_tree

ROOT = Path(__file__).resolve().parent.parent


def _shape(tree):
    return {
        nid: (n.speaker, n.text, n.is_ending,
              [(c.text, c.next_node_id, c.condition, tuple(c.effects))
               for c in n.choices])
        for nid, n in tree.nodes.items()
    }


@pytest.mark.parametrize("exporter,importer", [(export_yarn, import_yarn),
                                               (export_ink, import_ink)])
def test_round_trip_example(exporter, importer):
    original = load_dialogue_from_json(ROOT / "data" / "example_dialogue.json")
    result = importer(exporter(original).text)
    assert _shape(result.tree) == _shape(original)
    assert result.tree.variables == original.variables
    assert result.tree.start_node_id == original.start_node_id


def test_import_handwritten_yarn():
    result = import_yarn(
        "title: Start\n---\n<<declare $gold = 5>>\nMira: Take this.\n"
        "-> Thanks <<if $gold >= 3>>\n    <<set $gold to $gold - (3)>>\n"
        "    <<jump End>>\n===\n\ntitle: End\n---\nMira: Go well.\n<<stop>>\n===\n")
    tree = result.tree
    assert tree.variables == {"gold": 5}
    choice = tree.nodes["Start"].choices[0]
    assert (choice.condition, choice.effects, choice.next_node_id) == (
        "gold >= 3", ["gold -= 3"], "End")
    assert tree.nodes["End"].is_ending


def test_import_handwritten_ink():
    result = import_ink(
        "VAR gold = 5\n\n-> Start\n\n=== Start ===\nMira: Take this.\n"
        "+ { gold >= 3 } [Thanks]\n    ~ gold = gold - 3\n    -> End\n\n"
        "=== End ===\nMira: Go well.\n-> END\n")
    tree = result.tree
    assert tree.start_node_id == "Start"
    assert tree.nodes["Start"].choices[0].effects == ["gold -= 3"]


def test_import_refuses_unsupported_constructs():
    with pytest.raises(ImportFailure, match="unsupported Yarn command"):
        import_yarn("title: A\n---\n<<wait 2>>\n===\n")
    with pytest.raises(ImportFailure, match="unsupported Ink construct"):
        import_ink("=== A ===\n* [Once only]\n    -> END\n")
    with pytest.raises(ImportFailure, match="unknown format"):
        import_script("x", "twine")


def test_import_undefined_target_refused():
    with pytest.raises(ImportFailure, match="undefined node"):
        import_ink("-> A\n\n=== A ===\nHi.\n+ [Go]\n    -> Missing\n")


def _box(x, y, w=200, h=108):
    return {"x1": x, "y1": y, "x2": x + w, "y2": y + h}


def test_routing_avoids_obstacle_between_cards():
    source, target = _box(0, 0), _box(600, 400)
    obstacle = _box(300, 200)  # sits on the old midpoint elbow (y=254)
    old = [(100, 108), (100, 254), (700, 254), (700, 400)]
    assert route_hits(old, [obstacle]) >= 1
    points = route_edge(source, target, [obstacle])
    assert route_hits(points, [obstacle]) == 0
    assert points[0][1] == 108 and points[-1][1] == 400


def test_routing_ports_fan_out_and_label_point():
    source, target = _box(0, 0), _box(0, 400)
    left = route_edge(source, target, [], source_port=-28)
    right = route_edge(source, target, [], source_port=28)
    assert left[0][0] < right[0][0]
    lx, ly = label_point(route_edge(source, _box(600, 400), []))
    assert 100 < lx < 700 and ly == 254


def test_routing_is_fast_with_local_obstacles():
    source, target = _box(0, 0), _box(1200, 800)
    obstacles = [_box(240 * (i % 6), 160 * (i // 6)) for i in range(36)]
    start = time.perf_counter()
    for _ in range(2000):
        route_edge(source, target, obstacles)
    assert time.perf_counter() - start < 2.0


def test_large_example_is_valid_and_large():
    tree = load_dialogue_from_json(ROOT / "data" / "large_example_dialogue.json")
    assert len(tree.nodes) == 600
    assert tree.variables == {"trust": 0, "gold": 12, "has_lantern": False}
    assert len(tree.positions) == 600
    assert validate_tree(tree) == []
    endings = sum(1 for n in tree.nodes.values() if n.is_ending)
    assert endings >= 10
