"""Orthogonal edge routing that avoids node cards where it can.

The editor used to draw every edge as a fixed elbow through the midpoint
between source and target, so on a dense graph the horizontal run often
passed straight behind unrelated cards. :func:`route_edge` instead tries
several candidate elbow heights (the midpoint, just above/below each
obstacle in the corridor, and just under the source / above the target)
and keeps the route whose segments cross the fewest obstacle interiors,
breaking ties by total length. It is pure geometry over the boxes the
caller passes in - the editor passes only near-viewport boxes, so the
cost tracks what is on screen, not the whole graph.
"""

from __future__ import annotations

CLEARANCE = 14.0


def _segment_hits(x1, y1, x2, y2, box) -> bool:
    """True if an axis-aligned segment crosses the box interior."""
    if x1 == x2:  # vertical
        return (box["x1"] < x1 < box["x2"]
                and min(y1, y2) < box["y2"] and box["y1"] < max(y1, y2))
    return (box["y1"] < y1 < box["y2"]
            and min(x1, x2) < box["x2"] and box["x1"] < max(x1, x2))


def route_hits(points, obstacles) -> int:
    """How many obstacle interiors the polyline crosses."""
    hits = 0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        hits += sum(1 for box in obstacles if _segment_hits(x1, y1, x2, y2, box))
    return hits


def _length(points) -> float:
    return sum(abs(x2 - x1) + abs(y2 - y1)
               for (x1, y1), (x2, y2) in zip(points, points[1:]))


def route_edge(source, target, obstacles=(), source_port=0.0, target_port=0.0):
    """Polyline from the bottom of ``source`` to the top of ``target``.

    ``source_port``/``target_port`` shift the exit/entry x away from the
    card centre so several edges fan out instead of stacking. Obstacles
    are boxes (dicts with x1/y1/x2/y2) the route should avoid; the two
    endpoint cards themselves must not be included.
    """
    sx = (source["x1"] + source["x2"]) / 2 + source_port
    sy = source["y2"]
    ex = (target["x1"] + target["x2"]) / 2 + target_port
    ey = target["y1"]
    sx = min(max(sx, source["x1"] + 8), source["x2"] - 8)
    ex = min(max(ex, target["x1"] + 8), target["x2"] - 8)
    if not obstacles:
        my = (sy + ey) / 2
        return [(sx, sy), (sx, my), (ex, my), (ex, ey)]

    if len(obstacles) > 24:  # keep redraw cost bounded on dense screens
        cx, cy = (sx + ex) / 2, (sy + ey) / 2
        obstacles = sorted(
            obstacles,
            key=lambda b: abs((b["x1"] + b["x2"]) / 2 - cx)
            + abs((b["y1"] + b["y2"]) / 2 - cy))[:24]
    candidates = {(sy + ey) / 2, sy + CLEARANCE, ey - CLEARANCE}
    lo, hi = min(sx, ex), max(sx, ex)
    for box in obstacles:
        if box["x2"] < lo - CLEARANCE or box["x1"] > hi + CLEARANCE:
            continue
        candidates.add(box["y1"] - CLEARANCE)
        candidates.add(box["y2"] + CLEARANCE)

    best = None
    for my in candidates:
        points = [(sx, sy), (sx, my), (ex, my), (ex, ey)]
        score = (route_hits(points, obstacles), _length(points))
        if best is None or score < best[0]:
            best = (score, points)
    return best[1]


def label_point(points):
    """Midpoint of the longest horizontal run, for the choice label."""
    best, best_len = points[0], -1.0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if y1 == y2 and abs(x2 - x1) > best_len:
            best, best_len = ((x1 + x2) / 2, y1), abs(x2 - x1)
    return best
