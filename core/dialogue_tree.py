"""Unified dialogue model and JSON schema (version 2).

This module is the single source of truth for the dialogue data model.
The Tkinter editor, the console entry point and the tests all use these
classes; there is no second copy of the model in the UI layer.

Schema v2 (what :func:`save_dialogue_to_json` writes)::

    {
      "schema_version": 2,
      "variables": {"has_key": false, "gold": 0},
      "title": "Village Request",
      "start_node_id": "node_start",
      "nodes": [
        {
          "node_id": "node_start",
          "speaker": "Villager",
          "text": "Please help us.",
          "is_ending": false,
          "choices": [{"text": "I will help.", "next_node_id": "node_end",
                           "condition": "gold >= 3", "effects": ["gold -= 3"]}]
        }
      ],
      "layout": {"positions": {"node_start": {"x1": 0, "y1": 0, "x2": 200, "y2": 108}}}
    }

Schema v1 files and legacy files written by the old editor are still
accepted on load: nodes may use ``id`` instead of ``node_id`` and positions
may sit in a top-level ``positions`` object instead of ``layout.positions``.
They load with no variables and unconditional choices. Saving always writes
schema v2, so opening and re-saving an old file migrates it. ``variables``
holds initial bool/int/string values; a choice may carry a ``condition``
string and an ``effects`` list (see ``core.logic`` - no ``eval`` anywhere).
Empty conditions and effect lists are omitted on save.

Loading is strict and all-or-nothing: a malformed file raises
:class:`DialogueFormatError` with the path of the offending field and no
partial tree is returned. Unknown fields and repeated JSON keys are errors,
because re-saving would silently drop them. The one lenient case: a legacy
file's ``positions`` entries that are empty or name a deleted node are ignored
(they are canvas leftovers, not dialogue content). Broken choice links are *not* a
load error - the editor must be able to open such a file to fix it; use
``core.validation.validate_tree`` to report them.
"""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2
READABLE_VERSIONS = (1, 2)

TOP_KEYS = {"schema_version", "title", "start_node_id", "variables", "nodes", "layout"}
V1_TOP_KEYS = {"schema_version", "title", "start_node_id", "nodes", "layout"}
LEGACY_TOP_KEYS = {"title", "start_node_id", "nodes", "positions"}
NODE_KEYS = {"node_id", "id", "speaker", "text", "is_ending", "choices"}
CHOICE_KEYS = {"text", "next_node_id", "condition", "effects"}
V1_CHOICE_KEYS = {"text", "next_node_id"}


class DialogueFormatError(ValueError):
    """A dialogue file (or tree) does not match the expected schema."""


@dataclass
class Choice:
    """One directed edge from a node to ``next_node_id``."""

    text: str
    next_node_id: str
    condition: str = ""
    effects: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = {"text": self.text, "next_node_id": self.next_node_id}
        if self.condition:
            data["condition"] = self.condition
        if self.effects:
            data["effects"] = list(self.effects)
        return data


@dataclass
class DialogueNode:
    """A single node in a dialogue tree."""

    node_id: str
    speaker: str = ""
    text: str = ""
    choices: list[Choice] = field(default_factory=list)
    is_ending: bool = False

    def add_choice(self, choice_text: str, next_node_id: str,
                   condition: str = "", effects: list[str] | None = None) -> Choice:
        choice = Choice(text=choice_text, next_node_id=next_node_id,
                        condition=condition, effects=list(effects or []))
        self.choices.append(choice)
        return choice

    def to_dict(self) -> dict:
        # Build fresh dicts/lists so callers cannot mutate the node through
        # the returned structure (history snapshots rely on this).
        return {
            "node_id": self.node_id,
            "speaker": self.speaker,
            "text": self.text,
            "is_ending": self.is_ending,
            "choices": [choice.to_dict() for choice in self.choices],
        }


@dataclass
class DialogueTree:
    """A complete dialogue tree plus optional canvas layout."""

    title: str = "Untitled"
    nodes: dict[str, DialogueNode] = field(default_factory=dict)
    start_node_id: str | None = None
    positions: dict[str, dict[str, float]] = field(default_factory=dict)
    variables: dict = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION
    # version the tree was loaded from (1/legacy migrate to 2 on save)
    loaded_version: int = field(default=SCHEMA_VERSION, compare=False)

    def add_node(self, node: DialogueNode) -> DialogueNode:
        """Add ``node``; duplicate IDs are an error, never a silent overwrite."""
        if not isinstance(node, DialogueNode):
            raise DialogueFormatError(f"add_node expects DialogueNode, got {type(node).__name__}")
        _require_str(node.node_id, "node_id", allow_empty=False)
        if node.node_id in self.nodes:
            raise DialogueFormatError(f"duplicate node_id: {node.node_id!r}")
        self.nodes[node.node_id] = node
        return node

    def set_start(self, node_id: str | None) -> None:
        if node_id is not None and node_id not in self.nodes:
            raise DialogueFormatError(f"start_node_id {node_id!r} is not a node in the tree")
        self.start_node_id = node_id


# --------------------------------------------------------------------------
# Serialisation
# --------------------------------------------------------------------------

def tree_to_dict(tree: DialogueTree) -> dict:
    """Return the schema-v2 dict for ``tree`` (validating consistency first)."""
    _validate_tree_object(tree)
    data: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "title": tree.title,
        "start_node_id": tree.start_node_id,
        "variables": dict(tree.variables),
        "nodes": [node.to_dict() for node in tree.nodes.values()],
    }
    if tree.positions:
        data["layout"] = {
            "positions": {nid: dict(pos) for nid, pos in tree.positions.items()}
        }
    return data


def _validate_tree_object(tree: DialogueTree) -> None:
    if not isinstance(tree, DialogueTree):
        raise DialogueFormatError(f"expected DialogueTree, got {type(tree).__name__}")
    if tree.schema_version != SCHEMA_VERSION:
        raise DialogueFormatError(
            f"unsupported schema_version {tree.schema_version!r}; "
            f"this build writes version {SCHEMA_VERSION}"
        )
    _require_str(tree.title, "title")
    from .logic import LogicError, check_variables
    try:
        check_variables(tree.variables)
    except LogicError as exc:
        raise DialogueFormatError(f"variables: {exc}") from exc
    if not isinstance(tree.nodes, dict):
        raise DialogueFormatError("nodes must be a dict")
    for key, node in tree.nodes.items():
        if not isinstance(node, DialogueNode):
            raise DialogueFormatError(f"nodes[{key!r}] is not a DialogueNode")
        if not isinstance(node.choices, list):
            raise DialogueFormatError(f"nodes[{key!r}].choices must be a list")
        if key != node.node_id:
            raise DialogueFormatError(
                f"node stored under key {key!r} but has node_id {node.node_id!r}"
            )
        _require_str(node.node_id, f"nodes[{key!r}].node_id", allow_empty=False)
        _require_str(node.speaker, f"nodes[{key!r}].speaker")
        _require_str(node.text, f"nodes[{key!r}].text")
        if not isinstance(node.is_ending, bool):
            raise DialogueFormatError(f"nodes[{key!r}].is_ending must be a boolean")
        for i, choice in enumerate(node.choices):
            if not isinstance(choice, Choice):
                raise DialogueFormatError(
                    f"nodes[{key!r}].choices[{i}] is not a Choice object"
                )
            _require_str(choice.text, f"nodes[{key!r}].choices[{i}].text")
            _require_str(choice.next_node_id,
                         f"nodes[{key!r}].choices[{i}].next_node_id", allow_empty=False)
            _require_str(choice.condition, f"nodes[{key!r}].choices[{i}].condition")
            if not isinstance(choice.effects, list) or not all(
                    isinstance(e, str) for e in choice.effects):
                raise DialogueFormatError(
                    f"nodes[{key!r}].choices[{i}].effects must be a list of strings")
            for effect in choice.effects:
                _require_str(effect, f"nodes[{key!r}].choices[{i}].effects")
    if tree.nodes:
        if tree.start_node_id is None:
            raise DialogueFormatError("start_node_id is required when the tree has nodes")
        _require_str(tree.start_node_id, "start_node_id", allow_empty=False)
        if tree.start_node_id not in tree.nodes:
            raise DialogueFormatError(
                f"start_node_id {tree.start_node_id!r} is not a node in the tree"
            )
    elif tree.start_node_id is not None:
        raise DialogueFormatError("start_node_id must be null when the tree has no nodes")
    _validate_positions(tree.positions, set(tree.nodes), "layout.positions")


def _validate_positions(positions: Any, node_ids: set, path: str) -> dict:
    if positions is None:
        return {}
    if not isinstance(positions, dict):
        raise DialogueFormatError(f"{path} must be an object")
    clean: dict[str, dict[str, float]] = {}
    for nid, pos in positions.items():
        if nid not in node_ids:
            raise DialogueFormatError(f"{path}: position for unknown node {nid!r}")
        if not isinstance(pos, dict):
            raise DialogueFormatError(f"{path}[{nid!r}] must be an object")
        _reject_unknown(pos, {"x1", "y1", "x2", "y2"}, f"{path}[{nid!r}]")
        entry = {}
        for axis in ("x1", "y1", "x2", "y2"):
            value = pos.get(axis)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise DialogueFormatError(f"{path}[{nid!r}].{axis} must be a number")
            try:
                finite = math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite:
                raise DialogueFormatError(f"{path}[{nid!r}].{axis} must be finite")
            entry[axis] = float(value)
        clean[nid] = entry
    return clean


def _require_str(value: Any, path: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise DialogueFormatError(f"{path} must be a string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise DialogueFormatError(f"{path} contains an unpaired surrogate") from None
    if not allow_empty and not value:
        raise DialogueFormatError(f"{path} must be a non-empty string")
    return value


def _reject_unknown(data: dict, allowed: set, path: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise DialogueFormatError(
            f"{path}: unknown field(s) {', '.join(map(repr, unknown))} "
            "(they would be lost on save)"
        )


def tree_from_dict(data: Any) -> DialogueTree:
    """Build a tree from parsed JSON data, migrating the legacy format.

    Raises :class:`DialogueFormatError` on any structural problem; never
    returns a partially loaded tree.
    """
    if not isinstance(data, dict):
        raise DialogueFormatError("top level must be a JSON object")

    legacy = "schema_version" not in data and "layout" not in data
    version = data.get("schema_version", 1 if legacy else SCHEMA_VERSION)
    if isinstance(version, bool) or not isinstance(version, int):
        raise DialogueFormatError("schema_version must be an integer")
    if version not in READABLE_VERSIONS:
        raise DialogueFormatError(
            f"unsupported schema_version {version}; "
            f"this build reads versions {READABLE_VERSIONS}"
        )

    if legacy:
        _reject_unknown(data, LEGACY_TOP_KEYS, "top level")
    else:
        _reject_unknown(data, TOP_KEYS if version == 2 else V1_TOP_KEYS, "top level")

    variables: dict = {}
    if version == 2 and "variables" in data:
        from .logic import LogicError, check_variables
        try:
            variables = check_variables(data["variables"])
        except LogicError as exc:
            raise DialogueFormatError(f"variables: {exc}") from exc

    title = _require_str(data.get("title", "Untitled"), "title")

    raw_nodes = data.get("nodes")
    if raw_nodes is None:
        raise DialogueFormatError("nodes is required")
    if not isinstance(raw_nodes, list):
        raise DialogueFormatError("nodes must be a list")

    tree = DialogueTree(title=title, variables=variables, loaded_version=version)
    for i, raw in enumerate(raw_nodes):
        path = f"nodes[{i}]"
        if not isinstance(raw, dict):
            raise DialogueFormatError(f"{path} must be an object")
        _reject_unknown(raw, NODE_KEYS, path)
        node_id = _node_id_from(raw, path)
        speaker = _require_str(raw.get("speaker", ""), f"{path}.speaker")
        text = _require_str(raw.get("text", ""), f"{path}.text")
        is_ending = raw.get("is_ending", False)
        if not isinstance(is_ending, bool):
            raise DialogueFormatError(f"{path}.is_ending must be a boolean")
        node = DialogueNode(
            node_id=node_id, speaker=speaker, text=text, is_ending=is_ending
        )
        node.choices = _choices_from(raw.get("choices", []), path, version)
        if node_id in tree.nodes:
            raise DialogueFormatError(f"{path}: duplicate node_id {node_id!r}")
        tree.nodes[node_id] = node

    start = data.get("start_node_id")
    if tree.nodes:
        start = _require_str(start, "start_node_id", allow_empty=False)
        if start not in tree.nodes:
            raise DialogueFormatError(
                f"start_node_id {start!r} does not match any node_id"
            )
    elif start is not None:
        raise DialogueFormatError("start_node_id must be null when nodes is empty")
    tree.start_node_id = start

    tree.positions = _positions_from(data, set(tree.nodes))
    return tree


def _node_id_from(raw: dict, path: str) -> str:
    """Accept ``node_id`` (schema v1/v2) or legacy ``id``; reject conflicts."""
    node_id = raw.get("node_id")
    legacy_id = raw.get("id")
    if node_id is not None and legacy_id is not None and node_id != legacy_id:
        raise DialogueFormatError(
            f"{path}: conflicting id {legacy_id!r} and node_id {node_id!r}"
        )
    value = node_id if node_id is not None else legacy_id
    if value is None:
        raise DialogueFormatError(f"{path}.node_id is required")
    return _require_str(value, f"{path}.node_id", allow_empty=False)


def _choices_from(raw_choices: Any, path: str, version: int = SCHEMA_VERSION) -> list[Choice]:
    if not isinstance(raw_choices, list):
        raise DialogueFormatError(f"{path}.choices must be a list")
    choices = []
    for j, raw in enumerate(raw_choices):
        cpath = f"{path}.choices[{j}]"
        if not isinstance(raw, dict):
            raise DialogueFormatError(f"{cpath} must be an object")
        _reject_unknown(raw, CHOICE_KEYS if version == 2 else V1_CHOICE_KEYS, cpath)
        if "text" not in raw:
            raise DialogueFormatError(f"{cpath}.text is required")
        if "next_node_id" not in raw:
            raise DialogueFormatError(f"{cpath}.next_node_id is required")
        effects = raw.get("effects", [])
        if not isinstance(effects, list) or not all(
                isinstance(e, str) for e in effects):
            raise DialogueFormatError(f"{cpath}.effects must be a list of strings")
        choices.append(
            Choice(
                text=_require_str(raw["text"], f"{cpath}.text"),
                next_node_id=_require_str(
                    raw["next_node_id"], f"{cpath}.next_node_id", allow_empty=False
                ),
                condition=_require_str(raw.get("condition", ""), f"{cpath}.condition"),
                effects=[_require_str(e, f"{cpath}.effects") for e in effects],
            )
        )
    return choices


def _positions_from(data: dict, node_ids: set) -> dict:
    if "layout" in data:
        layout = data["layout"]
        if not isinstance(layout, dict):
            raise DialogueFormatError("layout must be an object")
        _reject_unknown(layout, {"positions"}, "layout")
        return _validate_positions(layout.get("positions", {}), node_ids, "layout.positions")
    # Legacy editor format: top-level "positions", possibly with stale entries.
    positions = data.get("positions", {})
    if isinstance(positions, dict):
        positions = {k: v for k, v in positions.items() if k in node_ids and v != {}}
    return _validate_positions(positions, node_ids, "positions")


def _unique_object(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        seen: set = set()
        for key, _ in pairs:
            if key in seen:
                raise DialogueFormatError(f"duplicate key {key!r} in a JSON object")
            seen.add(key)
    return result


def load_dialogue_from_json(filepath: str | os.PathLike) -> DialogueTree:
    """Load a dialogue tree from a JSON file (schema v1/v2 or legacy format).

    ``FileNotFoundError``/other ``OSError`` propagate unchanged; invalid JSON
    and schema violations raise :class:`DialogueFormatError`.
    """
    path = Path(filepath)
    try:
        # utf-8-sig also accepts the byte order mark some Windows editors add
        with path.open("r", encoding="utf-8-sig") as f:
            data = json.load(f, object_pairs_hook=_unique_object)
        return tree_from_dict(data)
    except DialogueFormatError as exc:
        raise DialogueFormatError(f"{path}: {exc}") from exc
    except RecursionError as exc:
        raise DialogueFormatError(f"{path}: JSON is nested too deeply") from exc
    except ValueError as exc:  # bad JSON, bad UTF-8, oversized number
        raise DialogueFormatError(f"{path}: invalid JSON: {exc}") from exc


def save_dialogue_to_json(tree: DialogueTree, filepath: str | os.PathLike) -> Path:
    """Write ``tree`` as schema v2 JSON, atomically (temp file + replace)."""
    path = Path(filepath)
    payload = json.dumps(tree_to_dict(tree), indent=4, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_name, _file_mode(path))
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def _file_mode(path: Path) -> int:
    """Keep an existing file's permissions; mkstemp alone would leave 0600."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask


def iter_choices(tree: DialogueTree) -> Iterable[tuple[str, Choice]]:
    for node_id, node in tree.nodes.items():
        for choice in node.choices:
            yield node_id, choice
