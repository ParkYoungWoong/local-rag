# local-rag command reference

[한국어](usage.ko.md)

Most people ask their AI tool with `/local-rag ...` and never type these commands. This page is for using the command directly or connecting it to other tools. Connecting projects and scripts is described in [skill/local-rag/integration.md](../skill/local-rag/integration.md).

## Documents and search

```text
local-rag scan <folder> [--ext .md,.pdf] [--exclude pattern] [--model model]
local-rag index <folder> [--name name] [--desc text] [--ext ...] [--exclude ...] [--auto-refresh on|off] [--model model]
                [--no-project-file]
local-rag index --name name [--file file,...] [--only pattern] [--rebuild] [--prune] [--dry-run]
                [--desc text] [--ext ...] [--exclude ...] [--auto-refresh on|off] [--model model]
local-rag search "question" [--name name | --all] [-k 5] [--refresh | --no-refresh] [--json]
local-rag list [--json]
local-rag move <name> <new folder> [--plan] [--force] [--no-project-file]
local-rag sync [project folder] [--plan]
local-rag remove <name> [--plan | --yes]
local-rag models [--add model [--default]] [--recommend] [--json]
local-rag eval [--set ko|en|<folder>] [--models a,b | catalog] [-k 5] [--json] [--save file]
local-rag mcp
local-rag check
```

| Command | What it does |
| --- | --- |
| `scan` | Shows the files to index, their size, the expected number of chunks and time, skipped files and the suggested name, without saving anything |
| `index <folder>` | Creates a collection, or refreshes the collection of the same folder. Without a name it is 'project-folder-hash' (for example `memo1-wiki-3f9a`): the project is the nearest parent folder with a marker such as `.git`, `AGENTS.md` or `package.json`, and the hash is the first 4 characters of the SHA-1 of the folder path (longer on a clash). `--desc` is optional: a short description shown in the list and to AI tools. `local-rag index` alone, in a project, refreshes its collections (with a `local-rag.json`, it does what `sync` does) |
| `index --name` | Re-embeds only changed files. `--file` only the given files, `--only` only files matching a pattern, `--rebuild` everything. When `--model` differs from the collection's model, a new index is built in a temporary file and swapped in |
| `search` | Prints the closest chunks with rank, similarity, file, section title, modified date and text. Without `--name` or `--all` it searches the current project's collections (those in its `local-rag.json`, or whose folder is inside the project). `--name` also takes a collection's folder name in the project (`--name wiki`). With auto refresh on, changed files are indexed first (when that takes under 20 seconds) |
| `sync` | Makes the collections listed in the project's `local-rag.json` on this PC (see [Projects](#projects-local-ragjson)). `--plan` only shows what it would do |
| `move` | Points a collection to its source folder's new location. Files with the same content are not embedded again. `--plan` only shows a preview |
| `remove` | Deletes the index file only. In a terminal it asks first (`--yes` skips the question); `--plan`, or running without a terminal (AI tools), only shows what would be deleted |
| `models` | The models local-rag knows: maker, license, languages, size, rough hardware needs, measured quality, whether downloaded, which collections use them. `--add` downloads a model and measures its speed (`--default` makes it the default for new collections). `--recommend` picks a model for this PC |
| `eval` | Measures how well models find the right document (MRR@5, hit@1, hit@5) on the bundled sets or your own set (a folder with `docs/` and `questions.json` holding `[{"q": "...", "file": "docs/..."}]`). Indexes into a temporary folder; your collections are not touched |
| `mcp` | Runs the MCP server over stdio for apps that cannot run commands (read-only tools `search` and `list_collections`) |
| `check` | Checks the installation on this PC |

Documents read: `.md`, `.markdown`, `.txt` (up to 1MB), `.docx`, `.pptx`, `.xlsx`, `.hwpx`, `.html`, `.htm` and `.pdf` (up to 50MB; PDF needs a text layer). Office, Hangul and HTML files are read with the Python standard library; PDF uses pypdf, installed with local-rag. Headings become section titles so search results can say where a passage is (`# Slide 3: ...`, `# Page 12`).

How it behaves:

- Paths are stored relative to the source folder with `/`, and Korean text is normalized to NFC, so macOS or external drives returning NFD names still match.
- If the source folder is missing, nothing is deleted. If more than half of the indexed files seem to be gone, they are removed only with `--prune`.
- Files whose content is the same and only the modified time changed (copies) are not embedded again; only the time is updated.
- System and Office temporary files (`._*`, `.DS_Store`, `Thumbs.db`, `~$*`) are skipped silently.
- On Windows, long paths (over 260 characters) are opened with the `\\?\` prefix.
- Models named `openai:<name>` are embedded by an OpenAI-compatible server (`openai_base_url` in `config.json`, key from the environment variable in `openai_api_key_env`, default `OPENAI_API_KEY`) instead of Ollama.
- Each collection embeds documents and questions with the model it was made with (`metadata.model`). The input formats per model are `query` and `document` in `models.json` (`{question}`, `{instruction}`, `{title}`, `{text}`); models not listed there are used without a format.
- On Windows, output read through a pipe (AI tool terminals) is UTF-8. Console programs that expect the console code page show such output garbled (`local-rag list | more`, or a capture in Windows PowerShell 5.1); run `[Console]::OutputEncoding = [Text.Encoding]::UTF8` first in PowerShell, or use `--json` and read it as UTF-8.
- `index` (except `--dry-run`) runs one at a time per collection. Running the same command again attaches to the running job and shows its progress and result; with different options it starts after the running job. A job that stopped halfway continues where it left off. Locks and logs are in `indexes/.jobs/`. Output starts with `[job start]` and ends with `[job end] ok` or `[job end] failed (exit code N)`.
- When read through a pipe, progress is printed every 10% or 15 seconds, and a 'still running' line after 30 seconds of silence (so AI tools do not think the command hung).
- Searching a collection that is being indexed skips the auto refresh and uses the index made so far.
- If Ollama is off, the app is started, or the server directly when the app does not respond (only when `ollama_url` is this PC).

## Projects: local-rag.json

When the indexed folder is inside a project (the nearest parent folder with `.git`, `AGENTS.md`, `package.json` and so on), `local-rag index` also writes the collection into `local-rag.json` at the project root. Commit this file; the indexes stay in `~/.local-rag/indexes` on each PC.

```json
{
  "version": 1,
  "collections": [
    {
      "id": "c7f3a9e2b41d",
      "name": "memo1-wiki",
      "path": "wiki",
      "description": "Wiki pages made from memos",
      "model": "embeddinggemma:300m",
      "autoRefresh": true
    }
  ]
}
```

| Field | Meaning |
| --- | --- |
| `id` | Made once at random. The collection on each PC keeps the same id, so local-rag finds it even after the project was cloned at another path or the collection was renamed |
| `name` | Collection name, the same on every PC (scripts and dashboards can use `--name memo1-wiki` anywhere) |
| `path` | Document folder relative to `local-rag.json`, with `/`. It must stay inside the project |
| `description`, `model` | Description and embedding model |
| `ext`, `exclude`, `autoRefresh` | Indexing options (left out when they are the defaults) |

Absolute paths, chunk counts, the Ollama address and API keys are never written. `--no-project-file` on `index` and `move` leaves the file alone.

`local-rag sync` (in the project, or with its folder) does this for each collection in the file:

| On this PC | What sync does |
| --- | --- |
| No collection with this id or name | Creates it with the model in the file (downloading the model if needed) |
| The collection points to this folder | Picks up changed files |
| The collection points to an old folder that is gone (the project was cloned again elsewhere) | Connects it to this folder; files with the same content are not embedded again |
| The collection points to another copy of the project that still exists | Changes nothing and says how to switch (`local-rag move`) or to rename it in the file |
| The model in the file differs | Rebuilds the collection with that model (the id stays) |
| Another project's collection already has the name | Changes nothing and asks for another name in the file |

`local-rag index <folder>` on a folder listed in the file uses the file's name and model, and reconnects in the same way, so asking an AI tool to "index the wiki folder" in a fresh clone gives the same collection. A model named `openai:<name>` in the file is never used automatically, because that server receives every chunk of the documents. `sync` only adds a missing `id` to the file; it never rewrites names or paths.

## Python library

With the install folder's Python (it has sqlite-vec):

```python
import sys
sys.path.insert(0, "/Users/me/.local-rag")  # the install folder (LOCAL_RAG_HOME)
import local_rag

local_rag.collections()
local_rag.search("How many vacation days do new employees get?", k=3)
```

`python -m local_rag <command>` (from the install folder) is the same as `local-rag <command>`. Other languages can run the command with `--json` (see [integration.md](../skill/local-rag/integration.md)).

## Install and maintenance

```text
local-rag install [--yes] [--recommended] [--plan] [--json] [--home folder] [--here]
                  [--lang en|ko] [--docs ko|en|multilingual] [--model model]
                  [--agents agents,claude,copilot] [--auto-approve | --no-auto-approve]
                  [--mcp claude-desktop,cursor,vscode,gemini,codex,claude-code|none] [--no-browser]
                  [--openai-base-url URL] [--openai-key-env NAME]
local-rag update [--plan] [--branch main] [--force]
local-rag uninstall [--plan | --yes]
local-rag recommend [--docs ko|en|multilingual] [--only a,b] [--json]
local-rag mcp-config [app] [--write]
local-rag pack <external drive folder> [--os windows,mac] [--model model,...] [--with-indexes] [--no-browser]
local-rag prepare [--os windows,mac,linux] [--model model,...] [--no-browser]
local-rag copy-to <folder> [--with-indexes]
```

Before installing, run the same commands with `python3 local_rag/cli.py ...` from a copy of local-rag, or use `install.sh` / `install.ps1`, which also find or download a suitable Python.

| Command | What it does |
| --- | --- |
| `install` | In a terminal without `--yes`: asks questions (language, document language, model with recommendation, skill folders, auto-approve rules, MCP apps), shows the plan and installs after a yes. Without a terminal (AI tools) or with `--plan`: only the plan; `--json` gives it as JSON. With `--yes`: installs. Options not given are kept from the current install, or use the defaults; `--recommended` uses the values recommended for this PC instead |
| `update` | Shows the installed and the latest version (`3.0.0 -> 3.1.0`), downloads the latest and installs it over this one with the same settings (a clone used with `--here` is updated with `git pull --ff-only`). Does nothing when the latest version is already installed; `--force` installs it again, `--plan` only shows the plan |
| `uninstall` | Removes the PATH entry, `LOCAL_RAG_HOME`, the launcher, the skills and the MCP entries. Ollama, models, the install folder with its collections and the auto-approve rules stay. Asks first like `remove` |
| `recommend` | Detects the CPU, memory, GPU, disk and Ollama version and recommends a model for the documents' language, with alternatives and rough hardware needs |
| `mcp-config` | Shows the MCP server entry for Claude Desktop, Cursor, VS Code, Gemini CLI, Codex or Claude Code; `--write` adds it |
| `pack` | Prepares an offline bundle in one go: downloads the files, copies them to the external drive (without other systems' installers), verifies sizes and models, writes a guide file |
| `prepare` | Collects Ollama installers, the portable Python and model files in `offline/`. Models come from this PC's Ollama when present, otherwise straight from the model registry |
| `copy-to` | Copies local-rag without `.venv`, `config.json`, indexes (unless `--with-indexes`) and temporary files |

What install does, in order: copies the program into the install folder (`~/.local-rag`), creates the virtual environment with sqlite-vec and pypdf, installs or starts Ollama, downloads the models (the default, the ones collections use, the ones carried in an offline bundle), measures the speed into `config.json`, registers the command, installs the skill, adds the auto-approve rules, registers MCP apps, takes over the older kit and imports its indexes, and runs the self-test. With files in `offline/` it does not go online. The progress page (`progress.html`) opens in the browser.

`install --yes`, `update`, `pack`, `prepare`, `copy-to` and `models --add` run one at a time like `index`, and running them again attaches to the running job (logs in `.jobs/`). `install --yes` shows the previous result instead of installing again when the same install succeeded within 10 minutes, the program files did not change and `check` finds no failure.

Where install changes the PC:

| System | PATH and LOCAL_RAG_HOME | Launcher | Skill | Auto-approve rules | MCP apps |
| --- | --- | --- | --- | --- | --- |
| Windows | `Path` and `LOCAL_RAG_HOME` in `HKCU\Environment` (keeping the value type) | `%LOCALAPPDATA%\Microsoft\WindowsApps\local-rag.cmd` (a folder on the default PATH) | `skills\local-rag` in `%USERPROFILE%\.agents`, `.claude`, `.copilot` | `%APPDATA%\Code\User\settings.json`, `%USERPROFILE%\.claude\settings.json` | only the chosen apps |
| macOS, Linux | the `# >>> local-rag >>>` block in `~/.zshrc` (`~/.bash_profile` or `~/.bashrc` for bash) | `~/.local/bin/local-rag` (only when already on PATH) | `skills/local-rag` in `~/.agents`, `~/.claude`, `~/.copilot` | `~/Library/Application Support/Code/User/settings.json` (Linux `~/.config/Code/User`), `~/.claude/settings.json` | only the chosen apps |

The launcher exists because AI tools opened before the install keep the old PATH. The installed SKILL.md also ends with this PC's full path to `local-rag`, so the AI can use it when the name is not found.

Files are backed up to `backup/` in the install folder before they are changed.

## Versions

local-rag follows [semantic versioning](https://semver.org): the last number goes up for fixes, the middle one for new features that keep everything working, and the first one for changes that break something users or scripts relied on (commands, options, `--json` fields, settings, collections that must be rebuilt). `local-rag --version` and the first line of `local-rag check` show the installed version. What changed in each version is in [CHANGELOG.md](../CHANGELOG.md) and on the [releases page](https://github.com/ParkYoungWoong/local-rag/releases).

## Taking over the older kit

On a PC with the older github-copilot-local-rag kit, install replaces its `rag` command registration (PATH, `RAG_HOME`, the `rag` launcher), its `local-rag` skill and its `rag` auto-approve rules with local-rag's, and copies its collections and model settings. The old folder is left as it is, so it can be deleted afterwards. Project instructions that still say `rag search` keep working through the skill, which maps them to `local-rag`.

## Environment variables

| Name | Use |
| --- | --- |
| `LOCAL_RAG_HOME` | The install folder (default `~/.local-rag`). Set on install; scripts use it to find local-rag |
| `LOCAL_RAG_LANG` | Language of messages (`en`, `ko`); otherwise the language chosen at install |
| `RAG_INDEX_DIR` | Another index folder. Only for tests and `eval` |
| `RAG_NO_JOB` | When set, index and install run without the job lock (only for debugging) |
| `OLLAMA_MODELS` | If Ollama's model folder was moved, the installer follows it too |
