#!/usr/bin/env python3
"""Check the version of local-rag (TOOL_VERSION in local_rag/cli.py) against semantic versioning and CHANGELOG.md.

Usage:
  python3 tests/check_version.py                  the version is X.Y.Z and is the top entry of CHANGELOG.md
  python3 tests/check_version.py --base <commit>  also: when program files changed since <commit>, the version went up
  python3 tests/check_version.py --print          print the version
  python3 tests/check_version.py --notes          print the CHANGELOG.md entry of the version (release notes)

Exit code 1 when a check fails. Uses only git and the Python standard library.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Files users run. Changing any of them needs a new version; documentation, tests, eval sets and CI do not.
PROGRAM = ("local_rag/", "bin/", "skill/", "locales/", "offline/wheels/", "install.sh", "install.ps1", "models.json",
           "config.default.json")
ENTRY = re.compile(r"^## (\S+) - (\d{4}-\d{2}-\d{2})$", re.M)


def version_in(text):
    match = re.search(r'^TOOL_VERSION = "([^"]+)"', text or "", re.M)
    return match.group(1) if match else None


def version_key(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(int(part) for part in match.groups()) if match else None


def git(*args):
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, encoding="utf-8", errors="replace")
    return result.stdout if result.returncode == 0 else None


def entries():
    """[(version, date, notes)] of CHANGELOG.md, newest first."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    found = list(ENTRY.finditer(text))
    return [(match.group(1), match.group(2), text[match.end():found[number + 1].start() if number + 1 < len(found)
                                                    else len(text)].strip())
            for number, match in enumerate(found)]


def main(argv):
    version = version_in((ROOT / "local_rag" / "cli.py").read_text(encoding="utf-8"))
    if "--print" in argv:
        print(version)
        return 0
    log = entries()
    if "--notes" in argv:
        notes = [text for name, _, text in log if name == version]
        if not notes:
            print(f"CHANGELOG.md has no entry for {version}", file=sys.stderr)
            return 1
        print(notes[0])
        return 0
    problems = []
    if version_key(version) is None:
        problems.append(f"TOOL_VERSION in local_rag/cli.py is {version!r}, not X.Y.Z")
    if not log or log[0][0] != version:
        problems.append(f"The top entry of CHANGELOG.md is {log[0][0] if log else 'missing'}, but TOOL_VERSION is "
                        f"{version}. Add '## {version} - YYYY-MM-DD' with what changed at the top.")
    keys = [version_key(name) for name, _, _ in log]
    if None in keys or keys != sorted(keys, reverse=True) or len(set(keys)) != len(keys):
        problems.append("CHANGELOG.md entries must be X.Y.Z versions, newest first, each once")
    base = argv[argv.index("--base") + 1] if "--base" in argv and argv.index("--base") + 1 < len(argv) else ""
    if base and set(base) != {"0"} and git("cat-file", "-e", f"{base}^{{commit}}") is not None:
        changed = [name for name in (git("diff", "--name-only", base) or "").split("\n") if name]
        program = [name for name in changed if name.startswith(PROGRAM)]
        before = version_in(git("show", f"{base}:local_rag/cli.py"))
        if version_key(before) and version_key(version) and version_key(version) < version_key(before):
            problems.append(f"The version went down: {before} -> {version}")
        elif program and version_key(before) and version_key(version) and version_key(version) <= version_key(before):
            shown = ", ".join(program[:5]) + (" ..." if len(program) > 5 else "")
            problems.append(f"Program files changed since {base[:7]} ({shown}), but the version is still {before}. "
                            "Raise TOOL_VERSION in local_rag/cli.py (patch for fixes, minor for new features, major "
                            "for breaking changes) and add a CHANGELOG.md entry.")
        else:
            print(f"since {base[:7]}: {len(program)} program files changed, version {before} -> {version}")
    elif base:
        print(f"{base[:7]} is not available here; only the version and CHANGELOG.md are checked")
    for problem in problems:
        print(f"[fail] {problem}")
    if not problems:
        print(f"[ok] version {version} matches CHANGELOG.md")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
