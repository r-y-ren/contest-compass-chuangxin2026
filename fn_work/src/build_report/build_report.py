"""报告总装：图谱/失效表/识别/EMC/口径脚注/频点图谱位——重写规约与签名意图详见 fn_docs/responsibility.md（R45 顶层）。

编排链（数字纪律：报告关键数字全部读回自本 run 数据文件/本 run 结果对象，不虚构）：

- ① 数据读回：run_dir 下 kpi.csv/events.jsonl/monitor.csv——存在才读，缺失段
  如实标「缺项」（缺项清单汇入缺项汇总段）；
- ①b 未标定换算脚注（R97 名义/物理双列报告侧）：读回事件含 tx_gain_db 列
  （B210 正增益映射的物理换算在场）→ 运行概要表后附小字引用行"功率档位为
  名义值（GB 42590 口径，未标定）；B210 物理发射增益=基准−实达衰减的换算值
  （未标定换算，非实测功率）"；纯 sim 数据无该列不附（名义模型无物理换算语义）；
- ② 三元曲线：run_dir/plots/ 三 PNG 齐备→复用不重绘；否则 plot_triple_curves
  以读回数据绘制（三路全空/绘制失败→该段标缺项，不抛）；
- ③ 失效电平对比：result['failure_levels'] 非空才渲染对比表+结论（空→固定
  「无失效数据」注）；整段以 '> ' 引用块嵌入，正文由 shared
  render_failure_section 单一实现产出——验证器（R105-B″）用同一函数从
  events 的 failure_level 事件重建期望节并逐字比对。R177 后半（B103）：run 是
  真串口形态（kpi.csv 有真串口行）时对比表右起增六列（可判帧数/帧数｜发包数｜
  丢包数｜判据窗 PER｜置信区间｜是否可比——写法与实测对照节同一套），格数据
  取 shared judge_cells_from_events（judge_window 事件）、条目↔格只认档序号；
  没有可比的判据窗时节末写明「无可比档」（R174）；sim-only 报告逐字不变；
- ④ 样式识别：先查 run_dir/models/style_classifier.json，缺失再查全局
  域模型文件（R107 回退→B84·域三十五 R152 接线：文件名经 shared
  resolve_domain_model 域解析单一真值——报告链无 backend 推域语境，undetermined
  生效真机域 style_classifier.json（resolve_models_dir 仓库根锚定；真机域报告
  行为零变化承载——识别源域分派归 B85 predict_style 域感知分派）；旧 run 无
  自带模型时用全局模型）；任一在位即载入 predict_style
  （两处皆无→段标「未识别（无模型）」，R32 口径不阻塞；IQ 取 result
  ['iq_source']，缺则 recordings/ 首个 .sigmf-meta，再缺→no_iq 如实标注）；
- ④b 实测链路质量对照（R159 实测曲线层；R175／R177／R200 报告路）：run 含
  真串口 KPI 样本（kpi.csv link/source 列非 sim 判别）→ 失效对比节后紧随
  独立对照节（实测 PER 按 power_step 档位窗聚合 vs 同档位 apply_cliff_model
  名义模型推算——分层标注不混同）；无实测样本缺省不画（既有报告零变——
  sim-only 报告逐字不变）。逐档窗为半开区间 [ts_i, ts_{i+1})，末档窗上界
  取事件 ladder_stop 的 ts（无则 protocol_stop；两者皆无→末档沿文件末并
  标注 window_end=file_end），停机后的 kpi 行不进任何窗（R175）；既有四列
  不动、右起增六列（可判帧数/帧数｜发包数｜丢包数｜判据窗 PER｜置信
  区间｜是否可比）——数字单一出处＝shared judge_cells_from_events
  （judge_window 事件逐键照抄、不重算），档没有对应格（存量 run）走存量
  口径（帧级 Wilson 区间、后缀"（帧级）"），不可比档新增各格写"不可比"
  不出数字（R177）；阶梯口径行按 read_stopped_early 的 stopped_early 如实
  出（判据触发后继续扫描／存量早停 run——R200），没有协议结果不出；
- ⑤ EMC 段：result 含 'emc' 键才嵌入，经 render_emc_flow_section 按段内
  'flow' 标签三流程分节（conduction 传导摸底/radiation 辐射摸底/sweep 步进
  扫频；标签缺省按形状回推：readings 列表→传导、spectrum dict→辐射、其余→
  扫频），全段以 '> ' 引用行呈现（模拟读数非实测——B′ 溯源按 EMC 段整体跳过，
  不计 mismatch/contextual）；'emc' 非 dict → 缺项段（标题不含具体流程——形状
  不可知）且不据此附 simulated_parts/emc 级声明（B18 低#15）；动态文本单元格
  消毒（换行折叠 ' / '、'|' 转义——B18 中#8/#9；段渲染实现已迁
  render_emc_flow_section 模块——R89 快速通道留痕）；
- ⑥ 口径脚注：render_disclaimer_sections——backend/clock_ref/run_id 取自
  result，per_basis 恒 True（PER 口径平台级）；涉 EMC 段时 simulated_parts
  附「EMC 传导摸底段/EMC 辐射摸底段/EMC 步进扫频段」之一（payload 未给时的
  防御回退按 emc.flow 出段名，标签缺省按形状回推——同分发器口径，脚注段名
  与正文标题一致，I-2）；
- ⑦ 频点图谱位：result['freq_plots'] 直传 assemble_frequency_plots；未给→
  缺省占位口径「一期频点按 2.4G/5.8G 实有频点如实标注」+ monitor.csv 实测
  频点如实计位；
- ⑧ 落盘 run_dir/report.md（标题+运行概要表+各节+缺项汇总+脚注），返回其
  路径；缺项清单（'missing'——result 与文件双源核对）如实列出。报告不另写
  派生值清单（R105-B″：溯源改为整节重生成比对，报告即唯一产物）。
"""
from __future__ import annotations

import csv
import json
import math
import os

from .assemble_frequency_plots import assemble_frequency_plots
from .render_disclaimer_sections import render_disclaimer_sections
from src.plot_triple_curves.plot_triple_curves import plot_triple_curves
from src.predict_style.predict_style import predict_style
from src.render_emc_flow_section.render_emc_flow_section import (
    render_emc_flow_section,
)
from src.run_power_ladder.run_power_ladder import read_stopped_early
from src.shared.judge_cells_from_events import judge_cells_from_events
from src.simulate_link_degradation.apply_cliff_model import apply_cliff_model
from src.shared.render_failure_section import (
    FAILURE_SECTION_TITLE,
    failure_section_body,
    sanitize_cell as _sanitize_cell,
)
from src.shared.resolve_domain_model import resolve_domain_model
from src.shared.resolve_models_dir import resolve_models_dir
from src.shared.wilson_interval import wilson_interval

__all__ = ["build_report"]

#: 报告文件名（对齐 create_run_workspace 八件套）。
REPORT_FILENAME = "report.md"

#: 三路数据文件（存在才读回；缺失计缺项）。
DATA_FILES = ("kpi.csv", "events.jsonl", "monitor.csv")

#: 三元曲线三 PNG（plots/ 下齐备才复用，与 plot_triple_curves 落盘名一致）。
_PNG_NAMES = (
    "curve_a_per_vs_level.png",
    "curve_b_throughput_vs_per.png",
    "curve_c_event_timeline.png",
)

#: 三图 markdown 图片标题（与 _PNG_NAMES 对位）。
_PLOT_TITLES = ("图A：误包率–干扰电平", "图B：相对吞吐–误包率", "图C：事件时间线")

#: 样式识别模型 per-run 落点（存在才载入）。
_MODEL_RELPATH = os.path.join("models", "style_classifier.json")

#: 各段固定文案（测试锚点；如实标注口径）。
_FREQ_DEFAULT_NOTE = (
    "频点口径：一期频点按 2.4G/5.8G 实有频点如实标注"
    "（未提供 freq_plots 登记，按 monitor.csv 实测频点如实计位）"
)
_FREQ_SATISFIED_NOTE = "满足 ≥5 频点图谱位要求"
_PLOT_REUSE_NOTE = "绘制口径：复用 plots/ 下已有三张 PNG（本次未重绘）"
_NO_MISSING_NOTE = "无缺项：本 run 数据文件与报告产物双源核对齐备"

#: 阶梯/attenuation 数据节"未标定换算"脚注（R97 名义/物理双列的报告侧）——仅当
#: 读回事件含 tx_gain_db 列（B210 正增益映射的物理换算在场）时渲染；纯 sim 数据
#: 无该列（名义模型无物理换算语义）不附。内联承载而非 make_disclaimer_block：
#: 该块按 scene 枚举整块恒出（无法表达"仅物理换算在场才出"的数据条件），条件
#: 判据本就只能在本模块读回事件后判定。
_UNCALIBRATED_GAIN_FOOTNOTE = (
    "口径：功率档位为名义值（GB 42590 口径，未标定）；"
    "B210 物理发射增益=基准−实达衰减的换算值（未标定换算，非实测功率）"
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


def _str_or_none(value: object) -> str | None:
    """上下文字段规整：非空 str 透传，其余 None（render_disclaimer 补「未记录」）。"""
    if isinstance(value, str) and value.strip():
        return value
    return None


def _opt_float(text: object) -> float | None:
    """CSV 单元格 → float；空/非法 → None（不虚构数值）。"""
    if text is None:
        return None
    try:
        return float(str(text).strip())
    except ValueError:
        return None


def _read_kpi_rows(path: str) -> list[dict] | None:
    """kpi.csv 读回（表头按 record_run_streams 口径）；文件不存在 → None。

    R159 增携 link/source/per 列（实测曲线层判源与聚合消费；既有消费方
    按键取用，多列零影响）。
    """
    if not os.path.isfile(path):
        return None
    rows: list[dict] = []
    with open(path, newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            rows.append(
                {
                    "timestamp_ms": _opt_float(record.get("timestamp_ms")),
                    "judge_per": _opt_float(record.get("judge_per")),
                    "link": (record.get("link") or "").strip(),
                    "source": (record.get("source") or "").strip(),
                    "per": _opt_float(record.get("per")),
                }
            )
    return rows


def _is_real_serial_row(row: dict) -> bool:
    """真串口源样本判别（R159）：link 列非 sim 且 source 列非 sim。

    生产口径 sim 行 link='sim'（simulate_link_degradation 直写）/source='sim'；
    真串口行 link='nrf24'/'esp32'、source='nrf24'/'esp32'。旧形状行（link 为
    非 sim 名而 source=sim）按 source 列归 sim 不冒充实测。
    """
    if not row.get("link") or str(row["link"]).lower() == "sim":
        return False
    source = row.get("source")
    return not (source and str(source).lower() == "sim")


def _has_real_serial_rows(kpi_rows: "list[dict] | None") -> bool:
    """run 是否真串口形态：kpi 行里有一条是真串口源样本（_is_real_serial_row 口径，
    与 _measured_link_md 判「出不出实测对照节」同一个判别）。

    R177 后半（B103）：失效电平对比节的逐格增列、验证器的实测对照节整节重生成
    比对都以它为准——有真串口行才取 judge_cells_from_events 的格、才期望报告里
    有实测对照节；没有（sim-only、kpi.csv 不存在）两者都不做，报告逐字不变。
    """
    return any(_is_real_serial_row(row) for row in (kpi_rows or []))


def _read_events(path: str) -> list[dict] | None:
    """events.jsonl 逐行 JSON 读回；文件不存在 → None；坏行跳过（不虚构）。"""
    if not os.path.isfile(path):
        return None
    events: list[dict] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                events.append(item)
    return events


def _read_monitor(path: str) -> tuple[int | None, list[str] | None]:
    """monitor.csv 读回 → (行数, 去重频点原始字符串序)；文件不存在 → (None, None)。

    频点保留 CSV 原始字符串（回查时与文件原文逐字一致——数字纪律）。
    """
    if not os.path.isfile(path):
        return None, None
    n_rows = 0
    freqs: list[str] = []
    with open(path, newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            n_rows += 1
            freq_raw = (record.get("freq_mhz") or "").strip()
            if freq_raw and freq_raw not in freqs:
                freqs.append(freq_raw)
    return n_rows, freqs


def _quote_line(line: str) -> str:
    """引用行规整：已是 '>' 前缀原样；否则补 '> '（EMC/声明区统一引用口径）。"""
    return line if line.startswith(">") else f"> {line}"


def _gain_caliber_footnote_line(events: list[dict] | None) -> str | None:
    """阶梯/attenuation 事件含 tx_gain_db 列（B210 物理换算在场）→ 脚注引用行。

    判据=读回事件任一条带 tx_gain_db 键（attenuation 事件与摊开组合的 power_step
    事件均承载该列——形态②记账增列）；纯 sim 数据无该列（名义模型无物理换算
    语义）→ None 不渲染（R97：sim 场景报告不加此脚注）。返回 '> ' 引用行小字
    口径，嵌入运行概要表之后（数据在位性语境附近）。
    """
    if not events:
        return None
    if not any("tx_gain_db" in item for item in events):
        return None
    return _quote_line(_UNCALIBRATED_GAIN_FOOTNOTE)


def _quoted_text_lines(text: str) -> list[str]:
    """多行文本 → 逐行 '|'-转义 + '> ' 引用行组（换行不逃出引用块——B18 中#8）。"""
    return [_quote_line(_sanitize_cell(part)) for part in text.splitlines()]


def _summary_md(
    run_dir: str,
    run_id_disp: str,
    backend_disp: str,
    clock_disp: str,
    kpi_rows: list[dict] | None,
    events: list[dict] | None,
    monitor_n: int | None,
) -> str:
    """运行概要表：目录/标识/后端/时钟 + 三数据文件在位性与行数（缺→缺项）。
    动态 str 单元格消毒（换行折叠 ' / '、'|' 转义——注入不破表格，B18 中#8/#9）。"""
    kpi_cell = f"存在，{len(kpi_rows)} 行" if kpi_rows is not None else "缺项（文件不存在）"
    events_cell = (
        f"存在，{len(events)} 条" if events is not None else "缺项（文件不存在）"
    )
    monitor_cell = (
        f"存在，{monitor_n} 行" if monitor_n is not None else "缺项（文件不存在）"
    )
    return "\n".join(
        [
            "## 运行概要",
            "",
            "| 项 | 值 |",
            "| --- | --- |",
            f"| 运行目录 | {_sanitize_cell(run_dir)} |",
            f"| 运行标识 | {_sanitize_cell(run_id_disp)} |",
            f"| 后端 | {_sanitize_cell(backend_disp)} |",
            f"| 时钟基准 | {_sanitize_cell(clock_disp)} |",
            f"| kpi.csv | {kpi_cell} |",
            f"| events.jsonl | {events_cell} |",
            f"| monitor.csv | {monitor_cell} |",
        ]
    )


def _curves_md(
    run_dir: str,
    kpi_rows: list[dict] | None,
    events: list[dict] | None,
    failure_levels: list,
    run_label: str,
    missing: list[str],
) -> str:
    """三元曲线段：三 PNG 齐备复用；否则 plot_triple_curves 绘制；失败→缺项。"""
    lines = ["## 三元曲线", ""]
    plots_dir = os.path.join(run_dir, "plots")
    existing = [
        name for name in _PNG_NAMES if os.path.isfile(os.path.join(plots_dir, name))
    ]
    if len(existing) == len(_PNG_NAMES):
        for title, name in zip(_PLOT_TITLES, _PNG_NAMES):
            lines.append(f"![{title}](plots/{name})")
        lines.append(_PLOT_REUSE_NOTE)
        return "\n".join(lines)

    data = {
        "kpi": kpi_rows or [],
        "events": events or [],
        "failure_levels": failure_levels,
    }
    try:
        plot_result = plot_triple_curves(data, plots_dir, run_label=run_label)
    except (RuntimeError, ValueError, OSError) as exc:  # CurvesError ⊂ RuntimeError
        missing.append(f"三元曲线（绘图失败：{type(exc).__name__}: {exc}）")
        lines.append(
            f"缺项：本次无可绘数据或绘制失败（{type(exc).__name__}: {exc}）——曲线段如实标注缺项。"
        )
        return "\n".join(lines)

    for title, path in zip(_PLOT_TITLES, plot_result["png_paths"]):
        lines.append(f"![{title}](plots/{os.path.basename(path)})")
    note = (
        f"绘制口径：本次绘制（font={plot_result['font']}，"
        f"partial={plot_result['partial']}）"
    )
    if plot_result["missing"]:
        note += f"；缺帧：{'、'.join(plot_result['missing'])}"
    if plot_result["partial_reason"]:
        note += f"；partial 成因：{plot_result['partial_reason']}"
    lines.append(note)
    return "\n".join(lines)


def _failure_md(
    failure_levels: list, missing: list[str], cells: "list | None" = None
) -> str:
    """失效电平对比段：shared 渲染器产表+结论，整段 '> ' 引用块嵌入。

    渲染与验证器（R105-B″ 整节重生成比对）共用同一函数——报告节即期望节，
    不存在第二套句式/列序实现。空→固定「无失效数据」注（不虚构对比表）；
    输入形状错→缺项段。

    Args:
        failure_levels: result['failure_levels']（failure_level 条目）。
        missing: 缺项清单（形状错时追加）。
        cells: 逐档格单元（judge_cells_from_events 的 ``["cells"]``，真串口形态
            的 run 才取——取法见 build_report）；None＝不增列，节文逐字不变。
    """
    lines = [FAILURE_SECTION_TITLE, ""]
    try:
        lines.extend(failure_section_body(failure_levels, cells))
    except (ValueError, TypeError, OverflowError) as exc:
        missing.append(f"失效电平对比（输入形状错：{exc}）")
        lines.append(f"缺项：失效电平对比输入形状错（{exc}）——不虚构对比表。")
    return "\n".join(lines)


#: 实测链路质量对照节标题（R159 实测曲线层——独立 ## 节：失效电平对比节
#: 由 R105-B″ 验证器整节重生成逐字比对，实测层并入该节正文即破坏整节一致
#: 性，故按节序紧随其后独立成节）。
_MEASURED_SECTION_TITLE = "## 实测链路质量对照（实测 PER vs sim 模型 PER）"


def _scenario_model_inputs(run_dir: str) -> "tuple[float | None, dict | None]":
    """run 场景副本（scenario.yaml）→ (signal_power_db, model_params)。

    供 sim 模型层推算（JSR=档位电平−信号电平，apply_cliff_model 同链）；
    副本缺失/缺键/不可解析 → (None, None)——按绝对电平口径推算并如实注记
    （不隐式代换常见信号电平假设）。
    """
    path = os.path.join(run_dir, "scenario.yaml")
    if not os.path.isfile(path):
        return None, None
    try:
        import yaml

        with open(path, encoding="utf-8") as handle:
            scenario = yaml.safe_load(handle)
    except (OSError, ValueError, ImportError):
        return None, None
    if not isinstance(scenario, dict):
        return None, None
    signal_power_db = _opt_float(scenario.get("signal_power_db"))
    model_params = scenario.get("model_params")
    if not isinstance(model_params, dict):
        model_params = None
    return signal_power_db, model_params


def _measured_link_md(
    kpi_rows: "list[dict] | None",
    events: "list[dict] | None",
    run_dir: str,
    *,
    stopped_early: bool | None = None,
) -> "str | None":
    """实测曲线层（R159）：run 含真串口 KPI 样本时紧随失效对比节呈现
    「实测 PER vs sim 模型 PER」对照表；无实测样本 → None 不画（既有零变——
    sim-only 报告逐字不变，R177 验收项）。

    分层口径：实测列=本 run kpi.csv 真串口样本（link/source 列非 sim 判别）
    按 events.jsonl power_step 档位窗对齐聚合；sim 列=同档位名义悬崖模型
    （apply_cliff_model——与 sim 注入路同链）推算，非实测——两层分列标注
    source 不混同。独立 ## 节（失效对比节正文受 R105-B″ 整节重生成逐字比对
    锁死，实测层并入即假红）；档位电平（dBm 单位）逐字取自 events 原文
    （数字纪律：可回查数据文件），PER/样本数为无单位数值不入回查抽取面。

    逐档窗上界（R175）：窗为半开区间 [ts_i, ts_{i+1})（ts＝power_step 事件
    的 ts）；末档窗上界＝事件里第一条 ts 可解析为有限数的 ladder_stop 的 ts，
    没有则取第一条 ts 可解析的 protocol_stop 的，两者都没有 → 末档沿文件末
    （口径行标注 window_end=file_end）。停机后的 kpi 行（ts ≥ 上界）不进
    任何窗，含首档前基线窗；非末档窗语义零变；stop 不晚于末档 ts 的畸形
    形态末档即空窗，不特判、不抛。没有 power_step 事件时沿既有——单条
    「无 power_step 档位事件」行不截断、不标注。

    新增六列（R177）：既有四列（档位｜sim 模型 PER｜实测 PER 均值｜样本数）
    语义不变（kpi 行口径），右起增 可判帧数/帧数｜发包数｜丢包数｜判据窗
    PER｜置信区间｜是否可比。数字单一出处＝shared judge_cells_from_events
    （judge_window 事件逐键照抄、不重算不四舍五入、已按 level_index 升序，
    基线窗事件不进格）；档↔格按档序号对应（power_step 的 step 标签＝格的
    level_index），标签撞值或格的 level_index 重复（一对多）时该档不对应格
    （不猜）、走存量口径：“可判帧数/帧数”整格写「—」（帧数没有事件出处；
    n_judged＝窗内 per 非空的 kpi 行数）、判据窗 PER＝实测 PER 均值、置信
    区间＝wilson_interval(均值×n, n)（帧级等效命中数，均值须是 [0, 1] 内的
    有限数——浮点误差使等效命中数略大于 n 时夹到 n；越界则区间留空）并后缀
    「（帧级）」，发包数/丢包数/可比性没有事件出处写
    「—」。「基线（首档前）」行与「无 power_step 档位事件」行的新增六格写
    「—」；不可比档（comparable 为 False）新增各格写「不可比」不出数字。
    区间格＝下限四位小数＋en dash＋上限四位小数；报告正文不写带百分号的
    置信水平（「数值＋%」会被溯源校验器抽成读数）。

    Args:
        kpi_rows: _read_kpi_rows 的产出（None＝kpi.csv 不存在）。
        events: _read_events 的产出（None＝events.jsonl 不存在）。
        run_dir: 运行目录（只读 scenario.yaml 取 sim 模型层推算参数）。
        stopped_early: 阶梯是否早停（R200），来路见 build_report（read_stopped_early
            读回协议结果字典）：None＝没有协议结果，不出阶梯口径行；
            False＝「判据触发后继续扫描到末档（未早停）」；True＝「判据
            触发即停（存量早停 run）」。该行紧随口径行。

    Returns:
        节 Markdown（标题＋口径行＋表格）；无真串口行 → None。
    """
    real_rows = [row for row in (kpi_rows or []) if _is_real_serial_row(row)]
    if not real_rows:
        return None

    steps: list[dict] = []
    for item in events or []:
        if not isinstance(item, dict) or item.get("type") != "power_step":
            continue
        target_db = _opt_float(
            item.get("target_db")
            if item.get("target_db") is not None
            else item.get("achieved_db")
        )
        steps.append(
            {
                "ts": _opt_float(item.get("ts")),
                "target_db": target_db,
                "step": item.get("step") if isinstance(item.get("step"), int) else None,
            }
        )
    steps = [item for item in steps if item["ts"] is not None]
    steps.sort(key=lambda item: item["ts"])

    def _is_finite(value: object) -> bool:
        """有限实数判别（bool 拒；超出 float 范围的超大 int 同样不合格）。"""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        try:
            return math.isfinite(value)
        except OverflowError:
            return False

    # 末档窗上界（R175）：取事件里第一条 ts 可解析为有限数的 ladder_stop，
    # 没有则取第一条 ts 可解析的 protocol_stop；两者都没有 → None（末档沿
    # 文件末，口径行标注 window_end=file_end）。
    stop_ts: "float | None" = None
    stop_source: "str | None" = None
    for stop_kind in ("ladder_stop", "protocol_stop"):
        for item in events or []:
            if not isinstance(item, dict) or item.get("type") != stop_kind:
                continue
            ts = _opt_float(item.get("ts"))
            if ts is not None and _is_finite(ts):
                stop_ts, stop_source = ts, stop_kind
                break
        if stop_source is not None:
            break

    # 档位窗对齐（[ts_i, ts_{i+1})；末档上界＝阶梯停机处，无 stop 事件则延伸
    # 到文件末——R175；首档前样本归基线窗——窗对齐与 build_link_quality_area.
    # collect_link_quality 同口径，但报告侧自持实现、不调它：其档位电平只读
    # target_db，报告侧另有 achieved_db 回退）。
    # B90 补审 I3：聚合按窗身份（事件索引）而非 step 标签——标签撞值（step
    # 重复/序数回退撞显式 step）时旧口径跨窗混合样本+渲染两行同均值幻影重复
    # （对抗实证：两档位行同 per_mean 同 n）；按窗索引=各窗如实分列。
    per_by_window: "dict[int, list[float]]" = {}
    baseline_rows: list[float] = []
    for row in real_rows:
        ts = row.get("timestamp_ms")
        per = row.get("per")
        if ts is None or per is None:
            continue
        if steps and stop_ts is not None and ts >= stop_ts:
            continue  # 阶梯停机后的 kpi 行（R175）：不进任何窗，含首档前基线窗
        window: "int | None" = None
        if steps and ts >= steps[0]["ts"]:
            for index, item in enumerate(steps):
                window_end = steps[index + 1]["ts"] if index + 1 < len(steps) else None
                if ts >= item["ts"] and (window_end is None or ts < window_end):
                    window = index
                    break
            if window is None:
                continue  # 有档位但未落任何窗（ts 形状异常）——如实跳过
            per_by_window.setdefault(window, []).append(per)
        else:
            baseline_rows.append(per)

    signal_power_db, model_params = _scenario_model_inputs(run_dir)

    # 逐档格（R177）：数字单一出处＝shared judge_cells_from_events（judge_window
    # 事件逐键照抄、已按 level_index 升序；基线窗事件不进格）。档↔格按档序号
    # 对应——power_step 的 step 标签＝格的 level_index；标签撞值或格的
    # level_index 重复（一对多）时该档不对应格（不猜），走存量口径。
    cells_by_level: "dict[int, list[dict]]" = {}
    for cell in judge_cells_from_events(events or [])["cells"]:
        cells_by_level.setdefault(cell["level_index"], []).append(cell)
    label_count: "dict[int, int]" = {}
    for item in steps:
        if item["step"] is not None:
            label_count[item["step"]] = label_count.get(item["step"], 0) + 1

    lines = [_MEASURED_SECTION_TITLE, ""]
    links = "、".join(sorted({row["link"] for row in real_rows}))
    caliber_line = (
        f"口径：实测层=本 run kpi.csv 真串口样本（link={_sanitize_cell(links)}），"
        "按 events.jsonl 的 power_step 档位窗对齐聚合；sim 模型层=同档位名义"
        "悬崖模型推算（apply_cliff_model，非实测）——两层分列呈现，source 不混同。"
    )
    # 逐档窗上界说明（R175）：有档位才追加——无档位的单行沿文件、不截断。
    # 既有句末的句号让位给分号，整句仍以句号收尾（主会话复核时改：直接追加
    # 会写出“。；”）。
    if steps and stop_source is not None:
        caliber_line = (
            caliber_line.rstrip("。")
            + f"；末档窗上界＝{stop_source}（停机后的 kpi 行不计入）。"
        )
    elif steps:
        caliber_line = caliber_line.rstrip("。") + (
            "；window_end=file_end（无 ladder_stop／protocol_stop 事件，末档沿文件末）。"
        )
    lines.append(caliber_line)
    # 阶梯口径行（R200 移交项）：stopped_early 只认 bool——None＝没有协议
    # 结果，不出这一行。未早停的 run 再按事件分两种（B102 批间门处置：R200 起
    # 新 run 的 stopped_early 恒 false，中途中止的 run 也落在这一支——不能写成
    # “继续扫描到末档”）：run_power_ladder 只在走完计划全部档位之后才落
    # ladder_stop 事件（reason 取 failure／truncated／complete／max_steps 都是
    # 走完），阶梯段抛错中止时不落——有 ladder_stop 事件＝走完计划；没有＝中途中止。
    if stopped_early is True:
        lines.append("阶梯口径：判据触发即停（存量早停 run）")
    elif stopped_early is False:
        ladder_finished = any(
            isinstance(event, dict) and event.get("type") == "ladder_stop"
            for event in events or []
        )
        if ladder_finished:
            lines.append("阶梯口径：判据触发后继续扫描到末档（未早停）")
        else:
            lines.append(
                f"阶梯口径：阶梯中途中止（已执行 {len(steps)} 档，未走完计划；未早停）"
            )
    if steps and signal_power_db is None:
        lines.append(
            "sim 模型层推算口径：run 场景副本未记录 signal_power_db，按绝对电平"
            "口径推算（未做信号电平差换算，如实注记）。"
        )
    lines.append("")
    lines.append(
        "| 档位 | sim 模型 PER | 实测 PER 均值 | 样本数 | 可判帧数/帧数 | 发包数 | "
        "丢包数 | 判据窗 PER | 置信区间 | 是否可比 |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")

    def _fmt_per(value: "float | None") -> str:
        return "—" if value is None else f"{value:.4f}"

    # R177 新增六格的呈现（与链路质量卡片表格同一套写法）。格的取值照抄事件：
    # 畸形值（非数值/非有限）不猜、不抛——该格如实写「—」。
    def _fmt_dec(value: object) -> str:
        """有限实数 → 四位小数；None／非数值 → 「—」。"""
        return f"{value:.4f}" if _is_finite(value) else "—"

    def _fmt_count(value: object) -> str:
        """整数计数原样；None → 「—」。"""
        return "—" if value is None else _sanitize_cell(str(value))

    def _fmt_interval(wilson95: object, legacy: bool) -> str:
        """下限四位小数＋en dash＋上限四位小数；任一端非有限数 → 「—」；
        帧级口径（legacy：存量口径，或事件的 ci_basis 为 frames）后缀「（帧级）」
        ——区间按帧级等效命中数算（与链路质量卡片同一判据：看 ci_basis）。"""
        low = high = None
        if isinstance(wilson95, list) and len(wilson95) == 2:
            low, high = wilson95
        bounds_text = (
            f"{low:.4f}–{high:.4f}"
            if _is_finite(low) and _is_finite(high)
            else "—"
        )
        return f"{bounds_text}（帧级）" if legacy else bounds_text

    def _fmt_comparable(comparable: object, reason: object) -> str:
        """True → 「可比」；False → 「不可比（原因码）」，原因码缺只写「不可比」；
        None → 「—」。"""
        if comparable is True:
            return "可比"
        if comparable is False:
            if reason is None:
                return "不可比"
            return f"不可比（{_sanitize_cell(str(reason))}）"
        return "—"

    def _extra_columns(
        n_judged: object,
        n_frames: object,
        n_sent: object,
        n_lost: object,
        per: object,
        wilson95: object,
        comparable: object,
        reason: object,
        legacy: bool,
    ) -> "list[str]":
        """一档的新增六格文本。不可比档（comparable 为 False）前五格一律
        「不可比」不出数字，是否可比格照常。"""
        comparable_text = _fmt_comparable(comparable, reason)
        if comparable is False:
            return ["不可比"] * 5 + [comparable_text]
        judged_frames = (
            "—"
            if n_judged is None or n_frames is None
            else f"{_fmt_count(n_judged)}/{_fmt_count(n_frames)}"
        )
        return [
            judged_frames,
            _fmt_count(n_sent),
            _fmt_count(n_lost),
            _fmt_dec(per),
            _fmt_interval(wilson95, legacy),
            comparable_text,
        ]

    def _cell_columns(cell: dict) -> "list[str]":
        """新 run（档对应到 judge_window 格）：新增字段逐键照抄格，不重算、
        不四舍五入；区间格的后缀看事件的 ci_basis——为 frames 时加「（帧级）」
        （B102 批间门处置：与卡片侧同一判据；此前恒不加，和卡片对同一格显示不同）。"""
        return _extra_columns(
            cell["n_judged"],
            cell["n_frames"],
            cell["n_sent"],
            cell["n_lost"],
            cell["per_mean"],
            cell["wilson95"],
            cell["comparable"],
            cell["incomparable_reason"],
            cell["ci_basis"] == "frames",
        )

    def _legacy_columns(per_values: "list[float]") -> "list[str]":
        """存量口径（档没有对应的 judge_window 格）：“可判帧数/帧数”整格写
        「—」（帧数没有事件出处；n_judged＝窗内 per 非空的 kpi 行数）、判据窗 PER＝实测 PER 均值；置信区间＝
        wilson_interval(均值×n, n)（帧级等效命中数——浮点误差使它略大于 n 时
        夹到 n；均值不是 [0, 1] 内的有限数则不算，区间如实留空）并后缀
        「（帧级）」；帧数/发包数/丢包数/可比性没有事件出处 → None。"""
        n = len(per_values)
        mean = sum(per_values) / n if n else None
        wilson95: "list[float | None]" = [None, None]
        if n and _is_finite(mean) and 0 <= mean <= 1:
            wilson95 = wilson_interval(min(mean * n, n), n)
        return _extra_columns(n, None, None, None, mean, wilson95, None, None, True)

    # 基线行与无档位行没有对应的判据窗格——新增六格一律「—」。
    no_cell_dashes = " | ".join(["—"] * 6)
    baseline_per = baseline_rows
    if baseline_per:
        lines.append(
            f"| 基线（首档前） | — | {_fmt_per(sum(baseline_per) / len(baseline_per))} "
            f"| {len(baseline_per)} | {no_cell_dashes} |"
        )
    if not steps:
        per_values = [row["per"] for row in real_rows if row["per"] is not None]
        mean_text = _fmt_per(
            sum(per_values) / len(per_values) if per_values else None
        )
        lines.append(
            f"| —（无 power_step 档位事件） | — | {mean_text} | {len(per_values)} "
            f"| {no_cell_dashes} |"
        )
    for index, item in enumerate(steps):
        per_values = per_by_window.get(index, [])
        level_text = (
            f"{item['target_db']} dBm" if item["target_db"] is not None else "未记录"
        )
        # sim 模型层：JSR 推导梯次 jsr_db 直给 > achieved_db > target_db（与
        # simulate_link_degradation._derive_jsr 同口径的电平分支），信号电平
        # 在场则做差换算。
        sim_per_text = "—"
        if item["target_db"] is not None:
            jsr = item["target_db"]
            if signal_power_db is not None:
                jsr = item["target_db"] - signal_power_db
            try:
                sim_per_text = _fmt_per(apply_cliff_model({"jsr_db": jsr}, model_params)["per"])
            except (ValueError, OverflowError):
                sim_per_text = "未推算"
        mean_text = (
            _fmt_per(sum(per_values) / len(per_values)) if per_values else "无样本"
        )
        n_text = str(len(per_values)) if per_values else "0"
        # 档↔格对应（R177）：step 标签唯一且恰有一格同 level_index 才取格；
        # 否则（无标签/标签撞值/格重复/没有同号格）走存量口径。
        label = item["step"]
        matched = cells_by_level.get(label, []) if label is not None else []
        if label_count.get(label) == 1 and len(matched) == 1:
            extra_columns = _cell_columns(matched[0])
        else:
            extra_columns = _legacy_columns(per_values)
        lines.append(
            f"| {level_text} | {sim_per_text} | {mean_text} | {n_text} | "
            + " | ".join(extra_columns)
            + " |"
        )
    return "\n".join(lines)


def _measured_section(
    run_dir: str,
    kpi_rows: "list[dict] | None",
    events: "list[dict] | None",
    result: dict,
) -> "str | None":
    """「实测链路质量对照」节的全部输入怎么来（R177 后半，B103——B102 移交项①）：
    协议结果按报告侧既有的取法读 result，再调 _measured_link_md。

    build_report 与 verify_report_traceability 都调它——同一份代码出同一节，验证器
    据此对该节做整节重生成逐字比对。协议结果须两侧同源：报告侧取调用方传入的
    result['scenario_result']['result']（run_demo 传入的即是随后写进 result.json
    的同一个对象）；验证器从 run 目录的 result.json 读回。

    Args:
        run_dir: 运行目录（只读 scenario.yaml 取 sim 模型层推算参数）。
        kpi_rows: _read_kpi_rows 的产出（None＝kpi.csv 不存在）。
        events: _read_events 的产出（None＝events.jsonl 不存在）。
        result: 本 run 结果对象（协议结果信封在 'scenario_result' 键）。

    Returns:
        节 Markdown；无真串口行 → None（不画，同 _measured_link_md）。
    """
    # R200 移交项：阶梯口径取协议结果字典（result.json 的 scenario_result.
    # result）的 stopped_early——字典在位且是 dict 才读；读不了（畸形结果：
    # stopped_early 键值非 bool 等）按「没有协议结果」处理，不抛。
    scenario_result = result.get("scenario_result")
    protocol_result = (
        scenario_result.get("result") if isinstance(scenario_result, dict) else None
    )
    stopped_early: "bool | None" = None
    if isinstance(protocol_result, dict):
        try:
            stopped_early = read_stopped_early(protocol_result)
        except (TypeError, ValueError):
            stopped_early = None
    return _measured_link_md(kpi_rows, events, run_dir, stopped_early=stopped_early)


def _style_md(result: dict, run_dir: str, missing: list[str]) -> str:
    """样式识别段：任一在位即载入 predict_style（run 自带优先→全局回退——
    文件名经 resolve_domain_model 真机域缺省，R107→B84 R152）；两处皆无→
    「未识别（无模型）」缺项口径不虚构；结果行如实。"""
    model_path = os.path.isfile(os.path.join(run_dir, _MODEL_RELPATH)) and os.path.join(
        run_dir, _MODEL_RELPATH
    )
    if not model_path:
        # 惰性回退：run 自带模型未中才解析全局目录（resolve_models_dir 含
        # mkdir 副作用——报告只读场景不应对真全局目录无谓建目录）。
        # B84·域三十五 R152 接线：全局回退文件名改经 shared resolve_domain_model
        # 域解析单一真值——报告链无 backend 推域语境（result['backend'] 为运行
        # 执行地而非识别域语义，且按源域分派归 B85 predict_style），故传 None：
        # undetermined 生效真机域 style_classifier.json（真机域报告行为零变化）。
        _domain, global_path = resolve_domain_model(
            None, models_dir=str(resolve_models_dir())
        )
        if os.path.isfile(global_path):
            model_path = str(global_path)
    has_model = bool(model_path)
    if not has_model:
        missing.append(f"{_MODEL_RELPATH}（样式识别模型不存在——识别段未识别）")

    iq_source = result.get("iq_source")
    if iq_source is None:
        recordings = os.path.join(run_dir, "recordings")
        if os.path.isdir(recordings):
            metas = sorted(
                name for name in os.listdir(recordings) if name.endswith(".sigmf-meta")
            )
            if metas:
                iq_source = os.path.join(recordings, metas[0])
    try:
        predicted = predict_style(
            iq_source, model=model_path if has_model else None
        )
    except ValueError as exc:  # nfft 非法等参数域错——段标缺项不虚构
        missing.append(f"样式识别（推理失败：{exc}）")
        return "\n".join(
            ["## 样式识别", "", f"缺项：识别推理失败（{exc}）。"]
        )

    rows = predicted if isinstance(predicted, list) else [predicted]
    lines = ["## 样式识别", ""]
    for row in rows:
        if isinstance(row, dict) and row.get("recognized"):
            confidence = row.get("confidence")
            conf_text = (
                f"{float(confidence):.2f}"
                if isinstance(confidence, (int, float))
                and not isinstance(confidence, bool)
                else "未记录"
            )
            lines.append(
                f"识别样式：{row.get('label')}"
                f"（置信度 {conf_text}，模型版本 {row.get('model_version')}）"
            )
        elif isinstance(row, dict):
            lines.append(str(row.get("note")))
        else:
            lines.append(f"未识别：{row!r}")
    return "\n".join(lines)


def _freq_md(
    result: dict,
    monitor_n: int | None,
    monitor_freqs: list[str] | None,
    missing: list[str],
) -> str:
    """频点图谱位段：freq_plots 直传或缺省占位口径；monitor 实测频点如实计位。"""
    lines = ["## 频点图谱位", ""]
    if monitor_n is not None:
        if monitor_freqs:
            lines.append(
                f"实有频点（monitor.csv 读回，{len(monitor_freqs)} 个）："
                + "、".join(f"{freq} MHz" for freq in monitor_freqs)
            )
        else:
            lines.append("实有频点：monitor.csv 存在但无频点行（0 个）。")
    else:
        lines.append("缺项：monitor.csv 不存在——无频点统计。")

    given = result.get("freq_plots")
    if isinstance(given, dict):
        source_note = "图谱位口径：result['freq_plots'] 直传。"
        plots_input = given
    else:
        source_note = _FREQ_DEFAULT_NOTE
        plots_input = {"freq_mhz": list(monitor_freqs or []), "images": {}}
    try:
        freq_result = assemble_frequency_plots(plots_input)
    except ValueError as exc:
        missing.append(f"频点图谱位（组装失败：{exc}）")
        lines.append(f"缺项：频点图谱位组装失败（{exc}）。")
        return "\n".join(lines)

    lines.append(source_note)
    lines.append(f"图谱位：实有 {freq_result['slots']}/需 {freq_result['required']}")
    if freq_result["satisfied"]:
        lines.append(_FREQ_SATISFIED_NOTE)
    else:
        lines.append(freq_result["deficit_note"])
        missing.append(f"频点图谱位（{freq_result['deficit_note']}）")
    if freq_result["images"]:
        lines.append(f"可用图谱键：{'、'.join(freq_result['images'])}")
    return "\n".join(lines)


def _missing_md(missing: list[str]) -> str:
    """缺项汇总段：result 与文件双源核对的缺项清单（空→无缺项注记）。"""
    lines = ["## 缺项汇总（result 与文件双源核对）", ""]
    if not missing:
        lines.append(f"- {_NO_MISSING_NOTE}")
    else:
        lines.extend(f"- {item}" for item in missing)
    return "\n".join(lines)


def _emc_simulated_part_label(emc: dict) -> str:
    """EMC 模拟段脚注标签回推（I-2）：按段内 flow 标签出三流程段名。

    标签缺省/未知时按形状回推（readings 列表→conduction、spectrum dict→
    radiation、其余→sweep）——与 render_emc_flow_section 分发口径一致，
    保证脚注段名与正文标题不矛盾（旧回退恒「EMC 传导摸底段」，radiation/
    sweep 场景下脚注与标题自相矛盾）。
    """
    flow = emc.get("flow")
    if flow not in ("conduction", "radiation", "sweep"):
        if isinstance(emc.get("readings"), list):
            flow = "conduction"
        elif isinstance(emc.get("spectrum"), dict):
            flow = "radiation"
        else:
            flow = "sweep"
    if flow == "conduction":
        return "EMC 传导摸底段"
    if flow == "radiation":
        return "EMC 辐射摸底段"
    return "EMC 步进扫频段"


def build_report(run_dir: str, result: dict) -> str:
    """报告总装（R45）：数据读回→三元曲线→失效对比→识别→EMC→频点图谱位→脚注→report.md。

    Args:
        run_dir: 运行目录（kpi.csv/events.jsonl/monitor.csv/plots/ 读回与
            report.md 落盘点；不存在则自动创建——全部段如实标缺项）。
        result: 本 run 结果对象——'run_id'/'backend'/'clock_ref'（脚注与概要，
            缺→「未记录」）、'failure_levels'（失效对比，空→跳段）、'iq_source'
            （识别 IQ，缺则 recordings/ 首个 .sigmf-meta）、'emc'（含键才嵌入
            EMC 段）、'freq_plots'（直传频点图谱位登记）、'simulated_parts'
            （脚注模拟段清单覆写）、'scenario_result'（协议结果信封：其
            'result' 是 dict 时经 read_stopped_early 读 stopped_early，出
            实测对照节的阶梯口径行；缺/形状不对/读不了 → 不出该行，不抛）。

    Returns:
        report.md 路径（os.path.join(run_dir, 'report.md')）；报告节由 shared
        render_failure_section 单一实现产出（R105-B″ 验证器同源重生成）。

    Raises:
        ValueError: run_dir 非 str/os.PathLike，或 result 非 dict。各产物缺失/
        绘制失败不抛——对应段如实标「缺项」并汇入缺项汇总段（不虚构）。
    """
    if not isinstance(result, dict):
        raise ValueError(
            f"result 必须为 dict，实际 {type(result).__name__}: {result!r}"
        )
    run_dir = _as_path_str(run_dir, "run_dir")

    # ① 数据读回（存在才用；缺→缺项）
    kpi_rows = _read_kpi_rows(os.path.join(run_dir, "kpi.csv"))
    events = _read_events(os.path.join(run_dir, "events.jsonl"))
    monitor_n, monitor_freqs = _read_monitor(os.path.join(run_dir, "monitor.csv"))

    failure_levels = result.get("failure_levels")
    if not isinstance(failure_levels, list):
        failure_levels = []

    missing: list[str] = []
    for name in DATA_FILES:
        if not os.path.isfile(os.path.join(run_dir, name)):
            missing.append(f"{name}（数据文件不存在——相关段按缺项标注）")

    run_id = _str_or_none(result.get("run_id")) or ""
    backend = _str_or_none(result.get("backend"))
    clock_ref = _str_or_none(result.get("clock_ref"))

    # ②~⑦ 各节组装（各节函数按需向 missing 追加缺项）
    sections: list[str] = []
    safe_run_id = _sanitize_cell(run_id)
    sections.append(
        "# Run Report" + (f"（{safe_run_id}）" if run_id else "")
    )
    sections.append(
        _summary_md(
            run_dir,
            run_id or "未记录",
            backend or "未记录",
            clock_ref or "未记录",
            kpi_rows,
            events,
            monitor_n,
        )
    )
    # ①b（R97）：阶梯/attenuation 物理换算在场（读回事件含 tx_gain_db 列）→ 运行
    # 概要表后附"未标定换算"小字脚注（名义/物理双列的报告侧口径；sim 无该列不附）。
    gain_footnote = _gain_caliber_footnote_line(events)
    if gain_footnote is not None:
        sections.append(gain_footnote)
    sections.append(
        _curves_md(run_dir, kpi_rows, events, failure_levels, run_id, missing)
    )
    # 失效电平对比节的逐格增列（R177 后半）：run 是真串口形态（kpi.csv 有真串口
    # 行——与实测对照节同一个判别）才取 judge_cells_from_events 的格，否则 None
    # （不增列，sim-only 报告逐字不变）。验证器重生成期望节用同一个判别取格。
    real_serial = _has_real_serial_rows(kpi_rows)
    cells = judge_cells_from_events(events or [])["cells"] if real_serial else None
    sections.append(_failure_md(failure_levels, missing, cells))
    # R159 实测曲线层：run 含真串口 KPI 样本 → 失效对比节后紧随实测 PER vs
    # sim 模型 PER 对照节（独立 ## 节——失效对比节正文受 R105-B″ 整节重生成
    # 逐字比对锁死）；无实测样本 → None 不画（既有报告逐位零变）。节的输入
    # 经 _measured_section 收口（验证器同一助手重生成、整节逐字比对）。
    measured_section = _measured_section(run_dir, kpi_rows, events, result)
    if measured_section is not None:
        sections.append(measured_section)
    sections.append(_style_md(result, run_dir, missing))
    emc_section = render_emc_flow_section(result, missing)
    # 仅 dict 形状的 emc 才算真有模拟读数段（非 dict → 缺项段，不算模拟段——
    # 不据此附 simulated_parts/emc 级声明，B18 低#15）。
    emc_is_simulated = isinstance(result.get("emc"), dict)
    if emc_section is not None:
        sections.append(emc_section)
    sections.append(_freq_md(result, monitor_n, monitor_freqs, missing))
    sections.append(_missing_md(missing))

    # ⑥ 口径脚注（backend/clock_ref/run_id 缺→「未记录」；per_basis 恒 True）
    simulated_parts = result.get("simulated_parts")
    if not isinstance(simulated_parts, list) or not all(
        isinstance(part, str) for part in simulated_parts
    ):
        # 防御回退随流程（I-2）：无 simulated_parts 键时按 emc 段 flow 出段名
        # （传导/辐射/扫频——脚注与正文标题一致，旧恒「EMC 传导摸底段」回退
        # 在 radiation/sweep 场景与标题自相矛盾）。
        simulated_parts = (
            [_emc_simulated_part_label(result["emc"])] if emc_is_simulated else []
        )
    footnote = render_disclaimer_sections(
        {
            "backend": backend,
            "clock_ref": clock_ref,
            "run_id": run_id or None,
            "per_basis": True,
            "simulated_parts": simulated_parts,
        }
    )
    sections.append("## 口径声明（脚注）\n\n" + footnote)

    # ⑧ 落盘并返回路径（报告即唯一产物——不再写派生值清单，R105-B″）
    report_md = "\n\n".join(sections) + "\n"
    os.makedirs(run_dir, exist_ok=True)
    report_path = os.path.join(run_dir, REPORT_FILENAME)
    with open(report_path, "w", encoding="utf-8") as handle:
        handle.write(report_md)
    return report_path
