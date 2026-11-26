"""真串口链等链路连通接入协议的用例（演进轮⑭ B101，R181；2026-11-25）。

R181：真串口链（dut.source 为 'esp32'/'nrf24'）在 protocol_start 之后、基线窗之前等链路连通——
等到首个带新发包的 KPI 帧即连通（事件 link_ready{ready, waited_s}）；超时
dut.link_ready_timeout_s（缺省 20 秒）或帧流已终结仍无连通帧 → baseline_rejected、
stop_reason=link_not_ready，全程零发射。超时取值在 protocol_start 之前（非法即 ProtocolError、
不留任何事件）。sim 路径不等待。

B105·R182（2026-11-26）判据加固：流首帧不作连通帧、只定计数基线（驱动给它带的是绝对计数）
——等连通至少消费两帧，帧脚本的头两帧给等连通（_LINK_READY_FRAMES）。现场形态与协议级
见证见文末「陈旧突发」一节。

全部走完整的 execute_gb42590_protocol。_open_dut_source 不打桩——让真的首消费方机制走到假驱动：
协议模块名字空间里的 drive_nrf24_link 换成返回脚本化流对象的假件（真 _open_dut_source 实例化
并写回 ctx['dut_serial_stream']）。基线采集的桩「像真的」：取流同真采集（命中 ctx 缓存，否则调
驱动自建并写回）、从拿到的流逐帧取 max_kpi_rows 帧写成 kpi.csv（12 列表头）、收尾对拿到的流调
close()——并记下拿到的对象、是否调过 close、取到的首帧是谁。

两条裁决（2026-11-25，主会话）：①流的归属——真流归协议这一轮所有（R181 之后是它先开的），
基线采集拿到的只是借用视图 _BorrowedDutStream（取帧透传、per_tick_idle 现读、close 空操作），
record_run_streams 的收尾关的是视图，后面的判据路照旧用 ctx 里缓存的真流；②serial_config.source
== 'lines' 的静态注入源（回放性质）不等链路连通，流程与 R181 之前逐字相同。

无硬件：串口设备名不出现在本文件（驱动是假件），drive_esp32_link／drive_nrf24_link／
simulate_link_degradation 三者都不走真件（见 autouse fixture）。限界：绝大多数用例的 dut 不带
serial_config——协议的积压排空适用判定（_serial_backlog_source，要求 serial_config 是 dict 且
source 取到 'serial'）为假，判据回调按序拉帧、不排空；带 serial_config 的真实串口形态（走 B92
窗前排空）与「基线前等连通」的交互只由 test_r181_static_injection_source_does_not_wait_for_link
的 serial／no-source 两例覆盖，排空路径本身的口径归同目录 test_r173_window_emission。
计时断言带容差；每条用例收尾前确认没有留下驻留线程。
"""
from __future__ import annotations

import json
import os
import threading
import time

import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    ProtocolError,
    execute_gb42590_protocol,
)
from src.normalize_kpi.normalize_kpi import normalize_kpi
from src.shared import record_emission_span as span_module

#: 阶梯档数（−25／−20／−15／−10／−5／0 六档）。
_LEVELS = 6
#: 每档判据窗帧数（帧数口径门槛 ceil(0.8 × 2)＝2）。
_MIN_SAMPLES = 2
#: 基线窗口帧数（run_baseline_check 帧数口径下限 10）。
_BASELINE_FRAMES = 10
#: 等连通消费的帧数（B105·R182，2026-11-26）：流首帧只定计数基线、不作连通帧——驱动给
#: 它带的是绝对计数（流首基线取 0），第二帧才是首个连通帧。
_LINK_READY_FRAMES = 2
#: 缺省链路连通等待上限（秒）——R181 原文。
_DEFAULT_TIMEOUT_S = 20.0
#: 空等用例：流先空等这么久再给连通帧（秒）。
_IDLE_S = 0.3
#: 超时用例的 dut.link_ready_timeout_s（秒）。
_SHORT_TIMEOUT_S = 0.3
#: 计时容差（秒）：空等／超时读数的上浮余量（负载抖动下单次取帧与调度延迟）。
_SLACK_S = 0.35
#: 用例收尾等驻留线程结束的上限（秒）。
_CLEANUP_WAIT_S = 10.0
#: 监测采集参数（与 test_r174_judge_window._MONITOR_PARAMS 同值）。
_MONITOR_PARAMS = {"target_band": (2400.0, 2440.0), "nfft": 64, "max_bins": 4}
#: kpi.csv 表头（record_run_streams 写出的 12 列）。
_KPI_HEADER = (
    "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,"
    "sent_delta,lost_delta,err_delta,exposed"
)
#: 事件序列里各档之前的四类事件。
_HEAD_TYPES = ["protocol_start", "link_ready", "baseline", "judge_window"]
#: 链路未连通时 baseline 事件与 protocol_stop 事件的载荷键（R181 接线口径）。
_NOT_READY_BASELINE = {
    "type": "baseline",
    "passed": False,
    "per_mean": None,
    "n_judged": 0,
    "stop_reason": "link_not_ready",
}
_NOT_READY_STOP = {
    "type": "protocol_stop",
    "status": "baseline_rejected",
    "stopped_at": None,
    "steps_executed": 0,
}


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
        self.stream = stream  # 脚本化流，或每次调用新建一条流的工厂（仿真驱动每次新建）
        self.calls: list[dict] = []

    def __call__(self, serial_config, ctx):
        self.calls.append({"serial_config": serial_config, "ctx_given": ctx is not None})
        return self.stream() if callable(self.stream) else self.stream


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


def _stub_baseline(monkeypatch, calls: list[dict], *, close_after: bool = True) -> None:
    """把协议模块里的 record_run_streams 换成「像真的」桩，三点复刻真采集：
    ① 取流同真采集——ctx['dut_serial_stream'] 里缓存了本源的流就用它，否则调驱动
    （协议模块名字空间里的 drive_nrf24_link）新建一条并写回 ctx（首消费方机制）；
    ② 逐帧取 max_kpi_rows 帧（next），经 normalize_kpi 归一后写成 kpi.csv；
    ③ 收尾同真采集——finally 对它拿到的流调 close()（close_after，缺省开）。
    记下调用参数、拿到的流对象、是否对它调过 close、取到的首帧。"""

    def _record(ctx, max_kpi_rows=10000, **kwargs):
        shared = ctx.get("dut_serial_stream")
        if isinstance(shared, tuple) and shared[1] == "nrf24":
            stream = shared[0]
        else:
            stream = protocol_module.drive_nrf24_link(
                ctx["dut"].get("serial_config"), ctx
            )
            ctx["dut_serial_stream"] = (stream, "nrf24")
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
        closed = None
        if close_after:
            close = getattr(stream, "close", None)  # 同真采集：getattr 后可调才调
            closed = callable(close)
            if closed:
                close()  # record_run_streams 的 finally：收尾即 close 它拿到的流
        calls.append(
            {
                "max_kpi_rows": max_kpi_rows,
                "stream": stream,  # 基线采集拿到的对象（真实串口源下是协议给的借用视图）
                "closed": closed,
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


def _spy_open_dut_source(monkeypatch) -> dict:
    """在协议模块的 _open_dut_source 名字上挂探针（转调真函数——机制不被绕过），记每次
    调用返回的流对象。"""
    opened: dict = {"streams": []}
    real = protocol_module._open_dut_source

    def _spy(ctx, scenario):
        dut_iter, source = real(ctx, scenario)
        opened["streams"].append(dut_iter)
        return dut_iter, source

    monkeypatch.setattr(protocol_module, "_open_dut_source", _spy)
    return opened


def _frames_for_run(level_per=None) -> list[dict]:
    """一条跑满全程所需的帧，序号全流连续：头两帧（seq 0–1）给等连通（B105·R182：流首帧
    只定计数基线、不作连通帧，第二帧才是首个连通帧），接着基线 10 帧（seq 2–11，读数 0）、
    六档各 2 帧；level_per 给各档读数（缺省全 0）。"""
    frames = [_frame(index) for index in range(_LINK_READY_FRAMES)]
    level_per = level_per or [0.0] * _LEVELS
    for _ in range(_BASELINE_FRAMES):
        frames.append(_frame(len(frames)))
    for per in level_per:
        for _ in range(_MIN_SAMPLES):
            frames.append(_frame(len(frames), per))
    return frames


# ===========================================================================
# 连通、空等、未连通
# ===========================================================================
def test_r181_first_frame_with_absolute_count_connects_immediately(tmp_path, monkeypatch):
    """流首帧带绝对计数（sent_delta=12345）、随后是正常增量帧——流首帧只定计数基线、不作
    连通帧（B105·R182，2026-11-26），其后的首个正常增量帧（seq 1）才连通、即刻连通：事件
    序列 protocol_start → link_ready{ready True, waited_s≈0} → baseline → judge_window → …；
    status=completed、阶梯走完六档。基线采集桩取到的首帧既不是流首帧、也不是首个连通帧
    （等连通已把这两帧消费掉）；桩与后面的判据回调拿到的是同一条流
    （ctx['dut_serial_stream'][0] is 脚本化流，假驱动只被调一次，帧序号连续不回头）。"""
    frames = _frames_for_run()
    frames[0] = _frame(0, sent_delta=12345)
    stream = _ScriptedStream(frames)
    driver = _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    opened = _spy_open_dut_source(monkeypatch)
    ctx = _link_ctx(tmp_path, backend)

    started = time.monotonic()
    result = execute_gb42590_protocol(ctx)
    waited_total = time.monotonic() - started

    events = _read_events(tmp_path)
    assert _event_types(events)[:4] == _HEAD_TYPES
    link = events[1]
    assert link["ready"] is True
    assert 0.0 <= link["waited_s"] < 0.2
    assert waited_total < _DEFAULT_TIMEOUT_S
    assert result["status"] == "completed" and result["steps_executed"] == _LEVELS
    assert result["baseline"]["passed"] is True

    # 共享实例：首消费方写回原 ctx 的就是脚本化流（阶段③判据回调拉的是它）；驱动只开一次。
    assert ctx["dut_serial_stream"][0] is stream
    assert len(driver.calls) == 1
    # 基线采集拿到的不是真流，是它的借用视图（取帧透传真流）；采集收尾 close 的是视图。
    assert len(baseline_calls) == 1
    view = baseline_calls[0]["stream"]
    assert isinstance(view, protocol_module._BorrowedDutStream)
    assert view._stream is stream
    assert baseline_calls[0]["closed"] is True and stream.closed is False
    assert baseline_calls[0]["max_kpi_rows"] == _BASELINE_FRAMES
    # 等连通吃掉流首两帧（seq 0 只定计数基线、seq 1 连通）；基线桩取到的首帧是 seq 2。
    assert stream.pulled[0] == 0
    assert baseline_calls[0]["first"] == _LINK_READY_FRAMES != stream.pulled[0]
    assert baseline_calls[0]["n_rows"] == _BASELINE_FRAMES
    # 帧序号连续不回头：基线之后判据回调紧接着取（单实例——没有第二条流从头再来）。
    assert stream.pulled == list(
        range(_LINK_READY_FRAMES + _BASELINE_FRAMES + _LEVELS * _MIN_SAMPLES)
    )
    assert stream.next_calls == len(stream.pulled)  # 用例跑完流未被多取（未到终结）
    # _open_dut_source 在协议里被调两次（R181 的首消费方＋阶段③既有那次），两次返回同一条流；
    # 阶段③那次命中原 ctx 的缓存，驱动只被调一次。
    assert opened["streams"] == [stream, stream] and len(driver.calls) == 1


def test_r181_active_stream_idle_then_connected_waits(tmp_path, monkeypatch):
    """活跃流先空等约 0.3 秒（per_tick_idle 为真的 StopIteration）再给帧：第一帧只定计数
    基线、第二帧连通——link_ready.waited_s≈0.3 且 ready；基线照常放行、阶梯走完六档。"""
    stream = _ScriptedStream(_frames_for_run(), idle_s=_IDLE_S)
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)

    result = execute_gb42590_protocol(_link_ctx(tmp_path, backend))

    events = _read_events(tmp_path)
    assert _event_types(events)[:4] == _HEAD_TYPES
    link = events[1]
    assert link["ready"] is True
    assert _IDLE_S <= link["waited_s"] < _IDLE_S + _SLACK_S
    assert result["status"] == "completed" and result["steps_executed"] == _LEVELS
    assert result["baseline"]["passed"] is True and result["baseline"]["per_mean"] == 0.0
    assert len(baseline_calls) == 1 and baseline_calls[0]["first"] == _LINK_READY_FRAMES
    assert backend.start_calls == _LEVELS


def test_r181_never_connected_rejects_baseline_with_zero_emission(tmp_path, monkeypatch):
    """恒出 sent_delta=0 帧、dut.link_ready_timeout_s=0.3：事件 protocol_start →
    link_ready{ready False, waited_s≈0.3} → baseline{passed False, per_mean None, n_judged 0,
    stop_reason link_not_ready} → protocol_stop{status baseline_rejected, stopped_at None,
    steps_executed 0}；结果 status=baseline_rejected、baseline is None、comparable_levels 0、
    levels_scanned 0、stopped_early False、note 含 link_not_ready；backend.start_tx 零次；
    基线采集桩未被调用；events.jsonl 里没有 judge_window。"""
    stream = _ScriptedStream(endless=_no_delta_frame(0))
    driver = _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, backend)
    ctx["dut"]["link_ready_timeout_s"] = _SHORT_TIMEOUT_S

    started = time.monotonic()
    result = execute_gb42590_protocol(ctx)
    total = time.monotonic() - started

    events = _read_events(tmp_path)
    assert _event_types(events) == ["protocol_start", "link_ready", "baseline", "protocol_stop"]
    assert events[1]["ready"] is False
    assert _SHORT_TIMEOUT_S <= events[1]["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    # append_event 另补 ts／wallclock 两个时间戳键——按键断言。
    assert {key: events[2].get(key) for key in _NOT_READY_BASELINE} == _NOT_READY_BASELINE
    assert {key: events[3].get(key) for key in _NOT_READY_STOP} == _NOT_READY_STOP
    assert total < _DEFAULT_TIMEOUT_S
    assert result["status"] == "baseline_rejected"
    assert result["baseline"] is None and result["plan"] is None
    assert result["failure_levels"] == [] and result["steps_executed"] == 0
    assert result["stopped_at"] is None
    assert result["comparable_levels"] == 0 and result["levels_scanned"] == 0
    assert result["stopped_early"] is False
    assert "link_not_ready" in result["note"] and "0.3" in result["note"]
    assert backend.start_calls == 0
    assert baseline_calls == []
    assert len(driver.calls) == 1  # 判据源仍只开一次（首消费方），只是没等到连通帧


@pytest.mark.parametrize("terminated_upfront", [False, True], ids=["exhausts", "idle-false"])
def test_r181_terminated_stream_reports_not_ready_at_once(tmp_path, monkeypatch, terminated_upfront):
    """流一打开就终结（per_tick_idle 为假的 StopIteration）：立即 link_not_ready——
    waited_s 远小于缺省超时 20 秒，整轮远早于超时结束；零发射、不采基线。两种终结形态：
    行流耗尽后流把 per_tick_idle 翻 False；开流时即已是终态。"""
    stream = _ScriptedStream([])
    if terminated_upfront:
        stream.per_tick_idle = False
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)

    started = time.monotonic()
    result = execute_gb42590_protocol(_link_ctx(tmp_path, backend))
    total = time.monotonic() - started

    events = _read_events(tmp_path)
    assert _event_types(events) == ["protocol_start", "link_ready", "baseline", "protocol_stop"]
    assert events[1]["ready"] is False and events[1]["waited_s"] < 1.0
    assert events[2]["stop_reason"] == "link_not_ready"
    assert events[3]["status"] == "baseline_rejected"
    assert total < 3.0
    assert result["status"] == "baseline_rejected" and result["baseline"] is None
    assert result["levels_scanned"] == 0 and result["stopped_early"] is False
    assert backend.start_calls == 0 and baseline_calls == []


# ===========================================================================
# 超时取值与非法配置
# ===========================================================================
@pytest.mark.parametrize(
    "timeout_value, expected",
    [(None, 20.0), (0.3, 0.3), ("0.3", 0.3)],
    ids=["default-20", "explicit-0.3", "numeric-string"],
)
def test_r181_timeout_value_passed_to_wait_for_link_ready(
    tmp_path, monkeypatch, timeout_value, expected
):
    """超时取值：ctx 不带 dut.link_ready_timeout_s 时传给 wait_for_link_ready 的是 20.0；
    带 0.3 时传 0.3（数字串按场景校验口径宽容）。探针挂在协议模块的 wait_for_link_ready
    名字上、转调真函数。"""
    stream = _ScriptedStream(_frames_for_run())
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    seen = _spy_wait_for_link_ready(monkeypatch)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())
    if timeout_value is not None:
        ctx["dut"]["link_ready_timeout_s"] = timeout_value

    result = execute_gb42590_protocol(ctx)

    assert seen == [expected]
    assert result["status"] == "completed"


@pytest.mark.parametrize("bad", [0, "abc", True], ids=["zero", "non-numeric", "bool"])
def test_r181_invalid_timeout_rejected_before_any_event(tmp_path, monkeypatch, bad):
    """dut.link_ready_timeout_s 非法（0、"abc"、True）→ProtocolError（消息点名该键）；
    events.jsonl 不存在、backend.start_tx 零次、基线采集桩未被调用、假驱动未被调用、
    wait_for_link_ready 未被调用。"""
    stream = _ScriptedStream(_frames_for_run())
    driver = _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    seen = _spy_wait_for_link_ready(monkeypatch)
    ctx = _link_ctx(tmp_path, backend)
    ctx["dut"]["link_ready_timeout_s"] = bad

    with pytest.raises(ProtocolError) as excinfo:
        execute_gb42590_protocol(ctx)

    assert "link_ready_timeout_s" in str(excinfo.value)
    assert not os.path.exists(os.path.join(str(tmp_path), "events.jsonl"))
    assert backend.start_calls == 0
    assert baseline_calls == [] and driver.calls == [] and seen == []


# ===========================================================================
# sim 路径不等待
# ===========================================================================
def test_r181_sim_path_has_no_link_ready_and_opens_source_once(tmp_path, monkeypatch):
    """sim 路径（source=sim）：事件里没有 link_ready；wait_for_link_ready 未被调用；
    _open_dut_source 仍只被调用一次（既有次数——协议模块名字空间上的探针转调真函数）；
    串口驱动未被调用。sim 链路退化用按 jsr_db 出计数样本的假件（无干扰 → 不丢包）。"""
    import src.record_run_streams.record_run_streams as streams_module

    def _fake_sim(events, model_params=None, ctx=None, samples_per_event=3):
        seq = 0
        for event in events:
            err = 0 if float(event.get("jsr_db", -100.0)) < 0.0 else 5
            for _ in range(samples_per_event):
                yield {
                    "timestamp_ms": 1000.0 * seq,
                    "seq": seq,
                    "sent": 10,
                    "err": err,
                    "per_raw": err / 10,
                    "jsr_db": event.get("jsr_db"),
                }
                seq += 1

    for module in (protocol_module, streams_module):
        monkeypatch.setattr(module, "simulate_link_degradation", _fake_sim)

    opened: list[dict] = []
    real_open = protocol_module._open_dut_source

    def _spy_open(ctx, scenario):
        opened.append({"dut": dict(ctx["dut"])})
        return real_open(ctx, scenario)

    monkeypatch.setattr(protocol_module, "_open_dut_source", _spy_open)
    waits: list[float] = []

    def _forbidden_wait(*args, **kwargs):
        waits.append(args)
        raise AssertionError("sim 路径不得等待链路连通")

    monkeypatch.setattr(protocol_module, "wait_for_link_ready", _forbidden_wait)

    ctx = {
        "run_dir": str(tmp_path),
        "backend": _LazyTxBackend(),
        "scenario": _scenario(),
        "dut": {"source": "sim", "samples_per_event": _MIN_SAMPLES},
        "monitor": dict(_MONITOR_PARAMS),
        "link_power_db": -20.0,
        "sim_events": [
            {"type": "power_step", "jsr_db": -40.0, "ts": float(index)}
            for index in range(_LEVELS)
        ],
    }

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    types = _event_types(events)
    assert "link_ready" not in types
    assert types[0] == "protocol_start" and types[1] == "baseline"
    assert waits == [] and "dut_serial_stream" not in ctx
    assert len(opened) == 1
    assert result["status"] == "completed" and result["steps_executed"] == _LEVELS
# ===========================================================================
# 流的归属：真流归协议这一轮所有，基线采集只拿借用视图
# ===========================================================================
def test_r181_borrowed_view_members_pass_through_and_swallow_close():
    """借用视图直测（不经协议）：__iter__ 返回自身；__next__ 透传真流；per_tick_idle 每拍
    现读真流（真流翻 False 后视图随即读到 False）；close() 空操作——对视图 close 之后真流
    仍能 next()、且真流自身没有被关闭。"""
    stream = _ScriptedStream(_frames_for_run())
    view = protocol_module._BorrowedDutStream(stream)

    assert iter(view) is view
    assert next(view)["seq"] == 0 and stream.pulled == [0]
    assert view.per_tick_idle is True
    view.close()
    view.close()  # 幂等
    assert stream.closed is False
    assert next(view)["seq"] == 1  # 对视图 close 之后真流仍能 next()
    stream.per_tick_idle = False  # 真流转入终态
    assert view.per_tick_idle is False
    # 缺该属性的流：视图读 False（与消费方的 getattr 缺省一致）。
    bare = protocol_module._BorrowedDutStream(iter([_frame(0)]))
    assert bare.per_tick_idle is False
    assert next(bare)["seq"] == 0


def test_r181_baseline_capture_gets_view_and_real_stream_outlives_its_close(tmp_path, monkeypatch):
    """基线采集拿到的是视图、且对它 close 之后真流仍能 next()：桩按真采集的收尾对拿到
    的对象调 close()（calls 记下确实调了）；协议跑完后原 ctx 缓存的仍是真流（未被关闭），
    再对那份视图 close 一次，真流照样取得到帧。"""
    frames = _frames_for_run() + [_frame(len(_frames_for_run()) + index) for index in range(3)]
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    view = baseline_calls[0]["stream"]
    assert isinstance(view, protocol_module._BorrowedDutStream)
    assert baseline_calls[0]["closed"] is True  # 采集收尾确实对它调了 close()
    assert ctx["dut_serial_stream"][0] is stream  # 原 ctx 缓存的是真流
    assert stream.closed is False
    # 流首两帧给等连通（只定计数基线的那一帧＋首个连通帧），其后基线 10 帧、六档各 2 帧。
    assert len(stream.pulled) == (
        _LINK_READY_FRAMES + _BASELINE_FRAMES + _LEVELS * _MIN_SAMPLES
    )
    view.close()
    assert [next(stream)["seq"] for _ in range(3)] == list(
        range(len(frames) - 3, len(frames))
    )
    assert stream.closed is False


def test_r181_shared_stream_survives_baseline_capture_close(tmp_path, monkeypatch):
    """守卫（裁决一，2026-11-25）：基线桩复刻真实收尾（采完对拿到的流调 close()）时，
    阶梯各档 judge_window 的 n_frames 仍等于脚本给的帧数、comparable 为真，协议 completed
    且 comparable_levels==档数。改前（协议把真流直接交给基线采集）本例红在各档
    n_frames=0——流在基线收尾即被关闭，判据路一帧都取不到，协议却以 completed 收尾。"""
    stream = _ScriptedStream(_frames_for_run())
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, backend)

    result = execute_gb42590_protocol(ctx)

    assert baseline_calls[0]["closed"] is True  # 桩确实复刻了真采集的收尾关闭
    assert isinstance(baseline_calls[0]["stream"], protocol_module._BorrowedDutStream)
    events = _read_events(tmp_path)
    assert events[1]["type"] == "link_ready" and events[1]["ready"] is True
    windows = [
        event
        for event in events
        if event["type"] == "judge_window" and event["level_index"] is not None
    ]
    assert [window["n_frames"] for window in windows] == [_MIN_SAMPLES] * _LEVELS
    assert all(window["comparable"] is True for window in windows)
    assert result["status"] == "completed"
    assert result["comparable_levels"] == _LEVELS
    assert result["steps_executed"] == _LEVELS and result["stopped_at"] is None
    assert backend.start_calls == _LEVELS
    assert stream.closed is False
    assert stream.pulled == list(
        range(_LINK_READY_FRAMES + _BASELINE_FRAMES + _LEVELS * _MIN_SAMPLES)
    )


# ===========================================================================
# 静态注入源（lines）不等链路连通（裁决二）
# ===========================================================================
@pytest.mark.parametrize(
    "serial_config, waits",
    [
        ({"source": "lines"}, False),
        ({"source": "serial"}, True),
        ({}, True),  # 缺 source → 按 "serial"（与驱动 _validate_config 的缺省一致）
        ("lines", True),  # 不是 dict 的真值：按 "serial" 对待、不抛
        (["lines"], True),
        (None, True),
        ({"source": "LINES"}, True),  # 原样比对、不归一大小写（同驱动的选源比对）
    ],
    ids=["lines", "serial", "no-source", "non-dict-str", "non-dict-list", "none", "LINES"],
)
def test_r181_static_injection_source_does_not_wait_for_link(tmp_path, monkeypatch, serial_config, waits):
    """serial_config.source == "lines"（回放性质的静态注入源）不等链路连通：wait_for_link_ready
    不被调用、事件里没有 link_ready、判据源只在阶段③打开一次、基线采集自建自关另一条流
    （与 R181 之前一致）。其余形状（缺 source、None、不是 dict、大小写不同的 "LINES"）一律
    按真实串口对待——等连通；serial_config 不是 dict 也不抛。
    其中 {"source": "serial"} 与 {} 两个形状下协议的积压排空适用判定
    （_serial_backlog_source）为真，判据回调走 B92 的窗前排空（每档排空只留最近 5 帧）——
    帧脚本给足排空所需帧数，各档判据窗照常可比：本例同时覆盖「排空路径＋基线前等连通」。"""
    made: list[_ScriptedStream] = []
    run_frames = _frames_for_run()
    # 排空余量：每档排空至多取 keep×3＋1＝16 帧（keep=_DRAIN_KEEP_FRAMES=5），六档之外再留富余。
    spare = [_frame(len(run_frames) + index) for index in range(_LEVELS * 16 + 8)]

    def _factory():
        made.append(_ScriptedStream(run_frames + spare))
        return made[-1]

    driver = _use_fake_driver(monkeypatch, _factory)
    waits_seen: list[float] = []
    real_wait = protocol_module.wait_for_link_ready
    monkeypatch.setattr(
        protocol_module,
        "wait_for_link_ready",
        lambda dut_iter, timeout_s=20.0: (waits_seen.append(timeout_s), real_wait(dut_iter, timeout_s))[1],
    )
    opened = _spy_open_dut_source(monkeypatch)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())
    ctx["dut"] = {"source": "nrf24", "serial_config": serial_config}

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    types = [event["type"] for event in events]
    assert result["status"] == "completed", result["note"]
    assert result["steps_executed"] == _LEVELS
    assert result["comparable_levels"] == _LEVELS
    if waits:
        assert waits_seen == [_DEFAULT_TIMEOUT_S]
        assert "link_ready" in types
        assert len(opened["streams"]) == 2  # 连通等待的首消费方＋阶段③既有那次
        assert len(driver.calls) == 1 and len(made) == 1
        assert isinstance(baseline_calls[0]["stream"], protocol_module._BorrowedDutStream)
    else:
        assert waits_seen == [] and "link_ready" not in types
        assert types[:3] == ["protocol_start", "baseline", "judge_window"]
        assert len(opened["streams"]) == 1  # 判据源只在阶段③打开一次
        assert len(driver.calls) == 2 and len(made) == 2  # 基线采集自建一条、阶段③再建一条
        assert not isinstance(baseline_calls[0]["stream"], protocol_module._BorrowedDutStream)
        # 基线采集用的是它自建的那条流（取了基线帧），阶段③用的是另一条（帧从头）。
        assert len(made[0].pulled) == _BASELINE_FRAMES
        assert made[0].closed is True  # 采集收尾关的是它自建的那条
        assert made[1].pulled[: _MIN_SAMPLES] == [0, 1]
        assert "dut_serial_stream" in ctx  # 阶段③的首消费方写回原 ctx
        assert ctx["dut_serial_stream"][0] is made[1]


def test_r181_dut_without_serial_config_key_waits_for_link(tmp_path, monkeypatch):
    """dut 不带 serial_config 键（既有夹具的常见形态）：按真实串口对待——等连通、落
    link_ready。"""
    stream = _ScriptedStream(_frames_for_run())
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    seen = _spy_wait_for_link_ready(monkeypatch)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())
    assert "serial_config" not in ctx["dut"]

    result = execute_gb42590_protocol(ctx)

    assert seen == [_DEFAULT_TIMEOUT_S]
    assert result["status"] == "completed"
    assert _event_types(_read_events(tmp_path))[1] == "link_ready"


# ===========================================================================
# 主会话补（B101 批间门处置，2026-11-26；对抗审查 A8／C2）：拒收路径的关流方
# ===========================================================================
def test_r181_rejected_link_closes_real_stream_and_clears_cache(tmp_path, monkeypatch):
    """链路未连通而拒收：这条真流是协议在等连通之前打开的，后面再没有消费方——改前这条
    路径根本不开流，所以由协议在返回前关掉它（驱动的 close() 停读线程并关串口），并把
    ctx 上的缓存清回 None（run_demo 的惰性占位口径）。恰好关一次。"""
    stream = _ScriptedStream(endless=_no_delta_frame(0))
    _use_fake_driver(monkeypatch, stream)
    closes: list[int] = []
    real_close = stream.close
    monkeypatch.setattr(stream, "close", lambda: (closes.append(1), real_close()))
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())
    ctx["dut"]["link_ready_timeout_s"] = _SHORT_TIMEOUT_S

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "baseline_rejected" and "link_not_ready" in result["note"]
    assert stream.closed is True and len(closes) == 1
    assert ctx["dut_serial_stream"] is None
    assert baseline_calls == []


def test_r181_baseline_rejected_closes_real_stream(tmp_path, monkeypatch):
    """基线不放行而拒收（真串口形态：等连通之后基线窗读数超阈）：协议返回前关掉真流
    并清缓存。基线采集收尾关的只是借用视图——真流是被协议关的，不是被采集关的：关流
    发生在基线采集之后（采集记录里的对象仍能对它调 close 而不影响这次判定）。"""
    frames = [_frame(index) for index in range(_LINK_READY_FRAMES)] + [
        _frame(index + _LINK_READY_FRAMES, 0.5) for index in range(_BASELINE_FRAMES)
    ]
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    backend = _LazyTxBackend()
    ctx = _link_ctx(tmp_path, backend)

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "baseline_rejected"
    assert result["baseline"]["stop_reason"] == "baseline_per_exceeded"
    assert len(baseline_calls) == 1 and baseline_calls[0]["n_rows"] == _BASELINE_FRAMES
    assert stream.closed is True
    assert ctx["dut_serial_stream"] is None
    assert backend.start_calls == 0


def test_r181_normal_completion_leaves_real_stream_open(tmp_path, monkeypatch):
    """正常走完阶梯：协议不关真流（留给 run_demo 的录制阶段等后续消费方，沿既有）；ctx
    缓存里仍是那条真流。"""
    frames = _frames_for_run()
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "completed"
    assert stream.closed is False
    assert ctx["dut_serial_stream"][0] is stream


def test_r181_lines_source_rejection_is_not_closed_by_protocol(tmp_path, monkeypatch):
    """静态注入源（声明 lines）的基线拒收：协议没有提前打开流、不替它关——基线采集自建的
    那条流由采集收尾关闭（既有），关它的只有采集这一次；事件里没有 link_ready。"""
    stream = _ScriptedStream([_frame(index, 0.5) for index in range(_BASELINE_FRAMES)])
    driver = _use_fake_driver(monkeypatch, stream)
    closes: list[int] = []
    real_close = stream.close
    monkeypatch.setattr(stream, "close", lambda: (closes.append(1), real_close()))
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, _LazyTxBackend())
    ctx["dut"] = {"source": "nrf24", "serial_config": {"source": "lines"}}

    result = execute_gb42590_protocol(ctx)

    assert result["status"] == "baseline_rejected"
    assert len(driver.calls) == 1  # 只有基线采集自建的那一次；协议没有为等连通再开流
    assert baseline_calls[0]["closed"] is True and len(closes) == 1
    assert stream.closed is True
    assert _event_types(_read_events(tmp_path)) == [
        "protocol_start", "baseline", "judge_window", "protocol_stop",
    ]


# ===========================================================================
# 陈旧突发（B105·R182 判据加固的协议级见证，2026-11-26）
# 主会话零发射真串口预演实测：开串口瞬间先到一段“陈旧突发”——同一条 KPI 行重复几百遍
# （约 5.4 KB），流首帧带绝对计数；之后才是板子的复位横幅与正常帧，复位后的第一个真实帧
# 计数回退、驱动标 per_note=counter_reset。改前流首帧（绝对计数）恰好满足连通判据，
# 18 毫秒就判“已连通”，随后的基线窗被突发里增量 0 的不可判帧填满而拒收。
# ===========================================================================
#: 陈旧突发里重复的 KPI 行数（现场同一条行重复几百遍；这里取有代表性的 20）。
_STALE_BURST_ROWS = 20
#: 流首帧的绝对计数（驱动流首基线取 0：首帧增量即其绝对读数）。
_ABS_COUNT = 12345


def _counter_reset_frame(seq: int, sent_delta: int) -> dict:
    """复位后计数回退的那一帧：per_note=counter_reset、sent_delta 为负增量原值、不可判
    （per_raw None）——镜像 drive_nrf24_link 的计数回退窗。"""
    frame = _frame(seq, 0.0, sent_delta=sent_delta)
    frame.update(per_raw=None, per_note="counter_reset", lost_delta=0)
    return frame


def _stale_burst_head(reset_sent_delta: int) -> list[dict]:
    """陈旧突发到复位帧为止的帧：流首帧带绝对计数、其后 20 帧是重复的同一条 KPI 行
    （增量 0、no_delta）、末尾是复位后计数回退的那一帧（sent_delta 取 reset_sent_delta——
    sent 回退时是负增量原值；lost／retries 回退而 sent 仍涨时是正增量，注记同为
    counter_reset，镜像 drive_nrf24_link 的计数回退窗）。"""
    head = [_frame(0, sent_delta=_ABS_COUNT)] + [
        _no_delta_frame(seq) for seq in range(1, 1 + _STALE_BURST_ROWS)
    ]
    head.append(_counter_reset_frame(len(head), sent_delta=reset_sent_delta))
    return head


def _run_frames_after(frames: list[dict]) -> list[dict]:
    """在 frames 之后续上基线 10 帧（读数 0）与六档各 2 帧，序号接续全流。"""
    frames = list(frames)
    for _ in range(_BASELINE_FRAMES):
        frames.append(_frame(len(frames)))
    for _ in range(_LEVELS * _MIN_SAMPLES):
        frames.append(_frame(len(frames)))
    return frames


@pytest.mark.parametrize(
    "reset_sent_delta", [25 - _ABS_COUNT, 25], ids=["reset-negative", "reset-positive"]
)
def test_r182_stale_burst_then_connected_baseline_not_filled_by_burst(
    tmp_path, monkeypatch, reset_sent_delta
):
    """陈旧突发后连通：流首帧绝对计数、其后 20 帧增量 0、一帧 counter_reset（负增量原值；
    另一例取正增量——sent 仍涨、lost 回退的形态）、再往后才是正常帧——等连通在突发之后
    的首个干净增量帧（第 23 帧）上判连通，基线窗 10 帧全是突发之后的正常帧（n_judged 10、
    per_mean 0）→ 基线放行、阶梯走完六档。复位帧带正增量时也不得被判连通（计数回退窗的
    计数器在回退）。
    改前（流首帧可作连通帧）：流首帧假连通，基线窗 10 帧全被突发里增量 0 的不可判帧填满
    ——n_judged 0、基线拒收（本例红在 status）。"""
    head = _stale_burst_head(reset_sent_delta)
    connected_seq = len(head)  # 突发之后首个干净增量帧：等连通在它上面判连通
    frames = _run_frames_after(head + [_frame(connected_seq)])
    stream = _ScriptedStream(frames)
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)

    ctx = _link_ctx(tmp_path, backend)

    started = time.monotonic()
    result = execute_gb42590_protocol(ctx)
    total = time.monotonic() - started

    events = _read_events(tmp_path)
    assert _event_types(events)[:4] == _HEAD_TYPES
    assert events[1]["ready"] is True and 0.0 <= events[1]["waited_s"] < 0.2
    assert total < _DEFAULT_TIMEOUT_S
    assert result["status"] == "completed" and result["steps_executed"] == _LEVELS
    assert result["baseline"]["passed"] is True
    # 基线窗 10 帧全部可判、读数全 0——没有一帧是突发里的不可判帧。
    assert result["baseline"]["n_judged"] == _BASELINE_FRAMES
    assert result["baseline"]["n_samples"] == _BASELINE_FRAMES
    assert result["baseline"]["per_mean"] == 0.0
    assert result["comparable_levels"] == _LEVELS
    # 等连通共消费 23 帧（流首帧 1＋突发 20＋复位帧 1＋连通帧 1）：基线从突发之后的正常帧起。
    assert len(baseline_calls) == 1
    assert baseline_calls[0]["first"] == connected_seq + 1
    assert baseline_calls[0]["n_rows"] == _BASELINE_FRAMES
    assert stream.pulled[: connected_seq + 1] == list(range(connected_seq + 1))
    assert stream.pulled == list(range(len(frames)))  # 序号连续不回头
    assert stream.next_calls == len(stream.pulled)
    assert backend.start_calls == _LEVELS
    assert stream.closed is False  # 正常走完阶梯：协议不关真流（沿既有）
    assert ctx["dut_serial_stream"][0] is stream


def test_r182_stream_ending_after_first_frame_is_not_ready_at_once(tmp_path, monkeypatch):
    """流首帧带绝对计数（注记干净）、之后流即终结：流首帧不作连通帧——立即 link_ready{ready
    False}、baseline link_not_ready、protocol_stop baseline_rejected；零发射、不采基线，这条
    真流由协议关掉。改前（流首帧可作连通帧）：link_ready.ready True，随后基线采集拿到空窗。
    """
    stream = _ScriptedStream([_frame(0, sent_delta=_ABS_COUNT)])
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)

    started = time.monotonic()
    result = execute_gb42590_protocol(_link_ctx(tmp_path, backend))
    total = time.monotonic() - started

    events = _read_events(tmp_path)
    assert _event_types(events) == ["protocol_start", "link_ready", "baseline", "protocol_stop"]
    assert events[1]["ready"] is False and 0.0 <= events[1]["waited_s"] < 1.0
    assert total < 3.0  # 流一终结就收尾，没有白等到缺省超时 20 秒
    assert {key: events[2].get(key) for key in _NOT_READY_BASELINE} == _NOT_READY_BASELINE
    assert {key: events[3].get(key) for key in _NOT_READY_STOP} == _NOT_READY_STOP
    assert result["status"] == "baseline_rejected" and result["baseline"] is None
    assert result["levels_scanned"] == 0 and result["stopped_early"] is False
    assert "link_not_ready" in result["note"]
    assert backend.start_calls == 0 and baseline_calls == []
    assert stream.pulled == [0]  # 只交出过流首帧
    assert stream.closed is True


def test_r182_stale_burst_without_fresh_frames_is_link_not_ready(tmp_path, monkeypatch):
    """陈旧突发之后链路一直没通（恒出增量 0 帧）、dut.link_ready_timeout_s=0.3：突发里没有
    一帧被判连通——到截止 link_ready{ready False, waited_s≈0.3}、stop_reason link_not_ready；
    基线采集桩未被调用、零发射。改前（流首帧可作连通帧）：流首帧假连通，随后的基线窗被
    突发帧填满而拒收——误报成基线拒收、link_ready.ready True（本例红在 ready）。"""
    stream = _ScriptedStream([_frame(0, sent_delta=_ABS_COUNT)], endless=_no_delta_frame(0))
    _use_fake_driver(monkeypatch, stream)
    backend = _LazyTxBackend()
    baseline_calls: list[dict] = []
    _stub_baseline(monkeypatch, baseline_calls)
    ctx = _link_ctx(tmp_path, backend)
    ctx["dut"]["link_ready_timeout_s"] = _SHORT_TIMEOUT_S

    result = execute_gb42590_protocol(ctx)

    events = _read_events(tmp_path)
    assert _event_types(events) == ["protocol_start", "link_ready", "baseline", "protocol_stop"]
    assert events[1]["ready"] is False
    assert _SHORT_TIMEOUT_S <= events[1]["waited_s"] < _SHORT_TIMEOUT_S + _SLACK_S
    assert events[2]["stop_reason"] == "link_not_ready"
    assert events[3]["status"] == "baseline_rejected"
    assert result["status"] == "baseline_rejected" and result["baseline"] is None
    assert result["steps_executed"] == 0 and result["comparable_levels"] == 0
    assert backend.start_calls == 0 and baseline_calls == []
    assert len(stream.pulled) > 1 + _STALE_BURST_ROWS  # 等连通一直在取帧、直到截止
