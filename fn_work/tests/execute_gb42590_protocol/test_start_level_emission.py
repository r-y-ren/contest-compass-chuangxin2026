"""start_level_emission 单测（R173）：假后端下——burst 一次性 start_tx([iq]) 恰一次并登记起止／
burst 的 start_tx 异常原样上抛且区间已闭合／window 返回句柄三键并登记起点（终点暂空）、
iq 原样进入循环发射／模式归一与白名单外拒收（不触碰后端）／stop_event 域校验／
start_repeating_tx 的 BackendError、发射前拒绝的 ValueError 原样上抛、其他异常包成
tx_thread_start_failed／启动即失败在宽限检查里报 tx_thread_start_failed（已置停旗、
不登记起点）／sim 惰性后端不误报／max_blocks 透传。

责任块写的 tested 策略是上游覆盖（execute_gb42590_protocol，波 C 接线）；本文件的直接
用例只为把边界锁住。发射区间状态是 record_emission_span 的模块级单一状态：用例之间经
autouse fixture 在锁内置回 None。无硬件：后端全为假件（假流在 worker 线程内同步消费块
迭代器，仿 B210 形态；另有 sim 惰性假后端）；需要模拟"起循环发射本身抛错"时对
start_level_emission 模块内的 start_repeating_tx 名字做 monkeypatch。用完的线程收干净
（假后端记下调用自己的 worker 线程，用例只断言自己起的那一条）。
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from src.execute_gb42590_protocol import start_level_emission as start_module
from src.execute_gb42590_protocol.start_level_emission import start_level_emission
from src.manage_backend_registry.register_backend import BackendError
from src.shared import record_emission_span as span_module

#: 假流后端留存的前 N 块（「iq 原样进入循环发射」的样本）。
_KEEP_BLOCKS = 8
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


def _span() -> dict | None:
    """在锁内读当前发射区间对象（用例只读，不改）。"""
    with span_module._LOCK:
        return span_module._STATE["span"]


def _stop_and_join(handle: dict) -> None:
    """收尾（幂等，可放 finally，自身不抛）：置停旗→带超时 join——用完的线程收干净。"""
    handle["stop_event"].set()
    handle["thread"].join(timeout=_JOIN_S)


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


class _BurstBackend:
    """burst 假后端：记录 start_tx 的每次实参；fail 非空则上抛该异常。"""

    def __init__(self, fail: BaseException | None = None) -> None:
        self.fail = fail
        self.calls: list[tuple[list, dict]] = []

    def start_tx(self, iq_blocks, **kwargs) -> dict:
        self.calls.append((iq_blocks, kwargs))
        if self.fail is not None:
            raise self.fail
        return {}


class _StreamBackend:
    """window 假流后端（B210 同步形态）：start_tx 在调用线程内同步消费块迭代器并计数。

    fail 非空则 start_tx 一进就上抛（一块不消费）——「启动即失败」的载体。
    """

    def __init__(self, fail: BaseException | None = None) -> None:
        self.fail = fail
        self.calls = 0
        self.consumed = 0
        self.kept: list[np.ndarray] = []
        self.returned = threading.Event()
        self.worker: threading.Thread | None = None  # 调用 start_tx 的 worker 线程

    def start_tx(self, iq_blocks) -> dict:
        self.worker = threading.current_thread()
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        for block in iq_blocks:
            self.consumed += 1
            if len(self.kept) < _KEEP_BLOCKS:
                self.kept.append(block)
        self.returned.set()
        return {}


class _LazyBackend:
    """sim 惰性假后端：start_tx 只登记、立即返回（块由读侧另行拉取）——worker 线程
    随即正常结束，这不是启动失败。"""

    def __init__(self) -> None:
        self.calls = 0
        self.worker: threading.Thread | None = None  # 调用 start_tx 的 worker 线程

    def start_tx(self, iq_blocks) -> dict:
        self.worker = threading.current_thread()
        self.calls += 1
        return {}


class _SetOnly:
    """只备 set() 的残缺停旗。"""

    def set(self) -> None:
        pass


class _IsSetOnly:
    """只备 is_set() 的残缺停旗。"""

    def is_set(self) -> bool:
        return False


@pytest.mark.parametrize("mode", ["burst", " BURST "])
def test_start_level_emission_burst_sends_once_and_records_span(mode):
    """burst：start_tx 恰被调一次且实参是 [iq]（同一块对象、无 kwargs）；返回
    (None, t0)；区间起点终点都已登记——起点即 t0，终点不早于起点。burst 下
    stop_event、watchdog_limits、max_blocks 都不使用（给 None／越界值也不碰）。"""
    iq = _iq()
    backend = _BurstBackend()
    before = time.monotonic() * 1000.0

    handle, t0 = start_level_emission(
        mode, backend, iq, None, watchdog_limits={"junk": True}, max_blocks=0
    )

    after = time.monotonic() * 1000.0
    assert handle is None
    assert isinstance(t0, float) and before <= t0 <= after
    assert len(backend.calls) == 1
    blocks, kwargs = backend.calls[0]
    assert kwargs == {}
    assert len(blocks) == 1 and blocks[0] is iq
    span = _span()
    assert set(span) == {"tx_start_ts", "tx_stop_ts"}
    assert span["tx_start_ts"] == t0
    assert isinstance(span["tx_stop_ts"], float)
    assert t0 <= span["tx_stop_ts"] <= after


@pytest.mark.parametrize("error", [RuntimeError("start_tx 炸"), BackendError("流 start 失败")])
def test_start_level_emission_burst_start_tx_error_propagates_and_closes_span(error):
    """burst 下 start_tx 抛错：同一异常对象原样上抛（不包装、不换类型）且区间已
    闭合——终点不早于起点。"""
    backend = _BurstBackend(fail=error)

    with pytest.raises(type(error)) as excinfo:
        start_level_emission("burst", backend, _iq(), threading.Event())

    assert excinfo.value is error
    assert len(backend.calls) == 1
    span = _span()
    assert span["tx_stop_ts"] is not None
    assert span["tx_stop_ts"] >= span["tx_start_ts"]


@pytest.mark.parametrize("mode", ["window", " Window "])
def test_start_level_emission_window_returns_handle_and_records_start(mode):
    """window：返回句柄三键（thread/state/stop_event，stop_event 即传入对象）与 t0；
    区间起点已登记且 tx_stop_ts 为 None（发射中）；iq 原样进入循环发射（消费到的
    块与传入 iq 是同一对象）；本函数不停发射——线程在途、停旗未置。"""
    iq = _iq()
    backend = _StreamBackend()
    stop_event = threading.Event()
    before = time.monotonic() * 1000.0

    handle, t0 = start_level_emission(mode, backend, iq, stop_event)

    try:
        after = time.monotonic() * 1000.0
        assert set(handle) == {"thread", "state", "stop_event"}
        assert handle["stop_event"] is stop_event
        assert handle["thread"].is_alive()
        assert handle["state"]["error"] is None
        assert isinstance(t0, float) and before <= t0 <= after
        assert _span() == {"tx_start_ts": t0, "tx_stop_ts": None}
        assert backend.calls == 1
        assert backend.worker is handle["thread"]  # start_tx 确在发射线程内被调
        assert _wait_until(lambda: len(backend.kept) >= _KEEP_BLOCKS, _WAIT_S)
        assert all(block is iq for block in backend.kept)
        assert not stop_event.is_set()
    finally:
        _stop_and_join(handle)
    assert not handle["thread"].is_alive()


@pytest.mark.parametrize("bad_mode", ["windows", "bursty", "", "  ", None, 123, ["window"]])
def test_start_level_emission_rejects_unknown_mode_without_touching_backend(
    monkeypatch, bad_mode
):
    """模式不在白名单→ValueError：不触碰后端、不起循环发射（start_repeating_tx 未被
    调）、不登记区间、不置停旗。"""
    launched: list[tuple] = []

    def _spy_start_repeating_tx(*args, **kwargs):
        launched.append((args, kwargs))
        return None

    monkeypatch.setattr(start_module, "start_repeating_tx", _spy_start_repeating_tx)
    backend = _BurstBackend()
    stop_event = threading.Event()

    with pytest.raises(ValueError) as excinfo:
        start_level_emission(bad_mode, backend, _iq(), stop_event)

    assert "mode" in str(excinfo.value)
    assert backend.calls == []
    assert launched == []
    assert _span() is None
    assert not stop_event.is_set()


@pytest.mark.parametrize(
    "bad_stop_event",
    [None, object(), "flag", _SetOnly(), _IsSetOnly()],
    ids=["None", "object", "str", "set_only", "is_set_only"],
)
def test_start_level_emission_window_requires_usable_stop_event(monkeypatch, bad_stop_event):
    """window 下 stop_event 为 None 或不备 set()/is_set()→ValueError，先于一切——
    不起循环发射（start_repeating_tx 未被调）、不触碰后端、不登记区间。"""
    launched: list[tuple] = []

    def _spy_start_repeating_tx(*args, **kwargs):
        launched.append((args, kwargs))
        return None

    monkeypatch.setattr(start_module, "start_repeating_tx", _spy_start_repeating_tx)
    backend = _BurstBackend()

    with pytest.raises(ValueError) as excinfo:
        start_level_emission("window", backend, _iq(), bad_stop_event)

    assert "stop_event" in str(excinfo.value)
    assert backend.calls == []
    assert launched == []
    assert _span() is None


def test_start_level_emission_window_passes_start_backend_error_through(monkeypatch):
    """start_repeating_tx 抛 BackendError（如启动超时）→同一异常对象原样上抛（不再包
    一层），未登记区间，后端未被触碰；实参按约定透传（max_blocks 走关键字）。"""
    backend = _BurstBackend()
    iq = _iq()
    stop_event = threading.Event()
    error = BackendError("循环发射线程未在 5s 内启动（已置停旗并 join）: tx_thread_start_failed")
    error.reason = "tx_thread_start_failed"
    launched: list[tuple] = []

    def _raise_start_repeating_tx(*args, **kwargs):
        launched.append((args, kwargs))
        raise error

    monkeypatch.setattr(start_module, "start_repeating_tx", _raise_start_repeating_tx)

    with pytest.raises(BackendError) as excinfo:
        start_level_emission("window", backend, iq, stop_event, max_blocks=7)

    assert excinfo.value is error
    assert launched == [((backend, iq, stop_event), {"max_blocks": 7})]
    assert backend.calls == []
    assert _span() is None


@pytest.mark.parametrize(
    "error", [RuntimeError("can't start new thread"), OSError("资源暂时不可用")]
)
def test_start_level_emission_window_wraps_other_start_errors(monkeypatch, error):
    """start_repeating_tx 抛其他异常（如线程创建失败）→包成 BackendError：消息含
    tx_thread_start_failed、实例属性 reason 同值、__cause__ 是原异常；未登记区间，
    后端未被触碰。"""
    backend = _BurstBackend()

    def _raise_start_repeating_tx(*args, **kwargs):
        raise error

    monkeypatch.setattr(start_module, "start_repeating_tx", _raise_start_repeating_tx)

    with pytest.raises(BackendError) as excinfo:
        start_level_emission("window", backend, _iq(), threading.Event())

    assert "tx_thread_start_failed" in str(excinfo.value)
    assert excinfo.value.reason == "tx_thread_start_failed"
    assert excinfo.value.__cause__ is error
    assert backend.calls == []
    assert _span() is None


def test_start_level_emission_window_passes_start_value_error_through():
    """start_repeating_tx 的发射前拒绝（max_blocks 非法，经真实 start_repeating_tx）→
    ValueError 原样上抛（不包装成 tx_thread_start_failed——那是线程启动失败，会误导
    排查）；后端未被触碰、未登记区间。"""
    backend = _StreamBackend()
    stop_event = threading.Event()

    with pytest.raises(ValueError) as excinfo:
        start_level_emission("window", backend, _iq(), stop_event, max_blocks=0)

    assert "max_blocks" in str(excinfo.value)
    assert backend.calls == 0
    assert _span() is None


def test_start_level_emission_window_backend_failing_at_start_reports_start_failure():
    """启动即失败（假后端 start_tx 一进就抛，经真实 start_repeating_tx）：宽限检查里
    抛 BackendError——消息含 tx_thread_start_failed 与原错误 repr、reason 同值、
    __cause__ 是原异常；stop_event 已置、未登记区间、发射线程已退。"""
    error = BackendError("USRP 流 start 失败")
    backend = _StreamBackend(fail=error)
    stop_event = threading.Event()

    with pytest.raises(BackendError) as excinfo:
        start_level_emission("window", backend, _iq(), stop_event)

    assert "tx_thread_start_failed" in str(excinfo.value)
    assert repr(error) in str(excinfo.value)
    assert excinfo.value.reason == "tx_thread_start_failed"
    assert excinfo.value.__cause__ is error
    assert stop_event.is_set()
    assert _span() is None
    assert backend.calls == 1
    assert backend.consumed == 0
    assert backend.worker is not None and not backend.worker.is_alive()


def test_start_level_emission_window_lazy_backend_is_not_a_start_failure():
    """sim 惰性后端（start_tx 立即正常返回、线程随即结束且 error 为 None）不是启动
    失败：照常返回句柄并登记起点（终点暂空），停旗不置。"""
    backend = _LazyBackend()
    stop_event = threading.Event()

    handle, t0 = start_level_emission("window", backend, _iq(), stop_event)

    try:
        assert set(handle) == {"thread", "state", "stop_event"}
        assert handle["stop_event"] is stop_event
        assert not handle["thread"].is_alive()
        assert handle["state"]["error"] is None
        assert backend.calls == 1
        assert backend.worker is handle["thread"]  # start_tx 确在发射线程内被调
        assert _span() == {"tx_start_ts": t0, "tx_stop_ts": None}
        assert not stop_event.is_set()
    finally:
        _stop_and_join(handle)
    assert not handle["thread"].is_alive()


def test_start_level_emission_window_passes_max_blocks():
    """max_blocks 透传到循环发射（经真实 start_repeating_tx）：给了上限 N，流在恰好 N
    块后自然结束（start_tx 正常返回、无留档异常、停旗未置）；起点照常登记。"""
    backend = _StreamBackend()
    stop_event = threading.Event()

    handle, t0 = start_level_emission("window", backend, _iq(), stop_event, max_blocks=4)

    try:
        assert backend.returned.wait(timeout=_WAIT_S), "流未在上限块数后自然结束"
        assert not stop_event.is_set()  # 自然结束的凭据须在收尾置旗之前读
        assert handle["state"]["error"] is None
        assert _span() == {"tx_start_ts": t0, "tx_stop_ts": None}
    finally:
        _stop_and_join(handle)
    assert not handle["thread"].is_alive()
    assert backend.consumed == 4
