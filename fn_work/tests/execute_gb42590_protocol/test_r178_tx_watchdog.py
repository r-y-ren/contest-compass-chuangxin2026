"""发射看门狗接入阶梯测法协议的用例（演进轮⑭ B100，R178；2026-11-25）。

前半（b1–b5）直调 start_level_emission／stop_level_emission：不设看门狗时句柄仍恰三键、
设了多 "watchdog" 键；三入参只给其一或上限非法→发射线程未起即 ValueError；不出帧的
窗口里单档看门狗到点置停旗、发射线程退出、撤弦信息如实；正常撤弦把实际发射时长计入
单轮累计账且只计一次；burst 照旧不校验、不使用看门狗入参。
后半（c1–c7）走完整的 execute_gb42590_protocol——R178 验收三条（窗凑不齐时注入短超时：
看门狗跳闸、事件在盘、协议 aborted；累计超时同理；正常场景不触发）与停不下来的上报、
非法上限覆盖早拒、burst 不看上限覆盖。

无硬件：发射后端一律是在途假件（发射线程内同步消费块迭代器，仿 B210 形态）、惰性假件
或真 SimBackend；判据帧流一律是脚本化对象——协议模块名字空间里的判据源（_open_dut_source）
与基线采集（record_run_streams）被打桩，两个串口驱动名打成「一调即败」的哨兵（本机有
串口设备在线，任何路径都不得走到真驱动）。计时用例一律短超时＋带截止时间的轮询，不依赖
精确计时；每条用例收尾前确认没有留下驻留的发射线程／定时器线程（threading.enumerate
前后对照）。假件写法参考同目录 test_r173_window_emission 与 test_r174_judge_window（只读
参考，不跨文件 import）。发射区间状态是 record_emission_span 的模块级单一状态：用例之间
经 autouse fixture 在锁内置回 None。
"""
from __future__ import annotations

import json
import os
import threading
import time

import numpy as np
import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol import start_level_emission as start_module
from src.execute_gb42590_protocol import stop_level_emission as stop_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    _make_failure_cb,
    execute_gb42590_protocol,
)
from src.execute_gb42590_protocol.start_level_emission import start_level_emission
from src.execute_gb42590_protocol.stop_level_emission import stop_level_emission
from src.manage_backend_registry.register_backend import BackendError
from src.open_sim_backend.open_sim_backend import open_sim_backend
from src.shared import record_emission_span as span_module
from src.shared.current_emission_span import current_emission_span

#: 在途假发射后端每块发送耗时（秒）。
_BLOCK_S = 0.02
#: 「停不下来」用例：在途假发射后端每块睡这么久（秒）——置旗后发射线程仍困在本块的
#: sleep 里，join 上限（用例内调成 0.3 秒）内必不结束。
_STUCK_BLOCK_S = 2.0
#: 轮询／等待上限（秒）。
_WAIT_S = 5.0
#: 用例收尾等驻留线程结束的上限（秒）。
_CLEANUP_WAIT_S = 10.0
#: 发射线程名与看门狗定时器线程名（start_repeating_tx／arm_level_watchdog 的线程名同值）。
_TX_THREAD_NAME = "repeating-tx"
_WATCHDOG_THREAD_NAME = "tx-watchdog-level"
#: 直调用例的 IQ 块（16 样本 complex64）。
_IQ = np.ones(16, dtype=np.complex64)
#: 协议级用例的判据窗帧数（取小值提速；等帧上限＝帧数 × 0.6 秒）。
_MIN_SAMPLES = 2
#: R178 验收一、验收四的判据窗帧数（缺省 10 帧 → 等帧上限 10 × 0.6 ＝ 6 秒）。
_MIN_SAMPLES_DEFAULT = 10
#: 串口链 KPI 帧周期（秒）——window 场景的 dwell_s 须不小于 judge_min_samples × 本值。
_FRAME_PERIOD_S = 0.5
#: 判据回调 window 分支的每帧等帧预算（秒，与协议常量 _WINDOW_FILL_WAIT_S_PER_FRAME 同值）。
_WAIT_BUDGET_S_PER_FRAME = 0.6
#: 基线窗口帧数（run_baseline_check 帧数口径下限 10）。
_BASELINE_FRAMES = 10
#: 阶梯档数（−25／−20／−15 三档）。
_LEVELS = 3
#: R178 验收三“正常六档场景不触发”的档数（−25／−20／−15／−10／−5／0 六档；批间门处置：
#: 此前 c3 用三档冒充六档）。
_LEVELS_FULL = 6
#: 缺省看门狗上限（秒）——R178 原文：单档 20 秒、单轮累计 240 秒。
_DEFAULT_LIMITS = {"level_s": 20.0, "run_s": 240.0}
#: 监测采集参数（与 test_r174_judge_window._MONITOR_PARAMS 同值）。
_MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}
#: kpi.csv 表头（record_run_streams 写出的 12 列）。
_KPI_HEADER = (
    "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,"
    "sent_delta,lost_delta,err_delta,exposed"
)


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _wait_until(predicate, what: str, timeout_s: float = _WAIT_S) -> None:
    """带截止时间的轮询：predicate 为真即返回，到顶仍假即断言失败（不长睡、不依赖
    精确计时）。"""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError(f"{timeout_s:g} 秒内未等到：{what}")
        time.sleep(0.005)


def _read_events(run_dir) -> list[dict]:
    """events.jsonl 逐行解析（事件是测量真值，坏行即测试失败）。"""
    path = os.path.join(str(run_dir), "events.jsonl")
    assert os.path.isfile(path), f"events.jsonl 未生成: {path}"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _link_sample(per_raw, seq: int, *, sent: int = 10, lost: int = 0) -> dict:
    """真串口链口径判据帧（per_raw 直给＋该帧增量原值）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": per_raw,
        "sent_delta": sent,
        "lost_delta": lost,
    }


def _noop_trip(scope, elapsed_s) -> None:
    """空触发回调。"""
    return None


# ---------------------------------------------------------------------------
# 夹具：发射区间状态复位、串口驱动禁手令、驻留线程对照
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


@pytest.fixture(autouse=True)
def no_serial_driver(monkeypatch):
    """串口驱动禁手令：协议模块与采集模块名字空间里的 drive_esp32_link /
    drive_nrf24_link 换成「一调即败」的哨兵——任何路径都不该走到真驱动（本机串口
    设备在线）。"""
    import src.record_run_streams.record_run_streams as streams_module

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口：真串口驱动被调用")

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "drive_esp32_link", _forbidden)
        monkeypatch.setattr(module, "drive_nrf24_link", _forbidden)


@pytest.fixture(autouse=True)
def _no_stray_threads():
    """threading.enumerate 前后对照：用例期间新起的线程（发射线程、看门狗定时器线程）
    在收尾时须全部结束——撤弦会立刻唤醒定时器线程，到点的定时器线程记完事件即退；
    带截止时间轮询到顶仍在即断言失败。"""
    before = set(threading.enumerate())
    yield
    deadline = time.monotonic() + _CLEANUP_WAIT_S
    stray = [thread for thread in threading.enumerate() if thread not in before]
    while stray and time.monotonic() < deadline:
        time.sleep(0.01)
        stray = [thread for thread in threading.enumerate() if thread not in before]
    assert [thread.name for thread in stray] == [], "用例留下驻留线程"


# ---------------------------------------------------------------------------
# 假发射后端
# ---------------------------------------------------------------------------
class _InFlightTxBackend:
    """在途假发射后端（B210 同步形态）：发射线程内同步消费块迭代器，每块睡 block_s
    模拟发送耗时；停旗置位后块迭代器不再产出，start_tx 随即返回，返回时刻记为该档
    的发射终点 end_s。levels（每档一条：发射起点 start_s、发射终点 end_s、ended 旗）
    与 start_calls 供断言。read_samples 恒空读、无 capabilities（协议侧不装配监测采集）。"""

    def __init__(self, *, block_s: float = _BLOCK_S) -> None:
        self.block_s = block_s
        self.levels: list[dict] = []  # 每档一条（发射线程内首行追加）
        self.start_calls = 0

    def start_tx(self, iq_blocks, effects=None, **kwargs):
        self.start_calls += 1
        level = {
            "start_s": time.monotonic(),
            "end_s": None,
            "blocks": 0,  # 实际送出的块数（“余量已用尽零块发射”的断言用）
            "ended": threading.Event(),
        }
        self.levels.append(level)
        try:
            for _block in iq_blocks:
                level["blocks"] += 1
                time.sleep(self.block_s)
        finally:
            level["end_s"] = time.monotonic()
            level["ended"].set()

    def read_samples(self, max_blocks=1):
        return []

    def set_attenuation(self, db):
        return None

    def stop_tx(self):
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        return {"status": "stopped"}


class _LazyTxBackend:
    """惰性假发射后端（burst 的 sim 形态）：start_tx 登记即返回、不消费块；无
    capabilities（协议侧不装配监测采集）。start_calls 记发射次数。"""

    def __init__(self) -> None:
        self.start_calls = 0

    def start_tx(self, iq_blocks, effects=None, **kwargs):
        self.start_calls += 1

    def read_samples(self, max_blocks=1):
        return []

    def set_attenuation(self, db):
        return None

    def stop_tx(self):
        return {"status": "stopped"}

    def set_tx_gain(self, gain):
        return {"status": "stopped"}


# ---------------------------------------------------------------------------
# 脚本化 DUT 帧流
# ---------------------------------------------------------------------------
class _FramesThenSilence:
    """脚本化 DUT 帧流：先交出 frames，此后每次 next 都 StopIteration（不出帧）。
    per_tick_idle=True（仿串口源「本 tick 无帧」的空等语义）——判据回调按等帧上限
    重试，而不是一遇 StopIteration 就出窗；窗凑不齐时发射只能靠看门狗收。"""

    per_tick_idle = True

    def __init__(self, frames) -> None:
        self._frames = list(frames)
        self.next_calls = 0

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.next_calls += 1
        if self._frames:
            return self._frames.pop(0)
        raise StopIteration


# ---------------------------------------------------------------------------
# 协议上下文与打桩（基线采集、判据源、发射钩子探针）
# ---------------------------------------------------------------------------
def _scenario(**over) -> dict:
    """三档低电平场景（显式定长 4000 点的带限噪声；dwell 2ms 提速——波形长度由显式
    duration_s 定，与 dwell 无关）。"""
    scenario = {
        "style": "noise",
        "fs": 1e6,
        "victim_bw_hz": 1e3,
        "freq_mhz": 2420.0,
        "signal_power_db": -20.0,
        "seed": 7,
        "duration_s": 0.004,
        "dwell_s": 0.002,
        "ladder": {"start_db": -25.0, "step_db": 5.0, "max_steps": _LEVELS},
    }
    scenario.update(over)
    return scenario


def _window_scenario(
    min_samples: int = _MIN_SAMPLES_DEFAULT, levels: int = _LEVELS
) -> dict:
    """window 场景：dwell_s 取窗时长 judge_min_samples × 0.5 秒（等号边界）。"""
    return _scenario(
        emission_span="window",
        judge_min_samples=min_samples,
        dwell_s=min_samples * _FRAME_PERIOD_S,
        ladder={"start_db": -25.0, "step_db": 5.0, "max_steps": levels},
    )


def _kpi_row(seq: int, per_raw, sent=None, lost=None) -> tuple:
    """kpi.csv 一行（nrf24 口径，_KPI_HEADER 各列的取值）：per_raw 数值在位 → per／
    judge_per 同值、带发包／丢包增量。"""
    return (1000.0 * seq, "nrf24", "nrf24", per_raw, per_raw, "", 0, "", sent, lost, "", "")


def _stub_baseline(monkeypatch, rows) -> None:
    """把协议模块里的 record_run_streams 换成「往 run_dir 写一份指定内容的 kpi.csv」
    （基线采集不打真采集）。"""

    def _record(ctx, **kwargs):
        path = os.path.join(ctx["run_dir"], "kpi.csv")
        with open(path, "w", newline="", encoding="utf-8") as handle:
            handle.write(_KPI_HEADER + "\n")
            handle.writelines(
                ",".join(str(cell) for cell in row) + "\n" for row in rows
            )

    monkeypatch.setattr(protocol_module, "record_run_streams", _record)


def _stub_judge_source(monkeypatch, stream) -> None:
    """把协议模块里的 _open_dut_source 换成返回（脚本化帧流, "nrf24"）。"""

    monkeypatch.setattr(
        protocol_module, "_open_dut_source", lambda ctx, scenario: (stream, "nrf24")
    )


def _passing_baseline_rows() -> list[tuple]:
    """放行的基线行（10 帧全可判、PER 为 0）。"""
    return [_kpi_row(seq, 0.0, 10, 0) for seq in range(_BASELINE_FRAMES)]


def _link_ctx(run_dir, **extra) -> dict:
    """真串口链（nrf24）判据路的协议上下文：DUT 源与基线采集都由上面的桩供给。"""
    ctx = {
        "run_dir": str(run_dir),
        "backend": _InFlightTxBackend(),
        "scenario": _window_scenario(),
        "dut": {"source": "nrf24"},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
    }
    ctx.update(extra)
    return ctx


def _sim_ctx(run_dir, backend, n_events: int = 3, **extra) -> dict:
    """sim 判据路的协议上下文（基线采集与判据源都走真模块）。"""
    ctx = {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": _scenario(),
        "dut": {"source": "sim", "samples_per_event": 10},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": [
            {"type": "power_step", "jsr_db": -40.0, "ts": float(index)}
            for index in range(n_events)
        ],
    }
    ctx.update(extra)
    return ctx


def _spy_start_level(monkeypatch) -> list[dict]:
    """在协议模块的 start_level_emission 名字上挂探针（转调真函数）——每次调用记模式、
    看门狗三实参，以及调用那一刻单轮累计账的读数（看它是否跨档累加）。"""
    calls: list[dict] = []
    real = protocol_module.start_level_emission

    def _spy(mode, backend, iq, stop_event, **kwargs):
        budget = kwargs.get("watchdog_run_budget")
        calls.append(
            {
                "mode": mode,
                "watchdog_limits": kwargs.get("watchdog_limits"),
                "watchdog_on_trip": kwargs.get("watchdog_on_trip"),
                "watchdog_run_budget": budget,
                "emitted_at_start": (
                    dict(budget) if isinstance(budget, dict) else None
                ),
            }
        )
        return real(mode, backend, iq, stop_event, **kwargs)

    monkeypatch.setattr(protocol_module, "start_level_emission", _spy)
    return calls


def _level_windows(events: list[dict]) -> list[dict]:
    """各档的 judge_window 事件（档信息非空的那几条，按落盘次序）。"""
    return [
        event
        for event in events
        if event["type"] == "judge_window" and event["level_index"] is not None
    ]


def _tx_threads() -> list[threading.Thread]:
    return [
        thread for thread in threading.enumerate() if thread.name == _TX_THREAD_NAME
    ]


# ===========================================================================
# 前半：发射起停（直调 start_level_emission／stop_level_emission）
# ===========================================================================
def test_r178_b1_window_handle_keys_with_and_without_watchdog():
    """b1) window 不设看门狗：句柄键集恰为三键；设了（上限、空回调、空账齐备）→句柄多
    "watchdog" 键、其四个成员可调用；两种情形下后端 start_tx 各恰被调一次。"""
    plain_backend = _InFlightTxBackend()
    handle, _ = start_level_emission("window", plain_backend, _IQ, threading.Event())
    try:
        assert set(handle) == {"thread", "state", "stop_event"}
    finally:
        stop_level_emission(handle)
    assert plain_backend.start_calls == 1

    backend = _InFlightTxBackend()
    trips: list[tuple] = []
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        threading.Event(),
        watchdog_limits={"level_s": 5, "run_s": 10},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget={"emitted_s": 0.0},
    )
    try:
        assert set(handle) == {"thread", "state", "stop_event", "watchdog"}
        watchdog = handle["watchdog"]
        assert all(
            callable(watchdog[key]) for key in ("cancel", "elapsed_s", "fired", "scope")
        )
        assert watchdog["fired"]() is False and watchdog["scope"]() is None
    finally:
        stop_level_emission(handle)
    assert backend.start_calls == 1
    assert trips == []


@pytest.mark.parametrize(
    "kwargs, named",
    [
        ({"watchdog_limits": {"level_s": 5, "run_s": 10}}, "on_trip"),
        ({"watchdog_on_trip": _noop_trip}, "limits"),
        ({"watchdog_run_budget": {"emitted_s": 0.0}}, "limits"),
        (
            {
                "watchdog_limits": {"level_s": 5},
                "watchdog_on_trip": _noop_trip,
                "watchdog_run_budget": {"emitted_s": 0.0},
            },
            "run_s",
        ),
        (
            {
                "watchdog_limits": {"level_s": 0, "run_s": 10},
                "watchdog_on_trip": _noop_trip,
                "watchdog_run_budget": {"emitted_s": 0.0},
            },
            "level_s",
        ),
    ],
    ids=[
        "only-limits",
        "only-on-trip",
        "only-run-budget",
        "limits-missing-run_s",
        "limits-level_s-zero",
    ],
)
def test_r178_b2_incomplete_or_bad_watchdog_args_rejected_before_thread(kwargs, named):
    """b2) 三入参只给其一、或上限非法（缺 run_s／level_s=0）→ValueError 点名参数；不起
    任何线程（threading.enumerate 前后相同）、backend.start_tx 零次调用、stop_event 未置。"""
    backend = _InFlightTxBackend()
    stop_event = threading.Event()
    threads_before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        start_level_emission("window", backend, _IQ, stop_event, **kwargs)

    assert named in str(excinfo.value)
    assert set(threading.enumerate()) == threads_before
    assert backend.start_calls == 0
    assert not stop_event.is_set()


def test_r178_b3_level_watchdog_trips_when_nothing_else_stops_emission():
    """b3) 不出帧的窗口里看门狗到点（直调两函数，以「无人置停旗」仿窗凑不齐）：在途
    假后端持续消费块迭代器直到停旗；limits {"level_s": 0.2, "run_s": 10}——约 0.2 秒后
    stop_event 被置、发射线程结束（后端记下该档 ended）；stop_level_emission 返回的
    watchdog 为 {fired: True, scope: "level", elapsed_s≈0.2}，回调实参为 ("level", 0.2)，
    单轮累计账不被 cancel 改动。"""
    backend = _InFlightTxBackend()
    stop_event = threading.Event()
    trips: list[tuple] = []
    run_budget = {"emitted_s": 0.0}
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        stop_event,
        watchdog_limits={"level_s": 0.2, "run_s": 10},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget=run_budget,
    )
    try:
        _wait_until(stop_event.is_set, "看门狗到点置停旗")
        _wait_until(lambda: backend.levels[0]["ended"].is_set(), "发射线程结束")
        _wait_until(lambda: len(trips) == 1, "触发回调")
    finally:
        stop_result = stop_level_emission(handle)  # 幂等：无论上面成败都先把本档收干净

    assert trips == [("level", 0.2)]
    assert stop_result["joined"] is True
    assert stop_result["watchdog"] == {
        "fired": True,
        "scope": "level",
        "elapsed_s": pytest.approx(0.2, abs=0.05),
    }
    assert run_budget == {"emitted_s": 0.0}  # 已触发：cancel 不改动单轮累计账
    assert backend.start_calls == 1
    level = backend.levels[0]
    assert level["end_s"] - level["start_s"] == pytest.approx(0.2, abs=0.1)


def test_r178_b4_normal_cancel_counts_level_into_run_budget_once():
    """b4) 正常撤弦：limits {"level_s": 30, "run_s": 240}，本档发射约 0.05 秒后
    stop_level_emission →watchdog 为 {fired: False, scope: None, elapsed_s≈0.05}；
    run_budget["emitted_s"]＝elapsed_s 加上“撤弦之后才停下”的收尾（置停旗后发完在途的
    一块，至多一块——批间门处置补齐）；再调一次返回同一份（副本）、run_budget 不重复
    累加；没上弦的句柄停发射结果键集恰为两键。"""
    backend = _InFlightTxBackend()
    trips: list[tuple] = []
    run_budget = {"emitted_s": 0.0}
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        threading.Event(),
        watchdog_limits={"level_s": 30, "run_s": 240},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget=run_budget,
    )
    _wait_until(lambda: handle["watchdog"]["elapsed_s"]() >= 0.05, "本档发射满 0.05 秒")
    first = stop_level_emission(handle)

    info = first["watchdog"]
    assert set(info) == {"fired", "scope", "elapsed_s"}
    assert info["fired"] is False and info["scope"] is None
    assert 0.05 <= info["elapsed_s"] < 0.5
    assert first["joined"] is True and trips == []
    # 累计账＝撤弦那一刻的时长＋收尾那一段（至多一块）；撤弦之后线程确已停下。
    assert info["elapsed_s"] <= run_budget["emitted_s"] <= info["elapsed_s"] + _BLOCK_S + 0.05

    # 幂等：再调一次返回同一份——是副本（改首调返回值不污染缓存），累计账不重复累加。
    accumulated = run_budget["emitted_s"]
    first["watchdog"]["fired"] = True
    second = stop_level_emission(handle)
    assert second["joined"] is True and second["tx_stop_ts"] == first["tx_stop_ts"]
    assert second["watchdog"] == {"fired": False, "scope": None, "elapsed_s": info["elapsed_s"]}
    assert run_budget["emitted_s"] == accumulated

    # 没上弦的句柄：停发射结果键集恰为两键。
    plain, _ = start_level_emission("window", backend, _IQ, threading.Event())
    plain_result = stop_level_emission(plain)
    assert set(plain_result) == {"tx_stop_ts", "joined"}
    assert plain_result["joined"] is True


def test_r178_b5_burst_ignores_watchdog_args():
    """b5) burst 给垃圾看门狗入参：照旧不校验、不使用——返回 (None, tx_start_ts)。"""
    backend = _InFlightTxBackend()

    handle, t0 = start_level_emission(
        "burst",
        backend,
        _IQ,
        None,
        watchdog_limits={"junk": True},
        watchdog_on_trip="junk",
        watchdog_run_budget="junk",
        max_blocks=0,
    )

    assert handle is None
    assert isinstance(t0, float)
    assert backend.start_calls == 1 and len(backend.levels) == 1
    assert backend.levels[0]["ended"].is_set()


# ===========================================================================
# 后半：走完整协议（R178 验收）
# ===========================================================================
def test_r178_c1_level_timeout_stops_emission_and_aborts_run(tmp_path, monkeypatch):
    """c1＋c7) R178 验收一：假 KPI 源不出帧（窗永远凑不齐）、ctx["tx_watchdog_limits"]
    ＝{"level_s": 0.3, "run_s": 10.0}——上抛 BackendError（reason=tx_watchdog）；
    events.jsonl 里有 tx_watchdog{scope: level, elapsed_s≈0.3}，与该档 judge_window 都在
    protocol_stop 之前（两者之间的先后靠调度，不断言）；该档 judge_window 不可比（原因码
    tx_watchdog）；
    末条是 protocol_stop(aborted)、error 含 tx_watchdog；假后端恰起过一次发射、该档线程
    已结束、该档发射持续约 0.3 秒。c7：判据窗的等待上限是 10 帧 × 0.6 秒＝6 秒，而该档
    从发射起点到异常抛出远小于它、总耗时不足 3 秒——判据回调没有干等。"""
    backend = _InFlightTxBackend()
    ctx = _link_ctx(
        tmp_path,
        backend=backend,
        tx_watchdog_limits={"level_s": 0.3, "run_s": 10.0},
    )
    # 判据源是打桩的脚本化静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(monkeypatch, _passing_baseline_rows())
    _stub_judge_source(monkeypatch, _FramesThenSilence([]))  # 不出帧

    started = time.monotonic()
    with pytest.raises(BackendError) as excinfo:
        execute_gb42590_protocol(ctx)
    finished = time.monotonic()

    assert excinfo.value.reason == "tx_watchdog"
    assert "tx_watchdog" in str(excinfo.value) and "level" in str(excinfo.value)
    events = _read_events(tmp_path)
    types = [event["type"] for event in events]
    trip_indexes = [index for index, kind in enumerate(types) if kind == "tx_watchdog"]
    assert len(trip_indexes) == 1
    trip = events[trip_indexes[0]]
    assert trip["scope"] == "level"
    assert trip["elapsed_s"] == pytest.approx(0.3, abs=0.05)
    windows = _level_windows(events)
    assert len(windows) == 1
    window = windows[0]
    assert window["level_index"] == 0
    assert window["comparable"] is False
    assert window["incomparable_reason"] == "tx_watchdog"
    assert window["per_mean"] is None and window["n_frames"] == 0
    # 次序：tx_watchdog 与该档 judge_window 都按时间在 protocol_stop 之前。两者之间的
    # 先后靠调度（tx_watchdog 由定时器线程落盘、judge_window 由主线程落盘，中间没有
    # 同步原语——账本登记的限界②），本用例不断言（批间门处置：原断言在负载重时偶发失败）。
    window_index = next(
        index for index, event in enumerate(events) if event is window
    )
    assert types.count("protocol_stop") == 1
    assert trip_indexes[0] < len(events) - 1 and window_index < len(events) - 1
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "aborted"
    assert "tx_watchdog" in events[-1]["error"]
    # 假后端恰起过一次发射、该档线程已结束、该档发射持续约 0.3 秒。
    assert backend.start_calls == 1 and len(backend.levels) == 1
    level = backend.levels[0]
    assert level["ended"].is_set()
    assert level["end_s"] - level["start_s"] == pytest.approx(0.3, abs=0.1)
    assert _tx_threads() == []
    # c7：没有干等判据窗的 6 秒等待上限。
    wait_limit_s = _MIN_SAMPLES_DEFAULT * _WAIT_BUDGET_S_PER_FRAME
    assert finished - level["start_s"] < wait_limit_s / 4
    assert finished - started < 3.0


def test_r178_c2_run_budget_timeout_stops_emission_and_aborts_run(tmp_path, monkeypatch):
    """c2) R178 验收二（累计超时）：两档场景，第 0 档判据源正常出帧（窗很快凑齐、正常
    收尾），第 1 档不出帧；limits {"level_s": 5.0, "run_s": 0.2}——上抛 reason=tx_watchdog；
    tx_watchdog 事件 scope=run、elapsed_s≈0.2（第 0 档实际发射时长＋第 1 档计时）；第 1 档
    judge_window 的 incomparable_reason=tx_watchdog；protocol_stop(aborted)。"""
    backend = _InFlightTxBackend()
    ctx = _link_ctx(
        tmp_path,
        backend=backend,
        scenario=_window_scenario(_MIN_SAMPLES),
        tx_watchdog_limits={"level_s": 5.0, "run_s": 0.2},
    )
    # 判据源是打桩的脚本化静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(monkeypatch, _passing_baseline_rows())
    _stub_judge_source(
        monkeypatch,
        _FramesThenSilence([_link_sample(0.0, seq) for seq in range(_MIN_SAMPLES)]),
    )

    with pytest.raises(BackendError) as excinfo:
        execute_gb42590_protocol(ctx)

    assert excinfo.value.reason == "tx_watchdog"
    assert "tx_watchdog" in str(excinfo.value) and "run" in str(excinfo.value)
    events = _read_events(tmp_path)
    trips = [event for event in events if event["type"] == "tx_watchdog"]
    assert len(trips) == 1
    assert trips[0]["scope"] == "run"
    assert trips[0]["elapsed_s"] == pytest.approx(0.2, abs=0.05)
    windows = _level_windows(events)
    assert [window["level_index"] for window in windows] == [0, 1]
    assert windows[0]["comparable"] is True
    assert windows[0]["incomparable_reason"] is None
    assert windows[1]["comparable"] is False
    assert windows[1]["incomparable_reason"] == "tx_watchdog"
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "aborted"
    assert "tx_watchdog" in events[-1]["error"]
    assert backend.start_calls == 2 and len(backend.levels) == 2
    assert all(level["ended"].is_set() for level in backend.levels)
    assert _tx_threads() == []


def test_r178_c3_normal_run_never_trips_with_default_limits(tmp_path, monkeypatch):
    """c3) R178 验收三：sim 判据路的 window 场景（六档，−25 到 0 dB）、缺省上限——
    status=completed、events 里没有 tx_watchdog、每档都有 judge_window 且 comparable 为
    True。另钉接线：window 模式每档交给 start_level_emission 的是缺省上限 {level_s: 20,
    run_s: 240}、同一个触发回调、同一个单轮累计账（正常收尾的档把实际发射时长逐档
    计入）。"""
    starts = _spy_start_level(monkeypatch)
    backend = open_sim_backend({"freq_hz": 2.4e9, "sample_rate": 1e6})
    ctx = _sim_ctx(tmp_path, backend)
    ctx["scenario"] = _window_scenario(_MIN_SAMPLES, _LEVELS_FULL)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed", result["note"]
    assert result["steps_executed"] == _LEVELS_FULL
    assert result["comparable_levels"] == _LEVELS_FULL
    events = _read_events(tmp_path)
    assert "tx_watchdog" not in [event["type"] for event in events]
    windows = _level_windows(events)
    assert [window["level_index"] for window in windows] == list(range(_LEVELS_FULL))
    assert all(
        window["comparable"] is True and window["incomparable_reason"] is None
        for window in windows
    )
    assert len(starts) == _LEVELS_FULL and all(call["mode"] == "window" for call in starts)
    assert all(call["watchdog_limits"] == _DEFAULT_LIMITS for call in starts)
    assert len({id(call["watchdog_on_trip"]) for call in starts}) == 1
    assert len({id(call["watchdog_run_budget"]) for call in starts}) == 1
    emitted = [call["emitted_at_start"]["emitted_s"] for call in starts]
    assert emitted[0] == 0.0
    assert all(later > earlier for earlier, later in zip(emitted, emitted[1:]))


def test_r178_c4_unconfirmed_stop_is_reported_and_aborts_run(tmp_path, monkeypatch):
    """c4) 停不下来要上报：在途假后端每块睡很久（置旗后仍困在本块的 sleep 里）、判据窗
    正常凑齐；stop_level_emission 模块的 _JOIN_TIMEOUT_S 调成 0.3 秒——上抛 BackendError
    （reason=tx_stop_unconfirmed）；该档 judge_window 的 incomparable_reason=
    tx_stop_unconfirmed（样本取已拉到的 10 帧、发射区间如实保持「发射中」）；
    protocol_stop(aborted)。用例结束前把该发射线程收干净（停旗已置，等它自然结束）。"""
    monkeypatch.setattr(stop_module, "_JOIN_TIMEOUT_S", 0.3)
    backend = _InFlightTxBackend(block_s=_STUCK_BLOCK_S)
    ctx = _link_ctx(tmp_path, backend=backend)
    # 判据源是打桩的脚本化静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(monkeypatch, _passing_baseline_rows())
    _stub_judge_source(
        monkeypatch,
        _FramesThenSilence(
            [_link_sample(0.0, seq) for seq in range(_MIN_SAMPLES_DEFAULT)]
        ),
    )

    try:
        with pytest.raises(BackendError) as excinfo:
            execute_gb42590_protocol(ctx)
    finally:
        # 收干净：停旗已置，困在本块 sleep 里的发射线程睡完即止（join 上限给足）。
        for thread in _tx_threads():
            thread.join(timeout=_CLEANUP_WAIT_S)

    assert excinfo.value.reason == "tx_stop_unconfirmed"
    assert "tx_stop_unconfirmed" in str(excinfo.value)
    events = _read_events(tmp_path)
    assert "tx_watchdog" not in [event["type"] for event in events]  # 看门狗没触发
    windows = _level_windows(events)
    assert len(windows) == 1
    assert windows[0]["comparable"] is False
    assert windows[0]["incomparable_reason"] == "tx_stop_unconfirmed"
    assert windows[0]["per_mean"] is None and windows[0]["n_judged"] == _BASELINE_FRAMES
    assert windows[0]["tx_start_ts"] is not None and windows[0]["tx_stop_ts"] is None
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "aborted"
    assert "tx_stop_unconfirmed" in events[-1]["error"]
    assert len(backend.levels) == 1 and backend.levels[0]["ended"].is_set()
    assert _tx_threads() == []


@pytest.mark.parametrize(
    "limits, named",
    [({"level_s": 0}, "level_s"), ({"level_s": 5.0}, "run_s")],
    ids=["level_s-zero", "missing-run_s"],
)
def test_r178_c5_invalid_watchdog_override_rejected_before_any_event(
    tmp_path, limits, named
):
    """c5) 非法的上限覆盖：window 场景、ctx["tx_watchdog_limits"] 非法→ValueError（点名
    参数），且在任何事件落盘之前（events.jsonl 不存在）、零发射。"""
    backend = _InFlightTxBackend()
    ctx = _link_ctx(tmp_path, backend=backend, tx_watchdog_limits=limits)

    with pytest.raises(ValueError) as excinfo:
        execute_gb42590_protocol(ctx)

    assert named in str(excinfo.value)
    assert not os.path.exists(os.path.join(str(tmp_path), "events.jsonl"))
    assert backend.start_calls == 0


def test_r178_c6_burst_run_ignores_watchdog_override(tmp_path, monkeypatch):
    """c6) burst 模式不看上限覆盖：ctx["tx_watchdog_limits"] 给非法值，burst 场照常跑完
    （status=completed、没有 tx_watchdog 事件）；每档发射钩子交给 start_level_emission 的
    看门狗三实参仍全是 None。"""
    starts = _spy_start_level(monkeypatch)
    backend = _LazyTxBackend()
    ctx = _sim_ctx(tmp_path, backend, tx_watchdog_limits={"level_s": 0})

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed", result["note"]
    assert result["steps_executed"] == _LEVELS
    assert "tx_watchdog" not in [event["type"] for event in _read_events(tmp_path)]
    assert len(starts) == _LEVELS
    assert all(
        call["mode"] == "burst"
        and call["watchdog_limits"] is None
        and call["watchdog_on_trip"] is None
        and call["watchdog_run_budget"] is None
        for call in starts
    )
    assert backend.start_calls == _LEVELS


def test_r178_b6_arm_failure_stops_emission_thread(monkeypatch):
    """b6) 主会话补（B100）：上弦自身抛错（校验已过、理论不会——如定时器线程创建失败）
    时，start_level_emission 须先置停旗、join 发射线程再原样上抛——不留失控的发射
    线程；线程确已结束才登记发射终点（区间如实闭合）。"""
    backend = _InFlightTxBackend()
    stop_event = threading.Event()

    def _boom(*args, **kwargs):
        raise RuntimeError("arm failed")

    monkeypatch.setattr(start_module, "tx_watchdog", _boom)

    with pytest.raises(RuntimeError, match="arm failed"):
        start_level_emission(
            "window",
            backend,
            _IQ,
            stop_event,
            watchdog_limits={"level_s": 30.0, "run_s": 240.0},
            watchdog_on_trip=_noop_trip,
            watchdog_run_budget={"emitted_s": 0.0},
        )

    assert stop_event.is_set()
    assert backend.start_calls == 1
    assert backend.levels[0]["ended"].is_set()
    assert _tx_threads() == []
    span = current_emission_span()
    assert span is not None
    assert span["tx_start_ts"] is not None and span["tx_stop_ts"] is not None


def test_r178_c8_pump_loop_stops_once_watchdog_has_fired(monkeypatch):
    """c8) 主会话补（B100）：预算泵出循环每轮开头也查看看门狗——触发即不再泵出（不把
    本档剩余预算拉完）。直调判据回调：句柄上的看门狗在第 3 次 tick 后报已触发，停发射
    打桩为返回“已触发”；预算 50 块（循环上限 50×4＋64＝264 轮）下 tick 总次数须远小于
    该上限。"""
    ticks = {"n": 0}
    fired = {"on": False}

    def _tick():
        ticks["n"] += 1
        if ticks["n"] >= 3:
            fired["on"] = True

    watchdog = {
        "fired": lambda: fired["on"],
        "scope": lambda: "level" if fired["on"] else None,
        "cancel": lambda: 0.05,
        "elapsed_s": lambda: 0.05,
    }
    handle = {
        "thread": None,
        "state": {"error": None},
        "stop_event": threading.Event(),
        "watchdog": watchdog,
    }
    state = {
        "dut_iter": iter([_link_sample(0.0, seq) for seq in range(_MIN_SAMPLES)]),
        "source": "nrf24",
        "min_samples": _MIN_SAMPLES,
        "threshold": 0.10,
        "failure": None,
        "kpi_rows": [],
        "kpi_sink": None,
        "emission_mode": "window",
        "level_handle": handle,
        "tap_tick": _tick,
        "emit_budget_blocks": 50,
        "emitted_blocks": {"n": 0},
        "run_dir": None,
    }
    monkeypatch.setattr(
        protocol_module,
        "stop_level_emission",
        lambda _handle: {
            "tx_stop_ts": 0.0,
            "joined": True,
            "watchdog": {
                "fired": fired["on"],
                "scope": "level" if fired["on"] else None,
                "elapsed_s": 0.05,
            },
        },
    )

    with pytest.raises(BackendError) as excinfo:
        _make_failure_cb(state)({"step": 0, "target_db": -25.0})

    assert excinfo.value.reason == "tx_watchdog"
    assert ticks["n"] <= 6
    assert state["level_handle"] is None


# ===========================================================================
# 批间门处置补例（B100 门：对抗审查 3 重要＋三轴审查 7 小问题，2026-11-25）
# ===========================================================================
def test_r178_b7_stop_cancels_watchdog_before_setting_stop_flag():
    """b7) 停发射先撤弦、后置停旗——撤弦被调的那一刻停旗尚未置。次序反了的后果：两次
    动作之间恰好到点的看门狗会被当成“触发”，本档正常收尾却被报成跳闸、整轮中止
    （对抗审查的存活变异体 X4 即“先置停旗后撤弦”）。"""
    backend = _InFlightTxBackend()
    stop_event = threading.Event()
    trips: list[tuple] = []
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        stop_event,
        watchdog_limits={"level_s": 30.0, "run_s": 240.0},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget={"emitted_s": 0.0},
    )
    real = handle["watchdog"]
    flag_at_cancel: list[bool] = []

    def _cancel_spy() -> float:
        flag_at_cancel.append(stop_event.is_set())
        return real["cancel"]()

    handle["watchdog"] = {**real, "cancel": _cancel_spy}

    stop_result = stop_level_emission(handle)

    assert flag_at_cancel == [False]
    assert stop_result["joined"] is True
    assert stop_result["watchdog"]["fired"] is False
    assert trips == []


def test_r178_b8_watchdog_is_armed_at_emission_start():
    """b8) 看门狗在发射起点处上弦——在途假后端下 start_level_emission 返回时已过启动即
    失败宽限（约 50 毫秒），看门狗记的时长须覆盖这满一段时间（上弦不晚于发射起点后
    5 毫秒）。此前上弦排在宽限检查之后：计时起点晚约 50 毫秒、单轮账每档少计同一段。"""
    backend = _InFlightTxBackend()  # 每块 20 毫秒、持续在途：宽限检查会等满
    handle, t0 = start_level_emission(
        "window",
        backend,
        _IQ,
        threading.Event(),
        watchdog_limits={"level_s": 30.0, "run_s": 240.0},
        watchdog_on_trip=_noop_trip,
        watchdog_run_budget={"emitted_s": 0.0},
    )
    try:
        since_t0_s = (time.monotonic() * 1000.0 - t0) / 1000.0
        counted_s = handle["watchdog"]["elapsed_s"]()
    finally:
        stop_level_emission(handle)

    assert since_t0_s >= 0.04  # 宽限检查确实等了（在途后端）
    assert counted_s >= since_t0_s - 0.005


def test_r178_b9_exhausted_run_budget_emits_no_block():
    """b9) 单轮账在起发射之前已用尽——先置停旗再起线程，本档一块也不发；到点回调照旧
    由“余量已用尽、立即触发”那一支给出：("run", 5.0)；停发射结果的 watchdog 为已触发／
    scope=run，累计账不变。"""
    backend = _InFlightTxBackend(block_s=0.05)
    stop_event = threading.Event()
    trips: list[tuple] = []
    run_budget = {"emitted_s": 5.0}
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        stop_event,
        watchdog_limits={"level_s": 20.0, "run_s": 5.0},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget=run_budget,
    )
    try:
        assert stop_event.is_set()
        assert backend.levels[0]["ended"].wait(_WAIT_S)
        assert trips == [("run", 5.0)]
    finally:
        stop_result = stop_level_emission(handle)

    assert backend.start_calls == 1 and backend.levels[0]["blocks"] == 0
    assert stop_result["joined"] is True
    assert stop_result["watchdog"] == {"fired": True, "scope": "run", "elapsed_s": 5.0}
    assert run_budget == {"emitted_s": 5.0}


def test_r178_b10_normal_stop_counts_post_cancel_tail_into_run_budget():
    """b10) 正常收尾时单轮累计账＝撤弦那一刻的时长＋撤弦之后才停下的那段发射（置停旗后
    把在途的一块发完；每块 0.2 秒的后端上约 0.1 秒）。此前只记前一段——每档少计至多
    一块，真机缺省块长 5 秒、六档一轮最多少计 30 秒。"""
    backend = _InFlightTxBackend(block_s=0.2)
    trips: list[tuple] = []
    run_budget = {"emitted_s": 0.0}
    handle, _ = start_level_emission(
        "window",
        backend,
        _IQ,
        threading.Event(),
        watchdog_limits={"level_s": 30.0, "run_s": 240.0},
        watchdog_on_trip=lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        watchdog_run_budget=run_budget,
    )
    _wait_until(lambda: handle["watchdog"]["elapsed_s"]() >= 0.1, "本档发射满 0.1 秒")
    stop_called_at = time.monotonic()
    stop_result = stop_level_emission(handle)

    level = backend.levels[0]
    assert stop_result["joined"] is True and level["ended"].is_set()
    tail = level["end_s"] - stop_called_at  # 撤弦之后才停下的发射
    assert 0.05 < tail <= 0.2 + 0.05
    counted = stop_result["watchdog"]["elapsed_s"]
    assert 0.1 <= counted < 0.2
    assert run_budget["emitted_s"] == pytest.approx(counted + tail, abs=0.02)
    assert trips == []


def test_r178_c9_fired_watchdog_and_unconfirmed_stop_reports_stop_first(tmp_path, monkeypatch):
    """c9) 组合情形：看门狗已跳闸、且发射线程在 join 上限内没停（块长 2 秒 > 上限 0.3
    秒）——两道检查按序，先报“停不下来”：reason=tx_stop_unconfirmed（消息里注明看门狗
    已触发及其 scope／elapsed_s）、该档 judge_window 的 incomparable_reason=
    tx_stop_unconfirmed、protocol_stop(aborted)。对抗审查的存活变异体 X2 即“两道检查
    次序颠倒”（会把这种情形报成 tx_watchdog）。"""
    monkeypatch.setattr(stop_module, "_JOIN_TIMEOUT_S", 0.3)
    backend = _InFlightTxBackend(block_s=_STUCK_BLOCK_S)
    ctx = _link_ctx(
        tmp_path, backend=backend, tx_watchdog_limits={"level_s": 0.2, "run_s": 10.0}
    )
    # 判据源是打桩的脚本化静态源（不是真实串口）：声明为注入源（lines），R181 的链路连通等待不适用——流程与 R181
    # 之前一致（演进轮⑭ B101 第二波，2026-11-25 如实处置）。
    ctx["dut"]["serial_config"] = {"source": "lines"}
    _stub_baseline(monkeypatch, _passing_baseline_rows())
    _stub_judge_source(monkeypatch, _FramesThenSilence([]))  # 不出帧

    try:
        with pytest.raises(BackendError) as excinfo:
            execute_gb42590_protocol(ctx)
    finally:
        # 收干净：停旗已置，困在本块 sleep 里的发射线程睡完即止（join 上限给足）。
        for thread in _tx_threads():
            thread.join(timeout=_CLEANUP_WAIT_S)

    assert excinfo.value.reason == "tx_stop_unconfirmed"
    message = str(excinfo.value)
    assert "tx_stop_unconfirmed" in message
    assert "看门狗已触发" in message and "scope=level" in message and "elapsed_s=0.2" in message
    events = _read_events(tmp_path)
    trips = [event for event in events if event["type"] == "tx_watchdog"]
    assert len(trips) == 1 and trips[0]["scope"] == "level"
    windows = _level_windows(events)
    assert len(windows) == 1
    assert windows[0]["comparable"] is False
    assert windows[0]["incomparable_reason"] == "tx_stop_unconfirmed"
    assert events[-1]["type"] == "protocol_stop" and events[-1]["status"] == "aborted"
    assert "tx_stop_unconfirmed" in events[-1]["error"]
    assert _tx_threads() == []
