"""单场景执行阶段分派器：按 scenario_type 编排各功能块——重写规约与签名意图详见 fn_docs/responsibility.md R44。

调用方：run_demo（manage_run 内执行阶段）；serve_console（启动运行——runner 经
deps 注入本函数）。产出统一运行结果对象 {'status','result','streams_note'} 供
报告（build_report）与台账消费。

分派口径（scenario['scenario_type']，strip().lower() 归一）：
- 'gb42590'  → execute_gb42590_protocol(ctx, scenario) 透传结果（国标测法编排：
  样式合成+带宽校验→基线窗口→功率阶梯→P_crit 登记，全序在其内部）；
- 'distance'（距离演变，R13/R108）→ map_distance_to_loss 只产计划 → 逐可达档
  set_channel_attenuation 下发衰减 + KPI 采集窗口（每档拉 judge_min_samples 个
  样本经 normalize_kpi 归一；R109：ctx['fixed_atten_db'] 在场时请求值=档位值+
  基线）→ 结果 {'status','distance_plan','kpi_rows','insufficient_count'}；
  R137（域三十一）每档重发：分派层先经 _assemble_distance_tx_window 装配
  （合成一次+tap 接线，装配期零发射——白名单 sim/b210，三元组含 iq/发射
  kwargs 返回），_run_distance 每可达档衰减下发之后、tick 拉块之前
  start_tx 重发一次（先衰减后发射，gb 路 rung_tx_cb 同构；白名单外 payload=
  None 零发射沿旧）；样本供给两型（R108①）：sim 无显式事件源→每档重开按需合成档事件（JSR 按
  该档 loss_db 链路预算推导——PER 随距离演变，R108③）；显式 sim_events/真链路
  →共享迭代器单开（不强行重开，耗尽即 insufficient 事件，R108④）。不足/跳档
  三态（R108②）：计划级不可达（含负损耗）按 map 口径容忍跳过不抛
  （distance_plan.unreachable_count 如实计数），且不再静默——每点落
  type='distance_step_skipped' 事件（reason 含可达域）；下发级
  AttenuationError（计划/下发标定口径分歧（如 ctx['attenuator_cal'] 缩域）或
  基线叠加后请求超域）同口径跳过该档不抛，落 type='distance_step_insufficient'
  事件（reason='attenuation_unreachable'，附可达域）；判据窗拉样源耗尽
  （n_samples<judge_min_samples）落 type='distance_step_insufficient' 事件
  （reason='source_exhausted'，n_samples 如实）——insufficient_count 计数入
  结果对象与 streams_note，KPI/result/events 三处一致、完成不静默；每可达档落
  type='distance_step' 事件（d_m/loss_db/attenuation/judge_per_mean）+ KPI 行
  逐行追加 run_dir/kpi.csv（列映射 KPI_HEADER——per/judge_per 列填
  judge_per_mean，B21 中#2）；
- 'custom'（自定义梯度）→ run_power_ladder（failure_cb 判据接线同 gb 口径：
  每档拉 judge_min_samples 个样本→聚合 compute_per→check_failure；判据工厂/
  DUT 源打开复用 execute_gb42590_protocol 的私有助手，保证两路判据逐字一致）；
- 'emc'（EMC 场景演示）→ 子类型分派（R68 快速通道改造点，块引言在册）：
  scenario['emc_flow']（或 scenario['params'] 通道内 'emc_flow' 键）给出
  'conduction' → run_emc_conduction_sim(ctx, scenario)（LISN 传导摸底）、
  'radiation' → run_emc_radiation_sim(ctx, scenario)（屏蔽环境辐射摸底）、
  缺省/'sweep' → run_emc_sweep(ctx, scenario) 保持既有行为（模拟接收机步进
  扫频）；子类型 strip().lower() 归一，未知值 → ScenarioError（发射前）；
  三路 ctx/scenario 契约同构（em_receiver/spectrum_analyzer 注入优先，缺省
  内部新建；全程 simulated）；
- 其余（含缺键/非 str）→ ScenarioError（本文件定义的 ValueError 子类，发射前）。

两级回落（scenario > ctx > 缺省，与 gb 口径一致）：'judge_min_samples'（每档
判据/KPI 窗样本数，缺省 10）、'dwell_s'（custom 档间停留，缺省 1.0）。

统一返回：{'status': 外层状态（gb/distance 取内层 'status'；custom 按 ladder
reason 'failure'→'failed' 否则 'completed'；emc 恒 'completed'）, 'result':
各编排结果原对象透传（不拷贝不改写）, 'streams_note': 三路采集分工注记
（record_run_streams 的监测/录制归 run_demo 采集阶段另行执行——本阶段各编排
自管判据路 KPI；gb 路基线窗口亦在协议编排内部经 record_run_streams 采集）}。

错误契约：ScenarioError——ctx 非 dict / scenario 缺失（参数直给与 ctx['scenario']
两路皆缺）或非 dict / scenario_type 缺失、非 str 或未知（发射前，不涉及停发射）；
distance 的 distances/model_params 形状错经 map_distance_to_loss 的 ValueError
透传（ScenarioError 亦 ValueError 子类，调用方 except ValueError 口径兼容）。
其余下游异常（ProtocolError/LinkError/BackendError/AttenuationError/
EventWriteError/SweepError/ValueError 族等）原样透传不吞不换——各编排函数
自带「先停发射再透传」语义（run_power_ladder 收尾/异常路径自停发射；gb 协议
编排同口径），本分派器不另起发射也就不补停发射。
"""
from __future__ import annotations

import csv
import os
import time

from src.execute_gb42590_protocol.check_failure import check_failure
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    _build_style_params,
    _DEFAULT_DWELL_S,
    _DEFAULT_JUDGE_MIN_SAMPLES,
    _DEFAULT_PER_THRESHOLD,
    _make_failure_cb,
    _open_dut_source,
    execute_gb42590_protocol,
)
from src.map_distance_to_loss.map_distance_to_loss import (
    _reachable_ceiling_db,
    map_distance_to_loss,
)
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.record_run_streams.record_run_streams import (
    KPI_HEADER,
    append_kpi_rows,
    record_run_streams,
)
from src.run_baseline_check.run_baseline_check import run_baseline_check
from src.run_emc_conduction_sim.run_emc_conduction_sim import run_emc_conduction_sim
from src.run_emc_radiation_sim.run_emc_radiation_sim import run_emc_radiation_sim
from src.run_emc_sweep.run_emc_sweep import run_emc_sweep
from src.run_power_ladder.run_power_ladder import run_power_ladder
from src.set_channel_attenuation.set_channel_attenuation import (
    AttenuationError,
    set_channel_attenuation,
)
from src.shared.append_event import append_event
from src.shared.stop_transmit_safely import stop_transmit_safely
from src.simulate_link_degradation.simulate_link_degradation import (
    simulate_link_degradation,
)
from src.synthesize_style.synthesize_style import synthesize_style
from src.tap_tx_window_blocks.tap_tx_window_blocks import (
    _ENABLED_KINDS as _TAP_ENABLED_KINDS,
)
from src.tap_tx_window_blocks.tap_tx_window_blocks import tap_tx_window_blocks
from uuid import uuid4

#: record_run_streams / run_baseline_check 随 gb 路径在
#: execute_gb42590_protocol 内部生效；重导出供上游（run_demo 采集阶段/
#: serve_console）就地导入——与本分派器的 streams_note 分工口径一致。
__all__ = [
    "ScenarioError",
    "append_distance_kpi_rows",
    "append_kpi_rows",
    "execute_scenario",
    "record_run_streams",
    "run_baseline_check",
]


class ScenarioError(ValueError):
    """场景分派域错误（ValueError 子类）：scenario_type 未知 / 场景与上下文形状错（发射前）。"""


#: 在册场景类型（dispatch 白名单，strip().lower() 归一后精确匹配；distance 在册
#: 但分派在 execute_scenario 特设——域三十一 R137 装配三元组接线，不入
#: _DISPATCHERS 表）。
#: scenario_type 缺失时的缺省类型——用户只写「样式+频段+声明」五项即按国标测法执行。
_DEFAULT_SCENARIO_TYPE = "gb42590"
_SCENARIO_TYPES = ("gb42590", "distance", "custom", "emc")

#: emc 子类型在册清单（R68 快速通道：emc_flow 缺省 sweep 保持既有行为）。
_EMC_FLOWS = ("conduction", "radiation", "sweep")

#: kpi 行回填的 set_channel_attenuation 结果子集（溯源用：目标/实达/残差/下发态；
#: R109 增 fixed_atten_db——基线叠加口径随档回溯，键在场才有）。
_ATTENUATION_KEYS = (
    "target_db",
    "achieved_db",
    "residual_db",
    "applied",
    "fixed_atten_db",
)


def _positive_int(value: object, name: str) -> int:
    """正整数校验（bool 排除），非法抛 ScenarioError（分派形状错，发射前）。"""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ScenarioError(f"{name} 须为正 int，收到 {value!r}")
    return value


def _two_level(scenario: dict, ctx: dict, key: str, default):
    """两级回落取键：scenario > ctx > 缺省（与 execute_gb42590_protocol 口径一致）。"""
    value = scenario.get(key)
    if value is None:
        value = ctx.get(key)
    return default if value is None else value


def _run_gb42590(ctx: dict, scenario: dict) -> dict:
    """GB 42590 §5.11 测法编排透传（基线→阶梯→P_crit 全序在协议编排内部）。"""
    return execute_gb42590_protocol(ctx, scenario)


#: distance KPI 行的 kpi.csv 列映射（KPI_HEADER=record_run_streams 表头口径）：
#: per/judge_per 两列均填 judge_per_mean（档均值口径），rssi_dbm 填档均值，
#: per_note 携带档位溯源（d/loss/att/n）。
_DISTANCE_LINK = "distance"


def _distance_kpi_cells(row: dict, source: str) -> list:
    """distance 档 KPI 行 → KPI_HEADER 列序单元格（None → 空串）。

    R176（演进轮⑭ 2026-11-25）：尾部四格（sent_delta/lost_delta/err_delta/
    exposed）恒空串——距离档行是逐档汇总（档均值口径），没有逐帧增量与帧级
    暴露；既有 8 格逐字不变。
    """
    attenuation = row.get("attenuation") if isinstance(row.get("attenuation"), dict) else {}
    note = (
        f"distance_step d={row.get('d_m')!r}m loss={row.get('loss_db')!r}dB"
        f" att={attenuation.get('achieved_db')!r}dB n={row.get('n_samples')!r}"
    )
    return [
        "" if row.get("timestamp_ms") is None else str(row["timestamp_ms"]),
        _DISTANCE_LINK,
        "" if source is None else str(source),
        "" if row.get("judge_per_mean") is None else str(row["judge_per_mean"]),
        "" if row.get("judge_per_mean") is None else str(row["judge_per_mean"]),
        "" if row.get("rssi_dbm_mean") is None else str(row["rssi_dbm_mean"]),
        "",
        note,
        "",
        "",
        "",
        "",
    ]


def append_distance_kpi_rows(run_dir: object, kpi_rows: list) -> int:
    """distance 档 KPI 行逐行追加 run_dir/kpi.csv（列映射到 KPI_HEADER），返回写入行数。

    B21 中#2：distance 结果此前只活在返回对象里不落盘。本函数供两处调用——
    _run_distance 逐档即时追加（部分进展也留痕）；run_demo 采集阶段
    record_run_streams 以 'w' 重写 kpi.csv 后重追加（保住距离档行）。
    文件不存在时先补 KPI_HEADER 表头（直调/裸目录口径；run_demo 工作区骨架
    与 record_run_streams 重写均自带表头，不重复写）。run_dir 为 None 或
    kpi_rows 非 list/为空 → 0（纯计算模式，不抛）。
    """
    if run_dir is None or not isinstance(kpi_rows, list) or not kpi_rows:
        return 0
    owner = os.fspath(run_dir)
    path = os.path.join(owner, "kpi.csv")
    need_header = not os.path.exists(path) or os.path.getsize(path) == 0
    written = 0
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if need_header:
            writer.writerow(KPI_HEADER)
        for row in kpi_rows:
            if not isinstance(row, dict):
                continue
            writer.writerow(_distance_kpi_cells(row, row.get("source")))
            written += 1
    return written


def _distance_sim_step_events(
    point: dict, point_index: int, l0_ref_db: float, events_per_step: int
) -> list[dict]:
    """R108③：距离可达档 → sim 每档重开的档事件清单（链路预算口径）。

    每事件 {'type': 'distance_step', 'loss_db': 该档损耗, 'l0_db': 参考损耗,
    'ts': point_index}——simulate_link_degradation 推导 JSR=loss_db−l0_db
    （参考距离 d0 处 JSR=0dB 的受扰 onset 假设，标定【待实测】——R108 范围外
    登记；距离项每 dB 路损直接进 JSR，PER 随距离演变）。事件数=events_per_step
    （=ceil(judge_min_samples/samples_per_event)，容量恰供该档判据窗不冗余）。
    """
    return [
        {
            "type": "distance_step",
            "loss_db": float(point["loss_db"]),
            "l0_db": float(l0_ref_db),
            "ts": float(point_index),
        }
    ] * events_per_step


#: 发射窗接线后端白名单——单源引用 tap_tx_window_blocks._ENABLED_KINDS（B67
#: 修订轮 B6：双份字面量收敛；replay 无发射能力（start_tx 即拒），其余后端保持
#: 后置采集语义不接线不起发射）。
_TX_WINDOW_KINDS = _TAP_ENABLED_KINDS

#: 自动 token 前缀（与 run_power_ladder._AUTO_TOKEN_PREFIX 同值同义——自家旧
#: token 跨轮复用时换新防幂等短路漏停）。
_AUTO_TOKEN_PREFIX = "_auto:"


def _assemble_distance_tx_window(ctx: dict, scenario: dict):
    """distance 发射窗装配（R127——R88 交窗口径延伸；R137 域三十一每档重发改造）：
    合成一次+tap 接线，**装配期不起发射**。

    distance 此前从不起发射（B55 留档「后置录制全零」根因：sim 静默、录制窗
    只有底噪）。R127 起经本函数接入 gb 协议同款「合成→tap 接线」序列；R137
    （域三十一）起装配期单次 start_tx 移除——iq 仍只合成一次（波形与档无关，
    功率由每档衰减档承担），经返回值三元组供 _run_distance 档循环**每可达档
    重发**（set_channel_attenuation 之后、dwell_cb tick 之前——发射=档内动作
    先于 tick 拉块，交窗块与档对齐；gb 路 rung_tx_cb 先增益后发射同构）。
    本函数对 sim/b210（_TX_WINDOW_KINDS，与 tap 装配白名单同集——replay
    start_tx 即拒故不触碰）执行：_build_style_params 构参（场景须携 style/fs
    ——装载 schema 必填；直接 API 调用经其域校验，ProtocolError 发射前透传）
    → synthesize_style 合成 IQ → tap_tx_window_blocks 装配（块缓冲挂
    ctx['tx_window_blocks']——record_run_streams 前置消费，录音窗覆盖发射窗；
    抛→先停发射再透传——每档重发下装配期尚无发射，停发射为防御性幂等调用，
    不留发射登记态残留，B44 同口径）。read_samples 契约与 start_tx 同验在前
    （tap 内部同款判据），保证装配成功即 tap_kit 非 None——调用方 finally 的
    「先停发射后 close」不落空。

    返回 (tap_kit, backend, tx_payload)：tx_payload={'iq': iq, 'tx_kwargs':
    鸭子判据发射 kwargs}（R136 log 透传形态随 payload 携带，档循环逐档原样
    展开）——tap_kit 非 None 时调用方每可达档调 tap_kit['dwell_cb'](0.0)
    （保底一 tick：停检+sim 同步拉块；b210 采集线程已在装配期启动，tick 仅
    停检），收尾必须先 stop_transmit_safely 再 tap_kit['close']()（R98 顺序：
    b210 close join 采集线程在停发射之后）。白名单外/无 backend/无能力方法 →
    (None, backend, None)（不合成不发射不接线，纯计算直调与既有测试面语义
    零改动——装配期保底 tick 亦不发生）。
    """
    backend = ctx.get("backend")
    start_tx = getattr(backend, "start_tx", None) if backend is not None else None
    caps_getter = getattr(backend, "capabilities", None)
    if not callable(start_tx) or not callable(caps_getter):
        return None, backend, None
    caps = caps_getter()
    kind = caps.get("kind") if isinstance(caps, dict) else None
    if kind not in _TX_WINDOW_KINDS:
        return None, backend, None
    if not callable(getattr(backend, "read_samples", None)):
        return None, backend, None
    # B67 修订轮 I-2（对齐 run_power_ladder B9 口径）：ctx 未提供 run_token（生产
    # manage_run 恒缺）时自生成 '_auto:' 前缀 token 写回 ctx——停发射按
    # (backend, token) 运行级幂等，缺省 None 退化进程级幂等、同 backend 跨轮复用
    # 第二轮 already_stopped 即漏停；自家旧 '_auto:' token 复用时换新（外部 token
    # 不覆盖，调用方口径优先）。异常路径与 finally 经 ctx.get('run_token') 同源。
    run_token = ctx.get("run_token")
    if run_token is None or (
        isinstance(run_token, str) and run_token.startswith(_AUTO_TOKEN_PREFIX)
    ):
        run_token = f"{_AUTO_TOKEN_PREFIX}{uuid4().hex}"
        ctx["run_token"] = run_token
    _canonical, params = _build_style_params(scenario)  # ProtocolError 域·发射前
    iq, _meta = synthesize_style(params)  # StyleError 域·发射前（原样透传）
    # R136（域三十）：log 观察回调透传——仅对有 last_tx_stats 的后端（b210 鸭子
    # 判据，R96 get_tx_gain 同构机制）；sim/replay 无流写层恒不传=零扰动。
    # R137（域三十一）：kwargs 不再装配期消费——随 tx_payload 供档循环每可达档
    # 重发时逐档原样展开（形态零改）。
    log_cb = ctx.get("log") if hasattr(backend, "last_tx_stats") else None
    tx_kwargs = {"log": log_cb} if log_cb is not None else {}
    tx_payload = {"iq": iq, "tx_kwargs": tx_kwargs}
    try:
        tap_kit = tap_tx_window_blocks(ctx)
    except BaseException as exc:  # noqa: BLE001 - 先停发射再透传（含信号族；防御性幂等——装配期无发射）
        stop_transmit_safely(
            backend,
            context={
                "origin": "_run_distance",
                "reason": "tap_assembly_error",
                "error": f"{type(exc).__name__}: {exc}",
            },
            run_token=run_token,
        )
        raise
    # B67 修订轮 I-1：装配成功即补一次 tick（dwell=0 保底一拉）——「发射在场必有
    # 交窗内容」不变式闭合：全不可达/全下发不可达计划下档循环零 tick，TX 起停
    # 全程无一块交窗内容（对抗实证：monitor/录音纯底噪——B55 缺口边角复现）。
    # R137 每档重发下装配期无发射，此 tick 拉到的是静默态底噪块（sim）——不变式
    # 语义不变：窗口内容非空（交窗数据面不空转）。b210 采集线程已在装配期启动，
    # 此 tick 仅停检（同档内 tick 语义）。
    tap_kit["dwell_cb"](0.0)
    return tap_kit, backend, tx_payload


def _run_distance(
    ctx: dict,
    scenario: dict,
    tap_kit=None,
    tx_backend=None,
    tx_payload=None,
) -> dict:
    """距离演变编排：map_distance_to_loss 产计划→逐可达档下发衰减+发射+KPI 窗口归一。

    R137（域三十一）每档重发：发射窗装配（合成+tap 接线，装配期零发射）由
    execute_scenario 分派层完成——本函数经 (tap_kit, tx_backend, tx_payload)
    三元组入参接收（payload=None=白名单外/无可发射后端，零发射沿旧——纯计算
    直调语义不变）；每可达档在 set_channel_attenuation 之后、dwell_cb tick
    之前 `start_tx([iq], **tx_kwargs)` 恰一次（先衰减后发射——gb 路 rung_tx_cb
    先增益后发射同构；iq 装配期合成一次，功率由每档衰减档承担）。发射异常沿
    本函数既有 try/finally「先停发射再 close」链透传（R98 次序不变）。

    档位下发归 set_channel_attenuation（domain/cal_table 取自 model_params——
    与 map 计划同源，保证计划/下发一致；两者缺省 None 时下发回落
    ctx['attenuator_cal']，与 map 按标定计划略有差异属标定口径，事件如实记录；
    R109：ctx['fixed_atten_db'] 在场时请求值=档位值+基线——叠加后超域见下）。

    样本供给两型（R108①，实现选择=**sim 每档重开**，docstring 如实登记）：
    - sim 且无显式事件源（ctx['sim_events'] 缺，run_demo 对 distance 不灌缺省
      池）→ 每可达档下发后重开一次 simulate_link_degradation：档事件按该档
      loss_db 链路预算推导 JSR（R108③——PER 随距离变化，不再恒读缺省事件
      电平全 0），事件数=ceil(judge_min_samples/samples_per_event) 恰供该档
      判据窗（容量按需构造，不冗余不漂移——跳档不耗后续档事件，免除扁平
      事件池在档间错位的缺陷）；仿真钟每档归零重走（样本级 timestamp_ms
      仅入 KPI 归一，档时刻以 kpi_row 主机单调钟为准）；
    - 显式 sim_events / 真链路（esp32/nrf24）→ 全计划共享一个迭代器单开
      （真链路源不强行重开——R108④），源耗尽如实计 n_samples 并落
      insufficient 事件（见下）。

    不足/跳档三态（KPI/result/events 三处一致——R108②）：
    - 计划级不可达（map 标记，含负损耗/超域）：type='distance_step_skipped'
      事件（reason 携 map hint 与可达域），不下发不采样不发射，整计划继续
      （既有口径不变——100 米 skip 验收锚）；
    - 下发级衰减不可达（AttenuationError：标定口径分歧缩域，或 R109 基线
      叠加后请求超域）：type='distance_step_insufficient' 事件
      reason='attenuation_unreachable'（附可达域），该档不采样不发射，整计划
      继续；
    - 源耗尽（判据窗拉样 StopIteration，n_samples<judge_min_samples）：
      type='distance_step_insufficient' 事件 reason='source_exhausted'（附
      n_samples 如实），KPI 行照落（n_samples 不足如实计），结果对象
      insufficient_count 计数、streams_note 上注——完成不静默（状态仍
      'completed'：计划走完即完成，不足经三处留痕显式可见）。

    落盘（B21 中#2）：每档一条 events.jsonl 事件——可达档 type='distance_step'
    （d_m/loss_db/attenuation/judge_per_mean），档 KPI 行同时逐行追加
    run_dir/kpi.csv（列映射见 _distance_kpi_cells）；结果对象由 run_demo 附入
    result.json（就近补写口径）。
    """
    # R137（域三十一）：每档发射句柄——tx_payload 在场=装配白名单已验 start_tx
    # 可调用，按现有代码就近重取（getattr 防御式，恒可调用）；payload=None=
    # 白名单外/无可发射后端 → 零发射沿旧（纯计算直调语义不变）。
    start_tx = (
        getattr(tx_backend, "start_tx", None) if tx_payload is not None else None
    )
    try:
        distances = scenario.get("distances")
        model_params = scenario.get("model_params")
        plan = map_distance_to_loss(distances, model_params)  # ValueError 族透传
        domain = model_params.get("domain")
        cal_table = model_params.get("cal_table")
        min_samples = _positive_int(
            _two_level(scenario, ctx, "judge_min_samples", _DEFAULT_JUDGE_MIN_SAMPLES),
            "scenario/ctx['judge_min_samples']",
        )
        run_dir = ctx.get("run_dir")

        # ---- R108①：样本供给分型（sim 无显式事件源 → 每档重开；否则共享单开） ----
        dut = ctx.get("dut")
        sim_reopen = (
            isinstance(dut, dict)
            and dut.get("source") == "sim"
            and ctx.get("sim_events") is None
        )
        if sim_reopen:
            spe = dut.get("samples_per_event", 3)
            if isinstance(spe, bool) or not isinstance(spe, int) or spe <= 0:
                raise ScenarioError(
                    f"ctx['dut']['samples_per_event'] 须为正 int（每档重开容量折算），"
                    f"收到 {spe!r}"
                )
            events_per_step = max(1, -(-min_samples // spe))  # ceil：恰供判据窗
            sim_model_params = dut.get("model_params")
            # 链路预算参考损耗：model_params['l0_db']（map 已过形状校验的有限数值；
            # 缺省 0=JSR 直接取 loss_db 数值的退化锚）
            l0_raw = model_params.get("l0_db")
            l0_ref = (
                float(l0_raw)
                if isinstance(l0_raw, (int, float)) and not isinstance(l0_raw, bool)
                else 0.0
            )
            source = "sim"
            dut_iter = None  # 每档重开，不持全局迭代器
        else:
            dut_iter, source = _open_dut_source(ctx, scenario)

        # ---- 档循环（R127 tap 接线 + R137 每可达档重发均在位；装配归分派层，
        # try 全程覆盖：装配在档循环前完成，任何前置校验/供源异常也走
        # 「先停发射再 close」收尾——R98 门禁同 gb 口径不漏 reader） ----
        kpi_rows: list[dict] = []
        insufficient_count = 0
        for point_index, point in enumerate(plan["points"]):
            if not point["reachable"]:
                # 计划级不可达（超衰减器可达域/负损耗）：不再静默——留痕
                # type='distance_step_skipped' 事件（reason 携 map 计划 hint 与可达域，
                # 与下发口径分歧的跳档事件同形状），不下发不采样，整计划继续。
                ceiling_db = _reachable_ceiling_db(domain, cal_table)
                skipped: dict = {
                    "type": "distance_step_skipped",
                    "step": len(kpi_rows),
                    "point_index": point_index,
                    "d_m": point["d_m"],
                    "loss_db": point["loss_db"],
                    "reason": (
                        f"{point.get('hint', '计划点不可达')}；该点不在衰减器可达域 "
                        f"[0.0, {ceiling_db}] dB 内，按计划口径跳过"
                    ),
                    "reachable_min_db": 0.0,
                    "reachable_max_db": ceiling_db,
                }
                if run_dir is not None:
                    append_event(run_dir, skipped)
                continue
            try:
                attenuation = set_channel_attenuation(
                    ctx, float(point["loss_db"]), domain=domain, cal_table=cal_table
                )
            except AttenuationError as exc:
                # R108②：下发级衰减不可达（B21 低#3 标定反杀 + R109 基线叠加后
                # 请求超域）→ distance_step_insufficient(reason='attenuation_
                # unreachable')——该档不采样不产 KPI 行，事件如实留痕（reason 含
                # 可达域），不抛，整计划继续。
                insufficient_count += 1
                shorted: dict = {
                    "type": "distance_step_insufficient",
                    "reason": "attenuation_unreachable",
                    "step": len(kpi_rows),
                    "point_index": point_index,
                    "d_m": point["d_m"],
                    "loss_db": point["loss_db"],
                    "detail": (
                        f"{exc}；该档衰减不可达（含基线叠加后请求），按可达域 "
                        f"[{exc.reachable_min_db}, {exc.reachable_max_db}] dB 跳过"
                    ),
                    "reachable_min_db": exc.reachable_min_db,
                    "reachable_max_db": exc.reachable_max_db,
                }
                if run_dir is not None:
                    append_event(run_dir, shorted)
                continue
            if start_tx is not None:
                # R137（域三十一）每档重发：衰减下发之后、tick 拉块之前每可达档
                # 恰一次（先衰减后发射——gb 路 rung_tx_cb 先增益后发射同构；
                # iq 装配期合成一次经 tx_payload 携带，发射 kwargs 形态零改）。
                # 返回值不并入 KPI/事件（结果结构不变）；异常沿本 try 既有
                # finally「先停发射再 close」链透传（R98 次序不变）。
                start_tx([tx_payload["iq"]], **tx_payload["tx_kwargs"])
            if tap_kit is not None:
                # R127 每可达档一 tick：停检+sim 同步拉块入窗缓冲（b210 采集
                # 线程已在装配期启动，tick 仅停检）——dwell=0 保底一次拉取。
                # R137 起本档发射已先行登记 → tick 拉到的是该档环回块（块与档对齐）。
                tap_kit["dwell_cb"](0.0)
            # ---- 判据窗拉样（两型供给：每档重开 / 共享迭代器） ----
            if sim_reopen:
                generator = simulate_link_degradation(
                    _distance_sim_step_events(point, point_index, l0_ref, events_per_step),
                    model_params=sim_model_params,
                    ctx=None,  # loss 档自相对口径：不消费 signal_power_db
                    samples_per_event=spe,
                )
            else:
                generator = dut_iter
            pulled: list[dict] = []
            for _ in range(min_samples):
                try:
                    pulled.append(next(generator))
                except StopIteration:
                    break
            rows = [normalize_kpi(sample, source) for sample in pulled]
            judged = [row["judge_per"] for row in rows if row.get("judge_per") is not None]
            rssi = [row["rssi_dbm"] for row in rows if row.get("rssi_dbm") is not None]
            kpi_row = {
                "step": len(kpi_rows),
                "point_index": point_index,
                "d_m": point["d_m"],
                "loss_db": point["loss_db"],
                "combo": point["combo"],
                "attenuation": {key: attenuation.get(key) for key in _ATTENUATION_KEYS},
                "n_samples": len(pulled),
                "judge_per_mean": (sum(judged) / len(judged)) if judged else None,
                "rssi_dbm_mean": (sum(rssi) / len(rssi)) if rssi else None,
                "source": source,
                "timestamp_ms": int(time.monotonic() * 1000),  # 档位时刻（重追加保真）
            }
            kpi_rows.append(kpi_row)
            if run_dir is not None:
                append_event(
                    run_dir,
                    {
                        "type": "distance_step",
                        "step": kpi_row["step"],
                        "point_index": point_index,
                        "d_m": kpi_row["d_m"],
                        "loss_db": kpi_row["loss_db"],
                        "attenuation": kpi_row["attenuation"],
                        "judge_per_mean": kpi_row["judge_per_mean"],
                        "rssi_dbm_mean": kpi_row["rssi_dbm_mean"],
                        "n_samples": kpi_row["n_samples"],
                    },
                )
                append_distance_kpi_rows(run_dir, [kpi_row])
            if len(pulled) < min_samples:
                # R108②：源耗尽（真链路/显式 sim 事件源——每档重开型容量恰供
                # 不至此）→ insufficient 事件（KPI 行已落，n_samples 如实），
                # 结果计数与 streams_note 同步——完成不静默（纯计算模式无事件
                # 落盘，计数仍入结果对象：三处一致不因 run_dir 缺席破缺）。
                insufficient_count += 1
                if run_dir is not None:
                    append_event(
                        run_dir,
                        {
                            "type": "distance_step_insufficient",
                            "reason": "source_exhausted",
                            "step": kpi_row["step"],
                            "point_index": point_index,
                            "d_m": kpi_row["d_m"],
                            "loss_db": kpi_row["loss_db"],
                            "n_samples": len(pulled),
                            "judge_min_samples": min_samples,
                            "detail": (
                                f"样本源耗尽：该档仅得 {len(pulled)}/{min_samples} 样本"
                                "（n_samples 如实计，不补不造）"
                            ),
                        },
                    )
    finally:
        if tap_kit is not None:
            # R98 顺序：先停发射（登记态清除）后 close（b210 join 采集线程）。
            stop_transmit_safely(
                tx_backend,
                context={
                    "origin": "_run_distance",
                    "reason": "tap_capture_close",
                },
                run_token=ctx.get("run_token"),
            )
            tap_kit["close"]()
    return {
        "status": "completed",
        "distance_plan": plan,
        "kpi_rows": kpi_rows,
        "insufficient_count": insufficient_count,
    }


def _run_custom(ctx: dict, scenario: dict) -> dict:
    """自定义梯度编排：判据接线同 gb 口径的 run_power_ladder（结果原样透传）。

    判据工厂/DUT 源打开复用 execute_gb42590_protocol 私有助手（_open_dut_source
    + _make_failure_cb），与 gb 路判据逐字一致：每档拉 judge_min_samples 个
    样本→聚合 compute_per→check_failure（EN 300 328 口径，阈值
    scenario['per_threshold'] 缺省 0.10；发射前经 check_failure 预检拒绝坏阈值）。
    ladder 自管衰减下发/事件/收尾停发射（含异常路径「先停发射再透传」）。
    """
    ladder_params = (
        scenario.get("ladder") if isinstance(scenario.get("ladder"), dict) else None
    )
    dwell_s = _two_level(scenario, ctx, "dwell_s", _DEFAULT_DWELL_S)
    min_samples = _positive_int(
        _two_level(scenario, ctx, "judge_min_samples", _DEFAULT_JUDGE_MIN_SAMPLES),
        "scenario/ctx['judge_min_samples']",
    )
    threshold = scenario.get(
        "per_threshold", scenario.get("failure_threshold", _DEFAULT_PER_THRESHOLD)
    )
    check_failure({"per": None}, threshold)  # 阈值域预检（发射前拒绝，ValueError 透传）
    dut_iter, source = _open_dut_source(ctx, scenario)
    state = {
        "dut_iter": dut_iter,
        "source": source,
        "min_samples": min_samples,
        "threshold": threshold,
        "failure": None,
    }
    return run_power_ladder(
        ctx,
        ladder_params,
        failure_cb=_make_failure_cb(state),
        dwell_s=dwell_s,
        link_power_db=ctx.get("link_power_db", 0.0),
    )


def _emc_flow(scenario: dict) -> str:
    """emc 子类型解析（R68 快速通道）：scenario['emc_flow'] > scenario['params']
    通道内 'emc_flow' 键 > 缺省 'sweep'；strip().lower() 归一，未知值 ScenarioError。"""
    raw = scenario.get("emc_flow")
    if raw is None:
        nested = scenario.get("params")
        if isinstance(nested, dict):
            raw = nested.get("emc_flow")
    if raw is None:
        return "sweep"  # 缺省子类型：保持既有 run_emc_sweep 行为
    if not isinstance(raw, str) or raw.strip().lower() not in _EMC_FLOWS:
        raise ScenarioError(
            f"未知 emc_flow {raw!r}（在册: {list(_EMC_FLOWS)}，缺省 sweep）"
        )
    return raw.strip().lower()


def _run_emc(ctx: dict, scenario: dict) -> dict:
    """EMC 场景演示子类型分派（R68 快速通道）：conduction/radiation/sweep 三路。"""
    flow = _emc_flow(scenario)
    if flow == "conduction":
        return run_emc_conduction_sim(ctx, scenario)
    if flow == "radiation":
        return run_emc_radiation_sim(ctx, scenario)
    return run_emc_sweep(ctx, scenario)


_DISPATCHERS = {
    "gb42590": _run_gb42590,
    # distance 不在表内：在册性（execute_scenario 白名单检查走 _SCENARIO_TYPES），
    # 分派在 execute_scenario 特设——域三十一 R137 装配三元组接线：先
    # _assemble_distance_tx_window（装配期零发射）取 (tap_kit, backend,
    # tx_payload) 再调 _run_distance 每可达档重发。
    "custom": _run_custom,
    "emc": _run_emc,
}

#: streams_note 基注（三路采集分工：record_run_streams 监测/录制归 run_demo
#: 采集阶段；本阶段各编排自管判据路 KPI）。
_STREAMS_NOTES = {
    "gb42590": (
        "gb42590: 判据路 KPI 与基线窗口由协议编排自管采集"
        "（基线经 record_run_streams 无干扰窗）；监测/录制三路（record_run_streams）"
        "归 run_demo 采集阶段另行执行"
    ),
    "distance": (
        "distance: 距离档 KPI 窗口本阶段逐档自管拉取（每档 judge_min_samples 个"
        "样本归一）；监测/录制三路（record_run_streams）归 run_demo 采集阶段另行执行"
    ),
    "custom": (
        "custom: 判据路 KPI 窗口同 GB 口径自管（failure_cb 逐档拉样归一）；"
        "监测/录制三路（record_run_streams）归 run_demo 采集阶段另行执行"
    ),
    "emc": (
        "emc: 模拟后端 EMC 摸底演示（R68 三流程：conduction/radiation/sweep，"
        "emc_flow 分派缺省 sweep——run_emc_sweep 步进扫频），本阶段无 DUT 链路"
        "流采集；监测/录制三路（record_run_streams）归 run_demo 采集阶段另行执行"
    ),
}


def _outer_status(scenario_type: str, result: dict) -> str:
    """外层状态归一：gb/distance 取内层 'status'；custom 按 ladder reason；emc 恒完成。"""
    if scenario_type in ("gb42590", "distance"):
        return result["status"]
    if scenario_type == "custom":
        return "failed" if result.get("reason") == "failure" else "completed"
    return "completed"


def _streams_note(scenario_type: str, result: dict) -> str:
    """streams_note 组装：分工基注 + 各编排结果的量化摘要（人读溯源）。"""
    note = _STREAMS_NOTES[scenario_type]
    if scenario_type == "gb42590":
        return f"{note}；协议 status={result.get('status')}"
    if scenario_type == "distance":
        plan = result.get("distance_plan") or {}
        return (
            f"{note}；{len(result.get('kpi_rows', []))} 档执行、"
            f"{plan.get('unreachable_count', 0)} 点不可达跳过、"
            f"{result.get('insufficient_count', 0)} 档样本不足"
            "（insufficient 事件留痕，reason 区分源耗尽/衰减不可达）"
        )
    if scenario_type == "custom":
        return f"{note}；ladder reason={result.get('reason')}"
    if scenario_type == "emc":
        # 子类型按结果形状回推（R68：readings=conduction / spectrum=radiation /
        # 其余含 points=sweep）——与人读溯源口径一致。
        if isinstance(result.get("readings"), list):
            flow = "conduction"
        elif isinstance(result.get("spectrum"), dict):
            flow = "radiation"
        else:
            flow = "sweep"
        return f"{note}；emc_flow={flow}"
    return note


def execute_scenario(ctx: dict, scenario: dict | None = None) -> dict:
    """单场景执行阶段编排（按场景类型分派各功能块）——统一结果供报告与台账消费。

    distance 分派特设（域三十一 R137）：先 _assemble_distance_tx_window 装配
    （合成一次+tap 接线，装配期零发射）接收三元组，再调 _run_distance（每可达
    档衰减下发后、tick 前重发——tx_payload 透传）；其余类型经 _DISPATCHERS
    表分派零改。

    输入:
        ctx: 运行上下文（manage_run 组装）——'run_dir'（事件/KPI 落盘目录）、
            'backend'（发射/衰减后端）、'scenario'（scenario 参数缺省回落）、
            'dut'（判据路 DUT 源配置：source='sim' 用 ctx['sim_events']/
            dut['events']；'esp32'/'nrf24' 用 dut['serial_config']）、
            'link_power_db'（阶梯基准）、可选 'jam_events'/'judge_min_samples'/
            'dwell_s'/'attenuator_cal' 等（两级回落与标定口径见各编排）；
        scenario: 场景 dict（None=取 ctx['scenario']）——'scenario_type' 缺省 gb42590
            （'gb42590'|'distance'|'custom'|'emc'）；emc 另可给 'emc_flow'
            （'conduction'|'radiation'|'sweep'，缺省 sweep——R68 快速通道）；
            distance 另需 'distances'
            （距离序列）与 'model_params'（map_distance_to_loss 参数，含可选
            domain/cal_table）；custom 另可给 'ladder'（start_db/step_db/
            stop_db/max_steps）、'dwell_s'、'per_threshold'。

    输出:
        {'status': 'completed'|'failed'|'baseline_rejected'（gb 透传）,
        'result': 各编排结果原对象（gb 汇总 / distance {'status','distance_plan',
        'kpi_rows','insufficient_count'} / ladder 返回 / emc 扫频汇总）,
        'streams_note': 三路采集
        分工注记（含各路量化摘要）}。

    错误:
        ScenarioError: ctx 非 dict；scenario 两路皆缺或非 dict；scenario_type
            非 str/未知（缺失走 gb42590 缺省；均发射前）。
        其余下游异常（ProtocolError/SweepError/AttenuationError/EventWriteError/
        LinkError/ValueError 族等）按各编排函数「先停发射再透传」语义原样透传。
    """
    if not isinstance(ctx, dict):
        raise ScenarioError(f"ctx 必须为 dict（manage_run 组装），收到 {type(ctx).__name__}")
    if scenario is None:
        scenario = ctx.get("scenario")
    if not isinstance(scenario, dict):
        raise ScenarioError(
            f"scenario 缺失或非 dict（参数直给或 ctx['scenario']），收到 {scenario!r}"
        )
    raw_type = scenario.get("scenario_type")
    if raw_type is None:
        raw_type = _DEFAULT_SCENARIO_TYPE  # 缺省按国标测法执行（README 口径）
    if not isinstance(raw_type, str) or not raw_type.strip():
        raise ScenarioError(
            f"scenario 须提供 'scenario_type'（{list(_SCENARIO_TYPES)}），收到 {raw_type!r}"
        )
    scenario_type = raw_type.strip().lower()
    if scenario_type not in _SCENARIO_TYPES:
        raise ScenarioError(
            f"未知 scenario_type {raw_type!r}（在册: {list(_SCENARIO_TYPES)}）"
        )
    if scenario_type == "distance":
        # 域三十一 R137（函数 8 分派接线）：distance 分派接收装配三元组——
        # _assemble_distance_tx_window 装配期零发射（iq/发射 kwargs 经返回值供档
        # 循环），tx_payload 连同 tap_kit/tx_backend 传 _run_distance（每可达档
        # set_channel_attenuation 之后、dwell_cb tick 之前重发一次）；其余类型
        # 分派零改。
        tap_kit, tx_backend, tx_payload = _assemble_distance_tx_window(ctx, scenario)
        result = _run_distance(
            ctx,
            scenario,
            tap_kit=tap_kit,
            tx_backend=tx_backend,
            tx_payload=tx_payload,
        )
    else:
        result = _DISPATCHERS[scenario_type](ctx, scenario)
    return {
        "status": _outer_status(scenario_type, result),
        "result": result,
        "streams_note": _streams_note(scenario_type, result),
    }
