"""바탕화면 캘린더 창 동작 테스트 (가짜 Win32, Windows 없이)

2026-11-18 제보: ① 트레이 아이콘을 눌러도 다른 창에 가려 안 보임 ② 창이 화면 위로 밀려 다시 잡을 수 없음
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.desktop_calendar.widget import BAR_PX, BAR_VISIBLE, Host, keep_bar_on_screen

AREA = (0, 0, 1920, 1040)


# ───────── keep_bar_on_screen (순수 계산) ─────────
def test_inside_geometry_unchanged():
    assert keep_bar_on_screen((600, 100, 1200, 800), [AREA]) == (600, 100, 1200, 800)


def test_top_bar_cannot_go_above_screen():
    x, y, w, h = keep_bar_on_screen((1500, -300, 1200, 800), [AREA])
    assert y == 0 and (w, h) == (1200, 800)
    assert x + BAR_VISIBLE <= 1920                    # 막대가 오른쪽으로도 잡을 만큼 남음


def test_bar_kept_visible_at_bottom_and_sides():
    assert keep_bar_on_screen((100, 2000, 800, 600), [AREA])[1] == 1040 - BAR_PX
    assert keep_bar_on_screen((-5000, 100, 800, 600), [AREA])[0] == -800 + BAR_VISIBLE
    assert keep_bar_on_screen((9000, 100, 800, 600), [AREA])[0] == 1920 - BAR_VISIBLE


def test_picks_nearest_monitor_and_allows_spanning():
    areas = [(0, 0, 1920, 1040), (1920, 0, 2560, 1400)]
    assert keep_bar_on_screen((1500, 100, 1200, 800), areas) == (1500, 100, 1200, 800)   # 두 모니터에 걸쳐도 그대로
    x, y, _, _ = keep_bar_on_screen((3000, -500, 1200, 800), areas)
    assert (x, y) == (3000, 0)                        # 오른쪽 모니터 안으로


def test_floats_and_no_areas():
    assert keep_bar_on_screen((10.6, 20.4, 800, 600), []) == (11, 20, 800, 600)


# ───────── Host (가짜 Win32) ─────────
class FakeW32:
    def __init__(self, rect=(600, 100, 1200, 800)):
        self._rect = list(rect)
        self.areas = [AREA]
        self.minimized = False
        self.fg = (999, "Chrome_WidgetWin_1")         # 브라우저가 앞에 있음
        self.z = []
        self.activate_ok = True

    def rect(self, hwnd):
        return tuple(self._rect)

    def place(self, hwnd, x, y, w, h):
        self._rect = [int(x), int(y), int(w), int(h)]

    def work_areas(self):
        return list(self.areas)

    def is_minimized(self, hwnd):
        return self.minimized

    def is_visible(self, hwnd):
        return True

    def restore_noactivate(self, hwnd):
        self.minimized = False

    def foreground_class(self):
        return self.fg

    def to_top_noactivate(self, hwnd):
        self.z.append("top")

    def to_bottom(self, hwnd):
        self.z.append("bottom")

    def activate(self, hwnd):
        self.z.append("activate")
        if self.activate_ok:
            self.fg = (hwnd, "WindowsForms10.Window")
        return self.activate_ok


class FakeAPI:
    def __init__(self):
        self.prefs = {}

    def get_prefs(self):
        return dict(self.prefs)

    def set_prefs(self, p):
        self.prefs.update(p)
        return dict(self.prefs)


class FakeWindow:
    def __init__(self):
        self.shown = 0

    def show(self):
        self.shown += 1

    def hide(self):
        pass


def _host(**kw):
    h = Host.__new__(Host)                              # Win32() 를 만들지 않음 (Windows 없이)
    h.api, h.w32, h.hwnd, h.window = FakeAPI(), FakeW32(**kw), 1234, FakeWindow()
    h._init_state()
    return h


def test_tray_show_brings_calendar_to_front_not_bottom():
    h = _host()
    assert h.show() is True
    assert h.window.shown == 1
    assert "activate" in h.w32.z and "bottom" not in h.w32.z
    h._tick()                                           # 캘린더가 입력을 받는 중 → 그대로 둠
    assert h.w32.z[-1] == "activate"
    h.w32.fg = (999, "Chrome_WidgetWin_1")              # 사용자가 브라우저를 누름 → 다시 바탕화면 쪽으로
    h._tick()
    assert h.w32.z[-1] == "bottom"


def test_tray_show_keeps_on_top_briefly_when_activation_refused():
    h = _host()
    h.w32.activate_ok = False
    h.show()
    h._tick()
    assert h.w32.z[-1] == "top"                         # 잠깐(PEEK_SEC) 앞에 보여 줌
    h._peek_until = 0.0                                 # 시간이 지나면
    h._tick()
    assert h.w32.z[-1] == "bottom"


def test_drag_cannot_push_bar_off_screen():
    h = _host(rect=(600, 100, 1200, 800))
    h.begin_drag(1.25)
    h.drag_to(900, -700)                                # 오른쪽 위로 세게 끎
    x, y, w, h_ = h.w32.rect(0)
    assert y == 0 and x + BAR_VISIBLE <= 1920 and (w, h_) == (1200, 800)
    assert h.end_drag() is True
    assert h.api.prefs["y"] == 0


def test_resize_cannot_push_off_screen():
    h = _host(rect=(600, 100, 1200, 800))
    h.begin_drag(1.0)
    h.resize_drag("w", 5000, 0)                         # 왼쪽 가장자리를 오른쪽 끝 너머로
    x, _, w, _ = h.w32.rect(0)
    assert x + BAR_VISIBLE <= 1920 and w == Host.MIN_W
    h.end_drag()


def test_late_end_drag_is_ignored_and_moves_after_end_do_nothing():
    h = _host()
    h.begin_drag(1.0)
    assert h.end_drag() is True
    before = h.w32.rect(0)
    h.api.prefs.clear()
    assert h.end_drag() is False                        # 늦게 온 '끝' 신호: 다시 저장하지 않음
    assert h.drag_to(500, 500) is False                 # 끝난 뒤의 이동은 무시
    assert h.w32.rect(0) == before and h.api.prefs == {}


def test_stale_drag_state_is_released_by_tick():
    h = _host()
    h.begin_drag(1.0)
    h._tick()
    assert h._dragging is True                          # 방금 시작했으면 건드리지 않음
    h._drag_ts -= Host.STALE_DRAG_SEC + 1               # 놓은 신호를 놓쳐 오래 멈춤
    h._tick()
    assert h._dragging is False                         # 1초 점검을 다시 시작 (끌기 번호는 남겨 이어질 수 있게)
    assert h.w32.z[-1] == "bottom"                      # 다시 평소처럼 바탕화면 쪽으로


def test_tick_moves_offscreen_window_back():
    h = _host(rect=(1500, -400, 1200, 800))             # 절전·해상도 변화 등으로 화면 위로 나감
    h._tick()
    assert h.w32.rect(0)[1] == 0 and h.api.prefs["y"] == 0


def test_tick_ignores_minimized_rect_until_restored():
    h = _host(rect=(-32000, -32000, 160, 28))
    h.w32.minimized = True

    def restore(hwnd):                                  # 되살리면 원래 위치로 돌아옴
        h.w32.minimized = False
        h.w32._rect = [600, 100, 1200, 800]

    h.w32.restore_noactivate = restore
    h._tick()
    assert h.w32.rect(0) == (600, 100, 1200, 800)


def test_snap_clears_stuck_drag_restores_and_shows_once():
    h = _host(rect=(1500, -400, 1200, 800))
    h.w32.minimized = True
    h.begin_drag(1.0)                                   # 끌기 상태가 남은 채로
    assert h.snap("right") is True
    assert h._dragging is False and h._drag is None and h.w32.minimized is False
    x, y, w, hh = h.w32.rect(0)
    assert x + w == 1920 - 12 and y == 12               # 한 번에 오른쪽 2/3 로
    assert h.w32.z[-1] == "activate"                    # 가려 있지 않게 앞으로
    assert h.drag_to(500, 500) is False                 # 남은 이동 요청이 되돌린 위치를 덮어쓰지 않음
    assert h.w32.rect(0) == (x, y, w, hh)


def test_tray_peek_ends_when_user_clicks_another_app_before_first_check():
    h = _host()
    h.w32.activate_ok = False                           # Windows 가 앞으로 꺼내기를 막음 → 잠깐 위에 보여 둠
    h.w32.fg = (55, "Shell_TrayWnd")                   # 트레이를 누른 상태
    h.show()
    h._tick()
    assert h.w32.z[-1] == "top"
    h.w32.fg = (999, "Chrome_WidgetWin_1")              # 트레이 팝업이 닫히며 브라우저로 돌아감 (T004 아르곤)
    h._tick()
    assert h.w32.z[-1] == "top"                         # 1초 만에 다시 가려지지 않음
    h.w32.fg = (777, "Notepad")                         # 사용자가 다른 앱을 누름
    h._tick()
    assert h.w32.z[-1] == "bottom"


def test_tray_peek_from_browser_stays_until_timeout_then_bottom():
    h = _host()
    h.w32.activate_ok = False
    h.show()                                            # 브라우저가 앞인 채로 (팝업 없이)
    for _ in range(3):
        h._tick()
        assert h.w32.z[-1] == "top"
    h._peek_until = 0.0
    h._tick()
    assert h.w32.z[-1] == "bottom"


def test_late_requests_from_old_drag_are_ignored():
    h = _host(rect=(600, 100, 1200, 800))
    t1 = h.begin_drag(1.0)
    t2 = h.begin_drag(1.0)                              # 새 끌기가 시작됨
    assert t1 and t2 and t1 != t2
    assert h.end_drag(t1) is False                      # 지난 끌기의 늦은 '끝' → 새 끌기를 끝내지 않음
    assert h.drag_to(10, 10, t1) is False
    assert h.drag_to(10, 10, t2) is True and h.w32.rect(0)[:2] == (610, 110)
    assert h.end_drag(t2) is True


def test_snap_invalidates_inflight_drag_token():
    h = _host()
    t = h.begin_drag(1.0)
    h.snap("right")
    snapped = h.w32.rect(0)
    assert h.drag_to(-900, -900, t) is False and h.w32.rect(0) == snapped


def test_minimized_coordinates_are_never_saved():
    h = _host()
    t = h.begin_drag(1.0)
    h.w32.minimized, h.w32._rect = True, [-32000, -32000, 160, 28]   # 끄는 중 Win+D
    h.api.prefs.clear()
    assert h.end_drag(t) is True
    assert "x" not in h.api.prefs
    h.w32.minimized = False                             # 최소화 표시가 풀렸는데 좌표가 아직 남은 순간
    h._fix_offscreen()
    assert "x" not in h.api.prefs and h.w32.rect(0)[0] == -32000


def test_snap_after_hide_turns_auto_check_back_on():
    h = _host()
    h.hide()
    h.snap("right")
    assert h.visible is True
    h.w32.fg = (999, "Chrome_WidgetWin_1")
    h._tick()
    assert h.w32.z[-1] == "bottom"


def test_held_button_after_stale_release_continues_drag():
    h = _host(rect=(600, 100, 1200, 800))
    t = h.begin_drag(1.0)
    h._drag_ts -= Host.STALE_DRAG_SEC + 1               # 버튼을 누른 채 오래 멈춤
    h._tick()
    assert h._dragging is False
    assert h.drag_to(20, 0, t) is True and h._dragging is True   # 다시 움직이면 이어짐


def test_monitor_choice_follows_bar_not_center():
    from app.desktop_calendar.widget import bar_area_index
    areas = [(0, 0, 1920, 1040), (-1280, 0, 1280, 1400)]
    # 막대 왼쪽 300px 만 보조 화면(왼쪽)에, 창 가운데는 주 화면
    assert bar_area_index((-300, 100, 1200, 800), areas) == 0
    assert bar_area_index((-1000, 100, 1200, 800), areas) == 1
    # 높이가 다른 화면: 막대가 큰 화면 아래쪽에 보이는 위치는 그대로
    assert keep_bar_on_screen((-1200, 1200, 1000, 600), areas) == (-1200, 1200, 1000, 600)


def test_late_begin_from_old_drag_does_not_hijack_new_drag():
    h = _host(rect=(600, 100, 1200, 800))
    t_new = h.begin_drag(1.0, 2000.5)
    assert h.begin_drag(1.0, 1000.0) == 0               # 지난 끌기의 '시작'이 늦게 도착 → 무시
    assert h.drag_to(10, 0, t_new, 1) is True and h.end_drag(t_new) is True


def test_old_move_processed_late_does_not_overwrite_newer_position():
    h = _host(rect=(600, 100, 1200, 800))
    t = h.begin_drag(1.0, 1.0)
    assert h.drag_to(50, 0, t, 2) is True               # 새 이동이 먼저 처리됨
    assert h.drag_to(10, 0, t, 1) is False              # 옛 이동이 늦게 처리됨 → 무시
    assert h.w32.rect(0)[0] == 650
    h.end_drag(t)
    assert h.api.prefs["x"] == 650


def test_drag_uses_current_monitor_layout():
    h = _host(rect=(2500, 100, 1200, 800))
    h.w32.areas = [(0, 0, 1920, 1040), (1920, 0, 1920, 1040)]
    t = h.begin_drag(1.0)
    h.w32.areas = [(0, 0, 1920, 1040)]                  # 끄는 중 오른쪽 모니터를 뺌
    h.drag_to(100, 0, t, 1)
    assert h.w32.rect(0)[0] + BAR_VISIBLE <= 1920


# ───────── 단축키: 누르면 꺼내고, 나와 있을 때 다시 누르면 내림 ─────────
CHROME = (999, "Chrome_WidgetWin_1")
DESKTOP = (10, "Progman")


class HotkeyW32(FakeW32):
    """입력을 넘기는 것까지 흉내 냄. alive: 살아 있는 다른 창, refuse_focus: Windows 가 입력 넘기기를 막음"""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.alive = {999: "Chrome_WidgetWin_1", 555: "XLMAIN"}
        self.small = set()                              # 작게 접힌(최소화) 창
        self.hidden = set()                             # 숨겨진 창
        self.late_focus = False                         # 앞으로 가져왔다고 하지만 입력은 조금 뒤에 넘어옴
        self.refuse_focus = False

    def activate(self, hwnd):
        if not self.late_focus:
            return super().activate(hwnd)
        self.z.append("activate")
        return True

    def is_window(self, hwnd):
        return hwnd in self.alive

    def is_visible(self, hwnd):
        return hwnd not in self.hidden

    def is_minimized(self, hwnd):
        return hwnd in self.small if hwnd in self.alive else self.minimized

    def set_foreground(self, hwnd):
        self.z.append(("focus", hwnd))
        if self.refuse_focus:
            return False
        self.fg = (hwnd, self.alive[hwnd])
        return True


class NotesStub:
    """붙인 메모 창 묶음 흉내 (sticky_windows.StickyManager 가 Host 에 주는 것만)"""
    def __init__(self, hwnds):
        self._hwnds = list(hwnds)

    def owns(self, hwnd):
        return hwnd in self._hwnds

    def tick(self, fg):
        return [h for h in self._hwnds if h != fg]

    def hwnds(self):
        return list(self._hwnds)


def _hk_host(notes=()):
    h = _host()
    h.w32 = HotkeyW32()
    if notes:
        h._sticky = NotesStub(notes)
        seen = []
        h.w32.to_top_noactivate = lambda hwnd: seen.append(("top", hwnd))
        h.w32.to_bottom = lambda hwnd: seen.append(("bottom", hwnd))
        h.w32.to_behind = lambda hwnd, front: seen.append(("behind", hwnd))
        h.w32.z = seen
    return h


def test_hotkey_raises_then_same_key_returns_focus_and_lowers():
    h = _hk_host()
    assert h.toggle() == "up"
    assert h.w32.fg[0] == h.hwnd and "activate" in h.w32.z and "bottom" not in h.w32.z
    assert h.toggle() == "down"
    assert h.w32.fg == CHROME                           # 쓰던 프로그램으로 입력이 돌아감
    assert h.w32.z[-1] == "bottom"
    assert h.toggle() == "up"                           # 다시 누르면 또 꺼냄


def test_hotkey_lowers_notes_before_calendar():
    h = _hk_host(notes=(71, 72))
    assert h.toggle() == "up"
    h.w32.z.clear()
    assert h.toggle() == "down"
    moves = [m for m in h.w32.z if m[0] in ("bottom", "top")]
    assert moves == [("bottom", 72), ("bottom", 71), ("bottom", h.hwnd)]   # 메모 먼저, 캘린더가 맨 아래


def test_hotkey_while_typing_in_note_brings_calendar_and_returns_to_last_app():
    h = _hk_host(notes=(71,))
    h._tick()                                           # 브라우저가 앞에 있음을 기억
    h.w32.fg = (71, "WindowsForms10.Window")            # 메모 창에 글을 쓰는 중
    assert h.toggle() == "up" and h.w32.fg[0] == h.hwnd
    assert h.toggle() == "down" and h.w32.fg == CHROME  # 메모 창이 아니라 그 전에 쓰던 프로그램으로


def test_hotkey_on_desktop_keeps_calendar_visible():
    h = _hk_host()
    h._tick()                                           # 브라우저를 기억
    h.w32.fg = DESKTOP                                  # 바탕화면을 보는 중 (캘린더는 원래 보임)
    assert h.toggle() == "up" and h.w32.fg[0] == h.hwnd
    assert h.toggle() == "down" and h.w32.fg == CHROME
    h2 = _hk_host()
    h2.w32.fg = DESKTOP                                 # 다른 프로그램을 쓴 적이 없음 → 넘길 곳이 없음
    assert h2.toggle() == "up"
    assert h2.toggle() == "" and h2.w32.fg[0] == h2.hwnd and "bottom" not in h2.w32.z


def test_hotkey_shows_calendar_hidden_from_tray():
    h = _hk_host()
    h.hide()
    assert h.visible is False
    assert h.toggle() == "up" and h.visible is True and h.window.shown == 1


def test_hotkey_twice_when_activation_refused_lowers_without_touching_focus():
    h = _hk_host()
    h.w32.activate_ok = False                           # Windows 가 앞으로 가져오기를 막음 → 잠깐 보여 주기만
    assert h.toggle() == "up" and h.w32.fg == CHROME and h.w32.z[-1] == "top"
    assert h.toggle() == "down" and h.w32.z[-1] == "bottom"
    assert not [m for m in h.w32.z if isinstance(m, tuple) and m[0] == "focus"]   # 입력은 이미 브라우저에 있음


def test_hotkey_does_not_bury_calendar_when_focus_cannot_move():
    for breaker in ("closed", "minimized", "hidden", "refused"):
        h = _hk_host()
        assert h.toggle() == "up"
        if breaker == "closed":
            del h.w32.alive[999]                        # 쓰던 창이 그 사이 닫힘
        elif breaker == "minimized":
            h.w32.small.add(999)
        elif breaker == "hidden":
            h.w32.hidden.add(999)
        else:
            h.w32.refuse_focus = True
        assert h.toggle() == "", breaker
        assert h.w32.fg[0] == h.hwnd and "bottom" not in h.w32.z   # 입력이 캘린더에 남아 있으니 내리지 않음


def test_hotkey_ignored_while_dragging_or_before_window_exists():
    h = _hk_host()
    h.begin_drag(1.0, seq=1)
    assert h.toggle() == "" and h.w32.z == []
    h2 = _hk_host()
    h2.hwnd = 0
    assert h2.toggle() == ""


class ListenerStub:
    def __init__(self, spec="off", taken=()):
        self.spec, self.taken, self.calls = spec, set(taken), []

    def start(self, spec):
        self.calls.append(("start", spec))
        if spec in self.taken:
            self.spec = "off"
            return False
        self.spec = spec
        return True

    def stop(self):
        self.calls.append(("stop",))
        self.spec = "off"


def test_apply_hotkey_registers_changes_and_keeps_old_key_on_failure(monkeypatch):
    from app import config
    want = {"v": "ctrl+shift+c"}
    monkeypatch.setattr(config, "calendar_hotkey", lambda: want["v"])
    h = _hk_host()
    assert h.apply_hotkey() == ""                       # 단축키 스레드가 없으면(테스트·등록 전) 아무 일도 안 함
    h._hotkey = ListenerStub(taken={"ctrl+alt+c"})
    assert h.apply_hotkey() == "" and h._hotkey.spec == "ctrl+shift+c"
    h._hotkey.calls.clear()
    assert h.apply_hotkey() == "" and h._hotkey.calls == []            # 그대로면 건드리지 않음
    want["v"] = "ctrl+alt+c"                            # 설정 창에서 다른 프로그램이 쓰는 조합으로 바꿈
    saved = {}

    def save_env(updates, path=None):                   # 설정 파일에 적으면 다음에 읽는 값도 그렇게 바뀜
        saved.update(updates)
        want["v"] = updates["CALENDAR_HOTKEY"]

    monkeypatch.setattr(config, "save_env", save_env)
    msg = h.apply_hotkey(revert_setting=True)
    assert "Ctrl + Alt + C" in msg and "다른 프로그램" in msg and "Ctrl + Shift + C 는 그대로" in msg
    assert h._hotkey.spec == "ctrl+shift+c"             # 쓰던 키는 그대로 살아 있고
    assert saved == {"CALENDAR_HOTKEY": "ctrl+shift+c"} and want["v"] == "ctrl+shift+c"   # 못 쓰는 조합은 설정에 남지 않음
    h._hotkey.taken.add("ctrl+shift+c")                 # 다시 바꿔 보는데, 그 사이 쓰던 조합도 다른 프로그램이 가져감
    want["v"] = "ctrl+alt+c"
    assert "꺼져 있습니다" in h.apply_hotkey(revert_setting=True) and h._hotkey.spec == "off"
    assert want["v"] == "ctrl+shift+c"                  # 설정은 바꾸기 전 값으로 (그 프로그램이 놓으면 다시 살아남)
    h._hotkey.taken.discard("ctrl+shift+c")
    want["v"] = "off"
    assert h.apply_hotkey() == "" and h._hotkey.spec == "off"
    want["v"] = "ctrl+alt+c"                            # 꺼 둔 상태에서 못 쓰는 조합 → 꺼진 채로, 이유만 알림
    saved.clear()
    assert "꺼져 있습니다" in h.apply_hotkey(revert_setting=True) and h._hotkey.spec == "off"
    assert saved == {"CALENDAR_HOTKEY": "off"} and h._hotkey_setting == "off"


def test_shutdown_stops_hotkey():
    from app.desktop_calendar.widget import Shutdown
    h = _hk_host()
    h._hotkey = ListenerStub(spec="ctrl+shift+c")
    assert Shutdown(h, close_settings=lambda: None).cleanup() is True
    assert h._hotkey.calls == [("stop",)]


def test_hotkey_raise_is_not_buried_when_focus_arrives_late():
    """Windows 가 '앞으로 가져왔다'고 했지만 입력이 아직 안 넘어온 순간에 점검이 돌아도 다시 묻히지 않음"""
    h = _hk_host()
    h.w32.late_focus = True
    assert h.toggle() == "up"
    assert h.w32.z[-1] == "top" and "bottom" not in h.w32.z
    h.w32.fg = (h.hwnd, "WindowsForms10.Window")        # 조금 뒤 입력이 넘어옴
    h._tick()
    assert "bottom" not in h.w32.z and h._peek_until == 0.0
    h.w32.late_focus = False
    assert h.toggle() == "down" and h.w32.fg == CHROME


def test_unchanged_setting_that_failed_at_startup_is_never_rewritten(monkeypatch):
    """켤 때 기본 조합을 다른 프로그램이 쓰고 있었음 → 나중에 다른 탭만 고쳐 저장해도(단축키 값은 그대로)
    설정을 '꺼짐'으로 고쳐 적거나 사용자가 하지 않은 일로 오류를 띄우면 안 됨. 그 프로그램이 놓으면 다시 살아남."""
    from app import config
    saved = {}
    monkeypatch.setattr(config, "calendar_hotkey", lambda: "ctrl+shift+c")
    monkeypatch.setattr(config, "save_env", lambda updates, path=None: saved.update(updates))
    h = _hk_host()
    h._hotkey = ListenerStub(taken={"ctrl+shift+c"})
    assert "등록하지 못했습니다" in h.apply_hotkey()      # 켤 때: 이유를 기록에 남김, 설정은 그대로
    assert h._hotkey.spec == "off" and saved == {}
    assert h.apply_hotkey(revert_setting=True) == ""    # 같은 값으로 다시 저장: 조용히, 설정도 그대로
    assert saved == {} and h._hotkey_setting == "ctrl+shift+c"
    h._hotkey.taken.clear()                             # 그 프로그램이 꺼짐
    assert h.apply_hotkey(revert_setting=True) == "" and h._hotkey.spec == "ctrl+shift+c"


def test_failed_change_after_startup_failure_goes_back_to_previous_setting(monkeypatch):
    from app import config
    want, saved = {"v": "ctrl+shift+c"}, {}
    monkeypatch.setattr(config, "calendar_hotkey", lambda: want["v"])
    monkeypatch.setattr(config, "save_env", lambda updates, path=None: saved.update(updates))
    h = _hk_host()
    h._hotkey = ListenerStub(taken={"ctrl+shift+c", "ctrl+alt+c"})
    assert h.apply_hotkey()                             # 켤 때 실패
    want["v"] = "ctrl+alt+c"                            # 다른 조합으로 바꿨지만 그것도 못 씀
    assert "꺼져 있습니다" in h.apply_hotkey(revert_setting=True)
    assert saved == {"CALENDAR_HOTKEY": "ctrl+shift+c"} and h._hotkey_setting == "ctrl+shift+c"   # 바꾸기 전 값으로


def test_hotkey_that_failed_at_startup_is_retried_until_it_registers(monkeypatch):
    """캘린더를 껐다 바로 켜면 먼저 것이 아직 키를 쥐고 있어 등록이 실패함 → 꺼진 채로 두지 않고 조금 뒤 다시 등록"""
    from app import config
    want = {"v": "ctrl+shift+c"}
    monkeypatch.setattr(config, "calendar_hotkey", lambda: want["v"])
    monkeypatch.setattr(config, "save_env", lambda updates, path=None: pytest.fail("설정을 고쳐 적으면 안 됨"))
    h = _hk_host()
    h._retry_hotkey()                                   # 단축키가 붙기 전: 아무 일도 안 함
    h._hotkey = ListenerStub(taken={"ctrl+shift+c"})
    msg = h.apply_hotkey()
    assert "자동으로 다시 등록" in msg and h._hotkey.spec == "off"
    due, step = h._hotkey_retry
    assert step == h.HOTKEY_RETRY[0] and due > time.monotonic()
    h._hotkey.calls.clear()
    h._retry_hotkey()                                   # 아직 때가 안 됨
    assert h._hotkey.calls == []
    h._hotkey_retry = (0.0, step)                       # 때가 됨: 여전히 못 씀 → 간격을 두 배로
    h._retry_hotkey()
    assert h._hotkey.calls == [("start", "ctrl+shift+c")] and h._hotkey_retry[1] == step * 2
    h._hotkey_retry = (0.0, 20.0)
    h._retry_hotkey()
    assert h._hotkey_retry[1] == h.HOTKEY_RETRY[1]      # 가장 긴 간격을 넘지 않음
    h._hotkey.taken.clear()                             # 먼저 켜져 있던 것이 꺼짐
    h._hotkey_retry = (0.0, 4.0)
    h._retry_hotkey()
    assert h._hotkey.spec == "ctrl+shift+c" and h._hotkey_retry is None
    h._hotkey.calls.clear()
    h._retry_hotkey()
    assert h._hotkey.calls == []                        # 등록된 뒤에는 더 하지 않음


def test_hotkey_retry_stops_when_turned_off_or_another_key_is_live(monkeypatch):
    from app import config
    want = {"v": "ctrl+shift+c"}
    monkeypatch.setattr(config, "calendar_hotkey", lambda: want["v"])
    monkeypatch.setattr(config, "save_env", lambda updates, path=None: want.update(v=updates["CALENDAR_HOTKEY"]))
    h = _hk_host()
    h._hotkey = ListenerStub(taken={"ctrl+shift+c"})
    assert h.apply_hotkey() and h._hotkey_retry is not None
    want["v"] = "off"                                   # 설정에서 끔 → 저장할 때 다시 해 보기도 그만둠
    assert h.apply_hotkey(revert_setting=True) == "" and h._hotkey_retry is None
    want["v"] = "ctrl+alt+c"                            # 쓸 수 있는 조합으로 바꿈
    assert h.apply_hotkey(revert_setting=True) == "" and h._hotkey.spec == "ctrl+alt+c" and h._hotkey_retry is None
    want["v"] = "ctrl+shift+c"                          # 못 쓰는 조합으로 바꿈 → 쓰던 조합이 살아 있으니 다시 해 보지 않음
    assert h.apply_hotkey(revert_setting=True) and h._hotkey.spec == "ctrl+alt+c" and h._hotkey_retry is None
    h._hotkey_retry = (0.0, 2.0)                        # (남아 있었다 해도) 다른 조합이 살아 있으면 건드리지 않음
    h._hotkey.calls.clear()
    h._retry_hotkey()
    assert h._hotkey.calls == [] and h._hotkey_retry is None
