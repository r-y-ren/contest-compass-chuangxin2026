"""_make_failure_cb window 模式单测（R173，演进轮⑭ B97 波 C1；主会话两次勘正后修订）：真实
start_level_emission/stop_level_emission 配在途假发射后端与脚本化 DUT 流——真串口积压源
窗前排空到当下（drain_backlog=True 时 _drain_queue 恰调一次、keep=0；以等待时长判新旧：
旧帧即刻可取一帧不留，等来的那一帧新鲜帧计入判据窗，窗里全是发射起点之后到达的新鲜帧）／
静态注入流不排空／恰好拉满 min_samples（不多拉）／窗内每轮迭代 tick（拉到帧轮与空等重试轮
都算）／发射覆盖整个判据窗（首末帧取帧时发射线程都在途，回调返回后已停）／判定同口径（与
burst 同帧同结果）／拉帧异常先停发射再原样上抛／窗内发射中断→BackendError(
tx_aborted_in_window)／burst 模式零变（仍只留最近 keep 帧、不 tick）；另有 _drain_queue 的
keep=0 口径直测（真实 serial_queue_lines 下的等帧判别／保守丢弃／安全上限／keep 域校验）。

本文件只做 R173 的「窗前排空到当下＋窗内 tick＋finally 先停发射」三点；judge_window 事件与可判帧
门槛自演进轮⑭ B99 起已落地（见 test_r174_judge_window.py），本文件只把回调返回形状的断言如实
更新为四键；失效仅首次记录归后续批次，本文件不涉。判据样本照 test_execute_gb42590_protocol 的 sim 写法
（power_step 事件 jsr_db 直给，经真实 simulate_link_degradation 产出，每事件一样本）。
无硬件：发射后端为在途假件（发射线程内同步消费块迭代器，仿 B210 形态——sim 惰性后端的
发射线程起后即退，「线程在途」不是它的活性判据，本文件不以它作 sim 的见证）。
state 三键按主会话裁定的接线契约写入：emission_mode／level_handle（真实 start_level_emission
的句柄）／tap_tick。发射区间状态是 record_emission_span 的模块级单一状态：用例之间经
autouse fixture 在锁内置回 None。等待一律带超时；用完的线程经 finally 收干净。
"""
from __future__ import annotations

import queue
import threading
import time

import numpy as np
import pytest

from src.execute_gb42590_protocol import execute_gb42590_protocol as protocol_module
from src.execute_gb42590_protocol.execute_gb42590_protocol import (
    _drain_queue,
    _make_failure_cb,
)
from src.execute_gb42590_protocol.start_level_emission import start_level_emission
from src.manage_backend_registry.register_backend import BackendError
from src.shared import record_emission_span as span_module
from src.shared.start_serial_line_reader import serial_queue_lines
from src.simulate_link_degradation.simulate_link_degradation import (
    simulate_link_degradation,
)

#: 判据窗帧数（与 test_execute_gb42590_protocol._serial_state 同值）。
_MIN_SAMPLES = 10
#: 健康／退化档的 JSR（dB）：悬崖模型缺省参数下 per_raw 分别为 0.0／1.0（sent=10）。
_HEALTHY_JSR_DB = -40.0
_DEGRADED_JSR_DB = 20.0
#: 每档判据记录（ladder 传给 failure_cb 的档记录形状）。
_RECORD = {"step": 0, "target_db": -25.0}
#: 假发射后端逐块节拍（秒）：块数有界、每块发送时刻可辨。
_TX_PACE_S = 0.001
#: 线程 join 上限（秒）——正常退出在毫秒级；到顶即判"置停旗后未收尾"。
_JOIN_S = 5.0
#: 轮询等待上限（秒）。
_WAIT_S = 5.0
#: e 例冻结时钟的 monotonic 读数（秒）。
_FROZEN_MONOTONIC_S = 1_000_000.0
#: a 例的积压旧帧数（基线段 2 帧/秒的量级）。
_BACKLOG_FRAMES = 30
#: 类串口流里首帧新鲜帧的等待时长（秒）：远高于判别阈 _WINDOW_DRAIN_FRESH_WAIT_S
#: （0.05s），必被判为「等过才到」的新鲜帧。
_FRESH_WAIT_S = 0.15
#: 类串口流里其后各帧新鲜帧的到达间隔（秒）。
_FRESH_PERIOD_S = 0.01
#: 类串口流 __next__ 内模拟等待的上限（秒）——等待由到达时刻表界定，此处只是护栏。
_MAX_FRAME_WAIT_S = 1.0
#: 真实 serial_queue_lines 用例：第一条新行在排空开始约多久后入队、第二条再隔多久。
_REAL_FIRST_LINE_DELAY_S = 0.2
_REAL_SECOND_LINE_GAP_S = 0.5
#: 真实 serial_queue_lines 用例的排空耗时上界（秒）：首行 0.2s 到、次行 0.7s 到——
#: 耗时明显小于 0.45s 即证明排空拿到首行就返回、没有停下来继续吃等来的行。
_REAL_DRAIN_MAX_S = 0.45


def _iq() -> np.ndarray:
    """确定性 IQ 块（16 样本 complex64；与同目录 start/stop_level_emission 用例同款）。"""
    index = np.arange(16)
    return (index + 1j * index[::-1]).astype(np.complex64)


def _sim_frames(*jsr_db: float) -> list[dict]:
    """sim 口径判据样本：每个实参一个 power_step 事件（jsr_db 直给），经真实
    simulate_link_degradation 产出一样本（sent=10、err=round(per×10)）。"""
    events = [
        {"type": "power_step", "jsr_db": jsr, "ts": float(index)}
        for index, jsr in enumerate(jsr_db)
    ]
    return list(simulate_link_degradation(events, samples_per_event=1))


def _wait_until(predicate, timeout_s: float) -> bool:
    """带超时的轮询等待（绝不无限阻塞）：谓词为真→True，到时仍假→False。"""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.0005)
    return True


def _state(stream, **extra) -> dict:
    """判据状态（键集照 test_execute_gb42590_protocol._serial_state，source 取 sim）。"""
    state = {
        "dut_iter": stream,
        "source": "sim",
        "min_samples": _MIN_SAMPLES,
        "threshold": 0.10,
        "failure": None,
        "kpi_rows": [],
        "kpi_sink": None,
    }
    state.update(extra)
    return state


def _release(tx: dict) -> None:
    """收尾（幂等，可放 finally，自身不抛）：置停旗→带超时 join——用完的线程收干净。
    不经 stop_level_emission：handle['stop_result'] 是否写下只归回调。"""
    tx["stop_event"].set()
    tx["handle"]["thread"].join(timeout=_JOIN_S)


def _in_flight(handle: dict, stop_event: threading.Event):
    """「发射是否在途」探针：发射线程仍在途且停旗未置。"""
    return lambda: handle["thread"].is_alive() and not stop_event.is_set()


def _snapshot(tx: dict, state: dict) -> dict:
    """回调刚返回（或刚上抛）、测试收尾之前的发射现场：「已停发射」只归回调，而
    _release 自己也会置停旗并 join——故停旗／线程／stop_result／句柄的读数须在
    _release 之前取证（stop_result 缺键记 None）。"""
    handle = tx["handle"]
    stop_result = handle.get("stop_result")
    return {
        "stop_set": tx["stop_event"].is_set(),
        "alive": handle["thread"].is_alive(),
        "stop_result": None if stop_result is None else dict(stop_result),
        "tx_error": handle["state"]["error"],
        "level_handle": state.get("level_handle"),
    }


def _spy_drain(monkeypatch) -> list[tuple]:
    """在协议模块的 _drain_queue 名字上挂探针（仍转调真函数）——返回调用记录列表。"""
    calls: list[tuple] = []
    real = protocol_module._drain_queue

    def _spy(stream, keep=protocol_module._DRAIN_KEEP_FRAMES):
        calls.append((stream, keep))
        return real(stream, keep=keep)

    monkeypatch.setattr(protocol_module, "_drain_queue", _spy)
    return calls


class _FrozenClock:
    """e 例给协议模块用的假 time（monkeypatch 协议模块的 time 名字，不碰全局）：monotonic
    恒返回定值——判据样本盖戳由此确定，两次运行的 kpi_rows 可逐行 ==；其余属性转真 time。"""

    @staticmethod
    def monotonic() -> float:
        return _FROZEN_MONOTONIC_S

    def __getattr__(self, name: str):
        return getattr(time, name)


class _Tick:
    """计数的 tap_tick：记调用次数；探针在位时另记每次调用时发射是否在途。"""

    def __init__(self) -> None:
        self.calls = 0
        self.in_flight: list[bool] = []
        self._probe = None  # Callable[[], bool] | None

    def watch(self, probe) -> None:
        """挂上「发射是否在途」探针（起发射之后、调回调之前挂）。"""
        self._probe = probe

    def __call__(self) -> None:
        self.calls += 1
        if self._probe is not None:
            self.in_flight.append(bool(self._probe()))


class _TxBackend:
    """在途假发射后端（B210 同步形态）：start_tx 在发射线程内同步消费块迭代器，记下
    每块的发送时刻（主机单调毫秒），逐块节拍 pace_s。trip 置位后的下一块上抛 error
    （窗内发射中断的载体——绊线由用例在判据窗进行中拉）。"""

    def __init__(
        self, pace_s: float = _TX_PACE_S, error: BaseException | None = None
    ) -> None:
        self.pace_s = pace_s
        self.error = error
        self.calls = 0
        self.trip = threading.Event()
        self.failed = threading.Event()  # start_tx 带错退出
        self.returned = threading.Event()  # start_tx 已返回（正常收尾或带错）
        self._lock = threading.Lock()
        self._sent_times_ms: list[float] = []

    @property
    def sent_times_ms(self) -> list[float]:
        """每块发送时刻（主机单调毫秒）的快照。"""
        with self._lock:
            return list(self._sent_times_ms)

    @property
    def consumed(self) -> int:
        """已送出的块数。"""
        with self._lock:
            return len(self._sent_times_ms)

    def start_tx(self, iq_blocks) -> dict:
        self.calls += 1
        try:
            for _block in iq_blocks:
                if self.pace_s > 0:
                    time.sleep(self.pace_s)
                with self._lock:
                    self._sent_times_ms.append(time.monotonic() * 1000.0)
                if self.trip.is_set() and self.error is not None:
                    raise self.error
        except BaseException:
            self.failed.set()
            raise
        finally:
            self.returned.set()
        return {}


class _ScriptedDutStream:
    """脚本化 DUT 帧流：按序产出预置样本，记下每次取帧的现场。

    - per_tick_idle 缺省 False（sim/lines 生成源语义：耗尽即终态）；给了 idle_every
      则置 True 并每逢第 idle_every 次 next() 抛 StopIteration（仿串口源「本 tick
      无帧」——空等重试轮的载体）；
    - raise_at=k：取第 k 帧（0 起）时上抛 error（拉帧异常的载体）；
    - 每取到一帧记一条 pull_log：(帧序号, 取帧时刻 ms, 发射是否在途, 发射已送块数)
      ——在途与否／块数分别问 tx_in_flight／tx_progress（测试起发射后挂上）；
    - tx_progress 在位时，非首帧取帧前先等发射自上一帧起至少又送出一块（带超时）
      ——「发射覆盖整个窗、窗内一直在发」的确定性见证；
    - on_pull(index)：每取到一帧、交出之前回调一次（窗内绊发射后端用）。
    """

    def __init__(
        self,
        frames,
        *,
        idle_every: int | None = None,
        raise_at: int | None = None,
        error: BaseException | None = None,
    ) -> None:
        self._frames = list(frames)
        self.idle_every = idle_every
        self.per_tick_idle = idle_every is not None
        self.raise_at = raise_at
        self.error = error
        self.on_pull = None  # Callable[[int], None] | None
        self.tx_in_flight = None  # Callable[[], bool] | None
        self.tx_progress = None  # Callable[[], int] | None
        self.next_calls = 0  # __next__ 被调次数（含空等轮与上抛的那一次）
        self.idle_rounds = 0  # 抛 StopIteration（本 tick 无帧）的轮数
        self.pulled: list[dict] = []  # 已交出的帧（按序）
        self.pull_log: list[tuple[int, float, bool, int]] = []
        self._sent_at_last_pull = 0

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.next_calls += 1
        if self.idle_every is not None and self.next_calls % self.idle_every == 0:
            self.idle_rounds += 1
            raise StopIteration  # 本 tick 无帧（流未终）
        index = len(self.pulled)
        if index >= len(self._frames):
            raise StopIteration  # 帧尽
        if self.raise_at is not None and index == self.raise_at:
            raise self.error
        progress, sent = self.tx_progress, 0
        if progress is not None:
            if self.pull_log and not _wait_until(
                lambda: progress() > self._sent_at_last_pull, _WAIT_S
            ):
                raise AssertionError(f"取第 {index} 帧前发射未再送出新块")
            sent = progress()
        probe = self.tx_in_flight
        in_flight = bool(probe()) if probe is not None else False
        self.pull_log.append((index, time.monotonic() * 1000.0, in_flight, sent))
        self._sent_at_last_pull = sent
        if self.on_pull is not None:
            self.on_pull(index)
        self.pulled.append(self._frames[index])
        return self._frames[index]


class _QueuedDutStream:
    """类串口帧流（真串口积压源的载体，按到达时刻供帧）：排队中的积压旧帧即刻可取；
    新鲜帧各有到达时刻——以首次 next() 为时刻原点，第 j 帧新鲜帧在其 first_delay_s＋
    j×period_s 之后到达，__next__ 等到到达时刻才返回（至多等 _MAX_FRAME_WAIT_S）；
    没有排定帧时抛 StopIteration 且 per_tick_idle 保持 True。记下每次 next() 的去向：
    被取走的旧帧／新鲜帧（按序）与每帧新鲜帧是在第几次 next() 被取走的。"""

    per_tick_idle = True

    def __init__(
        self, backlog, fresh, *, first_delay_s: float, period_s: float
    ) -> None:
        self._backlog = list(backlog)
        self._fresh = list(fresh)
        self._first_delay_s = first_delay_s
        self._period_s = period_s
        self._origin: float | None = None  # 首次 next() 的时刻（到达时刻表的原点）
        self.next_calls = 0  # __next__ 被调次数（含空等轮）
        self.idle_rounds = 0  # 抛 StopIteration（没有排定帧）的轮数
        self.old_taken: list[dict] = []  # 被取走的积压旧帧（按序）
        self.fresh_taken: list[dict] = []  # 被取走的新鲜帧（按序）
        self.fresh_call_numbers: list[int] = []  # 各帧新鲜帧在第几次 next() 被取走

    @property
    def fresh_left(self) -> int:
        """排定了但仍未被取走的新鲜帧数。"""
        return len(self._fresh) - len(self.fresh_taken)

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.next_calls += 1
        if self._origin is None:
            self._origin = time.monotonic()
        if self._backlog:
            self.old_taken.append(self._backlog.pop(0))
            return self.old_taken[-1]
        index = len(self.fresh_taken)
        if index >= len(self._fresh):
            self.idle_rounds += 1
            raise StopIteration  # 没有排定帧：本 tick 无帧（per_tick_idle 保持 True）
        arrival = self._origin + self._first_delay_s + index * self._period_s
        wait = arrival - time.monotonic()
        if wait > 0:
            time.sleep(min(wait, _MAX_FRAME_WAIT_S))  # 等到到达时刻才可取
        self.fresh_taken.append(self._fresh[index])
        self.fresh_call_numbers.append(self.next_calls)
        return self._fresh[index]


class _FloodStream:
    """持续有帧的流（无限产出）：每次 next() 吐一帧并计数——「活跃洪泛」的载体。"""

    def __init__(self) -> None:
        self.next_calls = 0

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.next_calls += 1
        return {"per_raw": 0.0}


def _open_window(
    frames=None,
    *,
    mode: str = "window",
    drain_backlog: bool = False,
    tap_tick=None,
    tx_error: BaseException | None = None,
    stream=None,
    **stream_kwargs,
) -> tuple[dict, object, dict, object]:
    """按接线方口径开一档 window 判据：真实 start_level_emission 起循环发射（在途假
    后端）→ 句柄挂 state['level_handle']，模式键与 tap_tick 写入 state。

    返回 (state, cb, tx, stream)；tx={'handle', 'stop_event', 'backend', 't0'}（t0＝
    发射起点，主机单调毫秒）。tx_error＝假后端被绊后上抛的异常（窗内发射中断用）；
    stream 直给时用它当 DUT 流（否则按 frames 另建脚本化流）。用例须在 finally 里经
    _release(tx) 收线程。
    """
    if stream is None:
        stream = _ScriptedDutStream(frames, **stream_kwargs)
    state = _state(stream)
    state["emission_mode"] = mode
    state["tap_tick"] = tap_tick
    if drain_backlog:
        state["drain_backlog"] = True

    backend = _TxBackend(error=tx_error)
    stop_event = threading.Event()
    handle, t0 = start_level_emission("window", backend, _iq(), stop_event)
    state["level_handle"] = handle
    stream.tx_in_flight = _in_flight(handle, stop_event)
    tx = {"handle": handle, "stop_event": stop_event, "backend": backend, "t0": t0}
    return state, _make_failure_cb(state), tx, stream


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把发射区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


@pytest.mark.parametrize("mode", ["window", " Window "], ids=["window", "normalized"])
def test_failure_cb_window_drains_serial_backlog_before_pulling(monkeypatch, mode):
    """a)（主会话两次勘正后改写）真串口积压源（drain_backlog=True）的 window 模式，类串口流
    按真实节奏供帧：30 帧旧帧即刻可取，新鲜帧按到达时刻才可取（首帧在首次取帧 0.15s 后
    到达、之后每 0.01s 一帧），没有排定帧时抛 StopIteration 且 per_tick_idle=True。断言：
    _drain_queue 恰被调一次且 keep=0；判据窗 10 帧全是新鲜帧——首帧是排空时等来的那一帧
    （第 31 次 next()，窗内第 1 行），其余 9 帧由拉帧循环取得；旧帧一帧不在窗里（jsr_db
    逐帧互异，充当 kpi 行上的 seq 代理）；新鲜帧不多拉（排定 12 帧，只取 10 帧）。"""
    drain_calls = _spy_drain(monkeypatch)
    old_jsrs = [_HEALTHY_JSR_DB + 0.1 * i for i in range(_BACKLOG_FRAMES)]
    fresh_jsrs = [_DEGRADED_JSR_DB + 0.1 * j for j in range(_MIN_SAMPLES + 2)]
    frames = _sim_frames(*(old_jsrs + fresh_jsrs))  # seq 0–29＝旧帧，其后＝新鲜帧
    old_frames, fresh_frames = frames[:_BACKLOG_FRAMES], frames[_BACKLOG_FRAMES:]
    stream = _QueuedDutStream(
        old_frames, fresh_frames, first_delay_s=_FRESH_WAIT_S, period_s=_FRESH_PERIOD_S
    )
    state, cb, tx, _ = _open_window(mode=mode, drain_backlog=True, stream=stream)

    try:
        verdict = cb(_RECORD)
        after = _snapshot(tx, state)
    finally:
        _release(tx)

    assert drain_calls == [(stream, 0)]  # 恰一次、keep=0
    assert stream.old_taken == old_frames
    assert stream.fresh_taken == fresh_frames[:_MIN_SAMPLES]
    assert stream.fresh_left == 2
    assert stream.idle_rounds == 0
    # 新鲜帧在第 31–40 次 next() 被取走：第 31 次是排空的最后一次调用（等了 0.15s 才到），
    # 取到的那帧由 _drain_queue 交还、成为窗内第 1 帧；其后 9 次是拉帧循环。
    assert stream.fresh_call_numbers == [
        _BACKLOG_FRAMES + 1 + j for j in range(_MIN_SAMPLES)
    ]
    assert stream.next_calls == _BACKLOG_FRAMES + _MIN_SAMPLES
    row_jsrs = [row["jsr_db"] for row in state["kpi_rows"]]
    assert row_jsrs == [frame["jsr_db"] for frame in fresh_frames[:_MIN_SAMPLES]]
    assert not set(row_jsrs) & {frame["jsr_db"] for frame in old_frames}
    assert verdict["failed"] is True
    assert after["stop_result"] is not None
    assert after["level_handle"] is None


@pytest.mark.parametrize("backlog", ["key_absent", "explicit_false"])
def test_failure_cb_window_static_stream_is_not_drained(monkeypatch, backlog):
    """a 补）sim/lines 静态注入流（drain_backlog 缺键／False）的 window 模式不排空：
    _drain_queue 探针零调用，注入帧一帧不丢——判据窗即前 min_samples 帧注入帧。"""
    drain_calls = _spy_drain(monkeypatch)
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * (3 * _MIN_SAMPLES)))
    state, cb, tx, stream = _open_window(frames)
    if backlog == "explicit_false":
        state["drain_backlog"] = False

    try:
        verdict = cb(_RECORD)
    finally:
        _release(tx)

    assert drain_calls == []
    assert stream.next_calls == _MIN_SAMPLES
    assert [sample["seq"] for sample in stream.pulled] == list(range(_MIN_SAMPLES))
    assert len(state["kpi_rows"]) == _MIN_SAMPLES
    assert verdict["failed"] is False


def test_failure_cb_window_pulls_exactly_min_samples():
    """b) 恰好拉满：流里备 3 倍帧，判据窗只被 next 了 min_samples 次（不多拉）——取到的
    即前 min_samples 帧，kpi_rows 落 min_samples 行。"""
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * (3 * _MIN_SAMPLES)))
    state, cb, tx, stream = _open_window(frames)

    try:
        verdict = cb(_RECORD)
    finally:
        _release(tx)

    assert stream.next_calls == _MIN_SAMPLES
    assert [sample["seq"] for sample in stream.pulled] == list(range(_MIN_SAMPLES))
    assert len(state["kpi_rows"]) == _MIN_SAMPLES
    assert verdict["failed"] is False


class _FrameIdleAlternatingStream:
    """帧／空 tick 交替的类串口流：奇数次 next() 给一帧，偶数次 next() 抛 StopIteration
    （本 tick 无帧，per_tick_idle 保持 True）——每个帧周期取一帧，让判据回调每个
    帧周期查一次等帧 deadline。"""

    per_tick_idle = True

    def __init__(self, frames) -> None:
        self._frames = list(frames)
        self.calls = 0
        self.taken: list[dict] = []

    def __iter__(self):
        return self

    def __next__(self) -> dict:
        self.calls += 1
        if self.calls % 2 == 1 and len(self.taken) < len(self._frames):
            self.taken.append(self._frames[len(self.taken)])
            return self.taken[-1]
        raise StopIteration


class _TickClock:
    """假 time（只换协议模块的名字，不碰全局）：monotonic 返回受控时刻；sleep 不真睡、
    每次把时刻推进 step_s——等价于「每空等一轮过去一个帧周期」，零墙钟耗时地走完
    多帧的等帧过程。其余属性转真 time。"""

    def __init__(self, step_s: float) -> None:
        self.now = 1_000.0
        self.step_s = step_s

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += self.step_s

    def __getattr__(self, name: str):
        return getattr(time, name)


@pytest.mark.parametrize("min_samples", [10, 20])
def test_failure_cb_window_wait_budget_scales_with_frame_count(monkeypatch, min_samples):
    """window 模式等帧上限随帧数伸缩、不设 8 秒硬顶（B97 批间门处置——对抗审查 #1）。
    帧周期 0.5 秒、帧数 20 时：旧式 min(帧数×0.6, 8.0) 的 8 秒硬顶会在第 17 帧后的空
    tick 到期（此刻 8.0 秒 ≥ 8.0），窗只凑 17 帧；新式 帧数×_WINDOW_FILL_WAIT_S_PER_FRAME
    ＝12.0 秒，20 帧凑满。帧数 10 时两式同为 6.0 秒、10 帧凑满（对照，旧式亦过）。
    用例对「硬顶回潮」有判别力：20 帧参数项在旧式下必红。"""
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * 24))
    stream = _FrameIdleAlternatingStream(frames)
    state, cb, tx, _ = _open_window(stream=stream)
    state["min_samples"] = min_samples
    clock = _TickClock(step_s=0.5)

    try:
        monkeypatch.setattr(protocol_module, "time", clock)
        verdict = cb(_RECORD)
        after = _snapshot(tx, state)
    finally:
        _release(tx)

    assert len(state["kpi_rows"]) == min_samples
    assert stream.taken == frames[:min_samples]
    assert verdict["failed"] is False
    assert after["stop_result"] is not None
    assert after["level_handle"] is None


def test_failure_cb_window_ticks_once_per_pulled_frame():
    """c) 窗内 tick：帧即时可取时每轮迭代恰调一次 tap_tick，共 min_samples 次（≥
    min_samples）；每次调用时发射都在途（tick 发生在判据窗内、发射进行中）。"""
    tick = _Tick()
    _, cb, tx, _ = _open_window(
        _sim_frames(*([_HEALTHY_JSR_DB] * _MIN_SAMPLES)), tap_tick=tick
    )
    tick.watch(_in_flight(tx["handle"], tx["stop_event"]))

    try:
        cb(_RECORD)
    finally:
        _release(tx)

    assert tick.calls == _MIN_SAMPLES
    assert tick.in_flight == [True] * _MIN_SAMPLES


def test_failure_cb_window_ticks_on_idle_retries_too():
    """c 补）空等重试轮也算：流每逢第 4 次 next() 抛 StopIteration（仿串口源「本 tick 无
    帧」，per_tick_idle=True）——拉到帧的轮与空等重试的轮各 tick 一次：tick 次数＝
    next() 被调次数＝min_samples＋空等轮数（空等轮数 ≥1），窗仍拉满。"""
    tick = _Tick()
    _, cb, tx, stream = _open_window(
        _sim_frames(*([_HEALTHY_JSR_DB] * _MIN_SAMPLES)), tap_tick=tick, idle_every=4
    )

    try:
        verdict = cb(_RECORD)
    finally:
        _release(tx)

    assert len(stream.pulled) == _MIN_SAMPLES
    assert stream.idle_rounds >= 1
    assert tick.calls == stream.next_calls == _MIN_SAMPLES + stream.idle_rounds
    assert verdict["failed"] is False


def test_failure_cb_window_emission_covers_whole_window():
    """d) 发射覆盖整个判据窗：首帧与末帧取帧时发射线程都在途、停旗未置（每次取帧都记
    了在途与否，整窗全为 True）；相邻两帧之间发射至少又送出一块（窗内一直在发），后端
    记下的发送时刻落在首末帧取帧时刻之间的块 ≥ min_samples−2；首末帧取帧时刻落在发射
    区间 [tx_start_ts, tx_stop_ts] 内。回调返回后：停旗已置、线程已结束、句柄的
    stop_result 已在、state['level_handle'] 为 None；返回形状为 failed、detail、comparable、
    incomparable_reason 四键（演进轮⑭ B99 起）。"""
    state, cb, tx, stream = _open_window(
        _sim_frames(*([_HEALTHY_JSR_DB] * _MIN_SAMPLES))
    )
    stream.tx_progress = lambda: tx["backend"].consumed

    try:
        verdict = cb(_RECORD)
        after = _snapshot(tx, state)
    finally:
        _release(tx)

    assert [entry[0] for entry in stream.pull_log] == list(range(_MIN_SAMPLES))
    in_flight = [entry[2] for entry in stream.pull_log]
    assert in_flight == [True] * _MIN_SAMPLES  # 含首帧（in_flight[0]）与末帧（[-1]）
    sent = [entry[3] for entry in stream.pull_log]
    assert all(later > earlier for earlier, later in zip(sent, sent[1:]))
    first_ms, last_ms = stream.pull_log[0][1], stream.pull_log[-1][1]
    # 首帧之后每个「帧间距」里发射至少送出一块：这些块的发送时刻必落在首末帧取帧时刻
    # 之间（首帧自身的读数与首块发送时刻只差微秒、不保证先后，故下界取 min_samples−2）。
    sent_in_window = [
        t for t in tx["backend"].sent_times_ms if first_ms <= t <= last_ms
    ]
    assert len(sent_in_window) >= _MIN_SAMPLES - 2

    # 演进轮⑭ B99（R174、R176）如实更新：回调返回由两键增为四键
    assert set(verdict) == {"failed", "detail", "comparable", "incomparable_reason"}
    assert verdict["failed"] is False
    # 回调返回后（测试收尾之前）：发射已停、句柄已清。
    assert after["stop_set"] is True
    assert after["alive"] is False
    assert set(after["stop_result"]) == {"tx_stop_ts", "joined"}
    assert after["stop_result"]["joined"] is True
    assert tx["t0"] <= first_ms <= last_ms <= after["stop_result"]["tx_stop_ts"]
    assert after["tx_error"] is None
    assert after["level_handle"] is None
    assert tx["backend"].returned.is_set()


@pytest.mark.parametrize("degraded", [False, True], ids=["healthy", "degraded"])
def test_failure_cb_window_verdict_matches_burst(monkeypatch, degraded):
    """e) 判定同口径：同一批帧分别以「无 emission_mode 的 state」（burst）与「window 的
    state」跑——failed/detail 相同、kpi_rows 逐行相同（盖戳经冻结时钟确定）、
    state['failure'] 相同（未失效档与失效档各一）；window 侧返回形状为四键（演进轮⑭
    B99 起增 comparable、incomparable_reason），且确经 window 分支（发射被回调停掉）。"""
    jsr = _DEGRADED_JSR_DB if degraded else _HEALTHY_JSR_DB
    frames = _sim_frames(*([jsr] * _MIN_SAMPLES))
    burst_state = _state(_ScriptedDutStream(frames))
    window_state, window_cb, tx, window_stream = _open_window(frames, tap_tick=None)

    try:
        monkeypatch.setattr(protocol_module, "time", _FrozenClock)
        burst_verdict = _make_failure_cb(burst_state)(_RECORD)
        window_verdict = window_cb(_RECORD)
        after = _snapshot(tx, window_state)
    finally:
        _release(tx)

    assert burst_verdict["failed"] is degraded
    assert window_verdict == burst_verdict
    # 演进轮⑭ B99（R174、R176）如实更新：回调返回由两键增为四键
    assert set(window_verdict) == {"failed", "detail", "comparable", "incomparable_reason"}
    assert len(burst_state["kpi_rows"]) == _MIN_SAMPLES
    assert window_state["kpi_rows"] == burst_state["kpi_rows"]
    assert window_state["failure"] == burst_state["failure"]
    assert window_stream.next_calls == _MIN_SAMPLES
    assert after["stop_set"] is True  # 确经 window 分支：发射被回调停掉
    assert after["stop_result"] is not None
    assert after["level_handle"] is None


def test_failure_cb_window_pull_error_stops_emission_then_reraises():
    """f) 拉帧异常：流在第 3 帧上抛 RuntimeError——回调上抛同一异常对象；上抛前已停发射
    （停旗已置、线程已结束、stop_result 已在且为正常收尾、state['level_handle'] 为
    None）；上抛后流不再被取。"""
    error = RuntimeError("DUT 流第 3 帧炸")
    state, cb, tx, stream = _open_window(
        _sim_frames(*([_HEALTHY_JSR_DB] * _MIN_SAMPLES)), raise_at=3, error=error
    )

    try:
        with pytest.raises(RuntimeError) as excinfo:
            cb(_RECORD)
        after = _snapshot(tx, state)
    finally:
        _release(tx)

    assert excinfo.value is error
    assert len(stream.pulled) == 3
    assert after["stop_set"] is True
    assert after["alive"] is False
    assert set(after["stop_result"]) == {"tx_stop_ts", "joined"}
    assert after["stop_result"]["joined"] is True
    assert after["tx_error"] is None  # 发射本身健康，停发射无错
    assert after["level_handle"] is None


def test_failure_cb_window_tx_abort_surfaces_as_backend_error():
    """g) 窗内发射中断：判据窗进行到第 4 帧（0 起序号 3）时绊假后端——下一块上抛、发射
    线程带错退出（已送出若干块之后）——回调上抛 BackendError：消息含 tx_aborted_in_window
    与原异常 repr、实例属性 reason 同值、__cause__ 是原异常；停旗已置、线程已结束、
    stop_result 已在（含 error 键）。"""
    error = RuntimeError("USRP 流 send 失败（设备断开）")
    state, cb, tx, stream = _open_window(
        _sim_frames(*([_HEALTHY_JSR_DB] * _MIN_SAMPLES)), tx_error=error
    )
    backend = tx["backend"]

    def _trip_at_fourth_frame(index: int) -> None:
        if index == 3:
            backend.trip.set()
            if not _wait_until(backend.failed.is_set, _WAIT_S):
                raise AssertionError("绊后发射线程未带错退出")

    stream.on_pull = _trip_at_fourth_frame

    try:
        with pytest.raises(BackendError) as excinfo:
            cb(_RECORD)
        after = _snapshot(tx, state)
    finally:
        _release(tx)

    assert excinfo.value.reason == "tx_aborted_in_window"
    assert "tx_aborted_in_window" in str(excinfo.value)
    assert repr(error) in str(excinfo.value)
    assert excinfo.value.__cause__ is error
    assert backend.calls == 1
    assert backend.consumed >= 1  # 消费若干块之后才抛（非启动即失败）
    assert after["stop_set"] is True
    assert after["alive"] is False
    stop_result = after["stop_result"]
    assert stop_result == {
        "tx_stop_ts": stop_result["tx_stop_ts"],
        "joined": True,
        "error": repr(error),
    }
    assert after["tx_error"] is error


@pytest.mark.parametrize("mode", [None, "burst"], ids=["key_absent", "explicit_burst"])
def test_failure_cb_burst_still_drains_backlog(monkeypatch, mode):
    """h) burst 模式零变：无 emission_mode（缺键／显式 "burst"）的 state 在 drain_backlog
    为 True 时仍调 _drain_queue——探针恰记一次，实参是该流与模块常量 keep；探针转调真
    函数，排空确实多消费了流；tap_tick 在位也一次不被调；返回形状为四键（演进轮⑭
    B99 起）。"""
    drain_calls = _spy_drain(monkeypatch)
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * 20 + [_DEGRADED_JSR_DB] * 10))
    stream = _ScriptedDutStream(frames)
    tick = _Tick()
    state = _state(stream, drain_backlog=True, tap_tick=tick)
    if mode is not None:
        state["emission_mode"] = mode

    verdict = _make_failure_cb(state)(_RECORD)

    assert drain_calls == [(stream, protocol_module._DRAIN_KEEP_FRAMES)]
    assert stream.next_calls > _MIN_SAMPLES  # 排空消费在前，判据窗拉帧在后
    # 演进轮⑭ B99（R174、R176）如实更新：回调返回由两键增为四键
    assert set(verdict) == {"failed", "detail", "comparable", "incomparable_reason"}
    assert tick.calls == 0


# ---------------------------------------------------------------------------
# _drain_queue 的 keep=0 口径（R173 主会话两次勘正：以等待时长判新旧）；keep>0 的既有
# 行为由 test_execute_gb42590_protocol.py 的三条 _drain_queue 直测佐证
# ---------------------------------------------------------------------------
def test_drain_queue_keep_zero_consumes_backlog_and_returns_empty():
    """keep=0 遇全是旧帧（即刻可取）的流：30 帧全部消费、返回空列表、队列清空（帧尽
    的那一次 next() 抛 StopIteration 即收尾，此后 next 仍 StopIteration）——超出 burst
    口径 keep×3 的量也照排不误，一帧不留。"""
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * 30))
    stream = _ScriptedDutStream(frames)

    assert _drain_queue(stream, keep=0) == []

    assert stream.pulled == frames  # 30 帧全部被取走
    assert stream.next_calls == len(frames) + 1  # 另有一次帧尽的 StopIteration 收尾
    with pytest.raises(StopIteration):
        next(stream)


def test_drain_queue_keep_zero_with_real_serial_queue_returns_first_fresh_line():
    """keep=0 配真实 serial_queue_lines（__next__＝单次 queue.get(timeout=0.5)，队列空时
    会等帧）：队列里先放 30 条旧行；定时线程约 0.2s 后放第一条新行、再过约 0.5s 放第二条。
    断言：恰返回 [第一条新行]（等过才到＝新鲜帧）；第二条仍在队列里；排空总耗时明显小于
    0.45s——拿到首行即返回，没有停下来继续吃等来的行（以 StopIteration 为界的旧口径会
    一路吃到 1.2s 以后）。"""
    q: queue.Queue = queue.Queue(maxsize=1000)
    for index in range(_BACKLOG_FRAMES):
        q.put(f"old-{index}")
    handle = {"queue": q, "alive": lambda: True, "error": lambda: None}
    lines = serial_queue_lines(handle, timeout_s=0.5)  # 同 drive_*_link 的队列节拍
    put_log: list[float] = []

    def _feed() -> None:
        for delay in (_REAL_FIRST_LINE_DELAY_S, _REAL_SECOND_LINE_GAP_S):
            time.sleep(delay)
            put_log.append(time.monotonic())
            q.put(f"fresh-{len(put_log)}")

    feeder = threading.Thread(target=_feed, name="serial-lines-feeder", daemon=True)
    feeder.start()
    started = time.monotonic()
    try:
        drained = _drain_queue(lines, keep=0)
        elapsed = time.monotonic() - started
    finally:
        feeder.join(timeout=_JOIN_S)

    assert not feeder.is_alive()
    assert len(put_log) == 2
    assert drained == ["fresh-1"]
    assert elapsed < _REAL_DRAIN_MAX_S
    assert q.qsize() == 1 and q.get_nowait() == "fresh-2"


def test_drain_queue_keep_zero_discards_frame_available_without_waiting():
    """keep=0 的保守口径：队列取空后「不用等就有」的帧按旧帧丢弃（耗时低于判别阈）——最坏
    把一帧刚到的新鲜帧当旧帧丢了、窗顺延一帧，不会把旧帧留在窗里。首帧新鲜帧恰在首次取
    走积压时已到（零等待）→ 被丢弃；其后要等 0.15s 才到的第二帧 → 作为等来的新鲜帧
    返回 [第二帧]（只可能有一帧）。"""
    frames = _sim_frames(*([_HEALTHY_JSR_DB] * (_BACKLOG_FRAMES + 4)))
    stream = _QueuedDutStream(
        frames[:_BACKLOG_FRAMES],
        frames[_BACKLOG_FRAMES:],
        first_delay_s=0.0,
        period_s=_FRESH_WAIT_S,
    )

    assert _drain_queue(stream, keep=0) == [frames[_BACKLOG_FRAMES + 1]]

    assert stream.old_taken == frames[:_BACKLOG_FRAMES]
    assert stream.fresh_taken == frames[_BACKLOG_FRAMES:_BACKLOG_FRAMES + 2]


def test_drain_queue_keep_zero_stops_at_window_cap_on_flood_stream(monkeypatch):
    """keep=0 遇无限「即刻可取」的流（洪泛）：在安全上限处停下——恰消费
    _WINDOW_DRAIN_CAP_FRAMES 帧后返回空列表（常量经 monkeypatch 调小，不真跑
    1000 次；上限在调用时读模块常量）。"""
    cap = protocol_module._WINDOW_DRAIN_CAP_FRAMES
    assert isinstance(cap, int) and not isinstance(cap, bool) and cap > 0  # 常量在册
    flood = _FloodStream()
    monkeypatch.setattr(protocol_module, "_WINDOW_DRAIN_CAP_FRAMES", 6)

    assert _drain_queue(flood, keep=0) == []

    assert flood.next_calls == 6


@pytest.mark.parametrize("bad", [-1, True, 1.5, "5"])
def test_drain_queue_rejects_bad_keep_before_consuming(bad):
    """keep 为负数／bool／非 int → ValueError（消息含 keep），先于消费流：流一帧未被取。"""
    stream = _ScriptedDutStream(_sim_frames(*([_HEALTHY_JSR_DB] * 3)))

    with pytest.raises(ValueError) as excinfo:
        _drain_queue(stream, keep=bad)

    assert "keep" in str(excinfo.value)
    assert stream.next_calls == 0
