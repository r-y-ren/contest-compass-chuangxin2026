"""抽取报告关键数字与行号——重写规约与签名意图详见 fn_docs/responsibility.md。

正则逐行扫「数值+单位」模式（dBm/dB/dBµV/dBuV/MHz/GHz/ms/s/%/Hz；表格单元格
"| x dBm |" 属普通行，天然覆盖）：数值支持整数/小数/科学计数（1e6/2.4e9/
-3.5E-2），可隔空白紧贴单位；输出
[{'value': float, 'unit': str, 'line_no': 1-based, 'context': 该行截短 60 字符}]，
行内多数字逐一抽、重复值多处出现如实保留、无非数值行贡献空。

**抽取前按可见文本归一**（R105 复审 N-01/N-04/N-12/C3-01/C3-03/C3-04）：
HTML 实体解码 + 去除标签 + 换行族折为空格 + NFKC（全角/上标数字）+ 去
Cf/Mn/Me 与不可见填充符（零宽/组合符/Hangul filler/对象替换等）+ 列表项目
符号剥离 + 减号变体（U+2212/短破折/全角/实体）→ '-' + 符号与数字间空白合并
+ 千分位分隔（多组逗号/空格/下划线/撇号）去除。归一只用于抽取，行号与上下文
仍是报告原文。

report_md 非 str → ValueError；正常文本不抛出（无匹配返回空列表）。
"""
from __future__ import annotations

import html
import re
import unicodedata

__all__ = [
    "extract_report_numbers",
    "normalize_number_text",
    "normalize_visible_text",
    "contains_thousands_number",
]

#: 上下文行截短上限（字符）。
CONTEXT_MAX_CHARS = 60

#: Unicode 减号（U+2212）——报告文本常见形，float() 前归一为 ASCII '-'。
_UNICODE_MINUS = "−"

#: 减号同形字符（U+2212 数学减号 / U+2013 短破折 / U+2014 长破折 /
#: U+2010/U+2011 连字符 / U+FF0D 全角连字符）→ ASCII '-'。
_MINUS_TRANSLATION = str.maketrans(
    {char: "-" for char in "−–—‐‑－"}
)

#: HTML 标签（行内/块级）——可见文本为标签外内容，数字不应被标签拆开。
_TAG_RE = re.compile(
    r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^>]*)?/?>"
)

#: 常见分数字符（NFKC 会拆成 1⁄2 导致只抽分母）——先映射为小数字面量。
_VULGAR_FRACTIONS = {
    "½": "0.5",
    "¼": "0.25",
    "¾": "0.75",
    "⅓": "0.3333333333333333",
    "⅔": "0.6666666666666666",
    "⅛": "0.125",
    "⅜": "0.375",
    "⅝": "0.625",
    "⅞": "0.875",
}

#: 罗马数字 1–12（Unicode 罗马数字字符；中文数词仍不在抽取范围）。
_ROMAN_NUMERALS = {
    "Ⅰ": 1, "Ⅱ": 2, "Ⅲ": 3, "Ⅳ": 4, "Ⅴ": 5, "Ⅵ": 6,
    "Ⅶ": 7, "Ⅷ": 8, "Ⅸ": 9, "Ⅹ": 10, "Ⅺ": 11, "Ⅻ": 12,
    "ⅰ": 1, "ⅱ": 2, "ⅲ": 3, "ⅳ": 4, "ⅴ": 5, "ⅵ": 6,
    "ⅶ": 7, "ⅷ": 8, "ⅸ": 9, "ⅹ": 10, "ⅺ": 11, "ⅻ": 12,
}

#: Markdown 链接/图片：保留可见链接文本（数字在文本里），丢弃 URL。
_MD_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")

#: Markdown 强调/代码/删除线/转义标记——渲染后不显示，数字不应被其拆开。
_MARKDOWN_MARKUP_RE = re.compile(r"[*_~`\\]")

#: 换行族（含 U+2028/U+2029/NEL/垂直制表/换页）——可见文本按空格处理。
_LINEBREAK_RE = re.compile("[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]")

#: 不可见填充/拆分字符（Cf/Mn/Me 之外）：Hangul filler、盲文空白、对象替换、
#: 蒙古/越南变体选择符等——数字中夹这些字符在渲染中不可见。
_INVISIBLE_EXTRA = frozenset(
    "\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufffc"
)

#: 符号与数字之间的空白（`- 2400.0` → `-2400.0`；前缀非字词/点，且前两字符
#: 不是「数字+空白」——"3 - 4 dB" 的区间连字符不误当负号）。
_SIGN_SPACE_RE = re.compile(r"(?<![\d.])(?<!\d\s)-\s+(?=\d)")

#: 列表/引用项目符号（行首或 blockquote 后的 `- ` / `* ` / `+ `）——渲染为正数
#: 条目，不得当负号（C3-04）。
_BULLET_RE = re.compile(
    r"^(\s*(?:>\s*)*(?:\d+[.)]\s+)?)[-*+]\s+(?=\S)"
)

#: 合法千分位数字（可多组）：`2,400,000.0`；前后不得紧贴字词/逗号（CSV 字段
#: 分隔不合并）。
_GROUPED_NUMBER_RE = re.compile(
    r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w,])"
)

#: 逗号+空白分隔的千分位（`1, 234.5`）——渲染为分组数字。
_COMMA_SPACE_GROUP_RE = re.compile(
    r"(?<=\d),\s+(?=\d{3}(?:\.\d+|\s*(?:dBm|dBµV|dBμV|dBuV|dB|MHz|GHz|Hz)|$))"
)

#: 松散千分位分隔（空格/下划线/撇号/NBSP；后随 3 位 + 小数/单位/行尾）。
_LOOSE_GROUP_RE = re.compile(
    r"(?<=\d)[ _'’\u00a0](?=\d{3}(?:\.\d+|\s*(?:dBm|dBµV|dBμV|dBuV|dB|MHz|GHz|Hz)|$))"
)

#: 数值+单位模式：符号仅在不紧跟在字词/点后时视为负号（"3-4 dB"/"3−4 dB" 取 4
#: 不取 -4——区间连字符/减号非负号）；负号字符类 [-−] 含 U+2212；单位交替按
#: 长前缀优先排序（dBµV/dBuV 先于 dBm/dB、dBm 先于 dB、MHz/GHz 先于 Hz、
#: ms 先于 s）；(?!\w) 词界防截短单位误匹配（"10 dBi"/"4 MHzx" 不抽）；
#: '/' 非 \w——复合单位 "-30 dBm/Hz" 抽 (-30, 'dBm') 如实保留（功率谱密度口径）。
#: 跨行/跨列值-单位：数量行尾 + 下一行纯单位（`2400.0` / `dB`；表格 `| 2400.0 |` / `| dB |`）。
_TRAILING_VALUE_RE = re.compile(r"(?<![\w.])(?P<value>[-−]?\d+(?:\.\d+)?)\s*$")
_PURE_UNIT_RE = re.compile(
    r"^(?P<unit>dBµV|dBμV|dBuV|dBm|dB|MHz|GHz|ms|Hz|s|%)$"
)

_NUMBER_UNIT_RE = re.compile(
    r"(?P<value>(?<![\w.])[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"\s*[|]?\s*[>]?\s*(?:[（(]\s*)?"
    r"(?P<unit>dBµV|dBμV|dBuV|dBm|dB|MHz|GHz|ms|Hz|s|%)"
    r"(?:\s*[）)])?(?!\w)"
)


def contains_thousands_number(text: str) -> bool:
    """文本是否含千分位/松散分组数字——数据侧快路径判定。"""
    return (
        _GROUPED_NUMBER_RE.search(text) is not None
        or _COMMA_SPACE_GROUP_RE.search(text) is not None
        or _LOOSE_GROUP_RE.search(text) is not None
    )


def normalize_visible_text(text: str, *, strip_markup: bool = True) -> str:
    """可见文本归一：HTML 实体解码 + 去标签 + 换行折空格 + NFKC + 去不可见符。

    结构识别（标题/表头/结论）与数字抽取共用，保证「浏览器看到的」与
    「校验读到的」一致（C3-01/C3-05）。
    """
    text = html.unescape(text)
    text = _TAG_RE.sub("", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    if strip_markup:
        text = _MARKDOWN_MARKUP_RE.sub("", text)
    text = _LINEBREAK_RE.sub(" ", text)
    for char, replacement in _VULGAR_FRACTIONS.items():
        text = text.replace(char, replacement)
    for char, value in _ROMAN_NUMERALS.items():
        text = text.replace(char, str(value))
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        char
        for char in text
        if unicodedata.category(char) not in ("Cf", "Mn", "Me")
        and char not in _INVISIBLE_EXTRA
    )


def _strip_grouping(text: str) -> str:
    """去除千分位分隔（多组/松散）直到稳定——CSV 字段逗号不命中。"""
    previous = None
    while previous != text:
        previous = text
        text = _GROUPED_NUMBER_RE.sub(
            lambda match: match.group().replace(",", ""), text
        )
        text = _COMMA_SPACE_GROUP_RE.sub("", text)
        text = _LOOSE_GROUP_RE.sub("", text)
    return text


def normalize_number_text(
    text: str, *, strip_grouping: bool = True, fast_path: bool = True
) -> str:
    """数字抽取/数据 token 化共用的可见形态归一（不改行结构）。

    可见文本归一（实体/标签/换行/NFKC/不可见符）+ 列表项目符号剥离 + 减号同形
    归一 + 符号后空白合并 + 千分位去除。纯 ASCII 且无标签/实体/符号空白/
    千分位的行直接返回（monitor.csv 等大文件快路径）。
    """
    if (
        fast_path
        and text.isascii()
        and "<" not in text
        and "&" not in text
        and "- " not in text
        and not contains_thousands_number(text)
    ):
        return text
    normalized = normalize_visible_text(text)
    previous = None
    while previous != normalized:
        previous = normalized
        normalized = _BULLET_RE.sub(lambda match: match.group(1), normalized)
    normalized = normalized.translate(_MINUS_TRANSLATION)
    if strip_grouping:
        normalized = _strip_grouping(normalized)
    return _SIGN_SPACE_RE.sub("-", normalized)


def _to_float(raw: str) -> float:
    """数值文本 → float（归一后已是 ASCII '-'；保留 U+2212 兜底）。"""
    return float(raw.replace(_UNICODE_MINUS, "-"))


def extract_report_numbers(report_md: str) -> list:
    """抽取报告关键数字与行号。

    逐行 finditer：每个「数值+单位」命中产出一个条目（行内多值逐一抽、重复值
    保留），条目含 'value'（float，科学计数按面值换算）、'unit'（命中的单位词，
    dBµV/dBuV 双形等同族）、'line_no'（1-based 行号）、'context'（报告原文该行
    截短至 CONTEXT_MAX_CHARS 字符）。抽取前经 :func:`normalize_number_text`
    归一（零宽字符/减号变体/符号后空白/千分位不造成漏抽或符号丢失）。
    表格行（如 "| -20.5 dBm | 30 dB |"）按普通行扫描即覆盖。report_md 非 str →
    ValueError；str 输入绝不抛出，无非数值行/空文本返回空列表。
    """
    if not isinstance(report_md, str):
        raise ValueError(
            f"report_md 必须为 str，实际 {type(report_md).__name__}: {report_md!r}"
        )

    entries: list[dict] = []
    # 只按 '\n' 切行（不用 str.splitlines——U+2028/U+2029/NEL 等会被它当行界，
    # 与 Markdown 渲染口径不一致，可被用来把多行伪装成校验行；R105 复审 C-4）。
    for line_no, line in enumerate(report_md.split("\n"), start=1):
        context = line[:CONTEXT_MAX_CHARS]
        for match in _NUMBER_UNIT_RE.finditer(
            normalize_number_text(line, fast_path=False)
        ):
            entries.append(
                {
                    "value": _to_float(match.group("value")),
                    # NFKC 把微符号 U+00B5 归一为希腊 μ（U+03BC）——输出统一回
                    # dBµV 正字形（测试/消费方按既有口径）。
                    "unit": match.group("unit").replace("μ", "µ"),
                    "line_no": line_no,
                    "context": context,
                }
            )
    # 跨行/跨列值-单位（C4-2）：值独占行尾、下一行仅单位——可见读数仍应回查。
    lines = report_md.split("\n")
    for index in range(len(lines) - 1):
        first = normalize_number_text(lines[index], fast_path=False).strip()
        first = first.lstrip(">").strip()
        first = re.sub(r"\|\s*$", "", first).strip()
        second = normalize_number_text(lines[index + 1], fast_path=False).strip()
        second = second.lstrip(">").strip().strip("|").strip()
        value_match = _TRAILING_VALUE_RE.search(first)
        unit_match = _PURE_UNIT_RE.fullmatch(second)
        if value_match is None or unit_match is None:
            continue
        if _NUMBER_UNIT_RE.search(first):
            continue
        entries.append(
            {
                "value": _to_float(value_match.group("value")),
                "unit": unit_match.group("unit").replace("μ", "µ"),
                "line_no": index + 1,
                "context": lines[index][:CONTEXT_MAX_CHARS],
            }
        )
    return entries
