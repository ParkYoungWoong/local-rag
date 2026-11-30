# local-rag: guide for AI tools

This folder is a copy of local-rag (a download, a clone, or the installed copy in `~/.local-rag`). local-rag is installed once per PC and then used from any project through the `local-rag` command, the `local-rag` skill, or its MCP server.
The steps below are the same in GitHub Copilot, Claude Code, Codex, Gemini CLI and other tools that run shell commands. Answer in the user's language.
Users are often not developers: run the commands yourself and do not ask them to type commands in a terminal.
Change the files in this folder only when the user asks you to work on local-rag itself.

## Requests

| Request | What to do |
| --- | --- |
| install, set it up, 설치해 줘 | [Install](#install) |
| install the recommended way, 추천 방식으로 설치해 줘 | [Install](#install) with `--recommended --yes` after showing the plan |
| update, 최신으로 업데이트해 줘 | [Update](#update) |
| check, 점검해 줘 | `local-rag check` (see [Check](#check)) |
| which models / which model fits my PC | `local-rag models`, `local-rag recommend` (or the installer's plan before installing) |
| prepare an offline bundle, E 드라이브에 반입용으로 담아 줘 | [Offline bundle](#offline-bundle) |
| remove it, 설치를 지워 줘 | [Uninstall](#uninstall) |
| set up a project's collections from its `local-rag.json` (`local-rag sync`), 이 프로젝트 RAG 준비해 줘 | Use the `local-rag` skill |
| index, search, apply to a project, build an example | Use the `local-rag` skill (`skill/local-rag/SKILL.md` here, or the installed one). Install first if `local-rag` is missing |

## Long commands

`install --yes`, `update`, `pack`, `prepare`, `models --add`, `index` and `sync` take minutes to an hour depending on the PC.

1. Allow a long wait (60 minutes or more) and wait for the `[job end]` line at the end. It says `ok` or `failed (exit code N)`.
2. If your tool returns before that line, the command is still running. Read the rest of the output, or run the same command again: it attaches to the running job, or continues a stopped one. An install that succeeded within the last 10 minutes and still checks out is shown again instead of repeated.
3. Do not ask the user to run it in a terminal because it is slow.

## When something fails

Read the `error:` line, `[fail]` lines and their `next:` steps. Do what a command can do (run it again, `local-rag check`, the command shown), then run the original command again.
Tell the user only what you did and the result; ask them only for what a person must do (administrator rights, company security policy, certificates, disk space, restarting the PC).
If the same error happens twice, stop and show the `error:` line as it is.
Network: never turn off certificate checks; if a proxy blocks downloads, say an offline bundle from a PC with internet access works (see below). Ollama needs only `HTTPS_PROXY` (not `HTTP_PROXY`) to download models through a proxy.

## Asking for confirmation

Do not rely on a question tool (choice dialogs). Write the question in your answer and end your turn; continue when the user replies. If a question tool says the user cannot answer, treat it as not confirmed and do not run commands that change PC settings.

`local-rag install`, `remove` and `uninstall` ask a person at a terminal. From an AI tool always pass `--plan` (only the plan) or `--yes` (after the user agreed): a terminal that looks interactive (such as VS Code's) would wait for typing. `update` and `move` run as soon as they are called; `--plan` shows only the plan.

## Install

The install scripts find a Python 3.10+ that can load SQLite extensions, or download a portable Python into `~/.local-rag/python` (no administrator rights), then run the installer. When they run without a terminal (as in AI tools) and without `--yes`, they only print the plan.

1. Get the plan. It changes no settings; the only thing it may leave behind is a portable Python in `~/.local-rag/python` when the PC has no suitable Python (needed to run the installer):
   - macOS, Linux: `sh install.sh --plan` in this folder, or `curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --plan` when there is no copy.
   - Windows PowerShell: `powershell -ExecutionPolicy Bypass -File install.ps1 --plan` in this folder, or `& ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --plan` when there is no copy.
   - If local-rag is already installed: `local-rag install --plan`.
   - Always pass `--plan` (or `--json`): without it, a terminal that looks interactive (such as VS Code's) starts the questions meant for people and waits for typing.
   - Add `--json` for a machine-readable plan (environment, options with recommended values and choices, steps, next commands).
2. Show the plan briefly. Point out the steps marked `[changes settings]`, the options and where they came from, the recommended model for this PC with its rough hardware needs, and that installing takes minutes to tens of minutes with a progress page in the browser. If the plan mentions the older github-copilot-local-rag kit, say that local-rag takes it over (its `rag` command, skill and rules are replaced, its collections copied, its folder left as is). Ask whether to proceed or change any option, and end your turn.
   - "Install the recommended way" means the user already agreed to the recommended values: show the plan in one or two lines and proceed with `--recommended --yes`.
3. Run the command printed under "Next" in the plan (it already has `--yes`), adding the options the user chose: `--model <name>`, `--lang en|ko`, `--docs ko|en|multilingual`, `--agents agents,claude,copilot`, `--no-auto-approve`, `--mcp claude-desktop,...|none`, `--no-browser`, and for an OpenAI-compatible embedding server `--model openai:<name> --openai-base-url <url>` (the API key stays in an environment variable, `--openai-key-env`; tell the user that a remote server receives every chunk of the indexed documents). Wait as in [Long commands](#long-commands).
4. On failure follow [When something fails](#when-something-fails). Report `[fail]` lines of the self-test as they are. If it says VS Code rules must be added by hand, ask whether to add them to the user settings (`chat.tools.terminal.autoApprove`), keeping the other settings.
5. When it ends, run `local-rag list` with the launcher path from the output to check, and report briefly. Then tell the user to open a new chat in any project and try "/local-rag show the list"; if the skill does not show up, fully quit and reopen the AI tool.

## Update

Run `local-rag update` and wait as in [Long commands](#long-commands). It shows the version change (`Update: local-rag 3.1.0 -> 4.0.0`), downloads the latest version and installs it over the current one, keeping the settings, models and collections. If it says the latest version is already installed, tell the user. `local-rag update --plan` only shows the plan. What changed is in `CHANGELOG.md`. On a PC without internet, bring a new offline bundle and install from it.

## Check

`local-rag check` (before installing: `python3 local_rag/cli.py check`). Do the `next:` steps that a command can do, check again, and report the result and what is left.

## Offline bundle

On a PC with internet access, prepares a folder for a PC without internet (for example a company network). Nothing is installed on this PC.

1. Ask in one go: the external drive (for example `E:\` or `/Volumes/<name>`), the target PC's system (default windows), the embedding models, chosen for the internal PC's hardware (default: the default model; `local-rag models` shows rough hardware needs and sizes), and whether to carry this PC's indexes (default no; indexes contain pieces of the documents, so the user must check their rules).
2. Run `local-rag pack "<drive>/local-rag" --os windows` (before installing: `python3 local_rag/cli.py pack ...`). Add `--model a,b` (the first is the default), `--os windows,mac`, `--with-indexes` as chosen. It downloads the files (about 2.5GB for Windows), copies, verifies and writes a guide file.
3. Tell the user to carry only that folder, and on the target PC open it in the AI tool and ask to install, or run `install.ps1` / `install.sh` in it. Later versions or other models come the same way: a new bundle, installed again (settings and collections stay).

## Uninstall

`local-rag uninstall --plan` shows what will be removed; after the confirmation run `local-rag uninstall --yes`. Ollama, models, the install folder with its collections and the auto-approve rules stay.

## Working on local-rag itself

- Code: `local_rag/` (`cli.py` commands and search, `kit.py` installer, `loaders.py` document formats, `recommend.py` model choice, `mcp.py` MCP server, `evaluate.py` evaluation, `i18n.py` translations).
- Messages are English source strings in `tr()`; Korean is in `locales/ko/*.json`. Run `python3 tests/check_i18n.py` after changing messages.
- Self-test: `python3 tests/selftest.py --pure` runs without Ollama; the full run needs Ollama and the default model. Install a development copy with `python3 local_rag/cli.py install --here --yes` only on a test machine.
- Markers read by AI tools (`[job start]`, `[job end]`, `[ok]`, `[warn]`, `[fail]`, `next:`, `error:`, `[changes settings]`) are never translated.
- Versions follow semantic versioning. The version is `TOOL_VERSION` in `local_rag/cli.py`. When a change touches what users run (`local_rag/`, `bin/`, `skill/`, `locales/`, `offline/wheels/`, `install.sh`, `install.ps1`, `models.json`, `config.default.json`), raise it and add an entry at the top of `CHANGELOG.md` (`## X.Y.Z - YYYY-MM-DD`, then what changed for users, in English):
  - patch (3.1.0 -> 3.1.1): fixes and changes that keep every use working (messages, measured quality numbers, skill wording).
  - minor (3.1.0 -> 3.2.0): new commands, options, document formats, models, settings or `--json` fields; existing use keeps working.
  - major (3.1.0 -> 4.0.0): something users, scripts or AI tools relied on stops working: removed or renamed commands, options, `--json` fields, untranslated markers, `config.json` keys, MCP tools or Python API functions, or collections that must be rebuilt.
  - Compare with GitHub (`origin/main`): the version must be higher there by the largest change since then. If an unpushed commit already raised it enough, leave it. Documentation, tests, eval sets and CI alone need no new version.
  - Before pushing run `python3 tests/check_version.py --base origin/main`. CI runs the same check, and when every job passes on main it tags `vX.Y.Z` and publishes a GitHub release with the `CHANGELOG.md` entry.
