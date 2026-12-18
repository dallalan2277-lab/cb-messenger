"""캘린더 단축키 테스트 (Windows 없이: 실제 키 등록은 하지 않음)"""
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config
from app.desktop_calendar import hotkey
from app.desktop_calendar.hotkey import HotkeyListener


def test_choices_parse_to_modifier_and_key():
    assert hotkey.CHOICES == config.CALENDAR_HOTKEYS and hotkey.DEFAULT == hotkey.OFF   # 기본은 꺼짐
    assert hotkey.parse("ctrl+shift+c") == (hotkey.MOD_CONTROL | hotkey.MOD_SHIFT, ord("C"))
    assert hotkey.parse("ctrl+alt+c") == (hotkey.MOD_CONTROL | hotkey.MOD_ALT, ord("C"))
    assert hotkey.parse(" Ctrl + Shift + Space ") == (hotkey.MOD_CONTROL | hotkey.MOD_SHIFT, 0x20)
    for spec in hotkey.CHOICES:                         # 고를 수 있는 것은 모두 등록할 수 있는 꼴
        mods, vk = hotkey.parse(spec)
        assert mods & (hotkey.MOD_CONTROL | hotkey.MOD_ALT) and vk


def test_unknown_or_off_is_never_registered():
    for spec in ("off", "", None, 3, "ctrl+c", "c", "win+c", "ctrl+shift+c+x", "f9", "ctrl+shift+c\nAI_ANALYZE=fake"):
        assert hotkey.parse(spec) is None and hotkey.normalize(spec) == "off" and hotkey.label(spec) == ""


def test_label_for_screen():
    assert hotkey.label("ctrl+shift+c") == "Ctrl + Shift + C"
    assert hotkey.label("ctrl+alt+space") == "Ctrl + Alt + Space"


class FakeWindows:
    """가짜 Windows: 전역 단축키 등록부 + 스레드별 신호 대기줄. HotkeyListener.BACKEND 자리에 들어감"""
    def __init__(self, taken=()):
        self.taken = {hotkey.parse(spec) for spec in taken}     # 다른 프로그램이 쓰는 조합
        self.registered = {}                                    # 스레드 번호 → (수식 키, 가상 키)
        self.queues = {}
        self.slow = 0.0                                         # 등록이 이만큼 걸림
        self.lock = threading.Lock()

    def __call__(self):
        return FakeBackend(self)

    def press(self, tid, ours=True):
        self.queues[tid].put("hotkey" if ours else "other")


class FakeBackend:
    def __init__(self, win):
        self.win = win

    def thread_id(self):
        return threading.get_ident()

    def register(self, mods, vk):
        if self.win.slow:
            time.sleep(self.win.slow)
        combo = (mods, vk)
        with self.win.lock:
            if combo in self.win.taken or combo in self.win.registered.values():
                return False
            self.win.queues[self.thread_id()] = queue.Queue()
            self.win.registered[self.thread_id()] = combo
            return True

    def unregister(self):
        with self.win.lock:
            self.win.registered.pop(self.thread_id(), None)

    def wait(self):
        got = self.win.queues[self.thread_id()].get(timeout=5)
        return None if got == "quit" else got == "hotkey"

    def post_quit(self, tid):
        q = self.win.queues.get(tid)
        if q is None:
            return False
        q.put("quit")
        return True


def _listener(on_press=lambda: None, **kw):
    lst = HotkeyListener(on_press)
    lst.BACKEND = FakeWindows(**kw)
    return lst, lst.BACKEND


def _wait_until(cond, seconds=2.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_listener_registers_calls_back_and_unregisters():
    hits = []
    lst, win = _listener(lambda: hits.append(1))
    assert lst.spec == "off" and lst.start("off") is False and lst.start("이상한 값") is False
    assert win.registered == {}
    assert lst.start("ctrl+shift+c") is True and lst.spec == "ctrl+shift+c"
    tid = lst._tid
    assert win.registered == {tid: hotkey.parse("ctrl+shift+c")}
    win.press(tid, ours=False)                          # 우리 단축키가 아닌 신호는 무시
    win.press(tid)
    win.press(tid)
    assert _wait_until(lambda: len(hits) == 2)
    lst.stop()
    lst.stop()                                          # 여러 번 불러도 됨
    assert lst.spec == "off" and win.registered == {}   # 해제까지 끝남


def test_listener_restart_releases_old_key_first():
    lst, win = _listener()
    assert lst.start("ctrl+shift+c") and lst.start("ctrl+alt+c") and lst.spec == "ctrl+alt+c"
    assert list(win.registered.values()) == [hotkey.parse("ctrl+alt+c")]
    lst.stop()


def test_listener_reports_key_taken_by_another_program():
    lst, win = _listener(taken=("ctrl+shift+c",))
    assert lst.start("ctrl+shift+c") is False and lst.spec == "off" and win.registered == {}
    other = HotkeyListener(lambda: None)                # 같은 Windows 에서 다른 프로그램이 먼저 등록한 경우
    other.BACKEND = win
    assert other.start("ctrl+alt+c") is True
    assert lst.start("ctrl+alt+c") is False and lst.spec == "off"
    other.stop()
    assert lst.start("ctrl+alt+c") is True              # 그쪽이 놓으면 쓸 수 있음
    lst.stop()


def test_listener_survives_failing_callback():
    hits = []

    def boom():
        hits.append(1)
        raise RuntimeError("눌렀을 때 동작 실패")

    lst, win = _listener(boom)
    assert lst.start("ctrl+shift+c")
    win.press(lst._tid)
    win.press(lst._tid)
    assert _wait_until(lambda: len(hits) == 2)          # 한 번 실패해도 단축키는 계속 살아 있음
    lst.stop()


def test_late_registration_is_released_not_orphaned():
    """등록이 너무 오래 걸려 포기했는데 뒤늦게 등록되면, 아무도 해제하지 못하는 등록이 남으면 안 됨"""
    lst, win = _listener()
    lst.WAIT = 0.05
    win.slow = 0.3
    assert lst.start("ctrl+shift+c") is False and lst.spec == "off"
    assert _wait_until(lambda: any(t.name == "calendar-hotkey" for t in threading.enumerate()) is False)
    assert win.registered == {}
    win.slow = 0.0
    assert lst.start("ctrl+shift+c") is True            # 같은 조합을 다시 등록할 수 있음
    lst.stop()


def test_backend_error_means_no_hotkey_not_a_crash():
    lst = HotkeyListener(lambda: None)

    def broken():
        raise OSError("Windows 가 아님")

    lst.BACKEND = broken
    assert lst.start("ctrl+shift+c") is False and lst.spec == "off"


def test_setting_default_and_fresh_read(monkeypatch, tmp_path):
    monkeypatch.delenv("CALENDAR_HOTKEY", raising=False)
    env_file = tmp_path / "설정.env"
    monkeypatch.setattr(config, "ENV_PATH", env_file)
    assert config.Settings().calendar_hotkey == "off" and config.calendar_hotkey() == "off"   # 기본은 꺼짐
    monkeypatch.setenv("CALENDAR_HOTKEY", "Ctrl+Shift+C")
    assert config.Settings().calendar_hotkey == "ctrl+shift+c" and config.calendar_hotkey() == "ctrl+shift+c"
    monkeypatch.setenv("CALENDAR_HOTKEY", "f9")         # 모르는 값이면 기본값
    assert config.Settings().calendar_hotkey == "off"
    env_file.write_text("CALENDAR_HOTKEY= Ctrl+Alt+Space \n", encoding="utf-8")   # 설정 창이 방금 저장한 값이 먼저
    assert config.calendar_hotkey() == "ctrl+alt+space"
