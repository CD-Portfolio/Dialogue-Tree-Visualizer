"""Tkinter editor for dialogue trees.

The data model lives in ``core`` (single source of truth); this module is
only the GUI. Importing it does not create a window - call :func:`main`.
Works both as ``python -m ui.main_window`` and ``python ui/main_window.py``.
"""

import os
import sys
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

# Resolve base directory - works both for plain .py and PyInstaller --onefile
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
    REPO_ROOT = BASE_DIR
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    REPO_ROOT = os.path.dirname(BASE_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from core.dialogue_tree import (  # noqa: E402
    Choice,
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    load_dialogue_from_json,
    save_dialogue_to_json,
    tree_from_dict,
)
from core.editing import (  # noqa: E402
    NODE_ID_HINT,
    copy_subgraph,
    nodes_in_rect,
    paste_subgraph,
    unique_node_id,
    valid_node_id,
)
from core.layout import compute_layout as _core_compute_layout  # noqa: E402
from core.layout import compute_positions, free_spot, separate_group  # noqa: E402
from core.viewport import (  # noqa: E402
    GridIndex,
    contains,
    detail_level,
    edge_visible,
    grid_step,
    view_rect,
    visible_nodes,
)
from core.session import (  # noqa: E402
    Autosave,
    DocumentState,
    PanelError,
    PanelState,
    apply_panel,
    may_discard,
    read_draft,
    rename_node,
    snapshot,
)
from core.exporter import ExportError, export_tree, write_export_text  # noqa: E402
from core.importer import ImportFailure, import_file  # noqa: E402
from core.routing import label_point, route_edge  # noqa: E402
from core.logic import LogicError, format_variables, parse_variable_declarations  # noqa: E402
from core.playtest import PlaytestSession  # noqa: E402
from core.validation import validate_tree  # noqa: E402
from core import theme as _theme  # noqa: E402


def _path(rel):
    return os.path.join(BASE_DIR, rel)

# ── PALETTE ───────────────────────────────────────────────────────────────────
# Live colour table. Default is the Dark Burgundy preset (stage 10);
# core.theme holds all presets plus manual per-role overrides, loaded
# from the user config in main() and applied live by apply_theme().
C = dict(_theme.PRESETS[_theme.DEFAULT_PRESET])
_theme_state = {"preset": _theme.DEFAULT_PRESET, "custom": {}}
_theme_config_path = None
_theme_win = None

SPEAKER_TABS = {"Geralt": C["blood"], "Villager": C["blood_dim"],
                "Геральт": C["blood"], "Крестьянин": C["blood_dim"]}

CANVAS_W, CANVAS_H   = 1060, 760
NODE_W,   NODE_H     = 200, 108
LEVEL_GAP            = 190
ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 0.02, 3.0, 1.12
MOVE_ITEMS_LIMIT = 200  # dragging more nodes than this redraws instead
DATA_FILE = _path("data/demo_dialogue.json")
APP_TITLE = "DTV - Dialogue Tree Visualizer"
AUTOSAVE_MS = 15_000

MONO    = ("Consolas", 9)
MONO_SM = ("Consolas", 8)
SERIF   = ("Georgia", 10, "italic")

# ── MODEL (from core; no second copy here) ───────────────────────────────────
def load_from_json(path):
    """Load a dialogue file via core. Raises DialogueFormatError/OSError.

    Errors are deliberately not swallowed: a malformed file must never be
    silently replaced by a partially loaded tree.
    """
    return load_dialogue_from_json(path)


def _default_tree():
    t = DialogueTree(title="Village Request")
    t.add_node(DialogueNode(
        "node_start", "Geralt", "What do you want, villager? Speak quickly.",
        [Choice("Help request", "node_002")]))
    t.add_node(DialogueNode(
        "node_002", "Villager", "Something in the woods\u2026 people are disappearing.",
        [Choice("Investigate", "node_003"), Choice("Walk away", "node_004")]))
    t.add_node(DialogueNode("node_003", "Geralt", "I'll look into it. But it won't be cheap.",
                            is_ending=True))
    t.add_node(DialogueNode("node_004", "Villager", "Please\u2026 we have nowhere else to turn.",
                            is_ending=True))
    t.set_start("node_start")
    return t


def _startup_tree():
    """Return (tree, error_message). A broken demo file is reported, not hidden."""
    if os.path.exists(DATA_FILE):
        try:
            loaded = load_from_json(DATA_FILE)
            if loaded.nodes:
                return loaded, None
        except (DialogueFormatError, OSError) as exc:
            return _default_tree(), f"could not load demo file: {exc}"
    return _default_tree(), None


def main(start_mainloop=True, autosave_dir=None, theme_config_path=None):
    """Create the editor window. Returns the Tk root (for smoke tests)."""
    global window, style, toolbar, main_frame, canvas, panel_outer, panel_canvas, panel_scroll, panel, panel_win, bc_frame, bc_inner, bc_node_lbl, node_id_var, speaker_var, type_var, id_entry, type_row, speaker_entry, text_frame, text_entry, ch_bar, ch_inner, ch_count_lbl, add_ch_btn, choices_frame, choice_rows, pos_var, edges_in_var, edges_out_var, zoom_row, zoom_lbl, act_frame, sf, sg, panel_status, tree, selected_node_id, _error_nodes, node_positions, drag_data, cam, pan_data, ctrl_drag, _undo_stack, _redo_stack, _search_win, _shortcuts_win, _startup_error, _ui_actions, doc, autosave, panel_baseline, ending_var, ending_check, _title_job, _autosave_job, _highlights_suppressed, selected_node_ids, _clipboard, _paste_count, _marquee, _playtest, _playtest_win, _playtest_widgets, _theme_state, _theme_config_path, _theme_win
    # ── THEME (loaded before any widget reads C) ─────────────────────────────────
    _theme_config_path = theme_config_path or _theme.default_config_path()
    _preset, _custom = _theme.load_theme(_theme_config_path)
    _theme_state = {"preset": _preset, "custom": _custom}
    C.update(_theme.resolve_palette(_preset, _custom))
    SPEAKER_TABS.update({"Geralt": C["blood"], "Villager": C["blood_dim"],
                         "Геральт": C["blood"], "Крестьянин": C["blood_dim"]})
    _theme_win = None
    # ── WINDOW ────────────────────────────────────────────────────────────────────
    window = tk.Tk()
    window.geometry("1400x860")
    _title_job = _autosave_job = None
    _highlights_suppressed = False
    selected_node_ids = set()
    _clipboard = None
    _paste_count = 0
    _marquee = {"active": False, "x": 0, "y": 0, "shift": False}
    _playtest = None
    _playtest_win = None
    _playtest_widgets = {}
    panel_baseline = None
    doc = DocumentState()
    autosave = Autosave(autosave_dir)
    window.title("DTV - Dialogue Tree Visualizer")
    window.configure(bg=C["panel"])

    style = ttk.Style()
    style.theme_use("clam")

    def _configure_styles():
        """ttk styles + combobox drop-down colours from the live palette."""
        for orient in ("Vertical", "Horizontal"):
            style.configure(f"{orient}.TScrollbar", background=C["section"],
                            troughcolor=C["panel"], bordercolor=C["border_dark"],
                            arrowcolor=C["blood"], relief="flat")
            style.map(f"{orient}.TScrollbar",
                      background=[("active", C["blood_faint"])])
        style.configure("TCombobox", fieldbackground=C["row"],
                        background=C["section"], foreground=C["text"],
                        arrowcolor=C["blood"], bordercolor=C["border_mid"],
                        lightcolor=C["border_mid"], darkcolor=C["border_mid"],
                        insertcolor=C["text"])
        style.map("TCombobox",
                  fieldbackground=[("readonly", C["row"]), ("disabled", C["section"])],
                  foreground=[("disabled", C["text_dim"])])
        window.option_add("*TCombobox*Listbox.background", C["row"])
        window.option_add("*TCombobox*Listbox.foreground", C["text"])
        window.option_add("*TCombobox*Listbox.selectBackground", C["blood_dim"])
        window.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    _configure_styles()

    toolbar = tk.Frame(window, bg=C["section"],
                       highlightthickness=1, highlightbackground=C["border_dark"])
    toolbar.pack(side=tk.TOP, fill=tk.X)
    tk.Label(toolbar, text="Dialogue Tree Visualizer", bg=C["section"],
             fg=C["text"], font=("Georgia", 11, "bold")).pack(
                 side=tk.LEFT, padx=(12, 4), pady=7)
    tk.Label(toolbar, text="editor", bg=C["section"], fg=C["blood"],
             font=MONO_SM).pack(side=tk.LEFT, padx=(0, 14), pady=7)

    main_frame = tk.Frame(window, bg=C["panel"])
    main_frame.pack(fill=tk.BOTH, expand=True)

    canvas = tk.Canvas(main_frame, width=CANVAS_W, height=CANVAS_H,
                       bg=C["sky"], highlightthickness=0)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # ── RIGHT PANEL (scrollable) ──────────────────────────────────────────────────
    panel_outer = tk.Frame(main_frame, width=256, bg=C["panel"])
    panel_outer.pack(side=tk.RIGHT, fill=tk.Y)
    panel_outer.pack_propagate(False)

    panel_canvas = tk.Canvas(panel_outer, bg=C["panel"], highlightthickness=0)
    panel_scroll = ttk.Scrollbar(panel_outer, orient="vertical",
                                  command=panel_canvas.yview, style="Vertical.TScrollbar")
    panel_canvas.configure(yscrollcommand=panel_scroll.set)
    panel_scroll.pack(side=tk.RIGHT, fill=tk.Y)
    panel_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    panel = tk.Frame(panel_canvas, bg=C["panel"])
    panel_win = panel_canvas.create_window((0, 0), window=panel, anchor="nw")
    panel.bind("<Configure>", lambda e: (
        panel_canvas.configure(scrollregion=panel_canvas.bbox("all")),
        panel_canvas.itemconfig(panel_win, width=panel_canvas.winfo_width())))
    panel_canvas.bind("<Configure>", lambda e: panel_canvas.itemconfig(panel_win, width=e.width))
    for seq, delta in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
        panel_canvas.bind(seq, lambda e, d=delta:
            panel_canvas.yview_scroll(d if d else int(-e.delta/120), "units"))

    # ── PANEL BUILDERS ────────────────────────────────────────────────────────────
    def _sep(parent=None):
        tk.Frame(parent or panel, height=1, bg=C["border_mid"]).pack(fill=tk.X)

    def _section(title, parent=None):
        p = parent or panel
        hdr = tk.Frame(p, bg=C["section"])
        hdr.pack(fill=tk.X)
        _sep(hdr)
        inner = tk.Frame(hdr, bg=C["section"])
        inner.pack(fill=tk.X, padx=0)
        tk.Label(inner, text="▾ " + title.upper(), bg=C["section"], fg=C["blood"],
                 font=MONO_SM).pack(side=tk.LEFT, padx=10, pady=5)
        _sep(hdr)

    def _prop_row(label, widget_fn, required=False):
        row = tk.Frame(panel, bg=C["row"])
        row.pack(fill=tk.X)
        tk.Label(row, text=label + (" *" if required else ""), bg=C["row"],
                 fg=C["blood"] if required else C["text_dim"],
                 font=MONO_SM, width=9, anchor="w").pack(side=tk.LEFT, padx=(10,4), pady=5)
        w = widget_fn(row)
        w.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0,10), pady=4)
        _sep()
        return w

    def _entry(parent, textvariable=None, fg=None):
        return tk.Entry(parent, bg=C["row"], fg=fg or C["text"], relief=tk.FLAT,
                        font=MONO, textvariable=textvariable,
                        insertbackground=C["text"],
                        disabledbackground=C["section"],
                        disabledforeground=C["text_dim"],
                        highlightthickness=1, highlightbackground=C["border_mid"],
                        highlightcolor=C["blood"])

    def _btn(parent, text, bg, cmd, full=False, side=None):
        b = tk.Button(parent, text=text, bg=bg, fg=C["blood"], relief=tk.FLAT,
                      font=MONO_SM, cursor="hand2", command=cmd,
                      highlightthickness=1, highlightbackground=C["border_mid"],
                      activebackground=C["border_mid"], activeforeground=C["blood"], pady=5)
        kw = {"fill": tk.X, "pady": (0,4)} if full else {"side": side or tk.LEFT, "fill": tk.X, "expand": True, "padx": (0,3)}
        b.pack(**kw)
        return b

    # ── BREADCRUMB ────────────────────────────────────────────────────────────────
    bc_frame = tk.Frame(panel, bg=C["panel"])
    bc_frame.pack(fill=tk.X)
    _sep(bc_frame)
    bc_inner = tk.Frame(bc_frame, bg=C["panel"])
    bc_inner.pack(fill=tk.X, padx=10, pady=6)
    tk.Label(bc_inner, text="tree / ", bg=C["panel"], fg=C["text_dim"], font=MONO_SM).pack(side=tk.LEFT)
    bc_node_lbl = tk.Label(bc_inner, text="-", bg=C["panel"], fg=C["blood"], font=MONO_SM)
    bc_node_lbl.pack(side=tk.LEFT)
    _sep(bc_frame)

    # ── IDENTITY ──────────────────────────────────────────────────────────────────
    _section("Identity")
    node_id_var  = tk.StringVar(value="-")
    speaker_var  = tk.StringVar()
    type_var     = tk.StringVar(value="-")

    id_entry = _prop_row("ID", lambda p: _entry(p, textvariable=node_id_var, fg=C["blood"]), required=True)

    type_row = tk.Frame(panel, bg=C["row"]); type_row.pack(fill=tk.X)
    tk.Label(type_row, text="Type", bg=C["row"], fg=C["text_dim"],
             font=MONO_SM, width=9, anchor="w").pack(side=tk.LEFT, padx=(10,4), pady=5)
    tk.Label(type_row, textvariable=type_var, bg=C["row"], fg=C["blood"], font=MONO_SM).pack(side=tk.LEFT)
    _sep()

    speaker_entry = _prop_row("Speaker", lambda p: _entry(p, textvariable=speaker_var))

    ending_var = tk.BooleanVar(value=False)
    ending_check = _prop_row("Ending", lambda p: tk.Checkbutton(
        p, text="is_ending", variable=ending_var, bg=C["row"], fg=C["blood"],
        activebackground=C["row"], selectcolor=C["blood_faint"], font=MONO_SM, anchor="w",
        command=lambda: schedule_title()))

    # ── DIALOGUE ──────────────────────────────────────────────────────────────────
    _section("Dialogue")
    text_frame = tk.Frame(panel, bg=C["row"])
    text_frame.pack(fill=tk.X, padx=10, pady=(6,4))
    text_entry = tk.Text(text_frame, height=5, bg=C["row"], fg=C["text_italic"],
                         insertbackground=C["text"], relief=tk.FLAT, font=SERIF,
                         wrap=tk.WORD, highlightthickness=1,
                         highlightbackground=C["border_mid"], highlightcolor=C["blood"],
                         padx=6, pady=5)
    text_entry.pack(fill=tk.X)
    _sep()

    # ── CHOICES ───────────────────────────────────────────────────────────────────
    _section("Choices")
    ch_bar = tk.Frame(panel, bg=C["array"]); ch_bar.pack(fill=tk.X)
    ch_inner = tk.Frame(ch_bar, bg=C["array"]); ch_inner.pack(fill=tk.X, padx=10, pady=5)
    tk.Label(ch_inner, text="choices[]", bg=C["array"], fg=C["text_dim"], font=MONO_SM).pack(side=tk.LEFT)
    ch_count_lbl = tk.Label(ch_inner, text="0", bg=C["border_mid"], fg=C["text_muted"], font=MONO_SM, padx=6, pady=1)
    ch_count_lbl.pack(side=tk.LEFT, padx=6)
    add_ch_btn = tk.Label(ch_inner, text="+ add", bg=C["blood_faint"], fg=C["blood"],
                          font=MONO_SM, padx=8, pady=1, relief=tk.FLAT, cursor="hand2",
                          highlightthickness=1, highlightbackground=C["border_mid"])
    add_ch_btn.pack(side=tk.RIGHT)
    _sep()
    choices_frame = tk.Frame(panel, bg=C["panel"]); choices_frame.pack(fill=tk.X)
    choice_rows = []

    # ── METADATA ──────────────────────────────────────────────────────────────────
    _section("Metadata")
    pos_var       = tk.StringVar(value="-")
    edges_in_var  = tk.StringVar(value="0")
    edges_out_var = tk.StringVar(value="0")
    for lbl, var in [("Position", pos_var), ("Edges out", edges_out_var), ("Edges in", edges_in_var)]:
        _prop_row(lbl, lambda p, v=var: tk.Label(p, textvariable=v, bg=C["row"],
                  fg=C["text_mono"], font=MONO_SM, anchor="w"))

    # ── VIEW ──────────────────────────────────────────────────────────────────────
    _section("View")
    zoom_row = tk.Frame(panel, bg=C["row"]); zoom_row.pack(fill=tk.X, padx=10, pady=6)
    zoom_lbl = tk.Label(zoom_row, text="100%", bg=C["row"], fg=C["text_mono"], font=MONO_SM)
    zoom_lbl.pack(side=tk.LEFT)
    for sym, fn in [("⌂", lambda: fit_to_view()), ("-", lambda: zoom_at_center(1/ZOOM_STEP)), ("+", lambda: zoom_at_center(ZOOM_STEP))]:
        b = tk.Label(zoom_row, text=sym, bg=C["section"], fg=C["blood"], font=MONO_SM,
                     padx=8, pady=2, cursor="hand2", relief=tk.FLAT,
                     highlightthickness=1, highlightbackground=C["border_mid"])
        b.pack(side=tk.RIGHT, padx=2)
        b.bind("<Button-1>", lambda e, f=fn: f())
    _sep()

    # ── ACTIONS ───────────────────────────────────────────────────────────────────
    _section("Actions")
    act_frame = tk.Frame(panel, bg=C["panel"]); act_frame.pack(fill=tk.X, padx=10, pady=8)
    _btn(act_frame, "✓  apply changes", C["blood_faint"], lambda: save_node(), full=True)
    _btn(act_frame, "revert panel edits", C["section"], lambda: revert_panel(), full=True)
    for row_items in [
        [("+  new node",  lambda: add_node()),       ("⌘F  find",     lambda: open_search())],
        [("💾 save",      lambda: save_current()),    ("📂 open…", lambda: open_json())],
        [("new dialogue", lambda: new_dialogue()),    ("save as",      lambda: save_json())],
        [("validate",     lambda: open_validate()),   ("undo (^Z)",    lambda: undo())],
        [("▶ playtest",   lambda: open_playtest()),   ("fit view",     lambda: fit_to_view())],
        [("variables",    lambda: open_variables()),  ("export…",      lambda: open_export())],
        [("auto layout",  lambda: auto_layout()),    ("delete node",  lambda: delete_node())],
    ]:
        r = tk.Frame(act_frame, bg=C["panel"]); r.pack(fill=tk.X, pady=(0,3))
        for text, cmd in row_items:
            _btn(r, text, C["blood_faint"] if "delete" in text else C["section"], cmd)

    # ── STATUS ────────────────────────────────────────────────────────────────────
    _sep()
    sf = tk.Frame(panel, bg=C["panel"]); sf.pack(fill=tk.X)
    sg = tk.Canvas(sf, width=8, height=8, bg=C["panel"], highlightthickness=0)
    sg.pack(side=tk.LEFT, padx=(10,4), pady=7)
    sg.create_oval(1,1,7,7, fill=C["blood"], outline="")
    panel_status = tk.Label(sf, text="click a node to edit", bg=C["panel"],
                             fg=C["text_dim"], font=MONO_SM, anchor="w")
    panel_status.pack(side=tk.LEFT, fill=tk.X, padx=(0,8), pady=6)
    _sep()

    # ── DATA ──────────────────────────────────────────────────────────────────────
    tree, _startup_error = _startup_tree()
    if _startup_error:
        panel_status.config(text=_startup_error)

    selected_node_id = None
    _error_nodes = set()  # nids with validation errors (shown on canvas)
    node_positions   = {}
    drag_data        = {"node_id": None, "last_sx": 0, "last_sy": 0, "moved": False}
    cam              = {"offset_x": 0.0, "offset_y": 0.0, "scale": 1.0}
    pan_data         = {"active": False, "start_x": 0, "start_y": 0, "start_ox": 0.0, "start_oy": 0.0}
    ctrl_drag        = {"active": False}

    # ── SELECTION ─────────────────────────────────────────────────────────────────
    def set_selection(ids, primary=None):
        global selected_node_id, selected_node_ids
        selected_node_ids = {nid for nid in ids if nid in tree.nodes}
        selected_node_id = primary if primary in selected_node_ids else (
            next(iter(selected_node_ids), None))
        if selected_node_id:
            _load_node_to_panel(selected_node_id)
        else:
            _clear_panel()

    def get_selected():
        return set(selected_node_ids)

    # ── HISTORY ───────────────────────────────────────────────────────────────────
    _undo_stack, _redo_stack = [], []

    def _snapshot():
        return snapshot(tree, node_positions)

    def _restore(snap):
        global tree, selected_node_id
        tree = tree_from_dict(snap)
        node_positions.clear()
        node_positions.update({nid: dict(p) for nid, p in tree.positions.items()})
        selected_node_ids.intersection_update(tree.nodes)
        if selected_node_id in tree.nodes:
            selected_node_ids.add(selected_node_id)
            _load_node_to_panel(selected_node_id)
        elif selected_node_ids:
            selected_node_id = next(iter(selected_node_ids))
            _load_node_to_panel(selected_node_id)
        else:
            selected_node_id = None
            _clear_panel()
        draw_all(); refresh_highlights()

    def push_history():
        global _highlights_suppressed
        _highlights_suppressed = False
        _undo_stack.append(_snapshot())
        if len(_undo_stack) > 60: _undo_stack.pop(0)
        _redo_stack.clear()

    def undo(e=None):
        if not commit_panel(): return
        if not _undo_stack: panel_status.config(text="nothing to undo"); return
        _redo_stack.append(_snapshot()); _restore(_undo_stack.pop())
        panel_status.config(text="undo ✓")

    def redo(e=None):
        if not commit_panel(): return
        if not _redo_stack: panel_status.config(text="nothing to redo"); return
        _undo_stack.append(_snapshot()); _restore(_redo_stack.pop())
        panel_status.config(text="redo ✓")

    window.bind("<Control-z>", undo); window.bind("<Control-Z>", undo)
    window.bind("<Control-y>", redo); window.bind("<Control-Y>", redo)
    window.bind("<Control-Shift-z>", redo); window.bind("<Control-Shift-Z>", redo)

    # ── PANEL EDITS ───────────────────────────────────────────────────────────────
    # Every action that reloads or clears the panel calls commit_panel() first.
    def panel_state():
        return PanelState(node_id_var.get(), speaker_var.get(), text_entry.get("1.0", "end-1c"),
                          tuple((r["text_var"].get(), r["next_var"].get(),
                                 r["cond_var"].get(), r["fx_var"].get()) for r in choice_rows),
                          bool(ending_var.get()))

    def panel_pending():
        return (selected_node_id in tree.nodes and panel_baseline is not None
                and panel_state() != panel_baseline)

    def commit_panel(report=True):
        """Apply pending panel edits. False means they are invalid and still in the panel."""
        global selected_node_id, _highlights_suppressed
        if not panel_pending(): return True
        old_id, current = selected_node_id, panel_state()
        push_history_snapshot = _snapshot()
        redo_backup = list(_redo_stack)
        try:
            new_id = apply_panel(tree, old_id, panel_baseline, current)
        except PanelError as exc:
            panel_status.config(text="not applied - see message")
            if report:
                messagebox.showerror("Panel edits not applied",
                                     f"{exc}\n\nFix this, or press 'revert panel edits'.",
                                     parent=window)
            return False
        if new_id != old_id:
            node_positions[new_id] = node_positions.pop(old_id, {})
            _error_nodes.discard(old_id)
            selected_node_ids.discard(old_id)
            selected_node_ids.add(new_id)
            selected_node_id = new_id
        if _snapshot() != push_history_snapshot:
            _undo_stack.append(push_history_snapshot)
            del _undo_stack[:-60]
            _redo_stack.clear()
        else:
            _redo_stack[:] = redo_backup
        _load_node_to_panel(selected_node_id)
        _highlights_suppressed = False
        draw_all(); refresh_highlights()
        return True

    def revert_panel():
        if selected_node_id in tree.nodes:
            _load_node_to_panel(selected_node_id)
            panel_status.config(text="panel edits reverted")
        schedule_title()

    # ── DIRTY STATE / AUTOSAVE ────────────────────────────────────────────────────
    def is_dirty():
        return doc.is_dirty(_snapshot()) or panel_pending()

    def refresh_highlights(redraw=True):
        """Live canvas highlights: every error/warning node, kept current."""
        global _error_nodes
        if _highlights_suppressed:
            return
        highlights = {i.node_id for i in validate_tree(tree)
                      if i.severity in ("error", "warning") and i.node_id}
        if highlights != _error_nodes:
            _error_nodes = highlights
            if redraw:
                draw_all()

    def refresh_title():
        global _title_job
        _title_job = None
        name = os.path.basename(doc.path) if doc.path else "unsaved document"
        window.title(f"{'* ' if is_dirty() else ''}{name} - {APP_TITLE}")
        refresh_highlights()

    def schedule_title():
        global _title_job
        if _title_job is None:
            _title_job = window.after(100, refresh_title)

    def autosave_now():
        """Write a draft if anything is unsaved, otherwise remove our draft."""
        try:
            if not is_dirty():
                autosave.clear()
            else:
                pending = panel_pending()
                autosave.write(_snapshot(), doc.path, panel_state() if pending else None,
                               selected_node_id if pending else None)
        except (OSError, DialogueFormatError) as exc:
            panel_status.config(text=f"autosave failed: {exc}")

    def _autosave_tick():
        global _autosave_job
        try:
            autosave_now()
        finally:
            _autosave_job = window.after(AUTOSAVE_MS, _autosave_tick)

    def offer_recovery():
        global tree, selected_node_id, selected_node_ids
        for path in autosave.other_drafts():
            try:
                draft = read_draft(path)
            except (OSError, DialogueFormatError) as exc:
                messagebox.showwarning("Autosave draft not loaded", str(exc), parent=window)
                continue
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(draft.saved_at))
            name = draft.document_path or "a document that was never saved"
            answer = messagebox.askyesnocancel(
                "Recover unsaved work?",
                f"Unsaved work from {when}:\n{name}\n\n"
                "Yes: recover it\nNo: delete this draft\nCancel: keep it for later",
                parent=window)
            if answer is False:
                path.unlink(missing_ok=True)
            if not answer:
                continue
            tree = draft.tree
            selected_node_id = None; selected_node_ids = set()
            doc.mark_unsaved()  # "save" must not overwrite a file without asking
            _undo_stack.clear(); _redo_stack.clear(); _error_nodes.clear()
            _clear_panel(); init_positions(); draw_all()
            if draft.panel and draft.panel_node_id in tree.nodes:
                selected_node_id = draft.panel_node_id; selected_node_ids = {selected_node_id}
                _load_node_to_panel(selected_node_id)
                _fill_panel(draft.panel)
                draw_all()
            autosave_now()
            if autosave.path.exists():
                path.unlink(missing_ok=True)
            panel_status.config(text="recovered - use 'save json' to keep it")
            return True
        return False

    def confirm_discard():
        """True if the current document may be closed or replaced."""
        global panel_baseline
        if not commit_panel(report=False):
            if not messagebox.askyesno(
                    "Unapplied panel edits",
                    "The panel has edits that cannot be applied (for example an incomplete "
                    "choice).\nDiscard them?", default=messagebox.NO, parent=window):
                return False
            revert_panel()
        return may_discard(
            doc.is_dirty(_snapshot()),
            lambda: messagebox.askyesnocancel("Unsaved changes", "Save changes first?",
                                              parent=window),
            save_current)

    def request_close():
        if not confirm_discard(): return False
        autosave.clear()
        window.destroy()
        return True

    def _on_destroy(event):
        if event.widget is window:
            for job in (_title_job, _autosave_job):
                if job is not None: window.after_cancel(job)

    # ── COORD HELPERS ─────────────────────────────────────────────────────────────
    def _sx(wx): return wx * cam["scale"] + cam["offset_x"]
    def _sy(wy): return wy * cam["scale"] + cam["offset_y"]
    def _sw(w):  return w  * cam["scale"]

    def screen_to_world(sx, sy):
        return (sx - cam["offset_x"]) / cam["scale"], (sy - cam["offset_y"]) / cam["scale"]

    def world_to_screen(wx, wy):
        return wx * cam["scale"] + cam["offset_x"], wy * cam["scale"] + cam["offset_y"]

    # ── LAYOUT ────────────────────────────────────────────────────────────────────
    def compute_layout():
        return _core_compute_layout(tree)

    def init_positions():
        node_positions.clear()
        cw = _canvas_size()[0]
        node_positions.update(compute_positions(tree, cw, NODE_W, NODE_H, LEVEL_GAP))

    # ── DRAW ──────────────────────────────────────────────────────────────────────
    # Only items near the viewport exist on the canvas. Everything except the
    # grid is tagged "world", so panning moves items instead of rebuilding them.
    scene = {"rect": None, "offset": (0.0, 0.0), "index": {},
             "grid": None, "edges": None, "incident": None, "visible": []}

    def _invalidate_scene_index():
        # Positions or topology may have changed; camera-only redraws
        # rebuild the caches lazily and then reuse them.
        scene["grid"] = scene["edges"] = scene["incident"] = None

    def _ensure_grid():
        if scene["grid"] is None:
            scene["grid"] = GridIndex(node_positions)
        return scene["grid"]

    def _ensure_topology():
        if scene["edges"] is None:
            edges, incident = [], {}
            for nid, node in tree.nodes.items():
                for number, choice in enumerate(node.choices):
                    target = choice.next_node_id
                    edges.append((nid, number, target))
                    incident.setdefault(nid, []).append((nid, number, target))
                    if target != nid:
                        incident.setdefault(target, []).append((nid, number, target))
            scene["edges"], scene["incident"] = edges, incident
        return scene["edges"], scene["incident"]

    def _canvas_size():
        # before the window is mapped Tk reports a size of 1
        w, h = canvas.winfo_width(), canvas.winfo_height()
        return (w if w > 1 else CANVAS_W), (h if h > 1 else CANVAS_H)

    def _view(margin=0.0):
        cw, ch = _canvas_size()
        return view_rect(cw, ch, cam["offset_x"], cam["offset_y"], cam["scale"], margin)

    def _index(nid):
        # canvas tags use numbers: node IDs may contain characters Tk treats as operators
        return scene["index"].setdefault(nid, len(scene["index"]))

    def _draw_grid():
        canvas.delete("grid")
        cw, ch = _canvas_size()
        gw = grid_step(cam["scale"])
        x = cam["offset_x"] % gw
        while x < cw: canvas.create_line(x, 0, x, ch, fill=C["grid"], tags=("grid",)); x += gw
        y = cam["offset_y"] % gw
        while y < ch: canvas.create_line(0, y, cw, y, fill=C["grid"], tags=("grid",)); y += gw
        canvas.tag_lower("grid")

    def redraw(use_index=True):
        """Rebuild the visible part of the canvas (the document did not change).

        Camera moves reuse a grid index over node boxes and a cached edge
        list, so culling cost tracks the viewport. After an edit
        ``draw_all`` invalidates the caches and redraws with plain scans
        once, rather than rebuilding an index it may not need again.
        """
        canvas.delete("all")
        scene["index"].clear()
        scene["visible"] = [(nid, node_positions[nid])
                            for nid in _ensure_grid().query(_view(margin=0.5))
                            if nid in node_positions]
        scene["rect"] = rect = _view(margin=0.5)
        scene["offset"] = (cam["offset_x"], cam["offset_y"])
        _draw_grid()
        if use_index:
            edges, _ = _ensure_topology()
            for nid, number, target_id in edges:
                source = node_positions.get(nid)
                target = node_positions.get(target_id)
                if source and target and edge_visible(source, target, rect):
                    _draw_edge(nid, number)
            for nid in _ensure_grid().query(rect, margin=10):
                _draw_node(nid)
            return
        for nid, node in tree.nodes.items():
            source = node_positions.get(nid)
            if not source: continue
            for number, choice in enumerate(node.choices):
                target = node_positions.get(choice.next_node_id)
                if target and edge_visible(source, target, rect):
                    _draw_edge(nid, number)
        for nid in visible_nodes(node_positions, rect):
            _draw_node(nid)

    def draw_all():
        _invalidate_scene_index()
        redraw(use_index=False)
        schedule_title()

    def _draw_node(nid):
        node = tree.nodes.get(nid)
        if not node: return
        pos = node_positions[nid]
        sc, detail = cam["scale"], detail_level(cam["scale"])
        x1, y1, x2, y2 = _sx(pos["x1"]), _sy(pos["y1"]), _sx(pos["x2"]), _sy(pos["y2"])
        tag = ("world", "node", f"n{_index(nid)}")
        tab_h  = _sw(22)
        tab_col = C["blood_dim"] if nid == tree.start_node_id else SPEAKER_TABS.get(node.speaker, C["blood"])
        is_sel = nid in selected_node_ids or nid == selected_node_id
        is_start = nid == tree.start_node_id

        if nid in _error_nodes:
            canvas.create_rectangle(x1-4, y1-4, x2+4, y2+4, outline="#e06c4f",
                                     width=2, dash=(3,2), tags=tag)
        if is_sel:
            canvas.create_rectangle(x1-3, y1-3, x2+3, y2+3, outline=C["blood"], width=2, tags=tag)
        if _playtest is not None and nid == _playtest.current_id:
            canvas.create_rectangle(x1-8, y1-8, x2+8, y2+8, outline=C["gold"], width=3, tags=tag)
        if is_start:
            canvas.create_rectangle(x1-6, y1-6, x2+6, y2+6, outline=C["blood"],
                                     width=1, dash=(4,3), tags=tag)

        if detail == "box":
            canvas.create_rectangle(x1, y1, x2, y2, outline=C["wire"], fill=tab_col, tags=tag)
            return
        canvas.create_rectangle(x1, y1, x2, y2, outline=C["wire"], fill=C["sky_light"],
                                 width=max(1, int(1.5*sc)), tags=tag)
        canvas.create_rectangle(x1, y1, x2, y1+tab_h, outline="", fill=tab_col, tags=tag)
        fs_id, fs_spk, fs_txt = (max(a, min(b, int(c*sc))) for a, b, c in [(7,10,8),(8,14,10),(7,11,9)])
        cx = (x1+x2)/2
        canvas.create_text(cx, y1+tab_h*0.5, text=nid, font=("Consolas", fs_id),
                            fill="#ffffff", tags=tag)
        if detail == "simple":
            return
        ins = max(2, _sw(2))
        canvas.create_rectangle(x1+ins, y1+tab_h, x2-ins, y2-ins, outline=C["wire_dim"],
                                 fill="", width=max(1, int(0.5*sc)), tags=tag)
        if is_start:
            canvas.create_text(x2 - _sw(8), y1 + tab_h*0.5, text="START",
                                font=("Consolas", fs_id-1), fill=C["blood_pale"],
                                anchor="e", tags=tag)

        sy_sep = y1 + tab_h
        canvas.create_line(x1, sy_sep, x2, sy_sep, fill=C["wire"],
                            width=max(1, int(0.5*sc)), tags=tag)
        canvas.create_text(x1 + _sw(10), sy_sep + _sw(14), text=node.speaker,
                            anchor="w", font=("Georgia", fs_spk, "bold"),
                            fill=C["blood_dim"], tags=tag)
        # Centre text in the body zone above the footer (footer = 20px at bottom)
        body_top = sy_sep + _sw(18)
        body_bot = (y2 - _sw(20)) if node.choices else y2
        canvas.create_text(cx, (body_top + body_bot) / 2, text=node.text,
                            width=_sw(176), anchor="center",
                            font=("Georgia", fs_txt, "italic"), fill=C["text"], tags=tag)

        if node.choices:
            # Footer strip - fully inside card: separator at y2-20, text centred in remaining 20px
            fy = y2 - _sw(20)
            canvas.create_line(x1+_sw(4), fy, x2-_sw(4), fy, fill=C["sky_dark"], width=1, tags=tag)
            # Build label, then hard-truncate so it never exceeds card width
            ch_text = "  ·  ".join(c.text for c in node.choices[:2])
            if len(node.choices) > 2: ch_text += f"  +{len(node.choices)-2}"
            max_chars = max(8, int(_sw(NODE_W - 16) / max(1, int(7*sc))))
            if len(ch_text) > max_chars: ch_text = ch_text[:max_chars-1] + "…"
            canvas.create_text(cx, fy + _sw(10), text=ch_text,
                                font=("Consolas", max(6, int(7*sc))),
                                fill=C["gold_pale"], anchor="center",
                                width=x2-x1-_sw(10),   # tkinter clips to this width
                                tags=tag)

    def _draw_edge(nid, number):
        choice = tree.nodes[nid].choices[number]
        s, e = node_positions[nid], node_positions[choice.next_node_id]
        sc, detail = cam["scale"], detail_level(cam["scale"])
        tags = ("world", "edge", f"ef{_index(nid)}", f"et{_index(choice.next_node_id)}")
        col = C["blood"] if nid == tree.start_node_id else C["blood_dim"]
        if detail == "box":
            canvas.create_line(_sx((s["x1"]+s["x2"])/2), _sy(s["y2"]),
                               _sx((e["x1"]+e["x2"])/2), _sy(e["y1"]),
                               fill=col, tags=tags)
            return
        # Route around nearby cards instead of a fixed midpoint elbow.
        # Obstacles come from the grid index over the edge corridor, so
        # cost tracks the viewport, not the whole graph.
        siblings = len(tree.nodes[nid].choices)
        port = (number - (siblings - 1) / 2) * 28
        lo_x, hi_x = min(s["x1"], e["x1"]) - NODE_W, max(s["x2"], e["x2"]) + NODE_W
        lo_y, hi_y = min(s["y2"], e["y1"]) - NODE_H, max(s["y2"], e["y1"]) + NODE_H
        obstacles = [box for other, box in scene["visible"]
                     if other not in (nid, choice.next_node_id)
                     and box["x2"] >= lo_x and box["x1"] <= hi_x
                     and box["y2"] >= lo_y and box["y1"] <= hi_y]
        points = route_edge(s, e, obstacles, source_port=port)
        screen = [coord for x, y in points for coord in (_sx(x), _sy(y))]
        canvas.create_line(*screen, arrow=tk.LAST, fill=col,
                           width=max(1, int(1.5*sc)), smooth=True, tags=tags)
        if detail == "full":
            lx, ly = label_point(points)
            canvas.create_text(_sx(lx), _sy(ly), text=choice.text,
                                width=_sw(130), fill=C["gold"],
                                font=("Consolas", max(6, min(9, int(7*sc)))), tags=tags)

    def _on_canvas_resize(event=None):
        if scene["rect"] is not None and not contains(scene["rect"], _view()):
            redraw()

    canvas.bind("<Configure>", _on_canvas_resize, add="+")

    # ── ZOOM / PAN ────────────────────────────────────────────────────────────────
    def _apply_zoom(factor, px, py):
        old = cam["scale"]
        new = max(ZOOM_MIN, min(ZOOM_MAX, old * factor))
        if new == old: return
        wx = (px - cam["offset_x"]) / old
        wy = (py - cam["offset_y"]) / old
        cam.update(scale=new,
                   offset_x=px - wx*new,
                   offset_y=py - wy*new)
        zoom_lbl.config(text=f"{int(new*100)}%")
        redraw()

    def zoom_at_center(f):
        _apply_zoom(f, (canvas.winfo_width() or CANVAS_W)/2, (canvas.winfo_height() or CANVAS_H)/2)

    def reset_view():
        cam.update(scale=1.0, offset_x=0.0, offset_y=0.0)
        zoom_lbl.config(text="100%"); draw_all()

    def fit_to_view():
        """Home: scale and centre the whole graph in the canvas."""
        if not node_positions:
            reset_view(); return False
        cw = canvas.winfo_width() or CANVAS_W
        ch = canvas.winfo_height() or CANVAS_H
        min_x = min(pos["x1"] for pos in node_positions.values())
        max_x = max(pos["x2"] for pos in node_positions.values())
        min_y = min(pos["y1"] for pos in node_positions.values())
        max_y = max(pos["y2"] for pos in node_positions.values())
        scale = min((cw - 40) / max(1, max_x - min_x),
                    (ch - 40) / max(1, max_y - min_y))
        cam["scale"] = max(ZOOM_MIN, min(ZOOM_MAX, scale))
        cam["offset_x"] = cw / 2 - (min_x + max_x) / 2 * cam["scale"]
        cam["offset_y"] = ch / 2 - (min_y + max_y) / 2 * cam["scale"]
        zoom_lbl.config(text=f"{int(cam['scale'] * 100)}%")
        draw_all()
        return True

    canvas.bind("<MouseWheel>", lambda e: _apply_zoom(ZOOM_STEP if e.delta > 0 else 1/ZOOM_STEP, e.x, e.y))
    canvas.bind("<Button-4>",   lambda e: _apply_zoom(ZOOM_STEP,   e.x, e.y))
    canvas.bind("<Button-5>",   lambda e: _apply_zoom(1/ZOOM_STEP, e.x, e.y))

    def _on_pan_start(e):
        pan_data.update(active=True, start_x=e.x, start_y=e.y,
                        start_ox=cam["offset_x"], start_oy=cam["offset_y"])
        canvas.config(cursor="fleur")

    def _on_pan_move(e):
        if not pan_data["active"]: return
        cam["offset_x"] = pan_data["start_ox"] + e.x - pan_data["start_x"]
        cam["offset_y"] = pan_data["start_oy"] + e.y - pan_data["start_y"]
        _scroll()

    def _on_pan_end(e): pan_data["active"] = False; canvas.config(cursor="")

    def _scroll():
        """Follow a camera move: shift items, rebuild only past the drawn area."""
        if scene["rect"] is None or not contains(scene["rect"], _view()):
            redraw(); return
        dx = cam["offset_x"] - scene["offset"][0]
        dy = cam["offset_y"] - scene["offset"][1]
        canvas.move("world", dx, dy)
        scene["offset"] = (cam["offset_x"], cam["offset_y"])
        _draw_grid()

    canvas.bind("<Button-2>",        _on_pan_start)
    canvas.bind("<B2-Motion>",       _on_pan_move)
    canvas.bind("<ButtonRelease-2>", _on_pan_end)
    canvas.bind("<Control-Button-1>",        lambda e: (ctrl_drag.update(active=True),  _on_pan_start(e)))
    canvas.bind("<Control-B1-Motion>",       lambda e: ctrl_drag["active"] and _on_pan_move(e))
    canvas.bind("<Control-ButtonRelease-1>", lambda e: (ctrl_drag.update(active=False), _on_pan_end(e)))

    # ── NODE INTERACTION ──────────────────────────────────────────────────────────
    def _get_node_at(sx, sy):
        wx, wy = screen_to_world(sx, sy)
        for nid, p in node_positions.items():
            if p["x1"] <= wx <= p["x2"] and p["y1"] <= wy <= p["y2"]:
                return nid
        return None

    def _on_node_press(event):
        global selected_node_id, selected_node_ids
        if ctrl_drag["active"]: return
        drag_data["node_id"] = None
        nid = _get_node_at(event.x, event.y)
        if not nid or not commit_panel(): return
        shift = bool(event.state & 0x0001)
        if shift:
            if nid in selected_node_ids:
                selected_node_ids.remove(nid)
                if selected_node_id == nid:
                    selected_node_id = next(iter(selected_node_ids), None)
                    if selected_node_id:
                        _load_node_to_panel(selected_node_id)
                    else:
                        _clear_panel()
            else:
                selected_node_ids.add(nid)
                selected_node_id = nid
                _load_node_to_panel(nid)
            panel_status.config(text=f"selected {len(selected_node_ids)} node(s)")
            draw_all(); return
        if nid not in selected_node_ids:
            selected_node_ids = {nid}
        selected_node_id = nid
        drag_data.update(node_id=nid, node_ids=set(selected_node_ids),
                         moved=False, last_sx=event.x, last_sy=event.y)
        _load_node_to_panel(nid); draw_all()

    def _on_node_drag(event):
        nid = drag_data["node_id"]
        if not nid or ctrl_drag["active"]: return
        if not drag_data["moved"]: push_history(); drag_data["moved"] = True
        dx_w = (event.x - drag_data["last_sx"]) / cam["scale"]
        dy_w = (event.y - drag_data["last_sy"]) / cam["scale"]
        drag_data.update(last_sx=event.x, last_sy=event.y)
        moving = drag_data.get("node_ids", {nid})
        for move_id in moving:
            pos = node_positions.get(move_id)
            if pos:
                node_positions[move_id] = {
                    "x1": pos["x1"] + dx_w, "y1": pos["y1"] + dy_w,
                    "x2": pos["x2"] + dx_w, "y2": pos["y2"] + dy_w}
        _redraw_moved(moving, dx_w * cam["scale"], dy_w * cam["scale"])

    def _redraw_moved(moving, dx, dy):
        if len(moving) > MOVE_ITEMS_LIMIT:
            scene["grid"] = None  # positions changed; topology cache stays valid
            redraw(); return
        indexes = [_index(nid) for nid in moving]
        for i in indexes:
            canvas.move(f"n{i}", dx, dy)
            canvas.delete(f"ef{i}", f"et{i}")
        # Only edges touching the moving nodes can have changed; the cached
        # incident list keeps a drag step off the whole edge set.
        _, incident = _ensure_topology()
        rect = scene["rect"]
        for nid, number, target in {edge for nid in moving
                                    for edge in incident.get(nid, ())}:
            source, dest = node_positions.get(nid), node_positions.get(target)
            if source and dest and (rect is None or edge_visible(source, dest, rect)):
                _draw_edge(nid, number)
        canvas.tag_lower("edge")
        canvas.tag_lower("grid")

    def _on_node_release(e):
        if drag_data.get("moved"): draw_all()
        drag_data["node_id"] = None

    def _on_canvas_press(event):
        """Left-drag on empty canvas: marquee selection; plain click clears."""
        if ctrl_drag["active"] or _get_node_at(event.x, event.y):
            return
        if not commit_panel(): return
        _marquee.update(active=True, x=event.x, y=event.y,
                        shift=bool(event.state & 0x0001), moved=False)

    def _on_canvas_drag(event):
        if not _marquee["active"]: return
        _marquee["moved"] = True
        canvas.delete("marquee")
        canvas.create_rectangle(_marquee["x"], _marquee["y"], event.x, event.y,
                                outline=C["blood"], dash=(4, 3), tags=("marquee",))

    def _on_canvas_release(event):
        global selected_node_id, selected_node_ids
        if not _marquee["active"]: return
        _marquee["active"] = False
        canvas.delete("marquee")
        if not _marquee["moved"]:
            if not _marquee["shift"]:
                selected_node_ids = set(); selected_node_id = None; _clear_panel()
            draw_all(); return
        x1, y1 = screen_to_world(_marquee["x"], _marquee["y"])
        x2, y2 = screen_to_world(event.x, event.y)
        found = nodes_in_rect(node_positions, x1, y1, x2, y2)
        selected_node_ids = (selected_node_ids | found) if _marquee["shift"] else found
        selected_node_id = next(iter(selected_node_ids), None)
        if selected_node_id:
            _load_node_to_panel(selected_node_id)
        else:
            _clear_panel()
        panel_status.config(text=f"selected {len(selected_node_ids)} node(s)")
        draw_all()

    # Node and marquee handlers are bound to the canvas itself. Item bindings were
    # lost as soon as a redraw deleted the item, which broke dragging.
    for sequence, handlers in (("<Button-1>", (_on_node_press, _on_canvas_press)),
                               ("<B1-Motion>", (_on_node_drag, _on_canvas_drag)),
                               ("<ButtonRelease-1>", (_on_node_release, _on_canvas_release))):
        for handler in handlers:
            canvas.bind(sequence, handler, add="+")

    def _on_node_double_click(event=None, nid=None):
        nid = nid or (_get_node_at(event.x, event.y) if event else selected_node_id)
        if not nid or nid != selected_node_id or nid not in node_positions: return
        pos = node_positions[nid]
        x1, y1 = world_to_screen(pos["x1"], pos["y1"])
        x2, _  = world_to_screen(pos["x2"], pos["y2"])
        # Shares the panel's ID variable, so typed text is a tracked panel edit.
        inline = _entry(canvas, textvariable=node_id_var, fg=C["blood"])
        canvas.delete("inline_entry")
        canvas.create_window((x1+x2)//2, y1 + _sw(11), window=inline,
                              width=_sw(180), tags=("inline_entry",))

        def _cancel(e=None):
            node_id_var.set(selected_node_id or "-")
            canvas.delete("inline_entry")

        inline.bind("<Return>", lambda e: commit_panel() and canvas.delete("inline_entry"))
        inline.bind("<Escape>", _cancel)
        inline.focus_set(); inline.select_range(0, tk.END)

    canvas.bind("<Double-Button-1>", _on_node_double_click)

    # ── CONTEXT MENU ──────────────────────────────────────────────────────────────
    def _show_context_menu(event):
        global selected_node_id, selected_node_ids
        if not commit_panel(): return
        nid = _get_node_at(event.x, event.y)
        wx, wy = screen_to_world(event.x, event.y)
        m = tk.Menu(window, tearoff=0, bg=C["panel"], fg=C["text"],
                    activebackground=C["blood"], activeforeground=C["panel"],
                    relief=tk.FLAT, borderwidth=1)
        if nid:
            if nid not in selected_node_ids:
                selected_node_ids = {nid}
            selected_node_id = nid; _load_node_to_panel(nid); draw_all()
            m.add_command(label=f"  [{nid}]", state=tk.DISABLED, font=MONO_SM)
            m.add_separator()
            m.add_command(label="✏  Rename (inline)", command=lambda: _on_node_double_click(event))
            m.add_command(label="⧉  Duplicate",       command=lambda: _duplicate_node(nid))
            m.add_separator()
            if nid != tree.start_node_id:
                m.add_command(label="★  Set as Start", command=lambda: _set_as_start(nid))
            m.add_command(label="✕  Delete Node", command=delete_node)
            m.add_separator()
            m.add_command(label="⌂  Jump to Start", command=lambda: jump_to_node(tree.start_node_id))
        else:
            m.add_command(label="＋  Add Node here", command=lambda: _add_node_at(wx, wy))
            m.add_separator()
            m.add_command(label="🔎  Validate",    command=open_validate)
            m.add_command(label="⌘F  Find Node",  command=open_search)
        m.tk_popup(event.x_root, event.y_root)

    canvas.bind("<Button-3>", _show_context_menu)

    def _duplicate_node(nid):
        global selected_node_id, selected_node_ids
        if not commit_panel() or nid not in tree.nodes: return
        src = tree.nodes[nid]
        new_id = unique_node_id(tree, nid)
        push_history()
        tree.nodes[new_id] = DialogueNode(new_id, src.speaker, src.text, [Choice(c.text, c.next_node_id, c.condition, list(c.effects)) for c in src.choices], src.is_ending)
        pos = node_positions[nid]
        node_positions[new_id] = free_spot(node_positions, pos["x1"] + 40, pos["y1"] + 40)
        selected_node_ids = {new_id}; selected_node_id = new_id
        _load_node_to_panel(new_id)
        panel_status.config(text=f"duplicated → {new_id}"); draw_all()

    def _set_as_start(nid):
        if not commit_panel() or nid not in tree.nodes: return
        push_history(); tree.start_node_id = nid
        panel_status.config(text=f"start node → {nid} ✓"); draw_all()

    def _add_node_at(wx, wy):
        global selected_node_id, selected_node_ids
        if not commit_panel(): return None
        new_id = _gen_id(); push_history()
        tree.nodes[new_id] = DialogueNode(new_id, "Speaker", "Dialogue text")
        node_positions[new_id] = free_spot(node_positions, wx - NODE_W/2, wy - NODE_H/2)
        selected_node_ids = {new_id}; selected_node_id = new_id
        _load_node_to_panel(new_id)
        panel_status.config(text=f"created: {new_id}"); draw_all()
        return new_id

    # ── CHOICES PANEL ─────────────────────────────────────────────────────────────
    def _update_choice_count(): ch_count_lbl.config(text=str(len(choice_rows)))

    def _clear_choice_rows():
        for r in choice_rows: r["frame"].destroy()
        choice_rows.clear(); _update_choice_count()

    def _build_choice_row(idx, choice_text="", next_id="", condition="", effects=""):
        frame = tk.Frame(choices_frame, bg=C["array"]); frame.pack(fill=tk.X)
        tk.Label(frame, text=str(idx), bg=C["choice_idx"], fg=C["blood"],
                 font=MONO_SM, width=3).pack(side=tk.LEFT, fill=tk.Y)
        body = tk.Frame(frame, bg=C["array"]); body.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6, pady=4)

        text_var, next_var = tk.StringVar(value=choice_text), tk.StringVar(value=next_id)
        cond_var = tk.StringVar(value=condition)
        fx_var = tk.StringVar(value=effects)
        _entry(body, textvariable=text_var, fg=C["text_italic"]).pack(fill=tk.X, pady=(0,3))

        n_row = tk.Frame(body, bg=C["array"]); n_row.pack(fill=tk.X)
        tk.Label(n_row, text="→", bg=C["array"], fg=C["blood"], font=MONO_SM).pack(side=tk.LEFT)
        target_box = ttk.Combobox(n_row, textvariable=next_var, font=MONO,
                                  values=sorted(tree.nodes))
        target_box.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        def _filter_targets(*_):
            query = next_var.get().strip().lower()
            matches = [nid for nid in sorted(tree.nodes) if query in nid.lower()]
            target_box.configure(values=matches or sorted(tree.nodes))
            schedule_title()
        next_var.trace_add("write", _filter_targets)
        create_btn = tk.Label(n_row, text="+ node", bg=C["blood_faint"], fg=C["blood"],
                              font=MONO_SM, padx=5, cursor="hand2", relief=tk.FLAT,
                              highlightthickness=1, highlightbackground=C["border_mid"])
        create_btn.pack(side=tk.RIGHT, padx=(4, 0))
        create_btn.bind("<Button-1>", lambda e, var=next_var: create_and_link(var))

        for label, var in (("if", cond_var), ("do", fx_var)):
            logic_row = tk.Frame(body, bg=C["array"]); logic_row.pack(fill=tk.X, pady=(3, 0))
            tk.Label(logic_row, text=label, bg=C["array"], fg=C["blood"],
                     font=MONO_SM, width=2).pack(side=tk.LEFT)
            _entry(logic_row, textvariable=var, fg=C["text_mono"]).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
            var.trace_add("write", lambda *_: schedule_title())

        row_data = {}
        del_btn = tk.Label(frame, text="×", bg=C["array"], fg=C["blood"], font=("Consolas",11), cursor="hand2", padx=6)
        del_btn.pack(side=tk.RIGHT, fill=tk.Y)
        del_btn.bind("<Button-1>", lambda e: (frame.destroy(), choice_rows.remove(row_data),
                                              _update_choice_count(), schedule_title()))
        text_var.trace_add("write", lambda *_: schedule_title())
        _sep(choices_frame)
        row_data.update(frame=frame, text_var=text_var, next_var=next_var,
                        cond_var=cond_var, fx_var=fx_var,
                        target_box=target_box, create_btn=create_btn)
        choice_rows.append(row_data); _update_choice_count()

    def create_and_link(next_var):
        """Create a node beside the selected one and point this choice at it."""
        if not selected_node_id:
            panel_status.config(text="select a node first"); return None
        push_history()
        new_id = _gen_id()
        tree.nodes[new_id] = DialogueNode(new_id, "Speaker", "Dialogue text")
        base = node_positions.get(selected_node_id, {"x1": 0, "y1": 0})
        node_positions[new_id] = free_spot(node_positions, base["x1"],
                                           base["y1"] + NODE_H + 70)
        next_var.set(new_id)
        panel_status.config(text=f"created and linked: {new_id}")
        draw_all(); schedule_title()
        return new_id

    def _add_choice_row():
        if selected_node_id:
            _build_choice_row(len(choice_rows)); schedule_title()
        else:
            panel_status.config(text="select a node first")

    add_ch_btn.bind("<Button-1>", lambda e: _add_choice_row())

    # ── PANEL LOAD / CLEAR ────────────────────────────────────────────────────────
    def _set_panel_enabled(enabled):
        # Without a selection there is nowhere to keep typed text, so disable input.
        state = tk.NORMAL if enabled else tk.DISABLED
        for widget in (id_entry, speaker_entry, text_entry, ending_check):
            widget.config(state=state)

    def _fill_panel(state):
        node_id_var.set(state.node_id); speaker_var.set(state.speaker)
        text_entry.delete("1.0", tk.END); text_entry.insert("1.0", state.text)
        ending_var.set(state.is_ending)
        _clear_choice_rows()
        for i, (text, target, cond, fx) in enumerate(state.rows):
            _build_choice_row(i, text, target, cond, fx)

    def _clear_panel():
        global panel_baseline
        panel_baseline = None
        _set_panel_enabled(True)
        canvas.delete("inline_entry")
        _fill_panel(PanelState("-", "", "", (), False))
        type_var.set("-")
        pos_var.set("-"); edges_in_var.set("0"); edges_out_var.set("0")
        bc_node_lbl.config(text="-")
        _set_panel_enabled(False)

    def _load_node_to_panel(nid):
        global panel_baseline
        node = tree.nodes[nid]
        _set_panel_enabled(True)
        _fill_panel(PanelState(nid, node.speaker, node.text,
                               tuple((c.text, c.next_node_id, c.condition, "; ".join(c.effects))
                                     for c in node.choices),
                               node.is_ending))
        panel_baseline = panel_state()
        type_var.set("START NODE" if nid == tree.start_node_id else "dialogue fragment")
        pos = node_positions.get(nid, {})
        pos_var.set(f"{int(pos['x1'])}, {int(pos['y1'])}" if pos else "-")
        edges_out_var.set(str(len(node.choices)))
        edges_in_var.set(str(sum(1 for n in tree.nodes.values() for c in n.choices if c.next_node_id == nid)))
        bc_node_lbl.config(text=nid); panel_status.config(text=f"editing · {nid}")
        schedule_title()

    text_entry.bind("<KeyRelease>", lambda e: schedule_title())
    text_entry.bind("<<Paste>>", lambda e: schedule_title())
    speaker_var.trace_add("write", lambda *_: schedule_title())
    def _validate_id_input(*_):
        value = node_id_var.get().strip()
        if selected_node_id and value != selected_node_id and not valid_node_id(value):
            id_entry.configure(highlightbackground=C["blood_pale"], bg=C["blood_faint"])
            panel_status.config(text=f"invalid ID format. {NODE_ID_HINT}")
        else:
            id_entry.configure(highlightbackground=C["border_mid"], bg=C["row"])
        schedule_title()
    node_id_var.trace_add("write", _validate_id_input)

    # ── RENAME / ACTIONS ──────────────────────────────────────────────────────────
    def rename_node_id(old_id, new_id):
        global selected_node_id, selected_node_ids
        if not new_id or new_id == old_id or not commit_panel(): return old_id
        if new_id in tree.nodes:
            panel_status.config(text=f"ID '{new_id}' exists!")
            messagebox.showerror("Duplicate ID",
                                 f"A node with ID '{new_id}' already exists.", parent=window)
            return old_id
        push_history()
        rename_node(tree, old_id, new_id)
        node_positions[new_id] = node_positions.pop(old_id, {})
        selected_node_ids.discard(old_id); selected_node_ids.add(new_id)
        if selected_node_id == old_id:
            selected_node_id = new_id
            _load_node_to_panel(new_id)
        draw_all()
        panel_status.config(text=f"renamed {old_id} → {new_id} ✓"); return new_id

    def _gen_id():
        i = len(tree.nodes) + 1
        nid = f"node_{i:03d}"
        while nid in tree.nodes: i += 1; nid = f"node_{i:03d}"
        return nid

    def add_node():
        global selected_node_id, selected_node_ids
        if not commit_panel(): return None
        push_history(); new_id = _gen_id()
        tree.nodes[new_id] = DialogueNode(new_id, "Speaker", "Dialogue text")
        cx, cy = screen_to_world((canvas.winfo_width() or CANVAS_W)/2, (canvas.winfo_height() or CANVAS_H)/2)
        node_positions[new_id] = free_spot(node_positions, cx - NODE_W/2, cy - NODE_H/2)
        selected_node_ids = {new_id}; selected_node_id = new_id
        _load_node_to_panel(new_id)
        panel_status.config(text=f"created: {new_id}"); draw_all()
        return new_id

    def save_node():
        if not selected_node_id:
            panel_status.config(text="no node selected"); return False
        if commit_panel():
            panel_status.config(text=f"applied · {selected_node_id} ✓")
            return True
        return False

    def delete_selected(confirm=False):
        """Delete the selection. The start node is always kept."""
        global selected_node_id, selected_node_ids
        ids = {nid for nid in selected_node_ids if nid in tree.nodes}
        if selected_node_id in tree.nodes:
            ids.add(selected_node_id)
        if not ids:
            panel_status.config(text="no node selected"); return False
        removable = ids - {tree.start_node_id}
        if not removable:
            panel_status.config(text="cannot delete start node"); return False
        if not commit_panel(): return False
        if confirm or len(removable) > 1:
            kept = " The start node will be kept." if tree.start_node_id in ids else ""
            if not messagebox.askyesno(
                    "Delete nodes",
                    f"Delete {len(removable)} node(s)?{kept}", parent=window):
                return False
        push_history()
        for nid in removable:
            tree.nodes.pop(nid, None)
            node_positions.pop(nid, None)
            _error_nodes.discard(nid)
        for node in tree.nodes.values():
            node.choices = [c for c in node.choices
                            if c.next_node_id not in removable]
        selected_node_ids = ids & set(tree.nodes)
        selected_node_id = next(iter(selected_node_ids), None)
        if selected_node_id:
            _load_node_to_panel(selected_node_id)
        else:
            _clear_panel()
        panel_status.config(text=f"deleted {len(removable)} node(s) ✓")
        draw_all(); refresh_highlights()
        return True

    def delete_node():
        return delete_selected(confirm=False)

    def copy_selection():
        global _clipboard, _paste_count
        if not commit_panel(): return False
        ids = set(selected_node_ids)
        if selected_node_id:
            ids.add(selected_node_id)
        if not ids:
            panel_status.config(text="no node selected"); return False
        _clipboard = copy_subgraph(tree, node_positions, ids)
        _paste_count = 0
        panel_status.config(text=f"copied {len(ids)} node(s)")
        return True

    def paste_selection():
        global selected_node_id, selected_node_ids, _paste_count
        if not _clipboard or not commit_panel():
            panel_status.config(text="nothing to paste"); return False
        push_history()
        _paste_count += 1
        mapping = paste_subgraph(tree, node_positions, _clipboard,
                                 offset=40 * _paste_count)
        separate_group(node_positions, list(mapping.values()))
        selected_node_ids = set(mapping.values())
        selected_node_id = next(iter(selected_node_ids), None)
        if selected_node_id:
            _load_node_to_panel(selected_node_id)
        panel_status.config(text=f"pasted {len(mapping)} node(s)")
        draw_all(); refresh_highlights()
        return mapping

    def move_selected(dx, dy):
        ids = {nid for nid in selected_node_ids if nid in node_positions}
        if selected_node_id in node_positions:
            ids.add(selected_node_id)
        if not ids or not commit_panel(): return False
        push_history()
        for nid in ids:
            pos = node_positions[nid]
            node_positions[nid] = {"x1": pos["x1"] + dx, "y1": pos["y1"] + dy,
                                    "x2": pos["x2"] + dx, "y2": pos["y2"] + dy}
        draw_all()
        return True

    def _write_to(path):
        try:
            _snapshot()  # copies canvas positions into the tree
            save_dialogue_to_json(tree, path)
        except (DialogueFormatError, OSError) as exc:
            panel_status.config(text=f"save failed: {exc}")
            messagebox.showerror("Cannot save file", str(exc), parent=window)
            return False
        doc.mark_saved(_snapshot(), os.path.abspath(path))
        autosave_now()  # removes the draft
        schedule_title()
        panel_status.config(text=f"saved → {os.path.basename(path)} ✓")
        return True

    def save_json():
        """Save as: always asks for a file name."""
        if not commit_panel(): return False
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON files","*.json"),("All","*")],
            initialfile=os.path.basename(doc.path or DATA_FILE))
        return _write_to(path) if path else False

    def save_current():
        """Save to the current path without a dialog; ask only if unnamed."""
        if not commit_panel(): return False
        if doc.path: return _write_to(doc.path)
        return save_json()

    def quick_save(e=None):
        save_current()
        return "break"

    def open_json():
        global tree, selected_node_id, selected_node_ids, _highlights_suppressed
        path = filedialog.askopenfilename(filetypes=[
            ("Dialogue files", "*.json *.yarn *.ink"),
            ("JSON files", "*.json"), ("Yarn", "*.yarn"), ("Ink", "*.ink"),
            ("All", "*")])
        if not path: return False
        imported_warnings = []
        try:
            if os.path.splitext(path)[1].lower() in (".yarn", ".ink"):
                result = import_file(path)
                loaded, imported_warnings = result.tree, result.warnings
            else:
                loaded = load_from_json(path)
        except (DialogueFormatError, ImportFailure, OSError) as exc:
            # Current graph is untouched - never replace it with a partial load,
            # and the user is not asked about discarding work for a broken file.
            panel_status.config(text=f"open failed: {exc}")
            messagebox.showerror("Cannot open file", str(exc), parent=window); return False
        if not confirm_discard(): return False
        tree = loaded; selected_node_id = None; selected_node_ids = set()
        # Undo must not bring another document's content into this file.
        _undo_stack.clear(); _redo_stack.clear()
        _highlights_suppressed = False
        _clear_panel(); init_positions()
        is_script = os.path.splitext(path)[1].lower() in (".yarn", ".ink")
        doc.mark_saved(_snapshot(), None if is_script else os.path.abspath(path))
        autosave_now()
        _show_start_if_nothing_visible()
        draw_all(); refresh_highlights()
        if is_script:
            note = " (imported; save as JSON to keep it)"
            if imported_warnings:
                messagebox.showwarning(
                    "Import warnings", "\n".join(imported_warnings), parent=window)
        elif loaded.loaded_version < 2:
            note = " (old format: saving upgrades it to schema v2)"
        else:
            note = " ✓"
        panel_status.config(text=f"opened ← {os.path.basename(path)}{note}")
        return True

    def new_dialogue():
        global tree, selected_node_id, selected_node_ids, _highlights_suppressed
        if not confirm_discard(): return False
        tree = DialogueTree(title="Untitled")
        tree.add_node(DialogueNode("node_start", "Speaker", "Dialogue text",
                                   is_ending=True))
        tree.set_start("node_start")
        _undo_stack.clear(); _redo_stack.clear()
        _highlights_suppressed = False
        selected_node_id = "node_start"; selected_node_ids = {"node_start"}
        init_positions(); _load_node_to_panel("node_start")
        _show_start_if_nothing_visible()
        doc.mark_saved(_snapshot(), None)  # clean, but no file yet
        autosave_now()
        draw_all(); refresh_highlights(); schedule_title()
        panel_status.config(text="new dialogue")
        return True

    def jump_to_node(nid):
        global selected_node_id, selected_node_ids
        if nid not in node_positions or not commit_panel(): return False
        pos = node_positions[nid]
        cx, cy = (pos["x1"]+pos["x2"])/2, (pos["y1"]+pos["y2"])/2
        cw, ch = canvas.winfo_width() or CANVAS_W, canvas.winfo_height() or CANVAS_H
        cam["offset_x"] = cw/2 - cx*cam["scale"]
        cam["offset_y"] = ch/2 - cy*cam["scale"]
        selected_node_id = nid; selected_node_ids = {nid}; _load_node_to_panel(nid); draw_all()
        return True


    # ── AUTO LAYOUT ───────────────────────────────────────────────────────────
    def _show_start_if_nothing_visible():
        if visible_nodes(node_positions, _view(), pad=0): return
        pos = node_positions.get(tree.start_node_id) or next(iter(node_positions.values()), None)
        if not pos: return
        cw, _ = _canvas_size()
        cam["offset_x"] = cw/2 - (pos["x1"] + pos["x2"])/2 * cam["scale"]
        cam["offset_y"] = 50 - pos["y1"] * cam["scale"]

    def auto_layout():
        """Arrange every node again, replacing saved positions. Undoable."""
        if not tree.nodes or not commit_panel(): return False
        push_history()
        tree.positions = {}
        node_positions.clear()
        node_positions.update(compute_positions(tree, _canvas_size()[0], NODE_W, NODE_H, LEVEL_GAP))
        _show_start_if_nothing_visible()
        draw_all()
        panel_status.config(text="auto layout applied · Ctrl+Z to undo")
        return True

    # ── VARIABLES / EXPORT ────────────────────────────────────────────────────
    def apply_variables_text(text):
        """Replace declared variables from dialog text. True when applied."""
        if not commit_panel(): return False
        try:
            variables = parse_variable_declarations(text)
        except LogicError as exc:
            messagebox.showerror("Variables not applied", str(exc), parent=window)
            return False
        if variables == tree.variables:
            return True
        push_history()
        tree.variables = variables
        panel_status.config(text=f"variables: {len(variables)} declared")
        draw_all(); refresh_highlights(); schedule_title()
        return True

    def open_variables():
        if not commit_panel(): return None
        win = tk.Toplevel(window); win.title("Variables")
        win.geometry("420x360"); win.configure(bg=C["panel"])
        tk.Label(win, text="One per line:  name = true / 0 / \"text\"",
                 bg=C["panel"], fg=C["text_dim"], font=MONO_SM,
                 anchor="w").pack(fill=tk.X, padx=14, pady=(12, 4))
        box = tk.Text(win, bg=C["row"], fg=C["text"], font=MONO, relief=tk.FLAT,
                      highlightthickness=1, highlightbackground=C["border_mid"])
        box.pack(fill=tk.BOTH, expand=True, padx=14, pady=4)
        box.insert("1.0", format_variables(tree.variables))
        row = tk.Frame(win, bg=C["panel"]); row.pack(fill=tk.X, padx=14, pady=12)
        tk.Button(row, text="apply", bg=C["blood_faint"], fg=C["blood"],
                  relief=tk.FLAT, font=MONO_SM,
                  command=lambda: apply_variables_text(box.get("1.0", "end-1c"))
                  and win.destroy()).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
        tk.Button(row, text="cancel", bg=C["section"], fg=C["blood"],
                  relief=tk.FLAT, font=MONO_SM, command=win.destroy
                  ).pack(side=tk.LEFT, expand=True, fill=tk.X)
        win.bind("<Escape>", lambda e: win.destroy())
        return win

    def export_to(fmt, path):
        """Export the committed tree to ``path``. True when written."""
        if not commit_panel(): return False
        try:
            result = export_tree(tree, fmt)
        except ExportError as exc:
            messagebox.showerror("Cannot export", str(exc), parent=window)
            return False
        if doc.path and os.path.abspath(path) == os.path.abspath(doc.path):
            messagebox.showerror(
                "Cannot export",
                "That is the dialogue file itself; choose another file.",
                parent=window)
            return False
        try:
            write_export_text(path, result.text)
        except OSError as exc:
            messagebox.showerror("Cannot export", str(exc), parent=window)
            return False
        note = f"exported {fmt}: {path}"
        if result.warnings:
            note += f" ({len(result.warnings)} warning(s))"
            messagebox.showwarning("Export warnings",
                                   "\n".join(result.warnings), parent=window)
        panel_status.config(text=note)
        return True

    def open_export():
        if not commit_panel(): return None
        win = tk.Toplevel(window); win.title("Export")
        win.geometry("340x240"); win.configure(bg=C["panel"])
        tk.Label(win, text="Format", bg=C["panel"], fg=C["text_dim"],
                 font=MONO_SM, anchor="w").pack(fill=tk.X, padx=14, pady=(12, 4))
        fmt_var = tk.StringVar(value="yarn")
        for fmt, label in [("yarn", "Yarn Spinner (.yarn)"),
                           ("ink", "Ink (.ink)"),
                           ("qa", "Dialogue QA Evaluator (.json)"),
                           ("localisation", "Localisation Tool (.json)")]:
            tk.Radiobutton(win, text=label, value=fmt, variable=fmt_var,
                           bg=C["panel"], fg=C["text"], font=MONO_SM,
                           activebackground=C["panel"], anchor="w"
                           ).pack(fill=tk.X, padx=14)
        extensions = {"yarn": ".yarn", "ink": ".ink",
                      "qa": ".json", "localisation": ".json"}

        def _save():
            fmt = fmt_var.get()
            path = filedialog.asksaveasfilename(
                parent=win, defaultextension=extensions[fmt],
                filetypes=[(fmt, "*" + extensions[fmt]), ("All files", "*.*")])
            if path and export_to(fmt, path):
                win.destroy()

        row = tk.Frame(win, bg=C["panel"]); row.pack(fill=tk.X, padx=14, pady=12)
        tk.Button(row, text="export…", bg=C["blood_faint"], fg=C["blood"],
                  relief=tk.FLAT, font=MONO_SM, command=_save
                  ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
        tk.Button(row, text="cancel", bg=C["section"], fg=C["blood"],
                  relief=tk.FLAT, font=MONO_SM, command=win.destroy
                  ).pack(side=tk.LEFT, expand=True, fill=tk.X)
        win.bind("<Escape>", lambda e: win.destroy())
        return win

    # ── PLAYTEST ──────────────────────────────────────────────────────────────────
    def _refresh_playtest():
        if _playtest is None or not _playtest_widgets:
            return
        node = _playtest.current
        _playtest_widgets["speaker"].config(
            text=node.speaker if node else "Playtest")
        _playtest_widgets["text"].config(
            text=node.text if node else "No current node.")
        _playtest_widgets["error"].config(text=_playtest.error or "")
        stats = _playtest.stats
        state_text = " · ".join(f"{k}={v!r}" for k, v in _playtest.state.items())
        _playtest_widgets["stats"].config(
            text=(f"visited {stats['visited']}/{stats['total']} · "
                  f"endings {stats['endings']} · steps {stats['steps']}"
                  + (f"\n{state_text}" if state_text else "")))
        history = _playtest_widgets["history"]
        history.delete(0, tk.END)
        for nid in _playtest.history:
            history.insert(tk.END, nid)
        if _playtest.history:
            history.see(tk.END)
        choices = _playtest_widgets["choices"]
        for child in choices.winfo_children():
            child.destroy()
        if node and not _playtest.at_ending:
            for index, choice, available, reason in _playtest.choice_status():
                label = choice.text or f"Choice {index + 1}"
                if not available:
                    label += f"  ({reason})"
                tk.Button(choices, text=label,
                          bg=C["blood_faint"] if available else C["section"],
                          fg=C["blood"] if available else C["text_muted"],
                          relief=tk.FLAT, font=MONO, anchor="w",
                          state=tk.NORMAL if available else tk.DISABLED,
                          command=lambda i=index: playtest_choose(i)
                          ).pack(fill=tk.X, pady=(0, 4))
        elif node:
            tk.Label(choices, text="— ending —", bg=C["panel"], fg=C["blood"],
                     font=MONO).pack(pady=4)
        if _playtest.stuck:
            tk.Label(choices, text="— stuck: every choice is locked —",
                     bg=C["panel"], fg=C["blood"], font=MONO).pack(pady=4)
        draw_all()

    def playtest_choose(index):
        if _playtest is None: return False
        result = _playtest.choose(index)
        _refresh_playtest()
        return result

    def playtest_back():
        if _playtest is None: return False
        result = _playtest.back()
        _refresh_playtest()
        return result

    def playtest_restart():
        if _playtest is None: return False
        result = _playtest.restart()
        _refresh_playtest()
        return result

    def playtest_state():
        if _playtest is None: return None
        return {"current": _playtest.current_id,
                "history": list(_playtest.history),
                "visited": set(_playtest.visited),
                "endings": set(_playtest.endings),
                "error": _playtest.error, "stats": _playtest.stats,
                "state": dict(_playtest.state),
                "at_ending": _playtest.at_ending, "stuck": _playtest.stuck}

    def open_playtest():
        global _playtest, _playtest_win, _playtest_widgets
        if not commit_panel(): return None
        if _playtest_win is not None and tk.Toplevel.winfo_exists(_playtest_win):
            _playtest_win.lift(); _playtest_win.focus_force()
            return _playtest
        _playtest = PlaytestSession(tree)
        win = tk.Toplevel(window); _playtest_win = win
        win.title("Playtest"); win.geometry("460x560"); win.configure(bg=C["panel"])
        speaker = tk.Label(win, text="", bg=C["panel"], fg=C["blood"],
                           font=("Georgia", 13, "bold"), anchor="w")
        speaker.pack(fill=tk.X, padx=14, pady=(14, 2))
        text = tk.Label(win, text="", bg=C["panel"], fg=C["text"],
                        font=SERIF, anchor="w", justify=tk.LEFT, wraplength=420)
        text.pack(fill=tk.X, padx=14, pady=(0, 8))
        error = tk.Label(win, text="", bg=C["panel"], fg=C["blood_pale"],
                         font=MONO_SM, anchor="w", justify=tk.LEFT, wraplength=420)
        error.pack(fill=tk.X, padx=14)
        choices = tk.Frame(win, bg=C["panel"])
        choices.pack(fill=tk.X, padx=14, pady=8)
        tk.Label(win, text="History", bg=C["panel"], fg=C["text_dim"],
                 font=MONO_SM, anchor="w").pack(fill=tk.X, padx=14)
        history = tk.Listbox(win, height=7, bg=C["row"], fg=C["text"],
                             relief=tk.FLAT, font=MONO_SM, activestyle="none")
        history.pack(fill=tk.BOTH, expand=True, padx=14, pady=(2, 8))
        stats = tk.Label(win, text="", bg=C["panel"], fg=C["text_dim"], font=MONO_SM)
        stats.pack(padx=14, pady=(0, 8))
        row = tk.Frame(win, bg=C["panel"]); row.pack(fill=tk.X, padx=14, pady=(0, 14))
        for label, command in [("← back", playtest_back),
                               ("↻ restart", playtest_restart),
                               ("close", win.destroy)]:
            tk.Button(row, text=label, bg=C["section"], fg=C["blood"],
                      relief=tk.FLAT, font=MONO_SM, command=command
                      ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))

        def _closed(_event=None):
            global _playtest, _playtest_win, _playtest_widgets
            if _event is None or _event.widget is win:
                _playtest = None; _playtest_win = None; _playtest_widgets = {}
                draw_all()
        win.bind("<Destroy>", _closed)
        win.bind("<Escape>", lambda e: win.destroy())
        _playtest_widgets = {"speaker": speaker, "text": text, "error": error,
                             "choices": choices, "history": history, "stats": stats}
        _refresh_playtest()
        return _playtest

    # ── VALIDATE ──────────────────────────────────────────────────────────────────
    def run_validation():
        """Structured issues plus legacy report sections (no string parsing)."""
        issues = validate_tree(tree)
        def lines(code, fmt):
            return [fmt(i) for i in issues if i.code == code]
        return {
            "broken": lines("broken_link", lambda i: f"  [{i.node_id}] {i.message}"),
            "unreachable": lines("unreachable", lambda i: f"  [{i.node_id}]"),
            "dead_ends": lines("dead_end",
                               lambda i: f"  [{i.node_id}]  {tree.nodes[i.node_id].text[:40]}\u2026"),
            "errors": [i for i in issues if i.severity == "error"],
            "warnings": [i for i in issues if i.severity == "warning"],
            "info": [i for i in issues if i.severity == "info"],
            "_issues": issues,
        }

    def open_validate():
        global _highlights_suppressed
        if not commit_panel(): return
        _highlights_suppressed = False
        report = run_validation()
        issues = report["_issues"]
        refresh_highlights(redraw=False); draw_all()
        win = tk.Toplevel(window); win.title("Validation Report")
        win.geometry("520x480"); win.configure(bg=C["panel"]); win.resizable(False, True)
        n_err, n_warn = len(report["errors"]), len(report["warnings"])
        header = ("✓ No errors or warnings" if not (n_err or n_warn)
                  else f"⚠ {n_err} error(s), {n_warn} warning(s)")
        tk.Label(win, text=header, bg=C["panel"],
                 fg=C["blood"] if not (n_err or n_warn) else C["blood_pale"],
                 font=("Consolas", 11)).pack(pady=(14, 6))
        tk.Label(win, text="double-click an issue to jump to its node",
                 bg=C["panel"], fg=C["text_dim"], font=MONO_SM).pack(pady=(0, 6))
        fr = tk.Frame(win, bg=C["panel"]); fr.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        sb = ttk.Scrollbar(fr, style="Vertical.TScrollbar"); sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb = tk.Listbox(fr, bg=C["row"], fg=C["text"], relief=tk.FLAT,
                        font=("Consolas", 9), yscrollcommand=sb.set,
                        selectbackground=C["blood"], selectforeground=C["panel"],
                        activestyle="none", borderwidth=0)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sb.config(command=lb.yview)
        issue_nodes = []
        for issue in issues:
            where = f"[{issue.node_id}] " if issue.node_id else ""
            lb.insert(tk.END, f"{issue.severity} {issue.code} {where}{issue.message}")
            issue_nodes.append(issue.node_id)
        if not issues:
            lb.insert(tk.END, "  no issues")
            issue_nodes.append(None)

        def _jump_selected(_event=None):
            sel = lb.curselection()
            index = sel[0] if sel else next(
                (i for i, nid in enumerate(issue_nodes) if nid), None)
            if index is not None and issue_nodes[index]:
                if jump_to_node(issue_nodes[index]):
                    win.destroy()

        lb.bind("<Double-Button-1>", _jump_selected)
        lb.bind("<Return>", _jump_selected)
        btn_row = tk.Frame(win, bg=C["panel"]); btn_row.pack(fill=tk.X, padx=12, pady=(0, 12))
        if any(issue_nodes):
            tk.Button(btn_row, text="→ Jump to issue", bg=C["blood_faint"], fg=C["blood"],
                      relief=tk.FLAT, font=("Consolas", 9), command=_jump_selected
                      ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))

        def _clear_errors():
            global _error_nodes, _highlights_suppressed
            _error_nodes = set(); _highlights_suppressed = True
            draw_all(); win.destroy()
        tk.Button(btn_row, text="Clear highlights", bg=C["section"], fg=C["blood"],
                  relief=tk.FLAT, font=("Consolas", 9), command=_clear_errors
                  ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
        tk.Button(btn_row, text="Close", bg=C["section"], fg=C["blood"],
                  relief=tk.FLAT, font=("Consolas", 9), command=win.destroy
                  ).pack(side=tk.LEFT, expand=True, fill=tk.X)
        win.bind("<Escape>", lambda e: win.destroy())

    # ── SEARCH ────────────────────────────────────────────────────────────────────
    _search_win = None

    def open_search():
        global _search_win
        if _search_win and tk.Toplevel.winfo_exists(_search_win):
            _search_win.lift(); _search_win.focus_force(); return
        _search_win = win = tk.Toplevel(window)
        win.title("Find Node"); win.geometry("380x400"); win.configure(bg=C["panel"])
        q_var = tk.StringVar()
        q_entry = _entry(win, textvariable=q_var)
        q_entry.pack(fill=tk.X, padx=10, pady=10, ipady=5); q_entry.focus_set()
        lf = tk.Frame(win, bg=C["panel"]); lf.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0,10))
        sb  = ttk.Scrollbar(lf, style="Vertical.TScrollbar"); sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb  = tk.Listbox(lf, bg=C["row"], fg=C["text"], selectbackground=C["blood"],
                          selectforeground=C["panel"], relief=tk.FLAT, font=("Consolas",9),
                          yscrollcommand=sb.set, activestyle="none", borderwidth=0)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sb.config(command=lb.yview)
        tk.Label(win, text="↵ jump  ·  Esc close", bg=C["panel"], fg=C["text_dim"],
                 font=("Consolas",7)).pack(pady=(0,6))
        _ids = []
        def _search(*_):
            q = q_var.get().strip().lower(); lb.delete(0, tk.END); _ids.clear()
            for nid, node in tree.nodes.items():
                if q in nid.lower() or q in node.speaker.lower() or q in node.text.lower() or any(q in c.text.lower() for c in node.choices):
                    lb.insert(tk.END, f"[{nid}]  {node.speaker}: {node.text[:42]}{'…' if len(node.text)>42 else ''}")
                    _ids.append(nid)
            if not _ids: lb.insert(tk.END, "  no results")
        def _jump(e=None):
            sel = lb.curselection()
            if sel and sel[0] < len(_ids): jump_to_node(_ids[sel[0]]); win.focus_force()
        q_var.trace_add("write", _search)
        lb.bind("<Double-Button-1>", _jump); lb.bind("<Return>", _jump)
        q_entry.bind("<Return>", lambda e: (lb.selection_set(0) if lb.size() > 0 else None, _jump()))
        win.bind("<Escape>", lambda e: win.destroy()); _search()


    # ── THEME CUSTOMIZATION ───────────────────────────────────────────────────
    _COLOR_OPTS = ("bg", "fg", "highlightbackground", "highlightcolor",
                   "insertbackground", "selectbackground", "selectforeground",
                   "activebackground", "activeforeground", "disabledforeground",
                   "disabledbackground", "readonlybackground", "troughcolor")

    def apply_theme(preset=None, custom=None, save=True):
        """Apply a preset and/or manual role colours live, without restart.

        Existing widgets are recoloured by mapping every old palette value
        to its new one; the canvas redraws from C directly. The choice is
        persisted to the user theme config unless save=False.
        """
        global _theme_state
        if preset is not None:
            _theme_state["preset"] = preset if preset in _theme.PRESETS \
                else _theme.DEFAULT_PRESET
        if custom is not None:
            _theme_state["custom"] = _theme.validate_custom(custom)
        old = dict(C)
        new = _theme.resolve_palette(_theme_state["preset"],
                                     _theme_state["custom"])
        C.update(new)
        SPEAKER_TABS.update({"Geralt": C["blood"], "Villager": C["blood_dim"],
                             "Геральт": C["blood"],
                             "Крестьянин": C["blood_dim"]})
        color_map = {}
        for key in _theme.PALETTE_KEYS:
            color_map.setdefault(old[key].lower(), new[key])
        stack = [window]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            for opt in _COLOR_OPTS:
                try:
                    current = _theme.normalize_color(str(widget.cget(opt)))
                except tk.TclError:
                    continue
                if current in color_map and color_map[current] != current:
                    try:
                        widget.configure(**{opt: color_map[current]})
                    except tk.TclError:
                        pass
        window.configure(bg=C["panel"])
        toolbar.configure(bg=C["section"],
                          highlightbackground=C["border_dark"])
        main_frame.configure(bg=C["panel"])
        canvas.configure(bg=C["sky"])
        for frame in (panel_outer, panel_canvas, panel):
            frame.configure(bg=C["panel"])
        _configure_styles()
        draw_all()
        if save:
            try:
                _theme.save_theme(_theme_state["preset"],
                                  _theme_state["custom"], _theme_config_path)
            except OSError:
                pass  # theme still applies for this session
        return {"preset": _theme_state["preset"],
                "custom": dict(_theme_state["custom"])}

    def open_theme():
        global _theme_win
        if _theme_win and tk.Toplevel.winfo_exists(_theme_win):
            _theme_win.lift(); _theme_win.focus_force(); return
        _theme_win = win = tk.Toplevel(window)
        win.title("Theme"); win.geometry("470x680")
        win.configure(bg=C["panel"])
        tk.Label(win, text="Theme", bg=C["panel"], fg=C["text"],
                 font=("Georgia", 13, "bold")).pack(anchor="w", padx=16,
                                                    pady=(14, 2))
        status = tk.Label(win, text="", bg=C["panel"], fg=C["text_dim"],
                          font=MONO_SM)
        status.pack(anchor="w", padx=16, pady=(0, 10))

        tk.Label(win, text="PRESETS", bg=C["panel"], fg=C["blood"],
                 font=MONO_SM).pack(anchor="w", padx=16)
        preset_frame = tk.Frame(win, bg=C["panel"])
        preset_frame.pack(fill=tk.X, padx=16, pady=(4, 12))
        for i, name in enumerate(_theme.PRESETS):
            pal = _theme.PRESETS[name]
            btn = tk.Button(
                preset_frame, text=name, bg=pal["section"], fg=pal["text"],
                relief=tk.FLAT, font=MONO, cursor="hand2",
                highlightthickness=2, highlightbackground=pal["blood_dim"],
                activebackground=pal["blood_faint"],
                activeforeground=pal["text"],
                command=lambda n=name: _pick_preset(n))
            btn.grid(row=i // 2, column=i % 2, sticky="ew", padx=3, pady=3)
        preset_frame.columnconfigure(0, weight=1)
        preset_frame.columnconfigure(1, weight=1)

        tk.Label(win, text="CUSTOM COLOURS  (click a swatch, or type hex "
                           "and press Enter)",
                 bg=C["panel"], fg=C["blood"], font=MONO_SM).pack(
                     anchor="w", padx=16)
        rows_frame = tk.Frame(win, bg=C["panel"])
        rows_frame.pack(fill=tk.X, padx=16, pady=(4, 12))
        swatches, hex_vars = {}, {}
        for role, (label, _key) in _theme.CUSTOM_ROLES.items():
            row = tk.Frame(rows_frame, bg=C["row"])
            row.pack(fill=tk.X, pady=1)
            tk.Label(row, text=label, bg=C["row"], fg=C["text"], font=MONO,
                     width=24, anchor="w").pack(side=tk.LEFT, padx=8, pady=4)
            swatch = tk.Button(row, text="  ", relief=tk.FLAT, cursor="hand2",
                               highlightthickness=1,
                               highlightbackground=C["border_mid"],
                               command=lambda r=role: _pick_color(r))
            swatch.pack(side=tk.LEFT, padx=(0, 8), pady=4)
            swatches[role] = swatch
            var = tk.StringVar()
            hex_vars[role] = var
            entry = tk.Entry(row, textvariable=var, bg=C["row"],
                             fg=C["text_mono"], relief=tk.FLAT, font=MONO,
                             width=10, insertbackground=C["text"],
                             highlightthickness=1,
                             highlightbackground=C["border_mid"])
            entry.pack(side=tk.LEFT, pady=4)
            entry.bind("<Return>", lambda e, r=role: _type_color(r))

        def _refresh():
            custom = _theme_state["custom"]
            status.config(
                text=f"Current: {_theme_state['preset']}"
                     + (f" + {len(custom)} custom colour(s)" if custom else "")
                     + "  ·  saved automatically")
            for role in _theme.CUSTOM_ROLES:
                color = _theme.role_color(C, role)
                swatches[role].configure(bg=color, activebackground=color)
                hex_vars[role].set(color)

        def _pick_preset(name):
            apply_theme(preset=name, custom={})
            _refresh()

        def _pick_color(role):
            _rgb, hex_color = colorchooser.askcolor(
                color=_theme.role_color(C, role),
                title=_theme.CUSTOM_ROLES[role][0], parent=win)
            if hex_color:
                custom = dict(_theme_state["custom"])
                custom[role] = hex_color
                apply_theme(custom=custom)
                _refresh()

        def _type_color(role):
            color = _theme.normalize_color(hex_vars[role].get())
            if not color:
                status.config(text=f"Not a hex colour: {hex_vars[role].get()}"
                                   "  (use #rrggbb)")
                return
            custom = dict(_theme_state["custom"])
            custom[role] = color
            apply_theme(custom=custom)
            _refresh()

        btn_row = tk.Frame(win, bg=C["panel"])
        btn_row.pack(fill=tk.X, padx=16, pady=(0, 12))
        tk.Button(btn_row, text="Reset custom colours", bg=C["section"],
                  fg=C["text"], relief=tk.FLAT, font=MONO_SM, cursor="hand2",
                  activebackground=C["blood_faint"],
                  activeforeground=C["blood_pale"],
                  command=lambda: (apply_theme(custom={}), _refresh())
                  ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(btn_row, text="Reset all", bg=C["section"], fg=C["text"],
                  relief=tk.FLAT, font=MONO_SM, cursor="hand2",
                  activebackground=C["blood_faint"],
                  activeforeground=C["blood_pale"],
                  command=lambda: (apply_theme(
                      preset=_theme.DEFAULT_PRESET, custom={}), _refresh())
                  ).pack(side=tk.LEFT)
        tk.Button(win, text="Close", bg=C["section"], fg=C["blood"],
                  relief=tk.FLAT, font=MONO, cursor="hand2",
                  activebackground=C["blood_faint"],
                  activeforeground=C["blood_pale"],
                  command=win.destroy).pack(fill=tk.X, padx=16, pady=(0, 14))
        _refresh()
        win.bind("<Escape>", lambda e: win.destroy())

    # ── KEYBOARD SHORTCUTS HELP ───────────────────────────────────────────────
    SHORTCUTS = [
        ("Ctrl+O", "open dialogue (JSON, Yarn or Ink)"),
        ("Ctrl+S", "save"),
        ("Ctrl+Shift+S", "save as"),
        ("Ctrl+N", "new dialogue"),
        ("Ctrl+F", "find node"),
        ("Ctrl+Z", "undo"),
        ("Ctrl+Y / Ctrl+Shift+Z", "redo"),
        ("Ctrl+C / Ctrl+V", "copy / paste selected nodes"),
        ("Ctrl+L", "auto layout (undoable)"),
        ("Ctrl+T", "theme settings (presets and custom colours)"),
        ("F1", "this shortcuts window"),
        ("F2", "rename selected node inline"),
        ("Delete", "delete selected nodes (asks first)"),
        ("Home", "fit whole graph to view"),
        ("Arrow keys", "move selection by 10 px"),
        ("Mouse wheel", "zoom"),
        ("Middle drag / Ctrl+drag", "pan canvas"),
        ("Shift+click / drag empty area", "multi-select"),
        ("Double-click node", "rename inline"),
        ("Right-click node", "context menu"),
        ("Esc", "close dialog"),
    ]
    _shortcuts_win = None

    def open_shortcuts():
        global _shortcuts_win
        if _shortcuts_win and tk.Toplevel.winfo_exists(_shortcuts_win):
            _shortcuts_win.lift(); _shortcuts_win.focus_force(); return
        _shortcuts_win = win = tk.Toplevel(window)
        win.title("Keyboard Shortcuts"); win.geometry("580x640")
        win.configure(bg=C["panel"])
        tk.Label(win, text="Keyboard shortcuts", bg=C["panel"], fg=C["text"],
                 font=("Georgia", 13, "bold")).pack(anchor="w", padx=16, pady=(14, 8))
        body = tk.Frame(win, bg=C["panel"]); body.pack(fill=tk.BOTH, expand=True, padx=16)
        for keys, what in SHORTCUTS:
            row = tk.Frame(body, bg=C["row"]); row.pack(fill=tk.X, pady=1)
            tk.Label(row, text=keys, bg=C["row"], fg=C["blood_pale"],
                     font=("Consolas", 9, "bold"), width=30, anchor="w"
                     ).pack(side=tk.LEFT, padx=8, pady=3)
            tk.Label(row, text=what, bg=C["row"], fg=C["text"],
                     font=("Consolas", 9), anchor="w").pack(side=tk.LEFT, pady=3)
        tk.Button(win, text="Close", bg=C["section"], fg=C["blood"], relief=tk.FLAT,
                  font=("Consolas", 9), command=win.destroy).pack(
                      fill=tk.X, padx=16, pady=12)
        win.bind("<Escape>", lambda e: win.destroy())

    window.bind("<Control-f>", lambda e: open_search()); window.bind("<Control-F>", lambda e: open_search())

    window.bind("<Control-s>", quick_save)
    window.bind("<Control-S>", lambda e: (save_json(), "break")[1])
    window.bind("<Control-o>", lambda e: (open_json(), "break")[1])
    window.bind("<Control-O>", lambda e: (open_json(), "break")[1])
    def _typing():
        focus = window.focus_get()
        return focus is not None and focus.winfo_class() in (
            "Entry", "Text", "TCombobox", "Listbox")

    def _key(action):
        def handler(_event=None):
            if _typing():
                return None
            action()
            return "break"
        return handler

    window.bind("<Delete>", _key(lambda: delete_selected(confirm=True)))
    window.bind("<F2>", _key(lambda: _on_node_double_click()))
    window.bind("<Home>", _key(fit_to_view))
    window.bind("<Control-l>", _key(auto_layout))
    window.bind("<Control-L>", _key(auto_layout))
    window.bind("<Left>", _key(lambda: move_selected(-10, 0)))
    window.bind("<Right>", _key(lambda: move_selected(10, 0)))
    window.bind("<Up>", _key(lambda: move_selected(0, -10)))
    window.bind("<Down>", _key(lambda: move_selected(0, 10)))
    window.bind("<Control-c>", _key(copy_selection))
    window.bind("<Control-C>", _key(copy_selection))
    window.bind("<Control-v>", _key(paste_selection))
    window.bind("<Control-V>", _key(paste_selection))
    window.bind("<F1>", lambda e: (open_shortcuts(), "break")[1])
    window.bind("<Control-t>", lambda e: (open_theme(), "break")[1])
    window.bind("<Control-T>", lambda e: (open_theme(), "break")[1])
    window.bind("<Control-n>", lambda e: (new_dialogue(), "break")[1])
    window.bind("<Control-N>", lambda e: (new_dialogue(), "break")[1])
    window.protocol("WM_DELETE_WINDOW", request_close)
    if window.tk.call("tk", "windowingsystem") == "aqua":  # Cmd-Q on macOS
        window.createcommand("::tk::mac::Quit", request_close)
    window.bind("<Destroy>", _on_destroy, add="+")

    # ── TOOLBAR ACTIONS ── (populated here, once every action exists)
    for _label, _cmd in [("open", open_json), ("save", save_current),
                         ("validate", open_validate),
                         ("playtest", open_playtest),
                         ("auto layout", auto_layout),
                         ("fit view", fit_to_view),
                         ("theme", open_theme),
                         ("shortcuts", open_shortcuts)]:
        tk.Button(toolbar, text=_label, bg=C["row"], fg=C["text_dim"],
                  relief=tk.FLAT, font=MONO_SM, cursor="hand2", command=_cmd,
                  highlightthickness=1, highlightbackground=C["border_mid"],
                  activebackground=C["blood_faint"],
                  activeforeground=C["blood_pale"],
                  padx=10, pady=3).pack(side=tk.LEFT, padx=(0, 6), pady=6)

    # ── START ──
    init_positions()
    demo_loaded = os.path.exists(DATA_FILE) and not _startup_error
    _clear_panel()
    doc.mark_saved(_snapshot(), DATA_FILE if demo_loaded else None)
    draw_all(); refresh_highlights()
    _autosave_job = window.after(AUTOSAVE_MS, _autosave_tick)
    if start_mainloop:
        window.after(200, offer_recovery)
    def _set_selected(nid):
        global selected_node_id, selected_node_ids
        if not commit_panel(): return
        selected_node_id = nid
        selected_node_ids = {nid} if nid in tree.nodes else set()
        if nid in tree.nodes:
            _load_node_to_panel(nid)
        draw_all()

    def _set_selected_ids(ids):
        if not commit_panel(): return
        set_selection(ids)
        draw_all()
    _ui_actions = {"auto_layout": auto_layout, "add_node": add_node, "delete_node": delete_node, "undo": undo,
                    "redo": redo, "save_node": save_node,
                    "rename_node_id": rename_node_id, "set_selected": _set_selected,
                    "open_json": open_json, "save_json": save_json,
                    "save_json_as": save_json, "save_current": save_current,
                    "new_dialogue": new_dialogue, "close_window": request_close,
                    "open_validate": open_validate,
                    "refresh_highlights": refresh_highlights,
                    "jump_to_node": jump_to_node, "run_validation": run_validation,
                    "draw_all": draw_all, "revert_panel": revert_panel,
                    "commit_panel": commit_panel, "is_dirty": is_dirty,
                    "quick_save": quick_save, "request_close": request_close,
                    "autosave_now": autosave_now, "offer_recovery": offer_recovery,
                    "confirm_discard": confirm_discard,
                    "get_selected": get_selected,
                    "set_selected_ids": _set_selected_ids,
                    "delete_selected": delete_selected,
                    "copy_selection": copy_selection,
                    "paste_selection": paste_selection,
                    "move_selected": move_selected,
                    "fit_to_view": fit_to_view,
                    "create_and_link": create_and_link,
                    "open_playtest": open_playtest,
                    "open_variables": open_variables,
                    "apply_variables_text": apply_variables_text,
                    "open_export": open_export,
                    "open_shortcuts": open_shortcuts,
                    "open_theme": open_theme,
                    "apply_theme": apply_theme,
                    "get_theme": lambda: {"preset": _theme_state["preset"],
                                          "custom": dict(_theme_state["custom"])},
                    "export_to": export_to,
                    "playtest_choose": playtest_choose,
                    "playtest_back": playtest_back,
                    "playtest_restart": playtest_restart,
                    "playtest_state": playtest_state}
    if start_mainloop:
        window.mainloop()
    return window


if __name__ == "__main__":
    main()
