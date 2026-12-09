"""바탕화면 스티커 메모 창 (Windows) — 바탕화면에 붙인(pinned) 메모 하나가 작은 창 하나.

- 메모 자료는 Storage 의 sticky_notes 표, 읽고 쓰기는 CalendarAPI 의 _note_* 를 거침 (잠금·알림이 한 곳)
- 창은 캘린더와 같은 방식(테두리 없는 창을 모든 창의 맨 아래에)이고, 겹침 순서는 widget.Host._tick 이
  캘린더와 함께 맞춤 (메모가 늘 캘린더 바로 위)
- 끌어 옮기기·크기 바꾸기는 widget.WindowDrag 를 캘린더와 같이 씀. 놓을 때 위치·크기를 저장
- 사용자가 메모 창을 직접 닫으면(Alt+F4) 지우지 않고 '바탕화면에서 떼기'로 처리
- 위치·크기 계산은 Windows 없이 시험할 수 있게 순수 함수로 둠

창 주소: 캘린더·설정 창과 똑같이 sticky.html 경로만 넘김. 어느 메모인지는 화면이 api.get() 으로 읽음
(경로 뒤에 ?id= 를 붙이면 pywebview 가 파일 경로로 풀다가 못 여는 판이 있을 수 있어 쓰지 않음).
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from .widget import MINIMIZED_XY, WindowDrag, clamp_to_areas, keep_bar_on_screen

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
TITLE_PREFIX = "충북메신저AI_스티커메모_"

# 아래 크기는 모두 '논리 픽셀'(배율 100% 기준). 실제 픽셀 = 논리 × DPI/96
NOTE_W, NOTE_H = 240, 220
# 설정 화면 '메모' 탭의 '새 메모 크기' (config.STICKY_LEVELS). 이미 크기를 바꾼 메모는 그 크기 그대로
NOTE_SIZES = {"small": (200, 180), "medium": (NOTE_W, NOTE_H), "large": (320, 300)}
NOTE_MIN_W, NOTE_MIN_H = 180, 150
NOTE_BAR = 30               # 윗줄(끌어 옮기는 곳) 높이
NOTE_BAR_VISIBLE = 60       # 윗줄이 가로로 화면 안에 남아야 하는 길이
STEP_FIRST, STEP, STEP_COUNT = 24, 28, 8   # 기본 위치: 작업 영역 왼쪽 위에서 24 + k*28 (k 는 0~7 을 돎)
NEW_NOTE_SHIFT = 28         # 메모 창의 '+' 로 만든 새 메모는 그 창에서 이만큼 비킨 자리

# 색 이름 → (배경, 윗줄). calendar.html · sticky.html 의 색표와 같음
NOTE_COLORS = {
    "yellow": ("#FFF2AB", "#FFE66E"),
    "green": ("#CBF1C4", "#A9E2A0"),
    "pink": ("#FFCCE5", "#FFAFD6"),
    "purple": ("#E7CFFF", "#D6B4FC"),
    "blue": ("#CDE9FF", "#A8D8FF"),
    "gray": ("#E0E0E0", "#CFCFCF"),
}


# ───────────────────────── 순수 계산 ─────────────────────────
def window_title(note_id) -> str:
    return f"{TITLE_PREFIX}{int(note_id)}"


def background_color(color) -> str:
    return NOTE_COLORS.get(color, NOTE_COLORS["yellow"])[0]


def dpi_scale(dpi=96) -> float:
    """DPI → 배율 (96 → 1.0, 144 → 1.5). 이상한 값이면 1.0"""
    try:
        scale = float(dpi) / 96.0
    except (TypeError, ValueError):
        return 1.0
    return scale if 0.5 <= scale <= 5.0 else 1.0


def scaled(px, dpi=96) -> int:
    """논리 픽셀 → 실제 픽셀"""
    return int(round(px * dpi_scale(dpi)))


def default_size(dpi=96, size="medium") -> tuple[int, int]:
    """새 메모 창의 크기. size: small · medium · large (모르는 값이면 medium)"""
    w, h = NOTE_SIZES.get(size, NOTE_SIZES["medium"])
    return scaled(w, dpi), scaled(h, dpi)


def min_size(dpi=96) -> tuple[int, int]:
    return scaled(NOTE_MIN_W, dpi), scaled(NOTE_MIN_H, dpi)


def default_position(area, open_count=0, dpi=96) -> tuple[int, int]:
    """작업 영역 (x, y, w, h) 왼쪽 위에서 계단처럼 조금씩 비킨 자리. open_count = 이미 열려 있는 메모 창 수"""
    k = max(0, int(open_count)) % STEP_COUNT
    offset = scaled(STEP_FIRST + k * STEP, dpi)
    return int(area[0]) + offset, int(area[1]) + offset


def _int(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def saved_size(note, dpi=96):
    """저장된 크기 (w, h) 를 최소 크기 이상으로. 없으면 None"""
    w, h = _int((note or {}).get("w")), _int((note or {}).get("h"))
    if not w or not h or w <= 0 or h <= 0:
        return None
    min_w, min_h = min_size(dpi)
    return max(w, min_w), max(h, min_h)


def saved_geometry(note, areas, dpi=96):
    """저장된 위치·크기 (x, y, w, h). 저장된 적이 없거나 지금 모니터 구성에서 화면 밖이면 None"""
    size = saved_size(note, dpi)
    x, y = _int((note or {}).get("x")), _int((note or {}).get("y"))
    if size is None or x is None or y is None or x <= MINIMIZED_XY or y <= MINIMIZED_XY:
        return None
    return clamp_to_areas((x, y, size[0], size[1]), areas)


def note_geometry(note, areas, area_index=0, open_count=0, dpi=96, size="medium"):
    """메모 창을 놓을 자리 → ((x, y, w, h), 기본 위치인지).
    저장된 자리가 화면 안이면 그대로, 아니면 캘린더가 있는 모니터(area_index)의 기본 위치
    (크기는 저장된 게 있으면 그대로, 없으면 설정의 '새 메모 크기' size)."""
    geom = saved_geometry(note, areas, dpi)
    if geom is not None:
        return tuple(geom), False
    if not areas:
        areas = [(0, 0, 1920, 1040)]
    area = areas[min(max(int(area_index), 0), len(areas) - 1)]
    w, h = saved_size(note, dpi) or default_size(dpi, size)
    x, y = default_position(area, open_count, dpi)
    return (x, y, w, h), True


def beside_geometry(rect, areas, dpi=96, size="medium"):
    """rect(x, y, w, h) 창에서 조금 비킨 자리의 기본 크기 창 (윗줄은 화면 안에 남게)"""
    shift = scaled(NEW_NOTE_SHIFT, dpi)
    w, h = default_size(dpi, size)
    geom = (int(rect[0]) + shift, int(rect[1]) + shift, w, h)
    return tuple(keep_bar_on_screen(geom, areas, scaled(NOTE_BAR, dpi), scaled(NOTE_BAR_VISIBLE, dpi)))


# ───────────────────────── 메모 창 하나 ─────────────────────────
class StickyWindow(WindowDrag):
    """메모 창 하나의 끌기·크기 바꾸기·위치 저장. hwnd 가 0 이면(아직 못 찾았거나 닫는 중) 아무것도 하지 않음"""
    MIN_W, MIN_H = NOTE_MIN_W, NOTE_MIN_H
    _label = "스티커 메모 창"

    def __init__(self, manager, note_id, w32):
        self.manager = manager
        self.note_id = int(note_id)
        self.title = window_title(note_id)
        self.w32 = w32
        self.hwnd = 0
        self.window = None
        self.closing = False       # 우리가 닫는 중 (사용자가 닫은 것과 구별)
        self._init_drag()
        self._dpr = 1.0

    def _bar(self, dpr=None) -> int:
        return max(1, scaled(NOTE_BAR, 96 * self._scale(dpr)))

    def _bar_visible(self, dpr=None) -> int:
        return max(1, scaled(NOTE_BAR_VISIBLE, 96 * self._scale(dpr)))

    def _min_size(self, dpr=None) -> tuple[int, int]:
        return min_size(96 * self._scale(dpr))

    def _scale(self, dpr=None) -> float:
        try:
            scale = float(self._dpr if dpr is None else dpr)
        except (TypeError, ValueError):
            return 1.0
        return scale if 0.5 <= scale <= 5.0 else 1.0

    def _save(self):
        if not self.hwnd:
            return False
        r = self._normal_rect()
        if r is None:
            return False
        return bool(self.manager.api._note_geometry(self.note_id, *r))


# ───────────────────────── 메모 창 화면이 부르는 것 ─────────────────────────
class StickyWindowAPI:
    """sticky.html 의 js_api. 밑줄로 시작하지 않는 메서드만 화면에 보이므로 공개 메서드는 아래 일곱 개뿐:
    get · save · new_note · unpin · delete · show_in_calendar · win"""
    _WIN_ACTIONS = ("begin_drag", "drag_to", "resize_drag", "end_drag")

    def __init__(self, manager, note_id):
        self._manager = manager
        self._note_id = int(note_id)
        self._source = f"note:{int(note_id)}"

    def get(self) -> dict:
        api = self._manager.api
        note = api._note_get(self._note_id)
        if not note:
            return api._note_fail()
        return {"ok": True, "error": "", "note": note, "font": api._note_defaults()["font"]}   # font: 설정의 글자 크기

    def save(self, changes) -> dict:
        """제목·내용(글자만 body 또는 꾸민 글 body_html)·색만 받음 (붙이기·위치·메모 탭 모양은 다른 길로)"""
        changes = changes if isinstance(changes, dict) else {}
        picked = {k: changes[k] for k in ("title", "body", "body_html", "color") if k in changes}
        return self._manager.api._note_update(self._note_id, picked, self._source)

    def new_note(self) -> dict:
        return self._manager.new_note(near=self._note_id)

    def unpin(self) -> dict:
        return self._manager.api._note_update(self._note_id, {"pinned": False}, self._source)

    def delete(self) -> dict:
        return self._manager.api._note_delete(self._note_id, self._source)

    def show_in_calendar(self) -> dict:
        return {"ok": bool(self._manager.show_in_calendar(self._note_id))}

    def win(self, action, *args) -> dict:
        """창 끌기·크기 바꾸기 (캘린더의 api.win 과 같은 꼴). 허용: begin_drag · drag_to · resize_drag · end_drag"""
        win = self._manager.window_for(self._note_id)
        if win is None or action not in self._WIN_ACTIONS:
            return {"ok": False}
        return {"ok": True, "result": getattr(win, action)(*args)}


# ───────────────────────── 메모 창 모두 ─────────────────────────
class StickyManager:
    """붙인 메모와 열린 창을 맞춤. 창 만들기는 느리므로 sync 는 _sync_lock 으로 한 번에 하나만,
    열린 창 목록은 짧은 _lock 으로 지킴. (잠금 순서: _sync_lock → host → _lock → 창 → api, 거꾸로는 없음)

    w32 · window_factory 는 시험할 때 가짜를 넣는 자리."""
    FIND_TRIES, FIND_WAIT = 50, 0.1    # 만든 창의 핸들을 제목으로 찾기 (최대 5초)
    QUIT_WAIT = 3.0                    # 끝낼 때 열고 있는 창이 다 열리기를 기다리는 시간(초)

    def __init__(self, api, host, w32=None, window_factory=None):
        self.api = api
        self.host = host
        self.w32 = w32 if w32 is not None else host.w32
        self._factory = window_factory or _create_webview_window
        self._lock = threading.RLock()
        self._sync_lock = threading.Lock()
        self._windows: dict[int, StickyWindow] = {}     # 연 순서대로
        self._quitting = False

    # -- 붙인 메모 ↔ 창
    def sync(self, initial: bool = False) -> set:
        """붙인 메모마다 창이 하나씩 있게 맞춤 (떼거나 지운 메모의 창은 닫고, 새로 붙인 메모의 창은 엶).
        이번에 새로 연 메모 번호들을 돌려줌 (방금 연 창은 스스로 읽으니 '바뀜' 알림을 또 보낼 필요가 없음).
        initial: 프로그램을 켤 때 — 연 창을 바로 바탕화면 쪽(맨 아래)으로. 그 밖에는 사용자가 방금 붙인 것이라
        앞에 두고, 다른 창을 누르면 1초 점검이 내려 보냄."""
        opened = set()
        with self._sync_lock:
            if self._quitting:
                return opened
            notes = self.api.notes_list().get("notes") or []
            pinned = {int(n["id"]): n for n in notes if n.get("pinned")}
            with self._lock:
                open_ids = list(self._windows)
            for note_id in open_ids:
                if note_id not in pinned:
                    self._close(note_id)
            for note_id in sorted(pinned):
                if self._quitting:
                    break
                if note_id not in open_ids:
                    try:
                        if self._open(pinned[note_id], initial):
                            opened.add(note_id)
                    except Exception as e:  # noqa: BLE001
                        log.error("스티커 메모 창을 열지 못했습니다(%s): %s", note_id, e)
        return opened

    def _open(self, note: dict, initial: bool) -> bool:
        """창 하나를 엶. 열어서 자리까지 잡았으면 True.
        여는 도중 프로그램을 끝내거나(close_all) 창 핸들을 끝내 못 찾으면 만든 창을 도로 닫고 False."""
        note_id = int(note["id"])
        dpi = self._calendar_dpi()
        areas = self.w32.work_areas()
        with self._lock:
            count = len(self._windows)
        geom, is_default = note_geometry(note, areas, self._calendar_area(areas), count, dpi,
                                         self.api._note_defaults()["size"])
        win = StickyWindow(self, note_id, self.w32)
        win._dpr = dpi_scale(dpi)
        win.window = self._factory(win.title, StickyWindowAPI(self, note_id), note, geom, dpi)
        with self._lock:
            self._windows[note_id] = win
        self._watch_closed(win)
        hwnd = 0
        for _ in range(self.FIND_TRIES):
            if self._quitting:
                break
            hwnd = self.w32.find(win.title)
            if hwnd:
                break
            time.sleep(self.FIND_WAIT)
        if self._quitting:                 # 여는 사이에 끝내기가 시작됨 → 늦게 뜬 창이 혼자 남지 않게 닫음
            self._close(note_id, only=win)
            return False
        if not hwnd:                       # 못 다루는 창을 목록에 남겨 두지 않음 (다음에 맞출 때 다시 열어 봄)
            log.error("스티커 메모 창을 찾지 못했습니다: %s", win.title)
            self._close(note_id, only=win)
            return False
        self.w32.hide_from_taskbar(hwnd)
        with win._lock:
            win.hwnd = hwnd
            win._dpr = dpi_scale(self.w32.dpi_for_window(hwnd))
            self.w32.place(hwnd, *win._keep(geom, areas, win._dpr))
            if initial:
                self.w32.to_bottom(hwnd)
            if is_default:
                win._save()            # 다음에 켤 때도 같은 자리에
        return True

    @staticmethod
    def _spawn(fn, *args) -> None:
        """따로 도는 스레드에서 실행 (시험할 때는 그 자리에서 돌게 바꿔 끼움)"""
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _watch_closed(self, win: StickyWindow) -> None:
        # closed 신호를 알리는 스레드(화면 스레드일 수 있음)에서는 잠금을 잡지 않고 바로 돌아감:
        # 다른 스레드가 창 잠금을 쥔 채 창 옮기기(SetWindowPos)를 기다리는 중이면 서로 멈출 수 있음
        try:
            win.window.events.closed += lambda *_: self._spawn(self._on_closed, win)
        except Exception as e:  # noqa: BLE001  (가짜 창에는 events 가 없을 수 있음)
            log.debug("closed 이벤트를 걸지 못했습니다: %s", e)

    def _on_closed(self, win: StickyWindow) -> None:
        """창이 닫힘. 우리가 닫은 게 아니면(사용자가 Alt+F4 등으로 닫음) 메모는 남기고 바탕화면에서만 뗌.
        프로그램을 끝내는 중에 닫힌 것은 떼지 않음 (다음에 켜면 다시 나와야 함)."""
        with self._lock:
            mine = self._windows.get(win.note_id) is win
            if mine:
                del self._windows[win.note_id]
        with win._lock:
            win.hwnd = 0
        if mine and not win.closing and not self._quitting:
            self.api._note_update(win.note_id, {"pinned": False}, "window-closed")

    def _close(self, note_id: int, only: StickyWindow | None = None) -> None:
        """창을 닫고 목록에서 뺌. only 를 주면 목록에 있는 창이 그 창일 때만 빼고(그 사이 새 창이 열렸을 수 있음), 그 창을 닫음"""
        with self._lock:
            if only is None:
                win = self._windows.pop(note_id, None)
            else:
                win = only
                if self._windows.get(note_id) is only:
                    del self._windows[note_id]
        if win is None:
            return
        win.closing = True
        with win._lock:
            win.hwnd = 0
        try:
            win.window.destroy()
        except Exception as e:  # noqa: BLE001
            log.debug("스티커 메모 창 닫기: %s", e)

    def close_all(self) -> None:
        """프로그램을 끝낼 때: 붙임 상태(pinned)는 그대로 두고 창만 닫음.
        먼저 끝내는 중이라고 표시하고(이 뒤에 닫히는 창은 '떼기'로 치지 않음, 여는 중인 창은 스스로 닫음),
        창을 열고 있는 sync 가 있으면 잠깐 기다렸다가 닫음."""
        self._quitting = True
        got = self._sync_lock.acquire(timeout=self.QUIT_WAIT)
        try:
            with self._lock:
                ids = list(self._windows)
            for note_id in ids:
                self._close(note_id)
        finally:
            if got:
                self._sync_lock.release()

    def begin_quit(self) -> None:
        """끝내기 시작 표시만 (잠금 없이 바로 돌아옴). 캘린더 창이 닫히는 신호에서 부름"""
        self._quitting = True

    # -- 캘린더 창 기준 값
    def _calendar_dpi(self) -> int:
        try:
            hwnd = getattr(self.host, "hwnd", 0)
            return int(self.w32.dpi_for_window(hwnd)) if hwnd else 96
        except Exception:  # noqa: BLE001
            return 96

    def _calendar_area(self, areas) -> int:
        """캘린더가 있는 모니터 번호 (모르면 주 모니터)"""
        try:
            with self.host._lock:
                return int(self.host._current_monitor(areas)) if self.host.hwnd else 0
        except Exception:  # noqa: BLE001
            return 0

    # -- 조회
    def window_for(self, note_id):
        with self._lock:
            return self._windows.get(_int(note_id) or 0)

    def hwnds(self) -> list[int]:
        """열린 메모 창 핸들 (연 순서)"""
        with self._lock:
            return [w.hwnd for w in self._windows.values() if w.hwnd]

    def owns(self, hwnd) -> bool:
        return bool(hwnd) and hwnd in self.hwnds()

    # -- 1초 점검 (Host._tick 이 부름)
    def tick(self, fg=0) -> list[int]:
        """최소화·숨김을 되살리고 화면 밖이면 되돌린 뒤, 겹침 순서를 맞출 창 핸들을 돌려줌.
        입력을 받는 중(fg)이거나 끄는 중인 창은 빼고 돌려줌 (건드리면 안 됨)."""
        with self._lock:
            wins = list(self._windows.values())
        out = []
        for win in wins:
            with win._lock:
                hwnd = win.hwnd
                if not hwnd or win._drag_paused():
                    continue
                try:
                    win._restore_if_hidden()
                    win._fix_offscreen()
                except Exception as e:  # noqa: BLE001
                    log.debug("스티커 메모 창 점검: %s", e)
                    continue
                if hwnd != fg:
                    out.append(hwnd)
        return out

    # -- 알림·동작
    def notify(self, note_id=None, source: str = "", skip=()) -> None:
        """다른 쪽에서 메모가 바뀜 → 그 메모 창이 다시 읽게 함 (바꾼 창 자신에게는 알리지 않음).
        skip: 방금 연 창들의 메모 번호 — 스스로 읽는 중이고, 화면이 뜨기 전이라 알림이 오래 걸릴 수 있어 뺌"""
        with self._lock:
            wins = list(self._windows.values())
        target = _int(note_id)
        for win in wins:
            if (target is not None and win.note_id != target) or source == f"note:{win.note_id}" \
                    or win.note_id in skip:
                continue
            try:
                win.window.evaluate_js("window.stickyChanged && window.stickyChanged()")
            except Exception as e:  # noqa: BLE001
                log.debug("스티커 메모 창에 알리지 못했습니다: %s", e)

    def new_note(self, near=None) -> dict:
        """새 메모를 만들어 바로 바탕화면에 붙임. near(메모 번호)가 있으면 그 창에서 조금 비킨 자리에"""
        geometry = None
        win = self.window_for(near)
        if win is not None:
            with win._lock:
                rect = win._normal_rect() if win.hwnd else None
                scale = win._scale()
            if rect is not None:
                geometry = beside_geometry(rect, self.w32.work_areas(), 96 * scale,
                                           self.api._note_defaults()["size"])
        source = f"note:{win.note_id}" if win is not None else "tray"
        return self.api._note_create({"pinned": True}, source, geometry=geometry)

    def show_in_calendar(self, note_id) -> bool:
        """캘린더를 보이고 메모 탭에서 그 메모를 펼침"""
        self.host.show()
        return bool(self.host._eval(f"window.stickyOpenNote && window.stickyOpenNote({_int(note_id) or 0})"))


def _create_webview_window(title, js_api, note, geom, dpi):
    """pywebview 창 만들기. 크기는 논리 픽셀로 넘기고, 실제 픽셀 자리는 만든 뒤 Win32 로 다시 놓음.
    focus=True 여야 글자를 칠 수 있음 (False 면 입력을 못 받는 창이 됨)."""
    import webview

    scale = dpi_scale(dpi)
    x, y, w, h = geom
    return webview.create_window(
        title, url=str(HERE / "sticky.html"), js_api=js_api,
        width=max(NOTE_MIN_W, int(round(w / scale))), height=max(NOTE_MIN_H, int(round(h / scale))),
        x=int(x), y=int(y), min_size=(NOTE_MIN_W, NOTE_MIN_H),
        frameless=True, easy_drag=False, resizable=True, focus=True,
        background_color=background_color(note.get("color")),
    )
