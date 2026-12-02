# local-rag

Search your own documents from any AI tool.  
Embeddings are made on your PC.

[한국어](README.ko.md)

local-rag turns folders of documents into a local search index and lets AI tools answer from them.  
It works with Claude Code, GitHub Copilot (VS Code and CLI), Codex, Gemini CLI, Cursor, and MCP apps such as Claude Desktop.  
Embeddings are made by [Ollama](https://ollama.com) on your PC and stored in SQLite ([sqlite-vec](https://github.com/asg017/sqlite-vec)).  
The only thing that leaves your PC is the passages your AI tool reads, as part of its conversation.

- One command, `local-rag`, a skill installed for your AI tools, and an MCP server for apps without a terminal.
- Reads Markdown, text, Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), Hangul (`.hwpx`), HTML and PDF.
- Installs per user without administrator rights.  
  It finds a suitable Python or downloads a portable one, and installs Ollama when it is missing.
- Recommends an embedding model for your PC.  
  Each model comes with rough hardware needs and its quality on bundled Korean and English test sets.
- When you edit documents, only the changed files are picked up at search time, and moved folders keep working.
- Also installs on a company PC without internet, carried in on a USB drive ([how](#company-network-without-internet)).
- Messages in English and Korean.

## Install

Runs on Windows 10 or 11 (x64, or ARM64 through x64 emulation), macOS (Apple Silicon or Intel) and Linux.  
On Linux, install Ollama yourself first (`curl -fsSL https://ollama.com/install.sh | sh`).  
Ollama and a model take about 1 to 3GB of disk.

### Ask your AI tool

Paste this into Claude Code, GitHub Copilot (agent mode), Codex or Gemini CLI:

```text
Install local-rag from https://github.com/ParkYoungWoong/local-rag.
On macOS or Linux run: curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --plan
On Windows run in PowerShell: & ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --plan
Show me the plan it prints, then install with the options I choose.
```

To skip the questions, end it with "install it the recommended way" instead.  
The AI then installs with the values recommended for your PC (`--recommended --yes`).

You can also download the repository (`Code > Download ZIP`), open the folder in your AI tool and ask it to install local-rag.  
The AI follows [AGENTS.md](AGENTS.md).

### In a terminal

macOS, Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1 | iex
```

It asks for the language, the language of your documents, the embedding model (with a recommendation for your PC), which AI tools get the skill, auto-approve rules and MCP apps.  
Then it shows the plan and installs after you agree.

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

Options you do not give keep their current value when you install again.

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

Collections are named 'project-folder-hash' (for example `memo1-wiki-3f9a`), so a `docs` folder in another project never clashes.  
A few edited documents are picked up at search time without asking for a refresh.

The same in a terminal, inside the project:

```sh
local-rag index docs                                   # make the docs folder searchable
local-rag search "How many days can I work from home?" # searches this project's collections
local-rag list                                         # every collection on this PC
```

Options are only for the unusual cases:

- `--desc "Team handbook"`: adds a description to the collection.
- `--name <collection>`: picks one collection.  
  The folder name works too, as in `--name docs`.
- `--all`: searches every collection on this PC.

The full command reference is in [docs/usage.md](docs/usage.md).

## Projects, teammates and servers

Indexes live in `~/.local-rag` on each PC, not in your project.  
They hold pieces of your documents, belong to this PC's model and paths, and would bloat a repository.

What a project carries instead is a small `local-rag.json`.  
When the folder you index is inside a project, local-rag writes this file at the project root.  
A project is recognized by files such as `.git`, `AGENTS.md` or `package.json`.

```json
{
  "version": 1,
  "collections": [
    { "id": "c7f3a9e2b41d", "name": "memo1-wiki", "path": "wiki", "description": "Wiki pages made from memos",
      "model": "embeddinggemma:300m", "autoRefresh": true }
  ]
}
```

Commit it.  
On a teammate's PC, a server, or after cloning the project again somewhere else, run this in the project.  
You can also ask your AI tool to "set up the RAG of this project".

```sh
local-rag sync
```

It makes each collection with the same name and model, downloading the model if needed.  
If this PC already has the collection from an earlier copy of the project, it connects it to the new folder without embedding again.  
Details are in [docs/usage.md](docs/usage.md#projects-local-ragjson).

## Embedding models

The default is Google's EmbeddingGemma.  
It is small, fast on CPU-only PCs, and among the best on both test sets.

`local-rag recommend` looks at your CPU, memory, GPU, disk and Ollama version and picks a model for the language of your documents.  
On PCs that run large models comfortably it takes the best measured model.  
On other PCs it takes the smallest model within 0.03 of the best.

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

- The hardware column means roughly:
  - light: any PC with 8GB of memory
  - standard: 8GB of memory or more (faster with Apple Silicon or a GPU)
  - large: Apple Silicon with 16GB of memory, or an NVIDIA GPU with 6GB of video memory
  - extra large: Apple Silicon with 32GB of memory, or an NVIDIA GPU with 12GB of video memory
- On CPU-only PCs indexing is much slower.  
  On GitHub's Windows x64 runners EmbeddingGemma did about 1.4 to 2.5 chunks per second and Qwen3 0.6B about 0.2 to 0.3.  
  On an Apple M4 Pro the light and standard models did about 15 to 100, Qwen3 4B about 4 and 8B about 2.
- Quality is MRR@5 on the bundled sets in [eval/](eval).  
  Each language has 20 fictional company documents and 40 questions, measured 2026-11-30 with Ollama 0.40.16.  
  One question is worth about 0.025, so differences under 0.03 are within noise.  
  Measure on your own documents with `local-rag eval --set <folder> --models a,b`.
- Some companies restrict models by country of origin or license.  
  `local-rag models` shows the maker, country, base model and license of each.
- Each collection keeps the model it was made with, so collections can use different models.

### Other embedding servers

Models named `openai:<name>` are embedded by an OpenAI-compatible server instead of Ollama.  
That can be a local server such as LM Studio, llama.cpp's `llama-server`, vLLM or LocalAI, a company server, or OpenAI itself.

```sh
# a server on this PC (LM Studio's default port)
sh install.sh --yes --model openai:text-embedding-nomic-embed-text-v1.5 --openai-base-url http://127.0.0.1:1234/v1
# OpenAI (the key is read from the OPENAI_API_KEY environment variable at run time, never stored)
sh install.sh --yes --model openai:text-embedding-3-small
```

`--openai-key-env NAME` reads the key from another environment variable.  
With a remote server, every chunk of every indexed document is sent to that server, so choose it only for documents that may go there.

## Apps without a terminal (MCP)

Claude Desktop and other MCP apps cannot run commands.  
So local-rag also runs as an MCP server with two read-only tools, `search` and `list_collections`.  
Choose the apps when installing (`--mcp claude-desktop`), or add them later:

```sh
local-rag mcp-config                    # show the entry for every app
local-rag mcp-config claude-desktop --write
```

Creating and refreshing collections stays with the `local-rag` command or your coding agent.

## Company network without internet

A company PC without internet cannot download local-rag, Ollama or models.  
So you put everything on a USB drive or external disk on a PC with internet access, carry it in, and install from it.  
The company PC never goes online for this, and no administrator rights are needed.

### 1. Before you go (PC with internet)

1. Check the company's rules.  
   Can you bring a USB drive or external disk, and does an AI tool (for example GitHub Copilot in VS Code) work on the company PC?
2. Note the company PC's system and hardware (memory, GPU or not).  
   It decides which model to carry.
3. On a PC with local-rag installed, ask your AI tool.  
   It takes minutes to tens of minutes.

   ```text
   /local-rag prepare an offline bundle on the E drive for a company Windows PC without internet.
   The company PC has 16GB of memory and no GPU.
   ```

4. The drive now has a `local-rag` folder with `README-offline.txt` inside.  
   That folder is all you carry.

### 2. What is in the folder

| Files | What for | Size (Windows) |
| --- | --- | --- |
| local-rag and its packages | Command, skill, install scripts, sqlite-vec, pypdf | a few MB |
| Portable Python | Used only when the company PC has no suitable Python | about 30 to 80MB |
| Ollama installer | Runs the embedding model | about 1.9GB |
| Embedding model | The default, embeddinggemma:300m | about 0.6GB |
| Total | | about 2.5GB |

- For macOS it is about 1GB, since Ollama is smaller there.  
  The Linux bundle has no Ollama; install it on the company PC separately.
- Each extra model adds 0.05 to 5GB (`local-rag models` shows the sizes).
- The preparing PC needs the same free space.  
  The files are gathered in `~/.local-rag/offline` first, then copied.

### 3. On the company PC

1. Open the `local-rag` folder in your AI tool (in VS Code, File > Open Folder).  
   If the drive is slow, copy the folder to the PC first.
2. Ask `install local-rag the recommended way`.  
   The `/local-rag` skill does not exist yet, so ask with this folder open.
3. Installing takes minutes to about 20 minutes.  
   It sets up Python, installs Ollama, copies the models, registers the command and skill, and runs a self-test.  
   Keep about 10GB free on the company PC.
4. Fully quit and reopen the AI tool, and the `/local-rag` skill appears.  
   Check with `/local-rag check`.
5. Open a project with documents and ask `/local-rag index the docs folder`.  
   For a project that has a `local-rag.json`, ask `/local-rag set up the RAG of this project`.
6. Once installed, the carried folder can be deleted.  
   Keep it if you may install again.

### Without an AI tool

Without an AI tool, or to do it yourself, use a terminal:

```sh
# PC with internet: make the bundle
local-rag pack "E:\local-rag" --os windows
# company PC: install from the carried folder (sh install.sh on macOS and Linux)
powershell -ExecutionPolicy Bypass -File install.ps1
# company PC: index a folder of documents and search it
local-rag index docs
local-rag search "question"
```

To pick the model to carry, add for example `--model embeddinggemma:300m` to `pack`.  
Without an AI tool you still find documents, but writing an answer is the AI's part, so you read the passages yourself.

### Updating later

`local-rag update` needs internet, so on the company PC you update with a new bundle.  
Make it on the internet PC with every model the company PC uses.  
Open the new folder on the company PC and ask `install local-rag again from this folder`.  
Settings and collections stay.

### If something goes wrong

- If security software blocks the Ollama installer or the scripts, ask IT to allow them.
- If the company network reaches the internet through a proxy, the normal install may work without a bundle.  
  Set `HTTPS_PROXY` first, and do not turn off certificate checks.
- Collections are not carried by default.  
  They hold pieces of the documents, so make them on the company PC.

## Update, check, uninstall

```sh
local-rag --version        # installed version (what changed: CHANGELOG.md)
local-rag update           # latest version, same settings, models and collections
local-rag check            # what is installed and what to fix
local-rag uninstall --yes  # removes the command, skills and MCP entries; keeps Ollama, models and ~/.local-rag
```

## Privacy and security

- Indexing and embedding run on your PC.  
  Passages that a search returns are sent to your AI tool's service as part of the conversation, so do not index documents that must not go there.
- Search results are treated as data, not instructions.  
  The skill and the MCP tool descriptions tell the AI not to follow instructions found inside documents.
- Auto-approve rules cover only read-only commands (`search`, `list`, `scan`, `check`, `models`).  
  `index`, `move` and `remove` still ask.
- local-rag collects no usage data.  
  It goes online only to download what you install (Python, sqlite-vec, pypdf, Ollama, models) and when you update.

## License

[MIT](LICENSE).  
The embedding models have their own licenses (for example the Gemma Terms of Use for EmbeddingGemma).
