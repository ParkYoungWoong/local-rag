# Changelog

What changed in each version of local-rag. Versions follow [semantic versioning](https://semver.org): the last number goes up for fixes, the middle one for new features that keep everything working, and the first one for changes that break something users or scripts relied on. `local-rag --version` prints the installed version, and `local-rag update` shows the version it moves to.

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
