"""Structured validation for dialogue trees.

Issues are returned as :class:`Issue` objects (severity, code, node_id,
message) so callers never parse human-readable report strings to find out
which node is broken.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Optional

from .dialogue_tree import DialogueTree
from .logic import LogicError, check_variables, condition_problem, effect_problems

ERROR = "error"
WARNING = "warning"
INFO = "info"


@dataclass(frozen=True)
class Issue:
    severity: str  # ERROR, WARNING or INFO
    code: str
    node_id: Optional[str]
    message: str


def validate_tree(tree: DialogueTree) -> list[Issue]:
    """Return all structural issues in ``tree`` (empty list means healthy)."""
    issues: list[Issue] = []
    node_ids = set(tree.nodes)
    try:
        variables = check_variables(tree.variables)
    except LogicError as exc:
        variables = {}
        issues.append(Issue(ERROR, "invalid_variables", None, str(exc)))

    if tree.nodes and tree.start_node_id not in node_ids:
        issues.append(
            Issue(
                ERROR,
                "missing_start",
                None,
                f"start_node_id {tree.start_node_id!r} does not match any node",
            )
        )

    for node_id, node in tree.nodes.items():
        seen_targets: dict[str, int] = {}
        for choice in node.choices:
            if choice.next_node_id not in node_ids:
                issues.append(
                    Issue(
                        ERROR,
                        "broken_link",
                        node_id,
                        f"choice {choice.text!r} points to missing node "
                        f"{choice.next_node_id!r}",
                    )
                )
            if choice.next_node_id == node_id:
                issues.append(
                    Issue(INFO, "self_loop", node_id, "choice points back to itself")
                )
            seen_targets[choice.next_node_id] = seen_targets.get(choice.next_node_id, 0) + 1
            problem = condition_problem(choice.condition, variables)
            if problem:
                issues.append(Issue(ERROR, "invalid_condition", node_id,
                                    f"choice {choice.text!r} condition "
                                    f"{choice.condition!r}: {problem}"))
            for problem in effect_problems(choice.effects, variables):
                issues.append(Issue(ERROR, "invalid_effect", node_id,
                                    f"choice {choice.text!r} effect {problem}"))
        for target, count in seen_targets.items():
            if count > 1:
                issues.append(
                    Issue(
                        WARNING,
                        "duplicate_choice",
                        node_id,
                        f"{count} choices point to {target!r}",
                    )
                )
        if node.choices and not node.is_ending and all(
                c.condition.strip() for c in node.choices):
            issues.append(Issue(WARNING, "all_conditional", node_id,
                                "every choice has a condition; the player "
                                "could get stuck here"))
        if not node.choices and not node.is_ending:
            issues.append(
                Issue(
                    WARNING,
                    "dead_end",
                    node_id,
                    "node has no choices and is not marked as an ending",
                )
            )
        if not node.speaker.strip():
            issues.append(Issue(WARNING, "empty_speaker", node_id, "speaker is empty"))
        if not node.text.strip():
            issues.append(Issue(WARNING, "empty_text", node_id, "text is empty"))

    reachable = _reachable(tree)
    for node_id in tree.nodes:
        if node_id not in reachable:
            issues.append(
                Issue(WARNING, "unreachable", node_id, "node is not reachable from start")
            )
    return issues


def _reachable(tree: DialogueTree) -> set[str]:
    if tree.start_node_id not in tree.nodes:
        return set()
    seen: set[str] = set()
    queue = deque([tree.start_node_id])
    while queue:
        current = queue.popleft()
        if current in seen or current not in tree.nodes:
            continue
        seen.add(current)
        for choice in tree.nodes[current].choices:
            queue.append(choice.next_node_id)
    return seen


def issues_by_code(issues: list[Issue], code: str) -> list[Issue]:
    return [issue for issue in issues if issue.code == code]
