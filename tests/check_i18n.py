#!/usr/bin/env python3
"""Check that every tr("...") message has a translation in each locale, with the same placeholders.

Usage: python tests/check_i18n.py [files...]   (default: local_rag/*.py and tests/selftest.py)
Exit code 1 when something is missing. Also lists translations that no code uses any more.
"""
import ast
import json
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "locales"


def messages(paths):
    found = {}
    for path in paths:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.setdefault(node.args[0].value, f"{Path(path).name}:{node.lineno}")
    return found


def fields(text):
    try:
        return sorted({name for _, name, _, _ in string.Formatter().parse(text) if name is not None})
    except ValueError:
        return None


def load(lang):
    merged = {}
    for path in sorted((LOCALES / lang).glob("*.json")):
        merged.update(json.loads(path.read_text(encoding="utf-8")))
    return merged


def main(argv):
    paths = argv or sorted(str(path) for path in (ROOT / "local_rag").glob("*.py")) + [str(ROOT / "tests" / "selftest.py")]
    used = messages(paths)
    problems = 0
    for lang in sorted(path.name for path in LOCALES.iterdir() if path.is_dir()) if LOCALES.is_dir() else []:
        table = load(lang)
        for text, where in sorted(used.items(), key=lambda item: item[1]):
            if text not in table:
                print(f"[{lang}] missing ({where}): {text}")
                problems += 1
            elif fields(text) != fields(table[text]):
                print(f"[{lang}] placeholders differ ({where}): {text}  ->  {table[text]}")
                problems += 1
        if not argv:
            for text in sorted(set(table) - set(used)):
                print(f"[{lang}] unused: {text}")
    print(f"{len(used)} messages, {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
