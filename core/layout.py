"""Breadth-first level layout for dialogue trees (no Tkinter dependency)."""

from __future__ import annotations

import math
from collections import deque

from .dialogue_tree import DialogueTree

NODE_W, NODE_H = 200, 108
LEVEL_GAP = 190
MIN_GAP = 40
TOP_MARGIN = 50
MIN_PER_ROW = 12  # narrower layers are never wrapped
FREE_GAP = 20  # clearance kept around a node placed next to existing ones


def compute_layout(tree: DialogueTree) -> tuple[dict[str, int], dict[int, list[str]]]:
    """Return ``(levels, order)``: BFS level per node and nodes per level.

    Nodes unreachable from the start share one level below the deepest
    reachable level (they are not stacked one per level). If there is no
    valid start node, every node is placed on level 0 so the graph is still
    visible instead of an empty canvas.
    """
    if not tree.nodes:
        return {}, {}
    if tree.start_node_id not in tree.nodes:
        order = {0: list(tree.nodes)}
        return {nid: 0 for nid in tree.nodes}, order

    levels: dict[str, int] = {tree.start_node_id: 0}
    order: dict[int, list[str]] = {}
    queue = deque([tree.start_node_id])
    while queue:
        current = queue.popleft()
        order.setdefault(levels[current], []).append(current)
        for choice in tree.nodes[current].choices:
            nxt = choice.next_node_id
            if nxt in tree.nodes and nxt not in levels:
                levels[nxt] = levels[current] + 1
                queue.append(nxt)

    orphans = [nid for nid in tree.nodes if nid not in levels]
    if orphans:
        orphan_level = max(order.keys(), default=0) + 1
        order[orphan_level] = orphans
        for nid in orphans:
            levels[nid] = orphan_level
    return levels, order


def compute_positions(
    tree: DialogueTree,
    canvas_width: float,
    node_w: float = NODE_W,
    node_h: float = NODE_H,
    level_gap: float = LEVEL_GAP,
) -> dict:
    """Node boxes for the canvas. Saved positions always win.

    Layers follow the graph depth. Nodes in a layer are ordered to reduce edge
    crossings, placed under their parents, and never overlap. A very wide layer
    wraps into several rows. Nodes without a saved position are moved aside if
    they would cover a saved one.
    """
    saved = {nid: dict(pos) for nid, pos in tree.positions.items()
             if nid in tree.nodes and pos}
    if len(saved) == len(tree.nodes):
        return {nid: saved[nid] for nid in tree.nodes}
    automatic = _layered(tree, canvas_width or 1, node_w, node_h, level_gap)
    if not saved:
        return automatic
    taken = Occupancy(node_w, node_h)
    for pos in saved.values():
        taken.add(pos)
    result = dict(saved)
    for nid, pos in automatic.items():
        if nid not in saved:
            result[nid] = taken.free_spot(pos["x1"], pos["y1"], node_w, node_h)
            taken.add(result[nid])
    return result


def _layered(tree: DialogueTree, canvas_width: float, node_w: float,
             node_h: float, level_gap: float) -> dict:
    levels, by_level = compute_layout(tree)
    layers = {level: list(ids) for level, ids in by_level.items()}
    order = [nid for level in sorted(layers) for nid in layers[level]]
    parents: dict[str, list[str]] = {nid: [] for nid in order}
    children: dict[str, list[str]] = {nid: [] for nid in order}
    for nid in order:
        for target in dict.fromkeys(c.next_node_id for c in tree.nodes[nid].choices):
            if target in parents and target != nid:
                parents[target].append(nid)
                children[nid].append(target)
    _reduce_crossings(layers, levels, parents, children)

    per_row = max(MIN_PER_ROW, math.ceil(math.sqrt(len(order))))
    step = node_w + MIN_GAP
    centre: dict[str, float] = {}
    positions: dict = {}
    y = float(TOP_MARGIN)
    for level in sorted(layers):
        wanted = {}
        for nid in layers[level]:
            above = [centre[p] for p in parents[nid] if p in centre and levels[p] < level]
            wanted[nid] = sum(above) / len(above) if above else canvas_width / 2
        ordered = sorted(layers[level], key=wanted.__getitem__)  # stable: ties keep order
        # A wide layer is dealt alternately into rows, so every row spans the same
        # width and stays under the parents instead of forming a staircase.
        count = math.ceil(len(ordered) / per_row)
        rows = [ordered[i::count] for i in range(count)]
        for number, row in enumerate(rows):
            # Closest non-overlapping centres: x[i+1] - x[i] >= step.
            shifted = _isotonic([wanted[nid] - i * step for i, nid in enumerate(row)])
            top = y + number * (node_h + MIN_GAP)
            for i, (nid, value) in enumerate(zip(row, shifted)):
                centre[nid] = value + i * step
                x1 = centre[nid] - node_w / 2
                positions[nid] = {"x1": x1, "y1": top, "x2": x1 + node_w, "y2": top + node_h}
        y += max(level_gap, node_h + MIN_GAP) + (len(rows) - 1) * (node_h + MIN_GAP)
    return positions


def _reduce_crossings(layers: dict, levels: dict, parents: dict, children: dict,
                      sweeps: int = 2) -> None:
    """Barycentre ordering: put each node near the average of its neighbours."""
    rank: dict[str, float] = {}

    def remember(level: int) -> None:
        for i, nid in enumerate(layers[level]):
            rank[nid] = (i + 0.5) / len(layers[level])

    for level in layers:
        remember(level)
    for _ in range(sweeps):
        for neighbours, ordering in ((parents, sorted(layers)),
                                     (children, sorted(layers, reverse=True))):
            for level in ordering:
                def barycentre(nid: str, neighbours: dict = neighbours, level: int = level):
                    near = [rank[n] for n in neighbours[nid] if levels[n] != level]
                    return sum(near) / len(near) if near else rank[nid]
                layers[level].sort(key=barycentre)
                remember(level)


def _isotonic(values: list[float]) -> list[float]:
    """Least-squares non-decreasing fit (pool adjacent violators)."""
    blocks: list[list[float]] = []  # [sum, count]
    for value in values:
        blocks.append([value, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            total, count = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
    return [total / count for total, count in blocks for _ in range(int(count))]


class Occupancy:
    """Spatial hash of node boxes, so overlap checks do not scan every node."""

    def __init__(self, node_w: float = NODE_W, node_h: float = NODE_H,
                 gap: float = FREE_GAP) -> None:
        self.cell_w, self.cell_h, self.gap = node_w + gap, node_h + gap, gap
        self.cells: dict[tuple[int, int], list[dict]] = {}

    def _keys(self, box: dict):
        for i in range(int((box["x1"] - self.gap) // self.cell_w),
                       int((box["x2"] + self.gap) // self.cell_w) + 1):
            for j in range(int((box["y1"] - self.gap) // self.cell_h),
                           int((box["y2"] + self.gap) // self.cell_h) + 1):
                yield i, j

    def add(self, box: dict) -> None:
        for key in self._keys(box):
            self.cells.setdefault(key, []).append(box)

    def collides(self, box: dict) -> bool:
        gap = self.gap
        return any(
            box["x1"] < other["x2"] + gap and other["x1"] < box["x2"] + gap
            and box["y1"] < other["y2"] + gap and other["y1"] < box["y2"] + gap
            for key in self._keys(box) for other in self.cells.get(key, ()))

    def free_spot(self, x: float, y: float, w: float = NODE_W, h: float = NODE_H) -> dict:
        """The wanted box if free, else the nearest free one beside or below it."""
        row = 0
        while True:  # ends because there are finitely many boxes
            top = y + row * (h + self.gap)
            for k in range(25):
                offset = (k + 1) // 2 * (w + self.gap) * (1 if k % 2 else -1)
                box = {"x1": x + offset, "y1": top, "x2": x + offset + w, "y2": top + h}
                if not self.collides(box):
                    return box
            row += 1


def free_spot(positions: dict, x: float, y: float) -> dict:
    """A non-overlapping box for a new node, as close to (x, y) as possible."""
    taken = Occupancy()
    for pos in positions.values():
        taken.add(pos)
    return taken.free_spot(x, y)


def separate_group(positions: dict, moving: list[str]) -> None:
    """Shift the ``moving`` boxes together (keeping their shape) off all others.

    Candidate shifts are tried nearest-first (right, left, then the next
    row down), so a paste into a crowded row does not end up far to the
    right when a free spot sits beside or below it.
    """
    taken = Occupancy()
    for nid, pos in positions.items():
        if nid not in moving:
            taken.add(pos)
    group = [positions[nid] for nid in moving if nid in positions]
    if not group:
        return
    step_x, step_y = NODE_W + FREE_GAP, NODE_H + FREE_GAP

    def collides(dx: float, dy: float) -> bool:
        return any(taken.collides({**pos, "x1": pos["x1"] + dx, "x2": pos["x2"] + dx,
                                   "y1": pos["y1"] + dy, "y2": pos["y2"] + dy})
                   for pos in group)

    row = 0
    while True:  # ends because there are finitely many boxes
        dy = row * step_y
        for k in range(25):
            dx = (k + 1) // 2 * step_x * (1 if k % 2 else -1) if k else 0.0
            if not collides(dx, dy):
                for nid in moving:
                    if nid in positions:
                        pos = positions[nid]
                        positions[nid] = {**pos, "x1": pos["x1"] + dx, "x2": pos["x2"] + dx,
                                          "y1": pos["y1"] + dy, "y2": pos["y2"] + dy}
                return
        row += 1
