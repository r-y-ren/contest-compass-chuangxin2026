"""CLI 总入口：场景→后端→时钟→manage_run（执行+采集）→报告→溯源→台账，退出码 0/1/2——重写规约与签名意图详见 fn_docs/responsibility.md R44。

双入口共享同一执行管线（_execute_pipeline/_execute_stage，避免复制）：
- run_demo(argv)——CLI（文件/--demo 装载 + 退出码 + stdout 摘要行 + 台账缺省开）；
- run_scenario(scenario, *, backend, out_root, dwell_s, ledger, stop)——无头入口
  （收已解析场景 dict；validate→guard→normalize 同 load_scenario 三件套口径；
  一切入返回值 {'run_dir','status','report_path','exit_code','failure_levels',
  'summary'}，台账缺省不动）——网页操控台（serve_console 缺省 runner）与
  程序化复用由此进入，不打印不退出。

急停协作停（B24 C1，R59 规约「旗要终止编排」的兑现）：run_scenario 可选参数
stop=共享停容器 {'flag': bool, 'backend': …}——后端打开后管线把发射后端句柄写回
stop['backend']（急停方直停真后端的通道，docstring 见 run_scenario）；管线在
功率档间（sim 事件流逐事件检查）与阶段边界（运行启动/采集/报告前）协作检查
stop['flag']，置位即抛 EmergencyStopRequested 走既有「先停发射再退出」中止路径
（ladder/协议编排异常路径自停发射+manage_run 收尾铁律），run_scenario 归一
status='stopped'（exit_code=1 未完成口径）并在 events.jsonl 落 emergency_stop 事件。

编排链（一键命令串联主链，分阶段退出码；任何异常先停发射经 manage_run 收尾）：
① load_scenario（'--demo' 用内置 sim 场景）——LoadScenarioError → exit 2 摘要行；
② autodetect_backend（explicit 来自 --backend，缺省回落场景 'backend' 键，
  'auto'/缺省才探测）——BackendError → exit 1 附降级建议；
③ resolve_clock_reference（永不抛）——clock_ref 口径贯通报告脚注与 result.json；
④ manage_run 全生命周期，execute 回调内：ctx['set_state']('running') →
  R109 固定衰减基线下发（scenario['atten_db'] 缺省 0；编排前一次——程控衰减器
  形态物理下发，B210/sim 形态记账叠加进后续衰减请求，见 _apply_fixed_
  attenuation_baseline）→ execute_scenario（四类型分派：gb42590/distance/
  custom/emc——判据路 KPI 与 gb 基线窗由各编排自管；distance 档 KPI 行/事件
  自管落盘，sim 无显式事件源时每档重开按需供给——R108）→ record_run_streams
  （监测/录制采集路——'record' 开关取场景键，缺省 False；其 'w' 重写 kpi.csv
  后 distance 档 KPI 行按结果对象重追加，B21 中#2）→ build_report；execute
  返回并入 ctx['result'] 并在收尾后就近补写 result.json 的 'scenario_result'
  键（尽力而为，B21 中#2）；溯源校验**移出** execute 回调，在 manage_run
  收尾（result.json 落盘）后运行（R105 假红修复），失效节整节重生成比对；
⑤ 溯源失败不致 run 失败：'traceability' 结果附 run result（result.json 就近
  补写（尽力而为，排版同 finalize）+摘要行与 run.log 三处留痕），build_report
  失败口径=运行失败 exit 1（异常经 manage_run 先停发射收尾标 failed 后重抛）；
⑥ 台账：--no-ledger 缺省时，场景含 'ledger_entry' 键（如 'B1'）才调
  update_ledger（anchor=fn(run_demo) run:<目录名> status:<终态>；路径
  '--ledger' 覆盖 > 仓库根锚定缺省 DEFAULT_LEDGER_PATH——与运行 cwd 无关）；
  LedgerError/ValueError 只打警告不改变退出码；
⑦ 摘要行 stdout：run_dir/status（completed|failed）/失效数/报告路径/溯源
  passed/台账状态。

退出码：0=成功（manage_run 终态 done 且场景执行 status='completed'——判据
触发（'failed'）与 baseline_rejected 均计运行失败）；1=运行失败（BackendError/
RunDirError/execute 阶段任何异常（经 manage_run 停发射收尾后重抛）/场景执行
未完成）；2=校验失败（场景装载/CLI 参数域）。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from datetime import datetime
from numbers import Real
from pathlib import Path

from src.attach_tx_stats.attach_tx_stats import attach_tx_stats
from src.autodetect_backend.autodetect_backend import autodetect_backend
from src.build_report.build_report import build_report
from src.capture_monitor_spectrum.capture_monitor_spectrum import (
    capture_monitor_spectrum,
)
from src.guard_compliance.guard_compliance import guard_compliance
from src.load_scenario.load_scenario import _ENVELOPE_KEYS
from src.load_scenario.load_scenario import load_scenario
from src.load_scenario.load_scenario import ScenarioError as LoadScenarioError
from src.load_scenario.normalize_scenario import DEFAULT_POWER_DBM, normalize_scenario
from src.load_scenario.validate_scenario_schema import (
    _check_envelope_keys,
    validate_scenario_schema,
)
from src.manage_backend_registry.lookup_backend import BackendError
from src.manage_run.manage_run import RunDirError, manage_run
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.record_run_streams.record_run_streams import (
    KPI_FILENAME,
    KPI_HEADER,
    MONITOR_FILENAME,
    MONITOR_HEADER,
    _cell,
    _inject_backend_monitor_truth,
)
from src.resolve_clock_reference.resolve_clock_reference import resolve_clock_reference
from src.update_ledger.update_ledger import LedgerError, update_ledger
from src.verify_report_traceability.verify_report_traceability import (
    verify_report_traceability,
)

from src.probe_serial_ports.probe_serial_ports import resolve_dut_serial
from src.shared.append_event import append_event
from src.shared.resolve_base_tx_gain import resolve_base_tx_gain

from .execute_scenario import (
    append_distance_kpi_rows,
    append_kpi_rows,
    execute_scenario,
    record_run_streams,
)

__all__ = ["EmergencyStopRequested", "run_demo", "run_scenario"]


class EmergencyStopRequested(RuntimeError):
    """急停协作中止信号（B24 C1）：共享停容器 stop['flag'] 被置位后，管线在
    协作检查点（功率档间 sim 事件流逐事件/采集与报告等阶段边界）抛出——沿
    既有「先停发射再退出」中止路径传播（ladder/协议编排的异常路径自停发射，
    manage_run 收尾铁律再兜），run_scenario 捕获后归一 status='stopped'。"""


def _stop_requested(stop: object) -> bool:
    """协作停判定：stop 为 dict 且 'flag' 为真（None/非 dict 形状忽略，不抛）。"""
    return isinstance(stop, dict) and bool(stop.get("flag"))


def _raise_if_stopped(stop: object, where: str) -> None:
    """阶段边界协作检查（B24 C1）：停旗已置位即抛 EmergencyStopRequested——
    异常沿 manage_run 收尾路径先停发射再退出（发射侧静默由收尾铁律保证）。"""
    if _stop_requested(stop):
        raise EmergencyStopRequested(
            f"急停旗已置位（stop['flag']=True，{where}——协作中止）"
        )


def _stop_checked_events(events, stop: object):
    """sim 事件流的协作停包装（B24 C1 功率档间检查点）：逐事件产出前检查停旗，
    置位即抛 EmergencyStopRequested——判据窗每档拉样必经此流，异常沿
    ladder「先停发射再透传」路径接管中止（档间即时生效，不等阶梯走完）。

    覆盖口径（如实登记）：检查点=逐事件拉取；事件流耗尽后判据窗拉样得
    StopIteration（源耗尽如实计，属既有语义），档间检查随之不再触发——
    此后急停退化为下一阶段边界中止（结果仍 stopped，但等待阶梯走完）。
    缺省 _sim_events 产 10 事件 ≥ GB 缺省阶梯 6 档，常规场景全覆盖。"""
    for event in events:
        if _stop_requested(stop):
            raise EmergencyStopRequested(
                "急停旗已置位（stop['flag']=True，sim 事件流档间检查——协作中止）"
            )
        yield event

#: 退出码三态（R44 签名意图：校验失败=2；运行失败=1；均已停发射）。
EXIT_OK = 0
EXIT_RUN_FAILED = 1
EXIT_VALIDATION_FAILED = 2

#: 运行目录基础路径（相对 CWD；manage_run 自动创建，同秒冲突 -2/-3 去重）。
RUNS_ROOT = "runs"

#: 台账清单文件名（与 update_ledger.locate_ledger_row 缺省同源）。
_LEDGER_FILENAME = "全功能实现清单-技术支持版.md"

#: 默认台账路径：锚定仓库根（本文件 fn_work/src/run_demo/run_demo.py 的
#: parents[3] 即仓库根）——从 fn_work、仓库根或任意其他 cwd 运行都指向同一份
#: 清单（修复前 update_ledger 缺省 'docs/…' 为 cwd 相对路径，离开仓库根就
#: 找不到台账）；CLI '--ledger' 可显式覆盖透传 update_ledger(ledger_path=…)。
DEFAULT_LEDGER_PATH = str(
    Path(__file__).resolve().parents[3] / "docs" / _LEDGER_FILENAME
)

#: BackendError 统一降级建议（与 autodetect_backend 文案同口径，不重复附）。
_FALLBACK_ADVICE = "可改用 --backend sim 降级"

#: 监测路缺省目标频段（MHz，2.4G 法定频段；场景 'bands' 首对优先）。
_DEFAULT_MONITOR_BAND_MHZ = (2400.0, 2483.5)

#: 内置 --demo 快路径参数（判据演示：阶梯档位驱动 JSR 爬升过悬崖）。
_DEMO_N_EVENTS = 10
#: sim 事件缺省兜底 JSR（悬崖左远端，'sim_events' 缺失时 _sim_events 生成）。
_DEMO_JSR_DB = -20.0
#: 被测链路发射功率（阶梯基准：link−5 起、5dB 步）与判据路信号电平同值
#: （jsr=档位绝对电平−信号电平 → 0dBm 顶档 jsr=+20 → per≈1，悬崖右翼）。
_DEMO_LINK_POWER_DB = -20.0
_DEMO_SIGNAL_POWER_DB = -20.0
#: 判据窗样本数与每事件样本数对齐（2=2）：1 个 sim 事件恰供 1 个档位判据窗
#: （事件与阶梯档位一一对应，不跨档混窗）。
_DEMO_JUDGE_MIN_SAMPLES = 2
_DEMO_SAMPLES_PER_EVENT = 2
#: GB 缺省阶梯口径（与 plan_ladder_steps 缺省一致：link−5 起、5dB 步、0dBm 红线）。
_DEMO_LADDER_START_OFFSET_DB = -5.0
_DEMO_LADDER_STEP_DB = 5.0
_DEMO_LADDER_REDLINE_DB = 0.0


def _demo_ladder_levels_db() -> list:
    """内置 demo 的 GB 阶梯档位表（link−5 起、5dB 步、0dBm 红线内）。

    与 plan_ladder_steps(link_power_db, None) 缺省计划同口径——demo 的 sim
    事件按此表逐档携带绝对干扰电平（achieved_db），判据窗 JSR 随档位爬升。
    """
    levels: list[float] = []
    level = _DEMO_LINK_POWER_DB + _DEMO_LADDER_START_OFFSET_DB
    while level <= _DEMO_LADDER_REDLINE_DB:
        levels.append(float(level))
        level += _DEMO_LADDER_STEP_DB
    return levels


def _demo_scenario() -> dict:
    """内置 '--demo' 完整样例场景：tone / sim / gb42590（快路径 <5s）。

    与 load_scenario 规范化输出同形状（场景字段+红线信封键），另携执行信封
    （scenario_type/judge_min_samples/dwell_s/baseline_samples/record/sim_events/
    dut——内置场景不经文件装载，不受 schema 未知键约束）；judge_min_samples=2、
    dwell_s=0.002、baseline_samples=10 保证全流程秒级完成。走查环 F2（2026-10-14）
    ：dwell 由 0 提至 2ms——功率档事件 ts 为 int 毫秒（append_event 截断），零
    停留时六档事件同毫秒不可分窗（三元曲线开窗退化末窗）；2ms×6 档共 12ms
    仍属快路径，各档判据窗样本可归位（图A/图B 全档有样本）。

    判据演示口径（修复「--demo 永不失效」）：sim 事件不再直给恒定 jsr_db=−20
    （悬崖左远端，窗口 PER 恒 0），改为按 GB 阶梯档位携带**绝对干扰电平**
    （achieved_db=−25…0 dBm），signal_power_db=−20 与链路功率同值 → JSR=
    档位−信号随档爬升（−25dBm 档 jsr=−5 … 0dBm 档 jsr=+20，悬崖阈值 10dB
    右翼 per→≈1）；samples_per_event 与 judge_min_samples 对齐（1 事件=1 档窗）。
    判据于第 3 档（index 2，−15dBm，jsr=+5）触发：per_model≈0.085 → err=1/
    样本 → 窗 per=2/20=0.10 恰达阈值（EN 300 328 ≥ 口径判失效，阈值缺省
    0.10 与 judge_per_threshold 声明同值）——status='failed'、failure_levels=1、
    stopped_at=2（中段档，0dBm 顶档未及执行）→ exit 1（判据真触发+失效电平登记）。
    """
    sim_events = [
        {"type": "power_step", "achieved_db": level, "ts": float(index)}
        for index, level in enumerate(_demo_ladder_levels_db())
    ]
    return {
        # ---- 场景字段（normalize_scenario 键序） ----
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.4e9,
        "power_dbm": -10.0,
        "duration_s": 0.005,
        "backend": "sim",
        "judge_per_threshold": 0.10,
        # ---- 执行信封（内置场景直携） ----
        "scenario_type": "gb42590",
        "judge_min_samples": _DEMO_JUDGE_MIN_SAMPLES,
        "dwell_s": 0.002,
        "baseline_samples": 10,
        "signal_power_db": _DEMO_SIGNAL_POWER_DB,
        "link_power_db": _DEMO_LINK_POWER_DB,
        "record": False,
        "sim_events": sim_events,
        "dut": {"source": "sim", "samples_per_event": _DEMO_SAMPLES_PER_EVENT},
        # ---- 红线信封（guard 口径同形状：band/声明键在位） ----
        "bands": [[2400.0, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
    }


def _build_parser() -> argparse.ArgumentParser:
    """CLI 参数：[场景路径 | --demo] 恰其一 + --backend/--dwell/--ledger/--no-ledger。"""
    parser = argparse.ArgumentParser(
        prog="run_demo",
        description=(
            "一键命令编排器：场景装载→后端决策→时基→运行（执行+采集）→报告→"
            "溯源→台账；退出码 0=成功/1=运行失败/2=校验失败。"
        ),
    )
    parser.add_argument(
        "scenario_path",
        nargs="?",
        default=None,
        help="场景 YAML 文件路径（或改用 --demo 内置 sim 场景，恰给其一）",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="使用内置 tone/sim/gb42590 完整样例（judge 2/dwell 0/baseline 10 快路径；"
        "阶梯档位驱动 JSR 爬升，中段档判据触发 → exit 1 演示失效电平登记）",
    )
    parser.add_argument(
        "--backend",
        default=None,
        help="显式后端名（sim/b210/replay）；缺省回落场景 'backend' 键，'auto' 才探测",
    )
    parser.add_argument(
        "--dwell",
        type=float,
        default=None,
        help="档间停留秒（CLI 覆盖：写入 scenario['dwell_s']，两级回落最高层）",
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="台账 md 路径覆盖（缺省锚定仓库根 docs/全功能实现清单-技术支持版.md，"
        "与运行 cwd 无关）",
    )
    parser.add_argument(
        "--no-ledger",
        action="store_true",
        help="跳过台账更新（缺省在场景含 ledger_entry 键时更新）",
    )
    return parser


def _err(message: str) -> None:
    """失败摘要行 → stderr（成功摘要行走 stdout，见 _summary）。"""
    print(f"run_demo: {message}", file=sys.stderr)


def _is_finite_nonneg_seconds(value: object) -> bool:
    """--dwell 域校验：非 bool 有限实数且非负（负 dwell 发射前才拒，CLI 早拒）。"""
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def _explicit_backend_name(name: str | None, scenario: dict) -> str | None:
    """显式后端名决策：显式名（CLI --backend / run_scenario backend 参数）>
    场景 'backend'（'auto'/空/非 str → None 探测）。"""
    if name is not None:
        stripped = name.strip() if isinstance(name, str) else name
        return stripped if stripped else None
    from_scenario = scenario.get("backend")
    if (
        isinstance(from_scenario, str)
        and from_scenario.strip()
        and from_scenario.strip().lower() != "auto"
    ):
        return from_scenario.strip()
    return None


#: replay 后端专用透传键（R64 快速通道，登记于责任文档 R64 块引言）：场景携带
#: sigmf_path/speed 时按 backend 类型透传给 replay 后端工厂（open_replay_backend）
#: ——此前仅透传 freq_hz，replay 后端必需的录音路径无传入路径，后端实际不可用。
#: R95 顺延（域二十四快速通道改造点②）：tx_gain_db 不走本信封口径——它是
#: schema 在册的场景平铺顶层键（validate_scenario_schema._KNOWN_KEYS 双白名单
#: 同步），b210 分支白名单透传/缺省基准注入见 _backend_params。
_REPLAY_PARAM_KEYS = ("sigmf_path", "speed")

#: EMC 场景专用信封键（走查环 F1 修复，2026-10-14）：scenario_type='emc' 的场景
#: 携 EMC 三 sim（conduction/radiation/sweep）消费的流程键——emc_flow（子类型
#: 分派）与 start_hz/stop_hz/span_hz/detector/rbw_hz/peak_drop_db（schema 不在册
#: 的测量参数）——按 replay 专用键同款信封口径摘出（schema 不校验，值域宽松归
#: 下游：emc_flow 归 execute_scenario._emc_flow，测量参数归三 sim 自校验），校验/
#: 规范化后原样落位顶层。非 emc 场景不摘——仍按未知键拒绝（既有拒绝行为不放松）。
_EMC_PARAM_KEYS = (
    "emc_flow",
    "start_hz",
    "stop_hz",
    "span_hz",
    "detector",
    "rbw_hz",
    "peak_drop_db",
)


def _backend_params(scenario: dict, *, backend: str | None = None) -> dict:
    """后端打开参数：按 backend 类型透传（R64 快速通道+R95 增益白名单，向后兼容）。

    - freq_hz 为正有限实数时透传（sim/b210 口径不变，域校验归后端工厂）；
    - effective backend='replay'（显式 backend 覆盖 > 场景 'backend' 键，
      strip().lower()）时另透传 replay 专用键：
      sigmf_path 须为非空 str（缺失→ValueError 早拒——replay 后端无 SigMF
      无从打开，错误消息早暴露）；speed 在场且非 None 即透传（有限实数
      ≥0.1 的域校验归 open_replay_backend，与 freq_hz 同口径）；
    - backend='b210'（strip().lower()）时透传场景平铺顶层键 tx_gain_db
      （R95 双白名单改造点②，schema 已在册）：显式键→**原样透传**（专家
      直通覆盖——越界值本层不拦，域 0–89.75 归 open_b210_backend 工厂拒）；
      场景无该键→注入 resolve_base_tx_gain()（缺省基准 60dB——B210 打开即
      带基准增益，修复非阶梯发射路径（谱形/录音章）缺省 0dB 耳语；工厂
      缺省 _DEFAULT_TX_GAIN_DB=0 不再被走到）；
    - sim/replay 零扰动（演进轮⑤范围外硬约束——sim/replay 不消费该键不受
      扰）：tx_gain_db 仅进 b210 分支，sim/replay 分支返回 dict 与改造前
      逐字节同（sim 工厂消费 tx_gain_db 且缺省 0——注入即改 sim 行为；
      replay 工厂不消费增益键，注入徒增口径面）。
    - rx_channel（B91 补审 C2 修复）在**通用面**注入（freq_hz 同级，不挂
      backend 字面分支）：原实现只进 backend=='b210' 字面分支，而 B91
      真机轮场景全写 backend: auto（探测命中 B210）——键被静默丢弃、
      RX2 通道全链空转（_ensure_b210_tx_gain 的 B51-C1 同型断链）。上提
      后：literal b210 行为不变；auto→B210 经 params 工厂真消费
      （open_b210_backend:676）；sim/replay 工厂 params.get 只读各自已知
      键、未知键零消费零扰动。
    - 其余 backend 不透传 replay 键（非 replay 场景行为逐字不变）。
    """
    params: dict = {}
    freq = scenario.get("freq_hz")
    if (
        isinstance(freq, Real)
        and not isinstance(freq, bool)
        and math.isfinite(float(freq))
        and float(freq) > 0.0
    ):
        params["freq_hz"] = float(freq)
    declared = scenario.get("backend")
    backend_name = declared.strip().lower() if isinstance(declared, str) else None
    effective_raw = backend if backend is not None else declared
    effective_name = (
        effective_raw.strip().lower() if isinstance(effective_raw, str) else None
    )
    if effective_name == "replay":
        sigmf_path = scenario.get("sigmf_path")
        if not isinstance(sigmf_path, str) or not sigmf_path.strip():
            raise ValueError(
                "backend='replay' 的场景必须携带 'sigmf_path'（非空 str，"
                ".sigmf-meta 路径——replay 后端打开的录音真值对），实际: "
                f"{sigmf_path!r}"
            )
        params["sigmf_path"] = sigmf_path
        speed = scenario.get("speed")
        if speed is not None:
            params["speed"] = speed
    elif backend_name == "b210":
        # R95 改造点②：显式键原样透传（专家直通，域归工厂）；无键注入基准
        # 增益（resolve_base_tx_gain 越界 ValueError 原样上抛=基准配置拒绝）。
        if "tx_gain_db" in scenario:
            params["tx_gain_db"] = scenario["tx_gain_db"]
        else:
            params["tx_gain_db"] = resolve_base_tx_gain()
    # B91 补审 C2：rx_channel 透传上提通用面（1=丝印 RX2；缺省不传=丝印
    # RX1）——不挂 backend 字面分支：auto 探测命中 B210 的场景（B91 真机
    # 轮形态）同样携带；sim/replay 工厂零消费。int() 形状归一与 B91 快通道
    # 原口径一致（schema 侧 0/1 域校验在 load 链）。
    if "rx_channel" in scenario:
        params["rx_channel"] = int(scenario["rx_channel"])
    return params


def _ensure_b210_tx_gain(backend_obj: object, selection: dict, scenario: dict) -> None:
    """对抗审查 C1·Critical：b210 增益注入按**解析后的实际后端**（selection
    真值——CLI 显式 > 场景键 > auto 探测，autodetect_backend 打开即定）补设。

    缺陷（修前）：注入判定只看场景 'backend' 键字面（_backend_params 分支），
    手册标准命令=scenarios/*.yaml 全写 backend: sim + CLI --backend auto/b210——
    实际后端由 CLI/探测决定，命中 B210 时 params 无注入 → 工厂缺省
    _DEFAULT_TX_GAIN_DB=0 → 0dB 耳语（端到端实证）。

    修法（调用点后补注入，不预探测——selection=真实打开结果，无二次探测
    开销、无探测竞态）：
    - selection['backend'] != 'b210'（sim/replay/降级）→ 不动（本分支不向
      params 增键；注：场景键字面 b210 而探测不命中降级 sim 时，params 工厂
      注入仍会把键带入 sim——该路径既有语义，R95 改造点②职责域）；
    - 场景键字面 b210 → 不动（_backend_params 的 params 工厂路径已带：
      显式透传或基准注入，向后兼容=该路径行为逐字不变）；
    - effective b210（CLI 显式/auto 探测命中）而场景键非 b210 → 打开后
      立即补设发射增益：场景显式 tx_gain_db=专家直通（原样 set，形状/域
      校验归后端方法 set_tx_gain 的 _as_real+设备层），无键=注入
      resolve_base_tx_gain()。发射始于 start_tx，打开→补设间无发射窗。
    """
    if not isinstance(selection, dict) or selection.get("backend") != "b210":
        return
    declared = scenario.get("backend")
    if isinstance(declared, str) and declared.strip().lower() == "b210":
        return  # params 工厂路径已带（显式透传/基准注入），不重复下发
    gain = scenario["tx_gain_db"] if "tx_gain_db" in scenario else resolve_base_tx_gain()
    try:
        backend_obj.set_tx_gain(gain)
    except Exception:
        stop_tx = getattr(backend_obj, "stop_tx", None)
        if callable(stop_tx):
            try:
                stop_tx()  # 先停发射尽力而为——manage_run 尚未接管的窗口，自身失败不掩盖原异常
            except Exception:
                pass
        raise


def _sim_events(scenario: dict) -> list:
    """sim 注入事件源：场景 'sim_events' 直给，缺省生成 10 事件（jsr=-20 不失效）。"""
    given = scenario.get("sim_events")
    if isinstance(given, list) and given:
        return given
    return [
        {"type": "power_step", "jsr_db": _DEMO_JSR_DB, "ts": float(index)}
        for index in range(_DEMO_N_EVENTS)
    ]


def _monitor_params(scenario: dict) -> dict:
    """监测路采集参数：场景 'monitor' 直给（平铺或 {'params': …} 均收），缺省
    target_band 取场景 'bands' 首对（不合法回落 2.4G 法定频段）。"""
    given = scenario.get("monitor")
    if isinstance(given, dict):
        nested = given.get("params")
        return nested if isinstance(nested, dict) else given
    band = None
    bands = scenario.get("bands")
    if isinstance(bands, (list, tuple)) and bands:
        first = bands[0]
        if isinstance(first, (list, tuple)) and len(first) == 2:
            lo, hi = first[0], first[1]
            if (
                isinstance(lo, Real)
                and isinstance(hi, Real)
                and not isinstance(lo, bool)
                and not isinstance(hi, bool)
                and float(lo) < float(hi)
            ):
                band = (float(lo), float(hi))
    if band is None:
        band = _DEFAULT_MONITOR_BAND_MHZ
    return {"target_band": band}


def _failure_levels(execute_result: dict) -> list:
    """失效电平条目数：gb 路内层 result['failure_levels']（其余类型空）。"""
    inner = execute_result.get("result") if isinstance(execute_result, dict) else None
    if isinstance(inner, dict) and isinstance(inner.get("failure_levels"), list):
        return inner["failure_levels"]
    return []


def _report_payload(
    run_dir: str, run_out: dict, scenario: dict, selection: dict, clock_ref: str
) -> dict:
    """报告结果对象（数字纪律：全部读回自本 run 结果对象/选择记录）：
    run_id/backend/clock_ref（脚注与概要）、failure_levels（失效对比段）、
    emc 场景结果三形状映射 'emc' 段+flow 标签（R89：inner 含 readings→
    conduction（原生直传，不加 readings←points 适配）；含 spectrum→radiation
    （spectrum/cleanliness/补偿注记直传）；含 points→sweep（保留既有
    readings←points 适配）——判定序 readings 先于 points（conduction 原生
    readings 与 sweep points 互斥，判定序稳）；三形状皆无不设 'emc' 键（如实
    不虚构））、sim 后端附 simulated_parts（脚注模拟段声明）；协议结果信封
    'scenario_result'＝execute_scenario 的返回对象原样（B103：实测对照节的
    阶梯口径行据此取 stopped_early，与收尾后写进 result.json 的是同一个
    对象）。"""
    inner = run_out.get("result") if isinstance(run_out.get("result"), dict) else {}
    payload = {
        "run_id": os.path.basename(run_dir.rstrip(os.sep)) or run_dir,
        "backend": selection.get("backend") if isinstance(selection, dict) else None,
        "clock_ref": clock_ref,
        "failure_levels": _failure_levels(run_out),
    }
    scenario_type = scenario.get("scenario_type")
    if (
        isinstance(scenario_type, str)
        and scenario_type.strip().lower() == "emc"
        and isinstance(inner, dict)
    ):
        if "readings" in inner:
            # 传导原生形状：readings 直传+flow 标签（渲染层按标签分派，不回推）。
            payload["emc"] = {**inner, "flow": "conduction"}
        elif "spectrum" in inner:
            # 辐射原生形状：spectrum/cleanliness/补偿注记直传+flow 标签。
            payload["emc"] = {**inner, "flow": "radiation"}
        elif "points" in inner:
            # 扫频形状：既有 points→readings 适配保留+flow 标签补上（修掉 sweep
            # 经形状回推误挂传导标题的口径缝）。
            payload["emc"] = {**inner, "readings": inner.get("points"), "flow": "sweep"}
    if isinstance(selection, dict) and selection.get("backend") == "sim":
        payload["simulated_parts"] = ["sim 后端全流程（模拟链路演示）"]
    # R200 移交项在生产路径的接线（B103 补 B102 的缺口）：协议结果随报告 payload
    # 传给 build_report——实测对照节的阶梯口径行取 result['scenario_result']
    # ['result']。这里的 run_out 就是收尾后 _attach_scenario_result 写进
    # result.json 的同一个对象（state['execute_result']），报告与溯源校验器
    # （从 result.json 读回）因此同源。
    payload["scenario_result"] = run_out
    return payload


def _ledger_anchor(run_dir: str, overall: str) -> str:
    """台账锚点：单行、无管道符、远低于 120 字符上限。"""
    name = os.path.basename(run_dir.rstrip(os.sep)) or run_dir
    return f"fn(run_demo) run:{name} status:{overall}"


def _attach_live_stream_hooks(
    ctx: dict, run_dir: str, dut: dict, scenario: dict
) -> None:
    """为 gb42590 阶梯期挂载实时 KPI 与监测频谱增量刷盘钩子（尽力而为，不反杀主链）。"""
    dut_source = str(dut.get("source") or "sim")
    live_state = {"mon_idx": 0, "last_spec_t": 0.0, "spec_params": None}

    def _live_kpi(batch: list) -> None:
        if not batch:
            return
        rows = []
        for sample, ts_ms in batch:
            row = normalize_kpi(sample, dut_source)
            row["timestamp_ms"] = ts_ms
            rows.append(row)
        append_kpi_rows(run_dir, rows)

    def _live_spec(force: bool = False) -> None:
        blocks = ctx.get("tx_window_blocks")
        if not isinstance(blocks, list) or len(blocks) <= live_state["mon_idx"]:
            return
        now = time.monotonic()
        if not force and (now - live_state["last_spec_t"]) < 0.25:
            return
        new_slice = blocks[live_state["mon_idx"] :]
        live_state["mon_idx"] = len(blocks)
        best_block = None
        best_pwr = -1.0
        for blk in new_slice:
            if not isinstance(blk, dict):
                continue
            samps = blk.get("samples")
            if not samps:
                continue
            step = max(1, len(samps) // 256)
            acc = 0.0
            cnt = 0
            for s in samps[::step]:
                acc += s.real * s.real + s.imag * s.imag
                cnt += 1
            pwr = acc / cnt if cnt else -1.0
            if pwr > best_pwr:
                best_pwr = pwr
                best_block = blk
        if best_block is None:
            return
        live_state["last_spec_t"] = now
        if live_state["spec_params"] is None:
            mon_cfg = ctx.get("monitor")
            if isinstance(mon_cfg, dict):
                nested = mon_cfg.get("params")
                base_params = dict(nested if isinstance(nested, dict) else mon_cfg)
            else:
                base_params = {}
            live_state["spec_params"] = _inject_backend_monitor_truth(
                base_params,
                ctx.get("backend"),
                scenario_freq_hz=scenario.get("freq_hz"),
            )
        spec_list = list(
            capture_monitor_spectrum(
                None, iter([best_block]), live_state["spec_params"]
            )
        )
        if not spec_list:
            return
        mon_path = os.path.join(run_dir, MONITOR_FILENAME)
        need_header = not os.path.exists(mon_path) or os.path.getsize(mon_path) == 0
        with open(mon_path, "a", newline="", encoding="utf-8") as mh:
            writer = csv.writer(mh)
            if need_header:
                writer.writerow(MONITOR_HEADER)
            for blk_out in spec_list:
                ts = blk_out.get("timestamp_ms")
                conf = "overflow" if blk_out.get("overflow") else "ok"
                seg = _cell(blk_out.get("subscan_segment"))
                ctr = _cell(blk_out.get("subscan_center_mhz"))
                for b in blk_out.get("bins") or []:
                    writer.writerow(
                        [
                            _cell(ts),
                            _cell(b.get("freq_mhz")),
                            _cell(b.get("power_db")),
                            conf,
                            seg,
                            ctr,
                        ]
                    )
            mh.flush()

    ctx["judge_kpi_live_cb"] = _live_kpi
    ctx["tx_live_spectrum_cb"] = _live_spec


def _merge_judge_kpi_rows(run_dir: str, judge_sink: list) -> None:
    """采集阶段重写 kpi.csv 后，将阶梯期间判据行按时序插在采集后置行之前落盘。"""
    if not judge_sink:
        return
    kpi_path = os.path.join(run_dir, KPI_FILENAME)
    post_rows: list = []
    if os.path.isfile(kpi_path):
        with open(kpi_path, newline="", encoding="utf-8") as fh:
            reader = list(csv.reader(fh))
        if len(reader) > 1:
            post_rows = reader[1:]
    if not post_rows:
        append_kpi_rows(run_dir, judge_sink)
        return
    with open(kpi_path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(KPI_HEADER)
    append_kpi_rows(run_dir, judge_sink)
    with open(kpi_path, "a", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(post_rows)


def _execute_stage(
    ctx: dict,
    scenario: dict,
    selection: dict,
    clock_ref: str,
    state: dict,
    stop: object = None,
) -> None:
    """manage_run 的 execute 回调主体（发射态迁移→执行分派→采集→报告）。

    任何异常上抛给 manage_run（先入 stopping、停发射、finalize failed 后原样
    重抛）——run_demo 捕获后按运行失败 exit 1；其中 build_report 失败同口径
    （报告失败=运行失败）。溯源不在此回调内（R105 假红修复：须待 finalize
    落盘 result.json 后由 _execute_pipeline 调用 _verify_traceability）。

    急停协作检查（B24 C1）：stop=共享停容器时——①运行启动（running 置位后）、
    采集阶段前、报告阶段前三个阶段边界检查 stop['flag']，置位即抛
    EmergencyStopRequested（沿 manage_run「先停发射再退出」收尾传播）；
    ②sim 事件流包 _stop_checked_events（判据窗每档拉样必经——功率档间检查点；
    R108①：distance+sim 无显式事件源时不灌缺省池，该类型停检退化为阶段边界
    口径——_run_distance 每档重开合成见其 docstring）；
    ③采集路 record_run_streams 的协作停凭据透传（streams_ctx['stop']=stop，
    其三路 drain 原生支持）。stop=None（CLI/无急停方）时一切保持既有语义。

    R109 固定衰减基线：编排（execute_scenario）前调 _apply_fixed_attenuation_
    baseline 一次（scenario['atten_db'] 缺省 0；程控衰减器形态物理下发，其余
    形态记账叠加），基线写 ctx['fixed_atten_db'] 供 set_channel_attenuation
    叠加进后续每次阶梯/距离衰减请求；>0 落 attenuation_baseline 事件。

    R158 事件注明收口：含 dut_freq_hz 场景的守卫信道口径注记
    （scenario['channel_note']，装载/校验期落位）在运行启动边界后落一条
    type='channel_guard' 开场事件（events.jsonl 可查）；无键场景零事件。
    """
    run_dir = ctx["run_dir"]
    state["run_dir"] = run_dir
    ctx["set_state"]("running")
    _raise_if_stopped(stop, "运行启动边界（running 置位后）")
    # R158 事件注明收口：含 dut_freq_hz 场景的守卫信道口径注记（装载/校验期
    # 落 scenario['channel_note']）在运行开场注入事件流——events.jsonl 可查
    # （报告侧不强制消费，档位表格已有口径）；无键场景无注记零事件（零变）。
    channel_note = scenario.get("channel_note")
    if isinstance(channel_note, str) and channel_note:
        append_event(
            run_dir,
            {
                "type": "channel_guard",
                "channel_note": channel_note,
                "freq_hz": scenario.get("freq_hz"),
                "dut_freq_hz": scenario.get("dut_freq_hz"),
            },
        )
    ctx["clock_ref"] = clock_ref  # result.json 口径贯通（finalize 拷贝该键）
    # R106：录制 facts 的后端真值取实际选择记录（streams_ctx 继承）；场景仅声明
    # backend 时可能因探测/降级与实际打开结果不同，不能拿场景键冒充实际后端。
    ctx["selection"] = selection

    # ---- 判据路 DUT 源接线（两级回落 scenario>ctx>缺省 sim；sim 源事件兜底生成） ----
    dut = scenario.get("dut") if isinstance(scenario.get("dut"), dict) else None
    if dut is None:
        dut = ctx.get("dut") if isinstance(ctx.get("dut"), dict) else None
    if not isinstance(dut, dict) or "source" not in dut:
        dut = {"source": "sim", "samples_per_event": _DEMO_SAMPLES_PER_EVENT}
    dut = resolve_dut_serial(dut)
    resolution = dut.get("serial_resolution") if isinstance(dut, dict) else None
    if isinstance(resolution, dict):
        append_event(
            run_dir,
            {
                "type": "dut_serial_resolved",
                "source": dut.get("source"),
                "configured_port": resolution.get("configured_port"),
                "port": resolution.get("port"),
                "resolution": resolution.get("resolution"),
                "note": resolution.get("note"),
            },
        )
    ctx["dut"] = dut
    # B91 真机首跑暴露（快速通道 2026-11-16）：判据路（gb 协议）与采集路
    # （record_run_streams）曾各自实例化 drive_*_link → 同一 run 双开同一串口
    # → pyserial "multiple access" 实锤（B71 拒收先例掩护至今，R157 修好拒收
    # 后首次走到真消费即暴露）。修复=真串口源单例：ctx 缓存共享实例，两路
    # 手动 next 分食同一帧流（per-tick StopIteration 语义天然兼容多消费方）。
    if dut.get("source") in ("nrf24", "esp32") and "dut_serial_stream" not in ctx:
        ctx["dut_serial_stream"] = None  # 惰性占位：首消费方实例化后写回（见下）
    # R108① 分型旗：distance 类型（strip/lower 归一）——判据路 sim 事件池供给
    # 分型与采集阶段空流兜底共用。
    raw_type_for_events = scenario.get("scenario_type")
    is_distance_type = (
        isinstance(raw_type_for_events, str)
        and raw_type_for_events.strip().lower() == "distance"
    )
    if dut.get("source") == "sim":
        if ctx.get("sim_events") is None:
            # R108①：distance+sim 且场景未显式给 sim_events → 不灌缺省事件池
            # （_run_distance 每档重开按需合成档事件——JSR 链路预算口径 R108③，
            # 容量=该档 judge_min_samples 恰供不冗余）；显式 sim_events 在场则
            # 原样透传（显式有限源语义：耗尽即 insufficient 事件，R108②）。
            # 其余类型保持既有缺省兜底（gb/custom 判据窗事件源）。
            explicit_events = scenario.get("sim_events")
            if is_distance_type and not (
                isinstance(explicit_events, list) and explicit_events
            ):
                pass  # 留空：_run_distance 每档重开自供给（见上注）
            else:
                ctx["sim_events"] = _sim_events(scenario)
        if stop is not None and ctx.get("sim_events") is not None:
            # 功率档间检查点：判据窗逐档拉样必经 sim 事件流——包装后逐事件查停旗
            ctx["sim_events"] = _stop_checked_events(ctx["sim_events"], stop)
    if "link_power_db" not in ctx:
        ctx["link_power_db"] = scenario.get("link_power_db", _DEMO_LINK_POWER_DB)
    if ctx.get("monitor") is None:  # gb 基线窗（协议编排内部）同用监测参数
        ctx["monitor"] = _monitor_params(scenario)
    # R88 交错缝停检凭据贯通：tap_tx_window_blocks 的 dwell 分片停检经 ctx['stop']
    # 取凭据（gb 协议 ③ 阶梯段装配消费）；既有三阶段边界检查不变；gb 基线窗
    # baseline_ctx['stop']=None 防线在协议侧，不受本键影响。
    ctx["stop"] = stop

    # ---- R109 整轮固定衰减基线（业务编排前下发一次）----
    # scenario['atten_db'] 缺省 0（无基线语义，零扰动）；>0 时程控衰减器形态
    # 物理下发一次，B210/sim 形态记账叠加（详见 _apply_fixed_attenuation_baseline）。
    # 基线值写 ctx['fixed_atten_db']（0 也写——事件列口径一致），后续阶梯/距离
    # 每次衰减请求经 set_channel_attenuation 叠加（请求值=档位值+基线）。
    # >0 才落 attenuation_baseline 事件（0 基线无下发动作，不产事件噪声）；
    # 值域二道防线 ValueError 透传（第一道 schema 已在装载期 exit 2 把关）。
    baseline_record = _apply_fixed_attenuation_baseline(
        ctx.get("backend"), scenario.get("atten_db", 0.0)
    )
    ctx["fixed_atten_db"] = baseline_record["atten_db"]
    if baseline_record["atten_db"] > 0.0:
        append_event(run_dir, {"type": "attenuation_baseline", **baseline_record})

    # ---- 场景执行阶段（四类型分派；判据路 KPI/gb 基线窗由各编排自管） ----
    # 走查环 F2：gb 判据窗样本经 ctx['judge_kpi_sink'] 镜像（协议编排 failure_cb
    # 逐档归一落行+主机单调钟盖戳），采集阶段 'w' 重写 kpi.csv 后在下方重追加——
    # 判据样本回到各 power_step 窗内（三元曲线开窗有样本；非 gb 类型不接线）。
    # B91 现场快通道（2026-11-16）：缺省与 execute_scenario 分派口径对齐——
    # 分派器 scenario_type 缺省 gb42590（场景没写也走 gb 协议），本接线条件
    # 原要求显式字符串→缺省场景判据样本被丢（kpi.csv 终态 0 行的断点①）。
    scenario_type_raw = scenario.get("scenario_type", "gb42590")
    judge_sink: list = []
    if (
        isinstance(scenario_type_raw, str)
        and scenario_type_raw.strip().lower() == "gb42590"
    ):
        ctx["judge_kpi_sink"] = judge_sink
        ctx.setdefault("max_tx_window_blocks", 1600)
        _attach_live_stream_hooks(ctx, run_dir, dut, scenario)
    run_out = execute_scenario(ctx, scenario)
    state["execute_result"] = run_out
    ctx["result"] = run_out  # B21 中#2：execute 返回并入 ctx['result']（result.json 口径）

    # R108①：distance+sim 无显式事件源——判据窗已每档重开自供给；采集阶段
    # record_run_streams 的 DUT 路以**空事件流**打开（生成器即刻耗尽，DUT 路
    # drain 如实零样本——监测/录制两路不受影响，distance 档 KPI 行由下方
    # 重追加承载；旧缺省池（jsr=−20 恒 per=0 的填充行）不再混入采集段）。
    if is_distance_type and ctx.get("sim_events") is None:
        ctx["sim_events"] = []

    # ---- 监测/录制采集路（'record' 开关场景键；不继承停检凭据/基线录制关） ----
    _raise_if_stopped(stop, "采集阶段边界（execute→streams）")
    streams_ctx = dict(ctx)
    # 授权轮 2026-11-17：场景频率显式入采集 ctx——R139 center 注入正源（GB 段
    # 子扫换频改写 backend.freq_hz 后，采集段注入旧口径读到被改写的 LO——R165
    # 真机实证子扫窗平移；scenario 键不经执行 ctx，须此处显式携带）。
    streams_ctx["scenario_freq_hz"] = scenario.get("freq_hz")
    streams_ctx["record"] = bool(scenario.get("record", False))
    streams_ctx["stop"] = stop  # B24 C1：协作停凭据透传（None=既有不停检口径）
    # R130 方案①采集护栏（B71，2026-10-29）：录音长度真控制量=采集泵块上限
    # （b210 缺省 1000 块×65536 样本=65.5M，恒超训练帧上限 33.5M——在库两段
    # 65.4M 真机录音即此形态，dwell 切短不可达）；场景可选键 record_max_blocks
    # 透传 max_monitor_blocks，发射前二道防线校验（同 dwell_s 先例，第一道
    # schema 装载期 exit 2）。
    record_max_blocks = scenario.get("record_max_blocks")
    if record_max_blocks is not None and (
        isinstance(record_max_blocks, bool)
        or not isinstance(record_max_blocks, int)
        or record_max_blocks < 1
    ):
        raise ValueError(f"record_max_blocks 须为正整数，得到 {record_max_blocks!r}")
    # B91 现场快通道（2026-11-16）：主采集段墙钟护栏——真串口 dut 源在阶梯后
    # 帧流不确定（板卡供电态），per-tick 空转拖到监测 caps 才停（290s 超时实锤）；
    # 护栏收束后走 judge/distance 追加链（判据样本不丢）。sim/lines 源不受限。
    _streams_max_seconds = (
        30.0
        if isinstance(ctx.get("dut"), dict)
        and ctx["dut"].get("source") in ("nrf24", "esp32")
        else None
    )
    _tx_blocks = ctx.get("tx_window_blocks")
    _full_mon_blocks = max(
        1600,
        (len(_tx_blocks) + 200) if isinstance(_tx_blocks, list) else 0,
        record_max_blocks or 0,
    )
    if record_max_blocks is not None:
        # record_max_blocks 控管 .sigmf-data 原始 IQ 录音块数；monitor.csv 保留完整全程频谱以反映全部功率档位。
        streams_ctx["max_recording_blocks"] = record_max_blocks
        state["streams"] = record_run_streams(
            streams_ctx, max_monitor_blocks=_full_mon_blocks,
            max_seconds=_streams_max_seconds,
        )
    else:
        state["streams"] = record_run_streams(
            streams_ctx, max_monitor_blocks=_full_mon_blocks,
            max_seconds=_streams_max_seconds,
        )

    # ---- 走查环 F2：gb 判据窗样本重追加（kpi.csv 被 record_run_streams 以 'w'
    # 重写——判据路行在 ladder 期产生（各 power_step 窗内，主机单调钟），采集后
    # 按 sink 就近补回（distance 档行同款口径；append 失败不反杀运行，行序即
    # 窗序、溯源归 events.jsonl 的 power_step ts 对齐）。
    if judge_sink:
        try:
            _merge_judge_kpi_rows(run_dir, judge_sink)
        except OSError:  # noqa: BLE001 - 补写尽力而为：采集主结果不因追加失败反杀
            ctx["log"]("WARNING", f"gb 判据窗 KPI 行重追加失败: run_dir={run_dir}")

    # ---- distance 档 KPI 行重追加（B21 中#2）：record_run_streams 以 'w' 重写
    # kpi.csv，_run_distance 执行期写入的距离档行被截——采集后按结果对象重追加
    # （列映射同 KPI_HEADER，与执行期逐档追加同一实现）。
    scenario_type = scenario.get("scenario_type")
    inner = run_out.get("result") if isinstance(run_out.get("result"), dict) else {}
    if (
        isinstance(scenario_type, str)
        and scenario_type.strip().lower() == "distance"
        and isinstance(inner.get("kpi_rows"), list)
    ):
        append_distance_kpi_rows(run_dir, inner["kpi_rows"])

    # ---- 报告（口径：报告失败=运行失败——异常经 manage_run 收尾 failed → exit 1） ----
    _raise_if_stopped(stop, "报告阶段边界（streams→report）")
    payload = _report_payload(run_dir, run_out, scenario, selection, clock_ref)
    report_path = build_report(run_dir, payload)
    state["report_path"] = report_path


def _verify_traceability(run_record: dict, state: dict) -> None:
    """溯源校验（R105 假红修复：必须在 result.json 落盘之后运行）。

    旧实现跑在 execute 回调内、manage_run finalize 之前——``result.json`` 尚不
    存在，普通回查面缺一个数据源（EMC 合法轮由此误报）。现由
    :func:`_execute_pipeline` 在 manage_run 收尾 + scenario_result 附注之后调用：
    数据文件面完整，再执行「失效节整节重生成逐字比对 + 普通回查」。

    失败不致 run 失败：异常（含报告缺失 ValueError）归一
    ``{'passed': False, 'mismatches': [], 'error': ...}`` 附入 state，摘要行与
    result.json 照常留痕。
    """
    report_path = state.get("report_path")
    run_dir = run_record.get("run_dir")
    if not isinstance(report_path, str) or not isinstance(run_dir, str):
        return
    try:
        trace = verify_report_traceability(report_path, run_dir)
    except Exception as exc:  # noqa: BLE001 - 溯源绝不反杀运行（含报告缺失等 ValueError）
        # 六键契约保持（mismatches 空、status=unverifiable），error 附原因。
        trace = {
            "n_numbers": 0,
            "n_traced": 0,
            "n_contextual": 0,
            "mismatches": [],
            "passed": False,
            "status": "unverifiable",
            "error": f"{type(exc).__name__}: {exc}",
        }
    state["traceability"] = trace
    # finalize 已结束（drain 完毕）：此处不用 append_run_log——其写失败会把行
    # 放进进程级缓冲等待下一次运行，而该行归属本 run、不会被他运行重放（长期
    # 滞留）。直接 best-effort 追加，失败静默（result.json/摘要行仍是主载体）。
    try:
        record = {
            "ts": datetime.now().isoformat(timespec="milliseconds"),
            "level": "INFO",
            "module": "run_demo",
            "msg": f"溯源校验: passed={trace.get('passed')}",
            "ctx": {},
        }
        with open(
            os.path.join(run_dir, "run.log"), "a", encoding="utf-8"
        ) as handle:
            handle.write(
                json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
            )
    except OSError:  # 日志尽力而为：不反杀已成功运行，也不进降级缓冲
        pass


def _attach_traceability(run_record: dict, state: dict) -> None:
    """'traceability' 结果附 run result：result.json 就近补写（尽力而为不抛）。

    finalize 在 execute 返回后才落盘，溯源结果无法经 finalize_ctx 携带——收尾
    后读回 result.json 补 'traceability' 键（排版对齐 finalize：indent=2、
    ensure_ascii=False，同 manage_run 的 log_degraded 补正手法）；补写失败仅
    放弃（摘要行与 run.log 已留痕，不反杀运行）。
    """
    trace = state.get("traceability")
    result = run_record.get("result")
    if not isinstance(trace, dict) or not isinstance(result, dict):
        return
    path = result.get("result_path")
    if not isinstance(path, str) or not path:
        path = os.path.join(run_record.get("run_dir", ""), "result.json")
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return
        payload["traceability"] = trace
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001 - 附注尽力而为：绝不反杀已成功的运行
        return


def _attach_scenario_result(run_record: dict, state: dict) -> None:
    """场景执行结果附 run result（B21 中#2）：result.json 就近补写（尽力而为不抛）。

    execute 回调把 execute_scenario 返回并入 ctx['result']，但 finalize 的
    payload 只认停发射/时钟等收尾键——场景结果（distance 的 distance_plan/
    kpi_rows 等）须在收尾后读回 result.json 补 'scenario_result' 键（排版对齐
    finalize：indent=2、ensure_ascii=False，同 _attach_traceability 手法）；
    补写失败仅放弃（执行结果已在 events/kpi.csv/result 对象三处留痕，不反杀）。
    """
    execute_result = state.get("execute_result")
    if not isinstance(execute_result, dict):
        return
    result = run_record.get("result")
    path = None
    if isinstance(result, dict):
        path = result.get("result_path")
    if not isinstance(path, str) or not path:
        path = os.path.join(run_record.get("run_dir", ""), "result.json")
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return
        payload["scenario_result"] = execute_result
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001 - 附注尽力而为：绝不反杀已成功的运行
        return


def _summary(
    run_record: dict,
    state: dict,
    completed: bool,
    ledger_status: str,
    prog: str = "run_demo",
) -> str:
    """⑦ 摘要行（stdout）：run_dir/status/失效数/报告路径/溯源 passed/台账。

    prog 前缀区分入口（CLI 'run_demo' / 无头入口 'run_scenario'），字段口径同构。
    """
    trace = state.get("traceability")
    trace_passed = isinstance(trace, dict) and bool(trace.get("passed"))
    execute_result = state.get("execute_result") if isinstance(state.get("execute_result"), dict) else {}
    return (
        f"{prog}: run_dir={run_record['run_dir']}"
        f" status={'completed' if completed else 'failed'}"
        f" failure_levels={len(_failure_levels(execute_result))}"
        f" report={state.get('report_path')}"
        f" traceability={'passed' if trace_passed else 'failed'}"
        f" ledger={ledger_status}"
    )


def _backend_error_text(exc: Exception) -> str:
    """BackendError 统一失败文案（附降级建议，消息已有则不重复）。"""
    message = str(exc)
    advice = "" if _FALLBACK_ADVICE in message else f"；{_FALLBACK_ADVICE}"
    return f"后端启动失败（运行失败，exit 1）: {message}{advice}"


def _normalize_scenario_object(scenario: dict) -> dict:
    """场景 dict → 规范化场景对象（validate→guard→normalize+信封键落位）。

    与 load_scenario(path) 装载后的三件套同构（validate_scenario_schema →
    guard_compliance → normalize_scenario，信封键 bands/shielded_box/dut_scope/
    declarations 摘出后落位），差异仅在入口：本函数收已解析 dict（网页/API
    直给），文件读与 YAML 解析归调用方（serve_console 薄载荷合并路径先经
    load_scenario 全口径装载）。未知键/红线拒绝同样抛 LoadScenarioError——
    场景进入系统的唯一形状纪律不因入口放宽。走查环 F1：scenario_type='emc'
    的场景另摘 _EMC_PARAM_KEYS 信封键（emc_flow 等 schema 不在册的 EMC 流程
    键，与 replay 专用键同款口径——校验/规范化后原样落位顶层，非 emc 不摘）。
    R158 事件注明收口：freq_hz/dut_freq_hz 透传守卫，含 dut_freq_hz 场景的
    信道口径注记（channel_note）随顶层落位（信封幂等：装载输出回灌重算）。
    """
    if not isinstance(scenario, dict):
        raise LoadScenarioError(
            f"场景必须为 dict（完整场景对象），实际 {type(scenario).__name__}: {scenario!r}"
        )
    # R193（演进轮⑭ 2026-11-26）：sigmf_path/speed 已入册信封键集合（不再仅限
    # backend='replay' 摘出），无论场景声明何种后端均随信封摘出、经
    # _check_envelope_keys 做形状校验后原样落位顶层（使 CLI `--backend replay`
    # 或 `run_scenario(..., backend='replay')` 可复用缺省/auto/sim 场景文件）。
    replay_params = {
        key: scenario[key] for key in _REPLAY_PARAM_KEYS if key in scenario
    }
    # 走查环 F1：EMC 场景专用信封键摘出（scenario_type='emc' 才摘，值域归下游
    # ——与 replay 专用键同款口径；demo_emc_flows 构造的完整 EMC 场景经操控台
    # 缺省 runner → run_scenario → 本函数，emc_flow 等键经此通路到分派器）。
    declared_type = scenario.get("scenario_type")
    emc_params = (
        {
            key: scenario[key]
            for key in _EMC_PARAM_KEYS
            if key in scenario
        }
        if isinstance(declared_type, str) and declared_type.strip().lower() == "emc"
        else {}
    )
    nested = scenario.get("declarations")
    declarations = nested if isinstance(nested, dict) else {}
    shielded_box = declarations.get("shielded_box", scenario.get("shielded_box"))
    dut_scope = declarations.get("dut_scope", scenario.get("dut_scope"))
    bands = scenario.get("bands")
    scenario_fields = {
        k: v
        for k, v in scenario.items()
        if k not in _ENVELOPE_KEYS and k not in replay_params and k not in emc_params
    }

    errors = validate_scenario_schema(scenario_fields)
    if replay_params:
        _check_envelope_keys(replay_params, errors)
    if errors:
        numbered = "\n".join(f"  {i}. {e}" for i, e in enumerate(errors, start=1))
        raise LoadScenarioError(f"场景字段校验未通过（{len(errors)} 处）:\n{numbered}")

    power_section: dict = {
        "power_dbm": scenario_fields.get("power_dbm", DEFAULT_POWER_DBM),
    }
    power_waiver = scenario_fields.get("power_waiver")
    if isinstance(power_waiver, dict):
        power_section["waiver"] = power_waiver
    guard_config = {
        "power": power_section,
        "bands": bands,
        "declarations": {"shielded_box": shielded_box, "dut_scope": dut_scope},
        # R158 事件注明收口：freq_hz/dut_freq_hz 透传守卫（第四条款频差注记
        # 输入；无 dut_freq_hz 键时透传 None——guard 无键语义零变）。
        "freq_hz": scenario_fields.get("freq_hz"),
        "dut_freq_hz": scenario_fields.get("dut_freq_hz"),
    }
    verdict = guard_compliance(guard_config)
    if verdict["status"] == "rejected":
        violation_lines = "\n".join(f"  - {v}" for v in verdict["violations"])
        raise LoadScenarioError(
            f"红线校验拒绝（guard_compliance）:\n{violation_lines}"
        )

    normalized = normalize_scenario(scenario_fields)
    normalized["bands"] = bands
    normalized["shielded_box"] = shielded_box
    normalized["dut_scope"] = dut_scope
    # R158 事件注明收口：守卫第四条款注记（含 dut_freq_hz 场景时非 None）随
    # 场景顶层落位（channel_note 已入册信封键——装载输出回灌本入口幂等重算）；
    # 无 dut_freq_hz 键场景注记 None 不落键（零变）。
    if verdict.get("channel_note") is not None:
        normalized["channel_note"] = verdict["channel_note"]
    if "sigmf_path" in replay_params:
        normalized["sigmf_path"] = replay_params["sigmf_path"]
    if "speed" in replay_params:
        raw_speed = replay_params["speed"]
        normalized["speed"] = (
            float(raw_speed.strip())
            if isinstance(raw_speed, str)
            else raw_speed
        )
    normalized.update(emc_params)  # 走查环 F1：EMC 专用键信封式落位（schema 不在册）
    return normalized


def _execute_pipeline(
    scenario: dict,
    state: dict,
    *,
    backend: str | None,
    runs_root: str,
    stop: object = None,
) -> "tuple[dict, bool]":
    """共享执行管线（CLI run_demo 与无头入口 run_scenario 同构，避免复制）：
    后端决策→时基→manage_run 全生命周期（execute 回调=执行分派+采集+报告，
    见 _execute_stage）→运行成败归一（manage_run 终态+场景执行 status
    双确认）→scenario_result 附注→溯源校验（result.json 落盘后）→溯源附注
    result.json（尽力而为）。

    state 由调用方创建并传入（run_dir/execute_result/report_path/
    traceability 就地落位）——异常路径（经 manage_run 先停发射收尾后重抛）
    调用方仍能从 state 取到已建 run_dir 等进展留痕。

    stop=共享停容器（B24 C1）：后端打开后把句柄写回 stop['backend']（急停方
    直停真后端的注册通道——此后 trigger_emergency_stop/stop_transmit_safely
    经该句柄实停，不再是 no_backend 空转）；容器随后贯通 _execute_stage 的
    协作检查点（档间/阶段边界）。None=无急停方，既有语义不变。

    返回 (run_record, completed)；异常原样上抛（BackendError/RunDirError/
    execute 阶段任何异常（后者已经 manage_run 先停发射收尾）——含
    EmergencyStopRequested（协作中止，run_scenario 捕获归一 stopped））——
    失败语义归调用方：CLI 转 exit 1 摘要行，run_scenario 转 failed 返回 dict。
    """
    explicit = _explicit_backend_name(backend, scenario)
    if isinstance(explicit, str) and explicit.strip().lower() == "replay":
        # R193：replay 后端延迟注册——命令行 / run_scenario 指定 replay 时显式
        # 导入 open_replay_backend 完成自注册，不再依赖 launch_replay_run 副作用。
        import src.open_replay_backend.open_replay_backend  # noqa: F401 - 注册副作用
    backend_obj, selection = autodetect_backend(
        explicit, _backend_params(scenario, backend=explicit)
    )
    if stop is not None:
        # 后端句柄注册（B24 C1）：写回共享停容器——急停方经 stop['backend']
        # 直停真后端（形状登记见 run_scenario docstring）。
        stop["backend"] = backend_obj
    try:
        # 对抗审查 C1：effective b210（CLI 显式/auto 探测命中）补设发射增益
        # （场景键字面 b210 路径 params 已带不进本分支；sim/replay 不动）。
        _ensure_b210_tx_gain(backend_obj, selection, scenario)
    except Exception:
        # 先停发射再退出铁律：补设失败时后端已开（manage_run 尚未接管）——
        # 尽力 stop_tx 后原样重抛（调用方转运行失败 exit 1 / failed dict）。
        try:
            backend_obj.stop_tx()
        except Exception:  # noqa: BLE001 - 收尾尽力而为：不掩盖原始异常
            pass
        raise
    clock_ref = resolve_clock_reference(backend_obj)["clock_ref"]

    def _execute(ctx: dict) -> None:
        _execute_stage(ctx, scenario, selection, clock_ref, state, stop)

    try:
        run_record = manage_run(scenario, _execute, runs_root=runs_root, backend=backend_obj)
    except BaseException:
        # R135（B75 对抗 C1 修复）：execute 异常轮 manage_run 先 wind_down（result.json
        # 已落 failed 态）再重抛——下方收尾段不可达，而 tx_stats 恰在最需诊断的失败轮
        # 缺席。以 _execute_stage 写回 state 的 run_dir 兜底补写（键恒在原则对失败轮
        # 同样成立）；极早期异常 run_dir 未写回→跳过（attach 内部失败自有 WARN 留痕，
        # 不抛、不影响异常原样上抛）。
        failed_run_dir = state.get("run_dir")
        if isinstance(failed_run_dir, str) and failed_run_dir:
            attach_tx_stats({"run_dir": failed_run_dir}, backend_obj)
        raise
    execute_result = (
        state.get("execute_result") if isinstance(state.get("execute_result"), dict) else {}
    )
    completed = (
        run_record.get("status") == "done"
        and execute_result.get("status") == "completed"
    )
    # 先补 scenario_result 再溯源：校验面含 result.json 的完整场景数据
    # （result.json 已由 manage_run finalize 落盘——R105 假红修复的时序条件）。
    _attach_scenario_result(run_record, state)
    _verify_traceability(run_record, state)
    _attach_traceability(run_record, state)
    # R135（域三十）：TX 发送统计落盘（b210=四键 dict 原样/sim·未发射=null，键恒在；
    # 失败 WARN 留痕不抛）——instrumentation 先手棋，观察面不扰收尾顺序。
    attach_tx_stats(run_record, backend_obj)
    return run_record, completed


def _ledger_status_for(
    scenario: dict,
    run_record: dict,
    completed: bool,
    *,
    enabled: bool,
    ledger_path: str | None = None,
) -> "tuple[str, str | None]":
    """台账状态归一（CLI --no-ledger / run_scenario ledger=False 同构）：
    skipped(ledger_off)|skipped(no_entry)|updated|warning。

    仅场景含 'ledger_entry' 键且未显式关 ledger 时调 update_ledger（anchor=
    fn(run_demo) run:<目录名> status:<终态>；路径 ledger_path 覆盖 > 缺省
    DEFAULT_LEDGER_PATH 仓库根锚定——动态回落模块全局，与运行 cwd 无关）。
    LedgerError/ValueError 只降 warning 不反杀运行。

    Returns:
        (状态, 警告文本|None)：warning 分支携异常文本——CLI 打 stderr 警告行，
        无头入口并入失败口径忽略（台账绝不反杀运行）。
    """
    if not enabled:
        return "skipped(ledger_off)", None
    entry_id = scenario.get("ledger_entry")
    if not (isinstance(entry_id, str) and entry_id.strip()):
        return "skipped(no_entry)", None
    if ledger_path is None:  # 动态回落模块全局（monkeypatch 友好；绝对锚定与 cwd 无关）
        ledger_path = DEFAULT_LEDGER_PATH
    try:
        update_ledger(
            entry_id.strip(),
            _ledger_anchor(run_record["run_dir"], "completed" if completed else "failed"),
            ledger_path=ledger_path,
        )
    except (LedgerError, ValueError) as exc:
        return "warning", f"{type(exc).__name__}: {exc}"
    return "updated", None


def _result_json_field(run_record: dict, key: str) -> str:
    """从 run 目录的 result.json 读取字段（backend/clock_ref），读不到返回 '?'。"""
    import json as _json
    run_dir = run_record.get("run_dir")
    if not run_dir:
        return "?"
    try:
        with open(os.path.join(run_dir, "result.json"), encoding="utf-8") as fh:
            data = _json.load(fh)
        return str(data.get(key, "?"))
    except Exception:  # noqa: BLE001 - 字段缺失/读取失败静默降级
        return "?"


def _last_event_ts(run_dir: object) -> "int | None":
    """events.jsonl 最近一条事件的 ts 回读（走查环 F6 修复）。

    急停/协议终止事件均经 append_event 落 ts（time.monotonic 毫秒 int——
    三路对齐基准）；运行结果对象的 'stopped_at' 以此回填（事件钟口径，与
    events.jsonl 可核对）。文件缺失/空行/坏行/无 ts → None（不可考不虚构，
    读失败绝不反杀 stopped 归一）。
    """
    try:
        path = os.path.join(os.fspath(run_dir), "events.jsonl")
        last_ts = None
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                try:
                    parsed = json.loads(text)
                except ValueError:
                    continue
                ts = parsed.get("ts") if isinstance(parsed, dict) else None
                if isinstance(ts, (int, float)) and not isinstance(ts, bool):
                    last_ts = int(ts)
        return last_ts
    except Exception:  # noqa: BLE001 - 回读尽力而为：stopped_at=None 亦如实
        return None


def _stopped_result(state: dict, exc: EmergencyStopRequested) -> dict:
    """急停协作中止的结果归一（B24 C1）：status='stopped'、exit_code=1（未完成
    口径——中断语义沿用「场景执行未完成即 exit 1」）；events.jsonl 就近补一条
    emergency_stop 事件留痕（尽力而为——发射侧静默已由传播路径的停发射铁律
    完成，事件写失败不反杀 stopped 结果）。走查环 F6（2026-10-14）：结果补
    'stopped_at'——从 events.jsonl 最近事件 ts 回填（与事件钟同域可核对；
    无事件/不可读 → None 如实）。"""
    run_dir = state.get("run_dir")
    execute_result = (
        state.get("execute_result")
        if isinstance(state.get("execute_result"), dict)
        else {}
    )
    if isinstance(run_dir, str) and run_dir:
        try:
            append_event(
                run_dir,
                {
                    "type": "emergency_stop",
                    "status": "stopped",
                    "reason": str(exc),
                },
            )
        except Exception:  # noqa: BLE001 - 留痕尽力而为：不反杀 stopped 归一
            pass
    return {
        "run_dir": run_dir,
        "status": "stopped",
        "stopped_at": (
            _last_event_ts(run_dir) if isinstance(run_dir, str) and run_dir else None
        ),
        "report_path": state.get("report_path"),
        "exit_code": EXIT_RUN_FAILED,
        "backend": _result_json_field({"run_dir": run_dir}, "backend"),
        "clock_ref": _result_json_field({"run_dir": run_dir}, "clock_ref"),
        "failure_levels": len(_failure_levels(execute_result)),
        "summary": (
            f"run_scenario: 急停协作中止（status=stopped，未完成口径 exit 1）"
            f": run_dir={run_dir or '<未建>'} {exc}"
        ),
        "error": str(exc),
    }


def run_scenario(
    scenario: dict,
    *,
    backend: str | None = None,
    out_root: str = RUNS_ROOT,
    dwell_s: float | None = None,
    ledger: bool = False,
    stop: "dict | None" = None,
) -> dict:
    """无头单场景运行入口（网页操控台/程序化复用；不打印不退出，一切入返回值）。

    与 CLI run_demo 同构的编排链（共享 _execute_pipeline/_execute_stage）：
    场景校验+规范化（validate→guard→normalize，load_scenario 三件套同口径）
    → 后端决策（backend 参数 > 场景 'backend' > 自动探测） → 时基 →
    manage_run（执行分派+采集+报告）→ 收尾后场景结果/溯源附注 result.json；台账缺省不动
    （ledger=False；True 时同 CLI --no-ledger 未给口径：场景含 ledger_entry
    才更新，LedgerError 只降 warning）。

    Args:
        scenario: 完整场景 dict（含声明等信封键；已由调用方保证形状——网页侧
            薄载荷的名解析与文件合并在 serve_console 缺省 runner 完成）。
        backend: 显式后端名（sim/b210/replay）；None=回落场景 'backend' 键，
            'auto' 才探测。
        out_root: 运行目录基础路径（manage_run runs_root，自动创建；缺省
            'runs' 相对 cwd——操控台传 config['report_root']）。
        dwell_s: 档间停留秒覆盖（None=不覆盖；非法值 ValueError 早拒）。
        ledger: 是否在场景含 ledger_entry 时更新台账（缺省 False——操控台
            不动台账，CLI 语义归 run_demo）。
        stop: 急停协作停共享容器（B24 C1，缺省 None=无急停方）。形状登记：
            {'flag': bool}——编排终止旗，急停方置 True 后管线在功率档间
            （sim 事件流逐事件）与阶段边界（运行启动/采集/报告前）协作检查，
            触发即走既有「先停发射再退出」中止路径（本函数归一
            status='stopped'，exit_code=1 未完成口径，events.jsonl 落
            emergency_stop 事件）；'backend'——后端打开后由管线写回发射后端
            句柄（急停方直停真后端的通道：serve_console 停止路由同步进
            run_ctx 供 trigger_emergency_stop 消费）；其余键不消费。运行
            生命周期外该容器由调用方管理（操控台 /api/run 启动即复位旗）。

    Returns:
        {'run_dir': str|None（校验失败/后端失败为 None）, 'status':
        'completed'|'failed'|'stopped'|'validation_failed', 'report_path': str|None,
        'exit_code': 0|1|2（与 CLI 三态同口径；stopped=1 未完成口径）,
        'failure_levels': int, 'summary': 摘要行文本, 'error': 失败/中止原因
        （仅失败与 stopped 分支携带）}。
        预期失败路径不抛（返回失败 dict）；仅入参形状错（非 dict 场景/非法
        dwell_s/stop 非 dict）抛 ValueError——调用方编程错误早暴露。

    Raises:
        ValueError: scenario 非 dict / dwell_s 非非负有限秒 / stop 非 dict|None。
    """
    if not isinstance(scenario, dict):
        raise ValueError(
            f"scenario 必须为 dict（完整场景对象），实际 {type(scenario).__name__}: {scenario!r}"
        )
    if dwell_s is not None and not _is_finite_nonneg_seconds(dwell_s):
        raise ValueError(f"dwell_s 须为非负有限秒数，实际 {dwell_s!r}")
    if stop is not None and not isinstance(stop, dict):
        raise ValueError(
            f"stop 须为共享停容器 dict（{{'flag': bool}}）或 None，实际 "
            f"{type(stop).__name__}: {stop!r}"
        )

    def _failed(text: str, exc: BaseException | None) -> dict:
        execute_result = (
            state.get("execute_result")
            if isinstance(state.get("execute_result"), dict)
            else {}
        )
        result = {
            "run_dir": state.get("run_dir"),
            "status": "failed",
            "report_path": state.get("report_path"),
            "exit_code": EXIT_RUN_FAILED,
            "failure_levels": len(_failure_levels(execute_result)),
            "summary": f"run_scenario: {text}",
        }
        if exc is not None:
            result["error"] = f"{type(exc).__name__}: {exc}"
        return result

    # ---- ① 场景校验+规范化（validate→guard→normalize；未知键/红线拒绝 exit 2 口径） ----
    state: dict = {}
    try:
        prepared = _normalize_scenario_object(scenario)
    except LoadScenarioError as exc:
        return {
            "run_dir": None,
            "status": "validation_failed",
            "report_path": None,
            "exit_code": EXIT_VALIDATION_FAILED,
            "failure_levels": 0,
            "summary": f"run_scenario: 场景校验失败（校验失败，exit 2）: {exc}",
            "error": f"{type(exc).__name__}: {exc}",
        }
    if dwell_s is not None:  # 覆盖透传（两级回落 scenario>ctx>缺省最高层）
        prepared["dwell_s"] = float(dwell_s)

    # ---- ②③④ 共享执行管线（后端→时基→manage_run→附注；异常转失败 dict） ----
    try:
        run_record, completed = _execute_pipeline(
            prepared, state, backend=backend, runs_root=out_root, stop=stop
        )
    except EmergencyStopRequested as exc:
        # B24 C1：急停协作中止——发射侧静默已由传播路径完成（ladder/协议编排
        # 异常路径+manage_run 收尾铁律），此处归一 stopped（exit 1 未完成口径）。
        return _stopped_result(state, exc)
    except BackendError as exc:
        return _failed(_backend_error_text(exc), exc)
    except RunDirError as exc:
        return _failed(f"运行目录创建失败（运行失败，exit 1）: {exc}", exc)
    except Exception as exc:  # noqa: BLE001 - execute 阶段异常经 manage_run 停发射收尾后重抛
        return _failed(
            f"运行失败（exit 1）: run_dir={state.get('run_dir') or '<未建>'}"
            f" {type(exc).__name__}: {exc}",
            exc,
        )
    ledger_status, _ledger_warning = _ledger_status_for(
        prepared, run_record, completed, enabled=ledger
    )
    return {
        "run_dir": run_record.get("run_dir"),
        "status": "completed" if completed else "failed",
        "report_path": state.get("report_path"),
        "exit_code": EXIT_OK if completed else EXIT_RUN_FAILED,
        "backend": _result_json_field(run_record, "backend"),
        "clock_ref": _result_json_field(run_record, "clock_ref"),
        "failure_levels": len(
            _failure_levels(
                state.get("execute_result")
                if isinstance(state.get("execute_result"), dict)
                else {}
            )
        ),
        "summary": _summary(run_record, state, completed, ledger_status, prog="run_scenario"),
    }


def run_demo(argv: list | None = None) -> int:
    """CLI 总入口（R44）：场景→后端→步进→采集→报告→台账，退出码 0/1/2。

    输入:
        argv: 参数清单（None → sys.argv[1:]）——[场景路径 | '--demo'] 恰其一，
            可选 '--backend' 名 / '--dwell' 秒（CLI 覆盖 scenario['dwell_s']）/
            '--ledger' 台账 md 路径覆盖（缺省仓库根锚定 DEFAULT_LEDGER_PATH）/
            '--no-ledger'。

    输出:
        int 退出码：0=成功（manage_run 终态 done 且场景执行 status='completed'）；
        1=运行失败（后端打开失败/运行目录失败/execute 阶段任何异常（均已经
        manage_run 先停发射收尾）/场景执行未完成（判据触发/baseline_rejected））；
        2=校验失败（CLI 参数域/场景装载 LoadScenarioError）。

    错误:
        不抛（一切转退出码；argparse 用法错/--help 的 SystemExit 就地转码；
        KeyboardInterrupt 例外——manage_run 停发射收尾后原样放行信号）。
    """
    parser = _build_parser()
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:  # argparse 用法错（2）/--help（0）：转退出码不抛
        code = exc.code
        return EXIT_OK if code in (0, None) else int(code)

    # ---- ① 场景装载（'--demo' 内置样例；恰其一 + --dwell 域 → 校验失败 2） ----
    if bool(args.demo) == (args.scenario_path is not None):
        _err("须恰给其一：场景 YAML 路径 或 --demo（校验失败，exit 2）")
        return EXIT_VALIDATION_FAILED
    if args.dwell is not None and not _is_finite_nonneg_seconds(args.dwell):
        _err(f"--dwell 须为非负有限秒数（校验失败，exit 2），收到 {args.dwell!r}")
        return EXIT_VALIDATION_FAILED
    try:
        scenario = _demo_scenario() if args.demo else load_scenario(args.scenario_path)
    except LoadScenarioError as exc:
        _err(f"场景装载失败（校验失败，exit 2）: {exc}")
        return EXIT_VALIDATION_FAILED
    if args.dwell is not None:  # CLI 覆盖透传（两级回落 scenario>ctx>缺省最高层）
        scenario["dwell_s"] = float(args.dwell)

    # ---- ②③④ 共享执行管线（后端→时基→manage_run（执行+采集+报告）→收尾后附注/溯源） ----
    state: dict = {}
    try:
        run_record, completed = _execute_pipeline(
            scenario, state, backend=args.backend, runs_root=RUNS_ROOT
        )
    except BackendError as exc:
        _err(_backend_error_text(exc))
        return EXIT_RUN_FAILED
    except RunDirError as exc:
        _err(f"运行目录创建失败（运行失败，exit 1）: {exc}")
        return EXIT_RUN_FAILED
    except Exception as exc:  # noqa: BLE001 - execute 阶段异常经 manage_run 停发射收尾后重抛
        _err(
            f"运行失败（exit 1）: run_dir={state.get('run_dir') or '<未建>'}"
            f" {type(exc).__name__}: {exc}"
        )
        return EXIT_RUN_FAILED

    # ---- ⑥ 台账（--no-ledger 缺省启用；场景含 'ledger_entry' 才更新；失败仅警告） ----
    if args.no_ledger:
        ledger_status, ledger_warning = "skipped(--no-ledger)", None
    else:
        # 台账路径：'--ledger' 覆盖 > 仓库根锚定缺省（DEFAULT_LEDGER_PATH，
        # 与运行 cwd 无关——从 fn_work/任意目录跑都指向同一份清单）。
        ledger_status, ledger_warning = _ledger_status_for(
            scenario,
            run_record,
            completed,
            enabled=True,
            ledger_path=str(args.ledger) if args.ledger else None,
        )
    if ledger_warning:
        print(
            f"run_demo: 台账更新警告（不影响退出码）: {ledger_warning}",
            file=sys.stderr,
        )

    # ---- ⑦ 摘要行 stdout + 退出码 ----
    print(_summary(run_record, state, completed, ledger_status))
    return EXIT_OK if completed else EXIT_RUN_FAILED

def _apply_fixed_attenuation_baseline(backend, atten_db):
    """把整轮固定衰减作为基线下发一次并返回基线记录（R109；不做档位规划）。

    输入: backend+atten_db(0–50) / 输出: 基线记录 dict / 错误: 越界 ValueError。

    分形态口径（与 set_channel_attenuation 鸭子四形态同源判据）：
    - 程控衰减器形态（backend 有 set_attenuation）→ 物理下发一次
      set_attenuation(atten_db)（整轮开始即带基线衰减的信道），记录
      applied=True/applied_via='set_attenuation'；后续每次档位衰减请求仍会
      全量覆盖该值（set_attenuation 语义=全量实达，含基线的叠加请求）；
    - B210/sim/无后端形态 → 不独立驱动硬件：基线作为**记账叠加**进后续每次
      阶梯/距离衰减请求（请求值=档位值+基线，经 ctx['fixed_atten_db'] 由
      set_channel_attenuation 承载——tx_gain=基准−实达(含基线) 随叠加变化；
      sim 无物理衰减但事件如实带 fixed_atten_db 列），记录 applied=False/
      reason='overlay_only'；
    - atten_db=0（含缺省）→ 记录 applied=False/reason='zero_baseline'——零基线
      不触碰硬件，行为与无键完全一致（「缺省 0 不扰 sim 基线」验收）。

    值域 0–50 dB（等号通过）本函数把关（ValueError）：schema 是第一道
    （越界→校验错误 exit 2），此处第二道防线挡直调/未过 schema 的入参。
    """
    if (
        isinstance(atten_db, bool)
        or not isinstance(atten_db, (int, float))
        or not math.isfinite(float(atten_db))
    ):
        raise ValueError(
            f"atten_db 必须为 0–50 dB 的有限数值（bool/str/NaN/±inf 拒绝），"
            f"收到 {atten_db!r}"
        )
    value = float(atten_db)
    if not 0.0 <= value <= 50.0:
        raise ValueError(
            f"atten_db 超出固定衰减基线域 [0, 50] dB（等号通过），实际值 {value!r}"
        )
    record: dict = {"atten_db": value}
    if value == 0.0:
        record.update(applied=False, reason="zero_baseline")
        return record
    set_attenuation = getattr(backend, "set_attenuation", None) if backend is not None else None
    if callable(set_attenuation):
        set_attenuation(value)
        record.update(applied=True, applied_via="set_attenuation")
    else:
        record.update(applied=False, reason="overlay_only")
    return record
