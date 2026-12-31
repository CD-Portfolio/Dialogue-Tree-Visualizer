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
from .editing import valid_node_id
from .logic import LogicError, apply_effects, evaluate_condition
from .layout import compute_layout, compute_positions
from .playtest import PlaytestSession
from .validation import Issue, validate_tree

__all__ = [
    "SCHEMA_VERSION",
    "Choice",
    "DialogueFormatError",
    "DialogueNode",
    "DialogueTree",
    "LogicError",
    "Issue",
    "PlaytestSession",
    "apply_effects",
    "compute_layout",
    "compute_positions",
    "evaluate_condition",
    "load_dialogue_from_json",
    "save_dialogue_to_json",
    "tree_from_dict",
    "tree_to_dict",
    "valid_node_id",
    "validate_tree",
]
