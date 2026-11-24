"""stop_level_emission 单测（R173）：假后端下——None 句柄空操作／正常路径（置停旗→join→终点
登记）／worker 内异常→BackendError(reason=tx_aborted_in_window) 且终点已登记／join 超时
如实标 joined=False／幂等（重复调用返回相同结果、不重复登记；异常路径的第二次调用不再抛）。

责任块写的 tested 策略是上游覆盖（execute_gb42590_protocol，波 C 接线）；本文件的直接用例
只为把边界锁住。句柄由真实 start_repeating_tx 配假流后端构造（仿 B210 同步形态：start_tx
在 worker 线程内同步消费块迭代器，置停旗后才返回）；join 超时一例用假线程（真等 5 秒
太慢）。发射区间状态是 record_emission_span 的模块级单一状态：用例之间经 autouse fixture
在锁内置回 None；"不重复登记"用 monkeypatch 在 stop_level_emission 模块名上挂计数探针核实。
无硬件；用完的线程收干净。
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from src.execute_gb42590_protocol import stop_level_emission as stop_module
from src.execute_gb42590_protocol.stop_level_emission import stop_level_emission
from src.manage_backend_registry.register_backend import BackendError
from src.shared import record_emission_span as span_module
from src.shared.record_emission_span import record_emission_span
from src.shared.start_repeating_tx import start_repeating_tx

#: 线程 join 上限（秒）——正常退出在毫秒级；到顶即判"置停旗后未收尾"。
_JOIN_S = 5.0


def _iq() -> np.ndarray:
    """确定性 IQ 块（16 样本 complex64）。"""
    index = np.arange(16)
    return (index + 1j * index[::-1]).astype(np.complex64)


def _span() -> dict | None:
    """在锁内读当前发射区间对象（用例只读，不改）。"""
    with span_module._LOCK:
        return span_module._STATE["span"]


def _stop_and_join(handle: dict) -> None:
    """收尾（幂等，可放 finally，自身不抛）：置停旗→带超时 join——用完的线程收干净。"""
    handle["stop_event"].set()
    handle["thread"].join(timeout=_JOIN_S)


def _open_level(backend) -> tuple[dict, float]:
    """按 start_level_emission（window 档）的形态开一档：登记起点＋起循环发射线程。"""
    t_start = time.monotonic() * 1000.0
    record_emission_span("start", t_start)
    handle = start_repeating_tx(backend, _iq(), threading.Event())
    return handle, t_start


def _spy_record(monkeypatch) -> list[tuple]:
    """在 stop_level_emission 模块名上挂 record_emission_span 计数探针（仍转调真函数）。"""
    recorded: list[tuple] = []
    real = stop_module.record_emission_span

    def _spy(edge, ts) -> None:
        recorded.append((edge, ts))
        real(edge, ts)

    monkeypatch.setattr(stop_module, "record_emission_span", _spy)
    return recorded


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


class _StreamBackend:
    """假流后端（B210 同步形态）：start_tx 在 worker 线程内同步消费块迭代器，置停旗后
    才返回。fail 非空则 start_tx 一进就上抛（worker 内异常的载体）。"""

    def __init__(self, fail: BaseException | None = None) -> None:
        self.fail = fail
        self.calls = 0
        self.consumed = 0
        self.returned = threading.Event()

    def start_tx(self, iq_blocks) -> dict:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        for _block in iq_blocks:
            self.consumed += 1
        self.returned.set()
        return {}


def test_stop_level_emission_none_handle_is_noop():
    """句柄为 None（burst 档）→{"tx_stop_ts": None, "joined": True}，且不碰区间状态：
    无区间仍为 None；已登记的区间（burst 的起止由 start_level_emission 当场闭合）
    原样留住。"""
    assert stop_level_emission(None) == {"tx_stop_ts": None, "joined": True}
    assert _span() is None

    record_emission_span("start", 1000.0)
    record_emission_span("stop", 1500.0)

    assert stop_level_emission(None) == {"tx_stop_ts": None, "joined": True}
    assert _span() == {"tx_start_ts": 1000.0, "tx_stop_ts": 1500.0}


def test_stop_level_emission_stops_thread_and_records_stop():
    """正常路径：stop_event 已置、线程在 join 上限内结束（start_tx 正常返回、无留档
    异常）；返回恰两键 {tx_stop_ts, joined}（joined=True、tx_stop_ts 为 float）；
    区间终点已登记＝返回值且不早于起点。"""
    backend = _StreamBackend()
    handle, t_start = _open_level(backend)

    try:
        result = stop_level_emission(handle)
    finally:
        _stop_and_join(handle)

    assert set(result) == {"tx_stop_ts", "joined"}
    assert result["joined"] is True
    assert isinstance(result["tx_stop_ts"], float)
    assert t_start <= result["tx_stop_ts"]
    assert handle["stop_event"].is_set()
    assert not handle["thread"].is_alive()
    assert backend.returned.is_set()
    assert handle["state"]["error"] is None
    assert _span() == {"tx_start_ts": t_start, "tx_stop_ts": result["tx_stop_ts"]}


def test_stop_level_emission_worker_error_raises_after_recording_stop():
    """worker 内异常（假后端 start_tx 一进就抛）：BackendError——消息含
    tx_aborted_in_window 与原异常 repr、实例属性 reason 同值、__cause__ 是原异常；
    抛出前终点已登记（不早于起点）；停旗已置、线程已退。"""
    error = RuntimeError("射频去能失败")
    backend = _StreamBackend(fail=error)
    handle, t_start = _open_level(backend)

    try:
        with pytest.raises(BackendError) as excinfo:
            stop_level_emission(handle)
    finally:
        _stop_and_join(handle)

    assert "tx_aborted_in_window" in str(excinfo.value)
    assert repr(error) in str(excinfo.value)
    assert excinfo.value.reason == "tx_aborted_in_window"
    assert excinfo.value.__cause__ is error
    assert handle["stop_event"].is_set()
    assert not handle["thread"].is_alive()
    assert backend.calls == 1
    assert backend.consumed == 0
    span = _span()
    assert span["tx_start_ts"] == t_start
    assert span["tx_stop_ts"] is not None
    assert span["tx_stop_ts"] >= t_start


def test_stop_level_emission_join_timeout_reports_not_joined():
    """join 超时（假线程 join 立即返回但 is_alive 恒真）：不抛，如实返回
    joined=False；join 恰一次且带有限超时（不无限等）；停旗已置、终点不登记——
    发射可能仍在途，区间保持「发射中」才如实（B97 批间门处置，对抗审查 #4）。"""

    class _StuckThread:
        """假线程：记录 join 的超时实参；join 之后仍在途。"""

        def __init__(self) -> None:
            self.join_timeouts: list = []

        def join(self, timeout=None) -> None:
            self.join_timeouts.append(timeout)

        def is_alive(self) -> bool:
            return True

    thread = _StuckThread()
    handle = {
        "thread": thread,
        "state": {"error": None, "started": threading.Event()},
        "stop_event": threading.Event(),
    }
    record_emission_span("start", 1000.0)
    before = time.monotonic() * 1000.0

    result = stop_level_emission(handle)

    after = time.monotonic() * 1000.0
    assert result["joined"] is False
    assert before <= result["tx_stop_ts"] <= after
    assert handle["stop_event"].is_set()
    assert len(thread.join_timeouts) == 1
    assert thread.join_timeouts[0] is not None and thread.join_timeouts[0] > 0
    assert _span() == {"tx_start_ts": 1000.0, "tx_stop_ts": None}  # 终点未登记：区间仍「发射中」


def test_stop_level_emission_is_idempotent(monkeypatch):
    """幂等（正常路径）：第二次调用返回相同结果（是缓存副本，不是同一对象）、
    不再登记终点（探针恰记一次）、句柄里的缓存与首次结果相等。"""
    backend = _StreamBackend()
    handle, _ = _open_level(backend)
    recorded = _spy_record(monkeypatch)

    try:
        first = stop_level_emission(handle)
    finally:
        _stop_and_join(handle)
    second = stop_level_emission(handle)

    assert second == first
    assert second is not first
    assert handle["stop_result"] == first
    assert recorded == [("stop", first["tx_stop_ts"])]


def test_stop_level_emission_error_path_second_call_does_not_raise(monkeypatch):
    """异常路径的幂等：首调抛 BackendError 但结果（含 "error"＝原异常 repr）已缓存；
    第二次调用不再抛，返回该缓存的副本；终点不重复登记（探针恰记一次）。"""
    error = RuntimeError("射频去能失败")
    backend = _StreamBackend(fail=error)
    handle, _ = _open_level(backend)
    recorded = _spy_record(monkeypatch)

    try:
        with pytest.raises(BackendError):
            stop_level_emission(handle)
    finally:
        _stop_and_join(handle)
    span_after_first = dict(_span())
    second = stop_level_emission(handle)

    assert second == {
        "tx_stop_ts": span_after_first["tx_stop_ts"],
        "joined": True,
        "error": repr(error),
    }
    assert _span() == span_after_first
    assert recorded == [("stop", second["tx_stop_ts"])]
