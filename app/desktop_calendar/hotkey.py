"""캘린더를 꺼내고 내리는 단축키 (어느 프로그램을 쓰는 중이든 먹는 Windows 전역 단축키).

- 키는 정해 둔 몇 가지 중에서 고름(CHOICES). 설정 값은 .env 의 CALENDAR_HOTKEY, "off" 면 안 씀
- 키보드 전체를 엿보는 방식(훅)이 아니라 Windows 에 '이 조합만 알려 달라'고 등록함(RegisterHotKey)
  → 다른 프로그램이 이미 등록한 조합이면 등록이 실패하고, 그때는 그 사실만 알림
- 등록한 스레드가 신호(WM_HOTKEY)를 받으므로 등록·대기·해제를 스레드 하나가 맡음

parse · label 은 순수 함수. Windows 를 부르는 곳은 WinBackend 하나뿐이고(ctypes 는 그 안에서만 import),
테스트는 HotkeyListener.BACKEND 를 가짜로 바꿔 실제 키를 등록하지 않고 흐름을 확인함.
"""
from __future__ import annotations

import logging
import threading

from ..config import CALENDAR_HOTKEY_DEFAULT, CALENDAR_HOTKEY_OFF, CALENDAR_HOTKEYS

log = logging.getLogger(__name__)

# 고를 수 있는 조합은 config 에 있음 (한글·엑셀 등이 흔히 쓰는 기능키 하나짜리·Windows 키 조합은 넣지 않음)
OFF, DEFAULT, CHOICES = CALENDAR_HOTKEY_OFF, CALENDAR_HOTKEY_DEFAULT, CALENDAR_HOTKEYS

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
_MODS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT}
_MOD_LABELS = (("ctrl", "Ctrl"), ("alt", "Alt"), ("shift", "Shift"))
_KEYS = {"space": 0x20}
_KEY_LABELS = {"space": "Space"}
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
HOTKEY_ID = 0x7A11


def normalize(spec) -> str:
    """설정 값 → 정해 둔 조합 중 하나 또는 "off". 모르는 값은 "off" (엉뚱한 키를 등록하지 않게)"""
    v = spec.strip().lower().replace(" ", "") if isinstance(spec, str) else ""
    return v if v in CHOICES else OFF


def parse(spec) -> tuple[int, int] | None:
    """"ctrl+shift+c" → (수식 키 비트, 가상 키 코드). 안 쓰거나 모르는 값이면 None"""
    v = normalize(spec)
    if v == OFF:
        return None
    *mods, key = v.split("+")
    bits = 0
    for m in mods:
        bits |= _MODS[m]
    vk = _KEYS.get(key) or (ord(key.upper()) if len(key) == 1 and key.isalnum() and key.isascii() else 0)
    return (bits, vk) if bits and vk else None


def label(spec) -> str:
    """화면에 보여 줄 이름: "ctrl+shift+c" → "Ctrl + Shift + C". 안 쓰면 빈 글"""
    v = normalize(spec)
    if v == OFF:
        return ""
    *mods, key = v.split("+")
    parts = [text for name, text in _MOD_LABELS if name in mods]
    parts.append(_KEY_LABELS.get(key, key.upper()))
    return " + ".join(parts)


class WinBackend:
    """Windows 를 부르는 부분. 인자 형을 정해 둔 전용 핸들을 씀 (64비트에서 값이 잘리지 않게,
    다른 코드가 쓰는 ctypes.windll 의 설정은 건드리지 않게). 등록·대기·해제는 같은 스레드에서 불러야 함."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        pmsg = ctypes.POINTER(wintypes.MSG)
        u.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
        u.RegisterHotKey.restype = wintypes.BOOL
        u.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
        u.UnregisterHotKey.restype = wintypes.BOOL
        u.PeekMessageW.argtypes = (pmsg, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
        u.PeekMessageW.restype = wintypes.BOOL
        u.GetMessageW.argtypes = (pmsg, wintypes.HWND, wintypes.UINT, wintypes.UINT)
        u.GetMessageW.restype = ctypes.c_int
        u.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        u.PostThreadMessageW.restype = wintypes.BOOL
        k.GetCurrentThreadId.argtypes = ()
        k.GetCurrentThreadId.restype = wintypes.DWORD
        self._u, self._k, self._byref, self._msg = u, k, ctypes.byref, wintypes.MSG()

    def thread_id(self) -> int:
        return int(self._k.GetCurrentThreadId())

    def register(self, mods: int, vk: int) -> bool:
        self._u.PeekMessageW(self._byref(self._msg), None, 0, 0, 0)     # 이 스레드의 신호 대기줄을 먼저 만듦
        return bool(self._u.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk))

    def unregister(self):
        self._u.UnregisterHotKey(None, HOTKEY_ID)

    def wait(self):
        """다음 신호까지 기다림 → 우리 단축키면 True, 다른 신호면 False, 끝내라는 신호(또는 오류)면 None"""
        if self._u.GetMessageW(self._byref(self._msg), None, 0, 0) <= 0:
            return None
        return self._msg.message == WM_HOTKEY and self._msg.wParam == HOTKEY_ID

    def post_quit(self, tid: int) -> bool:
        """tid 스레드의 wait() 를 끝냄 (다른 스레드에서 부름)"""
        return bool(self._u.PostThreadMessageW(tid, WM_QUIT, 0, 0))


class HotkeyListener:
    """단축키 하나를 등록해 두고, 눌리면 on_press() 를 부름 (등록한 스레드에서 부름).

    start(spec) → 등록됐으면 True. 이미 다른 프로그램이 쓰는 조합이면 False 이고 아무것도 등록되지 않음.
    stop() 은 여러 번 불러도 되고, start 를 다시 부르면 앞의 것을 해제한 뒤 새로 등록함."""
    WAIT = 3.0
    BACKEND = WinBackend       # 테스트는 가짜로 바꿈

    def __init__(self, on_press):
        self._on_press = on_press
        self._lock = threading.Lock()
        self._thread = None
        self._tid = 0
        self.spec = OFF          # 지금 등록돼 있는 조합 ("off" = 없음)

    def start(self, spec) -> bool:
        with self._lock:
            self._stop()
            parsed = parse(spec)
            if parsed is None:
                return False
            ready, result = threading.Event(), {}
            t = threading.Thread(target=self._run, args=(parsed, ready, result), daemon=True, name="calendar-hotkey")
            t.start()
            if not ready.wait(self.WAIT):
                # 너무 늦음: 뒤늦게 등록돼 아무도 해제하지 못하는 일이 없게, 표시를 남기고 끝내라는 신호도 보냄
                result["abandoned"] = True
                self._post_quit(int(result.get("tid") or 0))
                return False
            if not result.get("ok"):
                return False
            self._thread, self._tid, self.spec = t, int(result.get("tid") or 0), normalize(spec)
            return True

    def stop(self):
        with self._lock:
            self._stop()

    def _stop(self):
        t, tid = self._thread, self._tid
        self._thread, self._tid, self.spec = None, 0, OFF
        if t is None:
            return
        self._post_quit(tid)
        if t is not threading.current_thread():
            t.join(self.WAIT)
            if t.is_alive():
                log.warning("단축키 스레드가 제때 끝나지 않았습니다 (눌렀을 때의 동작이 오래 걸리는 중).")

    def _post_quit(self, tid: int):
        if not tid:
            return
        try:
            self.BACKEND().post_quit(tid)
        except Exception as e:  # noqa: BLE001
            log.debug("단축키 해제 신호: %s", e)

    def _run(self, parsed, ready, result):
        mods, vk = parsed
        backend = None
        try:
            backend = self.BACKEND()
            result["tid"] = int(backend.thread_id())
            result["ok"] = bool(backend.register(mods, vk))
        except Exception as e:  # noqa: BLE001  (Windows 가 아니거나 ctypes 오류)
            log.debug("단축키 등록: %s", e)
            result["ok"] = False
        ready.set()
        if not result["ok"]:
            return
        try:
            while not result.get("abandoned"):
                got = backend.wait()
                if got is None:
                    break
                if got:
                    try:
                        self._on_press()
                    except Exception as e:  # noqa: BLE001  (한 번 실패해도 단축키는 계속 살아 있게)
                        log.warning("단축키 동작을 하지 못했습니다: %s", e)
        finally:
            try:
                backend.unregister()
            except Exception as e:  # noqa: BLE001
                log.debug("단축키 해제: %s", e)
