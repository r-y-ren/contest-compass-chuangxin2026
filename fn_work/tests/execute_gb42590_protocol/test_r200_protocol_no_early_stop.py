"""功率阶梯不再失效即停——协议级用例（演进轮⑭ B101，R200；2026-11-25）。

R200：任何后端下功率阶梯都走完全部档位。判据首次触发时照常记 failure_level（只记首个超阈档），
但不再中断阶梯；ladder_stop 与 protocol_stop 在末档之后发出；结果增 levels_scanned（实际扫描档数）
与 stopped_early（新 run 恒 False）。状态词汇沿既有：判据触发过即 failed（含义＝链路在某一档失效），
否则 completed。数法：档序号自 0 起——“第 3 档”＝档序号 2（存量 run 20261117-180842 的
failure_level.step=4 是第 5 档）。

全部走完整的 execute_gb42590_protocol，两条口径：真串口链（nrf24）——_open_dut_source 不打桩、
真的首消费方机制走到假串口驱动，帧流是脚本化对象、基线采集用「像真的」桩（从
ctx['dut_serial_stream'][0] 逐帧取 max_kpi_rows 帧写成 kpi.csv）；sim 路径——判据源与基线采集都走
真编排，链路退化用按 jsr_db 出计数样本的假件（强干扰 → 每样本 10 包丢 5）。真实串口源下基线采集
拿到的是协议给的借用视图（_BorrowedDutStream，主会话裁决一）：桩复刻真采集收尾时对拿到的流调
close()，各档判据窗仍取到帧。无硬件：发射后端用
惰性假件或真 SimBackend（纯软件）；drive_esp32_link／drive_nrf24_link／simulate_link_degradation
三者都不走真件（见 autouse fixture）。夹具与同目录 test_r181_link_ready 同构（只读参考、不跨
文件 import）；限界同彼：dut 不带 serial_config，判据回调不走 B92 的积压排空。
"""
from __future__ import annotations

import json
import os
import threading
import time

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    _RESULT_KEYS,
    execute_gb42590_protocol,
)
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.open_sim_backend.open_sim_backend import open_sim_backend
from src.shared import record_emission_span as span_module

#: 阶梯档数（−25／−20／−15／−10／−5／0 六档）。
_LEVELS = 6
#: 真串口链用例的每档判据窗帧数（帧数口径门槛 ceil(0.8 × 2)＝2）。
_MIN_SAMPLES = 2
#: sim 用例每档判据窗样本数（＝每事件样本数：一档恰消费一个 sim 事件）。
_SIM_SAMPLES = 10
#: 基线窗口帧数（run_baseline_check 帧数口径下限 10）。
_BASELINE_FRAMES = 10
#: 用例收尾等驻留线程结束的上限（秒）。
_CLEANUP_WAIT_S = 10.0
#: 监测采集参数（与 test_r174_judge_window._MONITOR_PARAMS 同值）。
_MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}
#: kpi.csv 表头（record_run_streams 写出的 12 列）。
_KPI_HEADER = (
    "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,"
    "sent_delta,lost_delta,err_delta,exposed"
)
#: R200 验收用例的各档读数：第 3 档（档序号 2）起超阈。
_PER_FROM_THIRD_LEVEL = [0.0, 0.0, 0.5, 0.5, 0.5, 0.5]
#: 超阈读数。
_PER_HIGH = 0.5


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _read_events(run_dir) -> list[dict]:
    """events.jsonl 逐行解析（事件是测量真值，坏行即测试失败）。"""
    path = os.path.join(str(run_dir), "events.jsonl")
    assert os.path.isfile(path), f"events.jsonl 未生成: {path}"
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _event_types(events: list[dict]) -> list[str]:
    return [event["type"] for event in events]


def _frame(seq: int, per: float = 0.0, *, sent_delta: int = 10) -> dict:
    """真串口链口径的可判帧：per_raw 直给＋该帧发包／丢包增量原值。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": per,
        "sent_delta": sent_delta,
        "lost_delta": int(round(sent_delta * per)),
    }


def _no_delta_frame(seq: int) -> dict:
    """链路未通时板子照常上报的帧：sent 增量恒 0、无新增发包（per_raw=None、no_delta）。"""
    return {
        "timestamp_ms": 1000.0 * seq,
        "seq": seq,
        "per_raw": None,
        "per_note": "no_delta",
        "sent_delta": 0,
        "lost_delta": 0,
    }


# ---------------------------------------------------------------------------
# 脚本化帧流、假串口驱动、假发射后端
# ---------------------------------------------------------------------------
class _ScriptedStream:
    """脚本化串口帧流（仿驱动的 _LinkSampleStream：迭代器即自身、per_tick_idle 是实例属性）。
    idle_s＝开流后先空等这么久——期间每次取帧抛 StopIteration 且 per_tick_idle 仍为真
    （活跃流本拍无帧）；此后逐帧交出 frames；frames 用尽后 endless 为 None 即终结
    （per_tick_idle 翻 False 后抛 StopIteration，读线程收尾的终态语义），否则恒出该帧。
    pulled 记已交出帧的 seq（谁消费了哪一帧的见证）。"""

    def __init__(self, frames=(), *, idle_s: float = 0.0, endless=None) -> None:
        self._frames = list(frames)
        self._idle_until = time.monotonic() + idle_s
        self._endless = endless
        self.per_tick_idle = True
        self.pulled: list[int] = []
        self.next_calls = 0
        self.closed = False

    def __iter__(self):
        return self

    def close(self) -> None:
        """协作停／弃流收尾（仿 _LinkSampleStream.close→_finish，幂等）：per_tick_idle 翻
        False，此后取帧直接 StopIteration。"""
        self.closed = True
        self.per_tick_idle = False

    def __next__(self) -> dict:
        self.next_calls += 1
        if self.closed:
            raise StopIteration  # 已关闭的流：不会再有帧（终态）
        if time.monotonic() < self._idle_until:
            raise StopIteration  # 活跃流本拍无帧：流还活着、只是尚未连通
        if self._frames:
            frame = self._frames.pop(0)
        elif self._endless is not None:
            frame = dict(self._endless, seq=len(self.pulled))
        else:
            self.per_tick_idle = False  # 行流耗尽：终态（仿 _LinkSampleStream._finish）
            raise StopIteration
        self.pulled.append(frame["seq"])
        return frame


class _FakeDriver:
    """假串口驱动：顶替协议模块名字空间里的 drive_nrf24_link——记下调用与收到的配置、
    返回脚本化流。真 _open_dut_source 会在调用后把它写回 ctx['dut_serial_stream']。"""

    def __init__(self, stream) -> None:
        self.stream = stream
        self.calls: list[dict] = []

    def __call__(self, serial_config, ctx):
        self.calls.append({"serial_config": serial_config, "ctx_given": ctx is not None})
        return self.stream


class _LazyTxBackend:
    """惰性假发射后端（burst 的 sim 形态）：start_tx 登记即返回、不消费块；无
    capabilities（协议侧不装配监测采集）。start_calls 记发射次数——零发射断言的依据。"""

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
# 夹具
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
def no_real_driver(monkeypatch):
    """驱动禁手令：协议模块与采集模块名字空间里的 drive_esp32_link／drive_nrf24_link／
    simulate_link_degradation 先一律换成「一调即败」的哨兵；需要假件的用例再就地把
    drive_nrf24_link 换成 _FakeDriver（任何路径都不该走到真件——本机串口设备在线）。"""
    import src.record_run_streams.record_run_streams as streams_module

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试不得打开串口或调用真驱动：真驱动被调用")

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "drive_esp32_link", _forbidden)
        monkeypatch.setattr(module, "drive_nrf24_link", _forbidden)
        monkeypatch.setattr(module, "simulate_link_degradation", _forbidden)


@pytest.fixture(autouse=True)
def _no_stray_threads():
    """threading.enumerate 前后对照：用例期间新起的线程在收尾时须全部结束。"""
    before = set(threading.enumerate())
    yield
    deadline = time.monotonic() + _CLEANUP_WAIT_S
    stray = [thread for thread in threading.enumerate() if thread not in before]
    while stray and time.monotonic() < deadline:
        time.sleep(0.01)
        stray = [thread for thread in threading.enumerate() if thread not in before]
    assert [thread.name for thread in stray] == [], "用例留下驻留线程"


# ---------------------------------------------------------------------------
# 场景与上下文
# ---------------------------------------------------------------------------
def _scenario(**over) -> dict:
    """六档 burst 场景（显式定长 4000 点的带限噪声；dwell 2ms 提速；判据窗 2 帧）。"""
    scenario = {
        "style": "noise",
        "fs": 1e6,
        "victim_bw_hz": 1e3,
        "freq_mhz": 2420.0,
        "signal_power_db": -20.0,
        "seed": 7,
        "duration_s": 0.004,
        "dwell_s": 0.002,
        "judge_min_samples": _MIN_SAMPLES,
        "ladder": {"start_db": -25.0, "step_db": 5.0, "max_steps": _LEVELS},
    }
    scenario.update(over)
    return scenario


def _link_ctx(run_dir, backend, **extra) -> dict:
    """真串口链（nrf24）的协议上下文（与同目录 test_r178 的 _link_ctx 同构）：dut 不带
    serial_config——协议的积压排空适用判定 _serial_backlog_source 随之为假，判据回调每档
    按序拉 judge_min_samples 帧、不排空。驱动是假件，不读设备名，任何路径都碰不到串口。"""
    ctx = {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": _scenario(),
        "dut": {"source": "nrf24"},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
    }
    ctx.update(extra)
    return ctx


def _use_fake_driver(monkeypatch, stream) -> _FakeDriver:
    """协议模块的 drive_nrf24_link 换成返回脚本化流的假件（_open_dut_source 不打桩）。"""
    driver = _FakeDriver(stream)
    monkeypatch.setattr(protocol_module, "drive_nrf24_link", driver)
    return driver


def _stub_baseline(monkeypatch, calls: list[dict]) -> None:
    """把协议模块里的 record_run_streams 换成「像真的」桩：从 ctx['dut_serial_stream'][0]
    逐帧取 max_kpi_rows 帧，经 normalize_kpi 归一后写成 kpi.csv；收尾对拿到的流调 close()
    （复刻真采集的 finally）。真实串口源下它拿到的是协议给的借用视图（close 空操作）——
    真流不被关闭，阶梯各档照常取帧。记下调用参数、拿到的流、是否调过 close 与首帧。"""

    def _record(ctx, max_kpi_rows=10000, **kwargs):
        stream = ctx["dut_serial_stream"][0]
        first = None
        rows: list[tuple] = []
        for _ in range(max_kpi_rows):
            try:
                frame = next(stream)
            except StopIteration:
                break
            row = normalize_kpi(frame, "nrf24")
            if first is None:
                first = frame["seq"]
            rows.append(
                (
                    row["timestamp_ms"],
                    row["link"],
                    row["source"],
                    row["per"],
                    row["judge_per"],
                    row["rssi_dbm"],
                    row["retries"],
                    row["meta"].get("per_note"),
                    row.get("sent_delta"),
                    row.get("lost_delta"),
                    row.get("err_delta"),
                    "",
                )
            )
        calls.append(
            {
                "max_kpi_rows": max_kpi_rows,
                "stream": stream,
                "closed": None,  # 写盘之后收尾时补记：是否对拿到的流调过 close
                "first": first,
                "n_rows": len(rows),
                "record": ctx.get("record"),
                "jam_events": ctx.get("jam_events"),
            }
        )
        with open(
            os.path.join(ctx["run_dir"], "kpi.csv"), "w", newline="", encoding="utf-8"
        ) as handle:
            handle.write(_KPI_HEADER + "\n")
            handle.writelines(
                ",".join("" if cell is None else str(cell) for cell in row) + "\n"
                for row in rows
            )
        close = getattr(stream, "close", None)  # 同真采集：getattr 后可调才调
        closed = callable(close)
        if closed:
            close()  # record_run_streams 的 finally：收尾即 close 它拿到的流
        calls[-1]["closed"] = closed

    monkeypatch.setattr(protocol_module, "record_run_streams", _record)


def _spy_wait_for_link_ready(monkeypatch) -> list[float]:
    """在协议模块的 wait_for_link_ready 名字上挂探针（转调真函数）——记每次调用传入的
    超时秒数。"""
    seen: list[float] = []
    real = protocol_module.wait_for_link_ready

    def _spy(dut_iter, timeout_s=20.0):
        seen.append(timeout_s)
        return real(dut_iter, timeout_s)

    monkeypatch.setattr(protocol_module, "wait_for_link_ready", _spy)
    return seen


def _frames_for_run(level_per=None) -> list[dict]:
    """一条跑满全程所需的帧，序号全流连续：头两帧（seq 0–1）给等连通，接着基线 10 帧
    （seq 2–11，读数 0）、六档各 2 帧；level_per 给各档读数（缺省全 0）。

    B105·R182（2026-11-26）：流首帧不作连通帧、只定计数基线——等连通要消费两帧。脚本流
    最前面补一帧带正 sent_delta 的新鲜帧供它消费（B101 补的那帧成了只定基线的流首帧）；
    原基线帧、各档帧脚本与断言不动（序号全流仍连续、整体后移一位）。"""
    frames = [_frame(0), _frame(1)]
    level_per = level_per or [0.0] * _LEVELS
    for _ in range(_BASELINE_FRAMES):
        frames.append(_frame(len(frames)))
    for per in level_per:
        for _ in range(_MIN_SAMPLES):
            frames.append(_frame(len(frames), per))
    return frames


# ===========================================================================
# 夹具补充：sim 路径（链路退化假件、start_tx 计数代理）
# ===========================================================================
def _use_fake_sim(monkeypatch, err_above_db: float = 0.0) -> None:
    """协议模块与采集模块名字空间里的 simulate_link_degradation 换成按 jsr_db 出计数样本的
    假件：事件 jsr_db 低于 err_above_db → 不丢包（err 0），否则每样本 10 包丢 5。"""
    import src.record_run_streams.record_run_streams as streams_module

    def _fake_sim(events, model_params=None, ctx=None, samples_per_event=3):
        seq = 0
        for event in events:
            jsr = float(event.get("jsr_db", -100.0))
            err = 5 if jsr >= err_above_db else 0
            for _ in range(samples_per_event):
                yield {
                    "timestamp_ms": 1000.0 * seq,
                    "seq": seq,
                    "sent": 10,
                    "err": err,
                    "per_raw": err / 10,
                    "jsr_db": jsr,
                }
                seq += 1

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "simulate_link_degradation", _fake_sim)


class _CountingTxBackend:
    """发射计数薄代理：包住真 SimBackend，只数 start_tx 调用次数，其余属性透传。"""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.start_calls = 0

    def start_tx(self, iq_blocks, *args, **kwargs):
        self.start_calls += 1
        return self._inner.start_tx(iq_blocks, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _sim_ctx(run_dir, backend, jsr_db) -> dict:
    """sim 判据路的协议上下文（基线采集与判据源都走真编排）。"""
    return {
        "run_dir": str(run_dir),
        "backend": backend,
        "scenario": _scenario(judge_min_samples=_SIM_SAMPLES),
        "dut": {"source": "sim", "samples_per_event": _SIM_SAMPLES},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": [
            {"type": "power_step", "jsr_db": jsr, "ts": float(index)}
            for index, jsr in enumerate(jsr_db)
        ],
    }


def _level_windows(events: list[dict]) -> list[dict]:
    """各档的 judge_window 事件（档信息非空的那几条，按落盘次序）。"""
    return [
        event
        for event in events
        if event["type"] == "judge_window" and event["level_index"] is not None
    ]


def _of_type(events: list[dict], kind: str) -> list[dict]:
    return [event for event in events if event["type"] == kind]


# ===========================================================================
# R200 验收：第 3 档超阈——继续扫描到末档
# ===========================================================================
def _assert_full_scan_after_first_failure(result: dict, events: list[dict], first_step: int) -> None:
    """「判据于首个超阈档触发后继续扫描」的事件与结果形状（两条口径共用）：
    failure_level 恰一条且 step==首个超阈档；ladder_stop 在全部 power_step 之后、reason
    "failure"、stopped_at＝首个超阈档、steps_executed＝档数；protocol_stop{status failed,
    stopped_at 首个超阈档, steps_executed 档数} 是末条事件；结果 failed、走满档数、
    levels_scanned＝档数、stopped_early False、failure_levels 一条（首个超阈档）；每档一条
    judge_window 逐档在盘（档序号 0…档数−1），键集即 _RESULT_KEYS。"""
    steps = _of_type(events, "power_step")
    assert [step["step"] for step in steps] == list(range(_LEVELS))
    failures = _of_type(events, "failure_level")
    assert len(failures) == 1 and failures[0]["step"] == first_step
    stops = _of_type(events, "ladder_stop")
    assert len(stops) == 1
    ladder_stop = stops[0]
    assert ladder_stop["reason"] == "failure"
    assert ladder_stop["stopped_at"] == first_step
    assert ladder_stop["steps_executed"] == _LEVELS
    # ladder_stop 在 6 条 power_step 之后；failure_level 在 ladder_stop 之后（登记在停发射之后）。
    order = [event["type"] for event in events]
    assert order.index("ladder_stop") > max(
        index for index, kind in enumerate(order) if kind == "power_step"
    )
    assert order[-2:] == ["failure_level", "protocol_stop"]
    protocol_stop = events[-1]
    assert protocol_stop["status"] == "failed"
    assert protocol_stop["stopped_at"] == first_step
    assert protocol_stop["steps_executed"] == _LEVELS
    assert result["status"] == "failed"
    assert result["steps_executed"] == _LEVELS == len(result["plan"]["steps"])
    assert result["stopped_at"] == first_step
    assert result["levels_scanned"] == _LEVELS and result["stopped_early"] is False
    assert len(result["failure_levels"]) == 1
    assert result["failure_levels"][0]["step"] == first_step
    windows = _level_windows(events)
    assert [window["level_index"] for window in windows] == list(range(_LEVELS))
    assert set(result) == set(_RESULT_KEYS)


def test_r200_serial_link_third_level_fails_ladder_scans_to_the_end(tmp_path, monkeypatch):
    """真串口链 burst、六档、第 3 档（档序号 2）起超阈：形状同 _assert_full_scan_after_first_failure
    （首个超阈档序号 2）；每档 judge_window 如实——前两档未超阈、后四档超阈且 comparable；
    六次每档发射（start_tx 调用 6 次）；判据回调消费的帧恰是脚本里各档自己的那两帧。"""
    frames = _frames_for_run(_PER_FROM_THIRD_LEVEL)
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)

    ctx = _link_ctx(tmp_path, _LazyTxBackend())

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    _assert_full_scan_after_first_failure(result, events, first_step=2)
    assert ctx["dut_serial_stream"][0] is stream  # 原 ctx 缓存的是真流
    windows = _level_windows(events)
    assert [window["n_frames"] for window in windows] == [_MIN_SAMPLES] * _LEVELS
    assert [window["comparable"] for window in windows] == [True] * _LEVELS
    assert [window["per_mean"] for window in windows] == pytest.approx(_PER_FROM_THIRD_LEVEL)
    assert result["comparable_levels"] == _LEVELS
    # 基线采集拿到的是借用视图（收尾 close 的是它）；真流没被关，判据回调每档恰取自己的两帧。
    assert len(baseline_calls) == 1 and baseline_calls[0]["closed"] is True
    assert isinstance(baseline_calls[0]["stream"], protocol_module._BorrowedDutStream)
    assert baseline_calls[0]["stream"]._stream is stream
    assert stream.closed is False
    assert stream.pulled == list(range(len(frames)))  # 每档恰取自己的两帧，没有多取


def test_r200_sim_path_strong_interference_on_last_three_scans_to_the_end(tmp_path, monkeypatch):
    """sim 路径同样六档、后三档强干扰（sim_events 的 jsr_db 前三档 −40、后三档 30）：形状同
    _assert_full_scan_after_first_failure——首个触发档是档序号 3；事件里没有 link_ready。"""
    _use_fake_sim(monkeypatch)
    backend = _CountingTxBackend(open_sim_backend({"freq_hz": 2.4e9, "sample_rate": 1e6}))
    ctx = _sim_ctx(tmp_path, backend, [-40.0, -40.0, -40.0, 30.0, 30.0, 30.0])

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    _assert_full_scan_after_first_failure(result, events, first_step=3)
    assert "link_ready" not in [event["type"] for event in events]
    assert backend.start_calls == _LEVELS


# ===========================================================================
# 从未超阈
# ===========================================================================
@pytest.mark.parametrize("path", ["serial", "sim"])
def test_r200_never_failing_run_completes_without_failure_level(tmp_path, monkeypatch, path):
    """从未超阈：无 failure_level、status completed、stopped_at None、levels_scanned==
    steps_executed、stopped_early False；六条 power_step 后 ladder_stop(reason 不是
    failure)；键集即 _RESULT_KEYS。"""
    if path == "serial":
        stream = _ScriptedStream(_frames_for_run())
        _use_fake_driver(monkeypatch, stream)
        baseline_calls: list[dict] = []
        _stub_baseline(monkeypatch, baseline_calls)
        ctx = _link_ctx(tmp_path, _LazyTxBackend())
    else:
        _use_fake_sim(monkeypatch)
        ctx = _sim_ctx(
            tmp_path,
            _CountingTxBackend(open_sim_backend({"freq_hz": 2.4e9, "sample_rate": 1e6})),
            [-40.0] * _LEVELS,
        )

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    types = [event["type"] for event in events]
    assert "failure_level" not in types
    assert result["status"] == "completed"
    assert result["stopped_at"] is None and result["failure_levels"] == []
    assert result["levels_scanned"] == result["steps_executed"] == _LEVELS
    assert result["stopped_early"] is False
    assert set(result) == set(_RESULT_KEYS)
    assert types.count("power_step") == _LEVELS
    assert types[-1] == "protocol_stop" and events[-1]["status"] == "completed"
    assert _of_type(events, "ladder_stop")[0]["reason"] != "failure"


# ===========================================================================
# 基线拒收的两条路径：键集跨状态一致
# ===========================================================================
def test_r200_baseline_per_exceeded_result_has_zero_levels_and_same_keys(tmp_path, monkeypatch):
    """基线拒收（既有的 baseline_per_exceeded 路径——基线 10 帧 PER 均值 0.5）：结果含
    levels_scanned 0、stopped_early False；status baseline_rejected、steps_executed 0、
    baseline 是那份不放行的报告；零发射。"""
    # B105·R182：头两帧给等连通（流首帧只定计数基线），其后基线 10 帧——断言不动。
    frames = [_frame(0), _frame(1)] + [
        _frame(index + 2, _PER_HIGH) for index in range(_BASELINE_FRAMES)
    ]
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    backend = _LazyTxBackend()

    result = execute_gb42590_protocol(_link_ctx(tmp_path, backend))

    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["passed"] is False
    assert result["baseline"]["stop_reason"] == "baseline_per_exceeded"
    assert result["steps_executed"] == 0 and result["plan"] is None
    assert result["levels_scanned"] == 0 and result["stopped_early"] is False
    assert result["comparable_levels"] == 0
    assert set(result) == set(_RESULT_KEYS)
    assert backend.start_calls == 0
    assert len(baseline_calls) == 1  # 这条路径采了基线（区别于链路未连通）


def test_r200_result_key_set_is_identical_across_all_statuses(tmp_path, monkeypatch):
    """键集跨状态一致：链路未连通的 baseline_rejected（wait_for_link_ready 打桩返回未连通）、
    completed、failed 三种结果与模块常量 _RESULT_KEYS 逐一相同，且 levels_scanned 恒为 int、
    stopped_early 恒为 bool。"""
    real_wait = protocol_module.wait_for_link_ready
    monkeypatch.setattr(
        protocol_module,
        "wait_for_link_ready",
        lambda dut_iter, timeout_s=20.0: {"ready": False, "waited_s": 0.0},
    )
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    stream = _ScriptedStream(_frames_for_run())
    _use_fake_driver(monkeypatch, stream)

    def _run_dir(name: str) -> str:
        (tmp_path / name).mkdir()
        return str(tmp_path / name)

    not_ready = execute_gb42590_protocol(_link_ctx(_run_dir("a"), _LazyTxBackend()))
    assert set(not_ready) == set(_RESULT_KEYS)
    assert not_ready["status"] == "baseline_rejected" and not_ready["baseline"] is None
    assert not_ready["levels_scanned"] == 0 and not_ready["stopped_early"] is False
    assert baseline_calls == []

    monkeypatch.setattr(protocol_module, "wait_for_link_ready", real_wait)
    for name, level_per, expected in (
        ("b", [0.0] * _LEVELS, "completed"),
        ("c", _PER_FROM_THIRD_LEVEL, "failed"),
    ):
        stream = _ScriptedStream(_frames_for_run(level_per))
        monkeypatch.setattr(protocol_module, "drive_nrf24_link", _FakeDriver(stream))
        baseline_calls.clear()
        ctx = _link_ctx(_run_dir(name), _LazyTxBackend())
        result = execute_gb42590_protocol(ctx)
        assert result["status"] == expected
        assert set(result) == set(_RESULT_KEYS)
        assert isinstance(result["levels_scanned"], int)
        assert isinstance(result["stopped_early"], bool) and result["stopped_early"] is False
        assert result["levels_scanned"] == result["steps_executed"] == _LEVELS
        # 每轮各是新流：首消费方写回原 ctx 的是真流，基线采集拿到的是它的借用视图。
        assert ctx["dut_serial_stream"][0] is stream
        assert isinstance(baseline_calls[0]["stream"], protocol_module._BorrowedDutStream)
        assert baseline_calls[0]["stream"]._stream is stream
        assert baseline_calls[0]["closed"] is True and stream.closed is False


def test_r200_stopped_early_reads_back_false_on_new_runs(tmp_path, monkeypatch):
    """新 run 的结果经 run_power_ladder.read_stopped_early 回读恒 False（含判据触发过的
    failed run——R200 之后的失效不再是早停）。"""
    from src.run_power_ladder.run_power_ladder import read_stopped_early

    stream = _ScriptedStream(_frames_for_run(_PER_FROM_THIRD_LEVEL))
    _use_fake_driver(monkeypatch, stream)
    _stub_baseline(monkeypatch, [])

    result = execute_gb42590_protocol(_link_ctx(tmp_path, _LazyTxBackend()))

    assert result["status"] == "failed" and result["stopped_at"] == 2
    assert read_stopped_early(result) is False
