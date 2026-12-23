# HANDOFF 지난 기록 (2026-11-15 에 HANDOFF.md 에서 옮김)

> 평소에는 읽지 않아도 됩니다. 옛 결정의 이유·고친 버그의 원인을 찾을 때만 필요한 절(예: `2-18`)을 검색해서 읽으세요.
> 지금 상태와 다음 할 일은 `HANDOFF.md`, 규칙은 `CLAUDE.md`.

## 0. 프로젝트 목표

충청북도교육청 업무 메신저 **"충북소통메신저"**(Windows PC 프로그램, 충북교육정보원 운영)로 받은 메시지를
실시간으로 수집해 AI가 중요도별로 요약해 알려주고, 이후 분석 · 캘린더 자동 등록까지 확장하는 Windows 11 프로그램.

- 사용자: 충북 교사 (비개발자). 설명은 한국어로, 쉬운 말로.
- 실행 환경: Windows 11, Python 3.10+ (2026-11-08 사용자 PC Python 3.10.6 에서 설치·테스트 통과 확인)
- AI: **OpenAI(GPT)와 Anthropic(Claude) 둘 다 지원해야 함** (`app/llm/` 의 공통 인터페이스 유지)
- 사용자는 **API 키 대신 구독(ChatGPT Plus / Claude Pro)으로 쓰기를 원함** → v0.2 에서 추가
- v0.6: 사용자의 MailDesk 0.3.0(네이버 메일 + ChatGPT 중요도 분석 + 알림, PyInstaller exe)을 분석해 기능을 통합.
  결정: 네이버만 / 비밀번호는 Windows 자격 증명 관리자 저장 / 메일 화면은 캘린더 옆 간단한 목록
- 메신저에는 공개 API가 없음. 메신저의 내부 파일·통신을 해킹하거나 우회하지 말 것.
  사용자 PC 화면에 이미 표시되는 정보(알림, 창 내용)만 읽는 방식으로 수집.

## 1. 현재 상태 (v0.6)

| 기능 | 상태 | 파일 |
|---|---|---|
| GPT / Claude 선택 호출, JSON 응답 파싱 | ✅ 완료 | `app/llm/*` |
| 중요도(긴급/중요/참고) 분류 · 요약 · 할 일 · 마감 · 일정 추출 | ✅ 완료 | `app/analyzer.py` |
| 하루 브리핑(digest) | ✅ 완료 | `Analyzer.digest` |
| 개인정보 가리기 (정규식 + 이름 목록) | ✅ 완료 | `app/redact.py` |
| SQLite 저장, 중복 방지, 실패 재시도 | ✅ 완료 | `app/storage.py`, `pipeline.retry_failed` |
| 보낸 사람 포함/제외 필터 | ✅ 완료 | `pipeline._allowed` |
| Windows 토스트 알림 (긴급·중요만) | ✅ 완료 (win11toast) | `app/notifier.py` |
| 일정 .ics 내보내기 | ✅ 완료 | `app/extensions/ics_export.py` |
| 테스트 GUI (tkinter) | ✅ 완료 | `gui.py` |
| 핵심 단위 테스트 (API 키 불필요) | ✅ 통과 | `tests/test_core.py` |
| ChatGPT 구독 연결 (Sign in with ChatGPT, PKCE·루프백·토큰 자동 갱신·Responses 스트리밍) | ⚠ 공식 문서대로 구현, 가짜 서버 테스트 통과, **실제 계정 미검증** | `app/llm/chatgpt_auth.py`, `chatgpt_plan_provider.py` |
| Claude 구독 연결 (`claude -p --output-format json`) | ⚠ 가짜 claude 로 테스트 통과, **실제 미검증** | `app/llm/claude_cli_provider.py` |
| 용도별 모델 슬롯 (분석/브리핑/대체), 사고 수준, AI 생략 규칙, 모델별 토큰 사용량 기록 | ✅ 완료 | `config.py`, `llm/factory.py`, `pipeline.build_pipeline`, `storage.usage` |
| 모델 설정 화면 (OpenClaw 설정 화면 참고) | ✅ 코드 완료, 화면 렌더링은 Windows 에서 확인 필요 | `gui.py SettingsDialog` |
| 테스트 53개 (API 키·네트워크·Windows 불필요) | ✅ 통과 (v0.6 기준) | `tests/` |
| **소통메신저 수집기 (eztalk.exe 창 읽기)** | ✅ Project Monday `messenger_watch.py` 에서 이식 (원본은 실제 메신저로 검증됨). 이 프로젝트 안에서는 **Windows 실행 미확인** | `collectors/eztalk_parse.py`, `eztalk_collector.py` |
| 원문·요약 보관: 이 PC / 구글 드라이브 따로, txt·md, 드라이브용 개인정보 가리기, 실패 시 대기 폴더 | ✅ 완료 (테스트) | `extensions/archive.py` |
| **바탕화면 캘린더** (월간 보기, 입력·수정·삭제, AI 제안→확정/무시, 원문 쪽지 보기, 공휴일, 이동·크기 조절·기억, 두 모니터, 트레이, 자동 실행) | ✅ 화면·데이터는 브라우저로 끝까지 확인. **Windows 위젯 창(widget.py)은 실행 미확인** | `app/desktop_calendar/` |
| 네이버 메일 수집 (IMAP EXAMINE + BODY.PEEK, UIDVALIDITY/UID 커서, 시작일 이후, 50통·2MB 제한, 틀린 비번이면 멈춤) | ✅ 가짜 IMAP 서버로 테스트. **실제 네이버 계정 미확인** | `collectors/naver_mail.py`, `mail_content.py` |
| 쪽지·메일 공통 AI 분석 (학교 업무 관련성, 원문 인용 근거 확인, 글 속 지시 무시, JSON 스키마 강제) | ✅ | `analyzer.py` (SCHEMA, quote_found) |
| 알림 규칙 (범위·긴급만·출처·소리·방해금지·미리보기 숨김·처리 완료 제외) | ✅ | `notify_policy.py` |
| 한 프로그램 실행기 (쪽지·메일 스레드 → 큐 → AI 한 줄 처리, 10분마다 실패분 재시도) | ✅ | `runner.py` |
| 캘린더 옆 '받은 소식' 탭 (중요도순, 거르기, 상세·원문·근거, 처리 완료, 상태 표시, 지금 확인) | ✅ 브라우저로 끝까지 확인 | `desktop_calendar/` |
| 설정 화면 메일·알림·학교 정보 탭 | ✅ 코드 완료, **tkinter 화면은 Windows 에서 확인 필요** | `gui.py` |
| 옛 DB 자동 업그레이드 (칸 추가) | ✅ | `storage._migrate` |
| Windows 알림 센터 수집기 | 예비용 (소통메신저는 알림 센터 대신 자체 창을 띄우므로 기본은 eztalk) | `collectors/windows_notification.py` |

## 2. 다음 할 일 (우선순위 순)

### 2-0. 구독 연결 실제 검증 ← 메신저 없이도 바로 가능
- `python main.py chatgpt-login` → `chatgpt-models` → `python main.py --provider chatgpt_plan test`
  - 확인할 것: 첫 로그인 콜백에 `client_id`(oaiapp_...)가 오는지, ID 토큰 검증
    (`OIDC_DISCOVERY_URL` 응답 여부 — 실패 시 대체 jwks 주소 사용 중, 실제 값 확인 필요), 토큰 갱신
  - 공식 문서: https://developers.openai.com/siwc/token-sharing-open-source (sign-in, models-and-inference,
    preview-limitations, profiles-and-sessions, errors-and-recovery)
  - 이 경로 제약: `/v1/responses` 만, `store:false`, `stream:true`, system 메시지 대신 `instructions`,
    `temperature`·`max_output_tokens` 금지. 한도 초과 시 `subscription_sharing_usage_limit_exceeded`.
  - UI 가이드(https://developers.openai.com/siwc/ui-ux-guidelines)에 맞춰 "Using ChatGPT plan" 표시와
    사용량 관리 링크를 화면에 넣을 것.
  - 대상은 "오픈소스·로컬 실행 앱". 소스를 GitHub 공개 저장소로 올려 두는 것을 권장.
- Claude: `claude` 로그인 후 `python main.py --provider claude_cli test`
  - Windows 에서 `claude` 가 `claude.cmd`/`claude.exe` 로 잡히는지, `--system-prompt`·`--max-turns` 옵션이
    현재 버전에서 그대로 동작하는지 확인. 환경변수 ANTHROPIC_API_KEY 는 자동 제거함(구독 과금 유지).
  - 구독 로그인 토큰을 꺼내 직접 API 를 호출하는 방식은 Anthropic 약관 위반 → 절대 구현 금지.

### 2-0b. 모델 설정 확인
- ChatGPT 구독 경로에서 `reasoning: {"effort": ...}` 가 허용되는지 확인 (preview-limitations 의 금지 목록에는 없음).
  거부되면 `chatgpt_plan_provider.py` 에서 해당 필드를 빼고 화면 문구 수정.
- Claude 경로(API 키·claude_cli)에는 사고 수준이 아직 적용되지 않음 (필요 시 추가).
- 분석 결과 저장 시 `analyses.provider/model` 에 **실제로 답한 모델**(대체 모델 포함)이 기록됨.

### 2-1. 메신저 수집기 실사용 확인 (v0.4 에서 방식 확정)
- 방식: Project Monday 와 동일. `eztalk.exe` 의 `TFrmAlarm`(알림)·`TFrmViewNote`(보기) 창을
  EnumWindows 로 찾고 `uiautomation` 으로 Text/Custom/Edit 컨트롤 글자를 깊이 우선으로 읽음.
- 확인 순서: `python main.py messenger-check --raw` (쪽지 창 열어 둔 상태) → `python main.py watch`
- 원본 대비 바뀐 점: (1) Collector 인터페이스(collect_once 한 바퀴 = Monday `_loop` 한 바퀴 + Batch),
  (2) 본문 줄별 조각에 '보안' 단어가 있으면 보안 쪽지로 잘못 판단하던 문제 수정 (`parse_view`),
  (3) 이미 처리한 쪽지 기록은 messenger_seen.json 대신 SQLite (source='eztalk', external_id=key) 로.
- 처음 보는 메신저 창 종류는 `data/messenger_unknown.log` 에 이름만 기록됨 (내용 없음).

#### (참고) 이전 계획: 수집 방식 확정 ← 가장 먼저
메신저를 설치한 뒤 아래를 확인:
1. `python main.py list-apps` 에 메신저 알림이 보이는가?
   - **보인다** → 알림의 `texts` 배열 구조(제목=보낸 사람? 본문 잘림 여부?)를 확인해
     `WindowsNotificationCollector.collect_once` 의 sender/body 분리 로직 수정.
   - **안 보인다** (자체 팝업) → `app/collectors/uia_collector.py` 신규 작성:
     `pywinauto` (backend="uia") 로 메신저 창/팝업의 텍스트 컨트롤을 읽는 `Collector` 구현.
     Inspect.exe / `pywinauto` 의 `print_control_identifiers()` 로 컨트롤 구조 파악.
   - 둘 다 어렵다 → 최후 수단으로 메신저 창 영역 캡처 + OCR(Windows.Media.Ocr, 한국어) 수집기.
2. 알림에는 본문 앞부분만 나오는 경우가 많음 → 필요하면 알림 수집 + UIA로 전체 본문 보강.
3. 새 수집기도 `Collector` 를 상속하고 `Message(source=..., external_id=...)` 를 넘기면
   나머지 파이프라인은 수정 없이 동작함.

### 2-1c. 메일 실제 확인 (v0.6)
- `8_메일연결.bat` → `python main.py mail-check` 로 실제 네이버 계정에서: 로그인, EXAMINE, SEARCH SINCE, BODY.PEEK 동작,
  한글 제목/본문(EUC-KR·UTF-8) 디코딩, 첫 연결 시 오늘 메일만 오는지 확인.
- keyring 이 Windows 자격 증명 관리자에 저장되는지 (`제어판 > 자격 증명 관리자 > Windows 자격 증명 > cb-messenger-ai:naver-mail`).
- ChatGPT 구독 경로에서 `text.format: json_schema(strict)` 가 받아들여지는지 (MailDesk 는 같은 방식 사용). 400 이면 자동으로 형식 없이 다시 요청함.
- 출처: MailDesk 코드는 참고만 했고 그대로 복사하지 않음 (exe 에서 구조·프롬프트·설정값만 확인).

### 2-1b. 바탕화면 캘린더 Windows 확인 (v0.5)
- 방식: pywebview(WebView2) 테두리 없는 창 + Win32 로 HWND_BOTTOM 고정, WS_EX_TOOLWINDOW(작업 표시줄 숨김).
  진짜 배경 속(WorkerW)에 넣으면 마우스·키보드 입력이 안 들어가서 일부러 이 방식을 씀.
- 확인할 것: (1) `transparent=True` 가 이 pywebview 버전에서 Windows 에서 먹는지 (안 되면 배경이 불투명할 뿐 동작은 정상),
  (2) 배율 125%/150% 모니터에서 끌기·크기 조절 좌표 (JS 화면 좌표 × devicePixelRatio 로 실제 픽셀 변환),
  (3) Win+D 뒤 다시 나타나는지 (`Host._keep_on_desktop`, 1초 주기), (4) 두 번째 모니터로 옮기기,
  (5) `api.win(action, ...args)` 가변 인자가 pywebview js_api 로 제대로 넘어오는지.
- 화면만 고칠 때: `calendar.html` 을 브라우저로 열면 MockAPI(예시 데이터)로 동작.
- Lively Wallpaper(GPL-3) 로 진짜 배경에 띄우려면: calendar.html 을 로컬 HTTP 서버로 서빙하고
  window.pywebview.api 대신 fetch 로 CalendarAPI 를 부르는 얇은 어댑터를 추가하면 됨 (키보드 입력은 Lively 에서 확인 필요).
- 공휴일: `holidays_kr.json` 에 해마다 추가 (2026·2027 은 월력요항 기준으로 넣어 둠).

### 2-2. 상시 실행 프로그램으로 만들기
- 시스템 트레이 아이콘 (`pystray`): 감시 시작/중지, 오늘 브리핑, 설정 열기, 종료
- 감시는 백그라운드 스레드에서 `Collector.run_forever` 실행
- Windows 시작 시 자동 실행 (시작프로그램 폴더 바로가기 또는 작업 스케줄러)
- 설정 화면 GUI (API 키, 제공자, 필터, 가릴 이름) → `.env` 저장
- 정해진 시각(예: 08:30, 15:30) 자동 브리핑 알림

### 2-3. 설치 파일(.exe) 만들기 — v0.6.1 에서 1차 완료
- `packaging\build.bat`: PyInstaller(`cbm.spec`, onedir, CBMessengerAI.exe 창 없음 + cbm.exe 콘솔) → Inno Setup(`installer.iss`, 사용자 권한 설치)
- 설치판의 사용자 자료는 `app/paths.py` 가 `%LOCALAPPDATA%\cb-messenger-ai\` 로 보냄 (첫 실행 때 .env.example 복사)
- 남은 것: 코드 서명(SmartScreen 경고), 다른 PC 설치 확인
- **자동 업데이트 (v0.7.0)**: `app/updater.py` (GitHub Releases latest → `CBMessengerAI_Setup_*.exe` 자산, SHA-256 = 자산 `digest` 또는 `.sha256` 자산, 없으면 거부) → `CalendarAPI.update_check/update_install` → ⚙ 메뉴. 설치는 `/SILENT /CLOSEAPPLICATIONS` 로 띄우고 앱은 `Host.quit()` 로 종료, 설치가 끝나면 `installer.iss` 의 `Check: WizardSilent` 줄이 캘린더를 다시 켬. 배포: `packaging\release.bat`. 저장소는 2026-11-09 공개로 전환함.
  - 학교망(Somansa 보안 장비)이 GitHub HTTPS 를 중간 검사 → certifi 로는 연결 거부. updater 는 `truststore`(Windows 인증서 목록) 사용 (v0.7.1). ChatGPT·OpenAI 주소는 검사 대상이 아니었음 (2026-11-09 확인)
  - 미확인: 실제 Release 로 설치판 → 새 버전 업데이트 한 바퀴 (Windows 에서 확인 필요)
- API 키는 `.env` 대신 Windows 자격 증명 관리자(`keyring`)에 저장 권장

### 2-4. 캘린더 자동 등록 (확장)
- 현재: 바탕화면 캘린더(로컬 DB) + `.ics` 내보내기. 다음 단계로 확정된 일정을 외부 캘린더로 동기화:
  - `google_calendar.py` (Google Calendar API, OAuth 데스크톱 앱)
  - `outlook_calendar.py` (Microsoft Graph)
- 자동 등록 전 **사용자 확인 단계** 필수 (AI가 날짜를 잘못 계산할 수 있음)
- 이미 등록한 일정은 DB에 기록해 중복 등록 방지 (analyses 테이블에 `calendar_synced` 컬럼 추가 등)

### 2-5. 분석 기능 확장
- 주간/월간 통계 (보낸 사람별·분류별 건수, 마감 지난 할 일)
- 할 일 완료 체크 (todos 테이블)
- 여러 메시지를 모아 한 번에 분석해 API 비용 절감 (batch)

### 2-6. 대체 모델(Claude) 점검 — 2026-11-09
- 학교 PC: GPT 한도 도달 시 Claude 로 안 넘어갔음. 원인: `claude` 명령 없음(데스크톱 앱 안의 claude.exe 는 로그인 안 됨·버전별 경로라 쓰지 않음). 대체 모델 준비 실패가 로그 경고로만 남고 화면엔 안 보였음.
- 수정: FallbackProvider 가 대체 모델을 나중에 다시 준비(설치 후 재시작 불필요), 캘린더 상태줄에 `ai_fallback_error` 경고, 분석 실패 이유 표시, `find_claude()` 가 `~/.local/bin/claude.exe`·npm 위치도 찾음, claude 실행 시 창 숨김(CREATE_NO_WINDOW), '로그인 안 됨' 안내 문구.
- 남은 것: 사용자가 Claude Code 설치(`irm https://claude.ai/install.ps1 | iex`)·로그인 후 실제로 넘어가는지 확인.

### 2-7. 설정 화면 새로 만들기 · Claude 로그인 버튼 · 밝은 테마 투명도 — 2026-11-10
- **설정 화면**: tkinter 대화상자 대신 `app/desktop_calendar/settings.html`(캘린더와 같은 CSS 변수·버튼 모양, MockAPI 내장) + `settings_api.py`(SettingsAPI) + `settings_window.py`(pywebview 창).
  - 캘린더 ⚙ → 설정 열기: 같은 프로그램 안에서 창을 하나 더 띄움(`webview.create_window` 를 시작 뒤 다른 스레드에서 불러도 됨 — 이 PC 에서 확인). 저장하면 `restart_watch()` 로 바로 적용. 이미 열려 있으면 그 창을 앞으로.
  - 따로 열기: `python main.py settings` / 시작 메뉴 "설정" (이때는 저장 뒤 '감시 다시 시작' 필요). 옛 tkinter 화면은 `gui`(테스트 화면)로 남김.
  - 창 제목 줄은 DWM 속성(20)으로 테마에 맞춤. 배율 125% 모니터에서 900x760 논리 크기로 정상 표시 확인.
  - .env 에 쓰는 값은 모두 한 줄로 정리(줄바꿈으로 다른 설정 줄을 끼워 넣지 못하게), 모델 spec 은 제공자 목록·글자 종류 검사.
  - 화면 파일은 Codex(gpt-5.6-sol)가 `settings_spec.tmp.md` 지시서대로 작성 → Claude 가 검토·수정(로그인 뒤 안내 문구 지우기, 실제 창에서 가짜 값 안 보이게, 여백·스크롤바).
    Codex 플러그인에 긴 한국어 지시문을 직접 넘기면 따옴표 때문에 셸 오류가 남 → **지시문을 파일로 쓰고 "그 파일을 읽어라"고 짧게 호출**할 것.
- **Claude 로그인**: [AI 연결] 탭. `claude auth status`(JSON: loggedIn, email, subscriptionType)로 상태, `claude auth login` 을 새 콘솔로 띄워 로그인, 미설치면 공식 설치 명령을 보이는 PowerShell 창으로 실행. 로그인 파일은 읽지 않음.
- **밝은 테마 투명도**: `applyOpacity` 가 `--bg` 를 html 에 넣었는데 `body.light` 가 `--bg` 를 다시 정해 가려졌음 → body 에 넣도록 수정. 밝은 테마의 메뉴·대화상자는 불투명 배경 고정.
- Codex 교차 검토(gpt-6-astra) 지적 4건 반영: 모델 목록 동시 조회 잠금, 저장 뒤 감시 재시작 실패 이유를 화면에 표시(`restart_error`), 저장 기준은 '보낸 값', 폴더 경로의 연속 공백 보존.
- Codex 플러그인 팁: `review --model <모델>` 로 검토 모델을 고를 수 있음(도움말엔 없음) — 학교 PC 는 `--model gpt-6-astra`. `task --prompt-file <파일>` 로 긴 지시문을 파일로 넘길 수 있음.
  학교 PC 의 `~/.codex/config.toml` 기본 모델이 `gpt-6.1-sol` 이면 모델을 안 붙인 호출이 전부 실패함(계정 미지원).
- 남은 것: 설치판(v0.8.0)으로 빌드해 settings.html 이 포함되는지·시작 메뉴 "설정"이 새 화면을 여는지 확인, 실제 Claude 로그아웃 상태에서 [Claude 로그인] 버튼 한 바퀴.

### 2-8. 예전 쪽지를 다시 열면 새 쪽지로 또 분석되던 문제 — 2026-11-10
- 원인: 쪽지 중복 판단이 (1) 수집기 Batch 의 30분 기억, (2) DB 의 external_id(보낸 사람+본문 앞 40자 해시)뿐이었음. 다시 열면 본문 줄바꿈·잘림 차이로 해시가 달라지거나, 감시를 켜기 전에 받은 쪽지라 DB 에 없어서 새 쪽지로 처리됨.
- 고침 1 (`Pipeline._seen_before` + `Storage.find_similar_message`): 쪽지는 저장 전에 같은 보낸 사람의 저장된 쪽지와 본문을 비교(공백·[제목] 줄·끝의 '…' 무시, 한쪽이 다른 쪽의 앞부분이면 같음). 같으면 저장·분석 안 함. 더 긴 본문이면 본문만 보충. 15자 미만 짧은 말("확인했습니다")은 진짜로 또 올 수 있어 비교하지 않음.
- 고침 2 (`eztalk_parse.sent_time` / `is_reopened_old`): **보기 창**에 적힌 보낸 시각이 감시를 켠 때보다 10분 넘게 이르면 다시 열어 본 옛 쪽지로 보고 건너뜀. 알림 창은 언제나 새 쪽지. 시각을 못 읽으면 새 쪽지로 처리.
- 사용자 PC 확인 필요: 실제 보기 창의 보낸 시각 글자 형식(`messenger-check --raw` 로 볼 수 있음)이 `sent_time` 이 읽는 형식인지. 보기 창의 첫 시각 모양 글자를 보낸 시각으로 쓰므로, 머리글보다 본문이 먼저 읽히는 창이면 오판 가능.

### 2-9. 다른 캘린더 파일에서 일정 가져오기 — 2026-11-10
- `app/extensions/calendar_import.py`: `parse_file(path, mapping)` → {kind: ics|table|weekly|text, events, warnings, columns, mapping}. 엑셀은 openpyxl 없이 zip 안 XML 을 직접 읽음(설치판 부품 추가 없음). 옛 .xls 는 안내만.
  - 표: 머리글 글자(날짜·행사명·시간·장소·비고 등)로 칸을 짐작, 머리글이 없으면 날짜가 가장 많은 칸·가장 긴 글 칸. 화면에서 칸을 바꾸면 mapping 으로 다시 읽음.
  - 주간 달력: 어제(11-09) 일회용 `import_calendar.py`(git 제외)의 규칙을 옮김. 시각에 오전·오후가 없고 1~6시면 오후로 봄(학교 일정).
  - 기간 일정('11.20~11.22', ics 종일 여러 날)은 하루씩 나눔(31일 넘으면 첫날만 + 메모). ics 반복 일정은 첫 번째만 + 경고.
- 저장: `calendar_events.import_batch` 칸 추가(_NEW_COLUMNS), origin='import', status='confirmed'. 같은 날짜·제목·시작 시각이 있으면 건너뜀. 한 묶음은 한 트랜잭션.
- API(CalendarAPI): `import_pick`(파일 고르기) → `import_preview(path, mapping)`(token·dup 표시) → `import_apply(token, indexes)` → `import_undo(batch)`. 마지막 묶음은 prefs.last_import.
- 화면(calendar.html): Codex 에 맡겼으나 ChatGPT 사용 한도로 중단(2026-11-10 12:41 까지) → Claude 가 직접 작성. 미리보기·480x360 창·실제 pywebview 창에서 가져오기→넣기→되돌리기 확인.
  **Codex 교차 검토는 아직 안 받음** — 한도가 풀리면 `review --scope working-tree --model gpt-6-astra`(학교 PC) 또는 커밋 범위로 받을 것.
- 남은 것: 실제 학교 엑셀·구글 캘린더 .ics 로 한 번 넣어 보기.

### 2-10. AI '자세히' 정리 · 다시 분석 · 일정↔원문 — 2026-11-10
- 사용자: '요약이 너무 간략하다'. summary(1~2문장)는 목록·알림용으로 그대로 두고 **details**(문자열 배열 3~6줄) 를 분석 형식에 추가.
  - 함께 바꾼 곳: `analyzer.SYSTEM_PROMPT`([자세히 details] 절)·`SCHEMA`(required 포함)·`_normalize`, `models.Analysis.details`, `storage`(analyses.details 칸 + _NEW_COLUMNS, add_analysis, get_message), `api.item`, `calendar.html`.
  - 지어낸 숫자 거르기: `clean_details()` — 원문이나 AI 가 이미 바꿔 적은 마감·일정 날짜에 없는 숫자가 든 줄은 뺌(인용 확인처럼 엄격하지 않은 가벼운 안전장치).
  - 실제 AI(claude_cli:opus, 가상 쪽지)로 확인: 요청·기간·장소·제출·양식·문의 6줄이 원문대로 나옴.
- 받은 소식 상세 화면: '자세히' 목록, [다시 분석](`CalendarAPI.reanalyze` → `Pipeline.reanalyze`: 새 결과가 나온 뒤에만 예전 분석을 지움, 알림 없음, 같은 일정은 다시 제안 안 함. 감시와 다른 DB 연결로 실행), 분석 모델 표시, 캘린더 일정 누르면 그 달로 가서 일정 창 열기.
- 일정 창: AI 가 만든 일정이면 원래 쪽지 위에 [원문 자세히 보기 ›] → 받은 소식 상세 화면.
- 예전 분석에는 details 가 없음 → 화면에 '[다시 분석]으로 만들 수 있다' 안내. 한꺼번에 다시 분석하는 기능은 만들지 않음(AI 사용량).

### 2-11. 내가 보낸 쪽지 빼기 — 2026-11-10
- 사용자가 보낸 쪽지(보낸 뒤·보낸 쪽지함에서 연 보기 창)도 보낸 사람이 본인으로 읽혀 새 쪽지로 분석됨.
- `MY_NAMES`(설정 화면 학교 정보 탭 '메신저에 표시되는 내 이름', 쉼표 여러 개) + `Pipeline.is_from_me`: 쪽지(eztalk)만, 공백·끝의 '선생님/님' 을 뺀 이름이 **정확히** 같을 때만 저장·분석·알림 안 함. EXCLUDE_SENDERS(일부 일치)와 별개.
- 창의 '보낸 쪽지' 표시로 거르는 방법은 실제 창 글자를 확인하지 못해 넣지 않음 (받은 쪽지를 잘못 거를 위험). 필요하면 보낸 쪽지를 연 채로 `messenger-check --raw` 로 확인 뒤 추가.

### 2-12. 메모 기능 (브랜치 feature/memo) — 2026-11-10
- 동료 제안: 캡처를 캘린더에 붙여 넣으면 AI 가 정리한 메모가 되고, 그 메모를 일정으로. 사용자 결정: 캘린더 옆 '메모' 탭 / 읽는 방식 선택(이 PC 글자 인식 = 기본·권장, 캡처를 AI 에 그대로) / 종류는 AI 가 고르고 사람이 수정 / 캡처 이미지 보관 / 되돌리기 대비.
- 되돌리기 대비: 브랜치에서 작업, 새 표(memos)·새 칸(calendar_events.memo_id)·새 폴더(data/메모)만 추가, 설정 MEMO_ENABLED 로 끄면 탭이 사라짐, v0.8.3 태그·설치 파일 그대로.
- 확인된 사실 (2026-11-10, 학교 PC): Windows.Media.Ocr 한국어 인식기가 기본으로 있음(winrt 패키지는 win11toast 와 함께 이미 설치). ChatGPT 구독(/v1/responses 의 input_image)·Claude 구독(claude -p --input-format stream-json 의 image 블록) 모두 이미지 입력 동작.
- 구현: `app/ocr.py`, `app/memo.py`(MEMO_PROMPT·MEMO_SCHEMA·organize), `LLMProvider.complete_json_image`(chatgpt_plan·claude_cli·Fallback), storage memos CRUD, CalendarAPI memo_* (계약은 memo_spec_common.tmp.md — git 제외), calendar.html 메모 탭, 설정 화면 메모 켜기·기본 읽는 방식.
  GPT(Codex gpt-5.6-sol) 두 개가 뒷단·화면을 동시에 작성하다 ChatGPT 사용 한도(18:44 까지)로 마무리 직전 멈춤 → Claude 가 검토·테스트·실제 창 확인 후 다듬음. 두 작업을 같은 순간에 시작하면 Codex 플러그인 브로커가 충돌함 → 몇 초 띄워서 시작할 것.
- `clean_details`: '오후 3시'→'15:00' 같은 24시간 표기와 ':00'·':30' 분을 지어낸 숫자로 보지 않게 고침.
- 시험판: `__version__ = "0.9.0-beta.2"` (updater.is_newer 가 '같은 번호의 정식판 > 시험판' 으로 보게 고침 → 정식 v0.9.0 이 나오면 시험판에서도 업데이트가 뜸). GitHub 배포 안 함, 이 PC 에만 설치 파일.
  빌드된 프로그램에서 `cbm.exe ocr-check <이미지>` 로 글자 인식 동작 확인. beta.2: 펼친 목록(select option)이 흰 바탕+흐린 글자로 보이던 문제(color-scheme 없음) 수정.
- GPT 가 남긴 `.agent-pytest-api-review/`, `.tmp-pytest-root/` 폴더는 권한 문제로 못 지움 (.git/info/exclude 에 넣음, 동작 영향 없음).
- 2026-11-11: 사용자 요청으로 main 에 합쳐 **v0.9.0** 정식 배포 (실사용 전).
  GPT 교차 검토 1차(gpt-6-astra, main 대비 전체) 7건 + 2차(gpt-5.6-terra, 고친 부분) 3건 모두 반영:
  캘린더 첫 화면이 memo_status(전엔 create_provider → ChatGPT 모델 목록 인터넷 요청)를 기다리던 것 → 설정의 제공자 이름만 보고 판단·첫 화면 뒤에 읽음 /
  일정으로 넣기 때 같은 일정이 있으면(제안·무시 포함) 그 일정을 확정하고 적어 넣은 끝 시각 반영 / 다시 정리의 상대 날짜는 메모 created_at 기준 /
  설정 저장 뒤 Host.settings_changed → 화면 calendarSettingsChanged 로 메모 상태 다시 읽기 / clean_details 시각 예외는 원문의 시각 표현(오후·PM·3 PM·오전 12시·자정)에만 /
  Pillow 를 모든 환경 의존성으로 / GIF 를 고르기·붙여 넣기·끌어다 놓기 모두 허용.
- `updater.is_newer`: 같은 숫자면 시험판(0.9.0-beta.N) < 정식판(0.9.0).

### 2-13. 쪽지 본문 대신 보낸 사람 소속 줄이 저장되던 문제 — 2026-11-11
- 증상: 원문 보기에 '- 312(교실) / 070-… / 담당 / 1-2담임' 같은 줄만 있음 (2026-11-10~11 에 5건쯤). AI 요약도 그 줄만 보고 함.
- `messenger-check --raw` 로 확인한 실제 보기 창(TFrmViewNote) 글 순서: 받은쪽지 · 제목 · '보낸사람 :' · 이름 · **소속 줄** · '- 소속 줄' · 시각(11월06일16시57분) · 받는사람·인원·이름들 · ※「정보통신망…」 안내문 · **본문 덩어리** · 줄별 조각.
- 원인: 창이 막 열려 본문·시각이 아직 안 채워진 순간에 읽음 → 본문 후보에 소속 줄만 남아 '가장 긴 글' 로 뽑힘. 시각도 못 읽어서 옛 쪽지(11/06) 다시 열기 거르기도 못 함.
- 고침(`eztalk_parse.parse_view`): 이름 뒤 3줄 중 '/' 2개 이상인 소속 줄과 '- ' 붙은 같은 줄은 본문 후보에서 뺌, '받는사람' 목록 구역은 뺌, ※ 안내문 뒤에 글이 있으면 그 뒤만 본문 후보.
  (`eztalk_collector`): 새로 뜬 보기 창이 본문 없음 또는 시각 없음이면 넘기고 다시 읽음(최대 5번). stats 를 창 찾기보다 먼저 만들어 시작 때 AttributeError 나던 것 고침.
- 이미 잘못 저장된 쪽지는 자동으로 고쳐지지 않음 (메신저 창으로만 원문을 다시 읽을 수 있음).

### 2-14. 능동 비서 '오늘 할 일 순서' + 중복 일정 제안 (브랜치 feature/today-plan, 0.10.0-beta.N) — 2026-11-11~
- 계획: `docs/계획_능동비서_중복제안.md` (단계표·DB 규칙·Codex 검토 기록 27건). 시험판만 GitHub 에 (브랜치 + pre-release), main·정식 latest 는 사용자 승인 전엔 안 건드림.
- 1단계 완료: 버전 0.10.0-beta.1 / `updater.check_latest` 가 태그 이름이 시험판(`-`)이면 건너뜀 (단, 이미 배포된 0.9.0 엔 이 방어가 없으니 Release 의 pre-release 표시는 꼭 확인) /
  `Storage` 첫 백업: 0.9.0 DB(user_version 0)를 처음 열 때 구조 변경 전에 `data/backup/messages-before-0.10.db` 로 SQLite 백업, 실패하면 user_version 을 안 남겨 다음에 다시 시도, 동시에 열어도 먼저 만든 백업을 덮지 않음 (Sol 검토 2건 반영) /
  `app/event_match.py` 중복 판정 규칙(same/maybe/different, AI 없음, Terra 작성·Claude 검토). 아직 어디서도 쓰지 않음 → 다음 A2a(event_sources·dup_of 저장).
- A2a 완료: `Storage.suggest_event`(AI·메모 일정 제안의 새 입구: created/linked/asked/skipped, 한 트랜잭션) · `resolve_duplicate`(replace/separate/ignore) · 새 표 `event_sources`(일정↔원문 여러 개) · 새 칸 `calendar_events.dup_of`(ON DELETE SET NULL). Terra 작성, Sol 검토 3건 반영(같은 원문 속 오전·오후 회의, 묻는 중인 제안에 새 시각 채우기, add_message 실패 뒤 열린 트랜잭션 rollback). **아직 pipeline·화면은 옛 add_calendar_event 를 씀** → 다음 A2b(진입 경로 5곳 + confirm_all).
- A2b 완료: pipeline `_suggest_events`(reanalyze 포함)·메모 정리·메모 다시 정리가 `suggest_event` 사용, `memo_to_event` 는 `Storage.add_event_from_user`(같은 일 1개면 그 일정 확정, 아니면 새로 확정 + 비슷한 AI 제안에 dup_of), `confirm_all` 은 dup_of 제안 건너뜀, `confirm` 은 dup_of 제안을 '따로 등록', API `resolve_duplicate`·`event_sources`, `_public` 에 dup_of. **화면(calendar.html)은 아직 dup_of 를 모름** → 다음 A2c(묻기 3버튼·관련 원문·MockAPI).
- A2c 완료: 화면 — 묻기 제안에 '기존 일정과 같은 일 같아요' + 기존 일정·바뀐 것(날짜·시각·장소, 제목은 말만 바뀌는 경우가 많아 비교 안 함) + [바꾸기][따로 등록][무시], 일정 창에 '관련 원문 N건 더'(누르면 그 쪽지·메모로), 모두 확정 때 남겨 둔 건수 안내. `CalendarAPI.suggestions` 가 묻기 제안에 기존 일정(`dup`)을 붙여 줌. MockAPI 에 예시(id 9). 브라우저 미리보기로 확인. **Windows 실제 창·실제 쪽지로는 미확인.** 다음: A2d(날짜 바뀐 변경·취소 공지) 또는 beta.1 배포.
- A2d 완료: 날짜 바뀐 공지('19일에서 20일로 연기' — 옛 날짜→새 날짜를 잇는 말이 있을 때만) → 그 일정에 '날짜가 바뀐 것 같아요' 묻기(`dup_kind='change'`), 취소 공지('20일 ○○ 취소' — 일정 이름 30글자 안에 취소 표현, '신청 취소·취소하지 않·취소 시' 제외, 후보 1개일 때만) → '(취소?) …' 묻기(`dup_kind='cancel'`, [일정 취소][그대로 두기], 취소는 지우지 않고 dismissed + 6초 [되돌리기]). 원문은 이 PC 안에서 비교만. `event_match.date_mentions`(연도·앞 날짜 문맥, '3.5시간·1~2일·3일간' 제외). Terra 작성, Sol 검토 7건 중 6건 반영.
  - 알려진 한계(기각): 0.9.0 으로 되돌리면 '(취소?) …' 묻기 제안이 보통 제안으로 보이고 '모두 확정'에 확정될 수 있음 (자료 손실 없음, 막으려면 별도 표가 필요해 보류).
- 0c 완료: `packaging/release.bat` 이 버전에 '-' 가 있으면 시험판으로 — main 에서는 거부, 커밋 안 한 변경·push 안 한 커밋·이미 있는 태그면 멈춤, gh 는 `--prerelease --latest=false --target <브랜치>`, 수동은 URL 에 `target=`(인코딩)·`prerelease=1` + 'pre-release 체크 확인' 안내. 이 PC 에 Inno Setup 6 을 winget(사용자 범위)으로 설치함, gh 는 없음.
- 2026-11-11: 0.10.0-beta.1 설치 파일을 이 PC 에서 빌드(`cbm.exe --provider fake test` 정상), feature/today-plan push, GitHub pre-release 로 배포(수동 업로드).
- A2 때 주의: 시각 없는 새 일정은 같은 날 오전·오후 같은 이름 회의 둘 다 same 으로 나옴 → 후보가 2개 이상이면 자동으로 묶지 말고 묻기.

### 2-15. 달력 칸 높이 · 받은 소식 목록 순서 (feature/today-plan) — 2026-11-12
- 달력 칸: Codex(astra)와 따로 연구 → 같은 결론. 구현은 Codex(gpt-5.6-terra), Claude 검토·실제 창 확인.
  · 한 화면에 맞춤(기본 `calendar_layout: fit`): 6주 모두 보이되 주마다 '그 주 가장 많은 하루 일정 수'로 필요 높이를 정해 남는 높이를 바쁜 주에 나눔(`fitRowHeights`). 사용자 실제 11월(하루 11건)도 '+더' 없이 다 보임.
  · 넓게 보기(`expanded`, `calendar_lines` 4/6/8): 바쁜 주가 그 줄 수만큼 커지고 `#gridScroll` 만 세로 스크롤, 오늘 주로 이동.
  · (beta.2 사용자 제보 '칸 크기 조절이 안 됨') 원인: 넓게 N줄이 '일정이 N개 넘는 주만' 키워서 창 높이 700~900px 에서는 맞춤·4·6·8줄이 모두 같은 높이였음. 수정: 넓게 보기는 모든 주를 N줄 높이(창이 더 크면 고르게 나눈 높이)로 똑같이 맞춤 (`layoutGrid`).
  · (beta.3 빌드 전 Codex 교차 검토) 넓게 보기에서 맨 아래로 스크롤한 채 주 경계를 위로 끌면 격자가 짧아지며 스크롤이 당겨져 경계가 마우스를 못 따라감 → 끄는 동안 #gridScroll 아래 여백으로 줄어든 높이를 채움(놓으면 지움). `set_prefs` 의 calendar_row_px 는 무한대도 거름(math.isfinite).
  · (beta.3) 주 사이 경계 끌기: `addRowResizers`·`startRowDrag`. 끄는 경계가 마우스를 따라가게 위의 w+1주를 같은 높이로 바꿔 모든 주가 같은 높이(`calendar_layout: "custom"`, `calendar_row_px` 40~600, api.set_prefs 에서 검증). 경계 두 번 누르기 = 한 화면에 맞춤. ⚙ '창 위치·크기'는 접는 목록(`#placeList`)으로.
  · '+N개 더' → 칸 옆 말풍선(`openDayPopover`), Esc·바깥 클릭·다시 그리기 때 닫힘, 아주 작은 창은 기존 모달. 칩 1개도 안 들어가면 날짜 옆 '·N'.
  · `render()` = 자료(api.month+옆 패널) / `layoutGrid()` = 배치. 창 크기 변경은 ResizeObserver(#gridScroll)로 배치만. (Codex 가 없는 `#cal` 을 관찰해 첫 화면이 안 그려지던 것 → Claude 가 #gridScroll 로 고침)
- 받은 소식: '전체(30일)'·'학교 업무'는 최신순(`Storage.feed(order='recent')`), '학교 업무'는 처리 완료 포함(흐리게). '처리 안 한 것'만 중요도순.
  원인: 사용자가 모두 처리 완료 → 학교 업무(처리 안 한 것만) 0건, 전체는 중요도순이라 오늘 '참고' 쪽지가 맨 아래.

- 2026-11-12 beta.2 빌드 중 발견: `win11toast.toast()` 가 알림이 닫힐 때까지 기다림 → 분석 줄(Runner 작업 스레드)이 알림마다 멈출 수 있었음 (v0.6 부터 있던 문제, `cbm test` 가 멈춰서 알게 됨).
  `notifier.notify` 는 이제 백그라운드 스레드로 띄우고 바로 돌아옴(`wait=True` 는 시험용).

### 2-16. 투명도 조절이 회색·흰색으로 변하던 문제 (0.10.0-beta.4) — 2026-11-12
- 제보(친구): 투명도를 낮추면 바탕화면이 비치지 않고 회색·흰색이 됨.
- 원인: pywebview 6.2.1 Windows(WinForms+WebView2)의 `transparent=True` 는 WebView2 배경만 투명하게 하고, 그 아래 WinForms 폼은 불투명(기본 회색) → CSS 배경 알파를 낮추면 회색 폼이 비침. (2-1b 의 '확인할 것 (1)' 답: 안 먹음)
- 고침: `transparent=False` + 화면 배경은 불투명, 투명도 슬라이더는 창 전체 투명도(`Host.set_opacity` → `Win32.set_alpha`, WS_EX_LAYERED + SetLayeredWindowAttributes LWA_ALPHA, 0.3~1). 시작 때 prefs.opacity 적용. 글자도 함께 옅어짐(배경만 투명은 Windows 에서 불가). 브라우저 미리보기는 예전처럼 CSS 배경만 옅게.
- 이 PC(Windows 10)에서 실제 창 55% 로 바탕화면이 비치는 것 확인.

### 2-17. 능동 비서 '오늘 할 일 순서' (B1a·B1b·B2, 규칙만) — 2026-11-12
- Codex 사용 한도(11/16 12:48 까지)로 사용자 승인 하에 Claude 가 직접 구현. **Codex 교차 검토 아직 안 받음** (16일 이후 받기).
- `app/today_plan.py`: 오늘·내일 확정 일정 + 처리 안 한 소식(마감 -3~+7일, 또는 지난 정리 이후 새 소식 — 처음이면 최근 24시간, 참고·광고·AI 생략 제외) → 규칙 순서(마감 지남 → 오늘 마감(시각) → 오늘 일정 → 오늘 마감(시각 없음) → 앞으로 마감 → 내일 일정 → 새 소식). 이유 한 줄·총평·겹침/마감 지남 경고는 DB 값으로. 같은 메시지의 확정 일정이 있으면 일정 하나로. 최대 40개.
- DB: `daily_plans`(날짜·회차 UNIQUE, running→done, 15분 지난 running 은 다시 맡음, manual 은 덮어씀, notified 0→1 한 번만), `todo_state`(일정 완료·내일로). 소식 [완료]는 `messages.done`.
- 화면: '오늘' 탭(일정 옆, 첫 화면은 그대로 일정), [완료][내일로(다음 근무일)] + 6초 되돌리기, 확정할 일정, [다시 정리]. `live_view` 는 정리 뒤 완료·미룬 것·지워진 일정을 뺌.
- `app/plan_scheduler.py`: 캘린더 프로세스에서 Runner 와 따로 1분마다, 아침~점심 전 = morning, 점심~18시 = noon, 근무일만(설정), 방해금지·알림 끄기 따름(정리는 함, 몰아서 안 보냄), 점심에 남은 할 일 0 이면 알림 생략. 설정 PLAN_ENABLED·PLAN_TIMES("08:30,12:40")·PLAN_WORKDAYS_ONLY (설정 화면 알림 탭).
- 남은 것: B3 AI 순서 다듬기(PLAN_SCHEMA·이유 코드·가림·검증) — Codex Sol 검토 후. 실제 Windows 알림 표시·'오늘' 탭 실제 창 모습은 설치판에서 확인 필요.

### 2-18. AI 생략 키워드 '감사합니다' 때문에 회의 공지가 AI 없이 넘어가던 문제 — 2026-11-13
- 제보: 인사자문위원회 참석 안내 쪽지가 '[제목] …' 만 보이고 판단 보류 → [다시 분석] 하니 정상. 화면 아래 '분석: rule:AI 생략'.
- 원인: v0.6 부터 `.env.example` 기본 `SKIP_AI_KEYWORDS` 에 '감사합니다' → 거의 모든 공문 쪽지가 키워드에 걸림. 사용자 PC 88건 중 22건이 AI 없이 '참고' (21건 감사합니다, 1건 급식). 일정 제안·알림·'오늘' 탭에서 빠짐.
- 고침: 기본값에서 '감사합니다' 뺌 + `Pipeline.skip_ai` 는 키워드가 있어도 날짜·시각(`has_schedule_hint`: 11월 17일, 2026. 11. 17, 11. 17.(화), 17일(화), 08:30, 오후 3시, 3시 30분)이 보이면 AI 로. 설정 화면 설명 문구 추가. `tests/test_skip_ai.py`.
  사본으로 보니 예전 22건 중 12건이 새 규칙으로 AI 로 감. 이미 설치한 PC 의 .env 는 그대로 → 설정 [모델] 탭에서 '감사합니다' 를 직접 지워야 함 (자동으로 고치지 않음).

### 2-19. 정식판 전 Codex 검토(astra) 반영 — 오늘 할 일·알림·AI 생략 — 2026-11-13
- 검토 10건 중 정식판 전 7건 고침 (1~4 는 Claude 가 코드로 재확인, 고치기 전 코드에서 새 테스트 12개 모두 실패 확인):
  1. 마감 없는 할 일이 다음 정리에서 빠짐 → `collect` 가 지난 정리(`Storage.last_plan_before`)의 todo 를 `plan_messages(include_ids=)` 로 이어 받음 (마감이 창보다 오래 지난 것은 뺌).
  2. '내일로' 미룬 일정·소식이 돌아오지 않음 → until<=오늘 인 snoozed 를 따로 가져옴 (`calendar_events_by_ids`).
  3. 완료·미룬 일정의 원문 쪽지가 할 일로 재등장 → 연결 확인(`messages_linked_to_events`)에 숨긴 일정·todo_state 의 일정도 넣음.
  4. AI 생략 날짜 인식 넓힘: 11/17, 11. 17., 11.17까지, 17일까지, 17일 15시, 15시까지 (3.5점·3일간·1시간 은 아님).
  5. 정리 알림이 알림 범위(받을 곳·학교 업무만·긴급·중요)를 따름 (`plan_scheduler.item_allowed`, 할 일에 `school` 저장). 범위 안 할 일이 없으면 알림 안 함.
  6. 15분 뒤 넘겨받은 실행을 옛 실행이 덮어쓰고 알림을 또 냄 → `finish_plan(claimed_at=)` 은 지금 맡은 실행만 저장, 실패 처리도 `release_plan(claimed_at)`.
  7. 저장 뒤 알림 전에 꺼지면 그 회차 알림 영영 누락 → `tick` 이 끝난 회차의 notified=0 을 보면 한 번 알림 (방해금지로 안 보낸 것은 notified=1 이라 다시 안 보냄).
- 남은 것(나중): 정리 시각 직전 완료→되돌리기 경계, 점심 시각 18시 이후 입력 막기, 화면 headline 건수 다시 계산.
- 재검토(astra)로 더 고침: ① 40건 넘어 안 보인 할 일도 이어 받음(`data.carry_ids`) ② 마감이 오래 지난 새 소식·미뤘다 돌아온 소식을 버리던 것(1차 수정의 회귀) → '마감 지남'으로 보임 ③ '다시 정리'가 직전 수동 정리를 못 이어 받던 것 → `run_plan` 이 실행권 맡기 전에 지난 정리를 읽음 ④ 취소된 일정이 새 후속 소식까지 숨기던 것 → 연결 확인은 확정 일정만 ⑤ 날짜 인식: '11.17 15시'·'15시 마감' 추가, '1/2인분' 제외.
- 재검토 중 나중으로 둔 것: 알림 전송 직전(notified=1 뒤) 꺼지면 그 알림 누락(아주 짧은 틈), 복구 알림이 그 사이 완료한 일도 보여 줌, 정리 중 절전으로 날짜가 바뀌면 어제 정리를 오늘 알림, 0.10 이전 저장 정리엔 school 키가 없어 복구 알림에서 빠짐, 미뤘다 돌아온 지난 일정의 정렬·이유 문구.

## 3. 지켜야 할 설계 규칙

0. **모델 선택은 항상 `create_provider(settings, spec)` / `build_pipeline(settings)` 경유**. spec 형식 `제공자[:모델]`.
1. **AI 제공자 중립**: 분석 로직은 `LLMProvider.complete / complete_json` 만 사용. 특정 SDK 코드를
   `analyzer.py` 에 넣지 말 것. 새 제공자는 `app/llm/` 에 클래스 추가 + `factory.py` 등록.
2. **AI 응답 형식**: `analyzer.SYSTEM_PROMPT` 의 JSON 스키마. 바꾸면 `_normalize` 와
   `models.Analysis` 도 함께 수정하고 테스트 갱신.
3. **개인정보**: AI로 보내는 텍스트는 반드시 `Pipeline.text_for_ai()` 를 거칠 것.
   DB에는 원문 저장, AI에는 가린 텍스트 전송.
4. **수집기 분리**: 수집 방식이 바뀌어도 `pipeline.py` 이하는 그대로 유지.
5. 테스트는 API 키 없이 돌아가야 함 (`StubProvider` / `FakeProvider` / httpx.MockTransport 사용).
6. 메신저 수집기는 **읽기만** 할 것 (클릭·입력·전송 금지). 보안 쪽지는 내용을 저장·전송하지 않음.
7. 구독 자격 증명(토큰)은 로그에 남기거나 커밋하지 말 것. `%LOCALAPPDATA%\cb-messenger-ai\` 에만 저장.

## 4. 모델 이름

- 구독(chatgpt_plan): `CHATGPT_PLAN_MODEL` 비우면 `/v1/models` 의 첫 모델(visibility=list) 자동 사용.
- 구독(claude_cli): `CLAUDE_CLI_MODEL` 비우면 Claude Code 기본 모델.

`.env` 의 `OPENAI_MODEL`, `CLAUDE_MODEL` 로 바꿀 수 있음. 기본값(`gpt-5-mini`, `claude-haiku-5-5`)은
요약용으로 저렴한 모델을 고른 것이며, 사용 시점에 각 사의 최신 모델 목록을 확인해 바꿀 것.
OpenAI 최신 모델 중 일부는 `temperature` 를 지원하지 않으므로 넣지 않았음.

## 5. 확인 필요 사항 (사용자에게 물어볼 것)

- 메신저를 쓰는 PC가 인터넷(외부 AI API)에 접속 가능한지 (학교 업무망 망분리 여부)
- 학교/교육청 정보보안 담당자의 외부 AI 사용 허용 여부
- 사용 캘린더 (구글 / 아웃룩 / 네이버 등)

### 2-20. 바탕화면 캘린더 창: 트레이로 안 보임·화면 위로 밀려 못 잡음 — 2026-11-18
- 제보(동료 교사, 모니터 1대): ① 브라우저 최대화 상태에서 트레이 캘린더 아이콘을 눌러도 안 보임(창을 하나하나 최소화해야 보임, 영상) ② 가끔 창이 오른쪽 위로 올라가 아무것도 못 함 → '오른쪽 2/3 로 되돌리기'를 세 번쯤 눌러 살림.
- 원인 (Claude·Codex 6.2 Sol·아르곤 브릿지 T003 일치): ① `Host.show` 가 보여 준 직후 `to_bottom`, 1초 점검도 맨 아래로 ② 화면이 `begin_drag` 를 기다리지 않아 '끝'이 '시작'보다 먼저 처리되거나 놓은 신호(pointercancel·lostpointercapture)를 놓치면 끌기 상태가 남음 + `drag_to`·`resize_drag` 에 화면 경계 없음 → 위쪽 막대(창 잡는 곳)가 화면 밖으로 나가면 못 잡음 ③ `snap` 이 남은 끌기를 안 풀어 늦은 이동이 되돌린 위치를 덮음.
- 고침 (결정 7 에 예외 하나, 사용자 승인): 트레이 클릭·되돌리기 → `Host.peek` 로 잠깐 맨 앞(SetForegroundWindow). 캘린더를 누르면 계속 쓰고, 다른 창을 누르면 다시 맨 아래. Windows 가 막으면 5초(`PEEK_SEC`) 위에 보여 둠. AttachThreadInput 은 상대 앱이 멈추면 같이 멈출 수 있어 안 씀.
- `keep_bar_on_screen`·`bar_area_index`(막대가 가장 많이 걸친 모니터 기준): 끌기·크기 조절·시작·1초 점검에서 막대를 작업 영역 안에. 최소화 좌표(-32000)는 저장·보정 안 함(`_normal_rect`). Host 상태는 `_lock`(트레이·js_api·점검 스레드).
- 화면 `bindDragAndResize`: 시작 → 이동 한 건씩 → 끝 순서, 끌기 번호(token)로 지난 요청을 파이썬이 거름, 응답 2초 기한, 다른 포인터·왼쪽 버튼 아닌 이동 무시, `requestAnimationFrame` 대신 타이머(창이 가려지면 멈춤). 놓은 신호가 10초 넘게 없으면 1초 점검 재개(다시 움직이면 이어짐).
- 확인: `tests/test_calendar_window.py` 21개, 시험용 창(제목을 바꿔 설치판과 안 겹치게)으로 화면 밖 되돌림·되돌리기 확인, 브라우저에서 가짜 api 로 끌기 신호 순서 확인. **실제 트레이 클릭으로 앞에 나오는지는 사용자 PC 에서 확인 필요** (자동 시험 중 앞 창이 없는 상태에서는 Windows 가 SetForegroundWindow 를 막아 5초 보여 주기로만 동작함).
- 남은 것: 배율이 다른 두 모니터 사이로 끌 때 이동량 어긋남(시작 배율로 계산) — Codex 지적, 이번에는 막대 높이만 배율 반영.

### 2-21. 메모 탭을 메모장처럼: 꾸민 글·순서·길이·접기 (0.11.0-beta.1 다음) — 2026-12-08
- 요청(사용자, 시험판 1 을 써 본 뒤): 메모 탭을 스티커와 따로 메모장처럼 쓰고 싶다 — 순서 옮기기, 메모마다 길이 조절, 제목·내용이 더 잘 보이게, Windows 스티커 메모처럼 굵게·기울임·밑줄·취소선·목록(+체크 칸). 목업을 Claude Design 캔버스로 먼저 보여 주고 승인받음.
- 저장: `sticky_notes` 에 `body_html`·`sort_order`·`list_h`·`folded` 추가(`_NEW_COLUMNS`, SCHEMA_VERSION 그대로). 화면이 보낸 HTML 은 **그대로 저장하지 않고** `app/sticky_html.py` 의 `sanitize()` 가 허용한 꼴(`b i u s div br ul li`, 속성은 `ul data-chk="1"`·`li data-done="1"` 둘뿐)만 새로 만들어 저장. `body`(글자만)는 거기서 뽑아 같이 저장(검색·옛 버전·바탕화면 창 호환). 읽을 때도 한 번 더 거르고, 옛 버전이 `body` 만 고쳐 놓았으면(꾸민 글이 낡음) `body` 로 다시 만듦.
- 순서: 새 메모는 맨 위(`sort_order` = 가장 작은 값 - 1), 고쳐도 자리는 안 바뀜(예전엔 고친 순서). `reorder_sticky_notes(ids)` 는 전체를 1, 2, 3… 으로 다시 매기고, 목록에 빠진 메모(화면이 아직 모르는 새 메모)는 맨 위에 둠. 순서·접기·길이만 바꾼 것은 고친 시각을 안 바꾸고 바탕화면 창에도 안 알림.
- 업그레이드: 순서 칸이 빈 메모(시험판 1 에서 쓰던 것, 그 버전으로 되돌려 쓰는 동안 만든 것)는 열 때마다 `_seed_sticky_order` 가 '최근에 고친 것이 위' 차례대로 순서를 적어 줌 → 업그레이드해도 보이던 차례가 그대로. 설치판 DB 를 임시 사본으로 떠서 새 `Storage` 로 열어 확인(메모 5개·차례·글 그대로, 사본은 지움).
- 화면(`calendar.html`): 카드마다 제목 줄(진한 색) + 꾸민 글 칸(contenteditable) + 꾸미기 단추 + 색 점 + '…'(고친 때·붙이기·지우기) + 길이 손잡이. 손잡이(⋮⋮) 끌기·▲▼·화살표 키로 순서, 아래 손잡이·화살표 키로 길이, '접기'·'모두 접기'. 접은 메모에 제목이 없으면 내용 첫 줄을 흐리게 보여 줌. 치고 있는 카드는 다시 그리지 않고 나머지만 새로 그림(한글 조합 보호). 붙여 넣기·밖에서 끌어 온 것은 글자만 받음.
- 글 꾸미기 코드(`StickyEdit`)와 CSS(`.se-rich`·`.se-tool`)는 `calendar.html`·`sticky.html` 두 곳에 **똑같이** 들어 있음(`STICKY-EDIT BEGIN/END` 표시 사이). 한쪽만 고치면 `tests/test_sticky_notes.py::test_editor_code_is_the_same_in_both_screens` 가 실패 → 두 파일을 같이 고칠 것. (따로 .js 파일로 빼지 않은 이유: 설치판 묶음·pywebview 파일 주소에서 불러오기 위험을 피하려고.)
- 목업과 달라진 점(옆 칸이 목업보다 좁아서): 목록·체크 단추는 글자 대신 기호(☰ ☑, 마우스를 올리면 이름), ▲▼ 는 작게 위아래로 겹침, 색 점은 14px. 높이를 한 번도 안 바꾼 메모는 내용에 맞춰 늘어남(최대 160px, 넘으면 스크롤).
- 확인: 테스트 634 통과(새 것 64개: `tests/test_sticky_html.py` + `test_sticky_notes.py` 추가분, 원래 실패하던 `test_event_change_notice` 2개는 그대로). 브라우저 미리보기에서 실제 마우스·키보드로 순서 끌기·길이·글 치기·체크 줄에서 Enter·다 지우기, 꾸미기·접기·걸러 보기·새 메모·지우기 되돌리기 확인. **실제 프로그램 창(WebView2)·한글 조합·바탕화면 메모 창과의 주고받기·아주 좁은 창(600px 이하) 모양은 사용자 PC 에서 확인 필요.**
- 네온 교차 리뷰(`agy -p`, 읽기 전용, 실제 자료가 없는 임시 폴더에 코드만 복사해서 보냄) 10건 중 9건 반영:
  - 저장 중에 늦게 도착한 목록이 새 글을 옛 글로 덮던 틈 → 보내는 중인 값(`stickyInFlight`)도 받은 목록 위에 덮어 쓰고, 저장·순서 바꾸기가 끝나면 그 전에 읽기 시작한 목록은 버리고 다시 읽음(`stickyLoadSeq`). `sticky.html` 도 같은 방식(`loading`).
  - 화면에 넣는 꾸민 글은 화면에서도 한 번 더 거름(`StickyEdit.clean`, 서버와 같은 규칙) — 아직 서버를 안 거친 방금 친 글을 다시 그릴 때 대비. 메모 안에서 시작한 끌기는 끌기에 붙인 표시로 알아봄(상태 변수가 굳는 일 없음).
  - 치고 있어서 그대로 둔 카드도 치지 않는 쪽 칸(제목 또는 내용)은 새로 받은 값으로 맞춤(`stickySyncKept`) — 안 그러면 다른 창에서 고친 글이 나중에 옛 글로 덮임.
  - 목록을 새로 그리기 전에 진행 중인 끌기·길이 조절을 끝냄(손잡이가 사라져 끌기 상태가 남는 것 방지), 순서 바꾸기는 없는 번호·겹친 번호를 먼저 거름.
  - 끌어서 옮기기는 카드 가운데가 아니라 가는 쪽 모서리가 상대 카드 가운데를 넘으면 자리 바꿈(긴 카드도 조금만 끌면 됨). '모두 접기'는 지금 보이는 메모만.
  - 한글 조합 중에는 꾸미기 단추가 포커스를 붙잡지 않음(브라우저가 조합을 먼저 끝내게) — **실제 한글 입력으로는 확인 못 함.**
  - 길이 값이 숫자가 아닌 것(NaN·무한대) 거르기, `<script/>` 꼴도 닫는 태그까지 버리기, ▲▼ 가 꺼졌을 때 포커스는 손잡이로.
  - 반영 안 한 1건: "커서 없이 ☑ 를 누르면 빈 목록이 생긴다" → 재현해 보니 마지막 줄의 체크 칸이 풀림(정상).
- 네온 2차 리뷰(순서 물려받기 `_seed_sticky_order` 를 1차 리뷰 뒤에 넣어서, `storage.py` 의 순서 부분만 다시): 2건 반영.
  - 새 메모 번호를 정할 때 지운 메모까지 넣어 가장 작은 값을 찾음 — 안 그러면 맨 위 메모 둘을 지우고 새 메모를 만든 뒤 지운 것을 되살릴 때 새 메모보다 위로 올라감.
  - `reorder_sticky_notes` 는 지운 메모의 칸(몇 번째)을 그대로 두고 번호를 다시 매김 — 되살리면 있던 자리 근처로 돌아오고 번호가 겹치지 않음.
  - 반영 안 함: 순서 읽기·쓰기를 `BEGIN IMMEDIATE` 로 묶자는 제안. 메모를 쓰는 것은 캘린더 프로그램 하나뿐이고, 번호가 겹쳐도 차례는 번호가 큰 메모(새 것)가 위로 정해져 화면이 깨지지 않으며 다음에 순서를 옮기면 전체를 다시 매김. 업그레이드 때 잠금을 먼저 잡으면 오히려 '잠겨 있음' 오류가 날 수 있어 그대로 둠.
  - 확인된 것: `_migrate` 끝에서 저장을 끝내므로 열린 작업이 남지 않음(테스트에 `in_transaction is False` 넣음), 두 프로그램이 동시에 처음 열어도 `sort_order IS NULL` 조건 때문에 덮어쓰지 않음.
- 시험판 `0.11.0-beta.2` 를 GALAXY001 에서 만들어 설치(같은 날, 커밋·GitHub 배포 없이 이 PC 에만):
  - 작업 폴더에 출처 모를 eztalk 수정이 있어 그대로 빌드하면 설치판에 섞임 → 임시 폴더에 `git ls-files` 의 파일을 작업 폴더에서 복사하되 eztalk 2개만 커밋본(`git archive HEAD`)으로 두고, 새 파일 2개를 더해 거기서 빌드. `build.bat` 대신 같은 세 단계를 손으로 실행(`make_icon.py` → PyInstaller `cbm.spec` → Inno Setup `ISCC /DMyAppVersion=…`), `PYTHONPATH` 를 그 폴더로. 빌드 기록의 `.toc` 로 묶인 `app` 모듈이 그 폴더에서 온 것 확인.
  - 묶인 `cbm.exe` 시험은 `CBM_HOME` 을 임시 폴더로 바꿔서(안 바꾸면 설치판 자료 폴더의 실제 DB 를 열게 됨).
  - 설치: 캘린더에 `taskkill /PID`(강제 아님) → 3초 뒤 꺼짐 → DB 백업(sqlite backup, 무결성 ok) → `/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS` → 종료 코드 0, 캘린더 자동으로 다시 켜짐.
  - 설치 전후 비교: 표별 줄 수 같음, 메모 5개(지운 것 1개)의 차례 `2,3,5,4,1` 과 제목·글 해시 같음, `sort_order` 가 -5…0 으로 채워짐, 켜진 뒤 기록에 오류 없음. 실제 창 화면은 사용자가 확인.
- 알아 둘 것: 끝낸 체크 줄(취소선으로 보임)에는 '취소선' 단추가 안 먹음(브라우저가 이미 그어진 것으로 봄). 글 칸 안에서 고른 글을 끌어 옮기는 것은 그대로 되고, 밖에서 끌어 온 것만 글자로 바뀜.

### 2-22. 처음 쓰는 사람에게 예시 메모 넣기 (0.11.0-beta.2 다음) — 2026-12-08

- **요청**: "어떤 사람이 업데이트를 확인했을 때 이런 용도로 쓰겠구나 하는 example 이 메모 쪽에 들어가 있게". 사용자가 쓰는 꼴(업무 갈래별 제목 + 짧은 할 일 줄)을 본떠 지어낸 내용으로 만듦 (실제 메모 글·이름은 쓰지 않음).
- **무엇을**: 예시 메모 4개 — `메모장 쓰는 법 (예시)`(파랑, 순서·길이·꾸미기·바탕화면 붙이기 안내) · `학급`(노랑, 체크 칸) · `행사 준비`(초록, 굵게 + 목록) · `수행평가`(분홍, 취소선·밑줄). 보통 메모와 똑같아 고치거나 지울 수 있음. 바탕화면에는 붙이지 않음(창이 저절로 뜨지 않게).
- **언제**: 캘린더를 켤 때(`widget.run` → `sticky_examples.seed(storage)`, 화면·API 를 만들기 전) **메모를 한 번도 만든 적 없는 DB 에만** 한 번. 쪽지 감시·명령줄·테스트가 `Storage` 를 여는 것만으로는 안 들어감.
  - '만든 적 있음' 판단 = `sqlite_sequence` 에 `sticky_notes` 줄이 있거나 표에 줄이 있음. AUTOINCREMENT 표는 한 번이라도 넣으면 이 기록이 남고, 다 지워도(7일 뒤 정리 포함) 안 없어짐 → 예시를 지운 사람에게 다시 생기지 않음. 새 표·새 칸·prefs 값 없이 됨.
  - 확인과 넣기는 `BEGIN IMMEDIATE` 한 묶음(두 프로그램이 동시에 처음 켜져도 한쪽만). 실패하면 로그만 남기고 프로그램은 그대로 켜짐(다음에 켤 때 다시 시도).
  - 0.10.3 → 새 버전으로 올린 사람: 스티커 메모가 없으므로 예시가 들어감. beta.1·beta.2 에서 메모를 써 본 사람: 안 들어감.
- **글 길이**: 메모 탭의 글 칸은 160px 까지만 보이고 그 뒤는 굴려야 함 → 안내 메모는 한 줄을 짧게, 다섯 줄로. 맨 첫 줄("모두 예시예요…")은 체크 칸으로 두면 끝낸 표시(취소선)로 흐려져서 보통 줄로 둠.
- **확인**: `tests/test_sticky_examples.py` 8개(저장되는 꼴 그대로인지 · 처음 한 번·차례 · 지운 뒤 다시 안 생김 · 메모가 있거나 있었던 DB · 다시 열기 · 이상한 입력 · 실패해도 계속 · 호출 위치). 전체 642 통과(원래 실패 2개 그대로). 미리보기(MockAPI)에 같은 글을 넣어 네 메모 모두 잘림 없이 보이는 것 확인. 이 PC 설치판 DB 사본에서는 0개(메모 5개 그대로).
- **안 한 것**: 커밋·설치 파일. 설치된 beta.2 에는 이 기능이 없음. 실제 창(새 PC)에서 본 사람은 아직 없음. 네온 리뷰는 안 받음(30줄 남짓, `_migrate` 는 안 건드림).

### 2-23. 쪽지 찾기 + 메모 줄의 쪽지 연결 표시(핀): 저장·조회 쪽 (0.11.0-beta.3 준비 중) — 2026-12-08

- **왜**: 사용자 생각 "메모에 쪽지 원본을 연결해 누르면 원문이 뜨게" + 요구 "쪽지를 보낸 사람이나 내용 키워드로 찾을 수 있어야 함"(옛 쪽지를 찾아 핀을 찍으려면 필요). 프로그램에는 찾기가 없었음(받은 소식은 최근 30일·80건·걸러 보기만).
- **나눈 방식**: 사용자 지시("제미나이 시키지 말고 오푸스나 페이블 시켜, 교차검토는 네온")대로 고치는 파일이 안 겹치게 둘로 — 쪽지 찾기(`storage.py`·`api.py`·새 테스트)는 Claude Opus 하위 에이전트, 핀 저장 규칙(`sticky_html.py`·그 테스트)은 직접. 화면은 목업 확인 뒤로 미룸.
- **쪽지 찾기**: `Storage.search_messages(query, limit=50)`. 검색어는 앞뒤 공백을 떼고 200자·낱말 8개·낱말당 50자까지. 낱말마다 `sender`/`subject`/`body` 중 하나에 `LIKE ? ESCAPE '\'`(값은 모두 `?` 로 넘김, `\`·`%`·`_` 는 글자 그대로), 낱말끼리는 AND. 최신 분석 한 건을 LEFT JOIN(분석 없는 쪽지도 나옴, 한 쪽지는 한 줄), 기간·처리 완료 제한 없음, `received_at DESC, id DESC`, limit 1~200(이상한 값·True/False 는 50). 결과는 `feed` 와 같은 칸 + `snippet`(본문에서 낱말이 처음 나오는 줄, 120자 넘으면 낱말 주변만 잘라 `…`), 본문 전체는 뺌. 깨진 `action_items` 는 `[]`. 화면용 `CalendarAPI.feed_search(query, limit)`(`@_locked`, `sender_short` 추가, 글자가 아닌 검색어는 `[]`).
- **보안 쪽지**: `eztalk_parse` 에서 `ok=False` → 수집기가 `Message` 를 만들지 않고 알림만 띄움 → DB 에 없으므로 찾기로 새어 나갈 내용이 없음(코드 읽기로 확인).
- **핀 저장 규칙**: `sticky_html._msg_attr` — 줄 태그(`div` 로 바뀌는 것 모두와 `li`)의 `data-msg` 가 `[0-9]{1,15}` 이고 0 이 아니면 `int` 로 다시 적어 ` data-msg="12"`. 같은 표시가 둘이면 앞의 것(브라우저와 같음), 잘못된 값이면 표시만 버리고 줄은 남김. `ul`·`b`·`span`·`br` 에는 안 붙음. `li` 는 늘 `data-done` → `data-msg` 차례(두 번 돌려도 같게). `_Texter` 는 이 속성을 안 보므로 `to_text` 가 그대로 → `_sticky_row` 가 꾸민 글을 버리지 않음.
- **네온 교차 검토**(코드 사본 폴더, 읽기 전용): 높음·중간 없음. 낮음 5가지 반영 — 깨진 `action_items` 방어, `limit` 의 bool, 앞 공백이 200자를 넘는 검색어, snippet 자를 자리를 소문자본이 아닌 원문에서 찾기(`re.IGNORECASE`), 빠진 경계 테스트(분석 2건·영문 대소문자·SQL 기호·빈 본문·줄 맨 앞/끝·이상한 limit·핀의 겹친 속성/글자 참조/빈 체크 칸).
- **확인**: 전체 684 통과(원래 실패 2개 그대로). 실제 DB 로는 돌려 보지 않음(테스트의 가상 예시만).
- **안 한 것**: 화면(찾기 칸·핀 단추·원문 창·`StickyEdit.clean`), 푸시, 설치 파일 (커밋은 사용자 "네, 커밋해 줘"로 이 PC 에만 함). 화면의 `StickyEdit.clean` 은 아직 `data-msg` 를 모르므로 지금 화면은 핀을 지움 → 핀을 붙이는 화면과 꼭 같이 고칠 것.

### 2-24. 쪽지 찾기·쪽지 연결(✉︎) 화면 + 메모 카드 줄이기 (0.11.0-beta.3 준비 중) — 2026-12-08

- **왜**: `2-23` 의 저장·조회 쪽에 화면을 붙임. 같은 날 사용자가 메모 카드 사진을 보여 주며 "본문 말고 상단·하단이 너무 많이 차지한다, 하단 옵션은 넣었다가 꺼내는 식으로" 요청. 또 '쓰자마자 권하기'는 "매우 귀찮을 듯"이라며 빼 달라고 함.
- **메모 카드 (직접 고침)**: `.sn-bar` 안 단추·제목 30 → 24px, 길이 손잡이 14 → 10px. `.sn-tools`(꾸미기·색) + `.sn-more`(고친 때·▲▼·붙이기·지우기)를 `.sn-drawer` 로 묶어 처음엔 `hidden`, 머리 줄의 `…`(`data-k="more"`)가 여닫음(`stickyToggleMore` 는 노드의 `hidden` 만 바꿈 — 다시 그리지 않아 커서·한글 조합이 안 끊김, `mousedown` 은 `StickyEdit.hold`). ▲▼ 가 서랍으로 가서 접은 카드에는 없음 → `drawStickyNotes` 의 disabled 처리에 null 확인. 크기 변경은 `.sn-*` 에만(`.se-tool` 은 두 화면 공용 구역이라 안 건드림).
- **받은 소식 찾기 (Opus 하위 에이전트)**: 찾기 칸(입력 뒤 잠깐 기다렸다 찾기, 늦게 온 옛 응답은 버림) → `api.feed_search(q, 50)`. 줄 그리기는 기존과 같고 snippet 한 줄을 덧붙임. 강조는 escape 한 글에 escape 한 낱말을 맞춰 `<mark>` 로. MockAPI 에 `feed_search`·옛 소식 2건·`<b>`/`<img onerror>` 글자가 든 예시.
- **쪽지 연결 (Opus 하위 에이전트)**: `StickyEdit.clean` 이 `div`·`li` 의 `data-msg` 를 서버 `_msg_attr` 와 같은 규칙으로 남김(두 파일 공용 구역). ✉︎ 는 공용 CSS 의 `.se-rich [data-msg]::after`. 누른 자리가 줄 오른쪽 끝 표시 영역인지 좌표로 판단(`stickyLinkHit`) → `openItem(mid, link)` 를 다시 씀(연결에서 열면 [메모에 담기] 대신 [연결 끊기], 원문 `details` 를 펼침). 연결: 상세 창 [메모에 담기](항상 새 메모) · 서랍 [✉︎ 연결](`data-k="link"`, 커서 줄. 블록 없는 맨 글자 줄은 그 줄만 `div` 로 감쌈). Enter 뒤 이웃한 두 줄이 같은 번호면 글 있는 쪽(둘 다면 앞)에만 남김. 목록 만들기·풀기는 브라우저 명령이라 속성이 버려질 수 있어 눌렀을 때 연결을 적어 두었다 다시 붙임(`keepLinks`) — 미리보기에서는 `div[data-msg]` 안에 `ul` 이 생기는 꼴로 연결이 남았음.
- **미리보기에서 찾아 고친 것 (직접)**: 상세 창 단추 5개의 글자가 두 줄로 꺾임 → `.item-actions`(줄바꿈 허용·글자는 안 꺾임) · 서랍 꾸미기 줄이 [✉︎ 연결] 때문에 두 줄 → 단추 폭 줄임 · ✉︎ 로 연 원문이 접혀 있음 → 펼침 · 서랍 둘째 줄이 두 줄 → 간격 줄임.
- **네온 교차 검토**(코드 사본 폴더, 읽기 전용): 높음 없음. 중간 4가지(같은 쪽지에 연결된 두 줄의 앞 줄에서 Enter 를 치면 뒷 줄 연결이 지워짐 · 여러 줄 목록 풀기에서 연결이 사라지거나 다른 줄에 붙음 · br·줄바꿈 글자 경계에서 두 줄이 한 줄로 묶임 · 고르는 창의 남은 타이머)와 낮음 3가지(메모에 담기 두 번 누름 · 찾기 실패 처리와 찾는 중 칩·탭 · 접은 카드 null 확인 테스트)를 Opus 가 모두 반영. 그 뒤 미리보기에서 다시 누르다 찾은 것 하나(목록을 만들면 브라우저가 줄 div 안에 목록을 넣어 바깥 줄에도 연결이 남음 → `tidyLinks` 로 항목에만 두게)는 직접 고침. 반영분은 미리보기에서 다시 눌러 봤고(담은 두 줄의 Enter, 번호가 다른 연결 줄을 섞어 골라 목록·체크 켜고 끄기, 찾는 중 칩 누르기) 네온에게 다시 보이지는 않음.
- **확인**: 전체 테스트 통과(원래 실패 2개 그대로), `node --check`, 미리보기에서 직접 누름(HANDOFF 참고). 화면 `clean` 과 서버 `sanitize` 를 같은 입력 25가지로 비교(차이 없음).
- **안 한 것**: 설치 파일·푸시. 바탕화면 메모 창에서 원문 열기. 줄 끝 ✉︎ 의 마우스 설명 글(CSS 표시라 못 붙임). 한글 조합·실제 WebView2 창은 미리보기로 못 봄.

### 2-25. 시험판 0.11.0-beta.3 을 GALAXY001 에서 만들어 설치 — 2026-12-09

- **왜**: `2-21`~`2-24` 의 기능(메모장 개선 · 예시 메모 · 쪽지 찾기 · 쪽지 연결 ✉︎ · 카드 줄이기)을 실제 창에서 보려고. 사용자 "네, 만들어 깔아 줘". 푸시·GitHub 배포는 안 함.
- **빌드**: 이번에는 모든 수정이 커밋돼 있어 `git archive HEAD`(`35dd752`)를 임시 폴더에 풀어 거기서 빌드(작업 폴더의 출처 모를 eztalk 수정이 안 섞임). 저장소 `.venv` 의 python 으로 `make_icon.py` → PyInstaller `cbm.spec` → Inno Setup `ISCC /Q /DMyAppVersion=0.11.0-beta.3`, `PYTHONPATH` 는 그 폴더. 그 폴더에서 테스트 688 통과(원래 실패 2개 `test_event_change_notice` 그대로). 빌드 기록의 `.toc` 로 `app` 모듈이 그 폴더에서 온 것 확인, 묶인 `calendar.html`·`sticky.html`·`settings.html` 해시가 커밋본과 같음.
- **설치 전 시험**: 묶인 `cbm.exe --provider fake test` 정상(임시 `CBM_HOME`). 설치판 캘린더를 끈 뒤, 묶인 `CBMessengerAI.exe calendar` 를 **빈 `CBM_HOME`** 으로 한 번 켬 → 9초 뒤에도 프로세스가 살아 있고(창 모양은 못 봄) DB 에 예시 메모 4개, 기록에 '예시 메모 4개를 넣었습니다' → `taskkill /PID`(강제 아님)로 끔. `widget.run` 의 예시 호출을 실제로 돌려 본 것은 이번이 처음.
- **설치**: `taskkill /PID`(강제 아님) → 2.5초 뒤 꺼짐 → DB 백업(sqlite backup, 무결성 ok) + `calendar_prefs.json` 사본 → `/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS` → 캘린더가 `calendar --watch` 로 다시 켜짐. 설치 종료 코드는 못 봄(아래 '알아 둘 것') → 제어판 표시 버전·설치된 `calendar.html`·`sticky.html` 해시(커밋본과 같음)·다시 켜진 것으로 판단.
- **설치 전후 비교**(읽기 전용, 글 내용은 안 보고 해시만): 표별 줄 수 같음(쪽지 400 · 분석 400 · 일정 427 · 메모 8), 메모 8개(지운 것 3개)의 차례 값·글 해시 같음, 이미 메모가 있어 예시는 안 들어감, 켜진 뒤 새 기록 7줄에 오류 없음. 제어판 표시 버전 `0.11.0-beta.3`.
- **알아 둘 것**: PowerShell `Start-Process -Wait` 로 설치 파일을 돌리면 설치가 끝나도 안 돌아옴(설치가 다시 켠 캘린더까지 기다림) → `-Wait` 없이 띄우고 설치 프로세스만 기다리거나, 제어판 버전·실행 중인 프로세스로 끝났는지 볼 것. 이번에는 기다리던 명령만 멈췄고 캘린더는 그대로 돌고 있음.
- **발견(예전부터, 안 고침)**: 켠 직후 한 번 `api.month(0, 0)` → `IllegalMonthError: bad month number 0`. `calendar.html` 의 `cur = { y: 0, m: 0 }` 이 채워지기 전에 새로 고침이 먼저 온 것으로 보임. 빈 자료 폴더 첫 실행에서 1번, 설치판 옛 기록(378번째 줄)에도 1번. 기록상 다시 안 나옴(화면은 못 봄).
- **못 본 것**: 실제 창 화면 전부(한글 조합 · 카드·단추 줄 모양 · 실제 쪽지 찾기·연결 · 서랍 닫고 Ctrl+B · 바탕화면 메모 창의 ✉︎) — 사용자 확인.

### 2-26. 정식판 0.11.0 배포 (스티커 메모·쪽지 찾기·'메모' 탭·설치 정리) — 2026-12-10
- **요청**: "우리가 만든 테스트 최신버전을 신규 정식 업데이트로". 순서는 사용자가 '확인 없이 바로 배포' + '옛 파일 정리 넣기'를 고름. main 합치기는 스킬 규칙(항상 사용자가)과 달라 한 번 더 물었고 "이번만 Claude가 합치기".
- **배포 전 검토·수정** (커밋 `c6cbbdb`·`764eb07`·`0a1aee9`)
  - 네온 읽기 전용 검토(`6c29843` + 합친 결과): 높음 1 — 메모 창이 열릴 때마다 `get_settings(reload=True)` 로 환경 변수 전체를 덮어씀 → `config.sticky_defaults()`(`dotenv_values` 로 `.env` 의 `STICKY_*` 세 줄만, 없으면 환경 변수). 중간 1 — 좁은 메모 창에서 '…' 메뉴가 잘림 → 폭 `min(200px, 100% - 8px)`, 높이 넘치면 메뉴 안 스크롤, 195px 보다 좁으면 색 단추 20px. 낮음 — 설정 저장은 온 칸만·빈칸/대문자 맞춤, `.env` 다시 읽기 테스트 추가. 안 고친 것: 설정 저장 때 메모 탭 새로 고침이 한 번 더 불림(해 없음).
  - `installer.iss` `[InstallDelete]`: `{app}\_internal` 을 비운 뒤 새로 깖. 이 PC 설치 폴더 1,412개(옛 파일 186개 포함) → 1,229개(빌드 1,226 + `unins000.*` + `@AutomationLog.txt`), 빌드와 다른 파일 0.
  - **발견: 조용한 설치가 캘린더가 켜진 채 시작되면 바로 포기함.** Inno 기록: `Shutting down applications using our files` → 0.5초 뒤 `Some applications could not be shut down` → Abort(종료 코드 5), 지워진 파일 없음. 캘린더의 [업데이트](`api.update_install`)는 설치를 띄우고 1.5초 뒤에 꺼지는데 설치 프로그램은 시작 1~1.5초쯤에 이 검사를 함 → 흉내 시험(설치 시작 1.5초 뒤 `taskkill /PID`)에서도 코드 5, 캘린더는 꺼진 채 옛 버전. HANDOFF 표에 '실제 업데이트 한 바퀴 미확인'으로 남아 있던 것과 맞음(지금까지 실제로 됐는지는 모름).
  - 고침: `[Code]` `InitializeSetup` — 조용한 설치일 때만 `taskkill /IM CBMessengerAI.exe`(강제 아님) 뒤 `tasklist` 로 꺼질 때까지 최대 20초 기다림. 직접 설치(화면 있음)는 그대로.
  - 시험(이 PC, 고친 설치 파일): ① 캘린더 꺼짐 ② 켜진 채 아무도 안 닫음 ③ 시작 1.5초 뒤 닫힘 → 모두 코드 0, 15~17초, `calendar --watch` 로 다시 켜짐, 옛 파일 0. 설치 전후 DB 표별 줄 수·메모 해시 같음.
- **만들기**: `git archive` 로 꺼낸 깨끗한 폴더(출처 모를 `eztalk_*` 수정 빠짐을 확인)에서 PyInstaller(`764eb07`) → ISCC 는 `0a1aee9` 의 `installer.iss` 로 다시(프로그램 묶음은 그대로, 설치 스크립트만 바뀜). 테스트 697 통과 · 1 건너뜀 · 2 실패(0.10.3 태그 코드에서도 같은 2개 실패).
- **0.10.3 자료로 시험**: `before-0.11.0-beta.1` 백업 DB 사본을 소스(`Storage` + `sticky_examples.seed`)로 열기 → 무결성 ok, 기존 표 줄 수 그대로, `sticky_notes` 표 생김, 예시 메모 4개. 만든 `cbm.exe usage` 로도 열림(표만 생기고 메모 0개, 예시는 캘린더를 켤 때 들어감).
- **배포**: `gh pr merge 5 --merge --match-head-commit 0a1aee9…` → `git diff 0a1aee9 origin/main` 빈 것 확인 → `gh release create v0.11.0 <exe> <exe>.sha256 --notes-file … --generate-notes --target main --latest`. `release.bat` 은 작업 폴더가 깨끗해야 하고 작업 폴더로 만들기 때문에(`eztalk_*` 수정이 섞임) 쓰지 않음.
- **배포 뒤 확인**: 릴리스 목록에서 v0.11.0 이 Latest · `updater.check_latest(저장소, "0.10.3")` → 0.11.0, 내려받은 파일 해시 일치 · `"0.11.0"` → 새 버전 없음.
- **배포 뒤 이 PC**: 캘린더 프로세스 1개(`calendar --watch`), 캘린더 창 보임(EnumWindows), 마지막으로 켜진 뒤 `calendar.log` 에 오류 줄 없음. 릴리스 안내문에 '직접 실행할 때는 트레이 → 끝내기 먼저' 한 줄 추가.
- **못 본 것**: 설치 파일을 더블클릭해 화면으로 까는 길(시험은 모두 `/SILENT`. 캘린더가 켜져 있으면 닫으라는 안내 상자가 뜰 것으로 보임, 기다리기 코드는 조용한 설치에만 있음) · 0.10.3 설치 PC 에서 [업데이트] 단추로 실제 한 바퀴 · 실제 창의 설정 '메모' 탭 · `tasklist`·`taskkill` 이 막힌 PC(그러면 예전처럼 포기) · PR 쪽 Gemini 검토(기다리지 않기로 함).

### 2-27. 받은 소식 Enter 확인·모두 처리 완료, 정식판 0.12.0 배포 — 2026-12-18
- **요청**: "쪽지를 엔터 쳐서 확인하거나 한번에 다 읽기 처리" → "아스트라 검토 후 시험판" → "설치해 줘" → "공식 업데이트로 올리도록 알아서" → "합치고 배포해 줘".
- **설계**: '읽음' 칸을 새로 만들지 않고 기존 처리 완료(`messages.done`)를 씀(숫자 배지·'처리 안 한 것'·오늘 탭이 모두 이것을 봄). Enter 는 처리 완료만(되돌리지 않음). 목록에서 연 것만 다음 처리 안 한 소식으로 넘어감(끝이면 위에서부터, 없으면 창 닫음). 누르고 있기·한글 조합·글 칸·단추·메모 편집·다른 창/메뉴/날짜 팝오버가 열려 있으면 안 먹음. [모두 처리 완료]는 화면이 보이는 번호만 보냄(그 사이 온 쪽지 안 건드림), 찾는 중에는 숨김, 되돌리기는 실제로 바뀐 것만.
- **코드** (`6fc6f76`): `Storage.set_done_many`(`BEGIN IMMEDIATE`, 500개씩, 바뀐 번호만 돌려줌) · `CalendarAPI.set_done_many`(목록·정수 0<i<2^63·진짜 bool 만, 500개까지) · `calendar.html` `feedKeydown`·`feedEnterDone`·`feedAllDone`·`openItem(mid, link, fromList)`(순번 `itemSeq` 로 늦은 응답 버림, `#iDone[data-chain]`) · 테스트 4개(`tests/test_runner_feed.py`).
- **검토**: Codex gpt-6.3-astra(xhigh, 읽기 전용) 10건 모두 반영 — 찾기 글을 치자마자 일괄 단추 숨김, 트랜잭션, 늦은 응답, 처리 중 창 닫기, 두 번 누르기, 전역 상태 대신 인자, 다음 소식 열기 실패 처리, 날짜 팝오버, API 입력 검사, 테스트 빈틈.
- **시험판 beta.3**: `git archive HEAD` + 바뀐 파일만 덮어 빌드, 이 PC 에 설치(자료 같음). 사용자가 써 보고 "너무 좋군".
- **정식판 준비**: 단축키 기본값을 꺼짐으로(`d3fc2c5`: `config.CALENDAR_HOTKEY_DEFAULT = CALENDAR_HOTKEY_OFF`, `settings.html` 기본·MockAPI·안내 문구, 테스트). 꺼짐이면 `RegisterHotKey`·재시도 없음(`apply_hotkey` 가 `want == old` 로 끝남, `_hotkey_setting == off` 라 재시도 안 잡음). 버전 0.12.0. origin/main(pc-settings 6커밋) 합침(`08fdf29`).
- **만들기**: Git Bash `git archive 08fdf29 | tar -x`(Windows `tar` 는 한글 파일 이름에서 실패, PowerShell 파이프는 바이너리를 깨뜨림) → 출처 모를 `eztalk_*` 수정 빠짐 확인 → PyInstaller + ISCC. 그 폴더에서 테스트 729 통과 · 2 실패(예전 것). 묶인 `calendar.html`·`settings.html` 이 커밋과 같음, `cbm.exe --provider fake test` 0, `cbm.exe update-check` 가 v0.12.0.
- **배포**: PR #6 → `gh pr merge 6 --merge --match-head-commit 08fdf29…` → `git diff 08fdf29 origin/main` 빈 것 → `gh release create v0.12.0 <exe> <exe>.sha256 --generate-notes --target main --latest`. 확인: `check_latest(저장소, "0.11.0")`·`("0.12.0-beta.3")` → 0.12.0, 내려받은 파일 해시 같음, `"0.12.0"` → 없음.
- **이 PC 설치**: sqlite 백업 → 캘린더 `taskkill /PID`(4초) → 조용한 설치 → 캘린더가 `calendar --watch` 로 다시 켜짐, 제어판 0.12.0, 설치된 `calendar.html` 같음, 표별 줄 수·메모 해시 같음, 기록에 새 오류 없음. 처리 상태는 쪽지 1건(id 가장 큰 것)이 처리 완료로 바뀜(설치 사이 사용자가 처리한 것으로 보임). 참고: `Start-Process -Wait` 는 설치 프로그램이 다시 띄운 캘린더까지 기다려 끝나지 않음 → 다음엔 설치 프로그램 PID 만 기다릴 것.
- **못 본 것**: 0.11.0 이 깔린 다른 PC 에서 [업데이트] 로 한 바퀴 · 단축키가 손으로 안 되던 원인 · PR 쪽 Gemini 검토(기다리지 않음).

- **HANDOFF.md 에서 옮긴 줄(12-22)**:
  - 들어간 것: 받은 소식 **Enter 로 확인**(↑↓ 고르기 → Enter 열기 → Enter 처리 완료·다음 소식) · **[모두 처리 완료 (N건)]**(6초 되돌리기) · **캘린더 단축키(기본 꺼짐)**.
  - **단축키 기본값을 '꺼짐'으로 바꿈**(`d3fc2c5`, Claude 판단): 켜 두면 모든 사용자의 워드·파워포인트 `Ctrl + Shift + C`(서식 복사)를 가져가고, 사용자 손으로 안 되던 원인도 못 찾았기 때문. 설정 '캘린더' 탭에서 켬. 이 PC 는 `.env` 에 `CALENDAR_HOTKEY` 가 적혀 있어 그대로.
  - PR #6 (`08fdf29` → main, 합친 커밋 `15ba791`, 빌드한 커밋과 main 내용 같음). 설치 파일 SHA-256 `208940b2…0c9423`(이 PC `packaging\Output\`, GitHub 자산과 같음). 테스트 729 통과(예전 실패 2개 그대로).
  - 이 PC 에 0.12.0 설치함(백업 `data\backup\before-0.12.0_20261218`). 자료 같음 — 다만 설치 사이에 쪽지 1건(가장 최근 것)이 처리 완료로 바뀜(사용자가 처리한 것으로 보임).

### 2-28. 확정 일정을 구글 드라이브 쪽지 폴더에 함께 저장 — 2026-12-21
- 사용자가 같은 일정이 계속 쌓이지 않게 확정 일정 파일 하나를 갱신하는 방식과 개인정보 가림을 승인. GALAXY001에서 `feature/calendar-hotkey`의 73b3c1b 기준 `feature/calendar-drive`로 작업. 기존 수집기 변경 두 개와 백업 두 개는 건드리지 않음.
- 기존 사용자 일정 자동 공개를 막기 위해 새 항목 `ARCHIVE_GDRIVE_CALENDAR`는 기본 꺼짐. `ARCHIVE_GDRIVE`와 둘 다 켜면 바탕화면 캘린더 실행 중 쪽지 감시와 독립적으로 작동. 여러 PC가 같은 파일을 덮어쓰지 않게 한 대에서만 사용.
- `app/extensions/calendar_drive.py`에서 읽기 전용 DB 연결로 변경을 3초마다 확인. 확정 일정 전체의 날짜·시간·제목·장소만 `캘린더_일정.txt`에 반영. 제목·장소는 항상 가림. 날짜가 계좌번호로 가려지지 않도록 형식 검사로 구분. 내용 같으면 갱신 생략, 쓰기 실패 시 30초 뒤 최신본 재시도. 설정을 끄거나 폴더 변경 시 기존 파일은 남김.
- 임시 CBM_HOME과 가상 DB로 설정 저장→파일 갱신→끄기 연동, 설정 JS 구문, 전체 pytest 736 통과·1 건너뜀·기존 `test_cancel_resolution_and_repeat` 두 경우 실패. 실사용 정보나 실제 드라이브로 시험하지 않음.
- 2026-12-21 사용자 설치 요청으로 `0.13.0-beta.1` 제작. HEAD의 git archive ZIP에 이번 실행 코드·설정 예시·버전만 덮어 PyInstaller + Inno Setup 6으로 빌드. `packaging/Output/CBMessengerAI_Setup_0.13.0-beta.1.exe`. 묶은 앱을 임시 CBM_HOME에서 실행해 가상 확정 일정만 저장, 이름 가림, 메모 제외, 변경 없을 때 수정 시각 유지 확인.
- 0.12.0 정상 종료 후 설치판 자료 폴더의 `data/backup/before-0.13.0-beta.1_20261221-120851`에 DB와 환경설정 파일 백업(크기 대조). 설치 종료 코드 0, 등록 버전·실행 파일과 설정 화면 해시·자동 시작 등록·`calendar --watch` 재실행 및 응답 확인. 실제 일정 저장은 기본 꺼짐 그대로. 커밋·푸시·외부 배포 안 함.

### 2-29. 받은 소식 가독성 개편 (목록·상세 창·AI 지시문) — 2026-12-22, `feature/readable-feed`
- **요청**: "쪽지 추출·AI 요약을 어떻게 하면 더 깔끔하고 확실하게" → "AI 판단 근거를 평소에는 접어둬. 시안으로 보여줘" → "굿 가보자구". (`2-28` 은 `feature/calendar-drive` 의 확정 일정 드라이브 저장)
- **왜**: 실제 DB 를 개수만 세어 보니 분석 글이 원문보다 긴 것 555/587, 할 일의 501/622 가 요약·자세히와 겹침, 자세히 머리말이 682종. 원문은 작고 흐린 글씨에 짧은 안쪽 스크롤이었음.
- **상세 창** (`openItem`, `.msg-*`): 한 줄 요약(제목) → 마감 → 할 일 → 자세히 표 → 캘린더 일정 → 원문 → 접힌 'AI 판단 근거'(인용·이유·분류·학교 업무·모델·[다시 분석]). 단추 줄은 아래에 고정. 메일 원문은 예전처럼 접힘. '원문 확인' 경고는 접지 않음. `#dialog2` 를 다른 창도 쓰므로 CSS 는 `.dialog:has(> .msg-scroll)` 로만 적용.
- **목록** (`feedRowHtml`): 보낸 사람·시각 / 요약 2줄 / 중요도·마감. '학교' 꼬리표와 왼쪽 색 막대를 뺌(거르기 단추는 그대로).
- **AI 지시문**: 요약은 40자 안팎 제목식이고 마감을 되풀이하지 않음, 자세히는 0~6줄에 정해진 머리말 10개, 짧은 글은 빈 배열. 스키마·DB 는 그대로. 머리말은 뜻이 같은 것만 통일(`unify_head`). '신청 기한'·'제출 기한'은 구분이 사라지므로 그대로 둠.
- **요약에서 빠진 마감을 다른 곳에 넣음**: 알림(`toast_text`), 요약 복사, 메모에 담기, 오늘 탭의 7일 넘게 남은 쪽지(제목 뒤 '(마감 12/1(화))').
- **예전부터 있던 버그 고침**: `api.item` 이 `verified` 를 DB 의 0/1 그대로 넘겨 화면의 `=== false` 와 안 맞았음 → '원문을 확인하세요' 경고가 실제 앱에서 한 번도 안 떴음. 이제 True/False/None.
- **검토**: 네온 읽기 전용 7건 중 6건 반영(verified, 이상한 마감 글자, 빈 받은 시각, '메일' 줄바꿈, 오늘 탭 마감, 원문 들여쓰기). `:has()` 옛 브라우저 대비는 WebView2 만 쓰므로 반영 안 함.
- **확인**: 전체 테스트 733 통과(예전 실패 2개 그대로). Edge 로 `calendar.html` 예시 화면의 목록·찾기·상세·밝은 화면·Enter 흐름·메모에 담기. 가상 쪽지 5개를 `claude_cli`(claude-sonnet-5-5)로 분석.
- **시험판 `0.13.0-beta.2` 설치 (12-22, 사용자 "어 설치해줘")**: 합친 깨끗한 폴더에서 740 통과·예전 실패 2(처음 한 번은 3초 안에 파일을 기다리는 `test_calendar_drive` 1개도 실패, 다시 돌린 세 번은 통과). PyInstaller + Inno Setup 6, 자료 백업 `data/backup/before-0.13.0-beta.2_20261222-123401`, 설치 종료 코드 0, 버전·묶인 화면·표별 줄 수·`.env` 해시 확인, `calendar --watch` 로 다시 켜짐. 설치 파일은 `cb-messenger-main\packaging\Output\`.
- **설치 뒤 기록에서 본 것(설치 전부터 있던 문제)**: ChatGPT 로그인이 풀려 대체 모델만 쓰는 중인데, 대체 모델 이름이 없는 이름(`opus-5.6`)이라 분석이 실패함. 맞는 이름은 `opus` 또는 `claude-opus-5-6`(둘 다 응답 확인). 사용자 설정이라 바꾸지 않고 알림.
- **못 본 것**: 실제 창에서 쪽지를 열어 본 모습 · ChatGPT 연결에서의 요약 모양 · 이미 분석된 쪽지는 옛 긴 요약 그대로([다시 분석]을 눌러야 바뀜).
- **남은 버그(안 고침)**: `eztalk_parse._untruncate` 는 목록 앞 글이 약 20자, 뒤 글이 약 15자보다 짧으면 빠진 목록을 못 되살리고, 되살려도 조각을 빈칸으로 이어 줄바꿈이 사라짐(`parse_alarm` 도 같음). 조각이 줄 단위인지 실제 창을 보고 정해야 함.

### 2-30. 쪽지 전체 원문 저장·미리보기 표시·자동 재분석 — 2026-12-22, `feature/full-text` (커밋 전)
- **요청**: "쪽지 원문 텍스트 보고 싶은데… 지금은 손실이 있지 않아?" → "방금 커밋, 푸쉬된 거에 우리 논의한 기능을 연결해볼래?"
- **찾은 손실(가상 쪽지로 재현)**: 본문에 `※` 줄이 있으면 마지막 `※` 줄까지 사라짐(54자 → 6자) · 덩어리가 잘린 쪽지는 '보낸…'·'받는…'·`※` 로 시작하는 줄에서 멈춤 · 알림이 저장된 뒤 30분 안에 쪽지를 열면 `Batch` 가 'dup' 으로 전체 원문을 버림 · 30분 뒤에 열면 본문만 바뀌고 AI 는 다시 안 읽음. 실제 DB 는 개수만 셈: 616건 중 `※` 든 것 1건, 줄바꿈 있는 것 328건.
- **읽기**: 보기 창의 법률 안내문은 '정보통신망 이용촉진'이 든 `※` 줄만 인정(`_is_notice`), 그 뒤는 첨부 줄 말고 모두 본문 후보. 안내문이 없는 창은 예전 방식 그대로.
- **묶기**: 알림으로 넘긴 쪽지를 보기 창으로 열면 `replaces`(먼저 저장한 이름표)를 달아 다시 넘김. 적힌 시각이 2분 넘게 다르면 다른 쪽지로 봄(알림 창은 날짜가 없어 시·분만 견줌). 감시 전에 받은 쪽지를 연 것(`reopened`)은 저장된 쪽지를 채울 때만 씀.
- **저장·분석**: `messages.preview`(알림 글만 있음)·`messages.reanalyze`(다시 읽어야 함) 칸 추가. 글이 실제로 길어졌을 때만 AI 를 한 번 더 부르고(생략 규칙은 그대로), 실패하면 옛 요약을 두고 `retry_failed` 가 다시 함. 알림은 다시 안 보내고 처리 완료 표시는 유지. 보관 파일에는 '전체 원문'이라고 적어 한 번 더 덧붙임.
- **일정**: 지난 분석이 찾았던 일정(`same_plan`)은 확정·수정·삭제했을 수 있으니 다시 제안하지 않고, 아직 '제안'인 것의 빈 시각·장소만 채움(`fill_suggested_event`). 새 일정만 제안. 직접 누르는 [다시 분석]은 예전 그대로.
- **화면**: 목록 '미리보기만', 상세 창 원문 위에 안내 한 줄. 예전에 저장된 쪽지에는 표시가 없음(기록이 없음).
- **네온 검토 6건 모두 반영**: 보안 쪽지 판정이 약해진 것(제목과 본문이 같은 보안 안내, 본문 뒤 보안 안내 줄), 지운 일정이 장소가 붙어 되살아남, 짧은 제목 중복 제안, 앞부분만 같은 다른 쪽지, 수동·자동 재분석이 겹칠 때 옛 요약이 남음, 이름표 미갱신. 반영한 뒤의 코드는 다시 검토받지 않음.
- **뺀 것**: 예전에 `※` 로 잘려 저장된 쪽지를 다시 열 때 끝부분이 같으면 합치기 — 끝인사가 같은 다른 쪽지를 덮어쓸 수 있고 해당하는 것이 1건뿐이라 넣지 않음.
- **확인**: 전체 테스트 767 통과(예전 실패 2개 그대로, 새 `tests/test_full_text.py`), Edge 로 예시 화면의 목록·상세 창.
- **창 구조로 읽기(같은 날, 사용자가 실제 긴 쪽지를 열어 줌 — 글자는 가리고 구조·개수만 봄)**: 보기 창은 `법률 안내문 Custom → 이름 없는 스크롤 칸 → 본문 칸 Custom(이름 = 본문 덩어리)`. **덩어리에는 목록과 링크가 통째로 빠져 있음**(실제 쪽지: 덩어리 236자, 전체 747자) → 짧은 목록이 사라지던 원인. 문단은 이름 없는 Text 묶음, `<br>` 은 이름이 줄바꿈인 Custom, 목록 줄은 ListItem 안의 '•' + 글.
  - `EztalkCollector.read_tree` 가 창 전체를 한 번에 받아 옴(UI 자동화 캐시, 162개 부품 2.0초 → 0.3초, 하나씩 읽은 것과 결과 같음. 안 되면 하나씩). 개수 한도 300 없앰(하나씩 읽을 때만 3000). `eztalk_parse.tree_body` 가 문단·목록마다 줄을 나누고 표의 칸은 `칸 | 칸`(표 안의 표는 안쪽 표를 줄대로), `_body_node` 가 본문 칸을 찾음. 못 찾거나 이어 붙인 글보다 짧으면 예전 방식.
  - 읽기가 빨라져서 덜 열린 창을 다시 읽는 횟수를 5 → 12번(`VIEW_TRIES`, 6초쯤)으로 늘림. 비교용 본문에서 '•'·'|' 를 무시. 첨부 칸의 파일 이름에 든 '보안' 은 보안 쪽지 표시로 보지 않음.
  - 본문 칸 안의 '보안'·'비밀번호' 는 이제 길이와 관계없이 본문으로 봄(칸 밖에 있으면 여전히 보안 쪽지, 저장 안 함).
  - 확인: 실제 쪽지 3건(긴 목록·표와 첨부·들여쓴 번호 목록) 모두 빠짐없이, 전체 테스트 775 통과(예전 실패 2개 그대로).
- **못 본 것·남은 한계**: 실제 저장률(3건만 봄) · 보안 쪽지의 실제 창 구조(가상 예시로만 시험) · 제목에 '보안'·'비밀번호' 가 든 보통 쪽지는 본문 첫 줄이 제목과 다르면 보안 쪽지로 보고 저장 안 함(보안 쪽지의 실제 모양을 몰라 그대로 둠).
- **[밀린 쪽지 가져오기] 준비(클릭 없이 구조만 봄)**: 메인 창 목록의 쪽지 한 줄 = `ButtonControl`(Invoke 가능, 아래 부품 없음), 이름은 `받은쪽지 이름 [직위] 11월18일09시30분 제목…`. 위에 `미확인` 단추(안 읽은 것만 보기로 보임, 안 눌러 봄), 읽음 여부는 줄 이름에 안 나옴. **일부 줄에는 시각 대신 `[수신자보기] [삭제]` 가 들어 있고 위에 `[전체 삭제]` 단추도 있음 → 좌표로 누르지 말고 그 줄 부품의 Invoke 만 쓰고, 이름이 `받은쪽지` 로 시작하는 줄만 대상으로.**
- **첫 클릭 시험(12-22, 사용자가 보는 앞에서)**: `전체` 탭은 Invoke 로 바뀜(고른 탭은 폭이 43 → 57). `미확인` 탭은 밀린 것이 없으면 빈 목록. **쪽지 줄은 Invoke 한 번·연달아 두 번(0.08초) 모두 창이 안 열리고 선택(초점)만 됨** → 진짜 마우스 두 번 누르기가 필요해 보임(아직 안 해 봄). 마우스를 올려 화면 차이를 재 보니 `[수신자보기] [삭제]` 가 나타나는 곳은 줄(550×59)의 오른쪽 위 가로 400~550·세로 0~20 뿐 → 누른다면 왼쪽 아래 제목 자리(왼쪽에서 200, 아래에서 14).
- **두 번째 클릭 시험 성공(12-22, 사용자가 보는 앞에서)**: 제목 자리(왼쪽 200·아래에서 14)를 진짜 마우스로 두 번 누르니 0.39초에 보기 창이 뜸, 430자 읽고 닫기까지 1.04초, 모르는 창 없음.
- **[밀린 쪽지 가져오기] 만듦**: `미확인` 탭의 줄을 모두 열고, 그다음 `받음` 탭에서 '미리보기만' 저장된 쪽지(보낸 사람 + 시각 3분 이내, 연 뒤에 글도 견줌)를 찾아 연 뒤 보던 탭으로 돌아감. 한 번에 60건까지. 감시와 같은 스레드에서 돌아 열린 창을 감시가 또 읽지 않음. 읽은 것은 `Batch` 를 거치지 않고 바로 저장 줄로(빨리 이어 열면 앞부분이 같은 다른 쪽지끼리 합쳐지므로), 기다리던 알림 글은 `Batch.opened` 로 치움.
  - 멈춤: 모르는 창 · 마우스가 10픽셀 넘게 움직임(쪽지 사이 포함, 다시 뺏지 않음) · 두 번 연달아 가려짐 · 두 건 연달아 안 열림 · 멈추기. 설정을 바꿔 감시를 다시 켤 때는 열린 쪽지를 닫을 때까지 기다림(`Runner.stop`).
  - **마우스를 올리면 줄 이름의 시각이 `[수신자보기] [삭제]` 로 바뀜** → 누르기 직전 확인은 시각을 뺀 이름과 자리로 함. 시작할 때 마우스가 메신저 위에 있으면 제목 줄로 비켜 둠. 이미 `[삭제]` 가 떠 있는 줄은 열지 않고 '못 읽음' 으로 셈.
  - 네온 검토 11건 중 반영: 위 이름 바뀜, 단추에 없는 스크롤 함수, 잠긴 보안 쪽지 안내문만 있는 창(40자 이하 '보안쪽지'·'비밀번호 입력'), 마우스 다시 뺏기, 미리보기 잘못 짝짓기(글자가 차례대로 들어 있어야 함), 감시가 꺼질 때 버튼이 켜진 채 남음, 화면이 겹쳐 물어보기, 링크만 있는 쪽지. 안 고친 것: SQLite 연결 하나를 스레드가 함께 씀(예전부터 그렇고 읽기만 함), 4글자 '보안쪽지' 이름표(보통 창의 단추 이름일 수 있어 실제 창을 봐야 함).
  - 확인: 전체 테스트 793 통과(예전 실패 2개 그대로), 예시 화면에서 버튼 흐름, 실제 목록은 누르지 않고 읽기만(22줄 모두 보낸 사람·시각 읽힘). 네온 반영 뒤 코드는 다시 검토받지 않음.
- **실제 메신저 시험(12-22, 스크립트로, 내용은 저장·출력 안 함)**: `미확인` 은 비어 있어 "밀린 쪽지가 없어요"로 끝남(2.4초). `받음` 에서 3건 — 처음엔 줄이 모두 '안 보임'으로 나와 아무것도 안 누르고 멈춤: 목록 위쪽 칸 하나의 폭이 실제보다 좁게 적혀 있음(82픽셀) → 보이는 곳은 바로 위 목록 칸과 창만 견주게 고침. 화면 밖 줄은 자리가 (0,0,0,0) 이고 ScrollItem 으로 끌어올 수 있음. 고친 뒤 3건 모두 성공(588·155·67자), 12.7초, 모르는 창 없음, 보던 탭으로 돌아옴.
- **시험판 `0.13.0-beta.3` 설치(12-22, 사용자 "설치")**: 커밋 안 한 작업 폴더 그대로 묶음(`~\projects\cb-messenger\packaging\Output\`). 백업 `data/backup/before-0.13.0-beta.3_20261222-160952`(DB·설정). 버전·버튼 포함·표별 줄 수(쪽지 619·일정 536 등)·`.env` 그대로, 새 칸(preview·reanalyze) 생김, `calendar --watch` 로 다시 켜짐, 켠 뒤 오류 없음. 조용한 설치를 PowerShell `Start-Process -Wait` 로 부르면 다시 켜진 캘린더까지 기다려 안 끝나므로 `-Wait` 대신 `WaitForExit` 를 쓸 것. ChatGPT 로그인은 여전히 풀려 있어 대체 모델(Claude)로 분석 중이고 오늘 분석은 모두 됨.

### 2-31. 설정에서 모델 고르기 · 모델마다 노력치 — 2026-12-22, `feature/model-picker`

- **왜**: 사용자가 대체 모델에 없는 이름(`opus-5.6`)을 적어 분석이 멈췄고, '사고 수준'이 Claude 에는 적용되지 않았음. 사용자: "모델명을 고를 수 있게 해주고, 노력치 넣어주고 하면 어때".
- **모델**: 자유 입력 → 목록에서 고르기. Claude 목록은 `claude_cli_provider.CLAUDE_MODELS` 에 직접 적음(Claude Code 에 목록을 묻는 명령이 없음 → **새 모델이 나오면 여기 한 줄 추가**). ChatGPT 는 로그인한 계정의 목록. 목록에 없는 이름은 '직접 입력…', 저장하면 `SettingsAPI.check_model` 이 짧게 한 번 물어 답하는지 알려 줌(쪽지 내용은 안 보냄). 이미 저장된 목록 밖 이름은 그대로 한 줄로 보여 줌.
  - 별명 `opus` 는 넣지 않음: 이 PC(Claude Code 2.1.348)에서 5.5 가 답함.
- **노력치**: `.env` `AI_ANALYZE_EFFORT`·`AI_DIGEST_EFFORT`·`AI_FALLBACK_EFFORT` (default/low/medium/high). 안 정했으면 `Settings.effort_for` 가 GPT 칸은 옛 `AI_REASONING`, Claude 칸은 기본값. Claude 에는 `claude --effort` 로 보내고, 그 옵션이 없는 옛 Claude Code 면 빼고 다시 부름. Anthropic API 키 연결은 노력치를 보내지 않아 화면에서 막아 둠.
- **밀린 쪽지**: 감시가 켜지면(설정 저장 포함) 10분을 기다리지 않고 바로 한 번 다시 분석. 옛 감시가 하던 분석과 겹치지 않게 `Runner._ai_lock`, 멈춘 감시는 남은 쪽지를 새 감시에 넘김.
- **확인**: 전체 테스트 802 통과(예전부터 실패하는 2개 그대로), 예시 화면에서 고르기·빈 이름 막기·없는 모델 안내. 실제 Opus 5.6 에 가상 쪽지 2건씩: 기본값 18~20초, 낮음 18~19초, 중간 17~18초, 높음 20초(출력 토큰은 높음이 약 2배). 표본이 적어 속도 차이는 참고만. **못 본 것**: 실제 설정 창, ChatGPT 목록(로그인 풀림), Fable 5.2(사용 한도), 교차 리뷰는 받지 않음.
- **시험판 `0.13.0-beta.4` 설치 (12-22)**: `git archive 96abcb0` 폴더에서 PyInstaller + Inno Setup 6(SHA-256 앞 `0bfdff93770d4151`, `packaging\Output\`). 백업 `data/backup/before-0.13.0-beta.4_20261222-165047`. 표별 줄 수 같음, 설정은 새 노력치 3줄만 늘어남(16:52 설정 창에서 저장), 미분석 0, `calendar --watch` 로 다시 켜짐.
  - ⚠ **첫 시도는 종료 코드 5 로 포기**(바뀐 것 없음): Git Bash 에서 실행하면 `installer.iss` 의 `AppRunning()` 이 부르는 `find` 가 Git 의 `find` 로 바뀌어 캘린더를 못 찾고 닫기 신호를 안 보냄. → **설치 파일은 PowerShell 에서 실행**, `Start-Process -Wait` 는 다시 켜진 캘린더까지 기다려 끝나지 않으니 쓰지 않기.

### 2-32. 드라이브 쪽지 파일에서 날짜가 "[계좌번호]"로 가려짐 — 2026-12-22, `fix/redact-dates` (집 PC)
- **원인**: `redact.py` 의 계좌번호 규칙(3~6자리-2~6자리-2~8자리)이 `2026-12-01` 에도 맞음. 새 쪽지 저장(`Archiver.save_*`)은 본문·보낸이만 가리고 날짜는 나중에 붙여 정상이었고, 12-21 에 지난 쪽지를 한꺼번에 내보낼 때는 머리줄까지 완성한 글 전체를 가린 것으로 보임(가려진 자리가 모두 머리줄·마감·일정·할 일). 그 내보내기 코드는 저장소에 없음 = 한 번 쓰고 만 스크립트로 추정, 직접 보지는 못함.
- **같은 규칙의 다른 영향**: AI 에 보내는 글도 `redact` 를 거치므로, 본문에 `2026-12-01` 꼴로 적힌 날짜는 AI 도 못 봤음. 이제 보임(이미 분석된 쪽지는 그대로).
- **고침**: 실제로 있을 수 있는 날짜(19xx·20xx, 월 01~12, 일 01~31)면 계좌번호로 보지 않음. 뒤에 숫자가 더 붙으면(`2026-01-1234567`) 전처럼 가림. 드라이브 사본은 `Archiver.for_drive` 한 곳에서만 만듦(새 쪽지·다시 만들기 공용).
- **함께 고친 것**: 드라이브 요약 줄은 보낸이만 가리고 요약·할 일·일정 제목은 그대로 썼음. AI 를 생략한 쪽지의 요약은 본문 첫 줄이라 번호가 그대로 올라갈 수 있었음 → 같이 가림. 이 PC 파일은 전처럼 원문 그대로.
- **`main.py archive-rebuild [--apply]`** (`app/extensions/archive_rebuild.py`): 드라이브에 있는 달만 DB(읽기 전용)에서 다시 만듦. 기본은 비교만. 드라이브에 있던 쪽지가 DB 에 없거나, 머리줄이 가려졌거나, 마감·일정 날짜가 DB 와 다르거나, 대기 파일이 있으면 바꾸지 않고 멈춤. 백업은 자료 폴더 `data/backup/archive-rebuild_<시각>/`. 화면에는 개수·날짜·숫자 모양만 나옴.
- **확인**: 네온 읽기 전용 검토 7건 반영(인용된 머리줄 오인, 같은 시각·보낸이일 때 빠진 쪽지 못 찾음, 마감 칸의 이름이 화면에 나옴, 쓰기 실패 때 되돌리기, 캘린더가 켜져 있으면 멈춤, 전화번호 규칙이 '날짜 + 1400-1600' 을 가림, 날짜 뒤에 숫자가 이어질 때 누출). 반영한 뒤의 코드는 다시 검토받지 않음. `2026-12-01-05` 는 계좌번호와 구별되지 않아 전처럼 가림. 전체 테스트 851 통과(예전 실패 2개 그대로). 실제 드라이브 파일은 쪽지 수 세기만 해 봄(275·345, 읽기 전용). **못 본 것**: 실제 DB 로 다시 만들기. **예전부터 있던 빈틈(안 고침, 사용자 결정 필요)**: 번호 바로 뒤에 한글이 붙으면(`010-1234-5678로`) 가려지지 않음.

### 2-33. 정식판 0.13.0 준비 — 2026-12-23, `release/0.13.0` (GALAXY001)
- **누락 점검**: beta.4(`36f2fc2`)는 beta.1~3 을 모두 품고 있음. 빠진 것은 `fix/redact-dates`(`d6b8997`) 하나 → 넣음. 합친 뒤 `git branch -r --no-merged` 가 빈 것 확인. 커밋 안 된 것은 `cb-messenger-main` 의 `eztalk_*` 수정뿐 → 출처·테스트가 없어 안 넣음.
- **확인**: 전체 테스트 851 통과·1 건너뜀·2 실패(예전 것). `git archive` 폴더에서 PyInstaller + Inno Setup 6 으로 빌드, 묶인 화면 3개가 커밋과 같음, 임시 `CBM_HOME` 에서 `cbm.exe --provider fake test` 정상. v0.12.0 으로 만든 가상 DB·`.env` 를 0.13.0 으로 열어 줄 수 그대로·새 칸 생김·설정 이어짐. Haiku 5.5 가 `--effort` 를 받음.
- **네온 배포 전 검토(모델 고르기·날짜 가림·업그레이드)**: 배포 막을 결함 없음. '나중에' 5가지, 안 고침:
  1. `config.effort_for`: 대체 모델이 비어 있고 옛 `AI_REASONING=high` 면 설정 저장 때 `AI_FALLBACK_EFFORT=high` 가 적힘 → 나중에 Claude 를 대체로 고르면 '높음'으로 시작.
  2. `settings_api.load`: `.env` 에 별칭(`claude_code`·`gpt` 등)이나 대문자를 손으로 적었으면 고르는 칸이 비고, 저장 때 대체 모델이 지워지거나 저장이 실패함 → `parse_spec` 으로 표준 이름으로 바꿔 내릴 것.
  3. `archive.for_drive`: `room`(쪽지 종류 칸)은 가리지 않음.
  4. `runner._worker`: 켠 직후 밀린 쪽지 재분석이 모두 실패하면 상태의 오류 칸이 비어 있음.
  5. `gui.py` 옛 설정 창은 `AI_REASONING` 만 저장해 새 노력치를 정한 뒤에는 안 먹음.
