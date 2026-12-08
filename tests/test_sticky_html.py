"""메모의 꾸민 글 거르기 (app/sticky_html.py) 테스트. 여기 나오는 글은 모두 가상 예시입니다."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import sticky_html
from app.sticky_html import plain_to_html, sanitize, to_text

PIN = r' data-msg="[1-9][0-9]{0,14}"'
ALLOWED = re.compile(r'<(?:/?(?:b|i|u|s|div|ul|li)|br|ul data-chk="1"|div%s|li(?: data-done="1")?(?:%s)?)>' % (PIN, PIN))


def only_allowed(html: str) -> bool:
    """남은 태그가 모두 허용한 꼴인지 (속성은 체크 표시 둘과 쪽지 연결 번호뿐)"""
    return "<" not in ALLOWED.sub("", html) and ">" not in ALLOWED.sub("", html).replace("&gt;", "")


def test_keeps_the_formatting_the_editor_makes():
    html = ('<div><b>굵게</b> <i>기울임</i> <u>밑줄</u> <s>취소선</s></div>'
            '<ul><li>목록 하나</li><li>목록 둘</li></ul>'
            '<ul data-chk="1"><li data-done="1">끝낸 일</li><li>할 일</li></ul><div><br></div><div>끝</div>')
    assert sanitize(html) == html
    assert to_text(html) == "굵게 기울임 밑줄 취소선\n- 목록 하나\n- 목록 둘\n[x] 끝낸 일\n[ ] 할 일\n\n끝"


@pytest.mark.parametrize("dirty, clean", [
    ("<strong>가</strong><em>나</em><ins>다</ins><strike>라</strike><del>마</del>", "<b>가</b><i>나</i><u>다</u><s>라</s><s>마</s>"),
    ("<p>한 줄</p><h2>제목 줄</h2><blockquote>인용</blockquote>", "<div>한 줄</div><div>제목 줄</div><div>인용</div>"),
    ("<ol><li>하나</li><li>둘</li></ol>", "<ul><li>하나</li><li>둘</li></ul>"),
    ('<span style="font-weight: 700; text-decoration: underline line-through">가</span>', "<b><u><s>가</s></u></b>"),
    ('<span style="font-style:italic">나</span><font color="red">다</font>', "<i>나</i>다"),
    ('<a href="https://example.com">링크 글자</a>', "링크 글자"),
    ("<li>목록 밖의 항목</li>", "<div>목록 밖의 항목</div>"),
    ("<ul><li>가<li>나</ul>", "<ul><li>가</li><li>나</li></ul>"),
    ("<b>안 닫은 굵게", "<b>안 닫은 굵게</b>"),
    ("<div><b>엇갈린</div> 닫기</b>", "<div><b>엇갈린</b></div> 닫기"),
    ("그냥 글자 &amp; 기호 < >", "그냥 글자 &amp; 기호 &lt; &gt;"),
    ("&lt;script&gt;alert(1)&lt;/script&gt;", "&lt;script&gt;alert(1)&lt;/script&gt;"),
    ("<i><u>풀린 목록</u></i><br><ul><li>남은 목록</li></ul>", "<i><u>풀린 목록</u></i><br><ul><li>남은 목록</li></ul>"),
])
def test_maps_other_markup_to_allowed_tags(dirty, clean):
    assert sanitize(dirty) == clean
    assert sanitize(clean) == clean                       # 두 번 돌려도 같음


@pytest.mark.parametrize("dirty", [
    "<script>alert(1)</script>글",
    "<SCRIPT SRC=//example.com/x.js></SCRIPT>글",
    "<img src=x onerror=alert(1)>글",
    '<div onclick="alert(1)" style="background:url(javascript:alert(1))" id="x" class="y">글</div>',
    '<b onmouseover=alert(1) contenteditable="false">글</b>',
    '<a href="javascript:alert(1)">글</a>',
    '<iframe src="https://example.com"></iframe>글',
    "<style>body{display:none}</style>글",
    "<svg><script>alert(1)</script></svg>글",
    "<math><mi xlink:href=\"data:x,<script>alert(1)</script>\">글</mi></math>글",
    "<object data=x></object><embed src=x>글",
    '<ul data-chk="<script>alert(1)</script>"><li data-done="\'><img src=x onerror=alert(1)>">글</li></ul>',
    "<div>글<script>안 닫은 스크립트",
    "<b <script>alert(1)</script>글",
    "<<script>script>alert(1)</script>글",
    "<!-- 주석 --><!DOCTYPE html><?php x ?>글",
    "<template><img src=x onerror=alert(1)></template>글",
    "<script/>alert(1)</script>글",
    "<style/>body{display:none}</style><iframe/>x</iframe>글",
    "<form action=x><input name=a value=b><button>글</button></form>",
    "<meta http-equiv=refresh content=0><link rel=stylesheet href=x><base href=x>글",
    "<div>글</div>\x00<scr\x00ipt>alert(1)</scr\x00ipt>",
    '<div data-msg="1&quot;><img src=x onerror=alert(1)>">글</div>',
    '<ul><li data-msg="7 onclick=alert(1)" data-done>글</li></ul>',
    "<div data-msg='3\"><script>alert(1)</script>'>글</div>",
])
def test_removes_everything_dangerous(dirty):
    clean = sanitize(dirty)
    assert only_allowed(clean), clean
    low = clean.lower()
    for bad in ("<script", "<img", "<iframe", "<svg", "<style", "onerror=", "onclick=", "onmouseover=", "href", "<a",
                "<input", "<form", "<meta", "<link", "<base", "<object", "<embed"):
        assert bad not in low, (bad, clean)
    assert "글" in clean or "스크립트" in dirty                # 글자는 남음 (안 닫은 script 안의 글만 빼고)
    assert sanitize(clean) == clean


def test_self_closed_drop_tags():
    """<script/> 는 브라우저가 여는 태그로 봄 → 안의 글까지 버림. svg·math 는 스스로 닫히므로 뒤의 글이 남아야 함"""
    assert sanitize("<script/>alert(1)</script>글") == "글"
    assert sanitize("<svg/>글 <math/>자") == "글 자"
    assert sanitize("<embed src=x>글<param name=a>자") == "글자"          # 닫는 태그가 없는 것 때문에 뒤가 사라지면 안 됨


def test_check_marks_are_fixed_values():
    assert sanitize('<ul data-chk="0"><li data-done="">가</li></ul>') == '<ul data-chk="1"><li data-done="1">가</li></ul>'
    assert sanitize('<ul DATA-CHK><li DATA-DONE>가</li></ul>') == '<ul data-chk="1"><li data-done="1">가</li></ul>'
    assert sanitize('<div data-chk="1" data-done="1">가</div>') == "<div>가</div>"      # 목록·항목에만 붙음


@pytest.mark.parametrize("blank", ["", "<br>", "<div><br></div>", "<div></div>", "<b></b>", "  \n ", "<div> </div>", None, 5, b"x", ["<b>"]])
def test_blank_becomes_empty(blank):
    assert sanitize(blank) == ""
    assert to_text(sanitize(blank)) == "" and to_text(None) == "" and to_text(7) == ""


def test_empty_check_item_is_kept():
    """내용 없이 '체크 칸'만 누른 직후의 꼴: 빈 글로 치지 않음 (칸이 사라지면 안 됨)"""
    assert sanitize('<ul data-chk="1"><li><br></li></ul>') == '<ul data-chk="1"><li><br></li></ul>'
    assert to_text('<ul data-chk="1"><li><br></li></ul>') == "[ ] "


def test_limits():
    assert sanitize("<div>" + "가" * 50 + "</div><div>뒤</div>", 20) == "<div>" + "가" * 20 + "</div>"   # 한도 뒤는 태그도 안 만듦
    assert to_text(sanitize("<b>" + "나" * 30000 + "</b>")) == "나" * sticky_html.MAX_TEXT
    many = sanitize("<b>가</b>" * 10000)
    assert many.count("<b>") <= sticky_html.MAX_TAGS and to_text(many) == "가" * 10000
    deep = sanitize("<div>" * 500 + "깊은 글" + "</div>" * 500)
    assert deep.count("<div>") <= sticky_html.MAX_DEPTH and to_text(deep) == "깊은 글"
    assert sanitize(deep) == deep and only_allowed(deep)
    assert sanitize("<b>가</b>", 0) == ""


def test_plain_text_and_back():
    assert plain_to_html("첫 줄\n\n셋째 줄 <b> & 기호") == "<div>첫 줄</div><div><br></div><div>셋째 줄 &lt;b&gt; &amp; 기호</div>"
    assert plain_to_html("윈도우\r\n줄바꿈\r끝") == "<div>윈도우</div><div>줄바꿈</div><div>끝</div>"
    for bad in ("", None, 3):
        assert plain_to_html(bad) == ""
    for text in ("한 줄", "첫 줄\n둘째 줄", "첫 줄\n\n\n넷째 줄", "  들여쓴 줄\n- 줄표로 쓴 목록", "a < b && c > d"):
        html = plain_to_html(text)
        assert sanitize(html) == html and to_text(html) == text       # 글자만 메모는 그대로 돌아옴


def test_to_text_details():
    assert to_text("<div>가</div><div><br></div><div>나</div>") == "가\n\n나"
    assert to_text("가<br>나<br>") == "가\n나"
    assert to_text("<div>빈칸\xa0둘</div>") == "빈칸 둘"
    assert to_text("<ul><li>바깥<ul data-chk=\"1\"><li>안쪽</li></ul></li></ul>") == "- 바깥\n[ ] 안쪽"
    assert to_text("<div>&lt;b&gt; &amp;</div>") == "<b> &"
    assert to_text("<div>끝 줄</div><div><br></div><div><br></div>") == "끝 줄"


# ---- 쪽지 연결(핀): 한 줄에 붙는 받은 소식 번호 ----
def test_pin_is_kept_on_lines():
    html = ('<div data-msg="12">회신 걷기</div>'
            '<ul data-chk="1"><li data-done="1" data-msg="3">끝낸 일</li><li data-msg="40">할 일</li><li>그냥 줄</li></ul>'
            '<ul><li data-msg="5"><b>굵은</b> 줄</li></ul>')
    assert sanitize(html) == html and only_allowed(html)
    assert sanitize(sanitize(html)) == html                     # 두 번 돌려도 같음


@pytest.mark.parametrize("dirty, clean", [
    ('<div data-msg="007">가</div>', '<div data-msg="7">가</div>'),                  # 앞의 0 은 뗌
    ('<p DATA-MSG="8">가</p>', '<div data-msg="8">가</div>'),                        # 다른 줄 태그·대문자 이름
    ('<li data-msg="9">목록 밖</li>', '<div data-msg="9">목록 밖</div>'),
    ('<ul><li data-msg="3" data-done="x">가</li></ul>', '<ul><li data-done="1" data-msg="3">가</li></ul>'),    # 적는 차례는 늘 같음
    ('<div data-msg="4" data-msg="5">가</div>', '<div data-msg="4">가</div>'),       # 둘이면 앞의 것 (브라우저와 같음)
    ('<div data-msg="999999999999999">가</div>', '<div data-msg="999999999999999">가</div>'),
])
def test_pin_is_written_one_way(dirty, clean):
    assert sanitize(dirty) == clean
    assert sanitize(clean) == clean


@pytest.mark.parametrize("value", ['=""', "", '="abc"', '="1 2"', '=" 12"', '="12 "', '="12\n"', '="-3"', '="+3"', '="1.5"',
                                   '="0"', '="000"', '="1234567890123456"', '="１２"', '="٣"', '="1e3"', '="0x1f"'])
def test_bad_pin_is_dropped_but_the_line_stays(value):
    """숫자가 아니거나 너무 길면 표시만 버림 (줄은 그대로)"""
    assert sanitize(f"<div data-msg{value}>가</div>") == "<div>가</div>"
    assert sanitize(f'<ul data-chk="1"><li data-done="1" data-msg{value}>나</li></ul>') == '<ul data-chk="1"><li data-done="1">나</li></ul>'


def test_pin_only_goes_on_lines():
    assert sanitize('<ul data-msg="1"><li>가</li></ul>') == "<ul><li>가</li></ul>"
    assert sanitize('<b data-msg="1">가</b><span data-msg="2">나</span><i data-msg="3">다</i>') == "<b>가</b>나<i>다</i>"
    assert sanitize('<div>가<br data-msg="4">나</div>') == "<div>가<br>나</div>"
    assert sanitize('<div data-msg="5"><br></div>') == ""                 # 빈 줄뿐인 메모는 그대로 빈 글


def test_pin_does_not_change_the_plain_text():
    """글자만 뽑은 것이 같아야 함: 다르면 저장할 때 꾸민 글을 버리고 글자만 남겨서 핀이 사라짐"""
    pinned = ('<div data-msg="12">회신 걷기</div><ul data-chk="1"><li data-done="1" data-msg="3">끝낸 일</li>'
              '<li data-msg="40">할 일</li></ul><ul><li data-msg="5">줄</li></ul>')
    plain = re.sub(r' data-msg="[0-9]+"', "", pinned)
    assert to_text(pinned) == to_text(plain) == "회신 걷기\n[x] 끝낸 일\n[ ] 할 일\n- 줄"
    assert "data-msg" not in to_text(pinned) and "12" not in to_text(pinned)


def test_pin_survives_saving(tmp_path):
    """저장소를 거쳐도 핀이 남고 (꾸민 글이 글자만으로 떨어지지 않음), 다시 열어도 그대로"""
    from app.storage import Storage
    path = str(tmp_path / "t.db")
    store = Storage(path)
    html = '<div data-msg="12">회신 걷기</div><ul data-chk="1"><li data-done="1" data-msg="3">끝낸 일</li></ul>'
    note = store.add_sticky_note(title="학급", body_html=html)
    assert note["body_html"] == html and note["body"] == "회신 걷기\n[x] 끝낸 일"
    changed = store.update_sticky_note(note["id"], body_html='<div data-msg="0012">회신 걷기</div><div data-msg="x">둘째 줄</div>')
    assert changed["body_html"] == '<div data-msg="12">회신 걷기</div><div>둘째 줄</div>'
    store.conn.close()
    again = Storage(path).get_sticky_note(note["id"])
    assert again["body_html"] == '<div data-msg="12">회신 걷기</div><div>둘째 줄</div>'


def test_pin_odd_spellings():
    assert sanitize('<div data-msg="x" data-msg="5">가</div>') == "<div>가</div>"          # 브라우저처럼 앞의 것만 봄
    assert sanitize('<div data-msg="&#49;&#50;">가</div>') == '<div data-msg="12">가</div>'  # 글자 참조는 브라우저도 숫자로 읽음
    kept = '<ul data-chk="1"><li data-msg="5"><br></li></ul>'                              # 글 없이 핀만 있는 체크 칸
    assert sanitize(kept) == kept and to_text(kept) == to_text('<ul data-chk="1"><li><br></li></ul>') == "[ ] "
