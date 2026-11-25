"""tx_watchdog 单测（R178、演进轮⑭ B100）：单档到点（scope=level）／单轮账先到顶
（scope=run）／余量恰等于单档上限（scope=level）／余量已用尽立即触发／正常撤弦把实际
发射时长计入累计账（幂等、不触发）／多档累计／回调抛异常留档／validate_watchdog_setup
对不合法参数一律 ValueError 点名参数——且不置停旗、不起定时器。

无硬件：停旗用 threading.Event，回调为内存计数；一律短超时＋带截止时间的轮询，
不依赖精确计时。
"""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable

import pytest

from src.tx_watchdog.tx_watchdog import tx_watchdog, validate_watchdog_setup

#: 轮询等待上限（秒）——到点正常在 0.1 秒量级；到顶即判"未到点"。
_WAIT_S = 5.0
#: 轮询节拍（秒）。
_POLL_S = 0.002
#: 时长断言的绝对容差（秒）——覆盖调度抖动，不依赖精确计时。
_ABS_S = 0.03
#: 合法参数样本（校验类用例的"其余三项都合法"基准）。
_GOOD_LIMITS = {"level_s": 1.0, "run_s": 10.0}
_GOOD_BUDGET = {"emitted_s": 0.0}
#: 上限值的非法取值：0、负数、NaN、±inf、bool、非数、None。
_BAD_POSITIVES = [0, -1, math.nan, math.inf, -math.inf, True, False, "1", None]
#: 累计账读数的非法取值：负数、NaN、±inf、bool、非数、None（0 合法）。
_BAD_NON_NEGATIVES = [-0.1] + _BAD_POSITIVES[2:]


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
    """等过一段时间（短睡分片）——只用于"约 N 秒后撤弦"与"过了 N 倍上限仍无事"的验证。"""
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


def test_tx_watchdog_level_trip() -> None:
    """(f) 单档到点：limits {level_s: 0.1, run_s: 10}、账 0.0 → ("level", 0.1)、scope=="level"。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    budget = dict(_GOOD_BUDGET)
    before = set(threading.enumerate())

    handle = tx_watchdog(stop_event, {"level_s": 0.1, "run_s": 10}, _record(calls), budget)
    timer_thread = _sole_new_thread(before)
    assert timer_thread.daemon is True  # 守护线程：不拖住解释器退出
    try:
        assert stop_event.is_set() is False
        assert handle["fired"]() is False
        assert handle["scope"]() is None

        assert _wait_until(stop_event.is_set)
        assert _wait_until(handle["fired"])
        assert _wait_until(lambda: len(calls) == 1)
        assert _wait_until(lambda: not timer_thread.is_alive())
        assert calls == [("level", 0.1)]
        assert handle["fired"]() is True
        assert handle["scope"]() == "level"
        assert handle["elapsed_s"]() == 0.1
        assert "trip_error" not in handle
        # 已触发：该轮已中止，cancel() 不把本档时长计入累计账。
        assert handle["cancel"]() == 0.1
        assert budget == {"emitted_s": 0.0}
    finally:
        stop_event.set()


def test_tx_watchdog_run_budget_trips_first() -> None:
    """(g) 单轮账先到顶：limits {level_s: 5, run_s: 0.3}、账 0.2 → 约 0.1 秒后触发、scope=="run"。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    limits = {"level_s": 5, "run_s": 0.3}
    before = set(threading.enumerate())

    armed_at = time.monotonic()
    handle = tx_watchdog(stop_event, limits, _record(calls), {"emitted_s": 0.2})
    timer_thread = _sole_new_thread(before)
    try:
        assert _wait_until(stop_event.is_set)
        seconds_to_trip = time.monotonic() - armed_at
        assert _wait_until(lambda: len(calls) == 1)
        assert _wait_until(lambda: not timer_thread.is_alive())

        # 是单轮余量（约 0.1 秒）而不是单档上限（5 秒）把定时器提前带到点的。
        assert 0.05 <= seconds_to_trip < limits["level_s"] / 2
        assert calls[0][0] == "run"
        assert calls[0][1] == pytest.approx(0.3)
        assert handle["fired"]() is True
        assert handle["scope"]() == "run"
        assert handle["elapsed_s"]() == pytest.approx(0.1)
    finally:
        stop_event.set()


def test_tx_watchdog_remaining_equal_to_level_is_level_scope() -> None:
    """(h) 余量恰等于单档上限（账 0.0、run_s == level_s）→ scope 为 "level"。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    before = set(threading.enumerate())

    handle = tx_watchdog(stop_event, {"level_s": 0.1, "run_s": 0.1}, _record(calls), dict(_GOOD_BUDGET))
    timer_thread = _sole_new_thread(before)
    try:
        assert _wait_until(stop_event.is_set)
        assert _wait_until(lambda: len(calls) == 1)
        assert _wait_until(lambda: not timer_thread.is_alive())
        assert calls == [("level", 0.1)]
        assert handle["scope"]() == "level"
        assert handle["fired"]() is True
    finally:
        stop_event.set()


@pytest.mark.parametrize("emitted", [0.5, 0.3], ids=["over-limit", "exactly-at-limit"])
def test_tx_watchdog_run_budget_exhausted_trips_immediately(emitted: float) -> None:
    """(i) 余量已用尽（账 ≥ run_s）：立即触发、scope=="run"、实参 ("run", emitted)、cancel() 不动累计账。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    budget = {"emitted_s": emitted}
    before = set(threading.enumerate())

    handle = tx_watchdog(stop_event, {"level_s": 0.1, "run_s": 0.3}, _record(calls), budget)

    assert stop_event.is_set() is True  # 不等：返回前停旗已置
    assert calls == [("run", emitted)]
    assert handle["fired"]() is True
    assert handle["scope"]() == "run"
    assert handle["elapsed_s"]() == emitted
    assert handle["cancel"]() == emitted
    assert budget == {"emitted_s": emitted}
    assert _new_threads(before) == []  # 不起定时器

    _sleep_past(3 * 0.1)
    assert calls == [("run", emitted)]  # 没有迟到的第二次回调
    assert budget == {"emitted_s": emitted}


def test_tx_watchdog_cancel_charges_actual_emission() -> None:
    """(j) 正常撤弦：0.05 秒后 cancel() → 实际时长计入累计账、不触发；再撤一次幂等。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    limits = {"level_s": 0.1, "run_s": 10}
    budget = dict(_GOOD_BUDGET)
    before = set(threading.enumerate())

    handle = tx_watchdog(stop_event, limits, _record(calls), budget)
    timer_thread = _sole_new_thread(before)
    try:
        _sleep_past(0.05)
        elapsed = handle["cancel"]()
        assert elapsed == pytest.approx(0.05, abs=_ABS_S)
        assert budget["emitted_s"] == elapsed
        assert budget["emitted_s"] == pytest.approx(0.05, abs=_ABS_S)
        assert handle["fired"]() is False
        assert handle["scope"]() is None
        assert _wait_until(lambda: not timer_thread.is_alive())

        _sleep_past(3 * limits["level_s"])
        assert stop_event.is_set() is False
        assert calls == []
        assert handle["fired"]() is False

        # 幂等：再撤一次返回同一值，累计账不重复加。
        assert handle["cancel"]() == elapsed
        assert budget["emitted_s"] == elapsed
        assert handle["elapsed_s"]() == elapsed
    finally:
        stop_event.set()


def test_tx_watchdog_accumulates_across_levels() -> None:
    """(k) 多档累计：同一个 run_budget 连续上弦撤弦三次（每次约 0.05 秒）→ 累计账≈0.15。"""
    stop_event = threading.Event()
    calls: list[tuple] = []
    limits = {"level_s": 0.2, "run_s": 10}
    budget = dict(_GOOD_BUDGET)

    for _ in range(3):
        before = set(threading.enumerate())
        handle = tx_watchdog(stop_event, limits, _record(calls), budget)
        timer_thread = _sole_new_thread(before)
        _sleep_past(0.05)
        handle["cancel"]()
        assert _wait_until(lambda: not timer_thread.is_alive())

    assert abs(budget["emitted_s"] - 0.15) < 0.05
    assert stop_event.is_set() is False
    assert calls == []


@pytest.mark.parametrize("path", ["timer", "immediate"])
def test_tx_watchdog_on_trip_error_is_recorded(path: str) -> None:
    """(l) on_trip 抛异常：停旗仍被置、句柄 trip_error 含异常 repr（到点与立即触发两路）。"""

    def _raise(scope: str, elapsed_s: float) -> None:
        raise RuntimeError("boom-on-trip")

    stop_event = threading.Event()
    if path == "timer":
        limits = {"level_s": 0.05, "run_s": 10}
        budget = {"emitted_s": 0.0}
    else:
        limits = {"level_s": 0.05, "run_s": 0.3}
        budget = {"emitted_s": 0.5}
    before = set(threading.enumerate())

    handle = tx_watchdog(stop_event, limits, _raise, budget)

    try:
        assert _wait_until(stop_event.is_set)
        assert _wait_until(lambda: "trip_error" in handle)
        assert "RuntimeError('boom-on-trip')" in handle["trip_error"]
        assert handle["fired"]() is True
        assert handle["scope"]() == ("level" if path == "timer" else "run")
    finally:
        stop_event.set()
    # 定时器线程收干净，不留到后续用例。
    assert _wait_until(lambda: _new_threads(before) == [])


def test_tx_watchdog_validate_accepts_good_setup() -> None:
    """合法参数：validate_watchdog_setup 返回 None，不置停旗、不起线程（多余键忽略、int 值照收）。"""
    stop_event = threading.Event()
    before = set(threading.enumerate())

    result = validate_watchdog_setup(
        stop_event, {"level_s": 20, "run_s": 240, "note": "多余键忽略"}, _record([]), {"emitted_s": 0}
    )

    assert result is None
    assert stop_event.is_set() is False
    assert _new_threads(before) == []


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
def test_tx_watchdog_rejects_bad_stop_event(stop_event: object) -> None:
    """(m) stop_event 缺可调用的 set()→ValueError 点名 stop_event；tx_watchdog 同拒且不起线程。"""
    before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        validate_watchdog_setup(stop_event, dict(_GOOD_LIMITS), _record([]), dict(_GOOD_BUDGET))
    assert "stop_event" in str(excinfo.value)

    with pytest.raises(ValueError) as excinfo:
        tx_watchdog(stop_event, dict(_GOOD_LIMITS), _record([]), dict(_GOOD_BUDGET))
    assert "stop_event" in str(excinfo.value)
    assert _new_threads(before) == []


def _bad_setup_cases() -> list:
    """limits／on_trip／run_budget 的不合法样本：(limits, on_trip, run_budget, 消息应含的参数名, 消息应含的收到的值)。"""
    cases = [
        pytest.param(None, _record([]), dict(_GOOD_BUDGET), "limits", "None", id="limits-None"),
        pytest.param("x", _record([]), dict(_GOOD_BUDGET), "limits", "'x'", id="limits-str"),
        pytest.param(0.0, _record([]), dict(_GOOD_BUDGET), "limits", "0.0", id="limits-float"),
        pytest.param(
            [("level_s", 1.0), ("run_s", 10.0)], _record([]), dict(_GOOD_BUDGET), "limits", "level_s", id="limits-list"
        ),
        pytest.param({}, _record([]), dict(_GOOD_BUDGET), "limits", "level_s", id="limits-empty"),
        pytest.param(
            {"level_s": 1.0}, _record([]), dict(_GOOD_BUDGET), "limits", "run_s", id="limits-missing-run_s"
        ),
        pytest.param(
            {"run_s": 10.0}, _record([]), dict(_GOOD_BUDGET), "limits", "level_s", id="limits-missing-level_s"
        ),
        pytest.param(dict(_GOOD_LIMITS), None, dict(_GOOD_BUDGET), "on_trip", "None", id="on_trip-None"),
        pytest.param(dict(_GOOD_LIMITS), "cb", dict(_GOOD_BUDGET), "on_trip", "'cb'", id="on_trip-str"),
        pytest.param(dict(_GOOD_LIMITS), 42, dict(_GOOD_BUDGET), "on_trip", "42", id="on_trip-int"),
        pytest.param(dict(_GOOD_LIMITS), _record([]), None, "run_budget", "None", id="run_budget-None"),
        pytest.param(dict(_GOOD_LIMITS), _record([]), 0.0, "run_budget", "0.0", id="run_budget-float"),
        pytest.param(dict(_GOOD_LIMITS), _record([]), "0", "run_budget", "'0'", id="run_budget-str"),
        pytest.param(
            dict(_GOOD_LIMITS), _record([]), {"elapsed_s": 0.0}, "run_budget", "emitted_s", id="run_budget-missing-key"
        ),
    ]
    for key in ("level_s", "run_s"):
        for value in _BAD_POSITIVES:
            cases.append(
                pytest.param(
                    {**_GOOD_LIMITS, key: value},
                    _record([]),
                    dict(_GOOD_BUDGET),
                    "limits",
                    repr(value),
                    id=f"limits-{key}={value!r}",
                )
            )
    for value in _BAD_NON_NEGATIVES:
        cases.append(
            pytest.param(
                dict(_GOOD_LIMITS),
                _record([]),
                {"emitted_s": value},
                "run_budget",
                repr(value),
                id=f"run_budget-emitted_s={value!r}",
            )
        )
    return cases


@pytest.mark.parametrize(("limits", "on_trip", "run_budget", "param_name", "received"), _bad_setup_cases())
def test_tx_watchdog_rejects_bad_setup(
    limits: object, on_trip: object, run_budget: object, param_name: str, received: str
) -> None:
    """(m) limits／on_trip／run_budget 不合法→ValueError 点名参数并带收到的值；tx_watchdog 同拒、不置停旗、不起定时器。"""
    stop_event = threading.Event()
    before = set(threading.enumerate())

    with pytest.raises(ValueError) as excinfo:
        validate_watchdog_setup(stop_event, limits, on_trip, run_budget)
    message = str(excinfo.value)
    assert message.startswith(param_name)
    assert received in message

    with pytest.raises(ValueError) as excinfo:
        tx_watchdog(stop_event, limits, on_trip, run_budget)
    assert message == str(excinfo.value)
    assert stop_event.is_set() is False
    assert _new_threads(before) == []


def test_tx_watchdog_run_scope_survives_float_sum_tie() -> None:
    """主会话补（B100）：单轮账先到顶的判定不受浮点求和平局影响——已发射 0.003、上限
    0.013 时“已发射＋本次计时”＝0.012999…998 < 0.013（差半个 ulp）；计时被单轮余量截短
    即 scope="run"（曾因求和比较把它误判成 "level"、elapsed_s 记成单档上限 5 秒）。"""
    trips: list[tuple[str, float]] = []
    stop_event = threading.Event()
    handle = tx_watchdog(
        stop_event,
        {"level_s": 5.0, "run_s": 0.013},
        lambda scope, elapsed_s: trips.append((scope, elapsed_s)),
        {"emitted_s": 0.003},
    )
    try:
        assert _wait_until(lambda: handle["fired"]())
        assert _wait_until(lambda: len(trips) == 1)
    finally:
        handle["cancel"]()

    assert trips[0][0] == "run"
    assert trips[0][1] == pytest.approx(0.013)
    assert handle["scope"]() == "run"


def test_tx_watchdog_settle_adds_post_cancel_tail_once() -> None:
    """主会话补（B100 批间门处置）：settle 把“撤弦之后才停下的那段发射”补进累计账——
    只在撤过弦且未触发时有效、只补一次；没撤弦先补是空操作；负数／非法时长 ValueError
    且不动账。"""
    stop_event = threading.Event()
    budget = {"emitted_s": 1.0}
    before = set(threading.enumerate())
    handle = tx_watchdog(stop_event, dict(_GOOD_LIMITS), _record([]), budget)
    timer_thread = _sole_new_thread(before)
    try:
        handle["settle"](0.3)
        assert budget == {"emitted_s": 1.0}  # 没撤弦：不补

        elapsed = handle["cancel"]()
        handle["settle"](0.3)
        assert budget["emitted_s"] == pytest.approx(1.0 + elapsed + 0.3)
        handle["settle"](0.3)
        assert budget["emitted_s"] == pytest.approx(1.0 + elapsed + 0.3)  # 只补一次

        for bad in [-0.1, math.nan, math.inf, True, "0.1", None]:
            with pytest.raises(ValueError, match="tail_s"):
                handle["settle"](bad)
        assert budget["emitted_s"] == pytest.approx(1.0 + elapsed + 0.3)
    finally:
        stop_event.set()
    assert _wait_until(lambda: not timer_thread.is_alive())


@pytest.mark.parametrize("path", ["timer", "immediate"])
def test_tx_watchdog_settle_is_noop_after_trip(path: str) -> None:
    """主会话补（B100 批间门处置）：已触发（到点与余量用尽立即触发两路）的看门狗——
    cancel() 之后 settle() 是空操作：该轮已中止，累计账不动。"""
    stop_event = threading.Event()
    budget = {"emitted_s": 0.0}
    limits = {"level_s": 0.05, "run_s": 10}
    if path == "immediate":
        limits = {"level_s": 0.05, "run_s": 0.3}
        budget = {"emitted_s": 0.5}

    handle = tx_watchdog(stop_event, limits, _record([]), budget)
    try:
        assert _wait_until(handle["fired"])
    finally:
        handle["cancel"]()
    handle["settle"](0.3)

    assert budget == {"emitted_s": budget["emitted_s"]}
    assert budget["emitted_s"] == (0.5 if path == "immediate" else 0.0)
