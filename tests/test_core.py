import json
import tempfile
import unittest
from pathlib import Path

from core.dialogue_tree import (
    Choice,
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    load_dialogue_from_json,
    save_dialogue_to_json,
    tree_from_dict,
    tree_to_dict,
)


def sample_tree():
    tree = DialogueTree(title="Village Request")
    tree.add_node(DialogueNode("start", "Villager", "Help us, Геральт!",
                               [Choice("Yes", "end"), Choice("No", "end")]))
    tree.add_node(DialogueNode("end", "Hero", "Done.", is_ending=True))
    tree.set_start("start")
    tree.positions = {"start": {"x1": 0, "y1": 0, "x2": 200, "y2": 108}}
    return tree


class TestRoundTrip(unittest.TestCase):
    def test_dict_round_trip(self):
        tree = sample_tree()
        restored = tree_from_dict(tree_to_dict(tree))
        self.assertEqual(tree_to_dict(restored), tree_to_dict(tree))
        self.assertEqual(restored.nodes["start"].choices[0].next_node_id, "end")
        self.assertTrue(restored.nodes["end"].is_ending)
        self.assertEqual(restored.positions["start"]["x2"], 200.0)

    def test_file_round_trip_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "dialogue.json"
            save_dialogue_to_json(sample_tree(), path)
            loaded = load_dialogue_from_json(path)
            self.assertIn("Геральт", loaded.nodes["start"].text)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], 2)
            self.assertIn("node_id", data["nodes"][0])
            self.assertNotIn("id", data["nodes"][0])

    def test_to_dict_does_not_share_choices(self):
        node = DialogueNode("a", "S", "T", [Choice("go", "b")])
        data = node.to_dict()
        data["choices"].append({"text": "x", "next_node_id": "y"})
        self.assertEqual(len(node.choices), 1)

    def test_empty_tree_round_trip(self):
        restored = tree_from_dict(tree_to_dict(DialogueTree(title="Empty")))
        self.assertEqual(restored.nodes, {})
        self.assertIsNone(restored.start_node_id)


class TestLegacyMigration(unittest.TestCase):
    LEGACY = {
        "title": "Old",
        "start_node_id": "a",
        "positions": {"a": {"x1": 1, "y1": 2, "x2": 201, "y2": 110}},
        "nodes": [
            {"id": "a", "speaker": "S", "text": "Hi",
             "choices": [{"text": "go", "next_node_id": "b"}]},
            {"id": "b", "speaker": "S", "text": "Bye", "choices": []},
        ],
    }

    def test_legacy_id_and_positions_migrate(self):
        tree = tree_from_dict(self.LEGACY)
        self.assertEqual(set(tree.nodes), {"a", "b"})
        self.assertEqual(tree.positions["a"]["x1"], 1.0)
        saved = tree_to_dict(tree)
        self.assertEqual(saved["nodes"][0]["node_id"], "a")
        self.assertIn("layout", saved)
        self.assertNotIn("positions", saved)

    def test_conflicting_id_and_node_id_rejected(self):
        data = json.loads(json.dumps(self.LEGACY))
        data["nodes"][0]["node_id"] = "other"
        with self.assertRaises(DialogueFormatError):
            tree_from_dict(data)


class TestStrictLoading(unittest.TestCase):
    def base(self):
        return {
            "title": "T", "start_node_id": "a",
            "nodes": [{"node_id": "a", "speaker": "S", "text": "Hi", "choices": []}],
        }

    def test_duplicate_id_is_error_naming_id(self):
        data = self.base()
        data["nodes"].append(dict(data["nodes"][0]))
        with self.assertRaisesRegex(DialogueFormatError, "duplicate node_id 'a'"):
            tree_from_dict(data)

    def test_add_node_duplicate_is_error(self):
        tree = sample_tree()
        with self.assertRaises(DialogueFormatError):
            tree.add_node(DialogueNode("start"))

    def test_missing_start(self):
        data = self.base(); data["start_node_id"] = "ghost"
        with self.assertRaisesRegex(DialogueFormatError, "start_node_id"):
            tree_from_dict(data)

    def test_nodes_not_list(self):
        data = self.base(); data["nodes"] = {"a": {}}
        with self.assertRaisesRegex(DialogueFormatError, "nodes must be a list"):
            tree_from_dict(data)

    def test_node_not_object_no_partial_load(self):
        data = self.base(); data["nodes"].append(123)
        with self.assertRaisesRegex(DialogueFormatError, r"nodes\[1\]"):
            tree_from_dict(data)

    def test_choice_without_target(self):
        data = self.base()
        data["nodes"][0]["choices"] = [{"text": "go"}]
        with self.assertRaisesRegex(DialogueFormatError, "next_node_id is required"):
            tree_from_dict(data)

    def test_wrong_types(self):
        for mutate in (
            lambda d: d["nodes"][0].update(speaker=42),
            lambda d: d["nodes"][0].update(is_ending="yes"),
            lambda d: d.update(schema_version=99),
            lambda d: d.update(title=None),
        ):
            data = self.base(); mutate(data)
            with self.assertRaises(DialogueFormatError):
                tree_from_dict(data)

    def test_broken_link_still_loads(self):
        data = self.base()
        data["nodes"][0]["choices"] = [{"text": "go", "next_node_id": "nowhere"}]
        tree = tree_from_dict(data)  # editor must open it to fix it
        self.assertEqual(tree.nodes["a"].choices[0].next_node_id, "nowhere")

    def test_invalid_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(DialogueFormatError, "invalid JSON"):
                load_dialogue_from_json(path)

    def test_missing_file_raises_oserror(self):
        with self.assertRaises(FileNotFoundError):
            load_dialogue_from_json("/nonexistent/dialogue.json")

    def test_v1_position_for_unknown_node_rejected(self):
        data = self.base()
        data["layout"] = {"positions": {"ghost": {"x1": 0, "y1": 0, "x2": 1, "y2": 1}}}
        with self.assertRaisesRegex(DialogueFormatError, "unknown node"):
            tree_from_dict(data)


if __name__ == "__main__":
    unittest.main()
