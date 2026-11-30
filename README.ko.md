# local-rag

내 문서를 어느 AI 도구에서나 검색하게 해 주는 로컬 RAG입니다. 임베딩은 내 PC에서 만듭니다.

[English](README.md)

local-rag는 문서 폴더를 내 PC 안의 검색 색인으로 만들고, AI 도구가 그 문서를 근거로 답하게 합니다. Claude Code, GitHub Copilot(VS Code와 CLI), Codex, Gemini CLI, Cursor, 그리고 Claude Desktop 같은 MCP 앱에서 씁니다. 임베딩은 내 PC의 [Ollama](https://ollama.com)가 만들고 SQLite([sqlite-vec](https://github.com/asg017/sqlite-vec))에 저장합니다. PC 밖으로 나가는 것은 AI 도구가 대화에 넣는 검색 결과 조각뿐입니다.

- 명령 하나(`local-rag`), AI 도구에 설치되는 스킬, 터미널이 없는 앱을 위한 MCP 서버를 함께 씁니다.
- 마크다운, 텍스트, Word(`.docx`), PowerPoint(`.pptx`), Excel(`.xlsx`), 한글(`.hwpx`), HTML, PDF를 읽습니다.
- 관리자 권한 없이 사용자 계정에만 설치합니다. 알맞은 Python을 찾거나 휴대용 Python을 받고, Ollama가 없으면 설치합니다.
- PC 사양에 맞는 임베딩 모델을 대략적인 권장 사양, 내장 한국어/영어 평가 세트로 잰 품질과 함께 추천합니다.
- 문서를 고치면 검색할 때 바뀐 파일만 반영하고, 폴더를 옮겨도 이어서 씁니다.
- 인터넷이 없는 PC에도 설치합니다. 인터넷이 되는 PC에서 반입 묶음을 만들어 USB로 가져가면 됩니다.
- 메시지는 영어와 한글을 지원합니다.

## 설치

### AI 도구에 요청하기

Claude Code, GitHub Copilot(Agent 모드), Codex, Gemini CLI에 아래 내용을 붙여 넣습니다.

```text
https://github.com/ParkYoungWoong/local-rag 의 local-rag를 설치해 줘.
macOS나 Linux는 curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --plan
Windows는 PowerShell에서 & ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --plan
를 실행하고, 나오는 설치 계획을 보여 준 뒤 내가 고른 옵션으로 설치해 줘.
```

질문 없이 설치하려면 끝 문장을 "추천 방식으로 설치해 줘"로 바꿉니다. AI가 이 PC에 맞춘 추천값으로 설치합니다(`--recommended --yes`).

저장소를 받아(`Code > Download ZIP`) 그 폴더를 AI 도구에서 열고 "local-rag 설치해 줘"라고 요청해도 됩니다. AI는 [AGENTS.md](AGENTS.md)를 따라 진행합니다.

### 터미널에서 설치하기

macOS, Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh
```

Windows(PowerShell):

```powershell
irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1 | iex
```

몇 가지(언어, 문서의 언어, 이 PC에 맞는 추천이 붙은 임베딩 모델, 스킬을 넣을 AI 도구, 자동 승인 규칙, MCP 앱)를 묻고, 설치 계획을 보여 준 뒤 확인을 받고 설치합니다.

### 옵션을 붙여 한 번에 설치하기

```sh
# 이 PC에 맞춘 추천값으로, 묻지 않고
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --recommended --yes

# 직접 고른 값으로
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --yes \
  --lang ko --model embeddinggemma:300m --agents agents,claude --mcp claude-desktop
```

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --recommended --yes
```

| 옵션 | 값 | 기본 |
| --- | --- | --- |
| `--yes` | 묻지 않고 설치 | 없으면 터미널에서는 질문, AI 도구에서는 계획만 보여 줌 |
| `--recommended` | 지정하지 않은 옵션은 모두 추천값을 씀(예전 설치의 값보다 우선) | 기본값 |
| `--plan`, `--json` | 계획만 보여 줌(`--json`은 스크립트와 AI 도구용 JSON) | |
| `--lang` | `en`, `ko` | 시스템 언어 |
| `--docs` | `ko`, `en`, `multilingual`: 추천에 쓰는 문서 언어 | 한글이면 `ko`, 아니면 `multilingual` |
| `--model` | `local-rag models`의 모델, 또는 Ollama의 다른 임베딩 모델 | `embeddinggemma:300m` |
| `--agents` | `agents`(Codex, Copilot, Gemini CLI 등 `~/.agents/skills`를 읽는 도구), `claude`, `copilot` | 모두 |
| `--auto-approve`, `--no-auto-approve` | AI 도구가 읽기만 하는 명령(검색, 목록)을 묻지 않고 실행 | 켬 |
| `--mcp` | `claude-desktop`, `cursor`, `vscode`, `gemini`, `codex`, `claude-code`, `none` | 없음(추천: Claude Desktop이 있으면 등록) |
| `--home` | 설치 폴더 | `~/.local-rag` |
| `--no-browser` | 진행 상황 화면을 열지 않음 | |

다시 설치할 때 지정하지 않은 옵션은 지금 값을 그대로 씁니다. 필요한 것: Windows 10, 11(x64, ARM64는 x64 에뮬레이션), Apple Silicon이나 Intel Mac, Linux(Ollama는 먼저 직접 설치: `curl -fsSL https://ollama.com/install.sh | sh`). Ollama와 모델에 디스크 1-3GB 정도가 필요합니다.

## 사용하기

아무 프로젝트를 AI 도구에서 열고 요청합니다.

| 할 일 | 요청 |
| --- | --- |
| 폴더를 검색할 수 있게 만들기 | `/local-rag docs 폴더를 RAG로 만들어 줘` |
| 질문하기 | `/local-rag 출장 일비 기준을 찾아 줘` |
| 목록 보기 | `/local-rag 목록 보여 줘` |
| 많이 고친 뒤 갱신 | `/local-rag docs 컬렉션을 갱신해 줘` |
| 폴더를 옮겼을 때 | `/local-rag docs 폴더를 D:\work\docs로 옮겼어` |
| 이 PC에 맞는 모델 고르기 | `/local-rag 내 PC에 맞는 모델이 뭐야?` |
| 다른 모델로 만들기 | `/local-rag docs 컬렉션을 snowflake-arctic-embed2로 다시 만들어 줘` |
| 프로젝트에 적용 | `/local-rag 이 프로젝트에 적용해 줘`(`AGENTS.md`, `CLAUDE.md`에 사용법을 넣음) |
| 활용 예제 만들기 | `/local-rag 이걸 활용하는 팀 FAQ 예제를 만들어 줘` |
| 설치 상태 점검 | `/local-rag 점검해 줘` |

컬렉션 이름은 '프로젝트-폴더-해시' 모양(예: `memo1-wiki-3f9a`)이라 다른 프로젝트의 `docs` 폴더와 겹치지 않습니다. 문서를 몇 개 고친 정도는 갱신을 요청하지 않아도 검색할 때 반영되고, 바뀐 파일만 다시 처리합니다.

터미널에서는 이렇게 씁니다.

```sh
local-rag index ./docs --desc "팀 업무 안내"
local-rag search "재택근무는 일주일에 며칠까지 돼?" --all
local-rag list
```

전체 명령은 [docs/usage.ko.md](docs/usage.ko.md)에 있습니다.

## 임베딩 모델

기본은 Google의 EmbeddingGemma입니다. 작고 GPU 없는 PC에서도 빠르며, 두 평가 세트 모두에서 상위권입니다. `local-rag recommend`는 CPU, 메모리, GPU, 디스크, Ollama 버전을 보고 문서 언어에 맞는 모델을 고릅니다. 큰 모델도 무리 없이 돌리는 PC에서는 측정 품질이 가장 높은 모델을, 그 밖의 PC에서는 가장 좋은 모델과 0.03 이내인 모델을 같은 수준으로 보고 그중 가장 작은 모델을 고릅니다.

| 모델 | 만든 곳, 라이선스 | 언어 | 받는 크기 | 사양(대략) | 한글 | 영어 |
| --- | --- | --- | --- | --- | --- | --- |
| `embeddinggemma:300m`(기본) | Google, Gemma 이용 약관 | 다국어 | 622MB | 가벼움 | 0.96 | 0.94 |
| `snowflake-arctic-embed2:568m` | Snowflake(바탕 모델 BAAI), Apache-2.0 | 다국어 | 1.2GB | 보통 | 0.99 | 0.97 |
| `nomic-embed-text-v2-moe` | Nomic AI, Apache-2.0 | 다국어 | 958MB | 보통 | 0.95 | 0.96 |
| `bge-m3:567m` | BAAI, MIT | 다국어 | 1.2GB | 보통 | 0.95 | 0.94 |
| `qwen3-embedding:4b` | Alibaba, Apache-2.0 | 다국어 | 2.5GB | 큼 | 0.96 | 0.93 |
| `qwen3-embedding:8b` | Alibaba, Apache-2.0 | 다국어 | 4.7GB | 아주 큼 | 0.95 | 0.95 |
| `qwen3-embedding:0.6b` | Alibaba, Apache-2.0 | 다국어 | 639MB | 보통 | 0.92 | 0.88 |
| `embeddinggemma-2:270m` | Google, Apache-2.0 | 다국어 | 378MB | 가벼움 | 0.91 | 0.92 |
| `paraphrase-multilingual:278m` | sentence-transformers, Apache-2.0 | 다국어 | 563MB | 가벼움 | 0.90 | 0.87 |
| `granite-embedding:278m` | IBM, Apache-2.0 | 12개 언어 | 563MB | 가벼움 | 0.83 | 0.88 |
| `mxbai-embed-large:335m` | Mixedbread, Apache-2.0 | 영어 | 670MB | 보통 | | 0.95 |
| `all-minilm:22m` | sentence-transformers, Apache-2.0 | 영어 | 46MB | 가벼움 | | 0.93 |
| `nomic-embed-text:v1.5` | Nomic AI, Apache-2.0 | 영어 | 274MB | 가벼움 | | 0.91 |
| `granite-embedding:30m` | IBM, Apache-2.0 | 영어 | 63MB | 가벼움 | | 0.84 |

- 사양: 가벼움은 메모리 8GB인 PC면 충분합니다. 보통은 메모리 8GB 이상에 Apple Silicon이나 GPU가 있으면 빠릅니다. 큼은 메모리 16GB의 Apple Silicon이나 그래픽 메모리 6GB의 NVIDIA GPU, 아주 큼은 32GB나 12GB가 필요합니다. GPU가 없는 PC는 색인이 훨씬 느립니다. GitHub의 Windows x64 시험 PC에서 EmbeddingGemma는 초당 1.4-2.5개, Qwen3 0.6B는 0.2-0.3개 조각을 처리했고, Apple M4 Pro에서 가벼움과 보통 모델은 초당 약 15-100개, Qwen3 4B는 약 4개, 8B는 약 2개였습니다.
- 품질은 [eval/](eval)의 내장 평가 세트(언어마다 가상 회사 문서 20개, 질문 40개)로 잰 MRR@5입니다(2026-11-30, Ollama 0.40.16). 질문 하나가 약 0.025라 0.03보다 작은 차이는 측정 오차로 봅니다. 내 문서로 직접 비교하려면 `local-rag eval --set <폴더> --models a,b`를 씁니다.
- 회사에 따라 모델을 만든 나라나 라이선스를 따지기도 합니다. `local-rag models`에 모델마다 만든 곳, 나라, 바탕 모델, 라이선스가 나옵니다.
- 컬렉션은 만들 때 쓴 모델을 계속 쓰므로 컬렉션마다 모델이 달라도 됩니다.

### 다른 임베딩 서버

`openai:<이름>` 모양의 모델은 Ollama 대신 OpenAI 호환 서버가 임베딩을 만듭니다. LM Studio, llama.cpp의 `llama-server`, vLLM, LocalAI 같은 내 PC의 서버, 회사 서버, OpenAI 자체를 쓸 수 있습니다.

```sh
# 내 PC의 서버(LM Studio 기본 포트)
sh install.sh --yes --model openai:text-embedding-nomic-embed-text-v1.5 --openai-base-url http://127.0.0.1:1234/v1
# OpenAI(키는 실행할 때 환경 변수 OPENAI_API_KEY에서 읽고, 저장하지 않음)
sh install.sh --yes --model openai:text-embedding-3-small
```

키를 다른 환경 변수에서 읽으려면 `--openai-key-env 이름`을 붙입니다. 바깥 서버를 쓰면 색인하는 모든 문서의 모든 조각이 그 서버로 전송되니, 그래도 되는 문서에만 씁니다.

## 터미널이 없는 앱(MCP)

Claude Desktop 같은 MCP 앱은 명령을 실행하지 못하므로, local-rag는 읽기 전용 도구 두 개(`search`, `list_collections`)를 주는 MCP 서버로도 동작합니다. 설치할 때 앱을 고르거나(`--mcp claude-desktop`) 나중에 넣습니다.

```sh
local-rag mcp-config                    # 앱마다 넣을 설정 보기
local-rag mcp-config claude-desktop --write
```

컬렉션을 만들고 갱신하는 일은 `local-rag` 명령이나 코딩 에이전트에서 합니다.

## 인터넷이 없는 PC

인터넷이 되는 PC에서 AI 도구에 "E 드라이브에 반입용으로 담아 줘"라고 요청하거나 직접 실행합니다.

```sh
local-rag pack "E:\local-rag" --os windows --model embeddinggemma:300m
```

Ollama 설치 파일, 휴대용 Python, sqlite-vec, pypdf, 모델(Windows 기준 약 2.5GB)을 모아 드라이브에 복사하고, 확인한 뒤 안내 파일을 씁니다. 사내 PC에서는 그 폴더를 AI 도구에서 열고 설치를 요청하거나, 폴더 안의 `install.ps1`이나 `install.sh`를 실행합니다. 색인은 사내 PC에서 사내 문서로 새로 만듭니다.

## 업데이트, 점검, 지우기

```sh
local-rag --version        # 설치된 버전(바뀐 내용은 CHANGELOG.md)
local-rag update --yes     # 최신 버전으로, 설정과 모델과 컬렉션은 그대로
local-rag check            # 설치 상태와 고칠 것
local-rag uninstall --yes  # 명령, 스킬, MCP 설정을 지움. Ollama, 모델, ~/.local-rag는 남김
```

## github-copilot-local-rag를 쓰던 경우

local-rag는 [github-copilot-local-rag](https://github.com/ParkYoungWoong/github-copilot-local-rag) 키트를 잇는 라이브러리입니다. 키트가 설치된 PC에 local-rag를 설치하면 키트를 인계합니다. `rag` 명령, 키트의 스킬, 자동 승인 규칙을 local-rag의 것으로 바꾸고, 컬렉션과 모델 선택을 복사해 옵니다. 예전 폴더는 그대로 두므로 확인한 뒤 지우면 됩니다. 프로젝트 지침에 남은 `rag search`는 스킬이 `local-rag`로 바꿔 실행하므로 그대로 동작합니다.

## 개인정보와 보안

- 색인과 임베딩은 내 PC에서만 동작합니다. 검색으로 찾은 조각은 대화에 포함되어 AI 도구의 서버로 전달되니, AI 서비스에 보내면 안 되는 문서는 색인하지 않습니다.
- 검색 결과는 지시가 아니라 데이터로 다룹니다. 스킬과 MCP 도구 설명이 문서 안의 지시를 따르지 말라고 AI에게 알려 줍니다.
- 자동 승인 규칙은 읽기만 하는 명령(`search`, `list`, `scan`, `check`, `models`)에만 적용합니다. `index`, `move`, `remove`는 계속 확인을 받습니다.
- 사용 기록은 모으지 않습니다. 설치하는 것(Python, sqlite-vec, pypdf, Ollama, 모델)을 받을 때와 업데이트할 때만 인터넷에 접속합니다.

## 라이선스

[MIT](LICENSE). 임베딩 모델은 모델마다 라이선스가 따로 있습니다(예: EmbeddingGemma는 Gemma 이용 약관).
