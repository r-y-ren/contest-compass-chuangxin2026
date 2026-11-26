"""失效电平对比段渲染（build_report 与 verify_report_traceability 共用，R105-B″）。

单一渲染实现：build_report 用它生成报告节；verify_report_traceability 从
events.jsonl 的 ``failure_level`` 事件重建同一批条目，用**同一个函数**生成
期望节文本，再与报告节逐字比对——两侧不存在第二套句式/列序/舍入实现，
不会因解析口径漂移互相误判（B′ 的解析-比对拉锯被整节重生成取代）。

节正文固定形态：

- 无条目 → :data:`NO_FAILURE_NOTE` 单行；
- 有跨样式数据 → 表头+分隔+每样式一行（中位数升序）+ 空行 + 结论行；
- 单样式/全 unknown 降级 → 结论行（compare_failure_boundaries 口径）。

逐格增列（R177 后半，B103）：``cells`` 给了（＝真串口形态的 run，取
judge_cells_from_events 的 ``["cells"]``）时对比表右起增六列——可判帧数/帧数｜
发包数｜丢包数｜判据窗 PER｜置信区间｜是否可比，写法与「实测链路质量对照」节
（build_report._measured_link_md）同一套：数字逐键照抄 judge_window 格、不重算；
不可比档前五格写「不可比」不出数字；表头不写带百分号的置信水平（「数值＋%」
会被溯源校验器抽成读数）。条目↔格只认档序号（:func:`_judge_cell_for_step`）：
对比表一行是一个样式的聚合值，该样式的条目恰一条且其档序号有同号格时才按格
填，否则六格全写「—」（聚合值对应不到单一档，不猜）。``cells`` 缺省 None 时
输出与增列前逐字相同（sim-only 报告零变）。

无可比档（R174 移交项）：``cells`` 非空且没有一格 comparable 为 True → 节体
末尾追加 :data:`NO_COMPARABLE_NOTE`（整轮没有任何可比的判据窗——不判通过也
不判失效）。

``failure_section_body`` 只做渲染，不做校验；条目形状非法由
:func:`compare_failure_boundaries` 抛 ValueError（build_report 转缺项段）。
"""
from __future__ import annotations

import math
import re

from src.compare_failure_boundaries.compare_failure_boundaries import (
    compare_failure_boundaries,
)

__all__ = [
    "FAILURE_SECTION_TITLE",
    "NO_COMPARABLE_NOTE",
    "NO_FAILURE_NOTE",
    "failure_section_body",
    "sanitize_cell",
]

#: 单元格内全部换行族字符（含 CR/U+2028/U+2029/NEL/垂直制表等）——统一折叠为
#: ' / '，防动态字段把表格/单行拆成多行（B18 中#8/#9；R105 复审 F06–F08）。
_LINE_BREAK_RE = re.compile("[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]")


#: 失效电平对比节标题（报告与验证器共用的唯一定位锚）。
FAILURE_SECTION_TITLE = "## 失效电平对比"

#: 无失效数据时的固定正文（空条目不虚构对比表）。
NO_FAILURE_NOTE = (
    "无失效数据：result['failure_levels'] 为空——跳过失效电平对比段（不虚构对比表）"
)

#: 无可比档注（R174：整轮没有任何可比的判据窗——协议状态 completed、不判通过
#: 也不判失效；cells 非空而没有一格 comparable 为 True 时追加在节体末尾）。
NO_COMPARABLE_NOTE = "> 无可比档：整轮没有任何可比的判据窗（不判通过也不判失效）"

#: 对比表新增六列的表头格（R177；列名与「实测链路质量对照」节逐字一致）。
_EXTRA_COLUMN_HEADERS = (
    "可判帧数/帧数",
    "发包数",
    "丢包数",
    "判据窗 PER",
    "置信区间",
    "是否可比",
)

#: 条目对应不到格时新增六格的固定写法。
_NO_CELL_COLUMNS = ["—"] * 6

#: 失效档判据窗表的表头（R177）：前三个取自失效条目，后六个与对比表新增六列同名。
_FAILURE_CELL_HEADERS = (
    "样式",
    "档序号",
    "失效电平 (dB)",
    *_EXTRA_COLUMN_HEADERS,
)

#: 区间格的连接符：en dash（U+2013）——不是连字符/减号。
_EN_DASH = "–"


def sanitize_cell(text: str) -> str:
    """表格/单行单元格消毒：换行族 → ' / '、'|' → '\\|'（注入字段不破坏结构）。"""
    return _LINE_BREAK_RE.sub(" / ", text).replace("|", "\\|")


def _is_valid_step(value: object) -> bool:
    """档序号合格：非负 int（bool 是 int 的子类，一并拒）——同
    judge_cells_from_events 对 level_index 的口径，条目与格按它对齐。"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _judge_cell_for_step(step: object, cells: "list | None") -> "dict | None":
    """条目↔格按档序号对应（唯一一份对应逻辑，渲染器与验证器共用）。

    Args:
        step: 条目的档序号（``entry['step']``）。
        cells: judge_cells_from_events 的 ``["cells"]``；None＝没有格。

    Returns:
        档序号合格且 ``cells`` 里恰有一格同 level_index → 该格；档序号不合格、
        没有同号格、同号格多于一个（一对多，不猜）或 cells 为 None → None。
    """
    if cells is None or not _is_valid_step(step):
        return None
    matched = [
        cell
        for cell in cells
        if isinstance(cell, dict)
        and _is_valid_step(cell.get("level_index"))
        and cell["level_index"] == step
    ]
    return matched[0] if len(matched) == 1 else None


def _is_finite(value: object) -> bool:
    """有限实数判别（bool 拒；超出 float 范围的超大 int 同样不合格）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _fmt_dec(value: object) -> str:
    """有限实数 → 四位小数；None／非数值 → 「—」。"""
    return f"{value:.4f}" if _is_finite(value) else "—"


def _fmt_count(value: object) -> str:
    """整数计数原样；None → 「—」。"""
    return "—" if value is None else sanitize_cell(str(value))


def _fmt_interval(wilson95: object, frame_level: bool = False) -> str:
    """下限四位小数＋en dash＋上限四位小数；任一端非有限数 → 「—」；帧级口径
    （事件的 ci_basis 为 frames）后缀「（帧级）」——与「实测链路质量对照」节、链路
    质量卡片同一判据（B103 批内合入时对齐）。"""
    low = high = None
    if isinstance(wilson95, list) and len(wilson95) == 2:
        low, high = wilson95
    if _is_finite(low) and _is_finite(high):
        bounds_text = f"{low:.4f}{_EN_DASH}{high:.4f}"
        return f"{bounds_text}（帧级）" if frame_level else bounds_text
    return "—"


def _fmt_comparable(comparable: object, reason: object) -> str:
    """True → 「可比」；False → 「不可比（原因码）」，原因码缺只写「不可比」；
    None → 「—」。"""
    if comparable is True:
        return "可比"
    if comparable is False:
        if reason is None:
            return "不可比"
        return f"不可比（{sanitize_cell(str(reason))}）"
    return "—"


def _judge_cell_columns(cell: dict) -> "list[str]":
    """一格的新增六格文本：逐键照抄 judge_window 格（不重算、不四舍五入）；不可比档
    （comparable 为 False）前五格一律「不可比」不出数字，是否可比格照常；畸形值
    （非数值/非有限）不猜、不抛——该格如实写「—」。"""
    comparable = cell.get("comparable")
    comparable_text = _fmt_comparable(comparable, cell.get("incomparable_reason"))
    if comparable is False:
        return ["不可比"] * 5 + [comparable_text]
    n_judged = cell.get("n_judged")
    n_frames = cell.get("n_frames")
    judged_frames = (
        "—"
        if n_judged is None or n_frames is None
        else f"{_fmt_count(n_judged)}/{_fmt_count(n_frames)}"
    )
    return [
        judged_frames,
        _fmt_count(cell.get("n_sent")),
        _fmt_count(cell.get("n_lost")),
        _fmt_dec(cell.get("per_mean")),
        _fmt_interval(cell.get("wilson95"), cell.get("ci_basis") == "frames"),
        comparable_text,
    ]


def _failure_cell_rows(entries: list, cells: list) -> "list[str]":
    """失效档判据窗表的数据行——每个失效条目一行：格按档序号对应
    （_judge_cell_for_step，唯一一份对应逻辑），没有同号格的条目六格全「—」；
    样式、档序号、失效电平逐字取条目（电平是数值时带 dB，其余取值原样）。"""
    rows: "list[str]" = []
    for entry in entries:
        cell = _judge_cell_for_step(entry.get("step"), cells)
        columns = _judge_cell_columns(cell) if cell is not None else list(_NO_CELL_COLUMNS)
        level = entry.get("failure_level_db")
        level_text = (
            f"{level} dB"
            if isinstance(level, (int, float)) and not isinstance(level, bool)
            else sanitize_cell(str(level))
        )
        rows.append(
            "> | "
            + " | ".join(
                [
                    sanitize_cell(str(entry.get("style"))),
                    sanitize_cell(str(entry.get("step"))),
                    level_text,
                    *columns,
                ]
            )
            + " |"
        )
    return rows


def _failure_cell_table(entries: list, cells: list) -> "list[str]":
    """失效档判据窗表（R177）：生产 run 的失效节几乎都是单样式结论行、没有跨样式
    对比表——逐格数字在这张表上出（B103 批内合入时补，主会话口径）。"""
    lines = ["> 失效档判据窗（逐格取自 judge_window 事件；没有该档事件的写“—”，不回算）：", ">"]
    lines.append("> | " + " | ".join(_FAILURE_CELL_HEADERS) + " |")
    lines.append("> | " + " | ".join(["---"] * len(_FAILURE_CELL_HEADERS)) + " |")
    lines.extend(_failure_cell_rows(entries, cells))
    lines.append("")
    return lines


def _row_judge_columns(entries: list, style: object, cells: list) -> "list[str]":
    """对比表一行（一个样式的聚合值）的新增六格：该样式的条目恰一条且其档序号有
    同号格 → 按格填；条目数不是 1、条目没有合格档序号或没有同号格 → 六格全「—」。
    样式分组与 compare_failure_boundaries 同构（条目按 ``style`` 值归组，不过滤
    电平——同组内多条目时聚合值对应不到单一档）。"""
    style_entries: "dict[object, list[dict]]" = {}
    for entry in entries:
        style_entries.setdefault(entry.get("style"), []).append(entry)
    matched_entries = style_entries.get(style, [])
    if len(matched_entries) != 1:
        return list(_NO_CELL_COLUMNS)
    cell = _judge_cell_for_step(matched_entries[0].get("step"), cells)
    return _judge_cell_columns(cell) if cell is not None else list(_NO_CELL_COLUMNS)


def failure_section_body(
    entries: list, cells: "list | None" = None
) -> list[str]:
    """失效电平对比节正文行（不含标题；build_report 与验证器共用）。

    Args:
        entries: failure_level 条目 list[dict]（style/failure_level_db/
            freq_mhz 等，可带 step）；空 list → 单行「无失效数据」固定注。
        cells: 逐档格单元（judge_cells_from_events 的 ``["cells"]``，可为空列表
            ＝真串口形态的 run）；缺省 None＝不增列，输出与增列前逐字相同。

    Returns:
        list[str]: 正文行：表头/分隔/数据行（有跨样式对比时）+ 空行 + 结论行；
        cells 给了且无可比档时末尾多一行无可比档注。

    Raises:
        ValueError: entries 非 list 或元素非 dict（compare_failure_boundaries
            形状先拒——build_report 捕获后落缺项段，不虚构）。
    """
    lines: list[str] = []
    if not entries:
        lines.append(NO_FAILURE_NOTE)
    else:
        boundary = compare_failure_boundaries(entries)
        if boundary["comparison"]:
            header = (
                "> | 样式 | 失效电平中位数 (dB) | 有效条目数（按条目计） | 最小 (dB) | 最大 (dB) |"
            )
            separator = "> | --- | --- | --- | --- | --- |"
            if cells is not None:
                # 右起增六列（R177）：列名与「实测链路质量对照」节逐字一致。
                header += f" {' | '.join(_EXTRA_COLUMN_HEADERS)} |"
                separator += f" {' | '.join(['---'] * 6)} |"
            lines.append(header)
            lines.append(separator)
            for row in boundary["comparison"]:
                line = (
                    f"> | {sanitize_cell(str(row['style']))} | {row['median_level_db']} dB"
                    f" | {row['n_runs']}"
                    f" | {row['min_db']} dB | {row['max_db']} dB |"
                )
                if cells is not None:
                    line += f" {' | '.join(_row_judge_columns(entries, row['style'], cells))} |"
                lines.append(line)
            lines.append("")
        if cells is not None:
            # 失效档判据窗表（R177）：单样式 run 没有对比表，逐格数字在这张表上出。
            lines.extend(_failure_cell_table(entries, cells))
        lines.extend(
            f"> 结论：{part}" for part in str(boundary["conclusion"]).splitlines()
        )
    if cells and not any(
        isinstance(cell, dict) and cell.get("comparable") is True for cell in cells
    ):
        # 无可比档（R174）：cells 非空而没有一格可比才写——空列表（存量 run 没有
        # judge_window 事件）不写。
        lines.append(NO_COMPARABLE_NOTE)
    return lines
