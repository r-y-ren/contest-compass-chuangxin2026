"""start_repeating_tx 单测（R173、R183）：假流句柄下循环发射线程的起停在途／置停旗后
消费循环即结束且块数有界／worker 内异常留档不上抛／启动超时 fail-closed（置停旗→
join→BackendError reason=tx_thread_start_failed）／同一块反复产出／停旗已置位不产出／
start_timeout_s 域校验先于起线程／max_blocks 块数上限（恰好 N 块后流自然结束）与
域校验先于起线程。

repeating_tx_blocks 为上游覆盖型叶子（tested 策略：上游覆盖: start_repeating_tx），
不设直接用例——「同一块反复产出」「停旗已置位不产出」两例经本文件的真实调用覆盖。
无硬件：后端全为假流（start_tx 在调用线程内同步消费块迭代器，仿 B210 形态）。
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from src.manage_backend_registry.register_backend import BackendError
from src.shared.start_repeating_tx import start_repeating_tx

#: 假流后端留存的前 N 块（「同一块反复产出」逐元素比对的样本）。
_KEEP_BLOCKS = 8
#: 假流后端逐块节拍（秒）——「置停旗后块数有界」的量尺：无节拍的自由消费在主线程
#: 读数与置旗两条语句之间即可滑过上万块，界无从钉；让出节拍后正常只滑过个位数。
_PACE_S = 0.005
#: 置停旗后允许的额外消费块数上界（按节拍折合 1s 调度裕量；正常为个位数）。
_STOP_SLACK_BLOCKS = 200
#: 线程 join 上限（秒）——正常退出在毫秒级；到顶即判"置停旗后未收尾"。
_JOIN_S = 5.0
#: 状态轮询等待上限（秒）。
_WAIT_S = 5.0


def _iq() -> np.ndarray:
    """确定性 IQ 块（16 样本 complex64；实部 0..15 互异，防"块与块互等"的假阳）。"""
    index = np.arange(16)
    return (index + 1j * index[::-1]).astype(np.complex64)


def _wait_until(predicate, timeout_s: float) -> bool:
    """带超时的轮询等待（绝不无限阻塞）：谓词为真→True，到时仍假→False。"""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.001)
    return True


def _stop_and_join(handle: dict) -> None:
    """收尾（幂等，可放 finally，自身不抛）：置停旗→带超时 join——用完的线程收干净。"""
    handle["stop_event"].set()
    handle["thread"].join(timeout=_JOIN_S)


class _StreamBackend:
    """假流后端（B210 同步形态）：start_tx 在调用线程内同步消费块迭代器并计数。

    fail 非空则 start_tx 立即上抛该异常（一块不消费）；pace_s>0 时逐块睡眠。
    """

    def __init__(self, fail: BaseException | None = None, pace_s: float = 0.0) -> None:
        self.fail = fail
        self.pace_s = pace_s
        self.calls = 0
        self.consumed = 0
        self.kept: list[np.ndarray] = []
        self.returned = threading.Event()
        self._lock = threading.Lock()

    def start_tx(self, iq_blocks) -> dict:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        for block in iq_blocks:
            with self._lock:
                self.consumed += 1
                if len(self.kept) < _KEEP_BLOCKS:
                    self.kept.append(block)
            if self.pace_s > 0:
                time.sleep(self.pace_s)
        self.returned.set()
        return {}


def test_start_repeating_tx_streams_in_background_until_stopped():
    """a) 启动后在途：句柄三键在位、worker 已起（started 置位）、线程名/daemon 在册，
    不置停旗时块数持续增长且 start_tx 一直在途（未返回）。"""
    backend = _StreamBackend()
    stop_event = threading.Event()
    handle = start_repeating_tx(backend, _iq(), stop_event)

    try:
        assert set(handle) == {"thread", "state", "stop_event"}
        assert handle["stop_event"] is stop_event
        thread = handle["thread"]
        assert isinstance(thread, threading.Thread)
        assert thread.name == "repeating-tx"
        assert thread.daemon is True
        assert isinstance(handle["state"]["started"], threading.Event)
        assert handle["state"]["started"].is_set()
        assert handle["state"]["error"] is None
        assert thread.is_alive()
        assert _wait_until(lambda: backend.consumed >= 1, _WAIT_S), "起发射后未消费任何块"
        assert backend.calls == 1
        first = backend.consumed
        assert _wait_until(lambda: backend.consumed > first, _WAIT_S), "块数不再增长"
        assert not stop_event.is_set()
        assert not backend.returned.is_set()
    finally:
        _stop_and_join(handle)
    assert not thread.is_alive()


def test_start_repeating_tx_stop_flag_ends_consumption_promptly():
    """b) 置停旗后：消费循环在下一次取块即结束（start_tx 正常返回、无留档异常）、
    线程限时退出、收尾期间块数有界。"""
    backend = _StreamBackend(pace_s=_PACE_S)
    stop_event = threading.Event()
    handle = start_repeating_tx(backend, _iq(), stop_event)

    try:
        assert _wait_until(lambda: backend.consumed >= 3, _WAIT_S), "起发射后未持续消费"
        assert not backend.returned.is_set()
        at_stop = backend.consumed
        stop_event.set()
    finally:
        _stop_and_join(handle)
    thread = handle["thread"]
    assert not thread.is_alive()
    assert backend.returned.is_set()
    assert handle["state"]["error"] is None
    assert backend.consumed - at_stop <= _STOP_SLACK_BLOCKS


@pytest.mark.parametrize("error", [RuntimeError("start_tx 炸"), KeyboardInterrupt()])
def test_start_repeating_tx_worker_error_is_stored_not_raised(error):
    """c) worker 内异常：起发射本身不抛；原异常对象存入 state["error"]（BaseException
    族同样留档）、线程自行退出、一块不消费。"""
    backend = _StreamBackend(fail=error)
    stop_event = threading.Event()
    handle = start_repeating_tx(backend, _iq(), stop_event)

    try:
        handle["thread"].join(timeout=_JOIN_S)
        assert not handle["thread"].is_alive()
        assert handle["state"]["started"].is_set()
        assert handle["state"]["error"] is error
        assert backend.calls == 1
        assert backend.consumed == 0
    finally:
        _stop_and_join(handle)


def test_start_repeating_tx_start_timeout_fails_closed(monkeypatch):
    """d) 启动超时：线程迟迟不运行→置停旗→join→BackendError（消息含
    tx_thread_start_failed、reason 同值）；worker 从未运行，后端未被触碰。"""
    stop_event = threading.Event()
    calls: list[tuple[str, object]] = []

    class _NeverRunThread:
        """假线程：start() 后不运行目标函数（模拟 worker 迟迟不获调度）；记录 start/join。"""

        def __init__(self, target, name=None, daemon=False) -> None:
            pass

        def start(self) -> None:
            calls.append(("start", None))

        def join(self, timeout=None) -> None:
            calls.append(("join", (timeout, stop_event.is_set())))

    backend = _StreamBackend()
    with monkeypatch.context() as patch:
        patch.setattr(threading, "Thread", _NeverRunThread)
        with pytest.raises(BackendError) as excinfo:
            start_repeating_tx(backend, _iq(), stop_event, start_timeout_s=0.01)

    assert "tx_thread_start_failed" in str(excinfo.value)
    assert excinfo.value.reason == "tx_thread_start_failed"
    assert stop_event.is_set()
    assert [name for name, _ in calls] == ["start", "join"]
    join_timeout, stopped_at_join = calls[1][1]
    assert stopped_at_join is True  # join 之前停旗已置位
    assert join_timeout is not None  # join 带超时
    assert backend.calls == 0


def test_start_repeating_tx_yields_the_same_block_every_time():
    """e) 同一块反复产出：后端消费到的前 N 块与传入 iq 逐元素相等（经真实调用覆盖叶子）。"""
    iq = _iq()
    backend = _StreamBackend()
    handle = start_repeating_tx(backend, iq, threading.Event())

    try:
        assert _wait_until(lambda: len(backend.kept) >= _KEEP_BLOCKS, _WAIT_S)
    finally:
        _stop_and_join(handle)
    assert len(backend.kept) == _KEEP_BLOCKS
    for index, block in enumerate(backend.kept):
        assert np.array_equal(block, iq), f"第 {index} 块与传入 iq 不一致"


def test_start_repeating_tx_with_stop_flag_already_set_produces_no_block():
    """f) 停旗已置位：迭代器一块不产出——start_tx 被调用但消费 0 块，线程即退、无留档异常。"""
    backend = _StreamBackend()
    stop_event = threading.Event()
    stop_event.set()
    handle = start_repeating_tx(backend, _iq(), stop_event)

    try:
        handle["thread"].join(timeout=_JOIN_S)
        assert not handle["thread"].is_alive()
        assert handle["state"]["started"].is_set()
        assert handle["state"]["error"] is None
        assert backend.calls == 1
        assert backend.consumed == 0
        assert backend.kept == []
        assert backend.returned.is_set()
    finally:
        _stop_and_join(handle)


@pytest.mark.parametrize(
    "bad", [0.0, -1.0, float("inf"), float("nan"), None, True, "0.5"]
)
def test_start_repeating_tx_rejects_bad_start_timeout_before_starting(monkeypatch, bad):
    """start_timeout_s 域校验先于起线程：越界值→ValueError——不起线程、不碰后端、
    不置停旗（越界值若留到启动等待才炸，那时 worker 已在消费而停旗未置）。"""
    built: list[tuple] = []

    class _RecorderThread:
        """假线程（只记录构造）：被构造即说明校验晚于 threading.Thread。"""

        def __init__(self, *args, **kwargs) -> None:
            built.append((args, kwargs))

    monkeypatch.setattr(threading, "Thread", _RecorderThread)
    stop_event = threading.Event()
    backend = _StreamBackend()

    with pytest.raises(ValueError) as excinfo:
        start_repeating_tx(backend, _iq(), stop_event, start_timeout_s=bad)

    assert "start_timeout_s" in str(excinfo.value)
    assert built == []
    assert backend.calls == 0
    assert not stop_event.is_set()


@pytest.mark.parametrize("max_blocks", [1, 5])
def test_start_repeating_tx_max_blocks_ends_stream_after_n_blocks(max_blocks):
    """g) max_blocks=N：后端恰好消费 N 块后 start_tx 正常返回（不靠停旗）——线程
    自退、无留档异常、停旗未被置位；消费到的块仍是传入的同一 iq（islice 只截
    块数，不换块）。"""
    iq = _iq()
    backend = _StreamBackend()
    stop_event = threading.Event()
    handle = start_repeating_tx(backend, iq, stop_event, max_blocks=max_blocks)

    try:
        assert backend.returned.wait(timeout=_WAIT_S), "流未在上限块数后自然结束"
        # 自然结束的凭据须在收尾置旗之前读（_stop_and_join 会置停旗）。
        assert not stop_event.is_set()
    finally:
        _stop_and_join(handle)
    assert not handle["thread"].is_alive()
    assert backend.calls == 1
    assert backend.consumed == max_blocks
    assert len(backend.kept) == max_blocks
    assert all(block is iq for block in backend.kept)
    assert handle["state"]["error"] is None


@pytest.mark.parametrize(
    "bad", [0, -1, True, False, 1.0, 2.5, float("nan"), float("inf"), "3", []]
)
def test_start_repeating_tx_rejects_bad_max_blocks_before_starting(monkeypatch, bad):
    """h) max_blocks 域校验先于起线程：非法值（非正 int、bool、float、nan/inf、str
    等）→ValueError——threading.Thread 未被构造/启动、后端未被触碰、停旗未被置位
    （越界值若留到 itertools.islice：0／False 静默零发射、bool 被当 1/0）。"""
    built: list[tuple] = []
    started: list[str] = []

    class _RecorderThread:
        """假线程（只记录构造与启动）：被构造/启动即说明校验晚于起线程。"""

        def __init__(self, *args, **kwargs) -> None:
            built.append((args, kwargs))

        def start(self) -> None:
            started.append("start")

    monkeypatch.setattr(threading, "Thread", _RecorderThread)
    stop_event = threading.Event()
    backend = _StreamBackend()

    with pytest.raises(ValueError) as excinfo:
        start_repeating_tx(backend, _iq(), stop_event, max_blocks=bad)

    assert "max_blocks" in str(excinfo.value)
    assert built == []
    assert started == []
    assert backend.calls == 0
    assert not stop_event.is_set()
