"""Translations for messages shown to people.

Source strings in the code are English and wrapped in tr(). Other languages live in locales/<lang>/*.json,
which map an English source string to its translation. Placeholders use str.format names, for example
tr("Copied {count} files.", count=3). A string without a translation is shown in English.

Markers that AI tools read from the output ([job start], [job end], [ok], [warn], [fail], error:, next:)
are never translated, so the same rules work in every language.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "locales"
SUPPORTED = ("en", "ko")
DEFAULT = "en"

_language = None
_catalog = None


def _config_language():
    for folder in (os.environ.get("LOCAL_RAG_HOME"), ROOT):
        if not folder:
            continue
        try:
            with open(Path(folder).expanduser() / "config.json", encoding="utf-8") as file:
                value = json.load(file).get("lang")
        except (OSError, ValueError, AttributeError):
            continue
        if value in SUPPORTED:
            return value
    return None


def _normalize(value):
    value = (value or "").strip().lower().replace("_", "-")
    if not value or value in ("c", "posix"):
        return None
    code = value.split("-")[0].split(".")[0]
    return code if code in SUPPORTED else "en"


def system_language():
    """The language of this PC's user interface, as one of SUPPORTED (English when unknown)."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        found = _normalize(os.environ.get(name))
        if found:
            return found
    if os.name == "nt":
        try:
            import ctypes
            primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            return "ko" if primary == 0x12 else "en"
        except Exception:
            return DEFAULT
    if sys.platform == "darwin":
        try:
            result = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5)
            for line in result.stdout.splitlines():
                found = _normalize(line.strip().strip(",").strip('"'))
                if found:
                    return found
        except (OSError, subprocess.SubprocessError):
            pass
    return DEFAULT


def language():
    """--lang (set_language) > LOCAL_RAG_LANG > config.json "lang" > English.

    The installer stores the chosen language in config.json, so commands run by AI tools (which often have no
    LANG variable) still answer in the user's language.
    """
    global _language
    if _language is None:
        _language = _normalize(os.environ.get("LOCAL_RAG_LANG")) or _config_language() or DEFAULT
    return _language


def set_language(value):
    global _language, _catalog
    _language = _normalize(value) or DEFAULT
    _catalog = None


def catalog(lang=None):
    """All translations for a language, merged from locales/<lang>/*.json."""
    global _catalog
    lang = lang or language()
    if lang == "en":
        return {}
    if _catalog is not None and lang == language():
        return _catalog
    merged = {}
    folder = LOCALES / lang
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            with open(path, encoding="utf-8") as file:
                merged.update(json.load(file))
        except (OSError, ValueError):
            continue
    if lang == language():
        _catalog = merged
    return merged


def tr(message, /, **values):
    translated = catalog().get(message, message) if language() != "en" else message
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):
        return message.format(**values)
