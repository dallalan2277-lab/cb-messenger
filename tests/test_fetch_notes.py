"""[밀린 쪽지 가져오기]: 가짜 메신저 화면으로 확인 (진짜 창·마우스는 쓰지 않음). 모두 가상 예시"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import app.runner as runner_mod
from app.collectors.eztalk_fetch import Fetcher, Node, Row, match_preview
from app.collectors.eztalk_parse import Batch, parse_view, tree_texts
from app.models import Message
from app.runner import Runner
from test_full_text import NOTICE, _p, _t, C
from test_runner_feed import _settings

BTN, TEXT, WIN = 50000, 50020, 50032


class Note:
    def __init__(self, sender, title, body, minutes=5, unread=True, secure=False, opens=True):
        self.at = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=minutes)
        self.sender, self.title, self.body = sender, title, body
        self.unread, self.secure, self.opens = unread, secure, opens

    def name(self, danger=False):
        mid = "[수신자보기] [삭제]" if danger else f"{self.at.month}월{self.at.day}일{self.at:%H시%M분}"
        return f"받은쪽지 {self.sender}\xa0[교사] {mid} {self.title}"

    def window(self):
        when = f"{self.at.month}월{self.at.day}일{self.at:%H시%M분}"
        body = [_p(_t(x)) for x in self.body.split("\n")]
        extra = [(C, "", [_t("보안쪽지입니다. 비밀번호를 입력하세요")])] if self.secure else []
        return WIN, "쪽지", [
            (C, "", [_t("받은쪽지")]), (C, "", [_t(self.title)]),
            (C, "보낸사람 :", [_t("보낸사람 :")]), (C, self.sender, [_t(self.sender)]),
            (C, when, [_t(f"({when})")]), (C, NOTICE[0], [_t(NOTICE[0])]),
            (C, "", [(C, self.body.replace("\n", ""), body)]), *extra]


class FakeScreen:
    """메신저 흉내: 탭 3개, 한 화면에 5줄, 줄을 두 번 누르면 쪽지 창이 뜸"""

    def __init__(self, notes, tab="전체"):
        self.notes, self.tab, self.top, self.t = notes, tab, 0, 0.0
        self.win = {1: "TFrmEzMaru.UnicodeClass", 2: "TFrmShadow"}
        self.views, self.next, self.clicked, self.fail = {}, 100, [], ""
        self.finished, self.danger, self.on_click, self.tries = False, None, lambda n: None, 0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def windows(self):
        self.t += 0.01
        return dict(self.win)

    def prepare(self):
        return False

    def front(self):
        pass

    def finish(self, minimized):
        self.finished = True

    def shown(self):
        return [n for n in self.notes if n.unread or self.tab != "미확인"]

    def tree(self):
        tabs = [Node(BTN, f"\xa0{n}\xa0", (i * 60, 0, i * 60 + (57 if n == self.tab else 43), 30 if n == self.tab else 17), [])
                for i, n in enumerate(("미확인", "전체", "받음", "보냄"))]
        rows = []
        for i, n in enumerate(self.shown()):
            y = 100 + (i - self.top) * 59           # 화면 밖 줄은 자리가 모두 0 으로 나옴 (실제 창과 같게)
            rows.append(Node(BTN, n.name(n is self.danger), (0, y, 550, y + 59) if 100 <= y < 395 else (0, 0, 0, 0), [], n))
        return Node(WIN, "", (0, 0, 560, 400), [*tabs, Node(BTN, "[전체 삭제]", (450, 60, 550, 90), []),
                                                Node(C, "", (0, 60, 80, 390), [Node(C, "", (0, 100, 550, 395), rows)])])

    def invoke(self, node):
        self.tab, self.top = node.name.strip("\xa0"), 0

    def scroll(self, node):
        self.top = max(0, next(i for i, n in enumerate(self.shown()) if n is node.el) - 2)

    def double_click(self, spot, safe):
        self.tries += 1
        if self.fail:
            return self.fail
        note = next(n.el for n in self.tree().kids[-1].kids[0].kids if n.rect[1] <= spot[1] < n.rect[3])
        self.danger = note                  # 마우스가 올라간 줄은 시각이 [수신자보기] [삭제] 로 바뀜
        fine = safe()
        self.danger = None
        if not fine:
            return "changed"
        self.clicked.append(note.title)
        self.on_click(note)
        if note.opens:
            self.next += 1
            self.win[self.next], self.views[self.next] = "TFrmViewNote.UnicodeClass", note
            note.unread = False
        return "ok"

    def view_tree(self, h):
        return self.views[h].window()

    def close(self, h):
        self.win.pop(h, None)


def note(i, **kw):
    return Note(f"가상{'가나다라마바사아자차카타'[i]}", f"안내 {i}번", f"{i}번째 가상 안내입니다.\n내일까지 확인해 주세요.", minutes=5 + i * 7, **kw)


def go(screen, waiting=lambda: [], **kw):
    got = []
    rep = Fetcher(screen, got.append, **kw).run(waiting)
    return rep, got


def test_opens_every_unread_note_reads_closes_and_returns_to_the_tab():
    s = FakeScreen([note(i, unread=i != 3) for i in range(12)])
    rep, got = go(s)
    assert rep.got == rep.total == 11 and not rep.stopped and rep.text() == "11건 중 11건을 가져왔어요."
    assert got[0]["body"] == "0번째 가상 안내입니다.\n내일까지 확인해 주세요." and got[0]["sender"] == "가상가"
    assert len(set(s.clicked)) == 11 and "안내 3번" not in s.clicked
    assert s.tab == "전체" and s.finished and not s.views.keys() & s.win.keys()


def test_nothing_waiting():
    rep, got = go(FakeScreen([note(0, unread=False)]))
    assert not got and rep.text() == "밀린 쪽지가 없어요."


def test_secure_note_is_counted_but_not_passed_on():
    rep, got = go(FakeScreen([note(0, secure=True), note(1)]))
    assert rep.secure == 1 and len(got) == 1 and "보안 쪽지" in rep.text()


def test_unknown_window_stops_at_once():
    s = FakeScreen([note(0), note(1)])
    s.on_click = lambda n: s.win.update({50: "TFrmReply"})
    rep, got = go(s)
    assert len(s.clicked) == 1 and not got and "모르는 창" in rep.stopped and s.finished


def test_stops_when_mouse_moved_covered_or_cancelled():
    for why, word in (("moved", "마우스"), ("covered", "가려져")):
        s = FakeScreen([note(0), note(1)])
        s.fail = why
        rep, _ = go(s)
        assert word in rep.stopped and not s.clicked
        assert s.tries == (1 if why == "moved" else 2)      # 마우스를 쓰려는 사용자에게서 다시 뺏지 않음
    s = FakeScreen([note(0), note(1), note(2)])
    rep, got = go(s, cancelled=lambda: len(s.clicked) >= 1)
    assert len(got) == 1 and rep.stopped == "멈췄어요."


def test_row_showing_delete_button_is_never_pressed():
    s = FakeScreen([note(0), note(1)])
    s.danger = s.notes[0]
    press = s.double_click

    def stay(spot, safe):
        out = press(spot, safe)
        s.danger = s.notes[0]
        return out
    s.double_click = stay
    rep, got = go(s)
    assert s.clicked == ["안내 1번"] and rep.failed == 1 and len(got) == 1


def test_two_notes_in_a_row_that_do_not_open():
    s = FakeScreen([note(i, opens=False) for i in range(4)])
    rep, _ = go(s)
    assert len(s.clicked) == 2 and "열리지 않아" in rep.stopped


def test_note_window_that_comes_late_is_read_too():
    s = FakeScreen([note(0, opens=False), note(1)])
    scrolled = s.tree
    state = {"n": 0}

    def tree():                       # 첫 쪽지를 포기한 뒤 목록을 다시 읽을 때 늦은 창이 뜸
        if s.clicked == ["안내 0번"] and not state["n"]:
            state["n"], s.win[90], s.views[90] = 1, "TFrmViewNote", s.notes[0]
            s.notes[0].unread = False
        return scrolled()
    s.tree = tree
    rep, got = go(s)
    assert [e["sender"] for e in got] == ["가상가", "가상나"] and rep.failed == 0 and rep.got == 2


def test_open_note_window_or_missing_list_asks_the_user():
    s = FakeScreen([note(0)])
    s.win[9] = "TFrmViewNote"
    assert "닫고" in go(s)[0].stopped and not s.clicked
    s = FakeScreen([note(0)])
    s.tree = lambda: Node(WIN, "", (0, 0, 560, 400), [])
    assert "목록 화면" in go(s)[0].stopped


def test_preview_only_notes_are_found_in_the_received_list():
    s = FakeScreen([note(i, unread=False) for i in range(9)])
    want = s.notes[7]
    p = {"id": 1, "sender": want.sender, "received_at": (want.at + timedelta(seconds=40)).isoformat(), "key": ""}
    lost = {"id": 2, "sender": "가상없음", "received_at": want.at.isoformat(), "key": ""}
    rep, got = go(s, lambda: [p, lost])
    assert s.clicked == ["안내 7번"] and rep.got == 1 and rep.missing == 1 and s.tab == "전체"


def test_match_preview():
    now = datetime(2026, 12, 22, 9, 30)
    p = {"id": 1, "sender": "홍 길동", "received_at": "2026-12-22T09:31:00", "key": "학년협의회안내입니다오늘오후세시"}
    assert match_preview([p], "홍길동", now) is p
    assert match_preview([p], "홍길동", now, p["key"] + "교무실") is p
    assert match_preview([p], "홍길동", now, "학년협의회안내입니다목록하나오늘오후세시교무실") is p      # 목록이 빠진 미리보기
    assert match_preview([p], "홍길동", now, "학년협의회안내입니다내일오전에모여주세요") is None     # 첫머리만 같은 다른 쪽지
    assert match_preview([p], "홍길동", now, "전혀다른내용의쪽지입니다") is None
    assert match_preview([p], "김길동", now) is None and match_preview([p], "홍길동", None) is None
    assert match_preview([p], "홍길동", now - timedelta(hours=3), p["key"] + "교무실") is p     # 알림이 늦게 뜬 것


def test_row_reads_sender_time_and_a_spot_away_from_delete():
    n = Node(BTN, "받은쪽지 홍길동\xa0[교사] 어제 09시30분 회의 안내", (10, 100, 560, 159), [])
    r = Row(n, (0, 100, 560, 400))
    x, y = r.spot()
    assert r.sender == "홍길동" and x < 10 + 400 and y > 100 + 20
    assert r.when(datetime(2026, 12, 22, 8, 0)) == datetime(2026, 12, 21, 9, 30)
    assert r.when(datetime(2026, 12, 22, 18, 0)) == datetime(2026, 12, 21, 9, 30)
    assert not Row(n, (0, 200, 560, 400)).visible()


# ---------- 실행기 ----------
class _Col:
    def __init__(self):
        self.n, self.batch = 0, Batch()

    def collect_once(self):
        self.n += 1
        return []


def test_runner_replaces_preview_with_full_text(tmp_path):
    r = Runner(_settings(tmp_path), watch_messenger=False)
    n = note(1)
    r.pipe.handle(Message(sender=n.sender, body=n.body[:9], room="쪽지", source="eztalk", external_id="a1",
                          received_at=(n.at + timedelta(seconds=20)).isoformat(), preview=True))
    assert r.pipe.storage.preview_notes()[0]["external_id"] == "a1"
    s, col = FakeScreen([n, note(2)]), _Col()
    r._run_fetch(col, s)
    assert r.status["fetch"] == {"on": False, "done": 0, "total": 0, "text": "2건 중 2건을 가져왔어요."} and col.n == 2
    while not r.q.empty():
        r.pipe.handle(r.q.get())
    rows = r.pipe.storage.conn.execute("SELECT body, preview, received_at FROM messages ORDER BY id").fetchall()
    assert len(rows) == 2 and not any(x["preview"] for x in rows) and rows[0]["body"].endswith(n.body)
    assert not r.pipe.storage.preview_notes()


def test_runner_only_starts_when_asked_and_watching(tmp_path, monkeypatch):
    r = Runner(_settings(tmp_path), watch_messenger=False)
    assert not r.fetch_unread()["ok"] and not r.status["fetch"]["on"]
    calls = []
    monkeypatch.setattr(runner_mod.Runner, "_run_fetch", lambda self, col, screen=None: calls.append(1))
    r.status["messenger"] = "감시 중"
    assert r.fetch_unread()["ok"] and r.fetch_unread()["ok"] and r._fetch_ask.is_set() and r.status["fetch"]["on"]
    r.fetch_stop()
    assert r._fetch_stop.is_set() and not calls


def test_alarm_still_waiting_is_not_saved_again_after_opening(tmp_path):
    r = Runner(_settings(tmp_path), watch_messenger=False)
    n, col = Note("홍길동", "답", "네"), _Col()
    alarm = {"ok": True, "source": "alarm", "sender": "홍길동", "body": "네", "time": f"{n.at:%H:%M}", "key": "a", "ts": 1.0}
    col.batch.add(dict(alarm))
    r._run_fetch(col, FakeScreen([n]))
    assert not col.batch.pending and r.q.qsize() == 1
    assert col.batch.add(dict(alarm)) == "dup"                                # 늦게 뜬 알림 창
    other = f"{n.at - timedelta(minutes=40):%H:%M}"
    assert col.batch.add({**alarm, "time": other}) == "new"                   # 다른 때 온 짧은 답


def test_stop_waits_for_the_open_note_and_button_is_not_left_on(tmp_path):
    import threading
    r = Runner(_settings(tmp_path), watch_messenger=False)
    r.status["messenger"] = "감시 중"
    r.fetch_unread()
    r._messenger_thread = t = threading.Thread(target=lambda: (r.stop_flag.wait(5), r._fetch_done("")))
    t.start()
    r.stop()
    assert not t.is_alive() and not r.status["fetch"]["on"] and not r._fetch_ask.is_set()


def test_locked_note_text_in_the_body_place_is_secure():
    tree = Note("홍길동", "회의 안내", "보안쪽지입니다. 비밀번호를 입력하세요").window()
    ev = parse_view(tree_texts(tree), tree)
    assert ev["secure"] and not ev["ok"]


def test_note_with_only_a_link_and_nameless_cells():
    n = Note("홍길동", "링크", "")
    w = n.window()
    w[2][-1] = (C, "", [(C, "", [_p((50005, "https://example.com/a", []))])])
    ev = parse_view(tree_texts(w), w)
    assert ev["ok"] and ev["body"] == "https://example.com/a"
    w[2][-1] = (C, "", [(C, "표", [_p(_t("표")), (50036, "", [(C, "", [(50029, "1반", []), (50029, "3명", [])])]),
                                 (50008, "", [(50007, "가", []), (50007, "나", [])])])])
    assert parse_view(tree_texts(w), w)["body"] == "표\n1반 | 3명\n가\n나"
