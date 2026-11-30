"""Look at this PC and pick an embedding model that fits it.

The catalog (models.json) gives every model a tier (light, standard, large, xlarge) with rough hardware needs,
plus quality measured with `local-rag eval` on the bundled Korean and English sets. This module detects the
hardware, keeps the tiers the PC can run comfortably, and picks the best measured model for the language of
the documents. Everything here is a rough guide, not a guarantee: speed also depends on other running programs.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from i18n import tr

ROOT = Path(__file__).resolve().parent.parent
MODELS_FILE = ROOT / "models.json"
TIER_ORDER = ("light", "standard", "large", "xlarge")


# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------

def _run(command, timeout=8):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def memory_gb():
    try:
        if sys.platform == "darwin":
            value = _run(["sysctl", "-n", "hw.memsize"]).strip()
            return round(int(value) / 1024 ** 3, 1) if value.isdigit() else None
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("available", ctypes.c_ulonglong), ("total_page", ctypes.c_ulonglong),
                            ("available_page", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong),
                            ("available_virtual", ctypes.c_ulonglong), ("extended", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.length = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.total / 1024 ** 3, 1)
            return None
        with open("/proc/meminfo", encoding="utf-8") as file:
            match = re.search(r"MemTotal:\s+(\d+) kB", file.read())
            return round(int(match.group(1)) / 1024 ** 2, 1) if match else None
    except (OSError, ValueError, AttributeError):
        return None


def machine():
    """CPU type of the PC (not of Python: an x64 Python on a Windows ARM PC still reports the PC's ARM64)."""
    if os.name == "nt":
        # platform.machine() reports the PC (ARM64) even for an x64 Python running under emulation.
        return (platform.machine() or os.environ.get("PROCESSOR_ARCHITECTURE") or "").lower()
    value = platform.machine().lower()
    if sys.platform == "darwin" and value == "x86_64" and _run(["sysctl", "-n", "sysctl.proc_translated"]).strip() == "1":
        return "arm64"  # Rosetta
    return value


def gpu():
    """{"kind": "apple" | "nvidia" | None, "name": str, "vram_gb": float | None}"""
    if sys.platform == "darwin" and machine() in ("arm64", "aarch64"):
        brand = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "Apple Silicon"
        return {"kind": "apple", "name": brand, "vram_gb": None}
    if shutil.which("nvidia-smi"):
        output = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
        best = None
        for line in output.splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) == 2 and parts[1].replace(".", "", 1).isdigit():
                vram = round(float(parts[1]) / 1024, 1)
                if best is None or vram > best["vram_gb"]:
                    best = {"kind": "nvidia", "name": parts[0], "vram_gb": vram}
        if best:
            return best
    return {"kind": None, "name": "", "vram_gb": None}


def free_disk_gb(path):
    path = Path(path).expanduser()
    while not path.exists() and path != path.parent:
        path = path.parent
    try:
        return round(shutil.disk_usage(path).free / 1024 ** 3, 1)
    except OSError:
        return None


def detect(home=None, ollama_version=None):
    os_name = "windows" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
    return {
        "os": os_name,
        "machine": machine(),
        "cpu_count": os.cpu_count() or 1,
        "memory_gb": memory_gb(),
        "gpu": gpu(),
        "free_disk_gb": free_disk_gb(home or Path.home()),
        "ollama_version": ollama_version,
    }


def capability(env):
    """How heavy a model this PC runs comfortably: the highest tier it can use."""
    memory = env.get("memory_gb") or 8
    card = env.get("gpu") or {}
    vram = card.get("vram_gb") or 0
    if card.get("kind") == "apple":
        if memory >= 32:
            return "xlarge"
        if memory >= 16:
            return "large"
        return "standard" if memory >= 8 else "light"
    if card.get("kind") == "nvidia":
        if vram >= 12 and memory >= 16:
            return "xlarge"
        if vram >= 6:
            return "large"
        return "standard"
    # CPU only: large models index very slowly (seconds per chunk), so stay with light and standard models.
    if memory < 8 or env.get("cpu_count", 4) <= 4:
        return "light"
    return "standard"


def describe(env):
    card = env.get("gpu") or {}
    parts = [f"{env['os']} {env['machine']}", tr("{count} CPU cores", count=env["cpu_count"])]
    if env.get("memory_gb"):
        parts.append(tr("{size}GB memory", size=env["memory_gb"]))
    if card.get("kind") == "apple":
        parts.append(card["name"])
    elif card.get("kind") == "nvidia":
        parts.append(tr("{name} ({size}GB video memory)", name=card["name"], size=card["vram_gb"]))
    else:
        parts.append(tr("no GPU found (CPU only)"))
    if env.get("free_disk_gb") is not None:
        parts.append(tr("{size}GB free disk", size=env["free_disk_gb"]))
    if env.get("ollama_version"):
        parts.append(f"Ollama {env['ollama_version']}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

def catalog():
    try:
        with open(MODELS_FILE, encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        data = {}
    return data.get("models", []), data.get("default", "embeddinggemma:300m")


def version_tuple(text):
    numbers = [int(part) for part in re.findall(r"\d+", text or "")[:3]]
    return tuple(numbers + [0] * (3 - len(numbers)))


def tier_label(tier):
    return {"light": tr("light"), "standard": tr("standard"), "large": tr("large"), "xlarge": tr("extra large")}.get(tier, tier)


def spec_text(entry):
    """Rough hardware needs of a model, for people choosing one."""
    tier = entry.get("tier", "standard")
    text = {
        "light": tr("any PC with 8GB memory, CPU is enough"),
        "standard": tr("8GB+ memory, faster with Apple Silicon or a GPU"),
        "large": tr("16GB+ memory with Apple Silicon, or an NVIDIA GPU with 6GB+ video memory"),
        "xlarge": tr("32GB+ memory with Apple Silicon, or an NVIDIA GPU with 12GB+ video memory"),
    }.get(tier, "")
    return tr("about {memory}GB memory while indexing, {disk} download; {text}",
              memory=entry.get("ram_gb", "?"), disk=size_text(entry.get("size_mb")), text=text)


def size_text(size_mb):
    if not size_mb:
        return "?"
    return f"{size_mb / 1024:.1f}GB" if size_mb >= 1000 else f"{size_mb}MB"


def quality(entry, docs):
    scores = entry.get("quality") or {}
    if docs in ("ko", "en"):
        return scores.get(docs)
    values = [value for value in scores.values() if isinstance(value, (int, float))]
    return sum(values) / len(values) if values else None


# Measured quality closer than this is a tie: the bundled sets have 40 questions, one question is worth about 0.025.
QUALITY_TIE = 0.03


def recommend(env, docs="multilingual", allow=None, count=3):
    """Pick models for this PC.

    docs: "ko", "en" or "multilingual" (the language of the documents to index).
    allow: optional set of model names to choose from (for license or company rules).
    Returns a list of {"name", "reason", "entry"} with the recommended model first.

    Rule: keep the models of the tiers this PC runs comfortably. On a PC that can run large models the extra size
    costs little, so the best measured model wins. Otherwise every model within QUALITY_TIE of the best counts as
    equally good and the smallest one wins (faster indexing, less memory and disk).
    """
    entries, default = catalog()
    top = capability(env)
    allowed_tiers = set(TIER_ORDER[:TIER_ORDER.index(top) + 1])
    ollama = env.get("ollama_version")
    disk = env.get("free_disk_gb")
    usable = []
    for entry in entries:
        if allow and entry["name"] not in allow:
            continue
        if docs != "en" and entry.get("languages") == "en":
            continue
        if ollama and entry.get("min_ollama") and version_tuple(ollama) < version_tuple(entry["min_ollama"]):
            continue
        if disk is not None and entry.get("size_mb") and disk * 1024 < entry["size_mb"] * 2:
            continue
        usable.append(entry)
    fitting = [entry for entry in usable if entry.get("tier", "standard") in allowed_tiers]
    if not fitting:
        fitting = [entry for entry in usable if entry["name"] == default] or usable[:1]
    if not fitting:
        return []
    measured = [entry for entry in fitting if quality(entry, docs) is not None]
    best = max((quality(entry, docs) for entry in measured), default=None)
    strong = top in ("large", "xlarge")

    def key(entry):
        value = quality(entry, docs)
        if value is None:
            return (0, 0, 0)
        tied = best is not None and best - value <= QUALITY_TIE
        if strong:
            return (2, value, -(entry.get("size_mb") or 0))
        return (2 if tied else 1, -(entry.get("size_mb") or 0) if tied else value, value)

    ranked = sorted(fitting, key=key, reverse=True)
    results = []
    for index, entry in enumerate(ranked[:count]):
        value = quality(entry, docs)
        shown = tr("measured quality {score:.2f}", score=value) if value is not None else tr("not measured yet")
        if index == 0:
            if strong:
                why = tr("the best measured quality; this PC runs larger models comfortably")
            elif best is not None and value is not None and best - value <= QUALITY_TIE and value < best:
                why = tr("as good as the best within measurement noise, and smaller and faster")
            else:
                why = tr("the best measured quality among models this PC runs comfortably")
            reason = tr("{why} ({measured}, {tier} tier)", why=why, measured=shown,
                        tier=tier_label(entry.get("tier", "standard")))
        else:
            reason = tr("{tier} tier, {measured}", tier=tier_label(entry.get("tier", "standard")), measured=shown)
        results.append({"name": entry["name"], "reason": reason, "entry": entry})
    return results


def report(env, docs="multilingual", allow=None):
    """Lines for people: the PC, the recommended model and alternatives with rough specs."""
    lines = [tr("This PC: {summary}", summary=describe(env))]
    picks = recommend(env, docs, allow)
    for index, item in enumerate(picks):
        entry = item["entry"]
        head = tr("Recommended") if index == 0 else tr("Alternative")
        lines.append(f"{head}: {entry['name']} ({entry.get('label', '')}, {entry.get('maker', '')}) - {item['reason']}")
        lines.append("    " + spec_text(entry))
    return lines, picks
