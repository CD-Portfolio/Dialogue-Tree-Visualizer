"""Layout and canvas benchmark on synthetic trees.

    python bench/bench.py [--sizes 500 2000 5000] [--no-gui]

The GUI part drives the real editor with generated mouse events and needs a
display (``xvfb-run -a python bench/bench.py``). Times depend on the machine.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dialogue_tree import save_dialogue_to_json  # noqa: E402
from core.layout import compute_positions  # noqa: E402
from core.synthetic import synthetic_tree  # noqa: E402
from core.validation import validate_tree  # noqa: E402
from core.viewport import GridIndex, visible_nodes  # noqa: E402


def timed(action) -> float:
    start = time.perf_counter()
    action()
    return (time.perf_counter() - start) * 1000


def median(values: list[float]) -> float:
    return sorted(values)[len(values) // 2]


def overlaps(positions: dict) -> int:
    """Pairs of overlapping node boxes (sweep over x)."""
    boxes = sorted((p["x1"], p["x2"], p["y1"], p["y2"]) for p in positions.values())
    count, active = 0, []
    for x1, x2, y1, y2 in boxes:
        active = [a for a in active if a[0] > x1]
        count += sum(1 for _, ay1, ay2 in active if ay1 < y2 and y1 < ay2)
        active.append((x2, y1, y2))
    return count


def layout_row(size: int) -> str:
    tree = synthetic_tree(size)
    result: dict = {}
    ms = timed(lambda: result.update(compute_positions(tree, 1060)))
    width = max(p["x2"] for p in result.values()) - min(p["x1"] for p in result.values())
    height = max(p["y2"] for p in result.values()) - min(p["y1"] for p in result.values())
    root = result[tree.start_node_id]
    rect = (root["x1"] - 700, 0.0, root["x1"] + 900, 900.0)
    index = GridIndex(result)
    reps = 200
    grid_ms = timed(lambda: [index.query(rect, margin=240) for _ in range(reps)]) / reps
    linear_ms = timed(lambda: [visible_nodes(result, rect, pad=240)
                               for _ in range(reps)]) / reps
    return (f"{size:>6} nodes: layout {ms:7.1f} ms, {width:9.0f} x {height:7.0f} px, "
            f"{overlaps(result)} overlaps, viewport query grid {grid_ms:.3f} ms "
            f"vs linear {linear_ms:.3f} ms")


def gui_rows(sizes: list[int]) -> None:
    os.environ.setdefault("DTV_AUTOSAVE_DIR", tempfile.mkdtemp())
    import ui.main_window as editor

    editor.DATA_FILE = os.path.join(tempfile.mkdtemp(), "none.json")
    window = editor.main(start_mainloop=False)
    window.geometry("1400x860")
    window.update()
    canvas = editor.canvas
    for size in sizes:
        path = os.path.join(tempfile.mkdtemp(), "big.json")
        save_dialogue_to_json(synthetic_tree(size), path)
        editor.filedialog.askopenfilename = lambda **kw: path
        editor.messagebox.askyesnocancel = lambda *a, **kw: False

        def load():
            editor._ui_actions["open_json"]()
            window.update_idletasks()

        open_ms = timed(load)
        window.update()
        items = len(canvas.find_all())
        commands = len(window.tk.call("info", "commands"))

        def event(name, x, y, state=0):
            def run():
                canvas.event_generate(name, x=x, y=y, state=state)
                window.update_idletasks()
            return run

        event("<Button-2>", 400, 300)()
        pan = median([timed(event("<B2-Motion>", 400 - 15 * i, 300 - 8 * i, 0x200)) for i in range(1, 16)])
        event("<ButtonRelease-2>", 175, 180)()
        editor._ui_actions["fit_to_view"]()  # then back to a normal view
        editor.cam.update(scale=1.0, offset_x=0.0, offset_y=0.0)
        editor._ui_actions["draw_all"]()
        window.update()

        box = editor.node_positions[editor.tree.start_node_id]
        x, y = int((box["x1"] + box["x2"]) / 2), int((box["y1"] + box["y2"]) / 2)
        event("<Motion>", x, y)()  # Tk needs the pointer on the item before a press
        event("<Button-1>", x, y)()
        before = dict(editor.node_positions[editor.tree.start_node_id])
        drag = median([timed(event("<B1-Motion>", x + 3 * i, y + 2 * i, 0x100)) for i in range(1, 16)])
        event("<ButtonRelease-1>", x + 45, y + 30)()
        moved = editor.node_positions[editor.tree.start_node_id] != before
        drag_text = f"{drag:6.1f} ms" if moved else "BROKEN (node did not move)"
        zoom = median([timed(lambda: (editor._ui_actions["draw_all"](), window.update_idletasks()))
                       for _ in range(3)])
        fit = timed(lambda: (editor._ui_actions["fit_to_view"](), window.update_idletasks()))
        leaked = len(window.tk.call("info", "commands")) - commands
        # runs shortly after every edit: unsaved-changes check for the window title
        dirty = median([timed(editor._ui_actions["is_dirty"]) for _ in range(3)])
        check = timed(lambda: validate_tree(editor.tree))
        print(f"{size:>6} nodes: open {open_ms:7.0f} ms, pan step {pan:6.1f} ms, drag step "
              f"{drag_text}, redraw {zoom:6.1f} ms, fit-all {fit:6.0f} ms, "
              f"items at open {items:6}, Tcl commands gained {leaked}", flush=True)
        print(f"{'':>13} after an edit: dirty check {dirty:.0f} ms, validation {check:.0f} ms")
    window.destroy()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sizes", type=int, nargs="+", default=[500, 2000, 5000])
    parser.add_argument("--no-gui", action="store_true")
    args = parser.parse_args()
    for size in args.sizes:
        print(layout_row(size))
    if not args.no_gui:
        gui_rows(args.sizes)


if __name__ == "__main__":
    main()
