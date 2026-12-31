"""Pure editing helpers for stage 5 (selection, IDs, copy/paste)."""

from __future__ import annotations

import copy
import re

from .dialogue_tree import Choice, DialogueNode, DialogueTree
from .logic import names_used

NODE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
NODE_ID_HINT = "Use letters, digits, '_' or '-', starting with a letter."


def valid_node_id(value: str) -> bool:
    return bool(NODE_ID_RE.fullmatch(value.strip()))


def unique_node_id(tree: DialogueTree, base: str) -> str:
    """Return ``base`` or the first free ``base_copy``/``base_copy2`` variant."""
    if base not in tree.nodes:
        return base
    candidate = f"{base}_copy"
    number = 2
    while candidate in tree.nodes:
        candidate = f"{base}_copy{number}"
        number += 1
    return candidate


def nodes_in_rect(positions: dict, x1: float, y1: float,
                  x2: float, y2: float) -> set[str]:
    """Nodes whose rectangles intersect the world-space selection rectangle."""
    left, right = sorted((x1, x2))
    top, bottom = sorted((y1, y2))
    return {
        node_id for node_id, pos in positions.items()
        if pos and pos["x1"] <= right and pos["x2"] >= left
        and pos["y1"] <= bottom and pos["y2"] >= top
    }


def copy_subgraph(tree: DialogueTree, positions: dict,
                  selected: set[str] | list[str] | tuple[str, ...]) -> dict:
    """Deep-copy selected nodes and positions for an internal clipboard."""
    ids = [node_id for node_id in selected if node_id in tree.nodes]
    used: set[str] = set()
    for node_id in ids:
        for choice in tree.nodes[node_id].choices:
            used |= names_used(choice.condition, choice.effects)
    return {
        "nodes": [copy.deepcopy(tree.nodes[node_id]) for node_id in ids],
        "variables": {name: copy.deepcopy(tree.variables[name])
                      for name in used if name in tree.variables},
        "positions": {node_id: dict(positions[node_id])
                      for node_id in ids if positions.get(node_id)},
    }


def paste_subgraph(tree: DialogueTree, positions: dict, clipboard: dict,
                   offset: float = 40.0) -> dict[str, str]:
    """Paste a copied subgraph, renaming IDs and remapping internal links.

    Links to nodes outside the copied set keep their original target. The
    start node is never changed by pasting. Variables the copied choices
    mention are declared when missing; existing declarations win, so a
    paste never silently changes a variable's initial value. Returns
    old ID -> new ID.
    """
    for name, value in clipboard.get("variables", {}).items():
        tree.variables.setdefault(name, copy.deepcopy(value))
    mapping: dict[str, str] = {}
    for source in clipboard.get("nodes", []):
        mapping[source.node_id] = unique_node_id(tree, source.node_id)
        # Reserve immediately so two pasted nodes cannot receive the same ID.
        tree.nodes[mapping[source.node_id]] = DialogueNode(mapping[source.node_id])
    for source in clipboard.get("nodes", []):
        new_id = mapping[source.node_id]
        tree.nodes[new_id] = DialogueNode(
            new_id,
            source.speaker,
            source.text,
            [Choice(choice.text, mapping.get(choice.next_node_id, choice.next_node_id),
                     choice.condition, list(choice.effects))
             for choice in source.choices],
            source.is_ending,
        )
        pos = clipboard.get("positions", {}).get(source.node_id)
        if pos:
            positions[new_id] = {key: value + offset for key, value in pos.items()}
    return mapping
