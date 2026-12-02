#!/usr/bin/env python3
"""local-rag command line tool.

Indexes document folders as collections and finds the chunks closest in meaning to a question.
Uses only the Python standard library and sqlite-vec, and the embeddings come from Ollama on this PC.
See USAGE.md for usage.
"""
import argparse
import contextlib
import fnmatch
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


TOOL_VERSION = "4.2.1"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONFIG_FILE = ROOT / "config.json"
MODELS_FILE = ROOT / "models.json"
# Only tests move the index location, with RAG_INDEX_DIR.
INDEX_DIR = Path(os.environ["RAG_INDEX_DIR"]).expanduser().resolve() if os.environ.get("RAG_INDEX_DIR") else ROOT / "indexes"
JOB_DIR = INDEX_DIR / ".jobs"  # locks and progress logs of index jobs (joblock.py)
IS_WINDOWS = os.name == "nt"

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "out", "coverage"}
# Hidden folders and files the operating system creates. They are not counted as skipped either.
JUNK_DIRS = {".Spotlight-V100", ".Trashes", ".fseventsd", ".TemporaryItems", "$RECYCLE.BIN", "System Volume Information"}
JUNK_FILES = {".ds_store", "thumbs.db", "desktop.ini", "ehthumbs.db", "icon\r"}
SECRET_SUFFIXES = (".pem", ".key", ".pfx", ".p12")
MAX_FILE_SIZE = 1024 * 1024  # text and markdown; document formats use loaders.max_bytes
MAX_CHUNK_SIZE = 1000
EMBED_BATCH_SIZE = 16
# Only the self-test changes the limit, with RAG_AUTO_REFRESH_LIMIT (so slow PCs get the same results).
AUTO_REFRESH_LIMIT_SECONDS = int(os.environ.get("RAG_AUTO_REFRESH_LIMIT") or 20)
TEST_DELAY_SECONDS = float(os.environ.get("RAG_TEST_DELAY") or 0)  # only when the self-test slows indexing down on purpose
NAME_PATTERN = re.compile(r"^[a-z0-9가-힣-]+$")
HEADING_PATTERN = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
CONFIG_KEYS = ("embed_model", "ollama_url", "num_ctx", "keep_alive", "query_instruction", "embed_chunks_per_sec")
# Markers that identify the project for a collection name (taken from the nearest parent folder)
PROJECT_MARKERS = (".git", ".github", ".vscode", ".agents", ".claude", ".idea", "AGENTS.md", "CLAUDE.md",
                   "package.json", "pyproject.toml")
NAME_BASE_LIMIT = 40


sys.path.insert(0, str(HERE))
import joblock  # noqa: E402
import loaders  # noqa: E402

# Formats indexed by default: text, markdown, Office, Hangul .hwpx, HTML and PDF (see loaders.py).
DEFAULT_EXTENSIONS = set(loaders.SUPPORTED_SUFFIXES)
from i18n import tr  # noqa: E402


def install_hint():
    return tr("local-rag is not installed on this PC. Ask your AI tool to install local-rag (or run `local-rag install`).")


class RagError(Exception):
    pass


# ---------------------------------------------------------------------------
# Paths and names
# ---------------------------------------------------------------------------

def nfc(text):
    """Normalize Korean file names to one form (NFC). macOS and external drives sometimes return NFD."""
    return unicodedata.normalize("NFC", text)


def path_key(path, windows=IS_WINDOWS):
    """Value used to compare two folder paths. Removes differences in Korean normalization and Windows letter case."""
    text = nfc(str(path))
    if windows:
        text = text.replace("/", "\\").rstrip("\\").lower()
    else:
        text = text.rstrip("/") or "/"
    return text


def windows_long_path(text, force=False):
    """Add the \\\\?\\ prefix so Windows can open paths longer than 260 characters. With force, add it regardless of length."""
    if text.startswith("\\\\?\\") or (len(text) < 240 and not force):
        return text
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


def os_path(path, force=False):
    text = str(path)
    return windows_long_path(text, force) if IS_WINDOWS else text


def find_on_disk(root, actual):
    """Find the actual relative path on disk. On file systems that keep names as written (like NTFS),
    a name written in NFC can differ from the NFD name on disk, so walk the folders to match it. None if not found."""
    root = Path(root)
    if os.path.exists(os_path(root / actual)):
        return actual
    current, parts = root, []
    for part in actual.split("/"):
        target = nfc(part)
        try:
            names = os.listdir(os_path(current))
        except OSError:
            return None
        match = next((name for name in names if nfc(name) == target), None)
        if match is None:
            return None
        parts.append(match)
        current = current / match
    return "/".join(parts)


def is_junk(name):
    lowered = name.lower()
    return name.startswith("._") or lowered in JUNK_FILES or name.startswith("~$") or name.startswith(".~lock.")


def sanitize_name(text):
    text = nfc(text).strip().lower()
    text = re.sub(r"[\s_.]+", "-", text)
    text = re.sub(r"[^a-z0-9가-힣-]", "", text)
    return re.sub(r"-{2,}", "-", text).strip("-")


def validate_name(name):
    if not name or not NAME_PATTERN.fullmatch(name):
        raise RagError(tr("A collection name can only contain lowercase English letters, digits, Korean letters and hyphens."))
    return name


def matches_any(path, patterns):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(name, pattern) for pattern in patterns)


# ---------------------------------------------------------------------------
# Config and DB
# ---------------------------------------------------------------------------

def load_config():
    if not CONFIG_FILE.is_file():
        raise RagError(tr("config.json is missing. {hint}", hint=install_hint()))
    try:
        with CONFIG_FILE.open(encoding="utf-8") as file:
            config = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise RagError(tr("Cannot read config.json: {error}", error=error)) from error
    for key in CONFIG_KEYS:
        if key not in config:
            raise RagError(tr("config.json has no {key} setting. {hint}", key=key, hint=install_hint()))
    return config


def open_db(path):
    connection = sqlite3.connect(os_path(path), timeout=30)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")
        if not hasattr(connection, "enable_load_extension"):
            raise RagError(tr("This Python cannot load SQLite extensions. {hint}", hint=install_hint()))
        try:
            import sqlite_vec
        except ImportError as error:
            raise RagError(tr("sqlite-vec is not installed. {hint}", hint=install_hint())) from error
        connection.enable_load_extension(True)
        try:
            sqlite_vec.load(connection)
        except sqlite3.OperationalError as error:
            raise RagError(tr("Could not load the sqlite-vec extension file (a security policy may have blocked it): {error}",
                              error=error)) from error
        finally:
            connection.enable_load_extension(False)
    except BaseException:
        connection.close()
        raise
    return connection


def db_metadata(connection):
    try:
        return dict(connection.execute("SELECT key, value FROM metadata").fetchall())
    except sqlite3.OperationalError as error:
        raise RagError(tr("Cannot read the collection database: {error}", error=error)) from error


def update_metadata(connection, key, value):
    connection.execute("INSERT OR REPLACE INTO metadata(key, value) VALUES(?, ?)", (key, value))
    connection.commit()


def collection_model(name):
    try:
        connection = open_db(INDEX_DIR / f"{name}.db")
    except (sqlite3.Error, RagError):
        return None
    try:
        return db_metadata(connection).get("model")
    finally:
        connection.close()


def collection_paths():
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(path for path in INDEX_DIR.glob("*.db") if not path.name.startswith("."))


def get_collection(name):
    validate_name(name)
    path = INDEX_DIR / f"{name}.db"
    if not path.is_file():
        if joblock.is_running(JOB_DIR, name):
            raise RagError(tr("Collection '{name}' has just started being created. Run the same command again in a few seconds.",
                              name=name))
        raise RagError(tr("Collection '{name}' does not exist. Check the name with `local-rag list` "
                          "or create it first with `local-rag index <folder>`.", name=name) + sync_hint(name))
    connection = open_db(path)
    metadata = db_metadata(connection)
    if "dimension" not in metadata:
        connection.close()
        raise RagError(tr("Collection '{name}' stopped partway through creation. "
                          "Remove it with `local-rag remove {name} --yes` and create it again.", name=name))
    return path, connection, metadata


def list_collections():
    rows = []
    for path in collection_paths():
        try:
            connection = open_db(path)
            try:
                metadata = db_metadata(connection)
                file_count = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
                chunk_count = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            finally:
                connection.close()
            rows.append((path.stem, metadata, file_count, chunk_count))
        except (sqlite3.Error, RagError):
            continue
    return rows


def find_collection_for_source(source):
    wanted = path_key(source)
    for name, metadata, _, _ in list_collections():
        if path_key(metadata.get("source", "")) == wanted:
            return name
    return None


def sync_hint(name):
    """When the local-rag.json of the current project lists the collection, a hint to make it with `local-rag sync`."""
    try:
        import project
        found = project.find_file(Path.cwd())
        if found and any(entry.get("name") == name for entry in project.load(found)["collections"]):
            return " " + tr("This project's local-rag.json lists it: run `local-rag sync` to make it on this PC.")
    except Exception:
        pass
    return ""


def is_inside(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except (ValueError, OSError):
        return False


def project_entry_for(source):
    """The local-rag.json entry for a document folder: (file, entry), or (file or None, None)."""
    import project
    found = project.find_file(source)
    if found is None:
        return None, None
    try:
        entries = project.load(found)["collections"]
    except project.ProjectFileError:
        return found, None
    for entry in entries:
        try:
            if path_key(project.entry_folder(found, entry)) == path_key(source):
                return found, entry
        except project.ProjectFileError:
            continue
    return found, None


def new_collection_name(args, source):
    """The name for a new collection: --name, else the name in the project's local-rag.json, else
    'project-folder-hash'. The job lock uses the same answer."""
    if args.name:
        return validate_name(args.name)
    if not getattr(args, "no_project_file", False):
        _, entry = project_entry_for(source)
        if entry and isinstance(entry.get("name"), str):
            try:
                return validate_name(entry["name"])
            except RagError:
                pass
    return validate_name(suggest_name(source))


def set_collection_id(name, value):
    path, connection, metadata = get_collection(name)
    try:
        if metadata.get("id") != value:
            update_metadata(connection, "id", value)
    finally:
        connection.close()


def record_quietly(name):
    """record_in_project, but a project file that cannot be written never fails the command: the collection is ready."""
    try:
        record_in_project(name)
    except OSError as error:
        print(tr("local-rag.json was not written ({error}). The collection is ready; only the project file was not "
                 "updated.", error=error))


def record_in_project(name):
    """Write the collection into the local-rag.json of the project that holds its folder (created at the nearest
    project root if there is none), so another PC can make the same collection with `local-rag sync`."""
    import project
    path, connection, metadata = get_collection(name)
    try:
        source = Path(metadata.get("source", ""))
        if not source.is_dir() or is_inside(source, ROOT) or is_inside(source, INDEX_DIR):
            return
        found = project.find_file(source)
        if found is None:
            root = project_root(source)
            if root is None:
                return
            found = root / project.FILE_NAME
        relative = project.relative_path(found, source)
        if relative is None:
            return
        try:
            data = project.load(found) if found.is_file() else project.empty()
        except project.ProjectFileError as error:
            print(tr("{error} It was left as it is.", error=error))
            return
        entries = data["collections"]
        current = metadata.get("id")

        def same_folder(entry):
            try:
                return path_key(project.entry_folder(found, entry)) == path_key(source)
            except project.ProjectFileError:
                return False

        entry = (next((item for item in entries if current and item.get("id") == current), None)
                 or next((item for item in entries if same_folder(item)), None)
                 or next((item for item in entries if item.get("name") == name), None))
        if entry is not None and current and entry.get("id") and entry["id"] != current:
            print(tr("{file} already lists another collection for this folder, so it was left as it is.", file=found))
            return
        if entry is None:
            entry = {}
            entries.append(entry)
        value = current or (entry.get("id") if isinstance(entry.get("id"), str) and entry.get("id") else None) \
            or project.new_id()
        if current != value:
            update_metadata(connection, "id", value)
        extensions, excludes = collection_settings(metadata)
        fields = {"id": value, "name": name, "path": relative, "description": metadata.get("description", ""),
                  "model": metadata.get("model", ""),
                  "ext": sorted(extensions) if extensions != DEFAULT_EXTENSIONS else None,
                  "exclude": excludes or None, "autoRefresh": metadata.get("auto_refresh", "on") == "on"}
        updated = {key: item for key, item in fields.items() if item is not None}
        updated.update({key: item for key, item in entry.items() if key not in fields})
        if updated != entry:
            entry.clear()
            entry.update(updated)
            project.save(found, data)
            print(tr("Recorded collection '{name}' in {file}. Commit this file so another PC can make the same "
                     "collection with `local-rag sync`.", name=name, file=found))
    finally:
        connection.close()


def project_root(source):
    """The project folder that holds the document folder (the nearest parent with a marker such as .git or AGENTS.md).
    None if there is none."""
    source = Path(source)
    stop = Path.home()
    current = source
    while True:
        if path_key(current) == path_key(stop) or current.parent == current:
            return None
        if any((current / marker).exists() for marker in PROJECT_MARKERS):
            return current
        current = current.parent


def name_base(source):
    source = Path(source)
    root = project_root(source)
    if root is None:
        parts = [source.parent.name, source.name]
    elif path_key(root) == path_key(source):
        parts = [source.name]
    else:
        parts = [root.name, *source.relative_to(root).parts]
    base = "-".join(part for part in (sanitize_name(item) for item in parts) if part) or "docs"
    if len(base) > NAME_BASE_LIMIT:
        base = base[:NAME_BASE_LIMIT].rsplit("-", 1)[0] or base[:NAME_BASE_LIMIT]
    return base


def suggest_name(source):
    """Choose a 'project-folder-hash' name. The hash comes from the folder path, so it never clashes with
    another project of the same name. The same folder always gets the same name."""
    source = Path(source)
    taken = {name: metadata.get("source", "") for name, metadata, _, _ in list_collections()}
    digest = hashlib.sha1(path_key(source).encode("utf-8")).hexdigest()
    base = name_base(source)
    for length in (4, 6, 8, 40):
        candidate = f"{base}-{digest[:length]}"
        if candidate not in taken or path_key(taken[candidate]) == path_key(source):
            return candidate
    return f"{base}-{digest}"


def create_database(path, name, description, source, config, auto_refresh=True):
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise RagError(tr("The collection DB already exists: {path}", path=path))
    _, dimension = embed(config, ["초기 벡터 차원 확인"])
    # Build under another name and swap it in, so a search or list during the build never sees a half-built DB.
    temporary = path.with_name(f".{path.stem}-new.db")
    remove_db_files(temporary)
    connection = open_db(temporary)
    try:
        connection.executescript(
            "CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            "CREATE TABLE files (path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, sha256 TEXT NOT NULL);"
            "CREATE TABLE chunks (id INTEGER PRIMARY KEY, path TEXT NOT NULL, title TEXT NOT NULL, modified TEXT NOT NULL, body TEXT NOT NULL);"
            "CREATE INDEX chunks_path ON chunks(path);"
        )
        connection.execute(f"CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding float[{dimension}] distance_metric=cosine)")
        metadata = {
            "name": name,
            "description": description,
            "source": str(source),
            "model": config["embed_model"],
            "dimension": str(dimension),
            "auto_refresh": "on" if auto_refresh else "off",
            "updated_at": "",
            "tool_version": TOOL_VERSION,
        }
        connection.executemany("INSERT INTO metadata(key, value) VALUES(?, ?)", metadata.items())
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()
        for suffix in ("-wal", "-shm"):
            Path(str(temporary) + suffix).unlink(missing_ok=True)
        for attempt in range(20):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.25)  # when Windows security software briefly holds the new file
    except BaseException:
        connection.close()
        remove_db_files(temporary)
        raise
    return open_db(path)


def remove_db_files(path):
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)


def stored_files(connection):
    return {row[0]: {"size": row[1], "mtime_ns": row[2], "sha256": row[3]}
            for row in connection.execute("SELECT path, size, mtime_ns, sha256 FROM files")}


def normalize_stored_paths(connection):
    """Convert paths stored as NFD by older versions to NFC. If the same file is stored twice, keep only one."""
    rows = connection.execute("SELECT path FROM files").fetchall()
    odd = [row[0] for row in rows if row[0] != nfc(row[0])]
    if not odd:
        return 0
    existing = {row[0] for row in rows}
    connection.execute("BEGIN")
    try:
        for path in odd:
            target = nfc(path)
            if target in existing:
                delete_file_rows(connection, path)
            else:
                connection.execute("UPDATE files SET path=? WHERE path=?", (target, path))
                connection.execute("UPDATE chunks SET path=? WHERE path=?", (target, path))
                existing.add(target)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return len(odd)


def normalize_model(model):
    """Ollama stores a name without a tag as '<name>:latest'."""
    model = (model or "").strip()
    return model if not model or ":" in model.rsplit("/", 1)[-1] else model + ":latest"


def model_catalog():
    try:
        with MODELS_FILE.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return {"default": "", "models": []}


def model_profile(model):
    """Each model embeds questions and documents in its own format. Models not in the list use no format."""
    for item in model_catalog().get("models", []):
        if item.get("name") == model:
            return item
    return {"name": model, "query": "{question}", "document": "{title}\n{text}"}


def fill(template, values):
    return re.sub(r"\{(\w+)\}", lambda match: values.get(match.group(1), match.group(0)), template)


def bind_model(config, model=None):
    """A copy of config bound to a specific model. Uses the speed measured for that model when there is one."""
    model = model or config["embed_model"]
    speeds = config.get("model_speeds") or {}
    speed = speeds.get(model) or (config["embed_chunks_per_sec"] if model == config["embed_model"] else
                                  config["embed_chunks_per_sec"] * 0.8)
    return dict(config, embed_model=model, embed_chunks_per_sec=speed)


# ---------------------------------------------------------------------------
# Finding and reading files
# ---------------------------------------------------------------------------

def run_git(root, *args, timeout=30):
    flags = {"creationflags": 0x08000000} if IS_WINDOWS else {}
    return subprocess.run(["git", "-C", str(root), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=False, timeout=timeout, **flags)


def path_is_git_repo(root):
    try:
        return run_git(root, "rev-parse", "--show-toplevel", timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def candidate_paths(root):
    """Files in the source folder (paths relative to the source, names exactly as on disk)."""
    if path_is_git_repo(root):
        try:
            result = run_git(root, "-c", "core.quotePath=false", "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        except (OSError, subprocess.SubprocessError) as error:
            raise RagError(tr("Could not get the git file list: {error}", error=error)) from error
        if result.returncode == 0:
            return [item.decode("utf-8", errors="replace") for item in result.stdout.split(b"\0") if item]
    walk_root = os_path(root, force=True)
    found = []
    try:
        for directory, dirs, files in os.walk(walk_root):
            dirs[:] = [name for name in dirs if name not in SKIP_DIRS and name not in JUNK_DIRS and not name.startswith("._")]
            for name in files:
                relative = os.path.relpath(os.path.join(directory, name), walk_root)
                found.append(relative.replace(os.sep, "/"))
    except OSError as error:
        raise RagError(tr("Cannot read the folder: {error}", error=error)) from error
    return found


def excluded_reason(relative, excludes):
    parts = relative.split("/")
    lowered = parts[-1].lower()
    if any(part in SKIP_DIRS for part in parts[:-1]):
        return tr("excluded folder")
    if lowered == ".env" or lowered.startswith(".env.") or lowered.endswith(SECRET_SUFFIXES):
        return tr("secret file")
    if excludes and matches_any(relative, excludes):
        return tr("user exclude pattern")
    return None


def discover_files(root, extensions, excludes, patterns=None):
    """Find the files to index. Looks only at size and modification time, not content."""
    records, skipped, protected = {}, {}, set()

    def skip(extension, reason):
        skipped[(extension, reason)] = skipped.get((extension, reason), 0) + 1

    for actual in candidate_paths(root):
        actual = actual.replace("\\", "/")
        parts = actual.split("/")
        if any(is_junk(part) for part in parts) or any(part in JUNK_DIRS for part in parts[:-1]):
            continue
        key = nfc(actual)
        if patterns and not matches_any(key, patterns):
            continue
        extension = Path(key).suffix.lower() or tr("(no extension)")
        reason = excluded_reason(key, excludes)
        if reason:
            skip(extension, reason)
            continue
        if extension not in extensions:
            skip(extension, tr("not a selected extension"))
            continue
        try:
            stat = os.stat(os_path(Path(root) / actual))
        except FileNotFoundError:
            continue
        except PermissionError:
            skip(extension, tr("no permission"))
            protected.add(key)
            continue
        except OSError:
            skip(extension, tr("cannot open (path length, etc.)"))
            protected.add(key)
            continue
        if stat.st_size > loaders.max_bytes(extension):
            skip(extension, tr("over 1MB") if extension in loaders.TEXT_SUFFIXES else tr("over 50MB"))
            continue
        if key in records:
            skip(extension, tr("same name in a different Unicode form"))
            continue
        records[key] = {"path": key, "actual": actual, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    return records, skipped, protected


def load_text(root, record):
    """Read a file and fill in its text and hash. If it cannot be read, return (reason, protected)."""
    suffix = Path(record["path"]).suffix.lower()
    limit = loaders.max_bytes(suffix)
    try:
        with open(os_path(Path(root) / record["actual"]), "rb") as file:
            data = file.read(limit + 1)
    except PermissionError:
        return tr("no permission"), True
    except FileNotFoundError:
        return tr("disappeared"), False
    except OSError:
        return tr("cannot open (path length, etc.)"), True
    if len(data) > limit:
        return (tr("over 1MB") if suffix in loaders.TEXT_SUFFIXES else tr("over 50MB")), False
    if suffix in loaders.DOCUMENT_SUFFIXES:
        try:
            record["text"] = loaders.load(record["path"], data)
        except loaders.LoadError as error:
            return tr("cannot read the document: {reason}", reason=error), False
        except Exception as error:  # a damaged file must not stop the whole collection
            return tr("cannot read the document: {reason}", reason=f"{type(error).__name__}: {error}"), False
        record["size"] = len(data)
        record["sha256"] = hashlib.sha256(data).hexdigest()
        return None, False
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        # UTF-16 with a BOM (Notepad "Unicode", Windows PowerShell 5.1 `>`): NUL bytes are expected here.
        data = data.decode("utf-16", errors="replace").encode("utf-8")
    if b"\0" in data[:8192]:
        return tr("binary file"), False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp949")
        except UnicodeDecodeError:
            return tr("not readable as UTF-8/CP949"), False
    record["text"] = text
    record["size"] = len(data)
    record["sha256"] = hashlib.sha256(data).hexdigest()
    return None, False


# ---------------------------------------------------------------------------
# Splitting into chunks
# ---------------------------------------------------------------------------

def split_long(text):
    """Split into chunks of at most 1,000 characters. Short paragraphs are merged within the limit."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= MAX_CHUNK_SIZE:
        return [text]
    units = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= MAX_CHUNK_SIZE:
            units.append((paragraph, "\n\n"))
            continue
        joiner = "\n\n"
        for line in paragraph.splitlines():
            line = line.rstrip()
            while len(line) > MAX_CHUNK_SIZE:
                units.append((line[:MAX_CHUNK_SIZE], joiner))
                line = line[MAX_CHUNK_SIZE:]
                joiner = "\n"
            if line.strip():
                units.append((line, joiner))
                joiner = "\n"
    result, current = [], ""
    for unit, joiner in units:
        if current and len(current) + len(joiner) + len(unit) > MAX_CHUNK_SIZE:
            result.append(current)
            current = unit
        else:
            current = f"{current}{joiner}{unit}" if current else unit
    if current:
        result.append(current)
    return result


def document_chunks(text, relative):
    """Split Markdown by headings (#, ##, ###) and other text by paragraphs. A # inside a code block is not a heading."""
    markdown = loaders.is_markdown_like(Path(relative).suffix)
    sections, titles, lines = [], [], []
    fence = None
    for line in text.splitlines():
        stripped = line.lstrip()
        if markdown and (stripped.startswith("```") or stripped.startswith("~~~")):
            marker = stripped[:3]
            fence = None if fence == marker else (fence or marker)
            lines.append(line)
            continue
        heading = HEADING_PATTERN.match(line) if markdown and fence is None else None
        if heading:
            if lines:
                sections.append((titles.copy(), "\n".join(lines)))
                lines = []
            level = len(heading.group(1))
            titles = titles[:level - 1] + [heading.group(2).strip()]
        else:
            lines.append(line)
    if lines:
        sections.append((titles.copy(), "\n".join(lines)))
    output = []
    for section_titles, body in sections:
        heading_path = " > ".join(section_titles)
        for piece in split_long(body):
            output.append((heading_path, piece))
    return output


def embedding_text(relative, title, body, model=None):
    filename = nfc(relative.rsplit("/", 1)[-1])
    heading = f"{filename} > {title}" if title else filename
    template = model_profile(model)["document"] if model else "{title}\n{text}"
    return fill(template, {"title": heading, "text": body})


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------

OLLAMA_STARTED = []


def start_ollama(config):
    """Start Ollama if it is off (the app, or the server if the app does not respond). Tries only once and writes
    notices to stderr (to protect --json output)."""
    if OLLAMA_STARTED:
        return False
    OLLAMA_STARTED.append(True)
    host = urllib.parse.urlparse(config["ollama_url"]).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        return False
    import kit
    app = kit.find_ollama_app()
    if app is None:
        raise RagError(tr("Ollama is not installed on this PC. Ask your AI tool to install local-rag (or run `local-rag install`)."))
    print(tr("Ollama is off, so starting it (this can take about a minute)."), file=sys.stderr, flush=True)
    with contextlib.redirect_stdout(sys.stderr):
        return bool(kit.bring_up_ollama(app, 40))


def ollama_embed(config, texts, retry=True):
    request = urllib.request.Request(
        config["ollama_url"].rstrip("/") + "/api/embed",
        data=json.dumps({
            "model": config["embed_model"],
            "input": texts,
            "keep_alive": config["keep_alive"],
            "options": {"num_ctx": config["num_ctx"]},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=300) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise RagError(tr("The embedding model {model} is not in Ollama on this PC. "
                              "Download it with `local-rag models --add {model}` and run the same command again.",
                              model=config["embed_model"])) from error
        raise RagError(tr("Ollama returned an error ({code}). Try again in a moment.", code=error.code)) from error
    except (urllib.error.URLError, ConnectionError) as error:
        if retry and start_ollama(config):
            return ollama_embed(config, texts, retry=False)
        raise RagError(tr("Ollama is off and could not be started. "
                          "Run `local-rag check` and see the next step in the Ollama item.")) from error
    except (TimeoutError, json.JSONDecodeError) as error:
        raise RagError(tr("Could not process the Ollama response: {error}", error=error)) from error
    vectors = payload.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts) or not vectors:
        raise RagError(tr("Ollama did not return the expected number of embedding vectors."))
    return vectors, check_vectors(vectors, len(texts))


# Models named "openai:<name>" are embedded by an OpenAI-compatible server instead of Ollama: OpenAI itself, or a
# local server such as LM Studio, llama.cpp's llama-server, vLLM or LocalAI (config "openai_base_url").
OPENAI_PREFIX = "openai:"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def is_openai_model(model):
    return (model or "").startswith(OPENAI_PREFIX)


def embed(config, texts):
    if is_openai_model(config["embed_model"]):
        return openai_embed(config, texts)
    return ollama_embed(config, texts)


def check_vectors(vectors, count):
    if not isinstance(vectors, list) or len(vectors) != count or not vectors:
        raise RagError(tr("The embedding server did not return the expected number of vectors."))
    dimension = len(vectors[0])
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != dimension or not dimension or any(
                not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector):
            raise RagError(tr("The embedding vectors differ in dimension or contain NaN or infinite values."))
    return dimension


def openai_embed(config, texts):
    base = (config.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    key_name = config.get("openai_api_key_env") or "OPENAI_API_KEY"
    key = os.environ.get(key_name, "")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    model = config["embed_model"][len(OPENAI_PREFIX):]
    request = urllib.request.Request(base + "/embeddings", headers=headers,
                                     data=json.dumps({"model": model, "input": texts}).encode("utf-8"))
    host = urllib.parse.urlparse(base).hostname or ""
    # A server on this PC must not go through a company proxy; remote servers use the system proxy settings.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if host in LOCAL_HOSTS else \
        urllib.request.build_opener()
    try:
        with opener.open(request, timeout=300) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            detail = error.read().decode("utf-8", errors="replace")[:300]
        except OSError:
            detail = ""
        if error.code in (401, 403):
            raise RagError(tr("The embedding server at {url} refused the request ({code}). Put the API key in the "
                              "environment variable {name}.", url=base, code=error.code, name=key_name)) from error
        raise RagError(tr("The embedding server at {url} returned an error ({code}): {detail}", url=base,
                          code=error.code, detail=detail)) from error
    except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
        raise RagError(tr("Could not reach the embedding server at {url}: {error}", url=base, error=error)) from error
    except json.JSONDecodeError as error:
        raise RagError(tr("Could not process the embedding server's response: {error}", error=error)) from error
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise RagError(tr("The embedding server did not return the expected number of vectors."))
    vectors = [item.get("embedding") for item in sorted(items, key=lambda item: item.get("index", 0))]
    return vectors, check_vectors(vectors, len(texts))


def query_vector(config, question):
    template = model_profile(config["embed_model"])["query"]
    text = fill(template, {"instruction": config.get("query_instruction", ""), "question": nfc(question)})
    vectors, dimension = embed(config, [text])
    return vectors[0], dimension


# ---------------------------------------------------------------------------
# Update plan and apply
# ---------------------------------------------------------------------------

class Plan:
    def __init__(self):
        self.changes = []      # files to re-embed
        self.restamps = []     # files with the same content but a new size or modification time
        self.deletions = []    # files to remove from the index
        self.skipped = {}
        self.held = 0          # number of removals held back because more than half disappeared

    def chunk_count(self):
        return sum(len(document_chunks(record["text"], record["path"])) for record in self.changes)


def collection_settings(metadata):
    extensions = parse_extensions(metadata.get("extensions"))
    excludes = json.loads(metadata.get("excludes", "[]") or "[]")
    return extensions, excludes


def explicit_keys(root, files):
    keys = []
    root_resolved = Path(root).resolve()
    for item in files:
        candidate = Path(item).expanduser()
        absolute = (candidate if candidate.is_absolute() else root_resolved / candidate).resolve()
        try:
            relative = absolute.relative_to(root_resolved).as_posix()
        except ValueError:
            relative_text = os.path.relpath(nfc(str(absolute)), nfc(str(root_resolved)))
            if relative_text.startswith(".."):
                raise RagError(tr("The file is outside the collection's source folder: {path}", path=item))
            relative = relative_text.replace(os.sep, "/")
        keys.append((nfc(relative), relative))
    return keys


def plan_update(connection, root, extensions, excludes, only=None, files=None, rebuild=False, prune=False):
    stored = stored_files(connection)
    plan = Plan()
    if files is not None:
        for key, actual in explicit_keys(root, files):
            actual = find_on_disk(root, actual) or actual
            record = {"path": key, "actual": actual}
            try:
                stat = os.stat(os_path(Path(root) / actual))
            except FileNotFoundError:
                if key in stored:
                    plan.deletions.append(key)
                continue
            reason = excluded_reason(key, excludes)
            if reason:
                raise RagError(tr("The requested file cannot be indexed ({reason}): {path}", reason=reason, path=key))
            record["size"], record["mtime_ns"] = stat.st_size, stat.st_mtime_ns
            reason, _ = load_text(root, record)
            if reason:
                raise RagError(tr("Cannot read the requested file ({reason}): {path}", reason=reason, path=key))
            plan.changes.append(record)
        return plan
    records, plan.skipped, protected = discover_files(root, extensions, excludes, only)
    relevant = {key for key in stored if not only or matches_any(key, only)}
    included = set()
    for key in sorted(records):
        record = records[key]
        previous = stored.get(key)
        if previous and not rebuild and previous["size"] == record["size"] and previous["mtime_ns"] == record["mtime_ns"]:
            included.add(key)
            continue
        reason, keep = load_text(root, record)
        if reason:
            extension = Path(key).suffix.lower()
            plan.skipped[(extension, reason)] = plan.skipped.get((extension, reason), 0) + 1
            if keep:
                protected.add(key)
            continue
        included.add(key)
        if previous and not rebuild and previous["sha256"] == record["sha256"]:
            plan.restamps.append(record)
        else:
            plan.changes.append(record)
    deletions = sorted(key for key in relevant if key not in included and key not in protected)
    if not only and deletions and len(deletions) > len(stored) / 2 and not prune:
        plan.held = len(deletions)
        deletions = []
    plan.deletions = deletions
    return plan


def delete_file_rows(connection, relative):
    ids = [row[0] for row in connection.execute("SELECT id FROM chunks WHERE path=?", (relative,))]
    connection.executemany("DELETE FROM vec_chunks WHERE rowid=?", ((rowid,) for rowid in ids))
    connection.execute("DELETE FROM chunks WHERE path=?", (relative,))
    connection.execute("DELETE FROM files WHERE path=?", (relative,))


def embed_record(config, record, on_batch=None):
    modified = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(record["mtime_ns"] / 1e9))
    chunks = document_chunks(record["text"], record["path"])
    vectors, dimension = [], None
    for offset in range(0, len(chunks), EMBED_BATCH_SIZE):
        batch = chunks[offset:offset + EMBED_BATCH_SIZE]
        result, current = embed(config, [embedding_text(record["path"], title, body, config["embed_model"])
                                                for title, body in batch])
        if dimension is not None and dimension != current:
            raise RagError(tr("The embedding dimension changed between requests."))
        dimension = current
        vectors.extend(result)
        if on_batch:
            on_batch(len(batch))
    return modified, chunks, vectors, dimension


class Progress:
    """Index progress. On a terminal it rewrites one line. When read through a pipe (like an AI tool), it writes
    a line every 10% or every 15 seconds."""

    def __init__(self, files, chunks, enabled=True):
        self.files, self.chunks, self.enabled = files, max(chunks, 1), enabled
        self.done_files = self.done_chunks = 0
        self.started = self.printed_at = time.time()
        self.bucket = -1
        self.interactive = sys.stderr.isatty()

    def add(self, chunks=0, files=0):
        self.done_chunks += chunks
        self.done_files += files
        if not self.enabled:
            return
        percent = min(self.done_chunks * 100 // self.chunks, 100)
        elapsed = time.time() - self.started
        left = ""
        if 0 < self.done_chunks < self.chunks and elapsed >= 5:
            left = tr(", about {time} left",
                      time=joblock.duration(elapsed / self.done_chunks * (self.chunks - self.done_chunks)))
        bar = "#" * (percent // 5) + "-" * (20 - percent // 5)
        line = f"[{bar}] {percent:3d}% " + tr("chunks {done_chunks}/{chunks}, files {done_files}/{files}, elapsed {elapsed}{left}",
                                               done_chunks=min(self.done_chunks, self.chunks), chunks=self.chunks,
                                               done_files=self.done_files, files=self.files,
                                               elapsed=joblock.duration(elapsed), left=left)
        if self.interactive:
            print("\r" + line + "   ", end="", file=sys.stderr, flush=True)
        elif percent // 10 != self.bucket or time.time() - self.printed_at >= 15 or self.done_files == self.files:
            self.bucket = percent // 10
            self.printed_at = time.time()
            print(line, file=sys.stderr, flush=True)

    def close(self):
        if self.enabled and self.interactive and self.files:
            print(file=sys.stderr)


def apply_plan(connection, config, plan, show_progress=True):
    """Save according to the plan. Saves after each file, so if it stops, the same command continues where it left off."""
    dimension = int(db_metadata(connection)["dimension"])
    done = 0
    progress = Progress(len(plan.changes), plan.chunk_count() if plan.changes else 0, show_progress and bool(plan.changes))
    for record in plan.changes:
        modified, chunks, vectors, current = embed_record(config, record, progress.add)
        if chunks and current != dimension:
            raise RagError(tr("The embedding vector dimension differs from the collection. "
                              "Check the model and rebuild with --rebuild."))
        connection.execute("BEGIN")
        try:
            delete_file_rows(connection, record["path"])
            for (title, body), vector in zip(chunks, vectors):
                cursor = connection.execute("INSERT INTO chunks(path, title, modified, body) VALUES(?, ?, ?, ?)",
                                            (record["path"], title, modified, body))
                connection.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES(?, ?)", (cursor.lastrowid, json.dumps(vector)))
            connection.execute("INSERT INTO files(path, size, mtime_ns, sha256) VALUES(?, ?, ?, ?)",
                               (record["path"], record["size"], record["mtime_ns"], record["sha256"]))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        done += 1
        progress.add(files=1)
        if TEST_DELAY_SECONDS:
            time.sleep(TEST_DELAY_SECONDS)
    progress.close()
    if plan.restamps or plan.deletions:
        connection.execute("BEGIN")
        try:
            for record in plan.restamps:
                connection.execute("UPDATE files SET size=?, mtime_ns=? WHERE path=?",
                                   (record["size"], record["mtime_ns"], record["path"]))
            for relative in plan.deletions:
                delete_file_rows(connection, relative)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    if done or plan.deletions:
        update_metadata(connection, "updated_at", time.strftime("%Y-%m-%d %H:%M:%S"))
    return done


def expected_seconds(config, chunks):
    return chunks / max(float(config["embed_chunks_per_sec"]), 0.001)


def print_skipped(skipped, stream=sys.stdout):
    for (extension, reason), count in sorted(skipped.items()):
        print(tr("Skipped {extension} / {reason}: {count}", extension=extension, reason=reason, count=count), file=stream)


def run_update(connection, config, name, root, extensions, excludes, only=None, files=None, rebuild=False,
               prune=False, dry_run=False):
    if not Path(root).is_dir():
        print(tr("Warning: the source folder was not found, so nothing was removed: {root}\n"
                 "If you moved the folder, run `local-rag move {name} <new path>`.", root=root, name=name), file=sys.stderr)
        return 0
    normalize_stored_paths(connection)
    plan = plan_update(connection, root, extensions, excludes, only, files, rebuild, prune)
    chunks = plan.chunk_count()
    if plan.held:
        print(tr("Warning: {count} indexed files (more than half) are gone from the source folder, so removing them is on hold. "
                 "If you moved the folder, run `local-rag move {name} <new path>`. If you really deleted them, add --prune.",
                 count=plan.held, name=name), file=sys.stderr)
    if dry_run:
        print(tr("Files to re-embed: {count}, chunks: {chunks}", count=len(plan.changes), chunks=chunks))
        print(tr("Files to remove: {count}, estimated time: {seconds:.1f}s", count=len(plan.deletions),
                 seconds=expected_seconds(config, chunks)))
        print_skipped(plan.skipped)
        return 0
    done = apply_plan(connection, config, plan)
    print(tr("Re-embedded files: {count}, removed files: {removed}", count=done, removed=len(plan.deletions)))
    print_skipped(plan.skipped)
    files = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    chunks_total = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    print(tr("Collection '{name}': {files} files, {chunks} chunks (model {model})", name=name, files=files, chunks=chunks_total,
             model=config["embed_model"]))
    return done


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def parse_extensions(value):
    if not value:
        return set(DEFAULT_EXTENSIONS)
    items = {item.strip().lower() for item in value.split(",") if item.strip()}
    return {item if item.startswith(".") else f".{item}" for item in items}


def split_values(values):
    if values is None:
        return None
    return [item.strip() for value in values for item in value.split(",") if item.strip()]


def resolve_folder(text):
    path = Path(text).expanduser().resolve()
    if not path.is_dir():
        raise RagError(tr("The folder does not exist or is not a folder: {path}", path=path))
    return path


def command_scan(args, config):
    root = resolve_folder(args.path)
    existing = find_collection_for_source(root)
    model = args.model or (collection_model(existing) if existing else config["embed_model"])
    config = bind_model(config, model)
    excludes = split_values(args.exclude) or []
    records, skipped, _ = discover_files(root, parse_extensions(args.ext), excludes)
    chunk_count, total_size = 0, 0
    for record in records.values():
        reason, _ = load_text(root, record)
        if reason:
            extension = Path(record["path"]).suffix.lower()
            skipped[(extension, reason)] = skipped.get((extension, reason), 0) + 1
            continue
        chunk_count += len(document_chunks(record["text"], record["path"]))
        total_size += record["size"]
    readable = sum(1 for record in records.values() if "text" in record)
    print(tr("To index: {count} files, {size:,} bytes, about {chunks} chunks", count=readable, size=total_size,
             chunks=chunk_count))
    print(tr("Estimated time: {seconds:.1f}s (model {model})", seconds=expected_seconds(config, chunk_count), model=model))
    if existing:
        print(tr("Existing collection: {name} (same folder, so it will be updated instead of created)", name=existing))
    else:
        print(tr("Suggested name: {name}", name=suggest_name(root)))
    print_skipped(skipped)


def command_index_new(args, config):
    if any((args.file, args.only, args.rebuild, args.prune, args.dry_run)):
        raise RagError(tr("Indexing a new folder only accepts --name, --desc, --ext, --exclude and --auto-refresh. "
                          "To preview, run `local-rag scan <folder>`."))
    source = resolve_folder(args.path)
    existing = find_collection_for_source(source)
    if existing:
        if args.name and args.name != existing:
            print(tr("This folder is already collection '{name}'. Updating '{name}' instead of creating a new one.", name=existing))
        args.name = existing
        command_index_existing(args, config)
        return
    name = new_collection_name(args, source)
    _, entry = (None, None) if getattr(args, "no_project_file", False) else project_entry_for(source)
    if entry and not args.name and entry.get("name") == name:
        # Make the collection the project file describes, unless an option says otherwise.
        if args.model is None and isinstance(entry.get("model"), str) and entry["model"].strip():
            model = normalize_model(entry["model"])
            if is_openai_model(model):
                raise RagError(tr("local-rag.json asks for {model}, an OpenAI-compatible server that receives every chunk "
                                  "of the documents. To use it, give it yourself: local-rag index \"{source}\" --model "
                                  "{model}", model=model, source=source))
            args.model = model
        if args.desc is None and isinstance(entry.get("description"), str):
            args.desc = entry["description"]
        if args.ext is None and isinstance(entry.get("ext"), list):
            args.ext = ",".join(str(item) for item in entry["ext"])
        if args.exclude is None and isinstance(entry.get("exclude"), list):
            args.exclude = [str(item) for item in entry["exclude"]]
        if args.auto_refresh is None and isinstance(entry.get("autoRefresh"), bool):
            args.auto_refresh = "on" if entry["autoRefresh"] else "off"
    args.name = name
    config = bind_model(config, args.model)
    db_path = INDEX_DIR / f"{name}.db"
    if db_path.exists():
        connection = open_db(db_path)
        old_metadata = db_metadata(connection)
        old_source = old_metadata.get("source", "")
        connection.close()
        if entry and entry.get("id") and entry.get("id") == old_metadata.get("id") and not Path(old_source).is_dir():
            # The project was cloned again somewhere else: the collection with the same id lost its folder.
            print(tr("Collection '{name}' of this project's local-rag.json pointed to {old}, which is gone. Connecting it "
                     "to this folder.", name=name, old=old_source))
            command_move(argparse.Namespace(name=name, path=str(source), force=False, plan=False, no_project_file=True),
                         config)
            command_index_existing(argparse.Namespace(**{**vars(args), "path": None}), config)
            return
        raise RagError(tr(
            "Collection '{name}' already uses another folder ({old_source}).\n"
            "- If you moved the source folder: local-rag move {name} \"{source}\"\n"
            "- To make a separate collection for this folder, give it another name: "
            "local-rag index \"{source}\" --name {suggested}",
            name=name, old_source=old_source, source=source, suggested=suggest_name(source)))
    connection = create_database(db_path, name, args.desc or "", source, config, args.auto_refresh != "off")
    try:
        extensions = parse_extensions(args.ext)
        excludes = split_values(args.exclude) or []
        update_metadata(connection, "extensions", ",".join(sorted(extensions)))
        update_metadata(connection, "excludes", json.dumps(excludes, ensure_ascii=False))
        print(tr("Creating collection '{name}': {source} (model {model})", name=name, source=source, model=config["embed_model"]))
        run_update(connection, config, name, source, extensions, excludes)
    finally:
        connection.close()


def command_index_existing(args, config):
    path, connection, metadata = get_collection(args.name)
    try:
        target = args.model or metadata.get("model") or config["embed_model"]
        config = bind_model(config, target)
        if args.desc is not None and not args.dry_run:
            update_metadata(connection, "description", args.desc)
        if args.auto_refresh is not None and not args.dry_run:
            update_metadata(connection, "auto_refresh", args.auto_refresh)
        settings_only = (args.desc is not None or args.auto_refresh is not None) and not any(
            (args.file, args.only, args.rebuild, args.prune, args.dry_run, args.ext is not None, args.exclude is not None, args.path,
             args.model))
        if settings_only:
            print(tr("Settings updated."))
            return
        extensions, excludes = collection_settings(metadata)
        if args.ext is not None:
            extensions = parse_extensions(args.ext)
        if args.exclude is not None:
            excludes = split_values(args.exclude)
        if not args.dry_run:
            update_metadata(connection, "extensions", ",".join(sorted(extensions)))
            update_metadata(connection, "excludes", json.dumps(excludes, ensure_ascii=False))
        source = Path(metadata["source"])
        if metadata.get("model") != target:
            print(tr("Changing the model from {old} to {new} and rebuilding the whole collection.", old=metadata.get("model"),
                     new=target))
            connection.close()
            connection = None
            rebuild_with_new_model(path, metadata, config, source, extensions, excludes, args)
            return
        run_update(connection, config, args.name, source, extensions, excludes, args.only, split_values(args.file),
                   args.rebuild, args.prune, args.dry_run)
    finally:
        if connection is not None:
            connection.close()


def rebuild_with_new_model(path, metadata, config, source, extensions, excludes, args):
    """After a model change, build a new DB in a temporary file and swap it in. If it fails, the existing collection stays."""
    if not source.is_dir():
        raise RagError(tr("Cannot rebuild because the source folder was not found: {source}. "
                          "If you moved the folder, run `local-rag move` first.", source=source))
    if args.file or args.only:
        raise RagError(tr("After changing the model, only the whole collection can be rebuilt. Run it without --file and --only."))
    name = metadata["name"]
    temporary = INDEX_DIR / f".{name}-rebuild.db"
    remove_db_files(temporary)
    replacement = create_database(temporary, name, metadata.get("description", ""), source, config,
                                  metadata.get("auto_refresh", "on") == "on")
    try:
        if metadata.get("id"):
            update_metadata(replacement, "id", metadata["id"])
        update_metadata(replacement, "extensions", ",".join(sorted(extensions)))
        update_metadata(replacement, "excludes", json.dumps(excludes, ensure_ascii=False))
        run_update(replacement, config, name, source, extensions, excludes, rebuild=True, prune=True, dry_run=args.dry_run)
        replacement.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        replacement.close()
    if args.dry_run:
        remove_db_files(temporary)
        return
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
        Path(str(temporary) + suffix).unlink(missing_ok=True)
    os.replace(temporary, path)


def command_index(args, config):
    if args.path:
        command_index_new(args, config)
    elif args.name:
        command_index_existing(args, config)
    else:
        import project
        if project.find_file(Path.cwd()) is not None:
            print(tr("No folder or --name given: making this project's collections ready, as `local-rag sync` does."))
            command_sync(argparse.Namespace(path=None, plan=bool(args.dry_run)), config)
            return
        names, _ = project_collections()
        if not names:
            raise RagError(tr("local-rag index needs a <folder> or --name (in a project, `local-rag index` alone "
                              "refreshes its collections)."))
        print(tr("No folder or --name given: refreshing this project's collections: {names}", names=", ".join(names)))
        failed = [name for name in names if run_self("index", "--name", name, *(["--dry-run"] if args.dry_run else [])) != 0]
        if failed:
            raise RagError(tr("Could not refresh: {names}", names=", ".join(failed)))
        return
    changed_settings = any(value is not None for value in (args.desc, args.model, args.ext, args.exclude,
                                                            args.auto_refresh))
    if not args.dry_run and not args.no_project_file and (args.path or changed_settings):
        record_quietly(args.name)


def command_move(args, config):
    path, connection, metadata = get_collection(args.name)
    try:
        new_root = resolve_folder(args.path)
        old_root = metadata.get("source", "")
        if path_key(new_root) == path_key(old_root):
            print(tr("'{name}' already uses this folder: {path}", name=args.name, path=new_root))
            return
        other = find_collection_for_source(new_root)
        if other and other != args.name:
            raise RagError(tr("This folder is already the source of collection '{name}'.", name=other))
        normalize_stored_paths(connection)
        stored = stored_files(connection)
        extensions, excludes = collection_settings(metadata)
        records, _, _ = discover_files(new_root, extensions, excludes)
        matched, changed, added = [], [], []
        for key, record in sorted(records.items()):
            previous = stored.get(key)
            if previous is None:
                added.append(key)
                continue
            if previous["size"] != record["size"]:
                changed.append(key)
                continue
            reason, _ = load_text(new_root, record)
            if not reason and record["sha256"] == previous["sha256"]:
                matched.append(record)
            else:
                changed.append(key)
        missing = sorted(key for key in stored if key not in records)
        print(tr("Changing the source folder of collection '{name}'", name=args.name))
        print(tr("- Now: {path}", path=old_root))
        print(tr("- New folder: {path}", path=new_root))
        print(tr("Files with the same content: {matched} (not re-embedded), changed files: {changed}, "
                 "new files: {added}, files missing from the new folder: {missing}",
                 matched=len(matched), changed=len(changed), added=len(added), missing=len(missing)))
        if stored and not matched and not args.force:
            raise RagError(tr("No file in the new folder has the same content. If it is a different folder, create a new "
                              "collection (`local-rag index \"{path}\" --name <new name>`). To change it anyway, add --force.",
                              path=new_root))
        if args.plan:
            print(tr("This was only the plan; nothing changed. To change it, run `local-rag move {name} \"{path}\"`.",
                     name=args.name, path=new_root))
            return
        connection.execute("BEGIN")
        try:
            connection.execute("UPDATE metadata SET value=? WHERE key='source'", (str(new_root),))
            for record in matched:
                connection.execute("UPDATE files SET size=?, mtime_ns=? WHERE path=?",
                                   (record["size"], record["mtime_ns"], record["path"]))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        print(tr("Source folder changed. {count} files with the same content are kept as they are.", count=len(matched)))
        if metadata.get("id") and not args.no_project_file:
            record_quietly(args.name)
        if changed or added or missing:
            print(tr("Update the rest ({changed} changed, {added} new, {missing} missing) with `local-rag index --name {name}`. "
                     "If auto refresh is on, the next search also picks them up.",
                     changed=len(changed), added=len(added), missing=len(missing), name=args.name))
    finally:
        connection.close()


def run_self(*args):
    """Run another local-rag command in a child process, showing its output as it goes. Returns the exit code."""
    return subprocess.call([sys.executable, str(HERE / "cli.py"), *args], env=dict(os.environ))


def sync_index_options(raw, ext_default):
    options = ["--desc", str(raw.get("description") or "")]
    ext = raw.get("ext")
    options += ["--ext", ",".join(str(item) for item in ext) if isinstance(ext, list) and ext else ext_default]
    exclude = raw.get("exclude")
    for pattern in (exclude if isinstance(exclude, list) and exclude else [""]):
        options += ["--exclude", str(pattern)]
    auto = raw.get("autoRefresh")
    options += ["--auto-refresh", "off" if auto is False else "on"]
    return options


def current_model(name):
    return collection_model(name) if name else None


def command_sync(args, config):
    """Make the collections listed in the project's local-rag.json on this PC: create missing ones, connect ones whose
    project moved, rebuild ones made with another model, and pick up changed files."""
    import project
    start = Path(args.path).expanduser() if args.path else Path.cwd()
    found = start.resolve() if start.is_file() else project.find_file(start)
    if found is None:
        raise RagError(tr("There is no local-rag.json in {path} or its parent folders. Make a collection in the project "
                          "first with `local-rag index <folder>`; it writes the file.", path=start.resolve()))
    try:
        data = project.load(found)
    except project.ProjectFileError as error:
        raise RagError(str(error)) from error
    print(tr("Project file: {path}", path=found))
    entries, failed = [], 0
    for raw in data["collections"]:
        try:
            name = validate_name(str(raw.get("name") or ""))
            folder = project.entry_folder(found, raw)
            model = normalize_model(str(raw.get("model") or ""))
        except (RagError, project.ProjectFileError) as error:
            print(f"[fail] {raw.get('name') or '?'}: {error}")
            failed += 1
            continue
        entry_id = raw.get("id") if isinstance(raw.get("id"), str) and raw.get("id").strip() else None
        entries.append({"id": entry_id, "name": name, "model": model, "folder": folder, "raw": raw})
    collections = [{"name": name, "id": metadata.get("id") or None, "source": metadata.get("source", ""),
                    "model": metadata.get("model")} for name, metadata, _, _ in list_collections()]
    actions = project.plan_sync(entries, collections,
                                lambda one, other: bool(one) and bool(other) and path_key(one) == path_key(other),
                                lambda folder: bool(folder) and Path(folder).is_dir())
    if not actions and not failed:
        print(tr("local-rag.json lists no collections."))
        return
    available = None if args.plan else ollama_model_names(config)
    if not args.plan and available is None and start_ollama(config):
        available = ollama_model_names(config)
    pulled = set()
    for item in actions:
        entry, action, current = item["entry"], item["action"], item["collection"]
        name, folder = entry["name"], entry["folder"]
        model = entry["model"] or (config["embed_model"] if action == "create" else current_model(current))
        if action == "folder-missing":
            print(f"[warn] " + tr("{name}: the folder {folder} is not in this copy of the project, so it was skipped.",
                                  name=name, folder=folder))
            continue
        if action == "name-taken":
            print(f"[fail] " + tr("{name}: this PC already has collection '{other}' for another project or folder.",
                                  name=name, other=current))
            print("        next: " + tr("give the collection another \"name\" in local-rag.json and run `local-rag sync` "
                                        "again, or remove the other one with `local-rag remove {other} --yes`.", other=current))
            failed += 1
            continue
        if action == "copy-in-use":
            print(f"[warn] " + tr("{name}: collection '{other}' on this PC belongs to another copy of the project that "
                                  "still exists ({path}). Nothing changed.", name=name, other=current, path=item["detail"]))
            print("        next: " + tr("to use this copy instead: local-rag move {other} \"{folder}\". If it is a "
                                        "different project, give the collection another \"name\" in local-rag.json.",
                                        other=current, folder=folder))
            continue
        if action in ("create", "move", "update") and (action == "create" or item["rebuild"]) and is_openai_model(model):
            print(f"[warn] " + tr("{name}: {model} is an OpenAI-compatible server, which receives every chunk of the "
                                  "documents, so it is not done automatically.", name=name, model=model))
            print("        next: " + tr("to do it yourself: local-rag index \"{folder}\" --name {name} --model {model}",
                                        folder=folder, name=name, model=model))
            continue
        target = current or name
        if action == "create":
            plan = tr("{name}: create from {folder} (model {model})", name=name, folder=folder, model=model)
        elif action == "move":
            plan = tr("{name}: connect collection '{other}' to {folder} (its old folder {old} is gone; files with the same "
                      "content are not embedded again)", name=name, other=target, folder=folder, old=item["move_from"])
        elif item["rebuild"]:
            plan = tr("{name}: collection '{other}' is already on this PC; rebuild it with {model}", name=name,
                      other=target, model=model)
        else:
            plan = tr("{name}: collection '{other}' is already on this PC; pick up changed files", name=name, other=target)
        if item["rebuild"] and action == "move":
            plan += " " + tr("Then rebuild it with {model}.", model=model)
        if args.plan:
            print("- " + plan)
            continue
        print(plan, flush=True)
        if (action == "create" or item["rebuild"]) and available is not None and model not in available \
                and model not in pulled and not is_openai_model(model):
            if run_self("models", "--add", model) != 0:
                print(f"[fail] " + tr("{name}: could not download the model {model}.", name=name, model=model))
                failed += 1
                continue
            pulled.add(model)
        if action == "move" and run_self("move", target, str(folder), "--no-project-file") != 0:
            print(f"[fail] " + tr("{name}: could not connect collection '{other}' to {folder}.", name=name, other=target,
                                  folder=folder))
            print("        next: " + tr("if it is a different folder, give the collection another \"name\" in "
                                        "local-rag.json and run `local-rag sync` again."))
            failed += 1
            continue
        options = sync_index_options(entry["raw"], ",".join(sorted(DEFAULT_EXTENSIONS)))
        if action == "create":
            code = run_self("index", str(folder), "--name", name, "--model", model, "--no-project-file", *options)
        else:
            code = run_self("index", "--name", target, "--no-project-file", *options,
                            *(["--model", model] if item["rebuild"] else []))
        if code != 0:
            print(f"[fail] " + tr("{name}: indexing stopped with exit code {code}. Running `local-rag sync` again continues "
                                  "it.", name=name, code=code))
            failed += 1
            continue
        value = entry["id"] or project.new_id()
        set_collection_id(target, value)
        if not entry["id"]:
            written = {"id": value, **{key: item for key, item in entry["raw"].items() if key != "id"}}
            entry["raw"].clear()
            entry["raw"].update(written)
            try:
                project.save(found, data)
            except OSError as error:
                print("[warn] " + tr("{name}: could not add the id to local-rag.json ({error}).", name=name, error=error))
        if target != name:
            print(f"[warn] " + tr("{name}: on this PC the collection is called '{other}'. Scripts that use the name "
                                  "from local-rag.json will not find it here.", name=name, other=target))
        else:
            print("[ok] " + tr("{name}: ready", name=name))
    if args.plan:
        print(tr("This was only the plan; nothing changed. To do it, run `local-rag sync`."))
    if failed:
        raise RagError(tr("{count} collections could not be made ready. See the [fail] lines above.", count=failed))


def refresh_before_search(connection, metadata, config, name, mode, notices):
    if mode == "no-refresh":
        notices.append(tr("[{name}] --no-refresh: searching the existing index without refreshing.", name=name))
        return
    if mode == "auto" and metadata.get("auto_refresh", "on") != "on":
        notices.append(tr("[{name}] Auto refresh is off, so searching the existing index.", name=name))
        return
    if joblock.is_running(JOB_DIR, name):
        notices.append(tr("[{name}] This collection is being indexed right now, so searching the index built so far. "
                          "Search again after indexing finishes to search the remaining documents too.", name=name))
        return
    root = Path(metadata.get("source", ""))
    if not root.is_dir():
        notices.append(tr("[{name}] The source folder was not found, so searching the existing index: {root}. "
                          "If you moved the folder, run `local-rag move {name} <new path>`.", name=name, root=root))
        return
    normalize_stored_paths(connection)
    extensions, excludes = collection_settings(metadata)
    plan = plan_update(connection, root, extensions, excludes)
    if plan.held:
        notices.append(tr("[{name}] {count} indexed files (more than half) are gone from the source folder, so removing them "
                          "is on hold. If you moved the folder, run `local-rag move {name} <new path>`.", name=name, count=plan.held))
    seconds = expected_seconds(config, plan.chunk_count())
    if seconds > AUTO_REFRESH_LIMIT_SECONDS:
        plan.changes = []
        plan.deletions = []
        apply_plan(connection, config, plan, show_progress=False)
        notices.append(tr("[{name}] Many documents changed (refresh would take about {seconds:.0f}s), so searched the existing "
                          "index without refreshing. Run `local-rag index --name {name}` and search again to find the changes.",
                          name=name, seconds=seconds))
        return
    done = apply_plan(connection, config, plan, show_progress=False)
    deleted = tr(", {count} files removed", count=len(plan.deletions)) if plan.deletions else ""
    notices.append(tr("[{name}] Auto refresh: {count} files re-embedded{deleted}", name=name, count=done, deleted=deleted))


def search_collection(name, question, config, limit, mode, notices):
    _, connection, metadata = get_collection(name)
    try:
        config = bind_model(config, metadata.get("model"))
        refresh_before_search(connection, metadata, config, name, mode, notices)
        vector, dimension = query_vector(config, question)
        if dimension != int(metadata["dimension"]):
            raise RagError(tr("The question embedding has a different dimension from the collection."))
        rows = connection.execute(
            "SELECT chunks.path, chunks.title, chunks.modified, chunks.body, vec_chunks.distance "
            "FROM vec_chunks JOIN chunks ON chunks.id=vec_chunks.rowid "
            "WHERE vec_chunks.embedding MATCH ? AND k=? ORDER BY vec_chunks.distance",
            (json.dumps(vector), limit),
        ).fetchall()
        source = metadata.get("source", "")
        return [{"similarity": round(1 - row[4], 4), "collection": name, "path": row[0],
                 "file": os.path.join(source, *(find_on_disk(source, row[0]) or row[0]).split("/")),
                 "title": row[1], "modified": row[2],
                 "text": row[3]} for row in rows]
    finally:
        connection.close()


def project_collections(start=None):
    """The collections of the project in the current folder: (names, missing names from local-rag.json).
    From the project's local-rag.json when there is one (matched by id, then by name); otherwise the collections whose
    source folder is inside the project (or inside the current folder when it is not in a project)."""
    import project
    start = Path(start or Path.cwd()).resolve()
    rows = list_collections()
    found = project.find_file(start)
    if found is not None:
        try:
            entries = project.load(found)["collections"]
        except project.ProjectFileError:
            entries = []
        names, missing = [], []
        for entry in entries:
            match = (next((name for name, metadata, _, _ in rows if entry.get("id") and metadata.get("id") == entry["id"]), None)
                     or next((name for name, _, _, _ in rows if name == entry.get("name")), None))
            if match:
                names.append(match)
            elif isinstance(entry.get("name"), str):
                missing.append(entry["name"])
        return names, missing
    root = project_root(start) or start
    home = Path.home().resolve()
    if root == home or root.parent == root:
        return [], []
    return [name for name, metadata, _, _ in rows if metadata.get("source") and is_inside(metadata["source"], root)], []


def resolve_search_name(name, notices):
    """--name also takes the folder name of a collection in the current project (for example `wiki` for
    memo1-wiki-3f9a), so nobody has to remember the hash."""
    if (INDEX_DIR / f"{name}.db").is_file():
        return name
    try:
        names, _ = project_collections()
    except Exception:
        return name
    wanted = nfc(name).lower()
    matches = []
    for candidate, metadata, _, _ in list_collections():
        if candidate in names and nfc(Path(metadata.get("source", "")).name).lower() == wanted:
            matches.append(candidate)
    if len(matches) == 1:
        notices.append(tr("[{name}] '{folder}' is the folder of collection '{name}' in this project.", name=matches[0],
                          folder=name))
        return matches[0]
    return name


def command_search(args, config):
    notices = []
    several = True
    if args.all:
        names = [name for name, _, _, _ in list_collections()]
        if not names:
            raise RagError(tr("There are no collections. Create one first with `local-rag index <folder>`."))
    elif args.name:
        names, several = [resolve_search_name(args.name, notices)], False
    else:
        names, missing = project_collections()
        if missing:
            notices.append(tr("This project's local-rag.json also lists {names}, which are not on this PC yet: run "
                              "`local-rag sync`.", names=", ".join(missing)))
        if not names and missing:
            raise RagError(tr("This project's collections ({names}) are not on this PC yet. Run `local-rag sync` first.",
                              names=", ".join(missing)))
        if not names:
            raise RagError(tr("No collection belongs to this folder ({path}). Choose one with --name <collection> (see "
                              "`local-rag list`) or search every collection with --all.", path=Path.cwd()))
        notices.append(tr("Searching this project's collections: {names}", names=", ".join(names)))
    mode = "refresh" if args.refresh else "no-refresh" if args.no_refresh else "auto"
    results = []
    for name in names:
        try:
            results.extend(search_collection(name, args.question, config, args.k, mode, notices))
        except RagError as error:
            if not several:
                raise
            notices.append(tr("[{name}] Skipped this collection: {error}", name=name, error=error))
    results.sort(key=lambda item: item["similarity"], reverse=True)
    results = results[:args.k]
    for rank, item in enumerate(results, 1):
        item["rank"] = rank
    if args.json:
        print(json.dumps({"question": args.question, "notices": notices, "results": results}, ensure_ascii=False, indent=2))
        return
    for notice in notices:
        print(notice)
    if not results:
        print(tr("No search results."))
    for item in results:
        print("\n" + tr("[{rank}] Similarity: {similarity:.4f} | Collection: {collection}", rank=item["rank"],
                        similarity=item["similarity"], collection=item["collection"]))
        print(tr("File: {path} | Title: {title} | Modified: {modified}", path=item["path"],
                 title=item["title"] or tr("(no title)"), modified=item["modified"]))
        print(item["text"])


def command_list(args, _config):
    rows = list_collections()
    items = [{
        "name": name,
        "description": metadata.get("description", ""),
        "source": metadata.get("source", ""),
        "source_exists": Path(metadata.get("source", "")).is_dir(),
        "files": files,
        "chunks": chunks,
        "model": metadata.get("model", ""),
        "auto_refresh": metadata.get("auto_refresh", "on"),
        "updated_at": metadata.get("updated_at", ""),
        "id": metadata.get("id", ""),
    } for name, metadata, files, chunks in rows]
    if args.json:
        print(json.dumps({"collections": items}, ensure_ascii=False, indent=2))
        return
    if not items:
        print(tr("There are no collections."))
        return
    for item in items:
        missing = "" if item["source_exists"] else tr(" | source folder missing (if you moved it, run local-rag move)")
        print(tr("{name} | {description} | {source} | {files} files | {chunks} chunks | {model} | "
                 "auto refresh {auto_refresh} | last updated {updated_at}{missing}",
                 name=item["name"], description=item["description"], source=item["source"], files=item["files"],
                 chunks=item["chunks"], model=item["model"], auto_refresh=item["auto_refresh"],
                 updated_at=item["updated_at"] or tr("never"), missing=missing))


def ollama_model_names(config):
    request = urllib.request.Request(config["ollama_url"].rstrip("/") + "/api/tags")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            return {item.get("name", "") for item in json.loads(response.read().decode("utf-8")).get("models", [])}
    except Exception:
        return None


def command_models(args, _config=None):
    """Model list and recommendations come from the installer, so they also work before installing."""
    sys.path.insert(0, str(HERE))
    import kit
    if args.add:
        return kit.main(["add-model", args.add] + (["--default"] if args.default else []))
    if args.recommend:
        return kit.main(["recommend"] + (["--json"] if args.json else []))
    return kit.main(["models"] + (["--json"] if args.json else []))


def command_eval(args):
    import evaluate
    sets = split_values(args.set) or ["ko", "en"]
    if args.models in ("catalog", "all"):
        models = [item["name"] for item in model_catalog().get("models", [])]
    elif args.models:
        models = [normalize_model(item) for item in split_values([args.models])]
    else:
        models = [load_config()["embed_model"]]
    # With --json, progress goes to stderr so stdout stays valid JSON.
    stream = sys.stderr if args.json else sys.stdout
    print(tr("Evaluating {models} on {sets}. Each model indexes the set into a temporary folder; your collections are "
             "not touched.", models=", ".join(models), sets=", ".join(sets)), file=stream, flush=True)
    results = evaluate.run(sets, models, limit=args.k, on_line=lambda line: print(line, file=stream, flush=True))
    if args.json:
        print(json.dumps({"results": results}, ensure_ascii=False, indent=2))
    if args.save:
        Path(args.save).write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if all("error" not in item for item in results) else 1


def command_remove(args):
    path = INDEX_DIR / f"{validate_name(args.name)}.db"
    if not path.exists():
        raise RagError(tr("Collection '{name}' does not exist.", name=args.name))
    if args.plan or not args.yes:
        answer = None if args.plan else confirm(tr("Remove collection '{name}'? Only its index file is deleted ({path}); "
                                                   "the source documents stay.", name=args.name, path=path))
        if answer is None:
            print(tr("Nothing removed yet. File to remove: {path}\nThe source documents are never removed. "
                     "To remove it, run `local-rag remove {name} --yes`.", path=path, name=args.name))
            return
        if not answer:
            print(tr("Nothing removed."))
            return
    remove_db_files(path)
    print(tr("Removed the DB file of collection '{name}'. The source documents are untouched.", name=args.name))


def confirm(question):
    """A person's yes or no at a terminal; None when nobody can answer (AI tools, pipes)."""
    sys.path.insert(0, str(HERE))
    import kit
    return kit.ask_yes_no(question, default=False) if kit.interactive() else None


def command_check(_args):
    sys.path.insert(0, str(HERE))
    import kit
    return kit.main(["check"])


def build_parser():
    import helptext
    parser = helptext.new_parser(prog="local-rag", description=tr("Turn document folders into a local RAG and search "
                                                                  "them."))
    parser.add_argument("--version", action="version", version=f"local-rag {TOOL_VERSION}",
                        help=tr("show the version and exit"))
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--debug", action="store_true", help=argparse.SUPPRESS)  # shows the traceback of an error
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>", title=tr("commands"))

    def command(name, text):
        return helptext.subcommand(commands, name, text, parents=[common])

    as_json = tr("print as JSON (for scripts and other programs)")
    extensions = tr("file extensions to include, separated by commas (default: every supported type, such as .md,.pdf)")
    excluded = tr("skip files and folders that match this pattern (can be given several times)")
    collection = tr("collection name (see local-rag list)")

    index = command("index", tr("create or update a collection"))
    index.add_argument("path", nargs="?", help=tr("document folder (leave it out and give --name to refresh one "
                                                  "collection, or give neither to refresh the current project's)"))
    index._positionals._group_actions.remove(index._actions[-1])
    index._optionals._group_actions.insert(0, index._actions[-1])
    index.add_argument("--desc", help=tr("what the collection holds, shown in the list and to AI tools"))
    index.add_argument("--name", help=tr("collection name (default: project-folder-hash, such as memo1-wiki-3f9a)"))
    index.add_argument("--model", help=tr("embedding model (for a new collection, or to rebuild an existing one with another model)"))
    index.add_argument("--dry-run", action="store_true", help=tr("only show what would change, without saving"))
    more = helptext.advanced(index)
    more.add_argument("--ext", help=extensions)
    more.add_argument("--exclude", action="append", help=excluded)
    more.add_argument("--auto-refresh", choices=("on", "off"), help=tr("pick up changed files before each search (on) "
                                                                       "or not (off)"))
    more.add_argument("--file", action="append", help=tr("re-embed only these files (paths in the source folder, separated "
                                                         "by commas or given several times)"))
    more.add_argument("--only", action="append", help=tr("re-embed only files that match this pattern (can be given several "
                                                         "times)"))
    more.add_argument("--rebuild", action="store_true", help=tr("embed every file again"))
    more.add_argument("--prune", action="store_true", help=tr("also remove files that are gone from the source folder when "
                                                              "more than half are gone"))
    more.add_argument("--no-project-file", action="store_true",
                      help=tr("do not write the collection into the project's local-rag.json"))

    search = command("search", tr("find chunks close to a question"))
    search.add_argument("question", help=tr("the question, in plain words"))
    target = search.add_mutually_exclusive_group()
    target.add_argument("--name", help=tr("collection to search, or its folder name in this project (default: the "
                                          "current project's collections)"))
    target.add_argument("--all", action="store_true", help=tr("search every collection on this PC"))
    search.add_argument("-k", type=int, default=5, help=tr("number of results (default 5)"))
    search.add_argument("--json", action="store_true", help=as_json)
    refresh = search.add_mutually_exclusive_group()
    refresh.add_argument("--refresh", action="store_true", help=argparse.SUPPRESS)  # pick up changes even when auto refresh is off
    refresh.add_argument("--no-refresh", action="store_true", help=argparse.SUPPRESS)  # search the index as it is

    listing = command("list", tr("list collections"))
    listing.add_argument("--json", action="store_true", help=as_json)

    sync = command("sync", tr("make the collections in the project's local-rag.json on this PC (create, reconnect, "
                              "update)"))
    sync.add_argument("path", nargs="?", help=tr("project folder or its local-rag.json (default: the current folder and "
                                                 "its parents)"))
    sync._positionals._group_actions.remove(sync._actions[-1])
    sync._optionals._group_actions.insert(0, sync._actions[-1])
    sync.add_argument("--plan", action="store_true", help=tr("only show what would be done"))

    scan = command("scan", tr("show the target files and estimated time without saving"))
    scan.add_argument("path", help=tr("document folder to look at"))
    scan.add_argument("--model", help=tr("embedding model to estimate the time with (default: the default model)"))
    more = helptext.advanced(scan)
    more.add_argument("--ext", help=extensions)
    more.add_argument("--exclude", action="append", help=excluded)

    move = command("move", tr("set the new path after moving a source folder"))
    move.add_argument("name", help=collection)
    move.add_argument("path", help=tr("the folder's new location"))
    move.add_argument("--plan", action="store_true", help=tr("only show what would change"))
    move.add_argument("--yes", action="store_true", help=argparse.SUPPRESS)  # accepted; move runs without it
    more = helptext.advanced(move)
    more.add_argument("--force", action="store_true", help=tr("change it even when no file in the new folder has the same "
                                                             "content"))
    more.add_argument("--no-project-file", action="store_true",
                      help=tr("do not write the new folder into the project's local-rag.json"))

    remove = command("remove", tr("remove a collection (source documents stay)"))
    remove.add_argument("name", help=collection)
    remove.add_argument("--plan", action="store_true", help=tr("only show what would be removed"))
    remove.add_argument("--yes", action="store_true", help=tr("remove without asking"))

    models = command("models", tr("available and downloaded embedding models"))
    models.add_argument("--add", metavar=tr("MODEL"),
                        help=tr("download a model (uses the offline bundle file if there is one)"))
    models.add_argument("--default", action="store_true", help=tr("with --add, make it the default model"))
    models.add_argument("--json", action="store_true", help=as_json)
    models.add_argument("--recommend", action="store_true", help=argparse.SUPPRESS)  # same as `local-rag recommend`

    command("check", tr("check the installation on this PC"))

    evaluate = command("eval", tr("measure how well embedding models find documents"))
    evaluate.add_argument("--set", action="append",
                          help=tr("evaluation set: ko, en, or a folder with docs/ and questions.json (default: ko and en)"))
    evaluate.add_argument("--models", help=tr("models separated by commas, or 'catalog' for every listed model "
                                              "(default: the default model)"))
    evaluate.add_argument("--json", action="store_true", help=as_json)
    more = helptext.advanced(evaluate)
    more.add_argument("-k", type=int, default=5, help=tr("a question counts as found when the right document is in "
                                                         "the first K results (default 5)"))
    more.add_argument("--save", help=tr("also write the results to this JSON file"))

    command("mcp", tr("run the MCP server over stdio (for MCP apps)"))
    for name, text in (("install", tr("install or update local-rag on this PC (see `local-rag install --help`)")),
                       ("update", tr("install the latest local-rag, keeping settings and collections")),
                       ("uninstall", tr("remove local-rag from this PC")),
                       ("recommend", tr("recommend an embedding model for this PC")),
                       ("mcp-config", tr("show or write the MCP server entry for an app")),
                       ("pack", tr("prepare an offline bundle on an external drive")),
                       ("prepare", None), ("copy-to", None)):
        commands.add_parser(name, add_help=False, **({} if text is None else {"help": text}))
    return parser


def setup_output():
    """On Windows, programs that read output through a pipe (like an AI tool's terminal) read UTF-8.
    Up to Python 3.14, piped output uses the system code page (CP949 on Korean Windows) and breaks characters,
    so switch it to UTF-8. Writing straight to a console is left as is, since Windows handles Unicode there."""
    for stream in (sys.stdout, sys.stderr):
        if not hasattr(stream, "reconfigure"):
            continue
        try:
            if IS_WINDOWS and not os.environ.get("PYTHONIOENCODING") and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
            else:
                stream.reconfigure(errors="replace", line_buffering=True)
        except (ValueError, OSError):
            pass


def index_job_key(args):
    """Lock name that keeps index jobs of the same collection from overlapping. None if unknown
    (run without a lock and show the error as is)."""
    try:
        if args.path:
            source = resolve_folder(args.path)
            return find_collection_for_source(source) or new_collection_name(args, source)
        return validate_name(args.name) if args.name else None
    except Exception:
        return None


def job_signature(args):
    data = {key: value for key, value in vars(args).items() if key != "debug"}
    if data.get("path"):
        data["path"] = path_key(Path(data["path"]).expanduser().resolve())
    return json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)


# Commands handled by the installer (kit.py). They run with any Python 3.10+, before the virtual environment exists.
KIT_COMMANDS = {"install", "uninstall", "update", "prepare", "pack", "copy-to", "recommend", "mcp-config"}


def main(argv=None):
    setup_output()
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in KIT_COMMANDS:
        import kit
        return kit.main(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "model", None):
        args.model = normalize_model(args.model)
    if getattr(args, "k", 1) < 1:
        parser.error(tr("-k must be 1 or more."))
    # --debug must show the traceback as is, so it runs right away without the lock.
    if args.command == "index" and not args.dry_run and not args.debug and not os.environ.get("RAG_NO_JOB"):
        key = index_job_key(args)
        if key:
            return joblock.run(JOB_DIR, key, job_signature(args), tr("index collection '{name}'", name=key),
                               lambda: run_command(args))
    return run_command(args)


def run_command(args):
    try:
        if args.command == "remove":
            command_remove(args)
            return 0
        if args.command == "check":
            return command_check(args)
        if args.command == "models":
            return command_models(args)
        if args.command == "eval":
            return command_eval(args)
        if args.command == "mcp":
            import mcp
            return mcp.serve()
        config = load_config()
        handlers = {"scan": command_scan, "index": command_index, "search": command_search,
                    "list": command_list, "move": command_move, "sync": command_sync}
        handlers[args.command](args, config)
        return 0
    except KeyboardInterrupt:
        print("\n" + tr("Stopped. Finished files are saved, so running the same command again continues where it left off."),
              file=sys.stderr)
        return 130
    except Exception as error:
        if args.debug:
            raise
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
