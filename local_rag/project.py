"""local-rag.json: the collections a project uses, so another PC can make the same ones with `local-rag sync`.

The file sits at the project root and is meant to be committed with the project. The indexes themselves stay in the
install folder of each PC. A file that came with a clone is untrusted input: every path must stay inside the project.
"""
import json
import os
import secrets
from pathlib import Path

from i18n import tr

FILE_NAME = "local-rag.json"
FORMAT_VERSION = 1


class ProjectFileError(Exception):
    pass


def new_id():
    """A random id for a collection, written once into local-rag.json and the collection."""
    return secrets.token_hex(6)


def find_file(start):
    """The nearest local-rag.json in the folder or a parent folder, not above the home folder. None if there is none."""
    current = Path(start).expanduser().resolve()
    home = Path.home().resolve()
    while True:
        candidate = current / FILE_NAME
        if candidate.is_file():
            return candidate
        if current == home or current.parent == current:
            return None
        current = current.parent


def empty():
    return {"version": FORMAT_VERSION, "collections": []}


def load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ProjectFileError(tr("Cannot read {path}: {error}", path=path, error=error)) from error
    if not isinstance(data, dict) or not isinstance(data.get("collections", []), list):
        raise ProjectFileError(tr("{path} is not a local-rag project file (it needs a \"collections\" list).", path=path))
    version = data.get("version", FORMAT_VERSION)
    if not isinstance(version, int) or version > FORMAT_VERSION:
        raise ProjectFileError(tr("{path} was written by a newer local-rag (format {version}). Update local-rag with "
                                  "`local-rag update`.", path=path, version=version))
    data.setdefault("version", FORMAT_VERSION)
    data.setdefault("collections", [])
    if not all(isinstance(entry, dict) for entry in data["collections"]):
        raise ProjectFileError(tr("Every item of \"collections\" in {path} must be an object.", path=path))
    return data


def save(path, data):
    """Write the file in one step (a temporary file swapped in), so a reader never sees half of it."""
    path = Path(path)
    ordered = {"version": data.get("version", FORMAT_VERSION), "collections": data.get("collections", [])}
    ordered.update({key: value for key, value in data.items() if key not in ordered})
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def relative_path(file_path, folder):
    """The folder relative to the project file's folder, with '/', or None when it is outside."""
    base = Path(file_path).resolve().parent
    try:
        relative = Path(folder).resolve().relative_to(base)
    except ValueError:
        return None
    return relative.as_posix() if relative.parts else "."


def entry_folder(file_path, entry):
    """The absolute folder of an entry. The path must be relative and stay inside the project (no '..', no absolute
    path, no link that leads outside)."""
    text = entry.get("path")
    if not isinstance(text, str) or not text.strip():
        raise ProjectFileError(tr("A collection in {path} has no \"path\".", path=file_path))
    text = text.strip().replace("\\", "/")
    if text.startswith("/") or (len(text) > 1 and text[1] == ":") or ".." in text.split("/"):
        raise ProjectFileError(tr("\"path\" must be a folder inside the project, relative to local-rag.json: {value}",
                                  value=text))
    base = Path(file_path).resolve().parent
    folder = (base / text).resolve()
    try:
        folder.relative_to(base)
    except ValueError:
        raise ProjectFileError(tr("\"path\" must be a folder inside the project, relative to local-rag.json: {value}",
                                  value=text)) from None
    return folder


def plan_sync(entries, collections, same_folder, folder_exists):
    """Decide what `local-rag sync` does for each entry, without touching anything.

    entries: [{"id", "name", "model", "folder"}] from local-rag.json (folder is absolute).
    collections: [{"name", "id", "source", "model"}] on this PC.
    Returns [{"entry", "action", "collection", "move_from", "rebuild", "detail"}] where action is one of
    create, update, move, copy-in-use, name-taken, folder-missing.
    """
    actions = []
    for entry in entries:
        item = {"entry": entry, "action": None, "collection": None, "move_from": None, "rebuild": False, "detail": None}
        actions.append(item)
        if not folder_exists(entry["folder"]):
            item["action"] = "folder-missing"
            continue
        by_id = [c for c in collections if entry.get("id") and c.get("id") == entry["id"]]
        by_folder = [c for c in collections if same_folder(c.get("source", ""), entry["folder"])]
        by_name = [c for c in collections if c["name"] == entry["name"]]
        found = None
        if by_id:
            found = by_id[0]
        elif by_folder and (not by_folder[0].get("id") or by_folder[0].get("id") == entry.get("id")):
            found = by_folder[0]
        elif by_folder:
            item.update(action="name-taken", collection=by_folder[0]["name"], detail="folder")
            continue
        elif by_name and not by_name[0].get("id"):
            found = by_name[0]
        elif by_name:
            item.update(action="name-taken", collection=by_name[0]["name"], detail="name")
            continue
        if found is None:
            item["action"] = "create"
            continue
        item["collection"] = found["name"]
        item["rebuild"] = bool(entry.get("model")) and found.get("model") != entry.get("model")
        if same_folder(found.get("source", ""), entry["folder"]):
            item["action"] = "update"
        elif folder_exists(found.get("source", "")):
            item.update(action="copy-in-use", detail=found.get("source", ""))
        else:
            item.update(action="move", move_from=found.get("source", ""))
    return actions
