"""Core dialogue model, validation and layout (no GUI dependencies)."""

from .dialogue_tree import (
    SCHEMA_VERSION,
    Choice,
    DialogueFormatError,
    DialogueNode,
    DialogueTree,
    load_dialogue_from_json,
    save_dialogue_to_json,
    tree_from_dict,
    tree_to_dict,
)
from .layout import compute_layout, compute_positions
from .validation import Issue, validate_tree

__all__ = [
    "SCHEMA_VERSION",
    "Choice",
    "DialogueFormatError",
    "DialogueNode",
    "DialogueTree",
    "Issue",
    "compute_layout",
    "compute_positions",
    "load_dialogue_from_json",
    "save_dialogue_to_json",
    "tree_from_dict",
    "tree_to_dict",
    "validate_tree",
]
