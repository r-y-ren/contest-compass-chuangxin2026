"""三路采集编排：DUT-KPI ∥ 监测谱 ∥ 注入事件统一单调钟+对齐落盘——B12 顶层，R22。

调用方：execute_gb42590_protocol / run_demo（采集阶段——核心闭环关键一跳）。
重写规约与签名意图详见 fn_docs/responsibility.md R22，落地口径（R8 实现）：

- 启动序：DUT 路（sim → simulate_link_degradation 消费 ctx['sim_events']
  （缺省回落 ctx['dut']['events']）；真链路 → drive_esp32_link /
  drive_nrf24_link 消费 dut['serial_config']，ctx 整体透传以共享
  backend/run_token 停发射凭据）→ 逐样本 normalize_kpi 归一 → kpi.csv 逐行
  （表头 timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note＋R176
  演进轮⑭ 2026-11-25 追加的 sent_delta,lost_delta,err_delta,exposed——前 8 列
  名与顺序逐字不变）；
  sim 源样本的 timestamp_ms 以**主机单调钟毫秒盖戳**（走查环 F2 修复：
  simulate_link_degradation 自带合成仿真钟（0/+100ms…）与 append_event 事件
  钟/监测块钟不同域，直接透传则三元曲线开窗与三路对齐无样本相交——盖戳后
  三路同域；真链路 drive_* 样本本就主机钟，原样透传）；
  监测路 backend.read_samples（真实契约 list[块]——逐块拆包归一：B210 块 dict
  直通、sim (samples, meta) 元组转块 dict；连续空读超阈判耗尽）→
  capture_monitor_spectrum（ctx['monitor']
  平铺或 {'params': …} 外包裹均收，透传采集参数——域三十二 R139（2026-11-05）
  调 capture 前注入 backend 真实采集参数 sample_rate→device_bw_mhz、
  freq_hz→center_mhz（setdefault：场景显式键优先；鸭子后端无属性不注入），
  监测谱频率轴绑定真实 fs）→ 逐块 monitor.csv 写 bin
  行（timestamp_ms,freq_mhz,power_db,confidence 四列——confidence 缺省 'ok'，
  块 overflow → 'overflow'）+ 每块 compute_spectrum_stats(reference) 统计行
  另存 monitor_stats.jsonl（不混 bin 行；首块计划真收窄（plan note 非 None）
  时首行附 plan_limited/plan_note/plan_actual_band_mhz 声明键——走查环 F2，
  bandwidth_narrowed+实际窗对用户可观测）；sim 元组块归一时 ts 由主机单调钟
  盖戳（毫秒域，与 kpi/事件同域——rx_ts 块号降级 'block_index' 附注）；
  事件路注入事件由 ladder 经
  append_event 落 events.jsonl（本函数不重复写），对齐读内存共享
  ctx['jam_events']（缺省回落 ctx['events_sink'] / events.jsonl 读回，
  对齐源统一 ts_ms 主机单调毫秒域：事件优先取 'ts_ms' 键，'ts'
  （append_event 权威盖戳键，同主机单调域）兜底映射）；
- 协作停：ctx['stop']['flag']=True → 三路 drain 收尾（DUT/监测生成器
  close，spec 规约的惰性：停检在每路拉取之间，块不再多读一个），记
  'cooperative_stop' 注并以 append_event 落一条 streams_stopped 记帐事件
  （镜像 ctx['events_sink']——本函数唯一的 events.jsonl 写入，非注入事件
  重复；写失败 EventWriteError 走停发射路径）；
- 录制开关：record=True → 监测原始 IQ 块流式 tee 进 write_sigmf_recording
  （块到达即喂 capture 又落录制——同流分叉，录制写迭代驱动采集 tick，非
  先缓冲后写）；record=False → 'recording' 为 None，recordings/ 不创建；
  真机（b210，facts 缺省重建）录音另经 facts['window'] 透出录制起止主机单调
  毫秒（R188：进入采集前记起点、收束处补终点，见 _start_recording_window；
  sim／replay 与自带 facts 路径不写）；facts 缺省重建且场景没声明被测源时，
  kpi_source 回填本函数校验过的 ctx['dut']['source']（R189，见 _fill_kpi_source）；
- 安全铁律：采集期任一路异常（LinkError/BackendError/EventWriteError/
  StorageError/KpiError 等）→ 先 stop_transmit_safely 再原样透传；形状错
  （ctx/caps/dut/monitor 参数域）在启动前 ValueError 直抛（链路未启，
  不停发射、不动文件）；
- 单路耗尽区分：DUT 耗尽（sim 事件尽 / lines 行流尽）记
  'dut_source_exhausted' 继续收其余路；监测块尽记 'monitor_source_exhausted'；
  链路异常断（LinkError）→ 停发射后透传（不吞）；
- 防失控上限：kpi 行数到 max_kpi_rows / 监测块数到 max_monitor_blocks →
  停采（记 *_capped 注）不抛，正常返回；
- 返回 {'kpi_rows', 'monitor_blocks', 'stats_rows', 'alignment'
  （compute_alignment_error 全量结果）, 'recording'（write_sigmf_recording
  结果 | None）, 'streams_note': [各路状态注]}。
"""
from __future__ import annotations

import csv
import json
import math
import os
import time
from numbers import Real
from typing import Iterator

from .compute_alignment_error import compute_alignment_error
from src.capture_monitor_spectrum.capture_monitor_spectrum import (
    capture_monitor_spectrum,
)
from src.compute_spectrum_stats.compute_spectrum_stats import compute_spectrum_stats
from src.drive_esp32_link.drive_esp32_link import drive_esp32_link
from src.drive_nrf24_link.drive_nrf24_link import drive_nrf24_link
from src.simulate_link_degradation.simulate_link_degradation import (
    simulate_link_degradation,
)
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.shared.append_event import append_event
from src.shared.build_recording_facts import build_recording_facts
from src.shared.normalize_monitor_block import normalize_monitor_block
from src.shared.stop_transmit_safely import stop_transmit_safely
from src.write_sigmf_recording.write_sigmf_recording import write_sigmf_recording

__all__ = ["append_kpi_rows", "record_run_streams"]

#: 运行目录内三路落盘文件名。
KPI_FILENAME = "kpi.csv"
MONITOR_FILENAME = "monitor.csv"
MONITOR_STATS_FILENAME = "monitor_stats.jsonl"

#: kpi.csv 表头（精确口径，判据/图谱消费方依赖）。R176（演进轮⑭ 2026-11-25）：
#: 末尾追加四列 sent_delta/lost_delta/err_delta/exposed——前 8 列名与顺序逐字
#: 不变；sim／replay 行四列恒空（样本不带逐帧增量与帧到达时刻），旧文件缺列由
#: 读取方按空值读。
KPI_HEADER = (
    "timestamp_ms",
    "link",
    "source",
    "per",
    "judge_per",
    "rssi_dbm",
    "retries",
    "per_note",
    "sent_delta",
    "lost_delta",
    "err_delta",
    "exposed",
)

#: monitor.csv bin 行表头（六列——B93 补审 F2：subscan 段标注两列尾部追加，
#: 非子扫轮次两列恒空串，前四列语义与旧四列形态逐字兼容）。
MONITOR_HEADER = (
    "timestamp_ms",
    "freq_mhz",
    "power_db",
    "confidence",
    "subscan_segment",
    "subscan_center_mhz",
)

#: DUT 路合法源。
_DUT_SOURCES = ("esp32", "nrf24", "sim")

#: streams_note 状态注词汇表。
NOTE_DUT_EXHAUSTED = "dut_source_exhausted"
NOTE_MONITOR_EXHAUSTED = "monitor_source_exhausted"
NOTE_COOPERATIVE_STOP = "cooperative_stop"
NOTE_KPI_CAPPED = "kpi_rows_capped"
NOTE_MONITOR_CAPPED = "monitor_blocks_capped"


def _positive_int(value: object, name: str) -> int:
    """正整数校验（bool 是 int 子类，一并排除），非法抛 ValueError。"""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} 必须为正 int，收到 {value!r}")
    return int(value)


def _finite_number(value: object) -> bool:
    """时间戳/数值合法性：有限实数（bool 不算）。"""
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _cell(value: object) -> str:
    """CSV 单元格：None → 空串，其余 str() 化。"""
    return "" if value is None else str(value)


def _exposed_cell(value: object) -> str:
    """exposed 单元格（R176，演进轮⑭ 2026-11-25）：None → 空串，True → "1"，False → "0"。

    暴露判定三态如实落盘：None（样本无帧到达时刻，无从判重叠）落空串，不得落
    "0" 冒充未暴露。_advance 与 append_kpi_rows 两处写行共用本映射。
    """
    if value is None:
        return ""
    return "1" if value else "0"


def _jsonable(value):
    """递归把 float NaN/±Inf 规整为 None（jsonl 行严格可解析），容器不原地改动。"""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _stop_requested(stop: object) -> bool:
    """协作停判定：stop 为 dict 且 'flag' 为真（非 dict 形状忽略，不抛）。"""
    return isinstance(stop, dict) and bool(stop.get("flag"))


def _note(state: dict, note: str) -> None:
    """状态注去重追加（streams_note 按出现序）。"""
    if note not in state["noted"]:
        state["noted"].add(note)
        state["notes"].append(note)


#: 监测源空读熔断阈：read_samples 连续空读（[]/{}/None）达此数即判源耗尽收尾。
#: 真后端（sim/B210）瞬时无数据 ≠ 流尽（环回泵迟滞/采集间隙），阈内空读继续
#: 轮询；一次性流（replay 耗尽后恒 []）在阈内自然滑完不虚耗。
_MONITOR_EMPTY_READ_LIMIT = 50


def _as_monitor_block(block: object) -> object:
    """后端块形状归一（薄壳）：转发共享实现 normalize_monitor_block。

    〔薄壳化·快速通道 2026-10-15（R88）：实现上提为共享
    src.shared.normalize_monitor_block.normalize_monitor_block——发射窗内拉取
    （tap_tx_window_blocks）与采集期拉取（本函数）两处同源归一+盖戳，防两套
    口径漂移；对外行为逐字不变。〕

    SimBackend.read_samples 的元素是 (rx_block, meta) 二元组（meta 含 'rx_ts'
    单调**块号**，非毫秒域），而 capture_monitor_spectrum / write_sigmf_recording
    只认块 dict（samples/ts/overflow）——在共享实现中归一。归一时 ts 以**主机
    单调钟盖戳**（time.monotonic()*1000，与 kpi 样本（drive_*）及 append_event
    事件同一毫秒域：rx_ts 块号直接当 ts 用会让 monitor.csv/统计行/对齐配对错单位，
    块号降级为 'block_index' 附注保留溯源）；其余形状原样透传（由 capture 的
    块形状校验拒，走停发射路径）。
    """
    return normalize_monitor_block(block)


def _inject_backend_monitor_truth(
    monitor_params: dict, backend: object, scenario_freq_hz: object = None
) -> dict:
    """〔域三十二 R139 监测谱轴如实（2026-11-05）〕monitor_params 注入 backend
    真实采集参数（浅拷贝注入，防写回调用方 ctx 场景 dict）。

    backend 经 state['backend'] 可达（与 _tee_backend_stream 的
    state['read_samples'] 同源）；暴露**数值** sample_rate/freq_hz 属性
    （SimBackend/B210Backend 均有）时按 setdefault 语义注入：

    - device_bw_mhz = sample_rate/1e6（真实采集带宽——capture 轴绑真值，缺省
      不再落 56 假值）；
    - center_mhz = **场景 freq_hz**/1e6 优先，缺省回落 backend.freq_hz/1e6
      （LO 中心——带宽不足收窄时观测窗中心。授权轮发现 2026-11-17：R165
      子扫换频生产可达后，同一 run 内 GB 判据段先采（段 0 调谐把
      backend.freq_hz 改写为段中心）→采集段注入读到**被换频改写的 LO**，
      子扫窗整体平移 −1.5MHz——R139 的"LO 中心"本意=场景频率，故场景键
      优先；场景键缺（非 run 链直调）沿 backend 属性旧口径）；
    - backend = 句柄本体（B93 补审 F1：capture 子扫换频鸭子探测的**生产可达
      通道**——修前只注两数值键，capture 唯一生产调用点 ctx=None、backend
      三级解析全落空，set_rx_freq 在编排面是死代码；sim/replay 无
      set_rx_freq 鸭子，capture 侧零消费零扰动。monitor_params 只进 capture
      构造无落盘面，对象键安全）。

    场景显式 monitor.device_bw_mhz/center_mhz/backend 键优先不被覆盖
    （setdefault）；数值属性缺或非数值（replay/鸭子后端）→ 数值键不注入，
    沿 capture 缺省（按 target_band 宽单段轴）。录制其余语义零变。
    """
    injected = dict(monitor_params)
    injected.setdefault("backend", backend)
    sample_rate_hz = getattr(backend, "sample_rate", None)
    freq_hz = scenario_freq_hz
    if not _finite_number(freq_hz):
        freq_hz = getattr(backend, "freq_hz", None)
    has_bw = (
        _finite_number(sample_rate_hz) and float(sample_rate_hz) > 0.0
    )
    has_center = _finite_number(freq_hz)
    if has_bw:
        injected.setdefault("device_bw_mhz", float(sample_rate_hz) / 1e6)
    if has_center:
        injected.setdefault("center_mhz", float(freq_hz) / 1e6)
    return injected


def _tee_backend_stream(state: dict) -> Iterator[dict]:
    """监测原始 IQ 块源（生成器）：发射窗前置块先行，read_samples 按真实契约逐块拆包。

    R88 发射窗采集缓冲（2026-10-15）：record_run_streams 入口把
    ctx['tx_window_blocks']（list，元素为**已归一**块 dict——ts=拉取时刻主机
    单调毫秒）取入 state['prewindow_blocks']；本生成器在进入后端读循环**之前**
    逐块 yield 前置块（弹出式消费 state.pop——生成器重入不重复消费）——每块
    与后端块同走 record=True 时 state['tee_queue'].append(block) 的录制 tee
    路径与完全相同的下游处理管道（_advance/_process_monitor_block：
    monitor.csv 行/统计行/计数），因此 max_monitor_blocks 总预算自然贯通
    （前置块计入同一计数——防失控上限不放大）；ts 不重盖（块已归一直接用）；
    空读熔断计数不受前置块影响（从后端读才开始计）。ctx 无
    'tx_window_blocks' 键或非 list → 空前置，行为与既往完全一致。

    真实契约（sim/B210）：read_samples() → list[块]（无数据 []）——逐块经
    _as_monitor_block 归一（B210 块即 dict；sim 块为 (samples, meta) 元组转
    块 dict，ts 以主机单调钟毫秒盖戳——rx_ts 块号非毫秒域）后 yield，绝不可
    把整个返回值当单块传下游；replay 旧契约为单块
    dict（耗尽恒 []），按单块直通兼容。空返回记一次空读并继续轮询，连续空读
    达 _MONITOR_EMPTY_READ_LIMIT 判源耗尽自然收尾（不抛——耗尽注由 _advance
    的 StopIteration 路径记 'monitor_source_exhausted'）。record=True 时每块
    同步入 tee_queue 供录制路消费（流式 tee：块到达即喂 capture 又可落录制）。
    """
    def _tee_rec(block: dict) -> None:
        if not state["record"]:
            return
        max_rec = state.get("max_recording_blocks")
        if max_rec is not None and state["recorded_blocks"] >= max_rec:
            return
        state["recorded_blocks"] += 1
        state["tee_queue"].append(block)

    prewindow = state.get("prewindow_blocks")
    while isinstance(prewindow, list) and prewindow:
        block = prewindow.pop(0)
        # 前置块已归一：ts 原值直用（不重盖），录制 tee 路径与后端块一致。
        _tee_rec(block)
        yield block

    read = state["read_samples"]
    empty_reads = 0
    while True:
        result = read()
        if isinstance(result, list):
            blocks: list = result
        elif result:
            blocks = [result]  # replay 单块 dict / 未知单块形状透传（capture 拒）
        else:
            blocks = []  # []/{}/None——记一次空读
        if not blocks:
            empty_reads += 1
            if empty_reads >= _MONITOR_EMPTY_READ_LIMIT:
                return
            continue
        empty_reads = 0
        for raw_block in blocks:
            block = _as_monitor_block(raw_block)
            _tee_rec(block)
            yield block


def _caller_supplied_facts(ctx: dict) -> bool:
    """调用方是否在 ctx 里自带录制 facts（ctx['facts'] 为 dict）——自带路径本函数不替它改 facts。"""
    return isinstance(ctx.get("facts"), dict)


def _fill_kpi_source(ctx: dict, facts: dict, dut_source: str) -> None:
    """逐档 KPI 的被测源回填（R189，演进轮⑭ B109）：场景没声明 dut.source 时用本函数
    已校验的被测源名。

    facts['kpi_source'] 由 build_recording_facts 取场景 dut.source——被测源经
    ctx['dut'] 直给（场景不带 dut）时取不到，为 None。写入层对 None 的口径是不写
    任何 KPI 键、计数 0（不猜成 sim）；回填是为了让这类 run（真机轮的 esp32／nrf24）
    的录音标注带上正确来源。dut_source 是本函数阶段 A 解析并校验过的源名
    （ctx['dut']['source']，必属 _DUT_SOURCES）；场景已声明的（非 None）不覆盖。
    调用方自带 facts 的既有路径不动。
    """
    if _caller_supplied_facts(ctx) or facts.get("kpi_source") is not None:
        return
    facts["kpi_source"] = dut_source


def _start_recording_window(state: dict, ctx: dict, facts: dict) -> None:
    """真机（b210）录音的录制窗口登记（R188，演进轮⑭ B109）：起点取采集开始时刻。

    facts['window'] 沿既有形状 {"start_ts", "end_ts"}（主机单调毫秒），由本函数在
    facts 组装之后**直接写进 facts**——不经 build_recording_facts 的 _valid_window：
    此刻终点未到，只能先记成 end_ts == start_ts（两键皆数值即被 annotate_truth_labels
    视作有效窗），而 _valid_window 会把 end≤start 的窗规范化成 None。两段式：
    - 此处（进入录制分支前，同一把统一单调钟 time.monotonic()*1000.0）记起点，
      终点先等于起点。写入层的前置干跑（annotate_truth_labels）在采集循环之前
      就据此建 captures——jam:window_start_ts 自此非空；各档标注初值随之成为
      "非零起点＋0 计数"，收尾回填重算，初值不进落盘 meta；
    - 采集收束处（_recording_stream，收尾块已排空、流返回之前）由
      _close_recording_window 把 end_ts 补成采集结束时刻——早于写入层收尾读
      facts['window']（块无 ts 时的窗口回退）。
    只对 facts['backend'] == "b210" 生效：sim／replay 录音的 window 一旦有效，
    captures 会写 window_start_ts，meta 就不再是"与改前逐字相同"（R188 验收）
    ——这两类路径 facts['window'] 保持 None。调用方在 ctx 里自带 facts
    （ctx['facts']）的既有路径不动，不替它写窗口。
    """
    if _caller_supplied_facts(ctx) or facts.get("backend") != "b210":
        return
    start_ts = time.monotonic() * 1000.0
    window = {"start_ts": start_ts, "end_ts": start_ts}
    facts["window"] = window
    state["recording_window"] = window  # 与 facts['window'] 同一对象（收束处补终点）


def _close_recording_window(state: dict) -> None:
    """录制窗口收束：end_ts 补成采集结束时刻（同一把统一单调钟）；无窗口即空操作。"""
    window = state.get("recording_window")
    if window is not None:
        window["end_ts"] = time.monotonic() * 1000.0


def _recording_stream(state: dict) -> Iterator[dict]:
    """录制路驱动流：write_sigmf_recording 的每次迭代 = 一个采集 tick。

    先排空 tee_queue（含收尾块），再推进 tick（DUT 拉取 + 监测块拉取/处理），
    采集 done 后收束——录制写迭代即采集主循环（同流分叉，无需先整体缓冲。
    收束处（收尾块已排空、流返回之前）补记真机录制窗口的终点（R188：两段式
    见 _start_recording_window）。
    """
    while True:
        if state["tee_queue"]:
            yield state["tee_queue"].pop(0)
            continue
        if state["done"]:
            _close_recording_window(state)
            return
        _advance(state)


def _advance(state: dict) -> None:
    """单采集 tick：停检 → DUT 拉一样本归一落盘 → 停检 → 监测拉一块处理。

    停检在每路拉取之间（协作停惰性：不再多读一个块）；任一路异常直接上抛
    （由 record_run_streams 统一先停发射再透传）；单路耗尽记注继续另一路；
    caps 到顶置 done 停采不抛。

    R176（演进轮⑭ 2026-11-25）：kpi 行按 KPI_HEADER 写满 12 格——既有 8 格
    逐字不变，尾部四格取归一行的 sent_delta/lost_delta/err_delta（经 _cell，
    缺键→空）与 exposed（经 _exposed_cell：None→空、True→"1"、False→"0"）。
    """
    if state["done"]:
        return
    if _stop_requested(state["stop"]):
        _note(state, NOTE_COOPERATIVE_STOP)
        state["done"] = True
        return
    # 若发射窗前置缓冲（tx_window_blocks，已在内存）尚有存量，先快速消费写盘再切入
    # 实时串口/后端交错拉取：避免每块被真串口 0.5s 帧节拍卡住而受 max_seconds 截断
    # （仅遗留前 3.9s/61 块）；消费期间仍逐块停检与计入 max_monitor_blocks 总预算。
    if state.get("prewindow_blocks") and not state["mon_done"]:
        try:
            spec_block = next(state["capture_gen"])
        except StopIteration:
            state["mon_done"] = True
            _note(state, NOTE_MONITOR_EXHAUSTED)
        else:
            _process_monitor_block(state, spec_block)
            if state["monitor_blocks"] >= state["max_monitor_blocks"]:
                _note(state, NOTE_MONITOR_CAPPED)
                state["done"] = True
                return
        if state["dut_done"] and state["mon_done"]:
            state["done"] = True
        return
    # B91 现场快通道（护栏下沉）：max_seconds 到点收束——record/非 record 两
    # 分支共用 _advance（此前护栏只挂非录制分支 while，录制分支卡监测块
    # 迭代 200s+ 实锤）；到点置 done+记注（防失控上限族：行数/块数/时长）。
    _dl = state.get("_max_seconds_deadline")
    if _dl is not None and time.monotonic() > _dl:
        state["done"] = True
        _note(state, "max_seconds_reached")
        return

    if not state["dut_done"]:
        try:
            raw_sample = next(state["dut_gen"])
        except StopIteration:
            if getattr(state["dut_gen"], "per_tick_idle", False):
                # A1/R158：serial 源本 tick 无帧（静默口）——per-tick 空≠真耗尽：
                # 不置 dut_done、不记耗尽注，tick 继续监测路/停检（静默口不卡死
                # 编排；帧到达后下一 tick 照常消费）。
                pass
            else:
                # 单路耗尽（sim 事件尽 / lines 行流尽 / serial 读线程无错收尾）：
                # 正常收尾记注，继续其余路。
                state["dut_done"] = True
                _note(state, NOTE_DUT_EXHAUSTED)
        else:
            row = normalize_kpi(raw_sample, state["dut_source"])
            if state["dut_source"] == "sim":
                # 走查环 F2 修复：sim 源样本自带合成仿真钟（0/+100ms…）与
                # append_event 事件钟（time.monotonic 毫秒）不同域——开窗/对齐
                # 无样本相交。此处以主机单调钟毫秒盖戳（与事件/监测块同域，
                # _as_monitor_block 同式），原仿真钟不丢失口径：样本序即事件序
                # （生成器逐事件顺序产出），溯源归 kpi.csv 行序。
                row["timestamp_ms"] = time.monotonic() * 1000.0
            state["kpi_writer"].writerow(
                [
                    _cell(row["timestamp_ms"]),
                    _cell(row["link"]),
                    _cell(row["source"]),
                    _cell(row["per"]),
                    _cell(row["judge_per"]),
                    _cell(row["rssi_dbm"]),
                    _cell(row["retries"]),
                    _cell(row["meta"].get("per_note")),
                    # R176（演进轮⑭ 2026-11-25）：尾部四列——三格窗增量原值（缺键
                    # →空）与帧暴露格（None→空、True→"1"、False→"0"）。
                    _cell(row.get("sent_delta")),
                    _cell(row.get("lost_delta")),
                    _cell(row.get("err_delta")),
                    _exposed_cell(row.get("exposed")),
                ]
            )
            if state.get("kpi_file") is not None:
                state["kpi_file"].flush()
            state["kpi_rows"] += 1
            state["kpi_rows_list"].append(row)
            if state["kpi_rows"] >= state["max_kpi_rows"]:
                _note(state, NOTE_KPI_CAPPED)
                state["done"] = True
                return

    if _stop_requested(state["stop"]):
        _note(state, NOTE_COOPERATIVE_STOP)
        state["done"] = True
        return

    if not state["mon_done"]:
        try:
            spec_block = next(state["capture_gen"])
        except StopIteration:
            state["mon_done"] = True
            _note(state, NOTE_MONITOR_EXHAUSTED)
        else:
            _process_monitor_block(state, spec_block)
            if state["monitor_blocks"] >= state["max_monitor_blocks"]:
                _note(state, NOTE_MONITOR_CAPPED)
                state["done"] = True
                return

    if state["dut_done"] and state["mon_done"]:
        state["done"] = True


def _process_monitor_block(state: dict, block: dict) -> None:
    """一个谱块 → monitor.csv bin 行 + compute_spectrum_stats 统计行（jsonl）。

    走查环 F2（2026-11-06）首块收窄声明落盘：capture 首块附 'plan' 键
    （enforce_bandwidth_limit 全量计划 segments/limited/note），此前本函数只取
    timestamp_ms/overflow/bins 三键丢弃 plan——收窄声明（bandwidth_narrowed+
    实际窗）只活在内存层、全管线无消费者不落任何产物（user-guide 已知限制
    17 / 演示手册承诺「plan 首块声明+实际窗」对用户不可观测）。现首块携 plan
    且 note 非 None（真收窄）时把声明就近附到该块统计行（即
    monitor_stats.jsonl 首行）：plan_note=收窄口径全文（含 bandwidth_narrowed
    与实际窗）、plan_limited、plan_actual_band_mhz=各段实际窗 covers；
    note 为 None（未收窄）不附任何键——既有行形态零噪声零回归。
    """
    ts = block.get("timestamp_ms")
    confidence = "overflow" if block.get("overflow") else "ok"
    bins = block.get("bins") or []
    # B93 补审 F2：子扫段标注随 bin 行落盘（capture 块级 subscan_segment/
    # subscan_center_mhz——修前 _process_monitor_block 丢弃两键，段信息只活
    # 在 monitor_stats.jsonl 首行 plan 里，R165"monitor.csv 逐段标注"验收面失效）。
    # 非子扫轮次两键缺省 → 空串列（旧行形态前四列逐字兼容）。
    segment_cell = _cell(block.get("subscan_segment"))
    center_cell = _cell(block.get("subscan_center_mhz"))
    for bin_row in bins:
        state["monitor_writer"].writerow(
            [
                _cell(ts),
                _cell(bin_row.get("freq_mhz")),
                _cell(bin_row.get("power_db")),
                confidence,
                segment_cell,
                center_cell,
            ]
        )
    state["monitor_blocks"] += 1
    state["monitor_ts"].append({"timestamp_ms": ts})

    window: dict = {"bins": list(bins), "timestamp_ms": ts}
    if state["reference"] is not None:
        window["reference"] = state["reference"]
    stats_row = compute_spectrum_stats(window, state["reference"])
    # 走查环 F2：plan 只附 capture 首块（block_index==0）——声明至多附一行；
    # note None（未收窄）不附键，保持既有行形态。
    plan = block.get("plan")
    if isinstance(plan, dict) and plan.get("note") is not None:
        stats_row["plan_limited"] = bool(plan.get("limited"))
        stats_row["plan_note"] = str(plan["note"])
        segments = plan.get("segments")
        if isinstance(segments, list):
            stats_row["plan_actual_band_mhz"] = [
                list(seg["covers"])
                if isinstance(seg, dict) and "covers" in seg
                else None
                for seg in segments
            ]
    state["stats_file"].write(
        json.dumps(_jsonable(stats_row), ensure_ascii=False) + "\n"
    )
    if state.get("monitor_file") is not None:
        state["monitor_file"].flush()
    state["stats_file"].flush()
    state["stats_rows"] += 1


def _read_events_jsonl(run_dir: str) -> list:
    """events.jsonl 读回（jam_events/events_sink 均缺省时的对齐兜底）。

    逐行解析，坏行/非 dict 行跳过不抛（对齐兜底尽力而为，事件真值的写路径
    归 append_event）。
    """
    path = os.path.join(run_dir, "events.jsonl")
    rows: list = []
    if not os.path.isfile(path):
        return rows
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                rows.append(parsed)
    return rows


def _alignment_events(ctx: dict, run_dir: str) -> list:
    """对齐事件源解析：ctx['jam_events'] > ctx['events_sink'] > events.jsonl 读回。

    共享 list 在采集收尾后快照（各写方已同步 append 完）；对齐源统一 ts_ms
    主机单调毫秒域（与 sim 元组块归一盖戳 / kpi 样本钟同域）：事件优先取
    'ts_ms' 键，缺键时以 'ts'（append_event 权威盖戳键，同主机单调域）兜底
    映射；非 dict / 非有限 ts 条目防御性剔除（compute_alignment_error 的
    严格校验归其自有用例，编排层不替抛）。本函数不覆盖调用方事件数据——
    域统一由"优先 ts_ms + ts 兜底"的取值口径达成。
    """
    source = ctx.get("jam_events")
    if not isinstance(source, list):
        source = ctx.get("events_sink")
    if not isinstance(source, list):
        source = _read_events_jsonl(run_dir)
    events: list = []
    for entry in source:
        if not isinstance(entry, dict):
            continue
        if "ts_ms" not in entry and "ts" in entry:
            entry = {**entry, "ts_ms": entry["ts"]}
        if _finite_number(entry.get("ts_ms")):
            events.append(entry)
    return events


def _write_stop_bookkeeping(ctx: dict, run_dir: str) -> dict:
    """协作停记帐事件：append_event 落 events.jsonl 并镜像 events_sink。

    本函数唯一的 events.jsonl 写入（streams_stopped 是运行边界事实，非注入
    事件重复）；写失败 EventWriteError 由调用路径走停发射铁律。
    """
    line = append_event(
        run_dir,
        {
            "type": "streams_stopped",
            "reason": NOTE_COOPERATIVE_STOP,
            "origin": "record_run_streams",
        },
    )
    sink = ctx.get("events_sink")
    if isinstance(sink, list):
        sink.append(line)
    return line


def append_kpi_rows(run_dir: object, rows: list) -> int:
    """归一 KPI 行逐行追加 run_dir/kpi.csv（列映射 KPI_HEADER），返回写入行数。

    走查环 F2 配套（2026-10-14）：gb 判据路窗口样本此前只活在判据聚合里不落
    kpi.csv（采集阶段 record_run_streams 以 'w' 重写后三元曲线开窗只剩末窗样本
    ——各 power_step 窗普遍无判据样本）。本函数供 run_demo._execute_stage 在
    采集重写后按 ctx['judge_kpi_sink'] 重追加（与 distance 档行同款"就近补写"
    口径）；rows 元素为 normalize_kpi 归一行（timestamp_ms/link/source/per/
    judge_per/rssi_dbm/retries/meta.per_note——None → 空串）。文件不存在/为空
    先补 KPI_HEADER；run_dir 为 None 或 rows 非 list/为空 → 0（不抛）。

    R176（演进轮⑭ 2026-11-25）：每行按 KPI_HEADER 写满 12 格——既有 8 格逐字
    不变，尾部四格取行的 sent_delta/lost_delta/err_delta（经 _cell，缺键→空）
    与 exposed（经 _exposed_cell：None→空、True→"1"、False→"0"）。
    """
    if run_dir is None or not isinstance(rows, list) or not rows:
        return 0
    owner = os.fspath(run_dir)
    path = os.path.join(owner, KPI_FILENAME)
    need_header = not os.path.exists(path) or os.path.getsize(path) == 0
    written = 0
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if need_header:
            writer.writerow(KPI_HEADER)
        for row in rows:
            if not isinstance(row, dict):
                continue
            meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
            writer.writerow(
                [
                    _cell(row.get("timestamp_ms")),
                    _cell(row.get("link")),
                    _cell(row.get("source")),
                    _cell(row.get("per")),
                    _cell(row.get("judge_per")),
                    _cell(row.get("rssi_dbm")),
                    _cell(row.get("retries")),
                    _cell(meta.get("per_note")),
                    # R176（演进轮⑭ 2026-11-25）：尾部四列——三格窗增量原值（缺键
                    # →空）与帧暴露格（None→空、True→"1"、False→"0"）。
                    _cell(row.get("sent_delta")),
                    _cell(row.get("lost_delta")),
                    _cell(row.get("err_delta")),
                    _exposed_cell(row.get("exposed")),
                ]
            )
            written += 1
    return written


def _tx_window_ts(ctx: dict) -> list:
    """发射窗块拉取时刻清单（到达序，N3）：ctx['tx_window_blocks'] 逐块取 ts。

    块到达序即样本轴真值（R88 布局：窗内块在录制文件头、窗后噪声块在尾）——
    录制写入层凭此把各档 ts 定位到窗内块区间回填标注（不再按窗口首末 ts 线性
    映射到全文件；旧口径在该布局下把标注推到窗后噪声区，见 annotate_truth_labels
    _backfill_annotation_spans 块口径 docstring）。只收**前缀连续**的有限 ts 块
    （dict 形状+有限 ts；首个不合格块起截断——清单序=文件头块序，中途缺块后续
    错位比截断更糟）；ctx 无键/非 list/全不合格 → []（写入层回退线性口径）。
    """
    blocks = ctx.get("tx_window_blocks")
    if not isinstance(blocks, list):
        return []
    ts_values: list = []
    for block in blocks:
        if not isinstance(block, dict):
            break
        ts = block.get("ts")
        if not _finite_number(ts):
            break
        ts_values.append(float(ts))
    max_rec = ctx.get("max_recording_blocks")
    if isinstance(max_rec, int) and not isinstance(max_rec, bool) and max_rec > 0:
        return ts_values[:max_rec]
    return ts_values


def _recording_ctx(ctx: dict, run_dir: str, backend: object) -> dict:
    """录制路 ctx：run_dir + facts（显式 dict 直用，缺省按场景/选择/事件重建）。

    R106：不再以 sample_rate=1.0 之类的编造值降级——显式 facts（ctx['facts']）
    为 dict 时原样使用；否则读 run_dir/events.jsonl（缺失/坏行跳过，功率档真值
    来自 ladder/distance 已落盘事件），交 shared build_recording_facts 按
    scenario/selection/clock_ref/events 组装。必填事实缺失（如场景无
    fs/sample_rate*）→ build_recording_facts 的 ValueError 如实上抛（录制失败
    走停发射语义，绝不落假采样率）。backend 参数保留签名兼容（实际后端名已由
    selection 承载）。

    N3（走查环2）：ctx 增 'tx_window_ts'=发射窗块拉取时刻清单（到达序，
    _tx_window_ts 提取，可空）——写入层按块到达序回填标注样本轴（旧「窗口
    首末 ts 线性映射」在 R88 布局下把标注推到窗后噪声区）；空清单=回退线性。
    """
    facts = ctx.get("facts")
    if not isinstance(facts, dict):
        facts = build_recording_facts(
            scenario=ctx.get("scenario"),
            selection=ctx.get("selection"),
            clock_ref=ctx.get("clock_ref"),
            events=_read_events_jsonl(run_dir),
        )
        # run_id 兜底用运行目录名（build 只拿到 scenario/selection，无 run_dir）。
        if not facts.get("run_id") or facts.get("run_id") == "run":
            facts = dict(facts)
            facts["run_id"] = os.path.basename(run_dir.strip(os.sep)) or "run"
    return {
        "run_dir": run_dir,
        "facts": facts,
        "tx_window_ts": _tx_window_ts(ctx),
    }


def record_run_streams(
    ctx: dict, max_kpi_rows: int = 10000, max_monitor_blocks: int = 1000,
    max_seconds: float | None = None,
) -> dict:
    """三路采集编排：DUT-KPI ∥ 监测谱 ∥ 注入事件，统一单调钟盖戳+对齐落盘。

    输入: ctx——{'run_dir': 已存在运行目录, 'backend': 具备 read_samples 的监测
          后端（错误路径经 stop_transmit_safely 停发射）, 'scenario': 样式/
          freq/power 参数（录制 facts 降级素材、sim 信号电平）, 'dut':
          {'source': 'esp32'|'nrf24'|'sim', 'serial_config': 真链路配置,
          'events'/'model_params'/'samples_per_event': sim 配置}, 'monitor':
          采集参数 dict（平铺或 {'params': …} 外包裹，透传
          capture_monitor_spectrum，须含 target_band）, 'reference': 统计参考
          （可缺——缺省 power_only 口径）, 'record': IQ 录制开关, 'stop':
          {'flag': bool} 协作停（可缺）, 'sim_events': sim 注入事件源,
          'jam_events': 对齐共享事件 list（缺省回落 events_sink/events.jsonl）,
          'events_sink': 事件镜像 list, 'facts': 录制标注素材（可缺——缺省
          按场景/事件重建；真机（b210）录音另带录制窗口 window，场景没声明
          被测源时 kpi_source 取 ctx['dut']['source']；自带时不改）,
          'run_token': 停发射运行级幂等 token（可缺）,
          'tx_window_blocks': R88 发射窗前置已归一监测块 list（可缺——
          _tee_backend_stream 前置消费，ts 不重盖）}；
          max_kpi_rows / max_monitor_blocks：防失控上限（到顶停采不抛）。
    输出: {'kpi_rows': int, 'monitor_blocks': int, 'stats_rows': int,
          'alignment': compute_alignment_error 结果, 'recording':
          write_sigmf_recording 结果|None, 'streams_note': [状态注…]}；
          副产物 run_dir 下 kpi.csv / monitor.csv / monitor_stats.jsonl
          （record=True 另有 recordings/ SigMF 对与协作停记帐 events.jsonl 行）。
    错误: ctx 形状错（非 dict / 缺 run_dir / dut 缺源 / sim 缺事件源 / 真链路
          缺 serial_config / monitor 参数坏 / caps 非正 int）→ ValueError（启动
          前直抛，不停发射）；采集期任一路异常（LinkError/BackendError/
          EventWriteError/StorageError/KpiError 等）→ 先 stop_transmit_safely
          再原样透传（安全铁律）。
    """
    # ---------- 阶段 A：形状校验 + 三路源构建（纯 ValueError，链路未启） ----------
    if not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict，收到 {type(ctx).__name__}")
    max_kpi_rows = _positive_int(max_kpi_rows, "max_kpi_rows")
    max_monitor_blocks = _positive_int(max_monitor_blocks, "max_monitor_blocks")

    run_dir_raw = ctx.get("run_dir")
    if run_dir_raw is None or not isinstance(run_dir_raw, (str, os.PathLike)):
        raise ValueError(
            f"ctx['run_dir'] 缺失或非路径（str|PathLike），收到 {run_dir_raw!r}"
        )
    run_dir = os.fspath(run_dir_raw)
    if not run_dir.strip():
        raise ValueError("ctx['run_dir'] 为空路径，无法定位三路落盘文件")
    if not os.path.isdir(run_dir):
        raise ValueError(f"ctx['run_dir'] 不是已存在目录: {run_dir}")

    backend = ctx.get("backend")
    read_samples = getattr(backend, "read_samples", None) if backend is not None else None
    if not callable(read_samples):
        raise ValueError("ctx['backend'] 缺失或不具备 read_samples（监测路 IQ 块源）")

    dut = ctx.get("dut")
    if not isinstance(dut, dict):
        raise ValueError(
            f"ctx['dut'] 必须为 dict（source/serial_config/events…），"
            f"收到 {type(dut).__name__}"
        )
    dut_source = dut.get("source")
    if dut_source not in _DUT_SOURCES:
        raise ValueError(
            f"ctx['dut']['source'] 必须为 {_DUT_SOURCES} 之一，收到 {dut_source!r}"
        )

    monitor_cfg = ctx.get("monitor")
    if monitor_cfg is None:
        monitor_params: dict = {}
    elif isinstance(monitor_cfg, dict):
        # 平铺形状与 {'params': …} 外包裹形状均收（params 透传 capture）。
        nested = monitor_cfg.get("params")
        monitor_params = nested if isinstance(nested, dict) else monitor_cfg
    else:
        raise ValueError(
            f"ctx['monitor'] 必须为 dict（采集参数透传 capture_monitor_spectrum），"
            f"收到 {type(monitor_cfg).__name__}"
        )

    scenario = ctx.get("scenario") if isinstance(ctx.get("scenario"), dict) else {}
    stop_holder = ctx.get("stop")
    if stop_holder is not None and not isinstance(stop_holder, dict):
        stop_holder = None  # 非 dict 形状忽略（协作停凭据缺省不生效，不抛）

    # R88 发射窗采集缓冲：已归一监测块 list（可缺——缺省/非 list 均为空前置）。
    tx_window_blocks = ctx.get("tx_window_blocks")

    # DUT 路生成器（drive_*/simulate 均在调用点急切校验，坏参数此刻 ValueError）。
    if dut_source == "sim":
        sim_events = ctx.get("sim_events")
        if sim_events is None:
            sim_events = dut.get("events")
        if sim_events is None:
            raise ValueError(
                "source='sim' 需要注入事件源：ctx['sim_events']（或 ctx['dut']['events']）"
                "须为 Iterable[dict]（调用方构造）"
            )
        sim_ctx = None
        if "signal_power_db" in scenario:
            sim_ctx = {"signal_power_db": scenario["signal_power_db"]}
        dut_gen = simulate_link_degradation(
            sim_events,
            model_params=dut.get("model_params"),
            ctx=sim_ctx,
            samples_per_event=dut.get("samples_per_event", 3),
        )
    else:
        serial_config = dut.get("serial_config")
        if not isinstance(serial_config, dict):
            raise ValueError(
                f"source={dut_source!r} 需要 ctx['dut']['serial_config']（dict），"
                f"收到 {serial_config!r}"
            )
        # B91 单例共享（快速通道）：ctx 缓存的串口流实例优先（判据路/采集路
        # 共用一实例防双开同口；首消费方实例化写回——tuple(实例, source) 形态）。
        shared = ctx.get("dut_serial_stream")
        if isinstance(shared, tuple) and shared[1] == dut_source:
            dut_gen = shared[0]
        else:
            driver = drive_esp32_link if dut_source == "esp32" else drive_nrf24_link
            # ctx 整体透传：drive 取 backend/run_token 停发射凭据（token 缺省自生成
            # 写回 ctx，与本函数错误路径同 token 幂等——不重复实停）。
            dut_gen = driver(serial_config, ctx)
            ctx["dut_serial_stream"] = (dut_gen, dut_source)

    state: dict = {
        "_max_seconds_deadline": (
            time.monotonic() + max_seconds
            if isinstance(max_seconds, (int, float)) and max_seconds > 0
            else None
        ),
        "backend": backend,
        "read_samples": read_samples,
        "record": bool(ctx.get("record", False)),
        "recorded_blocks": 0,
        "max_recording_blocks": (
            ctx["max_recording_blocks"]
            if isinstance(ctx.get("max_recording_blocks"), int)
            and not isinstance(ctx.get("max_recording_blocks"), bool)
            and ctx["max_recording_blocks"] > 0
            else None
        ),
        "stop": stop_holder,
        "reference": ctx.get("reference"),
        "dut_source": dut_source,
        "dut_gen": dut_gen,
        "dut_done": False,
        "capture_gen": None,
        "mon_done": False,
        "done": False,
        "notes": [],
        "noted": set(),
        "tee_queue": [],
        # R88 发射窗前置块（tap_tx_window_blocks 缓冲）：已归一块 dict list
        # （ts=拉取时刻主机单调毫秒——_tee_backend_stream 前置消费不重盖）；
        # 浅拷贝取入 state（弹出式消费不动调用方 ctx 列表）；非 list/缺键 → 空。
        "prewindow_blocks": (
            list(tx_window_blocks) if isinstance(tx_window_blocks, list) else []
        ),
        "kpi_rows": 0,
        "kpi_rows_list": [],
        "monitor_blocks": 0,
        "monitor_ts": [],
        "stats_rows": 0,
        "max_kpi_rows": max_kpi_rows,
        "max_monitor_blocks": max_monitor_blocks,
        "kpi_writer": None,
        "kpi_file": None,
        "monitor_writer": None,
        "monitor_file": None,
        "stats_file": None,
    }

    # 监测路（capture 构造即校验计划/参数：坏 target_band 等此刻 ValueError）。
    # 域三十二 R139 监测谱轴如实：调 capture 前注入 backend 真实采集参数
    # （sample_rate→device_bw_mhz、freq_hz→center_mhz，setdefault——场景显式键
    # 优先；replay/鸭子后端无属性不注入沿缺省），谱轴绑定真实 fs。
    # 授权轮 2026-11-17：center 注入源改**场景 freq_hz 优先**（ctx 场景键）——
    # GB 判据段子扫换频会改写 backend.freq_hz，采集段注入旧口径读到被改写的 LO
    # （R165 真机实证子扫窗平移 −1.5MHz），场景键=R139"LO 中心"语义正源。
    monitor_params = _inject_backend_monitor_truth(
        monitor_params, backend, scenario_freq_hz=ctx.get("scenario_freq_hz")
    )
    state["capture_gen"] = capture_monitor_spectrum(
        None, _tee_backend_stream(state), monitor_params
    )

    # ---------- 阶段 B：采集（任一异常先停发射再透传；finally 收生成器） ----------
    recording_result = None
    try:
        with open(
            os.path.join(run_dir, KPI_FILENAME), "w", newline="", encoding="utf-8"
        ) as kpi_file, open(
            os.path.join(run_dir, MONITOR_FILENAME), "w", newline="", encoding="utf-8"
        ) as monitor_file, open(
            os.path.join(run_dir, MONITOR_STATS_FILENAME), "w", encoding="utf-8"
        ) as stats_file:
            state["kpi_file"] = kpi_file
            state["kpi_writer"] = csv.writer(kpi_file)
            state["kpi_writer"].writerow(KPI_HEADER)
            kpi_file.flush()
            state["monitor_file"] = monitor_file
            state["monitor_writer"] = csv.writer(monitor_file)
            state["monitor_writer"].writerow(MONITOR_HEADER)
            monitor_file.flush()
            state["stats_file"] = stats_file

            if state["record"]:
                # 流式 tee：录制写迭代驱动采集主循环（块到达即喂 capture 又落录制）。
                # R188（演进轮⑭ B109）：录制 ctx 先于采集组装——真机（b210）录音的
                # 录制窗口在此刻登记起点、采集收束处补终点（两段式见
                # _start_recording_window）；录制写迭代驱动采集的结构不变。
                # R189：场景没声明被测源时 kpi_source 回填本函数校验过的 dut_source。
                record_ctx = _recording_ctx(ctx, run_dir, backend)
                _fill_kpi_source(ctx, record_ctx["facts"], dut_source)
                _start_recording_window(state, ctx, record_ctx["facts"])
                recording_result = write_sigmf_recording(
                    _recording_stream(state), record_ctx
                )
            else:
                while not state["done"]:
                    _advance(state)
            state["kpi_file"] = None
            state["monitor_file"] = None
            state["stats_file"] = None

        if NOTE_COOPERATIVE_STOP in state["noted"]:
            _write_stop_bookkeeping(ctx, run_dir)

        alignment = compute_alignment_error(
            {
                "events": _alignment_events(ctx, run_dir),
                "kpi": [
                    {"timestamp_ms": row.get("timestamp_ms")}
                    for row in state["kpi_rows_list"]
                    if _finite_number(row.get("timestamp_ms"))
                ],
                "monitor": [
                    row for row in state["monitor_ts"] if _finite_number(row.get("timestamp_ms"))
                ],
            }
        )
    except Exception as exc:  # noqa: BLE001 - 安全铁律：先停发射再原样透传
        stop_transmit_safely(
            backend,
            context={
                "origin": "record_run_streams",
                "reason": "stream_error",
                "error": f"{type(exc).__name__}: {exc}",
            },
            run_token=ctx.get("run_token"),
        )
        raise
    finally:
        # 协作停/异常路径统一 drain：两路生成器 close（close 失败不得掩盖主结果）。
        for gen in (state["dut_gen"], state.get("capture_gen")):
            close = getattr(gen, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    return {
        "kpi_rows": state["kpi_rows"],
        "monitor_blocks": state["monitor_blocks"],
        "stats_rows": state["stats_rows"],
        "alignment": alignment,
        "recording": recording_result,
        "streams_note": list(state["notes"]),
    }
