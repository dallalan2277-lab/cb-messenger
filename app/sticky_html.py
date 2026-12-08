"""스티커 메모의 꾸민 글 (굵게·기울임·밑줄·취소선·목록·체크 칸).

화면(calendar.html · sticky.html)에서 받은 HTML 을 그대로 저장하지 않는다.
허용한 꼴만 새로 만들어 남기고 (태그 이름은 고정된 몇 개, 속성은 체크 표시 둘과 쪽지 연결 번호뿐),
나머지 태그는 글자만 남기며 script·style 같은 것은 내용까지 버린다.
화면은 이 결과만 innerHTML 로 넣는다. 표준 라이브러리만 쓴다.

- sanitize(html)      : 안전한 HTML. 두 번 돌려도 결과가 같다.
- to_text(html)       : 꾸밈을 뺀 글 (목록은 "- ", 체크 칸은 "[ ] " / "[x] ").
- plain_to_html(text) : 예전처럼 글자만 있는 메모를 화면에 넣을 꼴로.

쪽지 연결(핀): 한 줄(div · li)에 data-msg="받은 소식 번호" 를 붙일 수 있다. 숫자만 받아 다시 적고
(앞의 0 은 뗌), 숫자가 아니면 그 표시만 버리고 줄은 남긴다. to_text 에는 나타나지 않는다.
"""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

MAX_TEXT = 20000      # 글자 수 한도 (storage.STICKY_BODY_MAX 와 같음)
MAX_TAGS = 4000       # 만들어 내는 태그 수 한도
MAX_DEPTH = 24        # 겹치는 깊이 한도
MSG_ID_DIGITS = 15    # 쪽지 연결 번호의 자릿수 한도

_INLINE = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "ins": "u", "s": "s", "strike": "s", "del": "s"}
_BLOCK = {"div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "section", "article", "header",
          "footer", "tr", "table", "dl", "dt", "dd"}
_LIST = {"ul", "ol"}
# 내용까지 통째로 버리는 것
_DROP = {"script", "style", "head", "title", "iframe", "object", "template", "noscript", "textarea",
         "select", "svg", "math", "noframes", "audio", "video", "canvas"}
# 닫는 태그가 없는 것 (br 만 남기고 나머지는 버림). embed 도 여기: 통째로 버리는 쪽에 두면 뒤따르는 글까지 사라짐
_VOID = {"br", "img", "input", "hr", "meta", "link", "area", "base", "col", "source", "track", "wbr", "embed", "param"}


def _style_tags(style: str) -> list:
    """브라우저가 가끔 span style 로 꾸밈을 적는다 → 같은 뜻의 태그로."""
    out = []
    text = (style or "").lower()
    weight = re.search(r"font-weight\s*:\s*([a-z0-9]+)", text)
    if weight and (weight.group(1) in ("bold", "bolder") or (weight.group(1).isdigit() and int(weight.group(1)) >= 600)):
        out.append("b")
    if re.search(r"font-style\s*:\s*(italic|oblique)", text):
        out.append("i")
    deco = " ".join(re.findall(r"text-decoration(?:-line)?\s*:\s*([^;]+)", text))
    if "underline" in deco:
        out.append("u")
    if "line-through" in deco:
        out.append("s")
    return out


def _msg_attr(attrs) -> str:
    """줄에 붙은 쪽지 연결 번호 → ' data-msg="12"' (없거나 숫자가 아니면 빈 글). 같은 표시가 둘이면 앞의 것."""
    for key, value in attrs:
        if str(key).lower() != "data-msg":
            continue
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,%d}" % MSG_ID_DIGITS, value) and int(value) > 0:
            return f' data-msg="{int(value)}"'
        return ""
    return ""


class _Cleaner(HTMLParser):
    def __init__(self, max_text: int):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []        # [(받은 태그 이름, [내보낸 태그들])]
        self.left = max_text
        self.tags = 0
        self.skip = ""         # 통째로 버리는 중인 태그 이름
        self.skip_depth = 0

    # ---- 내보내기 ----
    def _open(self, source: str, outs: list, attrs: str = "") -> None:
        if len(self.stack) >= MAX_DEPTH * 4:
            return                                   # 너무 깊으면 더 따라가지 않음 (글자는 남음)
        if len(self.stack) >= MAX_DEPTH or self.tags + len(outs) > MAX_TAGS or self.left <= 0:
            outs = []
        for i, tag in enumerate(outs):
            self.out.append(f"<{tag}{attrs if i == 0 else ''}>")
        self.tags += len(outs)
        self.stack.append((source, outs))

    def _close_top(self) -> None:
        _source, outs = self.stack.pop()
        for tag in reversed(outs):
            self.out.append(f"</{tag}>")

    def _close_through(self, index: int) -> None:
        while len(self.stack) > index:
            self._close_top()

    def _find(self, names) -> int:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] in names:
                return i
        return -1

    def _in_list(self) -> bool:
        return any("ul" in outs for _source, outs in self.stack)

    # ---- 읽기 ----
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.skip:
            if tag == self.skip:
                self.skip_depth += 1
            return
        if tag in _DROP:
            self.skip, self.skip_depth = tag, 1
            return
        names = {str(key).lower() for key, _value in attrs}
        if tag == "br":
            if self.tags < MAX_TAGS and self.left > 0:
                self.out.append("<br>")
                self.tags += 1
            return
        if tag in _VOID:
            return
        if tag in _INLINE:
            self._open(tag, [_INLINE[tag]])
        elif tag in _LIST:
            self._open(tag, ["ul"], ' data-chk="1"' if "data-chk" in names else "")
        elif tag == "li":
            # <li>가<li>나 처럼 안 닫고 이어 쓴 경우: 같은 목록 안의 앞 항목을 먼저 닫음
            li = self._find({"li"})
            if li >= 0 and li > self._find(_LIST):
                self._close_through(li)
            if self._in_list():
                self._open(tag, ["li"], (' data-done="1"' if "data-done" in names else "") + _msg_attr(attrs))
            else:
                self._open(tag, ["div"], _msg_attr(attrs))    # 목록 밖의 항목은 그냥 한 줄
        elif tag in _BLOCK:
            self._open(tag, ["div"], _msg_attr(attrs))
        elif tag in ("span", "font"):
            style = next((value for key, value in attrs if str(key).lower() == "style"), "") or ""
            self._open(tag, _style_tags(style))
        else:
            self._open(tag, [])                       # 모르는 태그: 글자만 남김

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in _VOID:
            self.handle_starttag(tag, attrs)
        elif tag in _DROP:
            # <script/> 처럼 써도 브라우저는 여는 태그로 봄 → 닫는 태그까지 버림 (svg·math 는 정말로 스스로 닫힘)
            if tag not in ("svg", "math"):
                self.handle_starttag(tag, attrs)
        elif not self.skip:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip:
            if tag == self.skip:
                self.skip_depth -= 1
                if self.skip_depth <= 0:
                    self.skip = ""
            return
        index = self._find({tag})
        if index >= 0:
            self._close_through(index)                # 사이에 덜 닫힌 것까지 함께 닫음

    def handle_data(self, data):
        if self.skip or not data or self.left <= 0:
            return
        data = data[:self.left]
        self.left -= len(data)
        self.out.append(_html.escape(data, quote=False))

    def result(self) -> str:
        self.close()
        self._close_through(0)
        return "".join(self.out)


def sanitize(html, max_text: int = MAX_TEXT) -> str:
    """받은 HTML 에서 허용한 꾸밈만 남김. 글자가 아니면 빈 글."""
    if not isinstance(html, str) or not html:
        return ""
    cleaner = _Cleaner(max(0, int(max_text)))
    try:
        cleaner.feed(html.replace("\x00", ""))
        out = cleaner.result()
    except Exception:  # noqa: BLE001 - 이상한 입력이면 꾸밈을 버리고 글자만
        return _html.escape(re.sub(r"<[^>]*>", "", html)[:max_text], quote=False)
    return "" if _is_blank(out) else out


def _is_blank(html: str) -> bool:
    """글자도 목록도 없는 빈 줄뿐인지 (브라우저가 다 지운 뒤 남기는 <br>·<div><br></div>)."""
    return "<li" not in html and not re.sub(r"<[^>]*>", "", html).strip() and html.count("<br>") <= 1


class _Texter(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.buf = []
        self.started = False       # 지금 줄에 무엇인가(머리표 포함) 있는지
        self.lists = []            # 열려 있는 목록마다 체크 목록인지

    def _flush(self, force: bool = False) -> None:
        if self.started or force:
            self.lines.append("".join(self.buf))
        self.buf, self.started = [], False

    def handle_starttag(self, tag, attrs):
        names = {str(key).lower() for key, _value in attrs}
        if tag == "br":
            self._flush(force=True)
        elif tag == "ul":
            self._flush()
            self.lists.append("data-chk" in names)
        elif tag == "li":
            self._flush()
            check = bool(self.lists and self.lists[-1])
            self.buf.append(("[x] " if "data-done" in names else "[ ] ") if check else "- ")
            self.started = True
        elif tag == "div":
            self._flush()

    def handle_endtag(self, tag):
        if tag in ("div", "li"):
            self._flush()
        elif tag == "ul":
            self._flush()
            if self.lists:
                self.lists.pop()

    def handle_data(self, data):
        if data:
            self.buf.append(data)
            self.started = True


def to_text(html) -> str:
    """꾸밈을 뺀 글. sanitize 를 거친 HTML 을 받는다고 본다 (아니어도 글자만 뽑음)."""
    if not isinstance(html, str) or not html:
        return ""
    texter = _Texter()
    try:
        texter.feed(html)
        texter.close()
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]*>", "", html)
    texter._flush()
    return "\n".join(texter.lines).replace("\xa0", " ").rstrip("\n")


def plain_to_html(text) -> str:
    """글자만 있는 메모 → 한 줄에 <div> 하나."""
    if not isinstance(text, str) or not text:
        return ""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "".join(f"<div>{_html.escape(line, quote=False) or '<br>'}</div>" for line in lines)
