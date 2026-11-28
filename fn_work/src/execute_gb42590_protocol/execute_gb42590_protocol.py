"""GB 42590 §5.11 协议编排：样式合成+带宽校验→基线放行→功率阶梯→P_crit 登记——B13 顶层，R23。

调用方：run_demo / serve_console（国标测法编排——与 B12 三路采集 record_run_streams
合体即完整测评闭环）。重写规约与签名意图详见 fn_docs/responsibility.md R23。

顺序化口径（本函数与 record_run_streams 的分工，文档注明）：
- 基线窗口（阶段②）经 record_run_streams 采无干扰段：backend 不发射、jam 事件流
  置空（baseline_ctx['jam_events']=[] 口径见证），kpi.csv 即基线 KPI 行，
  max_kpi_rows 钳基线窗口行数；
- 阶梯判据（阶段③）本函数自管采集（顺序模型，不起线程/后台协作者）：按
  ctx['dut'] 起 DUT 源（sim→simulate_link_degradation；真链路→drive_esp32_link /
  drive_nrf24_link），failure_cb 每档拉 judge_min_samples 个样本→normalize_kpi
  归一→聚合 compute_per→check_failure（EN 300 328 口径 PER≥阈值判失效）；
- 监测谱/录制路不在本函数（GB 判据只看链路 KPI）：run_demo 的 record_run_streams
  另行跑监测/录制，与本函数各司其职。

阶段编排：
① 样式合成与带宽校验：噪声/单音/多音（多音=composite 两单音，分量频偏
  ±tone_separation_hz/2），其余配方样式（sweep/chirp/pulse/partial_band）经
  别名/直名透传 synthesize_style；R138（域三十一）发射时长旋钮接线：合成参数
  未显式携带 n_samples 时经 resolve_tx_n_samples 三档解析（显式 n_samples >
  round(显式 duration_s×fs) > round(dwell_s×fs)，>2^26 或源非正→发射前
  ProtocolError；三源全无→回落配方缺省）注入 params['n_samples']；带宽类样式
  （bandlimited_noise/partial_band/
  chirp/sweep/composite）对 scenario['victim_bw_hz'] 校验干扰带宽≥链路带宽，
  不足→ProtocolError（附 jam_bw_hz/victim_bw_hz 两值）——R162（域三十七）
  例外：partial_band 声明 fraction<1 部分带占用合法不拒，protocol_start
  事件增 partial_band_occupied 键（jam_bw_hz/victim_bw_hz/占比%——报告口径
  脚注"部分频带占用 N%"数据源）；单音（tone）/脉冲
  （pulse）窄带/时域样式不适用该校验（口径豁免）；victim_bw_hz 缺失→校验跳过
  并在汇总 note 如实注记；StyleError（合成域错）包装为 ProtocolError（发射前）。
② 基线：record_run_streams 采无干扰窗口→run_baseline_check；不放行→中止返回
  {'status':'baseline_rejected', …}（不抛——退出码语义归调用方）；sim 源基线
  事件缺省自动生成中性无干扰事件（jsr 取 scenario['baseline_jsr_db'] 缺省
  −100dB），也可经 ctx['baseline_sim_events']/ctx['dut']['baseline_events'] 直给。
③ 阶梯：R137（域三十一）每档重发——开场单次 start_tx 已移除，iq 仍只合成一次
  （波形与档无关，功率由每档衰减档承担）；构造 rung_tx_cb=start_tx([iq],
  **tx_kwargs) 闭包传入 run_power_ladder，每档在 set_channel_attenuation 之后、
  power_step 事件之前发射一次（GB 缺省 −5dB 起 5dB 步、0dBm 红线截断；
  failure_cb=KPI 判据；dwell 透传；ladder 收尾自停发射；每档发射异常经
  rung_tx_cb 透传→ladder「先停发射再透传」链兜底）。R88 交错缝口径：ladder
  调用前调 tap_tx_window_blocks(ctx) 装配发射窗监测采集（首档发射发生在装配
  后=窗覆盖每档；能力探测只读；装配若抛错→先停发射再透传；启用白名单
  capabilities kind ∈ {sim,b210}，replay/无
  backend 返回 None）——装配非 None 则 ladder 调用传 dwell_cb=tap_kit['dwell_cb']
  （dwell 分片停检+逐 tick 拉 read_samples 块归一盖戳入 ctx['tx_window_blocks']，
  采集阶段 record_run_streams 前置消费），None 则不传 dwell_cb（调用保持现状）。
④ 判据首次触发即 record_failure_level 记 P_crit（仅首次——R200 阶梯不再失效即停，
  触发后继续扫描，之后各档再触发不改写首个超阈档）：jsr 取 ctx['jsr_est']（数值或
  {'jsr_db': …} dict）→lookup_jsr(ctx['gain_calibration']) 兜底→两路皆缺则条目
  记 unknown（record_failure_level 的 missing_fields 口径）；实达电平按
  「满增益 0dBm − 实达衰减」口径换算（ladder 组合的 achieved_db 是衰减量）。
⑤ 汇总 {'status': 'completed'|'baseline_rejected'|'failed', 'plan',
  'failure_levels': [条目], 'steps_executed', 'baseline', 'stopped_at', 'note',
  'comparable_levels', 'levels_scanned', 'stopped_early'}；判据永不触发走完计划/
  truncated/max_steps 均 status='completed'（note 标未失效）；判据触发过即 'failed'
  （含义＝链路在某一档失效，不是运行失败）。stopped_at＝首个超阈档序号（None＝未
  失效）；levels_scanned＝实际扫描档数；stopped_early＝计划末档之前是否被终止（新 run
  恒 False）。三种状态键集一致（_RESULT_KEYS）。

演进轮⑭ B99（R174、R176，2026-11-25）：基线与每档各落一条 judge_window 事件
（events.jsonl，协议结果不复制事件）；真串口链帧数口径下设可判帧门槛
min_judged＝ceil(0.8 × 帧数)——基线可判帧不足即拒收（stop_reason=
insufficient_baseline_judged），各档可判帧不足即 comparable=False、不参与失效
判定、阶梯继续；comparable_levels 为可比档数（整轮无可比档 → 0）。sim 样本数
口径零变。口径详见 execute_gb42590_protocol 与 _make_failure_cb 的 docstring。

演进轮⑭ B100（R178，2026-11-25）：window 模式每档发射上弦看门狗（单档 20 秒／单轮
累计 240 秒，ctx['tx_watchdog_limits'] 可覆盖）——超限即置停旗停发射、记 tx_watchdog
事件，判据回调以 reason=tx_watchdog 上抛、整轮 aborted 收尾；口径详见
execute_gb42590_protocol 与 _make_failure_cb 的 docstring。

演进轮⑭ B101（R181、R200，2026-11-25）：
- R181 链路连通等待：真实串口源（ctx['dut']['source'] 为 'esp32'/'nrf24' 且
  serial_config.source 不是 'lines'）在 protocol_start 之后、基线窗之前先经 _open_dut_source
  取判据源（首消费方——实例化串口流并写回 ctx['dut_serial_stream']，归协议这一轮所有），
  再调 wait_for_link_ready（演进轮⑭ 新增的叶子）等到流首帧之后首个带新发包的 KPI 帧
  （流首帧只定计数基线、不作连通帧——B105 判据加固，防开串口瞬间的陈旧突发造成假连通），
  落事件
  link_ready{ready, waited_s}；超时 dut.link_ready_timeout_s（缺省 20 秒，经模块内叶
  _link_ready_timeout_s 读取与校验，取值在 protocol_start 之前——非法即 ProtocolError、
  任何事件都还没落）仍无连通帧 → status='baseline_rejected'、baseline 为 None、note 含
  link_not_ready，落 baseline{passed False, stop_reason 'link_not_ready'} 与
  protocol_stop 两条事件，全程零发射、不落基线 judge_window。被等待消费掉的帧不再交回
  基线窗。基线采集拿到的不是真流而是它的借用视图（_BorrowedDutStream——取帧透传、
  close 空操作）：record_run_streams 的收尾会 close 它拿到的流，视图挡住这一下，阶段③的
  判据路与 run_demo 的录制阶段照旧用 ctx 里缓存的真流。sim／replay 与 lines 静态注入源
  （serial_config.source='lines'，回放性质）不等待——流程与 R181 之前逐字相同。
- R200 阶梯不再失效即停：任何后端下功率阶梯都走完全部档位——判据触发后继续扫描，
  每档照常征询判据、各档 judge_window 事件逐档在盘；failure_level 只记首个超阈档（判据
  回调只在首次触发时登记 state['failure']）；ladder_stop 与 protocol_stop 在末档之后
  发出。结果增 levels_scanned 与 stopped_early（见⑤）。sim 行为随之改变——是「sim 零
  回归」的有意变更例外（R200），不是回归。

错误契约：ProtocolError（本文件定义：带宽校验/编排形状错/dut.link_ready_timeout_s
非法——发射前，不涉及停发射）；
阶段②③的下游异常（LinkError/BackendError/AttenuationError/EventWriteError/
ValueError 族）由 record_run_streams / run_power_ladder / drive_* 按「先停发射再
透传」语义上抛，本函数原样透传不吞不换（ladder 判据回调自身的异常同语义）；
阶梯段（含判据回调）异常透传前本函数尽力补 protocol_stop 事件（status='aborted'+
error 摘要；append_event 失败不再二次抛，原异常透传优先——B13 复审低#3）。
"""
from __future__ import annotations

import csv
import math
import os
import re
import threading
import time
from numbers import Real

from .check_failure import check_failure
from .record_failure_level import record_failure_level
from .resolve_tx_n_samples import check_explicit_n_samples, resolve_tx_n_samples
from .start_level_emission import start_level_emission
from .stop_level_emission import stop_level_emission
from .summarize_judge_window import summarize_judge_window
from src.drive_esp32_link.drive_esp32_link import drive_esp32_link
from src.drive_nrf24_link.drive_nrf24_link import drive_nrf24_link
from src.load_scenario.validate_scenario_schema import (
    _KPI_FRAME_PERIOD_S,
    EMISSION_SPAN_WHITELIST,
)
from src.lookup_jsr.lookup_jsr import lookup_jsr
from src.manage_backend_registry.register_backend import BackendError
from src.normalize_kpi.compute_per import compute_per
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.record_run_streams.record_run_streams import record_run_streams
from src.run_baseline_check.run_baseline_check import DEFAULT_MIN_FRAMES, run_baseline_check
from src.run_power_ladder.plan_ladder_steps import plan_ladder_steps
from src.run_power_ladder.run_power_ladder import run_power_ladder
from src.simulate_link_degradation.simulate_link_degradation import (
    simulate_link_degradation,
)
from src.shared.append_event import append_event
from src.shared.current_emission_span import current_emission_span
from src.shared.stop_transmit_safely import stop_transmit_safely
from src.shared.wilson_interval import wilson_interval
from src.synthesize_style.synthesize_style import synthesize_style
from src.switch_style.lookup_style_recipe import StyleError
from src.tap_tx_window_blocks.tap_tx_window_blocks import tap_tx_window_blocks
from src.tx_watchdog.tx_watchdog import validate_watchdog_setup
from src.wait_for_link_ready.wait_for_link_ready import wait_for_link_ready

__all__ = ["ProtocolError", "execute_gb42590_protocol"]


class ProtocolError(RuntimeError):
    """GB 42590 编排域错误：干扰带宽低于链路带宽 / 场景与编排形状错（发射前）。

    带宽校验失败时附结构化事实 ``jam_bw_hz`` / ``victim_bw_hz``（附两值口径）；
    其余编排形状错无附加属性。
    """

    def __init__(self, message: str, **facts) -> None:
        super().__init__(message)
        for name, value in facts.items():
            setattr(self, name, value)


#: 缺省采样率（composite 无配方缺省，场景未给 fs 时兜底，与六类配方缺省同域）。
_DEFAULT_FS_HZ = 1e6
#: 判据路每档窗口最小样本数（拉取 DUT 样本数，聚合一个 PER 窗口）。
_DEFAULT_JUDGE_MIN_SAMPLES = 10
#: B92 判据帧消费修复：每档拉帧前排空串口队列保留的最近帧数（真串口 2fps
#: 口径≈2.5 秒——对应 dwell 期间产生的帧；sim/lines 源无队列积压概念不排空）。
_DRAIN_KEEP_FRAMES = 5
#: R173（演进轮⑭ 2026-11-25）window 模式排空到当下（_drain_queue keep=0）的安全上限：
#: 对齐串口行队列的容量上限（start_serial_line_reader max_queue=1000）——队列持续
#: 有帧（活跃洪泛）时防排空不收敛。
_WINDOW_DRAIN_CAP_FRAMES = 1000
#: R173（演进轮⑭ 2026-11-25）window 模式排空到当下的新旧判别阈（秒，主会话裁定）：
#: 已在队列里的旧帧即刻可取（微秒到毫秒级），须等到下一个帧周期才到的帧是发射
#: 起点之后到达的新鲜帧——一次 next() 耗时不小于本值即判为新鲜帧、交还判据窗。
_WINDOW_DRAIN_FRESH_WAIT_S = 0.05
#: R173 window 模式等帧上限的每帧预算（秒；B97 批间门处置——对抗审查 #1）：window 下
#: 发射持续到判据窗凑满 judge_min_samples 帧，等帧上限随帧数伸缩、不设 8 秒硬顶
#: （硬顶下 20 帧×0.503 秒只能凑 17 帧就停发射，R180 的 24 帧预案也会撞上）；链路
#: 断流时的发射时长兜底归 R178 看门狗（B100）。burst 分支沿旧式 min(帧数×0.6, 8.0) 零变。
_WINDOW_FILL_WAIT_S_PER_FRAME = 0.6
#: 演进轮⑭ B100（R178）发射看门狗的缺省上限（秒）：window 模式下单档自发射起点起超过
#: _WATCHDOG_LEVEL_S、或单轮累计发射达到 _WATCHDOG_RUN_S，即置停旗停发射并记
#: tx_watchdog 事件、该轮以 reason=tx_watchdog 中止。它是防故障安全网、不是授权预算
#: （发射授权口径见需求非功能约束）；ctx['tx_watchdog_limits'] 可整体覆盖——测试用
#: 短超时走这里，不加场景键。
_WATCHDOG_LEVEL_S = 20.0
_WATCHDOG_RUN_S = 240.0
#: 演进轮⑭ B100（R178）两个中止原因标记——异常消息字面量与异常实例 reason 属性同出一处：
#: 看门狗跳闸（单档超时／单轮累计超限）与置旗后发射线程未在 join 上限内结束。
_TX_WATCHDOG = "tx_watchdog"
_TX_STOP_UNCONFIRMED = "tx_stop_unconfirmed"
#: 基线窗口行数（record_run_streams max_kpi_rows 钳位）。
#: 基线段墙钟护栏（秒）——真串口 10 帧口径≈5s 的 4 倍余量（B91 现场快通道）。
_BASELINE_MAX_SECONDS = 20.0
#: 演进轮⑭ B99（R174）真串口链帧数口径的可判帧门槛比例：min_judged = ceil(比例 ×
#: min_frames)（min_frames=10 → 8）——与 run_baseline_check 的缺省同式（那边的比例
#: 常量是模块私有的，协议侧不 import）；各档按 ceil(比例 × judge_min_samples)。
_JUDGED_FRAME_RATIO = 0.8

_DEFAULT_BASELINE_SAMPLES = 10
#: 失效判据 PER 阈值（EN 300 328 口径，与 check_failure 缺省一致）。
_DEFAULT_PER_THRESHOLD = 0.10
#: 档间停留缺省（与 run_power_ladder 缺省一致；场景 'dwell_s' 覆盖）。
_DEFAULT_DWELL_S = 1.0
#: 演进轮⑭ B101（R181）基线前等链路连通的超时缺省（秒）：ctx['dut'] 不含
#: link_ready_timeout_s 时取此值；读取与校验见 _link_ready_timeout_s。
_DEFAULT_LINK_READY_TIMEOUT_S = 20.0
#: sim 源基线缺省中性无干扰 JSR（悬崖左远端，PER≈base_per）。
_NEUTRAL_BASELINE_JSR_DB = -100.0

#: 场景样式名（小写）→ synthesize_style 规范样式名。GB §5.11 三口径：噪声/单音/
#: 多音（多音=composite 两单音）；其余配方样式直名透传。
_STYLE_ALIASES = {
    "noise": "bandlimited_noise",
    "bandlimited_noise": "bandlimited_noise",
    "tone": "tone",
    "multi_tone": "composite",
    "multitone": "composite",
    "multi-tone": "composite",
    "composite": "composite",
    "sweep": "sweep",
    "chirp": "chirp",
    "pulse": "pulse",
    "partial_band": "partial_band",
}

#: 场景键→合成参数直传白名单（生成器形参名 + power_dbm 合规域记录键）。
_STYLE_PARAM_KEYS = (
    "power_dbm",
    "n_samples",
    "seed",
    "amplitude",
    "rms_amplitude",
    "freq_offset_hz",
    "center_offset_hz",
    "bandwidth_hz",
    "victim_bw_hz",
    "fraction",
    "f0",
    "f1",
    "duration_s",
    "repeats",
    "center_hz",
    "period_s",
    "shape",
    "pulse_width_s",
    "repeat_hz",
    "carrier_hz",
)

_DUT_SOURCES = ("esp32", "nrf24", "sim")


def _finite_number(value: object) -> bool:
    """有限实数判定（bool 不算）。"""
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _positive_int(value: object, name: str) -> int:
    """正整数校验（bool 是 int 子类一并排除），非法抛 ProtocolError（编排形状错）。"""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ProtocolError(f"{name} 须为正 int，收到 {value!r}")
    return value


def _resolve_fs(scenario: dict) -> float:
    """采样率解析：fs > sample_rate > sample_rate_hz，均须有限正数；缺省 1e6。"""
    for key in ("fs", "sample_rate", "sample_rate_hz"):
        value = scenario.get(key)
        if _finite_number(value) and float(value) > 0.0:
            return float(value)
    return _DEFAULT_FS_HZ


def _build_style_params(scenario: dict) -> tuple[str, dict]:
    """场景→synthesize_style 参数：样式别名归一 + 白名单键直传 + GB 三口径构参。

    多音（multi_tone）无显式 components 时按两单音 composite 构造：分量频偏
    ±tone_separation_hz/2（缺省回落 jam_bw_hz → victim_bw_hz，须为正数）；
    噪声缺省带宽回落 victim_bw_hz（干扰带宽≥链路带宽的缺省满足构造）；
    scenario['params'] 嵌套 dict 合并进合成参数（平铺波形键优先，B13 复审中#1）。

    R138（域三十一）发射时长旋钮接线：嵌套合并后、返回前，合成参数未显式
    携带 n_samples 时调 resolve_tx_n_samples 三档解析（显式 n_samples >
    round(显式 duration_s×fs) > round(dwell_s×fs)——n_samples 恒传 None：
    显式携带即上方白名单/嵌套合并已入 params 本就不注入；duration_s 取合并
    后 params 显式值或 None；dwell_s 取 scenario 顶层 'dwell_s' 或 None——
    ctx 级 dwell 仅为阶梯节奏回落，不作波形时长源）。结果非 None 注入
    params['n_samples']（覆盖配方缺省——synthesize_style 合并 {**defaults,
    **params} 显式优先）；None 不注入（回落配方缺省）。解析 ValueError 就近
    按本函数既有域口径包装 ProtocolError（发射前——与带宽/形状错同域，
    StyleError 包装同口径）。B76（F2）：显式携带 n_samples（平铺/嵌套合并
    后在 params）时经 check_explicit_n_samples 统一过 MAX_TX_SAMPLES 同一
    护栏与正 Integral 判定（显式档不再绕过——越限发射前拒）。
    """
    raw_style = scenario.get("style")
    if raw_style is None:
        raw_style = scenario.get("jamming_style")
    if not isinstance(raw_style, str) or not raw_style.strip():
        raise ProtocolError(
            f"scenario 须提供 'style'（噪声/单音/多音或配方样式名），收到 {raw_style!r}"
        )
    key = raw_style.strip().lower()
    if key not in _STYLE_ALIASES:
        raise ProtocolError(
            f"未知样式 {raw_style!r}（别名在册: {sorted(set(_STYLE_ALIASES))}）"
        )
    canonical = _STYLE_ALIASES[key]
    fs = _resolve_fs(scenario)
    params: dict = {"style": canonical, "fs": fs}
    for name in _STYLE_PARAM_KEYS:
        if name in scenario:
            params[name] = scenario[name]

    if canonical == "composite":
        components = scenario.get("components")
        if isinstance(components, list) and components:
            params["components"] = components  # 显式分量直给：合成语义归 synthesize_style
        else:
            separation = scenario.get("tone_separation_hz")
            if separation is None:
                separation = scenario.get("jam_bw_hz")
            if separation is None:
                separation = scenario.get("victim_bw_hz")
            if not _finite_number(separation) or float(separation) <= 0.0:
                raise ProtocolError(
                    "多音样式须提供正 'tone_separation_hz'（缺省回落 jam_bw_hz/"
                    f"victim_bw_hz），收到 {separation!r}"
                )
            half = float(separation) / 2.0
            params["components"] = [
                {"style": "tone", "fs": fs, "freq_offset_hz": half},
                {"style": "tone", "fs": fs, "freq_offset_hz": -half},
            ]
    elif canonical == "bandlimited_noise" and "bandwidth_hz" not in params:
        victim = scenario.get("victim_bw_hz")
        if _finite_number(victim) and float(victim) > 0.0:
            params["bandwidth_hz"] = float(victim)

    # B13 复审中#1：'params' 嵌套 dict 合并进合成参数——平铺波形键优先
    # （{**scenario['params'], **平铺参数}，与 synthesize_style「显式参数优先于
    # defaults」/switch_style 同口径）；嵌套-only 键（如 n_samples/freq_offset_hz）
    # 生效，合并结果经实际合成反映进 meta（protocol_start 的 n_samples 即实际
    # 合成点数，非配方缺省）。
    nested = scenario.get("params")
    if isinstance(nested, dict):
        params = {**nested, **params}

    # R138（域三十一）：发射时长旋钮接线——未显式携带 n_samples 时三档解析注入
    # （显式 n_samples > round(duration_s×fs) > round(dwell_s×fs)；三源全无→
    # None 不注入，回落配方缺省）。resolve ValueError 包装 ProtocolError
    # （发射前，本函数既有形状错同口径——与 StyleError/带宽校验同一域）。
    if "n_samples" in params:
        # B76（F2）：显式档护栏——显式携带的 n_samples（平铺/嵌套合并后）在
        # 注入/透传前统一过 resolve 同一判定（正 Integral + MAX_TX_SAMPLES
        # 上限，check_explicit_n_samples 就近复用——不复制阈值魔数）；越限
        # 发射前拒（ProtocolError 同包装口径），不再直入合成内存炸。
        try:
            params["n_samples"] = check_explicit_n_samples(params["n_samples"])
        except ValueError as exc:
            raise ProtocolError(
                f"发射时长旋钮解析失败（显式 n_samples 护栏，发射前）: {exc}"
            ) from exc
    else:
        try:
            resolved_n = resolve_tx_n_samples(
                None, params.get("duration_s"), scenario.get("dwell_s"), fs
            )
        except ValueError as exc:
            raise ProtocolError(
                f"发射时长旋钮解析失败（n_samples/duration_s/dwell_s→样本数，"
                f"发射前）: {exc}"
            ) from exc
        if resolved_n is not None:
            params["n_samples"] = resolved_n  # 覆盖配方缺省（显式优先合并）
    return canonical, params


def _jam_bandwidth_hz(canonical: str, meta: dict) -> float | None:
    """由合成 meta/合并参数推导干扰占用带宽（Hz）；窄带/时域样式返回 None（豁免）。

    - bandlimited_noise：声明的 bandwidth_hz 优先（测量值 measured_bw_hz 兜底）；
    - partial_band：occupied_bw_hz（bin 计数实测）优先，fraction×victim_bw 兜底；
    - chirp：bandwidth_hz；sweep：|f1−f0|；
    - composite（多音）：分量频偏极差（max−min，两单音即间距；单分量/同频=0）。
    """
    merged = meta.get("params") if isinstance(meta.get("params"), dict) else {}
    if canonical == "bandlimited_noise":
        for value in (merged.get("bandwidth_hz"), meta.get("measured_bw_hz")):
            if _finite_number(value) and float(value) >= 0.0:
                return float(value)
        return None
    if canonical == "partial_band":
        occupied = meta.get("occupied_bw_hz")
        if _finite_number(occupied):
            return float(occupied)
        fraction, victim = merged.get("fraction"), merged.get("victim_bw_hz")
        if _finite_number(fraction) and _finite_number(victim):
            return float(fraction) * float(victim)
        return None
    if canonical == "chirp":
        value = merged.get("bandwidth_hz")
        return float(value) if _finite_number(value) else None
    if canonical == "sweep":
        f0, f1 = merged.get("f0"), merged.get("f1")
        if _finite_number(f0) and _finite_number(f1):
            return abs(float(f1) - float(f0))
        return None
    if canonical == "composite":
        components = merged.get("components")
        if isinstance(components, list) and components:
            offsets = [
                float(comp.get("freq_offset_hz", 0.0))
                if isinstance(comp, dict) and _finite_number(comp.get("freq_offset_hz", 0.0))
                else 0.0
                for comp in components
            ]
            return max(offsets) - min(offsets)
        return None
    return None  # tone / pulse：窄带/时域样式，带宽校验口径豁免


def _partial_band_fraction(meta: dict) -> "float | None":
    """partial_band 声明占带比（meta 顶层 fraction——gen_partial_band 实测元
    数据键；缺/非有限数→None）。"""
    fraction = meta.get("fraction")
    return float(fraction) if _finite_number(fraction) else None


def _check_bandwidth(canonical: str, meta: dict, scenario: dict) -> float | None:
    """干扰带宽≥链路带宽校验（GB 42590 §5.11）：不足抛 ProtocolError 附两值。

    victim_bw_hz 缺失→跳过（返回 None，由调用方 note 注记）；非正有限数→
    ProtocolError（无法诚实校验）；非带宽类样式（jam_bw=None）→豁免返回 None。

    R162（域三十七）partial_band 部分带合法：canonical='partial_band' 且声明
    fraction<1 时 jam_bw<victim **不再拒**——按「如实标注」口径放行采集（占带
    注记键由调用方 _partial_band_occupied 组装进 protocol_start 事件承载——
    报告口径脚注数据源）；fraction=1.0 整带与其余样式的比较判据零变（fraction
    缺失/非法的 partial_band 不享受放宽——按既有路径拒绝，防御归旧口径）。
    """
    victim = scenario.get("victim_bw_hz")
    if victim is None:
        return None
    if not _finite_number(victim) or float(victim) <= 0.0:
        raise ProtocolError(
            f"scenario['victim_bw_hz'] 须为正有限实数（链路带宽），收到 {victim!r}"
        )
    jam_bw = _jam_bandwidth_hz(canonical, meta)
    if jam_bw is None:
        return None
    if jam_bw < float(victim):
        fraction = _partial_band_fraction(meta)
        if (
            canonical == "partial_band"
            and fraction is not None
            and fraction < 1.0
        ):
            return jam_bw  # R162 部分带占用合法：放行采集（注记归 protocol_start）
        raise ProtocolError(
            f"干扰带宽 {jam_bw:g} Hz 低于链路带宽 {float(victim):g} Hz"
            "（GB 42590 §5.11：干扰带宽须不低于链路带宽）",
            jam_bw_hz=jam_bw,
            victim_bw_hz=float(victim),
        )
    return jam_bw


def _partial_band_occupied(
    canonical: str, meta: dict, scenario: dict, jam_bw: "float | None"
) -> "dict | None":
    """R162 部分带占用注记（protocol_start 事件承载——报告口径脚注数据源）。

    canonical='partial_band' 且声明 fraction<1 且带宽口径可算（jam_bw/victim
    均有限正数——victim 缺失时 _check_bandwidth 恒返 None，此处自然不落键，
    跳过口径零变）→ {'jam_bw_hz', 'victim_bw_hz', 'occupancy_pct'}（占比=
    实测 jam_bw/链路带宽×100%——bin 实测值可略偏声明 fraction，如实上报）；
    整带（fraction≥1）/其余样式→None（存量事件形状零变，不落键）。
    """
    if canonical != "partial_band":
        return None
    fraction = _partial_band_fraction(meta)
    if fraction is None or fraction >= 1.0:
        return None
    victim = scenario.get("victim_bw_hz")
    if jam_bw is None or not _finite_number(victim) or float(victim) <= 0.0:
        return None
    return {
        "jam_bw_hz": float(jam_bw),
        "victim_bw_hz": float(victim),
        "occupancy_pct": float(jam_bw) / float(victim) * 100.0,
    }


def _baseline_sim_events(dut: dict, scenario: dict, n_rows: int) -> list[dict]:
    """sim 源基线缺省事件：中性无干扰（jsr 悬崖左远端）× ceil(行数/每事件样本数)。"""
    per_event = dut.get("samples_per_event", 3)
    if isinstance(per_event, bool) or not isinstance(per_event, int) or per_event <= 0:
        per_event = 3
    n_events = max(1, math.ceil(n_rows / per_event))
    jsr = scenario.get("baseline_jsr_db", _NEUTRAL_BASELINE_JSR_DB)
    if not _finite_number(jsr):
        jsr = _NEUTRAL_BASELINE_JSR_DB
    return [
        {"type": "baseline", "jsr_db": float(jsr), "ts": float(index)}
        for index in range(n_events)
    ]


def _opt_float(text: object) -> float | None:
    """CSV 单元格→float|None：空/坏值 None（不可比窗不计判据，保守口径）。"""
    if text is None or text == "":
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


#: kpi.csv 整数单元格的合法写法：可带首尾 ASCII 空白与正负号的 ASCII 数字串。
_INT_CELL_RE = re.compile(r"[+-]?[0-9]+")


def _opt_int(text: object) -> int | None:
    """CSV 单元格→int|None：空、纯空白或非整数写法 None（允许正负号——增量原值可为负，R176）。

    只认 ASCII 数字（可带首尾空白与正负号）。int() 的宽松口径（"1_0"→10、全角与
    非 ASCII 数字、Unicode 空白）不采用：kpi.csv 由本程序写出、取值只会是 str(int)
    的形式，看不懂的写法宁当缺失（B99 批间门处置）。
    """
    if not isinstance(text, str):
        return None
    stripped = text.strip(" \t\r\n")
    if not _INT_CELL_RE.fullmatch(stripped):
        return None
    return int(stripped)


def _opt_exposed(text: object) -> bool | None:
    """kpi.csv 第 12 列 exposed 的单元格→bool|None："1"→True、"0"→False，其余（空、缺列、
    其他写法）None（B99 批间门处置·对抗 I-1：基线回读行须带上逐帧暴露判定）。"""
    if text == "1":
        return True
    if text == "0":
        return False
    return None


def _baseline_rows(run_dir: str) -> list[dict]:
    """基线窗口 KPI 行读回：kpi.csv → run_baseline_check 输入行（judge_per/rssi_dbm/source＋三格增量）。

    A6/R158：source 列随行透传——run_baseline_check 凭行 source 分档窗口径：
    真串口链行（'esp32'/'nrf24'，B71 500ms/帧攒不满判据样本窗语境）走帧数口径
    min_frames，sim/replay 行沿样本数口径；空列归 None（无 source 的 CSV 回读
    形态沿样本数口径，既有输出形状兼容）。

    演进轮⑭ B99（R174、R176）：每行另带 sent_delta／lost_delta／err_delta 三格
    增量原值（kpi.csv 末尾四列的前三列，R176 ①）——基线 judge_window 事件的包级
    求和与区间所需；旧文件缺列、空格或非整数写法一律 None（_opt_int，允许负号）。
    另带 exposed（第 12 列："1"→True、"0"→False，其余 None，_opt_exposed）——基线段
    不发射，真串口链行的逐帧暴露判定在落盘时即为 False，回读后基线 judge_window 事件
    的 exposed_frames 如实为 0（B99 批间门处置·对抗 I-1）。
    既有三键的取值逐字不变、判定不变（run_baseline_check 不读这些新键）。
    """
    path = os.path.join(run_dir, "kpi.csv")
    rows: list[dict] = []
    if not os.path.isfile(path):
        return rows
    with open(path, newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            rows.append(
                {
                    "judge_per": _opt_float(record.get("judge_per")),
                    "rssi_dbm": _opt_float(record.get("rssi_dbm")),
                    "source": record.get("source") or None,
                    "sent_delta": _opt_int(record.get("sent_delta")),
                    "lost_delta": _opt_int(record.get("lost_delta")),
                    "err_delta": _opt_int(record.get("err_delta")),
                    "exposed": _opt_exposed(record.get("exposed")),
                }
            )
    return rows


def _sample_has_counts(sample: dict) -> bool:
    """样本是否带 sent／err 整数计数（与 _aggregate_window 计数路的判定同式）。"""
    sent, err = sample.get("sent"), sample.get("err")
    return (
        isinstance(sent, int)
        and not isinstance(sent, bool)
        and isinstance(err, int)
        and not isinstance(err, bool)
        and sent >= 0
        and err >= 0
    )


def _exact_ratio_per(samples: list[dict], rows: list[dict]) -> float | None:
    """比值路窗的精确均值 PER（可判帧 judge_per 的 math.fsum 均值）；非比值路或无可判帧→None。

    演进轮⑭ B99 批间门处置（对抗 I-2）：真串口链样本不带 sent／err 整数计数、恒走
    比值路——_aggregate_window 的既有口径是「比值和四舍五入成错误数再除以行数」，量化
    步长 1/n（10 帧各 6% 的窗被算成 10% 而判失效，等效阈值约 5–6% 而非 10%）。本函数
    给出与 run_baseline_check 的基线均值、judge_window 事件的 per_mean、区间中心同一
    口径的精确均值。比值路＝窗内没有任何样本带计数（混合窗沿既有计数路，返回 None）。
    """
    if any(_sample_has_counts(sample) for sample in samples):
        return None
    judged = [row["judge_per"] for row in rows if row.get("judge_per") is not None]
    if not judged:
        return None
    return math.fsum(judged) / len(judged)


def _link_ready_timeout_s(ctx: dict) -> float:
    """dut.link_ready_timeout_s 读取与校验（演进轮⑭ B101，R181）：缺省 20.0 秒。

    ctx['dut'] 非 dict 或不含该键→_DEFAULT_LINK_READY_TIMEOUT_S；键在位须为正
    有限数（秒）——int/float（bool 拒）或数字 str（strip 后按 float() 解析，与
    场景校验 _envelope_number 的宽容口径一致）；非正／NaN／inf／非数字／其他
    类型／超出 float 范围的天文 int 一律 ProtocolError（发射前拒绝）。只读、无
    副作用；除 ProtocolError 外不抛。
    """
    dut = ctx.get("dut")
    if not isinstance(dut, dict) or "link_ready_timeout_s" not in dut:
        return _DEFAULT_LINK_READY_TIMEOUT_S
    value = dut["link_ready_timeout_s"]
    if isinstance(value, str):
        try:
            timeout = float(value.strip())
        except ValueError:
            timeout = None
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            timeout = float(value)
        except OverflowError:  # 天文 int：超出 float 可表示范围
            timeout = None
    else:
        timeout = None
    if timeout is None or not math.isfinite(timeout) or timeout <= 0.0:
        try:
            shown = repr(value)
        except ValueError:
            # 天文 int 的十进制转换超 sys.get_int_max_str_digits 上限：repr 自身会抛
            shown = f"<int {value.bit_length()} bit>"
        raise ProtocolError(
            "dut.link_ready_timeout_s 须为正有限数（秒；bool/NaN/inf/非正/非数字拒，"
            f"数字 str 如 '20' 可宽容），收到 {shown}"
        )
    return timeout


def _open_dut_source(ctx: dict, scenario: dict) -> tuple[object, str]:
    """按 ctx['dut'] 起 DUT 源（判据路采集）：返回 (样本生成器, source 名)。

    sim→simulate_link_degradation（事件源 ctx['sim_events'] 缺省回落
    dut['events']，信号电平取 scenario['signal_power_db']）；真链路→
    drive_esp32_link / drive_nrf24_link（serial_config，ctx 透传共享停发射凭据）。
    配置形状错由各驱动急切校验抛 ValueError/LinkError（发射前直抛）。
    演进轮⑭ B101（R181）：选源之前先经 _link_ready_timeout_s 校验
    dut.link_ready_timeout_s——非法即 ProtocolError，不触碰任何源（sim 生成器／
    串口驱动／ctx 共享实例）；返回仍是二元组，取值由协议经该叶另调。
    """
    dut = ctx.get("dut")
    if not isinstance(dut, dict):
        raise ProtocolError(
            f"ctx['dut'] 必须为 dict（source/serial_config/events…），"
            f"收到 {type(dut).__name__}"
        )
    # R181：选源之前先校验 dut.link_ready_timeout_s——非法配置在触碰任何源之前被拒。
    _link_ready_timeout_s(ctx)
    source = dut.get("source")
    if source == "sim":
        events = ctx.get("sim_events")
        if events is None:
            events = dut.get("events")
        if events is None:
            raise ProtocolError(
                "source='sim' 需要注入事件源：ctx['sim_events']（或 ctx['dut']['events']）"
                "须为 Iterable[dict]（调用方构造）"
            )
        sim_ctx = None
        if "signal_power_db" in scenario:
            sim_ctx = {"signal_power_db": scenario["signal_power_db"]}
        generator = simulate_link_degradation(
            events,
            model_params=dut.get("model_params"),
            ctx=sim_ctx,
            samples_per_event=dut.get("samples_per_event", 3),
        )
        return generator, "sim"
    if source in ("esp32", "nrf24"):
        # B91 单例共享（快速通道）：ctx 缓存的串口流实例优先——判据路与采集路
        # 共用一实例（防双开同口 multiple access）；首消费方实例化写回 ctx。
        shared = ctx.get("dut_serial_stream")
        if isinstance(shared, tuple) and shared[1] == source:
            return shared[0], source
        driver = drive_esp32_link if source == "esp32" else drive_nrf24_link
        # ctx 整体透传：drive 取 backend/run_token 停发射凭据（错误路径实停）。
        stream = driver(dut.get("serial_config"), ctx)
        ctx["dut_serial_stream"] = (stream, source)
        return stream, source
    raise ProtocolError(
        f"ctx['dut']['source'] 须为 {list(_DUT_SOURCES)} 之一，收到 {source!r}"
    )


def _aggregate_window(samples: list[dict], source: str) -> tuple[int, int]:
    """窗口样本→(n_error, n_total) 聚合计数（compute_per 输入口径）。

    计数优先级：样本自带 sent/err 整数计数（sim 口径，精确累计）＞判据行
    judge_per 比值（esp32/nrf24 per_raw-only 口径：一行记一"样本"，错误数取
    比值和四舍五入——文档化近似）；judge_per=None（不可比窗）不计入。
    """
    n_total = 0
    n_error_exact = 0
    ratio_sum = 0.0
    ratio_rows = 0
    for sample in samples:
        row = normalize_kpi(sample, source)  # KpiError 上抛→ladder 停发射透传
        sent, err = sample.get("sent"), sample.get("err")
        if (
            isinstance(sent, int)
            and not isinstance(sent, bool)
            and isinstance(err, int)
            and not isinstance(err, bool)
            and sent >= 0
            and err >= 0
        ):
            n_total += sent
            n_error_exact += err
            continue
        judge = row["judge_per"]
        if judge is not None:
            ratio_rows += 1
            ratio_sum += judge
    n_total += ratio_rows
    return n_error_exact + int(round(ratio_sum)), n_total


def _drain_queue(stream, keep: int = _DRAIN_KEEP_FRAMES) -> list[dict]:
    """排空串口队列只保留最近 keep 帧（B92：消除基线积压旧帧对判据窗的污染）。

    根因（B91 遗留现场）：ctx['dut_serial_stream'] 单例的串口行队列
    （max_queue=1000）在基线段（20s×2帧/s≈40 帧）积压 PER=0 旧帧——判据路
    每档拉 min_samples 帧时消费的是基线期旧帧而非当前档位新帧（编排场景
    kpi 全 PER=0 而同时刻直测 PER>0）。修复口径：每档拉帧前经 next(stream)
    排空队列只留最近 keep 帧（帧值本身按流内 prev 基线口径逐帧更新——排空
    期间拉到的旧帧对 sent/lost 累计基线仍有贡献，非纯丢弃）；队列持续有帧
    （活跃串口洪泛）时以 keep×3 为安全上限防排空不收敛；per-tick 空帧
    （serial 源 StopIteration）即「排空至当下」的自然终点。

    R173（演进轮⑭ 2026-11-25，主会话勘正）——两种口径：
    keep>0（burst，行为逐字沿旧）：只留最近 keep 帧，保留帧计入判据窗；
    keep=0（window）：排空到当下、旧帧一帧不留——window 模式下发射起点之后
    队列里已有的帧全是起点之前入队的（基线段约 2 帧/秒积压几十帧，B92
    在册），没有暴露在本档干扰下，不能进判据窗。「当下」不能以 StopIteration
    为界：serial_queue_lines.__next__ 是单次 queue.get(timeout=0.5)，队列空时
    会等帧（标称 2 帧/秒的链路上等来的恰是新鲜帧）。故以等待时长判新旧：
    已在队列里的旧帧即刻可取；一次 next() 耗时不小于 _WINDOW_DRAIN_FRESH_WAIT_S
    说明调用时队列已空、这一帧是发射起点之后到达的新鲜帧——返回 [该帧] 交还
    判据窗（至多一帧），其余情形返回空列表。耗时低于阈值的帧一律丢弃（保守
    口径：最坏把一帧刚到的新鲜帧当旧帧丢了、窗顺延一帧，不会把旧帧留在窗
    里）。循环至多 _WINDOW_DRAIN_CAP_FRAMES 次（对齐串口行队列容量上限，队列
    持续有帧时防不收敛）。B98/B99 落帧到达时刻后可改为按到达时刻精确判旧。
    旧写法 drained[-keep:] 在 keep=0 时会返回整个列表，故 keep=0 单独成支。
    keep 域校验先于消费流：负数／bool／非 int → ValueError。
    """
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
        raise ValueError(
            f"keep 须为非负 int（0＝window 模式排空到当下、旧帧一帧不留），收到 {keep!r}"
        )
    if keep == 0:
        # R173 window 口径（主会话裁定）：以等待时长判新旧——已在队列里的旧帧即刻
        # 可取；一次 next() 耗时 ≥ _WINDOW_DRAIN_FRESH_WAIT_S 说明调用时队列已空、
        # 这一帧是发射起点之后到达的新鲜帧，交还判据窗（至多一帧）。不能以
        # StopIteration 为界：serial_queue_lines.__next__ 在队列空时会等帧。
        for _ in range(_WINDOW_DRAIN_CAP_FRAMES):
            t0 = time.monotonic()
            try:
                frame = next(stream)
            except StopIteration:
                break
            if time.monotonic() - t0 >= _WINDOW_DRAIN_FRESH_WAIT_S:
                return [frame]
        return []
    drained = []
    while True:
        try:
            drained.append(next(stream))
        except StopIteration:
            break
        if len(drained) > keep * 3:  # 安全上限
            break
    return drained[-keep:] if drained else []


def _serial_backlog_source(ctx: dict, source: str) -> bool:
    """B92 判据排空适用判定：esp32/nrf24 真串口源（serial_config source='serial'
    缺省）——其行队列由读线程后台填充存在积压概念；lines/sim 源为静态注入流
    （耗尽即终态，无积压），排空会吞掉后续档位的注入帧——不适用（语义零变）。"""
    if source not in ("esp32", "nrf24"):
        return False
    dut = ctx.get("dut")
    serial_cfg = dut.get("serial_config") if isinstance(dut, dict) else None
    return (
        isinstance(serial_cfg, dict)
        and serial_cfg.get("source", "serial") == "serial"
    )


def _judge_window_event(
    state: dict,
    step_record: dict,
    rows: list[dict],
    *,
    per_mean: float | None,
    incomparable_reason: str | None,
) -> dict:
    """判据窗 judge_window 事件体（演进轮⑭ B99（R174、R176））：summarize_judge_window 的 14 键加 type。

    档信息取档记录的 step／target_db；发射区间取 current_emission_span()（正常收尾
    与看门狗跳闸时本档发射已停、区间已闭合；置旗后未确认停止时仍是“发射中”，如实
    透出）；可判帧门槛取 state['min_judged']（None＝样本数口径，事件里记 0——门槛只
    对帧数口径生效）；发射模式取 state['emission_mode']（缺键＝burst）。per_mean 与
    incomparable_reason 由调用方给：正常判据窗取判据口径的 per_result['per'] 与判定
    得出的不可比原因；异常路径取 None 与原因码——窗内发射中断 'tx_aborted'、看门狗
    跳闸 'tx_watchdog'、置旗后发射线程未在 join 上限内结束 'tx_stop_unconfirmed'
    （B100，R178）；发射线程启动失败的那一档由每档发射钩子直接调
    summarize_judge_window 落事件（原因码 'tx_start_failed'）。
    """
    return {
        "type": "judge_window",
        **summarize_judge_window(
            rows,
            {"level_index": step_record.get("step"), "level_db": step_record.get("target_db")},
            current_emission_span(),
            state.get("min_judged") or 0,
            state.get("emission_mode", "burst"),
            per_mean=per_mean,
            incomparable_reason=incomparable_reason,
        ),
    }


def _make_failure_cb(state: dict):
    """判据回调工厂：每档拉 state['min_samples'] 个 DUT 样本→聚合→check_failure。

    首次失效时把该档记录副本+PER 窗口快照存入 state['failure']（P_crit 登记素材；
    仅首次——R200，见文末）；
    样本不足（源耗尽/全不可比窗）→check_failure insufficient_samples 保守继续。

    走查环 F2 配套（2026-10-14）：判据窗样本同步归一落 state['kpi_rows']（主机
    单调钟毫秒盖戳——与 append_event 事件同域）并镜像 ctx['judge_kpi_sink']
    （在位时）——run_demo 采集阶段重写 kpi.csv 后按 sink 重追加，判据样本回到
    各 power_step 窗内（三元曲线开窗有样本；未接线方（直调/测试）行为不变）。

    B92 判据帧消费修复（2026-11-16）：state['drain_backlog'] 在位（真串口源）
    时每档拉帧前先 _drain_queue 排空基线/上档积压旧帧只留最近 keep 帧——
    排空保留的帧计入本档判据窗（与排空后拉到的新帧一起聚合），sim/lines
    源无该键（语义零变）。

    R173（演进轮⑭ 2026-11-25）window 模式：本档发射贯穿整个判据窗（每档发射
    钩子经 start_level_emission 起循环发射，句柄挂 state['level_handle']），
    拉帧段与 burst 的差异四点——
    ① 窗前排空到当下（主会话勘正）：state['drain_backlog'] 在位（真串口积压
    源）时先 _drain_queue(keep=0) 旧帧一帧不留——发射起点之后队列里已有的帧
    全是起点之前入队的，没有暴露在本档干扰下；以等待时长判新旧，排空时等来
    的那一帧新鲜帧计入判据窗（拉帧循环相应少拉一帧；B98/B99 落帧到达时刻后
    可改为按到达时刻精确判旧）；sim/lines 静态注入流无积压、不排空（会吞掉后
    续档位的注入帧）。burst 仍只留最近 keep 帧；
    ② 窗内 tick：拉帧循环每轮迭代调一次 state['tap_tick']（可调用时才调），
    拉到帧的那一轮与空等重试的那一轮都算——监测/录制在窗内照常推进；
    ③ 先停发射：拉帧段整体 try/finally，finally 里 stop_level_emission(
    state['level_handle']) 后置 state['level_handle']=None——窗凑齐与拉帧
    抛错都先停发射，原异常继续上抛；停发射自身抛错（窗内发射中断）按
    Python 默认语义从 finally 上抛。
    ④ 预算泵出（B97 波 C2 裁决②）：拉帧循环之后、仍在 try/finally 之内，
    state['emit_budget_blocks']（本档块数上限）与 state['emitted_blocks']（计数
    代理的 {"n": 已产出块数}）都在位且 state['tap_tick'] 可调用时，循环调
    tap_tick 直到已产出块数达到上限——sim 惰性后端的发射样本只有被监测拉取
    才算产出，判据窗只拉 judge_min_samples 轮、短块场景远不到上限，须把本档
    预算拉完，发射样本数才不小于窗时长×fs（按整块上取整，多出不足一块）；循环
    次数上限取上限×4＋64（防后端
    不拉取时死循环）。B210 等不设上限的后端两键为 None、无 tap 装配时 tap_tick
    不可调用——都不走这段。
    停发射之后走与 burst 同一段落账→聚合→判定→返回（回调返回形状不变）。
    state 三键：'emission_mode'（"burst"/"window"，strip().lower() 后比对，
    缺键＝burst——既有调用方零变）、'level_handle'（本档 window 发射句柄，
    burst 恒 None）、'tap_tick'（可调用或 None）；预算泵出另读 'emit_budget_blocks'
    与 'emitted_blocks'（缺键或 None＝不泵出）。

    演进轮⑭ B99（R174、R176，2026-11-25）——judge_window 事件与可判帧门槛：两种
    模式汇合后先把已拉到的样本无条件归一成行（此前只在 kpi_rows 在位时归一、
    _aggregate_window 里又归一一遍，行为等价），再照旧聚合判定——
    ① 事件：每档落一条 judge_window 事件（summarize_judge_window 的 14 键事件体加
       type，事件体见 _judge_window_event），落盘在判定之后、回调返回之前（此刻本档
       发射已停）；state['run_dir'] 为 None（直调／旧测试）不落事件，
       EventWriteError 照常上抛；
    ② 可判帧门槛：state['min_judged'] 为 None（sim 样本数口径）走既有六键判定、
       逐位不变——样本不足（basis='insufficient_samples'）即不可比；否则（真串口链
       帧数口径）以窗内可判行数（judge_per 非 None）过 check_failure 的 judged 入参
       ——n_judged < min_judged 即 comparable=False、failed=False，该档不参与失效
       判定（state['failure'] 不登记），阶梯继续；
    ③ 回调返回形状：failed／detail 两键之外增 comparable 与 incomparable_reason
       （run_power_ladder 只读 failed／detail）；可比档计入 state['comparable_levels']
       （缺键按 0 起）；
    ④ 窗内发射中断（window 模式下 finally 里 stop_level_emission 抛出的
       BackendError，reason=tx_aborted_in_window——finally 里抛的异常到不了同层的
       except 子句，故外面再包一层）：先用已拉到的样本落一条 judge_window 事件
       （per_mean=None、incomparable_reason='tx_aborted'，不计入 comparable_levels）
       再原样上抛；这条路上的任何出错（归一、落事件）都吞掉、绝不掩盖原
       BackendError；其他 reason 的 BackendError 与其他异常原样上抛、不落事件。
    state 三键（协议写入，本函数按缺键兜底）：'run_dir'（str 或 None——None 不落
    事件）、'min_judged'（非负 int 或 None——None＝样本数口径）、
    'comparable_levels'（int，缺省按 0，可比档计数）。

    演进轮⑭ B100（R178，2026-11-25）发射看门狗——窗内不等帧、停发射后两道检查：
    本档 window 句柄带 'watchdog'（start_level_emission 上过弦）时，拉帧循环与预算
    泵出循环每轮开头先看它是否已触发，触发即跳出、不再等帧（到点时停旗已由看门狗
    置下，发射线程随块迭代器停止而结束）；finally 里接住停发射的返回值，在「停发射
    已正常返回」（没有 worker 异常——那条路按 tx_aborted_in_window 优先上抛）之后
    按序两道检查，任一命中即先用已拉到的样本落一条 judge_window 事件（per_mean=None、
    不计入 comparable_levels；run_dir 为 None 不落；落事件的任何出错都吞掉、绝不掩盖
    将要上抛的异常）再上抛 BackendError（实例属性 reason 同原因码），经阶梯与协议
    既有异常路径以 protocol_stop(aborted) 收尾、不继续下一档：
    ① joined=False（置旗后 join 到顶发射线程仍在途——发射可能还在继续，接着走下一
       档等于叠发）→ incomparable_reason='tx_stop_unconfirmed'、reason=
       tx_stop_unconfirmed（看门狗已触发时异常消息里注明）；
    ② 看门狗已触发（单档超时或单轮累计超限）→ incomparable_reason='tx_watchdog'、
       reason=tx_watchdog（消息带 scope 与 elapsed_s）。

    演进轮⑭ B101（R200，2026-11-25）失效仅首次触发登记：阶梯不再失效即停，判据
    触发后的各档照常征询本回调。state['failure'] 只在首次触发时登记（此前每档覆写
    ——早停之下恰等于首次，全程扫描后会把首个超阈档换成最后一个触发档）；回调返回值
    仍逐档如实报 failed（执行记录各档留各自的 failed 标记，run_power_ladder 只读它）。

    D1① 阻断失效（2026-11-26 用户批准）：真串口链帧数口径下，判据窗已凑满
    （len(rows)≥min_samples）但可判帧为零（n_judged==0，整档零接收／包增量全空）
    ——check_failure 原报 insufficient_judged_frames（可比=否、不判失效）；本回调
    覆写为 failed=True、basis='link_blocked'、per=None（PER 不适用）、comparable=False、
    incomparable_reason='link_blocked'；judge_window 事件 per_mean=None。首个如此档
    经既有「failure 仅首次登记」记为失效电平。可判帧部分缺失仍走不足口径，不覆写。
    """

    def _watchdog_fired() -> bool:
        """本档看门狗是否已触发：level_handle 是 dict 且带 'watchdog' 才查，其余恒 False。"""
        handle = state.get("level_handle")
        watchdog = handle.get("watchdog") if isinstance(handle, dict) else None
        return watchdog is not None and bool(watchdog["fired"]())

    def _record_incomparable(step_record: dict, pulled: list[dict], reason: str) -> None:
        """先用已拉到的样本落一条不可比的 judge_window 事件（per_mean=None）。run_dir 为
        None 不落；这条路上的任何出错（归一、落事件）都吞掉——它只是给将要上抛的异常
        留痕，绝不掩盖那个异常。"""
        if state.get("run_dir") is None:
            return
        try:
            rows = [normalize_kpi(sample, state["source"]) for sample in pulled]
            append_event(
                state["run_dir"],
                _judge_window_event(
                    state, step_record, rows, per_mean=None, incomparable_reason=reason
                ),
            )
        except Exception:  # noqa: BLE001 - 绝不掩盖将要上抛的 BackendError
            pass

    def _abort(message: str, reason: str) -> BackendError:
        """带 reason 属性的 BackendError（BackendError 无 reason 字段：实例上补挂，挂法同
        stop_level_emission）。"""
        exc = BackendError(f"{message}: {reason}")
        exc.reason = reason  # BackendError 无 reason 字段：实例上补挂
        return exc

    def failure_cb(step_record: dict) -> dict:
        pulled: list[dict] = []
        pulled_ts: list[float] = []
        _kpi_live_cb = state.get("kpi_live_cb")
        _spec_live_cb = state.get("spec_live_cb")
        _live_emitted_idx = 0

        def _flush_live(force_spec: bool = False) -> None:
            nonlocal _live_emitted_idx
            if callable(_kpi_live_cb) and _live_emitted_idx < len(pulled):
                batch = list(zip(pulled[_live_emitted_idx:], pulled_ts[_live_emitted_idx:]))
                _live_emitted_idx = len(pulled)
                try:
                    _kpi_live_cb(batch)
                except Exception:  # noqa: BLE001 - 实时推送尽力而为，不反杀判据主链
                    pass
            if callable(_spec_live_cb):
                try:
                    _spec_live_cb(force=force_spec)
                except Exception:  # noqa: BLE001 - 实时推送尽力而为，不反杀判据主链
                    pass
        # R173（演进轮⑭ 2026-11-25）window 模式判据窗：本档发射贯穿整个窗（每档
        # 发射钩子起循环发射，句柄挂 state['level_handle']），拉帧段差异四点：
        # ① 窗前排空到当下（主会话勘正）——真串口积压源（drain_backlog）先
        #    _drain_queue(keep=0) 旧帧一帧不留、等来的那一帧新鲜帧计入窗；
        #    sim/lines 静态注入流不排空；
        # ② 窗内 tick——每轮迭代调一次 state['tap_tick']（可调用时才调）：拉到帧
        #    的那一轮与空等重试的那一轮都算，监测/录制在窗内照常推进；
        # ③ 先停发射——拉帧段整体 try/finally：finally 里 stop_level_emission 后
        #    置 state['level_handle']=None，拉帧抛错同样先停发射、原异常继续上抛。
        # ④ 预算泵出（B97 波 C2 裁决②）——拉帧循环之后、仍在 try/finally 之内，
        #    把 sim 本档的发射预算拉完（口径见下方注记）；不设上限的后端不走。
        # ⑤ 演进轮⑭ B99（R174、R176）：外层再包一层 try，专接窗内发射中断——先落
        #    judge_window 事件再原样上抛（口径见下方注记）。
        # ⑥ 演进轮⑭ B100（R178）：拉帧与预算泵出每轮开头先看本档看门狗是否已触发（触发
        #    即跳出、不再等帧）；停发射正常返回后再查「发射线程未在 join 上限内结束」与
        #    「看门狗跳闸」两道，命中即留事件后上抛（口径见函数 docstring 末段）。
        # 模式键缺键＝burst（非字符串等其余取值同按 burst 走，既有调用方零变）；
        # 停发射之后与 burst 共用下方同一段落账→聚合→判定→返回。
        _mode = state.get("emission_mode", "burst")
        if isinstance(_mode, str) and _mode.strip().lower() == "window":
            # 演进轮⑭ B99（R174、R176）：外层再包一层，专接「窗内发射中断」——停发射在
            # 内层 finally 里，它抛出的 BackendError 到不了同层的 except 子句。reason 为
            # tx_aborted_in_window 时先用已拉到的样本落一条 judge_window 事件再原样
            # 上抛（run_dir 为 None 不落；归一、落事件的任何出错都吞掉——绝不掩盖原
            # BackendError；该档不计入 comparable_levels）；其他 reason 的 BackendError
            # 与其他异常原样上抛、不落事件。
            try:
                try:
                    # 真串口积压源（state['drain_backlog']）窗前排空到当下、旧帧一帧不留——
                    # 发射起点之后队列里已有的帧全是起点之前入队的，没有暴露在本档干扰
                    # 下；sim/lines 静态注入流不排空（会吞掉后续档位的注入帧）。排空时
                    # 等来的那一帧是新鲜帧，计入判据窗（下方循环相应少拉一帧）。排在等帧
                    # deadline 起算之前：排空耗时不占等帧预算。
                    if state.get("drain_backlog"):
                        drained = _drain_queue(state["dut_iter"], keep=0)
                        if drained:
                            _dts = math.floor(time.monotonic() * 1000.0) - 1e-3
                            pulled.extend(drained)
                            pulled_ts.extend([_dts] * len(drained))
                            _flush_live()
                    _tap_tick = state.get("tap_tick")
                    _idle_aware = getattr(state["dut_iter"], "per_tick_idle", False)
                    # 等帧上限随帧数伸缩、不设 8 秒硬顶（B97 批间门处置——对抗审查 #1；
                    # 常量注释见 _WINDOW_FILL_WAIT_S_PER_FRAME）。
                    _deadline = (
                        time.monotonic() + state["min_samples"] * _WINDOW_FILL_WAIT_S_PER_FRAME
                        if _idle_aware
                        else None
                    )
                    while len(pulled) < state["min_samples"]:
                        if _watchdog_fired():
                            # 演进轮⑭ B100（R178）：本档看门狗已触发（停旗已置、发射线程随
                            # 块迭代器停止而结束）——立即出窗，不再等帧。
                            break
                        if callable(_tap_tick):
                            _tap_tick()
                        try:
                            sample = next(state["dut_iter"])
                        except StopIteration:
                            _flush_live()
                            if not _idle_aware:
                                break
                            if time.monotonic() >= _deadline:
                                break
                            time.sleep(0.05)
                        else:
                            pulled.append(sample)
                            pulled_ts.append(math.floor(time.monotonic() * 1000.0) - 1e-3)
                            _flush_live()
                    # R173 预算泵出（B97 波 C2 裁决②）：sim 惰性后端的发射样本只有被监测
                    # 拉取才算产出——判据窗只拉了 judge_min_samples 轮、每轮至多一批，短块
                    # 场景远不到本档块数上限（state['emit_budget_blocks']）；须把预算拉完，
                    # 发射样本数才不小于窗时长×fs（按整块上取整，多出不足一块）。已产出块数
                    # 记在计数代理的 state['emitted_blocks']
                    # （{"n": …}）。每轮 tick 至多拉一批（tap 每 tick 块数上限 4），循环次数
                    # 上限取 budget×4＋64（后端不拉取时防死循环）。B210 等不设上限的后端两键
                    # 为 None、无 tap 装配时 tap_tick 不可调用——都不走这段。仍在 try/finally
                    # 之内：泵完才轮到 finally 停本档发射，tick 抛错同样先停发射再上抛。
                    _budget = state.get("emit_budget_blocks")
                    _emitted = state.get("emitted_blocks")
                    if _budget is not None and _emitted is not None and callable(_tap_tick):
                        _pump_limit = _budget * 4 + 64
                        _pump_rounds = 0
                        while _emitted["n"] < _budget and _pump_rounds < _pump_limit:
                            if _watchdog_fired():
                                break  # 演进轮⑭ B100（R178）：看门狗已触发——不再泵出
                            _tap_tick()
                            _pump_rounds += 1
                finally:
                    stop_result = stop_level_emission(state.get("level_handle"))
                    state["level_handle"] = None
            except BackendError as exc:
                if getattr(exc, "reason", None) == "tx_aborted_in_window":
                    _record_incomparable(step_record, pulled, "tx_aborted")
                raise
            # 演进轮⑭ B100（R178）：停发射已正常返回（没有 worker 异常——那条路在上面按
            # tx_aborted_in_window 优先上抛）之后的两道检查，按序；任一命中即留痕后上抛、
            # 不继续下一档。
            watchdog_info = stop_result.get("watchdog")
            if stop_result.get("joined") is False:
                # ① 置旗后 join 到顶发射线程仍在途——发射可能还在继续，接着走下一档等于
                #    叠发、静默继续不可接受（B97 门移交的裁决）：协议以 aborted 收尾。
                _record_incomparable(step_record, pulled, _TX_STOP_UNCONFIRMED)
                message = "置停旗后发射线程未在 join 上限内结束（发射可能仍在途）"
                if watchdog_info is not None and watchdog_info.get("fired"):
                    message += (
                        f"（看门狗已触发: scope={watchdog_info.get('scope')} "
                        f"elapsed_s={watchdog_info.get('elapsed_s')}）"
                    )
                raise _abort(message, _TX_STOP_UNCONFIRMED)
            if watchdog_info is not None and watchdog_info.get("fired"):
                # ② 看门狗跳闸（单档超时／单轮累计超限）：发射已由看门狗置停旗停下——
                #    R178“该档/该轮以 reason=tx_watchdog 结束（不静默）”。
                _record_incomparable(step_record, pulled, _TX_WATCHDOG)
                message = (
                    f"发射看门狗跳闸（已置停旗停发射）: scope={watchdog_info.get('scope')} "
                    f"elapsed_s={watchdog_info.get('elapsed_s')}"
                )
                if watchdog_info.get("trip_error") is not None:
                    # 触发回调（记 tx_watchdog 事件）自身出错：事件可能不在盘，异常消息里带上。
                    message += f"（记事件出错: {watchdog_info['trip_error']}）"
                raise _abort(message, _TX_WATCHDOG)
        else:
            # B92 排空队列：真串口源（state['drain_backlog']）每档拉帧前排空
            # 积压旧帧只留最近 keep 帧（口径见 _drain_queue docstring）；保留帧
            # 计入下方 min_samples 判据窗。
            if state.get("drain_backlog"):
                drained = _drain_queue(state["dut_iter"], keep=_DRAIN_KEEP_FRAMES)
                if drained:
                    _dts = math.floor(time.monotonic() * 1000.0) - 1e-3
                    pulled.extend(drained)
                    pulled_ts.extend([_dts] * len(drained))
                    _flush_live()
            # B91 现场快通道（2026-11-16）：真串口源帧节奏 2fps——per-tick
            # StopIteration（本 tick 无帧）在旧"瞬时连拉"下必 break→每档 0 帧
            # （B89/B92 反复登记的 _make_failure_cb 限界的实战形态）。修复=idle
            # 感知重试：流对象带 per_tick_idle（serial 源）时按 deadline 等帧拉满
            # min_samples（帧间隔 0.5s 的 1.2 倍余量/档，上限 8s）；sim/lines 生成
            # 源耗尽语义零变（StopIteration 即 break 沿旧）。
            _idle_aware = getattr(state["dut_iter"], "per_tick_idle", False)
            _deadline = (
                time.monotonic() + min(state["min_samples"] * 0.6, 8.0)
                if _idle_aware else None
            )
            while len(pulled) < state["min_samples"]:
                try:
                    sample = next(state["dut_iter"])
                except StopIteration:
                    _flush_live()
                    if not _idle_aware:
                        break
                    if time.monotonic() >= _deadline:
                        break
                    time.sleep(0.05)
                else:
                    pulled.append(sample)
                    pulled_ts.append(math.floor(time.monotonic() * 1000.0) - 1e-3)
                    _flush_live()
        _flush_live(force_spec=True)
        # 演进轮⑭ B99（R174、R176）：两种模式汇合后无条件把已拉到的样本归一成行——
        # judge_window 事件按行汇总（可判行＝judge_per 非 None），落账循环直接遍历
        # 这些行。KpiError 照旧上抛（→ladder 停发射透传）；此前只在 kpi_rows 在位时
        # 归一、_aggregate_window 里又归一一遍，行为等价。
        rows = [normalize_kpi(sample, state["source"]) for sample in pulled]
        if state.get("kpi_rows") is not None:
            sink = state.get("kpi_sink")
            for idx, row in enumerate(rows):
                # 盖戳口径：锚到拉取时刻的毫秒**下取整**再减 1µs——append_event
                # 事件 ts 为 int 毫秒（截断），判据样本在档 dwell 窗末端拉取
                # （下一 power_step 事件前亚毫秒），直接浮点盖戳会与下一事件
                # 截断后的 ts 呈"样本晚于事件"错序（开窗前漏）。下取整锚定保证
                # 样本 ts 恒严格小于其后任一事件的截断 ts——dwell ≥2ms 各窗精确
                # 归位，亚毫秒 dwell 至多整体前移一窗（int 毫秒分辨率的固限）。
                row["timestamp_ms"] = (
                    pulled_ts[idx]
                    if idx < len(pulled_ts)
                    else math.floor(time.monotonic() * 1000.0) - 1e-3
                )
                state["kpi_rows"].append(row)
                if isinstance(sink, list):
                    sink.append(row)
        n_error, n_total = _aggregate_window(pulled, state["source"])
        per_result = compute_per(
            n_error, n_total, window={"type": "interval", "last_n": len(pulled)}
        )
        # 演进轮⑭ B99 批间门处置（对抗 I-2）比值路的判据 PER 取精确均值（见
        # _exact_ratio_per）：真串口链窗的 per 由「四舍五入计数比」改为可判帧 judge_per 的
        # math.fsum 均值——判据阈值 10% 自此按字面生效（此前 10 帧各 6% 即判失效）；
        # 计数路（sim：样本带 sent／err 整数）与混合窗不动。计数两键不再有意义，置 None
        # 与可判帧数、另记 judge_basis 说明算法（per_result 随失效登记入事件）。
        ratio_per = _exact_ratio_per(pulled, rows)
        if ratio_per is not None:
            per_result = {
                **per_result,
                "per": ratio_per,
                "n_error": None,
                "n_total": sum(1 for row in rows if row.get("judge_per") is not None),
                "judge_basis": "mean_of_frame_ratios",
            }
        # 演进轮⑭ B99（R174）可判帧门槛：state['min_judged'] 为 None＝sim 样本数口径，
        # 走既有六键判定、逐位不变——样本不足（basis='insufficient_samples'）即不可比；
        # 否则（真串口链帧数口径）以窗内可判行数过门槛：n_judged < min_judged 即
        # comparable=False、failed=False（check_failure 先于样本不足判定），该档不参与
        # 失效判定、阶梯继续。
        min_judged = state.get("min_judged")
        if min_judged is None:
            verdict = check_failure(per_result, state["threshold"])
            comparable = verdict["basis"] != "insufficient_samples"
            incomparable_reason = None if comparable else "insufficient_samples"
        else:
            n_judged = sum(1 for row in rows if row.get("judge_per") is not None)
            verdict = check_failure(
                per_result,
                state["threshold"],
                judged={"n_judged": n_judged, "min_judged": min_judged},
            )
            # D1① 阻断失效（2026-11-26）：整档零接收——窗已满帧但可判帧为 0，
            # check_failure 仍报 insufficient_judged_frames；覆写为 link_blocked 失效
            # （PER 不适用）。
            # 2026-11-27 半阻断收敛：仅当重度黑障丢帧（no_delta 帧数 ≥ min_judged，
            # 与 R174 80% 门正交，不改写 6/10、15/20 等一般不足口径）且剩余可判样本 PER
            # 的 95% Wilson 下界严格高于阈值时，记为 partial_link_blocked 失效并保留实测 PER。
            if (
                not verdict["failed"]
                and verdict["basis"] == "insufficient_judged_frames"
                and len(rows) >= state["min_samples"]
            ):
                if n_judged == 0:
                    verdict = {
                        "failed": True,
                        "basis": "link_blocked",
                        "per": None,
                        "threshold": float(state["threshold"]),
                        "n_total": len(rows),
                        "detail": (
                            f"link_blocked: n_frames={len(rows)} >= min_samples="
                            f"{state['min_samples']} 且 n_judged=0——"
                            f"整档零接收（包增量全空），按阻断失效（PER 不适用）"
                        ),
                        "comparable": False,
                        "incomparable_reason": "link_blocked",
                    }
                elif per_result["per"] is not None and per_result["per"] >= state["threshold"]:
                    no_delta_count = sum(
                        1
                        for row in rows
                        if isinstance(row.get("meta"), dict)
                        and row["meta"].get("per_note") == "no_delta"
                    )
                    if no_delta_count >= min_judged:
                        sent_sum = 0
                        lost_sum = 0
                        for row in rows:
                            if row.get("judge_per") is None:
                                continue
                            meta = row.get("meta")
                            if isinstance(meta, dict) and meta.get("per_note"):
                                continue
                            s_val = row.get("sent_delta")
                            l_val = row.get("lost_delta")
                            if l_val is None:
                                l_val = row.get("err_delta")
                            if (
                                isinstance(s_val, int)
                                and not isinstance(s_val, bool)
                                and s_val >= 0
                                and isinstance(l_val, int)
                                and not isinstance(l_val, bool)
                                and 0 <= l_val <= s_val
                            ):
                                sent_sum += s_val
                                lost_sum += l_val
                        if sent_sum > 0:
                            wilson_lo = wilson_interval(lost_sum, sent_sum)[0]
                        else:
                            wilson_lo = wilson_interval(
                                float(per_result["per"]) * n_judged, n_judged
                            )[0]
                        if wilson_lo is not None and wilson_lo > float(state["threshold"]):
                            verdict = {
                                "failed": True,
                                "basis": "partial_link_blocked",
                                "per": per_result["per"],
                                "threshold": float(state["threshold"]),
                                "n_total": len(rows),
                                "detail": (
                                    f"partial_link_blocked: n_judged={n_judged}/{len(rows)}"
                                    f" < min_judged={min_judged} 且含 no_delta 阻断丢帧，"
                                    f"per={float(per_result['per']):.4f}（95% Wilson 下界 "
                                    f"{wilson_lo:.4f} > {float(state['threshold']):.4f}）——"
                                    "按半阻断失效"
                                ),
                                "comparable": False,
                                "incomparable_reason": "partial_link_blocked",
                            }
            comparable = verdict["comparable"]
            incomparable_reason = verdict["incomparable_reason"]
        # 演进轮⑭ B101（R200）失效仅首次触发登记：阶梯不再失效即停，之后各档仍会征询
        # 本回调——此前每档覆写 state['failure']（早停之下恰等于首次），全程扫描后会把
        # 首个超阈档换成最后一个触发档。只在尚未登记过时写入；回调返回值仍逐档如实
        # 报 failed（执行记录各档留各自的 failed 标记）。
        if verdict["failed"] and state.get("failure") is None:
            state["failure"] = {
                "record": dict(step_record),
                "per_result": per_result,
                "verdict": verdict,
            }
        # 演进轮⑭ B99（R174、R176）每档一条 judge_window 事件：此刻本档发射已停
        # （window 模式的 finally 已过），发射区间已闭合。state['run_dir'] 为 None
        # （直调／旧测试）不落事件；EventWriteError 照常上抛。
        # D1① link_blocked：per_mean=None（PER 不适用）。
        event_per_mean = (
            None if verdict.get("basis") == "link_blocked" else per_result["per"]
        )
        if state.get("run_dir") is not None:
            append_event(
                state["run_dir"],
                _judge_window_event(
                    state,
                    step_record,
                    rows,
                    per_mean=event_per_mean,
                    incomparable_reason=incomparable_reason,
                ),
            )
        state["comparable_levels"] = state.get("comparable_levels", 0) + (1 if comparable else 0)
        return {
            "failed": verdict["failed"],
            "detail": verdict["detail"],
            "comparable": comparable,
            "incomparable_reason": incomparable_reason,
        }

    return failure_cb


def _estimate_jsr_db(ctx: dict, scenario: dict, record: dict) -> float | None:
    """失效档 JSR 估计：ctx['jsr_est']（数值或 {'jsr_db'} dict）→lookup_jsr 兜底。

    lookup_jsr 仅在 ctx['gain_calibration']（标定表 config dict）在位时尝试
    （档位取 ladder 组合 fine_step_db、频率取 scenario freq_hz/freq_mhz、信号
    电平取 scenario['signal_power_db'] 缺省 ctx['link_power_db']）；lookup_jsr
    一切异常转 status 返回不抛；两路皆缺→None（条目记 unknown）。
    """
    estimate = ctx.get("jsr_est")
    if isinstance(estimate, dict):
        jsr = estimate.get("jsr_db")
        if _finite_number(jsr):
            return float(jsr)
    elif _finite_number(estimate):
        return float(estimate)
    config = ctx.get("gain_calibration")
    if isinstance(config, dict):
        freq_hz = scenario.get("freq_hz")
        if not _finite_number(freq_hz):
            freq_mhz = scenario.get("freq_mhz")
            freq_hz = float(freq_mhz) * 1e6 if _finite_number(freq_mhz) else 0.0
        signal = scenario.get("signal_power_db")
        if not _finite_number(signal):
            signal = ctx.get("link_power_db")
        if _finite_number(signal):
            outcome = lookup_jsr(
                record.get("fine_step_db"), freq_hz, float(signal), config
            )
            if outcome.get("status") == "ok" and _finite_number(outcome.get("jsr_db")):
                return float(outcome["jsr_db"])
    return None


def _record_failure_entry(
    state: dict, ctx: dict, scenario: dict, style: str
) -> dict:
    """失效档→record_failure_level 条目：档位/电平/JSR/KPI 快照/时间戳固化。

    电平口径：ladder 组合 achieved_db 是**衰减量**——实达干扰电平按满增益 0dBm
    口径取负值（achieved_level=−achieved_attenuation）；target_db 为档位目标
    干扰功率（dBm）。两值均入 kpi_snapshot 溯源。
    """
    failure = state["failure"]
    record = failure["record"]
    achieved_att = record.get("achieved_db")
    achieved_level = (
        -float(achieved_att) if _finite_number(achieved_att) else None
    )
    per_result = failure["per_result"]
    verdict = failure["verdict"]
    entry = record_failure_level(
        {
            "step": record.get("step"),
            "target_db": record.get("target_db"),
            "achieved_db": achieved_level,
            "jsr_db": _estimate_jsr_db(ctx, scenario, record),
            "per": per_result.get("per"),
            "kpi_snapshot": {
                "target_db": record.get("target_db"),
                "achieved_attenuation_db": (
                    float(achieved_att) if _finite_number(achieved_att) else None
                ),
                "achieved_level_db": achieved_level,
                "per_result": per_result,
                "verdict_detail": verdict["detail"],
            },
            "style": style,
            "ts_ms": int(time.monotonic() * 1000),
        }
    )
    # D1① link_blocked：PER 不适用——record_failure_level 把 per=None 收成
    # 'unknown'＋missing；覆写为 null，并在快照注明 basis；partial_link_blocked 留实测 PER 并标注 basis。
    if verdict.get("basis") == "link_blocked":
        entry["per_at_failure"] = None
        entry["missing_fields"] = [
            field for field in entry.get("missing_fields", []) if field != "per"
        ]
        snapshot = entry.get("kpi_snapshot")
        if isinstance(snapshot, dict):
            snapshot = dict(snapshot)
            snapshot["failure_basis"] = "link_blocked"
            entry["kpi_snapshot"] = snapshot
    elif verdict.get("basis") == "partial_link_blocked":
        snapshot = entry.get("kpi_snapshot")
        if isinstance(snapshot, dict):
            snapshot = dict(snapshot)
            snapshot["failure_basis"] = "partial_link_blocked"
            entry["kpi_snapshot"] = snapshot
    return entry


#: 汇总返回键集（精确口径，调用方/报告消费方依赖；comparable_levels 见 R174）。
#: 演进轮⑭ B101（R200）增 levels_scanned（实际扫描档数）与 stopped_early（新 run 恒
#: False）——三种状态（completed／failed／baseline_rejected）键集一致。
_RESULT_KEYS = (
    "status",
    "plan",
    "failure_levels",
    "steps_executed",
    "baseline",
    "stopped_at",
    "note",
    "comparable_levels",
    "levels_scanned",
    "stopped_early",
)

_COMPLETED_NOTES = {
    "truncated": "ladder truncated: 计划触及 0dBm 红线截断，判据未触发（未失效）",
    "max_steps": "ladder max_steps: 档数上限用尽，判据未触发（未失效）",
    "complete": "ladder complete: 计划完整执行，判据未触发（未失效）",
}


class _BorrowedDutStream:
    """借用给基线采集的 DUT 流视图：取帧透传真流，close() 空操作（演进轮⑭ B101，R181）。

    流的归属：R181 之后真串口链的流由协议这一轮先打开——阶段②之前的连通等待经
    _open_dut_source 实例化并写回 ctx['dut_serial_stream']，归协议这一轮所有；阶段③的
    判据路与 run_demo 的录制阶段用的都是 ctx 里缓存的那条真流。基线采集
    （record_run_streams）只是借用：它的收尾会对拿到的流调 close()（那是它在别的调用
    场景里的既有约定），故交给它的是本视图而不是真流——采集收尾关的是视图（空操作），
    真流不受影响，后面的判据路照常取帧。
    成员只做采集路用到的四样：__iter__ 返回自身、__next__ 透传、per_tick_idle 每拍现读
    真流（真流转入终态时采集路照常看得到）、close() 空操作。
    """

    def __init__(self, stream) -> None:
        self._stream = stream

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        return next(self._stream)

    @property
    def per_tick_idle(self) -> bool:
        return getattr(self._stream, "per_tick_idle", False)

    def close(self) -> None:
        """空操作：真流归协议这一轮所有，不随基线采集的收尾关闭。"""
        return None


def _close_dut_stream(ctx: dict) -> None:
    """关掉并清掉 ctx 上缓存的被测流（演进轮⑭ B101 批间门处置，R181）。

    R181 之后真实串口链的流由协议在等连通之前打开并写回 ctx['dut_serial_stream']。
    协议以 baseline_rejected 收尾的两条路径（链路未连通、基线不放行）后面再没有消费方
    ——改前这两条路径根本不开判据路的流，所以由协议在返回前关流：驱动的 close() 停读
    线程并关串口（不关的话读线程与串口一直挂到进程退出）。关掉后把缓存清回 None
    （run_demo 的惰性占位口径——后续若还有消费方可重新打开）。close 失败吞掉：它不得
    掩盖即将返回的协议结果。正常走完阶梯的路径不在此列——流留给 run_demo 的录制阶段
    等后续消费方（沿既有）。
    """
    shared = ctx.get("dut_serial_stream")
    stream = shared[0] if isinstance(shared, tuple) and shared else None
    close = getattr(stream, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # noqa: BLE001 - 收尾动作不得掩盖协议结果
            pass
    ctx["dut_serial_stream"] = None


def execute_gb42590_protocol(ctx: dict, scenario: dict | None = None) -> dict:
    """GB 42590 §5.11 测法编排：样式合成+带宽校验→[真串口链] 等链路连通→基线→功率阶梯（判据触发后继续扫描）→失效电平表。

    输入:
        ctx: 运行上下文——'run_dir'（事件/基线落盘目录）、'backend'（发射/衰减后端，
            start_tx 每档起干扰发射（R137 每档重发：iq 合成一次、逐档经
            rung_tx_cb 重发，功率由每档衰减档承担）、set_attenuation/set_tx_gain
            由 ladder 下发）、
            'scenario'（scenario 参数缺省回落）、'dut'（判据路 DUT 源配置：
            source='sim' 用 ctx['sim_events']/dut['events']；'esp32'/'nrf24' 用
            dut['serial_config']——lines 源须可重复迭代，基线与判据路各起一份）、
            'link_power_db'（被测链路发射功率 dBm，阶梯基准）、可选 'jsr_est'/
            'gain_calibration'（失效档 JSR）、'attenuator_cal'（ladder 细档标定）；
            可选 'tx_watchdog_limits'（发射看门狗上限覆盖 {level_s, run_s}——仅
            emission_span=window 生效，见下方 R178 段）；'dut' 节可选
            'link_ready_timeout_s'（真实串口源等链路连通的上限秒数，缺省 20——只对
            source 为 'esp32'/'nrf24' 且 serial_config.source 不是 'lines' 的源生效，但非法值
            对任何数据源都在任何事件落盘之前被拒，见下方 R181 段）；
        scenario: 场景 dict，None=取 ctx['scenario']——'style'（噪声/单音/多音/
            配方样式名）、'fs'、'victim_bw_hz'（链路带宽，带宽校验基准）、
            'bandwidth_hz'（噪声干扰带宽，缺省回落 victim_bw_hz）、
            'tone_separation_hz'（多音两单音间距，缺省回落 jam_bw_hz/victim_bw_hz）、
            'components'（composite 显式分量直给）、'params'（嵌套合成参数 dict：
            合并进合成参数，平铺波形键优先——嵌套-only 键如 n_samples/
            freq_offset_hz 生效，protocol_start 的 n_samples 反映实际合成，
            B13 复审中#1）、'baseline_samples'（基线窗口
            行数，缺省 10）、'baseline'（run_baseline_check 阈值覆盖 dict）、
            'per_threshold'（失效判据阈，缺省 0.10）、'judge_min_samples'（判据路
            每档窗口，缺省 10；scenario 缺键回落 ctx 同名键，两级
            scenario>ctx>缺省——B13 复审低#2）、'dwell_s'（档间停留，缺省 1.0；
            同两级回落 ctx['dwell_s']；R138 起兼任发射时长满档缺省源——合成参数
            未显式携带 n_samples/duration_s 时波形长度取 round(dwell_s×fs)，
            非正 dwell 该情形下发射前拒）、'ladder'
            （ladder_params 覆盖：start_db/step_db/stop_db/max_steps）。

    输出:
        {'status': 'completed'|'baseline_rejected'|'failed', 'plan': 阶梯计划
        （baseline_rejected 时 None）, 'failure_levels': [record_failure_level 条目——
        只含首个超阈档], 'steps_executed': int（走到判据这一步的档数＝计划档数）,
        'baseline': run_baseline_check 报告（基线拒收且采过基线时是那份不放行的报告；
        链路未连通的拒收为 None——未采基线）, 'stopped_at': 首个失效档序号|None,
        'note': 人读汇总注（含 ladder reason/带宽校验跳过注记；链路未连通时含
        link_not_ready 与实际等待秒数）, 'comparable_levels': int（可比档数，R174；
        baseline_rejected 时 0）, 'levels_scanned': int（实际扫描档数——R200；基线拒收
        时 0）, 'stopped_early': bool（计划末档之前是否被终止——R200；新 run 恒 False，
        判据触发后继续扫描）}。三种状态的键集一致（模块常量 _RESULT_KEYS）。

    错误:
        ProtocolError: 干扰带宽<链路带宽（附 jam_bw_hz/victim_bw_hz）/ 场景与
        编排形状错 / dut.link_ready_timeout_s 非法（R181：非正、非有限、bool、非数字
        ——任何数据源都在 protocol_start 之前被拒，此刻没有任何事件落盘）/ StyleError
        合成域错包装——均在发射前（不涉及停发射）；
        window 模式下 ctx['tx_watchdog_limits'] 不合法（缺 level_s／run_s、非正
        或非有限数、非 dict）→ValueError，同在任何事件落盘之前（R178）；
        其余下游异常（LinkError/BackendError/AttenuationError/EventWriteError/
        ValueError 族）按各编排函数「先停发射再透传」语义原样透传；其中阶梯段
        （含判据回调）异常透传前尽力补 protocol_stop 事件（status='aborted'+
        error 摘要；append_event 失败不再二次抛——B13 复审低#3）。

    R173（演进轮⑭ 2026-11-25）每档发射跨度——scenario['emission_span']（缺键＝
        burst；取 'burst'/'window'，大小写与首尾空白不敏感——场景里的值不归一，
        归一归本层；白名单外抛 ProtocolError：发射前、场景形状错口径，此刻尚未
        合成、未落事件、不触碰后端）：
        - burst（缺省）：每档一次性发射逐字沿旧（start_tx([iq], **tx_kwargs)，
          R136 的 log 回调透传形态不变），只多「该次突发的起止登记」——不带新键
          时事件序列与读数逐位不变（sim 与 replay 路径同）。
        - window：每档发射贯穿整个判据窗——每档发射钩子经 start_level_emission
          起循环发射（每档新建一个停旗，返回句柄挂判据状态 level_handle），
          判据回调结束时 stop_level_emission；传给阶梯的停留回调改为立即返回的
          空操作（监测/录制的 tick 已在判据回调的拉帧循环里逐轮推进，不再单独
          停留一个 dwell_s）。发射后端经函数内的薄代理转交（burst 下 tx_kwargs
          为空时直接用原后端）。sim 惰性后端的循环发射设块数上限
          ceil(judge_min_samples × 0.5 秒 × fs ÷ len(iq))——那是发射样本数＝窗
          时长×fs 的上界；sim 的发射样本只有被监测拉取才算产出，故每档另以
          带计数器的代理记已产出块数、把预算与计数挂进判据状态，判据回调在
          拉帧循环之后把本档预算拉完（预算泵出，见 _make_failure_cb；B97 波
          C2 裁决②）——任意块长下发射样本数都不小于窗时长×fs（按整块上取整，
          多出不足一块）。其余后端（B210
          同步发送）不设上限、不泵出。
        - 发射前窗长复核（B96 批间门移交项）：window 下有效 dwell_s 须不小于
          judge_min_samples × 0.5 秒（串口链 KPI 帧 2 帧/秒，等号通过），不足抛
          ValueError（消息含 dwell_shorter_than_window，写明窗时长、帧数与实际
          值）——命令行 --dwell 与 run_scenario(dwell_s=…) 在场景校验之后改写
          dwell_s，装载期的窗长检查被绕过时由此把关；复核放在调用阶梯的那个
          try 内、紧贴调用之前，被拒时尽力补 protocol_stop(status='aborted')
          并走 finally 的防御性收尾（B97 波 C2 裁决③）；dwell_s 形状错（转不了
          float／bool／NaN／±inf／负）不在本处抛，仍归 run_power_ladder 既有的
          发射前校验。
        - 错误面：循环发射线程启动失败／窗内发射中断 → BackendError 透传
          （reason=tx_thread_start_failed／tx_aborted_in_window；先停发射，阶梯
          段异常口径同前补 protocol_stop aborted）；阶梯收尾的 finally 另做一次
          幂等的防御性停本档发射（停发射自身抛错不掩盖在途异常）。

    R174、R176（演进轮⑭ B99，2026-11-25）judge_window 事件与可判帧门槛：
        - 事件：基线与每档各落一条 judge_window 事件（events.jsonl；键集与口径见
          summarize_judge_window）——基线一条紧随 baseline 事件（不放行的提前
          返回之前也落盘），每档一条在该档判据之后（见 _make_failure_cb）；协议
          结果字典不复制事件；
        - 真串口链（ctx['dut']['source'] 为 'esp32'/'nrf24'）帧数口径下可判帧门槛
          min_judged＝ceil(0.8 × 帧数)（scenario['baseline']／ctx['baseline'] 显式
          给了 min_judged 则用其值）：基线帧数＝min_frames（缺省 10 → 门槛 8），
          n_judged ≥ min_judged 且 PER 均值 < 0.05 才放行——帧数足而可判帧不足 →
          passed=False、stop_reason='insufficient_baseline_judged'；各档帧数＝
          judge_min_samples，n_judged < min_judged → 该档 comparable=False、不参与
          失效判定、阶梯继续；整轮无可比档 → status='completed' 且
          comparable_levels=0（不判通过也不判失效）；
        - sim 样本数口径零变（门槛不参与判定，threshold_cfg 原样传
          run_baseline_check）。

    R178（演进轮⑭ B100，2026-11-25）发射看门狗（window 模式；防故障安全网、不是授权
        预算）：
        - 单档自发射起点起超过 level_s、或单轮累计发射达到 run_s，即置停旗停发射并记
          tx_watchdog{scope: level|run, elapsed_s} 事件；缺省上限取协议模块常量
          （20 秒／240 秒），ctx['tx_watchdog_limits'] 给了就整体覆盖（须齐备且合法
          ——测试用短超时走这里，不加场景键）；burst 不设看门狗、不看这个入参；
        - 接线：每档发射钩子把上限、触发回调（定时器线程里只做一件事——落 tx_watchdog
          事件，run_dir 为 None 空操作）与单轮累计账 {"emitted_s"}（一轮一个、跨档持有：
          正常收尾的档把实际发射时长计入，看门狗触发的不计）交给 start_level_emission
          上弦，stop_level_emission 撤弦；
        - 跳闸后的走向：判据回调落一条不可比的 judge_window（原因码 tx_watchdog）后上抛
          BackendError（reason=tx_watchdog），整轮中止——经阶梯与协议既有异常路径补
          protocol_stop(status='aborted')，不继续下一档；判据回调在拉帧与预算泵出的每轮
          开头查看本档看门狗，已触发即不再等帧。同一处另上报「置旗后发射线程未在
          join 上限内结束」（reason=tx_stop_unconfirmed，同样 aborted 收尾）；窗内发射
          中断（tx_aborted_in_window）仍优先。协议结果字典不增键。

    R181（演进轮⑭ B101，2026-11-25）真实串口源等链路连通（source 为 'esp32'/'nrf24' 且
        serial_config.source 不是 'lines'；sim／replay 与 lines 静态注入源无等待、事件序列
        里没有 link_ready）：
        - 位置：protocol_start 事件之后、基线窗之前。先经 _open_dut_source 取判据源——
          它是首消费方：实例化串口流并写回 ctx['dut_serial_stream']（B91 单例共享的既有
          机制）；这一步落在原 ctx 上，故阶段③既有的那次调用拿到的必是同一实例；
        - 流的归属与借用视图：真流归协议这一轮所有。基线采集（record_run_streams，入参是
          ctx 的浅拷贝）拿到的不是真流，而是只给这一份拷贝的借用视图
          _BorrowedDutStream（取帧透传、per_tick_idle 现读、close 空操作）——采集的收尾会
          close 它拿到的流，视图挡住这一下，真流不被关闭，阶段③各档照常取帧。原 ctx 上的
          缓存不动。lines 注入源与 sim 不经此（没有提前打开的流，采集照旧自建自关）；
        - 不等连通的注入源：serial_config.source == 'lines' 是回放性质的静态注入源，等连通
          只会白吃一帧、把注入脚本错位——不调 wait_for_link_ready、不落 link_ready，判据源
          仍只在阶段③打开一次。serial_config 缺省、None 或不是 dict 一律按真实串口对待
          （与驱动 _validate_config 的缺省一致；不是 dict 的形状由驱动去拒，本处不抛）；
        - 等待：wait_for_link_ready(dut_iter, timeout) 只消费帧、不发射、不落盘——取到首帧
          sent_delta>0 且非 counter_reset／counter_reset_err 的 KPI 帧即连通，立即返回；
          被它消费掉的帧（含那一帧连通帧）不再交回基线窗。取帧空等（StopIteration 且流的
          per_tick_idle 为真）只是尚未连通、等到截止；流已终结（耗尽／读线程错误终态／
          已 close，或缺该属性的生成器流）立即判未连通、不白等到截止。读线程异常原样上抛
          （此时尚未发射）；
        - 事件：link_ready{ready, waited_s}——waited_s 自调用 wait_for_link_ready 起算的
          实际经过秒数（单次取帧自身可能阻塞约 0.5 秒，故可略超超时值）；
        - 超时：dut.link_ready_timeout_s（缺省 20 秒）经模块内叶 _link_ready_timeout_s 读取
          与校验，取值在 protocol_start 之前——非法即 ProtocolError、不留半截事件；
        - 未连通：status='baseline_rejected'、plan 与 baseline 为 None、failure_levels 空、
          steps_executed／comparable_levels／levels_scanned 均 0、stopped_early False、note
          含 link_not_ready 与实际等待秒数；事件 baseline{passed False, per_mean None,
          n_judged 0, stop_reason 'link_not_ready'} 与 protocol_stop{status
          baseline_rejected, stopped_at None, steps_executed 0}。全程零发射——不调
          record_run_streams、不触碰发射后端，不落基线 judge_window（无窗）。读事件流的
          下游（报告）靠 baseline 事件取 stop_reason，故这条路径也落它。

    R200（演进轮⑭ B101，2026-11-25）阶梯不再失效即停——判据触发后继续扫描：
        - 任何后端下功率阶梯都走完全部档位：判据在某档触发后不再中断，之后各档照常
          「下发→发射→power_step→判据」，每档各落一条 judge_window 事件；ladder_stop 与
          protocol_stop 在末档之后发出（ladder_stop 的 stopped_at 与 failure_detail 取首个
          超阈档）；
        - failure_level 事件与 failure_levels 只记首个超阈档：判据回调只在首次触发时登记
          state['failure']（见 _make_failure_cb）；④ 失效登记的发出条件（阶梯 reason 为
          'failure' 且 state['failure'] 已登记）不动；
        - 状态词汇沿既有：判据触发过即 status='failed'（含义＝链路在某一档失效，不是
          运行失败），否则 'completed'；stopped_at＝首个超阈档序号（失效电平表取法不变）；
        - 结果增 levels_scanned（实际扫描档数，与 steps_executed 同值）与 stopped_early（新
          run 恒 False；R200 之前的存量早停 run 缺该键，回读口径见
          run_power_ladder.read_stopped_early）；基线拒收的两条路径（基线不放行、链路未
          连通）同增 0／False，键集跨状态一致。sim 行为随之改变（「sim 零回归」的有意
          变更例外）。
    """
    if not isinstance(ctx, dict):
        raise ProtocolError(f"ctx 必须为 dict，收到 {type(ctx).__name__}")
    if scenario is None:
        scenario = ctx.get("scenario")
    if not isinstance(scenario, dict):
        raise ProtocolError(
            f"scenario 缺失或非 dict（参数直给或 ctx['scenario']），收到 {scenario!r}"
        )
    run_dir_raw = ctx.get("run_dir")
    if run_dir_raw is None or not isinstance(run_dir_raw, (str, os.PathLike)):
        raise ProtocolError(
            f"ctx['run_dir'] 缺失或非路径（基线采集与事件落盘目录），收到 {run_dir_raw!r}"
        )
    run_dir = os.fspath(run_dir_raw)
    backend = ctx.get("backend")
    link_power_db = ctx.get("link_power_db", 0.0)
    if not _finite_number(link_power_db):
        raise ProtocolError(
            f"ctx['link_power_db'] 须为有限实数（被测链路发射功率 dBm），"
            f"收到 {link_power_db!r}"
        )

    # R173（演进轮⑭ 2026-11-25）每档发射跨度读入：缺键（或 None）＝burst（现行为
    # 逐位不变）。场景里的值不归一（" Window " 原样传到本层）——归一归本层
    # （strip().lower()，与装载校验 _check_envelope_keys 同口径）；白名单外→
    # ProtocolError（发射前、场景形状错口径：此刻尚未合成、未落事件、不触碰
    # 后端）。枚举与装载校验同源（EMISSION_SPAN_WHITELIST，协议侧不另抄）。
    raw_span = scenario.get("emission_span")
    emission_mode = "burst"
    if raw_span is not None:
        emission_mode = str(raw_span).strip().lower()
        if emission_mode not in EMISSION_SPAN_WHITELIST:
            raise ProtocolError(
                f"scenario['emission_span'] 应为 {sorted(EMISSION_SPAN_WHITELIST)} 之一"
                f"（大小写不敏感），收到 {raw_span!r}"
            )

    # 演进轮⑭ B100（R178）发射看门狗上限：缺省取协议模块常量，ctx['tx_watchdog_limits']
    # 给了就整体覆盖（dict 副本——调用方的 dict 不被改写）。window 模式在任何事件落盘
    # 之前校验一次：上限不合法即 ValueError、不留半截事件（与「看门狗入参不合法就不该
    # 开始发射」同理；口径同 start_level_emission 的发射前校验——这里只校验，不起定时器、
    # 不置停旗）。burst 模式不设看门狗、不看这个入参。
    watchdog_limits: object = {"level_s": _WATCHDOG_LEVEL_S, "run_s": _WATCHDOG_RUN_S}
    override = ctx.get("tx_watchdog_limits")
    if override is not None:
        # 是 dict 则取副本；非 dict 原样交给下方校验报 ValueError（点名 limits）。
        watchdog_limits = dict(override) if isinstance(override, dict) else override
    if emission_mode == "window":
        validate_watchdog_setup(
            threading.Event(),
            watchdog_limits,
            lambda scope, elapsed_s: None,
            {"emitted_s": 0.0},
        )

    # ---------- ① 样式合成 + 带宽校验（发射前，ProtocolError 域） ----------
    canonical, params = _build_style_params(scenario)
    try:
        iq, meta = synthesize_style(params)
    except StyleError as exc:
        raise ProtocolError(
            f"干扰样式合成失败（style={canonical!r}）: {exc}"
        ) from exc
    jam_bw_hz = _check_bandwidth(canonical, meta, scenario)
    bandwidth_skip_note = (
        None if scenario.get("victim_bw_hz") is not None else "victim_bw_hz 缺失，带宽校验跳过"
    )
    # 基线门槛配置的解析与校验放在任何事件落盘之前（B99 批间门处置·对抗 M-3：真串口链
    # 下 baseline.min_frames 为负等畸形配置自此在 protocol_start 之前即被拒——改前是静默
    # 放行，本批初版则是在落完 protocol_start／baseline 两条事件后才抛、事件留半截）。
    threshold_cfg = scenario.get("baseline")
    if not isinstance(threshold_cfg, dict):
        threshold_cfg = ctx.get("baseline") if isinstance(ctx.get("baseline"), dict) else None
    # 演进轮⑭ B99（R174）基线可判帧门槛与窗口径：真串口链（ctx['dut']['source'] 为
    # esp32／nrf24）走帧数口径——门槛 min_judged＝ceil(0.8 × min_frames)（min_frames=10
    # → 8，与 run_baseline_check 的缺省同式）；sim 样本数口径不设门槛（事件里记 0、
    # threshold_cfg 原样——读数零变）。有效门槛：threshold_cfg 是 dict 时取其显式给的
    # min_judged，没给则按其 min_frames（没给取 DEFAULT_MIN_FRAMES）算；threshold_cfg
    # 为 None 时按 DEFAULT_MIN_FRAMES 算。门槛不另注入 threshold_cfg（主会话 B99
    # 处置：原注入行与 run_baseline_check 的缺省门槛恒同值、删掉也没有用例能察觉——
    # 冗余分支不留）：threshold_cfg 原样传 run_baseline_check，那边缺省即
    # ceil(0.8×min_frames)、显式给了 min_judged 则用其值，与这里算出的有效门槛同值；
    # 这里算出来只为基线 judge_window 事件的可比性。
    serial_link = (
        isinstance(ctx.get("dut"), dict)
        and ctx["dut"].get("source") in ("esp32", "nrf24")
    )
    # 演进轮⑭ B101（R181）静态注入源不等链路连通：serial_config.source == "lines" 是回放
    # 性质的注入源（录好的串口行），不是真实串口——等连通只会白吃一帧、把注入脚本错位。
    # 只有真实串口源才等。serial_config 缺省、None 或不是 dict（后者是驱动会拒的形状——
    # 不在本处抛）一律按 "serial" 对待，与驱动 _validate_config 的缺省一致；source 原样
    # 比对（同驱动的选源比对，不归一大小写与空白）。真串口链的帧数口径判定（上面的
    # serial_link）不受影响——lines 源仍按帧数口径算门槛。
    dut_serial_cfg = ctx["dut"].get("serial_config") if serial_link else None
    static_injection = (
        isinstance(dut_serial_cfg, dict)
        and dut_serial_cfg.get("source", "serial") == "lines"
    )
    baseline_min_judged = 0
    if serial_link:
        cfg = threshold_cfg if isinstance(threshold_cfg, dict) else {}
        if "min_judged" in cfg:
            baseline_min_judged = cfg["min_judged"]
        else:
            min_frames_eff = cfg.get("min_frames", DEFAULT_MIN_FRAMES)
            # 帧数下限须为非负 int（bool 拒）：负值会让“帧数不足”判定恒不成立（改前静默
            # 放行）、算出的门槛也为负——在任何事件落盘之前即拒。
            if (
                isinstance(min_frames_eff, bool)
                or not isinstance(min_frames_eff, int)
                or min_frames_eff < 0
            ):
                raise ValueError(
                    "baseline.min_frames 须为非负 int（真串口链帧数口径的帧数下限），收到 "
                    f"{type(min_frames_eff).__name__}: {min_frames_eff!r}"
                )
            baseline_min_judged = math.ceil(_JUDGED_FRAME_RATIO * min_frames_eff)

    # 演进轮⑭ B101（R181）链路连通等待的超时取值：在 protocol_start 事件落盘之前经模块内
    # 叶 _link_ready_timeout_s 读取并校验 dut.link_ready_timeout_s（缺省 20 秒）——非法即
    # ProtocolError，此刻任何事件都还没落、后端没被触碰（与 B99／B100 的“畸形配置早拒、
    # 不留半截事件”同口径）。sim／replay 不等待连通，但非法配置同样在此被拒（该键的
    # 校验不随数据源走）。
    link_ready_timeout_s = _link_ready_timeout_s(ctx)

    # R162 部分带占用注记：partial_band fraction<1 时 protocol_start 事件增
    # partial_band_occupied 键（jam_bw_hz/victim_bw_hz/占比%——报告口径脚注
    # "部分频带占用 N%"由该事件承载）；其余情形不落键（事件形状零变）。
    partial_occupied = _partial_band_occupied(canonical, meta, scenario, jam_bw_hz)
    protocol_start_event = {
        "type": "protocol_start",
        "style": meta.get("style", canonical),
        "victim_bw_hz": scenario.get("victim_bw_hz"),
        "jam_bw_hz": jam_bw_hz,
        "link_power_db": float(link_power_db),
        "n_samples": meta.get("n_samples"),
    }
    if partial_occupied is not None:
        protocol_start_event["partial_band_occupied"] = partial_occupied
    append_event(run_dir, protocol_start_event)

    # 演进轮⑭ B101（R181）真串口链等链路连通：协议起点之后、基线窗之前。先经
    # _open_dut_source 取判据源——它是首消费方：实例化串口流并写回 ctx['dut_serial_stream']
    # （B91 单例共享的既有机制，防双开同口），阶段③既有的那次调用拿到的是同一实例；下面的
    # 基线采集拿到的是它的借用视图（_BorrowedDutStream，见阶段②）。wait_for_link_ready 只
    # 消费帧、不发射、不落盘：等到流首帧之后首个带新发包的 KPI 帧即连通（流首帧只定
    # 计数基线，不作连通帧——B105 判据加固），被它消费掉的帧不再交回
    # 基线窗；到截止（或帧流已终结）仍无连通帧 → 未连通。
    # 未连通：全程零发射——不调 record_run_streams（无基线窗）、不落基线 judge_window；
    # 落 baseline 事件（stop_reason=link_not_ready——读事件流的下游靠它取原因码，词汇沿
    # 既有）与 protocol_stop(baseline_rejected) 后返回，结果 baseline 为 None。sim／replay
    # （serial_link 为假）与 lines 静态注入源（static_injection 为真）不走这段——流程与
    # R181 之前逐字相同（判据源仍只在阶段③打开一次），事件序列除 R200 的全程扫描外零变。
    if serial_link and not static_injection:
        dut_iter, source = _open_dut_source(ctx, scenario)
        link = wait_for_link_ready(dut_iter, link_ready_timeout_s)
        append_event(
            run_dir,
            {
                "type": "link_ready",
                "ready": link["ready"],
                "waited_s": link["waited_s"],
            },
        )
        if not link["ready"]:
            append_event(
                run_dir,
                {
                    "type": "baseline",
                    "passed": False,
                    "per_mean": None,
                    "n_judged": 0,
                    "stop_reason": "link_not_ready",
                },
            )
            append_event(
                run_dir,
                {
                    "type": "protocol_stop",
                    "status": "baseline_rejected",
                    "stopped_at": None,
                    "steps_executed": 0,
                },
            )
            # 批间门处置：这条流是上面等连通前打开的，后面再没有消费方——协议返回前关掉。
            _close_dut_stream(ctx)
            return {
                "status": "baseline_rejected",
                "plan": None,
                "failure_levels": [],
                "steps_executed": 0,
                "baseline": None,
                "stopped_at": None,
                "note": (
                    f"baseline_rejected: link_not_ready（等了 {link['waited_s']:.3f} 秒仍未见带"
                    f"新发包的 KPI 帧——链路连通等待上限 {link_ready_timeout_s:g} 秒；基线未采、"
                    f"阶梯未起、全程未发射）"
                ),
                "comparable_levels": 0,
                "levels_scanned": 0,
                "stopped_early": False,
            }

    # ---------- ② 基线窗口：record_run_streams 无干扰采集→run_baseline_check ----------
    baseline_samples = _positive_int(
        scenario.get("baseline_samples", _DEFAULT_BASELINE_SAMPLES),
        "scenario['baseline_samples']",
    )
    baseline_ctx = dict(ctx)
    baseline_ctx["scenario"] = scenario  # 直给 scenario 时共享给采集（信号电平等）
    baseline_ctx["record"] = False  # 基线段不录制（录制归 run_demo 采集阶段）
    baseline_ctx["stop"] = None  # 不继承调用方停检凭据
    baseline_ctx["jam_events"] = []  # 无干扰窗口：jam 事件流空（口径见证）
    # 演进轮⑭ B101（R181）真串口链：基线采集拿到的判据源流是借用视图（_BorrowedDutStream
    # ——取帧透传、close 空操作），不是 ctx 里缓存的那条真流。record_run_streams 的收尾会
    # close 它拿到的流；真流归协议这一轮所有，阶段③的判据路与 run_demo 的录制阶段还要用。
    # 只改这份基线采集用的拷贝——原 ctx 上的缓存不动。lines 注入源与 sim 不经此（没有
    # 提前打开的流，采集照旧自建自关）。
    if serial_link and not static_injection:
        baseline_ctx["dut_serial_stream"] = (_BorrowedDutStream(dut_iter), source)
    if isinstance(ctx.get("dut"), dict) and ctx["dut"].get("source") == "sim":
        dedicated = ctx.get("baseline_sim_events")
        if dedicated is None:
            dedicated = ctx["dut"].get("baseline_events")
        if dedicated is None:
            dedicated = _baseline_sim_events(ctx["dut"], scenario, baseline_samples)
        baseline_ctx["sim_events"] = dedicated
    # B91 现场快通道：基线段墙钟护栏——真串口静默口（复位未恢复）拉不满
    # max_kpi_rows 时不无限等（10 帧≈5s 口径×4 余量）；到点收束交
    # run_baseline_check 判 insufficient（拒收语义不变）。
    # 授权轮 2026-11-17：场景频率显式携带（R139 center 注入正源——与
    # run_demo 采集段同口径；基线段先于子扫换频、当前读数本就正确，统一口径
    # 防段序演进口径漂移）。
    baseline_ctx["scenario_freq_hz"] = scenario.get("freq_hz")
    record_run_streams(
        baseline_ctx,
        max_kpi_rows=baseline_samples,
        max_seconds=_BASELINE_MAX_SECONDS,
    )
    # 演进轮⑭ B99（R174、R176）：基线行只读一次——run_baseline_check 的输入与基线
    # judge_window 事件的样本是同一份回读行（kpi.csv → judge_per/rssi_dbm/source＋
    # 三格增量，见 _baseline_rows）。
    baseline_rows = _baseline_rows(run_dir)
    baseline = run_baseline_check(baseline_rows, threshold_cfg)
    append_event(
        run_dir,
        {
            "type": "baseline",
            "passed": baseline["passed"],
            "per_mean": baseline["per_mean"],
            "n_judged": baseline["n_judged"],
            "stop_reason": baseline["stop_reason"],
        },
    )
    # 演进轮⑭ B99（R176 ②）基线窗的 judge_window 事件：紧随 baseline 事件、先于不放行
    # 的提前返回落盘（拒收的基线同样如实留事件）。档信息两者皆 None（基线窗无档）、
    # 发射区间 None（基线段不发射）；per_mean 取 run_baseline_check 的判据均值；可比性：
    # 基线因样本／帧数／可判帧不足被拒时事件即不可比（原因码按窗口径映射——真串口链
    # insufficient_judged_frames、样本数口径 insufficient_samples；B99 批间门处置·对抗
    # M-2：基线 9 帧全可判时基线因帧数不足拒收、事件曾记 comparable=True），其余情形
    # （放行或仅因 PER 超阈被拒）由 summarize_judge_window 按行 source 自判窗口径
    # （真串口链：可判帧数 ≥ 门槛且至少一帧可判——R174；样本数口径：至少一帧可判且有均值）。
    baseline_incomparable = None
    if baseline["stop_reason"] in (
        "insufficient_baseline_frames",
        "insufficient_baseline_judged",
        "insufficient_baseline_samples",
    ):
        baseline_incomparable = (
            "insufficient_judged_frames" if serial_link else "insufficient_samples"
        )
    append_event(
        run_dir,
        {
            "type": "judge_window",
            **summarize_judge_window(
                baseline_rows,
                {"level_index": None, "level_db": None},
                None,
                baseline_min_judged,
                emission_mode,
                per_mean=baseline["per_mean"],
                incomparable_reason=baseline_incomparable,
            ),
        },
    )
    if not baseline["passed"]:
        # 不放行→中止（不抛——退出码语义归调用方）；未起发射无需停发射。
        append_event(
            run_dir,
            {
                "type": "protocol_stop",
                "status": "baseline_rejected",
                "stopped_at": None,
                "steps_executed": 0,
            },
        )
        if serial_link and not static_injection:
            # 批间门处置：真实串口链的流是协议在等连通前打开的（基线采集拿到的只是
            # 借用视图）——拒收后没有消费方，协议返回前关掉。lines 注入源与 sim 的流由
            # 基线采集自建自关，不在此列。
            _close_dut_stream(ctx)
        return {
            "status": "baseline_rejected",
            "plan": None,
            "failure_levels": [],
            "steps_executed": 0,
            "baseline": baseline,
            "stopped_at": None,
            "note": (
                f"baseline_rejected: {baseline['stop_reason']}"
                f"（{baseline['advice']}）"
            ),
            "comparable_levels": 0,
            # 演进轮⑭ B101（R200）：未起阶梯——实际扫描 0 档；键集跨状态一致。
            "levels_scanned": 0,
            "stopped_early": False,
        }

    # ---------- ③ 阶梯：判据路自管 DUT 采集，每档重发（R137）→run_power_ladder ----------
    threshold = scenario.get(
        "per_threshold", scenario.get("failure_threshold", _DEFAULT_PER_THRESHOLD)
    )
    check_failure({"per": None}, threshold)  # 阈值域预检（发射前拒绝）
    # B13 复审低#2：判据窗样本数两级回落 scenario > ctx > 缺省（同 dwell_s）。
    min_samples_value = scenario.get("judge_min_samples")
    if min_samples_value is None:
        min_samples_value = ctx.get("judge_min_samples")
    if min_samples_value is None:
        min_samples_value = _DEFAULT_JUDGE_MIN_SAMPLES
    min_samples = _positive_int(
        min_samples_value, "scenario/ctx['judge_min_samples']"
    )
    dut_iter, source = _open_dut_source(ctx, scenario)

    start_tx = getattr(backend, "start_tx", None) if backend is not None else None
    tap_kit = None  # R88 交错缝装配结果：None=不接线（ladder 调用不传 dwell_cb）
    rung_tx_cb = None  # R137（域三十一）每档发射钩子：None=无可发射后端（零发射现状）
    # R173（演进轮⑭ 2026-11-25）：交给 start_level_emission 的发射后端——带固定
    # tx_kwargs 的薄代理，或（tx_kwargs 为空时）原后端本身。
    emission_backend = backend
    # R173：window＋sim 的循环发射块数上限（None＝不设上限；下方按模式与后端能力定）。
    max_blocks = None
    if callable(start_tx):
        # R136（域三十）：log 观察回调透传——仅对有 last_tx_stats 的后端（b210
        # 鸭子判据，R96 get_tx_gain 同构机制）；sim/replay 恒不传=零扰动。
        log_cb = ctx.get("log") if hasattr(backend, "last_tx_stats") else None
        tx_kwargs = {"log": log_cb} if log_cb is not None else {}

        # R173（演进轮⑭ 2026-11-25）发射后端薄代理：只包 start_tx，其余属性经
        # __getattr__ 透传。start_level_emission 只调 backend.start_tx——burst 调
        # start_tx(list)、window 调 start_tx(iterable)，R136 的 log 观察回调两种
        # 模式都不能丢，故 tx_kwargs 非空时经代理固定带上；tx_kwargs 为空（sim/
        # replay 等无 last_tx_stats 的后端）burst 不包，直接用原后端（零关键字，
        # 逐字沿旧）。
        # B97 波 C2 裁决②（sim 预算泵出）：代理另带计数器 emitted（{"n": 已产出
        # 块数}；None＝不计数）——window 档 start_tx 把收到的块迭代器包一层计数
        # 生成器再交后端，后端每取走一块 n 加一；burst 分支不涉及。sim 无
        # last_tx_stats、tx_kwargs 为空，上面那条规则下本不会有代理，故 window＋sim
        # 的计数代理由每档发射钩子现建（见 _per_rung_start_tx）。
        class _LevelTxProxy:
            """R173 发射后端薄代理（函数内嵌套小类，口径见上方注释）。"""

            def __init__(self, emitted=None) -> None:
                self.emitted = emitted  # {"n": 本档已产出块数} 或 None（不计数）

            def __getattr__(self, name):
                return getattr(backend, name)

            def start_tx(self, iq_blocks):
                if emission_mode == "window":
                    if self.emitted is None:
                        return start_tx(iq_blocks, **tx_kwargs)
                    emitted = self.emitted

                    def _counting(blocks):
                        for block in blocks:
                            emitted["n"] += 1  # 取走一块即计一块（先计后交，计数不滞后）
                            yield block

                    return start_tx(_counting(iq_blocks), **tx_kwargs)
                return start_tx([iq], **tx_kwargs)

        if tx_kwargs:
            emission_backend = _LevelTxProxy()

        # R137（域三十一）每档重发：开场单次 start_tx 移除——iq 仍只合成一次
        # （波形与档无关，功率由每档衰减档承担），发射动作改经 rung_tx_cb 闭包
        # 由 ladder 每档「set_channel_attenuation 之后、power_step 事件之前」执行
        # 一次；每档发射异常经钩子透传→ladder「先停发射再透传」链兜底（本函数
        # 开场 try/except 兜底随单次发射一并移除，收尾次序零改）。
        # R173（演进轮⑭ 2026-11-25）每档发射改经 start_level_emission 按模式启动：
        # burst＝一次性 start_tx([iq], **tx_kwargs) 逐字沿旧（只多该次突发的起止
        # 登记，异常原样上抛）；window＝起循环发射线程、持续到判据回调 finally 停
        # 发射。每档新建一个停旗——上一档的停旗已置位，复用会让本档一块都发不出。
        # 返回句柄挂 state['level_handle']（burst 恒 None 照写——判据回调按它停本档
        # 发射）。state 在下方 try 内才定义：闭包按调用时解析，钩子只经
        # run_power_ladder 调用、必在 state 赋值之后。阶梯调用钩子的次序不变。
        # 演进轮⑭ B100（R178）发射看门狗的单轮累计账与触发回调：一轮一个账
        # {"emitted_s": …}，由 start_level_emission 上弦、stop_level_emission 撤弦时跨档
        # 累计（正常收尾的档把实际发射时长计入，看门狗触发的不计）。触发回调在定时器
        # 线程里跑——只做一件事：run_dir 不为 None 时落 tx_watchdog 事件（落事件出错由
        # tx_watchdog 留档在句柄，判据回调上抛时带进异常消息）。
        run_budget = {"emitted_s": 0.0}

        def _on_watchdog_trip(scope: str, elapsed_s: float) -> None:
            if run_dir is not None:
                append_event(
                    run_dir,
                    {"type": "tx_watchdog", "scope": scope, "elapsed_s": elapsed_s},
                )

        def _per_rung_start_tx():
            # 本档序号（0 起，阶梯按计划档序每档恰调一次）——发射线程启动失败时定位档信息用。
            rung_index = state.get("rung_calls", 0)
            state["rung_calls"] = rung_index + 1
            stop_event = threading.Event()
            # B97 波 C2 裁决②（sim 预算泵出）：window＋sim（max_blocks 不为 None）每档
            # 现建一个带新计数器的代理，并把「本档块数预算／已产出块数」两个引用挂进
            # state 供判据回调拉完预算；其余情形（burst、不设上限的 B210 等）两键置
            # None——判据回调不走泵出。
            emitted = None
            if emission_mode == "window" and max_blocks is not None:
                emitted = {"n": 0}
            state["emit_budget_blocks"] = max_blocks if emitted is not None else None
            state["emitted_blocks"] = emitted
            # 演进轮⑭ B100（R178）：window 模式每档上弦看门狗（上限、触发回调、单轮累计账）；
            # burst 不设看门狗——三者仍传 None。
            _window_mode = emission_mode == "window"
            try:
                handle, _tx_start_ts = start_level_emission(
                    emission_mode,
                    _LevelTxProxy(emitted) if emitted is not None else emission_backend,
                    iq,
                    stop_event,
                    watchdog_limits=watchdog_limits if _window_mode else None,
                    watchdog_on_trip=_on_watchdog_trip if _window_mode else None,
                    watchdog_run_budget=run_budget if _window_mode else None,
                    max_blocks=max_blocks,
                )
            except BackendError as exc:
                # 演进轮⑭ B99 批间门处置（对抗 M-1）：发射线程启动失败（reason=
                # tx_thread_start_failed）的那一档也留一条 judge_window 事件——R173“该档
                # judge_window.comparable=false”、R176 ②“每档一条”；空窗、per_mean=None、
                # 原因码 tx_start_failed。档信息取阶梯计划（与 run_power_ladder 同一
                # plan_ladder_steps）里同序号的档。落事件的任何出错都吞掉，绝不掩盖原异常。
                if (
                    getattr(exc, "reason", None) == "tx_thread_start_failed"
                    and state.get("run_dir") is not None
                ):
                    try:
                        rung = {}
                        steps = plan_ladder_steps(link_power_db, ladder_params)["steps"]
                        if rung_index < len(steps):
                            rung = steps[rung_index]
                        append_event(
                            state["run_dir"],
                            {
                                "type": "judge_window",
                                **summarize_judge_window(
                                    [],
                                    {
                                        "level_index": rung.get("step"),
                                        "level_db": rung.get("target_db"),
                                    },
                                    None,
                                    state.get("min_judged") or 0,
                                    emission_mode,
                                    per_mean=None,
                                    incomparable_reason="tx_start_failed",
                                ),
                            },
                        )
                    except Exception:  # noqa: BLE001 - 绝不掩盖原 BackendError
                        pass
                raise
            state["level_handle"] = handle
            return handle

        rung_tx_cb = _per_rung_start_tx

        # R88 交错缝装配（发射窗监测采集）：ladder 调用前装配——首档发射发生在
        # 装配后（发射窗覆盖每档）；返回值仅决定 ladder 的 dwell_cb 传参；None
        # （replay/无 backend/白名单外）→ 不传（现状调用不变）。块缓冲挂
        # ctx['tx_window_blocks']（run_demo 采集阶段 record_run_streams 前置消费
        # ——录音窗覆盖发射窗）。B44 对抗 I-2 同口径保护保留：装配若抛（如
        # capabilities 涉 IO 抛错）先停发射再透传——每档重发下装配期尚无发射，
        # 停发射为防御性幂等调用，不留发射登记态残留。
        try:
            tap_kit = tap_tx_window_blocks(ctx)
        except BaseException as exc:  # noqa: BLE001 - 先停发射再透传（含信号族）
            stop_transmit_safely(
                backend,
                context={
                    "origin": "execute_gb42590_protocol",
                    "reason": "tap_assembly_error",
                    "error": f"{type(exc).__name__}: {exc}",
                },
                run_token=ctx.get("run_token"),
            )
            raise

    # R98 门禁 I2：tap 装配返回到 ladder try 之间的任何异常也必须先停发射并
    # 关闭采集线程（防 reader 泄漏/绕过停发射）；正常路径由下方 ladder finally 收尾。
    try:
        state = {
            "dut_iter": dut_iter,
            "source": source,
            "min_samples": min_samples,
            "threshold": threshold,
            "failure": None,
            # B92 判据帧消费修复：真串口源（serial_config source='serial'）判据路
            # 每档拉帧前排空队列积压（口径见 _drain_queue/_serial_backlog_source）。
            "drain_backlog": _serial_backlog_source(ctx, source),
            # 走查环 F2：判据窗样本归一留痕（sink 在位时镜像给 run_demo 采集后重追加）。
            "kpi_rows": [],
            "kpi_sink": ctx.get("judge_kpi_sink"),
            "kpi_live_cb": ctx.get("judge_kpi_live_cb"),
            "spec_live_cb": ctx.get("tx_live_spectrum_cb"),
            # R173（演进轮⑭ 2026-11-25）判据回调的 window 契约三键（口径见
            # _make_failure_cb docstring）：emission_mode（"burst"/"window"）、
            # level_handle（本档 window 发射句柄，每档发射钩子写入；burst 恒 None）、
            # tap_tick（窗内 tick：一次「停检→(tick)」即返回——sim 拉一块监测数据，
            # B210 只停检；无 tap 装配则 None）。
            "emission_mode": emission_mode,
            "level_handle": None,
            "tap_tick": (lambda: tap_kit["dwell_cb"](0.0)) if tap_kit is not None else None,
            # B97 波 C2 裁决②（sim 预算泵出）两键：'emit_budget_blocks'（window＋sim＝
            # 本档块数上限，其余 None）、'emitted_blocks'（同情形＝计数代理的计数器
            # {"n": 已产出块数}，其余 None）——每档发射钩子逐档写入；两者在位且
            # tap_tick 可调用时，判据回调在拉帧循环之后把本档预算拉完。
            "emit_budget_blocks": None,
            "emitted_blocks": None,
            # 演进轮⑭ B99（R174、R176）判据回调的 judge_window 三键（口径见
            # _make_failure_cb docstring）：run_dir（事件落盘目录）、min_judged（真串口
            # 链帧数口径的可判帧门槛＝ceil(0.8 × judge_min_samples)；sim 样本数口径
            # None）、comparable_levels（可比档计数，从 0 起——汇总结果透出）。
            "run_dir": run_dir,
            "min_judged": (
                math.ceil(_JUDGED_FRAME_RATIO * min_samples) if serial_link else None
            ),
            "comparable_levels": 0,
        }
        # R173（演进轮⑭ 2026-11-25）sim 惰性后端的循环发射块数上限：SimBackend 的
        # start_tx 只登记迭代器，发射样本数取决于窗内拉了多少监测块——给块迭代器
        # 设上限才能钉住「发射样本数不小于窗时长×fs、多出不足一块」。窗时长＝judge_min_samples ×
        # _KPI_FRAME_PERIOD_S（与装载校验同源常量），一块 len(iq) 样本。fs 取
        # scenario['fs']，取不到（缺失/非正/非有限）再看合成 meta（顶层 fs →
        # params.fs），再无则回落合成实际用的 _resolve_fs。其余模式/后端不设
        # （None＝不设上限，B210 同步发送行为零变）。本段在进阶梯前的那段 try 内：
        # 能力探测若抛错同走「先停发射再关采集」既有兜底。
        if emission_mode == "window" and backend is not None:
            _caps_getter = getattr(backend, "capabilities", None)
            _caps = _caps_getter() if callable(_caps_getter) else None
            if isinstance(_caps, dict) and _caps.get("kind") == "sim":
                _meta_params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
                fs_hz = _resolve_fs(scenario)
                for _candidate in (scenario.get("fs"), meta.get("fs"), _meta_params.get("fs")):
                    if _finite_number(_candidate) and float(_candidate) > 0.0:
                        fs_hz = float(_candidate)
                        break
                max_blocks = max(
                    1, math.ceil(min_samples * _KPI_FRAME_PERIOD_S * fs_hz / len(iq))
                )
        ladder_params = (
            dict(scenario["ladder"])
            if isinstance(scenario.get("ladder"), dict)
            else {}
        )
        # D2／R52 审计豁免抬顶：场景 power_dbm > 缺省 0dBm 红线时，把阶梯截断顶与
        # 场景功率上限对齐（load_scenario 已要求超限必须带有效 power_waiver）。
        _scene_power = scenario.get("power_dbm")
        if (
            isinstance(_scene_power, (int, float))
            and not isinstance(_scene_power, bool)
            and float(_scene_power) > 0.0
        ):
            ladder_params.setdefault("redline_db", float(_scene_power))
        if not ladder_params:
            ladder_params = None
        # B13 复审低#2：档间停留两级回落 scenario > ctx > 缺省（域校验归
        # run_power_ladder 发射前拒绝：负/bool/NaN/±inf → ValueError）。
        dwell_s = scenario.get("dwell_s")
        if dwell_s is None:
            dwell_s = ctx.get("dwell_s")
        if dwell_s is None:
            dwell_s = _DEFAULT_DWELL_S
        # R173 发射前窗长复核（B96 批间门移交项）不在此处：放在下方调用 run_power_ladder
        # 的那个 try 内、紧贴调用之前（B97 波 C2 裁决③——被拒时补 protocol_stop aborted）。
        # R88 交错缝：装配非 None → ladder 传 dwell_cb（dwell 分片停检+逐 tick 拉
        # read_samples 入 ctx['tx_window_blocks']）；None → 不传（现状调用不变）。
        # R137（域三十一）：每档发射钩子接线——有可发射后端即传（None=零发射现状）。
        ladder_kwargs: dict = {}
        if tap_kit is not None:
            ladder_kwargs["dwell_cb"] = tap_kit["dwell_cb"]
        # R173（演进轮⑭ 2026-11-25）window 模式且有每档发射：停留回调改为立即
        # 返回的空操作——监测/录制的 tick 已在判据回调的拉帧循环里逐轮推进
        # （state['tap_tick']），不再单独停留一个 dwell_s（burst 与无发射能力的
        # 路径——replay／无 backend——沿既有，逐位不变）。
        if emission_mode == "window" and rung_tx_cb is not None:

            def _window_no_dwell(_dwell_s: float) -> None:
                return None

            ladder_kwargs["dwell_cb"] = _window_no_dwell
        if rung_tx_cb is not None:
            ladder_kwargs["rung_tx_cb"] = rung_tx_cb
    except BaseException:
        stop_transmit_safely(
            backend,
            context={
                "origin": "execute_gb42590_protocol",
                "reason": "pre_ladder_error",
            },
            run_token=ctx.get("run_token"),
        )
        if tap_kit is not None:
            try:
                tap_kit["close"]()
            except BaseException:  # noqa: BLE001 - 不掩盖原始异常
                pass
        raise

    # ladder 收尾（失效/走完/异常）均自停发射；判据回调异常同走先停发射再透传。
    try:
        # R173（演进轮⑭ 2026-11-25，B96 批间门移交项）发射前窗长复核：window 模式
        # 下每档发射须贯穿整个判据窗，有效 dwell_s 不得短于窗时长（judge_min_samples
        # × _KPI_FRAME_PERIOD_S，等号通过）。装载校验已查同一关系，但命令行 --dwell
        # 与 run_scenario(dwell_s=…) 是在场景校验**之后**改写 dwell_s（两级回落的
        # 最高层），会绕过装载期检查——故在进阶梯之前再核一次。只对「有效」dwell
        # 复核（口径同装载校验的 dwell_s_effective）：转不了 float／bool／NaN／±inf／
        # 负数不在此抛，留给 run_power_ladder 既有的发射前校验报它自己的错。
        # B97 波 C2 裁决③：复核放在调用阶梯的这个 try 内、紧贴调用之前——被拒时走
        # 本 try 的 except 尽力补 protocol_stop(status='aborted')，并走 finally 的
        # 防御性收尾（此刻尚无发射，均为幂等空操作）。
        if emission_mode == "window":
            try:
                window_s = min_samples * _KPI_FRAME_PERIOD_S
            except OverflowError:  # 天文 int 超 float 范围：窗时长必大于任何有限 dwell
                window_s = math.inf
            try:
                _dwell_value = float(dwell_s)
            except (TypeError, ValueError, OverflowError):
                _dwell_value = None
            if (
                isinstance(dwell_s, bool)
                or _dwell_value is None
                or not math.isfinite(_dwell_value)
                or _dwell_value < 0.0
            ):
                _dwell_value = None
            if _dwell_value is not None and _dwell_value < window_s:
                raise ValueError(
                    f"dwell_s 短于判据窗（dwell_shorter_than_window）：emission_span=window "
                    f"下须不小于 judge_min_samples × {_KPI_FRAME_PERIOD_S} 秒（串口链 KPI 帧 "
                    f"2 帧/秒），窗时长 {window_s} 秒（{min_samples} 帧），"
                    f"实际 dwell_s {_dwell_value!r} 秒（发射前复核：--dwell 覆盖发生在"
                    f"场景校验之后）"
                )
        ladder = run_power_ladder(
            ctx,
            ladder_params,
            failure_cb=_make_failure_cb(state),
            dwell_s=dwell_s,
            link_power_db=link_power_db,
            **ladder_kwargs,
        )
    except BaseException as exc:  # noqa: BLE001 - 透传前尽力补 aborted 终止事件
        # B13 复审低#3：判据回调/阶梯异常透传路径补 protocol_stop（status=
        # 'aborted'，error 摘要）尽力落盘——append_event 失败不再二次抛（原异常
        # 透传优先；停发射已由 ladder 内部「先停发射再透传」完成）。
        try:
            append_event(
                run_dir,
                {
                    "type": "protocol_stop",
                    "status": "aborted",
                    "stopped_at": None,
                    "steps_executed": None,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
        except Exception:  # noqa: BLE001 - 落盘尽力而为：绝不掩盖原异常
            pass
        raise
    finally:
        # R173（演进轮⑭ 2026-11-25）防御性收尾：本档循环发射若仍在途先停掉——正常
        # 路径判据回调已逐档停过并把句柄置 None，这里是幂等空操作；只有「钩子已起
        # 发射、判据回调的 finally 没走到」（如钩子与判据之间的 power_step 落盘抛错）
        # 才由这里兜底。先于下方 stop_transmit_safely：B210 的 stop_tx 不可依赖，
        # 停发射靠停旗＋join。停发射自身抛错（窗内发射中断）在此吞掉、不掩盖在途
        # 异常——窗内中断的正常上报路径是判据回调 finally 里的那次停发射（那里
        # 抛过之后结果已缓存，这里重复调用不再抛）。
        try:
            stop_level_emission(state.get("level_handle"))
        except Exception:  # noqa: BLE001 - 防御性收尾：绝不掩盖在途异常
            pass
        state["level_handle"] = None
        # R98②：ladder 结束/异常/急停路径均已先停发射（ladder 收尾/except 路径
        # 调 stop_transmit_safely）——finally 在此之后置停止旗并 join B210 采集
        # 线程（close 内部 ≤1s；sim 为空操作）。RX 流句柄交接顺序由此保证：
        # join 后主线程（后续 record_run_streams 采集泵）才继续 read_samples。
        # close 内线程异常在主线程重抛（不吞）；幂等（重复调用无副作用）。
        if tap_kit is not None:
            # 防御性前置：ladder 的发射前校验异常（dwell/判据形态/计划域）按其
            # 契约「透传不停发射」——本协议在 start_tx 之后才进 ladder，此路径
            # 由本 finally 补一次安全停（正常/运行期异常路径 ladder 已停，
            # 同 token 幂等返回 already_stopped，无额外动作）。
            stop_transmit_safely(
                backend,
                context={
                    "origin": "execute_gb42590_protocol",
                    "reason": "tap_capture_close",
                },
                run_token=ctx.get("run_token"),
            )
            tap_kit["close"]()

    # ---------- ④ 失效登记（P_crit）——发射已由 ladder 收尾停止 ----------
    failure_levels: list[dict] = []
    if ladder["reason"] == "failure" and state["failure"] is not None:
        entry = _record_failure_entry(state, ctx, scenario, canonical)
        failure_levels.append(entry)
        append_event(run_dir, {"type": "failure_level", **entry})

    # ---------- ⑤ 汇总 ----------
    # 演进轮⑭ B101（R200）：阶梯不再失效即停——判据触发后继续扫描到计划末档，ladder_stop
    # 与 protocol_stop 都在末档之后发出。reason=="failure" 的词汇沿既有（两处调用方按它定
    # 状态），含义是“判据触发过、已走完全程”，不再表示早停：status=failed 指“链路在某一档
    # 失效”（不是运行失败）；stopped_at 与失效电平仍取首个超阈档；steps_executed 即计划档数。
    reason = ladder["reason"]
    stopped_at = ladder["stopped_at"]
    steps_executed = len(ladder["executed"])
    if reason == "failure":
        status = "failed"
        note = (
            f"ladder failure: 判据于第 {stopped_at} 档触发"
            f"（stopped_at={stopped_at}），失效电平已登记 P_crit"
        )
    else:
        status = "completed"
        note = _COMPLETED_NOTES.get(
            reason, f"ladder {reason}: 判据未触发（未失效）"
        )
    if bandwidth_skip_note is not None:
        note = f"{note}；{bandwidth_skip_note}"
    append_event(
        run_dir,
        {
            "type": "protocol_stop",
            "status": status,
            "stopped_at": stopped_at,
            "steps_executed": steps_executed,
        },
    )
    return {
        "status": status,
        "plan": ladder["plan"],
        "failure_levels": failure_levels,
        "steps_executed": steps_executed,
        "baseline": baseline,
        "stopped_at": stopped_at,
        "note": note,
        # 演进轮⑭ B99（R174）：可比档计数（judge_window.comparable 为真的档数；整轮
        # 无可比档即 0——不判通过也不判失效）。
        "comparable_levels": state["comparable_levels"],
        # 演进轮⑭ B101（R200）：levels_scanned＝实际扫描档数（阶梯征询过判据的档数，
        # 与 steps_executed 同值）；stopped_early＝计划末档之前是否被终止（新 run 恒 False
        # ——判据触发后继续扫描；存量早停 run 的回读口径见 run_power_ladder.read_stopped_early）。
        "levels_scanned": ladder["levels_scanned"],
        "stopped_early": ladder["stopped_early"],
    }
