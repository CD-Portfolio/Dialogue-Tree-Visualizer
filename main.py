"""Console entry point: print a dialogue tree as text.

Usage: ``python main.py [path/to/dialogue.json]``
Defaults to ``data/example_dialogue.json`` next to this file.
"""

import sys
from pathlib import Path

from core.dialogue_tree import (
    DialogueFormatError,
    DialogueTree,
    load_dialogue_from_json,
)

DEFAULT_FILE = Path(__file__).resolve().parent / "data" / "example_dialogue.json"


def print_dialogue_tree(tree: DialogueTree) -> None:
    print(f"\n=== {tree.title} ===")
    print(f"Starting node: {tree.start_node_id}")
    if tree.variables:
        shown = ", ".join(f"{k}={v!r}" for k, v in tree.variables.items())
        print(f"Variables: {shown}")
    print()
    for node_id, node in tree.nodes.items():
        print(f"({node_id}) [{node.speaker}] - {node.text}")
        if node.choices:
            for i, choice in enumerate(node.choices, 1):
                line = f"  {i}. {choice.text} -> {choice.next_node_id}"
                if choice.condition:
                    line += f"  [if {choice.condition}]"
                if choice.effects:
                    line += f"  [do {'; '.join(choice.effects)}]"
                print(line)
        else:
            print("  (End of dialogue)")
        print()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # limited Windows consoles
            stream.reconfigure(errors="replace")
    path = Path(args[0]) if args else DEFAULT_FILE
    try:
        tree = load_dialogue_from_json(path)
    except FileNotFoundError:
        print(f"File not found: {path}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Cannot read file: {exc}", file=sys.stderr)
        return 2
    except DialogueFormatError as exc:
        print(f"Invalid dialogue file: {exc}", file=sys.stderr)
        return 2
    print_dialogue_tree(tree)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
