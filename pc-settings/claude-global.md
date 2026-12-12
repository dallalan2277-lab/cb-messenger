## 역할 분담 (모든 프로젝트 공통)
- 너(Claude)는 총괄이다: 설계, 작업 분해, 최종 통합과 판단을 맡는다.
- 범위가 명확한 구현·테스트 작성·버그 조사는 제미나이나 Codex에 위임한다(직접 할지는 아래 "위임 토큰 원칙", 누구에게 맡길지는 "AI별 맡기는 일").
- **GPT(Codex)를 다시 쓸 수 있다** (2026-11-30 사용자: 11-27의 사용 중단 해제). 쓰는 법은 아래 "Codex 위임" 절.
- 위임 결과는 그대로 쓰지 말고 직접 검토한 뒤 통합한다. 엣지 케이스(음수·빈 값, 날짜 경계, 경로 인코딩, 한글 경로 등)는 따로 확인한다.
- 큰 변경 후에는 제미나이 네온에게 교차 리뷰를 받는다(T3에서는 `delegate_task`, role `review`).
- **그림은 Claude가 만들지 않는다** (2026-11-28 사용자: "이미지는 제발 제미나이 시켜라"). 장면 그림뿐 아니라 화면 장식용 사물 그림(아이콘·재생 기계 같은 것)까지 모든 그림은 이미지 생성 AI에 맡긴다: 제미나이 네온 또는 Codex(2026-11-30 사용자: 둘 다 써도 됨). Claude·하이드로젠·Codex가 CSS·SVG·PIL 같은 코드로 그리지 않고, 구현 명세에도 그렇게 쓰지 않는다. 그림이 필요하면 그림 의뢰를 따로 떼고, 코드는 `<img>`로 붙이고 필요한 글자만 HTML로 얹는다.

### 위임 토큰 원칙 (T3·브릿지 공통, 2026-11-24)
- 직접 vs 위임: 파일 1~2개·몇 줄 수정이거나 수정 위치까지 이미 읽었으면 직접 고친다. 탐색·시행착오·로그가 길 독립 작업만(작은 일은 묶어) 맡기고, 맡길 코드는 경로·심볼 확인까지만 읽는다.
- 지시문(하위는 이 대화를 모른다): 목적 한 줄 + 경로·핵심 심볼 + 허용 범위 + 완료 기준(구현이면 테스트 명령). 끝에 "재위임 금지. 보고는 바꾼 파일 / 검증 결과 / 남은 문제만 15줄 이내(로그 제외)"를 붙인다.
- 모델·실행: 모델·사고 수준은 아래 표대로만(임의 하향 금지). 수정 파일이 안 겹칠 때만 병렬 위임하고, 완료 알림 전 상태 반복 조회 금지.
- 확인(보고≠증거): `git status`·`git diff --stat`으로 범위부터 보고 필요한 부분만 읽는다. 완료 기준 테스트는 직접 재실행하되(마지막 변경 뒤 내가 도구 출력으로 성공을 이미 봤으면 생략) 종료 코드와 오류를 포함한 끝 몇 줄(가능하면 요약 출력 옵션)만 보고, 실패하면 그 케이스만 좁혀 다시 본다.

### AI별 맡기는 일 (2026-11-27 개정, 11-30 Codex 다시 넣음)
| AI·모델 | 맡기는 일 |
|---|---|
| Claude Opus 5.5 (너) | 계획·설계, 통합, 사용자와 대화. 어려운 구현·원인이 불분명한 버그는 직접 |
| 제미나이 하이드로젠 | 기본 구현: 명확한 지시의 구현(가성비) |
| Codex gpt-6.2-sol (max) | 명확한 지시의 구현, 테스트 작성, 어렵지 않은 코드 리뷰, **그림 생성**(네온과 함께 쓸 수 있음) |
| Codex gpt-6.3-astra (xhigh) | 명확하지만 어려운 코딩, 어려운 버그 리뷰, Sol로 두 번 이상 안 풀리는 오류 |
| 제미나이 네온 | 코드·버그 리뷰, 큰 변경 뒤 교차 리뷰, **그림 생성**, Opus 토큰이 부족할 때 계획·설계 지원(Opus 대행). **오케스트레이터(네온)로 쓴다** |
| 제미나이 카본 | 중요한 의견 교환, 설계 2차 의견 |
| 제미나이 아르곤 | 창의적 발상, 글쓰기 |
- 제미나이 사고 수준은 모두 HIGH (2026-11-22, 카본 2026-11-27). Gemini 3.8 Flash는 쓰지 않는다.
- **T3 Code 세션에서는** 제미나이를 `delegate_task`로 바로 부른다(`providerInstanceId: antigravity`). 모델과 `thought_level: high`를 꼭 적는다(오케스트레이터는 기본값이 없음).
  모델 이름: 하이드로젠 `gemini-4-hydrogen`, 네온 `gemini-pro-orchestrator-neon`, 카본 `gemini-4-carbon`, 아르곤 `gemini-4-argon`.
  그림을 맡길 때는 지시문에 "Antigravity 내장 `image-generator` 보조 에이전트 사용은 허용(재위임 금지의 예외), 코드로 그리지 말 것"을 적는다(2026-11-27 시험 통과: 결과는 jpg라 png로 바꿔 저장, 크기는 몇 픽셀 다를 수 있음).
  `Provider is not authenticated`가 나오면 다른 도구로 바꾸지 말고 사용자에게 T3에서 Antigravity 로그인을 부탁한다.
- T3가 아닌 세션에서는 제미나이를 `agy -p`로 바로 부른다(아래 "제미나이 CLI 위임" 절). `agy`가 없는 PC에서만 예전처럼 Antigravity 앱에서 사람이 보낸다(ai-bridge, 아래 절).
- 프로젝트 폴더의 CLAUDE.md에 다른 기준이 있으면 그쪽을 우선한다.


## 학습지·수업 화면 만들기 (어느 폴더 세션이든 공통, 2026-11-30)
- 학습지·수업 화면을 새로 만들거나 크게 고칠 때는 어느 폴더에서 시작했든 `~/projects/classroom-hub/AGENTS.md`의 "학습지·수업 화면 제작 공통 규칙" 절을 먼저 읽고 따른다(규칙은 그 파일 한 곳에만 있다).

### Codex 위임 (2026-11-30 다시 씀)
- 그림도 Codex에 맡길 수 있다(이미지 생성으로만, 코드로 그리지 않게 지시문에 적는다). 학습지 규칙은 Codex도 classroom-hub `AGENTS.md`를 따른다.
- **파일을 고치는 일은 CLI로**: `codex exec -m gpt-6.2-sol -c model_reasoning_effort=max -s workspace-write -C <저장소> -o <스크래치패드>/codex-last.md - < 지시문파일`을 백그라운드로 돌리고, 끝나면 `git status`·`git diff --stat`으로 허용한 파일만 바뀌었는지 확인한다(플러그인은 임시 폴더에만 써서 저장소를 못 고친 일이 있었음). Astra는 `-m gpt-6.3-astra -c model_reasoning_effort=xhigh`.
- 읽기 전용 리뷰·조사는 `codex:codex-rescue` 플러그인(`--model gpt-6.2-sol`, `--effort`는 붙이지 않음. Astra는 `--model gpt-6.3-astra --effort xhigh`)이나 `-s read-only` CLI. `/codex:review`·`/codex:adversarial-review`는 config 기본값(sync.ps1이 맞춘 gpt-6.2-sol + max)으로 돈다.
- T3 Code 세션에서는 `delegate_task`(`codex`)를 우선하고 Sol `reasoningEffort: max`, Astra `xhigh`를 꼭 적는다. Codex가 쓴 파일에 UTF-8 BOM이 붙을 수 있으니 필요하면 "BOM 없는 UTF-8"을 지시한다.
- 6.2는 최신 Codex CLI가 필요하다("not supported when using Codex with a ChatGPT account" 오류면 `codex --version` 확인 뒤 사용자에게 묻고 PowerShell에서 `codex update`). 그 밖의 모델은 사용자가 지정할 때만, **gpt-6-luna는 사용 금지**(사용자가 콕 집을 때만).

### 제미나이 CLI 위임: `agy -p` (2026-12-01)
- `agy`(Antigravity CLI, `Get-Command agy`로 확인)가 있는 PC에서는 제미나이를 바로 부른다. 작업 폴더로 `Push-Location`(작업 공간 = 현재 폴더, 다른 폴더는 `--add-dir`) 뒤 `agy -p $p --model <모델> [--effort high] --mode accept-edits --output-format json --print-timeout 0`을 백그라운드로. 읽기 전용 리뷰는 `--mode plan`.
- 지시문은 스크래치패드 파일에 쓰고 `$p = Get-Content 파일 -Raw -Encoding utf8`로 넘긴다. `-p -`나 파이프(표준 입력)는 안 읽는다.
- 모델: 하이드로젠 `gemini-4-hydrogen-high`, 카본 `gemini-4-carbon-high`, 네온 `gemini-pro-orchestrator-neon`, 아르곤 `gemini-pro-orchestrator-argon`. 오케스트레이터 모델은 `--effort`를 붙이면 오류라 뺀다. 목록은 `agy models`.
- 결과 JSON의 `status`가 `SUCCESS`인지 보고 `response`만 읽는다. 끝나면 `git status`·`git diff --stat`으로 허용한 파일만 바뀌었는지 확인한다.
- 그림은 네온에게: 지시문에 "image-generator 결과를 끝까지 기다려 저장하기 전에는 답을 마치지 말 것"을 꼭 적는다(안 적으면 '기다리는 중'이라 답하고 파일 없이 끝남, 그때는 `-r <conversation_id>`로 이어 저장시킨다). `--mode accept-edits`는 명령 실행이 막혀 jpg→png 변환을 못 할 수 있으니 그림 의뢰는 `--mode`를 뺀다(`--mode auto`는 이 계정에서 안 됨).

### AI 협업 브릿지 `cc-bridge` (2026-12-01)
- 원본은 구글 드라이브 `내 드라이브\AI도구\cc-bridge\`(공개 저장소에는 올리지 않음), PC에 까는 자리는 본체 `~\.local\share\cc-bridge\` + 짧은 이름 `~\.local\bin\cc-bridge.cmd`.
- **설치 확인**: 브릿지가 필요할 때 `Get-Command cc-bridge`가 없고 드라이브에 그 폴더가 있으면, 그 폴더의 `설치방법.md`대로 복사·짧은 이름 만들기 후 `cc-bridge doctor --ping`으로 확인하고 사용자에게 알린다(드라이브 폴더에서 바로 실행하지 않음). 브릿지를 고치면 PC 사본과 드라이브 원본을 같이 고친다.
- `cc-bridge`가 있는 PC에서는 Codex와 협업·교차검증할 때 이것을 쓴다: `cc-bridge ask --agent <codex|agy|claude> --cwd "<작업폴더>" "<요청>"`(긴 지시는 `--prompt-file`, 기록은 `--save`·`--out "<경로.md>"`).
- 항상 읽기 전용으로 돌린다. 사용자가 파일 수정을 명시적으로 요청했을 때만 `--allow-write`.
- `parallel`·`crosscheck`·`debate`는 사용자가 직접 요청할 때만. 브릿지가 띄운 AI 안에서는 다시 브릿지를 못 부른다(`CC_BRIDGE_DEPTH`, 종료 코드 3).

## AI 브릿지 작업 (2026-11-15, 2026-12-01부터 보관용)
- **새 작업에는 쓰지 않는다** (2026-12-01 사용자 결정, `agy -p`·`cc-bridge`로 대신). 옛 T번호 기록은 지우지 않고, 지난 결정의 근거를 찾을 때나 사용자가 "브릿지 T번호 검토해 줘"처럼 콕 집을 때만 읽는다. `agy`가 없는 PC에서 제미나이에게 맡길 때만 아래 방식을 쓴다.
- 제미나이(Antigravity)에게 작업을 나눌 때는 비공개 저장소 `ai-bridge`(보통 `~/projects/ai-bridge`)를 쓴다. 프로젝트 저장소에는 협업 파일을 만들지 않는다.
- 작업 명세·보고는 `ai-bridge/projects/<프로젝트>/tasks/T번호/`. 새 작업을 만들면 `ai-bridge/CURRENT_TASK.txt`를 갱신한다.
- 제미나이에게 보낼 작업을 만든 **즉시** 백그라운드로 `python tools/claude/wait_argon.py projects/<프로젝트>/tasks/T번호`(ai-bridge에서)를 띄우고, READY면 바로 검토한다.
- 파일 이름의 `argon`(`report-argon.md`, `wait_argon.py`, `수정 담당: argon`)은 제미나이 담당 자리라는 뜻이다(아르곤 모델만이 아님, 이름은 바꾸지 않음).
- 사용자가 "브릿지 T번호 검토해 줘"라고 하면 그 폴더의 보고서를 읽고 검토한다.
- 브릿지 작업을 시작할 때만 `ai-bridge/COLLABORATION.md`(특히 1·8절)를 읽는다. 평소에는 읽지 않는다.

## 개인 스킬 (2026-12-05)
- Claude·Codex·제미나이 개인 스킬의 원본은 비공개 저장소 `agent-skills`(보통 `~/projects/agent-skills`) 한 곳이다. 스킬을 만들거나 고칠 때는 그 저장소에서 고치고 커밋·푸시한다. 각 AI의 스킬 폴더(`~/.claude/skills`, `~/.agents/skills`, `~/.gemini/config/skills`)를 직접 고치지 않는다(다음 동기화 때 덮어써짐).
- 어느 AI에 깔지는 그 저장소의 `skills.json`, 목록과 이유는 `README.md`. 멈출 스킬은 `_paused/`로 옮긴다(이미 깔린 사본은 손으로 지움).
- **T3 Code에서 일할 때**(총괄이든 위임받은 워커든)는 `t3-orchestration` 스킬을 따른다(역할·Workflows·공유 MD·검수·재개, 2026-12-05). 모델 선택·`delegate_task` 매개변수는 이 문서의 표대로.

## 유튜브 영상 받기: `yt-dlp` (2026-12-13)
- 유튜브 영상·소리 원본이 필요하면 화면 조작(컴퓨터 유스)이나 다운로더 앱 대신 `yt-dlp` 명령으로 받는다(`ffmpeg`·`ffprobe`도 함께 쓴다). 워커에게 맡길 때도 지시문에 이 명령을 적는다.
- 기본: `yt-dlp -S "res:720,vcodec:h264,acodec:m4a" --merge-output-format mp4 -o "$HOME\Videos\유튜브 저장\%(title)s [%(id)s].%(ext)s" <주소>` (분석용은 720p·H.264면 충분, 더 높은 화질은 필요할 때만). 받기 전에 그 폴더에 같은 `[영상 ID]` 파일이 있는지 본다. 한 구간만 필요하면 `--download-sections "*시작초-끝초"`, 정보만 볼 때는 `--skip-download --print "%(id)s %(duration)s %(height)s"`.
- `Get-Command yt-dlp`가 없는 PC에서는 사용자에게 묻고 `winget install -e --id yt-dlp.yt-dlp`와 `winget install -e --id yt-dlp.FFmpeg`로 깐다(깐 직후에는 새 셸에서 찾는다). 잘 되던 받기가 갑자기 실패하면 `winget upgrade yt-dlp.yt-dlp`부터 한다.
- 받은 영상·음원은 수업 준비·검증에만 쓰고, 저장소에 커밋하거나 다른 곳에 다시 올리지 않는다.

## 업무현황판 (구글 드라이브, 모든 PC 공통, 2026-11-20)
- 위치: 구글 드라이브 PC 앱의 `내 드라이브\업무현황\` (이 PC는 `G:`. 다르면 `Get-PSDrive`에서 설명이 Google Drive인 드라이브). 사용법은 그 폴더 README.md.
- 구조: `BOARD.md`(전체 한 줄 요약) + 업무마다 폴더 `<업무이름>\STATUS.md`(폴더 이름은 저장소·브릿지 프로젝트 이름과 같게). 메모는 그 폴더에 추가, 끝난 업무는 `_끝난업무\`로.
- **업무를 시작할 때** `BOARD.md`와 해당 업무 폴더의 `STATUS.md`를 읽고, "지난번엔 여기까지 / 못 정한 것"을 사용자에게 먼저 짧게 알린다. 해당 폴더가 없으면 만들자고 제안한다.
- **업무를 마칠 때(또는 큰 결정 뒤)** `STATUS.md`의 네 칸(지금 상태 / 정해진 것 / 논쟁점·열린 질문 / 작업 기록)과 BOARD.md의 그 줄을 고친다. 작업 기록은 `날짜 · PC: 한 일` 한 줄, 최근 것이 위로.
- 고치기 직전에 파일을 다시 읽고 필요한 부분만 고친다(다른 PC가 바꾼 내용을 덮어쓰지 않게). `(1)` 같은 사본이 있으면 합치자고 알린다.
- 학생 개인 정보·비밀번호·토큰은 적지 않는다. 드라이브 폴더가 안 보이면 사용자에게 Drive 앱 로그인을 확인해 달라고 한다.

## 답변 언어 (2026-11-29 사용자)
- 사용자에게 하는 모든 답변·요약·질문은 한국어로 쓴다. 영어로 대답하지 않는다.
- 코드, 명령어, 파일 경로, 고유 명사, 커밋 메시지처럼 원래 영어인 것은 그대로 둔다.
