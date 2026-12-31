"""Editing-session safety: dirty state, panel edits, close decision, autosave.

No Tkinter here, so all of these rules are testable without a display.
"""

from __future__ import annotations

import copy
import json
import math
import os
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from .editing import NODE_ID_HINT, valid_node_id
from .logic import condition_problem, effect_problems, split_effects
from .dialogue_tree import (
    Choice,
    DialogueFormatError,
    DialogueTree,
    _unique_object,
    tree_from_dict,
    tree_to_dict,
)

AUTOSAVE_VERSION = 1
AUTOSAVE_DIR_ENV = "DTV_AUTOSAVE_DIR"


# -- dirty state ------------------------------------------------------------

def fingerprint(tree_data: dict) -> str:
    return json.dumps(tree_data, sort_keys=True, ensure_ascii=False)


class DocumentState:
    """Remembers which file is open and what its saved content looked like."""

    def __init__(self) -> None:
        self.path: str | None = None
        self._saved: str | None = None

    def mark_saved(self, tree_data: dict, path: str | None) -> None:
        self.path = path
        self._saved = fingerprint(tree_data)

    def mark_unsaved(self) -> None:
        """For recovered drafts: nothing on disk is known to match."""
        self.path = None
        self._saved = None

    def is_dirty(self, tree_data: dict) -> bool:
        # Comparing content means that undoing back to the saved state is clean again.
        return self._saved is None or fingerprint(tree_data) != self._saved


# -- side panel -------------------------------------------------------------

@dataclass(frozen=True)
class PanelState:
    """Raw widget values of the node panel.

    Rows are ``(text, target, condition, effects)`` where effects is one
    ``;``-separated text field. Older 2-cell rows are padded, so drafts
    and callers from before stage 7 keep working.
    """

    node_id: str
    speaker: str
    text: str
    rows: tuple[tuple[str, str, str, str], ...]
    is_ending: bool

    def __post_init__(self) -> None:
        padded = tuple(
            (row[0], row[1], row[2] if len(row) > 2 else "",
             row[3] if len(row) > 3 else "")
            for row in self.rows)
        object.__setattr__(self, "rows", padded)


class PanelError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def panel_problems(tree: DialogueTree, node_id: str,
                   loaded: PanelState, current: PanelState) -> list[str]:
    """Why ``current`` cannot be applied without losing or breaking something."""
    problems = []
    new_id = current.node_id.strip()
    if not new_id:
        problems.append("The node ID is empty.")
    elif new_id != node_id and not valid_node_id(new_id):
        problems.append(f"Invalid node ID '{new_id}'. {NODE_ID_HINT}")
    elif new_id != node_id and new_id in tree.nodes:
        problems.append(f"A node with ID '{new_id}' already exists.")

    unchanged = set(loaded.rows)  # rows from the file stay valid as they were
    filled = False
    for number, (text, target, condition, effects) in enumerate(current.rows):
        has_text, has_target = bool(text.strip()), bool(target.strip())
        has_logic = bool(condition.strip() or effects.strip())
        filled = filled or has_text or has_target or has_logic
        if (text, target, condition, effects) in unchanged and has_target:
            continue
        if has_text and not has_target:
            problems.append(f"Choice {number} has text but no target node.")
        elif has_target and not has_text:
            problems.append(f"Choice {number} has a target but no text.")
        elif has_logic and not has_text and not has_target:
            problems.append(
                f"Choice {number} has a condition or effect but no text or target.")
        if has_text and has_target:
            problem = condition_problem(condition.strip(), tree.variables)
            if problem:
                problems.append(f"Choice {number} condition: {problem}")
            for problem in effect_problems(split_effects(effects), tree.variables):
                problems.append(f"Choice {number} effect {problem}")

    edited = current.rows != loaded.rows or current.is_ending != loaded.is_ending
    if current.is_ending and filled and edited:
        problems.append("An ending cannot have choices: untick is_ending or remove them.")
    return problems


def apply_panel(tree: DialogueTree, node_id: str,
                loaded: PanelState, current: PanelState) -> str:
    """Write the edited fields into the node and return its (possibly new) ID.

    All or nothing: raises :class:`PanelError` before changing anything.
    Only fields the user changed are written. Rows that are completely empty
    hold no data and are dropped. The caller moves the canvas position on rename.
    """
    problems = panel_problems(tree, node_id, loaded, current)
    if problems:
        raise PanelError(problems)
    node = tree.nodes[node_id]
    if current.speaker != loaded.speaker:
        node.speaker = current.speaker.strip()
    if current.text != loaded.text:
        node.text = current.text.strip()
    if current.rows != loaded.rows:
        # A row the user did not touch keeps its original Choice exactly,
        # including spacing inside condition/effects the panel would
        # otherwise normalise away when a neighbouring row is edited.
        originals = {}
        if len(loaded.rows) == len(node.choices):
            for row, choice in zip(loaded.rows, node.choices):
                originals.setdefault(row, []).append(choice)
        rebuilt = []
        for row in current.rows:
            text, target, condition, effects = row
            if not (text.strip() or target.strip()):
                continue
            if originals.get(row):
                rebuilt.append(copy.deepcopy(originals[row].pop(0)))
            else:
                rebuilt.append(Choice(text.strip(), target.strip(),
                                      condition.strip(), split_effects(effects)))
        node.choices = rebuilt
    node.is_ending = current.is_ending
    new_id = current.node_id.strip()
    if new_id != node_id:
        rename_node(tree, node_id, new_id)
    return new_id


def rename_node(tree: DialogueTree, old_id: str, new_id: str) -> None:
    if not new_id or new_id in tree.nodes:
        raise PanelError([f"A node with ID '{new_id}' already exists or the ID is empty."])
    node = tree.nodes.pop(old_id)
    node.node_id = new_id
    tree.nodes[new_id] = node
    if tree.start_node_id == old_id:
        tree.start_node_id = new_id
    for other in tree.nodes.values():
        for choice in other.choices:
            if choice.next_node_id == old_id:
                choice.next_node_id = new_id


# -- closing ----------------------------------------------------------------

def may_discard(dirty: bool, ask: Callable[[], bool | None],
                save: Callable[[], bool]) -> bool:
    """May the current document be closed or replaced?

    ``ask`` returns True (save), False (discard) or None (cancel). ``save``
    returns False if the user cancelled the dialog or writing failed.
    """
    if not dirty:
        return True
    answer = ask()
    if answer is None:
        return False
    return save() if answer else True


# -- autosave ---------------------------------------------------------------

def default_autosave_dir() -> Path:
    override = os.environ.get(AUTOSAVE_DIR_ENV)
    return Path(override) if override else Path.home() / ".dialogue_tree_visualizer" / "autosave"


@dataclass(frozen=True)
class Draft:
    document_path: str | None
    saved_at: float
    tree: DialogueTree
    panel: PanelState | None
    panel_node_id: str | None


class Autosave:
    """One draft file per editor instance. Drafts never overwrite user files."""

    def __init__(self, directory: str | os.PathLike | None = None) -> None:
        self.directory = Path(directory) if directory else default_autosave_dir()
        self.path = self.directory / f"draft-{uuid.uuid4().hex}.json"
        self._last: str | None = None

    def write(self, tree_data: dict, document_path: str | None = None,
              panel: PanelState | None = None, panel_node_id: str | None = None) -> None:
        """Atomically store the document plus unapplied panel values (even invalid ones)."""
        content = {
            "dtv_autosave": AUTOSAVE_VERSION,
            "document_path": document_path,
            "tree": tree_data,
            "panel": asdict(panel) if panel else None,
            "panel_node_id": panel_node_id if panel else None,
        }
        key = json.dumps(content, sort_keys=True)
        if key == self._last and self.path.exists():
            return
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({**content, "saved_at": time.time()}, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        self._last = key

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
        self._last = None

    def other_drafts(self) -> list[Path]:
        """Drafts left by other sessions, newest first."""
        def modified(path: Path) -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0
        found = [p for p in self.directory.glob("draft-*.json") if p != self.path]
        return sorted(found, key=modified, reverse=True)


_DRAFT_KEYS = {"dtv_autosave", "document_path", "saved_at", "tree",
               "panel", "panel_node_id"}
_PANEL_KEYS = {"node_id", "speaker", "text", "rows", "is_ending"}


def _strict_panel(raw, path) -> PanelState:
    """Validate the panel block exactly; no silent str()/bool() coercion."""
    if not isinstance(raw, dict):
        raise DialogueFormatError(f"{path}: draft panel must be an object or null")
    unknown = sorted(set(raw) - _PANEL_KEYS)
    missing = sorted(_PANEL_KEYS - set(raw))
    if unknown or missing:
        raise DialogueFormatError(
            f"{path}: draft panel fields wrong "
            f"(unknown {unknown}, missing {missing})")
    for key in ("node_id", "speaker", "text"):
        if not isinstance(raw[key], str):
            raise DialogueFormatError(f"{path}: draft panel.{key} must be a string")
    if not isinstance(raw["is_ending"], bool):
        raise DialogueFormatError(f"{path}: draft panel.is_ending must be a boolean")
    if not isinstance(raw["rows"], list):
        raise DialogueFormatError(f"{path}: draft panel.rows must be a list")
    rows = []
    for i, row in enumerate(raw["rows"]):
        if (not isinstance(row, list) or len(row) not in (2, 4)
                or not all(isinstance(cell, str) for cell in row)):
            raise DialogueFormatError(
                f"{path}: draft panel.rows[{i}] must be [text, target] or "
                "[text, target, condition, effects] strings")
        rows.append(tuple(row))
    return PanelState(raw["node_id"], raw["speaker"], raw["text"],
                      tuple(rows), raw["is_ending"])


def read_draft(path: str | os.PathLike) -> Draft:
    """Load a draft, raising DialogueFormatError/OSError if it cannot be trusted.

    Strict about the wrapper, like the tree loader: duplicate JSON keys,
    unknown or missing fields and wrong types are errors, never coerced.
    A UTF-8 BOM is accepted. ``FileNotFoundError`` propagates unchanged.
    """
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle, object_pairs_hook=_unique_object)
    except DialogueFormatError as exc:
        raise DialogueFormatError(f"{path}: not a usable autosave draft: {exc}") from exc
    except (ValueError, RecursionError) as exc:
        raise DialogueFormatError(f"{path}: not a usable autosave draft: {exc}") from exc
    if not isinstance(data, dict):
        raise DialogueFormatError(f"{path}: autosave top level must be an object")
    unknown = sorted(set(data) - _DRAFT_KEYS)
    missing = sorted(_DRAFT_KEYS - set(data))
    if unknown or missing:
        raise DialogueFormatError(
            f"{path}: autosave fields wrong (unknown {unknown}, missing {missing})")
    version = data["dtv_autosave"]
    if isinstance(version, bool) or version != AUTOSAVE_VERSION:
        raise DialogueFormatError(
            f"{path}: unsupported autosave version {version!r}; "
            f"this build reads version {AUTOSAVE_VERSION}")
    document_path = data["document_path"]
    if document_path is not None and not isinstance(document_path, str):
        raise DialogueFormatError(f"{path}: document_path must be a string or null")
    saved_at = data["saved_at"]
    if (isinstance(saved_at, bool) or not isinstance(saved_at, (int, float))
            or not math.isfinite(saved_at)):
        raise DialogueFormatError(f"{path}: saved_at must be a finite number")
    panel_node_id = data["panel_node_id"]
    if panel_node_id is not None and not isinstance(panel_node_id, str):
        raise DialogueFormatError(f"{path}: panel_node_id must be a string or null")
    if (data["panel"] is None) != (panel_node_id is None):
        raise DialogueFormatError(
            f"{path}: panel and panel_node_id must both be set or both be null")
    panel = _strict_panel(data["panel"], path) if data["panel"] is not None else None
    if not isinstance(data["tree"], dict):
        raise DialogueFormatError(f"{path}: autosave tree must be an object")
    try:
        tree = tree_from_dict(data["tree"])
    except DialogueFormatError as exc:
        raise DialogueFormatError(f"{path}: autosave tree: {exc}") from exc
    return Draft(document_path, float(saved_at), tree, panel, panel_node_id)

def snapshot(tree: DialogueTree, positions: dict) -> dict:
    """The document as it would be saved, with the current canvas positions."""
    tree.positions = {nid: dict(pos) for nid, pos in positions.items()
                      if nid in tree.nodes and pos}
    return tree_to_dict(tree)
