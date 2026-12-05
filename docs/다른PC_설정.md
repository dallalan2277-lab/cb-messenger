# 다른 PC 에서 Claude Code · Codex 설정 맞추기

Claude Code 의 공통 규칙(`~/.claude/CLAUDE.md`)과 Codex 기본값(`~/.codex/config.toml`)은 PC 마다 따로 있는 파일이라
GitHub 로 직접 옮겨지지 않습니다. 그래서 **원본을 이 저장소의 `pc-settings/` 폴더에 두고**, PC 에 반영하는 방식으로 맞춥니다.

## 하는 방법

처음 설정하는 PC 에서는 비공개 저장소 `agent-skills`를 `cb-messenger` 옆에 받아 두세요.
없으면 설정 맞추기가 경고만 띄우고 스킬은 건너뜁니다. 받는 명령: `cb-messenger` 옆 폴더에서 `gh repo clone dallalan2277-lab/agent-skills`

**자동**: 이 폴더(`cb-messenger-ai`)를 Claude Code 로 열면 시작할 때 저절로 맞춰집니다 (`.claude/settings.json` 의 시작 hook).
바뀐 것이 있으면 Claude 가 알려 줍니다. 처음 여는 PC 에서는 이 폴더의 설정을 믿을지(신뢰) 묻는 창이 뜰 수 있습니다 → 허용.

**손으로**: **`9_PC설정맞추기.bat` 더블클릭.** (자동이 안 됐거나, Codex 를 나중에 설치했을 때)
이 기능이 들어간 `sync.ps1` 을 PC 에 한 번 받아 두면, 이후에는 GitHub `main` 최신 규칙과 스크립트를 자동으로 가져옵니다.
연결이 안 되면 충북메신저 저장소에서 마지막으로 받아 둔 `origin/main` 을 씁니다. 받아 둔 내용도 없으면 이 PC 의 파일을 씁니다.
개인 스킬은 `agent-skills`의 GitHub `main`에서 가져옵니다. 가져오지 못하면 옆 폴더에 받아 둔 파일을 씁니다.

- 아무 줄도 안 나오면 이미 맞춰져 있는 상태입니다.
- 바뀐 것이 있으면 Claude 앱과 Codex 를 껐다 켜 주세요.
- Codex 를 그 PC 에서 한 번도 안 켰으면 Codex 설정은 건너뜁니다 → Codex 를 한 번 켠 뒤 다시 실행.

## 무엇이 바뀌나

| PC 의 파일 | 내용 | 원본 |
|---|---|---|
| `C:\Users\(이름)\.claude\CLAUDE.md` | Codex 위임 규칙 (기본은 6.2 Sol + max, 어려운 문제 재검증만 6.2 Astra + xhigh, luna 금지) | `pc-settings/claude-global.md` |
| `C:\Users\(이름)\.codex\config.toml` | 맨 위 `model = "gpt-6.2-sol"`, `model_reasoning_effort = "max"` | `pc-settings/sync.ps1` |
| `C:\Users\(이름)\.codex\AGENTS.md` | Codex 공통 규칙 (쉬운 한국어, 개인정보 금지, 사용량 아끼기: 보조 에이전트 안 쓰기·필요한 부분만 읽기·전체 테스트는 마지막에 한 번) | `pc-settings/codex-global.md` |
| `C:\Users\(이름)\.claude\skills` | Claude Code 용 개인 스킬 | `agent-skills`의 `skills.json` |
| `C:\Users\(이름)\.agents\skills` | Codex 용 개인 스킬 | `agent-skills`의 `skills.json` |
| `C:\Users\(이름)\.gemini\config\skills` | 제미나이(agy) 용 개인 스킬 | `agent-skills`의 `skills.json` |

- 각 GitHub 저장소 맨 위의 `AGENTS.md` 는 그 저장소 전용 규칙입니다. Codex(웹·클라우드 포함)가 저장소를 열면 자동으로 읽습니다.

- CLAUDE.md 는 표시 줄(`cb-messenger-ai pc-settings BEGIN` ~ `END`) 사이만 바꿉니다. 그 밖에 직접 적은 내용은 그대로 둡니다.
- config.toml 은 위 두 줄만 바꾸고 나머지 설정은 그대로 둡니다.
- Codex 의 모델 목록에 `gpt-6.2-sol` 이 아예 없는 계정이면 `gpt-5.6-terra` 로 넣습니다.
- **6.2 는 최신 Codex 명령 프로그램이 필요합니다** (0.169.1 에서 확인). 옛 버전(예: 0.154)이면 "not supported when using Codex with a ChatGPT account" 오류가 납니다. 동기화 때 `Codex CLI is too old` 경고가 보이면 **PowerShell** 창에서 `codex update` 를 실행하세요 (Git Bash 에서 하면 압축 풀기가 실패합니다). "파일을 다른 프로세스가 사용 중" 오류가 나면 한 번 더 실행하면 됩니다.
- 처음 바꿀 때 원래 파일을 `.bak` 으로 한 번 남겨 둡니다.
- config.toml 에 사고 수준(max)이 없으면 Claude 가 Codex 를 부를 때 사고 수준이 가장 낮은 `low` 로 돕니다. 꼭 맞춰 두세요.

## 규칙을 바꾸고 싶을 때

Claude 공통 규칙은 `pc-settings/claude-global.md`, Codex 공통 규칙은 `pc-settings/codex-global.md`에서 고칩니다.
개인 스킬은 `agent-skills` 저장소에서만 고치고, 설치할 AI 는 그 저장소의 `skills.json`에서 정합니다.
GitHub에 올리기 전에 시험하려면 저장소 폴더의 PowerShell에서 `powershell -NoProfile -ExecutionPolicy Bypass -File .\pc-settings\sync.ps1 -Local`을 실행하세요.
변경 사항이 GitHub `main` 에 들어가면 다른 PC 에서 `9_PC설정맞추기.bat` 을 다시 실행해 반영할 수 있습니다.
(`~/.claude/CLAUDE.md` 를 직접 고치면 다음 동기화 때 원본 내용으로 덮어써집니다.)

## Codex 플러그인

Claude Code 에서 `codex` 플러그인(openai-codex)을 설치하고 `/codex:setup` 으로 Codex 로그인 상태를 확인하세요.
