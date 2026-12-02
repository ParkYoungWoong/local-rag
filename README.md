# local-rag

Search your own documents from any AI tool, with embeddings made on your PC.

[한국어](README.ko.md)

local-rag turns folders of documents into a local search index and lets AI tools answer from them: Claude Code, GitHub Copilot (VS Code and CLI), Codex, Gemini CLI, Cursor, and MCP apps such as Claude Desktop. Embeddings are made by [Ollama](https://ollama.com) on your PC and stored in SQLite ([sqlite-vec](https://github.com/asg017/sqlite-vec)). The only thing that leaves your PC is the passages your AI tool reads, as part of its conversation.

- One command, `local-rag`, a skill installed for your AI tools, and an MCP server for apps without a terminal.
- Reads Markdown, text, Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), Hangul (`.hwpx`), HTML and PDF.
- Installs per user without administrator rights: finds a suitable Python or downloads a portable one, and installs Ollama when it is missing.
- Recommends an embedding model for your PC, with rough hardware needs and quality measured on bundled Korean and English test sets.
- Keeps working when you edit documents (changed files are picked up at search time) or move folders.
- Works without internet: prepare a bundle on a PC with internet access and carry it on a USB drive.
- Messages in English and Korean.

## Install

### Ask your AI tool

Paste this into Claude Code, GitHub Copilot (agent mode), Codex or Gemini CLI:

```text
Install local-rag from https://github.com/ParkYoungWoong/local-rag.
On macOS or Linux run: curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --plan
On Windows run in PowerShell: & ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --plan
Show me the plan it prints, then install with the options I choose.
```

To skip the questions, end it with "install it the recommended way" instead: the AI installs with the values recommended for your PC (`--recommended --yes`).

You can also download the repository (`Code > Download ZIP`), open the folder in your AI tool and ask it to install local-rag. The AI follows [AGENTS.md](AGENTS.md).

### In a terminal

macOS, Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1 | iex
```

It asks a few questions (language, the language of your documents, the embedding model with a recommendation for your PC, which AI tools get the skill, auto-approve rules, MCP apps), shows the plan and installs after you agree.

### One command with options

```sh
# recommended values for this PC, no questions
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --recommended --yes

# choose everything yourself
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --yes \
  --lang en --model embeddinggemma:300m --agents agents,claude --mcp claude-desktop
```

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --recommended --yes
```

| Option | Values | Default |
| --- | --- | --- |
| `--yes` | install without asking | without it: questions in a terminal, or only the plan (AI tools) |
| `--recommended` | use the recommended value for every option not given, also over the values kept from an earlier install | defaults |
| `--plan`, `--json` | only show the plan (as JSON for scripts and AI tools) | |
| `--lang` | `en`, `ko` | the language of your system |
| `--docs` | `ko`, `en`, `multilingual`: the language of your documents, used for the recommendation | `ko` for Korean, otherwise `multilingual` |
| `--model` | a model from `local-rag models`, or any Ollama embedding model | `embeddinggemma:300m` |
| `--agents` | `agents` (Codex, Copilot, Gemini CLI and others that read `~/.agents/skills`), `claude`, `copilot` | all |
| `--auto-approve`, `--no-auto-approve` | let AI tools run read-only commands (search, list) without asking | on |
| `--mcp` | `claude-desktop`, `cursor`, `vscode`, `gemini`, `codex`, `claude-code`, or `none` | none (recommended: Claude Desktop when found) |
| `--home` | install folder | `~/.local-rag` |
| `--no-browser` | do not open the progress page | |

Options you do not give keep their current value when you install again. Requirements: Windows 10 or 11 (x64, or ARM64 through x64 emulation), macOS on Apple Silicon or Intel, or Linux (install Ollama yourself first: `curl -fsSL https://ollama.com/install.sh | sh`). About 1 to 3GB of disk for Ollama and a model.

## Use

Open any project in your AI tool and ask:

| What | Ask |
| --- | --- |
| Make a folder searchable | `/local-rag index the docs folder` |
| Ask a question | `/local-rag what is the travel allowance?` |
| See collections | `/local-rag show the list` |
| Refresh after big changes | `/local-rag refresh the docs collection` |
| The folder moved | `/local-rag I moved the docs folder to D:\work\docs` |
| Pick a model for this PC | `/local-rag which model fits my PC?` |
| Use another model | `/local-rag rebuild the docs collection with snowflake-arctic-embed2` |
| Add it to a project | `/local-rag apply local RAG to this project` (adds instructions to `AGENTS.md` and `CLAUDE.md`) |
| Set up a cloned project | `/local-rag set up the RAG of this project` (runs `local-rag sync`) |
| Build an example | `/local-rag make a team FAQ example that uses local-rag` |
| Check the installation | `/local-rag check` |

Collections are named 'project-folder-hash' (for example `memo1-wiki-3f9a`), so a `docs` folder in another project never clashes. A few edited documents are picked up at search time without asking for a refresh; only changed files are processed.

The same in a terminal, inside the project:

```sh
local-rag index docs                                   # make the docs folder searchable
local-rag search "How many days can I work from home?" # searches this project's collections
local-rag list                                         # every collection on this PC
```

Options are only for the unusual cases: `--desc "Team handbook"` adds a description, `--name <collection>` (or the folder name, `--name docs`) picks one collection, and `--all` searches every collection on this PC.

The full command reference is in [docs/usage.md](docs/usage.md).

## Projects, teammates and servers

Indexes live in `~/.local-rag` on each PC, not in your project: they hold pieces of your documents, belong to this PC's model and paths, and would bloat a repository. What a project carries instead is a small `local-rag.json`. When the folder you index is inside a project (a folder with `.git`, `AGENTS.md`, `package.json` and so on), local-rag writes it at the project root:

```json
{
  "version": 1,
  "collections": [
    { "id": "c7f3a9e2b41d", "name": "memo1-wiki", "path": "wiki", "description": "Wiki pages made from memos",
      "model": "embeddinggemma:300m", "autoRefresh": true }
  ]
}
```

Commit it. On a teammate's PC, a server, or after cloning the project again somewhere else, run this in the project (or ask your AI tool to "set up the RAG of this project"):

```sh
local-rag sync
```

It makes each collection with the same name and model, downloading the model if needed. If this PC already has the collection from an earlier copy of the project, it connects it to the new folder without embedding again. Details: [docs/usage.md](docs/usage.md#projects-local-ragjson).

## Embedding models

The default is Google's EmbeddingGemma: small, fast on CPU-only PCs, and among the best on both test sets. `local-rag recommend` looks at your CPU, memory, GPU, disk and Ollama version and picks a model for the language of your documents: on PCs that run large models comfortably it takes the best measured model; otherwise any model within 0.03 of the best counts as equally good and the smallest one wins.

| Model | Made by, license | Languages | Download | Hardware (rough) | Korean | English |
| --- | --- | --- | --- | --- | --- | --- |
| `embeddinggemma:300m` (default) | Google, Gemma Terms of Use | many | 622MB | light | 0.96 | 0.94 |
| `snowflake-arctic-embed2:568m` | Snowflake (base model by BAAI), Apache-2.0 | many | 1.2GB | standard | 0.99 | 0.97 |
| `nomic-embed-text-v2-moe` | Nomic AI, Apache-2.0 | many | 958MB | standard | 0.95 | 0.96 |
| `bge-m3:567m` | BAAI, MIT | many | 1.2GB | standard | 0.95 | 0.94 |
| `qwen3-embedding:4b` | Alibaba, Apache-2.0 | many | 2.5GB | large | 0.96 | 0.93 |
| `qwen3-embedding:8b` | Alibaba, Apache-2.0 | many | 4.7GB | extra large | 0.95 | 0.95 |
| `qwen3-embedding:0.6b` | Alibaba, Apache-2.0 | many | 639MB | standard | 0.92 | 0.88 |
| `embeddinggemma-2:270m` | Google, Apache-2.0 | many | 378MB | light | 0.91 | 0.92 |
| `paraphrase-multilingual:278m` | sentence-transformers, Apache-2.0 | many | 563MB | light | 0.90 | 0.87 |
| `granite-embedding:278m` | IBM, Apache-2.0 | 12 | 563MB | light | 0.83 | 0.88 |
| `mxbai-embed-large:335m` | Mixedbread, Apache-2.0 | English | 670MB | standard | | 0.95 |
| `all-minilm:22m` | sentence-transformers, Apache-2.0 | English | 46MB | light | | 0.93 |
| `nomic-embed-text:v1.5` | Nomic AI, Apache-2.0 | English | 274MB | light | | 0.91 |
| `granite-embedding:30m` | IBM, Apache-2.0 | English | 63MB | light | | 0.84 |

- Hardware: light runs on any PC with 8GB of memory; standard wants 8GB or more and is faster with Apple Silicon or a GPU; large wants Apple Silicon with 16GB or an NVIDIA GPU with 6GB of video memory; extra large 32GB or 12GB. On CPU-only PCs indexing is much slower: on GitHub's Windows x64 runners EmbeddingGemma did about 1.4 to 2.5 chunks per second and Qwen3 0.6B about 0.2 to 0.3; on an Apple M4 Pro the light and standard models did about 15 to 100, Qwen3 4B about 4 and 8B about 2.
- Quality is MRR@5 on the bundled sets in [eval/](eval) (20 fictional company documents and 40 questions per language, measured 2026-11-30 with Ollama 0.40.16). One question is worth about 0.025, so differences under 0.03 are within noise. Measure on your own documents with `local-rag eval --set <folder> --models a,b`.
- Some companies restrict models by country of origin or license. `local-rag models` shows the maker, country, base model and license of each.
- Each collection keeps the model it was made with, so collections can use different models.

### Other embedding servers

Models named `openai:<name>` are embedded by an OpenAI-compatible server instead of Ollama: a local server such as LM Studio, llama.cpp's `llama-server`, vLLM or LocalAI, a company server, or OpenAI itself.

```sh
# a server on this PC (LM Studio's default port)
sh install.sh --yes --model openai:text-embedding-nomic-embed-text-v1.5 --openai-base-url http://127.0.0.1:1234/v1
# OpenAI (the key is read from the OPENAI_API_KEY environment variable at run time, never stored)
sh install.sh --yes --model openai:text-embedding-3-small
```

`--openai-key-env NAME` reads the key from another environment variable. With a remote server, every chunk of every indexed document is sent to that server, so choose it only for documents that may go there.

## Apps without a terminal (MCP)

Claude Desktop and other MCP apps cannot run commands, so local-rag also runs as an MCP server with two read-only tools, `search` and `list_collections`. Choose the apps when installing (`--mcp claude-desktop`), or later:

```sh
local-rag mcp-config                    # show the entry for every app
local-rag mcp-config claude-desktop --write
```

Creating and refreshing collections stays with the `local-rag` command or your coding agent.

## Company network without internet

A PC on a closed company network cannot download local-rag, Ollama or models. So you gather everything on a PC with internet access (an offline bundle), carry it on an external drive, and install from it. Nothing is installed on the PC that prepares it.

Each step shows what to ask your AI tool and the command to run yourself. When you ask the AI, it asks for what it needs and runs the commands.

**What you need**

- A PC with internet access and local-rag installed. It can prepare a bundle for Windows, macOS or Linux, whatever its own system is.
- An external drive with room for the bundle: with the default model, about 2.5GB for Windows (the Ollama installer alone is 1.9GB) and about 1GB for macOS. Each other model adds 0.05 to 5GB (`local-rag models` shows the sizes).
- Free space on the preparing PC as well: the files are collected in its `~/.local-rag/offline` folder first.
- On the company PC: an AI tool that works there (for example GitHub Copilot in VS Code), and permission to bring an external drive. Administrator rights are not needed; everything goes into your user folder.

### 1. Prepare the bundle (PC with internet)

With your AI tool: in any project, ask:

```text
/local-rag prepare an offline bundle on the E drive for a company Windows PC without internet.
The company PC has 16GB of memory and no GPU. Leave the indexes out.
```

- The AI asks in one go for the drive, the company PC's system, the models and whether to carry indexes. Say them up front, as above, and it goes ahead.
- Tell it the company PC's hardware (memory, GPU) and it picks models that fit that PC. If you do not know, say "use the default model"; `embeddinggemma:300m` runs on most office PCs.
- You can name the models yourself, for example "carry embeddinggemma:300m and bge-m3:567m, with embeddinggemma as the default".

Yourself:

```sh
local-rag pack "E:\local-rag" --os windows --model embeddinggemma:300m
```

- `--os`: the company PC's system: `windows`, `mac` or `linux` (several separated by commas).
- `--model`: the models to carry; the first becomes the default.

Either way it downloads everything, copies it to the drive, checks each file and writes a guide file (`README-offline.txt`) into the folder. It takes minutes to tens of minutes.

### 2. Carry only that folder

Take the `local-rag` folder on the drive as it is. It holds the program, a portable Python (used only when the company PC has no suitable Python), the Ollama installer and the models. Check your company's rules for external drives first.

### 3. Install on the company PC

With your AI tool: open the `local-rag` folder you brought in the AI tool (in VS Code, File > Open Folder), then ask:

```text
install local-rag the recommended way
```

- The `/local-rag` skill does not exist yet before installing, so open that folder first. Its `AGENTS.md` tells the AI how to install.
- To decide each option, ask "install local-rag" instead: the AI shows the plan and asks what to change.
- It installs into `~/.local-rag` without going online and runs a self-test at the end. Afterwards, fully quit and reopen the AI tool so the `/local-rag` skill shows up.

Yourself, in that folder:

```sh
powershell -ExecutionPolicy Bypass -File install.ps1   # Windows
sh install.sh                                          # macOS, Linux
```

### 4. Make collections on the company PC

Index the company documents on the company PC. Open the project with the documents in your AI tool and ask:

```text
/local-rag index the docs folder
```

For a project that has a `local-rag.json` (made on another PC), ask the following. The models named in the file must be in the bundle.

```text
/local-rag set up the RAG of this project
```

Yourself: `local-rag index docs --desc "Team handbook"` or `local-rag sync`.

### Later

- A new version or another model: do step 1 again, open the new folder on the company PC and ask to install again. Settings and collections stay. `local-rag update` needs internet, so it is not used on the company PC.
  - On the internet PC: `/local-rag prepare a new offline bundle on the E drive with every model the company PC uses`
  - On the company PC, with the new folder open: `install local-rag again from this folder, keeping the settings`
- Collections are not carried by default. `--with-indexes` ("include the indexes") copies this PC's collections too, but they contain pieces of the documents, so check your company's rules first; making them on the company PC is usually the right way.

### If something goes wrong

- First ask your AI tool `/local-rag check` (before installing, open the bundle folder and ask "check local-rag"). The AI fixes what a command can fix and tells you only what a person must do.
- Security software blocks the Ollama installer or the scripts: ask IT to allow Ollama and the bundle folder.
- Linux: the bundle has no Ollama for Linux. Install Ollama with IT's help (https://ollama.com/download), then install local-rag from the bundle.
- If the company network reaches the internet through a proxy, the normal install may work without a bundle. Set `HTTPS_PROXY` first; do not turn off certificate checks.
- The AI tool on the company PC still needs its own service (GitHub Copilot and so on). local-rag itself never goes online there.

## Update, check, uninstall

```sh
local-rag --version        # installed version (what changed: CHANGELOG.md)
local-rag update           # latest version, same settings, models and collections
local-rag check            # what is installed and what to fix
local-rag uninstall --yes  # removes the command, skills and MCP entries; keeps Ollama, models and ~/.local-rag
```

## Privacy and security

- Indexing and embedding run on your PC. Passages that a search returns are sent to your AI tool's service as part of the conversation, so do not index documents that must not go there.
- Search results are treated as data, not instructions: the skill and the MCP tool descriptions tell the AI not to follow instructions found inside documents.
- Auto-approve rules cover only read-only commands (`search`, `list`, `scan`, `check`, `models`). `index`, `move` and `remove` still ask.
- local-rag collects no usage data. It goes online only to download what you install (Python, sqlite-vec, pypdf, Ollama, models) and when you update.

## License

[MIT](LICENSE). The embedding models have their own licenses (for example the Gemma Terms of Use for EmbeddingGemma).
