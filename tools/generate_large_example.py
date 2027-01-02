"""Generate data/large_example_dialogue.json deterministically.

A 600-node branching quest ("The Ashen Ford") used to demonstrate layout,
viewport culling and edge routing on a graph far bigger than the demo.
Run from the repository root: ``python tools/generate_large_example.py``.
The output is schema v2 with saved positions, variables, conditions,
effects, cross-links and several endings, and it validates cleanly.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.dialogue_tree import Choice, DialogueNode, DialogueTree, save_dialogue_to_json  # noqa: E402
from core.layout import compute_positions  # noqa: E402

SPEAKERS = ["Mira", "Guard", "Elder", "Hero", "Ferryman", "Scout", "Innkeeper"]
PLACES = ["the ford", "the mill", "the watchtower", "the marsh road",
          "the old shrine", "the toll bridge", "the pine hollow"]
LINES = [
    "The water rose again last night near {place}.",
    "Someone left tracks by {place}, and not boots I know.",
    "If you are heading to {place}, take a lantern.",
    "We stopped sending carts past {place} a week ago.",
    "The bell at {place} rang twice, though nobody touched it.",
    "Ask at {place}; they saw the rider before I did.",
    "Whatever took the grain came through {place}.",
]
CHOICES = ["Ask about the tracks", "Offer to help", "Press for details",
           "Move on", "Check the road", "Promise to return"]


def build(nodes: int = 600, seed: int = 7) -> DialogueTree:
    rng = random.Random(seed)
    tree = DialogueTree(
        title="The Ashen Ford (large example)",
        variables={"trust": 0, "gold": 12, "has_lantern": False})
    ids = [f"node_{i:04d}" for i in range(nodes)]
    for i, node_id in enumerate(ids):
        speaker = SPEAKERS[i % len(SPEAKERS)]
        text = LINES[rng.randrange(len(LINES))].format(
            place=PLACES[rng.randrange(len(PLACES))])
        tree.add_node(DialogueNode(node_id, speaker, text))
    frontier = [0]
    for child in range(1, nodes):
        parent = frontier[rng.randrange(len(frontier))]
        choice = Choice(CHOICES[child % len(CHOICES)], ids[child])
        siblings = tree.nodes[ids[parent]].choices
        if child % 17 == 0 and siblings:
            choice.condition = "gold >= 3"
            choice.effects = ["gold -= 3", "trust += 1"]
        elif child % 23 == 0 and siblings:
            choice.condition = "not has_lantern"
            choice.effects = ["has_lantern = true"]
        elif child % 5 == 0:
            choice.effects = ["trust += 1"]
        siblings.append(choice)
        if len(siblings) >= 3:
            frontier.remove(parent)
        frontier.append(child)
    # Cross-links back to earlier hubs, so routing has something to avoid.
    for i in range(40, nodes, 37):
        tree.nodes[ids[i]].choices.append(
            Choice("Return to the ford", ids[rng.randrange(0, 30)]))
    for node in tree.nodes.values():
        node.is_ending = not node.choices
    tree.set_start(ids[0])
    tree.positions = compute_positions(tree, 1400)
    return tree


def main() -> int:
    tree = build()
    out = ROOT / "data" / "large_example_dialogue.json"
    save_dialogue_to_json(tree, out)
    print(f"wrote {out} ({len(tree.nodes)} nodes, {out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
