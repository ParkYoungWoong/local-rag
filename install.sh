#!/bin/sh
# local-rag installer for macOS and Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --recommended --yes
#   sh install.sh [options]          (inside a downloaded or cloned copy)
#
# It finds a Python 3.10+ that can load SQLite extensions. When there is none, it downloads a portable Python
# (python-build-standalone) into the install folder; nothing is installed system wide. Then it runs
# `local-rag install` with the same options. Without options it asks questions in a terminal, and only prints
# the install plan when no terminal is attached (AI tools); add --yes to install.
set -eu

REPO="${LOCAL_RAG_REPO:-ParkYoungWoong/local-rag}"
BRANCH="${LOCAL_RAG_BRANCH:-main}"
INSTALL_HOME="${LOCAL_RAG_HOME:-$HOME/.local-rag}"
PBS_TAG="${LOCAL_RAG_PYTHON_TAG:-20261124}"
PBS_VERSION="${LOCAL_RAG_PYTHON_VERSION:-3.13.18}"

say() { printf '%s\n' "[local-rag] $*" >&2; }
fail() { say "error: $*"; exit 1; }

download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 3 -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        fail "curl or wget is needed to download $1"
    fi
}

# 1. Source folder: this script's folder when it sits in a copy of local-rag (otherwise downloaded in step 3).
SOURCE=""
case "$0" in
    */*) HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) ;;
    *) HERE="" ;;
esac
if [ -n "$HERE" ] && [ -f "$HERE/local_rag/cli.py" ]; then
    SOURCE="$HERE"
elif [ -f "./local_rag/cli.py" ] && [ -f "./install.sh" ]; then
    SOURCE=$(pwd)
fi
# The install folder must be empty, new, or a local-rag install: never replace someone else's files.
if [ -d "$INSTALL_HOME" ] && [ ! -f "$INSTALL_HOME/local_rag/cli.py" ]; then
    for entry in "$INSTALL_HOME"/* "$INSTALL_HOME"/.[!.]*; do
        [ -e "$entry" ] || continue
        case "$(basename "$entry")" in
            python|python-download.tar.gz|config.json|.jobs|progress.html|.DS_Store) ;;
            *) fail "$INSTALL_HOME already holds other files. Choose an empty folder or a new name with LOCAL_RAG_HOME." ;;
        esac
    done
    if [ -d "$INSTALL_HOME/python" ] && [ ! -x "$INSTALL_HOME/python/bin/python3" ]; then
        fail "$INSTALL_HOME/python is not local-rag's portable Python. Move it away or choose another LOCAL_RAG_HOME."
    fi
fi

# 2. Python: one that can load SQLite extensions (sqlite-vec needs it).
usable() {
    "$1" -c 'import sys, sqlite3
assert sys.version_info >= (3, 10)
c = sqlite3.connect(":memory:"); c.enable_load_extension(True)' >/dev/null 2>&1
}
PYTHON=""
if [ -x "$INSTALL_HOME/python/bin/python3" ] && usable "$INSTALL_HOME/python/bin/python3"; then
    PYTHON="$INSTALL_HOME/python/bin/python3"
fi
# LOCAL_RAG_PORTABLE_PYTHON=1 skips the Python already on this PC (used by tests).
if [ -z "$PYTHON" ] && [ "${LOCAL_RAG_PORTABLE_PYTHON:-}" != "1" ]; then
    for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && usable "$candidate"; then
            PYTHON=$(command -v "$candidate")
            break
        fi
    done
fi
if [ -z "$PYTHON" ]; then
    case "$(uname -s)" in
        Darwin) PLATFORM="apple-darwin" ;;
        Linux) PLATFORM="unknown-linux-gnu" ;;
        *) fail "unsupported system: $(uname -s)" ;;
    esac
    case "$(uname -m)" in
        arm64|aarch64) ARCH="aarch64" ;;
        x86_64|amd64) ARCH="x86_64" ;;
        *) fail "unsupported CPU: $(uname -m)" ;;
    esac
    ASSET="cpython-$PBS_VERSION+$PBS_TAG-$ARCH-$PLATFORM-install_only.tar.gz"
    mkdir -p "$INSTALL_HOME"
    CARRIED="${SOURCE:-/nonexistent}/offline/python/$ASSET"
    if [ -n "$SOURCE" ] && [ -f "$CARRIED" ]; then
        say "Using the portable Python from the offline bundle"
        ARCHIVE="$CARRIED"
    else
        say "No suitable Python found. Downloading a portable Python $PBS_VERSION into $INSTALL_HOME/python (about 25MB)"
        ARCHIVE="$INSTALL_HOME/python-download.tar.gz"
        download "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/$ASSET" "$ARCHIVE" \
            || fail "could not download Python. Install Python 3.10+ (for example: brew install python) and run again"
    fi
    rm -rf "$INSTALL_HOME/python"
    tar -xzf "$ARCHIVE" -C "$INSTALL_HOME"
    [ "$ARCHIVE" = "$CARRIED" ] || rm -f "$ARCHIVE"
    PYTHON="$INSTALL_HOME/python/bin/python3"
    usable "$PYTHON" || fail "the portable Python cannot load SQLite extensions on this PC"
fi

# 3. Download local-rag when this script was not run from a copy. Python unpacks it: macOS unzip garbles
#    non-ASCII file names (the Korean evaluation set).
WORK=""
cleanup() { if [ -n "$WORK" ]; then rm -rf "$WORK"; fi; }
trap cleanup EXIT INT TERM
if [ -z "$SOURCE" ]; then
    WORK=$(mktemp -d 2>/dev/null || mktemp -d -t local-rag)
    say "Downloading local-rag ($REPO@$BRANCH)"
    download "https://github.com/$REPO/archive/refs/heads/$BRANCH.zip" "$WORK/local-rag.zip" \
        || fail "could not download https://github.com/$REPO (check the network or proxy settings)"
    "$PYTHON" -m zipfile -e "$WORK/local-rag.zip" "$WORK" </dev/null || fail "could not unpack the download"
    SOURCE=$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -n 1)
    [ -f "$SOURCE/local_rag/cli.py" ] || fail "the download does not look like local-rag"
fi

# 4. Run the installer. Attach the terminal when there is one, so questions work even under `curl | sh`.
export LOCAL_RAG_HOME="$INSTALL_HOME"
# How to run this again (the plan prints it as the next command).
if [ -n "$WORK" ]; then
    LOCAL_RAG_RERUN="curl -fsSL https://raw.githubusercontent.com/$REPO/$BRANCH/install.sh | sh -s --"
else
    LOCAL_RAG_RERUN="sh \"$SOURCE/install.sh\""
fi
export LOCAL_RAG_RERUN
if [ ! -t 0 ] && [ -t 1 ] && (exec </dev/tty) 2>/dev/null; then
    "$PYTHON" "$SOURCE/local_rag/cli.py" install "$@" </dev/tty
else
    "$PYTHON" "$SOURCE/local_rag/cli.py" install "$@"
fi
