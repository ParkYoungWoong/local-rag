# Changelog

What changed in each version of local-rag. Versions follow [semantic versioning](https://semver.org): the last number goes up for fixes, the middle one for new features that keep everything working, and the first one for changes that break something users or scripts relied on. `local-rag --version` prints the installed version, and `local-rag update` shows the version it moves to.

## 5.0.0 - 2026-12-02

The options and commands hidden in 4.2.1 are removed, so scripts that still pass them stop with an error.

- Removed: `search --refresh` and `--no-refresh` (auto refresh and `local-rag index` cover them), `models --recommend` (use `local-rag recommend`), `install --no-vscode` (use `--no-auto-approve`), the `--yes` of `update` and `move` (they run without it), and the `prepare` and `copy-to` commands (use `pack`).
- Kept hidden for development: `--debug`, `install --here`, `update --branch`.
- README: the company-network guide is rewritten in three short parts: before you go, what is in the folder (with sizes), and on the company PC.

## 4.2.1 - 2026-12-02

- `--help` lists required arguments, options and advanced options apart, in Korean too, so the few options most people need come first.
- Options few people need are no longer shown, but still work for existing scripts: `--refresh` and `--no-refresh` of `search` (auto refresh and `local-rag index` cover them), `models --recommend` (same as `local-rag recommend`), `--debug`, `install --here` and `update --branch` (development), `install --no-vscode` (old name of `--no-auto-approve`), the `prepare` and `copy-to` commands (the two parts of `pack`), and the `--yes` that `update` and `move` no longer need.
- The command reference marks what is required (`<...>`) and optional (`[...]`) and lists the advanced options per command.

## 4.2.0 - 2026-12-02

Fewer options to type inside a project.

- `local-rag search "question"` without `--name` or `--all` searches the current project's collections: those in its `local-rag.json`, or those whose folder is inside the project. Before, it stopped with an error.
- `--name` also takes a collection's folder name in the project (`--name wiki` for `memo1-wiki-3f9a`).
- `local-rag index` alone, in a project, makes its collections ready (with `local-rag.json`, as `sync` does) or refreshes the collections whose folder is inside it.

## 4.1.2 - 2026-12-01

- Installing from an offline bundle with `--recommended` recommends only among the models in the bundle, since others cannot be downloaded on a company network.
- The skill handles "prepare an offline bundle" requests from any project, choosing models for the company PC.
- README: the company-network guide shows what to ask the AI tool at each step, next to the commands.

## 4.1.1 - 2026-12-01

- A project folder where `local-rag.json` cannot be written (read-only, blocked by security software) no longer fails `index`, `move` or `sync`: the collection is ready and one line says the file was not updated.
- `local-rag sync` no longer rebuilds a collection whose entry has no `"model"` when this PC's default model differs; the default is used only to create it.

## 4.1.0 - 2026-12-01

Projects carry their collections as a small `local-rag.json`, so a teammate, a server or a fresh clone gets the same collections without copying indexes.

- `local-rag index` writes the collection into `local-rag.json` at the project root (id, name, folder relative to the project, description, model, indexing options). `--no-project-file` leaves it alone.
- `local-rag sync` makes the collections in `local-rag.json` on this PC: it creates missing ones with the same name and model (downloading the model), connects a collection to a project cloned again at another path without embedding again, rebuilds it when the model changed, and picks up changed files. `--plan` only shows what it would do.
- Each collection has an id that survives renames, moves and model changes. `local-rag list --json` shows it.
- `local-rag index <folder>` on a folder listed in `local-rag.json` uses its name and model, and reconnects the collection when the project was cloned again.
- Searching a collection that is missing but listed in the project's `local-rag.json` suggests `local-rag sync`.
- The offline bundle guide says how to update or add models later. README: a clearer guide for company networks without internet.

## 4.0.1 - 2026-12-01

- `--help` describes every command and every option (in Korean too). The `--yes` that `update` and `move` no longer need is hidden from it.

## 4.0.0 - 2026-12-01

Commands run when you type them: typing the command is the decision. `local-rag update` and `local-rag move` used to show only a plan without `--yes`, so this is a major version.

- `local-rag update` and `local-rag move` run right away. `--plan` shows what they would do without changing anything, and `--yes` is still accepted.
- `local-rag remove` and `local-rag uninstall`, which delete things, ask `[y/N]` in a terminal. `--yes` skips the question; `--plan`, or running without a terminal (AI tools), shows only what would be removed.

## 3.1.0 - 2026-12-01

- `local-rag update` shows the installed and the latest version (for example `3.0.0 -> 3.1.0`) and does nothing when the latest version is already installed (`--force` installs it again).
- `local-rag check` shows the installed version in its first line.
- Each version is published as a GitHub release (`v3.1.0`) with its notes from this file.

## 3.0.0 - 2026-11-30

First release of local-rag, the successor of the github-copilot-local-rag kit (versions 2.x, the `rag` command).

- One command, `local-rag`, installed into `~/.local-rag`: questions in a terminal, flags for a one-step install, and a plan for AI tools (`--plan`, `--json`, `--recommended`). Install scripts find a suitable Python or download a portable one.
- Takes over the older kit on the same PC: its command, skill and auto-approve rules are replaced, its collections and model choice are copied.
- Model recommendation for the PC with rough hardware needs; 14 embedding models with measured quality in Korean and English (`local-rag models`, `local-rag recommend`, `local-rag eval`).
- Documents: Markdown, text, Word, PowerPoint, Excel, Hangul (HWPX), HTML and PDF.
- MCP server for apps that cannot run commands, embedding through OpenAI-compatible servers, a small Python API, and messages in English and Korean.
