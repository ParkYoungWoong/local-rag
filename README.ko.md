# local-rag

내 문서를 어느 AI 도구에서나 검색하게 해 주는 로컬 RAG입니다.  
임베딩은 내 PC에서 만듭니다.

[English](README.md)

local-rag는 문서 폴더를 내 PC 안의 검색 색인으로 만들고, AI 도구가 그 문서를 근거로 답하게 합니다.  
Claude Code, GitHub Copilot(VS Code와 CLI), Codex, Gemini CLI, Cursor, 그리고 Claude Desktop 같은 MCP 앱에서 씁니다.  
임베딩은 내 PC의 [Ollama](https://ollama.com)가 만들고 SQLite([sqlite-vec](https://github.com/asg017/sqlite-vec))에 저장합니다.  
PC 밖으로 나가는 것은 AI 도구가 대화에 넣는 검색 결과 조각뿐입니다.

- 명령 하나(`local-rag`), AI 도구에 설치되는 스킬, 터미널이 없는 앱을 위한 MCP 서버를 함께 씁니다.
- 마크다운, 텍스트, Word(`.docx`), PowerPoint(`.pptx`), Excel(`.xlsx`), 한글(`.hwpx`), HTML, PDF를 읽습니다.
- 관리자 권한 없이 사용자 계정에만 설치합니다.  
  알맞은 Python을 찾거나 휴대용 Python을 받고, Ollama가 없으면 설치합니다.
- PC 사양에 맞는 임베딩 모델을 추천합니다.  
  모델마다 대략적인 권장 사양과, 내장 한국어/영어 평가 세트로 잰 품질을 함께 보여 줍니다.
- 문서를 고치면 검색할 때 바뀐 파일만 반영하고, 폴더를 옮겨도 이어서 씁니다.
- 인터넷이 막힌 사내 PC에도 USB로 가져가 설치할 수 있습니다([방법](#인터넷이-막힌-사내망에서-쓰기)).
- 메시지는 영어와 한글을 지원합니다.

## 설치

Windows 10, 11(x64, ARM64는 x64 에뮬레이션), macOS(Apple Silicon, Intel), Linux에 설치합니다.  
Linux는 Ollama를 먼저 직접 설치합니다(`curl -fsSL https://ollama.com/install.sh | sh`).  
Ollama와 모델에 디스크 1-3GB 정도가 필요합니다.

### AI 도구에 요청하기

Claude Code, GitHub Copilot(Agent 모드), Codex, Gemini CLI에 아래 내용을 붙여 넣습니다.

```text
https://github.com/ParkYoungWoong/local-rag 의 local-rag를 설치해 줘.
macOS나 Linux는 curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh -s -- --plan
Windows는 PowerShell에서 & ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --plan
를 실행하고, 나오는 설치 계획을 보여 준 뒤 내가 고른 옵션으로 설치해 줘.
```

질문 없이 설치하려면 끝 문장을 "추천 방식으로 설치해 줘"로 바꿉니다.  
AI가 이 PC에 맞춘 추천값으로 설치합니다(`--recommended --yes`).

저장소를 받아(`Code > Download ZIP`) 그 폴더를 AI 도구에서 열고 "local-rag 설치해 줘"라고 요청해도 됩니다.  
AI는 [AGENTS.md](AGENTS.md)를 따라 진행합니다.

### 터미널에서 설치하기

macOS, Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.sh | sh
```

Windows(PowerShell):

```powershell
irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1 | iex
```

언어, 문서 언어, 임베딩 모델(이 PC에 맞는 추천 표시), 스킬을 넣을 AI 도구, 자동 승인 규칙, MCP 앱을 차례로 묻습니다.  
그다음 설치 계획을 보여 주고, 확인을 받은 뒤 설치합니다.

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

다시 설치할 때 지정하지 않은 옵션은 지금 값을 그대로 씁니다.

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

컬렉션 이름은 '프로젝트-폴더-해시' 모양(예: `memo1-wiki-3f9a`)이라 다른 프로젝트의 `docs` 폴더와 겹치지 않습니다.  
문서를 몇 개 고친 정도는 갱신을 요청하지 않아도 검색할 때 반영됩니다.

터미널에서는 프로젝트 폴더 안에서 이렇게 씁니다.

```sh
# docs 폴더를 검색할 수 있게 만들기
local-rag index docs
# 이 프로젝트의 컬렉션에서 검색
local-rag search "재택근무는 일주일에 며칠까지 돼?"
# 이 PC의 모든 컬렉션 보기
local-rag list
```

옵션은 필요할 때만 붙입니다.

- `--desc "팀 업무 안내"`: 컬렉션에 설명을 붙입니다.
- `--name <컬렉션>`: 컬렉션 하나를 고릅니다.  
  폴더 이름으로 `--name docs`처럼 써도 됩니다.
- `--all`: 이 PC의 모든 컬렉션에서 검색합니다.

전체 명령은 [docs/usage.ko.md](docs/usage.ko.md)에 있습니다.

## 프로젝트, 팀원, 서버

색인은 프로젝트가 아니라 PC마다 `~/.local-rag`에 둡니다.  
색인에는 문서 조각이 들어 있고, 이 PC의 모델과 경로에 묶여 있으며, 저장소에 넣으면 저장소가 계속 커지기 때문입니다.

대신 프로젝트에는 작은 `local-rag.json`을 둡니다.  
인덱싱한 폴더가 프로젝트 안에 있으면 local-rag가 프로젝트 루트에 이 파일을 씁니다.  
프로젝트 폴더는 `.git`, `AGENTS.md`, `package.json` 같은 파일로 알아봅니다.

```json
{
  "version": 1,
  "collections": [
    { "id": "c7f3a9e2b41d", "name": "memo1-wiki", "path": "wiki", "description": "메모를 마크다운으로 변환해 모은 위키 문서",
      "model": "embeddinggemma:300m", "autoRefresh": true }
  ]
}
```

이 파일을 커밋하세요.  
팀원의 PC나 서버, 또는 다른 곳에 다시 클론한 프로젝트에서는 프로젝트 안에서 아래 명령을 실행합니다.  
AI 도구에 "이 프로젝트 RAG 준비해 줘"라고 해도 됩니다.

```sh
local-rag sync
```

컬렉션마다 같은 이름과 같은 모델로 만들고, 모델이 없으면 받습니다.  
예전 사본에서 만든 컬렉션이 이 PC에 이미 있으면 다시 임베딩하지 않고 새 폴더에 연결합니다.  
자세한 내용은 [docs/usage.ko.md](docs/usage.ko.md#프로젝트-local-ragjson)에 있습니다.

## 임베딩 모델

기본은 Google의 EmbeddingGemma입니다.  
작고 GPU 없는 PC에서도 빠르며, 두 평가 세트 모두에서 상위권입니다.

`local-rag recommend`는 CPU, 메모리, GPU, 디스크, Ollama 버전을 보고 문서 언어에 맞는 모델을 고릅니다.  
큰 모델도 무리 없이 돌리는 PC에서는 측정 품질이 가장 높은 모델을 고릅니다.  
그 밖의 PC에서는 가장 좋은 모델과 품질 차이가 0.03 이내인 모델 가운데 가장 작은 모델을 고릅니다.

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

- 사양 칸은 대략 이런 PC를 뜻합니다.
  - 가벼움: 메모리 8GB면 충분
  - 보통: 메모리 8GB 이상(Apple Silicon이나 GPU가 있으면 빠름)
  - 큼: Apple Silicon 메모리 16GB, 또는 NVIDIA GPU 그래픽 메모리 6GB
  - 아주 큼: Apple Silicon 메모리 32GB, 또는 NVIDIA GPU 그래픽 메모리 12GB
- GPU가 없는 PC는 색인이 훨씬 느립니다.  
  GitHub의 Windows x64 시험 PC에서 EmbeddingGemma는 초당 1.4-2.5개, Qwen3 0.6B는 0.2-0.3개 조각을 처리했습니다.  
  Apple M4 Pro에서는 가벼움과 보통 모델이 초당 약 15-100개, Qwen3 4B가 약 4개, 8B가 약 2개였습니다.
- 품질은 [eval/](eval)의 내장 평가 세트로 잰 MRR@5입니다.  
  언어마다 가상 회사 문서 20개와 질문 40개이고, 2026-11-30에 Ollama 0.40.16으로 쟀습니다.  
  질문 하나가 약 0.025라 0.03보다 작은 차이는 측정 오차로 봅니다.  
  내 문서로 직접 비교하려면 `local-rag eval --set <폴더> --models a,b`를 씁니다.
- 회사에 따라 모델을 만든 나라나 라이선스를 따지기도 합니다.  
  `local-rag models`에 모델마다 만든 곳, 나라, 바탕 모델, 라이선스가 나옵니다.
- 컬렉션은 만들 때 쓴 모델을 계속 쓰므로 컬렉션마다 모델이 달라도 됩니다.

### 다른 임베딩 서버

`openai:<이름>` 모양의 모델은 Ollama 대신 OpenAI 호환 서버가 임베딩을 만듭니다.  
LM Studio, llama.cpp의 `llama-server`, vLLM, LocalAI 같은 내 PC의 서버, 회사 서버, OpenAI 자체를 쓸 수 있습니다.

```sh
# 내 PC의 서버(LM Studio 기본 포트)
sh install.sh --yes --model openai:text-embedding-nomic-embed-text-v1.5 --openai-base-url http://127.0.0.1:1234/v1
# OpenAI(키는 실행할 때 환경 변수 OPENAI_API_KEY에서 읽고, 저장하지 않음)
sh install.sh --yes --model openai:text-embedding-3-small
```

키를 다른 환경 변수에서 읽으려면 `--openai-key-env 이름`을 붙입니다.  
바깥 서버를 쓰면 색인하는 모든 문서의 모든 조각이 그 서버로 전송되니, 그래도 되는 문서에만 씁니다.

## 터미널이 없는 앱(MCP)

Claude Desktop 같은 MCP 앱은 명령을 실행하지 못합니다.  
그래서 local-rag는 읽기 전용 도구 두 개(`search`, `list_collections`)를 주는 MCP 서버로도 동작합니다.  
설치할 때 앱을 고르거나(`--mcp claude-desktop`) 나중에 넣습니다.

```sh
local-rag mcp-config                    # 앱마다 넣을 설정 보기
local-rag mcp-config claude-desktop --write
```

컬렉션을 만들고 갱신하는 일은 `local-rag` 명령이나 코딩 에이전트에서 합니다.

## 인터넷이 막힌 사내망에서 쓰기

사내 PC에서는 local-rag, Ollama, 모델을 내려받을 수 없습니다.  
그래서 인터넷이 되는 PC에서 필요한 파일을 USB나 외장 하드에 모두 담아 가서, 사내 PC에서 그 파일로 설치합니다.  
사내 PC는 설치하고 쓰는 동안 인터넷에 접속하지 않고, 관리자 권한도 필요 없습니다.

### 1. 가져가기 전 (인터넷이 되는 PC)

1. 회사 규정을 확인합니다.  
   USB나 외장 하드를 반입할 수 있는지, 사내 PC에서 AI 도구(예: VS Code의 GitHub Copilot)를 쓸 수 있는지 봅니다.
2. 사내 PC의 운영체제와 사양(메모리, GPU 유무)을 알아 둡니다.  
   가져갈 모델을 고를 때 씁니다.
3. local-rag가 설치된 PC에서 AI 도구에 요청합니다.  
   몇 분에서 수십 분 걸립니다.

   ```text
   /local-rag 인터넷이 막힌 사내 Windows PC에 가져갈 반입 파일을 E 드라이브에 준비해 줘.
   사내 PC는 메모리 16GB에 GPU가 없어.
   ```

4. 드라이브에 `local-rag` 폴더가 생기고, 그 안에 `반입 안내.txt`가 들어 있습니다.  
   이 폴더만 가져가면 됩니다.

### 2. 담기는 파일과 크기

| 파일 | 하는 일 | 크기 (Windows) |
| --- | --- | --- |
| local-rag 프로그램과 패키지 | 명령, 스킬, 설치 스크립트, sqlite-vec, pypdf | 수 MB |
| 휴대용 Python | 사내 PC에 알맞은 Python이 없을 때만 씀 | 약 30에서 80MB |
| Ollama 설치 파일 | 임베딩 모델을 돌리는 프로그램 | 약 1.9GB |
| 임베딩 모델 | 기본 모델 embeddinggemma:300m | 약 0.6GB |
| 합계 | | 약 2.5GB |

- macOS용은 Ollama가 작아서 약 1GB입니다.  
  Linux용에는 Ollama가 없어서 사내 PC에 따로 설치해야 합니다.
- 모델을 더 넣으면 하나에 0.05에서 5GB가 늘어납니다(`local-rag models`에서 크기 확인).
- 준비하는 PC에도 같은 만큼의 여유 공간이 필요합니다.  
  파일을 먼저 `~/.local-rag/offline`에 모은 뒤 복사하기 때문입니다.

### 3. 들여간 뒤 (사내 PC)

1. 가져간 `local-rag` 폴더를 AI 도구에서 엽니다(VS Code라면 '파일 > 폴더 열기').  
   드라이브가 느리면 PC로 복사한 뒤 열어도 됩니다.
2. AI 도구에 `local-rag 추천 방식으로 설치해 줘`라고 요청합니다.  
   아직 `/local-rag` 스킬이 없으니 이 폴더를 연 채로 요청해야 합니다.
3. 설치는 몇 분에서 20분쯤 걸립니다.  
   Python 준비, Ollama 설치, 모델 복사, 명령과 스킬 등록, 자체 시험까지 알아서 합니다.  
   사내 PC에는 10GB 정도 여유 공간을 두세요.
4. AI 도구를 완전히 껐다 켜면 `/local-rag` 스킬이 보입니다.  
   `/local-rag 점검해 줘`로 확인합니다.
5. 문서가 있는 프로젝트를 열고 `/local-rag docs 폴더를 RAG로 만들어 줘`라고 요청합니다.  
   `local-rag.json`이 있는 프로젝트라면 `/local-rag 이 프로젝트 RAG 준비해 줘`라고 합니다.
6. 설치가 끝나면 가져간 폴더는 지워도 됩니다.  
   다시 설치할 일이 있으면 남겨 둡니다.

### AI 도구 없이 하기

AI 도구가 없거나 직접 하고 싶다면 터미널에서 같은 일을 합니다.

```sh
# 인터넷 PC: 반입 파일 만들기
local-rag pack "E:\local-rag" --os windows
# 사내 PC: 가져간 폴더에서 설치(macOS, Linux는 sh install.sh)
powershell -ExecutionPolicy Bypass -File install.ps1
# 사내 PC: 문서 폴더를 색인하고 검색
local-rag index docs
local-rag search "질문"
```

가져갈 모델을 정하려면 `pack`에 `--model embeddinggemma:300m`처럼 붙입니다.  
AI 도구 없이도 문서는 찾을 수 있지만, 답변 문장은 AI가 만드는 것이라 찾은 문서 조각을 직접 읽어야 합니다.

### 나중에 업데이트할 때

사내 PC에서는 `local-rag update`를 쓸 수 없습니다.  
인터넷 PC에서 반입 파일을 새로 만들되, 사내 PC에서 쓰는 모델을 모두 넣습니다.  
사내 PC에서 새 폴더를 열고 `이 폴더로 local-rag를 다시 설치해 줘`라고 요청합니다.  
설정과 컬렉션은 그대로 남습니다.

### 문제가 생기면

- 보안 프로그램이 Ollama 설치 파일이나 스크립트를 막으면 IT 부서에 허용을 요청하세요.
- 사내망이 프록시로 인터넷에 나갈 수 있다면 반입 없이 일반 설치가 될 수도 있습니다.  
  먼저 `HTTPS_PROXY`를 설정하고, 인증서 확인은 끄지 마세요.
- 색인(컬렉션)은 기본으로 가져가지 않습니다.  
  문서 조각이 들어 있어서, 사내 PC에서 새로 만드는 것이 맞습니다.

## 업데이트, 점검, 지우기

```sh
local-rag --version        # 설치된 버전(바뀐 내용은 CHANGELOG.md)
local-rag update           # 최신 버전으로, 설정과 모델과 컬렉션은 그대로
local-rag check            # 설치 상태와 고칠 것
local-rag uninstall --yes  # 명령, 스킬, MCP 설정을 지움. Ollama, 모델, ~/.local-rag는 남김
```

## 개인정보와 보안

- 색인과 임베딩은 내 PC에서만 동작합니다.  
  검색으로 찾은 조각은 대화에 포함되어 AI 도구의 서버로 전달되니, AI 서비스에 보내면 안 되는 문서는 색인하지 않습니다.
- 검색 결과는 지시가 아니라 데이터로 다룹니다.  
  스킬과 MCP 도구 설명이 문서 안의 지시를 따르지 말라고 AI에게 알려 줍니다.
- 자동 승인 규칙은 읽기만 하는 명령(`search`, `list`, `scan`, `check`, `models`)에만 적용합니다.  
  `index`, `move`, `remove`는 계속 확인을 받습니다.
- 사용 기록은 모으지 않습니다.  
  설치하는 것(Python, sqlite-vec, pypdf, Ollama, 모델)을 받을 때와 업데이트할 때만 인터넷에 접속합니다.

## 라이선스

[MIT](LICENSE).  
임베딩 모델은 모델마다 라이선스가 따로 있습니다(예: EmbeddingGemma는 Gemma 이용 약관).
