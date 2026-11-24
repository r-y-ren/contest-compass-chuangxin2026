"""record_emission_span 单测（R173、R176）：起点登记（终点暂空）／终点落位／再次 start 覆盖上一档／
无区间时 stop 为空操作／非法 edge 与 ts 拒收且状态不变／并发冒烟。

责任块写的 tested 策略是上游覆盖（execute_gb42590_protocol，波 C 接线）；本文件的直接
用例只为把边界锁住。区间状态是模块级单一状态（_STATE["span"]）：用例之间经 autouse
fixture 在锁内置回 None，避免串状态；读取直接看 _STATE["span"]（只读入口
current_emission_span 是 B98 的桩，本文件不依赖它）。
"""
from __future__ import annotations

import threading

import pytest

from src.shared import record_emission_span as span_module
from src.shared.record_emission_span import record_emission_span

#: 线程 join 上限（秒）——并发冒烟的两线程各几百次登记，正常在毫秒级收尾。
_JOIN_S = 5.0
#: 并发冒烟每线程的 start/stop 轮数。
_HAMMER_ROUNDS = 300


def _span() -> dict | None:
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


def test_record_emission_span_module_state_contract():
    """两模块之间的契约名在位：模块级 _LOCK（互斥锁）与 _STATE（恰含 "span" 键，
    fixture 清空后为 None）——current_emission_span（B98）靠这两个名字读取。"""
    assert isinstance(span_module._LOCK, type(threading.Lock()))
    assert set(span_module._STATE) == {"span"}
    assert span_module._STATE["span"] is None


@pytest.mark.parametrize("ts", [1234.5, 7])
def test_record_emission_span_start_opens_new_span(ts):
    """start：区间形如 {tx_start_ts, tx_stop_ts: None}——恰两键，起点落位且存成
    float（int 入参同样归一成 float），终点暂空表示发射中。"""
    record_emission_span("start", ts)

    assert _span() == {"tx_start_ts": float(ts), "tx_stop_ts": None}
    assert isinstance(_span()["tx_start_ts"], float)


def test_record_emission_span_stop_closes_current_span():
    """stop：当前区间的 tx_stop_ts 落位（起点不变）。"""
    record_emission_span("start", 1000.0)
    record_emission_span("stop", 1500.25)

    assert _span() == {"tx_start_ts": 1000.0, "tx_stop_ts": 1500.25}


def test_record_emission_span_start_overwrites_previous_span():
    """再次 start 覆盖上一档：只存当前这一档——上一档的终点不残留（无论上一档
    已闭合还是仍开着）。"""
    record_emission_span("start", 1000.0)
    record_emission_span("stop", 1500.0)
    record_emission_span("start", 2000.0)
    assert _span() == {"tx_start_ts": 2000.0, "tx_stop_ts": None}

    record_emission_span("start", 3000.0)  # 上一档未闭合即开新一档
    assert _span() == {"tx_start_ts": 3000.0, "tx_stop_ts": None}


def test_record_emission_span_stop_without_span_is_noop():
    """无区间时的 stop 为空操作：从未登记（或已被清空）→状态保持 None，不抛。"""
    record_emission_span("stop", 1500.0)

    assert _span() is None


@pytest.mark.parametrize("primed", [True, False], ids=["closed_span", "no_span"])
@pytest.mark.parametrize(
    "bad_edge",
    ["START", "Start", " start", "stop ", "", "begin", None, 1, b"start", ["start"]],
)
def test_record_emission_span_rejects_bad_edge_untouched(primed, bad_edge):
    """非法 edge→ValueError 且状态不变（大小写/空白不归一——归一只在协议层对模式
    做）：已闭合区间原样留住、无区间仍为 None；不可哈希入参同样落到 ValueError。"""
    if primed:
        record_emission_span("start", 1000.0)
        record_emission_span("stop", 1500.0)
    before = None if not primed else dict(_span())

    with pytest.raises(ValueError) as excinfo:
        record_emission_span(bad_edge, 2000.0)

    assert "edge" in str(excinfo.value)
    assert _span() == before


@pytest.mark.parametrize(
    "bad_ts",
    [True, False, float("nan"), float("inf"), float("-inf"), "123.4", None, [1.0]],
)
def test_record_emission_span_rejects_bad_ts_untouched(bad_ts):
    """非法 ts→ValueError 且状态不变（start、stop 两个边缘都拒）：bool、NaN、±inf、
    str、None 等都不是有限实数——起点不会被写脏、终点不会被写坏。"""
    record_emission_span("start", 1000.0)
    record_emission_span("stop", 1500.0)
    before = dict(_span())

    for edge in ("start", "stop"):
        with pytest.raises(ValueError) as excinfo:
            record_emission_span(edge, bad_ts)
        assert "ts" in str(excinfo.value)
        assert _span() == before


def test_record_emission_span_concurrent_start_stop_smoke():
    """并发冒烟：两个线程各做几百次 start/stop——不抛；线程限时收尾；最终状态仍是
    含两键的 dict（终点是否落位取决于两线程的交错，不作断言）。"""
    errors: list[BaseException] = []

    def _hammer(offset: float) -> None:
        try:
            for k in range(_HAMMER_ROUNDS):
                record_emission_span("start", float(k) + offset)
                record_emission_span("stop", float(k) + offset + 0.5)
        except BaseException as exc:  # noqa: BLE001 - 记录后由主线程断言
            errors.append(exc)

    threads = [
        threading.Thread(target=_hammer, args=(offset,), name=f"span-hammer-{index}", daemon=True)
        for index, offset in enumerate((0.0, 10_000.0))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=_JOIN_S)

    assert all(not thread.is_alive() for thread in threads)
    assert errors == []
    span = _span()
    assert isinstance(span, dict)
    assert set(span) == {"tx_start_ts", "tx_stop_ts"}
    assert isinstance(span["tx_start_ts"], float)
    assert span["tx_stop_ts"] is None or isinstance(span["tx_stop_ts"], float)
