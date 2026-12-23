"""설정 불러오기 (.env 파일 + 환경변수) 와 저장."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .paths import DATA_DIR, ENV_PATH, ensure_user_dir


def _load_env() -> None:
    ensure_user_dir()
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_PATH, override=True)
    except ImportError:  # python-dotenv 없이도 동작
        pass


_load_env()


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def _bool(key: str, default: bool) -> bool:
    v = _env(key, "")
    return default if v == "" else v.strip().lower() in ("1", "true", "yes", "y", "on", "켜기")


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _f(key: str, default: str = ""):
    return field(default_factory=lambda: _env(key, default))


REASONING_LEVELS = ("default", "low", "medium", "high")
# 스티커 메모 기본값 (설정 화면 '메모' 탭). 색 이름은 storage.STICKY_COLORS 와 같아야 함
STICKY_COLOR_NAMES = ("yellow", "green", "pink", "purple", "blue", "gray")
STICKY_LEVELS = ("small", "medium", "large")      # 새 메모 크기 · 글자 크기 공통 (작게 · 보통 · 크게)
# 캘린더를 꺼내고 내리는 단축키 (설정 화면 '캘린더' 탭, 화면 순서). "off" = 안 씀. 실제 등록은 desktop_calendar/hotkey.py
CALENDAR_HOTKEYS = ("ctrl+shift+c", "ctrl+alt+c", "ctrl+shift+space", "ctrl+alt+space")
CALENDAR_HOTKEY_OFF = "off"
CALENDAR_HOTKEY_DEFAULT = CALENDAR_HOTKEY_OFF   # 기본은 꺼짐: 켜 두면 워드·파워포인트의 Ctrl+Shift+C(서식 복사)를 가져감 → 설정 창에서 골라 켬


def _choice(key: str, allowed: tuple, default: str) -> str:
    """정해진 값 가운데 하나만 (모르는 값·빈 값이면 기본값)"""
    v = _env(key, "").strip().lower()
    return v if v in allowed else default


@dataclass
class Settings:
    # ---- 용도별 모델 슬롯: "제공자" 또는 "제공자:모델" ----
    #   제공자: chatgpt_plan | claude_cli | openai | claude | fake
    #   예) chatgpt_plan:gpt-5.6-luna  /  claude_cli:haiku  /  openai:gpt-5-mini
    provider: str = _f("AI_PROVIDER", "chatgpt_plan")          # 이전 버전 호환용 기본값
    analyze_model: str = field(default_factory=lambda: _env("AI_ANALYZE") or _env("AI_PROVIDER", "chatgpt_plan"))
    digest_model: str = field(default_factory=lambda: _env("AI_DIGEST") or _env("AI_ANALYZE") or _env("AI_PROVIDER", "chatgpt_plan"))
    fallback_model: str = _f("AI_FALLBACK", "")                # 비우면 대체 없음
    # 노력치(사고 수준): default|low|medium|high. 슬롯마다 따로 두고, 안 정했으면 effort_for() 가 옛 AI_REASONING 을 따름
    analyze_effort: str = _f("AI_ANALYZE_EFFORT", "")
    digest_effort: str = _f("AI_DIGEST_EFFORT", "")
    fallback_effort: str = _f("AI_FALLBACK_EFFORT", "")
    reasoning: str = _f("AI_REASONING", "default")             # 옛 공통 값 (GPT 계열에만 적용되던 것)

    # ---- 토큰 절약: AI 를 부르지 않고 '참고'로 처리 ----
    skip_ai_keywords: list[str] = field(default_factory=lambda: _list(_env("SKIP_AI_KEYWORDS", "")))
    skip_ai_min_chars: int = field(default_factory=lambda: int(_env("SKIP_AI_MIN_CHARS", "0") or 0))

    # ---- 제공자별 기본 모델 (슬롯에 모델을 안 적었을 때) ----
    chatgpt_plan_model: str = _f("CHATGPT_PLAN_MODEL", "")
    claude_cli_model: str = _f("CLAUDE_CLI_MODEL", "")
    openai_api_key: str = _f("OPENAI_API_KEY", "")
    openai_model: str = _f("OPENAI_MODEL", "gpt-5-mini")
    anthropic_api_key: str = _f("ANTHROPIC_API_KEY", "")
    claude_model: str = _f("CLAUDE_MODEL", "claude-haiku-5-5")

    # ---- 저장 위치 ----
    db_path: str = field(default_factory=lambda: _env(
        "DB_PATH", str(DATA_DIR / "messages.db")))

    # ---- 개인정보 가리기 ----
    redact_enabled: bool = field(default_factory=lambda: _env("REDACT_ENABLED", "true").lower() == "true")
    redact_names: list[str] = field(default_factory=lambda: _list(_env("REDACT_NAMES", "")))

    # ---- 요약 대상 필터 (비어 있으면 전체) ----
    include_senders: list[str] = field(default_factory=lambda: _list(_env("INCLUDE_SENDERS", "")))
    exclude_senders: list[str] = field(default_factory=lambda: _list(_env("EXCLUDE_SENDERS", "")))
    # 메신저에 표시되는 내 이름 (쉼표로 여러 개) — 보낸 사람이 이 이름과 '정확히' 같은 쪽지(내가 보낸 쪽지)는 저장·분석 안 함
    my_names: list[str] = field(default_factory=lambda: _list(_env("MY_NAMES", "")))

    # ---- 원문·요약 보관 (이 PC / 구글 드라이브 따로) ----
    archive_local_enabled: bool = field(default_factory=lambda: _bool("ARCHIVE_LOCAL", True))
    archive_local_dir: str = field(default_factory=lambda: _env("ARCHIVE_LOCAL_DIR") or str(
        DATA_DIR / "쪽지기록"))
    archive_gdrive_enabled: bool = field(default_factory=lambda: _bool("ARCHIVE_GDRIVE", False))
    archive_gdrive_calendar: bool = field(default_factory=lambda: _bool("ARCHIVE_GDRIVE_CALENDAR", False))
    archive_gdrive_dir: str = _f("ARCHIVE_GDRIVE_DIR", "")            # 비우면 자동으로 찾음
    archive_format: str = _f("ARCHIVE_FORMAT", "txt")                 # txt | md
    archive_gdrive_redact: bool = field(default_factory=lambda: _bool("ARCHIVE_GDRIVE_REDACT", True))
    archive_include_summary: bool = field(default_factory=lambda: _bool("ARCHIVE_SUMMARY", True))
    # 어떤 수집 경로의 메시지를 보관할지 (테스트 입력 manual 은 기본 제외)
    archive_sources: list[str] = field(default_factory=lambda: _list(_env("ARCHIVE_SOURCES", "eztalk,notification")))

    # ---- 바탕화면 캘린더 ----
    calendar_auto_suggest: bool = field(default_factory=lambda: _bool("CALENDAR_AUTO_SUGGEST", True))  # AI 일정 → 캘린더 '제안'
    calendar_auto_confirm: bool = field(default_factory=lambda: _bool("CALENDAR_AUTO_CONFIRM", False))  # 제안 없이 바로 확정

    # ---- 캘린더 단축키 (누르면 캘린더가 앞으로, 다시 누르면 바탕화면 쪽으로) ----
    calendar_hotkey: str = field(default_factory=lambda: _choice(
        "CALENDAR_HOTKEY", CALENDAR_HOTKEYS + (CALENDAR_HOTKEY_OFF,), CALENDAR_HOTKEY_DEFAULT))

    # ---- 스티커 메모 기본값 (새로 만드는 메모에만 적용. 글자 크기는 붙인 메모 창 모두에) ----
    sticky_color: str = field(default_factory=lambda: _choice("STICKY_COLOR", STICKY_COLOR_NAMES, "yellow"))
    sticky_size: str = field(default_factory=lambda: _choice("STICKY_SIZE", STICKY_LEVELS, "medium"))
    sticky_font: str = field(default_factory=lambda: _choice("STICKY_FONT", STICKY_LEVELS, "medium"))

    # ---- 학교 정보 (AI 의 학교 업무 판단에 참고, 모두 선택) ----
    school_name: str = _f("SCHOOL_NAME", "")
    school_duties: str = _f("SCHOOL_DUTIES", "")          # 담당 업무 (예: 3학년 2반 담임, 정보부 정보업무)
    school_senders: str = _f("SCHOOL_SENDERS", "")        # 참고 발신처 (예: 충북교육청, 교무부, @cbe.go.kr)

    # ---- 알림 (쪽지·메일 공통) ----
    notify_enabled: bool = field(default_factory=lambda: _bool("NOTIFY_ENABLED", True))
    notify_scope: str = _f("NOTIFY_SCOPE", "school")          # school | important | all
    notify_high_only: bool = field(default_factory=lambda: _bool("NOTIFY_HIGH_ONLY", False))
    notify_sound: bool = field(default_factory=lambda: _bool("NOTIFY_SOUND", False))
    notify_quiet: bool = field(default_factory=lambda: _bool("NOTIFY_QUIET", True))
    notify_quiet_start: str = _f("NOTIFY_QUIET_START", "22:00")
    notify_quiet_end: str = _f("NOTIFY_QUIET_END", "08:00")
    notify_preview: bool = field(default_factory=lambda: _bool("NOTIFY_PREVIEW", False))
    notify_sources: list[str] = field(default_factory=lambda: _list(_env("NOTIFY_SOURCES", "eztalk,mail")))
    # 오늘 할 일 순서 (능동 비서): 하루 2번 정리·알림, 근무일만
    plan_enabled: bool = field(default_factory=lambda: _bool("PLAN_ENABLED", True))
    plan_times: list[str] = field(default_factory=lambda: _list(_env("PLAN_TIMES", "08:30,12:40")))
    plan_workdays_only: bool = field(default_factory=lambda: _bool("PLAN_WORKDAYS_ONLY", True))

    # ---- 네이버 메일 ----
    mail_enabled: bool = field(default_factory=lambda: _bool("MAIL_ENABLED", False))
    mail_account: str = _f("MAIL_ACCOUNT", "")                # ...@naver.com (비밀번호는 Windows 자격 증명 관리자에)
    mail_interval_min: float = field(default_factory=lambda: float(_env("MAIL_INTERVAL_MIN", "2") or 2))

    # ---- 메신저 수집기 ----
    messenger_collector: str = _f("MESSENGER_COLLECTOR", "eztalk")    # eztalk | notification
    messenger_process: str = _f("MESSENGER_PROCESS", "eztalk.exe")
    messenger_quiet_sec: float = field(default_factory=lambda: float(_env("MESSENGER_QUIET_SEC", "5")))
    messenger_app_keywords: list[str] = field(
        default_factory=lambda: _list(_env("MESSENGER_APP_KEYWORDS", "소통메신저,충북")))
    poll_interval_sec: float = field(default_factory=lambda: float(_env("POLL_INTERVAL_SEC", "0.5")))

    # ---- 사용자 정보 (중요도 판단에 참고) ----
    user_role: str = _f("USER_ROLE", "초등학교 교사")

    # ---- 업데이트 ----
    update_repo: str = _f("UPDATE_REPO", "dallalan2277-lab/cb-messenger")
    update_check: bool = field(default_factory=lambda: _bool("UPDATE_CHECK", True))

    def effort_for(self, slot: str) -> str:
        """슬롯(analyze|digest|fallback)의 노력치. 아직 안 정했으면 옛 AI_REASONING 을 따르되,
        그 값이 적용되지 않던 Claude 구독은 기본값 → 업데이트만으로 갑자기 느려지지 않게."""
        v = str(getattr(self, f"{slot}_effort") or "").strip().lower()
        if v not in REASONING_LEVELS:
            provider = str(getattr(self, f"{slot}_model") or "").split(":", 1)[0].strip().lower()
            v = "default" if provider in ("claude_cli", "claude_code") else self.reasoning.strip().lower()
        return v if v in REASONING_LEVELS else "default"


def get_settings(reload: bool = False) -> Settings:
    if reload:
        _load_env()
    return Settings()


def sticky_defaults() -> dict:
    """스티커 메모 기본값 {color, size, font} (설정 화면 '메모' 탭). 정해진 값만 돌려줌.
    설정 창을 따로 띄워 저장했을 수도 있어 .env 의 그 세 줄만 그때그때 다시 읽음. 메모 창이 열리거나 다시 읽을 때마다
    불리므로 get_settings(reload=True) 처럼 환경 변수 전체를 덮어쓰지 않음. .env 에 없는 값은 환경 변수에서 찾음."""
    values = _env_file_values()
    return {"color": _fresh_choice(values, "STICKY_COLOR", STICKY_COLOR_NAMES, "yellow"),
            "size": _fresh_choice(values, "STICKY_SIZE", STICKY_LEVELS, "medium"),
            "font": _fresh_choice(values, "STICKY_FONT", STICKY_LEVELS, "medium")}


def calendar_hotkey() -> str:
    """캘린더 단축키 설정 값 (정해 둔 조합 중 하나 또는 "off"). 설정을 저장한 직후 다시 등록할 때 쓰므로
    sticky_defaults 처럼 .env 의 그 줄만 다시 읽음 (환경 변수 전체는 안 건드림)."""
    return _fresh_choice(_env_file_values(), "CALENDAR_HOTKEY",
                         CALENDAR_HOTKEYS + (CALENDAR_HOTKEY_OFF,), CALENDAR_HOTKEY_DEFAULT)


def _env_file_values() -> dict:
    """.env 파일에 적힌 값만 읽음 (os.environ 은 건드리지 않음). 못 읽으면 빈 dict"""
    try:
        from dotenv import dotenv_values
        if ENV_PATH.exists():
            return dict(dotenv_values(ENV_PATH))
    except (ImportError, OSError, UnicodeDecodeError):
        pass
    return {}


def _fresh_choice(values: dict, key: str, allowed: tuple, default: str) -> str:
    """.env 에서 방금 읽은 값(없으면 환경 변수) 가운데 정해진 값만, 아니면 기본값"""
    v = values.get(key)
    v = (os.getenv(key, "") if v is None else str(v)).strip().lower()
    return v if v in allowed else default


def save_env(updates: dict[str, str], path: Path = ENV_PATH) -> None:
    """.env 의 해당 키만 바꾸고 나머지 줄(주석 포함)은 그대로 둡니다."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done = set()
    out = []
    for line in lines:
        s = line.strip()
        key = s.split("=", 1)[0].strip() if ("=" in s and not s.startswith("#")) else ""
        if key in updates:
            if key not in done:          # 같은 키가 여러 줄이면 첫 줄만 남김
                out.append(f"{key}={updates[key]}")
                done.add(key)
            continue
        out.append(line)
    for k, v in updates.items():
        if k not in done:
            out.append(f"{k}={v}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    for k, v in updates.items():
        os.environ[k] = v


def _read_env_value(env_path: Path, key: str) -> str | None:
    """.env 에서 key 값 하나 (따옴표·줄 끝 주석은 걷어 냄). 없으면 None."""
    try:
        from dotenv import dotenv_values
        if key in (vals := dotenv_values(env_path)):
            return vals[key] or ""
        return None
    except ImportError:
        pass
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("export "):
            s = s[7:].strip()
        if s.startswith("#") or "=" not in s or s.split("=", 1)[0].strip() != key:
            continue
        v = s.split("=", 1)[1].strip()
        if v[:1] in ("'", '"') and v[:1] in v[1:]:
            return v[1:v.index(v[0], 1)]
        return v.split(" #", 1)[0].strip()
    return None


# ---- 한 번만 하는 설정 정리 ----
THANKS_MARKER = DATA_DIR / ".migrated_skip_thanks"


def migrate_skip_thanks(env_path: Path = ENV_PATH, marker: Path | None = None) -> bool:
    """예전 기본 AI 생략 키워드 '감사합니다' 를 이미 설치한 PC 의 .env 에서 한 번만 지움 (0.10.0).
    거의 모든 공문 쪽지 끝에 붙는 말이라 회의·마감 쪽지가 AI 없이 '참고'로 넘어갔음.
    표시 파일을 남겨, 사용자가 나중에 일부러 다시 넣으면 그대로 둠. 지웠으면 True."""
    marker = THANKS_MARKER if marker is None else marker
    if marker.exists():
        return False
    changed = False
    try:
        if env_path.exists():
            value = _read_env_value(env_path, "SKIP_AI_KEYWORDS")
            if value is not None:
                tokens = [t.strip() for t in value.split(",") if t.strip()]
                if "감사합니다" in tokens:
                    save_env({"SKIP_AI_KEYWORDS": ",".join(t for t in tokens if t != "감사합니다")}, env_path)
                    changed = True
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("0.10.0: SKIP_AI_KEYWORDS 에서 '감사합니다' 정리함\n", encoding="utf-8")
    except OSError:
        return False   # 다음에 켤 때 다시 시도
    return changed


migrate_skip_thanks()
