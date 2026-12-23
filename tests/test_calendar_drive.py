"""가상 DB와 임시 폴더만 사용한다."""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.extensions import calendar_drive as drive
from app.storage import Storage


@pytest.fixture
def db(tmp_path):
    storage = Storage(str(tmp_path / "가상 일정.db"))
    yield storage
    storage.close()


def settings(tmp_path, **changes):
    opts = dict(db_path=str(tmp_path / "가상 일정.db"), archive_gdrive_enabled=True,
                archive_gdrive_calendar=True, archive_gdrive_dir=str(tmp_path / "보관"),
                archive_gdrive_redact=False, redact_names=["가상교사"])
    return SimpleNamespace(**{**opts, **changes})


def wait_for(path, text):
    until = time.monotonic() + 3
    while time.monotonic() < until:
        if path.exists() and text in path.read_text(encoding="utf-8"):
            return path.read_text(encoding="utf-8")
        time.sleep(0.01)
    pytest.fail("일정 파일이 갱신되지 않음")


def test_one_file_tracks_changes_and_shutdown(db, tmp_path, monkeypatch):
    monkeypatch.setattr(drive.CalendarDrive, "POLL_SECONDS", 0.02)
    path = tmp_path / "보관" / drive.FILENAME
    event = db.add_calendar_event(title="가상교사 연수", date="2026-12-21", start_time="09:00",
                                  end_time="11:30", location="가상관 010-1234-5678", note="비공개 메모")
    proposal = db.add_calendar_event(title="제안 일정", date="2026-12-22", status="suggested")
    db.add_calendar_event(title="무시한 일정", date="2026-12-22", status="dismissed")
    worker = drive.CalendarDrive(settings(tmp_path)).start()
    try:
        text = wait_for(path, "연수")
        assert "2026-12-21 | 09:00~11:30 | [이름1] 연수 | 가상관 [전화번호]" in text
        assert all(word not in text for word in ("가상교사", "5678", "비공개", "제안", "무시"))
        db.update_calendar_event(event, date="2026-12-23", title="수정된 연수")
        text = wait_for(path, "수정된 연수")
        assert "2026-12-21" not in text and text.count("연수") == 1
        db.update_calendar_event(proposal, status="confirmed")
        text = wait_for(path, "제안 일정")
        assert text.index("종일") < text.index("수정된 연수")
        db.update_calendar_event(proposal, status="dismissed")
        db.delete_calendar_event(event)
        assert "연수" not in wait_for(path, "확정된 일정이 없습니다")
        db.import_calendar_events([{"title": "가져온 일정", "date": "2027-01-01"}], "sample")
    finally:
        worker.stop()
    assert path.read_text(encoding="utf-8").count("가져온 일정") == 1
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("flag", ["archive_gdrive_enabled", "archive_gdrive_calendar"])
def test_gates_and_settings_change(db, tmp_path, flag):
    event = db.add_calendar_event(title="종일 행사", date="2026-12-01")
    off = settings(tmp_path, **{flag: False})
    drive.CalendarDrive(off).start().stop()
    assert not (tmp_path / "보관").exists()
    worker = drive.CalendarDrive(off).start()
    try:
        worker.configure(settings(tmp_path))
        path = tmp_path / "보관" / drive.FILENAME
        wait_for(path, "종일 행사")
        worker.configure(off)
        db.delete_calendar_event(event)
    finally:
        worker.stop()
    assert "종일 행사" in path.read_text(encoding="utf-8")


def test_repeated_sync_and_folder_change(db, tmp_path, monkeypatch):
    opts = settings(tmp_path)
    db.add_calendar_event(title="가상교사 회의", date="2026-12-21")
    path = tmp_path / "보관" / drive.FILENAME
    worker = drive.CalendarDrive(opts)
    version = worker._sync(db.conn, opts, None)
    before = path.stat().st_mtime_ns
    worker._sync(db.conn, opts, version)
    worker._sync(db.conn, opts, None)  # 다시 켰을 때
    assert path.stat().st_mtime_ns == before
    other = settings(tmp_path, archive_gdrive_dir=str(tmp_path / "다른 폴더"))
    worker.configure(other)
    worker._sync(db.conn, other, version)
    assert (tmp_path / "다른 폴더" / drive.FILENAME).read_bytes() == path.read_bytes()


def test_reconnect_saves_only_latest(db, tmp_path, monkeypatch):
    monkeypatch.setattr(drive.CalendarDrive, "RETRY_SECONDS", 0.02)
    path = tmp_path / "보관" / drive.FILENAME
    event = db.add_calendar_event(title="첫 일정", date="2026-12-21")
    attempts = []

    def resolve(folder):
        attempts.append(1)
        if len(attempts) == 1:
            db.update_calendar_event(event, title="최종 일정")
            return ""
        return str(path.parent)

    monkeypatch.setattr(drive, "resolve_gdrive_dir", resolve)
    worker = drive.CalendarDrive(settings(tmp_path, archive_gdrive_dir="")).start()
    try:
        assert "첫 일정" not in wait_for(path, "최종 일정")
    finally:
        worker.stop()
    assert list(path.parent.iterdir()) == [path]


def test_unchanged_and_interrupted_writes_preserve_file(tmp_path, monkeypatch):
    path = tmp_path / drive.FILENAME
    content = drive.HEADER.encode() + b"original"
    path.write_bytes(content)

    def locked(self, target):
        raise PermissionError

    monkeypatch.setattr(Path, "replace", locked)
    drive._publish(path, content, lambda: True)
    drive._publish(path, b"disabled", lambda: False)
    with pytest.raises(PermissionError):
        drive._publish(path, b"changed", lambda: True)
    assert path.read_bytes() == content
    assert list(tmp_path.iterdir()) == [path]
    path.write_bytes(b"personal file")
    with pytest.raises(FileExistsError):
        drive._publish(path, content, lambda: True)
    assert path.read_bytes() == b"personal file"
