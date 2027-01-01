"""Deterministic large dialogue trees for benchmarks and tests."""

from __future__ import annotations

import random

from .dialogue_tree import Choice, DialogueNode, DialogueTree


def synthetic_tree(nodes: int, seed: int = 0, branching: int = 3) -> DialogueTree:
    """A connected tree of ``nodes`` nodes with a few cross and back links.

    Roughly every tenth node adds an extra link to a random node, and some
    choices carry a condition or effect, so schema v2 paths are exercised.
    """
    if nodes < 1:
        raise ValueError("nodes must be at least 1")
    rng = random.Random(seed)
    tree = DialogueTree(title=f"Synthetic {nodes}", variables={"trust": 0})
    ids = [f"node_{i:05d}" for i in range(nodes)]
    for node_id in ids:
        tree.add_node(DialogueNode(node_id, rng.choice(["Guard", "Mira", "Hero"]),
                                   f"Line spoken at {node_id}."))
    open_parents, child_count = [0], {}
    for child in range(1, nodes):
        slot = rng.randrange(len(open_parents))
        parent = open_parents[slot]
        choice = Choice("Continue", ids[child])
        if child % 3 == 0 and tree.nodes[ids[parent]].choices:  # never the only way on
            choice.condition, choice.effects = "trust >= 0", ["trust += 1"]
        tree.nodes[ids[parent]].choices.append(choice)
        child_count[parent] = child_count.get(parent, 0) + 1
        if child_count[parent] >= branching:
            open_parents[slot] = child  # keeps the frontier bounded and the tree deep
        else:
            open_parents.append(child)
    for i in range(5, nodes, 10):
        tree.nodes[ids[i]].choices.append(Choice("Jump", ids[rng.randrange(nodes)]))
    for node in tree.nodes.values():
        node.is_ending = not node.choices
    tree.set_start(ids[0])
    return tree
