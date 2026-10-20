"""报告数字溯源校验（R105-B″：失效节整节重生成逐字比对 + 普通回查）。

校验链：

1. **失效电平对比节（整节重生成比对）**：从 ``events.jsonl`` 取
   ``type=failure_level`` 事件重建条目（去掉 ``type`` 键），用与 build_report
   完全相同的共享渲染器 :func:`failure_section_body` 生成**期望节正文**；再取
   报告中 ``## 失效电平对比`` 标题到下一 ``## `` 之前的正文，逐行逐字比对
   （仅容忍行尾空白）。一致 → 节内数字计 traced；不一致 → 对差异行点名
   （行号+该行数字），``passed=False``——不解析报告数值、不依赖任何清单，
   报告与 events 任何一侧被改都会在逐字比对中暴露。整节被删/标题被改 →
   缺失节，``passed=False``（events 文件本身缺失时无法重算 → ``unverifiable``）。

2. **EMC 段**（``## EMC`` 到下一 ``## ``）：模拟读数移出溯源承诺——段内数字
   整段跳过（不计 mismatch/contextual）；该边界由文档写明，而非靠读数行形态
   例外。

3. **普通回查**：失效节外、非精确静态整句的所有数字，一律在数据文件原文
   （kpi.csv/events.jsonl/monitor.csv/result.json，存在才读）中按数字词界找
   同值字符串——候选串集为等值形态 ``{str(v), 整数形态, 科学计数双形}``
   （不含舍入形态）→命中计 traced，未命中写 mismatch；非有限数值显式转
   mismatch，不崩溃。

固定整句口径声明走 :data:`_STATIC_FOOTNOTE_LINES` **逐字相等**白名单，
数字计 contextual；无通配/前缀/动态上下文/任意后缀。校验须在 result.json
落盘之后运行（run_demo 在 manage_run 收尾后调用）——修复「校验先于
result.json 落盘」的假红根源。

报告文件/运行目录不存在 → ValueError。输出六键不变：n_numbers/n_traced/
n_contextual/mismatches/passed/status。
"""
from __future__ import annotations

import json
import math
import os
import re

from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    failure_section_body,
)
from src.verify_report_traceability.extract_report_numbers import (
    CONTEXT_MAX_CHARS,
    extract_report_numbers,
)

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv", "result.json")

#: 静态脚注/口径声明**固定整句精确白名单**：逐句登记
#: :func:`make_disclaimer_block` 的固定声明（`"report"`/`"emc"` 两场景）。
#: 判定只接受 ``line.strip() == 固定整句``——无通配、无动态上下文、无任意后缀。
_STATIC_FOOTNOTE_LINES: tuple[str, ...] = (
    "> 报告全局口径：测量环境为屏蔽盒环境，全部结论仅在该环境内成立。",
    "> 受试对象仅限自建链路（自研发射/接收/馈线组合），不外推至其他受试设备。",
    "> 定位为 GB 42590 方法学预研：全文结论为方法学预研性质，非标准符合性测试。",
    "> 非 CISPR 意义上的测量：数据不可用于认证或符合性声明。",
    "> 数字纪律：报告关键数字均可回溯至原始数据文件，不做无出处修饰。",
    "> 报告中模拟部分均已标注",
    "> EMC 摸底段口径：全部读数由模拟后端产生（simulated 读数），非 CISPR 16-1-1 测量接收机实测值。",
    "> 限值线比对结论仅用于演示余量计算方法，不构成符合性判定。",
    "> 本测试为模拟演示，全部读数带 simulated 标记",
)

#: 数据原文数字 token 扫描（普通回查的词界口径与 :func:`_token_in_blob` 对齐）。
_BLOB_NUMBER_RE = re.compile(r"[-−+]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")

#: create_run_workspace 预置的占位报告行：报告未生成（运行在收尾前失败）——
#: 不是可校验的报告，判 unverifiable（不诬告为篡改）。
_PLACEHOLDER_REPORT_LINE = "> 占位：正文由 build_report 在收尾阶段生成。"

#: 数字 token 前缀禁用字符（数字/点/正负号）。
_PRECEDING_BLOCK = frozenset("0123456789.-−+")

#: 数字 token 后缀禁用字符（数字/点/指数标记）。
_FOLLOWING_BLOCK = frozenset("0123456789.eE")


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

    Raises:
        ValueError: 非有限值（inf/-inf/nan）无科学计数等值形态——显式拒绝，
            不落入 ``split('e')`` 解包崩溃；调用方转 mismatch。
    """
    if not math.isfinite(value):
        raise ValueError(f"非有限数值无科学计数等值形态: {value!r}")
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
    0.25；整数形态覆盖 5.0 ↔ 5；科学计数双形覆盖 2.4e9 ↔ 2.4E+09。
    非有限值经 :func:`_sci_forms` 显式 ValueError（调用方转 mismatch，不崩溃）。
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


def _number_tokens(blob: str) -> frozenset[str]:
    """数据原文 → 数字 token 集合（普通回查词界：前后不得紧贴数字/点/符号）。

    预先 token 化避免逐个报告数字对整份数据文件跑正则（存量报告 monitor.csv
    有数千频点）。签名扫描 ``[-−+]?数字[.数字][eE指数]``，前缀为数字/点/正负号
    或后缀为数字/点/指数标记的命中丢弃（'5.0' 不命中 '-5.0'、'2.4' 不命中
    '2.4e9'）。
    """
    tokens: set[str] = set()
    length = len(blob)
    for match in _BLOB_NUMBER_RE.finditer(blob):
        start, end = match.span()
        if start > 0 and blob[start - 1] in _PRECEDING_BLOCK:
            continue
        if end < length and blob[end] in _FOLLOWING_BLOCK:
            continue
        tokens.add(match.group())
    return frozenset(tokens)


def _is_static_footnote_line(line: str) -> bool:
    """静态脚注/口径声明行判定：**固定整句精确相等**（无通配/前缀/后缀）。"""
    return line.strip() in _STATIC_FOOTNOTE_LINES


def _read_data_text(path: str) -> str:
    """数据文件读回（utf-8 原文——数字纪律：回查按文件原文同值字符串）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def _parse_jsonl_events(text: str) -> list[dict]:
    """JSONL 事件原文 → list[dict]（坏行/非 dict 跳过）。"""
    events: list[dict] = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return events


def _failure_entries_from_events(events: list[dict]) -> list[dict]:
    """events → 失效对比条目（``type=failure_level`` 去掉 type 键，其余原样）。

    与 build_report 消费的 ``result['failure_levels']`` 同形（同一批
    record_failure_level 条目由协议同时写入两处）——期望节因此可与报告节逐字
    比对，而非只比数字。
    """
    return [
        {key: value for key, value in item.items() if key != "type"}
        for item in events
        if item.get("type") == "failure_level"
    ]


def _has_non_finite_failure_level(entries: list[dict]) -> bool:
    """失效电平含 NaN/±inf → 无法验证数值真值（fail-closed，不当作可比对值）。"""
    for entry in entries:
        level = entry.get("failure_level_db")
        if isinstance(level, float) and not math.isfinite(level):
            return True
    return False


def _failure_section_bounds(lines: list[str]):
    """定位失效节：``(title_idx, body_start_idx, body_end_idx)``（0-based，半开）。

    标题按 ``line.strip() == '## 失效电平对比'`` 精确匹配（标题被改写/加零宽
    字符即视为缺失节——不猜）；正文止于下一条 ``## `` 标题或文末。
    """
    title_idx = None
    for idx, line in enumerate(lines):
        if line.strip() == FAILURE_SECTION_TITLE:
            title_idx = idx
            break
    if title_idx is None:
        return None
    body_end = len(lines)
    for idx in range(title_idx + 1, len(lines)):
        if lines[idx].lstrip().startswith("## "):
            body_end = idx
            break
    return title_idx, title_idx + 1, body_end


def _section_items(lines: list[str], bounds) -> list[tuple[int, str]]:
    """节正文 → ``[(1-based 行号, 行文 rstrip)]``：去标题后空行与尾部空行。"""
    _, body_start, body_end = bounds
    items = [
        (body_start + 1 + offset, line.rstrip())
        for offset, line in enumerate(lines[body_start:body_end])
    ]
    if items and not items[0][1].strip():
        items = items[1:]
    while items and not items[-1][1].strip():
        items.pop()
    return items


def _mismatch_record(value, unit: str, line_no: int, context: str) -> dict:
    """差异记录（六键输出中的 mismatches 元素同形）。"""
    return {
        "value": value,
        "unit": unit,
        "line_no": line_no,
        "context": context[:CONTEXT_MAX_CHARS],
    }


def _compare_section(
    items: list[tuple[int, str]],
    expected: list[str],
    entries_by_line: dict[int, list[dict]],
) -> "tuple[list[dict], list[int]]":
    """节正文逐字比对：返回 (差异记录, 逐字一致行号)。

    差异行有点名数字则逐数字记 mismatch；纯文字/结构差异（无数字）记一条
    value=None 记录（行号指向最短可定位行）——绝不静默。
    """
    mismatches: list[dict] = []
    traced_lines: list[int] = []
    limit = max(len(items), len(expected))
    for index in range(limit):
        actual = items[index] if index < len(items) else None
        expected_text = expected[index] if index < len(expected) else None
        if actual is not None and expected_text is not None and actual[1] == expected_text:
            traced_lines.append(actual[0])
            continue
        line_no = actual[0] if actual is not None else (items[-1][0] if items else 1)
        actual_text = actual[1] if actual is not None else ""
        line_entries = entries_by_line.get(line_no, ())
        if line_entries:
            for entry in line_entries:
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )
        else:
            mismatches.append(
                _mismatch_record(
                    None,
                    "",
                    line_no,
                    f"失效节与 events 重生成不一致（期望 {expected_text!r}，实际 {actual_text!r}）",
                )
            )
    return mismatches, traced_lines


def _emc_segment_line_numbers(lines: list[str]) -> frozenset[int]:
    """EMC 段行号（1-based）：``## EMC`` 标题行到下一 ``## `` 之前（含标题）。"""
    start = None
    for idx, line in enumerate(lines):
        if line.strip().startswith("## EMC"):
            start = idx
            break
    if start is None:
        return frozenset()
    end = len(lines)
    for idx in range(start + 1, len(lines)):
        if lines[idx].lstrip().startswith("## "):
            end = idx
            break
    return frozenset(range(start + 1, end + 1))


def _ordinary_hit(entry: dict, data_tokens: frozenset[str]) -> bool:
    """普通回查：报告数字候选串在数据文件 token 集合中命中。"""
    try:
        candidates = _candidate_strings(entry["value"])
    except ValueError:
        return False
    return any(token in data_tokens for token in candidates)


def verify_report_traceability(report_path: str, run_dir: str) -> dict:
    """报告数字溯源校验（R105-B″）：失效节整节重生成逐字比对 + 普通回查。

    Args:
        report_path: report.md 路径（不存在或不是普通文件 → ValueError）。
        run_dir: 运行目录（events.jsonl 是失效节重生成源；kpi.csv/events.jsonl/
            monitor.csv/result.json 为普通回查源；不存在或不是目录 →
            ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 失效节一致行/普通回查命中数,
        'n_contextual': 精确静态整句行上的数字数, 'mismatches':
        [{'value','unit','line_no','context'}, ...], 'passed': status='ok'
        且 mismatches 为空, 'status': 'ok'|'unverifiable'}``。

        失效节与 events 重生成不一致/缺失节 → mismatches 点名且 passed=False；
        events.jsonl 缺失（含报告写「无失效数据」的情形）或失效电平含
        NaN/±inf → status='unverifiable'（无法重算/无法验值，不诬告也不放行）；
        占位报告（未生成正文）→ unverifiable。EMC 段内数字整段跳过（模拟读数
        移出承诺）。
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
    entries_by_line: dict[int, list[dict]] = {}
    for entry in entries:
        entries_by_line.setdefault(entry["line_no"], []).append(entry)

    data_blob = "\n".join(
        _read_data_text(os.path.join(run_dir, name))
        for name in _DATA_FILES
        if os.path.isfile(os.path.join(run_dir, name))
    )
    data_tokens = _number_tokens(data_blob)

    events_path = os.path.join(run_dir, "events.jsonl")
    events_available = os.path.isfile(events_path)
    events = (
        _parse_jsonl_events(_read_data_text(events_path))
        if events_available
        else []
    )

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    unverifiable = False

    bounds = _failure_section_bounds(lines)
    titles = [
        idx for idx, line in enumerate(lines) if line.strip() == FAILURE_SECTION_TITLE
    ]
    if len(titles) > 1:
        mismatches.append(
            _mismatch_record(
                None,
                "",
                titles[1] + 1,
                "报告存在重复失效电平对比节（无法唯一判定哪一节为准）",
            )
        )
    section_line_nos: set[int] = set()
    if bounds is not None:
        title_idx, _, body_end = bounds
        section_line_nos = set(range(title_idx + 1, body_end + 1))
        items = _section_items(lines, bounds)
        failure_entries = _failure_entries_from_events(events)
        if not events_available:
            # 事件源缺失：无从重生成期望节——unverifiable（不把「无法验证」当通过）。
            unverifiable = True
        elif _has_non_finite_failure_level(failure_entries):
            # NaN/±inf 电平不可验证（渲染成 nan/inf 也不能算有出处）。
            unverifiable = True
        else:
            expected = [
                line.rstrip() for line in failure_section_body(failure_entries)
            ]
            section_mismatches, traced_lines = _compare_section(
                items, expected, entries_by_line
            )
            mismatches.extend(section_mismatches)
            for line_no in traced_lines:
                n_traced += len(entries_by_line.get(line_no, ()))
    else:
        section_line_nos = set()
        if any(line.strip() == _PLACEHOLDER_REPORT_LINE for line in lines):
            # 报告未生成（create_run_workspace 占位）——无可校验正文。
            unverifiable = True
        elif events_available:
            mismatches.append(
                _mismatch_record(
                    None, "", len(lines) or 1, "报告缺少失效电平对比节（事件重生成期望该节）"
                )
            )
        else:
            unverifiable = True

    emc_lines = _emc_segment_line_numbers(lines)

    for line_no, full_line in enumerate(lines, start=1):
        line_entries = entries_by_line.get(line_no, ())
        stripped_line = full_line.strip()

        # ① 失效节（含标题）整节由重生成比对处理，数字不回流普通回查。
        if line_no in section_line_nos:
            continue

        # ② EMC 段：模拟读数移出溯源承诺——整段跳过。
        if line_no in emc_lines:
            continue

        # ③ 固定整句精确相等 → 静态（固定句本身无数字；有数字变体不命中）。
        if _is_static_footnote_line(stripped_line):
            n_contextual += len(line_entries)
            continue

        # ④ 失效节外普通数字：数据文件原文同值回查。
        for entry in line_entries:
            if _ordinary_hit(entry, data_tokens):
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

    status = "unverifiable" if unverifiable else "ok"
    return {
        "n_numbers": len(entries),
        "n_traced": n_traced,
        "n_contextual": n_contextual,
        "mismatches": mismatches,
        "passed": status == "ok" and not mismatches,
        "status": status,
    }
