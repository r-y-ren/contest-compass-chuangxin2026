"""仪表页"链路质量"卡片静态区块+实测链路数据聚合——重写规约详见 fn_docs/responsibility.md 域三十六功能块。

〔新增·演进轮⑫ 2026-11-15（R159）：档位-PER 关联呈现的页面层——R70
calibration_area 先例三件套（静态区块模块+serve_console instruments.html
追加挂载+mount_console_extensions 端点注册）；实测 PER 时间线+按
power_step 档位分段曲线；无实测数据如实空态不冒充。〕

产出口径（R159，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例）：

- 卡片区块：run_id 输入 → GET ``/api/link_quality?run_id=…`` → 实测 PER
  时间线（散点/折线，SVG 原生绘制）+ 按 power_step 档位分段的档位-PER
  聚合表（events 的 power_step 事件对齐聚合）；
- 档位-PER 双呈现（B90 处置②a，对抗 A1 收口：文档写曲线——实现不再是
  只有表）：档位卡内 SVG 档位-PER 曲线（横轴=档位序/step、纵轴=per_mean
  折线+逐点数值标注）与聚合表并存——信息等价双呈现，数据同源端点
  by_step 既有聚合零变，曲线绘制沿时间线 SVG 既有基建同款 innerHTML
  零外链口径；
- 空态如实：无实测数据（kpi.csv 无真串口源样本/文件缺失/run 不存在）
  → 固定文案「该运行无实测链路数据」上屏，不冒充、不报错；
- 零外链：仅同源相对路径 fetch（/api/link_quality），无任何 http(s)
  外部资源引用（R56 断网全可用口径）。

〔改造·演进轮⑭ 2026-11-26（R175、R177）：卡片侧两处——①逐档窗上界：末档
窗止于事件 ``ladder_stop`` 的时间戳（无则取 ``protocol_stop``；两者皆无→
沿文件末并标注 ``window_end=file_end``），停机后的 kpi 行不进任何窗，非
末档窗语义零变；②档位表右起增六列（可判帧数/帧数、发包数、丢包数、判据
窗 PER、置信区间、是否可比）——数字单一出处＝shared
``judge_cells_from_events``（新 run 逐键照抄 judge_window 事件；没有对应
格的窗沿既有聚合并给帧级区间），与报告表格同一套写法。〕

``collect_link_quality`` 为 /api/link_quality 端点的服务逻辑（请求期延迟
import 消费，R70 先例沿）：读 run 目录 kpi.csv 真串口源样本（link 列非
sim 判别，source 列=sim 的旧形状行剔除——不冒充）+events.jsonl power_step
档位 → 聚合 JSON；任何数据面缺失收敛为空态结构（200 不 500）。
"""
from __future__ import annotations

import csv
import json
import math
import os

from src.shared.judge_cells_from_events import judge_cells_from_events
from src.shared.wilson_interval import wilson_interval

__all__ = [
    "LINK_QUALITY_CARD_CLASS",
    "build_link_quality_area",
    "collect_link_quality",
]

#: 卡片元素 class（页区协作锚点；模板内字面引用与此常量同值——R70
#: CALIBRATION_CARD_CLASS 先例形态）。
LINK_QUALITY_CARD_CLASS = "link-quality-card"

#: 空态固定文案（端点 note 与模板上屏共用同一口径，不冒充）。
EMPTY_NOTE = "该运行无实测链路数据"


def _opt_float(value: object) -> "float | None":
    """CSV/JSON 单元格 → float；空/非法/非有限 → None（不虚构数值）。"""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _read_real_serial_samples(kpi_path: str) -> "list[dict]":
    """kpi.csv → 真串口源样本行（link 列非 sim 判别；source 列=sim 的旧形状
    行同样剔除——与 build_report._is_real_serial_row 同口径，不冒充）。

    样本形状 {'ts': float, 'per': float|None, 'link': str, 'retries': int|None}；
    ts/per/retries 不可解析 → None 如实（行保留 link 供来源展示）。
    """
    samples: list[dict] = []
    try:
        with open(kpi_path, newline="", encoding="utf-8") as handle:
            for record in csv.DictReader(handle):
                link = (record.get("link") or "").strip()
                source = (record.get("source") or "").strip()
                if not link or link.lower() == "sim":
                    continue  # sim 源样本剔除（真串口判别=link 列非 sim）
                if source and source.lower() == "sim":
                    continue  # 旧形状行（link 非 sim 名而 source=sim）按 source 归 sim
                retries = _opt_float(record.get("retries"))
                samples.append(
                    {
                        "ts": _opt_float(record.get("timestamp_ms")),
                        "per": _opt_float(record.get("per")),
                        "link": link,
                        "retries": (
                            int(retries)
                            if retries is not None and retries.is_integer()
                            else retries
                        ),
                    }
                )
    except OSError:
        return []
    return samples


def _read_events(events_path: str) -> "list[dict]":
    """events.jsonl → 事件字典列表（文件行序）。

    坏行/非 dict 跳过（不虚构）；文件缺失/不可读 → []。
    """
    events: list[dict] = []
    try:
        with open(events_path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                events.append(event)
    except OSError:
        return []
    return events


def _window_end_from_events(events: "list[dict]") -> dict:
    """事件列表 → 末档窗上界 ``{'ts': float|None, 'source': str}``（R175）。

    取文件里第一条 ts 可解析为有限数的 ``ladder_stop``；没有则取第一条
    ts 可解析的 ``protocol_stop``；两者都没有 → ``{'ts': None, 'source':
    'file_end'}``（末档沿文件末）。source ∈ {'ladder_stop', 'protocol_stop',
    'file_end'}——按文件行序取，不按 ts 排序（"第一条"即如此）。
    """
    for kind in ("ladder_stop", "protocol_stop"):
        for event in events:
            if not isinstance(event, dict) or event.get("type") != kind:
                continue
            ts = _opt_float(event.get("ts"))
            if ts is not None:
                return {"ts": ts, "source": kind}
    return {"ts": None, "source": "file_end"}


def _steps_from_events(events: "list[dict]") -> "list[dict]":
    """事件列表 → power_step 档位序列（按 ts 升序），每档带窗上界 window_end。

    档位形状 {'ts': float, 'target_db': float|None, 'step': int|None,
    'window_end': float|None}（step 优先取事件自带档序号——run_power_ladder
    记录口径；缺失回退升序位次）。window_end＝该档窗 [ts_i, window_end) 的
    上界（R175）：非末档＝下一档的 ts；末档＝:func:`_window_end_from_events`
    的 ts（None＝沿文件末）。非 power_step 事件不计。
    """
    steps: list[dict] = []
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "power_step":
            continue
        ts = _opt_float(event.get("ts"))
        if ts is None:
            continue
        step = event.get("step")
        if isinstance(step, bool) or not isinstance(step, int):
            step = None
        steps.append(
            {
                "ts": ts,
                "target_db": _opt_float(event.get("target_db")),
                "step": step,
            }
        )
    steps.sort(key=lambda item: item["ts"])
    for ordinal, item in enumerate(steps):
        if item["step"] is None:
            item["step"] = ordinal
    last_end = _window_end_from_events(events)["ts"]
    for index, item in enumerate(steps):
        item["window_end"] = (
            steps[index + 1]["ts"] if index + 1 < len(steps) else last_end
        )
    return steps


def _read_power_steps(events_path: str) -> "list[dict]":
    """events.jsonl → power_step 档位序列（按 ts 升序），每档带 window_end。

    档位形状见 :func:`_steps_from_events`（R175 起每档增一键 window_end：
    非末档＝下一档的 ts，末档＝ladder_stop／protocol_stop 的 ts，两者皆无
    为 None＝沿文件末）。坏行/非 dict 跳过（不虚构）。
    """
    return _steps_from_events(_read_events(events_path))


def _window_label(
    ts: float, bounds: "list[tuple[object, float, float]]"
) -> "tuple[bool, int | None]":
    """样本 ts → (是否命中, 档位窗**索引**)（[start, end) 半开窗）。

    B90 补审 I3：回窗索引而非标签——标签（step 值）在事件形状异常时撞值
    （step 重复/序数回退撞显式 step），按标签聚合会把两个窗的样本混合、再
    渲染出两行同均值的幻影重复行；按窗索引聚合=每窗各自如实分列。
    命中与"未命中"由 bool 承载（索引 0 是合法命中）。
    """
    for index, (_step_label, start, end) in enumerate(bounds):
        if start <= ts < end:
            return True, index
    return False, None


def _window_bound(item: dict, default: float) -> float:
    """末档字典的窗上界 → 有限数或 +inf。

    没有 window_end 键 → default（旧口径：末档 +inf）；有键而取值为 None／非法／
    非有限 → +inf（末档沿文件末）。
    """
    if "window_end" not in item:
        return default
    bound = _opt_float(item["window_end"])
    return math.inf if bound is None else bound


def _is_int(value: object) -> bool:
    """int 且非 bool（档标签与格的 level_index 的合格形态）。"""
    return isinstance(value, int) and not isinstance(value, bool)


def _cells_by_level(cells: "list[dict] | None") -> "dict[int, dict]":
    """judge_cells_from_events 的 cells → {level_index: 格}（窗↔格对应的查找表）。

    格的 level_index 之间有重复（一对多）时不猜：重复的档序号一律不进表。
    档序号只认非负 int（bool 拒——与 judge_cells_from_events 同口径）；
    非 dict 的项不计。
    """
    table: "dict[int, dict]" = {}
    duplicated: set[int] = set()
    for cell in cells or []:
        if not isinstance(cell, dict):
            continue
        level = cell.get("level_index")
        if not _is_int(level) or level < 0:
            continue
        if level in table:
            duplicated.add(level)
        else:
            table[level] = cell
    for level in duplicated:
        del table[level]
    return table


def _aggregate_by_step(
    samples: "list[dict]", steps: "list[dict]", *, cells: "list[dict] | None" = None
) -> "list[dict]":
    """样本按 power_step 档位窗对齐聚合，每行带逐档格数字（R175、R177）。

    窗（R175）：非末档窗 [ts_i, ts_{i+1}) 半开，语义零变（上界恒为下一档 ts，
    不读其 window_end）；末档窗止于末档窗上界——steps 末档字典的 window_end
    （ladder_stop／protocol_stop 的 ts；None＝沿文件末，即 +inf）。末档窗上界
    有限时同时是所有窗的上界：停机后的样本（ts ≥ 该上界）不进任何窗，含首档前
    基线窗（stop 早于某档 ts 的畸形形态照此处理，不特判不抛——该档窗自然为空
    或被截短）。steps 的档位字典没有 window_end 键时按旧口径（下一档 ts／末档
    +inf），既有调用方零影响。

    首档前样本归 step=None 基线窗（如实呈现不丢弃）；无档位事件且含实测
    样本时聚合为单条 step=None 窗（不截断）。n=窗内参与 PER 均值的样本数
    （per 缺失样本不计入均值与 n——两口径一致，不虚构）；ts 缺失样本不
    参与对位。
    B90 补审 I3：聚合按**窗身份**（bounds 索引）而非 step 标签——标签撞值
    （step 重复事件）时各窗如实分列（各自行 target_db/均值/n），不混合。

    逐档格（R177；``cells``＝shared judge_cells_from_events 的 cells，缺省
    None＝全部走存量口径）：窗↔格按档序号对应——窗的 step 标签（None＝基线
    窗，不对应任何格）等于格的 level_index；窗标签之间或格的 level_index
    之间有重复（一对多）时该窗不对应格（不猜）。每行＝既有四键
    step／target_db／per_mean／n（kpi 行口径不变）＋新增十键：

    - 对应到格（新 run）：n_frames／n_judged／n_sent／n_lost／per（＝格的
      per_mean）／wilson95／ci_basis／comparable／incomparable_reason 逐键
      照抄格（不重算不四舍五入），source="judge_window"；
    - 没有对应格（存量口径）：n_frames／n_sent／n_lost／comparable／
      incomparable_reason＝None，n_judged＝n，per＝per_mean，
      wilson95＝wilson_interval(per_mean×n, n)（帧级等效命中数；均值是
      [0, 1] 内的有限数才算——越界时区间如实留空、不抛，与报告侧同一判据），
      ci_basis="frames"，source="kpi_aggregate"。

    有格而没有 kpi 行的窗也出行（B102 批间门处置：kpi 行口径的均值与样本数
    如实写 None／0，新增十键照抄格——R177“不可比档写不可比”在卡片上不落空）；
    既没有格也没有 kpi 行的窗不出行（既有）。
    """
    if steps:
        # 末档窗上界：末档的 window_end（缺键＝旧口径的 +inf；None＝沿文件末）。它有限时
        # 同时是所有窗的上界；非末档窗上界仍是下一档 ts（语义零变，不读其 window_end）。
        last_end = _window_bound(steps[-1], math.inf)
        bounds: "list[tuple[object, float, float]]" = [
            (
                item["step"],
                item["ts"],
                min(
                    steps[index + 1]["ts"] if index + 1 < len(steps) else last_end,
                    last_end,
                ),
            )
            for index, item in enumerate(steps)
        ]
        step_items: "list[dict | None]" = list(steps)
        if any(
            sample["ts"] is not None and sample["ts"] < steps[0]["ts"]
            for sample in samples
        ):
            bounds.insert(0, (None, -math.inf, min(steps[0]["ts"], last_end)))
            step_items.insert(0, None)
    else:
        bounds = [(None, -math.inf, math.inf)]
        step_items = [None]

    per_by_window: "dict[int, list[float]]" = {}
    for sample in samples:
        ts = sample["ts"]
        per = sample["per"]
        if ts is None or per is None:
            continue
        matched, window = _window_label(ts, bounds)
        if not matched:
            continue
        per_by_window.setdefault(window, []).append(per)

    # 窗↔格按档序号对应：窗标签之间有重复（一对多）的窗不对应格（不猜）。
    label_counts: "dict[int, int]" = {}
    for label, _start, _end in bounds:
        if _is_int(label):
            label_counts[label] = label_counts.get(label, 0) + 1
    cell_by_level = _cells_by_level(cells)

    aggregated: list[dict] = []
    for index, (label, _start, _end) in enumerate(bounds):
        per_values = per_by_window.get(index)
        item = step_items[index] or {}
        cell = (
            cell_by_level.get(label)
            if _is_int(label) and label_counts.get(label) == 1
            else None
        )
        if per_values:
            per_mean = sum(per_values) / len(per_values)
            n = len(per_values)
        elif cell is not None:
            # 有格而没有 kpi 行的窗照样出行：kpi 行口径如实写 None／0，新增十键照抄格。
            per_mean = None
            n = 0
        else:
            continue  # 既没有格也没有 kpi 行的窗不出行（既有）
        if cell is not None:
            wilson95 = cell.get("wilson95")
            # 逐键照抄格；wilson95 另给一份（格与本行不共用可变对象）。
            extras = {
                "n_frames": cell.get("n_frames"),
                "n_judged": cell.get("n_judged"),
                "n_sent": cell.get("n_sent"),
                "n_lost": cell.get("n_lost"),
                "per": cell.get("per_mean"),
                "wilson95": (
                    list(wilson95) if isinstance(wilson95, list) else wilson95
                ),
                "ci_basis": cell.get("ci_basis"),
                "comparable": cell.get("comparable"),
                "incomparable_reason": cell.get("incomparable_reason"),
                "source": "judge_window",
            }
        else:
            # 帧级等效命中数 k＝per_mean×n；均值是 [0, 1] 内的有限数才算（B102 批间门
            # 处置：原对越界 per 夹到 [0, n]，与报告侧“越界留空”不一致——现同一判据），
            # 越界时区间如实留空、不抛。
            extras = {
                "n_frames": None,
                "n_judged": n,
                "n_sent": None,
                "n_lost": None,
                "per": per_mean,
                "wilson95": (
                    wilson_interval(per_mean * n, n)
                    if math.isfinite(per_mean) and 0 <= per_mean <= 1
                    else [None, None]
                ),
                "ci_basis": "frames",
                "comparable": None,
                "incomparable_reason": None,
                "source": "kpi_aggregate",
            }
        aggregated.append(
            {
                "step": label,
                "target_db": item.get("target_db"),
                "per_mean": per_mean,
                "n": n,
                **extras,
            }
        )
    return aggregated


def collect_link_quality(run_dir: str) -> dict:
    """实测链路数据聚合（/api/link_quality 服务逻辑，只读不写）。

    Args:
        run_dir: 运行目录（kpi.csv 真串口源样本+events.jsonl power_step 档位
            读回源；不存在/文件缺失 → 空态结构，不抛）。

    Returns:
        ``{'run_id': 目录名, 'samples': [{'ts','per','link','retries'}, ...]
        （真串口源样本，kpi 行序）, 'steps': [{'ts','target_db','step',
        'window_end'}, ...]（power_step 档位升序；window_end＝该档窗上界，
        末档为 None＝沿文件末）, 'by_step': [{'step','target_db','per_mean',
        'n', 'n_frames', 'n_judged', 'n_sent', 'n_lost', 'per', 'wilson95',
        'ci_basis', 'comparable', 'incomparable_reason', 'source'}, ...]
        （档位窗对齐聚合，见 _aggregate_by_step）, 'note': 口径注记,
        'window_end': {'ts': float|None, 'source': 'ladder_stop'|
        'protocol_stop'|'file_end'}}（末档窗上界——R175；**仅有实测样本时给出**）``
        ——无实测数据 → 与改前逐字相同的五键（samples/by_step 空、
        note=:data:`EMPTY_NOTE` 固定文案、不带 window_end 键——不冒充）；任何
        数据面缺失收敛为空态，不虚构不抛出。

    note 末尾追加末档窗上界说明（有档位事件时才有末档窗可言）：有 stop →
    "；末档窗上界＝ladder_stop（停机后的 kpi 行不计入）"（来源是
    protocol_stop 时照换）；无 stop 且有档位 → "；window_end=file_end（无
    ladder_stop／protocol_stop 事件，末档沿文件末）"；无档位事件 → 不追加，
    且 window_end 固定为 file_end（不看有没有 stop 事件——没有档位就没有
    末档窗，不截断）。
    """
    run_dir = os.fspath(run_dir)
    run_id = os.path.basename(os.path.normpath(run_dir))
    samples: list[dict] = []
    steps: list[dict] = []
    events: list[dict] = []
    if os.path.isdir(run_dir):
        samples = _read_real_serial_samples(os.path.join(run_dir, "kpi.csv"))
        events_path = os.path.join(run_dir, "events.jsonl")
        # 档位经 _read_power_steps 取（它读一遍 events.jsonl）；末档窗上界与逐档格
        # 所需的事件列表另读一遍——文件小，两次读取代价可忽略。
        steps = _read_power_steps(events_path)
        events = _read_events(events_path)

    by_step: list[dict] = []
    note = EMPTY_NOTE
    window_end: dict = {"ts": None, "source": "file_end"}
    if samples:
        by_step = _aggregate_by_step(
            samples, steps, cells=judge_cells_from_events(events)["cells"]
        )
        links = "、".join(sorted({sample["link"] for sample in samples}))
        # 没有档位就没有末档窗可言：window_end 固定 file_end（不看有没有 stop 事件）。
        window_end = _window_end_from_events(events if steps else [])
        if steps:
            note = (
                f"实测样本 {len(samples)} 条（link={links}），"
                f"power_step 档位 {len(steps)} 档对齐"
            )
            # 末档窗上界说明（卡片档位表下方同一句上屏——文本单一出处）。
            if window_end["source"] == "file_end":
                note += "；window_end=file_end（无 ladder_stop／protocol_stop 事件，末档沿文件末）"
            else:
                note += f"；末档窗上界＝{window_end['source']}（停机后的 kpi 行不计入）"
        else:
            note = f"实测样本 {len(samples)} 条（link={links}）；无 power_step 档位事件（未做档位对齐）"
    result = {
        "run_id": run_id,
        "samples": samples,
        "steps": steps,
        "by_step": by_step,
        "note": note,
    }
    if not samples:
        # 空态：与改前逐字相同——既有五键、不带顶层 window_end 键，档位字典也
        # 不带 window_end（_read_power_steps 给每档加了该键；空态下撤掉）。
        for item in steps:
            item.pop("window_end", None)
        return result
    result["window_end"] = window_end
    return result


def build_link_quality_area() -> str:
    """仪表页链路质量卡片 HTML 区块（静态模板）。

    输入: 无 / 输出: str（含 section 锚点+内联 style/script 的区块模板，
    原生 fetch /api/link_quality——不依赖页面 Vue 实例）/ 错误: 无（纯模板）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="link-quality-area" aria-label="链路质量（实测 PER 时间线与档位-PER 曲线）">
<style>
#link-quality-area { display: none !important; }
#link-quality-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#link-quality-area .lqa-status { color: #64748b; font-size: 13px; margin: 4px 0 10px; overflow-wrap: anywhere; }
#link-quality-area .lqa-error { color: #b91c1c; font-size: 13px; margin: 4px 0 10px; font-weight: 600; overflow-wrap: anywhere; }
#link-quality-area .lqa-controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 0 12px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#link-quality-area input[type="text"] { flex: 1 1 220px; max-width: 340px; padding: 5px 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; }
#link-quality-area button { padding: 6px 16px; border: none; border-radius: 6px; background: #0f2a4a; color: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
#link-quality-area .link-quality-card { border: 1px solid #dce4f0; border-radius: 8px; padding: 12px 14px; background: #fcfdff; font-size: 13px; margin-top: 12px; overflow-x: auto; }
#link-quality-area .link-quality-card h3 { margin: 0 0 8px; font-size: 14px; color: #0f2a4a; }
#link-quality-area table { border-collapse: collapse; margin: 6px 0; width: 100%; }
#link-quality-area th, #link-quality-area td { border: 1px solid #e2e8f0; padding: 5px 8px; font-size: 12px; white-space: nowrap; }
#link-quality-area th { background: #f8fafc; color: #0f2a4a; font-weight: 700; }
#link-quality-area #lqa-timeline-card,
#link-quality-area #lqa-step-card > h3,
#link-quality-area #lqa-step-card > .lqa-caption,
#link-quality-area svg.lqa-timeline,
#link-quality-area svg.lqa-step-curve {
  display: none;
}
#link-quality-area svg.lqa-timeline,
#link-quality-area svg.lqa-step-curve {
  width: 100%;
  height: 240px;
  max-height: 240px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
#link-quality-area svg.lqa-step-curve { margin: 2px 0 12px; }
#link-quality-area svg text { font-family: "Noto Sans CJK SC", "Microsoft YaHei", system-ui, sans-serif; }
#link-quality-area .lqa-caption { color: #475569; font-size: 13px; line-height: 1.5; margin: 0 0 8px; }
#link-quality-area .lqa-window-end { color: #64748b; font-size: 12px; margin: 6px 0 0; }
#link-quality-area #lqa-report { margin-top: 4px; counter-reset: rpt; }
#link-quality-area #lqa-report h1 { font-size: 18px; color: #0f2a4a; margin: 0 0 10px; }
#link-quality-area #lqa-report .rpt-nav { position: sticky; top: 0; z-index: 3; display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 12px; padding: 8px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#link-quality-area #lqa-report .rpt-nav a { display: inline-block; padding: 3px 10px; border-radius: 999px; background: #fff; border: 1px solid #cbd5e1; color: #0f2a4a; text-decoration: none; font-size: 12.5px; font-weight: 600; }
#link-quality-area #lqa-report .rpt-section { scroll-margin-top: 56px; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; margin: 0 0 12px; background: #fff; counter-increment: rpt; }
#link-quality-area #lqa-report .rpt-section > h2 { font-size: 15px; margin: 0 0 10px; padding-bottom: 6px; border-bottom: 1px solid #e2e8f0; }
#link-quality-area #lqa-report .rpt-section > h2::before { content: counter(rpt) ". "; color: #0d9488; font-variant-numeric: tabular-nums; }
#link-quality-area #lqa-report p,
#link-quality-area #lqa-report li,
#link-quality-area #lqa-report blockquote { overflow-wrap: anywhere; line-height: 1.55; font-size: 13px; }
#link-quality-area #lqa-report .rpt-charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; align-items: start; margin: 4px 0 8px; }
#link-quality-area #lqa-report .rpt-charts figure { margin: 0; }
#link-quality-area #lqa-report .rpt-charts img { display: block; width: 100%; height: auto; max-height: none; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; }
#link-quality-area #lqa-report .rpt-charts figcaption { margin-top: 4px; color: #475569; font-size: 12.5px; }
#link-quality-area #lqa-report .rpt-scroll { overflow-x: auto; max-width: 100%; margin: 8px 0; }
#link-quality-area #lqa-report .rpt-scroll > blockquote { width: max-content; min-width: 100%; box-sizing: border-box; }
#link-quality-area #lqa-report table { border-collapse: collapse; margin: 0; width: max-content; min-width: 100%; }
#link-quality-area #lqa-report th,
#link-quality-area #lqa-report td { white-space: nowrap; }
#link-quality-area #lqa-report blockquote { margin: 8px 0; padding: 8px 12px; border-left: 4px solid #0d9488; background: #f8fafc; color: #334155; }
#link-quality-area #lqa-report .rpt-long { margin: 8px 0; border: 1px dashed #cbd5e1; border-radius: 8px; padding: 8px 10px; background: #f8fafc; }
#link-quality-area #lqa-report .rpt-long summary { cursor: pointer; color: #0f2a4a; font-weight: 600; }
#link-quality-area #lqa-report ul { display: block; list-style: disc; padding-left: 1.2em; }
</style>
<h2>实测链路质量分析（PER 时间线与阶梯档位聚合）</h2>
<p class="lqa-status" id="lqa-status">输入实测运行目录名（run_id）查看真串口 PER 时间线、档位窗聚合与区间估计。</p>
<div class="lqa-controls">
  <input type="text" id="lqa-run-id" placeholder="运行标识 run_id，如 20261127-014858" aria-label="运行标识">
  <button type="button" id="lqa-load-btn">查询实测曲线</button>
</div>
<div id="lqa-body">
  <div id="lqa-report" hidden></div>
  <div class="link-quality-card" id="lqa-timeline-card" hidden>
    <h3>实测 PER 时间线（真串口源样本，散点/折线）</h3>
    <p class="lqa-caption">每个点是一条真串口采样。纵轴是丢包率，0 是没丢，1 是全丢。横轴是采样时间。悬停可看原始数值。</p>
    <svg class="lqa-timeline" id="lqa-timeline-svg" viewBox="0 0 960 240" preserveAspectRatio="xMidYMid meet" role="img" aria-label="实测丢包率随时间变化"></svg>
  </div>
  <div class="link-quality-card" id="lqa-step-card" hidden>
    <h3>档位-PER 曲线/表（按 power_step 档位窗对齐聚合）</h3>
    <p class="lqa-caption">上面是曲线，下面是同一份档位汇总表。横轴是档位顺序，纵轴是该档丢包率均值。</p>
    <svg class="lqa-step-curve" id="lqa-step-svg" viewBox="0 0 960 240" preserveAspectRatio="xMidYMid meet" role="img" aria-label="各档位丢包率均值"></svg>
    <table id="lqa-step-table"></table>
    <p class="lqa-window-end" id="lqa-window-end" hidden></p>
  </div>
</div>
<script>
(function () {
  var pageMain = document.getElementById('page-instruments');
  if (pageMain && !document.getElementById('inst-view-bar')) {
    var groups = {
      all: ['calibration-walkthrough-area', 'sitl-bridge-area', 'rl-policy-area', 'rff-pipeline-area'],
      walkthrough: ['calibration-walkthrough-area'],
      phase2: ['sitl-bridge-area', 'rl-policy-area', 'rff-pipeline-area']
    };
    groups.all.forEach(function (id) {
      var node = document.getElementById(id);
      if (node && node.parentNode !== pageMain) { pageMain.appendChild(node); }
    });
    var bar = document.createElement('div');
    bar.id = 'inst-view-bar';
    bar.className = 'rf-view-bar';
    var tabs = [
      ['all', '完整视图'],
      ['walkthrough', '模拟'],
      ['phase2', '拓展功能']
    ];
    var showGroup = function (key) {
      var allow = groups[key] || groups.all;
      Array.prototype.forEach.call(bar.querySelectorAll('.rf-view-pill'), function (b) {
        b.classList.toggle('active', b.getAttribute('data-view') === key);
      });
      groups.all.forEach(function (id) {
        var sec = document.getElementById(id);
        if (sec) { sec.hidden = allow.indexOf(id) < 0; }
      });
    };
    tabs.forEach(function (pair) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'rf-view-pill';
      btn.setAttribute('data-view', pair[0]);
      btn.textContent = pair[1];
      btn.addEventListener('click', function () { showGroup(pair[0]); });
      bar.appendChild(btn);
    });
    pageMain.parentNode.insertBefore(bar, pageMain);
    var initial = 'all';
    try {
      var asked = new URLSearchParams(window.location.search).get('view');
      if (asked && groups[asked]) { initial = asked; }
    } catch (err) { initial = 'all'; }
    showGroup(initial);
  }
  var statusLine = document.getElementById('lqa-status');
  var runInput = document.getElementById('lqa-run-id');
  var loadBtn = document.getElementById('lqa-load-btn');
  var timelineCard = document.getElementById('lqa-timeline-card');
  var timelineSvg = document.getElementById('lqa-timeline-svg');
  var stepCard = document.getElementById('lqa-step-card');
  var stepSvg = document.getElementById('lqa-step-svg');
  var stepTable = document.getElementById('lqa-step-table');
  var windowEndLine = document.getElementById('lqa-window-end');
  if (!statusLine || !loadBtn) { return; }
  var say = function (text, isError) {
    statusLine.textContent = text;
    statusLine.className = isError ? 'lqa-error' : 'lqa-status';
  };
  var fmt = function (value) {
    return (typeof value === 'number' && isFinite(value)) ? String(value) : '—';
  };
  var esc = function (text) {
    return String(text).replace(/[<>&"']/g, function (ch) {
      return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  };
  var isNum = function (value) {
    return typeof value === 'number' && isFinite(value);
  };
  var fmt4 = function (value) {
    return isNum(value) ? value.toFixed(4) : '—';
  };
  var ciText = function (row) {
    // 置信区间单元格（R177，与报告表格同一套写法）：下限四位小数＋en dash＋上限
    // 四位小数；任一端缺 → 占位符。帧级区间（ci_basis=frames——存量口径，或事件
    // 自身标帧级）后面加（帧级），与报告侧同按 ci_basis 判。
    var ci = row.wilson95;
    if (!ci || !isNum(ci[0]) || !isNum(ci[1])) { return '—'; }
    return fmt4(ci[0]) + '–' + fmt4(ci[1]) + (row.ci_basis === 'frames' ? '（帧级）' : '');
  };
  var cellExtras = function (row) {
    // 新增五列（可判帧数/帧数、发包数、丢包数、判据窗 PER、置信区间）的单元格文本
    // （R177）。不可比档一律写“不可比”、不出数字——数据层原值仍带在 JSON 里，只是
    // 不上屏；是否可比列另由 comparableText 出文本。
    if (row.comparable === false) {
      return ['不可比', '不可比', '不可比', '不可比', '不可比'];
    }
    var judged = (isNum(row.n_judged) && isNum(row.n_frames))
      ? String(row.n_judged) + '/' + String(row.n_frames)
      : '—';
    return [judged, fmt(row.n_sent), fmt(row.n_lost), fmt4(row.per), ciText(row)];
  };
  var comparableText = function (row) {
    // 是否可比单元格：可比 / 不可比（原因码）——原因码缺时只写“不可比”；其余占位符。
    if (row.comparable === true) { return '可比'; }
    if (row.comparable === false) {
      return row.incomparable_reason ? '不可比（' + row.incomparable_reason + '）' : '不可比';
    }
    return '—';
  };
  var CHART_H = 240, CHART_L = 72, CHART_R = 28, CHART_T = 28, CHART_B = 52;
  var chartBox = function (node) {
    var cssW = node && node.getBoundingClientRect ? node.getBoundingClientRect().width : 0;
    var width = Math.max(640, Math.round(cssW || 960));
    if (node) {
      node.setAttribute('viewBox', '0 0 ' + width + ' ' + CHART_H);
      node.setAttribute('preserveAspectRatio', 'xMidYMid meet');
      node.textContent = '';
    }
    return {
      W: width, H: CHART_H, L: CHART_L, R: CHART_R, T: CHART_T, B: CHART_B,
      plotW: width - CHART_L - CHART_R,
      plotH: CHART_H - CHART_T - CHART_B
    };
  };
  var yOf = function (per, box) {
    var clamped = Math.max(0, Math.min(1, per));
    return box.T + (1 - clamped) * box.plotH;
  };
  var shortPer = function (value) {
    if (typeof value !== 'number' || !isFinite(value)) { return '—'; }
    var abs = Math.abs(value);
    if (abs !== 0 && abs < 0.001) { return value.toExponential(1); }
    return value.toFixed(2);
  };
  var clockOf = function (t) {
    var d = new Date(t);
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  };
  var axisFrame = function (node, yName, xName) {
    var box = chartBox(node);
    var parts = [];
    parts.push('<rect x="' + box.L + '" y="' + box.T + '" width="' + box.plotW + '" height="' + box.plotH + '" fill="#ffffff" stroke="#cbd5e1" stroke-width="1" />');
    [0, 0.25, 0.5, 0.75, 1].forEach(function (tick) {
      var y = yOf(tick, box);
      parts.push('<line x1="' + box.L + '" y1="' + y.toFixed(1) + '" x2="' + (box.L + box.plotW) + '" y2="' + y.toFixed(1) + '" stroke="#e2e8f0" stroke-width="1" />');
      parts.push('<text x="' + (box.L - 10) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" fill="#334155" font-size="13">' + shortPer(tick) + '</text>');
    });
    parts.push('<text x="' + box.L + '" y="18" fill="#0f2a4a" font-size="13" font-weight="700">' + esc(yName) + '</text>');
    parts.push('<text x="' + (box.L + box.plotW / 2).toFixed(1) + '" y="' + (box.H - 10) + '" text-anchor="middle" fill="#334155" font-size="13">' + esc(xName) + '</text>');
    return { box: box, markup: parts.join('') };
  };
  var drawTimeline = function (samples) {
    if (!timelineSvg) { return; }
    var pts = samples.filter(function (s) { return typeof s.ts === 'number' && typeof s.per === 'number'; });
    if (!pts.length) {
      var empty = axisFrame(timelineSvg, '丢包率', '时间');
      timelineSvg.innerHTML = empty.markup +
        '<text x="' + (empty.box.W / 2).toFixed(1) + '" y="124" text-anchor="middle" fill="#64748b" font-size="14">没有可绘制的丢包率采样</text>';
      return;
    }
    pts.sort(function (a, b) { return a.ts - b.ts; });
    var xs = pts.map(function (p) { return p.ts; });
    var minX = Math.min.apply(null, xs), maxX = Math.max.apply(null, xs);
    var spanX = (maxX - minX) || 1;
    var xTitle = '时间（毫秒）';
    var fmtX = function (t) { return String(Math.round(t)); };
    if (maxX >= 1e11) {
      xTitle = '时刻';
      fmtX = clockOf;
    } else if (Math.abs(maxX) >= 1000 || Math.abs(minX) >= 1000) {
      xTitle = '时间（秒）';
      fmtX = function (t) {
        var sec = t / 1000;
        return (Math.abs(sec) >= 100 ? sec.toFixed(0) : sec.toFixed(1)) + 's';
      };
    }
    var frame = axisFrame(timelineSvg, '丢包率', xTitle);
    var box = frame.box;
    var inset = 16;
    var toX = function (t) { return box.L + inset + ((t - minX) / spanX) * (box.plotW - 2 * inset); };
    var tickVals = minX === maxX ? [minX] : [0, 1, 2, 3, 4].map(function (i) { return minX + spanX * i / 4; });
    var markup = frame.markup;
    tickVals.forEach(function (t) {
      var x = toX(t);
      markup += '<line x1="' + x.toFixed(1) + '" y1="' + box.T + '" x2="' + x.toFixed(1) + '" y2="' + (box.T + box.plotH) + '" stroke="#eef2f7" stroke-width="1" />';
      markup += '<text x="' + x.toFixed(1) + '" y="' + (box.T + box.plotH + 18) + '" text-anchor="middle" fill="#334155" font-size="12">' + esc(fmtX(t)) + '</text>';
    });
    markup += '<polyline fill="none" stroke="#1d4ed8" stroke-width="2.25" stroke-linejoin="round" stroke-linecap="round" points="' +
      pts.map(function (p) { return toX(p.ts).toFixed(1) + ',' + yOf(p.per, box).toFixed(1); }).join(' ') + '" />';
    pts.forEach(function (p) {
      markup += '<circle cx="' + toX(p.ts).toFixed(1) + '" cy="' + yOf(p.per, box).toFixed(1) +
        '" r="4.5" fill="#0f766e" stroke="#ffffff" stroke-width="1.5"><title>ts=' + esc(p.ts) + ' per=' + esc(p.per) + ' link=' + esc(p.link) + '</title></circle>';
    });
    timelineSvg.innerHTML = markup;  // SVG 元素 innerHTML 同源解析（零外链、无命名空间字面量）
  };
  var drawStepCurve = function (byStep) {
    // 档位-PER 曲线（B90 处置②a）：横轴=档位序（by_step 行序）、纵轴=per_mean
    // 折线+逐点标注（per_mean 数值+step 档签+title 悬停明细）；与下方案位表
    // 信息等价双呈现——数据同源端点 by_step 既有聚合（零变），空 by_step 不画。
    if (!stepSvg) { return; }
    var pts = byStep.filter(function (r) {
      return r && typeof r.per_mean === 'number' && isFinite(r.per_mean);
    });
    if (!pts.length) {
      var empty = axisFrame(stepSvg, '丢包率均值', '档位');
      stepSvg.innerHTML = empty.markup +
        '<text x="' + (empty.box.W / 2).toFixed(1) + '" y="124" text-anchor="middle" fill="#64748b" font-size="14">没有可绘制的档位均值</text>';
      return;
    }
    var frame = axisFrame(stepSvg, '丢包率均值', '档位顺序');
    var box = frame.box;
    var spanX = (pts.length - 1) || 1;
    var inset = 20;
    var toX = function (i) {
      return pts.length === 1 ? box.L + box.plotW / 2 : box.L + inset + (i / spanX) * (box.plotW - 2 * inset);
    };
    var markup = frame.markup;
    if (pts.length > 1) {
      markup += '<polyline fill="none" stroke="#1d4ed8" stroke-width="2.25" stroke-linejoin="round" stroke-linecap="round" points="' +
        pts.map(function (p, i) { return toX(i).toFixed(1) + ',' + yOf(p.per_mean, box).toFixed(1); }).join(' ') + '" />';
    }
    var stride = pts.length > 10 ? Math.ceil(pts.length / 8) : 1;
    pts.forEach(function (p, i) {
      var x = toX(i), y = yOf(p.per_mean, box);
      markup += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="5" fill="#0f766e" stroke="#ffffff" stroke-width="1.5"><title>step=' +
        esc(p.step) + ' per_mean=' + esc(p.per_mean) + ' n=' + esc(p.n) + ' target_db=' + esc(p.target_db) + '</title></circle>';
      if (i % stride !== 0 && i !== pts.length - 1) { return; }
      markup += '<text x="' + x.toFixed(1) + '" y="' + (box.T + box.plotH + 18) + '" text-anchor="middle" fill="#334155" font-size="12">档 ' +
        esc(p.step) + '</text>';
      if (pts.length > 8) { return; }
      var labelY = y < box.T + 16 ? y + 16 : y - 10;
      markup += '<text x="' + x.toFixed(1) + '" y="' + labelY.toFixed(1) + '" text-anchor="middle" fill="#0f766e" font-size="12" font-weight="700">' +
        esc(shortPer(p.per_mean)) + '</text>';
    });
    stepSvg.innerHTML = markup;  // 与时间线同款 innerHTML 同源解析（零外链）
  };
  var renderStepTable = function (byStep) {
    if (!stepTable) { return; }
    stepTable.textContent = '';
    var head = document.createElement('tr');
    // 左起四列既有表头与单元格文本逐字不变；右起六列（R177）按 cellExtras／
    // comparableText 出文本，与报告表格同一套写法。
    ['档位 step', 'target_db (dBm)', '实测 PER 均值', '样本量 n'].concat([
      '可判帧数/帧数', '发包数', '丢包数', '判据窗 PER', '置信区间', '是否可比'
    ]).forEach(function (name) {
      var th = document.createElement('th'); th.textContent = name; head.appendChild(th);
    });
    stepTable.appendChild(head);
    byStep.forEach(function (row) {
      var tr = document.createElement('tr');
      [String(row.step), fmt(row.target_db), fmt(row.per_mean), String(row.n)].concat(
        cellExtras(row), [comparableText(row)]
      ).forEach(function (cell) {
        var td = document.createElement('td'); td.textContent = cell; tr.appendChild(td);
      });
      stepTable.appendChild(tr);
    });
  };
  var renderWindowEnd = function (note) {
    // 表格下方一行：末档窗上界说明（R175）——取 note 末尾追加的那一句（文本与端点
    // note 单一出处；空态／无档位事件时 note 没有这一句 → 不上屏，不虚构）。
    if (!windowEndLine) { return; }
    var at = typeof note === 'string' ? note.indexOf('；') : -1;
    var tail = at >= 0 ? note.slice(at + 1) : '';
    var isEndNote = tail.indexOf('末档窗上界＝') === 0 || tail.indexOf('window_end=file_end') === 0;
    windowEndLine.textContent = isEndNote ? tail : '';
    windowEndLine.hidden = !isEndNote;
  };
  var reportHost = document.getElementById('lqa-report');
  var organizeReport = function (box) {
    // 与报告详情页同一套阅读序：摘掉报告文档里的整页样式，按 h2 收成章节。
    // 过长原文折进可展开块，文字仍留在页内。
    if (!box) { return 0; }
    Array.prototype.forEach.call(box.querySelectorAll('style, title, meta, link, script'), function (node) {
      if (node.parentNode) { node.parentNode.removeChild(node); }
    });
    var nodes = Array.prototype.filter.call(box.childNodes, function (node) {
      return node.nodeType === 1;
    });
    var preamble = [];
    var titleNode = null;
    var sections = [];
    var current = null;
    nodes.forEach(function (node) {
      if (node.tagName === 'H1') { titleNode = node; current = null; return; }
      if (node.tagName === 'H2') {
        current = { heading: node, nodes: [] };
        sections.push(current);
        return;
      }
      if (current) { current.nodes.push(node); }
      else { preamble.push(node); }
    });
    if (!sections.length) { return 0; }
    var frag = document.createDocumentFragment();
    preamble.forEach(function (node) { frag.appendChild(node); });
    if (titleNode) { frag.appendChild(titleNode); }
    var nav = document.createElement('nav');
    nav.className = 'rpt-nav';
    nav.setAttribute('aria-label', '报告章节');
    sections.forEach(function (sec, index) {
      sec.id = 'lqa-rpt-sec-' + index;
      var link = document.createElement('a');
      link.href = '#' + sec.id;
      link.textContent = (index + 1) + '. ' + (sec.heading.textContent || ('章节 ' + (index + 1)));
      nav.appendChild(link);
    });
    frag.appendChild(nav);
    var onlyImage = function (node) {
      if (!node || node.tagName !== 'P') { return null; }
      var found = null;
      for (var i = 0; i < node.childNodes.length; i++) {
        var child = node.childNodes[i];
        if (child.nodeType === 3 && !(child.textContent || '').trim()) { continue; }
        if (child.nodeType === 1 && child.tagName === 'IMG' && !found) { found = child; continue; }
        return null;
      }
      return found;
    };
    var foldLong = function (node) {
      var details = document.createElement('details');
      details.className = 'rpt-long';
      var summary = document.createElement('summary');
      var text = (node.textContent || '').replace(/\s+/g, ' ').trim();
      summary.textContent = text.slice(0, 64) + '…（全文 ' + text.length + ' 字，点击展开，原文不删）';
      details.appendChild(summary);
      details.appendChild(node);
      return details;
    };
    var pipeTable = function (node) {
      // 报告里有的对照表分隔行列数对不齐，markdown 没把它画成表格，原文是一整段竖线。
      // 这里按同一套单元格文本排成表，不改原文数字。
      if (!node || node.tagName !== 'P') { return null; }
      var lines = (node.textContent || '').split(/\n/).map(function (line) {
        return line.trim();
      }).filter(Boolean);
      if (lines.length < 2 || lines[0].charAt(0) !== '|') { return null; }
      var isSep = function (line) {
        return line.indexOf('-') >= 0 && /^[\s|:-]+$/.test(line);
      };
      var dataLines = lines.filter(function (line) {
        return line.charAt(0) === '|' && !isSep(line);
      });
      if (dataLines.length < 2) { return null; }
      var cellsOf = function (line) {
        var parts = line.split('|');
        if (parts.length && !parts[0].trim()) { parts.shift(); }
        if (parts.length && !parts[parts.length - 1].trim()) { parts.pop(); }
        return parts.map(function (cell) { return cell.trim(); });
      };
      var table = document.createElement('table');
      var head = document.createElement('tr');
      cellsOf(dataLines[0]).forEach(function (cell) {
        var th = document.createElement('th');
        th.textContent = cell;
        head.appendChild(th);
      });
      table.appendChild(head);
      dataLines.slice(1).forEach(function (line) {
        var tr = document.createElement('tr');
        cellsOf(line).forEach(function (cell) {
          var td = document.createElement('td');
          td.textContent = cell;
          tr.appendChild(td);
        });
        table.appendChild(tr);
      });
      return table;
    };
    sections.forEach(function (sec) {
      var article = document.createElement('article');
      article.className = 'rpt-section';
      article.id = sec.id;
      article.appendChild(sec.heading);
      var charts = null;
      var flushCharts = function () {
        if (charts) { article.appendChild(charts); charts = null; }
      };
      var addChart = function (img) {
        if (!charts) {
          charts = document.createElement('div');
          charts.className = 'rpt-charts';
        }
        var fig = document.createElement('figure');
        var cap = document.createElement('figcaption');
        cap.textContent = img.getAttribute('alt') || '曲线图';
        fig.appendChild(img);
        fig.appendChild(cap);
        charts.appendChild(fig);
      };
      sec.nodes.forEach(function (node) {
        if (node.tagName === 'IMG') { addChart(node); return; }
        if (node.tagName === 'P' && node.querySelector && node.querySelector('img')) {
          Array.prototype.forEach.call(node.querySelectorAll('img'), addChart);
          var leftover = (node.textContent || '').replace(/\s+/g, ' ').trim();
          flushCharts();
          if (leftover) {
            var note = document.createElement('p');
            note.textContent = leftover;
            article.appendChild(note);
          }
          return;
        }
        var innerImg = onlyImage(node);
        if (innerImg) { addChart(innerImg); return; }
        flushCharts();
        var hasTable = node.tagName === 'TABLE' || (node.querySelector && node.querySelector('table'));
        if (hasTable) {
          var wrap = document.createElement('div');
          wrap.className = 'rpt-scroll';
          wrap.appendChild(node);
          article.appendChild(wrap);
          return;
        }
        var built = pipeTable(node);
        if (built) {
          var pipeWrap = document.createElement('div');
          pipeWrap.className = 'rpt-scroll';
          pipeWrap.appendChild(built);
          article.appendChild(pipeWrap);
          return;
        }
        var textLen = (node.textContent || '').length;
        var foldable = node.tagName === 'P' || node.tagName === 'UL' || node.tagName === 'OL' || node.tagName === 'BLOCKQUOTE';
        if (foldable && textLen > 360 && !(node.querySelector && node.querySelector('img'))) {
          article.appendChild(foldLong(node));
          return;
        }
        article.appendChild(node);
      });
      flushCharts();
      frag.appendChild(article);
    });
    while (box.firstChild) { box.removeChild(box.firstChild); }
    box.appendChild(frag);
    return sections.length;
  };
  var parkCharts = function () {
    var body = document.getElementById('lqa-body');
    if (!body) { return; }
    if (timelineCard && timelineCard.parentNode !== body) { body.appendChild(timelineCard); }
    if (stepCard && stepCard.parentNode !== body) { body.appendChild(stepCard); }
  };
  var reportSettled = false;
  var measuredTablePresent = function () {
    // 报告「实测链路」节里的对照表与聚合表是同一份档位数据。有报告表就只留那一张。
    if (!reportHost || reportHost.hidden) { return false; }
    var articles = reportHost.querySelectorAll('article.rpt-section');
    for (var i = 0; i < articles.length; i++) {
      var heading = articles[i].querySelector('h2');
      if (!heading || heading.textContent.indexOf('实测链路') < 0) { continue; }
      var tables = articles[i].querySelectorAll('table');
      for (var t = 0; t < tables.length; t++) {
        if (tables[t] !== stepTable) { return true; }
      }
    }
    return false;
  };
  var placeMeasuredCharts = function () {
    if (timelineCard) { timelineCard.hidden = true; }
    if (!stepCard) { return; }
    stepCard.hidden = !reportSettled || measuredTablePresent();
  };
  var reportToken = 0;
  var loadReport = function (runId) {
    if (!reportHost) { return; }
    var token = ++reportToken;
    reportSettled = false;
    parkCharts();
    reportHost.hidden = true;
    reportHost.textContent = '';
    if (timelineCard) { timelineCard.hidden = true; }
    if (stepCard) { stepCard.hidden = true; }
    fetch('/api/runs/' + encodeURIComponent(runId) + '/report').then(function (resp) {
      if (token !== reportToken) { return null; }
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.text();
    }).then(function (htmlText) {
      if (token !== reportToken || htmlText === null) { return; }
      reportHost.innerHTML = htmlText;
      organizeReport(reportHost);
      reportHost.hidden = false;
      reportSettled = true;
      placeMeasuredCharts();
    }).catch(function () {
      if (token !== reportToken) { return; }
      reportHost.textContent = '';
      reportHost.hidden = true;
      reportSettled = true;
      parkCharts();
      placeMeasuredCharts();
    });
  };
  var load = function () {
    var runId = runInput && runInput.value ? String(runInput.value).trim() : '';
    if (!runId) { say('请输入运行标识（run_id）再查询。', true); return; }
    loadReport(runId);
    say('链路数据查询中……（GET /api/link_quality?run_id=' + runId + '，只读）');
    fetch('/api/link_quality?run_id=' + encodeURIComponent(runId)).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status + ' ' + resp.statusText); }
      return resp.json();
    }).then(function (data) {
      var samples = data.samples || [];
      if (timelineCard) { timelineCard.hidden = true; }
      drawTimeline(samples);
      renderStepTable(data.by_step || []);
      renderWindowEnd(samples.length ? data.note : '');  // 末档窗上界说明（同源 note）
      drawStepCurve(data.by_step || []);  // 档位-PER 曲线与表并存（同源 by_step 数据）
      placeMeasuredCharts();
      if (!samples.length) {
        say('该运行无实测链路数据');
        return;
      }
      say('实测链路数据已载入：' + (data.note || ''));
    }).catch(function (err) { say('链路数据查询失败: ' + err.message, true); });
  };
  loadBtn.addEventListener('click', load);
  if (runInput) { runInput.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { load(); } }); }
})();
</script>
</section>
"""
