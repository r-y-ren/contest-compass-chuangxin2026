"""报告派生行结构识别（build_report 清单收集与 verify_report_traceability 共用）。

R105-B′：派生值清单只登记**行号**（``{"version": 1, "derived_lines": [...]}``），
因此「哪些行是派生值行」必须由报告文本的固定结构唯一判定。本模块只做结构识别
与表格分列，不读数据文件、不做聚合重算：

- **失效表数据行**：``> | <style> | <median> dB | <n_runs> | <min> dB | <max> dB |``
  ——表头（首列「样式」）与分隔行（``---``/``:---:``）排除；带 Hz 族单位的
  EMC 读数表行不算失效表（EMC 段另有段级跳过口径）；
- **单样式结论行**：``…样式 <style> 失效电平中位数 <v> dB…``；
- **多样式最薄弱样式结论**：``…最薄弱样式为 <style>（失效电平中位数 <v> dB）…``；
- **最薄弱频点结论**：``…最薄弱频点为 <freq> MHz（失效电平中位数 <v> dB）…``。

结论行以「引用行（``>``）+ 固定聚合标签」识别；数值不可解析（如 ``nan dB``）
的行仍算派生行（fail-closed——由验证器判 unverifiable，绝不放回普通回查）。
"""
from __future__ import annotations

import re

__all__ = [
    "NUMBER",
    "SINGLE_STYLE_RE",
    "WEAKEST_STYLE_RE",
    "WEAKEST_FREQ_RE",
    "is_table_data_line",
    "is_conclusion_line",
    "is_derived_line",
    "derived_line_numbers",
    "split_table_cells",
    "parse_db_cell",
    "parse_count_cell",
]

#: 数值文本形（负号兼容 U+2212；整数/小数/科学计数——与 extract_report_numbers 同域）。
NUMBER = r"[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"

#: 单样式结论：``…样式 <style> 失效电平中位数 <median> dB…``。
SINGLE_STYLE_RE = re.compile(
    rf"样式\s+(?P<style>.+?)\s+失效电平中位数\s+(?P<median>{NUMBER})\s*dB"
)

#: 多样式最薄弱样式结论：``…最薄弱样式为 <style>（失效电平中位数 <median> dB）…``。
WEAKEST_STYLE_RE = re.compile(
    rf"最薄弱样式为\s+(?P<style>.+?)\s*[（(]失效电平中位数\s+"
    rf"(?P<median>{NUMBER})\s*dB[）)]"
)

#: 最薄弱频点结论：``…最薄弱频点为 <freq> MHz（失效电平中位数 <median> dB）…``。
WEAKEST_FREQ_RE = re.compile(
    rf"最薄弱频点为\s+(?P<freq>{NUMBER})\s*MHz\s*[（(]失效电平中位数\s+"
    rf"(?P<median>{NUMBER})\s*dB[）)]"
)

#: 引用行表格结构（``> | …``）。
_TABLE_LINE_RE = re.compile(r"^>\s*\|")

#: Hz 族单位（EMC 读数表行识别——带 Hz 的表格行不按失效聚合表误判）。
_HZ_UNIT_RE = re.compile(r"(?:kHz|MHz|GHz|Hz)\b", re.IGNORECASE)

#: 单元格数值形（整格匹配）。
_DB_CELL_RE = re.compile(rf"^(?P<value>{NUMBER})\s*dB$")
_COUNT_CELL_RE = re.compile(r"^\d+$")


def _strip_quote(line: str) -> str:
    """去掉引用前缀 ``>`` 与两侧空白（表格行定位用）。"""
    text = line.strip()
    if text.startswith(">"):
        text = text[1:].lstrip()
    return text


def split_table_cells(line: str) -> list[str] | None:
    """``> | a | b |`` → ``['a', 'b']``；非 ``|`` 包裹表格结构 → None。

    单元格内转义竖线 ``\\|`` 还原为 ``|``（与 build_report._sanitize_cell 对位）；
    末尾未转义 ``|`` 为表格右边界。
    """
    text = _strip_quote(line)
    if not (text.startswith("|") and text.endswith("|")):
        return None
    cells: list[str] = []
    buffer: list[str] = []
    idx = 1
    last = len(text) - 1
    while idx < last:
        char = text[idx]
        if char == "\\" and idx + 1 < last and text[idx + 1] == "|":
            buffer.append("|")
            idx += 2
            continue
        if char == "|":
            cells.append("".join(buffer).strip())
            buffer = []
            idx += 1
            continue
        buffer.append(char)
        idx += 1
    cells.append("".join(buffer).strip())
    return cells


def _is_header_row(cells: list[str]) -> bool:
    """失效表表头：首列「样式」且第二列含「失效电平中位数」。"""
    return (
        len(cells) >= 2
        and cells[0] == "样式"
        and "失效电平中位数" in cells[1]
    )


def _is_separator_row(cells: list[str]) -> bool:
    """Markdown 表格分隔行：所有单元格由 ``-``/``:``/空格组成。"""
    return bool(cells) and all(
        cell and set(cell) <= set("-: ") for cell in cells
    )


def is_table_data_line(line: str) -> bool:
    """失效表数据行（不含表头/分隔；带 Hz 的 EMC 读数表行排除）。

    结构残缺的 ``> |`` 行仍算派生行（fail-closed），由验证器判 unverifiable。
    """
    if not _TABLE_LINE_RE.match(line.strip()):
        return False
    if _HZ_UNIT_RE.search(line):
        return False
    cells = split_table_cells(line)
    if cells is None:
        return True
    if _is_header_row(cells) or _is_separator_row(cells):
        return False
    return True


def is_conclusion_line(line: str) -> bool:
    """结论行：引用行 + 固定聚合标签「失效电平中位数」（三类结论共用）。

    表格行由 :func:`is_table_data_line` 处理，此处排除；数值不可解析的结论行
    同样命中（fail-closed）。
    """
    text = line.strip()
    if not text.startswith(">"):
        return False
    if _TABLE_LINE_RE.match(text):
        return False
    return "失效电平中位数" in text


def is_derived_line(line: str) -> bool:
    """派生值行判定：失效表数据行或三类结论行（EMC 读数行不算）。"""
    return is_table_data_line(line) or is_conclusion_line(line)


def derived_line_numbers(report_md: str) -> list[int]:
    """报告全文 → 派生值行号（1-based，升序去重）。"""
    if not isinstance(report_md, str):
        raise ValueError(
            f"report_md 必须为 str，实际 {type(report_md).__name__}: {report_md!r}"
        )
    return sorted(
        {
            line_no
            for line_no, line in enumerate(report_md.splitlines(), start=1)
            if is_derived_line(line)
        }
    )


def parse_db_cell(cell: str) -> float | None:
    """``<数值> dB`` 单元格 → float；不匹配 → None（U+2212 归一为 '-'）。"""
    match = _DB_CELL_RE.match(cell.strip())
    if match is None:
        return None
    return float(match.group("value").replace("−", "-"))


def parse_count_cell(cell: str) -> int | None:
    """``<n_runs>`` 单元格 → int；不匹配 → None。"""
    text = cell.strip()
    if _COUNT_CELL_RE.match(text) is None:
        return None
    return int(text)
