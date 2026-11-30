# Adding local-rag to projects and examples

The procedure the `local-rag` skill follows for requests such as "apply local RAG to this project" or "make an example that uses local-rag".
local-rag itself (the `local-rag` command, indexes, models) is installed once per PC; a project only gets instructions or skills that describe how to use it.
Put them where several AI tools read them (GitHub Copilot, Claude Code, Codex, Gemini CLI, Cursor).
Write the instructions in the language of the project (the language its README or existing instructions use).

## First

- Check that `local-rag list` runs. If it does not, follow the common rules in SKILL.md and stop.
- Never put these into a project: copies of local-rag's code or indexes (`.db`), code that calls Ollama or sqlite-vec directly, or settings with this PC's absolute paths. `local-rag.json` (written by `local-rag index`) is the one local-rag file that belongs in the project: it has only names, relative folders and models.

## Apply to a project

1. Find the document folders. Look in the open folder for folders such as `docs`, `wiki`, `manual`, `policies`, `문서`, `규정` that hold documents (`.md`, `.txt`, `.docx`, `.pptx`, `.xlsx`, `.hwpx`, `.html`, `.pdf`), and leave out source code, build output and dependency folders.
   - If there are several candidates, show the folders and file counts in a table and let the user choose.
   - If there are none, ask which documents to use.
2. If the project already has `local-rag.json` (a teammate applied it first), run `local-rag sync` instead: it makes the same collections with the same names and models. Otherwise, for each chosen folder, create a collection with job 1 of SKILL.md (it writes `local-rag.json`). If a collection for the same folder exists, only refresh it. Use the suggested name ('project-folder-hash').
3. Put the usage into the project instructions. The request is the confirmation: add it without asking, then say what you added.
   - Add it to `AGENTS.md` at the top of the open folder (create it if missing). GitHub Copilot, Codex, Cursor and others read this file.
   - Claude Code reads only `CLAUDE.md`. If `CLAUDE.md` exists, add the same block there too (skip it when it already imports `@AGENTS.md`). If it does not exist, create a `CLAUDE.md` with the single line `@AGENTS.md`.
   - If the marker (`local-rag:start`) is already there, replace only what is between the markers (this also updates blocks that still say `rag search` from the older kit); otherwise append it at the end of the file after one empty line. Never insert it in the middle of an existing list or section.

   ```markdown
   <!-- local-rag:start -->
   ## Document search (local-rag)

   - For questions about the content of the `docs` folder, search the `my-project-docs-3f9a` collection with the `local-rag` skill before opening files (`local-rag search "<question>" --name my-project-docs-3f9a`).
   - End answers with the sources (collection, file, section, modified date).
   - If the `local-rag` command is not available on this PC, find the answer in the folder's files directly and say that local-rag is not installed.
   <!-- local-rag:end -->
   ```

   Replace the folder (`docs`) and collection (`my-project-docs-3f9a`) with the real values; write one line per folder when there are several collections.
4. Run `local-rag search` with a question the documents answer, and show that it finds it.
5. Tell the user briefly:
   - The instructions apply from a new chat.
   - Commit `local-rag.json` with the instruction files and documents; indexes are made on each PC. Teammates (or a server) install local-rag and run `local-rag sync` in the project, or ask "/local-rag set up the RAG of this project", which makes the same collections.

## Build an example

1. Create the example folder outside the local-rag install folder. If no location was given, use the open folder.
2. Prepare documents. Use the user's documents if they gave some; if they gave only a topic, write 3 to 5 short markdown documents about it in a `docs` folder, each with a title and subheadings and checkable facts (numbers, rules, deadlines).
3. Pick the pattern below that fits the request; when unsure, use A.
4. Write a `README.md` with what the example does, the collection name, and three test questions (two the documents answer, one they do not).
5. Create the collection and instructions with steps 2 to 4 of "Apply to a project" and show the results of the test questions.

## Patterns

### A. Instructions only

The easiest way. With only the instruction block above, the AI searches with the `local-rag` skill when it gets questions about the documents.

### B. A project skill

For fixed tasks answered from documents, such as team FAQ answers or policy checks. Create `.agents/skills/<skill name>/SKILL.md` (read by GitHub Copilot, Codex and others). If the project has a `.claude` folder or a `CLAUDE.md`, put the same file in `.claude/skills/<skill name>/SKILL.md` too (for Claude Code). If the project already uses `.github/skills`, that folder works as well.

```markdown
---
name: team-faq
description: "Answers questions from the team FAQ documents. Use when someone asks about team rules, procedures or who is in charge."
---

# Team FAQ answers

1. Search with `local-rag search "<question>" --name <collection> -k 5`. Run the command as `local-rag`, without pipes.
2. Answer only from the returned chunks; if there is nothing, say it is not in the documents.
3. End the answer with the sources (file, section, modified date).
4. If the `local-rag` command is not available, find the answer in the `docs` folder directly and say that local-rag is not installed.
```

### C. Use the search results from a script

Programs read the output of `--json`. In scripts, run local-rag's Python with `local_rag/cli.py` from the install folder (`LOCAL_RAG_HOME`, default `~/.local-rag`) instead of the `local-rag` launcher: Windows `.cmd` files are awkward to call from programs. Pass `PYTHONIOENCODING=utf-8` so the output is not garbled.

```json
{
  "question": "How much is the daily travel allowance?",
  "notices": ["[docs] auto refresh: 0 files"],
  "results": [
    {"rank": 1, "similarity": 0.7581, "collection": "docs", "path": "travel-policy.md",
     "file": "C:\\Users\\me\\project\\docs\\travel-policy.md", "title": "Travel policy > Daily allowance",
     "modified": "2026-11-17 20:46:59", "text": "The daily allowance for domestic trips is 30,000 won."}
  ]
}
```

Python:

```python
import json, os, subprocess
from pathlib import Path


def local_rag_search(question, name, k=5):
    home = Path(os.environ.get("LOCAL_RAG_HOME") or Path.home() / ".local-rag")
    python = home / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    result = subprocess.run(
        [str(python), str(home / "local_rag" / "cli.py"), "search", question, "--name", name, "-k", str(k), "--json"],
        capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)["results"]
```

Node.js:

```js
const { execFileSync } = require('node:child_process')
const os = require('node:os')
const path = require('node:path')

function localRagSearch(question, name, k = 5) {
  const home = process.env.LOCAL_RAG_HOME || path.join(os.homedir(), '.local-rag')
  const python = path.join(home, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
  const output = execFileSync(python, [path.join(home, 'local_rag', 'cli.py'), 'search', question, '--name', name, '-k', String(k), '--json'], {
    encoding: 'utf8',
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' }
  })
  return JSON.parse(output).results
}
```

### D. Apps without a terminal (MCP)

Apps that cannot run shell commands, such as Claude Desktop, can use local-rag through its MCP server (read-only tools `search` and `list_collections`). `local-rag mcp-config` shows the entry for each app, and `local-rag mcp-config <app> --write` adds it.

## Keep in mind

- Use the suggested name from `local-rag scan` for collections; the 'project-folder-hash' shape keeps folders with the same name in other projects apart.
- Search results go into the AI conversation, so do not index documents that must not be sent to the AI service.
- In example and project READMEs, write what people do as "ask your AI tool ...", not as terminal commands to type.
