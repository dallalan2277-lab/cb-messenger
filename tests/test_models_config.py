"""모델 슬롯·대체 모델·AI 생략·사용량·설정 저장 테스트"""
import json
import queue
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.collectors import message_from_text
from app.config import Settings, save_env
from app.llm.base import LLMProvider, LLMError
from app.llm.factory import FallbackProvider, create_provider, parse_spec
from app.pipeline import build_pipeline
from app.runner import Runner


class Boom(LLMProvider):
    name = "boom"
    def complete(self, system, user, max_tokens=1500):
        raise LLMError("subscription_sharing_usage_limit_exceeded")


class Ok(LLMProvider):
    name = "ok"
    def complete(self, system, user, max_tokens=1500):
        self.last_usage = {"input_tokens": 10, "output_tokens": 3}
        return '{"importance": "중요", "summary": "s"}'


def _settings(tmp_path, **kw):
    s = Settings()
    s.db_path = str(tmp_path / "t.db")
    s.analyze_model = s.digest_model = "fake"
    s.fallback_model, s.reasoning = "", "default"
    s.analyze_effort = s.digest_effort = s.fallback_effort = ""
    s.skip_ai_keywords, s.skip_ai_min_chars = [], 0
    s.include_senders, s.exclude_senders, s.redact_names = [], [], []
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def test_parse_spec():
    assert parse_spec("chatgpt_plan:gpt-5.6-luna") == ("chatgpt_plan", "gpt-5.6-luna")
    assert parse_spec("claude_cli") == ("claude_cli", "")
    assert parse_spec(" OpenAI : gpt-5-mini ") == ("openai", "gpt-5-mini")


def test_fallback_switches_and_records_used_model():
    fp = FallbackProvider(Boom("m1"), Ok("m2"))
    assert fp.complete_json("s", "u")["importance"] == "중요"
    assert (fp.name, fp.model, fp.last_usage["input_tokens"]) == ("ok", "m2", 10)


def test_create_provider_slot_model_and_reasoning(tmp_path):
    s = _settings(tmp_path, reasoning="low")
    p = create_provider(s, "fake:my-model")
    assert p.model == "my-model" and p.reasoning == "low"
    s.fallback_model = "fake:other"
    assert isinstance(create_provider(s, "fake:my-model"), FallbackProvider)


def test_primary_unavailable_uses_fallback(tmp_path):
    s = _settings(tmp_path, fallback_model="fake:backup")
    p = create_provider(s, "nonexistent_provider")   # 주 모델 준비 실패
    assert p.name == "fake" and p.model == "backup"


def test_skip_rule_and_usage_and_separate_digest(tmp_path):
    s = _settings(tmp_path, skip_ai_keywords=["식단"], skip_ai_min_chars=5, digest_model="fake:big")
    pipe = build_pipeline(s, notify_levels=())
    a1 = pipe.handle(message_from_text("11월 식단표 게시했습니다", sender="행정실"))
    a2 = pipe.handle(message_from_text("넵", sender="동료"))
    a3 = pipe.handle(message_from_text("내일까지 회의 자료 제출 바랍니다", sender="교무부장"))
    assert (a1.provider, a1.importance) == ("rule", "참고")
    assert a2.provider == "rule"
    assert a3.provider == "fake" and a3.importance == "긴급"
    pipe.analyzer.digest(pipe.storage.recent())
    assert pipe.analyzer.digest_provider.model == "big"      # 브리핑은 다른 모델
    rows = {(r["purpose"], r["model"]): r for r in pipe.storage.usage_summary("2000-01-01")}
    assert rows[("analyze", "rule-based")]["calls"] == 1     # AI 생략 2건은 사용량 0
    assert rows[("digest", "big")]["calls"] == 1


def test_save_env_keeps_other_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# 주석\nAI_PROVIDER=claude\nREDACT_NAMES=김민수\nAI_ANALYZE=old\n", encoding="utf-8")
    save_env({"AI_ANALYZE": "chatgpt_plan:x", "AI_FALLBACK": "claude_cli"}, env)
    txt = env.read_text(encoding="utf-8")
    assert "# 주석" in txt and "REDACT_NAMES=김민수" in txt
    assert "AI_ANALYZE=chatgpt_plan:x" in txt and "AI_ANALYZE=old" not in txt
    assert "AI_FALLBACK=claude_cli" in txt


# ---------- 대체 모델을 처음에 준비하지 못했을 때 (예: Claude Code 미설치) ----------
def test_missing_fallback_is_reported_and_retried(tmp_path, monkeypatch):
    import app.llm.factory as factory
    real_build = factory._build
    ready = {"ok": False}

    def build(settings, name, model):
        if name == "claude_cli" and not ready["ok"]:
            raise LLMError("Claude Code 가 설치돼 있지 않습니다")
        if name == "claude_cli":
            return Ok("opus")
        if name == "boom":
            return Boom("m1")
        return real_build(settings, name, model)

    monkeypatch.setattr(factory, "_build", build)
    s = _settings(tmp_path, fallback_model="claude_cli:opus")
    p = create_provider(s, "boom")
    assert isinstance(p, FallbackProvider) and "설치" in p.fallback_error

    # 주 모델 실패 + 대체 모델 없음 → 두 이유를 모두 알려 줌
    try:
        p.complete_json("s", "u")
        raise AssertionError("실패해야 함")
    except LLMError as e:
        assert "usage_limit" in str(e) and "대체 모델도 쓸 수 없음" in str(e)

    # 나중에 설치되면 다시 켜지 않아도 대체 모델로 넘어감
    ready["ok"] = True
    assert p.complete_json("s", "u")["importance"] == "중요"
    assert p.fallback_error == "" and (p.name, p.model) == ("ok", "opus")


def test_runner_shows_fallback_warning(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.runner import Runner
    prov = FallbackProvider(Ok("m"), None, build_fallback=lambda: (_ for _ in ()).throw(LLMError("미설치")),
                            fallback_error="미설치")
    pipe = SimpleNamespace(analyzer=SimpleNamespace(provider=prov), storage=None, archiver=None)
    s = _settings(tmp_path, fallback_model="claude_cli:opus")
    r = Runner(s, pipeline=pipe)
    assert "claude_cli:opus" in r.status["ai_fallback_error"] and "미설치" in r.status["ai_fallback_error"]
    prov.fallback, prov.fallback_error = Ok("opus"), ""
    r._refresh_fallback_status()
    assert r.status["ai_fallback_error"] == ""


def test_find_claude_checks_official_install_folder(tmp_path, monkeypatch):
    import app.llm.claude_cli_provider as cc
    monkeypatch.setattr(cc.shutil, "which", lambda name: None)
    monkeypatch.setattr(cc.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("APPDATA", raising=False)
    assert cc.find_claude() is None
    exe = tmp_path / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert cc.find_claude() == str(exe)


# ---------- 노력치 ----------
def _cli(monkeypatch, replies):
    """claude 명령을 흉내 냄. replies: [(종료 코드, stdout, stderr)] → (제공자, 실행한 명령들)"""
    import subprocess
    import app.llm.claude_cli_provider as cc
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        rc, out, err = replies.pop(0)
        return subprocess.CompletedProcess(cmd, rc, out, err)

    monkeypatch.setattr(cc, "find_claude", lambda: "claude")
    monkeypatch.setattr(cc.subprocess, "run", run)
    return cc.ClaudeCLIProvider("claude-opus-5-6"), calls


OK_OUT = '{"result": "{}", "usage": {}}'


def test_claude_effort_is_passed_only_when_chosen(monkeypatch):
    p, calls = _cli(monkeypatch, [(0, OK_OUT, ""), (0, OK_OUT, ""), (0, '{"type": "result", "result": "{}"}', "")])
    p.complete("s", "u")
    assert "--effort" not in calls[0] and calls[0][-2:] == ["--model", "claude-opus-5-6"]
    p.reasoning = "medium"
    p.complete("s", "u")
    assert calls[1][-2:] == ["--effort", "medium"]
    p.complete_json_image("s", "u", b"x", "image/png")
    assert calls[2][-2:] == ["--effort", "medium"]


def test_old_claude_code_without_effort_still_analyzes(monkeypatch):
    p, calls = _cli(monkeypatch, [(1, "", "error: unknown option '--effort'"), (0, OK_OUT, ""), (0, OK_OUT, "")])
    p.reasoning = "high"
    assert p.complete("s", "u") == "{}"
    p.complete("s", "u")
    assert ["--effort" in c for c in calls] == [True, False, False]      # 한 번 알면 다시 묻지 않음


def test_unknown_claude_model_is_explained_in_korean(monkeypatch):
    msg = "There's an issue with the selected model (x). It may not exist or you may not have access to it."
    p, _ = _cli(monkeypatch, [(1, json.dumps({"is_error": True, "result": msg}), "")])
    with pytest.raises(LLMError, match="쓸 수 없습니다"):
        p.complete("s", "u")


def test_each_slot_uses_its_own_effort(tmp_path):
    s = _settings(tmp_path, analyze_model="fake:a", digest_model="fake:a", fallback_model="fake:b",
                  analyze_effort="low", digest_effort="low", fallback_effort="high")
    p = create_provider(s, s.analyze_model)
    assert (p.primary.reasoning, p.fallback.reasoning) == ("low", "high")
    an = build_pipeline(s).analyzer
    assert an.digest_provider is an.provider
    s.digest_effort = "medium"              # 모델은 같아도 노력치가 다르면 따로 만듦
    assert build_pipeline(s).analyzer.digest_provider is not an.provider
    assert create_provider(s, s.digest_model, slot="digest").primary.reasoning == "medium"


# ---------- 밀린 쪽지 바로 다시 분석 ----------
def test_runner_retries_backlog_right_after_start_but_not_twice(tmp_path):
    """설정을 저장해 감시가 다시 켜지면 10분을 기다리지 않음. 옛 감시가 분석 중이면 끝난 뒤에"""
    calls = []
    pipe = SimpleNamespace(analyzer=SimpleNamespace(provider=Ok("m")), archiver=None, storage=None,
                           retry_failed=lambda stopped: calls.append(stopped()) or 1)
    changed = []
    r = Runner(_settings(tmp_path), on_change=lambda: changed.append(1), pipeline=pipe)
    r.q = SimpleNamespace(get=_empty_after(0.01), qsize=lambda: 0)
    t = threading.Thread(target=r._worker, daemon=True)
    with Runner._ai_lock:                   # 옛 감시가 하던 분석
        t.start()
        time.sleep(0.15)
        assert calls == []
    for _ in range(100):
        if changed:
            break
        time.sleep(0.02)
    time.sleep(0.1)
    r.stop()
    t.join(2)
    assert calls == [False] and changed == [1]


def _empty_after(sec):
    def get(timeout=None):
        time.sleep(sec)
        raise queue.Empty
    return get


def test_retry_failed_stops_when_watch_is_replaced(tmp_path):
    from app.models import Message
    pipe = build_pipeline(_settings(tmp_path))
    for i in range(3):
        pipe.storage.add_message(Message(source="manual", sender="가상", body=f"가상 쪽지 {i}", received_at="2026-12-22 09:00"))
    left = len(pipe.storage.unanalyzed_messages())
    assert left == 3
    seen = iter([False, True])
    assert pipe.retry_failed(lambda: next(seen)) == 1
    assert len(pipe.storage.unanalyzed_messages()) == 2
