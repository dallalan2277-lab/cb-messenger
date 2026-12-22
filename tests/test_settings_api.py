"""새 설정 화면의 뒷단(SettingsAPI)과 Claude 상태 확인 — 네트워크·로그인·Windows 없이."""
import json
import subprocess
import time
from types import SimpleNamespace

import pytest

import app.config as config
import app.collectors.naver_mail as naver_mail
import app.llm.chatgpt_auth as auth
import app.llm.chatgpt_plan_provider as plan
import app.llm.claude_cli_provider as cc
import app.secrets_store as secrets_store
from app.config import Settings
from app.desktop_calendar.settings_api import SettingsAPI
from app.llm.base import LLMError


@pytest.fixture
def env(monkeypatch):
    """save_env 가 실제 .env 를 건드리지 않게 가로챔. 저장된 값은 dict 로 모임."""
    saved = {}
    monkeypatch.setattr(config, "save_env", lambda updates, path=None: saved.update(updates))
    monkeypatch.setattr(config, "get_settings", lambda reload=False: Settings())
    monkeypatch.setattr(secrets_store, "load_password", lambda account: None)
    return saved


def _api(tmp_path, **kw):
    return SettingsAPI(tmp_path / "prefs.json", **kw)


def _data(**over):
    d = {
        "models": {"analyze": "chatgpt_plan:gpt-5.6-sol", "digest": "", "fallback": "claude_cli:opus",
                   "efforts": {"analyze": "low", "digest": "high", "fallback": "medium"}},
        "skip": {"keywords": " 식단 , ,급식", "min_chars": "5"},
        "archive": {"local_on": True, "local_dir": "C:\\기록", "gdrive_on": False, "gdrive_dir": "",
                    "gdrive_redact": True, "format": "md", "summary_on": False},
        "mail": {"on": False, "account": "", "interval": "5"},
        "notify": {"on": True, "scope": "school", "high_only": False, "eztalk": True, "mail": False, "sound": False,
                   "preview": False, "quiet": True, "quiet_start": "22:00", "quiet_end": "08:00"},
        "school": {"name": " 가상초등학교 ", "duties": "3학년 2반 담임\n정보부", "senders": "교무부", "role": "교사",
                   "my_names": " 홍길동 ,, 길동이\nX=1 "},
    }
    for k, v in over.items():
        d[k] = {**d[k], **v}
    return d


# ---------- 읽기 ----------
def test_load_has_every_section_and_no_secrets(tmp_path, env):
    (tmp_path / "prefs.json").write_text(json.dumps({"theme": "light"}), encoding="utf-8")
    r = _api(tmp_path, in_calendar=True).load()
    assert r["theme"] == "light" and r["in_calendar"] is True
    assert {"models", "skip", "archive", "mail", "notify", "sticky", "calendar", "school", "providers", "model_hints"} <= set(r)
    assert "memo" not in r                                       # 옛 메모 설정 칸은 없앰
    assert [p["id"] for p in r["providers"]][:2] == ["chatgpt_plan", "claude_cli"]
    assert r["mail"]["password_saved"] is False
    assert "password" not in json.dumps(r).replace("password_saved", "")   # 비밀번호 값은 어디에도 없음
    json.dumps(r)                                                          # 화면으로 보낼 수 있는 값만


def test_theme_defaults_to_dark_when_prefs_missing_or_broken(tmp_path, env):
    assert _api(tmp_path).load()["theme"] == "dark"
    (tmp_path / "prefs.json").write_text("{깨진", encoding="utf-8")
    assert _api(tmp_path).load()["theme"] == "dark"


# ---------- 저장 ----------
def test_save_writes_same_keys_as_old_dialog(tmp_path, env):
    calls = []
    r = _api(tmp_path, on_saved=lambda: calls.append(1) or {"ok": True}).save(_data())
    assert r == {"ok": True, "error": "", "restarted": True, "restart_error": "", "hotkey_error": "",
                 "hotkey": ""} and calls == [1]
    assert env["AI_ANALYZE"] == "chatgpt_plan:gpt-5.6-sol"
    assert env["AI_DIGEST"] == "chatgpt_plan:gpt-5.6-sol"        # 비우면 분석 모델과 같게
    assert env["AI_FALLBACK"] == "claude_cli:opus"
    assert (env["AI_ANALYZE_EFFORT"], env["AI_DIGEST_EFFORT"], env["AI_FALLBACK_EFFORT"]) == ("low", "high", "medium")
    assert env["SKIP_AI_KEYWORDS"] == "식단,급식" and env["SKIP_AI_MIN_CHARS"] == "5"
    assert env["ARCHIVE_LOCAL"] == "true" and env["ARCHIVE_FORMAT"] == "md" and env["ARCHIVE_SUMMARY"] == "false"
    assert not [k for k in env if k.startswith("MEMO_")]         # 옛 메모 설정은 더 쓰지 않음
    assert env["MAIL_ENABLED"] == "false" and env["MAIL_INTERVAL_MIN"] == "5"
    assert env["NOTIFY_SOURCES"] == "eztalk" and env["NOTIFY_QUIET_START"] == "22:00"
    assert env["SCHOOL_NAME"] == "가상초등학교" and env["SCHOOL_DUTIES"] == "3학년 2반 담임, 정보부"
    assert env["MY_NAMES"] == "홍길동,길동이 X=1"                    # 한 줄로, 빈 이름은 뺌


def test_calendar_drive_requires_opt_in_and_round_trips(tmp_path, env, monkeypatch):
    monkeypatch.delenv("ARCHIVE_GDRIVE_CALENDAR", raising=False)
    api = _api(tmp_path)
    assert api.load()["archive"]["gdrive_calendar"] is False
    assert api.save(_data(archive={"gdrive_on": True, "gdrive_calendar": True}))["ok"]
    assert env["ARCHIVE_GDRIVE_CALENDAR"] == "true"
    monkeypatch.setenv("ARCHIVE_GDRIVE_CALENDAR", env["ARCHIVE_GDRIVE_CALENDAR"])
    assert api.load()["archive"]["gdrive_calendar"] is True
    assert api.save(_data(archive={"gdrive_calendar": False}))["ok"]
    assert env["ARCHIVE_GDRIVE_CALENDAR"] == "false"


def test_save_without_calendar_reports_not_restarted(tmp_path, env):
    assert _api(tmp_path).save(_data())["restarted"] is False


def test_save_reports_why_watch_could_not_restart(tmp_path, env):
    """새 설정으로 감시를 못 켜면(예: API 키 없음) 감시가 멈춘 상태 → 이유를 화면에 알려야 함"""
    r = _api(tmp_path, on_saved=lambda: {"ok": False, "error": "OpenAI API 키가 없습니다."}).save(_data())
    assert r["ok"] is True and r["restarted"] is False and "API 키" in r["restart_error"]

    def boom():
        raise RuntimeError("감시 시작 실패")

    assert "감시 시작 실패" in _api(tmp_path, on_saved=boom).save(_data())["restart_error"]
    assert _api(tmp_path, on_saved=lambda: {"ok": False}).save(_data())["restart_error"] == ""   # 감시 없이 켠 캘린더


def test_save_keeps_spaces_inside_folder_names(tmp_path, env):
    r = _api(tmp_path).save(_data(archive={"local_dir": "  C:\\Archive  2026\\쪽지 기록 ",
                                           "gdrive_dir": "G:\\내 드라이브\nX=1"}))
    assert r["ok"] is True
    assert env["ARCHIVE_LOCAL_DIR"] == "C:\\Archive  2026\\쪽지 기록"      # 연속 공백 그대로
    assert env["ARCHIVE_GDRIVE_DIR"] == "G:\\내 드라이브X=1"                 # 줄바꿈만 없앰


def test_chatgpt_models_concurrent_calls_fetch_once(tmp_path, env, monkeypatch):
    import threading
    calls, gate = [], threading.Event()

    def slow_list(sess):
        calls.append(1)
        gate.wait(2)
        return [{"slug": "gpt-a", "display_name": "A"}]

    monkeypatch.setattr(auth, "ChatGPTSession", type("S", (_Sess,), {}))
    monkeypatch.setattr(plan, "list_models", slow_list)
    api, out = _api(tmp_path), []
    threads = [threading.Thread(target=lambda: out.append(api.chatgpt_models())) for _ in range(3)]
    for t in threads:
        t.start()
    time.sleep(0.1)
    gate.set()
    for t in threads:
        t.join(3)
    assert len(calls) == 1 and len(out) == 3 and all(o["options"] for o in out)


def test_save_rejects_missing_or_bad_models(tmp_path, env):
    api = _api(tmp_path)
    assert "분석 모델" in api.save(_data(models={"analyze": ""}))["error"]
    assert "제공자" in api.save(_data(models={"analyze": "nope:gpt"}))["error"]
    assert "모델 이름" in api.save(_data(models={"fallback": "claude_cli:opus\nMAIL_ENABLED=true"}))["error"]
    assert env == {}                                             # 잘못된 값이면 아무것도 저장하지 않음


def test_save_values_cannot_inject_extra_env_lines(tmp_path, env):
    r = _api(tmp_path).save(_data(school={"name": "가상초\nAI_ANALYZE=fake", "role": "교사\r\nX=1"},
                                  archive={"local_dir": "C:\\a\nMAIL_ENABLED=true"},
                                  skip={"keywords": "a\nNOTIFY_SOUND=true"}))
    assert r["ok"] is True
    assert all("\n" not in v and "\r" not in v for v in env.values())


def test_save_validates_quiet_hours_only_when_enabled(tmp_path, env):
    api = _api(tmp_path)
    assert "HH:MM" in api.save(_data(notify={"quiet": True, "quiet_start": "25:00"}))["error"]
    assert env == {}
    r = api.save(_data(notify={"quiet": False, "quiet_start": "", "quiet_end": ""}))
    assert r["ok"] is True and env["NOTIFY_QUIET"] == "false"
    assert "NOTIFY_QUIET_START" not in env                       # 끈 채 비워 둔 시각으로 예전 값을 지우지 않음
    assert "알림 범위" in api.save(_data(notify={"scope": "everything"}))["error"]


def test_save_checks_mail_account_when_given(tmp_path, env):
    api = _api(tmp_path)
    assert api.save(_data(mail={"on": True, "account": "someone@example.com"}))["ok"] is False
    assert api.save(_data(mail={"on": True, "account": " Teacher@Naver.com "}))["ok"] is True
    assert env["MAIL_ACCOUNT"] == "teacher@naver.com" and env["MAIL_ENABLED"] == "true"


def test_save_survives_garbage_input(tmp_path, env):
    api = _api(tmp_path)
    assert api.save(None)["ok"] is False
    assert api.save({"models": {"analyze": "fake"}, "skip": {"min_chars": "많이"}})["ok"] is False   # 알림 범위 없음
    r = api.save({"models": {"analyze": "fake"}, "skip": {"min_chars": "많이"}, "notify": {"scope": "all"}})
    assert r["ok"] is True and env["SKIP_AI_MIN_CHARS"] == "0" and env["MAIL_INTERVAL_MIN"] == "2"


# ---------- 메일 ----------
def test_mail_connect_saves_password_only_to_keyring(tmp_path, env, monkeypatch):
    stored, verified = {}, []
    monkeypatch.setattr(naver_mail, "verify_login", lambda acc, pw: verified.append(acc))
    monkeypatch.setattr(secrets_store, "save_password", lambda acc, pw: stored.update({acc: pw}))
    api = _api(tmp_path)
    assert "비밀번호" in api.mail_connect("teacher@naver.com", "  ")["error"]
    r = api.mail_connect(" Teacher@naver.com", " app-pass-1234 ")
    assert r["ok"] is True and r["account"] == "teacher@naver.com" and verified == ["teacher@naver.com"]
    assert stored == {"teacher@naver.com": "app-pass-1234"}
    assert env == {"MAIL_ENABLED": "true", "MAIL_ACCOUNT": "teacher@naver.com"}
    assert "app-pass-1234" not in json.dumps(r) + json.dumps(env)      # 응답·설정 파일에는 비밀번호 없음


def test_mail_connect_reports_login_failure_without_saving(tmp_path, env, monkeypatch):
    def fail(acc, pw):
        raise naver_mail.MailError("아이디 또는 앱 비밀번호가 맞지 않습니다.")

    stored = {}
    monkeypatch.setattr(naver_mail, "verify_login", fail)
    monkeypatch.setattr(secrets_store, "save_password", lambda acc, pw: stored.update({acc: pw}))
    r = _api(tmp_path).mail_connect("teacher@naver.com", "wrong")
    assert r["ok"] is False and "맞지 않습니다" in r["error"] and stored == {} and env == {}


def test_mail_disconnect_deletes_password(tmp_path, env, monkeypatch):
    deleted = []
    monkeypatch.setattr(secrets_store, "delete_password", lambda acc: deleted.append(acc))
    assert _api(tmp_path).mail_disconnect(" Teacher@naver.com ")["ok"] is True
    assert deleted == ["teacher@naver.com"] and env == {"MAIL_ENABLED": "false"}


# ---------- ChatGPT ----------
class _Sess:
    logged_in = True
    logins = []

    def is_logged_in(self):
        return self.logged_in

    def load(self):
        return {"email": "teacher@example.com", "refresh_token": "비밀"}

    def login(self):
        self.logins.append(1)
        return {"email": "teacher@example.com"}

    def logout(self):
        type(self).logged_in = False


def _wait(fn, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.01)
    return False


def test_chatgpt_status_shows_email_but_never_tokens(tmp_path, env, monkeypatch):
    monkeypatch.setattr(auth, "ChatGPTSession", type("S", (_Sess,), {}))
    r = _api(tmp_path).chatgpt_status()
    assert r == {"logged_in": True, "email": "teacher@example.com", "busy": False, "error": ""}


def test_chatgpt_login_runs_in_background_and_restarts_watch(tmp_path, env, monkeypatch):
    sess = type("S", (_Sess,), {"logins": []})
    monkeypatch.setattr(auth, "ChatGPTSession", sess)
    saved = []
    api = _api(tmp_path, on_saved=lambda: saved.append(1) or {"ok": True})
    assert api.chatgpt_login()["ok"] is True
    assert _wait(lambda: not api.chatgpt_status()["busy"] and saved)
    assert sess.logins == [1] and api.chatgpt_status()["error"] == ""


def test_chatgpt_login_failure_is_reported_and_double_click_blocked(tmp_path, env, monkeypatch):
    import threading
    gate = threading.Event()

    class Slow(_Sess):
        def login(self):
            gate.wait(3)
            raise RuntimeError("로그인 시간이 초과되었습니다.")

    monkeypatch.setattr(auth, "ChatGPTSession", Slow)
    api = _api(tmp_path)
    assert api.chatgpt_login()["ok"] is True
    assert "이미 로그인 중" in api.chatgpt_login()["error"]
    gate.set()
    assert _wait(lambda: not api.chatgpt_status()["busy"])
    assert "시간이 초과" in api.chatgpt_status()["error"]


def test_chatgpt_models_cached_and_needs_login(tmp_path, env, monkeypatch):
    calls = []
    monkeypatch.setattr(auth, "ChatGPTSession", type("S", (_Sess,), {}))
    monkeypatch.setattr(plan, "list_models", lambda s: calls.append(1) or [{"slug": "gpt-a", "display_name": "A", "x": 1}])
    api = _api(tmp_path)
    assert api.chatgpt_models()["options"] == [{"slug": "gpt-a", "display_name": "A"}]
    api.chatgpt_models()
    assert len(calls) == 1
    api.chatgpt_models(True)
    assert len(calls) == 2
    monkeypatch.setattr(auth, "ChatGPTSession", type("S", (_Sess,), {"logged_in": False}))
    assert "로그인" in _api(tmp_path).chatgpt_models()["error"]


# ---------- Claude (공식 Claude Code 명령만) ----------
def _run_result(stdout, returncode=0):
    return lambda cmd, **kw: SimpleNamespace(stdout=stdout, stderr="", returncode=returncode, cmd=cmd, kw=kw)


def test_claude_status_not_installed(monkeypatch):
    monkeypatch.setattr(cc, "find_claude", lambda: None)
    assert cc.claude_status() == {"installed": False, "logged_in": False, "email": "", "plan": "", "error": ""}


def test_claude_status_reads_auth_status_json(monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, env=kw["env"])
        return SimpleNamespace(stdout=json.dumps({"loggedIn": True, "email": "teacher@example.com",
                                                  "subscriptionType": "pro"}), returncode=0)

    monkeypatch.setattr(cc, "find_claude", lambda: "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-be-removed")
    r = cc.claude_status(run=run)
    assert r == {"installed": True, "logged_in": True, "email": "teacher@example.com", "plan": "pro", "error": ""}
    assert seen["cmd"] == ["claude", "auth", "status"] and "ANTHROPIC_API_KEY" not in seen["env"]


def test_claude_status_logged_out_and_unreadable_and_timeout(monkeypatch):
    monkeypatch.setattr(cc, "find_claude", lambda: "claude")
    r = cc.claude_status(run=_run_result(json.dumps({"loggedIn": False, "email": "old@example.com"}), returncode=1))
    assert r["installed"] and not r["logged_in"] and r["email"] == "" and r["error"] == ""
    r = cc.claude_status(run=_run_result("unknown command 'auth'", returncode=1))
    assert r["installed"] and not r["logged_in"] and "확인하지 못했습니다" in r["error"]

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    assert "응답하지" in cc.claude_status(run=slow)["error"]


def test_open_claude_login_uses_official_command(monkeypatch):
    calls = []
    monkeypatch.setattr(cc, "_windows", lambda: True)
    monkeypatch.setattr(cc, "find_claude", lambda: "C:\\claude.exe")
    cc.open_claude_login(popen=lambda cmd, **kw: calls.append(cmd))
    assert calls == [["C:\\claude.exe", "auth", "login"]]
    monkeypatch.setattr(cc, "find_claude", lambda: None)
    with pytest.raises(LLMError, match="설치"):
        cc.open_claude_login(popen=lambda cmd, **kw: calls.append(cmd))


def test_open_claude_install_runs_official_installer_in_visible_window(monkeypatch):
    calls = []
    monkeypatch.setattr(cc, "_windows", lambda: True)
    cc.open_claude_install(popen=lambda cmd, **kw: calls.append(cmd))
    assert calls[0][0] == "powershell" and "https://claude.ai/install.ps1" in calls[0][-1]
    assert "-WindowStyle" not in calls[0]                        # 숨기지 않음 — 사용자가 진행을 봄


def test_settings_api_claude_status_cached_until_refresh(tmp_path, env, monkeypatch):
    calls = []
    monkeypatch.setattr(cc, "claude_status", lambda: calls.append(1) or {"installed": True, "logged_in": False,
                                                                         "email": "", "plan": "", "error": ""})
    api = _api(tmp_path)
    api.claude_status()
    api.claude_status()
    assert len(calls) == 1
    api.claude_status(True)
    assert len(calls) == 2


def test_settings_api_claude_login_reports_errors(tmp_path, env, monkeypatch):
    def fail():
        raise LLMError("Claude Code 가 설치돼 있지 않습니다. 먼저 설치하세요.")

    monkeypatch.setattr(cc, "open_claude_login", fail)
    assert "설치" in _api(tmp_path).claude_login()["error"]
    monkeypatch.setattr(cc, "open_claude_login", lambda: None)
    assert _api(tmp_path).claude_login() == {"ok": True, "error": ""}


# ---------- 그 밖 ----------
def test_usage_rows_are_labelled(tmp_path, env):
    rows = [{"provider": "chatgpt_plan", "model": "gpt-5.6-sol", "purpose": "analyze", "calls": 3, "inp": 1200, "outp": None},
            {"provider": "claude_cli", "model": "opus", "purpose": "digest", "calls": 1, "inp": 10, "outp": 5},
            {"provider": "chatgpt_plan", "model": "gpt-5.6-sol", "purpose": "memo", "calls": 2, "inp": 20, "outp": 8}]
    r = _api(tmp_path, usage_fn=lambda since: rows).usage()
    assert r["since"].endswith("-01")
    assert r["rows"][0] == {"purpose": "분석", "provider": "ChatGPT 구독", "model": "gpt-5.6-sol", "calls": 3, "inp": 1200, "outp": 0}
    assert r["rows"][1]["purpose"] == "브리핑" and r["rows"][1]["provider"] == "Claude 구독"
    assert r["rows"][2]["purpose"] == "메모"
    assert _api(tmp_path).usage()["rows"] == []


def test_pick_folder_and_close_without_window(tmp_path, env):
    api = _api(tmp_path)
    assert api.pick_folder("C:\\") == {"path": ""} and api.close() == {"ok": True}


def test_only_public_methods_are_exposed(tmp_path, env):
    """pywebview 는 _ 로 시작하지 않는 것을 화면에 노출함 → 화면 계약에 있는 것만 공개돼 있어야 함"""
    public = {n for n in dir(_api(tmp_path)) if not n.startswith("_")}
    assert public == {"load", "save", "chatgpt_status", "chatgpt_login", "chatgpt_logout", "chatgpt_models", "check_model",
                      "claude_status", "claude_login", "claude_install", "usage", "mail_connect", "mail_disconnect",
                      "notify_test", "pick_folder", "open_test_screen", "close"}


def test_calendar_open_settings_falls_back_to_separate_window(tmp_path, monkeypatch):
    import subprocess as sp
    from app.desktop_calendar.api import CalendarAPI
    from app.storage import Storage
    started = []
    monkeypatch.setattr(sp, "Popen", lambda cmd, **kw: started.append(cmd))
    api = CalendarAPI(Storage(str(tmp_path / "t.db")), tmp_path / "prefs.json")
    assert api.open_settings() == {"ok": True, "inline": False}      # 창(host) 없이 = 따로 띄움
    assert started and started[0][-1] == "settings"
    assert api._usage_summary("2000-01-01") == []


def test_sticky_settings_load_and_save(tmp_path, env, monkeypatch):
    for key in ("STICKY_COLOR", "STICKY_SIZE", "STICKY_FONT"):
        monkeypatch.delenv(key, raising=False)
    assert _api(tmp_path).load()["sticky"] == {"color": "yellow", "size": "medium", "font": "medium"}
    monkeypatch.setenv("STICKY_COLOR", "blue")
    monkeypatch.setenv("STICKY_SIZE", "large")
    monkeypatch.setenv("STICKY_FONT", "아무거나")
    assert _api(tmp_path).load()["sticky"] == {"color": "blue", "size": "large", "font": "medium"}

    assert _api(tmp_path).save(_data())["ok"] is True
    assert not [k for k in env if k.startswith("STICKY_")]       # 메모 탭 값이 안 오면 기존 값을 건드리지 않음
    data = _data()
    data["sticky"] = {"color": "green", "size": "small", "font": "large"}
    assert _api(tmp_path).save(data)["ok"] is True
    assert (env["STICKY_COLOR"], env["STICKY_SIZE"], env["STICKY_FONT"]) == ("green", "small", "large")
    data["sticky"] = {"color": "red\nAI_ANALYZE=fake", "size": 3, "font": None}
    assert _api(tmp_path).save(data)["ok"] is True                # 모르는 값은 원래 기본값으로 (.env 에 끼워 넣지 못함)
    assert (env["STICKY_COLOR"], env["STICKY_SIZE"], env["STICKY_FONT"]) == ("yellow", "medium", "medium")
    env.clear()
    data["sticky"] = {"color": " Pink "}                          # 온 칸만 고침 (앞뒤 빈칸·대문자는 맞춰 줌), 안 온 칸은 그대로
    assert _api(tmp_path).save(data)["ok"] is True
    assert env["STICKY_COLOR"] == "pink" and "STICKY_SIZE" not in env and "STICKY_FONT" not in env
    data["sticky"] = "깨진 값"
    env.clear()
    assert _api(tmp_path).save(data)["ok"] is True and not [k for k in env if k.startswith("STICKY_")]


def test_plan_settings_load_and_save(tmp_path, env, monkeypatch):
    monkeypatch.setenv("PLAN_TIMES", "09:00,13:10")
    monkeypatch.setenv("PLAN_WORKDAYS_ONLY", "false")
    noti = _api(tmp_path).load()["notify"]
    assert noti["plan_on"] is True and noti["plan_morning"] == "09:00" and noti["plan_noon"] == "13:10"
    assert noti["plan_workdays"] is False
    d = _data()
    d["notify"].update({"plan_on": False, "plan_morning": "08:40", "plan_noon": "15:30", "plan_workdays": True})
    assert _api(tmp_path).save(d)["ok"]
    assert env["PLAN_ENABLED"] == "false" and env["PLAN_TIMES"] == "08:40,15:30" and env["PLAN_WORKDAYS_ONLY"] == "true"


@pytest.mark.parametrize("m,n", [("13:00", "12:00"), ("25:00", "12:40"), ("08:30", "")])
def test_plan_settings_reject_bad_times(tmp_path, env, m, n):
    d = _data()
    d["notify"].update({"plan_morning": m, "plan_noon": n})
    if n == "":
        assert _api(tmp_path).save(d)["ok"]            # 비우면 기본 12:40
        assert env["PLAN_TIMES"] == "08:30,12:40"
    else:
        r = _api(tmp_path).save(d)
        assert r["ok"] is False and "정리 시각" in r["error"]


def test_calendar_hotkey_load_and_save(tmp_path, env, monkeypatch):
    monkeypatch.delenv("CALENDAR_HOTKEY", raising=False)
    assert _api(tmp_path).load()["calendar"] == {"hotkey": "off"}              # 기본은 꺼짐
    monkeypatch.setenv("CALENDAR_HOTKEY", "ctrl+shift+c")
    assert _api(tmp_path).load()["calendar"] == {"hotkey": "ctrl+shift+c"}

    assert _api(tmp_path).save(_data())["ok"] is True
    assert "CALENDAR_HOTKEY" not in env                           # 캘린더 탭 값이 안 오면 기존 값을 건드리지 않음
    data = _data()
    data["calendar"] = {"hotkey": " Ctrl+Alt+Space "}
    assert _api(tmp_path).save(data)["ok"] is True and env["CALENDAR_HOTKEY"] == "ctrl+alt+space"
    data["calendar"] = {"hotkey": "off"}
    assert _api(tmp_path).save(data)["ok"] is True and env["CALENDAR_HOTKEY"] == "off"
    env.clear()
    for bad in ("f9", "ctrl+c\nAI_ANALYZE=fake", 3, None):          # 정해 둔 조합이 아니면 저장하지 않음
        data["calendar"] = {"hotkey": bad}
        assert _api(tmp_path).save(data)["ok"] is True and "CALENDAR_HOTKEY" not in env
    data["calendar"] = "깨진 값"
    assert _api(tmp_path).save(data)["ok"] is True and "CALENDAR_HOTKEY" not in env


def test_save_passes_on_hotkey_problem_from_calendar(tmp_path, env):
    """고른 단축키를 다른 프로그램이 쓰고 있으면 캘린더가 알려 준 이유를 저장 결과에 실어 화면에 보임"""
    reply = {"ok": True, "hotkey_error": "단축키 Ctrl + Alt + C 는 못 씁니다.", "hotkey": "ctrl+shift+c"}
    r = _api(tmp_path, on_saved=lambda: reply).save(_data())
    assert r["ok"] is True and r["restarted"] is True and r["hotkey_error"] == "단축키 Ctrl + Alt + C 는 못 씁니다."
    assert r["hotkey"] == "ctrl+shift+c"                              # 실제로 살아 있는 조합 (화면이 고른 칸을 되돌림)
    r = _api(tmp_path).save(_data())                                  # 캘린더 없이 연 설정 창
    assert r["hotkey_error"] == "" and r["hotkey"] == ""


# ---------- 모델 고르기 · 노력치 ----------
def test_load_offers_named_models_and_effort_per_slot(tmp_path, env, monkeypatch):
    for k in ("AI_ANALYZE_EFFORT", "AI_DIGEST_EFFORT", "AI_FALLBACK_EFFORT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("AI_ANALYZE", "chatgpt_plan:gpt-a")
    monkeypatch.setenv("AI_DIGEST", "claude_cli")
    monkeypatch.setenv("AI_FALLBACK", "claude_cli:claude-opus-5-6")
    monkeypatch.setenv("AI_REASONING", "high")
    r = _api(tmp_path).load()
    # 옛 공통 값은 GPT 칸에만 이어지고, 적용되지 않던 Claude 는 기본값
    assert r["models"]["efforts"] == {"analyze": "high", "digest": "default", "fallback": "default"}
    assert {"id": "claude-opus-5-6", "label": "Opus 5.6"} in r["model_hints"]["claude_cli"]
    assert "claude_cli" in r["effort_providers"] and "claude" not in r["effort_providers"]
    monkeypatch.setenv("AI_FALLBACK_EFFORT", "medium")
    assert _api(tmp_path).load()["models"]["efforts"]["fallback"] == "medium"


def test_save_ignores_unknown_or_missing_effort(tmp_path, env):
    assert _api(tmp_path).save(_data(models={"efforts": {"analyze": "ultra\nX=1", "digest": None}}))["ok"]
    assert not [k for k in env if k.endswith("_EFFORT")]
    assert _api(tmp_path).save(_data(models={"efforts": "high"}))["ok"]
    assert not [k for k in env if k.endswith("_EFFORT")]


def test_check_model_asks_once_without_fallback(tmp_path, env, monkeypatch):
    import app.llm.factory as factory
    seen = []

    class P:
        reasoning, timeout = "high", 180

        def complete(self, system, user, max_tokens=0):
            seen.append((self.reasoning, self.timeout, user))
            if len(seen) > 1:
                raise LLMError("이 이름의 Claude 모델을 쓸 수 없습니다.")
            return "확인"

    monkeypatch.setattr(factory, "create_provider",
                        lambda s, spec, with_fallback=True: seen.clear() if with_fallback else P())
    api = _api(tmp_path)
    assert api.check_model("claude_cli:claude-opus-9") == {"ok": True, "error": ""}
    assert seen[0][:2] == ("default", 60)
    assert "쓸 수 없습니다" in api.check_model("claude_cli:claude-opus-9")["error"]
    assert "모델 이름" in api.check_model("claude_cli:a b")["error"] and len(seen) == 2
