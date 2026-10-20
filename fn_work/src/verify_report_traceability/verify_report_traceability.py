"""报告数字溯源校验（R105-B′：行号清单 + 结构重算 + 普通回查）。

校验链：

1. **派生值行号清单**（``report_derived.json``，与 report.md 同目录）：由
   build_report 同步生成，结构固定为
   ``{"version": 1, "derived_lines": [<1-based 行号>...]}``——清单只登记行号，
   不承载数值/单位/来源/公式。验证器先在报告全文中按固定结构识别派生行
   （失效表数据行、单样式结论行、多样式最薄弱样式/频点结论行），再逐行号用
   :func:`_verify_derived_line` 解析该行并从 events.jsonl 的 failure_level 事件
   重算比对：

   - 表格行：按 ``|`` 分列——第 1 列 style、第 2 列 median dB、第 3 列
     n_runs、第 4 列 min dB、第 5 列 max dB；按 style 用共享
     :func:`recompute_failure_aggregates` 重算 median/min/max/n_runs 比对。
   - 单样式结论：``样式 <style> 失效电平中位数 <v> dB`` → 重算该 style median。
   - 多样式结论：``最薄弱样式为 <style>（失效电平中位数 <v> dB）`` → 重算该
     style median。
   - 频点结论：``最薄弱频点为 <freq> MHz（失效电平中位数 <v> dB）`` → 按
     ``freq_mhz`` 分组重算 median。

   结构不可解析/样式或频点查不到 → unverifiable；解析出的值与重算值不符 →
   mismatch。清单行号超出报告、重复、指向非派生行，或报告派生行不在清单 →
   status='unverifiable'（不得假绿）。清单缺失但报告含派生行 → unverifiable；
   清单缺失且无派生行 → 按普通回查（旧报告兼容）。清单损坏（坏 JSON/非 dict/
   非 list/非正整数）同样 unverifiable。

2. **EMC 段**：按标题 ``## EMC`` 到下一 ``## `` 为段；段内行若不在清单 →
   跳过（不计 mismatch/contextual——模拟读数移出溯源承诺），清单行仍优先处理。
   段外普通数字仍按 run_dir 数据文件（kpi.csv/events.jsonl/monitor.csv/
   result.json，存在才读）回查。

3. **普通回查**：清单外、非精确静态整句的所有数字，一律在数据文件原文中按
   数字词界找同值字符串——候选串集为等值形态 ``{str(v), 整数形态,
   科学计数双形}``（不含舍入形态）→命中计 traced，未命中写 mismatch；非有限
   数值显式转 mismatch，不崩溃。

固定整句口径声明仍走 :data:`_STATIC_FOOTNOTE_LINES` **逐字相等**白名单，数字
计 contextual；无通配/前缀/动态上下文/任意后缀。旧 manifest 的 value/formula/
source 机制、读数行/注释/关键词/零宽例外全部删除——清单是派生值唯一通道。

报告文件/运行目录不存在 → ValueError。输出六键不变：n_numbers/n_traced/
n_contextual/mismatches/passed/status。
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics
from collections import Counter

from src.shared.recompute_failure_aggregates import recompute_failure_aggregates
from src.verify_report_traceability.extract_report_numbers import (
    CONTEXT_MAX_CHARS,
    extract_report_numbers,
)
from src.verify_report_traceability.report_structure import (
    SINGLE_STYLE_RE,
    WEAKEST_FREQ_RE,
    WEAKEST_STYLE_RE,
    derived_line_numbers,
    is_conclusion_line,
    is_table_data_line,
    parse_count_cell,
    parse_db_cell,
    split_table_cells,
)

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv", "result.json")

#: 派生值行号清单文件名（与 report.md 同目录）。
REPORT_MANIFEST_FILENAME = "report_derived.json"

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


def _token_in_blob(token: str, blob: str) -> bool:
    """数字词界命中：``(?<![\\d.\\-−+])token(?![\\d.eE])``。

    前缀排除数字/点/正负号（'5.0' 不命中 '-5.0'、'1' 不命中 '2.1'），后缀排除
    数字/点/指数标记（'2.4' 不命中 '2.4e9'、'1' 不命中 '1e-3'）。token 自带负号
    时按普通字符参与匹配（'-5.0' 仍可命中数据原文 '-5.0'）。
    """
    return (
        re.search(
            rf"(?<![\d.\-−+]){re.escape(token)}(?![\d.eE])", blob
        )
        is not None
    )


def _number_tokens(blob: str) -> frozenset[str]:
    """数据原文 → 数字 token 集合（词界口径与 :func:`_token_in_blob` 一致）。

    预先 token 化避免逐个报告数字对整份数据文件跑正则（存量报告 monitor.csv
    有数千频点）。签名扫描 ``[-−+]?数字[.数字][eE指数]``，前缀为数字/点/正负号
    或后缀为数字/点/指数标记的命中丢弃——与 ``_token_in_blob`` 的前后向断言
    同义。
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


def _manifest_path(report_path: str) -> str:
    """清单路径：报告同目录 report_derived.json（report_path 亦可是目录）。"""
    if os.path.isdir(report_path):
        return os.path.join(report_path, REPORT_MANIFEST_FILENAME)
    return os.path.join(os.path.dirname(report_path), REPORT_MANIFEST_FILENAME)


def _load_manifest_lines(report_path):
    """读取并校验 report 同目录 report_derived.json 的 derived_lines。

    Args:
        report_path: report.md 路径（或报告目录）。

    Returns:
        list[int]|None: 清单行号；文件不存在 → None。

    Raises:
        ValueError: 读失败/JSON 坏/非 dict/derived_lines 非 list/行号非正整数。
    """
    path = _manifest_path(_as_path_str(report_path, "report_path"))
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise ValueError(f"派生值清单读取失败: {path!r}: {exc}") from exc
    except ValueError as exc:
        raise ValueError(f"派生值清单 JSON 非法: {path!r}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(
            f"派生值清单必须为 dict，实际 {type(data).__name__}: {data!r}"
        )
    lines = data.get("derived_lines")
    if not isinstance(lines, list):
        raise ValueError(
            f"派生值清单 derived_lines 必须为 list，实际 "
            f"{type(lines).__name__}: {lines!r}"
        )
    for idx, line_no in enumerate(lines):
        if isinstance(line_no, bool) or not isinstance(line_no, int) or line_no <= 0:
            raise ValueError(
                f"派生值清单 derived_lines[{idx}] 必须为正整数（非 bool），"
                f"实际: {line_no!r}"
            )
    return list(lines)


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


def _is_finite_level(value: object) -> bool:
    """失效电平有限数值判定（int/float 非 bool；float 须有限）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return True


def _normalize_freq_mhz(value: object) -> float | None:
    """freq_mhz 归一为 float（与 compare_failure_boundaries 同口径）。"""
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


def _eligible_failure_entries(events: list[dict]) -> list[dict]:
    """回查输入：仅保留 type=failure_level、style 有效且电平有限的条目。"""
    eligible: list[dict] = []
    for item in events:
        if not isinstance(item, dict) or item.get("type") != "failure_level":
            continue
        level = item.get("failure_level_db")
        if not _is_finite_level(level):
            continue
        style = item.get("style")
        if not isinstance(style, str) or not style.strip():
            continue
        eligible.append({"style": style, "failure_level_db": level})
    return eligible


def _style_aggregate(events: list[dict], style: str):
    """按 style 从 failure_level 事件重算聚合；无有效条目/重算失败 → None。"""
    eligible = [
        entry for entry in _eligible_failure_entries(events) if entry["style"] == style
    ]
    if not eligible:
        return None
    try:
        aggregate = recompute_failure_aggregates(eligible)
    except (ValueError, OverflowError):
        return None
    return aggregate.get(style)


def _freq_median(events: list[dict], freq: float):
    """按 freq_mhz 分组重算失效电平中位数；无条目/重算失败 → None。"""
    levels: list = []
    for item in events:
        if not isinstance(item, dict) or item.get("type") != "failure_level":
            continue
        level = item.get("failure_level_db")
        if not _is_finite_level(level):
            continue
        if _normalize_freq_mhz(item.get("freq_mhz")) != freq:
            continue
        levels.append(level)
    if not levels:
        return None
    try:
        return statistics.median(levels)
    except (ValueError, OverflowError):
        return None


def _mismatch_record(value, unit: str, line_no: int, line: str) -> dict:
    """结构重算差异记录（六键输出中的 mismatches 元素同形）。"""
    return {
        "value": value,
        "unit": unit,
        "line_no": line_no,
        "context": line[:CONTEXT_MAX_CHARS],
    }


def _result_unverifiable() -> dict:
    """结构不可解析/分组查不到的统一结果（不虚构差异）。"""
    return {"unverifiable": True, "verified": [], "mismatches": []}


def _verify_table_line(line: str, line_no: int, events: list[dict]) -> dict:
    """失效表数据行：解析五列并按 style 重算 median/min/max/n_runs 比对。"""
    cells = split_table_cells(line)
    if cells is None or len(cells) != 5:
        return _result_unverifiable()
    style = cells[0]
    median = parse_db_cell(cells[1])
    n_runs = parse_count_cell(cells[2])
    min_db = parse_db_cell(cells[3])
    max_db = parse_db_cell(cells[4])
    if (
        not style
        or median is None
        or n_runs is None
        or min_db is None
        or max_db is None
    ):
        return _result_unverifiable()
    aggregate = _style_aggregate(events, style)
    if aggregate is None:
        return _result_unverifiable()

    verified: list[tuple] = []
    mismatches: list[dict] = []
    for parsed, expected in (
        (median, aggregate["median_db"]),
        (min_db, aggregate["min_db"]),
        (max_db, aggregate["max_db"]),
    ):
        if parsed == expected:
            verified.append((parsed, "dB"))
        else:
            mismatches.append(_mismatch_record(parsed, "dB", line_no, line))
    if n_runs != aggregate["n_runs"]:
        mismatches.append(_mismatch_record(n_runs, "条", line_no, line))
    return {"unverifiable": False, "verified": verified, "mismatches": mismatches}


def _verify_conclusion_line(line: str, line_no: int, events: list[dict]) -> dict:
    """结论行：解析单样式/最薄弱样式/最薄弱频点三类固定句式并重算比对。"""
    verified: list[tuple] = []
    mismatches: list[dict] = []
    unverifiable = False
    matched = False

    for match in SINGLE_STYLE_RE.finditer(line):
        matched = True
        style = match.group("style").strip()
        parsed = float(match.group("median").replace("−", "-"))
        aggregate = _style_aggregate(events, style)
        if aggregate is None:
            unverifiable = True
            continue
        expected = aggregate["median_db"]
        if parsed == expected:
            verified.append((parsed, "dB"))
        else:
            mismatches.append(_mismatch_record(parsed, "dB", line_no, line))

    for match in WEAKEST_STYLE_RE.finditer(line):
        matched = True
        style = match.group("style").strip()
        parsed = float(match.group("median").replace("−", "-"))
        aggregate = _style_aggregate(events, style)
        if aggregate is None:
            unverifiable = True
            continue
        expected = aggregate["median_db"]
        if parsed == expected:
            verified.append((parsed, "dB"))
        else:
            mismatches.append(_mismatch_record(parsed, "dB", line_no, line))

    for match in WEAKEST_FREQ_RE.finditer(line):
        matched = True
        freq = float(match.group("freq").replace("−", "-"))
        parsed = float(match.group("median").replace("−", "-"))
        expected = _freq_median(events, freq)
        if expected is None:
            unverifiable = True
            continue
        if parsed == expected:
            verified.append((parsed, "dB"))
        else:
            mismatches.append(_mismatch_record(parsed, "dB", line_no, line))
        # 频点分组存在即频点值本身有 events 出处（非虚构频点）。
        verified.append((freq, "MHz"))

    if not matched:
        return _result_unverifiable()
    return {
        "unverifiable": unverifiable,
        "verified": verified,
        "mismatches": mismatches,
    }


def _verify_derived_line(line: str, line_no: int, events: list[dict]) -> dict:
    """单条派生行校验：按结构分派表格/结论解析，返回验证结果。

    Returns:
        dict: ``{'unverifiable': bool, 'verified': [(value, unit)...],
        'mismatches': [...]}``。verified 为结构重算一致的值（供主循环计
        n_traced）；mismatches 为值不符条目；unverifiable 为结构不可解析/样式
        或频点查不到（不虚构差异）。
    """
    if is_table_data_line(line):
        return _verify_table_line(line, line_no, events)
    if is_conclusion_line(line):
        return _verify_conclusion_line(line, line_no, events)
    return _result_unverifiable()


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
    """报告数字溯源校验（R105-B′）：清单行号结构重算 + 清单外普通回查。

    Args:
        report_path: report.md 路径（不存在或不是普通文件 → ValueError）。
        run_dir: 运行目录（kpi.csv/events.jsonl/monitor.csv/result.json 回查源；
            不存在或不是目录 → ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 清单一致/普通回查命中数,
        'n_contextual': 精确静态整句行上的数字数, 'mismatches':
        [{'value','unit','line_no','context'}, ...], 'passed': status='ok'
        且 mismatches 为空, 'status': 'ok'|'unverifiable'}``。

        清单缺失/损坏/行号越界/重复/非派生/报告派生行未登记/结构不可解析 →
        status='unverifiable' 且 passed=False（不得假绿）；清单缺失且报告无
        派生行按普通回查（旧报告兼容）。EMC 段内非清单行数字跳过（不计
        mismatch/contextual）。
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

    manifest_invalid = False
    try:
        manifest_lines = _load_manifest_lines(report_path)
    except ValueError:
        manifest_lines = None
        manifest_invalid = True

    data_blob = "\n".join(
        _read_data_text(os.path.join(run_dir, name))
        for name in _DATA_FILES
        if os.path.isfile(os.path.join(run_dir, name))
    )
    data_tokens = _number_tokens(data_blob)

    events: list[dict] = []
    events_path = os.path.join(run_dir, "events.jsonl")
    if os.path.isfile(events_path):
        events = _parse_jsonl_events(_read_data_text(events_path))

    derived_lines = set(derived_line_numbers(report_md))
    emc_lines = _emc_segment_line_numbers(lines)
    manifest_counts = Counter(manifest_lines or ())
    manifest_set = set(manifest_lines or ())

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    unverifiable = manifest_invalid
    processed: set[int] = set()

    def _ordinary(entry: dict) -> None:
        nonlocal n_traced
        if _ordinary_hit(entry, data_tokens):
            n_traced += 1
        else:
            mismatches.append(
                {
                    "value": entry["value"],
                    "unit": entry["unit"],
                    "line_no": entry["line_no"],
                    "context": entry["context"],
                }
            )

    for line_no, full_line in enumerate(lines, start=1):
        line_entries = entries_by_line.get(line_no, ())
        stripped_line = full_line.strip()

        # ① 清单行优先：行号 → 结构解析 + 重算比对（EMC 段内同样优先）。
        if manifest_lines is not None and manifest_counts.get(line_no, 0):
            if line_no in processed:
                continue  # 重复行号已在首次处理时判 unverifiable
            processed.add(line_no)
            if manifest_counts[line_no] > 1:
                unverifiable = True
            if line_no not in derived_lines:
                unverifiable = True
                continue
            result = _verify_derived_line(full_line, line_no, events)
            if result["unverifiable"]:
                unverifiable = True
            mismatches.extend(result["mismatches"])
            if result["unverifiable"]:
                continue
            verified = list(result["verified"])
            mismatch_keys = {
                (item["value"], item["unit"]) for item in result["mismatches"]
            }
            for entry in line_entries:
                key = (entry["value"], entry["unit"])
                if key in mismatch_keys:
                    continue
                if key in verified:
                    verified.remove(key)
                    n_traced += 1
                else:
                    _ordinary(entry)
            continue

        # ② EMC 段内非清单行：模拟读数移出溯源承诺——跳过，不计差异/contextual。
        if line_no in emc_lines:
            continue

        # ③ 固定整句精确相等 → 静态（固定句本身无数字；有数字变体不命中）。
        if _is_static_footnote_line(stripped_line):
            n_contextual += len(line_entries)
            continue

        # ④ 派生行不在清单（或清单缺失）→ unverifiable；其数字不回流普通回查。
        if line_no in derived_lines:
            unverifiable = True
            continue

        # ⑤ 清单外普通数字：数据文件原文同值回查。
        for entry in line_entries:
            _ordinary(entry)

    if manifest_lines is None:
        if derived_lines:
            unverifiable = True
    else:
        for line_no in manifest_set:
            if line_no > len(lines):
                unverifiable = True
            if manifest_counts[line_no] > 1:
                unverifiable = True
            if line_no not in derived_lines:
                unverifiable = True
        if any(line_no not in manifest_counts for line_no in derived_lines):
            unverifiable = True

    status = "unverifiable" if unverifiable else "ok"
    return {
        "n_numbers": len(entries),
        "n_traced": n_traced,
        "n_contextual": n_contextual,
        "mismatches": mismatches,
        "passed": status == "ok" and not mismatches,
        "status": status,
    }
