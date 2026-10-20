"""失效电平对比段渲染（build_report 与 verify_report_traceability 共用，R105-B″）。

单一渲染实现：build_report 用它生成报告节；verify_report_traceability 从
events.jsonl 的 ``failure_level`` 事件重建同一批条目，用**同一个函数**生成
期望节文本，再与报告节逐字比对——两侧不存在第二套句式/列序/舍入实现，
不会因解析口径漂移互相误判（B′ 的解析-比对拉锯被整节重生成取代）。

节正文固定形态：

- 无条目 → :data:`NO_FAILURE_NOTE` 单行；
- 有跨样式数据 → 表头+分隔+每样式一行（中位数升序）+ 空行 + 结论行；
- 单样式/全 unknown 降级 → 结论行（compare_failure_boundaries 口径）。

``failure_section_body`` 只做渲染，不做校验；条目形状非法由
:func:`compare_failure_boundaries` 抛 ValueError（build_report 转缺项段）。
"""
from __future__ import annotations

import re

from src.compare_failure_boundaries.compare_failure_boundaries import (
    compare_failure_boundaries,
)

__all__ = [
    "FAILURE_SECTION_TITLE",
    "NO_FAILURE_NOTE",
    "failure_section_body",
    "sanitize_cell",
]

#: 单元格内全部换行族字符（含 CR/U+2028/U+2029/NEL/垂直制表等）——统一折叠为
#: ' / '，防动态字段把表格/单行拆成多行（B18 中#8/#9；R105 复审 F06–F08）。
_LINE_BREAK_RE = re.compile("[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]")


def sanitize_cell(text: str) -> str:
    """表格/单行单元格消毒：换行族 → ' / '、'|' → '\\|'（注入字段不破坏结构）。"""
    return _LINE_BREAK_RE.sub(" / ", text).replace("|", "\\|")

#: 失效电平对比节标题（报告与验证器共用的唯一定位锚）。
FAILURE_SECTION_TITLE = "## 失效电平对比"

#: 无失效数据时的固定正文（空条目不虚构对比表）。
NO_FAILURE_NOTE = (
    "无失效数据：result['failure_levels'] 为空——跳过失效电平对比段（不虚构对比表）"
)


def sanitize_cell(text: str) -> str:
    """表格/单行单元格消毒：换行族 → ' / '、'|' → '\\|'（注入字段不破坏结构）。"""
    return _LINE_BREAK_RE.sub(" / ", text).replace("|", "\\|")


def failure_section_body(entries: list) -> list[str]:
    """失效电平对比节正文行（不含标题；build_report 与验证器共用）。

    Args:
        entries: failure_level 条目 list[dict]（style/failure_level_db/
            freq_mhz 等）；空 list → 单行「无失效数据」固定注。

    Returns:
        list[str]: 正文行：表头/分隔/数据行（有跨样式对比时）+ 空行 + 结论行。

    Raises:
        ValueError: entries 非 list 或元素非 dict（compare_failure_boundaries
            形状先拒——build_report 捕获后落缺项段，不虚构）。
    """
    if not entries:
        return [NO_FAILURE_NOTE]
    boundary = compare_failure_boundaries(entries)
    lines: list[str] = []
    if boundary["comparison"]:
        lines.append(
            "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |"
        )
        lines.append("> | --- | --- | --- | --- | --- |")
        for row in boundary["comparison"]:
            lines.append(
                f"> | {sanitize_cell(str(row['style']))} | {row['median_level_db']} dB"
                f" | {row['n_runs']}"
                f" | {row['min_db']} dB | {row['max_db']} dB |"
            )
        lines.append("")
    lines.extend(f"> 结论：{part}" for part in str(boundary["conclusion"]).splitlines())
    return lines
