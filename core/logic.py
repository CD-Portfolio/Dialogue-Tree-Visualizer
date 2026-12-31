"""Variables, choice conditions and effects (stage 7), without ``eval``.

A deliberately small expression language, parsed by hand:

- literals: ``true`` / ``false``, integers, ``"quoted"`` or ``'quoted'`` strings
- variable names declared in ``tree.variables`` (bool / int / string)
- conditions: ``and`` / ``or`` / ``not``, parentheses, comparisons
  ``== != < <= > >=``; a bare boolean variable is a condition
- arithmetic inside comparisons and effects: ``+ - *`` and unary ``-``
  (integers; ``+`` also joins two strings)
- effects: ``name = expr``, ``name += expr``, ``name -= expr`` (int only)

Anything else - function calls, attribute access, floats, unknown names,
type mismatches - is an error, never executed. Conditions and effects are
checked against the declared variables before a playtest or an export uses
them, so a typo is reported by validation instead of at runtime.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

Value = bool | int | str

VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED = {"true", "false", "and", "or", "not"}
# Bounds keep a hostile or accidental expression from exhausting the parser
# or producing values the Yarn/Ink runtimes cannot represent exactly.
MAX_SOURCE_CHARS = 2000
MAX_NESTING = 50
INT_MIN, INT_MAX = -(2**31), 2**31 - 1
TYPE_NAMES = {bool: "bool", int: "int", str: "string"}


class LogicError(ValueError):
    """A condition or effect cannot be parsed, typed or applied."""


def value_type(value: Value) -> str:
    # bool before int: isinstance(True, int) is True in Python.
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, str):
        return "string"
    raise LogicError(f"unsupported variable value {value!r}")


def check_variables(variables: dict) -> dict[str, Value]:
    """Validate a variables mapping; return a clean copy."""
    if not isinstance(variables, dict):
        raise LogicError("variables must be an object")
    clean: dict[str, Value] = {}
    for name, value in variables.items():
        if not isinstance(name, str) or not VARIABLE_NAME_RE.fullmatch(name):
            raise LogicError(f"invalid variable name {name!r}")
        if name in RESERVED:
            raise LogicError(f"variable name {name!r} is a reserved word")
        value_type(value)  # raises for floats, lists, None, ...
        if isinstance(value, int) and not isinstance(value, bool) \
                and not INT_MIN <= value <= INT_MAX:
            raise LogicError(f"variable {name!r} is outside the 32-bit int range")
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise LogicError(
                    f"variable {name!r} contains an unpaired surrogate") from None
        clean[name] = value
    return clean


# --------------------------------------------------------------------------
# Tokeniser
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Token:
    kind: str  # name, int, string, op, lparen, rparen, end
    text: str
    pos: int


_TWO_CHAR_OPS = ("==", "!=", "<=", ">=", "+=", "-=")
_ONE_CHAR_OPS = set("=<>+-*")


def _tokenise(source: str) -> list[_Token]:
    if len(source) > MAX_SOURCE_CHARS:
        raise LogicError(f"expression is too long (over {MAX_SOURCE_CHARS} characters)")
    tokens: list[_Token] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "()":
            tokens.append(_Token("lparen" if ch == "(" else "rparen", ch, i))
            i += 1
            continue
        if ch in "\"'":
            value, i = _read_string(source, i)
            tokens.append(_Token("string", value, i))
            continue
        if ch.isdigit():
            j = i
            while j < n and source[j].isdigit():
                j += 1
            tokens.append(_Token("int", source[i:j], i))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1
            tokens.append(_Token("name", source[i:j], i))
            i = j
            continue
        pair = source[i:i + 2]
        if pair in _TWO_CHAR_OPS:
            tokens.append(_Token("op", pair, i))
            i += 2
            continue
        if ch in _ONE_CHAR_OPS:
            tokens.append(_Token("op", ch, i))
            i += 1
            continue
        raise LogicError(f"unexpected character {ch!r} at position {i + 1}")
    tokens.append(_Token("end", "", n))
    return tokens


_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}


def _read_string(source: str, start: int) -> tuple[str, int]:
    quote = source[start]
    out: list[str] = []
    i = start + 1
    while i < len(source):
        ch = source[i]
        if ch == quote:
            return "".join(out), i + 1
        if ch == "\\":
            i += 1
            if i >= len(source) or source[i] not in _ESCAPES:
                raise LogicError(f"bad escape in string at position {start + 1}")
            out.append(_ESCAPES[source[i]])
        elif ch == "\n":
            raise LogicError(f"unterminated string at position {start + 1}")
        else:
            out.append(ch)
        i += 1
    raise LogicError(f"unterminated string at position {start + 1}")


# --------------------------------------------------------------------------
# Parser: produces nested tuples, e.g. ("cmp", ">=", ("var", "gold"), ("lit", 3))
# --------------------------------------------------------------------------

class _Parser:
    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens = _tokenise(source)
        self.index = 0
        self.depth = 0

    def _nested(self, parse):
        self.depth += 1
        try:
            if self.depth > MAX_NESTING:
                raise LogicError("expression is nested too deeply")
            return parse()
        finally:
            self.depth -= 1

    @property
    def current(self) -> _Token:
        return self.tokens[self.index]

    def advance(self) -> _Token:
        token = self.current
        if token.kind != "end":
            self.index += 1
        return token

    def expect_end(self) -> None:
        if self.current.kind != "end":
            raise LogicError(
                f"unexpected {self.current.text!r} at position {self.current.pos + 1}")

    def _at_word(self, word: str) -> bool:
        return self.current.kind == "name" and self.current.text == word

    def parse_condition(self):
        node = self._parse_or()
        self.expect_end()
        return node

    def _parse_or(self):
        node = self._parse_and()
        while self._at_word("or"):
            self.advance()
            node = ("or", node, self._parse_and())
        return node

    def _parse_and(self):
        node = self._parse_not()
        while self._at_word("and"):
            self.advance()
            node = ("and", node, self._parse_not())
        return node

    def _parse_not(self):
        if self._at_word("not"):
            self.advance()
            return ("not", self._nested(self._parse_not))
        return self._parse_comparison()

    def _parse_comparison(self):
        left = self._parse_sum()
        if self.current.kind == "op" and self.current.text in (
                "==", "!=", "<", "<=", ">", ">="):
            op = self.advance().text
            return ("cmp", op, left, self._parse_sum())
        return left

    def _parse_sum(self):
        node = self._parse_product()
        while self.current.kind == "op" and self.current.text in ("+", "-"):
            op = self.advance().text
            node = ("arith", op, node, self._parse_product())
        return node

    def _parse_product(self):
        node = self._parse_unary()
        while self.current.kind == "op" and self.current.text == "*":
            self.advance()
            node = ("arith", "*", node, self._parse_unary())
        return node

    def _parse_unary(self):
        if self.current.kind == "op" and self.current.text == "-":
            self.advance()
            return ("neg", self._nested(self._parse_unary))
        return self._parse_primary()

    def _parse_primary(self):
        token = self.advance()
        if token.kind == "int":
            value = int(token.text)
            if value > -INT_MIN:  # allow -2147483648 through unary minus
                raise LogicError("integer literal is outside the 32-bit int range")
            return ("lit", value)
        if token.kind == "string":
            return ("lit", token.text)
        if token.kind == "lparen":
            node = self._nested(self._parse_or)
            if self.current.kind != "rparen":
                raise LogicError(f"missing ')' for '(' at position {token.pos + 1}")
            self.advance()
            return node
        if token.kind == "name":
            if token.text == "true":
                return ("lit", True)
            if token.text == "false":
                return ("lit", False)
            if token.text in ("and", "or", "not"):
                raise LogicError(
                    f"unexpected {token.text!r} at position {token.pos + 1}")
            return ("var", token.text)
        raise LogicError(
            f"expected a value at position {token.pos + 1}"
            + (f", got {token.text!r}" if token.text else " (end of text)"))

    def parse_effect(self):
        name_token = self.advance()
        if name_token.kind != "name" or name_token.text in RESERVED:
            raise LogicError("an effect must start with a variable name, "
                             f"got {name_token.text!r}")
        op = self.advance()
        if op.kind != "op" or op.text not in ("=", "+=", "-="):
            raise LogicError(
                f"expected '=', '+=' or '-=' after {name_token.text!r}")
        node = self._parse_sum()
        self.expect_end()
        return (name_token.text, op.text, node)


# --------------------------------------------------------------------------
# Type checking against the declared variables
# --------------------------------------------------------------------------

def _type_of(node, declared: dict[str, str]) -> str:
    kind = node[0]
    if kind == "lit":
        return value_type(node[1])
    if kind == "var":
        if node[1] not in declared:
            raise LogicError(f"unknown variable {node[1]!r} (declare it first)")
        return declared[node[1]]
    if kind == "neg":
        if _type_of(node[1], declared) != "int":
            raise LogicError("unary '-' needs an int")
        return "int"
    if kind == "arith":
        _, op, left, right = node
        lt, rt = _type_of(left, declared), _type_of(right, declared)
        if lt == rt == "int":
            return "int"
        if op == "+" and lt == rt == "string":
            return "string"
        raise LogicError(f"'{op}' cannot combine {lt} and {rt}")
    if kind == "cmp":
        _, op, left, right = node
        lt, rt = _type_of(left, declared), _type_of(right, declared)
        if lt != rt:
            raise LogicError(f"cannot compare {lt} with {rt}")
        if op not in ("==", "!=") and lt == "bool":
            raise LogicError(f"'{op}' does not work on bool values")
        return "bool"
    if kind in ("and", "or"):
        for side in node[1:]:
            if _type_of(side, declared) != "bool":
                raise LogicError(f"'{kind}' needs bool values on both sides")
        return "bool"
    if kind == "not":
        if _type_of(node[1], declared) != "bool":
            raise LogicError("'not' needs a bool value")
        return "bool"
    raise LogicError(f"internal error: unknown expression {kind!r}")


def _declared_types(variables: dict[str, Value]) -> dict[str, str]:
    return {name: value_type(value) for name, value in variables.items()}


def parse_condition(source: str, variables: dict[str, Value]):
    """Parse and type-check a condition; return its tree. Empty is an error."""
    if not source.strip():
        raise LogicError("condition is empty")
    node = _Parser(source).parse_condition()
    if _type_of(node, _declared_types(variables)) != "bool":
        raise LogicError("a condition must be a bool (a comparison or a bool variable)")
    return node


def parse_effect(source: str, variables: dict[str, Value]):
    """Parse and type-check one effect; return ``(name, op, expr)``."""
    if not source.strip():
        raise LogicError("effect is empty")
    name, op, expr = _Parser(source).parse_effect()
    declared = _declared_types(variables)
    if name not in declared:
        raise LogicError(f"unknown variable {name!r} (declare it first)")
    expr_type = _type_of(expr, declared)
    target = declared[name]
    if op == "=" and expr_type != target:
        raise LogicError(f"cannot assign {expr_type} to {target} variable {name!r}")
    if op in ("+=", "-=") and (target != "int" or expr_type != "int"):
        raise LogicError(f"'{op}' needs an int variable and an int value")
    return name, op, expr


def split_effects(text: str) -> list[str]:
    """Split an effects text field on ';' that are outside string literals."""
    parts, buf, quote = [], [], None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < len(text):
                buf.append(text[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ";":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf).strip())
    return [part for part in parts if part]


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------

def _bounded(value: int) -> int:
    if not INT_MIN <= value <= INT_MAX:
        raise LogicError("integer result is outside the 32-bit int range")
    return value


def _evaluate(node, state: dict[str, Value]) -> Value:
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "var":
        if node[1] not in state:
            raise LogicError(f"unknown variable {node[1]!r}")
        return state[node[1]]
    if kind == "neg":
        return _bounded(-_evaluate(node[1], state))
    if kind == "arith":
        _, op, left, right = node
        a, b = _evaluate(left, state), _evaluate(right, state)
        if op == "+":
            result = a + b
        elif op == "-":
            result = a - b
        else:
            result = a * b
        return _bounded(result) if isinstance(result, int) else result
    if kind == "cmp":
        _, op, left, right = node
        a, b = _evaluate(left, state), _evaluate(right, state)
        return {"==": a == b, "!=": a != b, "<": a < b,
                "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    if kind == "and":
        return bool(_evaluate(node[1], state)) and bool(_evaluate(node[2], state))
    if kind == "or":
        return bool(_evaluate(node[1], state)) or bool(_evaluate(node[2], state))
    if kind == "not":
        return not _evaluate(node[1], state)
    raise LogicError(f"internal error: unknown expression {kind!r}")


def evaluate_condition(source: str, state: dict[str, Value]) -> bool:
    """True/False for ``source`` in ``state``; empty condition means always."""
    if not source.strip():
        return True
    return bool(_evaluate(parse_condition(source, state), state))


def apply_effects(effects: list[str], state: dict[str, Value]) -> dict[str, Value]:
    """Return a new state with all effects applied, or raise applying none.

    Effects run in order and may read values set by earlier effects.
    """
    new_state = dict(state)
    for source in effects:
        name, op, expr = parse_effect(source, new_state)
        value = _evaluate(expr, new_state)
        if op == "=":
            new_state[name] = value
        elif op == "+=":
            new_state[name] = _bounded(new_state[name] + value)
        else:
            new_state[name] = _bounded(new_state[name] - value)
    return new_state


def condition_problem(source: str, variables: dict[str, Value]) -> str | None:
    """Human-readable problem with a condition, or None when it is fine."""
    if not source.strip():
        return None
    try:
        parse_condition(source, variables)
    except LogicError as exc:
        return str(exc)
    return None


def effect_problems(effects: list[str], variables: dict[str, Value]) -> list[str]:
    problems = []
    for source in effects:
        try:
            parse_effect(source, variables)
        except LogicError as exc:
            problems.append(f"{source!r}: {exc}")
    return problems


def names_used(condition: str, effects: list[str]) -> set[str]:
    """Variable names mentioned by a condition/effects, even if invalid.

    Used by copy/paste to carry declarations along. String literals and
    reserved words are ignored; unparseable text falls back to a plain
    identifier scan so a broken condition still brings its variables.
    """
    names: set[str] = set()
    for source in [condition, *effects]:
        try:
            tokens = _tokenise(source)
        except LogicError:
            stripped = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', " ", source)
            names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", stripped))
        else:
            names.update(t.text for t in tokens if t.kind == "name")
    return names - RESERVED


# --------------------------------------------------------------------------
# Declarations as text (editor dialog): one ``name = literal`` per line
# --------------------------------------------------------------------------

def format_variables(variables: dict[str, Value]) -> str:
    lines = []
    for name, value in variables.items():
        if isinstance(value, bool):
            shown = "true" if value else "false"
        elif isinstance(value, str):
            shown = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        else:
            shown = str(value)
        lines.append(f"{name} = {shown}")
    return "\n".join(lines)


def parse_variable_declarations(text: str) -> dict[str, Value]:
    variables: dict[str, Value] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parser = _Parser(line)
        name, op, expr = parser.parse_effect()
        if op != "=":
            raise LogicError(f"line {number}: use 'name = value'")
        if expr[0] == "neg" and expr[1][0] == "lit" and isinstance(expr[1][1], int):
            value: Value = -expr[1][1]
        elif expr[0] == "lit":
            value = expr[1]
        else:
            raise LogicError(f"line {number}: initial value must be a literal")
        if name in variables:
            raise LogicError(f"line {number}: variable {name!r} declared twice")
        variables[name] = value
    return check_variables(variables)
