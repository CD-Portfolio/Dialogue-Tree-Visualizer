"""Theme presets, custom colours and persistence (core.theme + GUI apply)."""

import json
import os
import unittest

import pytest

from core import theme


def test_every_preset_is_complete_and_valid():
    assert theme.DEFAULT_PRESET in theme.PRESETS
    for name, palette in theme.PRESETS.items():
        assert set(palette) == set(theme.PALETTE_KEYS), name
        for key, value in palette.items():
            assert theme.normalize_color(value) == value, (name, key, value)


def test_default_preset_is_dark_burgundy_unchanged():
    palette = theme.resolve_palette()
    assert palette["sky"] == "#17181d"
    assert palette["blood_dim"] == "#a63d57"
    assert palette == theme.PRESETS["Dark Burgundy"]


def test_unknown_preset_falls_back_to_default():
    assert theme.resolve_palette("No Such Theme") == theme.resolve_palette()


def test_normalize_color():
    assert theme.normalize_color("#ABC") == "#aabbcc"
    assert theme.normalize_color(" #A63D57 ") == "#a63d57"
    assert theme.normalize_color("red") is None
    assert theme.normalize_color("#12345") is None
    assert theme.normalize_color(None) is None
    assert theme.normalize_color(123456) is None


def test_custom_roles_apply_and_derive_shades():
    palette = theme.resolve_palette(
        "Dark Burgundy", {"accent": "#2266cc", "canvas": "#101820"})
    assert palette["blood_dim"] == "#2266cc"
    assert palette["sky"] == "#101820"
    # Derived entries move with the role instead of staying burgundy.
    assert palette["blood"] != theme.PRESETS["Dark Burgundy"]["blood"]
    assert palette["blood_faint"] != theme.PRESETS["Dark Burgundy"]["blood_faint"]
    assert palette["grid"] != theme.PRESETS["Dark Burgundy"]["grid"]
    assert set(palette) == set(theme.PALETTE_KEYS)


def test_invalid_custom_colours_are_ignored():
    palette = theme.resolve_palette(
        "Light", {"accent": "not-a-colour", "bogus-role": "#000000",
                  "text": "#111111"})
    assert palette["blood_dim"] == theme.PRESETS["Light"]["blood_dim"]
    assert palette["text"] == "#111111"
    assert palette["panel_fg"] == "#111111"


def test_persistence_round_trip(tmp_path):
    path = tmp_path / "cfg" / "theme.json"
    theme.save_theme("Dark Blue", {"accent": "#FF8800"}, path)
    preset, custom = theme.load_theme(path)
    assert preset == "Dark Blue"
    assert custom == {"accent": "#ff8800"}
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"preset": "Dark Blue", "custom": {"accent": "#ff8800"}}


def test_missing_and_corrupt_config_fall_back(tmp_path):
    assert theme.load_theme(tmp_path / "nope.json") == (theme.DEFAULT_PRESET, {})
    bad = tmp_path / "theme.json"
    bad.write_text("{not json", encoding="utf-8")
    assert theme.load_theme(bad) == (theme.DEFAULT_PRESET, {})
    bad.write_text(json.dumps(["a", "list"]), encoding="utf-8")
    assert theme.load_theme(bad) == (theme.DEFAULT_PRESET, {})
    bad.write_text(json.dumps({"preset": "Nope", "custom": {"accent": "x"}}),
                   encoding="utf-8")
    assert theme.load_theme(bad) == (theme.DEFAULT_PRESET, {})


def test_default_config_path_is_per_user_not_repo(monkeypatch, tmp_path):
    monkeypatch.delenv("DTV_THEME_CONFIG", raising=False)
    path = theme.default_config_path()
    assert path.endswith("theme.json")
    assert "dialogue-tree-stage" not in path
    monkeypatch.setenv("DTV_THEME_CONFIG", str(tmp_path / "t.json"))
    assert theme.default_config_path() == str(tmp_path / "t.json")


@pytest.mark.gui
@unittest.skipUnless(os.environ.get("DISPLAY"), "no display (run under Xvfb)")
class TestThemeGui(unittest.TestCase):
    def test_apply_preset_and_custom_live_and_persist(self):
        import ui.main_window as editor

        config = os.environ["DTV_THEME_CONFIG"]
        window = editor.main(start_mainloop=False)
        try:
            window.update()
            actions = editor._ui_actions
            actions["apply_theme"](preset="Light", custom={})
            window.update()
            self.assertEqual(editor.C["sky"], theme.PRESETS["Light"]["sky"])
            self.assertEqual(editor.canvas.cget("bg"),
                             theme.PRESETS["Light"]["sky"])
            actions["apply_theme"](custom={"accent": "#2266cc"})
            window.update()
            self.assertEqual(editor.C["blood_dim"], "#2266cc")
            self.assertEqual(actions["get_theme"](),
                             {"preset": "Light", "custom": {"accent": "#2266cc"}})
            preset, custom = theme.load_theme(config)
            self.assertEqual((preset, custom),
                             ("Light", {"accent": "#2266cc"}))
            actions["open_theme"]()
            window.update()
            self.assertTrue(editor._theme_win.winfo_exists())
            editor._theme_win.destroy()
            actions["apply_theme"](preset=theme.DEFAULT_PRESET, custom={})
            window.update()
            self.assertEqual(editor.C["sky"], "#17181d")
        finally:
            window.destroy()
