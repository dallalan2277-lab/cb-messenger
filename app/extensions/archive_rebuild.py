"""드라이브의 쪽지원문·쪽지요약 파일을 이 PC 의 원본(DB)에서 다시 만든다.

- DB 는 읽기 전용으로만 연다 (쪽지·일정·처리 완료 표시를 바꾸지 않음). 캘린더_일정.txt 도 건드리지 않는다.
- 이미 드라이브에 있는 달만 다시 만든다. 글 만들기와 가림은 새 쪽지를 저장할 때와 같은 Archiver 함수를 쓴다.
- 드라이브 파일에 있던 쪽지가 DB 에 없으면 바꾸지 않고 멈춘다 (쪽지를 잃지 않게).
- 바꾸다가 실패하면 바꾸기 전 내용으로 되돌린다. 캘린더가 켜져 있으면(새 쪽지를 덧붙일 수 있음) 바꾸지 않는다.
- 화면에는 개수·날짜·숫자 모양만 보여 주고 쪽지 내용은 보여 주지 않는다.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..models import Analysis, Event, Message
from ..paths import DATA_DIR
from ..redact import _PATTERNS, redact
from .archive import Archiver, _dt, build_archiver

KINDS = ("쪽지원문", "쪽지요약")
TAG = "[계좌번호]"
FULL_TEXT = " · 전체 원문"          # 같은 쪽지를 전체 원문으로 한 번 더 덧붙인 것 (DB 에는 한 건)
_WHEN = r"(\[계좌번호\]|\d{4}-\d\d-\d\d) (\d\d:\d\d)(:\d\d)?(?:\.\d+)?(?:[+-]\d\d:\d\d)?"
_RAW_HEAD = {"txt": re.compile(rf"\[{_WHEN}\] 보낸이: (.*)"), "md": re.compile(rf"## {_WHEN} · 보낸이: (.*)")}
_SUM_HEAD = re.compile(rf"(?m)^(?:- )?\[{_WHEN}\] \[[^\]\n]*/[^\]\n]*\] ([^:\n]*):")
_NOT_LETTERS = re.compile(r"\[(?:계좌번호|전화번호|주민번호|학번|이메일|이름\d+)\]|[\W\d_]")


def load(db_path: str, sources: list[str]) -> list[tuple[Message, Analysis | None]]:
    """보관 대상 쪽지와 가장 최근 분석 (받은 순서)."""
    if not sources:
        return []
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=30.0)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT m.id, m.sender, m.room, m.body, m.received_at, m.source, a.id AS aid, a.importance, a.category, "
            "a.summary, a.action_items, a.deadline, a.events FROM messages m LEFT JOIN analyses a "
            "ON a.id = (SELECT MAX(id) FROM analyses WHERE message_id = m.id) "
            f"WHERE m.source IN ({','.join('?' * len(sources))}) ORDER BY m.received_at, m.id", list(sources)
        ).fetchall()
    out = []
    for r in rows:
        m = Message(id=r["id"], sender=r["sender"], room=r["room"] or "", body=r["body"],
                    received_at=r["received_at"], source=r["source"])
        a = None
        if r["aid"] is not None:
            a = Analysis(message_id=r["id"], importance=r["importance"], category=r["category"] or "",
                         summary=r["summary"] or "", action_items=json.loads(r["action_items"] or "[]"),
                         deadline=r["deadline"] or "", events=[Event(**e) for e in json.loads(r["events"] or "[]")])
        out.append((m, a))
    return out


def render(arc: Archiver, kind: str, month: str, items) -> str:
    text = arc._header(kind, datetime.strptime(month, "%Y-%m"))
    for m, a in items:
        if _dt(m.received_at).strftime("%Y-%m") != month:
            continue
        drive_m, drive_a = arc.for_drive(m, a)
        if kind == "쪽지원문":
            text += arc._raw_entry(drive_m)
        elif drive_a is not None:
            text += arc._summary_line(drive_m, drive_a)
    return text


def entries(arc: Archiver, kind: str, text: str) -> list[tuple[str, str, str, str]]:
    """항목마다 (날짜 또는 "", 시각, 보낸이, 본문 글자). 가려진 날짜는 "".
    원문은 구분선으로 나눈 덩어리의 첫 줄만 머리줄로 본다 (본문에 인용한 머리줄을 세지 않게)."""
    head_end = "---\n\n" if arc.ext == "md" else "=" * 40 + "\n\n"
    text = text.split(head_end, 1)[-1]
    if kind == "쪽지원문":
        found = [(h, chunk[h.end():]) for chunk in text.split(arc._sep()) if (h := _RAW_HEAD[arc.ext].match(chunk))]
    else:
        found = [(h, "") for h in _SUM_HEAD.finditer(text)]
    out = []
    for h, body in found:
        day, hm, sec, sender = h.groups()
        sender = sender.strip()
        if sender.rstrip(")").endswith(FULL_TEXT):
            continue
        out.append(("" if day == TAG else day, hm + (sec or ""), sender, _NOT_LETTERS.sub("", body)))
    return out


def missing_notes(old: list, new: list) -> int:
    """옛 원문 파일에는 있는데 새 파일에 없는 쪽지 수. 날짜가 가려진 쪽지도 시각·보낸이·본문 글자로 짝을 찾는다."""
    pool: dict[tuple, list] = {}
    for day, tm, sender, body in new:
        pool.setdefault((tm, sender), []).append((day, body))

    def take(e, same) -> bool:
        day, tm, sender, body = e
        for c in pool.get((tm, sender), []):
            if day in ("", c[0]) and same(body, c[1]):
                pool[(tm, sender)].remove(c)
                return True
        return False
    left = [e for e in old if not take(e, lambda a, b: a == b)]
    # 미리보기만 있던 쪽지가 전체 원문으로 바뀐 것: 앞부분이 같음
    return sum(not take(e, lambda a, b: bool(a) and b.startswith(a[:20])) for e in left)


def missing_summaries(old: list, new: list, old_notes: list | None) -> int:
    """옛 요약 파일에는 있는데 새 파일에 없는 요약 수. 다시 분석하면 같은 쪽지의 요약이 두 번 적히므로 옛 원문의 쪽지 수까지만 센다."""
    key = lambda es: Counter((tm[:5], sender) for _, tm, sender, _ in es)  # noqa: E731
    a, b = key(old), key(new)
    if old_notes is None:
        return sum((a - b).values())

    def notes(tm: str, sender: str) -> int:      # 원문의 머리줄은 보낸이 뒤에 대화방이 붙어 있음: '이름 (쪽지)'
        return sum(t[:5] == tm and (s == sender or s.startswith((f"{sender} (", f"{sender} · ")))
                   for _, t, s, _ in old_notes)
    return sum(max(0, min(n, max(notes(*k), 1)) - b[k]) for k, n in a.items())


def _only_dates(text: str) -> str:
    return " ".join(re.findall(r"\d{4}-\d\d-\d\d(?: \d\d?:\d\d)?", " ".join(text.split()))) or ("(날짜 아님)" if text else "-")


def check_dates(arc: Archiver, text: str, items) -> tuple[int, list[str], list[str]]:
    """새 요약 파일을 다시 읽어 받은 때·마감·일정 날짜를 DB 값과 견준다. (견준 쪽지 수, 다른 쪽지, 같은 것 보기 10건)
    돌려주는 글에는 날짜·시각만 담는다 (AI 가 적은 마감 칸에 이름·번호가 섞일 수 있음)."""
    starts = [h.start() for h in _SUM_HEAD.finditer(text)]
    blocks = [text[i:j] for i, j in zip(starts, [*starts[1:], len(text)])]
    done = [(m, a) for m, a in items if a is not None]
    if len(blocks) != len(done):
        return len(done), [f"요약 {len(done)}건인데 파일에는 {len(blocks)}건"], []
    n, bad, sample = 0, [], []
    for block, (m, a) in zip(blocks, done):
        if not (a.deadline or a.events):
            continue
        n += 1
        when = m.received_at.replace("T", " ")[:16]
        dates = [f"{e.date} {e.start_time}".rstrip() for e in a.events]
        lines = block.split("\n")
        due = [_only_dates(x) for x in lines if x.startswith("   마감: ")]
        events = [x[len("   일정: "):] for x in lines if x.startswith("   일정: ")]
        same = (f"[{when}]" in block[:20] and due == ([_only_dates(a.deadline)] if a.deadline else [])
                and len(events) == len(dates) and all(x.startswith(d) for x, d in zip(events, dates)))
        (sample if same else bad).append(
            f"받은 때 {when} | 마감 {_only_dates(a.deadline)} | 일정 {', '.join(map(_only_dates, dates)) or '-'}")
    step = max(1, len(sample) // 10)
    return n, bad, sample[::step][:10]


def leftover(arc: Archiver, texts) -> tuple[int, Counter]:
    """새 파일에 남는 [계좌번호]: (원본 글에 이미 그렇게 적힌 수, 이번에 가린 숫자의 모양별 수)"""
    already, shapes = 0, Counter()
    for t in texts:
        already += t.count(TAG)
        if not arc.gdrive_redact:
            continue
        for label, pat in _PATTERNS:      # redact() 와 같은 차례로 가리다가 계좌번호 차례에서 센다
            if label != TAG:
                t = pat.sub(label, t)
                continue
            for hit in pat.finditer(t):
                near = t[max(0, hit.start() - 40):hit.end() + 40]
                bank = re.search(r"계좌|은행|농협|입금|송금|예금|카카오뱅크|신협|우체국|새마을", near)
                shapes[("-".join(f"{len(p)}자리" for p in hit.group(0).split("-")),
                        "계좌·은행 낱말 있음" if bank else "계좌·은행 낱말 없음")] += 1
            break
    return already, shapes


def _calendar_open() -> bool:
    """바탕화면 캘린더(쪽지를 저장하는 프로그램)가 켜져 있는지."""
    try:
        import ctypes
        from ..desktop_calendar.widget import TITLE
        return bool(ctypes.windll.user32.FindWindowW(None, TITLE))
    except (AttributeError, ImportError, OSError):      # Windows 가 아님
        return False


def _overwrite(fp: Path, data: bytes) -> None:
    with open(fp, "r+b") as f:      # 같은 파일에 덮어씀 → 드라이브의 파일 주소와 버전 기록이 이어짐
        f.write(data)
        f.truncate()
    if fp.read_bytes() != data:
        raise OSError("쓴 내용이 다릅니다")


def run(settings, *, apply: bool = False, out: str = "", say=print) -> bool:
    """비교만(기본) 또는 백업 뒤 바꾸기(apply). 문제가 있으면 아무것도 바꾸지 않고 False."""
    arc = build_archiver(settings, redact_fn=lambda t: redact(t, settings.redact_names))
    folder = Path(arc.gdrive_dir) if arc.gdrive_dir else None
    if not folder or not folder.is_dir():
        say("드라이브 폴더를 찾지 못했습니다. 설정의 '구글 드라이브에 저장'과 폴더를 확인하세요.")
        return False
    if not Path(settings.db_path).is_file():
        say(f"이 PC 의 원본(DB)이 없습니다: {settings.db_path}")
        return False
    if list(Path(arc.pending_dir).glob(f"*.{arc.ext}")):
        say("아직 드라이브로 옮기지 못한 기록이 있습니다. 먼저 archive-sync 를 하세요 (안 그러면 두 번 적힘).")
        return False
    if apply and _calendar_open():
        say("바탕화면 캘린더가 켜져 있습니다. 트레이 아이콘에서 '끝내기'를 한 뒤 다시 실행하세요 (그사이 온 쪽지가 섞이지 않게).")
        return False
    targets = []
    for kind in KINDS:
        for fp in sorted(folder.glob(f"{kind}_*.{arc.ext}")):
            if re.fullmatch(rf"{kind}_\d{{4}}-(?:0[1-9]|1[0-2])", fp.stem):      # '… (1)' 같은 사본은 건너뜀
                targets.append((kind, fp.stem.split("_")[1], fp))
    if not targets:
        say(f"다시 만들 쪽지 파일이 없습니다: {folder}")
        return False

    work = Path(out) if out else DATA_DIR / "backup" / f"archive-rebuild_{datetime.now():%Y%m%d-%H%M%S}"
    before, after = work / "바꾸기 전", work / "새로 만든 것"
    before.mkdir(parents=True, exist_ok=True)
    after.mkdir(parents=True, exist_ok=True)
    olds = {fp: fp.read_bytes() for _, _, fp in targets}      # DB 보다 먼저 읽음: 그 사이 온 쪽지는 새 파일에 더 있을 뿐
    items = load(settings.db_path, settings.archive_sources)
    ok, news, old_notes, texts = True, {}, {}, []
    for kind, month, fp in targets:
        (before / fp.name).write_bytes(olds[fp])
        old, new = olds[fp].decode("utf-8").replace("\r\n", "\n"), render(arc, kind, month, items)
        news[fp] = new.encode("utf-8")
        (after / fp.name).write_bytes(news[fp])
        mine = [(m, a) for m, a in items if _dt(m.received_at).strftime("%Y-%m") == month]
        was, now = entries(arc, kind, old), entries(arc, kind, new)
        if kind == "쪽지원문":
            old_notes[month] = was
            want, lost = len(mine), missing_notes(was, now)
            texts += [x for m, _ in mine for x in (m.sender, m.body)]
        else:
            want, lost = sum(a is not None for _, a in mine), missing_summaries(was, now, old_notes.get(month))
            texts += [x for m, a in mine if a is not None
                      for x in (m.sender, a.summary, a.deadline, *a.action_items, *(e.title for e in a.events))]
        masked = sum(not e[0] for e in now)
        say(f"{fp.name}: 쪽지 {len(was)} → {len(now)}건, 가려진 머리줄 {sum(not e[0] for e in was)} → {masked}건, "
            f"{TAG} {old.count(TAG)} → {new.count(TAG)}개")
        if lost or masked or len(now) != want:
            ok = False
            say(f"  ⚠ 드라이브에는 있는데 이 PC 원본에 없는 쪽지 {lost}건, 가려진 머리줄 {masked}건, "
                f"원본 {want}건 중 다시 읽힌 것 {len(now)}건")
        if kind == "쪽지요약":
            n, bad, sample = check_dates(arc, new, mine)
            say(f"  마감·일정이 있는 쪽지 {n}건 중 {n - len(bad)}건이 이 PC 원본과 같음")
            for line in sample:
                say(f"    같음: {line}")
            for line in bad:
                ok = False
                say(f"    ⚠ 다름: {line}")
    already, shapes = leftover(arc, texts)
    say(f"남는 {TAG}: 원본 글에 이미 그렇게 적혀 있던 것 {already}개, 이번에 가린 것 {sum(shapes.values())}개")
    for (shape, word), n in shapes.most_common():
        say(f"    {shape} ({word}): {n}개")
    say(f"백업과 새 파일: {work}")
    if not ok:
        say("위의 ⚠ 때문에 드라이브 파일은 바꾸지 않았습니다.")
        return False
    if not apply:
        say("비교만 했습니다. 드라이브 파일을 바꾸려면 --apply 를 붙이세요.")
        return True
    if any(fp.read_bytes() != olds[fp] for fp in news):
        say("그사이 드라이브 파일에 새 쪽지가 적혔습니다. 아무것도 바꾸지 않았으니 다시 실행하세요.")
        return False
    try:
        for fp, data in news.items():
            _overwrite(fp, data)
    except OSError as e:
        stuck = []
        for fp in news:
            try:
                if fp.read_bytes() != olds[fp]:
                    _overwrite(fp, olds[fp])
            except OSError:
                stuck.append(fp.name)
        say(f"⚠ 드라이브에 쓰지 못했습니다 ({type(e).__name__}). " + (
            f"되돌리지 못한 파일: {', '.join(stuck)} → '{before}' 의 파일을 드라이브 폴더에 복사하세요." if stuck
            else "모두 바꾸기 전 내용으로 되돌렸습니다."))
        return False
    say(f"드라이브 파일 {len(news)}개를 바꿨습니다.")
    return True
