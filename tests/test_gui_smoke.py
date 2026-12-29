"""GUI smoke test: needs a display (CI runs it under Xvfb).

Marked ``gui`` so headless runs can deselect it: ``pytest -m "not gui"``.
Also runnable with unittest; it skips itself without a display.
"""

import os
import tempfile
import unittest
from pathlib import Path

try:
    import pytest
except ImportError:  # unittest-only environment
    pytest = None


def _gui_mark(cls):
    if pytest is not None:
        return pytest.mark.gui(cls)
    return cls


@_gui_mark
@unittest.skipUnless(
    os.environ.get("DISPLAY") or os.environ.get("DTV_REQUIRE_GUI"),
    "no display (run under Xvfb)")
class TestGuiSmoke(unittest.TestCase):
    def test_add_delete_undo_rename_undo_and_save(self):
        if not os.environ.get("DISPLAY"):
            self.fail("DTV_REQUIRE_GUI=1 but no DISPLAY")
        from core.dialogue_tree import load_dialogue_from_json, save_dialogue_to_json
        import ui.main_window as editor

        window = editor.main(start_mainloop=False)
        try:
            window.update()
            actions = editor._ui_actions
            before = set(editor.tree.nodes)
            self.assertTrue(before)

            actions["add_node"]()
            new_ids = set(editor.tree.nodes) - before
            self.assertEqual(len(new_ids), 1)
            new_id = new_ids.pop()

            # Regression: undo after delete used to crash (setattr on dict).
            actions["set_selected"](new_id)
            actions["delete_node"]()
            self.assertNotIn(new_id, editor.tree.nodes)
            actions["undo"]()
            self.assertIn(new_id, editor.tree.nodes)
            self.assertIsNone(editor.selected_node_id)

            # Regression: undo after rename used to crash the same way.
            actions["set_selected"](new_id)
            self.assertEqual(actions["rename_node_id"](new_id, "renamed_node"),
                             "renamed_node")
            actions["undo"]()
            self.assertIn(new_id, editor.tree.nodes)
            self.assertNotIn("renamed_node", editor.tree.nodes)
            actions["redo"]()
            self.assertIn("renamed_node", editor.tree.nodes)

            # Editor state saves through core and reloads identically.
            editor.tree.positions = {
                nid: dict(p) for nid, p in editor.node_positions.items()
                if nid in editor.tree.nodes
            }
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "saved.json"
                save_dialogue_to_json(editor.tree, path)
                loaded = load_dialogue_from_json(path)
                self.assertEqual(set(loaded.nodes), set(editor.tree.nodes))
            window.update()
        finally:
            window.destroy()


if __name__ == "__main__":
    unittest.main()
