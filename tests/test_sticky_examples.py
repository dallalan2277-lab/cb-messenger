"""처음 쓰는 사람에게 넣어 주는 예시 메모 (app/sticky_examples.py · Storage.seed_sticky_examples)."""
from pathlib import Path

import pytest

from app import sticky_examples, sticky_html
from app.storage import STICKY_COLORS, Storage

EXAMPLES = sticky_examples.EXAMPLES


@pytest.fixture
def store(tmp_path):
    s = Storage(str(tmp_path / "t.db"))
    yield s
    s.close()


def test_examples_are_already_in_the_saved_shape():
    """거르면 달라지는 글이면 저장한 뒤 화면에 다른 모양으로 나오므로, 처음부터 저장되는 꼴로 적어 둠."""
    assert 3 <= len(EXAMPLES) <= 5
    for example in EXAMPLES:
        assert example["title"].strip()
        assert example["color"] in STICKY_COLORS
        assert sticky_html.sanitize(example["body_html"]) == example["body_html"]
        assert sticky_html.to_text(example["body_html"]).strip()
    assert len({example["title"] for example in EXAMPLES}) == len(EXAMPLES)
    assert "예시" in EXAMPLES[0]["title"]          # 맨 위 메모가 예시라는 것을 알려 줌


def test_fresh_db_gets_examples_once_in_order(store):
    assert sticky_examples.seed(store) == len(EXAMPLES)
    notes = store.list_sticky_notes()
    assert [n["title"] for n in notes] == [e["title"] for e in EXAMPLES]
    assert [n["color"] for n in notes] == [e["color"] for e in EXAMPLES]
    assert [n["body_html"] for n in notes] == [e["body_html"] for e in EXAMPLES]
    assert [n["body"] for n in notes] == [sticky_html.to_text(e["body_html"]) for e in EXAMPLES]
    assert not any(n["pinned"] or n["folded"] for n in notes)     # 바탕화면에 창이 저절로 뜨지 않게
    assert len({n["sort_order"] for n in notes}) == len(notes)
    assert store.conn.in_transaction is False

    assert sticky_examples.seed(store) == 0                        # 두 번째부터는 아무 일도 안 함
    assert len(store.list_sticky_notes()) == len(EXAMPLES)

    new = store.add_sticky_note(title="내 메모")                    # 새 메모는 예시보다 위
    assert store.list_sticky_notes()[0]["id"] == new["id"]


def test_examples_do_not_come_back_after_delete(store):
    sticky_examples.seed(store)
    for note in store.list_sticky_notes():
        store.delete_sticky_note(note["id"])
    assert sticky_examples.seed(store) == 0                        # 지운 표시만 한 상태
    assert store.purge_deleted_sticky_notes(days=0) == len(EXAMPLES)
    assert store.conn.execute("SELECT COUNT(*) FROM sticky_notes").fetchone()[0] == 0
    assert sticky_examples.seed(store) == 0                        # 정말 지워진 뒤에도
    assert store.list_sticky_notes() == []


def test_no_examples_when_user_already_has_or_had_notes(tmp_path):
    has = Storage(str(tmp_path / "has.db"))
    mine = has.add_sticky_note(title="내 메모", body="이미 쓰던 것")
    assert sticky_examples.seed(has) == 0
    assert [n["id"] for n in has.list_sticky_notes()] == [mine["id"]]
    has.close()

    had = Storage(str(tmp_path / "had.db"))                        # 쓰다가 다 지운 사람
    gone = had.add_sticky_note(body="지울 메모")
    had.delete_sticky_note(gone["id"])
    had.purge_deleted_sticky_notes(days=0)
    assert sticky_examples.seed(had) == 0
    assert had.list_sticky_notes() == []
    had.close()


def test_reopened_db_keeps_examples_single(tmp_path):
    path = str(tmp_path / "t.db")
    first = Storage(path)
    assert sticky_examples.seed(first) == len(EXAMPLES)
    first.close()
    again = Storage(path)                                          # 프로그램을 다시 켬
    assert sticky_examples.seed(again) == 0
    assert [n["title"] for n in again.list_sticky_notes()] == [e["title"] for e in EXAMPLES]
    again.close()


def test_storage_ignores_bad_examples(store):
    assert store.seed_sticky_examples(None) == 0
    assert store.seed_sticky_examples([]) == 0
    assert store.seed_sticky_examples(["글자", 3]) == 0
    assert store.list_sticky_notes() == []
    assert store.conn.in_transaction is False
    # 꾸밈은 걸러서, 모르는 색은 노랑으로
    assert store.seed_sticky_examples([{"title": "가", "body_html": "<div>글<script>x()</script></div>", "color": "?"}]) == 1
    note = store.list_sticky_notes()[0]
    assert (note["body_html"], note["body"], note["color"]) == ("<div>글</div>", "글", "yellow")


def test_seed_failure_does_not_stop_the_program():
    class Broken:
        def seed_sticky_examples(self, examples):
            raise RuntimeError("DB 잠김")

    assert sticky_examples.seed(Broken()) == 0


def test_calendar_start_seeds_before_building_the_api():
    """캘린더를 켤 때만 넣음 (쪽지 감시·명령줄·테스트에서 Storage 를 여는 것만으로는 안 들어감)."""
    source = (Path(__file__).resolve().parents[1] / "app" / "desktop_calendar" / "widget.py").read_text(encoding="utf-8")
    assert source.index("sticky_examples.seed(storage)") < source.index("CalendarAPI(storage,")
    for name in ("storage.py", "desktop_calendar/api.py"):
        text = (Path(__file__).resolve().parents[1] / "app" / name).read_text(encoding="utf-8")
        assert "sticky_examples." not in text
