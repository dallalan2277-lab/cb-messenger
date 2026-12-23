"""바탕화면 캘린더의 데이터 API — 화면(HTML/JS)이 window.pywebview.api.* 로 부릅니다.

창(위젯) 조작은 host(widget.py)가 넣어 주고, 이 파일은 데이터만 다룹니다 (Windows 없이도 테스트 가능).
"""
from __future__ import annotations

import calendar as _cal
import functools
import json
import logging
import math
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import __version__
from ..paths import ROOT, self_command
from ..storage import Storage

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def load_holidays() -> dict[str, str]:
    """{'2026-01-01': '신정', ...}"""
    try:
        raw = json.loads((HERE / "holidays_kr.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for y, days in raw.items():
        if y.isdigit() and isinstance(days, dict):
            for md, name in days.items():
                out[f"{y}-{md}"] = name
    return out


DEFAULT_PREFS = {
    "monitor": 0,            # 0 = 주 모니터, 1 = 두 번째 모니터
    "fraction": 0.66,        # 모니터 작업 영역 대비 크기 (처음 한 번)
    "anchor": "right",       # 처음 위치: right | left | center
    "x": None, "y": None, "w": None, "h": None,   # 사용자가 옮기거나 크기 바꾸면 여기에 기억
    "opacity": 0.92,
    "week_start": 0,         # 0 = 일요일, 1 = 월요일
    "show_suggested": True,
    "theme": "dark",         # dark | light
    "calendar_layout": "fit", # fit | expanded | custom(주 사이 경계를 끌어서 맞춤)
    "calendar_lines": 6,       # expanded 일 때 칸마다 보일 줄 수: 4 | 6 | 8
    "calendar_row_px": 0,      # custom 일 때 한 주(줄)의 높이(px, 40~600). 0 = 아직 안 정함
    "fetch_notice_seen": False,  # [밀린 쪽지 가져오기] 첫 안내를 봤는지
    "last_import": None,     # 마지막으로 파일에서 가져온 묶음 {batch, name, count, at} — 되돌리기용
    "update_notified": "",   # Windows 알림을 이미 띄운 새 버전 (버전마다 한 번만)
    "update_dismissed": "",  # 달력 위 '새 버전' 안내 띠에서 [나중에] 누른 버전 (그 버전은 다시 안 띄움)
}


def _locked(fn):
    @functools.wraps(fn)
    def wrap(self, *a, **k):
        with self._lock:
            return fn(self, *a, **k)
    return wrap


class CalendarAPI:
    _UPDATE_TTL = 5 * 60 * 60   # 화면은 6시간마다 확인 → 캐시는 그보다 짧게 (매번 실제로 확인되도록)

    def __init__(self, storage: Storage, prefs_path: str | Path):
        self._storage = storage
        self._prefs_path = Path(prefs_path)
        self._holidays = load_holidays()
        self._host = None   # widget.Host (창 조작). 테스트 때는 None
        self._runner = None   # runner.Runner (쪽지·메일 감시). 없으면 None
        # pywebview 는 공개 속성을 화면에 노출하므로 내부 값은 모두 _ 로 시작 (노출 방지)
        self._lock = threading.RLock()   # 화면 호출이 여러 스레드에서 와도 DB 를 한 번에 하나씩
        self._update_cache = None        # (확인 시각, 화면 응답, UpdateInfo | None)
        self._update_info = None         # 설치할 최신 UpdateInfo
        self._update_install_lock = threading.Lock()
        self._update_installing = False
        try:
            self._storage.purge_deleted_sticky_notes()   # 지운 지 오래된 스티커 메모 정리 (켤 때 한 번)
        except Exception as e:  # noqa: BLE001
            log.warning("지운 스티커 메모를 정리하지 못했습니다: %s", e)

    # ---------- 설정 ----------
    @_locked
    def get_prefs(self) -> dict:
        p = dict(DEFAULT_PREFS)
        try:
            p.update(json.loads(self._prefs_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        return p

    @_locked
    def set_prefs(self, changes: dict) -> dict:
        p = self.get_prefs()
        changes = {k: v for k, v in (changes or {}).items() if k in DEFAULT_PREFS}
        if "calendar_layout" in changes and changes["calendar_layout"] not in ("fit", "expanded", "custom"):
            changes["calendar_layout"] = DEFAULT_PREFS["calendar_layout"]
        if ("calendar_lines" in changes
                and (not isinstance(changes["calendar_lines"], int)
                     or isinstance(changes["calendar_lines"], bool)
                     or changes["calendar_lines"] not in (4, 6, 8))):
            changes["calendar_lines"] = DEFAULT_PREFS["calendar_lines"]
        if "calendar_row_px" in changes:
            v = changes["calendar_row_px"]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                changes["calendar_row_px"] = DEFAULT_PREFS["calendar_row_px"]
            else:
                changes["calendar_row_px"] = int(min(600, max(40, round(v))))
        p.update(changes)
        self._prefs_path.parent.mkdir(parents=True, exist_ok=True)
        self._prefs_path.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        return p

    # ---------- 조회 ----------
    @_locked
    def month(self, year: int, month: int) -> dict:
        """달력 한 장(앞뒤 달 꼬리 포함 6주)의 날짜·일정·공휴일"""
        year, month = int(year), int(month)
        prefs = self.get_prefs()
        first_wd = 6 if prefs["week_start"] == 0 else 0       # calendar 모듈: 0=월 … 6=일
        weeks = _cal.Calendar(firstweekday=first_wd).monthdatescalendar(year, month)
        while len(weeks) < 6:
            last = weeks[-1][-1]
            weeks.append([last + timedelta(days=i) for i in range(1, 8)])
        start, end = weeks[0][0].isoformat(), weeks[-1][-1].isoformat()
        events = self._storage.calendar_events(start, end)
        if not prefs["show_suggested"]:
            events = [e for e in events if e["status"] != "suggested"]
        by_day: dict[str, list] = {}
        for e in events:
            by_day.setdefault(e["date"], []).append(_public(e))
        days = [[{"date": d.isoformat(), "day": d.day, "in_month": d.month == month,
                  "weekday": d.weekday(), "holiday": self._holidays.get(d.isoformat(), ""),
                  "events": by_day.get(d.isoformat(), [])} for d in w] for w in weeks]
        return {"year": year, "month": month, "today": date.today().isoformat(), "weeks": days,
                "suggested_count": sum(1 for e in events if e["status"] == "suggested")}

    @_locked
    def upcoming(self, days: int = 14) -> list[dict]:
        t = date.today()
        return [_public(e) for e in self._storage.calendar_events(t.isoformat(), (t + timedelta(days=days)).isoformat())]

    @_locked
    def suggestions(self) -> list[dict]:
        t = date.today() - timedelta(days=7)
        out = []
        for e in self._storage.calendar_events(t.isoformat(), "9999-12-31"):
            if e["status"] != "suggested":
                continue
            d = _public(e)
            if e.get("dup_of"):   # '기존 일정과 같은 일인가요?' 제안 → 비교할 기존 일정도 같이
                r = self._storage.conn.execute("SELECT * FROM calendar_events WHERE id=?", (e["dup_of"],)).fetchone()
                d["dup"] = _public(dict(r)) if r else None
                if not r:
                    d["dup_of"] = None
            out.append(d)
        return out

    @_locked
    def message(self, message_id: int) -> dict | None:
        m = self._storage.get_message(int(message_id))
        if not m:
            return None
        return {"sender": m["sender"], "body": m["body"], "received_at": m["received_at"], "source": m.get("source") or "",
                "summary": m.get("summary") or "", "importance": m.get("importance") or ""}

    # ---------- 받은 소식 (쪽지·메일 통합 목록) ----------
    @_locked
    def feed(self, filt: str = "open", source: str = "", limit: int = 80) -> list[dict]:
        """filt: open(처리 안 한 것, 중요도순) | school(학교 업무 전체·처리 완료 포함, 최신순) | all(전체, 최신순)
        — 모두 최근 30일. 처리 완료한 것은 화면에서 흐리게 보임."""
        since = (date.today() - timedelta(days=30)).isoformat()
        rows = self._storage.feed(source=source if source in ("mail", "eztalk") else "",
                                  only_open=filt == "open", school_only=filt == "school",
                                  limit=int(limit), since=since,
                                  order="importance" if filt == "open" else "recent")
        for r in rows:
            r["sender_short"] = re.sub(r"\s*<[^>]+>", "", r["sender"]).strip() or r["sender"]
        return rows

    @_locked
    def feed_search(self, query: str = "", limit: int = 50) -> list[dict]:
        """받은 소식 찾기: 낱말이 모두 들어 있는 쪽지·메일 (기간·처리 완료 제한 없음, 최신순)"""
        if not isinstance(query, str):
            return []
        rows = self._storage.search_messages(query, limit=limit)        # limit 는 저장소가 1~200 으로 맞춤
        for r in rows:
            r["sender_short"] = re.sub(r"\s*<[^>]+>", "", r["sender"]).strip() or r["sender"]
        return rows

    @_locked
    def item(self, message_id: int) -> dict | None:
        """쪽지·메일 한 건: 원문 + 분석(요약·할 일·근거·학교 업무 판단)"""
        m = self._storage.get_message(int(message_id))
        if not m:
            return None
        keys = ("id", "sender", "subject", "body", "received_at", "source", "done", "summary", "importance", "category",
                "reason", "evidence", "deadline", "school_relevance", "school_reason", "school_evidence", "verified")
        out = {k: m.get(k) for k in keys}
        out["action_items"] = json.loads(m.get("action_items") or "[]")
        try:
            out["details"] = [str(x) for x in json.loads(m.get("details") or "[]")]
        except (TypeError, ValueError):
            out["details"] = []
        out["ai_model"] = f"{m.get('ai_provider') or ''}:{m.get('ai_model') or ''}".strip(":")
        out["done"] = bool(out["done"])
        out["preview"] = bool(m.get("preview"))
        out["verified"] = None if out["verified"] is None else bool(out["verified"])   # DB 는 0/1, 화면은 false 를 봄 (분석 전이면 None)
        out["events"] = [_public(e) for e in self._storage.calendar_events("0000-01-01", "9999-12-31", include_dismissed=False)
                         if e.get("message_id") == int(message_id)]
        return out

    def reanalyze(self, message_id: int) -> dict:
        """쪽지·메일 한 건을 지금 AI 설정으로 다시 분석 ('자세히' 가 없는 예전 분석 보강용).
        감시와 따로 새 연결(build_pipeline)로 돌려서, 감시 중인 AI 줄과 DB 연결을 같이 쓰지 않음."""
        from ..config import get_settings
        from ..pipeline import build_pipeline
        if not getattr(self, "_reanalyze_lock", None):
            self._reanalyze_lock = threading.Lock()
        if not self._reanalyze_lock.acquire(blocking=False):
            return {"ok": False, "error": "다른 분석이 진행 중입니다. 잠시 후 다시 눌러 주세요."}
        try:
            pipe = build_pipeline(get_settings(reload=True), notify_levels=())
            try:
                a = pipe.reanalyze(int(message_id))
            finally:
                pipe.storage.close()
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001  (AI 한도·로그인 등)
            return {"ok": False, "error": f"다시 분석하지 못했습니다: {e}"[:400]}
        finally:
            self._reanalyze_lock.release()
        host = self._host
        if host is not None and hasattr(host, "refresh"):
            host.refresh()
        return {"ok": True, "model": f"{a.provider}:{a.model}"}

    @_locked
    def set_done(self, message_id: int, done: bool = True) -> dict:
        return {"ok": self._storage.set_done(int(message_id), bool(done))}

    @_locked
    def set_done_many(self, message_ids, done: bool = True) -> dict:
        """[모두 처리 완료]: 화면에 보이던 소식 번호만 받음 (그 사이 새로 온 것은 안 건드림).
        changed = 실제로 바뀐 번호 → 화면의 [되돌리기]가 그것만 되돌림. 프로그램 안의 표시만 바뀌고 메신저·메일 서버는 그대로."""
        if not isinstance(message_ids, list) or len(message_ids) > 500 or not isinstance(done, bool) \
                or not all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 2 ** 63 for i in message_ids):
            return {"ok": False, "changed": [], "error": "처리할 소식 목록을 확인해 주세요."}
        changed = self._storage.set_done_many(message_ids, done)
        return {"ok": True, "changed": changed, "error": ""}

    # ---------- 오늘 할 일 순서 (능동 비서) ----------
    @staticmethod
    def _now() -> datetime:
        from ..notify_policy import SEOUL
        return datetime.now(SEOUL).replace(tzinfo=None)

    @_locked
    def today_plan(self) -> dict:
        """'오늘' 탭: 오늘 마지막 정리(완료·미룬 것은 뺌). 정리가 아직 없으면 지금 규칙으로 만든 미리보기."""
        from .. import today_plan as tp
        return tp.live_view(self._storage, self._now(), load_holidays())

    @_locked
    def today_plan_run(self) -> dict:
        """[다시 정리] — 지금 자료로 다시 정리해서 저장 (알림은 보내지 않음)"""
        from .. import today_plan as tp
        now = self._now()
        holidays = load_holidays()
        tp.run_plan(self._storage, now, "manual", holidays)
        return tp.live_view(self._storage, now, holidays)

    @staticmethod
    def _todo_kind(kind) -> str:
        if kind in ("event", "suggested"):
            return "event"
        if kind in ("todo", "message"):
            return "message"
        raise ValueError("할 일 종류를 확인해 주세요.")

    @_locked
    def todo_done(self, kind: str, ref_id: int) -> dict:
        """[완료]: 소식은 '처리 완료'(받은 소식 탭과 같음), 일정은 오늘 할 일에서만 뺌(달력엔 그대로)"""
        k = self._todo_kind(kind)
        if k == "message":
            return {"ok": self._storage.set_done(int(ref_id), True)}
        self._storage.set_todo("event", int(ref_id), "done")
        return {"ok": True}

    @_locked
    def todo_snooze(self, kind: str, ref_id: int) -> dict:
        """[내일로]: 다음 근무일(주말·공휴일 건너뜀)까지 오늘 할 일에서 숨김"""
        from .. import today_plan as tp
        until = tp.next_workday(self._now().date(), load_holidays()).isoformat()
        self._storage.set_todo(self._todo_kind(kind), int(ref_id), "snoozed", until)
        return {"ok": True, "until": until}

    @_locked
    def todo_undo(self, kind: str, ref_id: int) -> dict:
        """[되돌리기]: 완료·내일로를 취소"""
        k = self._todo_kind(kind)
        cleared = self._storage.clear_todo(k, int(ref_id))
        if k == "message":
            self._storage.set_done(int(ref_id), False)
            cleared = True
        return {"ok": cleared}

    def status(self) -> dict:
        r = self._runner
        st = dict(r.status) if r else {"messenger": "꺼짐", "mail": "꺼짐"}
        st["open_count"] = len(self.feed("open", limit=500))
        return st

    def open_settings(self) -> dict:
        """설정 창(AI 연결·모델·저장·메일·알림·학교 정보)을 띄움.
        캘린더 창 안에서 띄우면 저장하자마자 감시에 적용됨. 안 되면 따로 띄움(저장 뒤 '감시 다시 시작' 필요)."""
        if self._host is not None:
            try:
                from . import settings_window
                settings_window.open_window(self._prefs_path, on_saved=self._settings_saved,
                                            usage_fn=self._usage_summary, in_calendar=True)
                return {"ok": True, "inline": True}
            except Exception as e:  # noqa: BLE001
                log.warning("설정 창을 캘린더 안에서 띄우지 못해 따로 띄웁니다: %s", e)
        import subprocess
        subprocess.Popen(self_command("settings"), cwd=str(ROOT))
        return {"ok": True, "inline": False}

    def _settings_saved(self) -> dict:
        """설정 창에서 저장했을 때: 감시를 새 설정으로 다시 시작하고 화면을 다시 그림"""
        host = self._host
        if host is not None and hasattr(host, "settings_changed"):
            host.settings_changed()        # 화면이 설정에 딸린 상태를 다시 읽기
        self._note_notify(None, "settings", sync=False)   # 붙인 메모 창들이 글자 크기 설정을 다시 읽게
        hotkey_error = ""
        if host is not None and hasattr(host, "apply_hotkey"):
            try:
                # 단축키를 새 설정으로 다시 등록 (못 쓰는 조합이면 설정도 쓰던 조합으로 되돌려 적음)
                hotkey_error = str(host.apply_hotkey(revert_setting=True) or "")
            except Exception as e:  # noqa: BLE001
                log.warning("단축키를 다시 등록하지 못했습니다: %s", e)
        r = self.restart_watch()
        host = self._host
        if host is not None and hasattr(host, "refresh"):
            host.refresh()
        if hotkey_error:     # hotkey: 되돌려 적은 설정 값 — 설정 창이 고른 칸을 그것으로 되돌림
            kept = str(getattr(host, "_hotkey_setting", "") or "")
            r = {**(r or {}), "hotkey_error": hotkey_error, "hotkey": kept}
        return r

    @_locked
    def _usage_summary(self, since: str) -> list[dict]:
        return self._storage.usage_summary(since)

    def restart_watch(self) -> dict:
        """설정을 바꾼 뒤 쪽지·메일 감시를 새 설정으로 다시 시작"""
        from ..config import get_settings
        from ..runner import Runner
        old = self._runner
        on_change = old.on_change if old else getattr(self, "_watch_on_change", None)
        if not old and on_change is None:   # 감시 없이(--watch 없이) 켠 캘린더
            return {"ok": False}
        if old:
            old.stop()
        self._runner = None
        try:   # 처음 시작이 실패했던 경우(예: 로그인 전)에도 여기서 다시 켜짐
            self._runner = Runner(get_settings(reload=True), on_change=on_change).start()
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def fetch_unread(self) -> dict:
        """[밀린 쪽지 가져오기]: 메신저에서 안 읽은 쪽지를 하나씩 열어 원문을 모음 (진행은 status()["fetch"])"""
        if not self._runner:
            return {"ok": False, "error": "쪽지 감시가 꺼져 있어 가져올 수 없어요."}
        return self._runner.fetch_unread()

    def fetch_stop(self) -> dict:
        if self._runner:
            self._runner.fetch_stop()
        return {"ok": bool(self._runner)}

    def check_mail_now(self) -> dict:
        return {"ok": bool(self._runner and self._runner.check_mail_now())}

    # ---------- 앱 업데이트 ----------
    def _updater(self):
        """업데이터는 설치판에서만 필요하므로 필요할 때 불러온다."""
        from .. import updater
        return updater

    def update_check(self, force: bool = False) -> dict:
        """최신 설치판 정보를 확인한다. 네트워크 호출은 DB 잠금 밖에서 한다."""
        import time
        from ..config import get_settings

        settings = get_settings(reload=True)
        result = {
            "current": __version__,
            "available": False,
            "latest": __version__,
            "notes": "",
            "html_url": "",
            "error": "",
            "disabled": False,
        }
        if not settings.update_check and not force:
            result["disabled"] = True
            self._update_info = None
            return result

        cache = self._update_cache
        if cache and not force and time.time() - cache[0] < self._UPDATE_TTL:
            self._update_info = cache[2]
            return dict(cache[1])

        info = None
        updater = self._updater()
        try:
            info = updater.check_latest(settings.update_repo, __version__)
            if info is not None:
                result.update({
                    "available": True,
                    "latest": str(info.version),
                    "notes": str(info.notes or ""),
                    "html_url": str(info.html_url or ""),
                })
        except updater.UpdateError as e:
            result["error"] = str(e)

        self._update_info = info
        self._update_cache = (time.time(), dict(result), info)
        if result["available"] and not force:
            self._update_toast_once(settings, result["latest"])
        return result

    def _update_toast_once(self, settings, latest: str) -> bool:
        """새 버전마다 Windows 알림 한 번 (설치판에서만). 알림 꺼짐·방해금지면 지금은 안 보내고 다음 확인 때 다시 봄."""
        try:
            from .. import paths
            if not paths.FROZEN or self.get_prefs().get("update_notified") == latest:
                return False
            from datetime import datetime
            from ..notify_policy import SEOUL, NotifyPrefs, in_quiet
            prefs = NotifyPrefs.from_settings(settings)
            if not prefs.enabled or in_quiet(prefs, datetime.now(SEOUL)):
                return False
            from ..notifier import notify
            notify("프로그램 업데이트",
                   f"새 버전 v{str(latest).lstrip('v')} 이 있어요. 캘린더 ⚙ 메뉴의 '새 버전 설치하기'로 설치할 수 있어요.",
                   sound=prefs.sound)
            self.set_prefs({"update_notified": latest})
            return True
        except Exception:  # noqa: BLE001  (알림 실패가 업데이트 확인을 막지 않게)
            log.warning("업데이트 알림을 띄우지 못했습니다.", exc_info=True)
            return False

    def update_install(self) -> dict:
        """최신 설치 파일을 받고 설치를 시작한 뒤 캘린더를 안전하게 종료한다."""
        with self._update_install_lock:
            if self._update_installing:
                return {"ok": False, "error": "이미 업데이트 중입니다."}
            self._update_installing = True

        started = False
        try:
            info = self._update_info
            if info is None:
                self.update_check(force=True)
                info = self._update_info
            if info is None:
                return {"ok": False, "error": "새 버전이 없습니다."}

            from .. import paths
            if not paths.FROZEN:
                return {"ok": False, "error": "개발 모드(파이썬으로 실행)에서는 자동 설치하지 않습니다. 설치판에서 사용하세요."}

            updater = self._updater()
            try:
                installer = updater.download(info)
                # 감시 없이(캘린더만) 켠 경우 업데이트 뒤에도 같은 모드로 다시 켜지게
                watching = self._runner is not None or getattr(self, "_watch_on_change", None) is not None
                updater.launch_installer(installer, watch=watching)
            except updater.UpdateError as e:
                return {"ok": False, "error": str(e)}

            def quit_host():
                host = self._host
                if host and hasattr(host, "quit"):
                    host.quit()

            timer = threading.Timer(1.5, quit_host)
            timer.daemon = True
            timer.start()
            started = True
            return {"ok": True, "version": info.version}
        finally:
            if not started:
                with self._update_install_lock:
                    self._update_installing = False

    # ---------- AI 모델 (메뉴에서 바로 고르기) ----------
    _MODELS_TTL = 600   # 모델 목록은 10분 동안 다시 묻지 않음

    def models(self, refresh: bool = False) -> dict:
        """현재 분석 모델 + ChatGPT 구독으로 쓸 수 있는 모델 목록.
        {current: 'chatgpt_plan:slug', provider, model, options: [{slug, display_name}], error}"""
        import time
        from ..config import get_settings
        from ..llm.factory import parse_spec
        s = get_settings(reload=True)
        provider, model = parse_spec(s.analyze_model)
        out = {"current": s.analyze_model, "provider": provider, "model": model, "options": [], "error": ""}
        cache = getattr(self, "_models_cache", None)
        if cache and not refresh and time.time() - cache[0] < self._MODELS_TTL:
            out["options"] = cache[1]
            return out
        try:
            from ..llm.chatgpt_auth import ChatGPTSession
            from ..llm.chatgpt_plan_provider import list_models
            sess = ChatGPTSession()
            if not sess.is_logged_in():
                out["error"] = "ChatGPT 로그인이 필요합니다 (2_ChatGPT로그인)."
                return out
            out["options"] = list_models(sess)
            self._models_cache = (time.time(), out["options"])
        except Exception as e:  # noqa: BLE001
            out["error"] = f"모델 목록을 불러오지 못했습니다: {e}"
        return out

    def set_model(self, slug: str = "") -> dict:
        """분석 모델을 ChatGPT 구독의 slug 로 바꿈 (빈 값 = 자동). .env 저장 후 감시를 새 설정으로 다시 시작."""
        from ..config import save_env
        slug = str(slug or "").strip()
        if slug and not re.fullmatch(r"[A-Za-z0-9._\-]{1,80}", slug):
            return {"ok": False, "error": "모델 이름이 올바르지 않습니다."}
        spec = f"chatgpt_plan:{slug}" if slug else "chatgpt_plan"
        save_env({"AI_ANALYZE": spec})
        r = self.restart_watch()
        return {"ok": True, "spec": spec, "restarted": bool(r.get("ok"))}

    # ---------- 스티커 메모 ----------
    # 화면(캘린더)이 부르는 것은 notes_list · notes_reorder · note_create · note_update · note_delete · note_restore 뿐.
    # 꾸민 글(body_html)은 저장소가 안전한 꼴로 걸러서 저장함 (app/sticky_html.py). 화면은 돌려받은 것만 그림.
    # 바탕화면 메모 창(sticky_windows)은 _note_* 를 source="note:<번호>" 로 부름.
    # host 에 알릴 때는 잠금을 쥐지 않음 (창 작업을 기다리다 서로 멈추지 않게) — host 쪽도 바로 돌아옴.
    _NOTE_NOT_FOUND = "메모를 찾지 못했어요."

    def notes_list(self) -> dict:
        with self._lock:
            return {"ok": True, "notes": self._storage.list_sticky_notes()}

    def notes_reorder(self, ids: list) -> dict:
        """메모 탭 순서 바꾸기. ids = 위에서부터의 메모 번호. 바탕화면 창과는 상관없어 알리지 않음."""
        ids = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)][:2000] if isinstance(ids, list) else []
        with self._lock:
            ok = self._storage.reorder_sticky_notes(ids)
            return {"ok": bool(ok), "error": "" if ok else "순서를 바꾸지 못했어요.",
                    "notes": self._storage.list_sticky_notes()}

    def note_create(self, data: dict | None = None) -> dict:
        return self._note_create(data, "calendar")

    def note_update(self, note_id: int, changes: dict) -> dict:
        return self._note_update(note_id, changes, "calendar")

    def note_delete(self, note_id: int) -> dict:
        return self._note_delete(note_id, "calendar")

    def note_restore(self, note_id: int) -> dict:
        return self._note_restore(note_id, "calendar")

    def _note_fail(self) -> dict:
        return {"ok": False, "error": self._NOTE_NOT_FOUND, "note": None}

    def _note_notify(self, note_id, source: str, sync: bool = True) -> None:
        """sync: 바탕화면 창을 열거나 닫을 일이 있을 수 있는 변경(붙이기·떼기·붙인 채 만들기·지우기·되살리기).
        글·색만 바뀐 자동 저장은 False — 그때마다 창 목록을 다시 맞추지 않게."""
        host = self._host
        if host is None or not hasattr(host, "notes_changed"):
            return
        try:
            host.notes_changed(note_id, source, sync)
        except Exception as e:  # noqa: BLE001
            log.warning("스티커 메모가 바뀐 것을 창에 알리지 못했습니다: %s", e)

    @staticmethod
    def _note_defaults() -> dict:
        """설정 화면 '메모' 탭에서 고른 기본값 {color, size, font} (config 가 정해진 값만 돌려줌).
        설정 창을 따로 띄워 저장했을 수도 있어 그때그때 .env 의 그 세 줄만 다시 읽음(환경 변수 전체는 안 건드림).
        못 읽으면 원래 기본값."""
        try:
            from .. import config
            return config.sticky_defaults()
        except Exception as e:  # noqa: BLE001
            log.warning("스티커 메모 기본값을 읽지 못했습니다: %s", e)
            return {"color": "yellow", "size": "medium", "font": "medium"}

    def _note_get(self, note_id) -> dict | None:
        with self._lock:
            return self._storage.get_sticky_note(note_id)

    def _note_create(self, data, source: str, geometry=None) -> dict:
        data = data if isinstance(data, dict) else {}
        color = data.get("color")
        if not isinstance(color, str) or not color:     # 색을 안 정했으면 설정의 '새 메모 색'
            color = self._note_defaults()["color"]
        with self._lock:
            note = self._storage.add_sticky_note(
                title=str(data.get("title") or ""), body=str(data.get("body") or ""),
                color=color, pinned=bool(data.get("pinned")),
                body_html=data.get("body_html") if isinstance(data.get("body_html"), str) else None)
            if geometry:   # 바탕화면 메모 창의 '+': 그 창에서 조금 비킨 자리를 미리 적어 둠
                self._storage.set_sticky_note_geometry(note["id"], *geometry)
                note = self._storage.get_sticky_note(note["id"])
        self._note_notify(note["id"], source, bool(note["pinned"]))
        return {"ok": True, "error": "", "note": note}

    def _note_update(self, note_id, changes, source: str) -> dict:
        changes = changes if isinstance(changes, dict) else {}
        fields = {}
        for key in ("title", "body", "body_html", "color"):
            if isinstance(changes.get(key), str):
                fields[key] = changes[key]
        if isinstance(changes.get("pinned"), (bool, int)):
            fields["pinned"] = bool(changes["pinned"])
        # 메모 탭에서만 쓰는 모양 (접기·글 칸 높이): 글이 아니므로 고친 시각도 그대로
        layout = {}
        if isinstance(changes.get("folded"), bool):
            layout["folded"] = changes["folded"]
        height = changes.get("list_h")
        if isinstance(height, (int, float)) and not isinstance(height, bool) and math.isfinite(height):
            layout["list_h"] = int(height)
        with self._lock:
            old = self._storage.get_sticky_note(note_id)
            note = self._storage.update_sticky_note(note_id, **fields, **layout) if old else None
        if not note:
            return self._note_fail()
        if fields or not layout:   # 모양만 바꾼 것은 바탕화면 창에 알릴 일이 아님
            self._note_notify(note["id"], source, old["pinned"] != note["pinned"])
        return {"ok": True, "error": "", "note": note}

    def _note_delete(self, note_id, source: str) -> dict:
        with self._lock:
            note = self._storage.get_sticky_note(note_id)
            if note:
                self._storage.delete_sticky_note(note["id"])
        if not note:
            return self._note_fail()
        self._note_notify(note["id"], source)
        return {"ok": True, "error": "", "note": {**note, "pinned": False}}

    def _note_restore(self, note_id, source: str) -> dict:
        with self._lock:
            old = self._storage.get_sticky_note(note_id, include_deleted=True)
            note = self._storage.restore_sticky_note(note_id) if old else None
        if not note:
            return self._note_fail()
        self._note_notify(note["id"], source)
        return {"ok": True, "error": "", "note": note}

    def _note_geometry(self, note_id, x, y, w, h) -> bool:
        with self._lock:
            return self._storage.set_sticky_note_geometry(note_id, x, y, w, h)

    # ---------- 변경 ----------
    @_locked
    def add(self, data: dict) -> dict:
        d = _clean(data)
        eid = self._storage.add_calendar_event(**d, status="confirmed", origin="manual")
        return {"ok": True, "id": eid}

    @_locked
    def update(self, event_id: int, data: dict) -> dict:
        d = _clean(data, partial=True)
        return {"ok": self._storage.update_calendar_event(int(event_id), **d)}

    @_locked
    def delete(self, event_id: int) -> dict:
        return {"ok": self._storage.delete_calendar_event(int(event_id))}

    @_locked
    def confirm(self, event_id: int) -> dict:
        event_id = int(event_id)
        row = self._storage.conn.execute("SELECT dup_of, dup_kind FROM calendar_events WHERE id=?", (event_id,)).fetchone()
        if row and row["dup_kind"] == "cancel":
            return {"ok": False, "error": "취소 안내는 [일정 취소] 또는 [그대로 두기]로 골라 주세요."}
        if row and row["dup_of"] is not None:
            return self._storage.resolve_duplicate(event_id, "separate")
        return {"ok": self._storage.update_calendar_event(event_id, status="confirmed")}

    @_locked
    def resolve_duplicate(self, event_id: int, action: str) -> dict:
        return self._storage.resolve_duplicate(int(event_id), action)

    @_locked
    def restore_event(self, event_id: int, status: str = "confirmed") -> dict:
        return {"ok": self._storage.restore_event(int(event_id), str(status or ""))}

    @_locked
    def event_sources(self, event_id: int) -> list[dict]:
        return self._storage.event_sources(int(event_id))

    @_locked
    def dismiss(self, event_id: int) -> dict:
        return {"ok": self._storage.update_calendar_event(int(event_id), status="dismissed")}

    @_locked
    def confirm_all(self) -> dict:
        n = skipped = 0
        for e in self.suggestions():
            if e["dup_of"] is not None and self._storage.conn.execute(
                    "SELECT 1 FROM calendar_events WHERE id=?", (e["dup_of"],)).fetchone():
                skipped += 1
            elif self._storage.update_calendar_event(e["id"], status="confirmed"):
                n += 1
        return {"ok": True, "count": n, "skipped": skipped}

    # ---------- 다른 캘린더 파일에서 일정 가져오기 ----------
    _IMPORT_TYPES = ("일정 파일 (*.ics;*.xlsx;*.csv;*.tsv;*.txt)", "모든 파일 (*.*)")

    def import_pick(self) -> dict:
        """파일 고르기 창 → {path} (취소하면 빈 값)"""
        host = self._host
        window = getattr(host, "window", None) if host else None
        if window is None:
            return {"path": ""}
        try:
            import webview
            got = window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=self._IMPORT_TYPES)
        except Exception as e:  # noqa: BLE001
            return {"path": "", "error": f"파일 고르기 창을 열지 못했습니다: {e}"}
        return {"path": str(got[0]) if got else ""}

    def import_preview(self, path: str, mapping: dict | None = None) -> dict:
        """파일을 읽어 넣을 일정 목록을 미리 보여 줌 (아직 저장 안 함).
        mapping: {칸 종류: 몇 번째 칸} — 표 파일에서 어느 칸이 날짜·제목인지 바꿀 때"""
        import secrets
        from ..extensions.calendar_import import FIELD_LABELS, ImportError_, parse_file
        try:
            clean = {k: int(v) for k, v in (mapping or {}).items() if k in FIELD_LABELS and v not in (None, "", -1)}
            res = parse_file(path, clean or None)
        except ImportError_ as e:
            return {"ok": False, "error": str(e)}
        except (OSError, ValueError, TypeError) as e:
            return {"ok": False, "error": f"파일을 읽지 못했습니다: {e}"}
        events = res["events"]
        have = set()
        if events:
            with self._lock:
                have = self._storage.existing_event_keys(min(e["date"] for e in events),
                                                         max(e["date"] for e in events))
        seen, rows = set(), []
        for i, e in enumerate(events):
            key = (e["date"], e["title"], e["start_time"])
            rows.append({**e, "idx": i, "dup": key in have or key in seen})
            seen.add(key)
        token = secrets.token_hex(8)
        self._import_cache = {"token": token, "events": events, "name": res["name"]}
        return {"ok": True, "token": token, "name": res["name"], "kind": res["kind"], "events": rows,
                "total": len(rows), "dup_count": sum(r["dup"] for r in rows), "warnings": res["warnings"],
                "columns": res["columns"], "mapping": res["mapping"], "field_labels": FIELD_LABELS}

    def import_apply(self, token: str, indexes: list | None = None) -> dict:
        """미리 본 일정 중 고른 것(indexes, 비우면 전부)을 확정 일정으로 넣음"""
        import secrets
        cache = getattr(self, "_import_cache", None)
        if not cache or cache.get("token") != token:
            return {"ok": False, "error": "미리보기가 지나갔습니다. 파일을 다시 골라 주세요."}
        events = cache["events"]
        if indexes is not None:
            pick = sorted({int(i) for i in indexes if str(i).isdigit() and int(i) < len(events)})
            events = [events[i] for i in pick]
        if not events:
            return {"ok": False, "error": "넣을 일정을 하나 이상 고르세요."}
        batch = "imp-" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)
        with self._lock:
            added, skipped = self._storage.import_calendar_events(events, batch)
        self._import_cache = None
        if added:
            self.set_prefs({"last_import": {"batch": batch, "name": cache["name"], "count": added,
                                            "at": datetime.now().strftime("%Y-%m-%d %H:%M")}})
        host = self._host
        if host is not None and hasattr(host, "refresh"):
            host.refresh()
        return {"ok": True, "added": added, "skipped": skipped, "batch": batch if added else ""}

    def import_undo(self, batch: str = "") -> dict:
        """가져온 일정 묶음을 지움 (비우면 마지막으로 가져온 것)"""
        last = self.get_prefs().get("last_import") or {}
        batch = str(batch or last.get("batch") or "")
        if not batch:
            return {"ok": False, "error": "되돌릴 가져오기가 없습니다."}
        with self._lock:
            removed = self._storage.delete_import_batch(batch)
        if last.get("batch") == batch:
            self.set_prefs({"last_import": None})
        host = self._host
        if host is not None and hasattr(host, "refresh"):
            host.refresh()
        return {"ok": True, "removed": removed}

    # ---------- 창 조작 (host 가 있을 때만) ----------
    def win(self, action: str, *args):
        """화면에서 부르는 창 조작: move_by(dx,dy) / resize_by(dw,dh) / save_geometry / snap(preset) /
        next_monitor / hide / quit"""
        if not self._host:
            return {"ok": False}
        fn = getattr(self._host, action, None)
        if not callable(fn) or action.startswith("_"):
            return {"ok": False}
        return {"ok": True, "result": fn(*args)}

    @_locked
    def export_ics(self) -> dict:
        from ..extensions.ics_export import export_ics
        from ..models import Event
        t = date.today() - timedelta(days=30)
        evs = [Event(title=e["title"], date=e["date"], start_time=e["start_time"], end_time=e["end_time"],
                     location=e["location"], note=e["note"])
               for e in self._storage.calendar_events(t.isoformat(), "9999-12-31") if e["status"] == "confirmed"]
        path = self._prefs_path.parent / f"바탕화면캘린더_{datetime.now():%Y%m%d_%H%M}.ics"
        export_ics(evs, path)
        return {"ok": True, "path": str(path), "count": len(evs)}


def _public(e: dict) -> dict:
    keys = ("id", "title", "date", "start_time", "end_time", "location", "note", "status", "origin", "message_id",
            "memo_id", "dup_of", "dup_kind")
    out = {k: e.get(k) for k in keys}
    out["sender"] = e.get("msg_sender") or ""
    return out


def _clean(data: dict, partial: bool = False) -> dict:
    data = data or {}
    out = {}
    if "title" in data or not partial:
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("제목을 입력하세요.")
        out["title"] = title[:200]
    if "date" in data or not partial:
        d = str(data.get("date", "")).strip()
        if not DATE_RE.match(d):
            raise ValueError("날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).")
        datetime.strptime(d, "%Y-%m-%d")
        out["date"] = d
    for k in ("start_time", "end_time"):
        if k in data or not partial:
            t = str(data.get(k, "") or "").strip()
            if t and not TIME_RE.match(t):
                raise ValueError("시간 형식이 올바르지 않습니다 (HH:MM).")
            out[k] = t
    for k in ("location", "note"):
        if k in data or not partial:
            out[k] = str(data.get(k, "") or "").strip()[:2000]
    return out
