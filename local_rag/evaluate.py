"""Measure how well embedding models find the right document: `local-rag eval`.

An evaluation set is a folder with docs/ (the documents) and questions.json, a list of
{"q": "question", "file": "docs/<expected file>"}. Two sets ship with local-rag (eval/en and eval/ko); you can
make one from your own documents to compare models before choosing.

For each model the set is indexed into a temporary folder (your collections are not touched), every question is
searched, and the rank of the expected file among the distinct files returned is scored:
MRR@5 (1 for first place, 1/2 for second ... 0 when not in the top 5), hit@1 and hit@5.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

from i18n import tr

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILTIN = ROOT / "eval"


def set_folder(name):
    path = BUILTIN / name if (BUILTIN / name).is_dir() else Path(name).expanduser()
    if not (path / "docs").is_dir() or not (path / "questions.json").is_file():
        raise ValueError(tr("{path} is not an evaluation set (it needs docs/ and questions.json).", path=path))
    return path.resolve()


def load_questions(folder):
    with open(folder / "questions.json", encoding="utf-8") as file:
        items = json.load(file)
    questions = []
    for item in items:
        expected = unicodedata.normalize("NFC", str(item["file"]).replace("\\", "/"))
        if expected.startswith("docs/"):
            expected = expected[len("docs/"):]
        questions.append({"q": item["q"], "file": expected, "type": item.get("type", "")})
    return questions


def index_set(folder, model, index_dir, name):
    env = dict(os.environ, RAG_INDEX_DIR=str(index_dir), RAG_NO_JOB="1", LOCAL_RAG_LANG="en",
               RAG_AUTO_REFRESH_LIMIT="100000")
    started = time.time()
    result = subprocess.run([sys.executable, str(HERE / "cli.py"), "index", str(folder / "docs"), "--name", name,
                             "--model", model, "--desc", "local-rag eval", "--no-project-file"], env=env, capture_output=True,
                            encoding="utf-8", errors="replace")
    seconds = time.time() - started
    if result.returncode != 0:
        lines = [line for line in (result.stdout + result.stderr).splitlines() if line.strip()]
        raise RuntimeError(lines[-1] if lines else f"exit code {result.returncode}")
    return seconds


def score(cli, config, name, questions, limit=5):
    ranks, latencies = [], []
    for item in questions:
        started = time.time()
        rows = cli.search_collection(name, item["q"], config, limit * 6, "no-refresh", [])
        latencies.append(time.time() - started)
        files = []
        for row in rows:
            path = unicodedata.normalize("NFC", row["path"])
            if path not in files:
                files.append(path)
        files = files[:limit]
        ranks.append(files.index(item["file"]) + 1 if item["file"] in files else None)
    count = len(ranks) or 1
    return {
        "mrr": round(sum(1 / rank for rank in ranks if rank) / count, 3),
        "hit1": round(sum(1 for rank in ranks if rank == 1) / count, 3),
        "hit5": round(sum(1 for rank in ranks if rank) / count, 3),
        "query_ms": round(sum(latencies) / len(latencies) * 1000) if latencies else None,
        "misses": [item["q"] for item, rank in zip(questions, ranks) if not rank],
    }


def run(sets, models, limit=5, on_line=print):
    """Evaluate every model on every set. Returns a list of result dicts."""
    sys.path.insert(0, str(HERE))
    import cli
    results = []
    with tempfile.TemporaryDirectory(prefix="local-rag-eval-") as temporary:
        index_dir = Path(temporary) / "indexes"
        cli.INDEX_DIR = index_dir
        cli.JOB_DIR = index_dir / ".jobs"
        config = cli.load_config()
        for set_name in sets:
            folder = set_folder(set_name)
            questions = load_questions(folder)
            for model in models:
                name = f"eval-{len(results) + 1}"
                try:
                    seconds = index_set(folder, model, index_dir, name)
                    chunks = next((count for item, _, _, count in cli.list_collections() if item == name), 0)
                    item = score(cli, config, name, questions, limit)
                except Exception as error:
                    on_line(tr("{set} / {model}: failed ({error})", set=folder.name, model=model, error=error))
                    results.append({"set": folder.name, "model": model, "error": str(error)})
                    continue
                item.update({"set": folder.name, "model": model, "questions": len(questions), "chunks": chunks,
                             "index_seconds": round(seconds, 1),
                             "chunks_per_sec": round(chunks / seconds, 2) if seconds else None})
                results.append(item)
                on_line(tr("{set} / {model}: MRR@{k} {mrr:.3f}, hit@1 {hit1:.2f}, hit@{k} {hit5:.2f}, "
                           "indexed {chunks} chunks in {seconds:.0f}s, {query} ms per question",
                           set=folder.name, model=model, k=limit, mrr=item["mrr"], hit1=item["hit1"], hit5=item["hit5"],
                           chunks=chunks, seconds=seconds, query=item["query_ms"]))
                cli.remove_db_files(index_dir / f"{name}.db")
    return results
