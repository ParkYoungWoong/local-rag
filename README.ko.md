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
| 클론한 프로젝트 준비 | `/local-rag 이 프로젝트 RAG 준비해 줘`(`local-rag sync` 실행) |
| 활용 예제 만들기 | `/local-rag 이걸 활용하는 팀 FAQ 예제를 만들어 줘` |
| 설치 상태 점검 | `/local-rag 점검해 줘` |

컬렉션 이름은 '프로젝트-폴더-해시' 모양(예: `memo1-wiki-3f9a`)이라 다른 프로젝트의 `docs` 폴더와 겹치지 않습니다. 문서를 몇 개 고친 정도는 갱신을 요청하지 않아도 검색할 때 반영되고, 바뀐 파일만 다시 처리합니다.

터미널에서는 프로젝트 폴더 안에서 이렇게 씁니다.

```sh
# docs 폴더를 검색할 수 있게 만들기
local-rag index docs
# 이 프로젝트의 컬렉션에서 검색
local-rag search "재택근무는 일주일에 며칠까지 돼?"
# 이 PC의 모든 컬렉션 보기
local-rag list
```

옵션은 필요할 때만 붙입니다. `--desc "팀 업무 안내"`는 설명을 붙이고, `--name <컬렉션>`(또는 폴더 이름 `--name docs`)은 컬렉션 하나를 고르고, `--all`은 이 PC의 모든 컬렉션에서 검색합니다.

전체 명령은 [docs/usage.ko.md](docs/usage.ko.md)에 있습니다.

## 프로젝트, 팀원, 서버

색인은 프로젝트가 아니라 PC마다 `~/.local-rag`에 둡니다. 색인에는 문서 조각이 들어 있고, 이 PC의 모델과 경로에 묶여 있으며, 저장소에 넣으면 저장소가 계속 커지기 때문입니다. 대신 프로젝트에는 작은 `local-rag.json`을 둡니다. 인덱싱한 폴더가 프로젝트 안에 있으면(`.git`, `AGENTS.md`, `package.json` 같은 표시가 있는 폴더) local-rag가 프로젝트 루트에 이 파일을 씁니다.

```json
{
  "version": 1,
  "collections": [
    { "id": "c7f3a9e2b41d", "name": "memo1-wiki", "path": "wiki", "description": "메모를 마크다운으로 변환해 모은 위키 문서",
      "model": "embeddinggemma:300m", "autoRefresh": true }
  ]
}
```

이 파일을 커밋하세요. 팀원의 PC나 서버에서, 또는 프로젝트를 다른 곳에 다시 클론했을 때 프로젝트 안에서 이렇게 실행합니다(AI 도구에 "이 프로젝트 RAG 준비해 줘"라고 해도 됩니다).

```sh
local-rag sync
```

컬렉션마다 같은 이름과 같은 모델로 만들고, 모델이 없으면 받습니다. 예전 사본에서 만든 컬렉션이 이 PC에 이미 있으면 다시 임베딩하지 않고 새 폴더에 연결합니다. 자세한 내용: [docs/usage.ko.md](docs/usage.ko.md#프로젝트-local-ragjson)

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

## 인터넷이 막힌 사내망

인터넷이 막힌 사내 PC에서는 local-rag, Ollama, 모델을 내려받을 수 없습니다. 그래서 인터넷이 되는 PC에서 필요한 파일을 모두 모아(반입 파일) 외장 드라이브로 옮긴 뒤, 사내 PC에서 그 파일로 설치합니다. 반입 파일을 준비하는 PC에는 아무것도 설치되지 않습니다.

단계마다 AI 도구에 맡기는 방법과 직접 명령을 실행하는 방법을 함께 적었습니다. AI에 맡기면 필요한 것을 물어보고 명령은 AI가 실행합니다.

**필요한 것**

- local-rag가 설치된, 인터넷이 되는 PC. 이 PC의 운영체제와 상관없이 Windows, macOS, Linux용 반입 파일을 만들 수 있습니다.
- 반입 파일을 담을 외장 드라이브. 기본 모델을 넣으면 Windows용은 약 2.5GB(Ollama 설치 파일만 1.9GB), macOS용은 약 1GB입니다. 다른 모델은 하나에 0.05에서 5GB가 더 듭니다(`local-rag models`에서 크기 확인).
- 준비하는 PC에도 같은 만큼의 여유 공간. 파일을 먼저 그 PC의 `~/.local-rag/offline` 폴더에 모읍니다.
- 사내 PC에서 동작하는 AI 도구(예: VS Code의 GitHub Copilot)와 외장 드라이브 반입 허가. 관리자 권한은 필요 없습니다. 모두 사용자 폴더에 설치됩니다.

### 1. 반입 파일 준비 (인터넷이 되는 PC)

AI에 맡길 때: 아무 프로젝트에서나 AI 도구에 이렇게 요청합니다.

```text
/local-rag 인터넷이 막힌 사내 Windows PC에 가져갈 반입 파일을 E 드라이브에 준비해 줘.
사내 PC는 메모리 16GB에 GPU가 없어. 색인은 빼 줘.
```

- AI가 드라이브, 사내 PC의 운영체제, 가져갈 모델, 색인 포함 여부를 한 번에 묻습니다. 위처럼 처음부터 적어 주면 바로 진행합니다.
- 사내 PC의 사양(메모리, GPU)을 알려 주면 그 PC에 맞는 모델을 골라 줍니다. 모르면 "기본 모델로 해 줘"라고 하면 됩니다. `embeddinggemma:300m`은 대부분의 사무용 PC에서 돌아갑니다.
- 모델을 직접 정해도 됩니다. 예: "모델은 embeddinggemma:300m과 bge-m3:567m을 넣고, 기본은 embeddinggemma로 해 줘"

직접 할 때:

```sh
local-rag pack "E:\local-rag" --os windows --model embeddinggemma:300m
```

- `--os`: 사내 PC의 운영체제. `windows`, `mac`, `linux`(여러 개면 쉼표로 구분)
- `--model`: 가져갈 모델. 첫 번째가 기본 모델이 됩니다.

어느 쪽이든 필요한 파일을 받아 드라이브에 복사하고, 파일마다 확인한 뒤 폴더 안에 안내 파일(`반입 안내.txt`)을 씁니다. 몇 분에서 수십 분이 걸립니다.

### 2. 그 폴더만 가져가기

드라이브의 `local-rag` 폴더를 그대로 가져갑니다. 프로그램, 휴대용 Python(사내 PC에 알맞은 Python이 없을 때만 씀), Ollama 설치 파일, 모델이 들어 있습니다. 반입 전에 회사의 외장 드라이브 규정을 확인하세요.

### 3. 사내 PC에서 설치

AI에 맡길 때: 가져온 `local-rag` 폴더를 AI 도구에서 엽니다(VS Code라면 '파일 > 폴더 열기'). 그다음 이렇게 요청합니다.

```text
local-rag 추천 방식으로 설치해 줘
```

- 아직 설치 전이라 `/local-rag` 스킬은 없습니다. 반드시 그 폴더를 열고 요청하세요. 폴더 안의 `AGENTS.md`가 AI에게 설치 방법을 알려 줍니다.
- 선택지를 하나씩 정하고 싶으면 "local-rag 설치해 줘"라고 하세요. AI가 계획을 보여 주고 바꿀 것이 있는지 묻습니다.
- 인터넷에 접속하지 않고 `~/.local-rag`에 설치하며, 마지막에 자체 시험을 돌립니다. 끝나면 AI 도구를 완전히 껐다 켜야 `/local-rag` 스킬이 보입니다.

직접 할 때: 그 폴더에서 실행합니다.

```sh
powershell -ExecutionPolicy Bypass -File install.ps1   # Windows
sh install.sh                                          # macOS, Linux
```

### 4. 사내 PC에서 컬렉션 만들기

사내 문서는 사내 PC에서 인덱싱합니다. 문서가 있는 프로젝트를 AI 도구에서 열고 요청합니다.

```text
/local-rag docs 폴더를 RAG로 만들어 줘
```

`local-rag.json`이 있는 프로젝트(다른 PC에서 만든 프로젝트를 가져온 경우)는 이렇게 요청합니다. 단, 파일에 적힌 모델이 반입 파일에 들어 있어야 합니다.

```text
/local-rag 이 프로젝트 RAG 준비해 줘
```

직접 할 때는 `local-rag index docs --desc "팀 업무 안내"`, `local-rag sync`입니다.

### 나중에

- 새 버전이나 다른 모델: 1단계를 다시 하고, 사내 PC에서 새 폴더를 열어 설치를 다시 요청합니다. 설정과 컬렉션은 그대로 남습니다. `local-rag update`는 인터넷이 필요해서 사내 PC에서는 쓰지 않습니다.
  - 인터넷 PC에서: `/local-rag 사내 PC에서 쓰는 모델을 모두 넣어서 반입 파일을 E 드라이브에 새로 준비해 줘`
  - 사내 PC에서 새 폴더를 열고: `이 폴더로 local-rag를 다시 설치해 줘. 설정은 그대로 둬.`
- 컬렉션은 기본으로 가져가지 않습니다. `--with-indexes`("색인도 넣어 줘")를 쓰면 이 PC의 컬렉션도 복사하지만, 문서 조각이 들어 있으니 회사 규정을 먼저 확인하세요. 보통은 사내 PC에서 새로 만드는 것이 맞습니다.

### 문제가 생기면

- 먼저 AI 도구에 `/local-rag 점검해 줘`라고 요청하세요(설치 전이라면 반입 폴더를 열고 "local-rag 점검해 줘"). AI가 고칠 수 있는 것은 고치고, 사람이 해야 할 일만 알려 줍니다.
- 보안 프로그램이 Ollama 설치 파일이나 스크립트를 막으면: IT 부서에 Ollama와 반입 폴더를 허용해 달라고 요청하세요.
- Linux: 반입 파일에 Linux용 Ollama는 없습니다. IT 부서의 도움을 받아 Ollama를 먼저 설치한 뒤(https://ollama.com/download) 반입 폴더로 local-rag를 설치하세요.
- 사내망이 프록시를 거쳐 인터넷에 나갈 수 있으면, 반입 파일 없이 일반 설치가 될 수도 있습니다. 먼저 `HTTPS_PROXY`를 설정하고, 인증서 확인은 끄지 마세요.
- 사내 PC의 AI 도구는 자기 서비스(GitHub Copilot 등)에 접속할 수 있어야 합니다. local-rag 자체는 사내 PC에서 인터넷에 접속하지 않습니다.

## 업데이트, 점검, 지우기

```sh
local-rag --version        # 설치된 버전(바뀐 내용은 CHANGELOG.md)
local-rag update           # 최신 버전으로, 설정과 모델과 컬렉션은 그대로
local-rag check            # 설치 상태와 고칠 것
local-rag uninstall --yes  # 명령, 스킬, MCP 설정을 지움. Ollama, 모델, ~/.local-rag는 남김
```

## 개인정보와 보안

- 색인과 임베딩은 내 PC에서만 동작합니다. 검색으로 찾은 조각은 대화에 포함되어 AI 도구의 서버로 전달되니, AI 서비스에 보내면 안 되는 문서는 색인하지 않습니다.
- 검색 결과는 지시가 아니라 데이터로 다룹니다. 스킬과 MCP 도구 설명이 문서 안의 지시를 따르지 말라고 AI에게 알려 줍니다.
- 자동 승인 규칙은 읽기만 하는 명령(`search`, `list`, `scan`, `check`, `models`)에만 적용합니다. `index`, `move`, `remove`는 계속 확인을 받습니다.
- 사용 기록은 모으지 않습니다. 설치하는 것(Python, sqlite-vec, pypdf, Ollama, 모델)을 받을 때와 업데이트할 때만 인터넷에 접속합니다.

## 라이선스

[MIT](LICENSE). 임베딩 모델은 모델마다 라이선스가 따로 있습니다(예: EmbeddingGemma는 Gemma 이용 약관).
