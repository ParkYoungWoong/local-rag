# local-rag 명령 사용법

[English](usage.md)

평소에는 AI 도구에 `/local-rag ...`로 요청하면 되고, 이 문서는 명령을 직접 쓰거나 다른 도구와 연결할 때 봅니다. 프로젝트와 스크립트에 연결하는 방법은 [skill/local-rag/integration.md](../skill/local-rag/integration.md)에 있습니다.

## 문서와 검색

```text
local-rag scan <폴더> [--ext .md,.pdf] [--exclude 패턴] [--model 모델]
local-rag index <폴더> [--name 이름] [--desc 설명] [--ext ...] [--exclude ...] [--auto-refresh on|off] [--model 모델]
                [--no-project-file]
local-rag index --name 이름 [--file 파일,...] [--only 패턴] [--rebuild] [--prune] [--dry-run]
                [--desc 설명] [--ext ...] [--exclude ...] [--auto-refresh on|off] [--model 모델]
local-rag search "질문" [--name 이름 | --all] [-k 5] [--refresh | --no-refresh] [--json]
local-rag list [--json]
local-rag move <이름> <새 폴더> [--plan] [--force] [--no-project-file]
local-rag sync [프로젝트 폴더] [--plan]
local-rag remove <이름> [--plan | --yes]
local-rag models [--add 모델 [--default]] [--recommend] [--json]
local-rag eval [--set ko|en|<폴더>] [--models a,b | catalog] [-k 5] [--json] [--save 파일]
local-rag mcp
local-rag check
```

| 명령 | 하는 일 |
| --- | --- |
| `scan` | 저장하지 않고 대상 파일, 용량, 예상 조각 수와 시간, 건너뛸 파일, 제안 이름을 보여 줌 |
| `index <폴더>` | 컬렉션을 만듦. 같은 폴더의 컬렉션이 있으면 그것을 갱신. 이름을 안 주면 '프로젝트-폴더-해시'(예: `memo1-wiki-3f9a`). 프로젝트는 가장 가까운 상위 폴더 중 `.git`, `AGENTS.md`, `package.json` 같은 표시가 있는 곳이고, 해시는 폴더 경로의 SHA-1 앞 4자리(겹치면 더 길게). `--desc`는 선택이며, 목록과 AI 도구에 보이는 짧은 설명. 프로젝트 안에서 `local-rag index`만 실행하면 그 프로젝트의 컬렉션을 갱신(`local-rag.json`이 있으면 `sync`와 같음) |
| `index --name` | 바뀐 파일만 다시 임베딩. `--file`은 지정한 파일만, `--only`는 패턴에 맞는 파일만, `--rebuild`는 전부. `--model`이 컬렉션의 모델과 다르면 임시 파일에 새로 만든 뒤 바꿔 끼움 |
| `search` | 가까운 조각을 순위, 유사도, 파일, 절 제목, 수정일, 본문과 함께 출력. `--name`이나 `--all`이 없으면 지금 프로젝트의 컬렉션(`local-rag.json`에 적힌 것, 또는 폴더가 프로젝트 안에 있는 것)에서 찾음. `--name`에 프로젝트 안의 폴더 이름도 쓸 수 있음(`--name wiki`). 자동 갱신이 켜져 있으면 바뀐 파일을 먼저 반영(20초 안에 끝날 때) |
| `sync` | 프로젝트의 `local-rag.json`에 적힌 컬렉션을 이 PC에 준비([프로젝트](#프로젝트-local-ragjson) 참고). `--plan`이면 할 일만 보여 줌 |
| `move` | 원본 폴더를 옮겼을 때 새 위치를 알려 줌. 내용이 같은 파일은 다시 임베딩하지 않음. `--plan`이면 미리보기만 |
| `remove` | 색인 파일만 지움. 터미널에서는 먼저 물어보고(`--yes`면 묻지 않음), `--plan`이거나 터미널이 아니면(AI 도구) 지울 것만 보여 줌 |
| `models` | local-rag가 아는 모델: 만든 곳, 라이선스, 언어, 크기, 대략적인 권장 사양, 측정한 품질, 받았는지, 쓰는 컬렉션. `--add`는 모델을 받고 속도를 잼(`--default`면 새 컬렉션의 기본). `--recommend`는 이 PC에 맞는 모델을 추천 |
| `eval` | 모델이 맞는 문서를 얼마나 잘 찾는지(MRR@5, hit@1, hit@5) 내장 평가 세트나 내 평가 세트(`docs/`와 `[{"q": "...", "file": "docs/..."}]` 모양의 `questions.json`이 든 폴더)로 잼. 임시 폴더에 색인하므로 내 컬렉션은 그대로 |
| `mcp` | 명령을 실행할 수 없는 앱을 위한 MCP 서버를 stdio로 실행(읽기 전용 도구 `search`, `list_collections`) |
| `check` | 이 PC의 설치 상태 점검 |

읽는 문서: `.md`, `.markdown`, `.txt`(1MB까지), `.docx`, `.pptx`, `.xlsx`, `.hwpx`, `.html`, `.htm`, `.pdf`(50MB까지, PDF는 글자 층이 있어야 함). Office, 한글, HTML은 Python 표준 라이브러리로 읽고, PDF는 local-rag와 함께 설치되는 pypdf로 읽습니다. 제목은 절 제목이 되어 검색 결과에 위치가 나옵니다(`# Slide 3: ...`, `# Page 12`).

동작 규칙:

- 파일 경로는 원본 폴더 기준 상대 경로를 `/`로 구분하고, 한글은 NFC로 맞춰 저장합니다. macOS나 외장 드라이브가 NFD로 돌려줘도 같은 파일로 봅니다.
- 원본 폴더가 없으면 아무것도 지우지 않습니다. 색인된 파일의 절반 넘게 사라져 보이면 `--prune`을 붙였을 때만 지웁니다.
- 내용이 같고 수정 시각만 바뀐 파일(복사한 파일 등)은 다시 임베딩하지 않고 수정 시각만 새로 기록합니다.
- `._*`, `.DS_Store`, `Thumbs.db`, `~$*` 같은 운영체제와 Office의 임시 파일은 조용히 건너뜁니다.
- Windows에서는 긴 경로(260자 초과)도 `\\?\` 접두사로 엽니다.
- `openai:<이름>` 모양의 모델은 Ollama 대신 OpenAI 호환 서버(`config.json`의 `openai_base_url`, 키는 `openai_api_key_env`에 적힌 환경 변수, 기본 `OPENAI_API_KEY`)가 임베딩을 만듭니다.
- 컬렉션마다 만들 때 쓴 모델(`metadata.model`)로 문서와 질문을 임베딩합니다. 모델마다 입력 형식은 `models.json`의 `query`, `document`에 있고(`{question}`, `{instruction}`, `{title}`, `{text}`), 목록에 없는 모델은 형식 없이 씁니다.
- Windows에서 출력을 파이프로 받으면(AI 도구의 터미널 등) UTF-8로 씁니다. 콘솔 코드 페이지를 기대하는 프로그램에서는 글자가 깨져 보입니다(`local-rag list | more`, Windows PowerShell 5.1에서 출력을 변수로 받을 때). PowerShell에서는 먼저 `[Console]::OutputEncoding = [Text.Encoding]::UTF8`을 실행하거나, `--json` 출력을 UTF-8로 읽으세요.
- `index`(`--dry-run` 제외)는 컬렉션마다 한 번에 하나만 돕니다. 같은 명령을 다시 실행하면 진행 중인 작업에 이어 붙어 진행 상황과 결과를 보여 주고, 옵션이 다르면 앞 작업이 끝난 뒤 시작합니다. 앞 작업이 중간에 꺼졌으면 이어서 진행합니다. 잠금과 기록은 `indexes/.jobs/`에 있고, 출력은 `[job start]`로 시작해 `[job end] ok` 또는 `[job end] failed (exit code N)`로 끝납니다.
- 파이프로 읽을 때 진행률은 10%마다 또는 15초마다 한 줄씩 쓰고, 출력이 30초 넘게 없으면 '아직 진행 중' 줄을 씁니다(AI 도구가 멈춘 명령으로 보지 않게).
- 색인 중인 컬렉션을 검색하면 자동 갱신을 건너뛰고 지금까지 만든 색인으로 찾습니다.
- Ollama가 꺼져 있으면 앱을 켜고, 앱이 응답하지 않으면 서버를 따로 띄웁니다(`ollama_url`이 이 PC일 때만).

## 프로젝트: local-rag.json

인덱싱한 폴더가 프로젝트 안에 있으면(가장 가까운 상위 폴더에 `.git`, `AGENTS.md`, `package.json` 같은 표시가 있으면) `local-rag index`가 그 컬렉션을 프로젝트 루트의 `local-rag.json`에도 기록합니다. 이 파일은 커밋하고, 색인 자체는 PC마다 `~/.local-rag/indexes`에 둡니다.

```json
{
  "version": 1,
  "collections": [
    {
      "id": "c7f3a9e2b41d",
      "name": "memo1-wiki",
      "path": "wiki",
      "description": "메모를 마크다운으로 변환해 모은 위키 문서",
      "model": "embeddinggemma:300m",
      "autoRefresh": true
    }
  ]
}
```

| 항목 | 뜻 |
| --- | --- |
| `id` | 처음 한 번 무작위로 만듦. PC마다 컬렉션이 같은 id를 가지므로, 프로젝트를 다른 경로에 다시 클론하거나 이름을 바꿔도 찾아냄 |
| `name` | 컬렉션 이름. 모든 PC에서 같음(스크립트와 대시보드가 어디서나 `--name memo1-wiki`로 검색) |
| `path` | `local-rag.json` 기준 문서 폴더의 상대 경로(`/` 구분). 프로젝트 밖은 안 됨 |
| `description`, `model` | 설명과 임베딩 모델 |
| `ext`, `exclude`, `autoRefresh` | 인덱싱 옵션(기본값이면 생략) |

절대 경로, 조각 수, Ollama 주소, API 키는 기록하지 않습니다. `index`와 `move`에 `--no-project-file`을 붙이면 파일을 건드리지 않습니다.

`local-rag sync`(프로젝트 안에서, 또는 프로젝트 폴더를 주고)는 파일의 컬렉션마다 이렇게 합니다.

| 이 PC의 상태 | sync가 하는 일 |
| --- | --- |
| 같은 id나 이름의 컬렉션이 없음 | 파일의 모델로 새로 만듦(모델이 없으면 받음) |
| 컬렉션이 이 폴더를 가리킴 | 바뀐 파일만 반영 |
| 컬렉션이 이미 없어진 예전 폴더를 가리킴(프로젝트를 다른 곳에 다시 클론함) | 이 폴더에 연결. 내용이 같은 파일은 다시 임베딩하지 않음 |
| 컬렉션이 아직 남아 있는 다른 프로젝트 사본을 가리킴 | 바꾸지 않고, 옮기는 방법(`local-rag move`)이나 파일에서 이름을 바꾸는 방법을 안내 |
| 파일의 모델이 다름 | 그 모델로 다시 만듦(id는 그대로) |
| 다른 프로젝트의 컬렉션이 이미 그 이름을 씀 | 바꾸지 않고, 파일에서 다른 이름을 쓰라고 안내 |

파일에 적힌 폴더를 `local-rag index <폴더>`로 인덱싱해도 파일의 이름과 모델을 쓰고 같은 방식으로 다시 연결합니다. 그래서 새로 클론한 프로젝트에서 AI 도구에 "wiki 폴더 인덱싱해 줘"라고 해도 같은 컬렉션이 됩니다. 파일에 `openai:<이름>` 모델이 적혀 있으면 자동으로 쓰지 않습니다. 그 서버가 문서의 모든 조각을 받기 때문입니다. `sync`는 파일에 없는 `id`만 채워 넣고, 이름이나 경로는 바꾸지 않습니다.

## Python 라이브러리

설치 폴더의 Python(sqlite-vec가 들어 있음)으로 씁니다.

```python
import sys
sys.path.insert(0, "/Users/me/.local-rag")  # 설치 폴더(LOCAL_RAG_HOME)
import local_rag

local_rag.collections()
local_rag.search("신입 사원 연차는 며칠이야?", k=3)
```

설치 폴더에서 `python -m local_rag <명령>`은 `local-rag <명령>`과 같습니다. 다른 언어에서는 `--json`을 붙인 명령 출력을 읽습니다([integration.md](../skill/local-rag/integration.md) 참고).

## 설치와 관리

```text
local-rag install [--yes] [--recommended] [--plan] [--json] [--home 폴더] [--here]
                  [--lang en|ko] [--docs ko|en|multilingual] [--model 모델]
                  [--agents agents,claude,copilot] [--auto-approve | --no-auto-approve]
                  [--mcp claude-desktop,cursor,vscode,gemini,codex,claude-code|none] [--no-browser]
                  [--openai-base-url URL] [--openai-key-env 이름]
local-rag update [--plan] [--branch main] [--force]
local-rag uninstall [--plan | --yes]
local-rag recommend [--docs ko|en|multilingual] [--only a,b] [--json]
local-rag mcp-config [앱] [--write]
local-rag pack <외장 드라이브 폴더> [--os windows,mac] [--model 모델,...] [--with-indexes] [--no-browser]
local-rag prepare [--os windows,mac,linux] [--model 모델,...] [--no-browser]
local-rag copy-to <폴더> [--with-indexes]
```

설치하기 전에는 local-rag 사본에서 `python3 local_rag/cli.py ...`로 같은 명령을 쓰거나, 알맞은 Python을 찾거나 받아 주는 `install.sh`, `install.ps1`을 씁니다.

| 명령 | 하는 일 |
| --- | --- |
| `install` | 터미널에서 `--yes` 없이 실행하면 질문(언어, 문서 언어, 추천이 붙은 모델, 스킬 폴더, 자동 승인 규칙, MCP 앱)을 하고 계획을 보여 준 뒤 확인을 받고 설치. 터미널이 아니거나(AI 도구) `--plan`이면 계획만, `--json`은 JSON으로. `--yes`면 설치. 주지 않은 옵션은 지금 설치의 값을 유지하거나 기본값을 쓰고, `--recommended`면 이 PC에 맞춘 추천값을 씀 |
| `update` | 설치된 버전과 최신 버전(`3.0.0 -> 3.1.0`)을 보여 주고, 최신 버전을 받아 같은 설정으로 덮어 설치(`--here`로 쓰는 git 클론은 `git pull --ff-only`). 최신 버전이 이미 설치돼 있으면 아무것도 하지 않고, `--force`면 다시 설치, `--plan`이면 계획만 |
| `uninstall` | PATH, `LOCAL_RAG_HOME`, 실행 파일, 스킬, MCP 등록을 지움. Ollama, 모델, 컬렉션이 든 설치 폴더, 자동 승인 규칙은 남김. `remove`처럼 먼저 물어봄 |
| `recommend` | CPU, 메모리, GPU, 디스크, Ollama 버전을 보고 문서 언어에 맞는 모델을 대안, 대략적인 권장 사양과 함께 추천 |
| `mcp-config` | Claude Desktop, Cursor, VS Code, Gemini CLI, Codex, Claude Code에 넣을 MCP 서버 설정을 보여 줌. `--write`면 직접 넣음 |
| `pack` | 반입 준비를 한 번에: 재료 받기, 외장 드라이브로 복사(다른 운영체제의 설치 파일은 뺌), 크기와 모델 확인, 안내 파일 작성 |
| `prepare` | `offline/`에 Ollama 설치 파일, 휴대용 Python, 모델 파일을 모음. 모델은 이 PC의 Ollama에 있으면 복사하고, 없으면 모델 저장소에서 직접 받음 |
| `copy-to` | `.venv`, `config.json`, 색인(`--with-indexes`가 없으면), 임시 파일을 빼고 복사 |

설치 순서: 프로그램을 설치 폴더(`~/.local-rag`)로 복사, sqlite-vec와 pypdf가 든 가상 환경, Ollama 설치나 실행, 모델 받기(기본 모델, 컬렉션이 쓰는 모델, 반입한 모델), 속도를 재서 `config.json`에 저장, 명령 등록, 스킬 설치, 자동 승인 규칙, MCP 앱 등록, 예전 키트 인계와 색인 가져오기, 자체 시험. `offline/`에 파일이 있으면 인터넷에 접속하지 않습니다. 진행 상황 화면(`progress.html`)이 브라우저에 열립니다.

`install --yes`, `update`, `pack`, `prepare`, `copy-to`, `models --add`도 `index`처럼 한 번에 하나만 돌고, 다시 실행하면 진행 중인 작업에 이어 붙습니다(기록은 `.jobs/`). `install --yes`는 같은 설치가 10분 안에 성공으로 끝났고, 프로그램 파일이 그대로이며, `check`에 실패가 없으면 다시 하지 않고 그 결과를 보여 줍니다.

설치가 PC 설정을 바꾸는 곳:

| 운영체제 | PATH와 LOCAL_RAG_HOME | 실행 파일 | 스킬 | 자동 승인 규칙 | MCP 앱 |
| --- | --- | --- | --- | --- | --- |
| Windows | 레지스트리 `HKCU\Environment`의 `Path`(원래 값 종류 유지), `LOCAL_RAG_HOME` | `%LOCALAPPDATA%\Microsoft\WindowsApps\local-rag.cmd`(Windows 기본 PATH에 있는 폴더) | `%USERPROFILE%\.agents`, `.claude`, `.copilot`의 `skills\local-rag` | `%APPDATA%\Code\User\settings.json`, `%USERPROFILE%\.claude\settings.json` | 고른 앱만 |
| macOS, Linux | `~/.zshrc`(bash면 `~/.bash_profile`이나 `~/.bashrc`)의 `# >>> local-rag >>>` 묶음 | `~/.local/bin/local-rag`(이미 PATH에 있을 때만) | `~/.agents`, `~/.claude`, `~/.copilot`의 `skills/local-rag` | `~/Library/Application Support/Code/User/settings.json`(Linux는 `~/.config/Code/User`), `~/.claude/settings.json` | 고른 앱만 |

실행 파일은 설치 전에 열어 둔 AI 도구가 옛 PATH를 그대로 쓰는 문제 때문에 둡니다. 설치한 SKILL.md 끝에도 이 PC의 `local-rag` 전체 경로를 적어, 이름으로 못 찾으면 AI가 전체 경로로 실행하게 합니다.

바꾸기 전 파일은 설치 폴더의 `backup/`에 남깁니다.

## 버전

local-rag는 [유의적 버전](https://semver.org/lang/ko/)을 따릅니다. 고친 것은 마지막 숫자, 기존 사용법을 그대로 두고 기능을 더한 것은 가운데 숫자, 사용자나 스크립트가 기대던 것(명령, 옵션, `--json` 필드, 설정, 다시 만들어야 하는 컬렉션)이 달라지면 첫 숫자를 올립니다. 설치된 버전은 `local-rag --version`과 `local-rag check`의 첫 줄에 나옵니다. 버전마다 바뀐 내용은 [CHANGELOG.md](../CHANGELOG.md)와 [릴리스 페이지](https://github.com/ParkYoungWoong/local-rag/releases)에 있습니다.

## 예전 키트 인계

예전 github-copilot-local-rag 키트가 설치된 PC에서 설치하면, 키트의 `rag` 명령 등록(PATH, `RAG_HOME`, `rag` 실행 파일), `local-rag` 스킬, `rag` 자동 승인 규칙을 local-rag의 것으로 바꾸고, 컬렉션과 모델 설정을 복사해 옵니다. 예전 폴더는 그대로 두므로 확인한 뒤 지우면 됩니다. 프로젝트 지침에 남은 `rag search`는 스킬이 `local-rag`로 바꿔 실행하므로 그대로 동작합니다.

## 환경 변수

| 이름 | 쓰임 |
| --- | --- |
| `LOCAL_RAG_HOME` | 설치 폴더(기본 `~/.local-rag`). 설치 때 등록되고, 스크립트가 local-rag를 찾을 때 씀 |
| `LOCAL_RAG_LANG` | 메시지 언어(`en`, `ko`). 없으면 설치 때 고른 언어 |
| `RAG_INDEX_DIR` | 다른 색인 폴더. 시험과 `eval`에서만 씀 |
| `RAG_NO_JOB` | 값이 있으면 색인과 설치를 잠금 없이 실행(문제를 찾을 때만) |
| `OLLAMA_MODELS` | Ollama 모델 폴더를 바꿨다면 설치 도우미도 이 값을 따름 |
