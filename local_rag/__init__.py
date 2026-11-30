"""local-rag as a Python library.

Run with the install folder's virtual environment (it has sqlite-vec), for example
`~/.local-rag/.venv/bin/python` with `~/.local-rag` on sys.path:

    import local_rag
    local_rag.collections()                      # [{"name", "description", "source", "files", "chunks", "model"}, ...]
    local_rag.search("How many vacation days?")  # [{"rank", "similarity", "collection", "path", "file", "title", "modified", "text"}, ...]

Creating and refreshing collections stays with the `local-rag` command.
"""
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def collections():
    import cli
    return [{"name": name, "description": metadata.get("description", ""), "source": metadata.get("source", ""),
             "files": files, "chunks": chunks, "model": metadata.get("model", "")}
            for name, metadata, files, chunks in cli.list_collections()]


def search(question, collection=None, k=5, refresh="auto"):
    """Closest chunks for a question, from one collection or all of them. refresh: "auto", "refresh" or "no-refresh"."""
    import cli
    config = cli.load_config()
    names = [collection] if collection else [item["name"] for item in collections()]
    results, notices = [], []
    for name in names:
        results.extend(cli.search_collection(name, question, config, k, refresh, notices))
    results.sort(key=lambda item: item["similarity"], reverse=True)
    results = results[:k]
    for rank, item in enumerate(results, 1):
        item["rank"] = rank
    return results
