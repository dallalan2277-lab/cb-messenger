"""바탕화면 캘린더 위젯 (Windows) — 테두리 없는 창을 항상 모든 창의 맨 아래에 붙여 둠.

- 보기에는 바탕화면의 일부처럼 보이고, 클릭·글자 입력은 보통 창처럼 됨
  (진짜 배경 속(WorkerW)에 넣으면 입력이 안 되므로 Rainmeter 의 '바탕화면에 붙이기'와 같은 방식을 씀)
- 작업 표시줄·Alt+Tab 에 나타나지 않음. 트레이 아이콘으로 보이기/숨기기/끝내기
- 기본 크기: 고른 모니터 작업 영역의 2/3 (오른쪽). 끌어서 옮기거나 가장자리로 크기를 바꾸면 기억함
- Win+D(바탕화면 보기)로 숨겨져도 다시 나타남
- 트레이 아이콘을 누르면(또는 '되돌리기') 잠깐 맨 앞으로 꺼내 보여 주고, 다른 창을 누르면 다시 바탕화면 쪽으로
- 위쪽 막대(창을 잡는 곳)는 늘 화면 안에 남게 함 — 화면 밖으로 나가 다시 잡을 수 없게 되는 일 막기
- --watch 와 함께 켜면 소통메신저 감시도 같이 돌리고, 새 일정이 생기면 바로 다시 그림
- 바탕화면에 붙인 스티커 메모 창(sticky_windows.py)도 여기서 같이 겹침 순서를 맞춤 (메모가 캘린더 바로 위)

필요: pip install pywebview pystray pillow  (requirements.txt 에 포함, Windows 11 은 WebView2 기본 내장)
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

from .api import CalendarAPI

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
TITLE = "충북메신저AI_바탕화면캘린더"
DESKTOP_CLASSES = ("Progman", "WorkerW")
_HOTKEY_APPLY_LOCK = threading.Lock()
SNAP = {  # (가로 비율, 세로 비율, 가로 위치)
    "right": (0.66, 1.0, "right"),
    "left": (0.66, 1.0, "left"),
    "center": (0.66, 1.0, "center"),
    "full": (1.0, 1.0, "left"),
}


# ───────────────────────── Win32 ─────────────────────────
class Win32:
    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.user32 = ctypes.windll.user32
        self.user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        self.user32.GetWindowLongPtrW.restype = ctypes.c_void_p

    @staticmethod
    def dpi_aware():
        """좌표를 실제 화면 픽셀로 맞춤 (배율 125%·150% 모니터에서도 크기가 맞게). 창 만들기 전에 한 번"""
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    def work_areas(self) -> list[tuple[int, int, int, int]]:
        """모니터별 작업 영역(작업 표시줄 제외) [(x, y, w, h)], 주 모니터가 먼저"""
        ct, wt = self.ct, self.wt

        class MONITORINFO(ct.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        out = []
        PROC = ct.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)

        def cb(hmon, hdc, rect, lp):
            mi = MONITORINFO()
            mi.cbSize = ct.sizeof(MONITORINFO)
            if self.user32.GetMonitorInfoW(hmon, ct.byref(mi)):
                r = mi.rcWork
                out.append(((mi.dwFlags & 1) == 0, (r.left, r.top, r.right - r.left, r.bottom - r.top)))
            return True

        self.user32.EnumDisplayMonitors(None, None, PROC(cb), 0)
        out.sort(key=lambda t: (t[0], t[1][0]))          # 주 모니터(flag=1) 먼저, 나머지는 왼쪽부터
        return [a for _, a in out] or [(0, 0, 1920, 1040)]

    def find(self, title: str) -> int:
        return int(self.user32.FindWindowW(None, title) or 0)

    def rect(self, hwnd) -> tuple[int, int, int, int]:
        r = self.wt.RECT()
        self.user32.GetWindowRect(hwnd, self.ct.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def place(self, hwnd, x, y, w, h):
        SWP_NOZORDER, SWP_NOACTIVATE = 0x4, 0x10
        self.user32.SetWindowPos(hwnd, None, int(x), int(y), int(w), int(h), SWP_NOZORDER | SWP_NOACTIVATE)

    def to_bottom(self, hwnd):
        self.user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)   # HWND_BOTTOM, NOSIZE|NOMOVE|NOACTIVATE

    def to_top_noactivate(self, hwnd):
        self.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)   # HWND_TOP

    def to_behind(self, hwnd, front):
        """hwnd 를 front 창 바로 뒤에 둠 (front 는 건드리지 않음)"""
        self.user32.SetWindowPos(hwnd, int(front), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def hide_from_taskbar(self, hwnd):
        GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x80, 0x40000
        st = int(self.user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) or 0)
        self.user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (st | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)

    def set_alpha(self, hwnd, alpha: float):
        """창 전체 투명도 (0.3~1). WebView2 창은 '배경만 투명'이 Windows 에서 안 돼서(뒤에 회색 바탕이 비침)
        창 전체를 겹침 창(WS_EX_LAYERED)으로 만들어 바탕화면이 비쳐 보이게 함 — 글자도 같이 옅어짐."""
        GWL_EXSTYLE, WS_EX_LAYERED, LWA_ALPHA = -20, 0x80000, 0x2
        a = max(0.3, min(1.0, float(alpha)))
        st = int(self.user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) or 0)
        if not st & WS_EX_LAYERED:
            self.user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, st | WS_EX_LAYERED)
        return bool(self.user32.SetLayeredWindowAttributes(hwnd, 0, int(round(a * 255)), LWA_ALPHA))

    def foreground_class(self) -> tuple[int, str]:
        h = self.user32.GetForegroundWindow()
        buf = self.ct.create_unicode_buffer(64)
        self.user32.GetClassNameW(h, buf, 64)
        return int(h or 0), buf.value

    def is_minimized(self, hwnd) -> bool:
        return bool(self.user32.IsIconic(hwnd))

    def restore_noactivate(self, hwnd):
        self.user32.ShowWindow(hwnd, 4)   # SW_SHOWNOACTIVATE

    def is_visible(self, hwnd) -> bool:
        return bool(self.user32.IsWindowVisible(hwnd))

    def dpi_for_window(self, hwnd) -> int:
        """창이 놓인 모니터의 DPI (100% = 96). 못 읽으면 96"""
        try:
            return int(self.user32.GetDpiForWindow(hwnd) or 0) or 96
        except Exception:  # noqa: BLE001  (옛 Windows 에는 이 함수가 없음)
            return 96

    def is_window(self, hwnd) -> bool:
        return bool(hwnd) and bool(self.user32.IsWindow(hwnd))

    def set_foreground(self, hwnd) -> bool:
        """다른 창에 입력을 넘겨 봄 (단축키로 캘린더를 내릴 때). Windows 가 막을 수 있으니 결과는 호출한 쪽이 확인"""
        return bool(self.user32.SetForegroundWindow(hwnd))

    def activate(self, hwnd) -> bool:
        """맨 앞으로 올리고 입력을 받게 해 봄. Windows 가 막으면(다른 프로그램이 앞에 있을 때) 억지로 하지 않음
        — 그때는 Host 가 잠깐(PEEK_SEC) 앞에 보여 두고, 사용자가 캘린더를 누르면 그대로 쓸 수 있음.
        (다른 프로그램 입력에 끼어드는 AttachThreadInput 은 그 프로그램이 멈추면 같이 멈출 수 있어 쓰지 않음)"""
        self.to_top_noactivate(hwnd)
        return bool(self.user32.SetForegroundWindow(hwnd))


def initial_geometry(area, fraction=0.66, anchor="right", margin=12):
    """작업 영역 (x, y, w, h) 안에서 기본 위치·크기"""
    x, y, w, h = area
    ww = int(w * fraction) - margin * 2 if fraction < 1 else w - margin * 2
    hh = h - margin * 2
    if anchor == "left":
        xx = x + margin
    elif anchor == "center":
        xx = x + (w - ww) // 2
    else:
        xx = x + w - ww - margin
    return xx, y + margin, max(ww, 480), max(hh, 360)


BAR_PX = 60          # 위쪽 막대(창을 잡는 곳) 높이: 화면 40px × 배율 150% 까지 넉넉히 (배율을 알면 bar_px)
BAR_VISIBLE = 120    # 막대 가로로 최소 이만큼은 화면 안에
MINIMIZED_XY = -30000  # 최소화된 창의 좌표는 (-32000, -32000) — 저장·보정하면 안 됨


def bar_px(dpr=None) -> int:
    """위쪽 막대 높이(화면 40px + 여유)를 실제 픽셀로"""
    try:
        return max(BAR_PX, int(round(44 * float(dpr))))
    except (TypeError, ValueError):
        return BAR_PX


def bar_area_index(geom, areas, bar=BAR_PX) -> int:
    """위쪽 막대가 가장 많이 걸친 모니터 (안 걸치면 막대 가운데에서 가장 가까운 모니터)"""
    x, y, w, _ = geom
    best, best_overlap = 0, 0
    for i, (ax, ay, aw, ah) in enumerate(areas):
        ov = max(0, min(x + w, ax + aw) - max(x, ax)) * max(0, min(y + bar, ay + ah) - max(y, ay))
        if ov > best_overlap:
            best, best_overlap = i, ov
    if best_overlap:
        return best
    px, py = x + w // 2, y + bar // 2

    def dist(i):
        ax, ay, aw, ah = areas[i]
        dx = max(ax - px, 0, px - (ax + aw - 1))
        dy = max(ay - py, 0, py - (ay + ah - 1))
        return dx * dx + dy * dy

    return min(range(len(areas)), key=dist)


def keep_bar_on_screen(geom, areas, bar=BAR_PX, visible=BAR_VISIBLE):
    """창을 다시 잡을 수 있게 위쪽 막대를 모니터 작업 영역 안으로 (크기는 그대로).
    위로는 작업 영역 맨 위보다 못 올라가고, 아래로는 막대가 보일 만큼만, 좌우로는 막대가 visible 만큼 남게."""
    x, y, w, h = (int(round(v)) for v in geom)
    if not areas:
        return x, y, w, h
    vis = min(visible, w)
    ax, ay, aw, ah = areas[bar_area_index((x, y, w, h), areas, bar)]
    ny = min(max(y, ay), ay + max(ah - bar, 0))
    nx = min(max(x, ax - w + vis), ax + aw - vis)
    return nx, ny, w, h


def clamp_to_areas(geom, areas, min_visible=80):
    """저장된 위치가 지금 모니터 구성 밖이면(모니터 하나 뺐을 때 등) None"""
    x, y, w, h = geom
    for ax, ay, aw, ah in areas:
        if x + w - min_visible > ax and x + min_visible < ax + aw and y + min_visible > ay - 40 and y < ay + ah - min_visible:
            return geom
    return None


# ───────────────────────── 창 하나의 끌기·크기 바꾸기 ─────────────────────────
class WindowDrag:
    """창 하나를 끌어 옮기고 크기를 바꾸는 부분. 캘린더(Host)와 스티커 메모 창(sticky_windows.StickyWindow)이 같이 씀.
    쓰는 쪽이 self.w32 · self.hwnd 를 채우고 _init_drag() 를 부른다. 창 위치·끌기 상태는 _lock 안에서만 바꿈.

    화면(JS)과의 약속: begin_drag(dpr, seq) → 끌기 번호, drag_to(dx, dy, 번호, n) / resize_drag(방향, dx, dy, 번호, n),
    end_drag(번호). dx·dy 는 시작점에서 움직인 거리(화면 px), n 은 이동 순번(늦게 온 옛 이동 거르기)."""
    MIN_W, MIN_H = 480, 360
    STALE_DRAG_SEC = 10.0   # 끌기 신호가 이만큼 끊기면(놓은 신호를 놓친 경우) 자동 점검을 다시 시작
    _label = "창"

    def _init_drag(self):
        self._lock = threading.RLock()
        self._drag = None          # (시작 위치, 배율) — 끌기 번호가 맞을 때만 씀
        self._drag_id = 0
        self._begin_seq = 0.0      # 화면이 보낸 마지막 시작 순번
        self._move_n = -1          # 이번 끌기에서 마지막으로 적용한 이동 순번
        self._dragging = False     # True 동안 1초 점검이 창을 건드리지 않음
        self._drag_ts = 0.0
        self._dpr = 1.5

    # -- 창마다 다른 값 (실제 픽셀)
    def _bar(self, dpr=None) -> int:
        """위쪽 막대(창을 잡는 곳) 높이"""
        return bar_px(dpr)

    def _bar_visible(self, dpr=None) -> int:
        """막대 가로로 화면 안에 남길 길이"""
        return BAR_VISIBLE

    def _min_size(self, dpr=None) -> tuple[int, int]:
        return self.MIN_W, self.MIN_H

    def _save(self):
        """지금 위치·크기를 저장 (쓰는 쪽에서 정함)"""
        return False

    def _keep(self, geom, areas, dpr=None):
        return keep_bar_on_screen(geom, areas, self._bar(dpr), self._bar_visible(dpr))

    def _restore_if_hidden(self):
        if self.w32.is_minimized(self.hwnd) or not self.w32.is_visible(self.hwnd):
            self.w32.restore_noactivate(self.hwnd)

    def _normal_rect(self):
        """최소화 중이면 None (그때 좌표 (-32000,-32000) 은 저장·보정하면 안 됨)"""
        if self.w32.is_minimized(self.hwnd):
            return None
        r = tuple(self.w32.rect(self.hwnd))
        return None if r[0] <= MINIMIZED_XY or r[1] <= MINIMIZED_XY else r

    def _fix_offscreen(self):
        """절전·해상도 변경·끌기 실수로 위쪽 막대가 화면 밖에 있으면 안으로 되돌림"""
        cur = self._normal_rect()
        if cur is None:
            return
        fixed = self._keep(cur, self.w32.work_areas(), self._dpr)
        if tuple(fixed) != cur:
            log.info("%s이 화면 밖에 있어 되돌립니다: %s → %s", self._label, cur, fixed)
            self.w32.place(self.hwnd, *fixed)
            self._save()

    def _drag_paused(self) -> bool:
        """끄는 중이면 True (자동 점검이 창을 건드리면 안 됨). 끌기 신호가 오래 끊겼으면 풀고 False"""
        if not self._dragging:
            return False
        if time.monotonic() - self._drag_ts < self.STALE_DRAG_SEC:
            return True
        log.info("끌기 신호가 끊겨 자동 점검을 다시 시작합니다.")
        self._dragging = False             # _drag 는 남겨 둠: 버튼을 누른 채 멈췄던 거면 다음 이동에서 이어짐
        return False

    def begin_drag(self, dpr=1.0, seq=None):
        """끌기 시작. 끌기 번호를 돌려줌 — 화면은 이 번호를 drag_to·resize_drag·end_drag 에 넘김 (늦게 온 지난 요청 거르기).
        seq: 화면이 붙이는 시작 순번(늘어나기만 함). 새 끌기보다 늦게 도착한 지난 시작은 무시"""
        with self._lock:
            if not self.hwnd:
                return 0
            if seq is not None:
                try:
                    seq = float(seq)
                except (TypeError, ValueError):
                    seq = None
            if seq is not None:
                if seq <= self._begin_seq:
                    return 0
                self._begin_seq = seq
            rect = self._normal_rect()
            if rect is None:
                return 0
            try:
                self._dpr = float(dpr or 1.0)
            except (TypeError, ValueError):
                self._dpr = 1.0
            self._drag_id += 1
            self._dragging = True
            self._drag_ts = time.monotonic()
            self._drag = (rect, self._dpr)
            self._move_n = -1
            return self._drag_id

    def _current_drag(self, token, n=None):
        """맞는 끌기 번호면 (시작 위치, 배율, 지금 모니터 배치). 같은 끌기 안에서 늦게 온 옛 이동(n 이 작음)은 None"""
        if not self._drag or (token is not None and token != self._drag_id):
            return None
        if n is not None:
            if n <= self._move_n:
                return None
            self._move_n = n
        self._dragging = True
        self._drag_ts = time.monotonic()
        rect, s = self._drag
        return rect, s, self.w32.work_areas()   # 끄는 중 모니터를 빼도 지금 배치 기준으로

    def drag_to(self, dx, dy, token=None, n=None):
        with self._lock:
            d = self._current_drag(token, n)
            if not d:
                return False
            (x, y, w, h), s, areas = d
            self.w32.place(self.hwnd, *self._keep((x + dx * s, y + dy * s, w, h), areas, s))
            return True

    def resize_drag(self, direction, dx, dy, token=None, n=None):
        with self._lock:
            d = self._current_drag(token, n)
            if not d:
                return False
            (x, y, w, h), s, areas = d
            dx, dy = dx * s, dy * s
            min_w, min_h = self._min_size(s)
            nx, ny, nw, nh = x, y, w, h
            direction = str(direction or "")
            if "e" in direction:
                nw = max(min_w, w + dx)
            if "s" in direction:
                nh = max(min_h, h + dy)
            if "w" in direction:
                nw = max(min_w, w - dx)
                nx = x + (w - nw)
            self.w32.place(self.hwnd, *self._keep((nx, ny, nw, nh), areas, s))
            return True

    def end_drag(self, token=None):
        with self._lock:
            if not self._drag or (token is not None and token != self._drag_id):
                return False          # 이미 끝난 끌기·지난 끌기의 늦은 신호 → 위치를 다시 저장하지 않음
            self._dragging = False
            self._drag = None
            self._save()              # 맨 아래로 보내기는 1초 점검이 함 (쓰는 중인 창은 그대로 둠)
            return True


# ───────────────────────── 창 조작 (화면 JS 가 api.win(...) 으로 부름) ─────────────────────────
class Host(WindowDrag):
    """캘린더 창 조작 + 스티커 메모 창과의 겹침 순서.
    트레이 스레드·화면(js_api) 스레드·1초 점검 스레드가 함께 부르므로 창 위치·끌기 상태는 _lock 안에서만 바꿈"""
    PEEK_SEC = 5.0          # 트레이로 꺼냈는데 입력을 못 받았을 때 앞에 보여 두는 시간
    SHELL_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                     "TopLevelWindowForOverflowXamlIsland", "Xaml_WindowedPopupClass")
    _label = "캘린더 창"
    _sticky = None          # sticky_windows.StickyManager (run 에서 붙임). 테스트 때는 None
    _hotkey = None          # hotkey.HotkeyListener (run 에서 붙임). 테스트 때는 None
    _hotkey_retry = None    # (다시 등록해 볼 시각, 그다음 간격 초). 켜 두라는 설정인데 등록하지 못한 동안만
    HOTKEY_RETRY = (2.0, 30.0)   # 다시 해 보는 간격: 처음, 가장 길게 (실패할 때마다 두 배)
    _hotkey_setting = None  # 마지막으로 등록해 본 설정 값 (등록에 실패했어도). 설정이 '이번에 바뀌었는지' 가리는 기준
    _last_other = 0         # 마지막으로 앞에 있던 '다른 프로그램' 창 — 단축키로 내릴 때 입력을 돌려줄 곳

    def __init__(self, api: CalendarAPI):
        self.api = api
        self.w32 = Win32()
        self.hwnd = 0
        self.window = None
        self._init_state()

    def _init_state(self):
        self._init_drag()
        self._peek_until = 0.0
        self._note_peek_until = 0.0    # '스티커 메모 모두 앞으로' 로 꺼낸 메모 창을 앞에 보여 두는 끝 시각
        self._note_peek_from = None
        self._note_peek_hold = False   # 꺼낸 뒤 메모 창을 쓰는 중 → 다른 창을 누를 때까지 그대로
        self.visible = True

    # -- 시작 시 배치
    def setup(self):
        for _ in range(50):
            self.hwnd = self.w32.find(TITLE)
            if self.hwnd:
                break
            time.sleep(0.1)
        if not self.hwnd:
            log.error("캘린더 창을 찾지 못했습니다.")
            return
        self.w32.hide_from_taskbar(self.hwnd)
        p = self.api.get_prefs()
        areas = self.w32.work_areas()
        geom = None
        if p.get("w") and p.get("h") and p.get("x") is not None and p.get("y") is not None \
                and int(p["x"]) > MINIMIZED_XY and int(p["y"]) > MINIMIZED_XY:
            geom = clamp_to_areas((p["x"], p["y"], p["w"], p["h"]), areas)
        if geom is None:
            mon = min(int(p.get("monitor", 0)), len(areas) - 1)
            geom = initial_geometry(areas[mon], p.get("fraction", 0.66), p.get("anchor", "right"))
        self.w32.place(self.hwnd, *self._keep(geom, areas, self._dpr))
        self.set_opacity(p.get("opacity", 0.92))
        self.w32.to_bottom(self.hwnd)
        threading.Thread(target=self._keep_on_desktop, daemon=True).start()

    def _keep_on_desktop(self):
        """1초마다 _tick"""
        while True:
            time.sleep(1.0)
            try:
                self._tick()
            except Exception as e:  # noqa: BLE001
                log.debug("keep_on_desktop: %s", e)
            try:
                self._retry_hotkey()
            except Exception as e:  # noqa: BLE001
                log.debug("retry_hotkey: %s", e)

    def _tick(self):
        """최소화되면 되살리고, 화면 밖이면 되돌리고, 바탕화면을 보는 중·트레이로 꺼낸 직후면 위로, 아니면 맨 아래로.
        스티커 메모 창은 늘 캘린더 바로 위: 내릴 때는 메모 먼저 → 캘린더, 올릴 때는 캘린더 먼저 → 메모.
        메모끼리는 올리든 내리든 같은 순서(나중에 연 것이 위). 입력을 받는 중인 창(캘린더든 메모든)은 건드리지 않음."""
        mgr = self._sticky
        with self._lock:
            shown = bool(self.hwnd) and self.visible
            cal = shown and not self._drag_paused()    # 끄는 중인 캘린더는 건드리지 않음 (메모 순서는 그대로 맞춤)
            if not cal and mgr is None:
                return
            if cal:
                self._restore_if_hidden()
                self._fix_offscreen()
            fg, cls = self.w32.foreground_class()
            self._note_other(fg, cls)
            notes = mgr.tick(fg) if mgr is not None else []   # 입력을 받는 중·끄는 중인 메모 창은 빠져 있음
            now = time.monotonic()
            on_desktop = cls in DESKTOP_CLASSES
            cal_z = ""                         # "top" | "bottom" | ""(그대로 둠)
            if cal:
                if fg == self.hwnd:
                    self._peek_until = 0.0     # 캘린더를 쓰는 중 → 다른 창을 누를 때까지 그대로
                else:
                    peeking = now < self._peek_until
                    if peeking and cls not in self.SHELL_CLASSES:
                        # 트레이 팝업이 닫히고 처음 앞에 온 창을 기준으로 삼고, 그 뒤 다른 창으로 바뀌면(사용자가 누름) 끝냄
                        if self._peek_from is None:
                            self._peek_from = fg
                        elif fg != self._peek_from:
                            peeking = False
                    if on_desktop or peeking:
                        cal_z = "top"          # Win+D / 바탕화면 클릭 / 트레이로 막 꺼냄 → 보이게
                    else:
                        self._peek_until = 0.0   # 다른 창을 눌렀거나 시간이 지남 → 다시 바탕화면 쪽으로
                        cal_z = "bottom"
            if cal_z == "top":
                self.w32.to_top_noactivate(self.hwnd)
            if mgr is not None:
                # 캘린더가 앞에 있으면(쓰는 중·끄는 중 포함) 메모도 그 위에 보이게 — 아니면 캘린더 뒤에 가려짐
                fg_note = mgr.owns(fg)
                up = on_desktop or cal_z == "top" or (shown and fg == self.hwnd)
                up = self._notes_peeking(fg, cls, fg_note, now) or up
                if up and fg_note:
                    for h in notes:                    # 쓰는 중인 메모는 맨 위 그대로, 나머지는 그 바로 뒤에
                        self.w32.to_behind(h, fg)
                elif up:
                    for h in notes:
                        self.w32.to_top_noactivate(h)
                else:
                    for h in reversed(notes):          # 거꾸로 내려야 올릴 때와 같은 순서가 됨
                        self.w32.to_bottom(h)
            if cal_z == "bottom":
                self.w32.to_bottom(self.hwnd)

    def _notes_peeking(self, fg, cls, fg_is_note: bool, now: float) -> bool:
        """'스티커 메모 모두 앞으로' 로 꺼낸 상태인지. 캘린더 꺼내기(peek)와 같은 규칙:
        메모 창을 쓰는 동안은 그대로, 다른 창을 누르거나(입력을 못 받았으면) PEEK_SEC 가 지나면 끝"""
        if fg_is_note:
            if self._note_peek_hold or now < self._note_peek_until:
                self._note_peek_hold, self._note_peek_until = True, 0.0
            return self._note_peek_hold
        if self._note_peek_hold:
            self._note_peek_hold = False       # 메모를 쓰다가 다른 창을 누름
            return False
        peeking = now < self._note_peek_until
        if peeking and cls not in self.SHELL_CLASSES:
            if self._note_peek_from is None:
                self._note_peek_from = fg
            elif fg != self._note_peek_from:
                peeking = False
        if not peeking:
            self._note_peek_until = 0.0
        return peeking

    def peek(self):
        """잠깐 맨 앞으로 꺼냄 (트레이 클릭·되돌리기). 캘린더를 누르면 계속 쓰고, 다른 창을 누르면 다시 바탕화면 쪽으로"""
        with self._lock:
            if not self.hwnd:
                return False
            if not self.visible:
                self.visible = True
                if self.window:
                    self.window.show()
            self._restore_if_hidden()
            fg, cls = self.w32.foreground_class()
            self._peek_from = None if cls in self.SHELL_CLASSES else fg   # 트레이 팝업은 곧 닫히므로 기준 아님
            self._peek_until = time.monotonic() + self.PEEK_SEC
            try:
                ok = self.w32.activate(self.hwnd)
            except Exception as e:  # noqa: BLE001
                log.debug("peek: %s", e)
                ok = False
            if ok and self.w32.foreground_class()[0] == self.hwnd:
                self._peek_until = 0.0   # 입력을 받는 앞 창이 됨 → 다른 창을 누르면 바로 뒤로 (_tick)
            # (Windows 가 됐다고 했지만 아직 앞 창이 아니면 PEEK_SEC 동안 앞에 둠 — 바로 다음 점검에서 다시 묻히지 않게)
            return ok

    _peek_from = None

    # -- 단축키 (hotkey.py): 누르면 꺼내고, 나와 있을 때 다시 누르면 내림
    def _note_other(self, fg, cls):
        """앞에 있는 창이 다른 프로그램이면 기억해 둠 (캘린더·메모 창·바탕화면·작업 표시줄은 아님)"""
        mgr = self._sticky
        if fg and fg != self.hwnd and cls not in DESKTOP_CLASSES and cls not in self.SHELL_CLASSES \
                and not (mgr is not None and mgr.owns(fg)):
            self._last_other = fg

    def _give_focus_back(self) -> bool:
        """캘린더를 쓰기 전에 앞에 있던 프로그램에 입력을 돌려줌. 실제로 넘어갔을 때만 True
        (그 창이 닫혔거나 작게 접혔거나 Windows 가 막으면 False — 그때는 캘린더를 내리지 않음)"""
        prev = self._last_other
        try:
            if not prev or not self.w32.is_window(prev) or not self.w32.is_visible(prev) \
                    or self.w32.is_minimized(prev):
                self._last_other = 0
                return False
            moved = self.w32.set_foreground(prev)
            return bool(moved) and self.w32.foreground_class()[0] != self.hwnd
        except Exception as e:  # noqa: BLE001
            log.debug("give_focus_back: %s", e)
            return False

    def toggle(self) -> str:
        """단축키를 눌렀을 때: 캘린더가 앞에 나와 있으면 내리고, 아니면 꺼냄 (트레이 아이콘 클릭과 같은 꺼내기).
        돌려주는 값: "up"(꺼냄) · "down"(내림) · ""(그대로 둠 — 끄는 중이거나, 캘린더를 쓰는 중인데 입력을 넘길 창이 없음).
        쓰는 중인 캘린더를 내릴 때는 먼저 앞의 프로그램에 입력을 돌려줌: 안 그러면 가려진 캘린더에 글자가 들어감."""
        with self._lock:
            if not self.hwnd or self._drag_paused():
                return ""
            fg, cls = self.w32.foreground_class()
            self._note_other(fg, cls)
            using = self.visible and fg == self.hwnd
            if using or (self.visible and time.monotonic() < self._peek_until):
                if using and not self._give_focus_back():
                    return ""
                self._peek_until = 0.0
                result = "down"
            else:
                self.peek()
                result = "up"
            try:
                self._tick()    # 메모 창까지 겹침 순서를 바로 맞춤 (1초 점검을 기다리지 않게). 잠금은 같은 스레드라 다시 잡힘
            except Exception as e:  # noqa: BLE001
                log.debug("toggle: %s", e)
            return result

    def apply_hotkey(self, revert_setting: bool = False) -> str:
        """설정의 단축키를 (다시) 등록. 못 쓰면 사용자에게 보일 이유 한 줄, 됐거나 안 쓰는 설정이면 빈 글.
        새 조합을 등록하지 못하면 쓰던 조합을 그대로 살려 둠.
        revert_setting: 설정 창에서 방금 바꾼 경우 — 못 쓴 조합이 설정에 남지 않게 바꾸기 전 값으로 되돌려 적음
        (안 그러면 다음에 켤 때 그 조합을 또 못 써서 단축키가 꺼진 채가 됨). 켤 때는 설정을 건드리지 않음.
        설정 값이 그대로인데 여전히 못 쓰는 경우(켤 때 이미 실패한 조합을 다른 탭만 고쳐 다시 저장)는 한 번 더
        등록해 보기만 하고 조용히 넘어감 — 사용자가 바꾸지 않은 설정을 꺼짐으로 고쳐 적지 않음."""
        listener = self._hotkey
        if listener is None:
            return ""
        from .. import config
        from . import hotkey
        with _HOTKEY_APPLY_LOCK:        # 저장이 겹쳐도 '쓰던 조합' 판단이 꼬이지 않게 한 번에 하나씩
            try:
                return self._apply_hotkey(listener, config, hotkey, revert_setting)
            finally:     # 켜 두라는 설정인데 지금 꺼져 있으면 조금 뒤부터 다시 등록해 봄 (_retry_hotkey)
                off = self._hotkey_setting not in (None, hotkey.OFF) and listener.spec == hotkey.OFF
                self._hotkey_retry = (time.monotonic() + self.HOTKEY_RETRY[0], self.HOTKEY_RETRY[0]) if off else None

    def _retry_hotkey(self):
        """등록하지 못한 단축키를 가끔 다시 등록해 봄 (1초 점검에서 부름. 때가 안 됐으면 아무 일도 안 함).
        캘린더를 껐다가 바로 켜면 먼저 것이 아직 키를 쥐고 있어 등록이 실패하고, 다른 프로그램이 잠깐 쓰다 놓기도 함
        → 한 번 실패했다고 다음에 켤 때까지 꺼진 채로 두지 않음."""
        plan, listener = self._hotkey_retry, self._hotkey
        if plan is None or listener is None or time.monotonic() < plan[0]:
            return
        if not _HOTKEY_APPLY_LOCK.acquire(blocking=False):
            return                       # 설정 저장이 등록하는 중 → 다음 점검 때
        try:
            from .. import config
            from . import hotkey
            want = config.calendar_hotkey()
            if want == hotkey.OFF or listener.spec != hotkey.OFF:
                self._hotkey_retry = None          # 끄기로 했거나, 이미 어떤 조합이 살아 있음
            elif listener.start(want):
                self._hotkey_retry, self._hotkey_setting = None, want
                log.info("단축키 %s 를 다시 등록했습니다.", hotkey.label(want))
            else:
                step = min(plan[1] * 2, self.HOTKEY_RETRY[1])
                self._hotkey_retry = (time.monotonic() + step, step)
        finally:
            _HOTKEY_APPLY_LOCK.release()

    def _apply_hotkey(self, listener, config, hotkey, revert_setting: bool) -> str:
        want, old = config.calendar_hotkey(), listener.spec
        before, self._hotkey_setting = self._hotkey_setting, want
        if want == old:
            return ""
        if want == hotkey.OFF:
            listener.stop()
            return ""
        if listener.start(want):
            return ""
        if want == before:           # 바뀐 것이 없음: 전에도 못 쓰던 조합 그대로 (다시 해 봤지만 여전히 안 됨)
            return ""
        msg = f"단축키 {hotkey.label(want)} 는 다른 프로그램이 이미 쓰고 있어 등록하지 못했습니다."
        if old == hotkey.OFF:
            msg += " 지금은 단축키가 꺼져 있습니다." if revert_setting else " 그 프로그램이 놓으면 자동으로 다시 등록합니다."
        elif listener.start(old):
            msg += f" 쓰던 {hotkey.label(old)} 는 그대로 쓸 수 있습니다."
        else:
            msg += f" 쓰던 {hotkey.label(old)} 도 다시 등록하지 못해 지금은 단축키가 꺼져 있습니다."
        if revert_setting and before is not None:
            try:
                config.save_env({"CALENDAR_HOTKEY": before})
                self._hotkey_setting = before
            except OSError as e:
                log.warning("단축키 설정을 되돌려 적지 못했습니다: %s", e)
        return msg + " 설정의 '캘린더' 탭에서 다른 조합을 골라 주세요."

    def _save(self):
        r = self._normal_rect()
        if r is None:
            return False
        x, y, w, h = r
        self.api.set_prefs({"x": x, "y": y, "w": w, "h": h})
        return True

    # -- JS 에서 부르는 것들
    def set_opacity(self, alpha=0.92):
        if not self.hwnd:
            return False
        try:
            return self.w32.set_alpha(self.hwnd, alpha)
        except (TypeError, ValueError, OSError) as e:
            log.debug("set_opacity: %s", e)
            return False

    def _reset_for_move(self):
        """되돌리기·모니터 옮기기 전에: 남은 끌기를 무효로 하고, 숨겨졌거나 최소화돼 있으면 되살림"""
        self._dragging, self._drag = False, None
        self._drag_id += 1
        if not self.visible:
            self.visible = True
            if self.window:
                self.window.show()
        self._restore_if_hidden()

    def snap(self, preset="right"):
        with self._lock:
            if not self.hwnd:
                return False
            self._reset_for_move()
            frac, _, anchor = SNAP.get(preset, SNAP["right"])
            areas = self.w32.work_areas()
            mon = self._current_monitor(areas)
            self.w32.place(self.hwnd, *initial_geometry(areas[mon], frac, anchor))
            self.api.set_prefs({"monitor": mon, "anchor": anchor, "fraction": frac})
            self._save()
            self.peek()
            return True

    def next_monitor(self):
        with self._lock:
            areas = self.w32.work_areas()
            if len(areas) < 2 or not self.hwnd:
                return False
            self._reset_for_move()
            mon = (self._current_monitor(areas) + 1) % len(areas)
            p = self.api.get_prefs()
            self.w32.place(self.hwnd, *initial_geometry(areas[mon], p.get("fraction", 0.66), p.get("anchor", "right")))
            self.api.set_prefs({"monitor": mon})
            self._save()
            self.peek()
            return True

    def _current_monitor(self, areas):
        """위쪽 막대가 있는 모니터 (keep_bar_on_screen 과 같은 기준)"""
        r = self._normal_rect()
        if r is None:
            return 0
        return bar_area_index(r, areas, bar_px(self._dpr))

    def hide(self):
        with self._lock:
            self.visible = False
            if self.window:
                self.window.hide()
            return True

    def show(self):
        """트레이 '캘린더 보이기'(아이콘 클릭): 다른 창에 가려 있어도 잠깐 맨 앞으로 꺼내 보여 줌"""
        with self._lock:
            self.visible = True
            if self.window:
                self.window.show()
            self.peek()
            return True

    def quit(self):
        """프로그램 끝내기 (업데이트 설치 직전에 api 가 부름). 트레이 아이콘도 함께 정리."""
        fn = getattr(self, "_on_quit", None)
        if fn:
            fn(getattr(self, "_tray", None))
        elif self.window:
            self.window.destroy()
        return True

    def _eval(self, js: str) -> bool:
        """캘린더 화면에서 JS 한 줄 실행 (창이 없거나 닫히는 중이면 False)"""
        if not self.window:
            return False
        try:
            self.window.evaluate_js(js)
            return True
        except Exception as e:  # noqa: BLE001
            log.debug("evaluate_js: %s", e)
            return False

    def settings_changed(self):
        """설정 창에서 저장한 뒤: 화면이 설정을 다시 읽어 그림"""
        if getattr(self, "_calendar_drive", None):
            from ..config import get_settings
            self._calendar_drive.configure(get_settings())
        self._eval("window.calendarSettingsChanged && window.calendarSettingsChanged()")

    def refresh(self):
        self._eval("window.calendarRefresh && window.calendarRefresh()")

    # -- 스티커 메모
    def notes_changed(self, note_id=None, source="", sync=True):
        """스티커 메모가 바뀜 (CalendarAPI 가 잠금 밖에서 부름). 창을 여닫는 일은 느리므로 따로 돌리고 바로 돌아감.
        source: 바꾼 쪽 — "calendar"(캘린더 메모 탭) · "note:번호"(그 메모 창) · "tray" · "window-closed"
        sync: 창을 열거나 닫을 일이 있을 수 있는 변경인지 (글·색만 바뀐 자동 저장은 False)"""
        threading.Thread(target=self._notes_changed, args=(note_id, source, sync), daemon=True).start()
        return True

    def _notes_changed(self, note_id, source, sync=True):
        try:
            mgr = self._sticky
            if mgr is not None:
                opened = (mgr.sync() or set()) if sync else set()   # 붙인 메모 ↔ 열린 창 맞추기
                mgr.notify(note_id, source, skip=opened)   # 그 메모 창이 다시 읽게 (바꾼 창·방금 연 창은 빼고)
            if source != "calendar":             # 캘린더가 바꾼 것은 캘린더가 이미 알고 있음
                try:
                    nid = int(note_id)
                except (TypeError, ValueError):
                    nid = 0
                self._eval(f"window.stickyNotesChanged && window.stickyNotesChanged({nid})")
        except Exception as e:  # noqa: BLE001
            log.warning("스티커 메모 창을 맞추지 못했습니다: %s", e)

    def new_sticky_note(self):
        """트레이 '새 스티커 메모': 빈 메모를 만들어 바로 바탕화면에 붙임 (창은 notes_changed 가 엶)"""
        mgr = self._sticky
        if mgr is not None:
            return bool(mgr.new_note().get("ok"))
        return bool(self.api._note_create({"pinned": True}, "tray").get("ok"))

    def notes_to_front(self):
        """트레이 '스티커 메모 모두 앞으로': 붙인 메모 창을 잠깐 맨 앞으로 (캘린더 꺼내기와 같은 규칙).
        붙인 메모가 없으면 캘린더를 보이고 메모 탭을 엶."""
        mgr = self._sticky
        hwnds = mgr.hwnds() if mgr is not None else []
        if not hwnds:
            self.show()
            self._eval("window.stickyOpenNote && window.stickyOpenNote(0)")
            return False
        with self._lock:
            fg, cls = self.w32.foreground_class()
            self._note_peek_from = None if cls in self.SHELL_CLASSES else fg
            self._note_peek_until = time.monotonic() + self.PEEK_SEC
            self._note_peek_hold = False
            for h in hwnds:
                if self.w32.is_minimized(h) or not self.w32.is_visible(h):
                    self.w32.restore_noactivate(h)
                self.w32.to_top_noactivate(h)
            try:
                self.w32.activate(hwnds[-1])     # 입력을 받게 되면 _tick 이 '쓰는 중'으로 보고 그대로 둠
            except Exception as e:  # noqa: BLE001
                log.debug("notes_to_front: %s", e)
        return True


# ───────────────────────── 트레이 아이콘 ─────────────────────────
def _tray_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((6, 10, 58, 58), 8, fill=(124, 172, 248, 255))
    d.rectangle((6, 10, 58, 22), fill=(66, 110, 200, 255))
    for i, x in enumerate((18, 32, 46)):
        d.rectangle((x - 3, 4, x + 3, 16), fill=(230, 236, 245, 255))
    for r in range(2):
        for c in range(3):
            d.rectangle((14 + c * 14, 28 + r * 13, 22 + c * 14, 36 + r * 13), fill=(255, 255, 255, 230))
    return img


def start_tray(host: Host, on_quit):
    try:
        import pystray
    except ImportError:
        log.warning("pystray 가 없어 트레이 아이콘 없이 실행합니다.")
        return None
    menu = pystray.Menu(
        pystray.MenuItem("새 스티커 메모", lambda: host.new_sticky_note()),
        pystray.MenuItem("스티커 메모 모두 앞으로", lambda: host.notes_to_front()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("캘린더 보이기", lambda: host.show(), default=True),
        pystray.MenuItem("캘린더 숨기기", lambda: host.hide()),
        pystray.MenuItem("오른쪽 2/3 로 되돌리기", lambda: host.snap("right")),
        pystray.MenuItem("다른 모니터로 옮기기", lambda: host.next_monitor()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("끝내기", lambda icon: on_quit(icon)),
    )
    icon = pystray.Icon("cb_calendar", _tray_image(), "충북메신저 AI 캘린더", menu)
    threading.Thread(target=icon.run, daemon=True).start()
    return icon


# ───────────────────────── 끝낼 때 정리 ─────────────────────────
class Shutdown:
    """프로그램을 끝낼 때의 정리 — 트레이 아이콘 · 오늘 할 일 정리 · 설정 창 · 스티커 메모 창.
    트레이 '끝내기'·업데이트 설치(quit)와 캘린더 창이 닫힐 때(main_closed, Alt+F4 등)가 같이 쓰고, 정리는 한 번만 함.
    스티커 메모 창은 '끝내는 중' 표시를 먼저 해서, 이때 닫히는 창이 '바탕화면에서 떼기'로 처리되지 않게 함."""
    WAIT = 5.0     # 다른 스레드가 정리하는 중이면 끝나기를 기다리는 시간(초)

    def __init__(self, host, window=None, close_settings=None):
        self.host = host
        self.window = window
        self._close_settings = close_settings
        self._lock = threading.Lock()
        self._done = False
        self._main_closed = False

    def _mark_notes_quitting(self):
        mgr = getattr(self.host, "_sticky", None)
        if mgr is not None:
            mgr.begin_quit()

    def cleanup(self, icon=None) -> bool:
        """정리. 실제로 정리했으면 True, 이미 했으면(다른 스레드가 하는 중이면 끝난 뒤) False"""
        self._mark_notes_quitting()
        if not self._lock.acquire(timeout=self.WAIT):
            return False
        try:
            if self._done:
                return False
            self._done = True
            host = self.host
            steps = (
                ("단축키", lambda: self._stop(getattr(host, "_hotkey", None))),
                ("트레이 아이콘", lambda: self._stop(icon or getattr(host, "_tray", None))),
                ("오늘 할 일 정리", lambda: self._stop(getattr(host, "_plan", None))),
                ("확정 일정 저장", lambda: self._stop(getattr(host, "_calendar_drive", None))),
                ("설정 창", self._settings),       # 설정 창이 열려 있으면 함께 닫음
                ("스티커 메모 창", self._notes),   # 붙임 상태는 그대로 — 다음에 켜면 다시 나옴
            )
            for name, step in steps:
                try:
                    step()
                except Exception as e:  # noqa: BLE001  (하나가 실패해도 나머지는 정리)
                    log.warning("끝낼 때 정리하지 못했습니다(%s): %s", name, e)
            return True
        finally:
            self._lock.release()

    @staticmethod
    def _stop(thing):
        if thing:
            thing.stop()

    def _settings(self):
        if self._close_settings is not None:
            self._close_settings()
            return
        from . import settings_window
        settings_window.close_open()

    def _notes(self):
        mgr = getattr(self.host, "_sticky", None)
        if mgr is not None:
            mgr.close_all()

    def quit(self, icon=None):
        """트레이 '끝내기' · 업데이트 설치 직전: 정리한 뒤 캘린더 창을 닫음 (이미 닫혔으면 닫지 않음)"""
        try:
            self.cleanup(icon)
        finally:
            if not self._main_closed and self.window is not None:
                try:
                    self.window.destroy()
                except Exception as e:  # noqa: BLE001  (그 사이 닫혔을 수 있음)
                    log.debug("캘린더 창 닫기: %s", e)

    def main_closed(self, *_):
        """캘린더 창이 닫히는 중·닫힘 (Alt+F4 등). 신호를 알리는 스레드를 붙잡지 않게 표시만 하고 정리는 따로 돌림
        — 여기서 바로 다른 창을 닫으면, 이 신호가 끝나기를 기다리는 화면 스레드와 서로 멈출 수 있음."""
        self._main_closed = True
        self._mark_notes_quitting()
        threading.Thread(target=self.cleanup, daemon=True).start()

    def watch(self):
        """캘린더 창의 닫힘 신호에 main_closed 를 검"""
        events = getattr(self.window, "events", None)
        for name in ("closing", "closed"):
            try:
                event = getattr(events, name)
                event += self.main_closed
            except Exception as e:  # noqa: BLE001  (판에 따라 없는 신호가 있을 수 있음)
                log.debug("%s 이벤트를 걸지 못했습니다: %s", name, e)


# ───────────────────────── 실행 ─────────────────────────
def run(settings, with_watch: bool = False):
    if os.name != "nt":
        raise SystemExit("바탕화면 캘린더는 Windows 에서만 실행됩니다. (화면 미리보기는 calendar.html 을 브라우저로 여세요)")
    try:
        import webview
    except ImportError as e:
        raise SystemExit("pywebview 가 없습니다. 1_설치하기.bat 을 다시 실행하세요.") from e
    from .. import sticky_examples
    from ..storage import Storage

    Win32.dpi_aware()
    data_dir = Path(settings.db_path).parent
    storage = Storage(settings.db_path)
    sticky_examples.seed(storage)   # 메모를 한 번도 쓴 적 없는 PC 면 예시 메모를 한 번 넣음 (화면이 뜨기 전에)
    api = CalendarAPI(storage, data_dir / "calendar_prefs.json")
    host = Host(api)
    api._host = host

    window = webview.create_window(
        TITLE, url=str(HERE / "calendar.html"), js_api=api,
        width=1200, height=800, frameless=True, easy_drag=False, resizable=True,
        # transparent=True 는 Windows(WinForms+WebView2)에서 진짜로 비치지 않고 회색 폼 바탕이 비침 → 끄고,
        # 투명도는 창 전체 투명도(Host.set_opacity)로
        transparent=False, background_color="#12161E", focus=True,
    )
    host.window = window

    shutdown = Shutdown(host, window)
    shutdown.watch()               # 캘린더 창을 직접 닫아도(Alt+F4) 트레이·메모 창이 남지 않게
    on_quit = shutdown.quit
    host._on_quit = on_quit

    def started():
        host.setup()
        try:
            from ..extensions.calendar_drive import CalendarDrive
            host._calendar_drive = CalendarDrive(settings).start()
        except Exception as e:  # 드라이브 저장 문제로 다른 기능의 시작을 막지 않는다.
            log.warning("확정 일정 저장을 시작하지 못했습니다 (%s).", type(e).__name__)
        try:   # 바탕화면에 붙여 둔 스티커 메모 창 (실패해도 캘린더는 그대로 씀)
            from .sticky_windows import StickyManager
            host._sticky = StickyManager(api, host)
            host._sticky.sync(initial=True)
        except Exception as e:  # noqa: BLE001
            log.error("스티커 메모 창을 열지 못했습니다: %s", e)
        host._tray = start_tray(host, on_quit)
        try:   # 캘린더를 꺼내고 내리는 단축키 (등록하지 못해도 캘린더는 그대로 씀)
            from .hotkey import HotkeyListener
            host._hotkey = HotkeyListener(host.toggle)
            problem = host.apply_hotkey()
            if problem:
                log.warning("%s", problem)
        except Exception as e:  # noqa: BLE001
            log.error("단축키를 등록하지 못했습니다: %s", e)
        if with_watch:
            api._watch_on_change = host.refresh   # 시작이 실패해도 [감시 다시 시작]으로 켤 수 있게
            try:
                from ..runner import Runner
                api._runner = Runner(settings, on_change=host.refresh).start()   # 쪽지 감시 + 메일 확인 + AI
            except Exception as e:  # noqa: BLE001
                log.error("감시를 시작하지 못했습니다: %s", e)
        try:   # 하루 2번 '오늘 할 일 순서' 정리·알림 (감시와 따로, 감시를 꺼도 동작)
            from ..plan_scheduler import PlanScheduler
            host._plan = PlanScheduler(settings.db_path, on_change=host.refresh).start()
        except Exception as e:  # noqa: BLE001
            log.error("오늘 할 일 정리를 시작하지 못했습니다: %s", e)

    webview.start(started, gui="edgechromium", debug=bool(os.getenv("CAL_DEBUG")))
    shutdown.cleanup()             # 창이 모두 닫힌 뒤: 아직 정리 중이면 기다리고, 안 했으면 여기서 함
