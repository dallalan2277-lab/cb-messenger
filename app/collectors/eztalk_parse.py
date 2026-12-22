"""충북소통메신저(eztalk.exe) 창 글자 → 보낸 사람·본문 파싱 (순수 파이썬, Windows 아니어도 테스트 가능).

Project Monday 의 messenger_watch.py (실제 메신저로 검증된 규칙)에서 가져왔습니다.
- 알림 창(TFrmAlarm):  [..., 종류(쪽지…), 시각, 보낸 사람, 본문…]
- 쪽지 보기 창(TFrmViewNote): '보낸사람 :' 줄 + 머리글 → 본문 전체 덩어리 → 줄별 조각
- 보안 쪽지("보안"·"비밀번호" 표시)는 내용을 쓰지 않음
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timedelta

_ZERO = dict.fromkeys(map(ord, "﻿​‌‍⁠"), None)  # 보이지 않는 글자
TIME_RE = re.compile(r"\d{1,2}\s*(?::|시)\s*\d{1,2}")
KIND_RE = re.compile(r"^(쪽지|메시지|메세지|대화|공지|알림)")
LABELS = ("보낸", "받는", "수신", "받은쪽지", "보낸쪽지", "받은 쪽지", "보낸 쪽지")
NOT_BODY = {"님", "님의", "님이", "님께"}
SECURE_WORDS = ("보안", "비밀번호")
LOCKED_RE = re.compile(r"보안\s*쪽지|비밀번호를?\s*(?:입력|넣)")   # 본문 자리에 이런 안내만 짧게 있으면 잠긴 보안 쪽지

SENDER_LABEL_RE = re.compile(r"^보낸\s*사람\s*[:：]?\s*(.*)$")
TAG_RE = re.compile(r"^(?:받은|보낸)\s*쪽지\s*(.*)$")
TIME_ONLY_RE = re.compile(r"^\(?\s*(?:\d{2,4}\s*[./년]\s*)?\d{1,2}\s*[./월]\s*\d{1,2}\s*일?\s*\d{1,2}\s*(?::|시)\s*\d{1,2}\s*분?\s*\)?$")
NAME_HEAD_RE = re.compile(r"^([가-힣A-Za-z][가-힣A-Za-z0-9·.\s]{0,14}?)\s*(?:[-–—]\s*\(|\(|\s[-–—]\s)")


def clean_text(s):
    return (s or "").translate(_ZERO).strip()


def tidy_list(texts):
    """보이지 않는 글자를 지우고, 빈 것과 바로 앞과 같은 것을 뺌"""
    out = []
    for t in texts:
        t = clean_text(t)
        if t and (not out or out[-1] != t):
            out.append(t)
    return out


def secure_why(texts):
    """보안 쪽지로 본 근거 (없으면 ""). ※ 안내 문구와 4자 이하 짧은 글(버튼 이름 등)은 제외"""
    for t in texts:
        if t.startswith("※") or len(t) <= 4:
            continue
        if any(w in t for w in SECURE_WORDS):
            return t[:60]
    return ""


def _is_label(t):
    return t.startswith(LABELS)


def _is_notice(t):
    """보기 창 머리글과 본문 사이의 법률 안내문인지. 본문에 쓴 '※ …' 줄과 구별해야 본문이 안 잘림"""
    return t.startswith("※") and "정보통신망이용촉진" in re.sub(r"\s+", "", t)


def sender_name(s):
    """'홍길동 - (223) 부서/상태글' 처럼 이름 뒤에 붙은 글을 떼고 이름만. 못 가르면 그대로"""
    s = clean_text(s)
    m = NAME_HEAD_RE.match(s)
    return m.group(1).strip() if m else s


def parse_alarm(texts):
    texts = tidy_list(texts)
    why = secure_why(texts)
    ev = {"source": "alarm", "sender": "", "kind": "", "time": "", "title": "", "body": "",
          "secure": bool(why), "why": why}
    kind_i = next((i for i, t in enumerate(texts) if KIND_RE.match(t)), None)
    time_i = next((i for i, t in enumerate(texts) if TIME_RE.search(t)), None)
    if kind_i is not None:
        ev["kind"] = texts[kind_i]
    anchor = time_i if time_i is not None else kind_i
    if time_i is not None:
        ev["time"] = texts[time_i]
    if anchor is not None and anchor + 1 < len(texts):
        ev["sender"] = texts[anchor + 1]
        ev["body"] = " ".join(texts[anchor + 2:]).strip()
        ev["why"] = secure_why(texts[:anchor + 2])  # 본문 속 단어는 제외
        ev["secure"] = bool(ev["why"])
    return _finish(ev)


def _find_sender(texts):
    for i, t in enumerate(texts):
        m = SENDER_LABEL_RE.match(t)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest and not TIME_ONLY_RE.match(rest):
            return sender_name(rest), t, i
        for u in texts[i + 1:i + 5]:
            if u.startswith("※"):
                break
            if _is_label(u) or TIME_ONLY_RE.match(u) or u.startswith("[") or not re.search(r"[가-힣A-Za-z]", u):
                continue
            return sender_name(u), u, i
        return "", "", i
    return "", "", None


def _find_title(texts):
    for i, t in enumerate(texts):
        m = TAG_RE.match(t)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest and not rest.startswith(("보기", "함")):
            return rest
        if i + 1 < len(texts) and not _is_label(texts[i + 1]) and not texts[i + 1].startswith("※"):
            return texts[i + 1]
    return ""


# ---------- 창 구조 ----------
# 부품 하나 = (종류 번호, 이름, [아래 부품들]) — 종류 번호는 Windows UI 자동화의 ControlType
EDIT, HYPERLINK, TEXT, CUSTOM, DATA_ITEM, TABLE = 50004, 50005, 50020, 50025, 50029, 50036
LIST_ITEM = 50007
_INLINE = {HYPERLINK}                       # 줄을 나누지 않는 묶음 (글 중간의 링크)
_CELLS = {DATA_ITEM, 50034, 50035}          # 표의 칸: 줄을 나누지 않고 '칸 | 칸' 으로
_CELL_GAP = " | "


def tree_texts(tree, limit=None):
    """창 안의 글자를 문서 순서(깊이 우선)로. 본문이 담기는 Text/Custom/Edit 부품만. limit: 앞에서부터 볼 부품 수"""
    out, stack, seen = [], [tree], 0
    while stack and (limit is None or seen < limit):
        kind, name, kids = stack.pop()
        seen += 1
        if name and kind in (TEXT, CUSTOM, EDIT):
            out.append(name)
        stack.extend(reversed(kids))
    return out


def tree_body(node):
    """본문 칸 → 화면에 보이는 대로 줄을 나눈 글. 문단·목록 한 줄마다 새 줄, 빈 줄은 하나까지만."""
    out: list[str] = []

    def new_line():
        if out and not out[-1].endswith("\n"):
            out.append("\n")

    def walk(n):
        kind, name, kids = n
        if not kids and name and (kind == LIST_ITEM or kind in _CELLS):   # 아래 부품 없이 이름만 있는 목록 줄·칸
            kids = [(TEXT, name, [])]
        if not kids:
            if kind in (TEXT, CUSTOM, EDIT, HYPERLINK):
                t = name.translate(_ZERO).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
                if t:
                    out.append(t + " " if t in _BULLETS else t)
            return
        if kind in _INLINE:
            before = len(out)
            for k in kids:
                walk(k)
            if len(out) == before and clean_text(name):   # 그림만 든 링크 등: 아래에 글이 없으면 링크 이름
                out.append(clean_text(name))
        elif kind in _CELLS:
            text = tree_body((0, "", kids))
            if any(k[0] == TABLE for k in _nodes(n)):       # 모양을 잡으려고 표 안에 표를 넣은 것 → 안쪽 표를 줄대로
                new_line()
                out.append(text + "\n" if text else "")
            elif text:
                if out and not out[-1].endswith("\n"):
                    out.append(_CELL_GAP)
                out.append(re.sub(r"\s*\n\s*", " ", text))   # 칸 안의 줄바꿈은 표의 줄과 헷갈리지 않게 띄움
        else:
            new_line()
            for k in kids:
                walk(k)
            new_line()

    for k in node[2]:
        walk(k)
    lines = [re.sub(r"[ \t]+$", "", x) for x in "".join(out).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


_BULLETS = set("•◦▪■○●")


def _squash(s):
    return re.sub(r"\s+", "", clean_text(s))


def _is_attachment(node):
    """첨부파일 칸이나 버튼이 들어 있는 부품인지 (본문 칸이 아님)"""
    return any(k in (50000, 50011) or clean_text(n) == "첨부파일" for k, n, _ in _nodes(node))


def _nodes(tree):
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node[2]))


def _body_node(tree, chunk, sure):
    """법률 안내문 뒤에서 본문 칸을 찾음 (못 찾으면 None).
    본문 칸은 이름(목록·링크가 빠진 본문 덩어리)이 있고 아래에 줄 조각이 있는 Custom 부품.
    chunk: 글자 목록에서 고른 덩어리, sure: 그 덩어리가 확실한지(바로 다음에 첫 줄 조각이 있었는지)"""
    after, seen_notice = [], False
    for node in _nodes(tree):
        if seen_notice and node[2] and node[0] == CUSTOM:
            after.append(node)
        seen_notice = seen_notice or _is_notice(clean_text(node[1]))
    same = next((n for n in after if clean_text(n[1]) == chunk), None)
    if same and sure:
        return same
    # 한 줄 머리말 + 목록처럼 덩어리와 첫 줄이 똑같으면 글자 목록만으로는 덩어리를 못 가림 → 이름 있는 첫 칸
    for n in after:
        t = clean_text(n[1])
        if t and not _is_attachment(n) and not (ATTACH_SIZE_RE.search(t) or ATTACH_UNTIL_RE.match(t)
                                                or ATTACH_FILE_RE.search(t) or t in ATTACH_BUTTONS):
            return n
    # 본문이 목록·링크뿐이라 덩어리 이름이 비어 있는 경우: 그 글이 들어 있는 가장 바깥 칸
    return next((n for n in after if not _is_attachment(n) and _squash(chunk) in (_squash(tree_body(n)) or " ")
                 and (chunk or tree_body(n))), None)


def parse_view(texts, tree=None):
    """texts: 창의 글자 목록, tree: 창 구조(있으면 본문의 줄바꿈·목록까지 그대로 살림)"""
    texts = tidy_list(texts)
    why = secure_why(texts)
    ev = {"source": "view", "sender": "", "kind": "쪽지", "time": "", "title": "", "body": "",
          "secure": bool(why), "why": why}
    name, sender_raw, send_i = _find_sender(texts)
    if name:
        ev["sender"] = name
    elif send_i is not None or any(t.startswith("보낸") for t in texts):
        send_i = next((i for i, t in enumerate(texts) if t.startswith("보낸")), None)
        if send_i is not None:
            sender_raw = next((t for t in texts[send_i + 1:]
                               if not _is_label(t) and not t.startswith("[") and re.search(r"[가-힣A-Za-z]", t)), "")
            ev["sender"] = sender_name(sender_raw)
    title = _find_title(texts)
    if title:
        ev["title"] = title[:120]
    ev["time"] = next((t for t in texts if TIME_RE.search(t) and len(t) <= 40), "")
    if send_i is not None and sender_raw and sender_raw in texts[send_i:]:
        # 본문 덩어리는 바로 다음 글(첫 줄 조각)이 그 앞부분과 같다는 점으로 찾음. 못 찾으면 가장 긴 글.
        start = texts.index(sender_raw, send_i) + 1
        # 보낸 사람 이름 바로 뒤에 붙는 소속·전화번호 줄('312(교실) / 070-… / 담당 / 1-2담임', 앞에 '- ' 붙은 것도)은 본문이 아님:
        # 이름 다음부터 시각·'받는사람'·'※' 안내문 전까지가 그 머리글 구역
        head_end = next((i for i in range(start, len(texts))
                         if TIME_RE.search(texts[i]) or texts[i].startswith(("받는", "※"))), len(texts))
        # (머리글 구역의 앞 3줄 중 '/' 로 나뉜 줄만 — 본문이 머리글처럼 보이는 옛 창 모양에서 본문을 지우지 않게)
        profile = {re.sub(r"^[-–—·\s]+", "", t) for t in texts[start:min(head_end, start + 3)] if t.count("/") >= 2}
        # 소통메신저 보기 창은 '※「정보통신망…」' 안내문 다음에 본문이 옴 → 안내문 뒤에 글이 있으면 그 뒤만 본문 후보
        # 법률 안내문을 찾으면 그 뒤는 모두 본문 쪽(머리글이 없음) → '※'·'보낸…'·'받는…' 으로 시작하는 본문 줄도 살림.
        # (예전에는 마지막 '※' 줄을 안내문으로 봐서, 본문에 '※' 줄이 있으면 그 앞이 통째로 사라졌음)
        official = next((i for i in range(start, len(texts)) if _is_notice(texts[i])), None)
        notice = official if official is not None else max(
            (i for i in range(start, len(texts) - 1) if texts[i].startswith("※")), default=None)
        # '받는사람' 줄 뒤의 받는 사람 목록(이름들·인원수)은 본문이 아님 — 안내문(※)까지, 안내문이 아직 없으면 끝까지
        skip: set[int] = set()
        to_i = next((i for i in range(start, len(texts)) if texts[i].startswith("받는")), None)
        if to_i is not None:
            to_end = official if official is not None else next(
                (i for i in range(to_i + 1, len(texts)) if texts[i].startswith("※")), len(texts))
            skip = set(range(to_i, to_end))
        if notice is not None:
            start = notice + 1
        skip |= _attachment_rows(texts, start)
        pool = [t for i, t in enumerate(texts) if i >= start and i not in skip and (official is not None or not (
                    t.startswith("※") or _is_label(t) or t == sender_raw or t == ev["time"]
                    or t == title or TIME_ONLY_RE.match(t) or re.sub(r"^[-–—·\s]+", "", t) in profile))]
        norm = lambda x: re.sub(r"\s+", "", x)  # noqa: E731
        body, sure = "", False
        for i in range(len(pool) - 1):
            a_, b_ = norm(pool[i]), norm(pool[i + 1])
            if b_ and len(b_) >= 2 and a_.startswith(b_[:20]) and len(a_) >= len(b_.rstrip("…")) - 1:
                body, sure = pool[i], True
                break
        if not body and pool:
            body = max(pool, key=len)
        chunk = body
        ev["body"] = _untruncate(body, pool if official is not None else texts, title, body_only=official is not None)
        # 본문 덩어리에는 목록·링크가 통째로 빠져 있고 조각을 이으면 줄바꿈이 사라짐 → 본문 칸을 구조대로 읽음
        # (링크만 있는 쪽지는 글자 목록에 아무것도 안 나옴 → 덩어리가 없어도 찾아봄)
        node = _body_node(tree, chunk, sure) if tree and official is not None else None
        full = tree_body(node) if node else ""
        # (이어 붙인 쪽이 더 길면 본문 칸 밖에도 글이 있는 것이므로 잃지 않게 그쪽을 씀)
        if full and len(norm(full)) >= max(len(norm(chunk)), len(norm(ev["body"]))):
            ev["body"] = body = full
            chunk = clean_text(node[1])           # 본문 칸 밖에서 고른 글(보안 안내 문구 등)은 본문으로 치지 않음
        elif full and not sure and secure_why([chunk]):
            ev["body"] = body = full              # 본문 칸 밖의 보안 안내 문구를 본문으로 고른 것 → 아래에서 보안 쪽지로 봄
            chunk = clean_text(node[1])
        # 본문과 본문의 줄별 조각 속 '보안 점검 안내' 등은 보안 쪽지 표시가 아니므로 제외
        # (Monday 원본은 본문 덩어리만 빼서, 조각 줄에 '보안'이 있으면 보안 쪽지로 잘못 판단했음)
        # 덩어리 뒤에 이어 붙인 조각은 빼 주지 않음 (본문 뒤 보안 안내 줄이 본문으로 묻히지 않게).
        # 구조로 읽은 글은 모두 본문 칸 안의 글이므로 덩어리와 똑같이 빼 줌.
        # 본문이 제목과 똑같으면 보안 쪽지의 안내 문구일 수 있으므로 아무것도 빼 주지 않음
        nb = "" if norm(ev["body"]) == norm(title or "") else norm(body)
        inside = {nb, norm(chunk)} if nb else set()     # (덩어리에는 목록이 빠져 있어 본문 전체와 이어진 모양이 다름)
        files = {texts[i] for i in _attachment_rows(texts, start)} if official is not None else set()   # 파일 이름 속 '보안'
        ev["why"] = secure_why([t for t in texts if t not in files
                                and not (norm(t) and any(norm(t) in x for x in inside))])
        if not ev["why"] and len(norm(ev["body"])) <= 40 and LOCKED_RE.search(ev["body"]):
            ev["why"] = ev["body"][:60]
        ev["secure"] = bool(ev["why"])
    return _finish(ev)


ATTACH_SIZE_RE = re.compile(r"\(\s*[\d.,]+\s*(?:B|KB|MB|GB)\s*\)", re.I)
ATTACH_UNTIL_RE = re.compile(r"^~\s*\d{2,4}\s*[./년]")
ATTACH_FILE_RE = re.compile(r"\.[A-Za-z0-9]{2,5}$")
ATTACH_BUTTONS = {"첨부파일", "전체 다운로드", "전체다운로드", "저장", "열기"}


def _attachment_rows(texts, start):
    """'첨부파일' 칸(파일 이름·크기·'~ 받기 기한'·버튼 이름) 의 줄 번호들 — 본문이 아님.
    (파일 줄 다음에 파일 이름만 한 번 더 나와서, 본문 고르는 규칙이 이 줄을 본문으로 착각했었음)"""
    head = next((i for i in range(start, len(texts)) if texts[i] == "첨부파일"), None)
    if head is None:
        return set()
    rows = {head}
    for i in range(head + 1, len(texts)):
        t = texts[i]
        if (t in ATTACH_BUTTONS or ATTACH_SIZE_RE.search(t) or ATTACH_UNTIL_RE.match(t)
                or (ATTACH_FILE_RE.search(t) and len(t) <= 150)):
            rows.add(i)
        else:
            break
    return rows


def _untruncate(body, texts, title="", body_only=False):
    """본문 덩어리가 중간에서 잘리거나(긴 쪽지) 글머리표 목록이 빠진 채 읽히면, 뒤따르는 줄 조각들을 이어 붙여 본문 전체를 만듦.
    조각들을 이은 글이 덩어리와 같은 글로 시작하고 더 길 때만 바꿈 (빠진 게 없으면 덩어리를 그대로 씀).
    body_only: texts 에 본문만 들어 있음 → '※'·'보낸…' 으로 시작하는 줄에서 멈추지 않음."""
    if not body or body not in texts:
        return body
    norm = lambda x: re.sub(r"\s+", "", x)  # noqa: E731
    nb = norm(body).rstrip("…").rstrip(".")
    frags = []
    for t in texts[texts.index(body) + 1:]:
        if not body_only and (t.startswith("※") or _is_label(t)):  # 본문 뒤 안내문·머리글은 본문 조각이 아님
            break
        frags.append(t)
    joined = norm("".join(frags))
    if len(nb) < 10:
        return body
    nt = norm(title)
    if not joined.startswith(nb) and nt and nb.startswith(nt) and not joined.startswith(nt):
        joined, frags = nt + joined, [title] + frags  # 제목 조각이 덩어리 맨 앞에만 있고 조각 목록에선 빠진 경우
    # 덩어리가 잘렸거나(조각이 덩어리로 시작) 글머리표 목록(•일시·장소)이 빠졌을 때(덩어리 끝부분이 조각 안에 있음)
    covers = joined.startswith(nb) or nb[-15:] in joined
    if len(joined) <= len(nb) + 5 or not joined.startswith(nb[:20]) or not covers:
        return body
    return " ".join(frags).strip()


def _finish(ev):
    body = ev["body"].strip()
    ev["body"] = body
    ev["ok"] = bool(ev["sender"] and body and body not in NOT_BODY and not ev["secure"])
    ev["key"] = hashlib.sha1((ev["sender"] + "|" + body[:40]).encode("utf-8")).hexdigest()[:16]
    ev["ts"] = time.time()
    return ev


_SENT_RE = re.compile(
    r"(?:(?P<y>\d{4})\s*[./년-]\s*)?(?:(?P<mo>\d{1,2})\s*[./월-]\s*(?P<d>\d{1,2})\s*일?\.?\s*(?:\([^)]*\))?\s*)?"
    r"(?P<ap>오전|오후|AM|PM|am|pm)?\s*(?P<h>\d{1,2})\s*(?::|시)\s*(?P<mi>\d{1,2})")


def sent_time(text, now=None):
    """쪽지 창에 적힌 보낸 시각 글자 → datetime (모르면 None).
    예: '2026.11.09 15:25', '11/09 오후 3:25', '11월 9일 15시 25분', '오후 3:25'(날짜 없으면 오늘, 미래면 어제)"""
    m = _SENT_RE.search(text or "")
    if not m:
        return None
    now = now or datetime.now()
    try:
        h, mi = int(m["h"]), int(m["mi"])
        if m["ap"] in ("오후", "PM", "pm") and h < 12:
            h += 12
        elif m["ap"] in ("오전", "AM", "am") and h == 12:
            h = 0
        if m["mo"]:
            year = int(m["y"]) if m["y"] else now.year
            dt = datetime(year, int(m["mo"]), int(m["d"]), h, mi)
            if not m["y"] and dt > now + timedelta(days=1):   # 연도 없이 12월 쪽지를 1월에 연 경우
                dt = dt.replace(year=year - 1)
            return dt
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        return dt - timedelta(days=1) if dt > now + timedelta(minutes=5) else dt
    except ValueError:   # 25시·13월 같은 잘못된 값
        return None


def is_reopened_old(ev, watch_started, grace_min=10, now=None):
    """감시를 켜기 전에 보낸 쪽지를 보기 창으로 다시 연 것인지.
    알림 창(새 쪽지가 왔을 때 뜨는 창)은 언제나 새 쪽지로 봄. 보낸 시각을 못 읽으면 새 쪽지로 봄."""
    if ev.get("source") != "view":
        return False
    dt = sent_time(ev.get("time", ""), now)
    return bool(dt and dt < datetime.fromtimestamp(watch_started) - timedelta(minutes=grace_min))


def _stem(body):
    """비교용 본문: 알림 창과 보기 창은 공백·줄바꿈이 다르게 읽히므로 모두 없앰"""
    return re.sub(r"[\s•|]+", "", body or "").rstrip("….·")


def _other_time(a, b):
    """두 창에 적힌 보낸 시각이 서로 다른 쪽지라고 할 만큼 다른지 (못 읽으면 False)"""
    ta, tb = sent_time(a), sent_time(b)
    if not (ta and tb):
        return False
    diff = abs((ta - tb).total_seconds())
    if not (_has_date(a) and _has_date(b)):      # 알림 창에는 시·분만 적힘 → 날짜는 견주지 않음
        diff = min(diff % 86400, 86400 - diff % 86400)
    return diff > 120


def _has_date(s):
    """'11.09'·'11월 9일'·'2026-11-09' 처럼 날짜가 적혀 있는지"""
    return bool(re.search(r"\d{1,2}\s*[./월-]\s*\d{1,2}", s or ""))


class Batch:
    """읽은 쪽지를 잠깐 모아서(조용해질 때까지) 한 번에 넘김.
    같은 쪽지가 알림 창 → 보기 창으로 두 번 읽혀도 한 건으로 합치고, 더 긴 본문으로 보강."""

    def __init__(self, quiet_sec=5.0, recent_sec=1800):
        self.pending: list[dict] = []
        self.recent: list[dict] = []     # 넘긴 쪽지: sender, body, ts, key, source, time
        self.quiet = quiet_sec
        self.recent_sec = recent_sec
        self.last_add = 0.0

    @staticmethod
    def _same(a_sender, a_body, b_sender, b_body):
        if a_sender != b_sender:
            return False
        sa, sb = _stem(a_body), _stem(b_body)
        return bool(sa and sb) and (sa.startswith(sb) or sb.startswith(sa))

    @staticmethod
    def _opened(before, ev):
        """알림 창에서만 읽었던 쪽지를 이제 보기 창으로 연 것인지"""
        return before["source"] == "alarm" and ev["source"] == "view"

    def add(self, ev, now=None):
        """'new' / 'dup' / 'upgrade' 반환"""
        now = now or time.time()
        if not ev["ok"]:   # 내용을 못 읽은 것(보안 등): 연달아 두 번 잡혀도 한 건
            if any((not p["ok"]) and p["source"] != ev["source"] and now - p["ts"] < 5 for p in self.pending):
                return "dup"
            self.pending.append(ev)
            self.last_add = now
            return "new"
        for p in self.pending:
            if p["ok"] and self._same(p["sender"], p["body"], ev["sender"], ev["body"]):
                if not ev.get("reopened"):
                    p.pop("reopened", None)      # 방금 온 쪽지의 알림과 합쳐졌으면 새 쪽지로 저장해야 함
                grown = len(_stem(ev["body"])) - len(_stem(p["body"]))
                if grown > 0 or (grown == 0 and self._opened(p, ev)):
                    p["body"], p["key"] = ev["body"], ev["key"]
                    if ev["source"] == "view":
                        p["source"], p["time"] = "view", ev.get("time") or p.get("time", "")
                    if ev.get("title") and not p.get("title"):
                        p["title"] = ev["title"]
                    return "upgrade"
                return "dup"
        for r in self.recent:
            if now - r["ts"] < self.recent_sec and self._same(r["sender"], r["body"], ev["sender"], ev["body"]):
                if _other_time(r["time"], ev.get("time", "")):
                    continue      # '네' 다음에 온 '네 알겠습니다' 처럼 앞부분만 같은 다른 쪽지 (긴 글은 저장할 때 다시 견줌)
                grown = len(_stem(ev["body"])) - len(_stem(r["body"]))
                if not (grown > 0 and ev["source"] == "view") and not (grown == 0 and self._opened(r, ev)):
                    return "dup"
                # 알림 창 글(또는 덜 열린 보기 창)만 저장한 뒤에 쪽지를 연 것 → 저장된 것을 전체 원문으로 바꾸게 넘김
                self.recent.remove(r)
                ev["replaces"] = r["key"]
                self.pending.append(ev)
                self.last_add = now
                return "upgrade"
        self.pending.append(ev)
        self.last_add = now
        return "new"

    def opened(self, ev, now=None):
        """[밀린 쪽지 가져오기] 로 연 쪽지: 기다리던 알림 창 글은 버리고, 나중에 뜨는 알림도 또 저장하지 않게 적어 둠.
        방금 넘긴 알림이면 그 이름표를 돌려줌 (없으면 "")"""
        same = lambda r: (r["source"] == "alarm" and self._same(r["sender"], r["body"], ev["sender"], ev["body"])  # noqa: E731
                          and not _other_time(r.get("time", ""), ev.get("time", "")))
        self.pending = [p for p in self.pending if not (p["ok"] and same(p))]
        old = next((r for r in self.recent if same(r)), None)
        if old:
            self.recent.remove(old)
        self.recent.append({"sender": ev["sender"], "body": ev["body"], "ts": now or time.time(), "key": ev["key"],
                            "source": "view", "time": ev.get("time", "")})
        return old["key"] if old else ""

    def ready(self, now=None):
        now = now or time.time()
        return bool(self.pending) and now - self.last_add >= self.quiet

    def flush(self, now=None):
        now = now or time.time()
        out, self.pending = self.pending, []
        for ev in out:
            if ev["ok"] and not ev.get("reopened"):      # 다시 연 옛 쪽지는 저장 안 될 수 있어 '넘긴 쪽지'로 치지 않음
                self.recent.append({"sender": ev["sender"], "body": ev["body"], "ts": now, "key": ev["key"],
                                    "source": ev["source"], "time": ev.get("time", "")})
        self.recent = [r for r in self.recent if now - r["ts"] < self.recent_sec]
        return out
