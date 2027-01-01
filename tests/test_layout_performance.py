"""Stage 9: overlap-free layout, culling helpers and the synthetic tree."""

import itertools

import pytest

from core.dialogue_tree import Choice, DialogueNode, DialogueTree, tree_from_dict, tree_to_dict
from core.layout import (
    MIN_PER_ROW,
    NODE_H,
    NODE_W,
    Occupancy,
    compute_positions,
    free_spot,
    separate_group,
)
from core.synthetic import synthetic_tree
from core.validation import validate_tree
from core.viewport import (
    contains,
    detail_level,
    edge_visible,
    grid_step,
    view_rect,
    visible_nodes,
)


def box(x, y):
    return {"x1": x, "y1": y, "x2": x + NODE_W, "y2": y + NODE_H}


def overlapping(positions):
    return [(a, b) for (a, p), (b, q) in itertools.combinations(positions.items(), 2)
            if p["x1"] < q["x2"] and q["x1"] < p["x2"] and p["y1"] < q["y2"] and q["y1"] < p["y2"]]


def star(children):
    tree = DialogueTree()
    tree.add_node(DialogueNode("root", choices=[Choice("x", f"c{i}") for i in range(children)]))
    for i in range(children):
        tree.add_node(DialogueNode(f"c{i}", is_ending=True))
    tree.set_start("root")
    return tree


@pytest.mark.parametrize("seed, size, branching", [(0, 1, 3), (1, 60, 2), (2, 400, 3), (3, 400, 40)])
def test_layout_places_every_node_without_overlap(seed, size, branching):
    tree = synthetic_tree(size, seed, branching)
    positions = compute_positions(tree, 1000)
    assert set(positions) == set(tree.nodes)
    assert overlapping(positions) == []
    assert compute_positions(tree, 1000) == positions  # deterministic


def test_wide_layer_wraps_into_rows_that_share_one_span():
    positions = compute_positions(star(100), 1000)
    rows = {}
    for nid, pos in positions.items():
        if nid != "root":
            rows.setdefault(pos["y1"], []).append(pos["x1"])
    assert len(rows) > 1 and max(map(len, rows.values())) <= MIN_PER_ROW
    spans = [(min(xs), max(xs)) for xs in rows.values()]
    assert max(a for a, _ in spans) - min(a for a, _ in spans) <= 2 * (NODE_W + 40)
    assert overlapping(positions) == []


def test_children_are_centred_under_their_parent():
    positions = compute_positions(star(4), 1000)
    middle = sum(positions[f"c{i}"]["x1"] for i in range(4)) / 4
    assert middle == pytest.approx(positions["root"]["x1"])


def test_ordering_avoids_an_obvious_crossing():
    tree = DialogueTree()
    tree.add_node(DialogueNode("r", choices=[Choice("", "a"), Choice("", "b")]))
    tree.add_node(DialogueNode("a", choices=[Choice("", "a1")]))
    tree.add_node(DialogueNode("b", choices=[Choice("", "b1")]))
    tree.add_node(DialogueNode("a1"))
    tree.add_node(DialogueNode("b1"))
    tree.set_start("r")
    p = compute_positions(tree, 1000)
    assert (p["a"]["x1"] < p["b"]["x1"]) == (p["a1"]["x1"] < p["b1"]["x1"])


def test_saved_positions_win_and_new_nodes_move_aside():
    tree = star(3)
    automatic = compute_positions(tree, 1000)
    tree.positions = {"root": dict(automatic["c0"])}  # the user put the root where c0 goes
    result = compute_positions(tree, 1000)
    assert result["root"] == automatic["c0"]
    assert overlapping(result) == []


def test_free_spot_and_group_separation():
    positions = {"a": box(0, 0)}
    assert free_spot(positions, 1000, 1000) == box(1000, 1000)
    moved = free_spot(positions, 0, 0)
    assert moved != box(0, 0) and overlapping({**positions, "n": moved}) == []
    positions.update(b=box(40, 40), c=box(300, 40))
    separate_group(positions, ["b", "c"])
    assert overlapping(positions) == [] and positions["c"]["x1"] - positions["b"]["x1"] == 260


def test_free_spot_works_in_a_crowded_area():
    taken = Occupancy()
    positions = {}
    for i in range(200):
        positions[str(i)] = taken.free_spot(0, 0)
        taken.add(positions[str(i)])
    assert overlapping(positions) == []


def test_view_culling():
    rect = view_rect(800, 600, -1000, 0, 2.0)
    assert rect == (500, 0, 900, 300)
    assert contains(view_rect(800, 600, -1000, 0, 2.0, margin=0.5), rect)
    positions = {"in": box(600, 50), "left": box(0, 50), "edge": box(330, 50)}
    assert visible_nodes(positions, rect) == ["in", "edge"]
    # an edge crossing the view is drawn even when both ends are outside
    assert edge_visible(box(0, 0), box(2000, 400), rect)
    assert not edge_visible(box(0, 0), box(0, 400), rect)


def test_level_of_detail_and_grid():
    assert [detail_level(s) for s in (1.0, 0.55, 0.4, 0.3, 0.1)] == [
        "full", "full", "simple", "simple", "box"]
    assert grid_step(1.0) == 32
    assert 16 <= grid_step(0.02) < 32


def test_synthetic_tree_is_valid_schema_v2():
    tree = synthetic_tree(300)
    assert tree_from_dict(tree_to_dict(tree)) == tree and tree.variables
    assert not [i for i in validate_tree(tree) if i.severity in ("error", "warning")]
    assert synthetic_tree(300) == tree
    with pytest.raises(ValueError):
        synthetic_tree(0)
