"""Merged stage 9: grid index culling and group separation placement."""

import itertools

from core.dialogue_tree import Choice, DialogueNode, DialogueTree
from core.layout import NODE_H, NODE_W, compute_positions, separate_group
from core.synthetic import synthetic_tree
from core.viewport import GridIndex, visible_node_ids, visible_nodes


def box(x, y):
    return {"x1": x, "y1": y, "x2": x + NODE_W, "y2": y + NODE_H}


def overlapping(positions):
    return [(a, b) for (a, p), (b, q) in itertools.combinations(positions.items(), 2)
            if p["x1"] < q["x2"] and q["x1"] < p["x2"]
            and p["y1"] < q["y2"] and q["y1"] < p["y2"]]


def test_grid_index_matches_linear_scan():
    positions = compute_positions(synthetic_tree(2000), canvas_width=1600)
    index = GridIndex(positions)
    assert len(index) == 2000
    root = positions["node_00000"]
    for rect in [(0, 0, 1600, 900),
                 (root["x1"] - 800, 0, root["x1"] + 800, 1200),
                 (-10 ** 6, -10 ** 6, 10 ** 6, 10 ** 6),
                 (10 ** 7, 10 ** 7, 10 ** 7 + 100, 10 ** 7 + 100)]:
        assert index.query(rect, margin=240) == visible_node_ids(positions, rect, margin=240)


def test_grid_index_empty_and_negative_coordinates():
    assert GridIndex({}).query((0, 0, 100, 100)) == []
    pos = {"a": box(-900, -900), "b": box(5000, 5000)}
    assert GridIndex(pos).query((-1000, -1000, 0, 0)) == ["a"]
    # pad semantics match visible_nodes
    assert GridIndex(pos).query((-650, -900, -600, -800), margin=10) == \
        visible_nodes(pos, (-650, -900, -600, -800))


def test_grid_index_keeps_insertion_order():
    positions = {f"n{i}": box(i * 10, 0) for i in range(50)}
    assert GridIndex(positions).query((-100, -100, 2000, 500)) == list(positions)


def test_separate_group_prefers_nearest_free_spot():
    # Right side is crowded for several steps; the left is free, so the
    # group should move left one step instead of far to the right.
    positions = {"a": box(0, 0), "b": box(40, 40)}
    for i in range(1, 6):
        positions[f"r{i}"] = box(i * (NODE_W + 20), 40)
    separate_group(positions, ["b"])
    assert overlapping(positions) == []
    assert positions["b"]["x1"] < 0


def test_separate_group_keeps_shape_and_falls_back_to_next_row():
    positions = {"a": box(0, 0), "b": box(40, 40), "c": box(300, 40)}
    separate_group(positions, ["b", "c"])
    assert overlapping(positions) == []
    assert positions["c"]["x1"] - positions["b"]["x1"] == 260
    assert positions["c"]["y1"] == positions["b"]["y1"]


def test_chain_stays_vertical_and_centred():
    tree = DialogueTree(title="chain")
    for i in range(50):
        choices = [Choice("go", f"n{i + 1}")] if i < 49 else []
        tree.add_node(DialogueNode(f"n{i}", "S", "T", choices, is_ending=not choices))
    tree.start_node_id = "n0"
    positions = compute_positions(tree, canvas_width=1600)
    assert len({round(p["x1"], 3) for p in positions.values()}) == 1


def test_barycentre_orders_children_under_parents():
    tree = DialogueTree(title="cross")
    for nid, targets in [("a", ["b", "c"]), ("b", ["y"]), ("c", ["x"]),
                         ("x", []), ("y", [])]:
        tree.add_node(DialogueNode(
            nid, "S", "T", [Choice("go", t) for t in targets], is_ending=not targets))
    tree.start_node_id = "a"
    pos = compute_positions(tree, canvas_width=1600)
    assert (pos["b"]["x1"] < pos["c"]["x1"]) == (pos["y"]["x1"] < pos["x"]["x1"])


def test_wide_tree_layout_stays_compact():
    positions = compute_positions(synthetic_tree(5000), canvas_width=1600)
    width = max(p["x2"] for p in positions.values()) - min(p["x1"] for p in positions.values())
    # Wrapped layers: nowhere near one row of thousands of cards.
    assert width < 60_000
    assert overlapping(positions) == []
