"""옛 메모 기능에서 남긴 것 테스트 — 저장소의 메모 표와 AI 제공자의 이미지 입력(네트워크 없이).

화면의 캡처·글 메모 기능은 없앴지만 자료(memos 표)와 저장소 메서드는 남아 있다.
"""
from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import httpx

import app.llm.claude_cli_provider as claude_cli
from app.llm.chatgpt_plan_provider import ChatGPTPlanProvider
from app.storage import Storage


# ---------- 저장소 ----------
def test_storage_memo_crud_and_delete_keeps_event(tmp_path):
    storage = Storage(str(tmp_path / "memos.db"))
    memo_id = storage.add_memo(title="처음", details=["가: 나"], items=["하나"], action_items=[])
    assert storage.update_memo(memo_id, title="바꿈", kind="목록", kind_by_user=True)
    row = storage.get_memo(memo_id)
    assert row["title"] == "바꿈" and row["details"] == ["가: 나"] and row["kind_by_user"] is True
    event_id = storage.add_calendar_event(title="연결 일정", date="2026-11-21", origin="memo", memo_id=memo_id)
    assert storage.list_memos()[0]["event_count"] == 1
    deleted = storage.delete_memo(memo_id)
    assert deleted["id"] == memo_id and storage.get_memo(memo_id) is None
    event = next(e for e in storage.calendar_events("2026-11-21", "2026-11-21") if e["id"] == event_id)
    assert event["memo_id"] is None


def test_old_calendar_table_gains_memo_id_column(tmp_path):
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute("""CREATE TABLE calendar_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, date TEXT NOT NULL,
        start_time TEXT DEFAULT '', end_time TEXT DEFAULT '', location TEXT DEFAULT '', note TEXT DEFAULT '',
        status TEXT DEFAULT 'confirmed', origin TEXT DEFAULT 'manual', message_id INTEGER,
        created_at TEXT, updated_at TEXT)""")
    conn.commit()
    conn.close()
    storage = Storage(str(db))
    columns = {row["name"] for row in storage.conn.execute("PRAGMA table_info(calendar_events)")}
    assert {"memo_id", "import_batch"} <= columns


# ---------- 이미지 제공자 ----------
class _Session:
    def is_logged_in(self):
        return True

    def access_token(self, force_refresh=False):
        return "token"


def test_chatgpt_image_body_and_schema_400_retry():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if len(bodies) == 1:
            return httpx.Response(400, text="format unavailable")
        stream = (
            'data: {"type":"response.output_text.delta","delta":"{\\"ok\\":true}"}\n\n'
            'data: {"type":"response.completed","response":{"usage":{"input_tokens":3,"output_tokens":1}}}\n\n'
        )
        return httpx.Response(200, text=stream, headers={"content-type": "text/event-stream"})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ChatGPTPlanProvider("gpt-test", session=_Session(), http=http)
    out = provider.complete_json_image("system", "user", b"image", "image/png", schema={"type": "object"})
    assert out == {"ok": True} and len(bodies) == 2
    content = bodies[1]["input"][0]["content"]
    assert content[0]["type"] == "input_image" and content[0]["image_url"].startswith("data:image/png;base64,")
    assert content[1] == {"type": "input_text", "text": "user"}
    assert "text" in bodies[0] and "text" not in bodies[1]


def test_claude_image_stream_json_shape_and_result(tmp_path, monkeypatch):
    work = tmp_path / "empty"
    work.mkdir()
    calls = []

    def run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        result = {"type": "result", "is_error": False, "result": '{"ok": true}',
                  "usage": {"input_tokens": 7, "output_tokens": 2}}
        return SimpleNamespace(returncode=0, stdout=json.dumps(result) + "\n", stderr="")

    monkeypatch.setattr(claude_cli, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_cli.tempfile, "mkdtemp", lambda prefix: str(work))
    monkeypatch.setattr(claude_cli.subprocess, "run", run)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-pass")
    provider = claude_cli.ClaudeCLIProvider("sonnet")
    assert provider.complete_json_image("system", "user", b"image", "image/png") == {"ok": True}
    cmd, kwargs = calls[0]
    payload = json.loads(kwargs["input"])
    assert "--input-format" in cmd and "stream-json" in cmd and "--verbose" in cmd
    assert payload["message"]["content"][0]["type"] == "image"
    assert payload["message"]["content"][1] == {"type": "text", "text": "user"}
    assert "ANTHROPIC_API_KEY" not in kwargs["env"]
    assert provider.last_usage == {"input_tokens": 7, "output_tokens": 2}
