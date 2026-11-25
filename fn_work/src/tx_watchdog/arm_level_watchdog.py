"""单档计时器：到时置停旗并回调，返回可取消句柄（R178）——重写规约与签名意图详见 fn_docs/responsibility.md。

R178（演进轮⑭ 2026-11-25 B100）：发射看门狗的单档一道。window 模式下干扰发射由线程
循环产出、收到停止信号才停——单档自发射起点起超过上限（协议模块常量 20 秒）即置
stop_event 停发射：先停发射、后回调记事件。本档正常结束由调用方 cancel() 撤弦
（无事）。上限可注入：测试用短超时验证到点行为。到点回调与 cancel() 可能同时发生
——一把锁保证"触发"与"撤弦"互斥，二者只有一个生效；threading.Timer.cancel() 拦
不住已出队的回调，迟到的回调据同一把锁下的撤弦标记自行作废。
"""
from __future__ import annotations

import math
import threading
import time
from typing import Callable

#: 定时器线程名（线程转储／排障可辨；与循环发射线程 repeating-tx 并列）。
_TIMER_THREAD_NAME = "tx-watchdog-level"

#: 已触发后 cancel() 等到点回调收尾的上限（秒）：回调只落一条事件，正常在毫秒内；
#: 到顶仍未收尾也如实返回（trip_error 此刻可能尚未落键）。
_TRIP_JOIN_S = 2.0


def _is_finite_number(value: object) -> bool:
    """value 是否为可按 float 表示的有限数：int 或 float（bool 拒），NaN／±inf 拒。

    超出 float 可表示范围的 int（如 10**400）同样拒——它当不了秒数用；不拒的话
    math.isfinite 抛的是 OverflowError，漏出非 ValueError（口径同
    check_run_emission_budget）。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # int 大到转不成 float
        return False


def arm_level_watchdog(stop_event: threading.Event, limit_s: float, on_trip: Callable[[str, float], None]) -> dict:
    """单档计时器：到时置停旗并回调，返回可取消句柄（R178）（详见 fn_docs/responsibility.md）。

    输入: stop_event（停旗，须具备可调用的 set()——只置不自建）、limit_s（单档上限
        秒）、on_trip（触发回调，签名 (scope, elapsed_s)——到点实参
        ("level", limit_s)） /
    输出: 句柄 {'cancel', 'elapsed_s', 'fired', 'scope'}（四个可调用）——
        cancel()：未触发且未撤过→撤弦、冻结时长并返回自上弦起的秒数（float）；
        已撤过→同一冻结值（幂等、无副作用）；已触发→limit_s，并等到点回调收尾（至多
        _TRIP_JOIN_S 秒）再返回——回调出错时 trip_error 是事后补键，不等则调用方读不到。
        elapsed_s()：自上弦起的秒数；撤弦后为冻结值；触发后为 limit_s。
        fired()：是否已触发。scope()：未触发→None；触发后→"level"。句柄另含
        'trip_error'（仅当到点路径抛过异常：repr 字符串） /
    错误: 入参不合格→ValueError（消息点名参数、带收到的值）——均先于起定时器。
        到点路径上的异常不上抛（定时器线程里无人接）：停发射已完成、不回滚，
        以 repr 留档在句柄 'trip_error'。
    """
    if not callable(getattr(stop_event, "set", None)):
        raise ValueError(f"stop_event 须具备可调用的 set()，收到 {stop_event!r}")
    if not _is_finite_number(limit_s) or limit_s <= 0:
        raise ValueError(f"limit_s 须为正有限数（秒），收到 {limit_s!r}")
    if not callable(on_trip):
        raise ValueError(f"on_trip 须可调用，收到 {on_trip!r}")

    limit = float(limit_s)
    lock = threading.Lock()
    state = {"fired": False, "cancelled": False, "frozen_s": 0.0}
    handle: dict = {}
    armed_at = time.monotonic()

    def _trip() -> None:
        # 到点（定时器线程内）按序：置已触发→置停旗（先停发射）→回调记事件。
        with lock:
            if state["cancelled"]:  # 撤弦抢先：本回调迟到，自行作废。
                return
            state["fired"] = True
        try:
            stop_event.set()
            on_trip("level", limit)
        except Exception as exc:  # noqa: BLE001 - 定时器线程不得无声崩溃：异常留档在句柄
            handle["trip_error"] = repr(exc)

    # 守护线程：不拖住解释器退出——看门狗只该停发射，不该挂住进程。
    timer = threading.Timer(limit, _trip)
    timer.name = _TIMER_THREAD_NAME
    timer.daemon = True
    timer.start()

    def _cancel() -> float:
        # 到点回调此刻仍在定时器线程里跑（它出错时事后往句柄补 trip_error）——已触发
        # 的那一支等它收尾（有上限）再返回：否则调用方紧接着读句柄读不到 trip_error
        # （B100 批间门处置·三轴 Minor-2）。_trip 只在开头取锁，此刻早已放锁，这里持锁
        # 等它不会死锁。
        with lock:
            if state["fired"]:  # 触发抢先：发射已停，撤弦无事可做
                timer.join(timeout=_TRIP_JOIN_S)
                return limit
            if not state["cancelled"]:
                state["cancelled"] = True
                state["frozen_s"] = time.monotonic() - armed_at
                # cancel() 拦不住已出队的回调——那支回调会在锁上等到撤弦标记后作废。
                timer.cancel()
            return state["frozen_s"]

    def _elapsed_s() -> float:
        with lock:
            if state["fired"]:
                return limit
            if state["cancelled"]:
                return state["frozen_s"]
            return time.monotonic() - armed_at

    def _fired() -> bool:
        with lock:
            return state["fired"]

    def _scope() -> str | None:
        with lock:
            return "level" if state["fired"] else None

    # 句柄即到点回调持有的那个 dict（trip_error 由定时器线程事后补键）——另起一个
    # 字面量返回的话，调用方永远读不到 trip_error。
    handle.update(cancel=_cancel, elapsed_s=_elapsed_s, fired=_fired, scope=_scope)
    return handle
