"""받은 소식 찾기: 보낸 사람·제목·본문 낱말 찾기 (가상 예시)."""
from datetime import date, timedelta

from app.desktop_calendar.api import CalendarAPI
from app.models import Analysis, Message
from app.storage import Storage

_n = [0]


def _add(s, body, sender="교무기획부 김○○", subject="", when=None, source="eztalk",
         analyze=True, done=False):
    _n[0] += 1
    when = when or f"{date.today()}T09:{_n[0] % 60:02d}:00"
    m = Message(sender=sender, body=body, source=source, external_id=f"x{_n[0]}",
                received_at=when, subject=subject)
    s.add_message(m)
    if analyze:
        s.add_analysis(Analysis(message_id=m.id, importance="중요", category="기타", summary="요약",
                                action_items=["가상 할 일"], school_relevance="학교 업무"))
    if done:
        s.set_done(m.id, True)
    return m.id


def _ids(rows):
    return [r["id"] for r in rows]


def _store(tmp_path):
    return Storage(str(tmp_path / "t.db"))


def test_sender_subject_body(tmp_path):
    s = _store(tmp_path)
    a = _add(s, "회의 안내입니다", sender="행정실 박○○")
    b = _add(s, "내용 없음", sender="가상교사", subject="방과후 계획 제출", source="mail")
    c = _add(s, "첫 줄\n  다음 주 체육대회 준비물 확인  \n끝")
    assert _ids(s.search_messages("행정실")) == [a]
    assert _ids(s.search_messages("방과후")) == [b]
    r = s.search_messages("체육대회")
    assert _ids(r) == [c]
    assert r[0]["snippet"] == "다음 주 체육대회 준비물 확인"
    assert "body" not in r[0] and "첫 줄" not in str(r[0])
    assert s.search_messages("행정실")[0]["snippet"] == ""   # 보낸 사람에서만 맞음
    assert s.search_messages("방과후")[0]["snippet"] == ""


def test_and_of_terms(tmp_path):
    s = _store(tmp_path)
    a = _add(s, "체육대회 일정 안내", sender="교무기획부 김○○")
    _add(s, "체육대회 준비물", sender="행정실 박○○")
    _add(s, "일정 변경", sender="행정실 박○○")
    assert _ids(s.search_messages("체육대회 일정")) == [a]
    assert _ids(s.search_messages("  교무기획부   체육대회 ")) == [a]   # 보낸 사람 + 본문 조합


def test_wildcards_are_literal(tmp_path):
    s = _store(tmp_path)
    p = _add(s, "참여율 100% 달성")
    _add(s, "참여율 1000 명")
    u = _add(s, "파일 a_b 확인")
    _add(s, "파일 axb 확인")
    bs = _add(s, "경로 C:\\자료\\가상")
    _add(s, "경로 C:/자료/가상")
    assert _ids(s.search_messages("100%")) == [p]
    assert _ids(s.search_messages("a_b")) == [u]
    assert _ids(s.search_messages("C:\\자료")) == [bs]
    assert _ids(s.search_messages("%")) == [p]
    assert _ids(s.search_messages("_")) == [u]
    assert _ids(s.search_messages("\\")) == [bs]


def test_old_done_unanalyzed_and_order(tmp_path):
    s = _store(tmp_path)
    d = date.today()
    old = _add(s, "가상 연수 안내", when=f"{d - timedelta(days=90)}T08:00:00")
    done = _add(s, "가상 연수 신청", when=f"{d - timedelta(days=2)}T08:00:00", done=True)
    raw = _add(s, "가상 연수 결과", when=f"{d}T07:00:00", analyze=False)
    rows = s.search_messages("연수")
    assert _ids(rows) == [raw, done, old]                      # 최신순, 30일 넘은 것·처리 완료 포함
    by = {r["id"]: r for r in rows}
    assert by[done]["done"] is True
    assert by[raw]["importance"] == "" and by[raw]["summary"] == "" and by[raw]["action_items"] == []
    assert by[old]["action_items"] == ["가상 할 일"] and by[old]["school_relevance"] == "학교 업무"
    keys = {"id", "sender", "room", "received_at", "source", "subject", "done", "importance", "category",
            "summary", "action_items", "deadline", "school_relevance", "snippet", "preview"}
    assert set(rows[0]) == keys


def test_bad_queries_and_limit(tmp_path):
    s = _store(tmp_path)
    for i in range(5):
        _add(s, f"가상 공지 {i}")
    for q in ("", "   ", "\n\t", None, 123, ["공지"]):
        assert s.search_messages(q) == []
    assert len(s.search_messages("공지", limit=2)) == 2
    assert len(s.search_messages("공지", limit=0)) == 1
    assert len(s.search_messages("공지", limit=10**9)) == 5
    assert len(s.search_messages("공지", limit="x")) == 5
    assert s.search_messages("공지 " * 20) != []               # 낱말 수 제한 넘어도 동작
    assert s.search_messages("가" * 300) == []                 # 긴 낱말은 잘라서 봄


def test_snippet_long_line_is_cut(tmp_path):
    s = _store(tmp_path)
    body = "앞 줄\n" + "가" * 200 + " 운동회 " + "나" * 200 + "\n뒤 줄"
    _add(s, body)
    sn = s.search_messages("운동회")[0]["snippet"]
    assert "운동회" in sn and sn.startswith("…") and sn.endswith("…")
    assert len(sn) <= 122
    assert "앞 줄" not in sn and "뒤 줄" not in sn


def test_api_feed_search(tmp_path):
    s = _store(tmp_path)
    a = _add(s, "가상 메일 본문 학부모 상담", sender="행정실 박○○ <park@example.com>", source="mail")
    api = CalendarAPI(s, tmp_path / "p.json")
    rows = api.feed_search("상담")
    assert _ids(rows) == [a]
    assert rows[0]["sender_short"] == "행정실 박○○"
    assert api.feed_search(None) == [] and api.feed_search(5) == [] and api.feed_search("") == []
    assert _ids(api.feed_search("상담", limit="x")) == [a]
    assert _ids(api.feed_search("상담", limit=None)) == [a]
    assert "feed_search" in dir(CalendarAPI)
    assert not CalendarAPI.feed_search.__name__.startswith("_")


def test_latest_analysis_only_and_no_duplicates(tmp_path):
    s = _store(tmp_path)
    a = _add(s, "가상 학부모 총회 안내")
    s.add_analysis(Analysis(message_id=a, importance="긴급", category="기타", summary="다시 분석한 요약",
                            action_items=["새 할 일"], school_relevance="학교 업무"))
    rows = s.search_messages("총회")
    assert _ids(rows) == [a]                                   # 분석이 둘이어도 한 줄
    assert rows[0]["importance"] == "긴급" and rows[0]["summary"] == "다시 분석한 요약"


def test_english_case_and_sql_marks(tmp_path):
    s = _store(tmp_path)
    a = _add(s, "첫 줄\nPTA Meeting 안내\n끝")
    _add(s, "다른 가상 공지")
    r = s.search_messages("pta meeting")
    assert _ids(r) == [a] and r[0]["snippet"] == "PTA Meeting 안내"     # 영문은 대소문자를 가리지 않고, 맞은 줄은 원문 그대로
    for q in ("' OR 1=1 --", '" OR ""="', "); DROP TABLE messages; --", "%' OR '1'='1"):
        assert s.search_messages(q) == []                          # 글자 그대로 찾을 뿐
    assert len(s.search_messages("공지")) == 1                     # 표는 그대로


def test_snippet_edges(tmp_path):
    s = _store(tmp_path)
    empty = _add(s, "", sender="가상 보낸이 최○○")
    assert s.search_messages("최○○")[0]["snippet"] == "" and _ids(s.search_messages("최○○")) == [empty]
    _add(s, "개교기념일 " + "가" * 300)
    head = s.search_messages("개교기념일")[0]["snippet"]
    assert head.startswith("개교기념일") and head.endswith("…") and len(head) == 121      # 줄 맨 앞: 뒤에만 …
    _add(s, "나" * 300 + " 졸업식")
    tail = s.search_messages("졸업식")[0]["snippet"]
    assert tail.startswith("…") and tail.endswith("졸업식") and len(tail) == 121           # 줄 맨 끝: 앞에만 …
    _add(s, "İİİİİİİİİİ" + "다" * 200 + " 입학식 " + "라" * 200)
    assert "입학식" in s.search_messages("입학식")[0]["snippet"]      # 소문자로 바꾸면 길이가 달라지는 글자가 앞에 있어도


def test_odd_limits_and_broken_analysis(tmp_path):
    s = _store(tmp_path)
    ids = [_add(s, f"가상 안내 {i}") for i in range(3)]
    api = CalendarAPI(s, tmp_path / "p.json")
    for limit in (True, False, None, "x", float("inf"), float("nan"), [], 10**30):
        assert len(s.search_messages("안내", limit=limit)) == 3, limit
        assert len(api.feed_search("안내", limit)) == 3, limit
    assert len(s.search_messages("안내", limit=-5)) == 1 and len(api.feed_search("안내", -5)) == 1
    assert len(api.feed_search(" " * 300 + "안내")) == 3            # 앞의 긴 공백 때문에 낱말이 잘리지 않음
    assert api.feed_search("안내 " * 500) != [] and api.feed_search("가" * 5000) == []
    s.conn.execute("UPDATE analyses SET action_items='{깨진 값' WHERE message_id=?", (ids[0],))
    s.conn.execute("UPDATE analyses SET action_items='\"글자\"' WHERE message_id=?", (ids[1],))
    s.conn.commit()
    by = {r["id"]: r for r in s.search_messages("안내")}
    assert len(by) == 3 and by[ids[0]]["action_items"] == [] and by[ids[1]]["action_items"] == []
    assert by[ids[2]]["action_items"] == ["가상 할 일"]
