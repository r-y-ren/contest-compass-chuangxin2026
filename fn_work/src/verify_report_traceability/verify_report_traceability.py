"""报告数字溯源校验（行级回查 + 失效聚合重算）——重写规约与签名意图详见 fn_docs/responsibility.md（R46 顶层，R105 改造）。

校验链：extract_report_numbers 抽取 report.md 全部「数值+单位」→ 按行分类：

- **静态脚注/口径声明行**（``'>'`` 开头且命中 :data:`_STATIC_FOOTNOTE_MARKERS`
  固定声明标记之一）：数字计 contextual（精确白名单——不再整行豁免所有 ``'>'``
  行；判定函数 :func:`_is_static_footnote_line`）；
- **失效聚合行**（R105）：表格行
  ``> | <style> | <median> dB | <n_runs> | <min> dB | <max> dB |`` 与结论行
  （单样式 / 最薄弱样式 / 最薄弱频点）中的 median/min/max 不再按数据文件原文
  回查——聚合值本就不以原文形态出现在数据文件中；改为从 ``events.jsonl`` 的
  ``failure_level`` 事件按 style 分组用 shared
  :func:`recompute_failure_aggregates` 同源重算（频点中位数按 ``freq_mhz`` 分组
  求 median，与 compare_failure_boundaries 同口径），逐值与报告比对：一致计
  n_traced，不一致写差异条目 ``{'value','unit','line_no','context'}``（context
  为该行截 60 字）。聚合行上的非聚合数字（如最薄弱频点的 MHz 值）仍按普通
  正文回查；
- **普通正文行**：逐数字在 run_dir 三数据文件（kpi.csv/events.jsonl/monitor.csv，
  存在才读）原文中按**数字词界正则** ``(?<![\\d.])<候选串>(?![\\d.])`` 找同值
  字符串（'5.0' 不命中 '15.03'、'0.2' 不命中 '0.25'——子串命中不算回查通过）
  → 候选串集为等值形态 ``{str(v), 整数形态（v.is_integer() 时）, 科学计数双形
  （'2.4e9'/'2.4e+09'/'2.4E9'——mantissa 剥尾零、指数剥 '+' 与前导零）}``
  （**不含 .1f/.2f/.3f 舍入形态**——0.25 不再匹配 0.2）→ 命中计 traced。

**unverifiable（R105，不得假绿）**：报告含失效聚合行、但 ``events.jsonl``
缺失或其中没有 ``failure_level`` 事件时，聚合值无从重算——返回
``status='unverifiable'`` 且 ``passed=False``（聚合值不计 traced/contextual，
也不虚构差异条目）；正常可判定时 ``status='ok'``。``passed`` 仅在
``status='ok'`` 且无差异时为 True。

报告文件/运行目录不存在 → ValueError。
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics

from src.shared.recompute_failure_aggregates import recompute_failure_aggregates
from src.verify_report_traceability.extract_report_numbers import (
    CONTEXT_MAX_CHARS,
    extract_report_numbers,
)

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv")

#: 静态脚注/口径声明固定标记（R105）：仅 ``'>'`` 开头且含其一的行豁免。
#: 集中维护——新增声明文案必须同步登记，未登记内容一律回查/聚合重算。
_STATIC_FOOTNOTE_MARKERS: tuple[str, ...] = (
    "报告全局口径：",
    "受试对象仅限自建链路",
    "定位为 GB 42590",
    "非 CISPR 意义上的测量",
    "数字纪律：",
    "报告中模拟部分均已标注",
    "报告上下文：",
    "时钟基准",
    "口径：误码指标以 PER",
    "报告涉及模拟段：",
    "EMC 摸底段口径：",
    "限值线比对结论仅用于演示",
    "本测试为模拟演示",
    "换算",
)

#: 数值文本形（负号兼容 U+2212；整数/小数/科学计数——与 extract_report_numbers 同域）。
_NUMBER = r"[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"

#: 失效聚合表格行：``> | <style> | <median> dB | <n_runs> | <min> dB | <max> dB |``。
#: style 允许转义竖线 ``\\|``（build_report 消毒后形态）；n_runs 无单位不参与比对
#: （R105 范围外——「无单位计数 n_runs 另登记」）。
_TABLE_ROW_RE = re.compile(
    rf"^>\s*\|\s*(?P<style>(?:\\.|[^|])*?)\s*\|\s*"
    rf"(?P<median>{_NUMBER})\s*dB\s*\|\s*"
    rf"(?P<n_runs>\d+)\s*\|\s*"
    rf"(?P<min>{_NUMBER})\s*dB\s*\|\s*"
    rf"(?P<max>{_NUMBER})\s*dB\s*\|\s*$"
)

#: 单样式结论：``…样式 <style> 失效电平中位数 <median> dB…``（compare_failure_boundaries）。
_SINGLE_STYLE_RE = re.compile(
    rf"样式\s+(?P<style>.+?)\s+失效电平中位数\s+(?P<median>{_NUMBER})\s*dB"
)

#: 多样式最薄弱样式结论：``…最薄弱样式为 <style>（失效电平中位数 <median> dB）…``。
_WEAKEST_STYLE_RE = re.compile(
    rf"最薄弱样式为\s+(?P<style>.+?)\s*[（(]失效电平中位数\s+"
    rf"(?P<median>{_NUMBER})\s*dB[）)]"
)

#: 最薄弱频点结论：``…最薄弱频点为 <freq> MHz（失效电平中位数 <median> dB）…``。
_WEAKEST_FREQ_RE = re.compile(
    rf"最薄弱频点为\s+(?P<freq>{_NUMBER})\s*MHz\s*[（(]失效电平中位数\s+"
    rf"(?P<median>{_NUMBER})\s*dB[）)]"
)


def _as_path_str(value: object, name: str) -> str:
    """路径规整：os.PathLike → str；非 str/PathLike → ValueError（消息附类型）。"""
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        raise ValueError(
            f"{name} 必须为 str/os.PathLike 路径，实际 {type(value).__name__}: {value!r}"
        )
    return value


def _sci_forms(value: float) -> list[str]:
    """科学计数等值双形：mantissa 剥尾零 + 指数剥 '+' 与前导零（e/E × 紧凑/带号）。

    由 ``f"{value:e}"``（如 ``2.400000e+09``）生成 ``'2.4e9'/'2.4E9'/'2.4e+09'/
    '2.4E+09'``——数据文件写紧凑形（2.4e9）或 repr 形（2.4E+09）均按等值命中。
    """
    mantissa, raw_exp = f"{value:e}".split("e")
    mantissa = mantissa.rstrip("0").rstrip(".") or "0"
    exp_int = str(int(raw_exp))  # '+09'/'-05' → '9'/'-5'（剥 + 与前导零）
    forms = [
        f"{mantissa}e{exp_int}",
        f"{mantissa}E{exp_int}",
        f"{mantissa}e{raw_exp}",
        f"{mantissa}E{raw_exp}",
    ]
    return forms


def _candidate_strings(value: float) -> list[str]:
    """同值候选串集（等值形态，非舍入形态）：str(v)、整数形态、科学计数双形。

    去重保序。**不含 .1f/.2f/.3f 舍入变体**——舍入候选会把报告 0.2 误认成数据
    0.25（B18 高#5）；整数形态覆盖 5.0 ↔ 5；科学计数双形覆盖 2.4e9 ↔ 2.4E+09。
    """
    candidates = [str(value)]
    if value.is_integer():
        candidates.append(str(int(value)))
    candidates.extend(_sci_forms(value))
    seen: set[str] = set()
    ordered: list[str] = []
    for token in candidates:
        if token and token not in seen:
            seen.add(token)
            ordered.append(token)
    return ordered


def _token_in_blob(token: str, blob: str) -> bool:
    """数字词界命中：``(?<![\\d.])token(?![\\d.])``——子串不算（B18 高#1）。

    '5.0' 不命中 '15.03'（前有数字 '1'），'0.2' 不命中 '0.25'（后有数字 '5'）；
    完整 '15.03' 命中 '15.03'（前后非数字/点）。
    """
    return re.search(rf"(?<![\d.]){re.escape(token)}(?![\d.])", blob) is not None


def _is_static_footnote_line(line: str) -> bool:
    """静态脚注/口径声明行判定（R105）：``'>'`` 开头且命中固定声明标记之一。

    白名单**只**覆盖 :data:`_STATIC_FOOTNOTE_MARKERS` 集中维护的声明文案——失效
    表/结论行（即便同以 ``'>'`` 引用块呈现）不再整行豁免；未登记的 ``'>'`` 行
    数字照常回查或聚合重算（保守收紧，不设 ``startswith('>')`` 兜底）。
    """
    return line.startswith(">") and any(
        marker in line for marker in _STATIC_FOOTNOTE_MARKERS
    )


def _read_data_text(path: str) -> str:
    """数据文件读回（utf-8 原文——数字纪律：回查按文件原文同值字符串）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def _read_failure_level_events(path: str) -> list[dict]:
    """读回 events.jsonl 的 failure_level 事件（JSONL 逐行；坏行/非 dict 跳过）。

    文件缺失或读失败 → ``[]``（调用方据此判 unverifiable 而非假绿）。
    """
    if not os.path.isfile(path):
        return []
    events: list[dict] = []
    try:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(item, dict) and item.get("type") == "failure_level":
                    events.append(item)
    except OSError:
        return []
    return events


def _is_finite_level(value: object) -> bool:
    """失效电平有限数值判定（int/float 非 bool；float 须有限）——与 shared 同口径。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return True


def _eligible_failure_entries(events: list[dict]) -> list[dict]:
    """聚合重算输入：仅保留 style 有效且电平有限的 failure_level 条目。

    与 compare_failure_boundaries 同口径跳过 ``'unknown'``/非数值电平（不静默
    把 unknown 当 0）；style 非法条目亦剔除（shared 函数按规约拒绝，报告表也未
    以该形态成行）。
    """
    eligible: list[dict] = []
    for item in events:
        level = item.get("failure_level_db")
        if not _is_finite_level(level):
            continue
        style = item.get("style")
        if not isinstance(style, str) or not style.strip():
            continue
        eligible.append({"style": style, "failure_level_db": level})
    return eligible


def _normalize_freq_mhz(value: object) -> float | None:
    """freq_mhz 归一为 float（与 compare_failure_boundaries 同口径）。

    数值直取（bool 拒、非有限拒）；str 可 float 且有限→转数值；其余 None。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _failure_freq_medians(events: list[dict]) -> dict[float, float]:
    """按 freq_mhz 分组求失效电平中位数（compare_failure_boundaries 同源口径）。

    频点归一失败（非数字串/NaN/±inf/bool）或电平非有限的条目跳过。
    """
    by_freq: dict[float, list[int | float]] = {}
    for item in events:
        level = item.get("failure_level_db")
        if not _is_finite_level(level):
            continue
        freq = _normalize_freq_mhz(item.get("freq_mhz"))
        if freq is None:
            continue
        by_freq.setdefault(freq, []).append(level)
    return {
        freq: statistics.median(levels) for freq, levels in by_freq.items()
    }


def _parse_number(raw: str) -> float:
    """报告数字文本 → float（U+2212 减号先归一为 ASCII '-'）。"""
    return float(raw.replace("−", "-"))


def _aggregate_claims(line: str) -> list[dict]:
    """解析失效聚合行中的聚合值声明（无命中返回 ``[]``）。

    返回每项 ``{'kind': 'style'|'freq', 'style'|'freq', 'field', 'reported',
    'unit'}``——表格行拆 median/min/max 三项（field 对应 shared 输出键）；结论行
    的 style/freq 中位数均取 ``median_db``。n_runs 无单位、不在抽取面内。
    """
    match = _TABLE_ROW_RE.match(line)
    if match:
        style = match.group("style")
        return [
            {
                "kind": "style",
                "style": style,
                "field": field,
                "reported": _parse_number(match.group(field_name)),
                "unit": "dB",
            }
            for field, field_name in (
                ("median_db", "median"),
                ("min_db", "min"),
                ("max_db", "max"),
            )
        ]

    claims: list[dict] = []
    for match in _SINGLE_STYLE_RE.finditer(line):
        claims.append(
            {
                "kind": "style",
                "style": match.group("style"),
                "field": "median_db",
                "reported": _parse_number(match.group("median")),
                "unit": "dB",
            }
        )
    for match in _WEAKEST_STYLE_RE.finditer(line):
        claims.append(
            {
                "kind": "style",
                "style": match.group("style"),
                "field": "median_db",
                "reported": _parse_number(match.group("median")),
                "unit": "dB",
            }
        )
    for match in _WEAKEST_FREQ_RE.finditer(line):
        claims.append(
            {
                "kind": "freq",
                "freq_mhz": _parse_number(match.group("freq")),
                "field": "median_db",
                "reported": _parse_number(match.group("median")),
                "unit": "dB",
            }
        )
    return claims


def _claim_expected(claim: dict, aggregates: dict, freq_medians: dict) -> object:
    """聚合值声明的重算期望值；来源无该样式/频点 → None（按不一致处理）。"""
    if claim["kind"] == "freq":
        return freq_medians.get(claim["freq_mhz"])
    style_aggregate = aggregates.get(claim["style"])
    if style_aggregate is None:
        return None
    return style_aggregate.get(claim["field"])


def _consume_claim_entry(line_entries: list[dict], claim: dict) -> None:
    """移除该聚合声明对应的抽取条目（后续普通回查不重复计/不重复报差异）。"""
    for idx, entry in enumerate(line_entries):
        if entry["unit"] == claim["unit"] and entry["value"] == claim["reported"]:
            line_entries.pop(idx)
            return


def verify_report_traceability(report_path: str, run_dir: str) -> dict:
    """报告数字溯源校验（R46/R105）：逐数字回查数据文件，失效聚合值重算比对。

    Args:
        report_path: report.md 路径（不存在或不是普通文件 → ValueError）。
        run_dir: 运行目录（kpi.csv/events.jsonl/monitor.csv 回查源；不存在或
            不是目录 → ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 可溯/聚合重算一致数,
        'n_contextual': 静态脚注白名单数（仅固定声明标记行）, 'mismatches':
        [{'value','unit','line_no','context'}, ...], 'passed': status='ok' 且
        mismatches 为空, 'status': 'ok'|'unverifiable'}``——报告含失效聚合行而
        events.jsonl 缺失/无 failure_level 事件时 status='unverifiable' 且
        passed=False（不得假绿）。普通正文行数字（含判据/阈值/目标字样行）一律
        回查；失效表/结论行的 median/min/max 从事件同源重算比对。
    """
    report_path = _as_path_str(report_path, "report_path")
    run_dir = _as_path_str(run_dir, "run_dir")
    if not os.path.isfile(report_path):
        raise ValueError(f"报告文件不存在: {report_path!r}")
    if not os.path.isdir(run_dir):
        raise ValueError(f"运行目录不存在: {run_dir!r}")

    with open(report_path, encoding="utf-8") as handle:
        report_md = handle.read()
    lines = report_md.splitlines()

    entries = extract_report_numbers(report_md)

    data_blob = "\n".join(
        _read_data_text(os.path.join(run_dir, name))
        for name in _DATA_FILES
        if os.path.isfile(os.path.join(run_dir, name))
    )

    failure_events = _read_failure_level_events(
        os.path.join(run_dir, "events.jsonl")
    )
    # 无 failure_level 事件 → 聚合无从重算（None 与「有事件但全 unknown」的 {}
    # 区分：后者可判定为与报告不符，前者只能 unverifiable）。
    aggregates: dict | None = None
    if failure_events:
        try:
            aggregates = recompute_failure_aggregates(
                _eligible_failure_entries(failure_events)
            )
        except ValueError:
            aggregates = None
    freq_medians = _failure_freq_medians(failure_events)

    entries_by_line: dict[int, list[dict]] = {}
    for entry in entries:
        entries_by_line.setdefault(entry["line_no"], []).append(entry)

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    has_aggregate_lines = False

    for line_no in sorted(entries_by_line):
        line_entries = list(entries_by_line[line_no])
        full_line = (
            lines[line_no - 1] if 1 <= line_no <= len(lines) else line_entries[0]["context"]
        )

        if _is_static_footnote_line(full_line):
            n_contextual += len(line_entries)
            continue

        claims = _aggregate_claims(full_line)
        if claims:
            has_aggregate_lines = True
            for claim in claims:
                if aggregates is not None:
                    expected = _claim_expected(claim, aggregates, freq_medians)
                    if expected is not None and claim["reported"] == expected:
                        n_traced += 1
                    else:
                        mismatches.append(
                            {
                                "value": claim["reported"],
                                "unit": claim["unit"],
                                "line_no": line_no,
                                "context": full_line[:CONTEXT_MAX_CHARS],
                            }
                        )
                # 聚合值条目一律消费：unverifiable 时不虚构差异、也不误计 traced；
                # 可判定时已计 traced/mismatch，避免普通回查重复计数。
                _consume_claim_entry(line_entries, claim)

        for entry in line_entries:
            if any(
                _token_in_blob(token, data_blob)
                for token in _candidate_strings(entry["value"])
            ):
                n_traced += 1
            else:
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )

    unverifiable = has_aggregate_lines and aggregates is None
    status = "unverifiable" if unverifiable else "ok"

    return {
        "n_numbers": len(entries),
        "n_traced": n_traced,
        "n_contextual": n_contextual,
        "mismatches": mismatches,
        "passed": status == "ok" and not mismatches,
        "status": status,
    }
