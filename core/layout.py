"""Breadth-first level layout for dialogue trees (no Tkinter dependency)."""

from __future__ import annotations

from collections import deque

from .dialogue_tree import DialogueTree

NODE_W, NODE_H = 200, 108
LEVEL_GAP = 190
MIN_GAP = 40
TOP_MARGIN = 50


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
) -> dict[str, dict[str, float]]:
    """Canvas positions for every node.

    A level is centred when it fits; a wide level grows beyond the canvas
    width with a fixed minimum gap instead of compressing into overlap.
    Saved positions in ``tree.positions`` take precedence.
    """
    _, order = compute_layout(tree)
    positions: dict[str, dict[str, float]] = {}
    for level, node_ids in order.items():
        count = len(node_ids)
        total_w = count * node_w + (count + 1) * MIN_GAP
        if total_w <= canvas_width:
            gap = (canvas_width - count * node_w) / (count + 1)
            start_x = gap
        else:
            gap = MIN_GAP
            start_x = MIN_GAP
        y1 = TOP_MARGIN + level * level_gap
        for i, nid in enumerate(node_ids):
            if nid in tree.positions:
                positions[nid] = dict(tree.positions[nid])
            else:
                x1 = start_x + i * (node_w + gap)
                positions[nid] = {
                    "x1": float(x1),
                    "y1": float(y1),
                    "x2": float(x1 + node_w),
                    "y2": float(y1 + node_h),
                }
    return positions
