"""Export a dialogue tree (stage 8): QA, localisation, Yarn and Ink.

Command line::

    python -m core.exporter story.json --format qa|localisation|yarn|ink
    python -m core.exporter story.json --format yarn -o story.yarn [--force]

Without ``-o`` the result goes to stdout. An existing output file is only
overwritten with ``--force``. Exit codes: 0 written, 1 the dialogue cannot
be exported in that format (reasons on stderr), 2 file or usage error.

QA and localisation exports are plain line lists for the sister tools
(Dialogue QA Evaluator reads ``entries`` with id/speaker/text; Dialogue
Localisation Tool reads ``lines`` with id/speaker/original_text/...), so
they also work on a broken tree, unless generated line IDs would collide.
Yarn and Ink are playable scripts, so they refuse a tree with validation
errors. Text is escaped for each engine (braces, brackets, comment and
command markers, line-leading syntax) instead of being refused or silently
mangled; the few shapes an engine cannot express are refused with a reason.
Node IDs that are not valid Yarn/Ink identifiers are renamed and reported
as warnings; line breaks in text become spaces, also reported. When every
Ink choice on a node is conditional, a fallback ``+ -> END`` keeps the
story from deadlocking, and that is reported too.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .dialogue_tree import DialogueFormatError, DialogueTree, load_dialogue_from_json
from .logic import parse_condition, parse_effect
from .validation import ERROR, validate_tree

FORMATS = ("qa", "localisation", "yarn", "ink")


class ExportError(ValueError):
    """The tree cannot be exported in the requested format."""


@dataclass
class ExportResult:
    text: str
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Line-list exports (sister tools)
# --------------------------------------------------------------------------

def _lines(tree: DialogueTree):
    """(line_id, speaker, text, context) for node lines and choice labels."""
    for node in tree.nodes.values():
        yield node.node_id, node.speaker, node.text, f"node {node.node_id}"
        for i, choice in enumerate(node.choices, start=1):
            context = f"choice {i} on node {node.node_id} -> {choice.next_node_id}"
            if choice.condition:
                context += f" if {choice.condition}"
            if choice.effects:
                context += f" do {'; '.join(choice.effects)}"
            yield f"{node.node_id}__choice_{i}", "", choice.text, context


def _checked_lines(tree: DialogueTree):
    rows = list(_lines(tree))
    seen: set[str] = set()
    for line_id, *_rest in rows:
        if line_id in seen:
            raise ExportError(
                f"line id {line_id!r} is not unique; rename that node so "
                "choice line ids cannot collide with it")
        seen.add(line_id)
    return rows


def export_qa(tree: DialogueTree) -> ExportResult:
    entries = [{"id": line_id, "speaker": speaker, "text": text, "context": context}
               for line_id, speaker, text, context in _checked_lines(tree)]
    return ExportResult(json.dumps({"entries": entries}, indent=2,
                                   ensure_ascii=False) + "\n")


def export_localisation(tree: DialogueTree) -> ExportResult:
    lines = [{"id": line_id, "speaker": speaker, "original_text": text,
              "translated_text": "", "context": context, "status": "untranslated"}
             for line_id, speaker, text, context in _checked_lines(tree)]
    data = {"metadata": {"title": tree.title, "source": "Dialogue Tree Visualizer"},
            "lines": lines}
    return ExportResult(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------
# Playable scripts (Yarn / Ink)
# --------------------------------------------------------------------------

def _identifiers(tree: DialogueTree, warnings: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for node_id in tree.nodes:
        name = re.sub(r"[^A-Za-z0-9_]", "_", node_id)
        if not name or name[0].isdigit():
            name = "node_" + name
        base, suffix = name, 2
        while name in used:
            name = f"{base}_{suffix}"
            suffix += 1
        used.add(name)
        mapping[node_id] = name
        if name != node_id:
            warnings.append(f"node {node_id!r} renamed to {name!r} for export")
    return mapping


def _ordered_nodes(tree: DialogueTree):
    nodes = list(tree.nodes.values())
    nodes.sort(key=lambda n: n.node_id != tree.start_node_id)
    return nodes


def _check_scriptable(tree: DialogueTree) -> None:
    errors = [i for i in validate_tree(tree) if i.severity == ERROR]
    if errors:
        raise ExportError("fix validation errors first:\n" + "\n".join(
            f"- [{i.node_id}] {i.message}" for i in errors))
    if not tree.start_node_id or tree.start_node_id not in tree.nodes:
        raise ExportError("the tree has no start node to export from")


def _one_line(text: str, node_id: str, warnings: list[str]) -> str:
    if "\n" in text:
        warnings.append(f"node {node_id!r}: line breaks replaced with spaces")
        text = " ".join(text.splitlines())
    return text.strip()


def _literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


# Precedence in both engines, loosest first. Parentheses are emitted only
# where dropping them would change the meaning - in Ink a parenthesised
# bare name reads as a list literal, so "(not key)" must stay unparenthesised
# at the top level while "(not key) == key" keeps its brackets.
_PRECEDENCE = {"or": 1, "and": 2, "not": 3, "cmp": 4, "+": 5, "-": 5, "*": 6,
               "neg": 7}


def _render_expr(node, prefix: str, parent: int = 0) -> str:
    """Render a parsed expression for Yarn (``$name``) or Ink (``name``)."""
    kind = node[0]
    if kind == "lit":
        return _literal(node[1])
    if kind == "var":
        return prefix + node[1]
    if kind == "neg":
        text, level = f"-{_render_expr(node[1], prefix, _PRECEDENCE['neg'])}", 4
        # "(-gold) < 0" reads clearly and both engines accept it.
        return f"({text})" if parent else text
    if kind == "not":
        text = f"not {_render_expr(node[1], prefix, _PRECEDENCE['not'])}"
        level = _PRECEDENCE["not"]
    elif kind in ("and", "or"):
        level = _PRECEDENCE[kind]
        text = (f"{_render_expr(node[1], prefix, level)} {kind} "
                f"{_render_expr(node[2], prefix, level + 1)}")
    elif kind == "cmp":
        level = _PRECEDENCE["cmp"]
        text = (f"{_render_expr(node[2], prefix, level + 1)} {node[1]} "
                f"{_render_expr(node[3], prefix, level + 1)}")
    elif kind == "arith":
        level = _PRECEDENCE[node[1]]
        text = (f"{_render_expr(node[2], prefix, level)} {node[1]} "
                f"{_render_expr(node[3], prefix, level + 1)}")
    else:
        raise ExportError(f"cannot export expression {kind!r}")
    return f"({text})" if level < parent else text


def _render_effect(source: str, variables: dict, prefix: str) -> str:
    name, op, expr = parse_effect(source, variables)
    rendered = _render_expr(expr, prefix)
    if op == "=":
        return f"{prefix}{name} = {rendered}"
    sign = "+" if op == "+=" else "-"
    return f"{prefix}{name} = {prefix}{name} {sign} ({rendered})"


# --------------------------------------------------------------------------
# Text escaping. The rules below are the ones that matter when the scripts
# are actually compiled: both engines read braces/brackets as code, Ink
# strips comments and TODO notes before it honours escapes, and a Yarn
# line starting with "===" would end the node.
# --------------------------------------------------------------------------

def _escape_common(text: str) -> str:
    out = []
    for ch in text:
        if ch in "\\#[]{}<>":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def _yarn_text(text: str) -> str:
    if text.startswith("==="):
        if "{0}" in text:
            raise ExportError(
                "Yarn text starting with '===' cannot also contain '{0}'; "
                "reword one of them before exporting")
        return '{"="}' + _escape_common(text[1:])
    escaped = _escape_common(text)
    escaped = escaped.replace("/*", "\\/*").replace("*/", "*\\/")
    # A leading "]" is escaped only once: Yarn rejects a leading "\]".
    if escaped.startswith("\\]"):
        escaped = "]" + escaped[2:]
    return escaped


def _yarn_speaker(speaker: str) -> str:
    return _escape_common(speaker).replace(":", "\\:")


def _ink_text(text: str) -> str:
    # Comments and author notes are removed before escapes are read, so
    # every slash/star of a comment marker needs its own backslash.
    escaped = _escape_common(text)
    escaped = escaped.replace("/*", "\\/\\*").replace("*/", "\\*\\/")
    escaped = escaped.replace("//", "\\/\\/")
    if escaped.startswith("TODO:") or escaped[:1] in "-=+*~":
        escaped = "\\" + escaped
    return escaped


_INK_RESERVED = {"VAR", "CONST", "LIST", "INCLUDE", "EXTERNAL", "TODO",
                 "END", "DONE", "true", "false", "and", "or", "not"}


def _string_literals(node):
    if node[0] == "lit" and isinstance(node[1], str):
        yield node[1]
    for child in node[1:]:
        if isinstance(child, tuple):
            yield from _string_literals(child)


def _check_ink_expressible(tree: DialogueTree, names: dict[str, str]) -> None:
    """Refuse what Ink cannot say instead of emitting a broken script."""
    for name, value in tree.variables.items():
        if name in _INK_RESERVED:
            raise ExportError(f"Ink cannot use {name!r} as a variable name")
        if name in names.values():
            raise ExportError(
                f"Ink variable {name!r} collides with a knot of the same name")
        if isinstance(value, str) and any(c in value for c in '"\\\n'):
            raise ExportError(
                f"Ink string variable {name!r} contains a quote, backslash "
                "or line break, which Ink cannot express")
    for node in tree.nodes.values():
        for choice in node.choices:
            exprs = []
            if choice.condition.strip():
                exprs.append(parse_condition(choice.condition, tree.variables))
            exprs += [parse_effect(e, tree.variables)[2] for e in choice.effects]
            for expr in exprs:
                for literal in _string_literals(expr):
                    if any(c in literal for c in '"\\\n'):
                        raise ExportError(
                            f"Ink cannot express the string {literal!r} used "
                            f"on node {node.node_id!r}")


def export_yarn(tree: DialogueTree) -> ExportResult:
    _check_scriptable(tree)
    warnings: list[str] = []
    names = _identifiers(tree, warnings)
    out: list[str] = []
    ordered = _ordered_nodes(tree)
    for position, node in enumerate(ordered):
        out.append(f"title: {names[node.node_id]}")
        out.append("---")
        if position == 0:
            for var, value in tree.variables.items():
                out.append(f"<<declare ${var} = {_literal(value)}>>")
        speaker = _one_line(node.speaker, node.node_id, warnings)
        text = _one_line(node.text, node.node_id, warnings)
        if text:
            shown = _yarn_text(text)
            out.append(f"{_yarn_speaker(speaker)}: {shown}" if speaker else shown)
        if node.is_ending or not node.choices:
            if node.is_ending and node.choices:
                warnings.append(
                    f"node {node.node_id!r} is an ending; its "
                    f"{len(node.choices)} choice(s) were omitted from the script")
            out.append("<<stop>>")
        else:
            if all(c.condition.strip() for c in node.choices):
                warnings.append(
                    f"node {node.node_id!r}: every choice is conditional; "
                    "add an unconditional choice or the player can get stuck")
            for choice in node.choices:
                label = _yarn_text(
                    _one_line(choice.text, node.node_id, warnings) or "...")
                line = f"-> {label}"
                if choice.condition.strip():
                    cond = _render_expr(
                        parse_condition(choice.condition, tree.variables), "$")
                    line += f" <<if {cond}>>"
                out.append(line)
                for effect in choice.effects:
                    rendered = _render_effect(effect, tree.variables, "$")
                    target, _eq, value = rendered.partition(" = ")
                    out.append(f"    <<set {target} to {value}>>")
                out.append(f"    <<jump {names[choice.next_node_id]}>>")
        out.append("===")
        out.append("")
    return ExportResult("\n".join(out), warnings)


def export_ink(tree: DialogueTree) -> ExportResult:
    _check_scriptable(tree)
    warnings: list[str] = []
    names = _identifiers(tree, warnings)
    _check_ink_expressible(tree, names)
    out: list[str] = []
    for var, value in tree.variables.items():
        out.append(f"VAR {var} = {_literal(value)}")
    if tree.variables:
        out.append("")
    if tree.start_node_id:
        out.append(f"-> {names[tree.start_node_id]}")
        out.append("")
    for node in _ordered_nodes(tree):
        out.append(f"=== {names[node.node_id]} ===")
        speaker = _one_line(node.speaker, node.node_id, warnings)
        text = _one_line(node.text, node.node_id, warnings)
        if text:
            shown = _ink_text(f"{speaker}: {text}" if speaker else text)
            out.append(shown)
        if node.is_ending or not node.choices:
            if node.is_ending and node.choices:
                warnings.append(
                    f"node {node.node_id!r} is an ending; its "
                    f"{len(node.choices)} choice(s) were omitted from the script")
            out.append("-> END")
        else:
            all_conditional = all(c.condition.strip() for c in node.choices)
            if all_conditional:
                warnings.append(
                    f"node {node.node_id!r}: every choice is conditional; "
                    "a fallback choice to END was added so Ink cannot deadlock")
            for choice in node.choices:
                label = _ink_text(
                    _one_line(choice.text, node.node_id, warnings) or "...")
                line = "+ "
                if choice.condition.strip():
                    cond = _render_expr(
                        parse_condition(choice.condition, tree.variables), "")
                    line += f"{{ {cond} }} "
                line += f"[{label}]"
                out.append(line)
                for effect in choice.effects:
                    out.append(f"    ~ {_render_effect(effect, tree.variables, '')}")
                out.append(f"    -> {names[choice.next_node_id]}")
            if all_conditional:
                out.append("+ -> END")
        out.append("")
    return ExportResult("\n".join(out), warnings)


_EXPORTERS = {"qa": export_qa, "localisation": export_localisation,
              "yarn": export_yarn, "ink": export_ink}


def write_export_text(path, text: str) -> None:
    """Write ``text`` to ``path`` atomically (temp file, then rename)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as tmp:
            tmp.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def export_tree(tree: DialogueTree, fmt: str) -> ExportResult:
    if fmt not in _EXPORTERS:
        raise ExportError(f"unknown format {fmt!r}; use one of {', '.join(FORMATS)}")
    return _EXPORTERS[fmt](tree)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(
        prog="python -m core.exporter",
        description="Export a dialogue JSON file.",
        epilog="Exit codes: 0 written, 1 cannot export, 2 file or usage error.")
    parser.add_argument("file", metavar="FILE", help="dialogue JSON file")
    parser.add_argument("--format", required=True, choices=FORMATS)
    parser.add_argument("-o", "--output", metavar="OUT",
                        help="write here instead of stdout")
    parser.add_argument("--force", action="store_true",
                        help="overwrite the output file if it exists")
    args = parser.parse_args(argv)

    try:
        tree = load_dialogue_from_json(args.file)
    except FileNotFoundError:
        print(f"Error: file not found: {args.file}", file=sys.stderr)
        return 2
    except (OSError, DialogueFormatError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    try:
        result = export_tree(tree, args.format)
    except ExportError as exc:
        print(f"Cannot export: {exc}", file=sys.stderr)
        return 1

    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)

    if args.output:
        path = Path(args.output)
        if path.resolve() == Path(args.file).resolve():
            print("Error: output would overwrite the input dialogue; "
                  "choose another file", file=sys.stderr)
            return 2
        if path.exists() and not args.force:
            print(f"Error: {path} exists; pass --force to overwrite", file=sys.stderr)
            return 2
        try:
            write_export_text(path, result.text)
        except OSError as exc:
            print(f"Error: cannot write {path}: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote {path} ({args.format})", file=sys.stderr)
    else:
        sys.stdout.write(result.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
