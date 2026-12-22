"""[밀린 쪽지 가져오기]: 메신저 목록에서 안 읽은 쪽지·미리보기만 있는 쪽지를 하나씩 열어 원문을 읽고 닫음.

**사용자가 버튼을 눌렀을 때만** 돕니다 (CLAUDE.md '지켜야 할 규칙'의 예외 하나). 저절로 부르는 코드를 넣지 마세요.
- 하는 일: 쪽지함 탭 바꾸기 · 쪽지 줄의 제목 자리를 두 번 누르기 · 열린 보기 창을 읽고 닫기. 답장·삭제·글자 입력은 없음
- 쪽지 줄은 UI 자동화의 Invoke 로는 선택만 되고 안 열림(2026-12-22 확인) → 진짜 마우스 두 번 누르기를 씀
- 마우스를 올리면 줄의 오른쪽 위에 [수신자보기] [삭제] 가 나타나고 줄 이름의 시각도 그 글자로 바뀜
  → 왼쪽 아래 제목 자리만 누르고, 누르기 직전에 목록을 새로 읽어 그 자리에 있는 단추가 그 쪽지 줄 하나뿐인지
  (시각을 뺀 이름과 자리로) 확인함
- 모르는 창이 뜨거나, 메신저가 가려지거나, 사용자가 마우스를 움직이면 바로 멈춤

판단(Fetcher)과 실제 창(Screen)을 나눠, 테스트는 가짜 화면으로 함.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Callable, NamedTuple

from .eztalk_parse import clean_text, parse_view, sent_time, tree_texts

log = logging.getLogger(__name__)

BUTTON, EDIT, HYPERLINK, MENU_ITEM = 50000, 50004, 50005, 50011
TABS = ("미확인", "전체", "받음", "보냄", "예약")
ROW_HEAD = "받은쪽지"
DANGER = "[삭제]"
VIEW = "TFrmViewNote"
# 쪽지를 여는 동안 새로 보여도 되는 창 (그 밖의 창이 뜨면 멈춤)
KNOWN = (VIEW, "TFrmAlarm", "TFrmShadow", "TFrmFoo", "TFrmEzMaru", "TApplication",
         "tooltips_class32", "THintWindow", "TTntHintWindow")
MAX_NOTES = 60          # 한 번에 여는 최대 수
_ROW_TIME = r"(?:(?:오늘|어제|그제|(?:\d{4}년)?\d{1,2}월\d{1,2}일)\s*)?\d{1,2}시\s*\d{1,2}분"


class Stop(Exception):
    """더 하지 않고 멈춤 (글 = 화면에 보여 줄 이유)"""


class Node(NamedTuple):
    kind: int
    name: str
    rect: tuple          # (왼쪽, 위, 오른쪽, 아래)
    kids: list
    el: object = None


def nodes(tree):
    """(부품, 그 위 부품) 을 문서 순서로"""
    stack = [(tree, None)]
    while stack:
        n, up = stack.pop()
        yield n, up
        stack.extend((k, n) for k in reversed(n.kids))


def _tight(s):
    return re.sub(r"\s+", "", clean_text(s))


class Row:
    """목록의 쪽지 한 줄: '받은쪽지 이름 [직위] 오늘 09시30분 제목…'"""

    def __init__(self, node: Node, box: tuple):
        self.node, self.box = node, box        # box: 목록 칸(스크롤 영역)
        text = clean_text(node.name.replace("\xa0", " "))
        m = re.search(_ROW_TIME, text)
        self.time_text = m.group(0) if m else ""
        head = text[len(ROW_HEAD):m.start() if m else None]
        self.sender = re.split(r"\s*\[", head.strip(), maxsplit=1)[0].strip()
        self.key = _tight(text)
        self.plain = _tight(re.sub(_ROW_TIME + r"|\[수신자보기\]|\[삭제\]", "", text))   # 시각·단추 글자를 뺀 것
        self.danger = DANGER in _tight(text)

    def spot(self):
        """누를 자리: 제목이 있는 왼쪽 아래 ([삭제]는 오른쪽 위 1/3 안에 나타남)"""
        left, top, right, bottom = self.node.rect
        w, h = right - left, bottom - top
        if w < 200 or h < 30:
            return None
        return left + int(w * 0.36), top + int(h * 0.76)

    def visible(self):
        p = self.spot()
        return bool(p) and self.box[0] <= p[0] < self.box[2] and self.box[1] <= p[1] < self.box[3]

    def when(self, now=None):
        """받은 시각 (모르면 None)"""
        t = sent_time(self.time_text, now)
        for word, days in (("어제", 1), ("그제", 2)):
            if t and word in self.time_text:
                day = (now or datetime.now()) - timedelta(days=days)
                t = t.replace(year=day.year, month=day.month, day=day.day)
        return t


class Report:
    def __init__(self):
        self.total = self.got = self.secure = self.failed = self.missing = 0
        self.stopped = ""

    def text(self) -> str:
        out = []
        if self.total:
            out.append(f"{self.total}건 중 {self.got}건을 가져왔어요.")
        elif not self.stopped and not self.missing:
            out.append("밀린 쪽지가 없어요.")
        if self.secure:
            out.append(f"{self.secure}건은 보안 쪽지라 메신저에서 직접 확인해 주세요.")
        if self.failed:
            out.append(f"{self.failed}건은 읽지 못했어요. 메신저에서 직접 확인해 주세요.")
        if self.missing:
            out.append(f"미리보기만 있는 {self.missing}건은 메신저 목록에서 찾지 못했어요.")
        if self.stopped:
            out.append(self.stopped)
        return " ".join(out)


def _part_of(preview: str, full: str) -> bool:
    """미리보기가 전체 글에서 뒤가 잘렸거나 목록·링크만 빠진 것인지 (남은 글자는 모두 차례대로 전체 글에 있어야 함)"""
    if not preview or full.startswith(preview):
        return True
    if len(preview) < 8 or preview[:8] != full[:8]:
        return False
    rest = iter(full)
    return all(ch in rest for ch in preview)


def match_preview(previews: list[dict], sender: str, when: datetime | None, body_key: str = "") -> dict | None:
    """미리보기만 저장된 쪽지 중 이것과 같은 것. body_key 를 주면 글도 견줌"""
    best, best_gap = None, None
    for p in previews:
        if _tight(p["sender"]) != _tight(sender):
            continue
        if len(p.get("key") or "") >= 15 and body_key.startswith(p["key"]):
            return p             # 컴퓨터를 늦게 켜 알림이 늦게 뜬 것: 시각은 달라도 글이 같음
        try:
            gap = abs((datetime.fromisoformat(p["received_at"]) - when).total_seconds()) if when else None
        except (TypeError, ValueError):
            gap = None
        if gap is None or gap > 180:
            continue
        if body_key and not _part_of(p.get("key") or "", body_key):
            continue
        if best is None or gap < best_gap:
            best, best_gap = p, gap
    return best


class Fetcher:
    def __init__(self, screen, on_note: Callable[[dict], None], progress: Callable[[Report, int], None] = lambda r, n: None,
                 between: Callable[[], None] = lambda: None, cancelled: Callable[[], bool] = lambda: False):
        """on_note(ev): 읽은 쪽지 하나. between(): 쪽지 사이마다 (그동안 뜬 알림 창 읽기). cancelled(): 멈추기를 눌렀는지"""
        self.s, self.on_note, self.progress, self.between, self.cancelled = screen, on_note, progress, between, cancelled
        self.rep = Report()
        self.done: set[str] = set()
        self.done_plain: set[str] = set()
        self.opened = 0
        self.bad_streak = 0
        self.base: set[int] = set()

    # ---------- 전체 흐름 ----------
    def run(self, waiting: Callable[[], list[dict]] = lambda: []) -> Report:
        """waiting(): 아직 미리보기만 있는 쪽지들 (안 읽은 쪽지를 연 뒤에 다시 물어봄)"""
        first = None
        minimized = False
        try:
            minimized = self.s.prepare()
            if any(c.startswith(VIEW) for c in self.s.windows().values()):
                raise Stop("열려 있는 쪽지 창을 닫고 다시 눌러 주세요.")
            self.base = set(self.s.windows())
            first = self._selected(self.s.tree())
            self._tab("미확인")
            self._open_all(lambda row: True)
            if self.opened:                      # 여는 사이 새로 온 것이 있으면 한 번 더
                self._tab("미확인")
                self._open_all(lambda row: True)
            left = waiting()
            if left:
                self._tab("받음")
                found: set = set()

                def wanted(row):          # (연 것은 waiting() 에서 빠지므로 같은 것을 또 찾지 않음)
                    p = match_preview(waiting(), row.sender, row.when())
                    if p:
                        found.add(p["id"])
                    return bool(p)

                self._open_all(wanted)
                self.rep.missing = len([p for p in left if p["id"] not in found])
        except Stop as e:
            self.rep.stopped = str(e)
        except Exception as e:  # noqa: BLE001  (메신저가 꺼짐 등 — 그때까지 읽은 것은 그대로 알림)
            log.warning("밀린 쪽지 가져오기 오류: %s", type(e).__name__)
            self.rep.stopped = "메신저를 읽다가 문제가 생겨 멈췄어요. 메신저를 확인하고 다시 눌러 주세요."
        try:
            if first and not self._strangers():
                node = self._tabs(self.s.tree()).get(first)
                if node:
                    self.s.invoke(node)          # 보고 있던 탭으로 되돌림
        except Exception:  # noqa: BLE001  (되돌리기는 안 돼도 결과는 알려야 함)
            pass
        try:
            self.s.finish(minimized)
        except Exception:  # noqa: BLE001
            pass
        return self.rep

    def _check(self):
        if self.cancelled():
            raise Stop("멈췄어요.")
        if self._strangers():
            raise Stop("모르는 창이 떠서 멈췄어요. 메신저를 확인해 주세요.")

    # ---------- 목록 ----------
    @staticmethod
    def _tabs(tree) -> dict[str, Node]:
        out: dict[str, Node] = {}
        for n, _ in nodes(tree):
            name = _tight(n.name)
            if n.kind == BUTTON and name in TABS and name not in out:
                out[name] = n
        return out if "미확인" in out and "받음" in out else {}

    def _selected(self, tree) -> str:
        """고른 탭 (고른 탭만 칸이 더 큼). 못 가르면 빈 글"""
        size = {k: n.rect[3] - n.rect[1] for k, n in self._tabs(tree).items()}
        big = [k for k, v in size.items() if v == max(size.values())]
        return big[0] if len(big) == 1 else ""

    def _tab(self, name: str):
        self._check()
        node = self._tabs(self.s.tree()).get(name)
        if not node:
            raise Stop("메신저에서 쪽지 목록 화면을 연 다음 다시 눌러 주세요.")
        self.s.invoke(node)
        end = self.s.now() + 6
        last = None
        while self.s.now() < end:                # 고른 탭으로 바뀌고 목록이 더 안 바뀔 때까지
            self.s.sleep(0.3)
            tree = self.s.tree()
            now = [r.key for r in self._rows(tree)]
            if self._selected(tree) == name and now == last:
                return
            last = now
        raise Stop("메신저 쪽지 목록을 바꾸지 못했어요. 잠시 뒤 다시 눌러 주세요.")

    @staticmethod
    def _rows(tree) -> list[Row]:
        # 보이는 곳 = 바로 위 목록 칸과 창이 겹치는 곳. (더 위 칸들은 아래 칸보다 작게 적힌 것이 있어 견주지 않음.
        # 화면 밖 줄은 자리가 (0,0,0,0) 으로 나옴 — 2026-12-22 실제 창)
        w = tree.rect
        return [Row(n, (max(w[0], up.rect[0]), max(w[1], up.rect[1]), min(w[2], up.rect[2]), min(w[3], up.rect[3])))
                for n, up in nodes(tree)
                if up is not None and n.kind == BUTTON and clean_text(n.name).startswith(ROW_HEAD)]

    def _open_all(self, want: Callable[[Row], bool]):
        while True:
            rows = [r for r in self._rows(self.s.tree()) if r.key not in self.done
                    and not (r.danger and r.plain in self.done_plain) and want(r)]
            if not rows:
                return
            self._check()
            if self.opened >= MAX_NOTES:
                raise Stop(f"한 번에 {MAX_NOTES}건까지만 가져와요. 남은 것은 다시 눌러 주세요.")
            self.rep.total = max(self.rep.total, self.opened + len(rows))
            self.progress(self.rep, self.opened)
            row = next((r for r in rows if r.visible()), rows[0])
            self.done.add(row.key)
            self.done_plain.add(row.plain)
            self.opened += 1
            if self._open(row):
                self.bad_streak = 0
            else:
                self.rep.failed += 1
                self.bad_streak += 1
                if self.bad_streak >= 2:
                    raise Stop("쪽지가 열리지 않아 멈췄어요.")
            self.progress(self.rep, self.opened)
            self.between()

    # ---------- 쪽지 하나 ----------
    def _find(self, key: str) -> tuple[Row | None, Node]:
        tree = self.s.tree()
        same = [r for r in self._rows(tree) if r.key == key]
        return (same[0] if same else None), tree

    def _open(self, row: Row) -> bool:
        self._late()
        if row.danger:          # 마우스가 올라가 있던 줄 등: [삭제] 가 이미 보이는 줄은 건드리지 않음
            return False
        for _ in range(3):
            if row.visible():
                break
            self.s.scroll(row.node)
            self.s.sleep(0.25)
            row, _tree = self._find(row.key)
            if row is None:
                return False
        if not row.visible() or row.danger:
            return False
        if not self._press(row):
            return False
        hwnd = self._wait_view()
        return bool(hwnd) and self._take(hwnd)

    def _late(self):
        """앞에서 안 열린 줄 알았는데 늦게 뜬 쪽지 창: 마저 읽고 닫음 (다음 쪽지의 창으로 착각하지 않게)"""
        for h, c in self.s.windows().items():
            if h not in self.base and c.startswith(VIEW) and self._take(h):
                self.rep.failed = max(0, self.rep.failed - 1)

    def _take(self, hwnd: int) -> bool:
        """열린 쪽지 창 하나를 읽고 닫아서 넘김. 못 읽었으면 False"""
        ev = self._read(hwnd)
        self._close(hwnd)
        if ev is None:
            return False
        if ev["secure"]:
            self.rep.secure += 1
            return True
        if not ev["ok"]:
            return False
        self.rep.got += 1
        self.on_note(ev)
        return True

    def _press(self, row: Row) -> bool:
        spot = row.spot()

        def safe():
            """누르기 직전: 그 자리의 단추가 그 쪽지 줄 하나뿐인지 목록을 새로 읽어 확인"""
            if self.cancelled() or self._strangers():
                return False
            tree = self.s.tree()
            if not any(r.plain == row.plain and r.node.rect == row.node.rect and r.visible() for r in self._rows(tree)):
                return False
            x, y = spot
            hit = [n for n, _ in nodes(tree) if n.kind in (BUTTON, HYPERLINK, MENU_ITEM, EDIT)
                   and n.rect[0] <= x < n.rect[2] and n.rect[1] <= y < n.rect[3]]
            return len(hit) == 1 and hit[0].rect == row.node.rect

        for again in (True, False):
            why = self.s.double_click(spot, safe)
            if why == "ok":
                return True
            self._check()
            if why == "moved":                    # 사용자가 마우스를 쓰려는 것 → 다시 뺏지 않음
                raise Stop("마우스가 움직여서 멈췄어요. 다시 누르고 잠깐만 그대로 두세요.")
            if why == "covered":
                if not again:
                    raise Stop("메신저가 다른 창에 가려져 있어 멈췄어요. 메신저가 보이게 두고 다시 눌러 주세요.")
                self.s.front()
            self.s.sleep(0.4)
        return False                              # 목록이 바뀌어 자리가 달라짐

    def _strangers(self) -> list[str]:
        return [c for h, c in self.s.windows().items() if h not in self.base and not c.startswith(KNOWN)]

    def _wait_view(self) -> int:
        end = self.s.now() + 6
        while self.s.now() < end:
            if self._strangers():
                raise Stop("모르는 창이 떠서 멈췄어요. 메신저를 확인해 주세요.")
            for h, c in self.s.windows().items():
                if h not in self.base and c.startswith(VIEW):
                    return h
            self.s.sleep(0.05)
        return 0

    def _read(self, hwnd: int) -> dict | None:
        """글자가 다 채워져 두 번 연달아 같게 읽힐 때까지 (최대 8초)"""
        end, last, ev = self.s.now() + 8, None, None
        while self.s.now() < end:
            tree = self.s.view_tree(hwnd)
            ev = parse_view(tree_texts(tree), tree)
            now = (ev["ok"], ev["secure"], ev["body"], ev["time"])
            if now == last and (ev["secure"] or (ev["ok"] and ev["time"])):
                return ev
            last = now
            if self._strangers():
                raise Stop("모르는 창이 떠서 멈췄어요. 메신저를 확인해 주세요.")
            self.s.sleep(0.15)
        return ev

    def _close(self, hwnd: int):
        self.s.close(hwnd)
        end = self.s.now() + 4
        while self.s.now() < end:
            if hwnd not in self.s.windows():
                return
            self.s.sleep(0.05)
        raise Stop("쪽지 창이 닫히지 않아 멈췄어요. 메신저를 확인해 주세요.")


class Screen:
    """실제 메신저 창 (Windows 전용). UI 자동화가 준비된 스레드에서 만들 것"""

    MAIN = "TFrmEzMaru.UnicodeClass"

    def __init__(self, collector):
        self.c, self.ct, self.wt = collector, collector.ct, collector.wt
        self.main = 0
        self._dpi = None
        self._rest = None            # 우리가 마우스를 마지막으로 돌려놓은 자리 (달라졌으면 사용자가 움직인 것)
        self.u, w = self.ct.WinDLL("user32"), self.wt
        for name, res, *args in (
                ("IsIconic", w.BOOL, w.HWND), ("ShowWindow", w.BOOL, w.HWND, self.ct.c_int),
                ("SetForegroundWindow", w.BOOL, w.HWND), ("WindowFromPoint", w.HWND, w.POINT),
                ("PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM), ("GetAncestor", w.HWND, w.HWND, w.UINT)):
            fn = getattr(self.u, name)
            fn.restype, fn.argtypes = res, list(args)

    now = staticmethod(time.time)
    sleep = staticmethod(time.sleep)

    def windows(self) -> dict[int, str]:
        out: dict[int, str] = {}

        def cb(hwnd, _):
            if self.u.IsWindowVisible(hwnd) and self.c._process_name(hwnd) == self.c.process:
                out[int(hwnd)] = self.c._str(self.u.GetClassNameW, hwnd)
            return True

        self.u.EnumWindows(self.c.PROC(cb), 0)
        return out

    def prepare(self) -> bool:
        """메신저를 앞으로. 최소화돼 있던 것을 폈으면 True"""
        self.main = next((h for h, c in self.windows().items() if c == self.MAIN), 0)
        if not self.main:
            raise Stop("메신저 창이 안 보여요. 메신저를 화면에 띄워 놓고 다시 눌러 주세요.")
        try:      # 화면 배율과 관계없이 창 좌표와 마우스 좌표가 같게
            fn = self.u.SetThreadDpiAwarenessContext
            fn.restype, fn.argtypes = self.ct.c_void_p, [self.ct.c_void_p]
            self._dpi = fn(self.ct.c_void_p(-4))
        except AttributeError:
            pass
        minimized = bool(self.u.IsIconic(self.main))
        if minimized:
            self.u.ShowWindow(self.main, 9)
            time.sleep(0.5)
        self.front()
        self._park()
        return minimized

    def _park(self):
        """마우스가 메신저 위에 있으면 제목 줄로 비켜 둠 (목록 위에 있으면 그 줄에 [삭제] 가 떠 있음)"""
        if self._on_main(*self._cursor()):
            r = self.wt.RECT()
            self.u.GetWindowRect(self.wt.HWND(self.main), self.ct.byref(r))
            self.u.SetCursorPos((r.left + r.right) // 2, r.top + 8)
            time.sleep(0.3)

    def front(self):
        self.u.SetForegroundWindow(self.main)
        time.sleep(0.2)

    def finish(self, minimized: bool):
        if minimized and self.main:
            self.u.ShowWindow(self.main, 6)
        if self._dpi:
            self.u.SetThreadDpiAwarenessContext(self.ct.c_void_p(self._dpi))

    def tree(self) -> Node:
        import uiautomation as auto
        client = auto.uiautomation._AutomationClient.instance().IUIAutomation
        req = client.CreateCacheRequest()
        for prop in (30001, 30003, 30005):       # BoundingRectangle, ControlType, Name
            req.AddProperty(prop)
        req.TreeScope = 7
        req.TreeFilter = client.RawViewCondition

        def conv(el):
            r, kids = el.CachedBoundingRectangle, el.GetCachedChildren()
            return Node(el.CachedControlType, el.CachedName or "", (r.left, r.top, r.right, r.bottom),
                        [conv(kids.GetElement(i)) for i in range(kids.Length)] if kids else [], el)

        return conv(client.ElementFromHandleBuildCache(self.main, req))

    @staticmethod
    def _control(node):
        import uiautomation as auto
        return auto.Control.CreateControlFromElement(node.el)

    def invoke(self, node: Node):
        pattern = self._control(node).GetPattern(10000)
        if pattern:
            pattern.Invoke(waitTime=0)

    def scroll(self, node: Node):
        pattern = self._control(node).GetPattern(10017)     # 없으면 그대로 둠 → 안 보이는 줄은 '못 읽음' 으로 알림
        if pattern:
            pattern.ScrollIntoView(waitTime=0)

    def view_tree(self, hwnd: int):
        return self.c.read_tree(hwnd)

    def close(self, hwnd: int):
        self.u.PostMessageW(hwnd, 0x10, 0, 0)     # WM_CLOSE: 그 창만 닫음

    def _cursor(self):
        p = self.wt.POINT()
        self.u.GetCursorPos(self.ct.byref(p))
        return p.x, p.y

    def _on_main(self, x, y) -> bool:
        top = self.u.WindowFromPoint(self.wt.POINT(x, y))
        return bool(top) and self.u.GetAncestor(top, 2) == self.main

    def double_click(self, spot, safe: Callable[[], bool]) -> str:
        """'ok' · 'covered'(가려짐) · 'moved'(마우스가 움직임) · 'changed'(그 자리가 그 줄이 아님)"""
        old = self._cursor()
        if self._rest and max(abs(old[0] - self._rest[0]), abs(old[1] - self._rest[1])) > 10:
            return "moved"                        # 쪽지를 읽는 사이 사용자가 마우스를 움직임
        self._rest = old
        self.u.SetCursorPos(*spot)
        time.sleep(0.12)
        try:
            if not self._on_main(*spot):
                return "covered"
            if not safe():
                return "changed"
            if self._cursor() != tuple(spot):
                return "moved"
            if not self._on_main(*spot):
                return "covered"
            down, up = (8, 16) if self.u.GetSystemMetrics(23) else (2, 4)   # 왼손잡이 설정이면 단추가 바뀌어 있음
            for _ in range(2):
                self.u.mouse_event(down, 0, 0, 0, 0)
                self.u.mouse_event(up, 0, 0, 0, 0)
                time.sleep(0.05)
            time.sleep(0.08)
            return "ok"
        finally:
            if self._cursor() == tuple(spot):     # 그 사이 사용자가 움직였으면 그대로 둠
                self.u.SetCursorPos(*old)
