"""报告数字溯源校验（R105-B：结构化清单消费 + 普通回查）。

校验链：

1. **派生值清单**（``report_derived.json``，与 report.md 同目录）：由
   build_report 同步生成，逐条登记派生值 ``{value, unit, line_no, source,
   formula}``。验证器对每个抽取数字按 ``line_no``+``value``+``unit`` 匹配清单
   条目；匹配后校验报告行确有该值/单位，并回查 ``source``：

   - ``kind='events'``：source.file 须在 run_dir 内且存在。带 ``key`` 时按
     failure_level 事件同口径重算（``key=<style>`` 按样式分组；
     ``key=freq_mhz=<值>`` 按频点分组），重算值须与清单/报告值一致；带
     ``source.value`` 时按该原始数值 token 回查 events.jsonl 原文；key/value
     均无时按清单值 token 回查文件原文。
   - ``kind='text'``：source.file 须在 run_dir 内且存在，清单值 token 须在
     文件原文中存在（EMC 模拟读数 → result.json）。

   匹配条目一致计 n_traced；报告行/来源值不一致写 mismatch；来源文件缺失/
   不可读/分组无从重算 → unverifiable（不虚构差异）。

2. **清单条目在报告中找不到**（按 line_no+value+unit 无法消费）→
   ``status='unverifiable'`` 且 ``passed=False``。清单损坏（坏 JSON/非 list/
   条目形状错）同样 unverifiable；清单缺失但报告含失效聚合行 → unverifiable；
   清单缺失且无聚合行 → 按普通回查（旧报告兼容）；清单为空且报告含派生行 →
   unverifiable。

3. **普通回查**：清单外、非精确静态整句的所有数字，一律在 run_dir 数据文件
   （kpi.csv/events.jsonl/monitor.csv/result.json，存在才读）原文中按数字词界
   正则 ``(?<![\\d.\\-−+])<候选串>(?![\\d.eE])`` 找同值字符串→候选串集为等值
   形态 ``{str(v), 整数形态（v.is_integer() 时）, 科学计数双形}``（不含
   .1f/.2f/.3f 舍入形态）→命中计 traced，未命中写 mismatch；非有限数值显式
   转 mismatch，不崩溃。

固定整句口径声明仍走 :data:`_STATIC_FOOTNOTE_LINES` **逐字相等**白名单，数字
计 contextual；无通配/前缀/动态上下文/任意后缀。旧「读数行/EMC 注释行/关键词」
解析例外与兜底全部删除——清单是派生值唯一通道。

报告文件/运行目录不存在 → ValueError。输出六键不变：n_numbers/n_traced/
n_contextual/mismatches/passed/status。
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics
import unicodedata

from src.shared.recompute_failure_aggregates import recompute_failure_aggregates
from src.verify_report_traceability.extract_report_numbers import (
    CONTEXT_MAX_CHARS,
    extract_report_numbers,
)
from src.write_report_manifest.write_report_manifest import _validate_entries

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv", "result.json")

#: 派生值清单文件名（与 report.md 同目录）。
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

#: 数值文本形（负号兼容 U+2212；整数/小数/科学计数——与 extract_report_numbers 同域）。
_NUMBER = r"[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"

#: 「数值+dB」结构检测（仅用于清单缺失时的 fail-closed 派生行识别）。
_HAS_DB_VALUE_RE = re.compile(rf"{_NUMBER}\s*dB", re.IGNORECASE)

#: Hz 族单位（EMC 读数表行识别——带 Hz 的行不按失效聚合表误判）。
_HZ_UNIT_RE = re.compile(r"(?:kHz|MHz|GHz|Hz)\b", re.IGNORECASE)

#: 失效表行（`> | ... |`）与首单元格（表头/分隔行排除）。
_TABLE_LINE_RE = re.compile(r"^>\s*\|")
_TABLE_FIRST_CELL_RE = re.compile(r"^>\s*\|\s*([^|]*)")

#: 聚合语义标记（fail-closed 识别用；ASCII median/min/max 需同时带 dB）。
_AGGREGATE_MARKERS: tuple[str, ...] = (
    "失效电平中位数",
    "最薄弱样式",
    "最薄弱频点",
    "中位",
    "最小值",
    "最大值",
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


def _is_static_footnote_line(line: str) -> bool:
    """静态脚注/口径声明行判定：**固定整句精确相等**（无通配/前缀/后缀）。"""
    return line.strip() in _STATIC_FOOTNOTE_LINES


def _normalize_for_detection(text: str) -> str:
    """派生行识别归一化：NFKC + 删除 Cf 格式字符 + FE00–FE0F + U+00AD。

    仅用于清单缺失/为空时识别「这是派生聚合行」并 fail-closed；不是任何
    豁免/回查旁路（豁免只有精确静态整句）。
    """
    normalized = unicodedata.normalize("NFKC", text)
    return "".join(
        char
        for char in normalized
        if unicodedata.category(char) != "Cf"
        and not ("\ufe00" <= char <= "\ufe0f")
        and char != "\u00ad"
    )


def _is_table_header_or_separator(line: str) -> bool:
    """失效表表头/分隔行识别（结构行，不是派生数据行）。"""
    match = _TABLE_FIRST_CELL_RE.match(line)
    if match is None:
        return False
    first = match.group(1).strip()
    if first == "样式":
        return True
    return bool(first) and set(first) <= set("-: ")


def _looks_like_derived_line(line: str) -> bool:
    """清单缺失时识别失效派生行（表数据行/结论行；EMC 读数行不算）。

    这是 fail-closed 检测而非解析旁路：命中只导致「无清单 → unverifiable」。
    表头/分隔行排除；带 Hz 的 EMC 读数表行排除（其数字走普通回查）。
    """
    normalized = _normalize_for_detection(line.strip())
    if not normalized.startswith(">"):
        return False
    if _TABLE_LINE_RE.match(normalized):
        if _is_table_header_or_separator(normalized):
            return False
        return True
    if any(marker in normalized for marker in _AGGREGATE_MARKERS):
        return True
    if (
        "|" in normalized
        and _HAS_DB_VALUE_RE.search(normalized)
        and _HZ_UNIT_RE.search(normalized) is None
    ):
        return True
    return False


def _derived_line_numbers(lines: list[str]) -> set[int]:
    """报告中失效派生行的 1-based 行号集合（清单缺失/为空时 fail-closed）。"""
    return {
        line_no
        for line_no, line in enumerate(lines, start=1)
        if _looks_like_derived_line(line)
    }


def _manifest_path(report_path: str) -> str:
    """清单路径：报告同目录 report_derived.json（report_path 亦可是目录）。"""
    if os.path.isdir(report_path):
        return os.path.join(report_path, REPORT_MANIFEST_FILENAME)
    return os.path.join(os.path.dirname(report_path), REPORT_MANIFEST_FILENAME)


def _load_report_manifest(report_path):
    """读取并校验 report 同目录 report_derived.json。

    Args:
        report_path: report.md 路径（或报告目录）。

    Returns:
        list|None: 清单条目；文件不存在 → None。

    Raises:
        ValueError: 读失败/JSON 坏/非 list/条目形状错（上层转 unverifiable）。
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
    if not isinstance(data, list):
        raise ValueError(
            f"派生值清单必须为 list，实际 {type(data).__name__}: {data!r}"
        )
    _validate_entries(data)
    return data


def _source_path(run_dir: str, file: str) -> str | None:
    """清单 source.file → run_dir 下的绝对路径；绝对路径/越界/非法 → None。"""
    if not isinstance(file, str) or not file:
        return None
    if os.path.isabs(file):
        return None
    base = os.path.realpath(os.path.abspath(run_dir))
    path = os.path.realpath(os.path.abspath(os.path.join(run_dir, file)))
    try:
        if os.path.commonpath([base, path]) != base:
            return None
    except ValueError:
        return None
    return path


def _read_source_text(run_dir: str, file: str) -> str | None:
    """按清单 source.file 读 run_dir 内文件原文；缺失/越界/读失败 → None。"""
    path = _source_path(run_dir, file)
    if path is None or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _source_text(file: str, data_sources) -> str | None:
    """从 data_sources 取 source 文件原文（带缓存；兼容 run_dir/路径/mapping）。

    data_sources 由 verify_report_traceability 传
    ``{'run_dir': str, 'texts': {...}}``；单测可直接传 run_dir str 或
    ``{文件名: 原文}`` mapping。
    """
    if isinstance(data_sources, str):
        return _read_source_text(data_sources, file)
    if isinstance(data_sources, dict):
        texts = data_sources.get("texts")
        if isinstance(texts, dict) and file in texts:
            return texts[file]
        run_dir = data_sources.get("run_dir")
        if isinstance(run_dir, str):
            text = _read_source_text(run_dir, file)
            if isinstance(texts, dict):
                texts[file] = text
            return text
        value = data_sources.get(file)
        if isinstance(value, str):
            return value
    return None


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


def _eligible_failure_entries(events: list[dict]) -> list[dict]:
    """回查输入：仅保留 type=failure_level、style 有效且电平有限的条目。"""
    eligible: list[dict] = []
    for item in events:
        if item.get("type") != "failure_level":
            continue
        level = item.get("failure_level_db")
        if not _is_finite_level(level):
            continue
        style = item.get("style")
        if not isinstance(style, str) or not style.strip():
            continue
        eligible.append({"style": style, "failure_level_db": level})
    return eligible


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


def _manifest_field(entry: dict) -> str:
    """清单公式 → 聚合字段（median/min/max；缺省 median）。"""
    formula = entry.get("formula")
    if isinstance(formula, str):
        for name in ("median", "min", "max"):
            if formula.startswith(name):
                return name
    return "median"


def _reduce_levels(levels: list, field: str):
    """按字段归约电平列表；空/溢出 → None。"""
    if not levels:
        return None
    try:
        if field == "min":
            return min(levels)
        if field == "max":
            return max(levels)
        return statistics.median(levels)
    except (ValueError, OverflowError):
        return None


def _manifest_expected_from_events(events: list[dict], key: str, field: str):
    """按 source.key 从 failure_level 事件重算期望值；无从重算 → None。

    key 形态：``freq_mhz=<数值>``（或 ``freq:<数值>``）按频点分组；
    ``style:<样式>`` 或裸样式名按样式分组。样式分组复用 shared
    :func:`recompute_failure_aggregates`（与 compare_failure_boundaries 同口径）。
    """
    normalized_key = key.strip()
    for prefix in ("freq_mhz=", "freq:"):
        if normalized_key.startswith(prefix):
            raw_freq = normalized_key[len(prefix) :]
            try:
                freq = float(raw_freq)
            except ValueError:
                return None
            if not math.isfinite(freq):
                return None
            levels: list = []
            for item in events:
                if item.get("type") != "failure_level":
                    continue
                level = item.get("failure_level_db")
                if not _is_finite_level(level):
                    continue
                if _normalize_freq_mhz(item.get("freq_mhz")) == freq:
                    levels.append(level)
            return _reduce_levels(levels, field)

    style = (
        normalized_key[len("style:") :]
        if normalized_key.startswith("style:")
        else normalized_key
    )
    eligible = [
        entry
        for entry in _eligible_failure_entries(events)
        if entry["style"] == style
    ]
    if not eligible:
        return None
    try:
        aggregate = recompute_failure_aggregates(eligible)
    except (ValueError, OverflowError):
        return None
    row = aggregate.get(style)
    if row is None:
        return None
    return row.get(f"{field}_db")


def _same_unit(left: object, right: object) -> bool:
    """单位相等判定（dBµV/dBuV 双形等同；其余逐字）。"""
    if left == right:
        return True
    return {left, right} <= {"dBµV", "dBuV"}


def _is_db_unit(unit: object) -> bool:
    """dB 族单位判定（dB/dBm/dBµV/dBuV/dBi/dBc——大小写不敏感）。"""
    return isinstance(unit, str) and unit.lower().startswith("db")


def _manifest_value_float(value: object) -> float | None:
    """清单数值 → 有限 float；超大 int 溢出/非有限 → None（不崩溃）。"""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _manifest_mismatch(
    entry: dict, value: float, unit: str, report_line: str
) -> dict:
    """清单条目差异记录（六键输出中的 mismatches 元素同形）。"""
    return {
        "value": value,
        "unit": unit,
        "line_no": entry.get("line_no"),
        "context": (report_line or "")[:CONTEXT_MAX_CHARS],
    }


def _verify_manifest_entry(entry, report_line, data_sources):
    """单条清单校验：报告行同值同单位 + source 可回查。

    Args:
        entry: 清单条目（形状已由 _load_report_manifest 校验）。
        report_line: 该 line_no 的报告行原文。
        data_sources: ``{'run_dir': run_dir, 'texts': {...}}``（或 run_dir str/
            ``{文件名: 原文}`` mapping）。

    Returns:
        tuple[bool, dict|None]:
        - ``(True, None)``：报告行与来源均可回查且一致；
        - ``(False, mismatch)``：报告行/来源值不一致（写差异条目）；
        - ``(False, None)``：来源文件缺失/不可读或分组无从重算
          （上层转 unverifiable，不虚构差异）。
    """
    value = _manifest_value_float(entry["value"])
    if value is None:
        return False, None
    unit = entry["unit"]
    line_entries = (
        extract_report_numbers(report_line)
        if isinstance(report_line, str)
        else []
    )
    if not any(
        item["value"] == value and _same_unit(item["unit"], unit)
        for item in line_entries
    ):
        return False, _manifest_mismatch(entry, value, unit, report_line)

    source = entry.get("source")
    if not isinstance(source, dict):
        return False, None
    kind = source.get("kind")
    file = source.get("file")
    if not isinstance(file, str):
        return False, None
    text = _source_text(file, data_sources)
    if text is None:
        return False, None

    if kind == "text":
        try:
            candidates = _candidate_strings(value)
        except ValueError:
            return False, _manifest_mismatch(entry, value, unit, report_line)
        if any(_token_in_blob(token, text) for token in candidates):
            return True, None
        return False, _manifest_mismatch(entry, value, unit, report_line)

    if kind == "events":
        key = source.get("key")
        if isinstance(key, str) and key.strip():
            expected = _manifest_expected_from_events(
                _parse_jsonl_events(text), key, _manifest_field(entry)
            )
            if expected is None:
                return False, None
            try:
                expected_value = float(expected)
            except (TypeError, ValueError, OverflowError):
                return False, None
            if not math.isfinite(expected_value):
                return False, None
            if expected_value == value:
                return True, None
            return False, _manifest_mismatch(entry, value, unit, report_line)

        raw_source_value = source.get("value")
        if raw_source_value is not None:
            try:
                raw_value = float(raw_source_value)
            except (TypeError, ValueError, OverflowError):
                return False, None
            if raw_value != value:
                return False, _manifest_mismatch(
                    entry, value, unit, report_line
                )
            try:
                candidates = _candidate_strings(raw_value)
            except ValueError:
                return False, None
            if any(_token_in_blob(token, text) for token in candidates):
                return True, None
            return False, _manifest_mismatch(entry, value, unit, report_line)

        try:
            candidates = _candidate_strings(value)
        except ValueError:
            return False, _manifest_mismatch(entry, value, unit, report_line)
        if any(_token_in_blob(token, text) for token in candidates):
            return True, None
        return False, _manifest_mismatch(entry, value, unit, report_line)

    return False, None


def _ordinary_hit(entry: dict, data_blob: str) -> bool:
    """普通回查：报告数字候选串在数据文件原文按词界命中。"""
    try:
        candidates = _candidate_strings(entry["value"])
    except ValueError:
        return False
    return any(_token_in_blob(token, data_blob) for token in candidates)


def verify_report_traceability(report_path: str, run_dir: str) -> dict:
    """报告数字溯源校验（R105-B）：清单逐条回查 + 清单外数字普通回查。

    Args:
        report_path: report.md 路径（不存在或不是普通文件 → ValueError）。
        run_dir: 运行目录（kpi.csv/events.jsonl/monitor.csv/result.json 回查源；
            不存在或不是目录 → ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 清单一致/普通回查命中数,
        'n_contextual': 精确静态整句行上的数字数, 'mismatches':
        [{'value','unit','line_no','context'}, ...], 'passed': status='ok'
        且 mismatches 为空, 'status': 'ok'|'unverifiable'}``。

        清单缺失/损坏/条目未被报告消费/来源不可回查 → status='unverifiable'
        且 passed=False（不得假绿）；清单缺失且报告含失效聚合行同样
        unverifiable；清单缺失且无聚合行按普通回查（旧报告兼容）。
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
        manifest = _load_report_manifest(report_path)
    except ValueError:
        manifest = None
        manifest_invalid = True

    data_blob = "\n".join(
        _read_data_text(os.path.join(run_dir, name))
        for name in _DATA_FILES
        if os.path.isfile(os.path.join(run_dir, name))
    )
    data_sources = {"run_dir": run_dir, "texts": {}}
    derived_lines = _derived_line_numbers(lines)

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    unverifiable = manifest_invalid
    consumed: set[int] = set()

    manifest_by_line: dict[int, list[tuple[int, dict]]] = {}
    if manifest is not None:
        for idx, item in enumerate(manifest):
            manifest_by_line.setdefault(item["line_no"], []).append((idx, item))

    for line_no, full_line in enumerate(lines, start=1):
        line_entries = list(entries_by_line.get(line_no, ()))
        stripped_line = full_line.strip()

        # ① 固定整句精确相等 → 静态（固定句本身无数字；有数字变体不命中）。
        if _is_static_footnote_line(stripped_line):
            n_contextual += len(line_entries)
            continue

        # ② 无清单：派生行一律 fail-closed（不按普通回查假绿）；其余行普通回查。
        if manifest is None:
            if line_no in derived_lines:
                continue
            for entry in line_entries:
                if _ordinary_hit(entry, data_blob):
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
            continue

        # ③ 有清单：按 line_no+value+unit 消费清单条目；匹配后校验报告行+source。
        line_manifest = manifest_by_line.get(line_no, ())
        used_on_line: set[int] = set()
        for entry in line_entries:
            matched_idx = None
            for idx, item in line_manifest:
                if idx in used_on_line or idx in consumed:
                    continue
                item_value = _manifest_value_float(item["value"])
                if (
                    item_value is not None
                    and item_value == entry["value"]
                    and _same_unit(item["unit"], entry["unit"])
                ):
                    matched_idx = idx
                    break
            if matched_idx is None:
                # 派生行上的 dB 值必须由清单背书（清单缺行/报告注入派生值 →
                # unverifiable，不得靠普通回查恰好命中而假绿）；非派生行及
                # 结论行上的原始频点 MHz 等仍按普通回查。
                if line_no in derived_lines and _is_db_unit(entry["unit"]):
                    unverifiable = True
                if _ordinary_hit(entry, data_blob):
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
                continue

            used_on_line.add(matched_idx)
            consumed.add(matched_idx)
            ok, mismatch = _verify_manifest_entry(
                manifest[matched_idx], full_line, data_sources
            )
            if ok:
                n_traced += 1
            elif mismatch is not None:
                mismatches.append(mismatch)
            else:
                unverifiable = True

    if manifest is None:
        if derived_lines:
            unverifiable = True
    else:
        if any(idx not in consumed for idx in range(len(manifest))):
            unverifiable = True
        if any(not manifest_by_line.get(line_no) for line_no in derived_lines):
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
