import unittest

from core.dialogue_tree import Choice, DialogueNode, DialogueTree
from core.validation import issues_by_code, validate_tree


def tree_with(nodes, start="a"):
    tree = DialogueTree(title="T")
    for node in nodes:
        tree.add_node(node)
    tree.start_node_id = start
    return tree


class TestValidation(unittest.TestCase):
    def test_healthy_tree_with_ending_has_no_issues(self):
        tree = tree_with([
            DialogueNode("a", "S", "Hi", [Choice("go", "b")]),
            DialogueNode("b", "S", "Bye", is_ending=True),
        ])
        self.assertEqual(validate_tree(tree), [])

    def test_broken_link_reports_node_id_structurally(self):
        tree = tree_with([
            DialogueNode("a]b", "S", "Hi", [Choice("go", "nowhere")]),
        ], start="a]b")
        broken = issues_by_code(validate_tree(tree), "broken_link")
        self.assertEqual(len(broken), 1)
        self.assertEqual(broken[0].node_id, "a]b")  # no string parsing involved
        self.assertEqual(broken[0].severity, "error")

    def test_dead_end_only_when_not_ending(self):
        tree = tree_with([
            DialogueNode("a", "S", "Hi", [Choice("go", "b"), Choice("go2", "c")]),
            DialogueNode("b", "S", "End", is_ending=True),
            DialogueNode("c", "S", "Stuck"),
        ])
        dead = issues_by_code(validate_tree(tree), "dead_end")
        self.assertEqual([i.node_id for i in dead], ["c"])

    def test_unreachable_and_cycle(self):
        tree = tree_with([
            DialogueNode("a", "S", "Hi", [Choice("loop", "b")]),
            DialogueNode("b", "S", "Back", [Choice("again", "a")]),
            DialogueNode("orphan", "S", "Alone", is_ending=True),
        ])
        issues = validate_tree(tree)
        self.assertEqual([i.node_id for i in issues_by_code(issues, "unreachable")],
                         ["orphan"])
        self.assertEqual(issues_by_code(issues, "broken_link"), [])

    def test_self_loop_duplicate_and_empty_fields(self):
        tree = tree_with([
            DialogueNode("a", "", "", [Choice("me", "a"), Choice("me2", "a")]),
        ])
        codes = {i.code for i in validate_tree(tree)}
        self.assertTrue({"self_loop", "duplicate_choice", "empty_speaker", "empty_text"} <= codes)

    def test_missing_start(self):
        tree = tree_with([DialogueNode("a", "S", "Hi", is_ending=True)], start="ghost")
        self.assertEqual(len(issues_by_code(validate_tree(tree), "missing_start")), 1)


if __name__ == "__main__":
    unittest.main()
