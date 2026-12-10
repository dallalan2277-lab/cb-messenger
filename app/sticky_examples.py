"""처음 쓰는 사람에게 보여 주는 예시 메모 (모두 지어낸 내용).

메모를 한 번도 만든 적 없는 PC 에서 캘린더를 켤 때 한 번만 들어간다 (Storage.seed_sticky_examples).
보통 메모와 똑같아서 고쳐 쓰거나 지울 수 있고, 지워도 다시 생기지 않는다. 이미 메모가 있는 사람에게는 넣지 않는다.

- 글은 app/sticky_html 이 허용하는 꼴 그대로 쓴다 (테스트가 확인: 거른 결과가 여기 적은 것과 같아야 함).
- 실제 사람 이름·학교 이름·날짜는 넣지 않는다 (언제 봐도 어색하지 않게).
- EXAMPLES 의 차례가 메모 탭에서 위에서부터의 차례.
- 한 줄은 짧게, 메모 하나는 다섯 줄쯤까지 (메모 탭의 글 칸은 160px 까지만 보이고 그 뒤는 굴려야 보임).
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

EXAMPLES = (
    {
        "title": "메모장 쓰는 법 (예시)",
        "color": "blue",
        "body_html": (
            "<div><b>모두 예시예요.</b> 고치거나 지워도 돼요</div>"
            '<ul data-chk="1">'
            "<li>⋮⋮ 를 끌면 순서가 바뀌어요</li>"
            "<li>아래 짧은 줄을 끌면 길이 조절</li>"
            "<li>위의 … 를 누르면 <b>굵게</b>, <s>취소선</s>, 체크 칸</li>"
            "<li>… 안에 바탕화면에 붙이기도 있어요</li>"
            "</ul>"
        ),
    },
    {
        "title": "학급",
        "color": "yellow",
        "body_html": (
            '<ul data-chk="1">'
            '<li data-done="1">가정통신문 회신 걷기</li>'
            "<li>자리 바꾸기</li>"
            "<li>청소 구역 다시 정하기</li>"
            "</ul>"
        ),
    },
    {
        "title": "행사 준비",
        "color": "green",
        "body_html": (
            "<div><b>체험 부스</b></div>"
            "<ul>"
            "<li>준비물 주문하기</li>"
            "<li>안내 도우미 정하기</li>"
            "<li>안내판 만들기</li>"
            "</ul>"
        ),
    },
    {
        "title": "수행평가",
        "color": "pink",
        "body_html": (
            "<div><s>1반 채점</s></div>"
            "<div>2반 채점</div>"
            "<div>안 낸 학생에게 <u>금요일까지</u> 다시 안내</div>"
        ),
    },
)


def seed(storage) -> int:
    """예시 메모를 넣어 봄 (넣을 때가 아니면 아무 일도 안 함). 넣은 개수. 실패해도 프로그램은 그대로 켜짐."""
    try:
        count = storage.seed_sticky_examples(EXAMPLES)
    except Exception as e:  # noqa: BLE001
        log.warning("예시 메모를 넣지 못했습니다 (프로그램은 계속): %s", e)
        return 0
    if count:
        log.info("메모를 처음 쓰는 PC 라서 예시 메모 %d개를 넣었습니다.", count)
    return count
