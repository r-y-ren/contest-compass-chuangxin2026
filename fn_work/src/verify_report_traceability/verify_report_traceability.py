"""报告数字溯源校验（行级回查 + 失效聚合重算）——重写规约与签名意图详见 fn_docs/responsibility.md（R46 顶层，R105 改造）。

校验链：extract_report_numbers 抽取 report.md 全部「数值+单位」→ 静态整句 →
结构规则（非静态 ``'>'`` 行）→ 普通正文：

- **静态脚注/口径声明行**：仅 ``line.strip()`` 与
  :data:`_STATIC_FOOTNOTE_LINES`（``make_disclaimer_block`` 固定整句）
  **逐字相等**才豁免，数字计 contextual；无通配/前缀/动态上下文/任意后缀，
  不可见字符/同义标签/伪造标题变体均不豁免；
- **结构聚合规则（R105 第四轮核心）**：非静态 ``'>'`` 行只要含「数值+dB」
  （数值后紧跟 dB 族单位，大小写不敏感）**或**表格竖线，只有 EMC/频谱读数行
  （``> <数字> (Hz|kHz|MHz|GHz) | ...`` 或 ``> 频点 (Hz) | ...``）与
  ``render_emc_flow_section`` 的固定 EMC 注释行（功率换算口径/谱不确定度/
  峰判定阈值/带外杂散比/阈值判据）例外按普通回查；其余**一律按聚合行处理**
  ——不依赖任何标签关键词枚举。聚合行中的 median/min/max 不再按数据文件原文
  回查，改为从 ``events.jsonl`` 的 ``failure_level`` 事件按 style 分组用 shared
  :func:`recompute_failure_aggregates` 同源重算（频点中位数按 ``freq_mhz``
  分组求 median，与 compare_failure_boundaries 同口径），逐值与报告比对：
  一致计 n_traced，不一致写差异条目 ``{'value','unit','line_no','context'}``
  （context 为该行截 60 字）。聚合检测前先做 NFKC 归一 + **删除全部 Unicode
  ``Cf`` 格式字符 + FE00–FE0F 变体选择符 + U+00AD**（`unicodedata.category`
  通用处理，非有限码点枚举）。**fail-closed（F4）**：聚合行无法按已知表/结论
  形态解析（nan dB、去单位、缺列、`中位`/`min`/`max` 等未知标签）→
  ``status='unverifiable'`` 且 ``passed=False``，**不得走普通回查**（即便等值
  恰在数据文件中）、不得 contextual；聚合行上的非聚合数字（如最薄弱频点的
  MHz 值）仍按普通正文回查。失效表表头/分隔行是结构性行（且不含「数值+dB」），
  不作为聚合数据行；
- **普通正文行（含 EMC 读数与其余 ``'>'`` 行）**：除精确静态整句与聚合重算
  外，所有数字一律在 run_dir 数据文件（kpi.csv/events.jsonl/monitor.csv/
  result.json，存在才读）原文中按**数字词界正则**
  ``(?<![\\d.\\-−+])<候选串>(?![\\d.eE])`` 找同值字符串（'5.0' 不命中 '-5.0'、
  '2.4' 不命中 '2.4e9'、'1' 不命中 '1e-3'；'5.0' 不命中 '15.03'、'0.2' 不命中
  '0.25'——子串/符号/指数粘连不算回查通过）→ 候选串集为等值形态
  ``{str(v), 整数形态（v.is_integer() 时）, 科学计数双形（'2.4e9'/'2.4e+09'/
  '2.4E9'——mantissa 剥尾零、指数剥 '+' 与前导零）}``（**不含 .1f/.2f/.3f 舍入
  形态**——0.25 不再匹配 0.2）→ 命中计 traced，未命中写 mismatch；非有限数值
  （inf/nan）显式转 mismatch，不崩溃（F8）。EMC 模拟读数靠 result.json 命中
  通过，**无任何 contextual 兜底**；旧报告缺 result.json 时如实 fail。

**unverifiable（R105，不得假绿）**：报告含失效聚合行、但 ``events.jsonl``
缺失/没有 ``failure_level`` 事件，或聚合重算不可判定（含超大 int 求和
OverflowError，F9），或聚合行无法解析时——返回 ``status='unverifiable'`` 且
``passed=False``（聚合值不计 traced/contextual，也不虚构差异条目）；正常可
判定时 ``status='ok'``。``passed`` 仅在 ``status='ok'`` 且无差异时为 True。

报告文件/运行目录不存在 → ValueError。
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

__all__ = ["verify_report_traceability"]

#: 回查数据文件（存在才读；缺失文件不阻断——可回查面如实缩小）。
#: result.json（R105 F5）：run_demo 落盘的完整 result 对象——EMC 模拟读数等
#: 报告数字在 result.json 内有原文时按普通回查命中（避免合法报告误报）。
_DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv", "result.json")

#: 静态脚注/口径声明**固定整句精确白名单**（R105/F1 第三轮）：逐句登记
#: :func:`make_disclaimer_block` 的固定声明（`"report"`/`"emc"` 两场景）。
#: 判定只接受 ``line.strip() == 固定整句``——无 `.+` 通配、无动态上下文、无
#: 任意后缀；零宽字符/同义标签/伪造标题均无法命中。固定声明本身不含动态
#: 数字（contextual 计数因此通常为 0，豁免以“不产生差异”体现）。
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

#: 聚合检测前归一化：NFKC（全角竖线/数字等折叠）+ 删除全部 Unicode `Cf`
#: 不可见格式字符 + FE00–FE0F 变体选择符 + U+00AD 软连字符（R105 第四轮：
#: 不再枚举有限码点——`unicodedata.category` 通用剥离，任何 Cf 变体都无法
#: 绕过结构检测）。

#: 数值文本形（负号兼容 U+2212；整数/小数/科学计数——与 extract_report_numbers 同域）。
_NUMBER = r"[-−]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"

#: 「数值+dB」结构检测（R105 第四轮核心）：只要数值后紧跟 dB 族单位即命中
#: （dB/dBm/dBµV/dBuV/dBi/dBc 等），大小写不敏感——不依赖任何标签关键词。
_HAS_DB_VALUE_RE = re.compile(rf"{_NUMBER}\s*dB", re.IGNORECASE)

#: 失效表形态（`> | ... |` 引用行）——表头/分隔行另行排除；其余一律按聚合行处理
#: （列数/单位/数值异常 → unverifiable，不静默忽略）。
_TABLE_LINE_RE = re.compile(r"^>\s*\|")
_TABLE_FIRST_CELL_RE = re.compile(r"^>\s*\|\s*([^|]*)")

#: EMC/频谱读数行/表头形态（`> <数字> (Hz|kHz|MHz|GHz) | ...` 或
#: `> 频点 (Hz) | ...`）——结构规则下的唯一非聚合例外，按普通回查
#: （result.json 命中才通过）；不是 contextual 豁免。
_READOUT_ROW_SHAPE_RE = re.compile(
    rf"^>\s*{_NUMBER}\s*(?:Hz|kHz|MHz|GHz)\s*\||^>\s*频点\s*\(Hz\)\s*\|",
    re.IGNORECASE,
)

#: 已知聚合标签快速路径（R105 第四轮，**非最终判定**）：仅用于把
#: `失效电平中位数 nan dB` 之类无可抽取数值的畸形聚合句也拉入 fail-closed；
#: 最终判定仍以“`>` 行含数值+dB 或竖线即聚合”的结构规则为准。
_AGGREGATE_FAST_LABELS: tuple[str, ...] = (
    "失效电平中位数",
    "最薄弱频点",
    "中位",
    "最小值",
    "最大值",
)
_AGGREGATE_FAST_ASCII_RE = re.compile(r"\bmedian\b", re.IGNORECASE)

#: EMC 段固定注释行前缀（render_emc_flow_section 的稳定输出）：功率换算口径/
#: 不确定度/峰判定阈值/带外杂散比/阈值判据。它们不是失效聚合行，按普通回查
#: （result.json）——不是 contextual 豁免；伪造数值仍 mismatch。未登记的新注释
#: 形态会走结构聚合规则 fail-closed（保守）。
_EMC_ANNOTATION_LINE_RE = re.compile(
    r"^> (?:功率换算口径:|谱不确定度\(uncertainty_db\):|"
    r"峰判定阈值\(peak_threshold_db\):|带外杂散比\(out_of_band_ratio_db\):|"
    r"简单阈值判据\(演示口径\):)"
)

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

    Raises:
        ValueError: 非有限值（inf/-inf/nan）无科学计数等值形态——显式拒绝，
            不落入 ``split('e')`` 解包崩溃（R105 F8）；调用方转 mismatch。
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
    0.25（B18 高#5）；整数形态覆盖 5.0 ↔ 5；科学计数双形覆盖 2.4e9 ↔ 2.4E+09。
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
    """数字词界命中（R105 F3）：``(?<![\\d.\\-−+])token(?![\\d.eE])``。

    前缀排除数字/点/正负号（'5.0' 不命中 '-5.0'、'1' 不命中 '2.1'），后缀排除
    数字/点/指数标记（'2.4' 不命中 '2.4e9'、'1' 不命中 '1e-3'）；token 自带负号
    时按普通字符参与匹配（'-5.0' 仍可命中数据原文 '-5.0'）。完整同值串
    （'15.03' 对 '15.03'、'2.4e9' 对 '2.4e9'）正常命中。
    """
    return (
        re.search(
            rf"(?<![\d.\-−+]){re.escape(token)}(?![\d.eE])", blob
        )
        is not None
    )


def _is_static_footnote_line(line: str) -> bool:
    """静态脚注/口径声明行判定（R105）：**固定整句精确相等**。

    仅 ``line.strip()`` 与 :data:`_STATIC_FOOTNOTE_LINES` 之一逐字相等才豁免
    （无通配、无前缀/子串、无动态上下文、无任意后缀）。任何不可见字符/同义
    标签/伪造标题都无法命中；非静态 ``'>'`` 行由主循环按结构规则处理。
    """
    return line.strip() in _STATIC_FOOTNOTE_LINES


def _normalize_for_detection(text: str) -> str:
    """聚合检测归一化：NFKC + 删除不可见格式字符（R105 第四轮）。

    先 NFKC 折叠全角竖线/数字等兼容字符，再逐字符删除：

    - 全部 Unicode ``Cf``（格式）字符——``unicodedata.category(ch) == 'Cf'``
      通用处理，不再枚举有限码点（含 U+200B/200C/200D/200E/200F/2060/FEFF/
      U+00AD 等所有格式控制字符）；
    - FE00–FE0F 变体选择符（属 Mn，非 Cf，单独区间删除）；
    - U+00AD 软连字符（显式兜底；其类别本已为 Cf）。

    静态整句判定不做归一化——零宽变体因此不被豁免。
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
    """失效表表头/分隔行识别（结构行，不是聚合数据行）。

    首单元格为「样式」或仅由 ``-``/``:``/空格组成（markdown 分隔行）→ True。
    调用方还须确认该行不含「数值+dB」——伪装成表头但夹带 dB 数值的行不得
    借此跳过聚合判定。
    """
    match = _TABLE_FIRST_CELL_RE.match(line)
    if match is None:
        return False
    first = match.group(1).strip()
    if first == "样式":
        return True
    return bool(first) and set(first) <= set("-: ")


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
        run_dir: 运行目录（kpi.csv/events.jsonl/monitor.csv/result.json 回查源；
            不存在或不是目录 → ValueError）。

    Returns:
        ``{'n_numbers': 抽取数字总数, 'n_traced': 可溯/聚合重算一致数,
        'n_contextual': 精确静态整句行上的数字数（固定声明通常无数字，故常为 0）,
        'mismatches': [{'value','unit','line_no','context'}, ...], 'passed':
        status='ok' 且 mismatches 为空, 'status': 'ok'|'unverifiable'}``——报告
        含失效聚合行而 events.jsonl 缺失/无 failure_level 事件、聚合重算溢出或
        聚合行无法解析时 status='unverifiable' 且 passed=False（不得假绿）。
        除精确静态整句外，所有数字（含 ``'>'`` 行/EMC 读数）一律回查数据文件
        （含 result.json），未命中即 mismatch；失效表/结论行的 median/min/max
        从事件同源重算比对。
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
    # 区分：后者可判定为与报告不符，前者只能 unverifiable）。超大 int 偶数条
    # 中位数求和转 float 可触发 OverflowError（R105 F9）——同样转 unverifiable，
    # 不让单条异常值使整次校验崩溃。
    aggregates: dict | None = None
    if failure_events:
        try:
            aggregates = recompute_failure_aggregates(
                _eligible_failure_entries(failure_events)
            )
        except (ValueError, OverflowError):
            aggregates = None
    freq_medians: dict = {}
    freq_median_unavailable = False
    try:
        freq_medians = _failure_freq_medians(failure_events)
    except (ValueError, OverflowError):
        # 超大 int 偶数条频点中位数同样可触发 OverflowError（F9）——记不可判定，
        # 报告含聚合行时整体 unverifiable（不崩溃）。
        freq_median_unavailable = True

    entries_by_line: dict[int, list[dict]] = {}
    for entry in entries:
        entries_by_line.setdefault(entry["line_no"], []).append(entry)

    n_traced = 0
    n_contextual = 0
    mismatches: list[dict] = []
    has_aggregate_lines = False
    unparseable_aggregate_line = False

    # 全行扫描（而非仅含抽取数字的行）：去单位/缺列等畸形聚合行可能没有
    # 「数字+单位」条目——仍须 fail-closed（R105 F4），不得静默忽略。
    for line_no, full_line in enumerate(lines, start=1):
        line_entries = list(entries_by_line.get(line_no, ()))
        stripped_line = full_line.strip()
        normalized_line = _normalize_for_detection(stripped_line)

        # ① 固定整句精确相等 → 静态（固定句本身无数字；有数字变体不命中）。
        if _is_static_footnote_line(stripped_line):
            n_contextual += len(line_entries)
            continue

        # ② 结构规则（R105 第四轮核心）：非静态 `>` 行只要含「数值+dB」或
        #    表格竖线，除 EMC/频谱读数行外一律按聚合行处理——不依赖任何标签
        #    关键词/不可见字符枚举，任何同义写法都在此 fail-closed。
        #    失效表表头/分隔行是结构性行（且不含数值+dB）→ 不按数据行处理。
        is_structural_table = (
            _TABLE_LINE_RE.match(normalized_line) is not None
            and _is_table_header_or_separator(normalized_line)
            and _HAS_DB_VALUE_RE.search(normalized_line) is None
        )
        is_readout_row = (
            _READOUT_ROW_SHAPE_RE.match(normalized_line) is not None
            and normalized_line.count("|") <= 3
        )
        is_emc_annotation = (
            _EMC_ANNOTATION_LINE_RE.match(normalized_line) is not None
        )
        has_fast_label = any(
            label in normalized_line for label in _AGGREGATE_FAST_LABELS
        ) or _AGGREGATE_FAST_ASCII_RE.search(normalized_line) is not None
        has_aggregate_semantics = (
            has_fast_label
            or "失效电平" in normalized_line
            or "中位数" in normalized_line
        )
        is_structural_aggregate = (
            normalized_line.startswith(">")
            and not is_structural_table
            and (
                has_aggregate_semantics
                or (
                    not is_readout_row
                    and not is_emc_annotation
                    and (
                        "|" in normalized_line
                        or _HAS_DB_VALUE_RE.search(normalized_line) is not None
                    )
                )
            )
        )
        if is_structural_aggregate:
            claims = _aggregate_claims(normalized_line)
            if claims:
                has_aggregate_lines = True
                for claim in claims:
                    if aggregates is not None:
                        expected = _claim_expected(
                            claim, aggregates, freq_medians
                        )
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
                    # 聚合值条目一律消费：unverifiable 时不虚构差异、也不误计
                    # traced；可判定时已计 traced/mismatch，避免重复计数。
                    _consume_claim_entry(line_entries, claim)
            else:
                # 非读数 `>` 行带 dB/竖线但无法按已知表/结论形态解析：
                # fail-closed——该行数字不走普通回查（哪怕 -20.0 等值恰在
                # events 中也不得据此通过），整次校验 unverifiable。
                has_aggregate_lines = True
                unparseable_aggregate_line = True
                continue

        # ③ 除精确静态整句与聚合重算外，所有数字一律普通回查数据文件
        #    （含 result.json）；未命中即 mismatch——无任何 contextual 兜底。
        for entry in line_entries:
            try:
                candidates = _candidate_strings(entry["value"])
            except ValueError:
                # 非有限报告数字（1e999 → inf 等）：显式 mismatch，不崩溃。
                mismatches.append(
                    {
                        "value": entry["value"],
                        "unit": entry["unit"],
                        "line_no": line_no,
                        "context": entry["context"],
                    }
                )
                continue
            if any(_token_in_blob(token, data_blob) for token in candidates):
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

    unverifiable = unparseable_aggregate_line or (
        has_aggregate_lines
        and (aggregates is None or freq_median_unavailable)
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
