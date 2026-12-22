"""쪽지 전체 원문: 본문이 잘리지 않는지, 미리보기가 전체 원문으로 바뀌고 다시 분석되는지 — 가상 예시만 사용."""
from app.collectors.eztalk_collector import event_to_message
from app.collectors.eztalk_parse import Batch, parse_view, tree_texts
from app.models import Analysis, Event, Message
from app.storage import Storage
from tests.test_eztalk_view_body import HEAD, NOTICE, TIME, TO
from tests.test_reopened_note import BODY, _count, _note, _pipe

TOP = HEAD + TIME + TO + NOTICE


def _flat(s):
    return "".join(s.split())


def _row(pipe):
    return dict(pipe.storage.conn.execute("SELECT * FROM messages").fetchone())


# ---------- 읽기 ----------
def test_mark_line_in_the_middle_does_not_drop_what_is_before_it():
    lines = ["회의가 수요일 3시에 있습니다.", "※ 자료는 각자 출력해 주세요.", "감사합니다."]
    for chunk in (" ".join(lines), "\n".join(lines)):
        ev = parse_view(TOP + [chunk] + lines)
        assert ev["ok"] and ev["body"] == chunk


def test_body_that_is_only_a_mark_line():
    assert parse_view(TOP + ["※ 오늘 급식실 공사로 도시락을 준비해 주세요."])["body"].startswith("※ 오늘")


def test_cut_body_continues_over_lines_that_look_like_headers():
    lines = ["신청서를 모읍니다.", "보낸 양식에 적어 주세요.", "※ 금요일 마감입니다.", "받는 곳은 교무실입니다."]
    ev = parse_view(TOP + ["신청서를 모읍니다. 보낸 양식에"] + lines)
    assert _flat(ev["body"]) == _flat("".join(lines))


def test_one_line_body_same_as_title():
    ev = parse_view(["받은쪽지", "넵 확인했습니다", "보낸사람 :", "홍길동"] + TIME + TO + NOTICE + ["넵 확인했습니다"])
    assert ev["ok"] and ev["body"] == "넵 확인했습니다"


def test_notice_only_window_is_still_not_ok():
    assert parse_view(TOP)["ok"] is False


SECRET = "보안쪽지 - 비밀번호를 입력해야 볼 수 있습니다"


def test_secure_note_is_still_not_read():
    as_title = parse_view(["받은쪽지", SECRET, "보낸사람 :", "홍길동"] + TIME + TO + NOTICE + [SECRET])
    after_body = parse_view(TOP + ["신청서를 모읍니다. 금요일"] + ["신청서를 모읍니다.", "금요일까지입니다.", SECRET])
    for ev in (as_title, after_body):
        assert ev["secure"] is True and ev["ok"] is False


# ---------- 창 구조로 읽기 (실제 보기 창의 부품 모양을 본뜬 가상 예시) ----------
T, C, LINK, LIST, ITEM, TABLE, CELL = 50020, 50025, 50005, 50008, 50007, 50036, 50029


def _t(s):
    return T, s, []


def _p(*kids):
    return T, "", list(kids)


BR = (C, "\n", [])


def _li(s):
    return ITEM, s, [_p(_t("•"), _t(s))]


def _window(chunk, *body, extra=(), title="체험학습 안내"):
    return 50032, "쪽지", [
        (C, "", [_t("받은쪽지")]), (C, "", [_t(title)]),
        (C, "보낸사람 :", [_t("보낸사람 :")]), (C, "홍길동", [_t("홍길동")]),
        (C, "11월18일09시30분", [_t("(11월18일09시30분)")]),
        (C, NOTICE[0], [_t(NOTICE[0])]),
        (C, "", [(C, chunk, list(body))]), *extra,
        (50011, "인쇄", []), (C, "", [(50000, "답장", [])])]


def _view(tree):
    return parse_view(tree_texts(tree), tree)


def test_tree_keeps_lines_lists_and_links():
    link = "https://example.com/a"
    tree = _window("안녕하세요.\n\n[명단] 감사합니다.",
                   _p(_t("안녕하세요."), BR, BR), _p(_t("[명단]")), _p((LINK, link, [_t(link)])),
                   (LIST, "", [_li("- 1반"), _li("- 2반")]), _p(BR, _t("감사합니다."), _t("\ufeff")))
    ev = _view(tree)
    assert ev["ok"] and ev["body"] == f"안녕하세요.\n\n[명단]\n{link}\n• - 1반\n• - 2반\n\n감사합니다."


def test_tree_keeps_a_short_list_and_repeated_lines():
    tree = _window("명단입니다.", _p(_t("명단입니다.")), (LIST, "", [_li("가"), _li("가")]))
    assert _view(tree)["body"] == "명단입니다.\n• 가\n• 가"


def test_tree_keeps_words_split_inside_a_line():
    tree = _window("금요일까지 내 주세요.", _p(_t("금요일"), _t("까지"), _t(" 내 주세요.")))
    assert _view(tree)["body"] == "금요일까지 내 주세요."


def test_tree_table_rows_become_lines():
    row = lambda *c: (C, "", [(CELL, x, [_p(_t(x))]) for x in c])  # noqa: E731
    tree = _window("일정표입니다.", _p(_t("일정표입니다.")), (TABLE, "", [row("월", "회의"), row("화", "연수")]))
    assert _view(tree)["body"] == "일정표입니다.\n월 | 회의\n화 | 연수"


def test_tree_table_inside_a_table_keeps_rows():
    row = lambda *c: (C, "", [(CELL, "", list(x)) for x in c])  # noqa: E731
    inner = (TABLE, "", [row([_p(_t("월"))], [_p(_t("• 회의")), _p(_t("• 연수"))]), row([_p(_t("화"))], [_p(_t("상담"))])])
    tree = _window("일정표입니다.", _p(_t("일정표입니다.")),
                   (TABLE, "", [row([_p(_t("\xa0"))], [_p(_t("이번 주"))]), row([inner])]))
    assert _view(tree)["body"] == "일정표입니다.\n이번 주\n월 | • 회의 • 연수\n화 | 상담"


def test_tree_security_word_in_long_body_is_body_but_outside_is_secure():
    body = (_p(_t("연수 안내입니다.")), (LIST, "", [_li("개인정보 보안 점검"), _li("비밀번호 바꾸기")]))
    ev = _view(_window("연수 안내입니다.", *body))
    assert ev["ok"] and "비밀번호 바꾸기" in ev["body"]
    ev = _view(_window("연수 안내입니다.", *body, extra=[(C, "", [_t(SECRET)])]))
    assert ev["secure"] and not ev["ok"]
    ev = _view(_window("네.", _p(_t("네.")), extra=[(C, "", [_t(SECRET)])]))
    assert ev["secure"] and not ev["ok"]
    ev = _view(_window(SECRET, _p(_t(SECRET)), title=SECRET))
    assert ev["secure"] and not ev["ok"]


def test_tree_body_part_without_a_name():
    tree = _window("", (LIST, "", [_li("첫 줄입니다."), _li("둘째 줄은 조금 더 깁니다.")]))
    assert _view(tree)["body"] == "• 첫 줄입니다.\n• 둘째 줄은 조금 더 깁니다."


def test_tree_attachment_box_is_not_body():
    name = "가상 보안 점검 계획서.hwp"             # 파일 이름의 '보안' 은 보안 쪽지 표시가 아님
    tree = _window("파일 보냅니다.", _p(_t("파일 보냅니다.")), (LIST, "", [_li("확인 부탁")]))
    box = (C, "", [_t("첨부파일"), (C, name, [_t(name + " (12 KB)"), _t(name)]), (50000, "저장", [])])
    kids = tree[2]
    at = next(i for i, k in enumerate(kids) if k[1] == NOTICE[0]) + 1
    assert _view((tree[0], tree[1], kids[:at] + [box] + kids[at:]))["body"] == "파일 보냅니다.\n• 확인 부탁"


# ---------- 묶기 ----------
def _ev(body, source, key, time_="", sender="홍길동"):
    return {"ok": True, "secure": False, "sender": sender, "body": body, "source": source, "key": key,
            "time": time_, "title": "", "ts": 1_790_000_000.0, "kind": "쪽지"}


def _flush(b, now):
    return b.flush(now=now)


def test_opening_after_the_alarm_was_saved_is_passed_on():
    b = Batch(quiet_sec=5)
    b.add(_ev(BODY[:25] + "…", "alarm", "a"), now=100)
    first = event_to_message(_flush(b, 110)[0])
    assert first.preview is True and first.replaces == ""
    assert b.add(_ev(BODY, "view", "v"), now=170) == "upgrade"
    m = event_to_message(_flush(b, 180)[0])
    assert m.body == BODY and m.preview is False and m.replaces == "a"
    assert b.add(_ev(BODY, "view", "v2"), now=300) == "dup"          # 또 열어도 한 번만
    assert b.add(_ev(BODY[:25] + "…", "alarm", "a2"), now=310) == "dup"


def test_alarm_and_view_together_is_one_full_message():
    b = Batch(quiet_sec=5)
    b.add(_ev("가 나 다", "alarm", "a"), now=100)
    assert b.add(_ev("가\n나 다", "view", "v"), now=101) == "upgrade"
    out = _flush(b, 110)
    assert len(out) == 1 and event_to_message(out[0]).preview is False and out[0]["body"] == "가\n나 다"


def test_short_note_with_another_time_is_a_different_note():
    b = Batch(quiet_sec=5)
    b.add(_ev("네", "alarm", "a", "2026.11.09 09:00"), now=100)
    _flush(b, 110)
    assert b.add(_ev("네 알겠습니다", "view", "v", "2026.11.09 09:20"), now=200) == "new"


def test_notes_that_only_start_the_same_are_not_dropped():
    for first, second, source in (("네", "네 알겠습니다", "alarm"),
                                  ("네 알겠습니다. 내일 3시에 뵙겠습니다.", "네 알겠습니다.", "view")):
        b = Batch(quiet_sec=5)
        b.add(_ev(first, "alarm", "a", "2026.11.09 09:00"), now=100)
        _flush(b, 110)
        ev = _ev(second, source, "v", "2026.11.09 09:20")
        assert b.add(ev, now=200) == "new" and "replaces" not in ev


def test_alarm_time_without_date_still_matches_the_opened_note():
    for alarm_time, view_time, want in (("오전 9:00", "2026.11.09 09:00", "upgrade"), ("오전 9:00", "11월9일09시20분", "new")):
        b = Batch(quiet_sec=5)
        b.add(_ev(BODY[:25] + "…", "alarm", "a", alarm_time), now=100)
        _flush(b, 110)
        assert b.add(_ev(BODY, "view", "v", view_time), now=200) == want


def test_reopened_old_note_does_not_swallow_a_new_one():
    b = Batch(quiet_sec=5)
    b.add({**_ev(BODY, "view", "v"), "reopened": True}, now=100)
    b.add(_ev(BODY, "alarm", "a"), now=101)
    assert event_to_message(_flush(b, 110)[0]).reopened is False
    b = Batch(quiet_sec=5)
    b.add({**_ev(BODY, "view", "v"), "reopened": True}, now=100)
    _flush(b, 110)
    assert b.add(_ev(BODY, "alarm", "a"), now=200) == "new"


# ---------- 저장·다시 분석 ----------
class _Fake:
    """부를 때마다 원문 길이를 요약에 적는 가짜 분석기"""
    def __init__(self, events=()):
        self.calls, self.fail, self.events = 0, False, list(events)

    def analyze(self, m, text_for_ai=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError("한도 초과")
        return Analysis(message_id=m.id, importance="중요", category="회의", summary=f"요약{len(m.body)}",
                        provider="fake", model="f", events=self.events if "3시" in m.body else [])


def _preview(key="a", body=BODY[:30] + "…"):
    m = _note(body, key=key)
    m.preview = True
    return m


def test_full_text_replaces_preview_and_is_analyzed_once_more(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake([Event(title="학년 협의회", date="2026-11-18", start_time="15:00")])
    pipe.handle(_preview())
    assert _row(pipe)["preview"] == 1 and pipe.storage.feed()[0]["preview"] == 1
    pipe.storage.set_done(_row(pipe)["id"], True)
    a = pipe.handle(_note("[제목] 협의회 안내\n" + BODY, key="v"))
    row = _row(pipe)
    assert _count(pipe) == 1 and row["preview"] == 0 and row["reanalyze"] == 0 and row["done"] == 1
    assert row["body"].endswith("확인해 주세요.") and a.summary == pipe.storage.get_message(row["id"])["summary"]
    assert pipe.storage.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 1
    assert len(pipe.storage.calendar_events("2026-11-01", "2026-11-30")) == 1
    assert pipe.handle(_note(BODY, key="v2")) is None and pipe.analyzer.calls == 2      # 또 열어도 AI 는 안 부름


def test_confirmed_event_is_left_alone(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake([Event(title="학년 협의회", date="2026-11-18", start_time="15:00")])
    pipe.handle(_preview(body=BODY[:30] + "…"))
    ev = pipe.storage.calendar_events("2026-11-01", "2026-11-30")[0]
    pipe.storage.update_calendar_event(ev["id"], status="confirmed", title="학년 협의회 (자료 챙기기)")
    pipe.handle(_note(BODY, key="v"))
    after = pipe.storage.calendar_events("2026-11-01", "2026-11-30")
    assert [(e["id"], e["title"], e["status"]) for e in after] == [(ev["id"], "학년 협의회 (자료 챙기기)", "confirmed")]


def test_deleted_suggestion_does_not_come_back_but_new_event_does(tmp_path):
    pipe = _pipe(tmp_path)
    first = Event(title="학년 협의회", date="2026-11-18", start_time="15:00")
    pipe.analyzer = _Fake([first])
    pipe.handle(_preview(body=BODY[:30] + "…"))
    pipe.storage.delete_calendar_event(pipe.storage.calendar_events("2026-11-01", "2026-11-30")[0]["id"])
    pipe.analyzer.events = [first, Event(title="자료 제출 마감", date="2026-11-20")]
    pipe.handle(_note(BODY, key="v"))
    assert [e["title"] for e in pipe.storage.calendar_events("2026-11-01", "2026-11-30")] == ["자료 제출 마감"]


def test_place_found_in_full_text_is_filled_in(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake([Event(title="학년 협의회", date="2026-11-18", start_time="15:00")])
    pipe.handle(_preview(body=BODY[:30] + "…"))
    pipe.analyzer.events = [Event(title="학년 협의회", date="2026-11-18", start_time="15:00", location="2층 회의실")]
    pipe.handle(_note(BODY, key="v"))
    rows = pipe.storage.calendar_events("2026-11-01", "2026-11-30")
    assert [(e["title"], e["location"]) for e in rows] == [("학년 협의회", "2층 회의실")]


def test_handled_event_does_not_come_back_with_a_place(tmp_path):
    """지우거나 제목을 고쳐 확정한 일정은, 전체 원문에서 장소가 더 나와도 다시 제안하지 않음"""
    for n, act in enumerate((lambda st, i: st.delete_calendar_event(i),
                             lambda st, i: st.update_calendar_event(i, status="confirmed", title="협의회 자료 챙기기"))):
        (tmp_path / str(n)).mkdir()
        pipe = _pipe(tmp_path / str(n))
        pipe.analyzer = _Fake([Event(title="학년 협의회", date="2026-11-18", start_time="15:00")])
        pipe.handle(_preview(body=BODY[:30] + "…"))
        act(pipe.storage, pipe.storage.calendar_events("2026-11-01", "2026-11-30")[0]["id"])
        before = pipe.storage.calendar_events("2026-11-01", "2026-11-30")
        pipe.analyzer.events = [Event(title="학년 협의회", date="2026-11-18", start_time="15:00", location="2층 회의실")]
        pipe.handle(_note(BODY, key="v"))
        assert pipe.storage.calendar_events("2026-11-01", "2026-11-30") == before


def test_short_title_is_not_asked_again_but_second_meeting_is(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake([Event(title="회의", date="2026-11-18")])
    pipe.handle(_preview(body=BODY[:30] + "…"))
    pipe.analyzer.events = [Event(title="회의", date="2026-11-18", start_time="09:00"),
                            Event(title="회의", date="2026-11-18", start_time="15:00")]
    pipe.handle(_note(BODY, key="v"))
    rows = pipe.storage.calendar_events("2026-11-01", "2026-11-30")
    assert sorted(e["start_time"] for e in rows) == ["09:00", "15:00"]


def test_slow_manual_reanalysis_does_not_overwrite_the_full_one(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake()
    pipe.handle(_preview(body=BODY[:30] + "…"))
    plain = pipe.analyzer.analyze

    def slow(m, text_for_ai=None):      # AI 를 기다리는 사이 전체 원문이 들어와 분석까지 끝남
        pipe.analyzer.analyze = plain
        pipe.handle(_note(BODY, key="v"))
        return plain(m)
    pipe.analyzer.analyze = slow
    pipe.reanalyze(1)
    assert pipe.storage.get_message(1)["summary"] == f"요약{len(BODY)}"


def test_next_note_with_the_same_words_as_an_old_preview_is_saved(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.handle(_preview(key="short", body="내일 회의"))
    m = _note("내일 회의는 3시입니다. 자료를 챙겨 주세요.", key="long")
    m.replaces = "short"
    pipe.handle(m)
    pipe.handle(_preview(key="short", body="내일 회의"))
    assert _count(pipe) == 2


def test_preview_that_was_already_whole_only_loses_the_mark(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake()
    pipe.handle(_preview(body=BODY))
    assert pipe.handle(_note(BODY.replace(" 자료를", "\n자료를"), key="v")) is None
    assert _row(pipe)["preview"] == 0 and "\n자료를" in _row(pipe)["body"] and pipe.analyzer.calls == 1


def test_short_preview_is_found_by_its_key(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.handle(_preview(body="내일 회의"))
    m = _note("내일 회의는 3시입니다. 자료를 챙겨 주세요.", key="v")
    m.replaces = "a"
    pipe.handle(m)
    assert _count(pipe) == 1 and _row(pipe)["body"] == m.body


def test_failed_reanalysis_keeps_old_summary_and_is_retried(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake()
    pipe.handle(_preview())
    old = pipe.storage.get_message(1)["summary"]
    pipe.analyzer.fail = True
    assert pipe.handle(_note(BODY, key="v")) is None
    assert _row(pipe)["body"] == BODY and _row(pipe)["reanalyze"] == 1
    assert pipe.storage.get_message(1)["summary"] == old
    pipe.analyzer.fail = False
    assert pipe.retry_failed() == 1 and pipe.retry_failed() == 0
    assert _row(pipe)["reanalyze"] == 0 and pipe.storage.get_message(1)["summary"] == f"요약{len(BODY)}"


def test_skip_rule_still_saves_tokens(tmp_path):
    pipe = _pipe(tmp_path)
    pipe.analyzer = _Fake()
    pipe.s.skip_ai_keywords = ["생일"]
    whole = "오늘은 우리 부장님 생일입니다. 다 같이 축하해 주시고 간식은 휴게실에 있어요."
    pipe.handle(_preview(body=whole[:30] + "…"))
    pipe.handle(_note(whole, key="v"))
    assert pipe.analyzer.calls == 0 and _row(pipe)["body"] == whole and _row(pipe)["reanalyze"] == 0
    assert pipe.storage.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 1


def test_same_closing_words_do_not_overwrite_another_note(tmp_path):
    pipe = _pipe(tmp_path)
    tail = "늦지 않게 준비해 주시면 정말 감사하겠습니다."
    pipe.handle(_note(tail, key="old"))
    pipe.handle(_note("목요일까지 신청서를 내 주세요.\n※ 결재 후 제출하세요.\n" + tail, key="new"))
    assert _count(pipe) == 2


def test_note_from_before_start_only_fills_a_saved_preview(tmp_path):
    pipe = _pipe(tmp_path)
    m = _note(BODY, key="v")
    m.reopened = True
    assert pipe.handle(m) is None and _count(pipe) == 0      # 저장된 적 없으면 지금처럼 건너뜀
    pipe.handle(_preview())
    assert pipe.handle(m) is not None and _count(pipe) == 1 and _row(pipe)["body"] == BODY


def test_old_database_gets_new_columns(tmp_path):
    path = str(tmp_path / "t.db")
    st = Storage(path)
    st.add_message(Message(sender="가", body="나", source="eztalk", external_id="x"))
    for c in ("preview", "reanalyze"):
        st.conn.execute(f"ALTER TABLE messages DROP COLUMN {c}")
    st.conn.commit()
    st.conn.close()
    st = Storage(path)
    assert st.get_message(1)["preview"] == 0 and st.messages_to_reanalyze() == []
