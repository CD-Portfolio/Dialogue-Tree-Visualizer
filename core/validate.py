"""Command line validation: ``python -m core.validate FILE [FILE ...]``.

Exit codes: 0 = valid, 1 = validation issues (errors or warnings) found,
2 = a file could not be read or parsed, validation crashed, or the command
was used wrongly. Info notes alone do not make a file fail. With several
files every file is checked; a load failure (2) outranks issues (1).
``--json`` prints one machine-readable report instead of text lines.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from .dialogue_tree import DialogueFormatError, load_dialogue_from_json
from .validation import ERROR, INFO, WARNING, Issue, validate_tree

EXIT_OK, EXIT_ISSUES, EXIT_FAILURE = 0, 1, 2
_ORDER = {ERROR: 0, WARNING: 1, INFO: 2}


def _shown(node_id: str) -> str:
    return node_id if node_id.isprintable() else repr(node_id)


def validate_files(paths: list[str]):
    """Return ``(results, failures)``; results keep input order.

    Each result is ``(path, node_count, issues)``. Each failure is a dict
    with ``path`` and ``error`` for a file that could not be loaded or
    whose validation crashed - a crash must not look like "issues found".
    """
    results: list[tuple[str, int, list[Issue]]] = []
    failures: list[dict[str, str]] = []
    for path in paths:
        try:
            tree = load_dialogue_from_json(path)
            issues = validate_tree(tree)
        except FileNotFoundError:
            failures.append({"path": path, "error": f"file not found: {path}"})
        except (OSError, DialogueFormatError) as exc:
            failures.append({"path": path, "error": str(exc)})
        except Exception as exc:  # a crash must not look like "issues found"
            failures.append(
                {"path": path, "error": f"validation failed unexpectedly: {exc!r}"})
        else:
            results.append((path, len(tree.nodes), issues))
    return results, failures


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # limited Windows consoles
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(
        prog="python -m core.validate",
        description="Check dialogue JSON file(s).",
        epilog="Exit codes: 0 valid, 1 issues found, 2 file, format or usage error.",
    )
    parser.add_argument("files", nargs="+", metavar="FILE",
                        help="dialogue JSON file(s) to validate")
    parser.add_argument("--json", action="store_true",
                        help="print a machine-readable JSON report")
    parser.add_argument("--warnings-as-errors", action="store_true",
                        help="accepted for compatibility; warnings already exit 1")
    args = parser.parse_args(argv)  # usage errors exit with 2

    results, failures = validate_files(args.files)
    counts: Counter[str] = Counter()
    for _path, _nodes, issues in results:
        counts.update(issue.severity for issue in issues)
    failed = bool(counts[ERROR] or counts[WARNING])

    if args.json:
        report = {
            "files": [
                {
                    "path": path,
                    "nodes": nodes,
                    "valid": not any(i.severity in (ERROR, WARNING) for i in issues),
                    "issues": [
                        {"severity": i.severity, "code": i.code,
                         "node_id": i.node_id, "message": i.message}
                        for i in sorted(issues, key=lambda i: _ORDER[i.severity])
                    ],
                }
                for path, nodes, issues in results
            ],
            "load_errors": failures,
            "summary": {
                "files": len(args.files),
                "errors": counts[ERROR],
                "warnings": counts[WARNING],
                "info": counts[INFO],
                "load_errors": len(failures),
            },
        }
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for failure in failures:
            print(f"Error: {failure['error']}", file=sys.stderr)
        for path, nodes, issues in results:
            for issue in sorted(issues, key=lambda i: _ORDER[i.severity]):
                where = f" [{_shown(issue.node_id)}]" if issue.node_id else ""
                print(f"{issue.severity.upper():7} {issue.code}{where}: {issue.message}")
            per_file = {level: sum(i.severity == level for i in issues)
                        for level in _ORDER}
            bad = per_file[ERROR] or per_file[WARNING]
            print(f"{path}: {'INVALID' if bad else 'valid'} - {nodes} nodes, "
                  f"{per_file[ERROR]} errors, {per_file[WARNING]} warnings, "
                  f"{per_file[INFO]} notes")
        if len(args.files) > 1:
            print(f"{len(args.files)} file(s): {counts[ERROR]} error(s), "
                  f"{counts[WARNING]} warning(s), {counts[INFO]} info, "
                  f"{len(failures)} load error(s)")

    if failures:
        return EXIT_FAILURE
    return EXIT_ISSUES if failed else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
