"""AI로 보내기 전에 개인정보를 가리는 모듈.

정규식 기반이라 완벽하지 않습니다. 학생 이름처럼 패턴이 없는 정보는
.env 의 REDACT_NAMES 에 직접 등록해야 가려집니다.
"""
from __future__ import annotations

import re

# 2026-12-01 은 계좌번호(3~6자리-2~6자리-2~8자리)와 모양이 겹침 → 실제로 있을 수 있는 날짜면 계좌번호로 보지 않는다.
# 뒤에 숫자가 더 이어지면(2026-01-1234567, 2026-12-01-123) 계좌번호로 보고 그대로 가린다.
# 단, 이어진 것이 날짜·시각이면(2026-12-01-2026-12-05, 2026-12-01-12-05, 2026-12-01-14:30) 기간을 적은 것이다.
_MD = r"(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)"
_YMD = r"(?:19|20)\d{2}-" + _MD
_NOT_DATE = rf"(?!{_YMD}(?!-(?!{_YMD}|{_MD}(?!-)|\d{{1,2}}:\d\d)\d))"
# '2026-12-02 1400-1600' 의 '02 1400-1600' 은 서울 전화번호가 아니라 날짜 끝 + 시각
_HHMM = r"(?:[01]\d|2[0-4])[0-5]\d"
_NOT_DAY_TIME = rf"(?!(?<=\d[-./:])02\s{_HHMM}[-.\s]{_HHMM}\b)"

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("[주민번호]", re.compile(r"\b\d{6}\s?-\s?[1-8]\d{6}\b")),
    ("[전화번호]", re.compile(r"\b01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}\b")),
    ("[전화번호]", re.compile(r"\b" + _NOT_DAY_TIME + r"(?:02|0\d{2})[-.\s]\d{3,4}[-.\s]\d{4}\b")),
    ("[이메일]", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("[계좌번호]", re.compile(r"\b" + _NOT_DATE + r"\d{3,6}-\d{2,6}-\d{2,8}(-\d{1,3})?\b")),
    # 3학년 2반 15번 / 3-2-15 형태의 학적 정보
    ("[학번]", re.compile(r"\b\d{1}\s?학년\s?\d{1,2}\s?반\s?\d{1,2}\s?번\b")),
    ("[학번]", re.compile(r"\b\d-\d{1,2}-\d{1,2}번\b")),
]


def redact(text: str, names: list[str] | None = None) -> str:
    """텍스트에서 개인정보를 가려서 돌려줍니다."""
    if not text:
        return text
    out = text
    for label, pat in _PATTERNS:
        out = pat.sub(label, out)
    # 길이가 같은 이름도 실행할 때마다 같은 번호로 가린다 (일정 파일의 불필요한 갱신 방지).
    for i, name in enumerate(sorted(set(names or []), key=lambda n: (-len(n), n))):
        if name:
            out = out.replace(name, f"[이름{i + 1}]")
    return out
