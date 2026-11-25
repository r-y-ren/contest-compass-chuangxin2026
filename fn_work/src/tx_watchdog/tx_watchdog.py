"""发射看门狗编排：单档上弦与单轮累计判定，超限置停旗并回调记事件；返回句柄（R178）——重写规约与签名意图详见 fn_docs/responsibility.md。

R178（演进轮⑭ 2026-11-25 B100）：window 模式下干扰发射由线程循环产出、收到停止信号
才停——异常路径若没把停旗发出去，干扰机会一直开着。本函数是防故障安全网、不是授权
预算：每档发射起点之后上弦，单档超过 level_s（协议模块常量 20 秒）、或单轮累计发射
达到 run_s（240 秒）即置 stop_event 停发射，并经回调记 tx_watchdog{scope, elapsed_s}
事件。burst 不设看门狗。

单轮累计账 run_budget={"emitted_s": …} 由调用方跨档持有：本档正常结束 cancel() 撤弦
时把实际发射时长计入；看门狗触发则不计（该轮已中止）。有效计时＝min(level_s,
run_s − emitted_s)——单轮账先到顶时定时器提前到点，余量已用尽则不起定时器立即触发。
"""
from __future__ import annotations

import math
import threading
from typing import Callable

from src.tx_watchdog.arm_level_watchdog import arm_level_watchdog
from src.tx_watchdog.check_run_emission_budget import check_run_emission_budget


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


def validate_watchdog_setup(stop_event: threading.Event, limits: dict, on_trip: Callable[[str, float], None], run_budget: dict) -> None:
    """发射前校验看门狗参数：只校验、不起定时器、不置停旗（R178、演进轮⑭ B100）。

    供 start_level_emission 在起发射线程之前调用——看门狗参数不合法就不该开始发射
    （发射后才发现的话，要么无看门狗裸奔、要么发了半档才报错）；tx_watchdog 开头也
    先调它：校验必须先于任何停旗与定时器。

    输入: 同 tx_watchdog（stop_event、limits、on_trip、run_budget） /
    输出: None /
    错误: stop_event 不备可调用的 set()；limits 非 dict、缺 "level_s" 或 "run_s"、
        两值有非正有限数（bool 拒）；on_trip 不可调用；run_budget 非 dict、缺
        "emitted_s"、值非非负有限数（bool 拒） →ValueError（消息点名参数、带收到
        的值）。
    """
    if not callable(getattr(stop_event, "set", None)):
        raise ValueError(f"stop_event 须具备可调用的 set()，收到 {stop_event!r}")
    if not isinstance(limits, dict):
        raise ValueError(
            f'limits 须为含 "level_s" 与 "run_s"（均为正有限数，秒）的 dict，收到 {limits!r}'
        )
    for key in ("level_s", "run_s"):
        if key not in limits:
            raise ValueError(
                f'limits 缺 "{key}"（须齐备 level_s 与 run_s，均为正有限数，秒），收到 {limits!r}'
            )
        value = limits[key]
        if not _is_finite_number(value) or value <= 0:
            raise ValueError(f'limits["{key}"] 须为正有限数（秒），收到 {value!r}')
    if not callable(on_trip):
        raise ValueError(f"on_trip 须可调用，收到 {on_trip!r}")
    if not isinstance(run_budget, dict):
        raise ValueError(
            f'run_budget 须为含 "emitted_s"（非负有限数，秒）的 dict，收到 {run_budget!r}'
        )
    if "emitted_s" not in run_budget:
        raise ValueError(
            f'run_budget 缺 "emitted_s"（单轮累计发射时长，秒），收到 {run_budget!r}'
        )
    if not _is_finite_number(run_budget["emitted_s"]) or run_budget["emitted_s"] < 0:
        raise ValueError(
            f'run_budget["emitted_s"] 须为非负有限数（秒），收到 {run_budget["emitted_s"]!r}'
        )


def tx_watchdog(stop_event: threading.Event, limits: dict, on_trip: Callable[[str, float], None], run_budget: dict) -> dict:
    """发射看门狗编排：单档上弦与单轮累计判定，超限置停旗并回调记事件；返回句柄（R178）（详见 fn_docs/responsibility.md）。

    输入: stop_event（停旗，须具备可调用的 set()——只置不自建）、limits（上限，秒：
        须齐备 "level_s" 与 "run_s"，均为正有限数；多余键忽略）、on_trip（触发回调，
        签名 (scope, elapsed_s)，scope 为 "level" 或 "run"）、run_budget（调用方跨档
        持有的单轮累计账 {"emitted_s": 已累计秒}——上弦时读数，撤弦时回写） /
    输出: 句柄 {'cancel', 'elapsed_s', 'fired', 'scope'}（四个可调用）——
        cancel()：撤弦并返回本档实际发射时长 elapsed；内层未触发时把 elapsed 累加进
        run_budget["emitted_s"]（只加一次：再调返回同一值、不重复累加）；已触发则
        不累加（该轮已中止）。elapsed_s()：透传内层（余量已用尽而立即触发的那一支
        恒为 emitted）。fired()：是否已触发。scope()：未触发→None；触发后→"level"
        或 "run"。句柄另含 'trip_error'（仅当 on_trip 抛过异常：repr 字符串） /
    错误: 入参不合格→ValueError（经 validate_watchdog_setup——先于任何停旗与定时
        器）；触发路径本身不抛：回调异常的处置同 arm_level_watchdog，停发射已完成、
        不回滚，以 repr 留档句柄 'trip_error'。
    """
    validate_watchdog_setup(stop_event, limits, on_trip, run_budget)

    level_s = float(limits["level_s"])
    run_s = float(limits["run_s"])
    # 上弦时的读数：此后本档的计时基准——累计账只在撤弦时由 cancel() 回写。
    emitted = float(run_budget["emitted_s"])
    lock = threading.Lock()
    state = {"charged": False}
    # 句柄即回调持有的那个 dict（trip_error 事后补键）。
    handle: dict = {}
    inner: dict | None = None

    def _report(scope: str, elapsed_s: float) -> None:
        # 回调记事件；处置同 arm_level_watchdog：到点回调在定时器线程里跑，异常不得
        # 让线程无声崩溃——停发射已完成、不回滚，以 repr 留档句柄。
        try:
            on_trip(scope, elapsed_s)
        except Exception as exc:  # noqa: BLE001
            handle["trip_error"] = repr(exc)

    remaining = run_s - emitted
    if remaining <= 0:
        # 单轮余量已用尽：不起定时器，立即触发（顺序同到点回调：已触发→停发射→记事件）。
        stop_event.set()
        _report("run", emitted)
    else:
        # 有效计时：单档上限与单轮余量取小——单轮账先到顶时定时器提前到点。
        effective = min(level_s, remaining)

        def _decide() -> tuple[str, float]:
            """到点的 scope 与 elapsed_s（纯算术）：单轮账先到顶→run，否则 level。"""
            # 有效计时被单轮余量截短（effective < level_s）即单轮账先到顶——只比“计时被
            # 谁截的”，不做“已发射＋本次计时 ≥ 上限”的浮点求和比较：该和可能比上限小
            # 半个 ulp（如已发射 0.003、上限 0.013 → 和 0.012999…998），会把 run 误判成
            # level、elapsed_s 记成单档上限（主会话 B100 处置）。elapsed_s 仍取累计发射
            # 时长（check_run_emission_budget 的 total_s）。
            if effective < level_s:
                return "run", check_run_emission_budget(emitted, effective, run_s)["total_s"]
            return "level", level_s

        def _on_level_trip(_scope: str, _elapsed_s: float) -> None:
            # 内层已置停旗（arm_level_watchdog 先停发射、后回调）；这里只定 scope 并回调。
            decided_scope, decided_elapsed = _decide()
            _report(decided_scope, decided_elapsed)

        inner = arm_level_watchdog(stop_event, effective, _on_level_trip)

    def _cancel() -> float:
        if inner is None:
            return emitted  # 余量已用尽的那一支：该轮已中止，不累加
        with lock:
            elapsed = inner["cancel"]()
            if not inner["fired"]() and not state["charged"]:
                # 本档正常结束：实际发射时长计入单轮累计账——只加这一次（再调不重复加）。
                state["charged"] = True
                run_budget["emitted_s"] = float(run_budget["emitted_s"]) + elapsed
            return elapsed

    def _elapsed_s() -> float:
        return emitted if inner is None else inner["elapsed_s"]()

    def _fired() -> bool:
        return True if inner is None else inner["fired"]()

    def _scope() -> str | None:
        if inner is None:
            return "run"
        # scope 由 _decide 现算（不读回调写下的状态）：停旗一置 fired() 即真，此刻
        # scope() 必已与之一致——回调可能还在途中。
        return _decide()[0] if inner["fired"]() else None

    handle.update(cancel=_cancel, elapsed_s=_elapsed_s, fired=_fired, scope=_scope)
    return handle
