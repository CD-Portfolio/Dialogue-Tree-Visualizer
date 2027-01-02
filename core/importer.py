"""Import Yarn Spinner and Ink scripts back into the dialogue model.

This is the reverse of :mod:`core.exporter` for the subset that exporter
emits, plus the common hand-written shapes of the same constructs:

- Yarn: ``title:``/``---``/``===`` nodes, ``<<declare $x = ...>>``,
  ``Speaker: text`` lines, ``-> label <<if cond>>`` options with indented
  ``<<set $x to ...>>`` and ``<<jump node>>``, ``<<stop>>`` endings.
- Ink: ``VAR x = ...``, an initial ``-> knot`` divert, ``=== knot ===``,
  ``Speaker: text`` lines, ``+ {cond} [label]`` choices with indented
  ``~ effect`` lines and ``-> target`` diverts, ``-> END`` endings.

Anything outside that subset (Yarn commands other than declare/set/jump/
stop/if, Ink stitches, functions, lists, tunnels, gathers, inline
conditionals in text, ...) is refused with the line number instead of
being silently dropped, so an import never quietly loses story content.
Escapes written by the exporter are undone. Speaker detection splits on
the first unescaped ``": "`` when the part before it looks like a name
(up to three words); a line whose text itself starts that way will be
read as speaker plus text, which is the one unavoidable ambiguity.

Command line::

    python -m core.importer story.yarn -o story.json [--force]
    python -m core.importer story.ink          # JSON to stdout

Exit codes match the exporter: 0 written, 1 cannot import, 2 file error.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .dialogue_tree import Choice, DialogueNode, DialogueTree, save_dialogue_to_json
from .logic import LogicError, check_variables, parse_condition, parse_effect

FORMATS = ("yarn", "ink")


class ImportFailure(ValueError):
    """The script uses constructs this importer cannot represent."""


@dataclass
class ImportResult:
    tree: DialogueTree
    warnings: list[str] = field(default_factory=list)


_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"


def _fail(line_no: int, message: str) -> ImportFailure:
    return ImportFailure(f"line {line_no}: {message}")


def _unescape(text: str) -> str:
    if text.startswith('{"="}'):
        text = "=" + text[5:]
    return re.sub(r"\\(.)", r"\1", text)


def _split_speaker(line: str) -> tuple[str, str]:
    match = re.match(r"^((?:[^\s:\\]+)(?: [^\s:\\]+){0,2}): (.+)$", line)
    if match and not any(ch in match.group(1) for ch in "[]{}<>"):
        return _unescape(match.group(1)), _unescape(match.group(2))
    return "", _unescape(line)


def _literal_value(source: str, line_no: int):
    source = source.strip()
    if source in ("true", "false"):
        return source == "true"
    try:
        value = ast.literal_eval(source)
    except (ValueError, SyntaxError):
        raise _fail(line_no, f"unsupported literal {source!r}") from None
    if isinstance(value, bool) or isinstance(value, (int, str)):
        return value
    raise _fail(line_no, f"unsupported literal {source!r}; bool, int and string only")


def _model_expr(source: str) -> str:
    """Yarn/Ink expression text -> model expression text."""
    return re.sub(r"\$(" + _IDENT + r")", r"\1", source.strip())


def _model_effect(source: str, variables: dict, line_no: int) -> str:
    text = _model_expr(source)
    match = re.match(rf"^({_IDENT})\s*=\s*\1\s*([+-])\s*\(?(.*?)\)?$", text, re.S)
    if match:
        text = f"{match.group(1)} {match.group(2)}= {match.group(3)}"
    try:
        parse_effect(text, variables)
    except LogicError as exc:
        raise _fail(line_no, f"unsupported effect {source!r}: {exc}") from None
    return text


def _model_condition(source: str, variables: dict, line_no: int) -> str:
    text = _model_expr(source)
    try:
        parse_condition(text, variables)
    except LogicError as exc:
        raise _fail(line_no, f"unsupported condition {source!r}: {exc}") from None
    return text


def _finish(tree: DialogueTree, warnings: list[str]) -> ImportResult:
    if not tree.nodes:
        raise ImportFailure("no nodes found in the script")
    if tree.start_node_id is None:
        tree.start_node_id = next(iter(tree.nodes))
        warnings.append("no start divert found; first node used as start")
    if tree.start_node_id not in tree.nodes:
        raise ImportFailure(f"start node {tree.start_node_id!r} is not defined")
    for node in tree.nodes.values():
        for choice in node.choices:
            if choice.next_node_id not in tree.nodes:
                raise ImportFailure(
                    f"node {node.node_id!r} links to undefined node "
                    f"{choice.next_node_id!r}")
        node.is_ending = node.is_ending or not node.choices
    try:
        tree.variables = check_variables(tree.variables)
    except LogicError as exc:
        raise ImportFailure(f"variables: {exc}") from exc
    return ImportResult(tree, warnings)


def import_yarn(text: str, title: str = "Imported Yarn") -> ImportResult:
    tree = DialogueTree(title=title)
    warnings: list[str] = []
    node: DialogueNode | None = None
    pending: Choice | None = None
    in_body = False
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        stripped = line.strip()
        if not in_body:
            if stripped.startswith("title:"):
                name = stripped[len("title:"):].strip()
                if not re.fullmatch(_IDENT, name):
                    raise _fail(line_no, f"unsupported node title {name!r}")
                if name in tree.nodes:
                    raise _fail(line_no, f"duplicate node {name!r}")
                node = DialogueNode(name)
                tree.nodes[name] = node
                pending = None
            elif stripped == "---":
                if node is None:
                    raise _fail(line_no, "'---' before any 'title:'")
                in_body = True
            elif stripped and not stripped.startswith("//"):
                continue  # other header fields (tags, position, ...) are metadata
            continue
        assert node is not None
        if stripped == "===":
            in_body, node, pending = False, None, None
            continue
        if not stripped or stripped.startswith("//"):
            continue
        declare = re.fullmatch(rf"<<declare \$({_IDENT}) = (.+)>>", stripped)
        if declare:
            tree.variables[declare.group(1)] = _literal_value(declare.group(2), line_no)
            continue
        option = re.fullmatch(r"-> (.+?)(?: <<if (.+)>>)?", stripped)
        if option and not line.startswith((" ", "\t")):
            label = _unescape(option.group(1).strip())
            pending = Choice("" if label == "..." else label, "")
            if option.group(2):
                pending.condition = _model_condition(option.group(2), tree.variables, line_no)
            node.choices.append(pending)
            continue
        set_cmd = re.fullmatch(rf"<<set \$({_IDENT}) to (.+)>>", stripped)
        if set_cmd:
            if pending is None:
                raise _fail(line_no, "<<set>> outside an option; node-level effects "
                                     "are not representable")
            pending.effects.append(_model_effect(
                f"{set_cmd.group(1)} = {set_cmd.group(2)}", tree.variables, line_no))
            continue
        jump = re.fullmatch(rf"<<jump ({_IDENT})>>", stripped)
        if jump:
            if pending is None:
                # A bare jump becomes an unlabelled choice so nothing is lost.
                pending = Choice("", jump.group(1))
                node.choices.append(pending)
            else:
                pending.next_node_id = jump.group(1)
            pending = None
            continue
        if stripped == "<<stop>>":
            node.is_ending = True
            continue
        if stripped.startswith("<<"):
            raise _fail(line_no, f"unsupported Yarn command {stripped!r}")
        if line.startswith((" ", "\t")):
            raise _fail(line_no, f"unsupported indented line {stripped!r}")
        speaker, spoken = _split_speaker(stripped)
        if node.speaker or node.text:
            node.text = (node.text + " " + (f"{speaker}: {spoken}" if speaker else spoken)).strip()
        else:
            node.speaker, node.text = speaker, spoken
    if in_body:
        raise ImportFailure("last node is missing its closing '==='")
    for node in tree.nodes.values():
        for choice in node.choices:
            if not choice.next_node_id:
                raise ImportFailure(
                    f"option {choice.text!r} on node {node.node_id!r} has no <<jump>>")
    return _finish(tree, warnings)


def import_ink(text: str, title: str = "Imported Ink") -> ImportResult:
    tree = DialogueTree(title=title)
    warnings: list[str] = []
    node: DialogueNode | None = None
    pending: Choice | None = None
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        var = re.fullmatch(rf"VAR ({_IDENT}) = (.+)", stripped)
        if var and node is None:
            tree.variables[var.group(1)] = _literal_value(var.group(2), line_no)
            continue
        knot = re.fullmatch(rf"=== ({_IDENT}) ===", stripped)
        if knot:
            name = knot.group(1)
            if name in tree.nodes:
                raise _fail(line_no, f"duplicate knot {name!r}")
            node = DialogueNode(name)
            tree.nodes[name] = node
            pending = None
            continue
        divert = re.fullmatch(rf"-> ({_IDENT})", stripped)
        if divert and node is None:
            tree.start_node_id = divert.group(1)
            continue
        if node is None:
            raise _fail(line_no, f"unsupported Ink line outside a knot: {stripped!r}")
        choice_match = re.fullmatch(r"\+ (?:\{ (.+) \} )?\[(.*)\]", stripped)
        if choice_match:
            label = _unescape(choice_match.group(2))
            pending = Choice("" if label == "..." else label, "")
            if choice_match.group(1):
                pending.condition = _model_condition(
                    choice_match.group(1), tree.variables, line_no)
            node.choices.append(pending)
            continue
        if stripped == "+ -> END":
            warnings.append(f"line {line_no}: fallback choice to END skipped")
            pending = None
            continue
        effect = re.fullmatch(r"~ (.+)", stripped)
        if effect:
            if pending is None:
                raise _fail(line_no, "'~' effect outside a choice; knot-level "
                                     "effects are not representable")
            pending.effects.append(
                _model_effect(effect.group(1), tree.variables, line_no))
            continue
        if divert:
            target = divert.group(1)
            if pending is not None:
                if target == "END":
                    node.choices.remove(pending)
                    warnings.append(f"line {line_no}: choice to END skipped")
                else:
                    pending.next_node_id = target
                pending = None
            elif target == "END":
                node.is_ending = True
            else:
                node.choices.append(Choice("", target))
            continue
        if stripped.startswith(("*", "-", "=", "~", "VAR ", "CONST ", "LIST ",
                                "INCLUDE ", "EXTERNAL ", "TODO:", "->")):
            raise _fail(line_no, f"unsupported Ink construct {stripped!r}")
        if "{" in stripped or "}" in stripped:
            raise _fail(line_no, "inline Ink logic in text is not representable")
        speaker, spoken = _split_speaker(stripped)
        if node.speaker or node.text:
            node.text = (node.text + " " + (f"{speaker}: {spoken}" if speaker else spoken)).strip()
        else:
            node.speaker, node.text = speaker, spoken
    for node in tree.nodes.values():
        for choice in node.choices:
            if not choice.next_node_id:
                raise ImportFailure(
                    f"choice {choice.text!r} on knot {node.node_id!r} has no divert")
    return _finish(tree, warnings)


_IMPORTERS = {"yarn": import_yarn, "ink": import_ink}


def import_script(text: str, fmt: str, title: str | None = None) -> ImportResult:
    if fmt not in _IMPORTERS:
        raise ImportFailure(f"unknown format {fmt!r}; use one of {', '.join(FORMATS)}")
    return _IMPORTERS[fmt](text, title or f"Imported {fmt.title()}")


def import_file(path: str | Path) -> ImportResult:
    path = Path(path)
    fmt = path.suffix.lower().lstrip(".")
    if fmt not in _IMPORTERS:
        raise ImportFailure(f"cannot import {path.name!r}; use a .yarn or .ink file")
    text = path.read_text(encoding="utf-8-sig")
    return import_script(text, fmt, title=path.stem.replace("_", " ").title())


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(
        prog="python -m core.importer",
        description="Import a Yarn or Ink script as dialogue JSON.",
        epilog="Exit codes: 0 written, 1 cannot import, 2 file or usage error.")
    parser.add_argument("file", metavar="FILE", help=".yarn or .ink file")
    parser.add_argument("-o", "--output", metavar="OUT",
                        help="write JSON here instead of stdout")
    parser.add_argument("--force", action="store_true",
                        help="overwrite the output file if it exists")
    args = parser.parse_args(argv)
    try:
        result = import_file(args.file)
    except FileNotFoundError:
        print(f"Error: file not found: {args.file}", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except ImportFailure as exc:
        print(f"Cannot import: {exc}", file=sys.stderr)
        return 1
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if args.output:
        path = Path(args.output)
        if path.resolve() == Path(args.file).resolve():
            print("Error: output would overwrite the input script", file=sys.stderr)
            return 2
        if path.exists() and not args.force:
            print(f"Error: {path} exists; pass --force to overwrite", file=sys.stderr)
            return 2
        try:
            save_dialogue_to_json(result.tree, path)
        except OSError as exc:
            print(f"Error: cannot write {path}: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote {path} ({len(result.tree.nodes)} nodes)", file=sys.stderr)
    else:
        from .dialogue_tree import tree_to_dict
        sys.stdout.write(json.dumps(tree_to_dict(result.tree), indent=4,
                                    ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
