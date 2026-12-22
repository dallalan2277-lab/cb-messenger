"""바탕화면 캘린더에서 확정 일정만 드라이브의 한 파일에 반영한다."""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..redact import redact
from .archive import resolve_gdrive_dir

log = logging.getLogger(__name__)
FILENAME = "캘린더_일정.txt"
HEADER = "충북메신저 AI 비서 · 확정 일정 (자동 갱신)\n"


def _snapshot(conn: sqlite3.Connection, names: list[str]) -> bytes:
    # 쪽지 원문, 발신자, 메모 등은 아예 조회하지 않는다.
    rows = conn.execute(
        "SELECT date, start_time, end_time, title, location FROM calendar_events "
        "WHERE status='confirmed' ORDER BY date, start_time, id"
    )
    lines = []
    for day, start, end, title, place in rows:
        # 날짜는 계좌번호 패턴과 겹치므로 정해진 모양인 날짜·시각만 그대로 둔다.
        day = day if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day) else "날짜 미정"
        start, end = (v if re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", v or "") else "" for v in (start, end))
        time = f"{start}~{end}" if end else start or "종일"
        fields = [day, time, redact(" ".join(title.split()), names)]
        if place:
            fields.append(redact(" ".join(place.split()), names))
        lines.append(" | ".join(fields))
    body = "\n".join(lines) or "확정된 일정이 없습니다."
    return f"{HEADER}\n날짜 | 시간 | 제목 | 장소\n{body}\n".encode("utf-8")


def _publish(path: Path, content: bytes, still_enabled) -> None:
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        if previous == content:
            return
        if previous and not previous.startswith(HEADER.encode("utf-8")):
            raise FileExistsError("같은 이름의 다른 파일이 있습니다.")

    # 쓰기 도중에 끊겨도 기존 파일이 온전하도록 같은 폴더에서 완성한 뒤 교체.
    tmp = NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False)
    temp_path = Path(tmp.name)
    try:
        with tmp:
            tmp.write(content)
        if still_enabled():
            temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


class CalendarDrive:
    """읽기 전용 연결로 다른 창, 일정 가져오기, 취소·복원 등의 변경도 감지한다."""

    POLL_SECONDS = 3
    RETRY_SECONDS = 30

    def __init__(self, settings):
        self._uri = Path(settings.db_path).resolve().as_uri() + "?mode=ro"
        self._settings = settings
        self._wake = threading.Event()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="calendar-drive", daemon=True)

    def start(self):
        self._thread.start()
        return self

    def configure(self, settings):
        self._settings = settings
        self._wake.set()

    def stop(self):
        self._stopping = True
        self._wake.set()
        self._thread.join(timeout=2)

    def _sync(self, conn, settings, synced):
        version = conn.execute("PRAGMA data_version").fetchone()[0]
        key = (version, settings.archive_gdrive_dir, tuple(settings.redact_names))
        if key == synced:
            return synced
        folder = resolve_gdrive_dir(settings.archive_gdrive_dir)
        if not folder:
            raise FileNotFoundError
        content = _snapshot(conn, settings.redact_names)
        # 폴더 탐색·파일 쓰기 중 설정이 바뀌면 새 설정으로 다시 시작한다.
        _publish(Path(folder) / FILENAME, content, lambda: settings is self._settings)
        return key if settings is self._settings else None

    def _run(self):
        conn = None
        synced = None
        failed = False
        try:
            while True:
                self._wake.clear()
                final = self._stopping  # 종료 직전 마지막으로 변경 확인
                s = self._settings
                delay = None
                if s.archive_gdrive_enabled and s.archive_gdrive_calendar:
                    delay = self.POLL_SECONDS
                    try:
                        if conn is None:
                            conn = sqlite3.connect(self._uri, uri=True, timeout=1)
                        synced = self._sync(conn, s, synced)
                        failed = False
                    except (OSError, sqlite3.Error) as exc:
                        # 대기 파일을 쌓지 않고 다음 시도 때 DB의 최신 상태만 다시 읽는다.
                        if not failed and isinstance(exc, FileExistsError):
                            log.warning("같은 이름의 다른 파일이 있어 확정 일정을 저장하지 못했습니다.")
                        elif not failed:
                            log.warning("확정 일정 저장 실패 (%s). 다시 시도합니다.", type(exc).__name__)
                        failed = True
                        synced = None
                        delay = self.RETRY_SECONDS
                else:
                    synced = None
                    failed = False
                if (failed or delay is None) and conn is not None:
                    conn.close()
                    conn = None
                if final:
                    break
                self._wake.wait(delay)
        finally:
            if conn is not None:
                conn.close()
