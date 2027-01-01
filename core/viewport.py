"""What to draw: viewport culling and level of detail (no Tkinter dependency).

Rectangles are ``(x1, y1, x2, y2)`` in world coordinates.
"""

from __future__ import annotations

Rect = tuple[float, float, float, float]

FULL_SCALE = 0.55    # all text, curved edges and labels
SIMPLE_SCALE = 0.3   # box and node ID only; below this, a plain box
MIN_GRID_PX = 16     # grid lines closer than this are thinned out


def view_rect(width: float, height: float, offset_x: float, offset_y: float,
              scale: float, margin: float = 0.0) -> Rect:
    """The visible world area, grown by ``margin`` screens on every side."""
    return ((-offset_x - margin * width) / scale, (-offset_y - margin * height) / scale,
            (width * (1 + margin) - offset_x) / scale,
            (height * (1 + margin) - offset_y) / scale)


def contains(outer: Rect, inner: Rect) -> bool:
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def visible_nodes(positions: dict, rect: Rect, pad: float = 10) -> list[str]:
    """IDs of boxes touching ``rect``. ``pad`` covers highlight outlines."""
    x1, y1, x2, y2 = rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad
    return [nid for nid, p in positions.items()
            if p["x1"] <= x2 and p["x2"] >= x1 and p["y1"] <= y2 and p["y2"] >= y1]


def edge_visible(source: dict, target: dict, rect: Rect) -> bool:
    """Whether the edge from ``source`` (bottom) to ``target`` (top) can show.

    The curve stays inside the box spanned by its two ends.
    """
    ax, bx = (source["x1"] + source["x2"]) / 2, (target["x1"] + target["x2"]) / 2
    ay, by = source["y2"], target["y1"]
    return (min(ax, bx) <= rect[2] and max(ax, bx) >= rect[0]
            and min(ay, by) <= rect[3] and max(ay, by) >= rect[1])


def detail_level(scale: float) -> str:
    if scale >= FULL_SCALE:
        return "full"
    return "simple" if scale >= SIMPLE_SCALE else "box"


def grid_step(scale: float, base: float = 32) -> float:
    """Screen distance between grid lines, doubled until it is not too dense."""
    step = base * scale
    while step < MIN_GRID_PX:
        step *= 2
    return step


def rects_overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def visible_node_ids(positions: dict, rect: Rect, margin: float = 0.0) -> list[str]:
    """Linear-scan reference for :class:`GridIndex` (same result, O(all))."""
    view = (rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
    return [nid for nid, p in positions.items()
            if rects_overlap((p["x1"], p["y1"], p["x2"], p["y2"]), view)]


class GridIndex:
    """Uniform-grid spatial index over node boxes.

    ``query`` cost tracks the viewport instead of the whole tree, unlike
    :func:`visible_nodes`. Results keep the insertion order of
    ``positions`` so drawing order does not change. The index is a
    snapshot: rebuild it after positions change.
    """

    def __init__(self, positions: dict, cell: float = 512.0):
        self.cell = float(cell) if cell > 0 else 512.0
        self.positions = positions
        self._order = {nid: i for i, nid in enumerate(positions)}
        self._cells: dict[tuple[int, int], list[str]] = {}
        for nid, p in positions.items():
            for cx in range(self._col(p["x1"]), self._col(p["x2"]) + 1):
                for cy in range(self._row(p["y1"]), self._row(p["y2"]) + 1):
                    self._cells.setdefault((cx, cy), []).append(nid)

    def _col(self, x: float) -> int:
        return int(x // self.cell)

    def _row(self, y: float) -> int:
        return int(y // self.cell)

    def query(self, rect: Rect, margin: float = 0.0) -> list[str]:
        view = (rect[0] - margin, rect[1] - margin,
                rect[2] + margin, rect[3] + margin)
        seen: set[str] = set()
        out: list[str] = []
        for cx in range(self._col(view[0]), self._col(view[2]) + 1):
            for cy in range(self._row(view[1]), self._row(view[3]) + 1):
                for nid in self._cells.get((cx, cy), ()):
                    if nid in seen:
                        continue
                    seen.add(nid)
                    p = self.positions[nid]
                    if rects_overlap((p["x1"], p["y1"], p["x2"], p["y2"]), view):
                        out.append(nid)
        out.sort(key=self._order.__getitem__)
        return out

    def __len__(self) -> int:
        return len(self.positions)
