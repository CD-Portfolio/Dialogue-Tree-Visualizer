import unittest

from core.dialogue_tree import Choice, DialogueNode, DialogueTree
from core.layout import MIN_GAP, compute_layout, compute_positions


def make_tree(edges, start="a"):
    ids = {start}
    for src, dst in edges:
        ids.update((src, dst))
    tree = DialogueTree(title="T")
    for nid in ids:
        choices = [Choice("go", dst) for src, dst in edges if src == nid]
        tree.add_node(DialogueNode(nid, "S", "T", choices, is_ending=not choices))
    tree.start_node_id = start
    return tree


class TestLayout(unittest.TestCase):
    def test_chain_levels(self):
        levels, order = compute_layout(make_tree([("a", "b"), ("b", "c")]))
        self.assertEqual(levels, {"a": 0, "b": 1, "c": 2})
        self.assertEqual(order[2], ["c"])

    def test_diamond_merge(self):
        tree = make_tree([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])
        levels, _ = compute_layout(tree)
        self.assertEqual(levels["d"], 2)

    def test_orphans_share_one_level(self):
        tree = make_tree([("a", "b")])
        for nid in ("x", "y", "z"):
            tree.add_node(DialogueNode(nid, "S", "T", is_ending=True))
        levels, order = compute_layout(tree)
        self.assertEqual({levels[n] for n in ("x", "y", "z")}, {2})
        self.assertEqual(sorted(order[2]), ["x", "y", "z"])

    def test_missing_start_still_lays_out_all_nodes(self):
        tree = make_tree([("a", "b")])
        tree.start_node_id = "ghost"
        levels, order = compute_layout(tree)
        self.assertEqual(set(levels), {"a", "b"})
        self.assertEqual(sorted(order[0]), ["a", "b"])

    def test_wide_level_does_not_overlap(self):
        edges = [("a", f"n{i}") for i in range(10)]
        positions = compute_positions(make_tree(edges), canvas_width=1060)
        xs = sorted(positions[f"n{i}"]["x1"] for i in range(10))
        for left, right in zip(xs, xs[1:]):
            self.assertGreaterEqual(right - left, 200 + MIN_GAP)

    def test_saved_positions_win(self):
        tree = make_tree([("a", "b")])
        tree.positions = {"b": {"x1": 5, "y1": 6, "x2": 205, "y2": 114}}
        positions = compute_positions(tree, canvas_width=1060)
        self.assertEqual(positions["b"]["x1"], 5)
        self.assertIn("a", positions)


if __name__ == "__main__":
    unittest.main()
