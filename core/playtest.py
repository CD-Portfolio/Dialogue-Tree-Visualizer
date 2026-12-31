"""Pure playtest session (stages 6-7, no Tkinter dependencies).

The session owns a copy of the variable state: conditions decide which
choices are available, effects are applied atomically when a choice is
taken, and ``back()`` restores the state from before that choice. The tree
itself (including its initial variable values) is never mutated.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .dialogue_tree import Choice, DialogueNode, DialogueTree
from .logic import LogicError, apply_effects, evaluate_condition


@dataclass
class PlaytestSession:
    """Walk a dialogue from its start node without mutating the tree."""

    tree: DialogueTree
    current_id: str | None = None
    history: list[str] = field(default_factory=list)
    visited: set[str] = field(default_factory=set)
    endings: set[str] = field(default_factory=set)
    error: str | None = None
    state: dict = field(default_factory=dict)
    _state_history: list[dict] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.restart()

    @property
    def current(self) -> DialogueNode | None:
        return self.tree.nodes.get(self.current_id) if self.current_id else None

    @property
    def at_ending(self) -> bool:
        node = self.current
        return bool(node and (node.is_ending or not node.choices))

    def locked_reason(self, index: int) -> str | None:
        """Why choice ``index`` is unavailable now, or None if it is open."""
        _index, _choice, available, reason = self.choice_status()[index]
        return None if available else reason

    @property
    def stuck(self) -> bool:
        """Not at an ending, yet every choice is locked or broken."""
        node = self.current
        if node is None or self.at_ending or not node.choices:
            return False
        return all(not available for _i, _c, available, _r in self.choice_status())

    @property
    def stats(self) -> dict[str, int]:
        return {
            "visited": len(self.visited),
            "total": len(self.tree.nodes),
            "endings": len(self.endings),
            "steps": max(0, len(self.history) - 1),
        }

    def choice_status(self) -> list[tuple[int, Choice, bool, str]]:
        """(index, choice, available, reason) for the current node.

        A choice is unavailable when its condition is false or cannot be
        evaluated; the reason says which, for display next to the button.
        """
        node = self.current
        if node is None:
            return []
        result = []
        for index, choice in enumerate(node.choices):
            if not choice.condition.strip():
                result.append((index, choice, True, ""))
                continue
            try:
                available = evaluate_condition(choice.condition, self.state)
            except LogicError as exc:
                result.append((index, choice, False, f"condition error: {exc}"))
            else:
                result.append((index, choice, available,
                               "" if available else f"requires: {choice.condition}"))
        return result

    def restart(self) -> bool:
        """Return to start with fresh variables; visit statistics are kept."""
        self.history = []
        self._state_history = []
        self.error = None
        self.state = dict(self.tree.variables)
        start = self.tree.start_node_id
        if not start or start not in self.tree.nodes:
            self.current_id = None
            self.error = "Cannot playtest: the start node is missing."
            return False
        self._enter(start)
        return True

    def choose(self, index: int) -> bool:
        """Follow a choice. Broken links become ``error``, never an exception."""
        node = self.current
        if node is None:
            self.error = "Cannot playtest: there is no current node."
            return False
        if index < 0 or index >= len(node.choices):
            self.error = f"Choice {index + 1} does not exist on node '{node.node_id}'."
            return False
        choice = node.choices[index]
        available, reason = self.choice_status()[index][2:]
        if not available:
            self.error = f"Choice '{choice.text}' is not available ({reason})."
            return False
        if choice.next_node_id not in self.tree.nodes:
            self.error = (
                f"Broken link: choice '{choice.text}' points to missing node "
                f"'{choice.next_node_id}'. Fix the target in the editor."
            )
            return False
        try:
            new_state = apply_effects(choice.effects, self.state)
        except LogicError as exc:
            self.error = f"Effect error on choice '{choice.text}': {exc}"
            return False
        self.error = None
        self.state = new_state
        self._enter(choice.next_node_id)
        return True

    def back(self) -> bool:
        """Step back one node, restoring variables to before that choice."""
        if len(self.history) < 2:
            return False
        self.history.pop()
        self._state_history.pop()
        self.current_id = self.history[-1]
        self.state = dict(self._state_history[-1])
        self.error = None
        return True

    def _enter(self, node_id: str) -> None:
        self.current_id = node_id
        self.history.append(node_id)
        self._state_history.append(dict(self.state))
        self.visited.add(node_id)
        node = self.tree.nodes[node_id]
        if node.is_ending or not node.choices:
            self.endings.add(node_id)
