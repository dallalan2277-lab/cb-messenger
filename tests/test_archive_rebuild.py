"""드라이브 쪽지 파일을 이 PC 원본에서 다시 만들기 (모두 지어낸 쪽지)."""
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings
from app.extensions import archive_rebuild
from app.extensions.archive import Archiver
from app.models import Analysis, Event, Message
from app.redact import redact
from app.storage import Storage

ACCOUNT = "301-1234-5678-91"
PHONE = "010-1234-5678"


@pytest.fixture(autouse=True)
def _closed_calendar(monkeypatch):
    monkeypatch.setattr(archive_rebuild, "_calendar_open", lambda: False)      # 시험하는 PC 에 캘린더가 켜져 있어도 같게


def _settings(tmp_path, **over):
    s = Settings()
    s.db_path = str(tmp_path / "messages.db")
    s.archive_local_enabled, s.archive_local_dir = False, str(tmp_path / "local")
    s.archive_gdrive_enabled, s.archive_gdrive_dir = True, str(tmp_path / "drive")
    s.archive_gdrive_redact, s.archive_include_summary, s.archive_format = True, True, "txt"
    s.archive_sources, s.redact_names = ["eztalk"], ["가상학생"]
    for k, v in over.items():
        setattr(s, k, v)
    Path(s.archive_gdrive_dir).mkdir(exist_ok=True)
    return s


def _seed(s, days=("2026-11-09", "2026-12-01", "2026-12-02")):
    st = Storage(s.db_path)
    items = []
    for i, day in enumerate(days):
        m = Message(sender=f"교사{i}", body=f"{day} 14:30까지 {ACCOUNT} 입금, 문의 {PHONE} 가상학생",
                    received_at=f"{day}T11:36:1{i}", room="쪽지", source="eztalk", external_id=f"k{i}")
        m.id = st.add_message(m)
        a = Analysis(message_id=m.id, importance="중요", category="제출", summary=f"{ACCOUNT} 로 입금",
                     action_items=[f"{day}까지 {PHONE} 로 연락"], deadline=f"{day} 14:30",
                     events=[Event(title="9:00 회의", date=day), Event(title="마감", date=day, start_time="14:30")])
        st.add_analysis(a)
        items.append((m, a))
    st.add_message(Message(sender="메일", body="메일은 보관 안 함", received_at="2026-12-03T10:00:00",
                           source="mail", external_id="mail1"))
    st.set_done(items[0][0].id)
    st.close()
    return items


def _arc(s, fn=lambda t: t):
    return Archiver(local_enabled=False, local_dir=s.archive_local_dir, gdrive_enabled=True,
                    gdrive_dir=s.archive_gdrive_dir, fmt=s.archive_format, redact_fn=fn)


def _broken_export(s, items):
    """예전 일괄 내보내기: 완성된 글 전체를 옛 규칙으로 가려 날짜까지 사라진 파일."""
    old = archive_rebuild.re.compile(r"\b\d{3,6}-\d{2,6}-\d{2,8}(-\d{1,3})?\b")
    arc = _arc(s)
    for kind in archive_rebuild.KINDS:
        for month in ("2026-11", "2026-12"):
            text = archive_rebuild.render(arc, kind, month, items).replace(PHONE, "[전화번호]").replace("가상학생", "[이름1]")
            fp = Path(s.archive_gdrive_dir) / f"{kind}_{month}.{arc.ext}"
            fp.write_bytes(old.sub("[계좌번호]", text).encode("utf-8"))


def _bytes(folder):
    return {p.name: p.read_bytes() for p in Path(folder).iterdir()}


def _run(s, tmp_path, **kw):
    lines = []
    return archive_rebuild.run(s, out=str(tmp_path / "work"), say=lines.append, **kw), "\n".join(lines)


@pytest.mark.parametrize("fmt", ["txt", "md"])
def test_rebuild_restores_dates_and_still_hides_numbers(tmp_path, fmt):
    s = _settings(tmp_path, archive_format=fmt)
    _broken_export(s, _seed(s))
    drive = Path(s.archive_gdrive_dir)
    (drive / "캘린더_일정.txt").write_text("그대로", encoding="utf-8")
    broken = _bytes(drive)
    db = hashlib.sha256(Path(s.db_path).read_bytes()).hexdigest()
    assert "[계좌번호] 11:36" in broken[f"쪽지원문_2026-12.{fmt}"].decode("utf-8")

    ok, said = _run(s, tmp_path)                       # 비교만
    assert ok and _bytes(drive) == broken and "--apply" in said
    ok, said = _run(s, tmp_path, apply=True)
    assert ok, said
    raw = (drive / f"쪽지원문_2026-12.{fmt}").read_text(encoding="utf-8")
    summ = (drive / f"쪽지요약_2026-12.{fmt}").read_text(encoding="utf-8")
    assert "2026-12-01 11:36:11" in raw and "2026-12-02 14:30까지 [계좌번호] 입금, 문의 [전화번호] [이름1]" in raw
    assert "[2026-12-01 11:36] [중요/제출] 교사1: [계좌번호] 로 입금" in summ
    assert "마감: 2026-12-01 14:30" in summ and "일정: 2026-12-01 14:30 마감" in summ
    assert "할 일: 2026-12-01까지 [전화번호] 로 연락" in summ
    for text in (raw, summ):
        assert ACCOUNT not in text and PHONE not in text and "가상학생" not in text and "메일" not in text
    # 원본·일정 파일은 그대로, 바꾸기 전 파일은 백업됨
    assert hashlib.sha256(Path(s.db_path).read_bytes()).hexdigest() == db
    assert (drive / "캘린더_일정.txt").read_text(encoding="utf-8") == "그대로"
    kept = _bytes(tmp_path / "work" / "바꾸기 전")
    assert kept == {k: v for k, v in broken.items() if k.startswith("쪽지")}
    # 화면에는 쪽지 내용·번호를 보여 주지 않음
    assert ACCOUNT not in said and PHONE not in said and "입금" not in said.replace("계좌·은행 낱말", "")
    assert "3자리-4자리-4자리-2자리 (계좌·은행 낱말 있음)" in said and "2건 중 2건이 이 PC 원본과 같음" in said


def test_rebuild_equals_live_saving(tmp_path):
    """새 쪽지를 하나씩 저장한 파일과 다시 만든 파일이 글자까지 같다 (두 길이 같은 가림을 씀)."""
    s = _settings(tmp_path)
    arc = _arc(s, lambda t: redact(t, s.redact_names))
    for m, a in _seed(s):
        arc.save_message(m)
        arc.save_analysis(m, a)
    live = _bytes(s.archive_gdrive_dir)
    assert _run(s, tmp_path, apply=True)[0]
    assert _bytes(s.archive_gdrive_dir) == live and len(live) == 4


def test_rebuild_stops_when_a_note_would_be_lost(tmp_path):
    s = _settings(tmp_path)
    items = _seed(s)
    gone = Message(sender="지운교사", body="이 PC 에는 없음", received_at="2026-12-02T09:00:00", room="쪽지", source="eztalk")
    _broken_export(s, items + [(gone, None)])
    before = _bytes(s.archive_gdrive_dir)
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "없는 쪽지 1건" in said and _bytes(s.archive_gdrive_dir) == before


def test_rebuild_counts_full_text_copy_once_and_adds_new_notes(tmp_path):
    s = _settings(tmp_path)
    items = _seed(s)
    _broken_export(s, items[:2])                       # 마지막 쪽지는 그사이 새로 온 것
    m, a = items[1]
    arc = _arc(s)
    arc.save_message(archive_rebuild.Message(sender=m.sender, body=m.body, received_at=m.received_at,
                                             room="쪽지 · 전체 원문"))
    arc.save_analysis(m, a)                            # 다시 분석해 요약이 두 번 적힘
    ok, said = _run(s, tmp_path, apply=True)
    assert ok and "쪽지원문_2026-12.txt: 쪽지 1 → 2건" in said


def test_rebuild_refuses_without_source_or_with_pending(tmp_path):
    s = _settings(tmp_path)
    assert not _run(s, tmp_path)[0]                    # DB 없음
    assert not Path(s.db_path).exists()                # 빈 DB 를 만들지 않음
    _broken_export(s, _seed(s))
    pending = Path(_arc(s).pending_dir)
    pending.mkdir(parents=True)
    (pending / "쪽지원문_2026-12.txt").write_text("x", encoding="utf-8")
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "archive-sync" in said
    s.archive_gdrive_enabled = False
    assert not _run(s, tmp_path, apply=True)[0]


def test_summary_without_ai_is_hidden_on_drive(tmp_path):
    """AI 를 거치지 않은 요약은 본문 첫 줄 그대로라 번호가 남을 수 있음 → 드라이브에는 가려서, 이 PC 에는 그대로."""
    s = _settings(tmp_path)
    arc = Archiver(local_enabled=True, local_dir=s.archive_local_dir, gdrive_enabled=True,
                   gdrive_dir=s.archive_gdrive_dir, redact_fn=redact)
    m = Message(sender="교사", body=f"2026-12-01 문의 {PHONE}", received_at="2026-12-01T09:00:00", source="eztalk")
    arc.save_analysis(m, Analysis(message_id=1, importance="참고", category="기타", summary=m.body))
    drive = (Path(s.archive_gdrive_dir) / "쪽지요약_2026-12.txt").read_text(encoding="utf-8")
    local = (Path(s.archive_local_dir) / "쪽지요약_2026-12.txt").read_text(encoding="utf-8")
    assert "2026-12-01 문의 [전화번호]" in drive and PHONE not in drive and PHONE in local


def _note(st, i, when, sender="교사", body="", **a):
    m = Message(sender=sender, body=body or f"본문 {'가나다라마바사'[i]}", received_at=when, room="쪽지",
                source=a.pop("source", "eztalk"), external_id=f"n{i}")
    m.id = st.add_message(m)
    an = Analysis(message_id=m.id, importance="참고", category="안내", summary=a.pop("summary", f"요약{i}"), **a)
    st.add_analysis(an)
    return m, an


def test_odd_deadline_does_not_block_or_show_names(tmp_path):
    s = _settings(tmp_path)
    st = Storage(s.db_path)
    items = [_note(st, 0, "2026-12-01T09:00:00", deadline=f"2026-12-01 (가상학생 {PHONE})"),
             _note(st, 1, "2026-12-01T10:00:00", deadline="2026-12-01 김가상 보호자 상담 후"),
             _note(st, 2, "2026-12-01T11:00:00", deadline="2026-12-01\n14:00")]
    st.close()
    _broken_export(s, items)
    ok, said = _run(s, tmp_path, apply=True)
    assert ok and "3건 중 3건이 이 PC 원본과 같음" in said and "마감 2026-12-01 14:00" in said
    assert "가상" not in said and PHONE not in said


def test_quoted_heads_in_body_or_summary_are_not_counted(tmp_path):
    s = _settings(tmp_path)
    st = Storage(s.db_path)
    items = [_note(st, 0, "2026-12-01T09:00:00", body="전달\n[[계좌번호] 11:36:19] 보낸이: 홍길동 (쪽지)\n끝"),
             _note(st, 1, "2026-12-01T10:00:00", body="전달\n[2026-12-01 08:00:00] 보낸이: 홍길동 (2026-12-02 회의)"),
             _note(st, 2, "2026-12-01T11:00:00", summary="첫 줄\n   마감: 없음\n[2026-12-01 10:00] [참고/안내] 갑: 을")]
    st.close()
    _broken_export(s, items)
    ok, said = _run(s, tmp_path, apply=True)
    assert ok, said
    # 본문에 인용만 있고 원본이 없는 쪽지는 '있음'으로 치지 않음
    gone = Message(sender="홍길동", body="사라진 글", received_at="2026-12-01T08:00:00", room="2026-12-02 회의", source="eztalk")
    _broken_export(s, items + [(gone, None)])
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "없는 쪽지 1건" in said


def test_lost_note_is_found_even_if_same_time_and_sender(tmp_path):
    s = _settings(tmp_path)
    st = Storage(s.db_path)
    kept = _note(st, 0, "2026-12-10T11:36:00", body="새로 온 다른 글")
    st.close()
    gone = (Message(sender="교사", body="사라진 글", received_at="2026-12-01T11:36:00", room="쪽지", source="eztalk"), kept[1])
    _broken_export(s, [gone])
    before = _bytes(s.archive_gdrive_dir)
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "없는 쪽지 1건" in said and _bytes(s.archive_gdrive_dir) == before


def test_lost_summary_is_found_when_two_share_a_minute(tmp_path):
    s = _settings(tmp_path)
    st = Storage(s.db_path)
    items = [_note(st, 0, "2026-12-01T11:36:00"), _note(st, 1, "2026-12-02T11:36:00")]
    st.conn.execute("DELETE FROM analyses WHERE message_id = ?", (items[1][0].id,))
    st.conn.commit()
    st.close()
    _broken_export(s, items)
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "없는 쪽지 1건" in said


def test_preview_that_became_full_text_and_time_zone(tmp_path):
    s = _settings(tmp_path, archive_sources=["eztalk", "notification"])
    st = Storage(s.db_path)
    full = _note(st, 0, "2026-12-01T09:00:00", body="내일 회의가 있습니다 자료를 준비해 주세요 장소는 도서관")
    zone = _note(st, 1, "2026-12-01T11:36:19+09:00", source="notification")
    st.close()
    short = archive_rebuild.Message(sender="교사", body="내일 회의가 있습니다 자료를…", received_at="2026-12-01T09:00:00",
                                    room="쪽지", source="eztalk")
    _broken_export(s, [(short, full[1]), zone])
    ok, said = _run(s, tmp_path, apply=True)
    assert ok and "쪽지원문_2026-12.txt: 쪽지 2 → 2건" in said


def test_failed_write_puts_everything_back(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    _broken_export(s, _seed(s))
    before, real, calls = _bytes(s.archive_gdrive_dir), archive_rebuild._overwrite, []

    def flaky(fp, data):
        calls.append(fp.name)
        if len(calls) == 2:
            fp.write_bytes(data[:10])                  # 쓰다가 끊김
            raise PermissionError("잠김")
        real(fp, data)
    monkeypatch.setattr(archive_rebuild, "_overwrite", flaky)
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "되돌렸습니다" in said and _bytes(s.archive_gdrive_dir) == before


def test_apply_waits_until_calendar_is_closed(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    _broken_export(s, _seed(s))
    before = _bytes(s.archive_gdrive_dir)
    monkeypatch.setattr(archive_rebuild, "_calendar_open", lambda: True)
    ok, said = _run(s, tmp_path, apply=True)
    assert not ok and "끝내기" in said and _bytes(s.archive_gdrive_dir) == before
    assert _run(s, tmp_path)[0]                        # 비교만 하는 것은 켜 둔 채로도 됨


def test_leftover_counts_only_what_was_really_hidden(tmp_path):
    arc = _arc(_settings(tmp_path), redact)
    already, shapes = archive_rebuild.leftover(arc, [f"계좌123-456-789012, 2026-12-01, {PHONE}, 진짜 {ACCOUNT}, [계좌번호]"])
    assert already == 1 and sum(shapes.values()) == 1
