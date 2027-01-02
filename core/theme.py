"""Editor themes: presets, manual colour overrides and persistence.

Pure data/logic (no Tkinter) so it is unit-testable headless. A palette is
a dict with exactly :data:`PALETTE_KEYS`; the GUI copies the resolved
palette into its live colour table. Custom colours are stored per *role*
(canvas, panel, card, accent, text, edge, choice) and the remaining
palette entries are derived by mixing, so a hand-picked colour stays
coherent across the whole window instead of changing one widget.
"""

import json
import os
import re
import sys

PALETTE_KEYS = (
    "panel", "panel_fg", "section", "row", "array", "choice_idx",
    "blood", "blood_dim", "blood_pale", "blood_faint", "plum_pale",
    "gold", "gold_pale", "sky", "sky_light", "sky_dark", "wire",
    "wire_dim", "text", "text_dim", "text_muted", "text_mono",
    "text_italic", "border_mid", "border_dark", "grid",
)

DEFAULT_PRESET = "Dark Burgundy"

PRESETS = {
    # The stage-10 dark professional theme, unchanged; still the default.
    "Dark Burgundy": {
        "panel": "#1e1f24", "panel_fg": "#ece7dd", "section": "#26282f",
        "row": "#23252b", "array": "#202228", "choice_idx": "#4a2430",
        "blood": "#cf5f7c", "blood_dim": "#a63d57", "blood_pale": "#e8a3b2",
        "blood_faint": "#3a222b", "plum_pale": "#c97b8c", "gold": "#d9a441",
        "gold_pale": "#e8c07a", "sky": "#17181d", "sky_light": "#262931",
        "sky_dark": "#3a3f4c", "wire": "#8a93a6", "wire_dim": "#565e70",
        "text": "#ece7dd", "text_dim": "#a8a29a", "text_muted": "#7d7a74",
        "text_mono": "#e08a9b", "text_italic": "#d8d2c6",
        "border_mid": "#3d3f47", "border_dark": "#2e3038", "grid": "#22242c",
    },
    "Light": {
        "panel": "#f4f1ea", "panel_fg": "#26221c", "section": "#e9e2d4",
        "row": "#efe9dc", "array": "#e6dfd0", "choice_idx": "#e3cdb4",
        "blood": "#8c2f45", "blood_dim": "#a63d57", "blood_pale": "#7a2438",
        "blood_faint": "#ecd9dc", "plum_pale": "#96505f", "gold": "#8a5f0e",
        "gold_pale": "#7d5608", "sky": "#faf8f2", "sky_light": "#ffffff",
        "sky_dark": "#d8d2c4", "wire": "#5f6672", "wire_dim": "#9aa0aa",
        "text": "#26221c", "text_dim": "#5c554a", "text_muted": "#857c6e",
        "text_mono": "#93354d", "text_italic": "#3d372d",
        "border_mid": "#c9c0ae", "border_dark": "#b3a98f", "grid": "#e7e1d3",
    },
    "Dark Blue": {
        "panel": "#161c26", "panel_fg": "#e3eaf4", "section": "#1e2735",
        "row": "#1a222f", "array": "#18202c", "choice_idx": "#24344d",
        "blood": "#5b9bd5", "blood_dim": "#2f6db3", "blood_pale": "#a8cdec",
        "blood_faint": "#1d2c40", "plum_pale": "#7fb0dd", "gold": "#d9a441",
        "gold_pale": "#e8c07a", "sky": "#10151e", "sky_light": "#202a3a",
        "sky_dark": "#2c3e55", "wire": "#8fa3ba", "wire_dim": "#55687e",
        "text": "#e3eaf4", "text_dim": "#a3b1c2", "text_muted": "#76869a",
        "text_mono": "#8fc1ee", "text_italic": "#cdd9e8",
        "border_mid": "#33465e", "border_dark": "#26364a", "grid": "#1a222f",
    },
    "Dark Green": {
        "panel": "#171d18", "panel_fg": "#e6eee2", "section": "#20281f",
        "row": "#1c241c", "array": "#1a211a", "choice_idx": "#2c4429",
        "blood": "#7fb069", "blood_dim": "#4c7a3f", "blood_pale": "#b7d8a8",
        "blood_faint": "#22331f", "plum_pale": "#9cc48a", "gold": "#d9a441",
        "gold_pale": "#e8c07a", "sky": "#121711", "sky_light": "#212b20",
        "sky_dark": "#33422f", "wire": "#93a68d", "wire_dim": "#5d6e58",
        "text": "#e6eee2", "text_dim": "#aab8a2", "text_muted": "#7e8c76",
        "text_mono": "#a9d196", "text_italic": "#d3dfc9",
        "border_mid": "#3a4a38", "border_dark": "#2b382a", "grid": "#1c241c",
    },
    "High Contrast": {
        "panel": "#000000", "panel_fg": "#ffffff", "section": "#111111",
        "row": "#0a0a0a", "array": "#050505", "choice_idx": "#333300",
        "blood": "#ffff00", "blood_dim": "#cc9900", "blood_pale": "#ffff99",
        "blood_faint": "#222200", "plum_pale": "#ffff66", "gold": "#00ffff",
        "gold_pale": "#99ffff", "sky": "#050505", "sky_light": "#161616",
        "sky_dark": "#444444", "wire": "#ffffff", "wire_dim": "#bbbbbb",
        "text": "#ffffff", "text_dim": "#e0e0e0", "text_muted": "#c8c8c8",
        "text_mono": "#ffe600", "text_italic": "#ffffff",
        "border_mid": "#888888", "border_dark": "#666666", "grid": "#222222",
    },
}

# Manual roles shown in the theme dialog: role -> (label, palette key it sets)
CUSTOM_ROLES = {
    "canvas": ("Canvas background", "sky"),
    "panel": ("Panel background", "panel"),
    "card": ("Node card", "sky_light"),
    "accent": ("Node header / accent", "blood_dim"),
    "text": ("Text", "text"),
    "edge": ("Edge / link", "wire"),
    "choice": ("Choice label", "gold"),
}

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def normalize_color(value):
    """Return ``#rrggbb`` lowercase, or None if *value* is not a hex colour."""
    if not isinstance(value, str) or not _HEX_RE.match(value.strip()):
        return None
    digits = value.strip()[1:].lower()
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(color_a, color_b, fraction_b):
    """Blend two hex colours; *fraction_b* of the second one."""
    a, b = _rgb(color_a), _rgb(color_b)
    return "#" + "".join(
        f"{round(a[i] + (b[i] - a[i]) * fraction_b):02x}" for i in range(3))


def validate_custom(custom):
    """Keep only known roles with valid colours, normalized."""
    if not isinstance(custom, dict):
        return {}
    clean = {}
    for role, value in custom.items():
        color = normalize_color(value)
        if role in CUSTOM_ROLES and color:
            clean[role] = color
    return clean


def resolve_palette(preset_name=DEFAULT_PRESET, custom=None):
    """Full palette for a preset plus manual role overrides.

    Unknown presets fall back to the default; invalid custom colours are
    ignored. Derived shades mix toward the (possibly custom) text/panel
    colours, so light and dark hand-picked schemes both stay coherent.
    """
    palette = dict(PRESETS.get(preset_name, PRESETS[DEFAULT_PRESET]))
    custom = validate_custom(custom)
    if not custom:
        return palette
    for role, color in custom.items():
        palette[CUSTOM_ROLES[role][1]] = color
    text, panel = palette["text"], palette["panel"]
    if "text" in custom:
        palette["panel_fg"] = text
        palette["text_dim"] = mix(text, panel, 0.35)
        palette["text_muted"] = mix(text, panel, 0.55)
        palette["text_italic"] = mix(text, panel, 0.12)
    if "panel" in custom:
        palette["section"] = mix(panel, text, 0.07)
        palette["row"] = mix(panel, text, 0.045)
        palette["array"] = mix(panel, text, 0.025)
        palette["border_dark"] = mix(panel, text, 0.16)
        palette["border_mid"] = mix(panel, text, 0.24)
    if "canvas" in custom:
        palette["grid"] = mix(palette["sky"], text, 0.09)
    if "card" in custom:
        palette["sky_dark"] = mix(palette["sky_light"], text, 0.20)
    if "accent" in custom:
        accent = palette["blood_dim"]
        palette["blood"] = mix(accent, text, 0.28)
        palette["blood_pale"] = mix(accent, text, 0.55)
        palette["plum_pale"] = mix(accent, text, 0.38)
        palette["text_mono"] = mix(accent, text, 0.42)
        palette["blood_faint"] = mix(panel, accent, 0.28)
        palette["choice_idx"] = mix(panel, accent, 0.42)
    if "edge" in custom:
        palette["wire_dim"] = mix(palette["wire"], panel, 0.45)
    if "choice" in custom:
        palette["gold_pale"] = mix(palette["gold"], text, 0.30)
    return palette


def role_color(palette, role):
    return palette[CUSTOM_ROLES[role][1]]


def default_config_path():
    """Per-user theme config path (never inside the repository)."""
    override = os.environ.get("DTV_THEME_CONFIG")
    if override:
        return override
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "DialogueTreeVisualizer", "theme.json")
    if sys.platform == "darwin":
        return os.path.expanduser(
            "~/Library/Application Support/DialogueTreeVisualizer/theme.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "dialogue-tree-visualizer", "theme.json")


def load_theme(path=None):
    """Return (preset_name, custom_roles). Missing/corrupt config -> default."""
    path = str(path or default_config_path())
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return DEFAULT_PRESET, {}
    if not isinstance(data, dict):
        return DEFAULT_PRESET, {}
    preset = data.get("preset")
    if preset not in PRESETS:
        preset = DEFAULT_PRESET
    return preset, validate_custom(data.get("custom"))


def save_theme(preset_name, custom=None, path=None):
    """Persist preset + custom roles. Returns the path written."""
    path = str(path or default_config_path())
    if preset_name not in PRESETS:
        preset_name = DEFAULT_PRESET
    payload = {"preset": preset_name, "custom": validate_custom(custom)}
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return path
