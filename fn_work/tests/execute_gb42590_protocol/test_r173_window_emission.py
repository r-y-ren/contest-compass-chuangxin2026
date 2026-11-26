"""execute_gb42590_protocol 的 R173 window 发射接线用例（演进轮⑭ B97 波 C2，2026-11-25）。

本文件锁 execute_gb42590_protocol 这一处的接线（职责①）：读 emission_span（缺键＝
burst）→ window 下每档发射改走 start_level_emission（循环发射、每档新停旗）→ 判据
回调结束后停发射 → 传给阶梯的停留回调改为立即返回（tick 已在判据窗内）→ sim 惰性
后端的块数上限与预算泵出（判据回调在拉帧循环之后把本档预算拉完——任意块长下发射
样本数＝窗时长×fs）→ 发射前窗长复核（被拒时补 protocol_stop aborted）→ 白名单外
拒收 → 防御性收尾；另锁「不带新键与 emission_span: burst 的发射样本数与 send 次数逐位不变」
（事件序列自演进轮⑭ B99 起每档含基线多一条 judge_window，期望如实更新），以及 R190 场景
交付物可装载。

无硬件：发射后端一律是在途假件（发射线程内同步消费块迭代器，仿 B210 形态）或真
SimBackend 外包计数代理；DUT 帧流一律是脚本化对象——类串口流经 ctx['dut_serial_stream']
单例注入，两个串口驱动名被打成「一调即败」的哨兵（本机有串口设备在线，任何路径都
不得走到真驱动）。判据窗帧数取小值、帧节奏取快值，全程亚秒级；等待一律带超时；
用完的线程在断言前确认已结束。start_level_emission / _drain_queue / append_event
只挂转调真函数的探针（记停旗、句柄与实参），不改行为。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import pytest
import yaml

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    ProtocolError,
    _build_style_params,
    execute_gb42590_protocol,
)
from src.load_scenario.load_scenario import _ENVELOPE_KEYS, load_scenario
from src.load_scenario.validate_scenario_schema import validate_scenario_schema
from src.manage_backend_registry.register_backend import BackendError
from src.open_sim_backend.open_sim_backend import open_sim_backend
from src.synthesize_style.synthesize_style import synthesize_style
from src.tap_tx_window_blocks import tap_tx_window_blocks as tap_module

#: 监测采集参数（与 test_execute_gb42590_protocol.MONITOR_PARAMS 同值）。
_MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}
#: 串口链 KPI 帧周期（秒）——与装载校验的 _KPI_FRAME_PERIOD_S 同值（需求 R173 原文口径）。
_FRAME_PERIOD_S = 0.5
#: window 用例的判据窗帧数（4 帧 → 窗时长 2.0 秒）。
_MIN_SAMPLES = 4
#: 基线窗口帧数（run_baseline_check 帧数口径下限 10）。
_BASELINE_FRAMES = 10
#: 类串口流：每档发射起点之前已入队的旧帧数。
_OLD_FRAMES_PER_LEVEL = 3
#: 类串口流：首帧新鲜帧在本档发射起点之后多久到达（秒）。排空（_drain_queue
#: keep=0）以「一次 next() 的等待时长 ≥ _WINDOW_DRAIN_FRESH_WAIT_S（0.05）」判新鲜，
#: 而排空最早在钩子返回（发射起点后约 0.05 秒的启动宽限）之后开始——取 0.30 使
#: 等待约 0.25 秒，高出判别阈约 0.2 秒，钩子返回到排空之间的调度抖动吃不掉它。
_FIRST_FRESH_DELAY_S = 0.30
#: 类串口流：其后各帧新鲜帧的到达间隔（秒）。
_FRESH_PERIOD_S = 0.03
#: 假发射后端每块发送耗时（秒）：发送完成才记该块的发送时刻。
_BLOCK_SEND_S = 0.001
#: 窗内发射中断用例：送出多少块后中断（块节拍 1ms → 约 0.1 秒，晚于
#: start_level_emission 的启动即失败宽限 0.05 秒）。
_ABORT_AFTER_BLOCKS = 100
#: 轮询／闸门等待上限（秒）。
_WAIT_S = 5.0
#: 类串口流等帧的护栏上限（秒）——等待由到达时刻表界定，此处只是护栏。
_MAX_FRAME_WAIT_S = 1.0
#: 仓库内场景目录（锚定本测试文件，不依赖 pytest 的工作目录）。
_SCENARIOS_DIR = Path(__file__).resolve().parents[2] / "scenarios"
#: 发射线程名（start_repeating_tx._TX_THREAD_NAME 同值）。
_TX_THREAD_NAME = "repeating-tx"


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _now_ms() -> float:
    return time.monotonic() * 1000.0


def _frame(tag: str, seq: int, per_raw: float) -> dict:
    """esp32 口径判据帧（per_raw 直给——ratio 路聚合；tag 供用例辨帧的来路）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "link": "esp32",
        "seq": seq,
        "tag": tag,
        "per_raw": per_raw,
        "per_cum": per_raw,
        "retries": 0,
        "rssi_dbm": -55.0,
        "source": "esp32",
    }


def _scenario(**over) -> dict:
    """三档低电平场景（阶梯 −25/−20/−15；显式定长 4000 点的带限噪声，seed 固定）。"""
    scenario = {
        "style": "noise",
        "fs": 1e6,
        "victim_bw_hz": 1e3,
        "freq_mhz": 2420.0,
        "signal_power_db": -20.0,
        "seed": 7,
        "duration_s": 0.004,
        "ladder": {"start_db": -25.0, "step_db": 5.0, "max_steps": 3},
    }
    scenario.update(over)
    return scenario


def _window_scenario(min_samples: int, **over) -> dict:
    """window 场景：dwell_s 取窗时长 judge_min_samples × 0.5 秒（等号边界）。"""
    return _scenario(
        emission_span="window",
        judge_min_samples=min_samples,
        dwell_s=min_samples * _FRAME_PERIOD_S,
        **over,
    )


def _sim_events(n: int, jsr: float = -40.0) -> list[dict]:
    """sim 注入事件流（jsr_db 直给，每事件 10 样本，PER=0 不失效）。"""
    return [{"type": "power_step", "jsr_db": jsr, "ts": float(i)} for i in range(n)]


def _sim_ctx(run_dir, backend, scenario, n_events: int = 3, **extra) -> dict:
    ctx = {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": scenario,
        "dut": {"source": "sim", "samples_per_event": 10},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": _sim_events(n_events),
    }
    ctx.update(extra)
    return ctx


def _read_events(run_dir) -> list[dict]:
    """events.jsonl 逐行解析（事件是测量真值，坏行即测试失败）。"""
    path = os.path.join(str(run_dir), "events.jsonl")
    assert os.path.isfile(path), f"events.jsonl 未生成: {path}"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _synthesize_iq(scenario: dict) -> np.ndarray:
    """按协议同一构参路径重合成一遍，得到每档应当发射的那一块 IQ。"""
    _, params = _build_style_params(scenario)
    return synthesize_style(params)[0]


class _LogRecorder:
    """ctx['log'] 观察回调的替身（R136）：可调用，可按身份比较。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __call__(self, level, message, context=None) -> None:
        self.calls.append((level, message))


# ---------------------------------------------------------------------------
# 假发射后端
# ---------------------------------------------------------------------------
class _RecordingTxBackend:
    """计数／记参假发射后端：无 capabilities（tap 不装配）、read_samples 恒空读；
    start_tx 记下每次的块清单与关键字实参。with_stats=True 时带 last_tx_stats
    属性（R136 鸭子判据：有该属性即透传 ctx['log']）。"""

    def __init__(self, *, with_stats: bool = False) -> None:
        self.calls: list[tuple[list, dict]] = []  # 每次发射：(块清单, 关键字实参)
        self.log: list[str] = []  # 方法序（后端是否被触碰的总账）
        if with_stats:
            self.last_tx_stats = None

    def start_tx(self, iq_blocks, effects=None, **kwargs):
        self.calls.append((list(iq_blocks), dict(kwargs)))
        self.log.append("start_tx")

    def read_samples(self, max_blocks=1):
        self.log.append("read")
        return []

    def set_attenuation(self, db):
        self.log.append(f"set_attenuation:{db}")

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append(f"set_tx_gain:{gain}")
        return {"status": "stopped"}


class _InFlightTxBackend:
    """在途假发射后端（B210 同步形态）：发射线程内同步消费块迭代器，每块睡
    block_s 模拟发送耗时、发送完成才记发送时刻；停旗置位后块迭代器不再产出，
    start_tx 随即返回，返回时刻记为该档的发射终点 end_ms。start_calls／levels
    （每档一条：发射起点、各块发送时刻、发射终点、关键字实参、ended 旗）供断言。

    - backlog_frames 在位：每次 set_attenuation（阶梯每档「下发」）即向帧流播种
      该数目的旧帧——入队发生在本档发射起点之前；
    - abort_after：送出该数块后置 aborted 旗并上抛 abort_error（窗内发射中断）；
    - fail_on_entry：start_tx 一进就抛 abort_error（发射线程启动即失败）；
    - with_stats：带 last_tx_stats 属性（协议侧经薄代理带上 log 关键字）。
    """

    def __init__(
        self,
        *,
        block_s: float = _BLOCK_SEND_S,
        stream=None,
        backlog_frames: int | None = None,
        abort_after: int | None = None,
        abort_error: BaseException | None = None,
        fail_on_entry: bool = False,
        with_stats: bool = False,
    ) -> None:
        self.block_s = block_s
        self.stream = stream
        self.backlog_frames = backlog_frames
        self.abort_after = abort_after
        self.abort_error = abort_error
        self.fail_on_entry = fail_on_entry
        self.log: list[str] = []
        self.levels: list[dict] = []  # 每档一条（发射线程内首行追加）
        self.start_calls = 0
        self.aborted = threading.Event()  # 窗内发射中断已发生
        if with_stats:
            self.last_tx_stats = None

    def current_level_epoch(self):
        """最新一档的 (发射起点 monotonic 秒, 档序)；尚无档发射返回 None。"""
        if not self.levels:
            return None
        level = self.levels[-1]
        return level["start_s"], level["index"]

    def start_tx(self, iq_blocks, effects=None, **kwargs):
        self.start_calls += 1
        level = {
            "index": len(self.levels),
            "start_s": time.monotonic(),
            "send_ms": [],  # 各块发送时刻（发送完成即记）
            "end_ms": None,  # 发射终点：start_tx 返回时刻（停旗置位后块迭代器耗尽）
            "kwargs": dict(kwargs),
            "ended": threading.Event(),
        }
        self.levels.append(level)
        try:
            if self.fail_on_entry:
                raise self.abort_error
            for _block in iq_blocks:
                time.sleep(self.block_s)
                level["send_ms"].append(_now_ms())
                if self.abort_after is not None and len(level["send_ms"]) >= self.abort_after:
                    self.aborted.set()
                    raise self.abort_error
        finally:
            level["end_ms"] = _now_ms()
            level["ended"].set()

    def read_samples(self, max_blocks=1):
        return []

    def set_attenuation(self, db):
        self.log.append(f"set_attenuation:{db}")
        if self.stream is not None and self.backlog_frames:
            self.stream.seed_backlog(self.backlog_frames)

    def stop_tx(self):
        self.log.append("stop_tx")
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        self.log.append(f"set_tx_gain:{gain}")
        return {"status": "stopped"}


class _CountingTxProxy:
    """真 SimBackend 的外包计数代理：start_tx 把交给后端的发射迭代器再包一层，
    逐档统计从发射迭代器里取走多少块（SimBackend 惰性——块数即窗内监测 tick 实际
    拉走的发射样本块数）；其余属性透传（capabilities 仍是 kind=sim）。"""

    def __init__(self, target) -> None:
        self._target = target
        self.start_calls = 0
        self.taken: list[dict] = []  # 每档一条：{"n": 取走块数, "blocks": 取走的块}

    def __getattr__(self, name):
        return getattr(self._target, name)

    def start_tx(self, iq_blocks, effects=None, **kwargs):
        self.start_calls += 1
        taken = {"n": 0, "blocks": []}
        self.taken.append(taken)

        def _counting(blocks):
            for block in blocks:
                taken["n"] += 1
                taken["blocks"].append(block)
                yield block

        return self._target.start_tx(_counting(iq_blocks), effects, **kwargs)


# ---------------------------------------------------------------------------
# 脚本化 DUT 帧流
# ---------------------------------------------------------------------------
class _SerialLikeStream:
    """类串口 DUT 帧流（per_tick_idle=True，仿串口源「本 tick 无帧」的空等语义）。

    即刻可取的帧走就绪队列（基线帧；每档下发时经 seed_backlog 入队的旧帧——入队
    时刻早于该档发射起点）；其余是新鲜帧，按到达时刻才可取：本档发射起点之后
    first_fresh_delay_s 到第一帧，其后每 fresh_period_s 一帧。每次取帧记一条
    pull_log：(tag, seq, 取帧时刻 ms)；播种记一条 seed_log：(seq, 入队时刻 ms)。
    """

    per_tick_idle = True

    def __init__(
        self,
        baseline_frames,
        *,
        first_fresh_delay_s: float,
        fresh_period_s: float,
    ) -> None:
        self._ready = deque(baseline_frames)
        self.first_fresh_delay_s = first_fresh_delay_s
        self.fresh_period_s = fresh_period_s
        self.level_epoch = None  # Callable → (本档发射起点 s, 档序) | None
        self.pull_log: list[tuple[str, int, float]] = []
        self.seed_log: list[tuple[int, float]] = []
        self.next_calls = 0
        self._seq = len(self._ready)
        self._fresh_level = None
        self._fresh_index = 0

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def seed_backlog(self, count: int) -> None:
        """入队 count 帧旧帧（毒帧：per_raw=0.5——只要进了判据窗必判失效）。"""
        for _ in range(count):
            frame = _frame("old", self._next_seq(), 0.5)
            self._ready.append(frame)
            self.seed_log.append((frame["seq"], _now_ms()))

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.next_calls += 1
        if self._ready:
            frame = self._ready.popleft()
            self.pull_log.append((frame["tag"], frame["seq"], _now_ms()))
            return frame
        epoch = self.level_epoch() if self.level_epoch is not None else None
        if epoch is None:
            raise StopIteration  # 尚无档发射起点：无新鲜帧可交
        level_start_s, level_no = epoch
        if level_no != self._fresh_level:
            self._fresh_level, self._fresh_index = level_no, 0
        arrival_s = (
            level_start_s + self.first_fresh_delay_s + self._fresh_index * self.fresh_period_s
        )
        self._fresh_index += 1
        remaining = arrival_s - time.monotonic()
        if remaining > 0:
            time.sleep(min(remaining, _MAX_FRAME_WAIT_S))  # 等到到达时刻才可取
        frame = _frame("fresh", self._next_seq(), 0.0)
        self.pull_log.append(("fresh", frame["seq"], _now_ms()))
        return frame


class _GatedFramesStream:
    """闸门帧流：闸门（发射后端的中断旗）置位之后才交帧——判据窗在发射中断之后
    才凑齐，中断必先于停发射被观测到（不靠墙钟赛跑）。per_tick_idle=True。"""

    per_tick_idle = True

    def __init__(self, frames, gate: threading.Event) -> None:
        self._frames = list(frames)
        self.gate = gate
        self.pulled = 0

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        if not self.gate.wait(timeout=_WAIT_S):
            raise AssertionError("发射后端未在限定时间内中断（闸门未开）")
        self.pulled += 1
        return self._frames.pop(0)


class _CountingStream:
    """只计数的帧流（「一帧未被拉」的见证）。per_tick_idle=True。"""

    per_tick_idle = True

    def __init__(self) -> None:
        self.pulled = 0

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.pulled += 1
        return _frame("sim", self.pulled, 0.0)


# ---------------------------------------------------------------------------
# 探针与夹具
# ---------------------------------------------------------------------------
@pytest.fixture
def no_serial_driver(monkeypatch):
    """串口驱动禁手令：协议模块与采集模块名字空间里的 drive_esp32_link /
    drive_nrf24_link 换成「一调即败」的哨兵——类串口流一律经 ctx['dut_serial_stream']
    单例注入，任何路径都不该走到真驱动（本机串口设备在线）。"""
    import src.record_run_streams.record_run_streams as streams_module

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口：真串口驱动被调用")

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "drive_esp32_link", _forbidden)
        monkeypatch.setattr(module, "drive_nrf24_link", _forbidden)


def _spy_start_level(monkeypatch, tick_counter=None) -> list[dict]:
    """在协议模块的 start_level_emission 名字上挂探针（转调真函数）——每次调用记
    模式、交给它的后端、停旗、watchdog_limits／max_blocks 实参与返回句柄（真函数
    上抛时句柄留 None）。给了 tick_counter 则另记调用那一刻的累计 tick 次数——
    钩子在每档发射起点被调，相邻两次快照之差即该档判据窗内的 tick 次数。"""
    calls: list[dict] = []
    real = protocol_module.start_level_emission

    def _spy(
        mode,
        backend,
        iq,
        stop_event,
        watchdog_limits=None,
        max_blocks=None,
        *,
        watchdog_on_trip=None,
        watchdog_run_budget=None,
    ):
        record = {
            "mode": mode,
            "backend": backend,
            "stop_event": stop_event,
            "watchdog_limits": watchdog_limits,
            "max_blocks": max_blocks,
            "ticks": tick_counter["ticks"] if tick_counter is not None else None,
            "handle": None,
        }
        calls.append(record)
        handle, tx_start_ts = real(
            mode,
            backend,
            iq,
            stop_event,
            watchdog_limits=watchdog_limits,
            max_blocks=max_blocks,
            watchdog_on_trip=watchdog_on_trip,
            watchdog_run_budget=watchdog_run_budget,
        )
        record["handle"] = handle
        return handle, tx_start_ts

    monkeypatch.setattr(protocol_module, "start_level_emission", _spy)
    return calls


def _spy_tap_ticks(monkeypatch) -> dict:
    """在协议模块的 tap_tx_window_blocks 名字上挂探针（转调真函数）——把装配结果的
    dwell_cb 再包一层计数，返回 {"ticks": 累计 tick 次数}：判据窗内每一轮 tick
    （拉帧循环里的与预算泵出的）都经它。"""
    counter = {"ticks": 0}
    real = protocol_module.tap_tx_window_blocks

    def _spy(ctx):
        kit = real(ctx)
        if kit is None:
            return kit
        inner = kit["dwell_cb"]

        def dwell_cb(dwell_s):
            counter["ticks"] += 1
            return inner(dwell_s)

        kit["dwell_cb"] = dwell_cb
        return kit

    monkeypatch.setattr(protocol_module, "tap_tx_window_blocks", _spy)
    return counter


def _spy_failure_state(monkeypatch) -> list[dict]:
    """在协议模块的 _make_failure_cb 名字上挂探针（转调真函数）——记下传进去的
    判据状态 dict（协议一次运行只建一个）。"""
    states: list[dict] = []
    real = protocol_module._make_failure_cb

    def _spy(state):
        states.append(state)
        return real(state)

    monkeypatch.setattr(protocol_module, "_make_failure_cb", _spy)
    return states


def _spy_drain(monkeypatch) -> list[tuple]:
    """在协议模块的 _drain_queue 名字上挂探针（转调真函数）——记每次的 keep 与返回。"""
    calls: list[tuple] = []
    real = protocol_module._drain_queue

    def _spy(stream, keep=protocol_module._DRAIN_KEEP_FRAMES):
        kept = real(stream, keep=keep)
        calls.append((keep, kept))
        return kept

    monkeypatch.setattr(protocol_module, "_drain_queue", _spy)
    return calls


def _spy_aborted_stop(monkeypatch, snapshot) -> list:
    """在协议模块的 append_event 上挂探针（转调真函数）——落 protocol_stop(aborted)
    的那一刻取一次现场（snapshot() 的返回）。"""
    snapshots: list = []
    real = protocol_module.append_event

    def _spy(run_dir, event):
        if event.get("type") == "protocol_stop" and event.get("status") == "aborted":
            snapshots.append(snapshot())
        return real(run_dir, event)

    monkeypatch.setattr(protocol_module, "append_event", _spy)
    return snapshots


def _inject_sim_stream(monkeypatch, stream) -> None:
    """判据路 DUT 源换成脚本化帧流：只换协议模块名字空间里的
    simulate_link_degradation（_open_dut_source 消费）——基线窗走采集模块自己的
    引用，仍是真模拟器。"""
    monkeypatch.setattr(
        protocol_module, "simulate_link_degradation", lambda events, **kwargs: stream
    )


def _tx_threads_alive() -> list[str]:
    return [
        thread.name
        for thread in threading.enumerate()
        if thread.name == _TX_THREAD_NAME and thread.is_alive()
    ]


# ---------------------------------------------------------------------------
# ① window：每档发射区间覆盖该档判据窗；每档新停旗；旧帧不进窗
# ---------------------------------------------------------------------------
def test_window_each_level_emission_covers_judge_window(tmp_path, monkeypatch, no_serial_driver):
    min_samples = _MIN_SAMPLES
    log_rec = _LogRecorder()
    # 演进轮⑭ B101（R181，2026-11-25 如实改写）：本例标称 esp32 真实串口形态（见下方
    # dut 注释），真实串口源在基线前先等链路连通——它消费首帧带新发包（sent_delta>0）的
    # KPI 帧。脚本最前面多给一帧连通头帧供它消费；基线采集（经协议的借用视图，取帧透传）
    # 取到的仍是原来那 10 帧基线帧，其后各档的旧帧／新鲜帧脚本与排空路径零变。
    # 演进轮⑭ B105（R182，2026-11-26 如实改写）：流首帧不作连通帧、只定计数基线——等连通
    # 要消费两帧。脚本最前面再补一帧带新发包的帧（B101 补的那帧随之成为只定基线的流首帧）；
    # 原基线帧、各档旧帧／新鲜帧脚本与断言逐字不动。
    link_frames = [_frame("link", 0, 0.0), _frame("link", -1, 0.0)]
    for link_frame in link_frames:
        link_frame["sent_delta"] = 10  # 带新发包——连通帧；缺该键的帧不算连通
    stream = _SerialLikeStream(
        link_frames
        + [_frame("baseline", seq, 0.0) for seq in range(_BASELINE_FRAMES)],
        first_fresh_delay_s=_FIRST_FRESH_DELAY_S,
        fresh_period_s=_FRESH_PERIOD_S,
    )
    backend = _InFlightTxBackend(
        stream=stream, backlog_frames=_OLD_FRAMES_PER_LEVEL, with_stats=True
    )
    stream.level_epoch = backend.current_level_epoch
    starts = _spy_start_level(monkeypatch)
    drains = _spy_drain(monkeypatch)
    sink: list[dict] = []  # 判据窗落账行（ctx['judge_kpi_sink'] 镜像）
    ctx = {
        "run_dir": str(tmp_path),
        "backend": backend,
        "scenario": _window_scenario(min_samples),
        # 类串口源：标称 esp32 真串口形态（serial_config 在位、source 缺省 'serial'）
        # → 判据回调窗前排空到当下；帧流经 ctx 单例注入，不开串口。
        "dut": {"source": "esp32", "serial_config": {"port": "/dev/null-r173-never-opened"}},
        "dut_serial_stream": (stream, "esp32"),
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "log": log_rec,
        "judge_kpi_sink": sink,
    }

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed", result["note"]
    assert result["failure_levels"] == [] and result["stopped_at"] is None
    levels = backend.levels
    n_levels = result["steps_executed"]
    assert n_levels == 3 and len(levels) == n_levels

    # 每档判据窗首末帧的拉取时刻：新鲜帧按档分组（每档恰 judge_min_samples 帧）。
    fresh = [(seq, ts) for tag, seq, ts in stream.pull_log if tag == "fresh"]
    assert len(fresh) == min_samples * n_levels
    windows = [fresh[i * min_samples : (i + 1) * min_samples] for i in range(n_levels)]

    # 每档的发射区间覆盖该档判据窗首末帧的拉取时刻。起点＝首块发送时刻；终点＝
    # 发射终点（停旗置位后 start_tx 返回——停旗由窗末帧拉取触发，终点按因果不早于
    # 它）。末块发送落在窗尾：不早于倒数第二帧的拉取时刻（其前一帧，早 30ms），
    # 也不晚于发射终点。不直接拿「末块发送时刻」对窗末帧：发射线程恰在「记完一块、
    # 还没取下一块」处被 GIL 切走时它会早几微秒，而发射终点没有这个缝。
    for index, (level, window) in enumerate(zip(levels, windows)):
        assert level["send_ms"], f"第 {index} 档一块都没发出"
        assert level["send_ms"][0] <= window[0][1], (
            f"第 {index} 档首块发送 {level['send_ms'][0]:.3f}ms 晚于窗首帧拉取 "
            f"{window[0][1]:.3f}ms"
        )
        assert level["end_ms"] >= window[-1][1], (
            f"第 {index} 档发射终点 {level['end_ms']:.3f}ms 早于窗末帧拉取 "
            f"{window[-1][1]:.3f}ms"
        )
        assert window[-2][1] <= level["send_ms"][-1] <= level["end_ms"], (
            f"第 {index} 档末块发送 {level['send_ms'][-1]:.3f}ms 不在窗尾"
            f"（倒数第二帧拉取 {window[-2][1]:.3f}ms，窗末帧拉取 {window[-1][1]:.3f}ms）"
        )
        assert level["ended"].is_set()  # 该档发射线程已收尾

    # 每档用的是新的停旗：三次 start_level_emission 三个互不相同的 Event，收尾时
    # 都已置位、线程都已结束；复用已置位的旧旗会让后续档一块都发不出（上一段已证
    # 每档都有块发出）。window 档同样带上 R136 的 log 观察回调（经薄代理）。
    assert [call["mode"] for call in starts] == ["window"] * n_levels
    flags = [call["stop_event"] for call in starts]
    assert len({id(flag) for flag in flags}) == n_levels
    assert all(flag.is_set() for flag in flags)
    assert all(not call["handle"]["thread"].is_alive() for call in starts)
    assert _tx_threads_alive() == []
    assert all(level["kwargs"] == {"log": log_rec} for level in levels)

    # 旧帧一帧都不在任一判据窗里：
    # ① 毒帧（per_raw=0.5）只要进窗——4 帧里 1 帧 0.5 即 PER 0.125 ≥ 阈 0.10——必判
    #    失效；实际走完三档未失效；
    # ② 判据窗落账行恰 judge_min_samples×档数、PER 全 0；
    # ③ 窗前排空一律 keep=0，排空交还判据窗的帧全是新鲜帧；
    # ④ 每档 3 帧旧帧各被取走恰一次（排空丢弃），入队早于该档发射起点、取走早于
    #    该档首帧新鲜帧。
    assert len(sink) == min_samples * n_levels
    assert all(row["per"] == 0.0 for row in sink)
    assert len(drains) == n_levels
    assert all(keep == 0 for keep, _ in drains)
    assert all(
        frame["tag"] == "fresh" for _, kept in drains for frame in kept
    )
    old = [(seq, ts) for tag, seq, ts in stream.pull_log if tag == "old"]
    assert len(old) == _OLD_FRAMES_PER_LEVEL * n_levels
    seeded = dict(stream.seed_log)
    for index in range(n_levels):
        level_old = old[index * _OLD_FRAMES_PER_LEVEL : (index + 1) * _OLD_FRAMES_PER_LEVEL]
        start_ms = levels[index]["start_s"] * 1000.0
        assert all(seeded[seq] < start_ms for seq, _ in level_old)  # 入队早于本档发射起点
        assert all(start_ms < ts < windows[index][0][1] for _, ts in level_old)
    types = [event["type"] for event in _read_events(tmp_path)]
    assert types.count("power_step") == n_levels and types[-1] == "protocol_stop"


# ---------------------------------------------------------------------------
# ② burst 与缺省：每档 start_tx 恰一次、实参 [iq]、关键字实参沿旧、不起线程
# ---------------------------------------------------------------------------
class _ThreadProbe(threading.Thread):
    """threading.Thread 探针子类：每次构造记线程名（isinstance 语义不变）。"""

    created: list[str | None] = []

    def __init__(self, *args, **kwargs) -> None:
        type(self).created.append(kwargs.get("name"))
        super().__init__(*args, **kwargs)


def test_burst_and_default_send_counts_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(threading, "Thread", _ThreadProbe)
    _ThreadProbe.created = []
    # 演进轮⑭ B99（R174、R176）如实更新：基线一条 judge_window 紧随 baseline、每档一条
    # 落在该档 power_step 之后（判据回调在 dwell 之后被阶梯征询）。
    ladder_types = [
        "protocol_start",
        "baseline",
        "judge_window",
        "attenuation",
        "power_step",
        "judge_window",
        "attenuation",
        "power_step",
        "judge_window",
        "attenuation",
        "power_step",
        "judge_window",
        "ladder_stop",
        "protocol_stop",
    ]

    # （场景发射跨度, 后端是否带 last_tx_stats, 期望的 start_tx 关键字实参）
    # ——ctx['log'] 四种情形都在位：只有「后端带 last_tx_stats」才透传（R136 鸭子
    # 判据）；sim/replay 形态（无该属性）恒零关键字。
    cases = [
        ("缺新键", {}, False, {}),
        ("缺新键·后端带 last_tx_stats", {}, True, "log"),
        ("emission_span: burst", {"emission_span": "burst"}, False, {}),
        ("emission_span: burst·后端带 last_tx_stats", {"emission_span": "burst"}, True, "log"),
    ]
    for index, (label, span, with_stats, expect) in enumerate(cases):
        run_dir = tmp_path / f"case{index}"
        run_dir.mkdir()
        # dwell 2ms：burst 路径阶梯仍按 dwell 真睡（逐位不变的可观察面之一），取
        # 既有用例同款的小正值提速（波形长度由显式 duration_s 定，与 dwell 无关）。
        scenario = _scenario(dwell_s=0.002, **span)
        expected_iq = _synthesize_iq(scenario)
        log_rec = _LogRecorder()
        backend = _RecordingTxBackend(with_stats=with_stats)
        _ThreadProbe.created = []

        result = execute_gb42590_protocol(
            _sim_ctx(run_dir, backend, scenario, log=log_rec)
        )

        assert result["status"] == "completed", (label, result["note"])
        assert result["steps_executed"] == 3, label
        # 每档后端 start_tx 恰被调一次：实参是 [iq]（同一块合成波形），关键字实参沿旧。
        assert len(backend.calls) == 3, (label, len(backend.calls))
        for blocks, kwargs in backend.calls:
            assert len(blocks) == 1, (label, len(blocks))
            assert isinstance(blocks[0], np.ndarray), label
            assert np.array_equal(blocks[0], expected_iq), label  # 同一块合成波形逐档重发
            assert kwargs == ({expect: log_rec} if expect else {}), (label, kwargs)
        # 没有创建后台发射线程（threading.Thread 探针零构造）。
        assert _ThreadProbe.created == [], (label, _ThreadProbe.created)
        assert [event["type"] for event in _read_events(run_dir)] == ladder_types, label


# ---------------------------------------------------------------------------
# ③ 发射前窗长复核：--dwell 式覆盖把 dwell 压短 → 进阶梯前拒、零发射、补终止事件
# ---------------------------------------------------------------------------
def test_runtime_window_guard_rejects_before_emission(tmp_path):
    backend = _RecordingTxBackend()
    scenario = _scenario(emission_span="window", dwell_s=0.1, judge_min_samples=10)

    with pytest.raises(ValueError) as excinfo:
        execute_gb42590_protocol(_sim_ctx(tmp_path, backend, scenario))

    message = str(excinfo.value)
    assert "dwell_shorter_than_window" in message
    assert "5.0" in message and "10" in message and "0.1" in message  # 窗时长、帧数、实际值
    assert backend.calls == []  # 后端 start_tx 零调用
    # B97 波 C2 裁决③：复核在调用阶梯的 try 内被拒 → 尽力补 protocol_stop(aborted)——
    # 事件里有且恰一条 protocol_stop，status=aborted、error 文本含标记，且是末行。
    events = _read_events(tmp_path)
    stops = [event for event in events if event["type"] == "protocol_stop"]
    assert len(stops) == 1 and stops[0]["status"] == "aborted"
    assert "dwell_shorter_than_window" in stops[0]["error"]
    assert events[-1] is stops[0]
    assert "power_step" not in [event["type"] for event in events]


# ---------------------------------------------------------------------------
# ④ emission_span 白名单外 → ProtocolError（发射前，不触碰后端）
# ---------------------------------------------------------------------------
def test_invalid_emission_span_rejected(tmp_path):
    backend = _RecordingTxBackend()
    scenario = _scenario(emission_span="quantum")

    with pytest.raises(ProtocolError) as excinfo:
        execute_gb42590_protocol(_sim_ctx(tmp_path, backend, scenario))

    message = str(excinfo.value)
    assert "emission_span" in message and "quantum" in message
    assert backend.calls == [] and backend.log == []  # 零发射，且后端一次都没被触碰
    # 与函数既有的形状错口径一致：此刻尚未合成、未落事件。
    assert not os.path.isfile(os.path.join(str(tmp_path), "events.jsonl"))


# ---------------------------------------------------------------------------
# ⑤ 窗内发射中断：先停发射（线程已结束、停旗已置）再上抛，补 protocol_stop(aborted)
# ---------------------------------------------------------------------------
def test_window_tx_abort_stops_emission_then_raises(tmp_path, monkeypatch):
    backend = _InFlightTxBackend(
        abort_after=_ABORT_AFTER_BLOCKS,
        abort_error=RuntimeError("boom: tx stream died mid-window"),
    )
    stream = _GatedFramesStream(
        [_frame("sim", seq, 0.0) for seq in range(_MIN_SAMPLES)], gate=backend.aborted
    )
    _inject_sim_stream(monkeypatch, stream)
    starts = _spy_start_level(monkeypatch)
    snapshots = _spy_aborted_stop(
        monkeypatch,
        lambda: (starts[-1]["handle"]["thread"].is_alive(), starts[-1]["stop_event"].is_set()),
    )

    with pytest.raises(BackendError) as excinfo:
        execute_gb42590_protocol(_sim_ctx(tmp_path, backend, _window_scenario(_MIN_SAMPLES)))

    assert excinfo.value.reason == "tx_aborted_in_window"
    stops = [event for event in _read_events(tmp_path) if event["type"] == "protocol_stop"]
    assert [stop["status"] for stop in stops] == ["aborted"]
    assert "tx_aborted_in_window" in stops[0]["error"]
    # 抛出之前：补 protocol_stop(aborted) 那一刻发射线程已结束、停旗已置。
    assert backend.aborted.is_set()
    assert snapshots == [(False, True)]
    assert stream.pulled == _MIN_SAMPLES  # 判据窗在发射中断之后才凑齐（闸门帧流）
    assert len(starts) == 1 and starts[0]["mode"] == "window"
    assert _tx_threads_alive() == []


# ---------------------------------------------------------------------------
# ⑥ 发射线程启动即失败：判据窗一帧未拉，protocol_stop(aborted) 在盘
# ---------------------------------------------------------------------------
def test_window_start_failure_pulls_no_frames(tmp_path, monkeypatch):
    backend = _InFlightTxBackend(
        fail_on_entry=True, abort_error=RuntimeError("boom: stream start() failed")
    )
    stream = _CountingStream()
    _inject_sim_stream(monkeypatch, stream)
    starts = _spy_start_level(monkeypatch)

    with pytest.raises(BackendError) as excinfo:
        execute_gb42590_protocol(_sim_ctx(tmp_path, backend, _window_scenario(_MIN_SAMPLES)))

    assert excinfo.value.reason == "tx_thread_start_failed"
    stops = [event for event in _read_events(tmp_path) if event["type"] == "protocol_stop"]
    assert [stop["status"] for stop in stops] == ["aborted"]  # 在盘
    assert "tx_thread_start_failed" in stops[0]["error"]
    assert stream.pulled == 0  # DUT 流一帧未被拉（判据回调没进窗）
    assert len(starts) == 1 and starts[0]["handle"] is None  # 钩子未返回句柄
    assert starts[0]["stop_event"].is_set()  # 启动失败路径已置停旗
    assert len(backend.levels) == 1 and backend.levels[0]["ended"].is_set()
    assert backend.levels[0]["send_ms"] == []  # 一块都没发出
    assert _tx_threads_alive() == []


# ---------------------------------------------------------------------------
# ⑦ sim window：任意块长下每档从发射迭代器取走的块数恰等于块数上限（发射样本数＝
#    窗时长×fs）——长块在判据窗内即拉满；短块靠判据回调的预算泵出（B97 波 C2 裁决②）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "duration_s",
    [0.15, 0.012],
    ids=["long-block", "short-block"],
)
def test_sim_window_emits_window_duration_of_samples(tmp_path, monkeypatch, duration_s):
    min_samples = _MIN_SAMPLES
    fs_hz = 2.0e5
    blocks_per_tick = tap_module._DEFAULT_BLOCKS_PER_TICK  # tap 每 tick 拉取块数上限
    scenario = _window_scenario(min_samples, fs=fs_hz, duration_s=duration_s)
    backend = _CountingTxProxy(open_sim_backend({"freq_hz": 2.4e9, "sample_rate": fs_hz}))
    ticks = _spy_tap_ticks(monkeypatch)
    starts = _spy_start_level(monkeypatch, ticks)
    states = _spy_failure_state(monkeypatch)

    result = execute_gb42590_protocol(_sim_ctx(tmp_path, backend, scenario))

    assert result["status"] == "completed", result["note"]
    n_levels = result["steps_executed"]
    assert n_levels == 3 and len(backend.taken) == n_levels == len(starts)
    n_iq = len(backend.taken[0]["blocks"][0])
    assert _read_events(tmp_path)[0]["n_samples"] == n_iq
    assert n_iq == round(duration_s * fs_hz)
    max_blocks = math.ceil(min_samples * _FRAME_PERIOD_S * fs_hz / n_iq)
    assert min_samples * _FRAME_PERIOD_S * fs_hz / n_iq != max_blocks  # 上取整确有作用
    # 任意块长：每档取走的块数恰等于 max_blocks＝ceil(judge_min_samples × 0.5 × fs / len(iq))。
    assert [taken["n"] for taken in backend.taken] == [max_blocks] * n_levels
    assert all(
        len(block) == n_iq for taken in backend.taken for block in taken["blocks"]
    )
    # 每档 tick 次数＝把 max_blocks 块拉完所需的轮数（每轮至多一批）。长块：判据窗的
    # judge_min_samples 轮就拉满，泵出 0 轮；短块：判据窗只拉了每轮一批，余下的由预算
    # 泵出补足——泵出轮数明显多于 judge_min_samples，即证明是预算泵出在起作用。
    boundaries = [call["ticks"] for call in starts] + [ticks["ticks"]]
    ticks_per_level = [later - earlier for earlier, later in zip(boundaries, boundaries[1:])]
    expected_ticks = math.ceil(max_blocks / blocks_per_tick)
    assert ticks_per_level == [expected_ticks] * n_levels
    pump_ticks = expected_ticks - min_samples
    if max_blocks > blocks_per_tick * min_samples:
        assert pump_ticks == math.ceil(
            (max_blocks - blocks_per_tick * min_samples) / blocks_per_tick
        )
        assert pump_ticks > min_samples * 5  # 明显多于 judge_min_samples
    else:
        assert pump_ticks == 0
    # 预算与计数确经每档发射钩子挂进判据状态；计数代理逐档新建、包的是原后端。
    # 演进轮⑭ B100（R178）如实更新：window 模式每档上弦看门狗，交给 start_level_emission
    # 的上限自此是协议缺省 {level_s: 20, run_s: 240}（此前只接收不消费、恒 None）。
    assert len(states) == 1
    assert states[0]["emit_budget_blocks"] == max_blocks
    assert states[0]["emitted_blocks"]["n"] == max_blocks
    counters = [call["backend"].emitted for call in starts]
    assert len({id(counter) for counter in counters}) == n_levels  # 每档一个新计数器
    assert all(counter["n"] == max_blocks for counter in counters)
    assert all(
        call["mode"] == "window"
        and call["max_blocks"] == max_blocks
        and call["watchdog_limits"] == {"level_s": 20.0, "run_s": 240.0}
        for call in starts
    )
    assert all(
        call["backend"] is not backend  # 交给 start_level_emission 的是计数代理
        and call["backend"].capabilities()["kind"] == "sim"  # 其余属性透传原后端
        for call in starts
    )
    assert all(not call["handle"]["thread"].is_alive() for call in starts)
    assert backend.start_calls == n_levels


# ---------------------------------------------------------------------------
# ⑨ 场景交付物：R190 NRF24 同信道带限噪声 window 场景可装载
# ---------------------------------------------------------------------------
def test_nrf_window_scenario_loads():
    path = _SCENARIOS_DIR / "r190_nrf_cochannel_bln_window.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    scenario = load_scenario(str(path))

    # validate_scenario_schema 零错（信封键 bands/shielded_box/dut_scope 按装载同口径摘出）。
    assert validate_scenario_schema(
        {key: value for key, value in raw.items() if key not in _ENVELOPE_KEYS}
    ) == []
    assert scenario["emission_span"] == "window"
    assert scenario["dwell_s"] == 5.0
    # 相对模板 b91_optimized.yaml 只改三处：dwell_s、emission_span、record（其余原样）。
    template = yaml.safe_load(
        (_SCENARIOS_DIR / "b91_optimized.yaml").read_text(encoding="utf-8")
    )
    changed = {
        key
        for key in set(raw) | set(template)
        if raw.get(key) != template.get(key)
    }
    assert changed == {"dwell_s", "emission_span", "record"}
    assert scenario["record"] is True
    assert scenario["dut"] == template["dut"]
