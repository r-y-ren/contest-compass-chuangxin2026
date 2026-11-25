"""current_emission_span 单测（R173、R176，演进轮⑭ B98+ 波 A）：读写往返／返回副本／与写方并发。

区间状态是 record_emission_span 的模块级单一状态（_STATE["span"]）：用例之间经 autouse
fixture 在锁内置回 None（写法同 test_record_emission_span）。写入一律走真实的
record_emission_span、读取走被测的 current_emission_span——锁的是两个模块共用同一把锁、
同一份状态（任一方改名或各自为政即红）。并发用例读写双方各让出执行权，理由见该用例。
"""
from __future__ import annotations

import threading
import time

import pytest

from src.shared import record_emission_span as span_module
from src.shared.current_emission_span import current_emission_span
from src.shared.record_emission_span import record_emission_span

#: 线程 join 上限（秒）——并发用例的两线程各几百轮，正常在毫秒级收尾。
_JOIN_S = 5.0
#: 并发用例每线程的 start/stop 轮数。
_HAMMER_ROUNDS = 300
#: 并发用例两线程的时间戳偏移（毫秒）——互不重叠，便于区分来源。
_HAMMER_OFFSETS = (0.0, 10_000.0)
#: 合法读取结果的键集。
_SPAN_KEYS = {"tx_start_ts", "tx_stop_ts"}


def _state_span() -> dict | None:
    """在锁内读当前区间对象（用例只读，不改）。"""
    with span_module._LOCK:
        return span_module._STATE["span"]


@pytest.fixture(autouse=True)
def _clean_span():
    """每例前后在锁内把区间状态置回 None（模块级单一状态，避免用例间串状态）。"""
    with span_module._LOCK:
        span_module._STATE["span"] = None
    yield
    with span_module._LOCK:
        span_module._STATE["span"] = None


def test_current_emission_span_round_trip():
    """读写往返：未登记→None；start 后→起点落位、终点 None（发射中）；stop 后→终点
    落位成闭合区间；再次 start 覆盖上一档（上一档的终点不残留）。"""
    assert current_emission_span() is None

    record_emission_span("start", 1000.0)
    assert current_emission_span() == {"tx_start_ts": 1000.0, "tx_stop_ts": None}

    record_emission_span("stop", 1500.0)
    assert current_emission_span() == {"tx_start_ts": 1000.0, "tx_stop_ts": 1500.0}

    record_emission_span("start", 2000.0)
    assert current_emission_span() == {"tx_start_ts": 2000.0, "tx_stop_ts": None}

    record_emission_span("stop", 2500.0)
    assert current_emission_span() == {"tx_start_ts": 2000.0, "tx_stop_ts": 2500.0}


def test_current_emission_span_returns_copy():
    """返回值是副本：连续两次返回的不是同一对象，也都不是状态里的那个对象；改动
    返回值（改键值、加键）不影响下一次读到的状态。"""
    record_emission_span("start", 1000.0)
    expected = {"tx_start_ts": 1000.0, "tx_stop_ts": None}

    first = current_emission_span()
    second = current_emission_span()

    assert first == second == expected
    assert first is not second
    assert first is not _state_span() and second is not _state_span()

    first["tx_stop_ts"] = 9999.0  # 改键值
    assert current_emission_span() == expected

    second["extra"] = 1  # 加键
    assert current_emission_span() == expected


def test_current_emission_span_concurrent_with_writer():
    """与写方并发：两个线程各做几百次 start/stop，主线程同时反复读取——不抛；每次读到
    的都是 None 或恰含 tx_start_ts、tx_stop_ts 两键的 dict；读方确在写方活跃期间读到
    （至少一次，防空转）；写方限时收尾。读到的终点是否落位取决于交错，不作断言。

    让出（time.sleep(0)）是本用例成立的前提而非点缀（Python 3.14 实测）：持有 GIL 的
    线程不主动让出时，别的线程要等 GIL 切换间隔才接得上（毫秒级）；主动让出则立即
    交接（微秒级）。故写方不让，主线程头一次读要被饿到写方写完才返回；读方不让，
    写方一轮也插不进两次读之间。两边各让一步，几百轮内主线程才读得上百次。"""
    errors: list[BaseException] = []
    malformed: list = []

    def _hammer(offset: float) -> None:
        try:
            for k in range(_HAMMER_ROUNDS):
                record_emission_span("start", float(k) + offset)
                time.sleep(0)  # 让出执行权：读方得以在发射中读到
                record_emission_span("stop", float(k) + offset + 0.5)
                time.sleep(0)  # 让出执行权：读方得以在两轮之间读到
        except BaseException as exc:  # noqa: BLE001 - 记录后由主线程断言
            errors.append(exc)

    threads = [
        threading.Thread(
            target=_hammer,
            args=(offset,),
            name=f"span-hammer-{index}",
            daemon=True,
        )
        for index, offset in enumerate(_HAMMER_OFFSETS)
    ]
    reads = 0
    for thread in threads:
        thread.start()
    try:
        while any(thread.is_alive() for thread in threads):
            span = current_emission_span()
            reads += 1
            if not (span is None or (isinstance(span, dict) and set(span) == _SPAN_KEYS)):
                malformed.append(span)
            time.sleep(0)  # 让出执行权：写方得以在两次读之间推进
    finally:
        for thread in threads:
            thread.join(timeout=_JOIN_S)

    assert all(not thread.is_alive() for thread in threads)
    assert errors == []
    assert malformed == []
    assert reads >= 1


def test_current_emission_span_blocks_while_writer_holds_lock():
    """读取口与写方共用同一把锁（B98+ 批间门处置·对抗 H5）：写方持锁期间读取必须
    阻塞，锁释放后才返回完整区间——去掉读取处的锁（变异体）则读取不被挡，本例必红
    （此前的并发用例靠让出执行权各写各读，去锁不红）。"""
    record_emission_span("start", 1000.0)
    seen: dict = {}
    with span_module._LOCK:  # 主线程充任“持锁的写方”
        reader = threading.Thread(
            target=lambda: seen.update(current_emission_span() or {})
        )
        reader.start()
        reader.join(0.2)
        assert reader.is_alive()  # 持锁期间读取被挡在锁外
    reader.join(_JOIN_S)
    assert not reader.is_alive()
    assert seen == {"tx_start_ts": 1000.0, "tx_stop_ts": None}
