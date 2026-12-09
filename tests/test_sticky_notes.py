"""스티커 메모 테스트 (Windows·pywebview 없이): Storage · CalendarAPI · 위치 계산 · 메모 창 관리(가짜 Win32·가짜 창)

여기 나오는 메모 내용은 모두 가상 예시입니다.
"""
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as config_mod
from app import storage as storage_mod
from app.config import STICKY_COLOR_NAMES, Settings
from app.desktop_calendar import sticky_windows as sw
from app.desktop_calendar.api import CalendarAPI
from app.desktop_calendar.widget import Host, Shutdown
from app.storage import STICKY_BODY_MAX, STICKY_COLORS, STICKY_TITLE_MAX, Storage

AREA = (0, 0, 1920, 1040)
CAL_HWND = 1234
NOT_FOUND = {"ok": False, "error": "메모를 찾지 못했어요.", "note": None}
NOTE_KEYS = {"id", "title", "body", "color", "pinned", "x", "y", "w", "h", "created_at", "updated_at"}


STICKY_ENV = ("STICKY_COLOR", "STICKY_SIZE", "STICKY_FONT")


@pytest.fixture(autouse=True)
def default_settings(monkeypatch):
    """설정의 메모 기본값이 이 PC 의 .env 와 상관없이 원래 기본값(노랑·보통·보통)에서 시작하게.
    바꿔 보는 시험은 monkeypatch.setenv 로."""
    for key in STICKY_ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(config_mod, "get_settings", lambda reload=False: Settings())


@pytest.fixture
def clock(monkeypatch):
    """고친 시각이 부를 때마다 1초씩 늘게 (같은 1/1000초에 두 번 고쳐도 순서를 알 수 있게)"""
    state = {"n": 0}

    def now():
        state["n"] += 1
        return f"2026-12-01 09:00:{state['n']:02d}.000"

    monkeypatch.setattr(storage_mod, "_sticky_now", now)
    return state


@pytest.fixture
def store(tmp_path, clock):
    s = Storage(str(tmp_path / "t.db"))
    yield s
    s.close()


# ───────────────────────── Storage ─────────────────────────
def test_add_get_list_update(store):
    a = store.add_sticky_note(title="12월 할 일", body="방학 안내문 보내기")
    b = store.add_sticky_note(body="프린터 토너 신청", color="green", pinned=True)
    assert set(a) == NOTE_KEYS
    assert (a["title"], a["body"], a["color"], a["pinned"]) == ("12월 할 일", "방학 안내문 보내기", "yellow", False)
    assert (b["title"], b["color"], b["pinned"]) == ("", "green", True)
    assert (a["x"], a["y"], a["w"], a["h"]) == (None, None, None, None)
    assert a["created_at"] == a["updated_at"]
    assert store.get_sticky_note(a["id"]) == a
    assert [n["id"] for n in store.list_sticky_notes()] == [b["id"], a["id"]]      # 최근에 고친 것이 위

    changed = store.update_sticky_note(a["id"], body="방학 안내문 보내기 (완료)")
    assert changed["body"] == "방학 안내문 보내기 (완료)" and changed["title"] == "12월 할 일"
    assert changed["updated_at"] > a["updated_at"] and changed["created_at"] == a["created_at"]
    assert [n["id"] for n in store.list_sticky_notes()] == [a["id"], b["id"]]


def test_same_time_orders_by_id(store, monkeypatch):
    monkeypatch.setattr(storage_mod, "_sticky_now", lambda: "2026-12-01 09:00:00.000")
    ids = [store.add_sticky_note(body=f"메모 {i}")["id"] for i in range(3)]
    assert [n["id"] for n in store.list_sticky_notes()] == ids[::-1]


def test_pin_and_geometry_keep_updated_at(store):
    a = store.add_sticky_note(body="회의 자료 챙기기")
    pinned = store.update_sticky_note(a["id"], pinned=True)
    assert pinned["pinned"] is True and pinned["updated_at"] == a["updated_at"]
    assert store.set_sticky_note_geometry(a["id"], 300, 200, 260, 240) is True
    moved = store.get_sticky_note(a["id"])
    assert (moved["x"], moved["y"], moved["w"], moved["h"]) == (300, 200, 260, 240)
    assert moved["updated_at"] == a["updated_at"]
    assert store.update_sticky_note(a["id"], pinned=False)["updated_at"] == a["updated_at"]
    assert store.update_sticky_note(a["id"], body="회의 자료 챙기기")["updated_at"] == a["updated_at"]   # 같은 글
    assert store.update_sticky_note(a["id"], color="pink")["updated_at"] > a["updated_at"]


def test_title_and_body_are_cut(store):
    a = store.add_sticky_note(title="가" * (STICKY_TITLE_MAX + 50), body="나" * (STICKY_BODY_MAX + 1))
    assert len(a["title"]) == STICKY_TITLE_MAX and len(a["body"]) == STICKY_BODY_MAX
    b = store.update_sticky_note(a["id"], title="다" * 300, body="라" * (STICKY_BODY_MAX + 10))
    assert b["title"] == "다" * STICKY_TITLE_MAX and b["body"] == "라" * STICKY_BODY_MAX


def test_wrong_color_ignored(store):
    a = store.add_sticky_note(body="색 시험", color="red")
    assert a["color"] == "yellow"
    for color in STICKY_COLORS:
        assert store.update_sticky_note(a["id"], color=color)["color"] == color
    before = store.get_sticky_note(a["id"])
    after = store.update_sticky_note(a["id"], color="rainbow")
    assert after == before                                  # 색도 고친 시각도 그대로
    assert store.update_sticky_note(a["id"], color=None) == before


def test_soft_delete_restore(store):
    a = store.add_sticky_note(body="지웠다 되살릴 메모", pinned=True)
    store.set_sticky_note_geometry(a["id"], 100, 100, 240, 220)
    assert store.delete_sticky_note(a["id"]) is True
    assert store.delete_sticky_note(a["id"]) is False       # 이미 지운 것
    assert store.get_sticky_note(a["id"]) is None
    assert store.list_sticky_notes() == []
    assert store.update_sticky_note(a["id"], body="x") is None
    assert store.set_sticky_note_geometry(a["id"], 1, 2, 3, 4) is False
    gone = store.get_sticky_note(a["id"], include_deleted=True)
    assert gone["body"] == "지웠다 되살릴 메모" and gone["pinned"] is False     # 지우면 바탕화면에서도 뗌

    back = store.restore_sticky_note(a["id"])
    assert back["body"] == "지웠다 되살릴 메모" and back["pinned"] is False
    assert back["updated_at"] == a["updated_at"] and (back["x"], back["y"]) == (100, 100)
    assert [n["id"] for n in store.list_sticky_notes()] == [a["id"]]


def test_missing_and_odd_ids(store):
    for bad in (999, 0, -1, None, "abc", True, 1.5):
        assert store.get_sticky_note(bad) is None
        assert store.update_sticky_note(bad, body="x") is None
        assert store.delete_sticky_note(bad) is False
        assert store.restore_sticky_note(bad) is None
        assert store.set_sticky_note_geometry(bad, 1, 2, 3, 4) is False


def test_purge_only_old_deleted(store):
    old = store.add_sticky_note(body="오래전에 지운 메모")
    recent = store.add_sticky_note(body="방금 지운 메모")
    kept = store.add_sticky_note(body="안 지운 메모")
    store.delete_sticky_note(old["id"])
    store.delete_sticky_note(recent["id"])
    with store.conn:
        store.conn.execute("UPDATE sticky_notes SET deleted_at='2000-01-01 00:00:00.000' WHERE id=?", (old["id"],))
        store.conn.execute("UPDATE sticky_notes SET deleted_at='2999-01-01 00:00:00.000' WHERE id=?", (recent["id"],))
    assert store.purge_deleted_sticky_notes() == 1
    assert store.get_sticky_note(old["id"], include_deleted=True) is None
    assert store.get_sticky_note(recent["id"], include_deleted=True) is not None
    assert store.restore_sticky_note(recent["id"])["body"] == "방금 지운 메모"
    assert store.get_sticky_note(kept["id"])["body"] == "안 지운 메모"
    assert store.purge_deleted_sticky_notes() == 0


def test_old_db_without_table_gains_it(tmp_path):
    path = str(tmp_path / "old.db")
    first = Storage(path)
    with first.conn:
        first.conn.execute("DROP TABLE sticky_notes")       # 스티커 메모가 생기기 전의 DB
    first.close()
    again = Storage(path)
    try:
        tables = {row["name"] for row in again.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "sticky_notes" in tables
        assert again.list_sticky_notes() == []
        assert again.add_sticky_note(body="새로 생긴 표에 적기")["id"] == 1
    finally:
        again.close()


# ───────────────────────── CalendarAPI ─────────────────────────
class FakeHost:
    """CalendarAPI 가 알리는 쪽 (창 없이 불린 것만 적음)"""
    def __init__(self):
        self.calls = []
        self.syncs = []         # 부를 때마다의 sync 값 (창을 여닫을 일이 있는 변경인지)

    def notes_changed(self, note_id=None, source="", sync=True):
        self.calls.append((note_id, source))
        self.syncs.append(sync)
        return True


@pytest.fixture
def api(tmp_path, store):
    a = CalendarAPI(store, tmp_path / "prefs.json")
    a._host = FakeHost()
    return a


def test_api_public_names():
    public = {name for name in dir(CalendarAPI) if not name.startswith("_")}
    assert {"notes_list", "note_create", "note_update", "note_delete", "note_restore"} <= public
    assert not [name for name in public if name.startswith("memo")]         # 옛 캡처·글 메모 API 는 없음
    assert not [name for name in public if "note" in name and name not in
                {"notes_list", "note_create", "note_update", "note_delete", "note_restore"}]


def test_api_instance_hides_internals(api):
    assert all(name.startswith("_") for name in vars(api))     # pywebview 는 _ 로 시작하지 않는 속성을 화면에 내보냄


def test_api_shapes(api):
    assert api.notes_list() == {"ok": True, "notes": []}
    made = api.note_create()
    assert made["ok"] is True and made["error"] == "" and set(made["note"]) == NOTE_KEYS
    assert (made["note"]["title"], made["note"]["body"], made["note"]["color"], made["note"]["pinned"]) == ("", "", "yellow", False)
    full = api.note_create({"title": "3반 상담", "body": "목요일 오후 4시", "color": "blue", "pinned": True})["note"]
    assert (full["title"], full["body"], full["color"], full["pinned"]) == ("3반 상담", "목요일 오후 4시", "blue", True)
    assert api.note_create({"color": 7, "title": None})["note"]["color"] == "yellow"
    assert api.note_create("이상한 값")["ok"] is True

    nid = full["id"]
    upd = api.note_update(nid, {"body": "목요일 오후 4시, 교실", "pinned": False})
    assert upd["ok"] is True and upd["error"] == ""
    assert upd["note"]["body"] == "목요일 오후 4시, 교실" and upd["note"]["pinned"] is False
    same = api.note_update(nid, {"title": 5, "body": None, "color": ["blue"], "pinned": "yes", "x": 1})
    assert same["ok"] is True and same["note"] == upd["note"]                  # 꼴이 안 맞는 값은 버림
    assert api.note_update(nid, None)["note"] == upd["note"]

    listed = api.notes_list()
    assert listed["ok"] is True and nid in [n["id"] for n in listed["notes"]]

    gone = api.note_delete(nid)
    assert gone["ok"] is True and gone["note"]["id"] == nid and gone["note"]["pinned"] is False
    assert nid not in [n["id"] for n in api.notes_list()["notes"]]
    back = api.note_restore(nid)
    assert back["ok"] is True and back["note"]["body"] == "목요일 오후 4시, 교실"
    assert nid in [n["id"] for n in api.notes_list()["notes"]]


def test_api_missing_note(api):
    nid = api.note_create({"body": "곧 지울 메모"})["note"]["id"]
    api.note_delete(nid)
    api._host.calls.clear()
    assert api.note_update(nid, {"body": "x"}) == NOT_FOUND
    assert api.note_delete(nid) == NOT_FOUND
    for bad in (999, None, "abc", True):
        assert api.note_update(bad, {"body": "x"}) == NOT_FOUND
        assert api.note_delete(bad) == NOT_FOUND
        assert api.note_restore(bad) == NOT_FOUND
    assert api._note_get(999) is None
    assert api._note_geometry(999, 1, 2, 3, 4) is False
    assert api._host.calls == []                             # 못 찾았으면 알리지 않음


def test_api_tells_host_with_source(api):
    nid = api.note_create({"body": "알림 시험"})["note"]["id"]
    api.note_update(nid, {"pinned": True})
    api.note_delete(nid)
    api.note_restore(nid)
    assert api._host.calls == [(nid, "calendar")] * 4
    api._host.calls.clear()
    api._note_update(nid, {"body": "메모 창에서 고침"}, f"note:{nid}")
    other = api._note_create({"pinned": True}, "tray", geometry=(50, 60, 240, 220))["note"]
    assert (other["x"], other["y"], other["w"], other["h"], other["pinned"]) == (50, 60, 240, 220, True)
    api._note_delete(other["id"], "note:%d" % other["id"])
    assert api._host.calls == [(nid, f"note:{nid}"), (other["id"], "tray"), (other["id"], "note:%d" % other["id"])]
    api._host.calls.clear()
    assert api._note_geometry(nid, 10, 20, 240, 220) is True
    assert api._host.calls == []                             # 위치만 바뀐 것은 알리지 않음


def test_api_sync_flag_only_when_windows_may_change(api):
    """글·색만 바뀐 자동 저장은 sync=False (그때마다 창 목록을 다시 맞추지 않게)"""
    host = api._host
    nid = api.note_create({"body": "안 붙인 메모"})["note"]["id"]
    assert host.syncs == [False]
    api.note_update(nid, {"body": "글만 고침"})
    api.note_update(nid, {"color": "green", "title": "제목"})
    api.note_update(nid, {"pinned": False})                  # 이미 떼어 있음 → 바뀐 것 없음
    assert host.syncs == [False] * 4
    api.note_update(nid, {"pinned": True})
    api.note_update(nid, {"body": "붙인 채 글 고침", "pinned": True})
    api.note_update(nid, {"body": "글 고치며 떼기", "pinned": False})
    assert host.syncs[4:] == [True, False, True]
    del host.syncs[:]
    api.note_create({"pinned": True})
    api.note_delete(nid)
    api.note_restore(nid)
    assert host.syncs == [True, True, True]


def test_api_works_without_or_with_broken_host(api):
    class Broken:
        def notes_changed(self, note_id=None, source="", sync=True):
            raise RuntimeError("창이 없음")

    api._host = Broken()
    nid = api.note_create({"body": "창이 고장 나도 저장"})["note"]["id"]
    assert api.note_update(nid, {"color": "pink"})["note"]["color"] == "pink"
    api._host = None
    assert api.note_delete(nid)["ok"] is True
    api._host = object()                                     # notes_changed 가 없는 host
    assert api.note_restore(nid)["ok"] is True


def test_api_purges_old_deleted_on_start(tmp_path, store):
    old = store.add_sticky_note(body="오래전에 지운 메모")
    store.delete_sticky_note(old["id"])
    with store.conn:
        store.conn.execute("UPDATE sticky_notes SET deleted_at='2000-01-01 00:00:00.000' WHERE id=?", (old["id"],))
    CalendarAPI(store, tmp_path / "prefs.json")
    assert store.get_sticky_note(old["id"], include_deleted=True) is None


# ───────────────────────── 위치·크기 계산 (순수 함수) ─────────────────────────
def test_title_and_color():
    assert sw.window_title(7) == sw.TITLE_PREFIX + "7"
    assert sw.window_title("12") == sw.TITLE_PREFIX + "12"
    assert set(sw.NOTE_COLORS) == set(STICKY_COLORS)
    assert sw.background_color("green") == "#CBF1C4"
    assert sw.background_color("rainbow") == sw.background_color(None) == "#FFF2AB"


def test_dpi_scale_and_sizes():
    assert sw.dpi_scale() == 1.0 and sw.dpi_scale(120) == 1.25 and sw.dpi_scale(144) == 1.5
    for odd in (0, -96, 9999, None, "x"):
        assert sw.dpi_scale(odd) == 1.0
    assert sw.default_size() == (240, 220) and sw.min_size() == (180, 150)
    assert sw.default_size(144) == (360, 330) and sw.min_size(144) == (270, 225)
    assert sw.default_size(120) == (300, 275)


def test_default_position_stairs():
    assert sw.default_position(AREA) == (24, 24)
    assert sw.default_position(AREA, 1) == (52, 52)
    assert sw.default_position(AREA, 7) == (220, 220)
    assert sw.default_position(AREA, 8) == (24, 24)          # 여덟 개마다 다시 처음 자리
    assert sw.default_position(AREA, -3) == (24, 24)
    assert sw.default_position((1920, 40, 2560, 1400), 1) == (1972, 92)
    assert sw.default_position(AREA, 1, 144) == (78, 78)


def test_note_geometry_saved_or_default():
    saved = {"x": 300, "y": 200, "w": 260, "h": 240}
    assert sw.note_geometry(saved, [AREA]) == ((300, 200, 260, 240), False)
    assert sw.note_geometry({}, [AREA]) == ((24, 24, 240, 220), True)
    assert sw.note_geometry({"x": None, "y": None, "w": None, "h": None}, [AREA], open_count=2) == ((80, 80, 240, 220), True)
    assert sw.note_geometry(None, [AREA]) == ((24, 24, 240, 220), True)
    # 화면 밖(모니터를 뺐을 때 등) → 기본 위치, 크기는 그대로
    assert sw.note_geometry({**saved, "x": 5000}, [AREA]) == ((24, 24, 260, 240), True)
    assert sw.note_geometry({**saved, "y": 3000}, [AREA]) == ((24, 24, 260, 240), True)
    # 최소화된 창의 좌표가 저장돼 있어도 쓰지 않음
    assert sw.note_geometry({**saved, "x": -32000, "y": -32000}, [AREA]) == ((24, 24, 260, 240), True)
    # 너무 작게 저장된 크기는 최소 크기로
    assert sw.note_geometry({"x": 300, "y": 200, "w": 50, "h": 40}, [AREA]) == ((300, 200, 180, 150), False)
    assert sw.note_geometry({"x": 300, "y": 200, "w": 0, "h": 0}, [AREA]) == ((24, 24, 240, 220), True)
    assert sw.note_geometry({"x": "a", "y": True, "w": 260, "h": 240}, [AREA]) == ((24, 24, 260, 240), True)


def test_note_geometry_monitor_and_dpi():
    areas = [AREA, (1920, 0, 2560, 1400)]
    assert sw.note_geometry({}, areas, area_index=1) == ((1944, 24, 240, 220), True)
    assert sw.note_geometry({}, areas, area_index=9) == ((1944, 24, 240, 220), True)      # 번호가 넘치면 마지막 모니터
    assert sw.note_geometry({}, areas, area_index=-1) == ((24, 24, 240, 220), True)
    assert sw.note_geometry({"x": 2500, "y": 300, "w": 240, "h": 220}, areas) == ((2500, 300, 240, 220), False)
    assert sw.note_geometry({}, [], open_count=1) == ((52, 52, 240, 220), True)            # 모니터를 못 읽어도 자리는 나옴
    assert sw.note_geometry({}, [AREA], dpi=144) == ((36, 36, 360, 330), True)
    assert sw.note_geometry({"x": 300, "y": 200, "w": 200, "h": 200}, [AREA], dpi=144) == ((300, 200, 270, 225), False)


def test_beside_geometry():
    assert sw.beside_geometry((300, 200, 260, 240), [AREA]) == (328, 228, 240, 220)
    assert sw.beside_geometry((300, 200, 260, 240), [AREA], 144) == (342, 242, 360, 330)
    # 화면 끝이면 윗줄이 화면 안에 남게
    assert sw.beside_geometry((1900, 1030, 240, 220), [AREA]) == (1920 - sw.NOTE_BAR_VISIBLE, 1040 - sw.NOTE_BAR, 240, 220)


# ───────────────────────── 가짜 Win32 · 가짜 창 ─────────────────────────
class NoteW32:
    """창 핸들마다 위치를 따로 가진 가짜 Win32 (캘린더 창 + 메모 창)"""
    def __init__(self, dpi=96):
        self.areas = [AREA]
        self.dpi = dpi
        self.titles = {}
        self.rects = {CAL_HWND: (600, 100, 1200, 800)}
        self.minimized = set()
        self.hidden = set()
        self.fg = (999, "Chrome_WidgetWin_1")                 # 브라우저가 앞에 있음
        self.z = []                                           # (동작, 핸들)
        self.taskbar_hidden = []
        self.placed = []

    def find(self, title):
        return self.titles.get(title, 0)

    def rect(self, hwnd):
        return tuple(self.rects[hwnd])

    def place(self, hwnd, x, y, w, h):
        self.rects[hwnd] = (int(x), int(y), int(w), int(h))
        self.placed.append(hwnd)

    def work_areas(self):
        return list(self.areas)

    def hide_from_taskbar(self, hwnd):
        self.taskbar_hidden.append(hwnd)

    def dpi_for_window(self, hwnd):
        return self.dpi

    def is_minimized(self, hwnd):
        return hwnd in self.minimized

    def is_visible(self, hwnd):
        return hwnd not in self.hidden

    def restore_noactivate(self, hwnd):
        self.minimized.discard(hwnd)
        self.hidden.discard(hwnd)

    def foreground_class(self):
        return self.fg

    def to_top_noactivate(self, hwnd):
        self.z.append(("top", hwnd))

    def to_bottom(self, hwnd):
        self.z.append(("bottom", hwnd))

    def to_behind(self, hwnd, front):
        self.z.append(("behind", hwnd, front))

    def activate(self, hwnd):
        self.z.append(("activate", hwnd))
        self.fg = (hwnd, "WindowsForms10.Window")
        return True


class FakeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self


class FakeEvents:
    def __init__(self):
        self.closed = FakeEvent()


class FakeNoteWindow:
    def __init__(self):
        self.events = FakeEvents()
        self.destroyed = 0
        self.js = []

    def destroy(self):
        self.destroyed += 1
        self.user_close()                                     # 진짜 창처럼 닫히면 closed 가 불림

    def user_close(self):
        for fn in list(self.events.closed.handlers):
            fn()

    def evaluate_js(self, js):
        self.js.append(js)


class Factory:
    """창을 만드는 자리에 넣는 가짜 (pywebview 대신). 만든 창에 가짜 핸들을 붙임"""
    def __init__(self, w32):
        self.w32 = w32
        self.made = []          # (제목, js_api, 메모, 자리, dpi, 창)
        self.findable = True
        self.fail_titles = set()
        self.on_make = None     # 창을 만드는 도중에 끼워 넣을 일

    def __call__(self, title, js_api, note, geom, dpi):
        if title in self.fail_titles:
            raise RuntimeError("창을 만들지 못함")
        if self.on_make:
            self.on_make(note)
        window = FakeNoteWindow()
        if self.findable:
            hwnd = 5000 + int(note["id"])
            self.w32.titles[title] = hwnd
            self.w32.rects[hwnd] = (0, 0, 100, 100)
        self.made.append((title, js_api, dict(note), tuple(geom), dpi, window))
        return window

    def window(self, note_id):
        return [m[5] for m in self.made if m[0] == sw.window_title(note_id)][-1]

    def js_api(self, note_id):
        return [m[1] for m in self.made if m[0] == sw.window_title(note_id)][-1]


class FakeCalWindow:
    def __init__(self):
        self.shown = 0
        self.js = []

    def show(self):
        self.shown += 1

    def hide(self):
        pass

    def evaluate_js(self, js):
        self.js.append(js)


class Env:
    """진짜 Storage·CalendarAPI·Host·StickyManager 를 가짜 Win32·가짜 창으로 묶은 것.
    Host.notes_changed 와 창 닫힘 처리는 따로 스레드를 띄우지 않고 그 자리에서 돌게 바꿔 둠 (순서를 보려고)."""
    def __init__(self, store, tmp_path, dpi=96):
        self.store = store
        self.api = CalendarAPI(store, tmp_path / "prefs.json")
        self.w32 = NoteW32(dpi)
        self.host = Host.__new__(Host)                         # Win32() 를 만들지 않음 (Windows 없이)
        self.host.api, self.host.w32, self.host.hwnd, self.host.window = self.api, self.w32, CAL_HWND, FakeCalWindow()
        self.host._init_state()
        self.factory = Factory(self.w32)
        self.mgr = sw.StickyManager(self.api, self.host, window_factory=self.factory)
        self.mgr.FIND_WAIT = 0
        self.mgr._spawn = lambda fn, *args: fn(*args)
        self.host._sticky = self.mgr
        self.changes = []
        self.syncs = []
        self.sync_runs = 0
        real_sync = self.mgr.sync

        def counted_sync(*args, **kw):
            self.sync_runs += 1
            return real_sync(*args, **kw)

        self.mgr.sync = counted_sync

        def notes_changed(note_id=None, source="", sync=True):
            self.changes.append((note_id, source))
            self.syncs.append(sync)
            self.host._notes_changed(note_id, source, sync)
            return True

        self.host.notes_changed = notes_changed
        self.api._host = self.host

    def pinned(self, body, **kw):
        return self.store.add_sticky_note(body=body, pinned=True, **kw)

    def hwnd(self, note_id):
        return 5000 + int(note_id)


@pytest.fixture
def env(store, tmp_path):
    return Env(store, tmp_path)


# ───────────────────────── 메모 창 화면이 부르는 것 ─────────────────────────
def test_window_api_public_names(env):
    public = {name for name in dir(sw.StickyWindowAPI) if not name.startswith("_")}
    assert public == {"get", "save", "new_note", "unpin", "delete", "show_in_calendar", "win"}
    assert all(name.startswith("_") for name in vars(sw.StickyWindowAPI(env.mgr, 1)))


def test_window_api_get_save_unpin_delete(env):
    a = env.pinned("메모 창에서 고칠 메모")
    env.mgr.sync()
    js = env.factory.js_api(a["id"])
    assert js.get() == {"ok": True, "error": "", "note": env.store.get_sticky_note(a["id"]), "font": "medium"}

    env.changes.clear()
    saved = js.save({"title": "제목", "body": "고친 내용", "color": "green", "pinned": False, "x": 9})
    assert saved["ok"] is True
    assert (saved["note"]["title"], saved["note"]["body"], saved["note"]["color"]) == ("제목", "고친 내용", "green")
    assert saved["note"]["pinned"] is True                    # 붙임·위치는 save 로 못 바꿈
    assert env.changes == [(a["id"], f"note:{a['id']}")]
    assert env.factory.window(a["id"]).js == []               # 바꾼 창 자신에게는 다시 알리지 않음
    assert env.host.window.js == [f"window.stickyNotesChanged && window.stickyNotesChanged({a['id']})"]
    assert js.save("이상한 값")["note"] == saved["note"]

    assert js.unpin()["note"]["pinned"] is False
    assert env.mgr.hwnds() == [] and env.factory.window(a["id"]).destroyed == 1
    assert env.store.get_sticky_note(a["id"])["body"] == "고친 내용"

    assert js.delete()["ok"] is True
    assert env.store.get_sticky_note(a["id"]) is None
    assert js.get() == NOT_FOUND and js.save({"body": "x"}) == NOT_FOUND and js.delete() == NOT_FOUND


def test_window_api_drag_saves_place(env):
    a = env.pinned("끌어 옮길 메모")
    before = env.store.get_sticky_note(a["id"])
    env.mgr.sync()
    js, hwnd = env.factory.js_api(a["id"]), env.hwnd(a["id"])
    assert env.w32.rect(hwnd) == (24, 24, 240, 220)
    assert js.win("destroy") == {"ok": False} and js.win("_save") == {"ok": False}

    token = js.win("begin_drag", 1.0, 1)["result"]
    assert token and js.win("drag_to", 100, 50, token, 1) == {"ok": True, "result": True}
    assert env.w32.rect(hwnd) == (124, 74, 240, 220)
    assert env.mgr.tick() == []                               # 끄는 중인 창은 1초 점검이 건드리지 않음
    assert js.win("end_drag", token) == {"ok": True, "result": True}
    note = env.store.get_sticky_note(a["id"])
    assert (note["x"], note["y"], note["w"], note["h"]) == (124, 74, 240, 220)
    assert note["updated_at"] == before["updated_at"]         # 옮기기만 해서는 목록 순서가 안 바뀜

    token = js.win("begin_drag", 1.0, 2)["result"]
    js.win("resize_drag", "se", -500, -500, token, 1)         # 아무리 줄여도 최소 크기까지만
    assert env.w32.rect(hwnd) == (124, 74, sw.NOTE_MIN_W, sw.NOTE_MIN_H)
    js.win("resize_drag", "se", 60, 30, token, 2)
    js.win("end_drag", token)
    note = env.store.get_sticky_note(a["id"])
    assert (note["x"], note["y"], note["w"], note["h"]) == (124, 74, 300, 250)
    assert js.win("end_drag", token) == {"ok": True, "result": False}     # 이미 끝난 끌기

    env.api.note_update(a["id"], {"pinned": False})
    assert js.win("begin_drag", 1.0, 3) == {"ok": False}      # 창이 닫힌 뒤


def test_window_api_new_note_and_show_in_calendar(env):
    a = env.pinned("옆에 새 메모를 만들 메모")
    env.store.set_sticky_note_geometry(a["id"], 300, 200, 260, 240)
    env.mgr.sync()
    js = env.factory.js_api(a["id"])
    env.changes.clear()

    made = js.new_note()
    new_id = made["note"]["id"]
    assert made["ok"] is True and made["note"]["pinned"] is True and made["note"]["body"] == ""
    assert (made["note"]["x"], made["note"]["y"], made["note"]["w"], made["note"]["h"]) == (328, 228, 240, 220)
    assert env.changes == [(new_id, f"note:{a['id']}")]
    assert env.mgr.hwnds() == [env.hwnd(a["id"]), env.hwnd(new_id)]
    assert env.w32.rect(env.hwnd(new_id)) == (328, 228, 240, 220)
    assert env.host.window.js[-1] == f"window.stickyNotesChanged && window.stickyNotesChanged({new_id})"

    assert js.show_in_calendar() == {"ok": True}
    assert env.host.window.shown == 1
    assert env.host.window.js[-1] == f"window.stickyOpenNote && window.stickyOpenNote({a['id']})"
    env.host.window = None
    assert js.show_in_calendar() == {"ok": False}


# ───────────────────────── 메모 창 관리 ─────────────────────────
def test_sync_opens_only_pinned_at_default_stairs(env):
    a = env.pinned("첫 메모", color="green")
    b = env.pinned("둘째 메모")
    c = env.store.add_sticky_note(body="안 붙인 메모")
    before = {n["id"]: n["updated_at"] for n in env.store.list_sticky_notes()}

    env.mgr.sync(initial=True)
    assert [m[0] for m in env.factory.made] == [sw.window_title(a["id"]), sw.window_title(b["id"])]
    assert [m[3] for m in env.factory.made] == [(24, 24, 240, 220), (52, 52, 240, 220)]
    assert env.factory.made[0][2]["color"] == "green" and env.factory.made[0][4] == 96
    assert isinstance(env.factory.made[0][1], sw.StickyWindowAPI)
    ha, hb = env.hwnd(a["id"]), env.hwnd(b["id"])
    assert env.mgr.hwnds() == [ha, hb] and env.mgr.owns(ha) and not env.mgr.owns(CAL_HWND) and not env.mgr.owns(0)
    assert env.mgr.window_for(c["id"]) is None and env.mgr.window_for("x") is None
    assert env.w32.taskbar_hidden == [ha, hb]
    assert env.w32.rect(ha) == (24, 24, 240, 220) and env.w32.rect(hb) == (52, 52, 240, 220)
    assert env.w32.z == [("bottom", ha), ("bottom", hb)]      # 켤 때는 바로 바탕화면 쪽으로
    # 기본 위치는 저장해 둠 (다음에 켤 때도 같은 자리), 고친 시각은 그대로
    for note, place in ((a, (24, 24, 240, 220)), (b, (52, 52, 240, 220))):
        now = env.store.get_sticky_note(note["id"])
        assert (now["x"], now["y"], now["w"], now["h"]) == place and now["updated_at"] == before[note["id"]]
    assert env.store.get_sticky_note(c["id"])["x"] is None

    env.mgr.sync()                                            # 다시 맞춰도 그대로
    assert len(env.factory.made) == 2 and env.mgr.hwnds() == [ha, hb]


def test_sync_uses_saved_place_and_stays_in_front_when_just_pinned(env):
    a = env.store.add_sticky_note(body="자리를 기억하는 메모")
    env.store.set_sticky_note_geometry(a["id"], 700, 300, 320, 260)
    env.mgr.sync()
    assert env.factory.made == [] and env.mgr.hwnds() == []

    env.api.note_update(a["id"], {"pinned": True})            # 캘린더 메모 탭에서 붙이기
    assert env.changes == [(a["id"], "calendar")]
    assert env.factory.made[0][3] == (700, 300, 320, 260)
    assert env.w32.rect(env.hwnd(a["id"])) == (700, 300, 320, 260)
    assert env.w32.z == []                                    # 방금 붙인 창은 앞에 둠 (1초 점검이 나중에 내림)
    assert env.host.window.js == []                           # 캘린더가 바꾼 것은 캘린더에 다시 알리지 않음

    assert env.factory.window(a["id"]).js == []               # 방금 연 창에는 '바뀜' 알림을 또 보내지 않음
    env.api.note_update(a["id"], {"body": "캘린더에서 고친 글"})
    assert env.factory.window(a["id"]).js == ["window.stickyChanged && window.stickyChanged()"]

    env.api.note_update(a["id"], {"pinned": False})           # 떼기
    window = env.factory.window(a["id"])
    assert window.destroyed == 1 and env.mgr.hwnds() == []
    assert env.changes == [(a["id"], "calendar")] * 3         # 우리가 닫은 것은 '사용자가 닫음'으로 치지 않음
    assert env.store.get_sticky_note(a["id"])["body"] == "캘린더에서 고친 글"

    env.api.note_update(a["id"], {"pinned": True})            # 다시 붙이면 새 창
    assert len(env.factory.made) == 2 and env.mgr.hwnds() == [env.hwnd(a["id"])]


def test_delete_and_restore_from_calendar(env):
    a = env.pinned("지울 메모")
    env.mgr.sync()
    assert env.api.note_delete(a["id"])["ok"] is True
    assert env.mgr.hwnds() == [] and env.factory.window(a["id"]).destroyed == 1
    assert env.api.note_restore(a["id"])["note"]["pinned"] is False
    assert env.mgr.hwnds() == [] and len(env.factory.made) == 1        # 되살려도 다시 붙지는 않음


def test_user_closing_window_only_unpins(env):
    a = env.pinned("Alt+F4 로 닫을 메모")
    b = env.pinned("남는 메모")
    env.mgr.sync()
    env.changes.clear()
    window = env.factory.window(a["id"])

    window.user_close()
    note = env.store.get_sticky_note(a["id"])
    assert note is not None and note["pinned"] is False and note["body"] == "Alt+F4 로 닫을 메모"
    assert env.changes == [(a["id"], "window-closed")]
    assert env.mgr.hwnds() == [env.hwnd(b["id"])]
    assert window.destroyed == 0                              # 이미 닫힌 창을 또 닫지 않음
    assert env.host.window.js == [f"window.stickyNotesChanged && window.stickyNotesChanged({a['id']})"]
    assert env.store.get_sticky_note(b["id"])["pinned"] is True

    window.user_close()                                       # 닫힘 신호가 또 와도 아무 일 없음
    assert env.changes == [(a["id"], "window-closed")]


def test_close_all_keeps_pinned(env):
    a = env.pinned("끝낼 때도 붙어 있는 메모")
    b = env.pinned("또 하나")
    env.mgr.sync()
    env.changes.clear()
    env.mgr.close_all()
    assert env.mgr.hwnds() == []
    assert env.factory.window(a["id"]).destroyed == 1 and env.factory.window(b["id"]).destroyed == 1
    assert env.changes == []
    assert env.store.get_sticky_note(a["id"])["pinned"] is True and env.store.get_sticky_note(b["id"])["pinned"] is True
    env.mgr.sync()                                            # 끝내는 중에는 다시 열지 않음
    assert len(env.factory.made) == 2


def test_one_broken_window_does_not_stop_others(env):
    a = env.pinned("창을 못 만드는 메모")
    b = env.pinned("잘 열리는 메모")
    env.factory.fail_titles.add(sw.window_title(a["id"]))
    env.mgr.sync()
    assert env.mgr.hwnds() == [env.hwnd(b["id"])]
    assert env.store.get_sticky_note(a["id"])["pinned"] is True
    env.factory.fail_titles.clear()
    env.mgr.sync()                                            # 다음에 맞출 때 다시 열어 봄
    assert env.mgr.hwnds() == [env.hwnd(b["id"]), env.hwnd(a["id"])]


def test_window_handle_not_found(env):
    a = env.pinned("핸들을 못 찾는 메모")
    env.factory.findable = False
    env.mgr.FIND_TRIES = 2
    assert env.mgr.sync(initial=True) == set()
    window = env.factory.window(a["id"])
    assert len(env.factory.made) == 1 and window.destroyed == 1      # 못 다루는 창은 도로 닫음
    assert env.mgr.window_for(a["id"]) is None and env.mgr._windows == {}
    assert env.mgr.hwnds() == [] and env.mgr.tick() == []
    assert env.w32.z == [] and env.w32.placed == []
    note = env.store.get_sticky_note(a["id"])
    assert note["x"] is None and note["pinned"] is True       # 자리는 저장 안 하고, 붙임은 그대로
    assert env.changes == []
    assert env.factory.js_api(a["id"]).win("begin_drag", 1.0, 1) == {"ok": False}
    env.host._tick()
    assert env.w32.z == [("bottom", CAL_HWND)]

    env.factory.findable = True                               # 다음에 맞출 때 다시 열어 봄
    assert env.mgr.sync() == {a["id"]}
    assert env.mgr.hwnds() == [env.hwnd(a["id"])] and len(env.factory.made) == 2


def test_high_dpi_default_size(store, tmp_path):
    env = Env(store, tmp_path, dpi=144)
    a = env.pinned("150% 화면의 메모")
    env.mgr.sync()
    assert env.factory.made[0][3] == (36, 36, 360, 330) and env.factory.made[0][4] == 144
    assert env.w32.rect(env.hwnd(a["id"])) == (36, 36, 360, 330)
    assert env.mgr.window_for(a["id"])._dpr == 1.5
    made = env.factory.js_api(a["id"]).new_note()["note"]
    assert (made["x"], made["y"], made["w"], made["h"]) == (36 + 42, 36 + 42, 360, 330)


def test_default_place_follows_calendar_monitor(env):
    env.w32.areas = [AREA, (1920, 0, 2560, 1400)]
    env.w32.rects[CAL_HWND] = (2400, 100, 1200, 800)          # 캘린더가 둘째 모니터에 있음
    a = env.pinned("둘째 모니터에 뜨는 메모")
    env.mgr.sync()
    assert env.w32.rect(env.hwnd(a["id"])) == (1944, 24, 240, 220)


def test_tick_restores_and_brings_back(env):
    a = env.pinned("최소화된 메모")
    b = env.pinned("화면 밖으로 나간 메모")
    c = env.pinned("입력을 받는 메모")
    env.mgr.sync()
    ha, hb, hc = (env.hwnd(n["id"]) for n in (a, b, c))
    env.w32.minimized.add(ha)
    env.w32.rects[hb] = (300, -400, 240, 220)
    saved_a = env.store.get_sticky_note(a["id"])

    assert env.mgr.tick(fg=hc) == [ha, hb]                    # 입력을 받는 창은 순서를 안 바꿈
    assert ha not in env.w32.minimized
    assert env.w32.rect(hb) == (300, 0, 240, 220)
    note_b = env.store.get_sticky_note(b["id"])
    assert (note_b["x"], note_b["y"]) == (300, 0)             # 되돌린 자리를 저장
    assert env.store.get_sticky_note(a["id"]) == saved_a
    assert env.mgr.tick() == [ha, hb, hc]


def test_notify_targets(env):
    a, b = env.pinned("하나"), env.pinned("둘")
    env.mgr.sync()
    wa, wb = env.factory.window(a["id"]), env.factory.window(b["id"])
    call = "window.stickyChanged && window.stickyChanged()"

    env.mgr.notify(a["id"], "calendar")
    assert (wa.js, wb.js) == ([call], [])
    env.mgr.notify(a["id"], f"note:{a['id']}")                # 바꾼 창 자신은 뺌
    assert (wa.js, wb.js) == ([call], [])
    env.mgr.notify(None, f"note:{a['id']}")
    assert (wa.js, wb.js) == ([call], [call])
    env.mgr.notify()
    assert (wa.js, wb.js) == ([call] * 2, [call] * 2)

    def broken(js):
        raise RuntimeError("닫히는 중")

    wa.evaluate_js = broken
    env.mgr.notify()                                          # 한 창이 실패해도 나머지는 알림
    assert wb.js == [call] * 3


def test_new_note_from_tray(env):
    env.changes.clear()
    assert env.host.new_sticky_note() is True
    notes = env.store.list_sticky_notes()
    assert len(notes) == 1 and notes[0]["pinned"] is True and notes[0]["body"] == ""
    assert env.changes == [(notes[0]["id"], "tray")]
    assert env.mgr.hwnds() == [env.hwnd(notes[0]["id"])]
    assert env.w32.rect(env.hwnd(notes[0]["id"])) == (24, 24, 240, 220)
    assert env.host.window.js == [f"window.stickyNotesChanged && window.stickyNotesChanged({notes[0]['id']})"]

    env.host._sticky = None                                   # 창 관리가 없어도(준비 전) 메모는 만들어짐
    assert env.host.new_sticky_note() is True
    assert len(env.store.list_sticky_notes()) == 2


# ───────────────────────── 캘린더와의 겹침 순서 (Host._tick) ─────────────────────────
def test_tick_order_other_app_in_front(env):
    a, b = env.pinned("하나"), env.pinned("둘")
    env.mgr.sync()
    env.host._tick()                                          # 브라우저가 앞 → 메모 먼저 내리고 캘린더를 그 아래로
    # 나중에 연 메모부터 내려야 (먼저 내린 것이 위에 남으므로) 올릴 때와 같은 순서 — 나중에 연 것이 위
    assert env.w32.z == [("bottom", env.hwnd(b["id"])), ("bottom", env.hwnd(a["id"])), ("bottom", CAL_HWND)]


def test_tick_order_on_desktop(env):
    a, b = env.pinned("하나"), env.pinned("둘")
    env.mgr.sync()
    env.w32.fg = (1, "Progman")                               # Win+D · 바탕화면 클릭 → 캘린더 먼저 올리고 메모를 그 위로
    env.host._tick()
    assert env.w32.z == [("top", CAL_HWND), ("top", env.hwnd(a["id"])), ("top", env.hwnd(b["id"]))]


def test_tick_leaves_focused_windows_alone(env):
    a, b = env.pinned("쓰는 중인 메모"), env.pinned("다른 메모")
    env.mgr.sync()
    ha, hb = env.hwnd(a["id"]), env.hwnd(b["id"])
    env.w32.fg = (ha, "WindowsForms10.Window")                # 메모에 글을 쓰는 중 → 그 창은 그대로
    env.host._tick()
    assert env.w32.z == [("bottom", hb), ("bottom", CAL_HWND)]

    env.w32.z.clear()
    env.w32.fg = (CAL_HWND, "WindowsForms10.Window")          # 캘린더를 쓰는 중 → 캘린더는 그대로, 메모는 그 위에 보이게
    env.host._tick()
    assert env.w32.z == [("top", ha), ("top", hb)]


def test_tick_with_hidden_calendar_still_orders_notes(env):
    a = env.pinned("캘린더를 숨겨도 남는 메모")
    env.mgr.sync()
    env.host.hide()
    env.host._tick()
    assert env.w32.z == [("bottom", env.hwnd(a["id"]))]
    env.w32.z.clear()
    env.w32.fg = (1, "WorkerW")
    env.host._tick()
    assert env.w32.z == [("top", env.hwnd(a["id"]))]


def test_notes_to_front_then_back(env):
    a, b = env.pinned("하나"), env.pinned("둘")
    env.mgr.sync()
    ha, hb = env.hwnd(a["id"]), env.hwnd(b["id"])
    env.w32.minimized.add(ha)

    assert env.host.notes_to_front() is True
    assert ha not in env.w32.minimized
    assert env.w32.z == [("top", ha), ("top", hb), ("activate", hb)]
    env.w32.z.clear()
    env.host._tick()                                          # 메모(hb)를 쓰는 중 → 다른 메모는 그 바로 뒤에 (hb 위로 안 올라옴)
    assert env.w32.z == [("behind", ha, hb), ("bottom", CAL_HWND)]

    env.w32.z.clear()
    env.w32.fg = (999, "Chrome_WidgetWin_1")                  # 다른 창을 누름 → 다시 바탕화면 쪽으로
    env.host._tick()
    assert env.w32.z == [("bottom", hb), ("bottom", ha), ("bottom", CAL_HWND)]


def test_notes_stay_up_while_dragging_calendar(env):
    a, b = env.pinned("하나"), env.pinned("둘")
    env.mgr.sync()
    env.w32.fg = (CAL_HWND, "WindowsForms10.Window")
    assert env.host.begin_drag(1.0, 1)                        # 캘린더를 끄는 중 → 캘린더는 안 건드리고 메모는 그 위에 그대로
    env.host._tick()
    assert env.w32.z == [("top", env.hwnd(a["id"])), ("top", env.hwnd(b["id"]))]


def test_notes_to_front_without_pinned_opens_memo_tab(env):
    assert env.host.notes_to_front() is False
    assert env.host.window.shown == 1
    assert env.host.window.js == ["window.stickyOpenNote && window.stickyOpenNote(0)"]


def test_host_notes_changed_runs_in_background(env):
    a = env.pinned("뒤에서 창이 열리는 메모")
    done = threading.Event()
    seen = []

    def fake(note_id, source, sync):
        seen.append((note_id, source, sync))
        done.set()

    env.host._notes_changed = fake
    assert Host.notes_changed(env.host, a["id"], "tray") is True      # 바로 돌아옴
    assert done.wait(5) and seen == [(a["id"], "tray", True)]
    done.clear()
    assert Host.notes_changed(env.host, a["id"], "calendar", False) is True
    assert done.wait(5) and seen[-1] == (a["id"], "calendar", False)


def test_host_notes_changed_tells_calendar_except_its_own(env):
    a = env.pinned("알림 시험")
    Host._notes_changed(env.host, a["id"], "calendar")
    assert env.mgr.hwnds() == [env.hwnd(a["id"])] and env.host.window.js == []
    Host._notes_changed(env.host, a["id"], f"note:{a['id']}")
    Host._notes_changed(env.host, None, "window-closed")
    assert env.host.window.js == [f"window.stickyNotesChanged && window.stickyNotesChanged({a['id']})",
                                  "window.stickyNotesChanged && window.stickyNotesChanged(0)"]
    env.host._sticky = None                                   # 창 관리가 없어도 캘린더에는 알림
    Host._notes_changed(env.host, a["id"], "tray")
    assert len(env.host.window.js) == 3


# ───────────────────────── 자동 저장 때 창 목록을 다시 맞추지 않기 ─────────────────────────
def test_text_save_does_not_sync_windows(env):
    a = env.pinned("글만 고칠 메모")
    b = env.pinned("다른 메모")
    env.mgr.sync()
    env.sync_runs = 0
    wa, wb = env.factory.window(a["id"]), env.factory.window(b["id"])

    env.api.note_update(a["id"], {"body": "캘린더에서 고친 글"})
    env.factory.js_api(b["id"]).save({"body": "메모 창에서 고친 글"})
    assert env.syncs == [False, False] and env.sync_runs == 0
    assert wa.js == ["window.stickyChanged && window.stickyChanged()"] and wb.js == []   # 알림은 그대로 감

    Host._notes_changed(env.host, a["id"], "calendar", False)
    assert env.sync_runs == 0
    Host._notes_changed(env.host, a["id"], "calendar")
    assert env.sync_runs == 1
    env.api.note_update(a["id"], {"pinned": False})           # 떼기는 창을 닫아야 하므로 맞춤
    assert env.syncs[-1] is True and env.sync_runs == 2 and env.mgr.hwnds() == [env.hwnd(b["id"])]


def test_sync_returns_opened_and_notify_skips_them(env):
    a = env.pinned("먼저 열린 메모")
    assert env.mgr.sync() == {a["id"]}
    assert env.mgr.sync() == set()
    b = env.pinned("나중에 붙인 메모")
    wa = env.factory.window(a["id"])

    opened = env.mgr.sync()
    assert opened == {b["id"]}
    wb = env.factory.window(b["id"])
    env.mgr.notify(None, "calendar", skip=opened)             # 방금 연 창은 스스로 읽는 중이라 뺌
    assert len(wa.js) == 1 and wb.js == []
    env.mgr.notify(b["id"], "calendar", skip=opened)
    assert wb.js == []
    env.mgr.notify(b["id"], "calendar")
    assert len(wb.js) == 1

    env.mgr.close_all()
    assert env.mgr.sync() == set()                            # 끝내는 중


# ───────────────────────── 끝내기와 창 열기가 겹칠 때 ─────────────────────────
def test_close_all_while_window_is_being_created(env):
    a = env.pinned("여는 중에 끝내기가 온 메모")
    b = env.pinned("아직 안 연 메모")
    env.mgr.QUIT_WAIT = 0.05                                  # sync 가 잠금을 쥐고 있으므로 기다리다 그냥 진행
    env.factory.on_make = lambda note: env.mgr.close_all()    # 창을 만드는 사이에 끝내기

    assert env.mgr.sync(initial=True) == set()
    assert len(env.factory.made) == 1                         # 둘째 메모는 열지 않음
    assert env.factory.window(a["id"]).destroyed == 1         # 늦게 만들어진 창을 도로 닫음
    assert env.mgr._windows == {} and env.mgr.hwnds() == []
    assert env.w32.z == [] and env.w32.placed == [] and env.w32.taskbar_hidden == []
    assert env.changes == []
    assert env.store.get_sticky_note(a["id"])["pinned"] is True and env.store.get_sticky_note(b["id"])["pinned"] is True


def test_close_all_while_looking_for_window_handle(env):
    a = env.pinned("핸들을 찾는 중에 끝내기가 온 메모")
    env.factory.findable = False
    env.mgr.QUIT_WAIT = 0.05
    tries = []

    def find(title):
        tries.append(title)
        if len(tries) == 2:
            env.mgr.close_all()
        return 0

    env.w32.find = find
    assert env.mgr.sync() == set()
    assert len(tries) == 2                                    # 끝내기가 오면 더 찾지 않음
    assert env.factory.window(a["id"]).destroyed >= 1 and env.mgr._windows == {}
    assert env.changes == [] and env.store.get_sticky_note(a["id"])["pinned"] is True


def test_close_all_waits_for_running_sync(env):
    a = env.pinned("여는 중인 메모")
    env.mgr.QUIT_WAIT = 5.0
    making, go = threading.Event(), threading.Event()

    def slow(note):
        making.set()
        go.wait(5)

    env.factory.on_make = slow
    worker = threading.Thread(target=env.mgr.sync, daemon=True)
    worker.start()
    assert making.wait(5)
    closer = threading.Thread(target=env.mgr.close_all, daemon=True)
    closer.start()
    time.sleep(0.05)
    assert closer.is_alive()                                  # 여는 일이 끝나기를 기다리는 중
    go.set()
    worker.join(5)
    closer.join(5)
    assert not worker.is_alive() and not closer.is_alive()
    assert env.factory.window(a["id"]).destroyed >= 1 and env.mgr._windows == {}
    assert env.changes == [] and env.store.get_sticky_note(a["id"])["pinned"] is True


def test_closed_signal_returns_at_once_and_unpins_in_background(env):
    a = env.pinned("닫힘 신호를 뒤에서 처리하는 메모")
    env.mgr.sync()
    del env.mgr._spawn                                        # 진짜처럼 따로 도는 스레드로
    win = env.mgr.window_for(a["id"])
    done = threading.Event()
    env.host.notes_changed = lambda *args: done.set()

    with win._lock, env.mgr._lock:                            # 다른 일이 잠금을 쥐고 있어도 신호는 바로 돌아옴
        box = []
        signal = threading.Thread(target=lambda: box.append(env.factory.window(a["id"]).user_close()), daemon=True)
        signal.start()
        signal.join(5)
        assert not signal.is_alive()
        assert env.store.get_sticky_note(a["id"])["pinned"] is True
    assert done.wait(5)
    assert env.store.get_sticky_note(a["id"])["pinned"] is False and env.mgr.hwnds() == []


# ───────────────────────── 끝낼 때 정리 (Shutdown) ─────────────────────────
class Stoppable:
    def __init__(self):
        self.stopped = 0

    def stop(self):
        self.stopped += 1


class MainWindow(FakeCalWindow):
    def __init__(self):
        super().__init__()
        self.events = FakeEvents()
        self.events.closing = FakeEvent()
        self.destroyed = 0

    def destroy(self):
        self.destroyed += 1


def _shutdown(env):
    env.host._tray, env.host._plan = Stoppable(), Stoppable()
    env.host.window = MainWindow()
    closed_settings = []
    down = Shutdown(env.host, env.host.window, close_settings=lambda: closed_settings.append(1))
    down.watch()
    return down, closed_settings


def _wait(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


def test_main_window_closed_cleans_up_once_and_keeps_pins(env):
    a, b = env.pinned("캘린더를 닫아도 붙어 있어야 하는 메모"), env.pinned("또 하나")
    env.mgr.sync()
    env.changes.clear()
    down, closed_settings = _shutdown(env)
    main = env.host.window
    assert len(main.events.closing.handlers) == 1 and len(main.events.closed.handlers) == 1

    for fn in main.events.closing.handlers:                   # Alt+F4: 닫히는 중 신호 → 닫힘 신호
        assert fn() is None                                   # False 를 돌려주면 닫기가 취소되므로
    assert env.mgr._quitting is True                          # 표시는 그 자리에서 (이 뒤에 닫히는 메모 창은 떼지 않음)
    for fn in main.events.closed.handlers:
        fn()
    assert _wait(lambda: down._done and not down._lock.locked())
    assert down.cleanup() is False                            # 창이 다 닫힌 뒤 run() 이 한 번 더 불러도 그대로

    assert (env.host._tray.stopped, env.host._plan.stopped, closed_settings) == (1, 1, [1])
    assert env.factory.window(a["id"]).destroyed == 1 and env.factory.window(b["id"]).destroyed == 1
    assert env.mgr.hwnds() == [] and env.changes == []
    assert env.store.get_sticky_note(a["id"])["pinned"] is True and env.store.get_sticky_note(b["id"])["pinned"] is True

    down.quit()                                               # 이미 닫힌 캘린더 창을 또 닫지 않음
    assert main.destroyed == 0 and env.host._tray.stopped == 1


def test_note_closed_after_main_window_is_not_unpinned(env):
    a = env.pinned("캘린더가 먼저 닫힌 뒤 닫히는 메모")
    env.mgr.sync()
    env.changes.clear()
    down, _ = _shutdown(env)
    down.cleanup = lambda icon=None: False                    # 정리가 아직 돌기 전이라고 치고
    down.main_closed()
    env.factory.window(a["id"]).user_close()                  # 메모 창이 닫힘 신호를 보냄
    assert env.changes == [] and env.store.get_sticky_note(a["id"])["pinned"] is True


def test_quit_cleans_up_then_closes_main_window(env):
    a = env.pinned("끝내기 뒤에도 붙어 있는 메모")
    env.mgr.sync()
    env.changes.clear()
    down, closed_settings = _shutdown(env)
    main, icon = env.host.window, Stoppable()

    def destroy():
        main.destroyed += 1
        for fn in main.events.closing.handlers + main.events.closed.handlers:
            fn()                                              # 닫으면 닫힘 신호가 다시 옴

    main.destroy = destroy
    env.host._on_quit = down.quit
    assert env.host.quit() is True                            # 업데이트 설치 직전에 부르는 길
    down.quit(icon)                                           # 트레이 '끝내기'를 또 눌러도 한 번만
    assert _wait(lambda: not down._lock.locked())
    assert main.destroyed == 1
    assert (env.host._tray.stopped, env.host._plan.stopped, icon.stopped, closed_settings) == (1, 1, 0, [1])
    assert env.factory.window(a["id"]).destroyed == 1 and env.changes == []
    assert env.store.get_sticky_note(a["id"])["pinned"] is True


def test_cleanup_goes_on_when_a_step_fails(env):
    a = env.pinned("정리 중 하나가 실패해도 닫히는 메모")
    env.mgr.sync()
    down, _ = _shutdown(env)

    def broken():
        raise RuntimeError("설정 창 닫기 실패")

    down._close_settings = broken
    env.host._tray.stop = broken
    assert down.cleanup() is True
    assert env.host._plan.stopped == 1 and env.factory.window(a["id"]).destroyed == 1
    env.host._sticky = None                                   # 메모 창 관리가 없어도(준비 전에 닫힘) 문제없음
    assert Shutdown(env.host, None, close_settings=lambda: None).cleanup() is True


# ───────────────────────── 설정의 메모 기본값 (색 · 크기 · 글자 크기) ─────────────────────────
def test_color_names_match_storage():
    assert STICKY_COLOR_NAMES == STICKY_COLORS                 # 설정에서 고를 수 있는 색 = 저장할 수 있는 색


def test_settings_defaults_and_bad_values(monkeypatch):
    s = Settings()
    assert (s.sticky_color, s.sticky_size, s.sticky_font) == ("yellow", "medium", "medium")
    monkeypatch.setenv("STICKY_COLOR", " Blue ")
    monkeypatch.setenv("STICKY_SIZE", "large")
    monkeypatch.setenv("STICKY_FONT", "small")
    s = Settings()
    assert (s.sticky_color, s.sticky_size, s.sticky_font) == ("blue", "large", "small")
    for key in STICKY_ENV:
        monkeypatch.setenv(key, "아무거나")                    # 모르는 값이면 원래 기본값
    s = Settings()
    assert (s.sticky_color, s.sticky_size, s.sticky_font) == ("yellow", "medium", "medium")


def test_new_note_takes_default_color(api, monkeypatch):
    monkeypatch.setenv("STICKY_COLOR", "green")
    assert api.note_create()["note"]["color"] == "green"
    assert api.note_create({"color": ""})["note"]["color"] == "green"
    assert api.note_create({"color": 7})["note"]["color"] == "green"
    assert api.note_create({"color": "pink"})["note"]["color"] == "pink"      # 색을 정해 만들면 그 색
    old = api.note_create({"color": "blue"})["note"]
    monkeypatch.setenv("STICKY_COLOR", "purple")
    assert api._note_get(old["id"])["color"] == "blue"                        # 이미 있는 메모는 그대로
    assert api.note_create()["note"]["color"] == "purple"


def test_defaults_fall_back_when_settings_unreadable(api, monkeypatch):
    def broken(reload=False):
        raise OSError("설정 파일을 못 읽음")

    monkeypatch.setattr(config_mod, "get_settings", broken)
    assert api._note_defaults() == {"color": "yellow", "size": "medium", "font": "medium"}
    assert api.note_create()["note"]["color"] == "yellow"


def test_default_size_levels():
    assert sw.default_size(96, "small") == (200, 180)
    assert sw.default_size(96, "medium") == sw.default_size() == (240, 220)
    assert sw.default_size(96, "large") == (320, 300)
    assert sw.default_size(144, "large") == (480, 450)
    assert sw.default_size(96, "아무거나") == (240, 220)
    for w, h in sw.NOTE_SIZES.values():
        assert w >= sw.NOTE_MIN_W and h >= sw.NOTE_MIN_H                      # 가장 작은 크기도 최소 크기 이상
    assert sw.note_geometry({}, [AREA], size="large") == ((24, 24, 320, 300), True)
    saved = {"x": 300, "y": 200, "w": 260, "h": 240}
    assert sw.note_geometry(saved, [AREA], size="large") == ((300, 200, 260, 240), False)   # 크기를 바꾼 메모는 그대로
    assert sw.beside_geometry((300, 200, 260, 240), [AREA], size="small") == (328, 228, 200, 180)


def test_new_windows_use_default_size_and_color(env, monkeypatch):
    monkeypatch.setenv("STICKY_SIZE", "large")
    monkeypatch.setenv("STICKY_COLOR", "pink")
    old = env.pinned("전에 크기를 정해 둔 메모")
    env.store.set_sticky_note_geometry(old["id"], 700, 300, 260, 240)
    first = env.host.new_sticky_note() and env.store.list_sticky_notes()[0]   # 트레이 '새 스티커 메모'
    assert first["color"] == "pink" and first["pinned"] is True
    assert env.w32.rect(env.hwnd(old["id"])) == (700, 300, 260, 240)
    assert env.w32.rect(env.hwnd(first["id"]))[2:] == (320, 300)
    beside = env.factory.js_api(first["id"]).new_note()["note"]               # 메모 창의 '+'
    assert (beside["w"], beside["h"], beside["color"]) == (320, 300, "pink")


def test_font_setting_reaches_open_windows(env, monkeypatch):
    a = env.pinned("글자 크기를 바꿔 볼 메모")
    env.mgr.sync()
    js = env.factory.js_api(a["id"])
    assert js.get()["font"] == "medium"
    monkeypatch.setenv("STICKY_FONT", "large")
    env.changes.clear()
    env.api._note_notify(None, "settings", sync=False)                        # 설정 창에서 저장했을 때 가는 알림
    assert env.changes == [(None, "settings")] and env.syncs[-1] is False
    assert env.factory.window(a["id"]).js[-1] == "window.stickyChanged && window.stickyChanged()"
    assert js.get()["font"] == "large"                                        # 창이 다시 읽으면 새 글자 크기
