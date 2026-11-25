"""arm_level_watchdog 单测（R178、演进轮⑭ B100）：到点置停旗并回调恰一次、到点前撤弦
无事且幂等、elapsed_s 撤弦后冻结、回调抛异常不使定时器线程无声崩溃（异常 repr 留档
句柄）、入参不合格先于起定时器被拒且不起线程。

无硬件：停旗用 threading.Event，回调为内存计数；一律短超时＋带截止时间的轮询，
不依赖精确计时。
"""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable

import pytest

from src.tx_watchdog.arm_level_watchdog import arm_level_watchdog

#: 短超时上限（秒）——到点类用例的单档上限。
_LIMIT_S = 0.1
#: 轮询等待上限（秒）——到点正常在 limit_s 量级；到顶即判"未到点"。
_WAIT_S = 5.0
#: 轮询节拍（秒）。
_POLL_S = 0.002
#: limit_s 的非法取值：bool、0、负数、NaN、±inf、非数、None。
_BAD_LIMITS = [
    True,
    False,
    0,
    0.0,
    -1,
    -0.5,
    math.nan,
    math.inf,
    -math.inf,
    "1",
    None,
]


def _record(calls: list[tuple]) -> Callable[[str, float], None]:
    """把回调实参记进 calls 的触发回调。"""

    def _on_trip(scope: str, elapsed_s: float) -> None:
        calls.append((scope, elapsed_s))

    return _on_trip


def _wait_until(predicate, timeout_s: float = _WAIT_S) -> bool:
    """带截止时间的轮询等待（绝不无限阻塞）：谓词为真→True，到时仍假→False。"""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_S)
    return True


def _sleep_past(seconds: float) -> None:
    """等过一段时间（短睡分片）——只用于"过了 N 倍 limit_s 仍无事"的验证。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        time.sleep(_POLL_S)


def _new_threads(before: set[threading.Thread]) -> list[threading.Thread]:
    """before 之后新起且仍存活的线程。"""
    return [thread for thread in threading.enumerate() if thread not in before]


def _sole_new_thread(before: set[threading.Thread]) -> threading.Thread:
    """上弦后唯一的新线程（即定时器线程）。"""
    new = _new_threads(before)
    assert len(new) == 1
    return new[0]


def test_arm_level_watchdog_trips_at_limit() -> None:
    """(a) 到点：停旗被置、on_trip 恰一次且实参 ("level", limit_s)、fired() 真、scope()=="level"。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    before = set(threading.enumerate())

    handle = arm_level_watchdog(stop_event, _LIMIT_S, _record(calls))
    timer_thread = _sole_new_thread(before)
    assert timer_thread.daemon is True  # 守护线程：不拖住解释器退出
    try:
        assert stop_event.is_set() is False
        assert handle["fired"]() is False
        assert handle["scope"]() is None

        assert _wait_until(stop_event.is_set)
        assert _wait_until(handle["fired"])
        assert _wait_until(lambda: len(calls) == 1)
        # 定时器线程收尾后计数定格——"恰被调一次"。
        assert _wait_until(lambda: not timer_thread.is_alive())
        assert calls == [("level", _LIMIT_S)]
        assert handle["fired"]() is True
        assert handle["scope"]() == "level"
        assert handle["elapsed_s"]() == _LIMIT_S
        # 已触发：cancel() 返回 limit_s、无副作用（停旗照置、回调不再多一次）。
        assert handle["cancel"]() == _LIMIT_S
        assert calls == [("level", _LIMIT_S)]
        assert "trip_error" not in handle
    finally:
        stop_event.set()


def test_arm_level_watchdog_cancel_before_limit_is_silent() -> None:
    """(b) 到点前撤弦：过了 3 倍 limit_s 仍不置停旗、零次回调；cancel() 幂等且返回同一值。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    before = set(threading.enumerate())

    handle = arm_level_watchdog(stop_event, _LIMIT_S, _record(calls))
    timer_thread = _sole_new_thread(before)
    try:
        first = handle["cancel"]()
        assert 0.0 <= first < _LIMIT_S
        assert _wait_until(lambda: not timer_thread.is_alive())

        _sleep_past(3 * _LIMIT_S)
        assert stop_event.is_set() is False
        assert calls == []
        assert handle["fired"]() is False
        assert handle["scope"]() is None

        second = handle["cancel"]()
        assert second == first
        assert handle["elapsed_s"]() == first
    finally:
        stop_event.set()


@pytest.mark.parametrize("limit_s", [_LIMIT_S, 5], ids=["float", "int"])
def test_arm_level_watchdog_elapsed_s_freezes_on_cancel(limit_s: float) -> None:
    """(c) elapsed_s()：上弦后立刻读很小；撤弦后恒为冻结值（不再随时间增长）。"""
    stop_event = threading.Event()
    calls: list[tuple] = []

    handle = arm_level_watchdog(stop_event, limit_s, _record(calls))
    live = handle["elapsed_s"]()
    assert 0.0 <= live < limit_s

    frozen = handle["cancel"]()
    assert isinstance(frozen, float)
    assert live <= frozen < limit_s
    assert handle["elapsed_s"]() == frozen

    _sleep_past(_LIMIT_S)
    assert handle["elapsed_s"]() == frozen
    assert calls == []
    assert stop_event.is_set() is False


def test_arm_level_watchdog_on_trip_error_is_recorded() -> None:
    """(d) on_trip 抛异常：停旗仍被置、句柄 trip_error 含异常 repr、定时器线程正常结束。"""

    def _raise(scope: str, elapsed_s: float) -> None:
        raise RuntimeError("boom-on-trip")

    stop_event = threading.Event()
    before = set(threading.enumerate())

    handle = arm_level_watchdog(stop_event, 0.05, _raise)
    timer_thread = _sole_new_thread(before)
    try:
        assert _wait_until(stop_event.is_set)
        assert _wait_until(lambda: "trip_error" in handle)
        assert _wait_until(lambda: not timer_thread.is_alive())
        assert timer_thread not in threading.enumerate()  # 定时器线程已收干净
        assert "RuntimeError('boom-on-trip')" in handle["trip_error"]
        assert handle["fired"]() is True
        assert handle["scope"]() == "level"
        assert handle["elapsed_s"]() == 0.05
    finally:
        stop_event.set()


class _NoSet:
    """有 is_set()、没有 set() 的假停旗。"""


class _SetNotCallable:
    """set 不是可调用的假停旗。"""

    set = 1  # 故意的同名属性：模拟"有 set 但不可调用"的停旗鸭子


@pytest.mark.parametrize(
    "stop_event",
    [object(), None, _NoSet(), _SetNotCallable()],
    ids=["object", "None", "no-set", "set-not-callable"],
)
def test_arm_level_watchdog_rejects_bad_stop_event(stop_event: object) -> None:
    """(e) stop_event 缺可调用的 set()→ValueError 点名 stop_event，且不起线程。"""
    calls: list[tuple] = []
    before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        arm_level_watchdog(stop_event, _LIMIT_S, _record(calls))

    assert "stop_event" in str(excinfo.value)
    assert _new_threads(before) == []
    assert calls == []


@pytest.mark.parametrize("limit_s", _BAD_LIMITS, ids=repr)
def test_arm_level_watchdog_rejects_bad_limit(limit_s: object) -> None:
    """(e) limit_s 为 bool／0／负／NaN／±inf／非数／None→ValueError 点名 limit_s，且不起线程、不置停旗。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        arm_level_watchdog(stop_event, limit_s, _record(calls))

    assert "limit_s" in str(excinfo.value)
    assert _new_threads(before) == []
    assert stop_event.is_set() is False
    assert calls == []


@pytest.mark.parametrize("on_trip", [None, "cb", 42, object()], ids=repr)
def test_arm_level_watchdog_rejects_bad_on_trip(on_trip: object) -> None:
    """(e) on_trip 不可调用→ValueError 点名 on_trip，且不起线程、不置停旗。"""
    stop_event = threading.Event()
    before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        arm_level_watchdog(stop_event, _LIMIT_S, on_trip)

    assert "on_trip" in str(excinfo.value)
    assert _new_threads(before) == []
    assert stop_event.is_set() is False


def test_arm_level_watchdog_cancel_stops_the_timer_thread() -> None:
    """主会话补（B100）：撤弦须真正撤掉定时器线程——上限 30 秒的看门狗上弦后立即撤弦，
    定时器线程须在 1 秒内结束（只置作废标记、不调 timer.cancel() 的写法功能上看不出
    差别，但会让线程空等到到点：缺省单档上限 20 秒下每次撤弦都留下驻留 20 秒的线程）。"""
    stop_event = threading.Event()
    before = set(threading.enumerate())
    trips: list[tuple[str, float]] = []

    handle = arm_level_watchdog(stop_event, 30.0, lambda scope, elapsed_s: trips.append((scope, elapsed_s)))
    timer_thread = _sole_new_thread(before)

    assert handle["cancel"]() < 1.0
    timer_thread.join(timeout=1.0)

    assert not timer_thread.is_alive()
    assert handle["fired"]() is False
    assert stop_event.is_set() is False
    assert trips == []


def test_arm_level_watchdog_cancel_after_trip_waits_for_callback() -> None:
    """主会话补（B100 批间门处置）：已触发后的 cancel() 等到点回调收尾再返回——回调慢且
    出错时，cancel() 返回后句柄上已有 trip_error（此前立刻返回，调用方紧接着读句柄读
    不到那条“记事件出错”）。"""
    def _slow_raise(scope: str, elapsed_s: float) -> None:
        time.sleep(0.2)
        raise RuntimeError("slow-fail")

    stop_event = threading.Event()
    handle = arm_level_watchdog(stop_event, 0.05, _slow_raise)
    try:
        assert _wait_until(stop_event.is_set)
        assert handle["cancel"]() == 0.05
        assert "RuntimeError('slow-fail')" in handle["trip_error"]
    finally:
        stop_event.set()
