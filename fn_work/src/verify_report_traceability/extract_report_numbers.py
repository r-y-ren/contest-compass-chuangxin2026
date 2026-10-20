"""抽取报告关键数字与行号——重写规约与签名意图详见 fn_docs/responsibility.md。

正则逐行扫「数值+单位」模式（dBm/dB/dBµV/dBuV/MHz/GHz/ms/s/%/Hz；表格单元格
"| x dBm |" 属普通行，天然覆盖）：数值支持整数/小数/科学计数（1e6/2.4e9/
-3.5E-2），可隔空白紧贴单位；输出
[{'value': float, 'unit': str, 'line_no': 1-based, 'context': 该行截短 60 字符}]，
行内多数字逐一抽、重复值多处出现如实保留、无非数值行贡献空。

**抽取前归一**（R105 复审 N-01/N-04/N-12）：NFKC（全角/上标数字）+ 去 Unicode
Cf（零宽/双向控制，防 `9\\u200b9` 被拆成末位数字）+ 减号变体（U+2212/短破折/
全角）→ '-' + 符号与数字间空白合并 + 数字千分位逗号去除。归一只用于抽取，
行号与上下文仍是报告原文。

report_md 非 str → ValueError；正常文本不抛出（无匹配返回空列表）。
"""
from __future__ import annotations

import re
import unicodedata

__all__ = [
    "extract_report_numbers",
    "normalize_number_text",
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

#: 符号与数字之间的空白（`- 2400.0` → `-2400.0`；前缀非字词/点，且前两字符
#: 不是「数字+空白」——"3 - 4 dB" 的区间连字符不误当负号）。
_SIGN_SPACE_RE = re.compile(r"(?<![\d.])(?<!\d\s)-\s+(?=\d)")

#: 数字千分位逗号（`2,400.0` → `2400.0`；仅「3 位 + 小数/单位」形态——CSV
#: 字段分隔逗号不合并）。
_THOUSANDS_RE = re.compile(
    r"(?<=\d),(?=\d{3}(?:\.\d+|\s*(?:dBm|dBµV|dBuV|dB|MHz|GHz|Hz)))"
)

#: 数值+单位模式：符号仅在不紧跟在字词/点后时视为负号（"3-4 dB"/"3−4 dB" 取 4
#: 不取 -4——区间连字符/减号非负号）；负号字符类 [-−] 含 U+2212；单位交替按
#: 长前缀优先排序（dBµV/dBuV 先于 dBm/dB、dBm 先于 dB、MHz/GHz 先于 Hz、
#: ms 先于 s）；(?!\w) 词界防截短单位误匹配（"10 dBi"/"4 MHzx" 不抽）；
#: '/' 非 \w——复合单位 "-30 dBm/Hz" 抽 (-30, 'dBm') 如实保留（功率谱密度口径）。
_NUMBER_UNIT_RE = re.compile(
    r"(?P<value>(?<![\w.])[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"\s*(?P<unit>dBµV|dBμV|dBuV|dBm|dB|MHz|GHz|ms|Hz|s|%)(?!\w)"
)


def contains_thousands_number(text: str) -> bool:
    """文本是否含「千分位逗号数字」（`2,400.0 dB`）——数据侧快路径判定。"""
    return _THOUSANDS_RE.search(text) is not None


def normalize_number_text(text: str) -> str:
    """数字抽取/数据 token 化共用的可见形态归一（不改行结构）。

    NFKC + 去 Cf + 减号同形归一 + 符号后空白合并 + 千分位逗号去除。
    纯 ASCII 且无「符号+空白」/无千分位数字的行直接返回（monitor.csv 等大
    文件的快路径——CSV 字段分隔逗号不触发归一）。
    """
    if text.isascii() and "- " not in text and _THOUSANDS_RE.search(text) is None:
        return text
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(
        char
        for char in normalized
        if unicodedata.category(char) not in ("Cf", "Mn", "Me")
    )
    normalized = normalized.translate(_MINUS_TRANSLATION)
    normalized = _SIGN_SPACE_RE.sub("-", normalized)
    return _THOUSANDS_RE.sub("", normalized)


def _to_float(raw: str) -> float:
    """数值文本 → float：U+2212 减号先归一为 ASCII '-'（float 不认 U+2212）。"""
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
        for match in _NUMBER_UNIT_RE.finditer(normalize_number_text(line)):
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
    return entries
