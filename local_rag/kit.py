#!/usr/bin/env python3
"""local-rag installer.

Uses only the standard library, so any Python on this PC can run it.
People do not run it by hand: AI tools (Copilot, Claude Code, Codex, etc.) run it following AGENTS.md.

  local-rag check                              check the installation on this PC
  local-rag install                            only show the install plan (changes nothing)
  local-rag install --yes                      install
  local-rag prepare [--os windows,mac]
                                               download an offline bundle (on a PC with internet access)
  local-rag copy-to <folder> [--with-indexes]
                                               copy for an offline bundle, or from an external drive to the home folder
  local-rag uninstall [--yes]                  remove PATH, RAG_HOME and skills (keeps Ollama, models, indexes)
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import time
import urllib.error
import urllib.request
from pathlib import Path

# i18n, progress and joblock live next to this file (works both when run directly and when imported by cli.py).
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n import tr  # noqa: E402


# The copy of local-rag this process runs from: a download, a clone, or the install folder itself.
SOURCE = Path(__file__).resolve().parent.parent
# The install folder. install copies the program here and use_home() points every path below to it.
KIT = SOURCE
OFFLINE = KIT / "offline"
SKILL_SOURCE = KIT / "skill" / "local-rag"
CONFIG_FILE = KIT / "config.json"
DEFAULT_CONFIG_FILE = KIT / "config.default.json"
INDEX_DIR = KIT / "indexes"
BACKUP_DIR = KIT / "backup"
MODELS_FILE = KIT / "models.json"
FALLBACK_MODEL = "embeddinggemma:300m"
# Default model of the older kit. PCs that used it as the default (without choosing it) switch to the new default on reinstall.
OLD_DEFAULT_MODELS = {"qwen3-embedding:0.6b"}
# Minimum Ollama version each model needs (from the model card)
MIN_OLLAMA = {"embeddinggemma:300m": (0, 11, 10)}
PROGRESS_PAGE = KIT / "progress.html"
SQLITE_VEC_VERSION = "0.1.9"
PYPDF_VERSION = "7.2.0"
# Portable Python (python-build-standalone) used when a PC has no suitable Python. install.sh and install.ps1 use the
# same release, and an offline bundle carries it (tests check that the three places agree).
PORTABLE_PYTHON_TAG = "20261124"
PORTABLE_PYTHON_VERSION = "3.13.18"
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
BLOCK_START = "# >>> local-rag >>>"
BLOCK_END = "# <<< local-rag <<<"
APPROVE_KEY = "chat.tools.terminal.autoApprove"
APPROVE_RULES = [
    ("/^local-rag (search|list|scan|check)( |$)/", True),
    ("/^local-rag index .*--dry-run( |$)/", True),
    ("/^local-rag models( --json| --recommend)*$/", True),
    ("/^local-rag remove( |$)/", False),
]
# Rules that the older github-copilot-local-rag kit added. Removed on install so they cannot match some other `rag` program.
OLD_APPROVE_RULES = [
    ("/^rag (search|list|scan|check)( |$)/", True),
    ("/^rag index .*--dry-run( |$)/", True),
    ("/^rag models( --json)?$/", True),
    ("/^rag remove( |$)/", False),
]
# Rules added to Claude Code (permissions.allow in ~/.claude/settings.json). Only read-only commands.
CLAUDE_RULES = ["Bash(local-rag search:*)", "Bash(local-rag list:*)", "Bash(local-rag scan:*)", "Bash(local-rag check:*)",
                "Bash(local-rag models)", "Bash(local-rag models --recommend:*)"]
OLD_CLAUDE_RULES = ["Bash(rag search:*)", "Bash(rag list:*)", "Bash(rag scan:*)", "Bash(rag check:*)", "Bash(rag models)"]


def portable_python_asset(platform_name):
    return f"cpython-{PORTABLE_PYTHON_VERSION}+{PORTABLE_PYTHON_TAG}-{platform_name}-install_only.tar.gz"


def portable_python_download(platform_name):
    asset = portable_python_asset(platform_name)
    return (f"python/{asset}",
            f"https://github.com/astral-sh/python-build-standalone/releases/download/{PORTABLE_PYTHON_TAG}/{asset}")


DOWNLOADS = {
    "windows": [
        ("ollama/windows/OllamaSetup.exe", "https://ollama.com/download/OllamaSetup.exe"),
        portable_python_download("x86_64-pc-windows-msvc"),
    ],
    "mac": [
        ("ollama/mac/Ollama-darwin.zip", "https://ollama.com/download/Ollama-darwin.zip"),
        portable_python_download("aarch64-apple-darwin"),
        portable_python_download("x86_64-apple-darwin"),
    ],
    "linux": [
        portable_python_download("x86_64-unknown-linux-gnu"),
    ],
}
# What install copies into the install folder (everything else there, such as .venv, config.json, indexes and
# backup, is kept). offline/ is copied only partly: the small wheels, not installers or models.
PROGRAM_ITEMS = ("local_rag", "bin", "skill", "locales", "eval", "tests", "docs", "models.json", "config.default.json",
                 "README.md", "README.ko.md", "CHANGELOG.md", "LICENSE", "AGENTS.md", "CLAUDE.md", "GEMINI.md",
                 "install.sh", "install.ps1", "offline/wheels", "offline/README.md")
# Not carried in an offline bundle (each PC makes its own)
COPY_SKIP = {".venv", "python", "python-download.tar.gz", "__pycache__", ".git", "backup", "config.json", "progress.html",
             ".jobs"}
JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
PROGRESS = None  # progress page (only while installing or preparing an offline bundle)


def install_step_labels():
    """Step names of the install progress page, in the current language."""
    return [tr("Program files"), tr("Virtual environment and sqlite-vec"), "Ollama", tr("Embedding model"),
            tr("config.json and speed test"), tr("Register the local-rag command"), tr("AI tool skills"),
            tr("Auto-approve rules"), tr("MCP apps"), tr("Older kit and previous indexes"), tr("Self-test")]


class KitError(Exception):
    pass


class ModelUnavailable(KitError):
    """The model registry has no such model, or this PC's Ollama is too old for it.

    Downloading it directly would not help either, so ensure_model does not fall back to that.
    """


# ---------------------------------------------------------------------------
# Common
# ---------------------------------------------------------------------------

def say(text=""):
    print(text, flush=True)


def note(text):
    """One line inside a step. Also kept on the progress page."""
    if PROGRESS:
        PROGRESS.note(text)
    else:
        say(f"  {text}")


def setup_output():
    """AI tools that read through a pipe on Windows expect UTF-8 (until Python 3.14 pipe output is CP949 and breaks)."""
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


def command_line(*parts):
    """A command that can be pasted into a terminal as is. Windows PowerShell needs & before a command that starts with a quote."""
    text = " ".join(f'"{part}"' if (" " in str(part) or not str(part).isascii() or "\\" in str(part) or "/" in str(part))
                    else str(part) for part in parts)
    # Git Bash (MSYSTEM) and cmd do not take PowerShell's &; PowerShell sets PSModulePath for its child processes.
    powershell = IS_WINDOWS and not os.environ.get("MSYSTEM") and "PSModulePath" in os.environ
    return ("& " + text) if powershell else text


def current_os():
    return "windows" if IS_WINDOWS else "mac" if IS_MAC else "linux"


def python_machine():
    """CPU type of this Python. With x64 Python on a Windows ARM PC, the OS is ARM64 but Python is amd64."""
    if IS_WINDOWS:
        tag = sysconfig.get_platform().lower()
        return "amd64" if tag.endswith("amd64") else "arm64" if tag.endswith("arm64") else "x86"
    return platform.machine()


def is_junk(name):
    return name.startswith("._") or name.lower() in JUNK_NAMES


def home():
    return Path.home()


def default_home():
    """The install folder: LOCAL_RAG_HOME, or ~/.local-rag."""
    value = os.environ.get("LOCAL_RAG_HOME")
    return Path(os.path.expandvars(value)).expanduser().absolute() if value else home() / ".local-rag"


def use_home(path):
    """Point every install folder path to path. OFFLINE, SKILL_SOURCE and MODELS_FILE keep pointing to SOURCE:
    the program and offline files are read from where this process runs until they are copied."""
    global KIT, CONFIG_FILE, INDEX_DIR, BACKUP_DIR, PROGRESS_PAGE
    KIT = Path(path)
    CONFIG_FILE = KIT / "config.json"
    INDEX_DIR = KIT / "indexes"
    BACKUP_DIR = KIT / "backup"
    PROGRESS_PAGE = KIT / "progress.html"


def program_files_state(destination=None):
    """'here' when this process already runs from the install folder, 'current' when the installed program is the same
    as this copy, otherwise 'copy'."""
    destination = KIT if destination is None else Path(destination)
    if same_folder(destination, SOURCE):
        return "here"
    for item in PROGRAM_ITEMS:
        source = SOURCE / item
        target = destination / item
        if not source.exists():
            continue
        files = [source] if source.is_file() else [path for path in source.rglob("*")
                                                   if path.is_file() and "__pycache__" not in path.parts]
        for path in files:
            other = target / path.relative_to(source) if source.is_dir() else target
            if not other.is_file() or other.stat().st_size != path.stat().st_size or other.read_bytes() != path.read_bytes():
                return "copy"
    return "current"


def copy_program(destination):
    """Copy the program into the install folder, replacing the previous version's program files only."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for item in PROGRAM_ITEMS:
        source = SOURCE / item
        target = destination / item
        if not source.exists():
            continue
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "._*"))
            copied += sum(1 for path in target.rglob("*") if path.is_file())
        else:
            shutil.copy2(source, target)
            copied += 1
    for name in ("local-rag", "local-rag.cmd"):
        path = destination / "bin" / name
        if path.exists() and not IS_WINDOWS:
            path.chmod(path.stat().st_mode | 0o111)
    return copied

def venv_python(kit=None):
    kit = KIT if kit is None else kit
    return kit / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temporary, path)


def openai_url():
    if OPENAI_URL_OVERRIDE:
        return OPENAI_URL_OVERRIDE.rstrip("/")
    config = load_json(CONFIG_FILE) or {}
    return (config.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")


def ollama_url():
    config = load_json(CONFIG_FILE) or load_json(DEFAULT_CONFIG_FILE) or {}
    return config.get("ollama_url", "http://127.0.0.1:11434").rstrip("/")


def local_request(path, payload=None, timeout=10):
    """Send a request to this PC's Ollama. Bypasses the company proxy."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(ollama_url() + path, data=data, headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(request, timeout=timeout)


def ollama_running():
    try:
        with local_request("/api/version", timeout=3) as response:
            return json.loads(response.read().decode("utf-8")).get("version", "?")
    except Exception:
        return None


def ollama_models():
    try:
        with local_request("/api/tags", timeout=5) as response:
            return [item.get("name", "") for item in json.loads(response.read().decode("utf-8")).get("models", [])]
    except Exception:
        return None


def wait_for(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        value = check()
        if value:
            return value
        time.sleep(1)
    return check()


def free_bytes(path):
    path = Path(path)
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def internet_ok(url="https://pypi.org/simple/sqlite-vec/"):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=6):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def explain_network_error(error, url):
    text = str(error)
    if "CERTIFICATE" in text.upper() or "SSL" in text.upper():
        return tr("Could not connect to {url} because of a certificate error. Do not turn off certificate checks; "
                  "ask your IT department whether a company certificate setting is needed.", url=url)
    return tr("Could not connect to {url} ({error}). If the company network blocks it, prepare an offline bundle on a "
              "PC with internet access and bring that install folder here.", url=url, error=text)


# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------

SYNC_MARKERS = ("onedrive", "icloud drive", "mobile documents", "dropbox", "google drive", "googledrive")


def windows_drive(path_text):
    """'C:\\a\\b' -> 'c:', UNC path -> '\\\\server\\share'."""
    text = path_text.replace("/", "\\")
    if text.startswith("\\\\"):
        parts = text[2:].split("\\")
        return ("\\\\" + "\\".join(parts[:2])).lower()
    return text[:2].lower() if len(text) > 1 and text[1] == ":" else ""


def location_problems(kit=None):
    """Things about the install folder location that may cause trouble."""
    kit = KIT if kit is None else kit
    problems = []
    lowered = str(kit).lower()
    if any(marker in lowered for marker in SYNC_MARKERS):
        problems.append(tr("It is inside a sync folder (OneDrive, iCloud Drive, etc.)."))
    if IS_WINDOWS:
        if windows_drive(str(kit)) != windows_drive(str(home())):
            problems.append(tr("It is on a different drive from the home folder (external drive, network drive, etc.)."))
        else:
            try:
                import ctypes
                kind = ctypes.windll.kernel32.GetDriveTypeW(windows_drive(str(kit)) + "\\")
                if kind in (2, 4):
                    problems.append(tr("It is on a removable drive or a network drive."))
            except Exception:
                pass
        if len(str(kit)) > 150:
            problems.append(tr("The path is too long (over 150 characters)."))
    else:
        try:
            if os.stat(kit).st_dev != os.stat(home()).st_dev:
                problems.append(tr("It is on a different disk from the home folder (external drive, etc.)."))
        except OSError:
            pass
    try:
        if same_folder(kit, default_home()):
            raise OSError("the default install folder may sit inside a dotfiles repository")
        result = subprocess.run(["git", "-C", str(kit), "rev-parse", "--show-toplevel"], capture_output=True,
                                encoding="utf-8", errors="replace", timeout=10)
        top = (result.stdout or "").strip()
        if result.returncode == 0 and top and Path(top).resolve() != kit.resolve():
            problems.append(tr("It is inside another Git repository ({path}).", path=top))
    except (OSError, subprocess.SubprocessError):
        pass
    return problems


def suggested_home_folder():
    return home() / "local-rag"


# ---------------------------------------------------------------------------
# Python and the virtual environment
# ---------------------------------------------------------------------------

def python_problem(executable=None):
    """Whether this Python can install. None when there is no problem."""
    version = sys.version_info
    if IS_WINDOWS and "\\windowsapps\\" in sys.executable.lower():
        return tr("The Microsoft Store Python stores settings files in another place, so it cannot be used. "
                  "Run again with Python from python.org (the installer in the offline bundle).")
    if IS_WINDOWS and sys.maxsize <= 2 ** 32:
        return tr("This is a 32-bit Python. Run again with a 64-bit Python.")
    if IS_WINDOWS and python_machine() == "arm64":
        return tr("This Python is for ARM64. sqlite-vec exists only for Windows x64 Python, so run again with the Windows x64 "
                  "(amd64) Python from python.org (x64 Python also works on ARM PCs).")
    if executable is None and version < (3, 10):
        return tr("This Python ({version}) is too old. Version 3.10 or later is needed.",
                  version=f"{version.major}.{version.minor}")
    connection = sqlite3.connect(":memory:")
    try:
        if not hasattr(connection, "enable_load_extension"):
            if IS_MAC:
                return tr("This Python cannot load SQLite extensions (the macOS built-in Python, or a Python made by some "
                          "install tools). Run again with Homebrew Python (brew install python). The macOS Python from "
                          "python.org cannot load extensions either.")
            return tr("This Python cannot load SQLite extensions. Run again with Python from python.org.")
    finally:
        connection.close()
    return None


def venv_state(kit=None):
    """The sqlite-vec version when the virtual environment works, otherwise None."""
    kit = KIT if kit is None else kit
    python = venv_python(kit)
    if not python.exists():
        return None
    code = ("import sqlite3, sqlite_vec; c = sqlite3.connect(':memory:'); c.enable_load_extension(True); "
            "sqlite_vec.load(c); print(c.execute('select vec_version()').fetchone()[0])")
    try:
        result = subprocess.run([str(python), "-c", code], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def wheel_tag_matches(name, os_name, machine):
    machine = machine.lower()
    if os_name == "windows":
        return "win_amd64" in name and machine in ("amd64", "x86_64")
    if os_name == "mac":
        return "macosx" in name and (("arm64" in name) == (machine == "arm64"))
    if os_name == "linux":
        return "manylinux" in name and (("aarch64" in name) == (machine in ("aarch64", "arm64")))
    return False


def offline_wheel():
    folder = OFFLINE / "wheels"
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob(f"sqlite_vec-{SQLITE_VEC_VERSION}-*.whl")):
        if not is_junk(path.name) and wheel_tag_matches(path.name, current_os(), python_machine()):
            return path
    return None


def install_pypdf(python, env):
    """pypdf lets local-rag read PDF files. Optional: without it, PDF files are skipped with a reason."""
    wheels = sorted((OFFLINE / "wheels").glob(f"pypdf-{PYPDF_VERSION}-*.whl")) if (OFFLINE / "wheels").is_dir() else []
    command = ([python, "-m", "pip", "install", "--no-index", "--no-deps", str(wheels[0])] if wheels else
               [python, "-m", "pip", "install", f"pypdf=={PYPDF_VERSION}"])
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        say("  " + tr("pypdf could not be installed, so PDF files will be skipped (other formats work)."))
        return False
    return True


def base_python():
    return getattr(sys, "_base_executable", None) or sys.executable


def make_venv():
    target = KIT / ".venv"
    if target.exists():
        if Path(sys.prefix).resolve() == target.resolve():
            raise KitError(tr("This was run with the Python of this folder's virtual environment (.venv). "
                              "Run again with a Python outside the virtual environment."))
        say("  " + tr("The existing virtual environment does not work on this PC, so a new one is made."))
        try:
            shutil.rmtree(target)
        except OSError as error:
            raise KitError(tr("Could not delete the existing virtual environment ({error}). Fully quit your AI tool "
                              "(VS Code, etc.), open it again and ask again.", error=error)) from error
    subprocess.run([base_python(), "-m", "venv", str(target)], check=True)
    python = str(venv_python())
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    wheel = offline_wheel()
    if wheel:
        say("  " + tr("Installing sqlite-vec from the offline bundle: {file}", file=wheel.name))
        subprocess.run([python, "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)], check=True, env=env)
    else:
        if IS_WINDOWS and python_machine() != "amd64":
            raise KitError(tr("sqlite-vec exists only for Windows x64 Python. Run again with the Windows x64 Python "
                              "from python.org."))
        say("  " + tr("No offline bundle file fits this PC, so sqlite-vec {version} is downloaded from the internet.",
                      version=SQLITE_VEC_VERSION))
        result = subprocess.run([python, "-m", "pip", "install", f"sqlite-vec=={SQLITE_VEC_VERSION}"], env=env)
        if result.returncode != 0:
            raise KitError(tr("Could not download sqlite-vec. On a company network, use the internal pip mirror, or "
                              "prepare an offline bundle on a PC with internet access and bring that folder here."))
    version = venv_state()
    if not version:
        raise KitError(tr("sqlite-vec was installed but could not be loaded. A security policy may block extension "
                          "files (.dll, .dylib). Check with your IT department."))
    install_pypdf(python, env)
    return version


# ---------------------------------------------------------------------------
# Ollama and models
# ---------------------------------------------------------------------------

def windows_ollama_dir():
    return Path(os.environ.get("LOCALAPPDATA", str(home() / "AppData" / "Local"))) / "Programs" / "Ollama"


def find_ollama_app():
    if IS_WINDOWS:
        app = windows_ollama_dir() / "ollama app.exe"
        return app if app.exists() else None
    if IS_MAC:
        for folder in (Path("/Applications"), home() / "Applications"):
            if (folder / "Ollama.app").exists():
                return folder / "Ollama.app"
        return None
    # Linux: the ollama binary (installed with https://ollama.com/install.sh, usually run by systemd).
    found = shutil.which("ollama") or next((path for path in ("/usr/local/bin/ollama", "/usr/bin/ollama")
                                            if Path(path).is_file()), None)
    return Path(found) if found else None


def start_ollama_app(app):
    if IS_WINDOWS:
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([str(app)], creationflags=flags, close_fds=True)
    elif IS_MAC:
        subprocess.run(["open", str(app)], check=False)
    else:
        # Linux has no app: run the server in the background (the systemd service, when there is one, is off).
        log = home() / ".ollama" / "logs" / "local-rag-serve.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as out:
            subprocess.Popen([str(app), "serve"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             start_new_session=True, close_fds=True)


def start_ollama_server(app):
    """Start the Ollama server directly instead of the app (only when the app does not respond).

    macOS: on first launch the Ollama app shows a 'Move to Applications?' dialog (when outside the Applications folder)
    and a password dialog for installing the command line tool, and waits for answers before starting the server.
    When installing from an AI tool nobody sees these dialogs and it can hang, so the app is closed.
    Windows: when security software or a session without a screen keeps the tray app from starting, use ollama.exe
    in the same folder. When the Ollama app starts later, it stops this server and switches to its own.
    """
    if IS_MAC:
        binary = app / "Contents" / "Resources" / "ollama"
    elif IS_WINDOWS:
        binary = app.parent / "ollama.exe"
    else:
        return False
    if not binary.is_file():
        return False
    log = home() / ".ollama" / "logs" / "local-rag-serve.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        if IS_MAC:
            subprocess.run(["pkill", "-f", str(app / "Contents" / "MacOS")], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.Popen([str(binary), "serve"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             start_new_session=True, close_fds=True)
        else:
            flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            subprocess.Popen([str(binary), "serve"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             creationflags=flags, close_fds=True)
    return True


def ollama_log_tail(lines=4):
    """Error lines (or the last lines) from the latest Ollama log, to show why Ollama does not start."""
    folders = [home() / ".ollama" / "logs"]
    if IS_WINDOWS:
        folders.insert(0, Path(os.environ.get("LOCALAPPDATA", "")) / "Ollama")
    logs = [folder / name for folder in folders for name in ("server.log", "app.log", "local-rag-serve.log")]
    logs = sorted((path for path in logs if path.is_file()), key=lambda path: path.stat().st_mtime, reverse=True)
    if not logs:
        return ""
    try:
        text = logs[0].read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
    except OSError:
        return ""
    errors = [line for line in text if re.search(r"level=(ERROR|WARN)|error|panic|failed|denied", line, re.I)]
    picked = (errors or text)[-lines:]
    return f"[{logs[0]}] " + " / ".join(line.strip()[:200] for line in picked)


def ollama_log_text(tail):
    """The ' Ollama log: ...' suffix of an error message, or an empty string."""
    return " " + tr("Ollama log: {log}", log=tail) if tail else ""


def ollama_failed(action):
    """Error when Ollama could not be started. Shows the log so the AI can see the cause and pick the next step."""
    return KitError(tr("Ollama does not respond ({when}). Ask the same thing once more; if it still fails, restart the "
                       "PC and ask again. If security software blocks Ollama, contact your company IT staff.", when=action)
                    + ollama_log_text(ollama_log_tail()))


def bring_up_ollama(app, seconds):
    """Start the Ollama app and wait until it responds. If the app does not respond, start the server directly."""
    start_ollama_app(app)
    # On macOS, 60 seconds so the user can answer the dialogs
    if wait_for(ollama_running, 60 if IS_MAC else seconds):
        return True
    if start_ollama_server(app):
        if IS_MAC:
            note(tr("The Ollama app was stuck at a dialog, so the Ollama server was started directly instead of the app. "
                    "If Ollama is off after the PC restarts, local-rag turns it on again when it needs it."))
        else:
            note(tr("The Ollama app did not respond, so the Ollama server was started directly instead of the app. "
                    "If Ollama is off after the PC restarts, local-rag turns it on again when it needs it."))
        return wait_for(ollama_running, 30)
    return False


def offline_file(relative):
    path = OFFLINE / relative
    return path if path.is_file() and path.stat().st_size > 0 else None


def install_ollama():
    """Install Ollama from the offline bundle installer (or from the internet). Does not use administrator rights."""
    system = current_os()
    if system == "linux":
        raise KitError(tr("On Linux, install Ollama following https://ollama.com/download and then ask again."))
    relative = "ollama/windows/OllamaSetup.exe" if IS_WINDOWS else "ollama/mac/Ollama-darwin.zip"
    installer = offline_file(relative)
    if installer is None:
        url = dict(DOWNLOADS[system])[relative] if relative in dict(DOWNLOADS[system]) else None
        if not url or not internet_ok(url):
            raise KitError(tr("There is no Ollama installer and the internet cannot be reached. Prepare an offline "
                              "bundle on a PC with internet access and bring that install folder here."))
        installer = download(url, OFFLINE / relative)
    if IS_WINDOWS:
        if free_bytes(windows_ollama_dir()) < 5 * 1024 ** 3:
            raise KitError(tr("Installing Ollama needs at least 5GB of free space on drive C."))
        marker = Path(os.environ.get("LOCALAPPDATA", "")) / "Ollama" / "upgraded"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
        say("  " + tr("Installing Ollama (without administrator rights, may take a few minutes)."))
        process = subprocess.Popen([str(installer), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"])
        if process.wait() != 0:
            raise KitError(tr("The Ollama installer ended with an error (exit code {code}). Run {installer} yourself "
                              "from File Explorer to install it, then ask again.",
                              code=process.returncode, installer=installer))
    else:
        # Put it in the Applications folder when writable. Elsewhere, Ollama asks to move itself on every launch.
        target = Path("/Applications") if os.access("/Applications", os.W_OK) else home() / "Applications"
        target.mkdir(exist_ok=True)
        say("  " + tr("Unpacking the Ollama app into {folder} (without administrator rights).", folder=target))
        subprocess.run(["ditto", "-x", "-k", str(installer), str(target)], check=True)
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(target / "Ollama.app")], check=False)
    app = find_ollama_app()
    if app is None:
        raise KitError(tr("Ollama was installed but the app was not found. Run the installer yourself, then ask again."))
    if not wait_for(ollama_running, 20) and not bring_up_ollama(app, 90):
        raise ollama_failed(tr("right after installing"))


def windows_registry_value(name):
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def ollama_models_dir():
    value = os.environ.get("OLLAMA_MODELS") or windows_registry_value("OLLAMA_MODELS")
    return Path(os.path.expandvars(value)).expanduser() if value else home() / ".ollama" / "models"


def normalize_model(model):
    """Ollama stores a name without a tag as '<name>:latest'."""
    model = (model or "").strip()
    return model if not model or ":" in model.rsplit("/", 1)[-1] else model + ":latest"


def model_catalog():
    data = load_json(MODELS_FILE) or {}
    return data.get("models", []), data.get("default") or FALLBACK_MODEL


def catalog_entry(model):
    return next((item for item in model_catalog()[0] if item.get("name") == model), None)


def default_model():
    """The default model from config.json. If not set yet, the default chosen when the offline bundle was prepared,
    and otherwise the default in models.json."""
    configured = (load_json(CONFIG_FILE) or {}).get("embed_model")
    if configured:
        return configured
    carried = (load_json(OFFLINE / "MANIFEST.json") or {}).get("default_model")
    if carried and model_files(OFFLINE / "models", carried):
        return carried
    return model_catalog()[1]


def ollama_supports(model):
    """Whether the running Ollama is new enough for this model. Unknown versions (off, just installed) count as yes."""
    need, version = MIN_OLLAMA.get(model), ollama_running()
    if not need or not version:
        return True
    numbers = tuple(int(part) for part in re.findall(r"\d+", version)[:3])
    return numbers >= need


def install_default_model():
    """The default model to use when installing (without --model).

    PCs still on the older kit's default (Qwen3) switch to the new default (models.json). A model the user chose
    stays, and so does the current one when the new default cannot be obtained (not in this PC's Ollama, not in the
    offline bundle, and no internet). Existing collections keep the model they were made with, so they are not affected.
    """
    current = default_model()
    config = load_json(CONFIG_FILE) or {}
    new = model_catalog()[1]
    if not ollama_supports(new):
        # This PC's Ollama is too old for the new default model, so use the old default.
        return current if current != new else sorted(OLD_DEFAULT_MODELS)[0]
    if (current == new or not config.get("embed_model") or config.get("embed_model_chosen")
            or current not in OLD_DEFAULT_MODELS):
        return current
    if (new in (ollama_models() or []) or model_files(OFFLINE / "models", new)
            or internet_ok("https://registry.ollama.ai/v2/")):
        return new
    return current


def model_label(model):
    entry = catalog_entry(model)
    if not entry:
        return model
    return tr("{model} ({maker}, {country}, about {size}MB)", model=model, maker=entry["maker"],
              country=country_text(entry["country"]), size=entry["size_mb"])


def model_parts(model):
    name, _, tag = model.partition(":")
    namespace, _, short = name.rpartition("/")
    return namespace or "library", short, tag or "latest"


def manifest_path(models_dir, model):
    namespace, short, tag = model_parts(model)
    return Path(models_dir) / "manifests" / "registry.ollama.ai" / namespace / short / tag


def model_files(models_dir, model):
    """The manifest and blob files of this model in a models folder."""
    manifest = manifest_path(models_dir, model)
    data = load_json(manifest)
    if not data:
        return None
    digests = [data["config"]["digest"]] + [layer["digest"] for layer in data.get("layers", [])]
    blobs = [Path(models_dir) / "blobs" / digest.replace(":", "-") for digest in digests]
    return manifest, blobs


def offline_models():
    """Names of the models carried in offline/models."""
    root = OFFLINE / "models" / "manifests" / "registry.ollama.ai"
    found = []
    if root.is_dir():
        for manifest in sorted(root.glob("*/*/*")):
            if manifest.is_file() and not is_junk(manifest.name):
                namespace, short, tag = manifest.parts[-3:]
                name = f"{short}:{tag}" if namespace == "library" else f"{namespace}/{short}:{tag}"
                if model_files(OFFLINE / "models", name):
                    found.append(name)
    return found


def copy_model(source_dir, target_dir, model, verify=True):
    """Copy the manifest and blobs. A blob's name is its sha256, so the content is checked after copying."""
    found = model_files(source_dir, model)
    if not found:
        raise KitError(tr("There are no {model} model files in {folder}.", model=model, folder=source_dir))
    manifest, blobs = found
    need = sum(blob.stat().st_size for blob in blobs)
    if free_bytes(target_dir) < need + 200 * 1024 ** 2:
        raise KitError(tr("Not enough space to copy the model (about {size}GB needed): {folder}",
                          size=f"{need / 1024 ** 3:.1f}", folder=target_dir))
    (Path(target_dir) / "blobs").mkdir(parents=True, exist_ok=True)
    done = 0
    for blob in blobs:
        target = Path(target_dir) / "blobs" / blob.name
        if not (target.exists() and target.stat().st_size == blob.stat().st_size):
            shutil.copyfile(blob, target)
        if verify and file_sha256(target) != blob.name.split("-", 1)[1]:
            target.unlink(missing_ok=True)
            raise KitError(tr("A model file is damaged: {file}. Copy the offline bundle again.", file=blob.name))
        done += blob.stat().st_size
        if PROGRESS:
            PROGRESS.update(done, need, tr("Copying {model} {done}MB / {total}MB", model=model,
                                           done=f"{done / 1024 ** 2:,.0f}", total=f"{need / 1024 ** 2:,.0f}"))
    target_manifest = manifest_path(target_dir, model)
    target_manifest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(manifest, target_manifest)


def download_model_from_registry(target_dir, model):
    """Download the manifest and blobs straight from the model registry (registry.ollama.ai) without Ollama.
    The content is checked after downloading."""
    target_dir = Path(target_dir)
    namespace, short, tag = model_parts(model)
    base = f"https://registry.ollama.ai/v2/{namespace}/{short}"
    accept = {"Accept": "application/vnd.docker.distribution.manifest.v2+json"}
    url = f"{base}/manifests/{tag}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=accept), timeout=60) as response:
            manifest_bytes = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ModelUnavailable(tr("The model registry has no {model} model. Check the name and tag "
                                      "(for example embeddinggemma:300m).", model=model)) from error
        raise KitError(explain_network_error(error, url)) from error
    except urllib.error.URLError as error:
        raise KitError(explain_network_error(error, url)) from error
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    digests = [manifest["config"]["digest"]] + [layer["digest"] for layer in manifest.get("layers", [])]
    for digest in digests:
        blob = target_dir / "blobs" / digest.replace(":", "-")
        if blob.is_file() and file_sha256(blob) == digest.split(":", 1)[1]:
            continue
        download(f"{base}/blobs/{digest}", blob, label=tr("{model} model file", model=model))
        if file_sha256(blob) != digest.split(":", 1)[1]:
            blob.unlink(missing_ok=True)
            raise KitError(tr("The downloaded model file has a different hash: {digest}. Ask again.", digest=digest))
    path = manifest_path(target_dir, model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(manifest_bytes)


def pull_model(model):
    entry = catalog_entry(model)
    if entry:
        note(tr("Downloading the {model} model from the internet (about {size}MB).", model=model, size=entry["size_mb"]))
    else:
        note(tr("Downloading the {model} model from the internet.", model=model))
    try:
        with local_request("/api/pull", {"model": model, "stream": True}, timeout=3600) as response:
            for line in response:
                item = json.loads(line.decode("utf-8") or "{}")
                if item.get("error"):
                    if "file does not exist" in item["error"] or "not found" in item["error"]:
                        raise ModelUnavailable(tr("The model registry has no {model} model. Compare the name with the "
                                                  "list of `local-rag models`.", model=model))
                    if "newer version" in item["error"]:
                        raise ModelUnavailable(tr("This PC's Ollama (version {version}) is too old for the {model} model "
                                                  "(the model registry does have it). Update Ollama, or when installing, "
                                                  "run again with --model qwen3-embedding:0.6b.",
                                                  version=ollama_running(), model=model))
                    raise KitError(tr("Could not download the {model} model: {error}", model=model, error=item["error"]))
                total, done = item.get("total"), item.get("completed")
                if total and done and PROGRESS:
                    PROGRESS.update(done, total, tr("Downloading {model} {done}MB / {total}MB", model=model,
                                                    done=f"{done / 1024 ** 2:,.0f}", total=f"{total / 1024 ** 2:,.0f}"))
    except (urllib.error.URLError, OSError) as error:
        raise KitError(tr("Could not download the {model} model: {error}", model=model, error=error)) from error


def ensure_model(model):
    """Make sure Ollama has the model. Returns how it was obtained, for display."""
    if model in (ollama_models() or []):
        return tr("already present")
    if model_files(OFFLINE / "models", model):
        target = ollama_models_dir()
        service = Path("/usr/share/ollama/.ollama/models")
        if (not IS_WINDOWS and not IS_MAC and not os.environ.get("OLLAMA_MODELS") and service.is_dir()
                and not os.access(service, os.W_OK)):
            # The official Linux install runs Ollama as the ollama user, which does not read ~/.ollama/models.
            raise KitError(tr("Ollama runs as a system service on this PC and keeps its models in {folder}, which needs "
                              "administrator rights. Copy the model files with `sudo cp -r \"{source}/.\" {folder}/` and "
                              "`sudo chown -R ollama:ollama {folder}`, then run the same command again.",
                              folder=service, source=OFFLINE / "models"))
        note(tr("Copying the {model} model files from the offline bundle into the Ollama models folder: {folder}",
                model=model, folder=target))
        copy_model(OFFLINE / "models", target, model)
        if wait_for(lambda: model in (ollama_models() or []), 30):
            return tr("copied from the offline bundle")
        raise KitError(tr("The model files were copied but Ollama did not find the model. Quit the Ollama app, start "
                          "it again, then ask again."))
    try:
        pull_model(model)
    except ModelUnavailable:  # wrong name, or Ollama is too old
        raise
    except KitError as error:
        # Networks like a company proxy where Ollama cannot download but local-rag (which follows the system proxy
        # settings) can: local-rag downloads it and adds it like an offline bundle file.
        note(tr("Ollama could not download the model, so local-rag downloads it directly ({error}).", error=error))
        download_model_from_registry(OFFLINE / "models", model)
        return tr("{result} (downloaded by local-rag directly)", result=ensure_model(model))
    if model not in (ollama_models() or []):
        raise KitError(tr("Could not download the {model} model. On a company network, prepare an offline bundle on a "
                          "PC with internet access and bring that folder here.", model=model))
    return tr("downloaded from the internet")


def collection_models(index_dir=None):
    """The model each collection was made with."""
    index_dir = INDEX_DIR if index_dir is None else index_dir
    found = {}
    for path in sorted(Path(index_dir).glob("*.db")) if Path(index_dir).is_dir() else []:
        if path.name.startswith("."):
            continue
        try:
            connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
            try:
                model = dict(connection.execute("SELECT key, value FROM metadata").fetchall()).get("model")
            finally:
                connection.close()
        except sqlite3.Error:
            continue
        if model:
            found.setdefault(model, []).append(path.stem)
    return found


def is_openai(model):
    """Models named "openai:<name>" come from an OpenAI-compatible server, not from Ollama."""
    return (model or "").startswith("openai:")


def ollama_needed(models):
    return any(not is_openai(model) for model in models)


def needed_models(chosen=None):
    """Models to prepare when installing: the default model, models used by collections, and models in the offline bundle."""
    models = [chosen or default_model()]
    for model in list(collection_models()) + offline_models():
        if model not in models:
            models.append(model)
    return models


def measure_speed(config, model):
    """Embed 16 Korean paragraphs at once to measure this PC's chunks per second."""
    paragraph = ("사내 문서 검색 속도를 재기 위한 시험 문단입니다. 장비 점검 기준과 보고 절차, 담당자 배정 규칙을 설명합니다. " * 12)[:900]
    if is_openai(model):
        import cli
        bound = dict(config, embed_model=model)
        try:
            _, dimension = cli.embed(bound, ["준비"])
            started = time.time()
            cli.embed(bound, [paragraph] * 16)
        except cli.RagError as error:
            raise KitError(str(error)) from error
        return round(16 / max(time.time() - started, 0.001), 3), dimension
    payload = {"model": model, "keep_alive": config["keep_alive"], "options": {"num_ctx": config["num_ctx"]}}
    for attempt in range(3):
        try:
            with local_request("/api/embed", dict(payload, input=["준비"]), timeout=300) as response:
                dimension = len(json.loads(response.read().decode("utf-8"))["embeddings"][0])
            started = time.time()
            with local_request("/api/embed", dict(payload, input=[paragraph] * 16), timeout=600) as response:
                json.loads(response.read().decode("utf-8"))
            return round(16 / max(time.time() - started, 0.001), 3), dimension
        except urllib.error.HTTPError as error:
            try:
                detail = error.read().decode("utf-8", errors="replace")[:300]
            except OSError:
                detail = ""
            if attempt < 2:
                # A freshly downloaded model sometimes fails on its first load. Try again shortly.
                note(tr("Ollama error ({code}), measuring again in 10 seconds. {detail}", code=error.code, detail=detail))
                time.sleep(10)
                continue
            raise KitError(tr("Could not embed with the {model} model (Ollama error {code}: {detail}). Ask the same "
                              "thing again, and if the error repeats, check the Ollama log.",
                              model=model, code=error.code, detail=detail)
                           + ollama_log_text(ollama_log_tail())) from error
        except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as error:
            raise KitError(tr("Could not measure the speed of the {model} model ({error}). Check that Ollama is running.",
                              model=model, error=error)) from error


# Settings chosen by the user that survive a reinstall (the rest of config.json comes from config.default.json).
PRESERVED_CONFIG_KEYS = ("ollama_url", "openai_base_url", "openai_api_key_env", "lang", "docs", "agents",
                         "auto_approve", "mcp", "repo", "previous_kits")


def write_config(model=None, measure=(), chosen=False):
    """Write config.json with the default model and the speed of each measured model.
    chosen: whether the user chose the default model."""
    config = load_json(DEFAULT_CONFIG_FILE)
    if not config:
        raise KitError(tr("config.default.json is missing. Download local-rag again."))
    current = load_json(CONFIG_FILE) or {}
    for key in PRESERVED_CONFIG_KEYS:
        if current.get(key) is not None:
            config[key] = current[key]
    config["embed_model"] = model or current.get("embed_model") or model_catalog()[1]
    config["embed_model_chosen"] = bool(chosen) or bool(current.get("embed_model_chosen")
                                                         and current.get("embed_model") == config["embed_model"])
    speeds = dict(current.get("model_speeds") or {})
    results = {}
    for name in dict.fromkeys([config["embed_model"], *measure]):
        speeds[name], dimension = measure_speed(config, name)
        results[name] = (speeds[name], dimension)
    config["model_speeds"] = speeds
    config["embed_chunks_per_sec"] = speeds[config["embed_model"]]
    save_json(CONFIG_FILE, config)
    return config["embed_model"], results


# ---------------------------------------------------------------------------
# PATH and RAG_HOME
# ---------------------------------------------------------------------------

def shell_quote(text):
    return "'" + text.replace("'", "'\"'\"'") + "'"


def shell_block(kit):
    return (f"{BLOCK_START}\nexport LOCAL_RAG_HOME={shell_quote(str(kit))}\n"
            f"export PATH=\"$LOCAL_RAG_HOME/bin:$PATH\"\n{BLOCK_END}\n")


def text_with_block(text, block):
    """Replace the local-rag block in a settings file, or append it. An empty block removes it."""
    pattern = re.compile(re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END) + r"\n?", re.S)
    if pattern.search(text):
        return pattern.sub(lambda _: block, text, count=1)
    if not block:
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + ("\n" if text else "") + block


def shell_rc_file():
    shell = os.environ.get("SHELL", "")
    if "zsh" in shell:
        return home() / ".zshrc"
    if "bash" in shell:
        if not IS_MAC:
            return home() / ".bashrc"
        # A login bash reads only the first of these that exists: creating .bash_profile would hide ~/.profile.
        for name in (".bash_profile", ".bash_login", ".profile"):
            if (home() / name).exists():
                return home() / name
        return home() / ".bash_profile"
    return home() / ".profile"


def windows_path_value(raw, bin_dir, remove=(), expand=lambda text: text):
    """Remove old local-rag paths from the raw user Path (variables not expanded) and append bin_dir once.
    An empty bin_dir only removes."""
    def norm(text):
        return expand(text.strip().strip('"')).rstrip("\\/").lower()
    targets = {norm(item) for item in (bin_dir, *remove) if item}
    parts = [part for part in raw.split(";") if part.strip() and norm(part) not in targets]
    if bin_dir:
        parts.append(bin_dir)
    return ";".join(parts)


def broadcast_environment_change():
    try:
        import ctypes
        result = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))
    except Exception:
        pass


def set_windows_environment(kit, remove_only=False):
    import winreg
    bin_dir = str(kit / "bin")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            raw, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            raw, kind = "", winreg.REG_EXPAND_SZ
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            kind = winreg.REG_EXPAND_SZ
        remove = []
        # LOCAL_RAG_HOME is this library's; RAG_HOME belonged to the older github-copilot-local-rag kit, which this
        # install takes over (its bin folder leaves Path and the variable is deleted).
        ours = {}
        for name in ("LOCAL_RAG_HOME", "RAG_HOME"):
            try:
                old_home = winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                old_home = ""
            # RAG_HOME may belong to another tool: only touch it when it points to the older local-rag kit.
            ours[name] = bool(old_home) and (name == "LOCAL_RAG_HOME" or is_kit_folder(Path(old_home)))
            if ours[name]:
                remove.append(old_home.rstrip("\\") + "\\bin")
        value = windows_path_value(raw, "" if remove_only else bin_dir, remove + ([bin_dir] if remove_only else []),
                                   os.path.expandvars)
        if value != raw:
            winreg.SetValueEx(key, "Path", 0, kind, value)
        for name in ("RAG_HOME", "LOCAL_RAG_HOME") if remove_only else ("RAG_HOME",):
            if not ours.get(name):
                continue
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        if not remove_only:
            winreg.SetValueEx(key, "LOCAL_RAG_HOME", 0, winreg.REG_SZ, str(kit))
    broadcast_environment_change()


def path_configured(kit=None):
    kit = KIT if kit is None else kit
    if IS_WINDOWS:
        raw = windows_registry_value("Path") or ""
        bin_dir = str(kit / "bin").rstrip("\\").lower()
        return any(os.path.expandvars(part.strip().strip('"')).rstrip("\\").lower() == bin_dir for part in raw.split(";"))
    rc = shell_rc_file()
    try:
        return shell_block(kit) in rc.read_text(encoding="utf-8")
    except OSError:
        return False


def configure_path(kit=None, remove_only=False):
    kit = KIT if kit is None else kit
    if IS_WINDOWS:
        set_windows_environment(kit, remove_only)
        return tr("user environment variables Path, LOCAL_RAG_HOME")
    rc = shell_rc_file()
    text = rc.read_text(encoding="utf-8") if rc.exists() else ""
    new_text = text_with_block(text, "" if remove_only else shell_block(kit))
    if new_text != text:
        if rc.exists():
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rc, BACKUP_DIR / f"{rc.name.lstrip('.')}-{timestamp()}")
        rc.write_text(new_text, encoding="utf-8")
    bin_file = kit / "bin" / COMMAND
    if bin_file.exists():
        bin_file.chmod(bin_file.stat().st_mode | 0o111)
    return str(rc)


# ---------------------------------------------------------------------------
# Skills (the same content goes into the personal skill folders that several AI tools read)
# ---------------------------------------------------------------------------

# ~/.agents/skills: shared folder read by VS Code Copilot, Copilot CLI, Codex, Gemini CLI, etc.
# ~/.claude/skills: Claude Code
# ~/.copilot/skills: GitHub Copilot (VS Code, Copilot CLI)
# The label of the shared folder is translated when shown (see skill_homes).
SKILL_HOMES = ((".agents", "shared"), (".claude", "Claude Code"), (".copilot", "GitHub Copilot"))
# --agents names for each skill folder
AGENT_FOLDERS = {"agents": ".agents", "claude": ".claude", "copilot": ".copilot"}
# Fixed text: it is written into the installed SKILL.md, which the skill and tests refer to.
MACHINE_HEADING = "## local-rag on this PC"


def chosen_agents():
    """Skill folders chosen at install (config.json "agents"); all of them when not chosen."""
    value = (load_json(CONFIG_FILE) or {}).get("agents")
    return [name for name in AGENT_FOLDERS if not value or name in value]


def skill_homes():
    """SKILL_HOMES (only the chosen ones) with labels in the current language."""
    folders = {AGENT_FOLDERS[name] for name in chosen_agents()}
    return [(folder, tr("shared (Codex, GitHub Copilot, Gemini CLI, etc.)") if folder == ".agents" else label)
            for folder, label in SKILL_HOMES if folder in folders]


def skill_targets(every=False):
    folders = [folder for folder, _ in SKILL_HOMES] if every else [folder for folder, _ in skill_homes()]
    return [home() / folder / "skills" / "local-rag" for folder in folders]


def skill_target():
    return skill_targets()[0]


def skill_files():
    return sorted(path for path in SKILL_SOURCE.rglob("*") if path.is_file() and not is_junk(path.name))


def launcher(kit=None):
    kit = KIT if kit is None else kit
    return kit / "bin" / ("local-rag.cmd" if IS_WINDOWS else "local-rag")


def git_bash_path(path):
    text = str(path).replace("\\", "/")
    return "/" + text[0].lower() + text[2:] if len(text) > 1 and text[1] == ":" else text


def machine_section(kit=None):
    """A section for this PC appended to the installed SKILL.md, with the full path to use when local-rag is not on PATH.

    Not translated on purpose: it is the same in every language so the installed skill stays up to date when the
    language changes, its install folder line is read back by installed_kit_paths, and the skill and tests refer to it.
    """
    kit = KIT if kit is None else kit
    if IS_WINDOWS:
        ways = [f'- PowerShell: `& "{launcher(kit)}" list`',
                f'- Command Prompt (cmd): `"{launcher(kit)}" list`',
                f'- Git Bash: `"{git_bash_path(kit / "bin" / COMMAND)}" list`']
    else:
        ways = [f'- `"{launcher(kit)}" list`']
    return (f"\n{MACHINE_HEADING}\n\n"
            "Added by the installer for this PC.\n"
            "If `local-rag` is not found (`command not found`, `is not recognized`, or the same error in another "
            "language), run the same command with the full path below before asking the user to restart anything. "
            "Put what you wanted to run in place of `list`.\n\n"
            + "\n".join(ways) + "\n\n"
            f"Install folder: `{kit}`\n")


def skill_content(source, kit=None):
    kit = KIT if kit is None else kit
    data = source.read_bytes()
    if source.relative_to(SKILL_SOURCE).as_posix() == "SKILL.md":
        text = data.decode("utf-8").rstrip("\n") + "\n" + machine_section(kit)
        data = text.encode("utf-8")
    return data


def is_junction(path):
    """A Windows directory junction. Before Python 3.12 there is no Path.is_junction, so check the attributes."""
    if not IS_WINDOWS:
        return False
    if hasattr(path, "is_junction"):
        return path.is_junction()
    try:
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & 0x400) and not path.is_symlink()
    except OSError:
        return False


def is_link(path):
    return path.is_symlink() or is_junction(path)


def remove_link(path):
    if path.is_symlink():
        path.unlink()
    else:
        os.rmdir(path)  # Windows directory junction: the content of the folder it points to is not deleted.


def same_skill_folder(target):
    """Whether target's parent is the same real folder as the original (~/.agents/skills),
    for example when ~/.claude/skills is a link to ~/.agents/skills."""
    canonical = skill_targets()[0]
    if target == canonical:
        return False
    try:
        return os.path.samefile(target.parent, canonical.parent)
    except OSError:
        return False


def links_skills():
    """On macOS and Linux the skill in ~/.agents is the original and the others are links to that folder
    (the same way as the skills CLI). Windows copies, because links may need extra rights."""
    return not IS_WINDOWS


def state_text(state):
    """How an internal state word (current, missing, outdated, link, present, ...) is shown to people."""
    labels = {"current": tr("up to date"), "missing": tr("missing"), "outdated": tr("outdated"), "link": tr("link"),
              "present": tr("present"), "no-vscode": tr("VS Code not found"),
              "no-claude": tr("Claude Code not found"), "unreadable": tr("unreadable")}
    return labels.get(state, state)


def target_state(target, kit=None):
    """'current', 'missing', 'outdated' or 'link'."""
    kit = KIT if kit is None else kit
    canonical = skill_targets()[0]
    if same_skill_folder(target):
        return target_state(canonical, kit)
    if is_link(target):
        if links_skills() and target != canonical and target.resolve() == canonical.resolve():
            return target_state(canonical, kit)
        return "link"
    if not (target / "SKILL.md").is_file():
        return "missing"
    for source in skill_files():
        installed = target / source.relative_to(SKILL_SOURCE)
        if not installed.is_file() or installed.read_bytes() != skill_content(source, kit):
            return "outdated"
    return "current"


def skill_installed_state():
    states = {target_state(target) for target in skill_targets()}
    if states == {"current"}:
        return "current"
    return "missing" if states == {"missing"} else "outdated"


def installed_kit_paths():
    """Install folders written in the installed skills (to find out whether it was installed from another folder before)."""
    found = []
    for target in skill_targets(every=True):
        try:
            text = (target / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            continue
        # "키트 폴더" is how the older github-copilot-local-rag kit wrote it.
        match = re.search(r"^(?:Install folder|키트 폴더): `(.+)`$", text, re.M)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


def install_skill():
    lines = []
    canonical = skill_targets()[0]
    for (folder, label), target in zip(skill_homes(), skill_targets()):
        if same_skill_folder(target):
            lines.append(tr("{target} ({label}, same folder as {folder})", target=target, label=label,
                            folder=canonical.parent))
            continue
        state = target_state(target)
        want_link = links_skills() and target != canonical
        if state == "current" and (not want_link or target.is_symlink()):
            lines.append(tr("{target} ({label}, unchanged)", target=target, label=label))
            continue
        if is_link(target):
            remove_link(target)  # Only the link is removed. The folder it pointed to stays as it is.
        elif target.exists():
            backup = BACKUP_DIR / f"skill-{folder.lstrip('.')}-{timestamp()}"
            shutil.copytree(target, backup)
            shutil.rmtree(target)
        if want_link:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.symlink_to(os.path.relpath(canonical, target.parent), target_is_directory=True)
                lines.append(tr("{target} ({label}, link to {folder})", target=target, label=label, folder=canonical))
                continue
            except OSError:
                pass
        for source in skill_files():
            destination = target / source.relative_to(SKILL_SOURCE)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(skill_content(source))
        lines.append(f"{target} ({label})")
    return lines


def is_our_skill(target):
    """The local-rag skill, or a link to it (not some other skill that happens to use the name)."""
    if is_link(target):
        return True
    try:
        head = (target / "SKILL.md").read_text(encoding="utf-8")[:400]
    except OSError:
        return False
    return "name: local-rag" in head


def remove_deselected_skills(chosen):
    """Remove the skill from folders the user no longer chose, so they do not keep an old copy."""
    folders = {AGENT_FOLDERS[name] for name in chosen}
    lines = []
    for folder, _ in SKILL_HOMES:
        target = home() / folder / "skills" / "local-rag"
        if folder in folders or not (target.exists() or target.is_symlink()) or not is_our_skill(target):
            continue
        if is_link(target):
            remove_link(target)
        else:
            backup = BACKUP_DIR / f"skill-{folder.lstrip('.')}-{timestamp()}"
            shutil.copytree(target, backup)
            shutil.rmtree(target)
        lines.append(tr("Removed the local-rag skill: {path} (backup: {backup})", path=target, backup=BACKUP_DIR))
    return lines


def remove_skills():
    removed = []
    for (folder, _), target in zip(SKILL_HOMES, skill_targets(every=True)):
        if same_skill_folder(target):
            continue
        if is_link(target):
            remove_link(target)
            removed.append(str(target))
        elif (target / "SKILL.md").is_file():
            backup = BACKUP_DIR / f"skill-{folder.lstrip('.')}-{timestamp()}"
            shutil.copytree(target, backup)
            shutil.rmtree(target)
            removed.append(str(target))
    return removed


# ---------------------------------------------------------------------------
# Ready-to-use launcher (a small file so VS Code and AI tools that were not restarted can still find local-rag)
# ---------------------------------------------------------------------------

SHIM_MARK = "local-rag shim"
COMMAND = "local-rag"
OLD_COMMAND = "rag"


def path_entries(value=None):
    value = os.environ.get("PATH", "") if value is None else value
    return [Path(os.path.expandvars(part.strip().strip('"'))) for part in value.split(os.pathsep) if part.strip()]


def same_folder(a, b):
    def norm(path):
        text = os.path.normpath(str(path)).rstrip("\\/")
        return text.lower() if IS_WINDOWS else text
    return norm(a) == norm(b)


def shim_dir():
    """A user folder that is already on the PATH of running programs. None when there is none."""
    if IS_WINDOWS:
        candidates = [Path(os.environ.get("LOCALAPPDATA", str(home() / "AppData" / "Local"))) / "Microsoft" / "WindowsApps"]
    else:
        candidates = [home() / ".local" / "bin", home() / "bin"]
    entries = path_entries()
    for candidate in candidates:
        if any(same_folder(candidate, entry) for entry in entries) and candidate.is_dir() and os.access(candidate, os.W_OK):
            return candidate
    return None


def shim_file(folder=None, name=None):
    name = name or COMMAND
    folder = folder or shim_dir()
    return None if folder is None else folder / (f"{name}.cmd" if IS_WINDOWS else name)


ALIAS_NAME = "local-rag-kit"


def kit_alias():
    """An English-named directory junction used when the install folder path has non-ASCII characters
    (%LOCALAPPDATA%\\local-rag-kit)."""
    return Path(os.environ.get("LOCALAPPDATA", str(home() / "AppData" / "Local"))) / ALIAS_NAME


def needs_alias(kit=None):
    """Batch files are read in the console code page, so when an AI tool switches the console to UTF-8 (65001),
    a Korean path written in CP949 is not found. So when the install folder path has non-ASCII characters,
    the launcher only names the English-named junction."""
    kit = KIT if kit is None else kit
    return IS_WINDOWS and not str(kit).isascii()


def alias_ok(kit=None):
    kit = KIT if kit is None else kit
    alias = kit_alias()
    try:
        return is_link(alias) and os.path.samefile(alias, kit)
    except OSError:
        return False


def make_alias(kit=None):
    kit = KIT if kit is None else kit
    alias = kit_alias()
    if alias_ok(kit):
        return True
    if is_link(alias):
        remove_link(alias)
    elif alias.exists():
        return False
    result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(alias), str(kit)], capture_output=True)
    return result.returncode == 0 and alias_ok(kit)


def shim_text(kit=None):
    kit = KIT if kit is None else kit
    if IS_WINDOWS:
        target = f"%LOCALAPPDATA%\\{ALIAS_NAME}\\bin\\{COMMAND}.cmd" if needs_alias(kit) else str(launcher(kit))
        return (f"@echo off\r\nrem {SHIM_MARK}: runs bin\\{COMMAND}.cmd of the local-rag install folder.\r\n"
                f"\"{target}\" %*\r\n")
    return f"#!/bin/sh\n# {SHIM_MARK}: runs bin/{COMMAND} of the local-rag install folder.\nexec {shell_quote(str(launcher(kit)))} \"$@\"\n"


def shim_bytes(kit=None):
    """Batch files are read in the console code page, so write in that encoding. None when a character cannot be written."""
    kit = KIT if kit is None else kit
    text = shim_text(kit)
    if not IS_WINDOWS:
        return text.encode("utf-8")
    if "%" in str(kit):
        return None
    try:
        import ctypes
        code_page = ctypes.windll.kernel32.GetOEMCP()
        return text.encode(f"cp{code_page}")
    except (UnicodeEncodeError, LookupError, OSError, AttributeError):
        return None


def bash_shim_bytes(kit=None):
    """Git Bash on Windows (the shell Claude Code and others use) cannot run local-rag.cmd by name alone,
    so a launcher without an extension is added too."""
    kit = KIT if kit is None else kit
    return (f"#!/bin/sh\n# {SHIM_MARK}: runs bin/{COMMAND} of the local-rag install folder (Git Bash).\n"
            f"exec {shell_quote(git_bash_path(kit / 'bin' / COMMAND))} \"$@\"\n").encode("utf-8")


def bash_shim_ok(folder, kit=None):
    kit = KIT if kit is None else kit
    path = folder / COMMAND
    return not IS_WINDOWS or (path.exists() and (not is_our_shim(path) or path.read_bytes() == bash_shim_bytes(kit)))


def is_our_shim(path):
    try:
        return path.is_file() and SHIM_MARK.encode() in path.read_bytes()[:400]
    except OSError:
        return False


def shim_state(kit=None):
    kit = KIT if kit is None else kit
    path = shim_file()
    if path is None:
        return "no-folder", None
    if not path.exists():
        return "missing", path
    if not is_our_shim(path):
        return "other-file", path
    current = path.read_bytes() == shim_bytes(kit) and bash_shim_ok(path.parent, kit) and (not needs_alias(kit) or alias_ok(kit))
    return ("current" if current else "outdated"), path


def install_shim(kit=None):
    kit = KIT if kit is None else kit
    state, path = shim_state(kit)
    if state in ("no-folder", "other-file"):
        return None
    if needs_alias(kit) and not make_alias(kit):
        return None  # Without the junction, no launcher is added; the full path written in the skill is used instead.
    if IS_WINDOWS and not needs_alias(kit) and is_link(kit_alias()):
        remove_link(kit_alias())  # The junction used for an older install folder with a Korean path is no longer needed.
    data = shim_bytes(kit)
    if data is None:
        return None
    if state != "current":
        path.write_bytes(data)
        if not IS_WINDOWS:
            path.chmod(0o755)
        companion = path.parent / COMMAND
        if IS_WINDOWS and (not companion.exists() or is_our_shim(companion)):
            companion.write_bytes(bash_shim_bytes(kit))
    return path


def remove_shim():
    removed = []
    folders = [shim_dir()] if shim_dir() else []
    if IS_WINDOWS:
        folders.append(Path(os.environ.get("LOCALAPPDATA", str(home() / "AppData" / "Local"))) / "Microsoft" / "WindowsApps")
    else:
        folders += [home() / ".local" / "bin", home() / "bin"]
    for folder in folders:
        names = (COMMAND, OLD_COMMAND)  # OLD_COMMAND: the shim of the older github-copilot-local-rag kit
        for path in [shim_file(folder, name) for name in names] + ([folder / name for name in names] if IS_WINDOWS else []):
            if path and is_our_shim(path) and str(path) not in removed:
                path.unlink()
                removed.append(str(path))
    if IS_WINDOWS and is_link(kit_alias()):
        remove_link(kit_alias())  # Only the junction is removed; the install folder content stays.
        removed.append(str(kit_alias()))
    return removed


# ---------------------------------------------------------------------------
# VS Code auto-approve rules (settings.json may have comments, so it is edited as text)
# ---------------------------------------------------------------------------

def vscode_settings_files():
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA", str(home() / "AppData" / "Roaming")))
    elif IS_MAC:
        base = home() / "Library" / "Application Support"
    else:
        base = home() / ".config"
    return [base / name / "User" / "settings.json" for name in ("Code", "Code - Insiders")
            if (base / name / "User").is_dir()]


def skip_space(text, index):
    """The position after spaces and comments."""
    length = len(text)
    while index < length:
        if text[index] in " \t\r\n":
            index += 1
        elif text.startswith("//", index):
            end = text.find("\n", index)
            index = length if end < 0 else end
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = length if end < 0 else end + 2
        else:
            break
    return index


def string_end(text, index):
    """The position after the string that starts with the quote at text[index]."""
    index += 1
    while index < len(text):
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == '"':
            return index + 1
        index += 1
    raise ValueError(tr("A string is not closed."))


def value_end(text, index):
    """The position after the JSON value that starts at index (comments allowed)."""
    if text[index] == '"':
        return string_end(text, index)
    if text[index] in "{[":
        depth = 0
        while index < len(text):
            index = skip_space(text, index)
            if index >= len(text):
                break
            char = text[index]
            if char == '"':
                index = string_end(text, index)
                continue
            if char in "{[":
                depth += 1
            elif char in "}]":
                depth -= 1
                if depth == 0:
                    return index + 1
            index += 1
        raise ValueError(tr("A bracket is not closed."))
    match = re.compile(r"[^,\s\]}/]+").match(text, index)
    if not match:
        raise ValueError(tr("A value cannot be read."))
    return match.end()


def jsonc_loads(text):
    """Read JSON that may have comments and trailing commas."""
    output, index = [], 0
    while index < len(text):
        next_index = skip_space(text, index)
        if next_index != index:
            output.append(" ")
            index = next_index
            continue
        char = text[index]
        if char == '"':
            end = string_end(text, index)
            output.append(text[index:end])
            index = end
            continue
        if char == ",":
            after = skip_space(text, index + 1)
            if after < len(text) and text[after] in "}]":
                index += 1
                continue
        output.append(char)
        index += 1
    joined = "".join(output).strip()
    return json.loads(joined) if joined else {}


def object_members(text, start):
    """(key, key start, value start, value end) of each member of the object whose '{' is at text[start]."""
    members, index = [], skip_space(text, start + 1)
    while index < len(text) and text[index] != "}":
        key_end = string_end(text, index)
        key = json.loads(text[index:key_end])
        colon = skip_space(text, key_end)
        value_start = skip_space(text, colon + 1)
        end = value_end(text, value_start)
        members.append((key, index, value_start, end))
        index = skip_space(text, end)
        if index < len(text) and text[index] == ",":
            index = skip_space(text, index + 1)
    return members


def insert_members(text, brace, lines, indent):
    """Insert member lines right after '{'. No trailing comma when the object is empty."""
    empty = text[skip_space(text, brace + 1)] == "}"
    closing_indent = indent[:-4] if len(indent) >= 4 else ""
    if empty:
        body = ",\n".join(indent + line for line in lines)
        end = skip_space(text, brace + 1)
        return text[:brace + 1] + "\n" + body + "\n" + closing_indent + text[end:]
    body = "".join(f"\n{indent}{line}," for line in lines)
    return text[:brace + 1] + body + text[brace + 1:]


def settings_with_rules(text, rules=APPROVE_RULES):
    """The text with the auto-approve rules added. Rules that already exist keep the user's values."""
    if not text.strip():
        text = "{}"
    root = skip_space(text, 0)
    if text[root] != "{":
        raise ValueError(tr("The top level of settings.json is not an object."))
    members = {key: (key_start, value_start, end) for key, key_start, value_start, end in object_members(text, root)}
    if APPROVE_KEY in members:
        _, value_start, _ = members[APPROVE_KEY]
        if text[value_start] != "{":
            raise ValueError(tr("The value of {key} is not an object.", key=APPROVE_KEY))
        existing = {key for key, *_ in object_members(text, value_start)}
        lines = [f"{json.dumps(rule)}: {json.dumps(value)}" for rule, value in rules if rule not in existing]
        if not lines:
            return text
        new_text = insert_members(text, value_start, lines, "        ")
    else:
        inner = ",\n".join(f"        {json.dumps(rule)}: {json.dumps(value)}" for rule, value in rules)
        new_text = insert_members(text, root, [f"{json.dumps(APPROVE_KEY)}: {{\n{inner}\n    }}"], "    ")
    parsed = jsonc_loads(new_text)
    if not all(rule in parsed.get(APPROVE_KEY, {}) for rule, _ in rules):
        raise ValueError(tr("Could not verify the result after adding the rules."))
    return new_text


def vscode_rules_state():
    files = vscode_settings_files()
    if not files:
        return "no-vscode", []
    missing = []
    for path in files:
        try:
            data = jsonc_loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            rules = data.get(APPROVE_KEY, {}) if isinstance(data, dict) else {}
            if not all(rule in rules for rule, _ in APPROVE_RULES):
                missing.append(path)
        except (OSError, ValueError):
            missing.append(path)
    return ("present" if not missing else "missing"), missing


def install_vscode_rules():
    done, manual = [], []
    for path in vscode_settings_files():
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            new_text = settings_with_rules(text)
        except (ValueError, json.JSONDecodeError) as error:
            manual.append(f"{path}: {error}")
            continue
        if new_text != text:
            if path.exists():
                BACKUP_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, BACKUP_DIR / f"vscode-settings-{path.parent.parent.name.replace(' ', '-')}-{timestamp()}.json")
            path.write_text(new_text, encoding="utf-8")
        done.append(str(path))
    return done, manual


# ---------------------------------------------------------------------------
# Downloads (preparing an offline bundle)
# ---------------------------------------------------------------------------

def download(url, target, label=None):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    label = label or str(target.relative_to(KIT) if KIT in target.parents else target)
    note(tr("Downloading: {name}", name=label))
    try:
        with urllib.request.urlopen(url, timeout=60) as response, open(partial, "wb") as file:
            total = int(response.headers.get("Content-Length") or 0)
            done, shown = 0, -1
            for block in iter(lambda: response.read(1024 * 1024), b""):
                file.write(block)
                done += len(block)
                if total and PROGRESS:
                    PROGRESS.update(done, total, f"{label} {done / 1024 ** 2:,.0f}MB / {total / 1024 ** 2:,.0f}MB")
                elif total:
                    percent = done * 100 // total // 10 * 10
                    if percent != shown:
                        say(f"    {percent}% ({done / 1024 ** 2:,.0f}MB / {total / 1024 ** 2:,.0f}MB)")
                        shown = percent
        if total and partial.stat().st_size != total:
            raise KitError(tr("The download stopped partway: {url}. Asking again downloads it from the start.", url=url))
    except urllib.error.URLError as error:
        partial.unlink(missing_ok=True)
        raise KitError(explain_network_error(error, url)) from error
    os.replace(partial, target)
    return target


def version_in(text):
    """The TOOL_VERSION written in the text of local_rag/cli.py, or None."""
    match = re.search(r'^TOOL_VERSION = "([^"]+)"', text or "", re.M)
    return match.group(1) if match else None


def program_version(folder):
    """The version of the local-rag copy in a folder, or None."""
    try:
        return version_in((Path(folder) / "local_rag" / "cli.py").read_text(encoding="utf-8"))
    except OSError:
        return None


def version_key(version):
    """(3, 10, 0) for "3.10.0", so versions compare as numbers; None when it is not X.Y.Z."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(int(part) for part in match.groups()) if match else None


def is_newer(latest, current):
    """True when latest is a higher version than current, False when not, None when either is unknown."""
    latest_key, current_key = version_key(latest), version_key(current)
    if latest_key is None or current_key is None:
        return None
    return latest_key > current_key


def latest_version(repo, branch):
    """The version on GitHub (local_rag/cli.py of the branch), or None when it cannot be read (offline, proxy)."""
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/local_rag/cli.py"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            return version_in(response.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def remote_size(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as response:
            return int(response.headers.get("Content-Length") or 0)
    except Exception:
        return 0


def ensure_wheels(targets):
    folder = OFFLINE / "wheels"
    have = [path.name for path in folder.glob("*.whl") if not is_junk(path.name)] if folder.is_dir() else []
    wanted = {"windows": [("windows", "amd64")], "mac": [("mac", "arm64"), ("mac", "x86_64")],
              "linux": [("linux", "x86_64"), ("linux", "aarch64")]}
    missing = [(os_name, machine) for target in targets for os_name, machine in wanted[target]
               if not any(wheel_tag_matches(name, os_name, machine) for name in have)]
    if not any(name.startswith(f"pypdf-{PYPDF_VERSION}-") for name in have):
        with urllib.request.urlopen(f"https://pypi.org/pypi/pypdf/{PYPDF_VERSION}/json", timeout=30) as response:
            for item in json.loads(response.read().decode("utf-8"))["urls"]:
                if item["filename"].endswith(".whl"):
                    path = download(item["url"], folder / item["filename"])
                    if file_sha256(path) != item["digests"]["sha256"]:
                        path.unlink()
                        raise KitError(tr("The downloaded file has a different hash: {file}", file=item["filename"]))
        have = [path.name for path in folder.glob("*.whl") if not is_junk(path.name)]
    if not missing:
        return have
    with urllib.request.urlopen(f"https://pypi.org/pypi/sqlite-vec/{SQLITE_VEC_VERSION}/json", timeout=30) as response:
        files = json.loads(response.read().decode("utf-8"))["urls"]
    for os_name, machine in missing:
        for item in files:
            if wheel_tag_matches(item["filename"], os_name, machine):
                path = download(item["url"], folder / item["filename"])
                if file_sha256(path) != item["digests"]["sha256"]:
                    path.unlink()
                    raise KitError(tr("The downloaded file has a different hash: {file}", file=item["filename"]))
    return [path.name for path in folder.glob("*.whl") if not is_junk(path.name)]


def prepare_targets(text):
    targets = [item.strip() for item in text.split(",") if item.strip()]
    for target in targets:
        if target not in DOWNLOADS:
            raise KitError(tr("--os accepts only windows, mac and linux: {value}", value=target))
    return targets


def prepare_models(text):
    models = [normalize_model(item) for item in (text or "").split(",") if item.strip()] or [default_model()]
    for model in models:
        if not catalog_entry(model):
            say(tr("Note: {model} is not in the models.json list. It is used without question and document formats.",
                   model=model))
    return models


def gather_offline(targets, models):
    """Gather the offline bundle files into the offline folder. Installs nothing on this PC."""
    start(0)
    ensure_wheels(targets)
    finish(tr("sqlite-vec installer"))
    start(1)
    for target in targets:
        for relative, url in DOWNLOADS[target]:
            path = OFFLINE / relative
            size = remote_size(url)
            if path.is_file() and size and path.stat().st_size == size:
                note(tr("Already present: {file}", file=relative))
                continue
            if free_bytes(OFFLINE) < size + 500 * 1024 ** 2:
                raise KitError(tr("Not enough free disk space ({size}GB needed).", size=f"{size / 1024 ** 3:.1f}"))
            download(url, path)
    finish(tr("Ollama and Python installers"))
    start(2, tr("Embedding model {model}", model=", ".join(models)))
    source = ollama_models_dir()
    local = ollama_models() if ollama_running() else None
    for model in models:
        if local and model in local and model_files(source, model):
            note(tr("Copying the {model} model files from this PC's Ollama.", model=model))
            copy_model(source, OFFLINE / "models", model)
        else:
            note(tr("Downloading the {model} model straight from the model registry (not installed on this PC).",
                    model=model))
            download_model_from_registry(OFFLINE / "models", model)
    finish()
    files = []
    for path in sorted(OFFLINE.rglob("*")):
        if path.is_file() and not is_junk(path.name) and path.suffix != ".part" and path.name != "MANIFEST.json":
            files.append({"path": path.relative_to(OFFLINE).as_posix(), "size": path.stat().st_size})
    save_json(OFFLINE / "MANIFEST.json", {
        "prepared_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "targets": targets, "models": offline_models(), "default_model": models[0], "sqlite_vec": SQLITE_VEC_VERSION,
        "portable_python": f"{PORTABLE_PYTHON_VERSION}+{PORTABLE_PYTHON_TAG}", "files": files,
    })
    return sum(item["size"] for item in files)


def command_prepare(args):
    targets, models = prepare_targets(args.os), prepare_models(args.model)
    begin(tr("Download local-rag offline bundle files"),
          [tr("sqlite-vec installer"), tr("Ollama and Python installers"), tr("Embedding model")], args)
    try:
        total = gather_offline(targets, models)
    except BaseException as error:
        end(False, str(error) if isinstance(error, KitError) else tr("Stopped partway."))
        raise
    size = f"{total / 1024 ** 3:.2f}"
    end(True, tr("Gathered the offline bundle files ({size}GB).", size=size))
    say("")
    say(tr("Gathered all offline bundle files: {folder} ({size}GB in total)", folder=OFFLINE, size=size))
    say(tr("Now copy it to an external drive. Ask your AI tool something like 'copy it to drive E for an offline "
           "bundle'."))
    return 0


# ---------------------------------------------------------------------------
# Copying
# ---------------------------------------------------------------------------

def copy_tree(source, destination, with_indexes=False, targets=None):
    """Copy the install folder. With targets (a list of OSes), installers for other OSes are left out."""
    copied, total = 0, 0
    skip_os = {name for name in ("windows", "mac", "linux") if targets and name not in targets}
    for directory, dirs, files in os.walk(source):
        relative_dir = Path(directory).relative_to(source)
        dirs[:] = [name for name in dirs if not is_junk(name) and not (relative_dir == Path(".") and name in COPY_SKIP)
                   and not (relative_dir == Path(".") and name == "indexes" and not with_indexes)
                   and not (relative_dir.parts[:1] == ("offline",) and len(relative_dir.parts) == 2 and name in skip_os)
                   and name not in ("__pycache__", ".jobs")]
        for name in files:
            if is_junk(name) or name.endswith(".part") or (relative_dir == Path(".") and name in COPY_SKIP):
                continue
            if relative_dir == Path("indexes") and name.endswith(("-wal", "-shm")):
                continue
            source_file = Path(directory) / name
            target_file = Path(destination) / relative_dir / name
            target_file.parent.mkdir(parents=True, exist_ok=True)
            stat = source_file.stat()
            size = stat.st_size
            same = False
            if target_file.exists():
                target_stat = target_file.stat()
                # exFAT and FAT store modification times in 2-second steps, so up to 2 seconds counts as the same file.
                same = target_stat.st_size == size and abs(target_stat.st_mtime - stat.st_mtime) <= 2
            if not same:
                if size > 100 * 1024 ** 2:
                    say("  " + tr("Copying (large file): {file} ({size}MB)", file=relative_dir / name,
                                  size=f"{size / 1024 ** 2:,.0f}"))
                shutil.copy2(source_file, target_file)
            copied += 1
            total += size
    return copied, total


def copy_destination(text):
    destination = Path(text).expanduser()
    destination = destination.resolve() if destination.exists() else destination.absolute()
    if destination == KIT or KIT in destination.parents:
        raise KitError(tr("The destination is this folder or inside it. Give another location."))
    if destination.exists() and any(destination.iterdir()) and not is_kit_folder(destination):
        raise KitError(tr("{folder} is not empty. Give an empty folder or a new folder name.", folder=destination))
    return destination


def copy_kit(destination, with_indexes, targets=None):
    need = sum(path.stat().st_size for path in KIT.rglob("*") if path.is_file())
    if free_bytes(destination) < need:
        raise KitError(tr("Not enough free space at the destination (up to {size}GB needed).",
                          size=f"{need / 1024 ** 3:.1f}"))
    note(tr("Copying: {source} -> {destination}", source=KIT, destination=destination))
    return copy_tree(KIT, destination, with_indexes, targets)


def command_copy_to(args):
    destination = copy_destination(args.destination)
    if args.with_indexes:
        say(tr("Indexes are copied too. Indexes contain pieces of document text, so check your rules for taking data out."))
    copied, total = copy_kit(destination, args.with_indexes)
    say(tr("Copied files: {count} ({size}GB). The virtual environment (.venv) and PC settings (config.json) were not "
           "copied.", count=copied, size=f"{total / 1024 ** 3:.2f}"))
    say(tr("To install from the copied folder: {command}",
           command=command_line(sys.executable, destination / "local_rag" / "cli.py", "install")))
    return 0


def guide_file_name():
    """Name of the offline bundle guide file, in the current language."""
    return tr("README-offline.txt")


def carry_guide(destination, targets, total, with_indexes):
    manifest = load_json(OFFLINE / "MANIFEST.json") or {}
    models = manifest.get("models") or []
    if with_indexes:
        indexes = tr("included (they contain pieces of document text, so check your rules for taking data out)")
    else:
        indexes = tr("not included (made anew from internal documents on the internal PC)")
    lines = [
        tr("local-rag offline bundle guide"),
        "",
        tr("Take this whole folder ({folder}) to the internal PC. No other files are needed.", folder=destination.name),
        tr("Prepared on: {date}", date=manifest.get("prepared_at", "")),
        tr("Size: {size}GB", size=f"{total / 1024 ** 3:.2f}"),
        tr("Internal PC operating systems: {systems}", systems=", ".join(targets)),
        tr("Embedding models: {models} (default: {default})", models=", ".join(models),
           default=manifest.get("default_model", "")),
        tr("Indexes: {state}", state=indexes),
        "",
        tr("What to do on the internal PC"),
        tr("1. Open the {folder} folder on the external drive in your AI tool (Copilot in VS Code, Claude Code, etc.).",
           folder=destination.name),
        tr("2. Ask your AI tool to install local-rag, or run install.ps1 (Windows) or install.sh (macOS, Linux) in this "
           "folder. It installs into the home folder without internet."),
        tr("3. When it is done, check it in any project with '/local-rag show the list'."),
        "",
        tr("Later"),
        tr("- A new version or another model: prepare a new bundle on a PC with internet access and install from it "
           "again. Settings and collections stay."),
        tr("- Projects that have local-rag.json: run `local-rag sync` in them (the models in the file must be in this "
           "bundle)."),
        "",
        tr("What is inside"),
        tr("- local_rag, skill, bin: the local-rag tool and installer"),
        tr("- offline/wheels: sqlite-vec and pypdf packages"),
        tr("- offline/ollama: Ollama installer"),
        tr("- offline/python: portable Python (used only when the internal PC has no suitable Python)"),
        tr("- offline/models: embedding model files"),
        "",
        tr("Even on the internal network, the AI tool must be able to reach its service (GitHub Copilot, etc.). "
           "Indexing and embedding run only inside the PC."),
    ]
    path = destination / guide_file_name()
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8-sig")
    return path


def command_pack(args):
    """Prepare an offline bundle in one go: download files, copy to an external drive, verify, write the guide file."""
    targets, models = prepare_targets(args.os), prepare_models(args.model)
    destination = copy_destination(args.destination)
    begin(tr("Prepare a local-rag offline bundle"),
          [tr("sqlite-vec installer"), tr("Ollama and Python installers"), tr("Embedding model"),
           tr("Copy to the external drive"), tr("Verify the copied files")], args)
    try:
        return pack_steps(args, targets, models, destination)
    except BaseException as error:
        end(False, str(error) if isinstance(error, KitError) else tr("Stopped partway."))
        raise


def pack_steps(args, targets, models, destination):
    gather_offline(targets, models)
    start(3)
    copied, total = copy_kit(destination, args.with_indexes, targets)
    size = f"{total / 1024 ** 3:.2f}"
    finish(tr("files: {count}, {size}GB", count=copied, size=size))
    start(4)
    problems = []
    skip_os = {name for name in ("windows", "mac", "linux") if name not in targets}
    for path in sorted(OFFLINE.rglob("*")):
        relative = path.relative_to(OFFLINE)
        if len(relative.parts) > 2 and relative.parts[1] in skip_os and relative.parts[0] in ("ollama", "python"):
            continue
        if path.is_file() and not is_junk(path.name) and path.suffix != ".part":
            target = destination / "offline" / relative
            if not target.is_file() or target.stat().st_size != path.stat().st_size:
                problems.append(str(path.relative_to(OFFLINE)))
    for model in models:
        if not model_files(destination / "offline" / "models", model):
            problems.append(tr("model {model}", model=model))
    if problems:
        end(False, tr("Some copied files differ."))
        raise KitError(tr("Some copied files differ from the originals: {files}. Ask again.",
                          files=", ".join(problems[:5])))
    guide = carry_guide(destination, targets, total, args.with_indexes)
    finish(tr("Checked sizes and model files"))
    end(True, tr("The offline bundle is ready in {folder} ({size}GB).", folder=destination, size=size))
    say("")
    say(tr("The offline bundle is ready: {folder} (files: {count}, {size}GB)", folder=destination, count=copied,
           size=size))
    say("- " + tr("Take only this folder. Guide file: {file}", file=guide))
    say("- " + tr("On the internal PC, open this folder in your AI tool and ask it to install local-rag."))
    return 0


# ---------------------------------------------------------------------------
# Check
# ---------------------------------------------------------------------------

def collection_sources():
    rows = []
    if not INDEX_DIR.is_dir():
        return rows
    for path in sorted(INDEX_DIR.glob("*.db")):
        if path.name.startswith("."):
            continue
        try:
            connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
            try:
                metadata = dict(connection.execute("SELECT key, value FROM metadata").fetchall())
            finally:
                connection.close()
            rows.append((path.stem, metadata.get("source", ""), Path(metadata.get("source", "")).is_dir()))
        except sqlite3.Error:
            rows.append((path.stem, tr("(unreadable)"), False))
    return rows


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------

def begin(title, steps, args):
    global PROGRESS
    from progress import Progress
    PROGRESS = Progress(title, steps, PROGRESS_PAGE, open_browser=not getattr(args, "no_browser", False))
    say(tr("Progress page: {page}", page=PROGRESS_PAGE))


def start(index, label=None):
    if PROGRESS:
        PROGRESS.start(index, label)


def finish(text=""):
    if PROGRESS:
        PROGRESS.finish_step(text)


def end(ok, message=""):
    if PROGRESS:
        PROGRESS.close(ok, message)


# ---------------------------------------------------------------------------
# Claude Code auto-approve rules (~/.claude/settings.json, JSON without comments)
# ---------------------------------------------------------------------------

def claude_settings_file():
    return home() / ".claude" / "settings.json"


def claude_installed():
    """Whether this PC uses Claude Code. The installer may create ~/.claude when adding skills, so that folder alone
    does not count."""
    return ((home() / ".claude.json").exists() or claude_settings_file().exists()
            or bool(shutil.which("claude")) or (home() / ".claude" / "projects").is_dir())


def claude_rules_state():
    path = claude_settings_file()
    if not claude_installed():
        return "no-claude"
    data = load_json(path, {}) if path.exists() else {}
    if not isinstance(data, dict):
        return "unreadable"
    allowed = (data.get("permissions") or {}).get("allow") or []
    return "present" if all(rule in allowed for rule in CLAUDE_RULES) else "missing"


def install_claude_rules(installed=None):
    path = claude_settings_file()
    if not (claude_installed() if installed is None else installed):
        return None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except (OSError, json.JSONDecodeError) as error:
            raise KitError(tr("Could not read {path}, so the Claude Code rules were not added ({error}).",
                              path=path, error=error)) from error
    else:
        data = {}
    if not isinstance(data, dict) or not isinstance(data.get("permissions", {}), dict):
        raise KitError(tr("{path} does not have the expected shape, so the Claude Code rules were not added.", path=path))
    permissions = data.get("permissions")
    if permissions is None:
        permissions = data["permissions"] = {}
    allowed = permissions.get("allow")
    if allowed is None:
        allowed = permissions["allow"] = []
    if not isinstance(allowed, list):
        raise KitError(tr("permissions.allow in {path} is not a list, so the Claude Code rules were not added.", path=path))
    missing = [rule for rule in CLAUDE_RULES if rule not in allowed]
    if missing:
        if path.exists():
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, BACKUP_DIR / f"claude-settings-{timestamp()}.json")
        allowed.extend(missing)
        save_json(path.resolve(), data)  # If the settings file is a link (dotfiles, etc.), keep the link and edit the real file.
    return path


# ---------------------------------------------------------------------------
# Previous install folder (bring its indexes when a new version is downloaded to another folder and installed again)
# ---------------------------------------------------------------------------

def is_kit_folder(path):
    """A local-rag install folder: this library, or the older github-copilot-local-rag kit (rag.py at the top)."""
    return (Path(path) / "local_rag" / "cli.py").is_file() or (Path(path) / "rag.py").is_file()


def previous_kits():
    found = []
    if IS_WINDOWS:
        value = windows_registry_value("RAG_HOME")
        if value:
            found.append(value)
    else:
        try:
            text = shell_rc_file().read_text(encoding="utf-8")
            match = re.search(r"^export RAG_HOME='((?:[^']|'\"'\"')*)'$", text, re.M)
            if match:
                found.append(match.group(1).replace("'\"'\"'", "'"))
        except OSError:
            pass
    found += installed_kit_paths()
    # Remembered at the start of an install, so a run that stops halfway still finds the older kit when run again.
    found += list((load_json(CONFIG_FILE) or {}).get("previous_kits") or [])
    kits = []
    for value in found:
        path = Path(value)
        if not same_folder(path, KIT) and is_kit_folder(path) and not any(same_folder(path, item) for item in kits):
            kits.append(path)
    return kits


def importable_indexes(kits=None):
    """Index files that exist only in a previous install folder."""
    have = {path.name for path in INDEX_DIR.glob("*.db")} if INDEX_DIR.is_dir() else set()
    found = []
    for kit in previous_kits() if kits is None else kits:
        for path in sorted((kit / "indexes").glob("*.db")) if (kit / "indexes").is_dir() else []:
            if not path.name.startswith(".") and path.name not in have:
                found.append(path)
                have.add(path.name)
    return found


def import_indexes(kits=None):
    copied = []
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    for path in importable_indexes(kits):
        target = INDEX_DIR / path.name
        source = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            destination = sqlite3.connect(str(target))
            try:
                source.backup(destination)  # copies safely, including WAL content still being written
            finally:
                destination.close()
        finally:
            source.close()
        copied.append(tr("{name} (from {folder})", name=path.stem, folder=path.parent.parent))
    return copied


# ---------------------------------------------------------------------------
# Check
# ---------------------------------------------------------------------------

def check_items():
    items = []

    def add(name, ok, detail, fix=""):
        items.append((name, ok, detail, fix))

    problems = location_problems()
    add(tr("Install folder location"), None if problems else True,
        f"{KIT}" + (f" ({' '.join(problems)})" if problems else ""),
        tr("Install again without --here so local-rag goes to its install folder ({folder}).", folder=default_home())
        if problems else "")
    version = venv_state()
    problem = None if version else python_problem()
    add("Python", problem is None, f"{sys.version.split()[0]} ({sys.executable})" + (f": {problem}" if problem else ""),
        tr("Run install.sh (macOS, Linux) or install.ps1 (Windows) again: it finds a suitable Python or downloads a "
           "portable one.") if problem else "")
    add("sqlite-vec(.venv)", bool(version),
        f"sqlite-vec {version}" if version else tr("No virtual environment, or it does not work on this PC"),
        tr("With the install folder open, ask your AI tool to install local-rag.") if not version else "")
    config = load_json(CONFIG_FILE)
    add("config.json", bool(config),
        tr("present, default model {model}", model=config.get("embed_model")) if config else tr("missing"),
        "" if config else tr("Ask your AI tool to install local-rag; that creates it."))
    wanted = [default_model()] + [model for model in collection_models() if model != default_model()]
    running = ollama_running()
    if not ollama_needed(wanted):
        add("Ollama", True, tr("not needed (the models come from an OpenAI-compatible server)"))
    elif running:
        ollama_detail = tr("{url} responds, version {version}", url=ollama_url(), version=running)
        ollama_fix = ""
    else:
        ollama_detail = tr("{url} does not respond", url=ollama_url())
        if find_ollama_app():
            ollama_fix = (tr("Could not turn Ollama on. Restart the PC and check again; if it still fails, ask your IT "
                             "staff whether security software blocks Ollama.") + ollama_log_text(ollama_log_tail()))
        else:
            ollama_fix = tr("Ask your AI tool to install local-rag; that installs Ollama.")
    if ollama_needed(wanted):
        add("Ollama", bool(running), ollama_detail, ollama_fix)
    models = ollama_models() if running else None
    for model in wanted:
        if is_openai(model):
            add(tr("Embedding model {model}", model=model), True, tr("{model}: served by {url}", model=model, url=openai_url()))
            continue
        has_model = bool(models and model in models)
        users = collection_models().get(model, [])
        detail = tr("present") if has_model else tr("missing") if running else tr("(after checking Ollama)")
        if model == default_model():
            detail = tr("{state} (default)", state=detail)
        if users:
            detail = tr("{state}, collections using it: {count}", state=detail, count=len(users))
        add(tr("Embedding model {model}", model=model), has_model if running else None, detail,
            "" if has_model else tr("Download it with `local-rag models --add {model}`.", model=model))
    configured = path_configured()
    shim, shim_path = shim_state()
    on_path = shutil.which(COMMAND)
    detail = tr("configured") if configured else tr("not configured")
    if shim == "current":
        detail = tr("{state}, ready-to-use launcher {path}", state=detail, path=shim_path)
    elif configured and not on_path:
        detail = tr("{state}, not applied to this window yet (fully quit and reopen your AI tool or VS Code to apply)",
                    state=detail)
    add(tr("local-rag command (PATH)"), configured, detail,
        "" if configured else tr("Ask your AI tool to install local-rag; that registers it."))
    for (folder, label), target in zip(skill_homes(), skill_targets()):
        state = target_state(target)
        add(tr("local-rag skill ({label})", label=label), state == "current", f"{target} ({state_text(state)})",
            "" if state == "current" else tr("Ask your AI tool to install local-rag; that installs or updates it."))
    rules_fix = tr("Ask your AI tool to install local-rag to add them, or approve each local-rag command by hand.")
    rules, _ = vscode_rules_state()
    add(tr("VS Code auto-approve rules"), True if rules != "missing" else None, state_text(rules),
        "" if rules != "missing" else rules_fix)
    claude = claude_rules_state()
    add(tr("Claude Code auto-approve rules"), True if claude != "missing" else None, state_text(claude),
        "" if claude != "missing" else rules_fix)
    config = config or {}
    for client in config.get("mcp") or []:
        clients = mcp_module().clients()
        if client in clients and client != "claude-code":
            done = mcp_module().registered(client, KIT)
            add(tr("MCP server in {app}", app=clients[client][0]), done or None, str(clients[client][1]),
                "" if done else tr("Run `local-rag mcp-config {client} --write`.", client=client))
    old = old_kit_state()
    leftovers = [str(path) for path in old["shims"]] + [str(path) for path in old["rules"]]
    if old["rag_home"]:
        leftovers.append("RAG_HOME")
    if leftovers:
        add(tr("Older github-copilot-local-rag kit"), None, tr("still registered: {items}", items=", ".join(leftovers)),
            tr("Run `local-rag install --yes` to take it over."))
    for name, source, exists in collection_sources():
        add(tr("Collection {name}", name=name), exists or None,
            source if exists else tr("{folder} (source folder missing)", folder=source),
            "" if exists else tr("If you moved the folder, ask '/local-rag I moved the source folder of the {name} "
                                 "collection to <new path>'.", name=name))
    return items


def install_healthy():
    """Whether the last install result may be shown again. Any failed check (deleted, outdated skill, etc.) means
    installing again."""
    try:
        return all(ok is not False for _, ok, _, _ in check_items())
    except Exception:
        return False


def command_check(_args=None):
    say(tr("local-rag {version} check ({os}, {machine}, Python {python})",
           version=program_version(KIT) or program_version(SOURCE) or "?", os=current_os(), machine=platform.machine(),
           python=python_machine()))
    app = find_ollama_app()
    if app and not ollama_running():
        say(tr("Ollama is off, so it is turned on (may take about a minute)."))
        bring_up_ollama(app, 40)
    failed = False
    for name, ok, detail, fix in check_items():
        # Fixed markers that AI tools read: never translated.
        label = "ok" if ok is True else "warn" if ok is None else "fail"
        failed = failed or ok is False
        say(f"[{label}] {name}: {detail}")
        if fix:
            say(f"        next: {fix}")
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# The older github-copilot-local-rag kit (local-rag takes it over on install)
# ---------------------------------------------------------------------------

def settings_without_rules(text, rules):
    """VS Code settings text without the given auto-approve rules (only where the value is still the one we set).
    Comments and the user's other rules stay. Returns the text unchanged when it cannot be edited safely."""
    if not text.strip():
        return text
    try:
        root = skip_space(text, 0)
        if text[root] != "{":
            return text
        members = {key: (key_start, value_start, end) for key, key_start, value_start, end in object_members(text, root)}
        if APPROVE_KEY not in members or text[members[APPROVE_KEY][1]] != "{":
            return text
        wanted = dict(rules)
        removals = []
        for key, key_start, value_start, end in object_members(text, members[APPROVE_KEY][1]):
            if key in wanted and jsonc_loads(text[value_start:end]) == wanted[key]:
                removals.append((key_start, end))
        if not removals:
            return text
        new_text = text
        for key_start, end in reversed(removals):
            after = skip_space(new_text, end) if not new_text.startswith("//", end) else end
            stop = after + 1 if after < len(new_text) and new_text[after] == "," else end
            line_start = new_text.rfind("\n", 0, key_start) + 1
            start = line_start if not new_text[line_start:key_start].strip() else key_start
            line_end = new_text.find("\n", stop)
            if line_end != -1 and not new_text[stop:line_end].strip():
                stop = line_end + 1
            new_text = new_text[:start] + new_text[stop:]
        parsed = jsonc_loads(new_text)
        left = parsed.get(APPROVE_KEY, {}) if isinstance(parsed, dict) else {}
        if any(left.get(key) == value for key, value in rules):
            return text
        return new_text
    except (ValueError, IndexError):
        return text


def old_rules_files():
    """Settings files that still hold auto-approve rules of the older kit."""
    found = []
    for path in vscode_settings_files():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if settings_without_rules(text, OLD_APPROVE_RULES) != text:
            found.append(path)
    path = claude_settings_file()
    data = load_json(path, {}) if path.exists() else {}
    allowed = ((data.get("permissions") or {}).get("allow") or []) if isinstance(data, dict) else []
    if isinstance(allowed, list) and any(rule in allowed for rule in OLD_CLAUDE_RULES):
        found.append(path)
    return found


def remove_old_rules():
    changed = []
    for path in vscode_settings_files():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        new_text = settings_without_rules(text, OLD_APPROVE_RULES)
        if new_text != text:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, BACKUP_DIR / f"vscode-settings-{path.parent.parent.name.replace(' ', '-')}-{timestamp()}.json")
            path.write_text(new_text, encoding="utf-8")
            changed.append(str(path))
    path = claude_settings_file()
    data = load_json(path, {}) if path.exists() else {}
    permissions = data.get("permissions") if isinstance(data, dict) else None
    allowed = permissions.get("allow") if isinstance(permissions, dict) else None
    if isinstance(allowed, list) and any(rule in allowed for rule in OLD_CLAUDE_RULES):
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, BACKUP_DIR / f"claude-settings-{timestamp()}.json")
        permissions["allow"] = [rule for rule in allowed if rule not in OLD_CLAUDE_RULES]
        save_json(path.resolve(), data)
        changed.append(str(path))
    return changed


def old_shims():
    folders = []
    if IS_WINDOWS:
        folders.append(Path(os.environ.get("LOCALAPPDATA", str(home() / "AppData" / "Local"))) / "Microsoft" / "WindowsApps")
    else:
        folders += [home() / ".local" / "bin", home() / "bin"]
    found = []
    for folder in folders:
        for path in (shim_file(folder, OLD_COMMAND), folder / OLD_COMMAND):
            if path and is_our_shim(path) and path not in found:
                found.append(path)
    return found


def old_kit_state():
    """What is left of the older github-copilot-local-rag kit on this PC."""
    kits = [path for path in previous_kits() if (path / "rag.py").is_file()]
    old_home = windows_registry_value("RAG_HOME") if IS_WINDOWS else None
    return {"folders": kits, "shims": old_shims(), "rules": old_rules_files(), "rag_home": bool(old_home)}


def take_over_old_kit():
    """Remove the older kit's `rag` launcher and auto-approve rules. Its PATH entry, RAG_HOME and skill were already
    replaced by the PATH and skill steps; its folder and indexes stay where they are."""
    lines = []
    for path in old_shims():
        path.unlink()
        lines.append(tr("removed the old `rag` launcher: {path}", path=path))
    for path in remove_old_rules():
        lines.append(tr("removed the old `rag` auto-approve rules: {path}", path=path))
    return lines


def previous_config():
    """config.json of a previous install folder (the older kit or another local-rag folder), when there is one."""
    for kit in previous_kits():
        config = load_json(Path(kit) / "config.json")
        if config:
            return config
    return {}


def carry_config(kits):
    """Bring the model choice and measured speeds from a previous install when this install folder has none yet."""
    current = load_json(CONFIG_FILE) or {}
    if current.get("embed_model"):
        return None
    for kit in kits:
        old = load_json(Path(kit) / "config.json")
        if not old:
            continue
        keep = {key: old[key] for key in ("ollama_url", "embed_model", "embed_model_chosen", "model_speeds",
                                         "embed_chunks_per_sec") if key in old}
        base = load_json(DEFAULT_CONFIG_FILE) or {}
        base.update(current)
        base.update(keep)
        save_json(CONFIG_FILE, base)
        return kit
    return None


# ---------------------------------------------------------------------------
# Install options: one definition used by the questions (wizard), the flags and the plan for AI tools
# ---------------------------------------------------------------------------

OPTION_ORDER = ("lang", "docs", "model", "agents", "auto_approve", "mcp")
DOCS_CHOICES = ("ko", "en", "multilingual")


def interactive():
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def split_list(value):
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def mcp_module():
    import mcp
    return mcp


def detected_mcp_clients():
    return [name for name, (_, _, _, found) in mcp_module().clients().items() if found]


def resolve_options(args, env):
    """Every install option as {key: {"value", "source", "recommended", "default", "choices"}}.

    source: "flag" (given on the command line), "recommended" (--recommended), "kept" (from the existing install)
    or "default", in that order of precedence.
    """
    import i18n
    import recommend
    config = load_json(CONFIG_FILE) or {}
    previous = {} if config.get("embed_model") else previous_config()
    options = {}

    def put(key, flag_value, kept, recommended, default, choices):
        if flag_value is not None:
            value, source = flag_value, "flag"
        elif args.recommended:
            value, source = recommended, "recommended"
        elif kept is not None:
            value, source = kept, "kept"
        else:
            value, source = default, "default"
        options[key] = {"value": value, "source": source, "recommended": recommended, "default": default,
                        "choices": choices}

    system = i18n.system_language()
    put("lang", args.lang, config.get("lang"), system, system, list(i18n.SUPPORTED))
    lang = options["lang"]["value"]
    docs_guess = "ko" if lang == "ko" else "multilingual"
    put("docs", args.docs, config.get("docs"), docs_guess, docs_guess, list(DOCS_CHOICES))
    # With an offline bundle that carries models, recommend only among them: others cannot be downloaded there.
    carried = offline_models()
    picks = recommend.recommend(env, options["docs"]["value"], allow=set(carried) if carried else None)
    model_flag = normalize_model(args.model) if args.model else None
    current = install_default_model()
    kept_model = current if config.get("embed_model") else None
    if previous.get("embed_model_chosen") and previous.get("embed_model"):
        kept_model = previous["embed_model"]  # chosen in the older kit: keep it
    put("model", model_flag, kept_model, picks[0]["name"] if picks else current, current,
        [item["name"] for item in model_catalog()[0]])
    agents_flag = split_list(args.agents) if args.agents else None
    put("agents", agents_flag, config.get("agents"), list(AGENT_FOLDERS), list(AGENT_FOLDERS), list(AGENT_FOLDERS))
    approve_flag = False if args.no_auto_approve else (True if args.auto_approve else None)
    put("auto_approve", approve_flag, config.get("auto_approve"), True, True, [True, False])
    clients = mcp_module().clients()
    mcp_flag = None if args.mcp is None else [] if args.mcp in ("", "none") else split_list(args.mcp)
    put("mcp", mcp_flag, config.get("mcp"), [name for name in ("claude-desktop",) if clients[name][3]], [], list(clients))
    for key, valid in (("agents", AGENT_FOLDERS), ("mcp", clients)):
        unknown = [item for item in options[key]["value"] if item not in valid]
        if unknown:
            raise KitError(tr("Unknown value for --{option}: {values}. Choose from: {choices}",
                              option=key.replace("_", "-"), values=", ".join(unknown), choices=", ".join(valid)))
    if options["lang"]["value"] not in i18n.SUPPORTED:
        raise KitError(tr("Unknown language: {value}. Choose from: {choices}", value=options["lang"]["value"],
                          choices=", ".join(i18n.SUPPORTED)))
    if options["docs"]["value"] not in DOCS_CHOICES:
        raise KitError(tr("Unknown value for --docs: {value}. Choose from: {choices}", value=options["docs"]["value"],
                          choices=", ".join(DOCS_CHOICES)))
    return options, picks


def option_flags(options):
    """The command line flags that reproduce these option values."""
    flags = [f"--lang {options['lang']['value']}", f"--docs {options['docs']['value']}",
             f"--model {options['model']['value']}", "--agents " + ",".join(options["agents"]["value"]),
             "--auto-approve" if options["auto_approve"]["value"] else "--no-auto-approve",
             "--mcp " + (",".join(options["mcp"]["value"]) or "none")]
    return " ".join(flags)


# Flags of this install run that the printed next commands must repeat (--home, --here, server settings, ...).
PASSTHROUGH = []
OPENAI_URL_OVERRIDE = None


def passthrough_flags(args):
    flags = []
    if args.home:
        flags += ["--home", str(KIT)]
    if args.here:
        flags.append("--here")
    if args.openai_base_url:
        flags += ["--openai-base-url", args.openai_base_url]
    if args.openai_key_env:
        flags += ["--openai-key-env", args.openai_key_env]
    if args.no_browser:
        flags.append("--no-browser")
    return [f'"{flag}"' if (" " in flag or not flag.isascii()) else flag for flag in flags]


def rerun_command(extra):
    """The command an AI tool or a person runs next to install with the chosen options."""
    prefix = os.environ.get("LOCAL_RAG_RERUN")
    if not prefix:
        if program_files_state() == "here":
            prefix = f"{COMMAND} install"
        else:
            prefix = command_line(sys.executable, SOURCE / "local_rag" / "cli.py", "install")
    return " ".join([prefix, extra] + PASSTHROUGH).strip()


def ask(question, default, choices=None, multiple=False):
    """Ask one question in the terminal. Enter keeps the default."""
    while True:
        if choices:
            for number, (value, label) in enumerate(choices, 1):
                marker = "*" if (value in default if multiple else value == default) else " "
                say(f"  {marker} {number}) {label}")
        shown = ",".join(str(item) for item in default) if multiple else default
        try:
            answer = input(f"{question} [{shown}]: ").strip()
        except EOFError:
            return default
        if not answer:
            return default
        if not choices:
            return answer
        values = [value for value, _ in choices]
        picked = []
        for part in split_list(answer) if multiple else [answer]:
            if part.isdigit() and 1 <= int(part) <= len(choices):
                picked.append(values[int(part) - 1])
            elif part in values:
                picked.append(part)
            elif multiple and part == "none":
                picked = []
                break
            else:
                picked = None
                break
        if picked is not None and (multiple or len(picked) == 1):
            return picked if multiple else picked[0]
        say("  " + tr("Please answer with a number or a name from the list."))


def ask_yes_no(question, default=True):
    while True:
        try:
            answer = input(f"{question} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
        except EOFError:
            return default
        if not answer:
            return default
        if answer in ("y", "yes", "예", "네", "ㅇ"):
            return True
        if answer in ("n", "no", "아니요", "아니오", "ㄴ"):
            return False


def wizard(args, env):
    """Questions in the terminal. Fills args from the answers and returns True to install, False to stop."""
    import i18n
    import recommend
    options, _ = resolve_options(args, env)
    say(tr("local-rag install. Press Enter to keep the value in brackets."))
    if args.lang is None:
        args.lang = ask("Language / 언어", options["lang"]["value"], [("en", "English"), ("ko", "한국어")])
    i18n.set_language(args.lang)
    say("")
    say(tr("This PC: {summary}", summary=recommend.describe(env)))
    say(tr("Install folder: {path}", path=KIT))
    say("")
    if args.docs is None:
        labels = {"ko": tr("mostly Korean"), "en": tr("English only"), "multilingual": tr("several languages")}
        args.docs = ask(tr("Language of your documents"), options["docs"]["value"],
                        [(value, labels[value]) for value in DOCS_CHOICES])
    options, picks = resolve_options(args, env)
    if args.model is None:
        say("")
        lines, _ = recommend.report(env, args.docs)
        for line in lines:
            say(line)
        recommended = picks[0]["name"] if picks else options["model"]["value"]
        current = options["model"]["value"] if options["model"]["source"] == "kept" else recommended
        names = [item["name"] for item in picks] + [entry["name"] for entry in model_catalog()[0]
                                                    if entry["name"] not in [item["name"] for item in picks]
                                                    and (args.docs == "en" or entry.get("languages") != "en")]
        if current not in names:
            names.insert(0, current)
        choices = []
        for name in names:
            entry = catalog_entry(name) or {}
            tag = tr(" (recommended)") if name == recommended else ""
            choices.append((name, f"{name}{tag} - {entry.get('label', '')}, "
                                  f"{recommend.size_text(entry.get('size_mb'))}, {recommend.tier_label(entry.get('tier', ''))}"))
        args.model = ask(tr("Embedding model"), current, choices)
    if args.agents is None:
        labels = {"agents": tr("agents: ~/.agents/skills (Codex, GitHub Copilot, Gemini CLI and others)"),
                  "claude": tr("claude: ~/.claude/skills (Claude Code)"),
                  "copilot": tr("copilot: ~/.copilot/skills (GitHub Copilot)")}
        picked = ask(tr("Install the skill for (numbers or names separated by commas)"), options["agents"]["value"],
                     [(name, labels[name]) for name in AGENT_FOLDERS], multiple=True)
        args.agents = ",".join(picked or list(AGENT_FOLDERS))
    if not args.no_auto_approve and not args.auto_approve:
        if ask_yes_no(tr("Let AI tools run read-only local-rag commands (search, list) without asking each time?"),
                      options["auto_approve"]["value"]):
            args.auto_approve = True
        else:
            args.no_auto_approve = True
    if args.mcp is None:
        clients = mcp_module().clients()
        choices = [(name, label + ("" if found else tr(" (not found on this PC)")))
                   for name, (label, _, _, found) in clients.items()]
        say(tr("MCP lets apps without a terminal (such as Claude Desktop) search your collections."))
        default_apps = options["mcp"]["value"] if options["mcp"]["source"] == "kept" else options["mcp"]["recommended"]
        picked = ask(tr("Register the MCP server in (numbers or names, or 'none')"), default_apps,
                     choices, multiple=True)
        args.mcp = ",".join(picked) or "none"
    say("")
    options, picks = resolve_options(args, env)
    show_plan(options, picks, env, for_people=True)
    return ask_yes_no(tr("Install now?"), True)


def plan_steps(options):
    """What installing does (especially what changes PC settings), worked out in advance: (name, action, changes)."""
    model = options["model"]["value"]
    steps = []
    state = program_files_state()
    steps.append((tr("Program files"), {"here": tr("running from the install folder"),
                                         "current": tr("already up to date in {path}", path=KIT),
                                         "copy": tr("copy from {source} to {path}", source=SOURCE, path=KIT)}[state],
                  False))
    version = venv_state()
    steps.append((tr("Virtual environment and sqlite-vec"), tr("leave as is") if version else
                  (tr("install from the offline bundle") if offline_wheel() else tr("download from the internet and install")),
                  False))
    if not ollama_needed(needed_models(model)):
        steps.append(("Ollama", tr("not needed (the models come from an OpenAI-compatible server)"), False))
    elif ollama_running():
        steps.append(("Ollama", tr("running, leave as is"), False))
    elif find_ollama_app():
        steps.append(("Ollama", tr("installed, start the app"), False))
    else:
        installer = offline_file("ollama/windows/OllamaSetup.exe" if IS_WINDOWS else "ollama/mac/Ollama-darwin.zip")
        steps.append(("Ollama", tr("install from the offline bundle installer (no administrator rights, about 1.8GB)")
                      if installer else
                      tr("download from the internet and install (no administrator rights, about 1.8GB on Windows)"), True))
    present = ollama_models() or []
    parts = []
    for name in needed_models(model):
        if is_openai(name):
            parts.append(tr("{model}: served by {url}", model=name, url=openai_url()))
        elif name in present:
            parts.append(tr("{model} already present", model=model_label(name)))
        elif model_files(OFFLINE / "models", name):
            parts.append(tr("{model}, copy from the offline bundle", model=model_label(name)))
        else:
            parts.append(tr("{model}, download from the internet", model=model_label(name)))
    missing = any(name not in present and not is_openai(name) for name in needed_models(model))
    steps.append((tr("Embedding model"), tr("default {models}", models="; ".join(parts))
                  + (f" -> {ollama_models_dir()}" if missing else ""), missing))
    steps.append(("config.json", tr("measure and save this PC's embedding speed"), False))
    target = tr("user environment variables Path and LOCAL_RAG_HOME") if IS_WINDOWS else str(shell_rc_file())
    shim, shim_path = shim_state()
    shim_note = tr(", add {path} so no restart is needed", path=shim_path) if shim in ("missing", "outdated") else ""
    steps.append((tr("Register the local-rag command"),
                  (tr("already done") if path_configured() else tr("add {folder} to {target}", folder=KIT / "bin",
                                                                    target=target)) + shim_note,
                  not path_configured() or bool(shim_note)))
    previous_agents = load_json(CONFIG_FILE, {}) or {}
    saved = previous_agents.get("agents")
    folders = {AGENT_FOLDERS[name] for name in options["agents"]["value"]}
    targets = [home() / folder / "skills" / "local-rag" for folder, _ in SKILL_HOMES if folder in folders]
    pending = [str(target) for target in targets if target_state(target) != "current"]
    steps.append((tr("AI tool skills"), tr("all up to date, leave as is") if not pending else
                  tr("install into {targets} (existing ones are backed up)", targets=", ".join(pending)), bool(pending)))
    del saved
    if options["auto_approve"]["value"]:
        rules, missing_files = vscode_rules_state()
        approve = []
        if rules not in ("no-vscode", "present"):
            approve.append(f"VS Code {', '.join(str(path) for path in missing_files)}")
        if claude_rules_state() == "missing":
            approve.append(f"Claude Code {claude_settings_file()}")
        steps.append((tr("Auto-approve rules"), tr("already present or not applicable") if not approve else
                      tr("add rules to {files} (auto-approve only search, list, preview and model list)",
                         files="; ".join(approve)), bool(approve)))
    else:
        steps.append((tr("Auto-approve rules"), tr("skipped (--no-auto-approve)"), False))
    clients = mcp_module().clients()
    chosen = options["mcp"]["value"]
    steps.append((tr("MCP apps"), tr("none") if not chosen else
                  tr("register the local-rag MCP server in {apps}", apps=", ".join(clients[name][0] for name in chosen)),
                  bool(chosen)))
    old = old_kit_state()
    if old["folders"] or old["shims"] or old["rules"] or old["rag_home"]:
        where = ", ".join(str(path) for path in old["folders"]) or tr("(folder not found)")
        steps.append((tr("Older github-copilot-local-rag kit"),
                      tr("take over from {where}: the `rag` command, its skill and auto-approve rules are replaced by "
                         "local-rag's, its collections are copied; the old folder itself stays (delete it when you no "
                         "longer need it)", where=where), True))
    imports = importable_indexes()
    steps.append((tr("Indexes from the previous install folder"), tr("none") if not imports else
                  tr("import {count} ({names})", count=len(imports), names=", ".join(path.stem for path in imports)), False))
    steps.append((tr("Self-test"), tr("test creating, searching, updating and moving in a temporary folder, then delete it"),
                  False))
    return steps


def show_plan(options, picks, env, for_people=False):
    import recommend
    say(tr("Install plan (nothing has been changed yet)"))
    say(tr("This PC: {summary}", summary=recommend.describe(env)))
    say(tr("Install folder: {path}", path=KIT))
    say("")
    say(tr("Options"))
    sources = {"flag": tr("given"), "kept": tr("kept from the current install"), "recommended": tr("recommended"),
               "default": tr("default")}
    for key in OPTION_ORDER:
        item = options[key]
        value = item["value"]
        shown = ",".join(value) if isinstance(value, list) else (tr("yes") if value is True else tr("no") if value is False
                                                                  else value)
        if isinstance(value, list) and not value:
            shown = tr("none")
        say(f"  --{key.replace('_', '-')}: {shown} ({sources[item['source']]})")
    model = options["model"]["value"]
    entry = catalog_entry(model)
    if entry:
        say("    " + recommend.spec_text(entry))
    if picks and picks[0]["name"] != model:
        say("    " + tr("Recommended for this PC: {model} ({reason})", model=picks[0]["name"], reason=picks[0]["reason"]))
    say("")
    say(tr("Steps"))
    for number, (name, action, changes_pc) in enumerate(plan_steps(options), 1):
        # [changes settings] is a fixed marker that AI tools read: never translated.
        say(f"{number}. {name}: {action}" + (" [changes settings]" if changes_pc else ""))
    if not for_people:
        say("")
        say(tr("Recommended models for this PC (rough guide):"))
        for item in picks:
            entry = item["entry"]
            say(f"  - {item['name']}: {item['reason']}")
            say("      " + recommend.spec_text(entry))
        say("")
        say(tr("Next (the AI tool runs one of these after the user agrees):"))
        say("  " + tr("install with the options above: {command}", command=rerun_command("--yes " + option_flags(options))))
        say("  " + tr("install with the values recommended for this PC: {command}",
                      command=rerun_command("--yes --recommended")))
        say("  " + tr("change any option by adding its flag, for example --model <name> or --mcp none."))


def plan_json(options, picks, env):
    data = {
        "install_folder": str(KIT),
        "program_files": program_files_state(),
        "environment": env,
        "options": options,
        "recommended_models": [{"name": item["name"], "reason": item["reason"], "tier": item["entry"].get("tier"),
                                "size_mb": item["entry"].get("size_mb"), "ram_gb": item["entry"].get("ram_gb")}
                               for item in picks],
        "steps": [{"name": name, "action": action, "changes_settings": changes} for name, action, changes in
                  plan_steps(options)],
        "commands": {"install": rerun_command("--yes " + option_flags(options)),
                     "install_recommended": rerun_command("--yes --recommended")},
    }
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def foreign_folder(path):
    """A folder that already holds other things than local-rag (installing there would replace its files)."""
    path = Path(path)
    if not path.is_dir() or same_folder(path, SOURCE) or is_kit_folder(path):
        return False
    try:
        names = {item.name for item in path.iterdir()}
    except OSError:
        return False
    return bool(names - {"python", "python-download.tar.gz", "config.json", ".jobs", "progress.html", ".DS_Store"})


def command_install(args):
    global OPENAI_URL_OVERRIDE
    import i18n
    import recommend
    if args.lang:
        i18n.set_language(args.lang)
    if foreign_folder(KIT):
        raise KitError(tr("{path} already holds other files, so local-rag is not installed there. Choose an empty folder "
                          "or a new folder name with --home.", path=KIT))
    problems = location_problems()
    if problems and args.here:
        say(tr("Install stopped. {problems}", problems=" ".join(problems)))
        say(tr("Install without --here to use the install folder {folder}.", folder=default_home()))
        return 2
    problem = python_problem()
    if problem:
        raise KitError(problem)
    PASSTHROUGH[:] = passthrough_flags(args)
    OPENAI_URL_OVERRIDE = args.openai_base_url
    explicit = normalize_model(args.model) if args.model else None
    if explicit and not catalog_entry(explicit):
        print(tr("Note: {model} is not in the models.json list. It is used without question and document formats.",
                 model=explicit), file=sys.stderr, flush=True)
    env = recommend.detect(KIT, ollama_running())
    if not args.yes or args.plan or args.json:
        if interactive() and not args.plan and not args.json and not args.yes:
            if not wizard(args, env):
                say(tr("Nothing was changed."))
                return 0
            args.yes = True
            return run_install_job(args)
        options, picks = resolve_options(args, env)
        if args.json:
            plan_json(options, picks, env)
            return 0
        show_plan(options, picks, env)
        before = default_model()
        model = options["model"]["value"]
        if options["model"]["source"] == "default" and not ollama_supports(model_catalog()[1]):
            say(tr("Note: this PC's Ollama (version {version}) is too old, so {model} is used instead of local-rag's "
                   "default model ({default}). Update Ollama and install again to switch to the default model.",
                   version=ollama_running(), default=model_catalog()[1], model=model))
        elif options["model"]["source"] in ("default", "kept") and model != before:
            say(tr("Default model changed: {before} -> {model} (local-rag's new default, similar search quality and faster "
                   "indexing). New collections use it, and existing collections keep the model they were made with. To "
                   "keep the old one, add --model {before} to install.", before=before, model=model))
        return 0
    return install_with_options(args, env)


def install_with_options(args, env):
    import i18n
    options, _ = resolve_options(args, env)
    i18n.set_language(options["lang"]["value"])
    begin(tr("Install local-rag"), install_step_labels(), args)
    try:
        install_steps(args, options)
    except BaseException as error:
        end(False, str(error) if isinstance(error, KitError) else tr("Stopped partway."))
        raise
    return 0


def install_steps(args, options):
    model = options["model"]["value"]
    explicit = options["model"]["source"] in ("flag", "recommended")
    previous = previous_kits()  # remember the old install folders before PATH and skills point to the new one
    claude = claude_installed()  # decide before the skill step creates ~/.claude (same as the plan)
    previous_mcp = list((load_json(CONFIG_FILE) or {}).get("mcp") or [])  # apps chosen in the last install
    start(0)
    if program_files_state() == "copy":
        count = copy_program(KIT)
        finish(tr("{count} files copied to {path}", count=count, path=KIT))
    else:
        finish(tr("up to date"))
    if previous:
        remembered = load_json(CONFIG_FILE) or {}
        remembered["previous_kits"] = sorted({str(path) for path in previous} | set(remembered.get("previous_kits") or []))
        save_json(CONFIG_FILE, remembered)
    start(1)
    version = venv_state() or make_venv()
    pip_env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    if version.lstrip("v") != SQLITE_VEC_VERSION:
        # A new local-rag release pins a newer sqlite-vec: install it into the existing environment.
        wheel = offline_wheel()
        command = ([str(venv_python()), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)] if wheel else
                   [str(venv_python()), "-m", "pip", "install", f"sqlite-vec=={SQLITE_VEC_VERSION}"])
        if subprocess.run(command, env=pip_env, capture_output=True).returncode == 0:
            version = venv_state() or version
    pypdf = subprocess.run([str(venv_python()), "-c", "import pypdf; print(pypdf.__version__)"], capture_output=True,
                           text=True)
    if pypdf.returncode != 0 or pypdf.stdout.strip() != PYPDF_VERSION:
        install_pypdf(str(venv_python()), pip_env)
    finish(f"sqlite-vec {version}")
    start(2)
    if not ollama_needed(needed_models(model)):
        finish(tr("not needed (the models come from an OpenAI-compatible server)"))
    else:
        if not ollama_running():
            app = find_ollama_app()
            if app:
                note(tr("Starting the Ollama app."))
                if not bring_up_ollama(app, 60):
                    raise ollama_failed(tr("after starting the app"))
            else:
                install_ollama()
        finish(tr("version {version}", version=ollama_running()))
    start(3)
    carried = carry_config(previous)
    if carried:
        note(tr("Settings brought over from {folder}", folder=carried))
    if args.openai_base_url or args.openai_key_env:
        current = load_json(CONFIG_FILE) or load_json(DEFAULT_CONFIG_FILE) or {}
        if args.openai_base_url:
            current["openai_base_url"] = args.openai_base_url
        if args.openai_key_env:
            current["openai_api_key_env"] = args.openai_key_env
        save_json(CONFIG_FILE, current)
    for name in needed_models(model):
        if is_openai(name):
            note(tr("{model}: served by {url}", model=name, url=openai_url()))
            continue
        note(f"{model_label(name)}: {ensure_model(name)}")
    finish(", ".join(needed_models(model)))
    start(4)
    chosen, results = write_config(model, chosen=explicit)
    config = load_json(CONFIG_FILE) or {}
    config.update({key: options[key]["value"] for key in OPTION_ORDER if key != "model"})
    save_json(CONFIG_FILE, config)
    speed, dimension = results[chosen]
    finish(tr("default model {model}, {speed} chunks per second, {dimension}-dimensional vectors", model=chosen,
              speed=speed, dimension=dimension))
    start(5)
    note(configure_path())
    shim = install_shim()
    if shim:
        note(tr("Added so it works right away without a restart: {path}", path=shim))
    finish()
    start(6)
    for line in install_skill():
        note(line)
    for line in remove_deselected_skills(options["agents"]["value"]):
        note(line)
    finish()
    start(7)
    if not options["auto_approve"]["value"]:
        note(tr("Skipped (--no-auto-approve)"))
    else:
        done, manual = install_vscode_rules()
        for path in done:
            note(f"VS Code: {path}")
        for item in manual:
            note(tr("Must be added to VS Code by hand: {item}", item=item))
        if manual:
            say("  " + tr("Ask your AI tool to add these rules to the VS Code user settings:"))
            for rule, value in APPROVE_RULES:
                say(f"    {json.dumps(rule)}: {json.dumps(value)}")
        try:
            claude_path = install_claude_rules(claude)
            if claude_path:
                note(f"Claude Code: {claude_path}")
        except KitError as error:
            note(str(error))
    finish()
    start(8)
    for client in [name for name in previous_mcp if name not in options["mcp"]["value"]]:
        try:
            if mcp_module().unregister(client, BACKUP_DIR):
                note(tr("Removed the MCP entry from {app}", app=mcp_module().clients()[client][0]))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            note(f"{client}: {error}")
    for client in options["mcp"]["value"]:
        try:
            note(mcp_module().register(client, KIT, BACKUP_DIR))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            note(tr("{client}: not registered ({error}). Run `local-rag mcp-config {client}` to see the entry to add by hand.",
                    client=client, error=error))
    finish(tr("{count} apps", count=len(options["mcp"]["value"])) if options["mcp"]["value"] else tr("none"))
    start(9)
    copied = import_indexes(previous)
    for line in copied:
        note(tr("Imported: {name}", name=line))
    for line in take_over_old_kit():
        note(line)
    finish(tr("{count} imported", count=len(copied)) if copied else tr("no indexes to import"))
    start(10)
    note(tr("Running the self-test (a few minutes)."))
    process = subprocess.Popen([str(venv_python()), str(KIT / "tests" / "selftest.py")], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                               env=dict(os.environ, LOCAL_RAG_HOME=str(KIT)))
    for line in process.stdout:
        say(line.rstrip("\n"))
    if process.wait() != 0:
        raise KitError(tr("The installed items were kept, but some self-test items failed. Report the [fail] lines above "
                          "as they are."))
    finish(tr("all passed"))
    end(True, tr("Installation finished."))
    say("")
    say(tr("Installation finished."))
    say("- " + tr("local-rag launcher on this PC: {path}", path=launcher()))
    if shim:
        say("- " + tr("AI tools that are open now can use the local-rag command right away ({path}).", path=shim))
    else:
        say("- " + tr("AI tools and terminals that are open now may not find the local-rag command. Until then, run it "
                      "with the full path above; after you fully quit and reopen your AI tool (VS Code, etc.), the name "
                      "local-rag works."))
    say("- " + tr("If the skill does not appear in the list, open a new chat, and if it is still missing, restart your AI "
                  "tool."))
    say("- " + tr("Check it in any project with '/local-rag show the list'."))
    old = [path for path in previous if (path / "rag.py").is_file()]
    if old:
        say("- " + tr("The older kit folder is no longer used and can be deleted when you no longer need it: {folders}",
                      folders=", ".join(str(path) for path in old)))


def command_add_model(args):
    """Download one more model (from the offline bundle when it has it). With --default it becomes the default model
    for new collections."""
    model = normalize_model(args.model)
    if not is_openai(model) and not ollama_running():
        app = find_ollama_app()
        if not app:
            raise KitError(tr("Ollama is not installed. First ask your AI tool to install local-rag from the install folder."))
        if not bring_up_ollama(app, 60):
            raise ollama_failed(tr("after starting the app"))
    if not catalog_entry(model):
        say(tr("Note: {model} is not in the models.json list. It is used without question and document formats.",
               model=model))
    if not is_openai(model):
        say(f"{model_label(model)}: {ensure_model(model)}")
    config = load_json(CONFIG_FILE)
    if not config:
        raise KitError(tr("config.json is missing. First ask your AI tool to install local-rag from the install folder."))
    chosen, results = write_config(model if args.default else config.get("embed_model"), measure=[model],
                                   chosen=args.default)
    speed, dimension = results[model]
    say(tr("Speed: {speed} chunks per second, {dimension}-dimensional vectors", speed=speed, dimension=dimension))
    if args.default:
        say(tr("The default model is now {model}. New collections use this model. Existing collections keep their "
               "original model.", model=model))
    else:
        say(tr("To make a new collection with this model, run `local-rag index <folder> --model {model}`; to switch an "
               "existing collection, run `local-rag index --name <collection> --model {model}`.", model=model))
    return 0


def localized(value):
    import i18n
    if isinstance(value, dict):
        return value.get(i18n.language()) or value.get("en") or ""
    return value or ""


def country_text(country):
    return {"United States": tr("United States"), "China": tr("China"), "Germany": tr("Germany")}.get(country, country)


def model_rows():
    import recommend
    entries, _ = model_catalog()
    present = ollama_models()
    used = collection_models()
    rows = []
    for item in entries:
        rows.append({
            "name": item["name"], "label": item.get("label", ""), "maker": item.get("maker", ""),
            "country": item.get("country", ""), "base": item.get("base"), "license": item.get("license", ""),
            "languages": item.get("languages", ""), "size_mb": item.get("size_mb"), "ram_gb": item.get("ram_gb"),
            "tier": item.get("tier"), "spec": recommend.spec_text(item), "quality": item.get("quality"),
            "downloaded": None if present is None else item["name"] in present,
            "collections": used.get(item["name"], []), "default": item["name"] == default_model(),
            "note": localized(item.get("note")),
        })
    return rows


def command_models(args):
    rows = model_rows()
    if getattr(args, "json", False):
        print(json.dumps({"default": default_model(), "models": rows}, ensure_ascii=False, indent=2))
        return 0
    say(tr("Default model: {model}", model=default_model()))
    for row in rows:
        state = (tr("could not check") if row["downloaded"] is None else tr("downloaded") if row["downloaded"]
                 else tr("not downloaded"))
        count = len(row["collections"])
        users = tr(", collections using it: {count}", count=count) if count else ""
        languages = tr("English only") if row["languages"] == "en" else tr("multilingual")
        base = tr(", based on {base}", base=row["base"]) if row["base"] else ""
        quality = row["quality"] or {}
        scores = ", ".join(f"{lang} {value:.2f}" for lang, value in quality.items() if isinstance(value, (int, float)))
        say(f"- {row['name']}: {row['label']}, {row['maker']} ({country_text(row['country'])}{base}), {row['license']}, "
            f"{languages}, {state}{users}")
        say("    " + row["spec"])
        if scores:
            say("    " + tr("measured quality (MRR@5): {scores}", scores=scores))
        say("    " + row["note"])
    say("")
    say(tr("See which model fits this PC: `local-rag recommend`"))
    return 0


def command_recommend(args):
    import recommend
    env = recommend.detect(KIT, ollama_running())
    docs = args.docs or ("ko" if __import__("i18n").language() == "ko" else "multilingual")
    allow = set(split_list(args.only)) if args.only else None
    lines, picks = recommend.report(env, docs, allow)
    if args.json:
        print(json.dumps({"environment": env, "docs": docs, "capability": recommend.capability(env),
                          "recommendations": [{"name": item["name"], "reason": item["reason"],
                                               "tier": item["entry"].get("tier"), "spec": recommend.spec_text(item["entry"])}
                                              for item in picks]}, ensure_ascii=False, indent=2))
        return 0
    for line in lines:
        say(line)
    if picks:
        say("")
        say(tr("To use it for new collections: `local-rag models --add {model} --default`", model=picks[0]["name"]))
    return 0


def command_mcp_config(args):
    clients = mcp_module().clients()
    names = [args.client] if args.client else list(clients)
    for name in names:
        if name not in clients:
            raise KitError(tr("Unknown MCP app: {name}. Choose from: {choices}", name=name, choices=", ".join(clients)))
    if args.write:
        config = load_json(CONFIG_FILE) or {}
        for name in names:
            say(mcp_module().register(name, KIT, BACKUP_DIR))
            config["mcp"] = sorted(set(config.get("mcp") or []) | {name})
        if CONFIG_FILE.exists():
            save_json(CONFIG_FILE, config)
        return 0
    for name in names:
        label, path, _, found = clients[name]
        say(f"## {label} ({name})" + ("" if found else tr(" (not found on this PC)")))
        if path:
            say(tr("Settings file: {path}", path=path))
        say(mcp_module().snippet(name, KIT))
        say("")
    say(tr("To write it for you: `local-rag mcp-config <app> --write`"))
    return 0


def command_update(args):
    """Install the latest local-rag over this install, keeping the settings, models and collections."""
    repo = (load_json(CONFIG_FILE) or {}).get("repo") or "ParkYoungWoong/local-rag"
    branch = args.branch or "main"
    current = program_version(KIT)
    if (KIT / ".git").is_dir():
        if args.plan:
            say(tr("Update plan: `git pull --ff-only` in {path}, then install again with the current settings.", path=KIT))
            say(tr("This was only the plan; nothing changed. To update, run `local-rag update`."))
            return 0
        subprocess.run(["git", "-C", str(KIT), "pull", "--ff-only"], check=True)
        pulled = program_version(KIT)
        if pulled and pulled != current:
            say(tr("Update: local-rag {current} -> {latest}", current=current or "?", latest=pulled))
        return subprocess.call([sys.executable, str(KIT / "local_rag" / "cli.py"), "install", "--yes", "--here"])
    url = f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"
    # Only the default branch is compared: another branch is installed even with the same version number.
    compare = not args.force and not args.branch
    latest = latest_version(repo, branch)
    if compare and is_newer(latest, current) is False:
        say(tr("The latest version is already installed: local-rag {version}. Nothing to update (--force installs it "
               "again).", version=current))
        return 0
    if latest and latest != current:
        say(tr("Update: local-rag {current} -> {latest}", current=current or "?", latest=latest))
    if args.plan:
        say(tr("Update plan: download {url}, then install it into {path} with the current settings (models and "
               "collections stay).", url=url, path=KIT))
        say(tr("This was only the plan; nothing changed. To update, run `local-rag update`."))
        return 0
    import tempfile
    import zipfile
    with tempfile.TemporaryDirectory(prefix="local-rag-update-") as folder:
        archive = download(url, Path(folder) / "local-rag.zip", label="local-rag")
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(folder)
        sources = [path for path in Path(folder).iterdir() if (path / "local_rag" / "cli.py").is_file()]
        if not sources:
            raise KitError(tr("The download does not look like local-rag: {url}", url=url))
        downloaded = program_version(sources[0])
        if latest is None and compare and is_newer(downloaded, current) is False:
            say(tr("The latest version is already installed: local-rag {version}. Nothing to update (--force installs "
                   "it again).", version=current))
            return 0
        if latest is None and downloaded and downloaded != current:
            say(tr("Update: local-rag {current} -> {latest}", current=current or "?", latest=downloaded))
        command = [sys.executable, str(sources[0] / "local_rag" / "cli.py"), "install", "--yes", "--home", str(KIT)]
        if args.no_browser:
            command.append("--no-browser")
        return subprocess.call(command, env=dict(os.environ, LOCAL_RAG_HOME=str(KIT)))


def command_uninstall(args):
    config = load_json(CONFIG_FILE) or {}
    clients = mcp_module().clients()
    registered = [name for name in clients if mcp_module().registered(name, KIT)] + \
        [name for name in config.get("mcp") or [] if name == "claude-code"]
    if args.plan or not args.yes:
        say(tr("To be removed: local-rag command registration (PATH, LOCAL_RAG_HOME, ready-to-use launcher), AI tool "
               "skills (~/.agents, ~/.claude, ~/.copilot) and MCP app entries. Ollama, models, the install folder with "
               "its indexes, and the auto-approve rules stay."))
        if registered:
            say(tr("MCP apps: {apps}", apps=", ".join(clients[name][0] for name in registered)))
        if args.plan or not interactive():
            say(tr("To remove them, add --yes."))
            return 0
        if not ask_yes_no(tr("Remove them?"), default=False):
            say(tr("Nothing removed."))
            return 0
    (KIT / ".jobs" / "kit.json").unlink(missing_ok=True)  # so a reinstall after removal does not reuse the old result
    say(tr("Unregistered the local-rag command: {target}", target=configure_path(remove_only=True)))
    for path in remove_shim():
        say(tr("Removed the ready-to-use launcher: {path}", path=path))
    for path in remove_skills():
        say(tr("Removed the local-rag skill: {path} (backup: {backup})", path=path, backup=BACKUP_DIR))
    for name in registered:
        try:
            if mcp_module().unregister(name, BACKUP_DIR):
                say(tr("Removed the MCP entry from {app}", app=clients[name][0]))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            say(f"{clients[name][0]}: {error}")
    say(tr("The auto-approve rules were kept. Without the local-rag command they do nothing."))
    say(tr("The install folder was kept: {path}. Delete it to remove the collections too.", path=KIT))
    return 0


def run_install_job(args):
    return run_job(args, lambda: install_with_options(args, recommend_env()))


def recommend_env():
    import recommend
    return recommend.detect(KIT, ollama_running())


def job_titles():
    return {"install": tr("Install local-rag"), "add-model": tr("Download an embedding model"),
            "prepare": tr("Download offline bundle files"), "pack": tr("Prepare an offline bundle"),
            "copy-to": tr("Copy the install folder")}


def run_job(args, work):
    """Run a long command under the job lock: running it again attaches to the running job instead of starting twice."""
    if os.environ.get("RAG_NO_JOB"):
        return work()
    import joblock
    # Changed local-rag files (an update) make it a different job, so an install right after an update does not
    # end with the old result.
    stamps = []
    for path in (Path(__file__), SOURCE / "local_rag" / "cli.py", SKILL_SOURCE / "SKILL.md", MODELS_FILE):
        try:
            stat = path.stat()
            stamps.append(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}")
        except OSError:
            stamps.append(f"{path.name}:-")
    signature = json.dumps([sorted((key, str(value)) for key, value in vars(args).items()), stamps], ensure_ascii=False)
    # Installing again repeats the speed test and self-test, so a success within 10 minutes is shown again instead.
    return joblock.run(KIT / ".jobs", "kit", signature, job_titles()[args.command], work,
                       reuse_seconds=600 if args.command == "install" else 0, reuse_ok=install_healthy)


def build_parser():
    import helptext
    parser = helptext.new_parser(prog="local-rag", description=tr("local-rag installer"))
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>", title=tr("commands"))

    def command(name, text):
        return helptext.subcommand(commands, name, text)

    as_json = tr("print as JSON (for scripts and other programs)")
    no_browser = tr("do not open the progress page in a browser")
    with_indexes = tr("also carry this PC's indexes (they hold pieces of your documents)")
    carry_models = tr("models to carry (several separated by commas, the first is the default)")
    command("check", tr("check the installation on this PC"))
    models = command("models", tr("available and downloaded embedding models"))
    models.add_argument("--json", action="store_true", help=as_json)

    install = command("install", tr("install or update local-rag on this PC"))
    install.add_argument("--yes", "-y", action="store_true", help=tr("install without asking (otherwise only a plan, or "
                                                                    "questions in a terminal)"))
    install.add_argument("--recommended", action="store_true",
                         help=tr("use the values recommended for this PC for every option not given"))
    install.add_argument("--plan", action="store_true", help=tr("only show the plan, even in a terminal"))
    install.add_argument("--json", action="store_true", help=tr("show the plan as JSON (for AI tools and scripts)"))
    install.add_argument("--lang", help=tr("language of messages: en or ko"))
    install.add_argument("--docs", help=tr("language of your documents, used to recommend a model: ko, en or multilingual"))
    install.add_argument("--model", help=tr("default embedding model (a name in models.json, or any Ollama embedding model)"))
    install.add_argument("--agents", help=tr("skill folders, separated by commas: agents, claude, copilot (default: all)"))
    approve = install.add_mutually_exclusive_group()
    approve.add_argument("--auto-approve", action="store_true", help=tr("add auto-approve rules for read-only commands"))
    approve.add_argument("--no-auto-approve", dest="no_auto_approve", action="store_true",
                         help=tr("do not add auto-approve rules"))
    approve.add_argument("--no-vscode", dest="no_auto_approve", action="store_true", help=argparse.SUPPRESS)  # old name
    install.add_argument("--mcp", help=tr("MCP apps to register, separated by commas, or none: claude-desktop, cursor, "
                                          "vscode, gemini, codex, claude-code"))
    more = helptext.advanced(install)
    more.add_argument("--home", help=tr("install folder (default: LOCAL_RAG_HOME or ~/.local-rag)"))
    more.add_argument("--no-browser", action="store_true", help=no_browser)
    more.add_argument("--openai-base-url", help=tr("URL of an OpenAI-compatible embedding server, for models named "
                                                   "openai:<name> (default https://api.openai.com/v1)"))
    more.add_argument("--openai-key-env", help=tr("environment variable that holds its API key (default OPENAI_API_KEY)"))
    install.add_argument("--here", action="store_true", help=argparse.SUPPRESS)  # this folder is the install (development)

    update = command("update", tr("install the latest local-rag, keeping settings and collections"))
    update.add_argument("--plan", action="store_true", help=tr("only show the plan"))
    update.add_argument("--force", action="store_true", help=tr("install again even when the latest version is already "
                                                                "installed"))
    update.add_argument("--no-browser", action="store_true", help=no_browser)
    update.add_argument("--yes", "-y", action="store_true", help=argparse.SUPPRESS)  # accepted; update runs without it
    update.add_argument("--branch", help=argparse.SUPPRESS)  # another branch of the repository (development)

    uninstall = command("uninstall", tr("remove local-rag from this PC"))
    uninstall.add_argument("--plan", action="store_true", help=tr("only show what would be removed"))
    uninstall.add_argument("--yes", "-y", action="store_true", help=tr("remove without asking"))

    recommend_parser = command("recommend", tr("recommend an embedding model for this PC"))
    recommend_parser.add_argument("--docs", choices=DOCS_CHOICES,
                                  help=tr("language of your documents, used to recommend a model: ko, en or multilingual"))
    recommend_parser.add_argument("--json", action="store_true", help=as_json)
    more = helptext.advanced(recommend_parser)
    more.add_argument("--only", help=tr("choose only among these models (comma separated)"))

    mcp_parser = command("mcp-config", tr("show or write the MCP server entry for an app"))
    mcp_parser.add_argument("client", nargs="?", help=tr("app: claude-desktop, cursor, vscode, gemini, codex or claude-code "
                                                         "(default: every app)"))
    mcp_parser._positionals._group_actions.remove(mcp_parser._actions[-1])
    mcp_parser._optionals._group_actions.insert(0, mcp_parser._actions[-1])
    mcp_parser.add_argument("--write", action="store_true", help=tr("add the entry to the app's settings (a backup is "
                                                                    "kept)"))

    pack = command("pack", tr("prepare an offline bundle in one go: download files, copy to an external drive, verify, "
                              "write the guide file"))
    pack.add_argument("destination", help=tr("folder on the external drive, such as E:\\local-rag"))
    pack.add_argument("--os", default="windows", help=tr("systems of the PCs to install on, separated by commas: "
                                                         "windows, mac, linux (default {default})", default="windows"))
    pack.add_argument("--model", help=carry_models)
    more = helptext.advanced(pack)
    more.add_argument("--with-indexes", action="store_true", help=with_indexes)
    more.add_argument("--no-browser", action="store_true", help=no_browser)

    # Parts of pack, kept for scripts: collect the files only, or copy the install folder only.
    default_os = "windows," + current_os() if current_os() != "windows" else "windows"
    prepare = command("prepare", tr("download offline bundle files"))
    prepare.add_argument("--os", default=default_os, help=tr("systems of the PCs to install on, separated by commas: "
                                                             "windows, mac, linux (default {default})", default=default_os))
    prepare.add_argument("--model", help=carry_models)
    prepare.add_argument("--no-browser", action="store_true", help=no_browser)
    copy = command("copy-to", tr("copy the install folder"))
    copy.add_argument("destination", help=tr("folder to copy to"))
    copy.add_argument("--with-indexes", action="store_true", help=with_indexes)
    add_model = command("add-model", tr("download a model (uses the offline bundle file if there is one)"))
    add_model.add_argument("model", help=tr("model name, such as embeddinggemma:300m"))
    add_model.add_argument("--default", action="store_true", help=tr("make it the default model"))
    return parser


def main(argv=None):
    import i18n
    setup_output()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    args = build_parser().parse_args(argv)
    if args.command == "install":
        if args.lang:
            i18n.set_language(args.lang)
        target = Path(args.home).expanduser().absolute() if args.home else (SOURCE if args.here else default_home())
        use_home(target)
    elif (args.command in ("check", "models", "update", "uninstall", "recommend", "mcp-config", "add-model")
          and not (SOURCE / "config.json").exists() and (default_home() / "config.json").exists()):
        # Run from a downloaded copy (not installed): check, models, update and uninstall look at the install folder.
        use_home(default_home())
    handlers = {"check": command_check, "install": command_install, "prepare": command_prepare, "pack": command_pack,
                "copy-to": command_copy_to, "uninstall": command_uninstall, "add-model": command_add_model,
                "models": command_models, "recommend": command_recommend, "mcp-config": command_mcp_config,
                "update": command_update}

    def execute():
        try:
            return handlers[args.command](args)
        # "error: " is a fixed marker that AI tools read: never translated.
        except KitError as error:
            say(f"error: {error}")
            return 1
        except subprocess.CalledProcessError as error:
            command = error.cmd[0] if error.cmd else ""
            say("error: " + tr("A command failed ({command}, exit code {code}).", command=command, code=error.returncode))
            return 1
        except KeyboardInterrupt:
            say(tr("Stopped. Asking the same thing again continues from where it stopped."))
            return 130

    long_running = args.command in job_titles() and (args.command != "install" or (args.yes and not args.plan
                                                                                    and not args.json))
    if long_running:
        return run_job(args, execute)
    return execute()


if __name__ == "__main__":
    raise SystemExit(main())
