"""停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：与 start_level_emission 的 window 档成对。调用方有三处
（_make_failure_cb 窗凑齐后与异常 finally、execute_gb42590_protocol 协议异常收尾），
同一句柄可能被调到多次——故幂等：首调结果缓存在句柄 handle["stop_result"]，重复调用
只返回其副本。停发射靠停旗：块迭代器置位后不再产出，worker 的 backend.start_tx 随之
返回；不调 backend.stop_tx()（主会话裁定 2026-11-25：B210 的 stop_tx 不可依赖，且会与
阶梯收尾的停发射登记态相互干扰；标定模块先例也是靠停旗）。

演进轮⑭ B100（R178，2026-11-25）发射看门狗撤弦：句柄带 "watchdog" 键
（start_level_emission 上过弦）时先撤弦再置停旗——本档正常收尾不被误判超时，实际
发射时长计入单轮累计账（撤弦那一刻的时长，加上撤弦之后发完在途一块的收尾——批间门
处置补齐）；返回值另含 "watchdog" 信息。停发射结果的键集与幂等缓存口径不变。
"""
from __future__ import annotations

import time

from src.manage_backend_registry.register_backend import BackendError
from src.shared.record_emission_span import record_emission_span

#: 发射中断原因标记——异常消息字面量与异常实例 reason 属性同出一处。
_TX_ABORTED_IN_WINDOW = "tx_aborted_in_window"

#: 发射线程 join 上限（秒）：置旗后发射线程要把在途的一块发完才退出（停发射的粒度是
#: 一整块 IQ——块长＝dwell_s 秒，缺省 window 场景 5 秒），本上限须大于单块时长并留足
#: 余量，否则看门狗的正常跳闸会被报成“停不下来”（批间门处置：原值 5.0 与缺省块长
#: 同值、余量仅约 50 毫秒）。到顶仍在途也如实返回（joined=False），不无限等。
_JOIN_TIMEOUT_S = 30.0


def stop_level_emission(handle: dict | None) -> dict:
    """停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）（详见 fn_docs/responsibility.md）。

    输入: handle（start_level_emission 的 window 档句柄 {'thread', 'state',
        'stop_event'}，上过弦时另带 'watchdog'；None＝burst 档，空操作） /
    输出: {tx_stop_ts, joined}——tx_stop_ts 为主机单调毫秒（join 之后取，已登记到
        record_emission_span；burst 档为 None 且不碰区间状态）；joined＝发射线程是否
        已在 join 上限内结束，超时也返回但如实标 False。上过弦时另含 "watchdog"：
        {fired, scope, elapsed_s}（看门狗是否已触发、触发后的 scope 为 "level" 或
        "run"（未触发为 None）、看门狗记的本档时长秒——正常撤弦时是撤弦那一刻自上弦
        起的秒数，不含撤弦后发完在途一块的收尾；到点触发时是单档上限；余量已用尽而
        立即触发时是上弦时的累计账、不是本档时长；on_trip 抛过异常时另含
        trip_error——已触发时撤弦会等到点回调收尾后再读，读到的是终值） /
    错误: worker 内异常→BackendError（消息含 tx_aborted_in_window 与原异常 repr、
        实例属性 reason 同值；抛出前已登记终点、已撤弦）。幂等：首调结果缓存在
        handle["stop_result"]（worker 异常时另含 "error" 键＝原异常 repr），重复调用
        返回其副本（嵌套的 watchdog 字典亦为副本）——不再有副作用、不再抛，单轮
        累计账也不重复累加（撤弦只做一次）。
    """
    if handle is None:
        return {"tx_stop_ts": None, "joined": True}

    cached = handle.get("stop_result")
    if cached is not None:
        result = dict(cached)
        if "watchdog" in result:
            result["watchdog"] = dict(result["watchdog"])
        return result

    watchdog = handle.get("watchdog")
    watchdog_info: dict | None = None
    elapsed: float | None = None
    cancel_at = time.monotonic()
    if watchdog is not None:
        # 演进轮⑭ B100（R178）先撤弦再停发射：本档至此正常收尾——撤弦在前，置停旗与
        # join 的耗时不计入看门狗记的本档时长（不致把正常收尾误判成超时）；未触发时
        # cancel() 把撤弦那一刻的时长计入单轮累计账（只加一次），已触发则不累加（该轮
        # 已中止）。
        elapsed = watchdog["cancel"]()

    handle["stop_event"].set()
    thread = handle["thread"]
    thread.join(timeout=_JOIN_TIMEOUT_S)
    joined = not thread.is_alive()
    tail_s = time.monotonic() - cancel_at
    tx_stop_ts = time.monotonic() * 1000.0
    if joined:
        # 只有线程确实结束才登记发射终点（B97 批间门处置——对抗审查 #4）：join 超时
        # （joined=False）时发射可能仍在途，此时登记终点会让区间失实——区间保持
        # 「发射中」才如实；超时路径的上报归判据回调 _make_failure_cb（演进轮⑭ B100：
        # 以 reason=tx_stop_unconfirmed 上抛，协议 aborted 收尾）——本函数如实标 False、
        # 不上抛。
        record_emission_span("stop", tx_stop_ts)

    if watchdog is not None:
        # 看门狗信息在 join 之后读：已触发时撤弦已等到点回调收尾，trip_error 是终值
        # （B100 批间门处置·三轴 Minor-2）。
        watchdog_info = {
            "fired": watchdog["fired"](),
            "scope": watchdog["scope"](),
            "elapsed_s": elapsed,
        }
        if "trip_error" in watchdog:
            watchdog_info["trip_error"] = watchdog["trip_error"]
        if joined and not watchdog_info["fired"]:
            # 本档正常收尾、线程确已停下：撤弦之后才停下的那段发射（置停旗后发完在途
            # 的一块）也是实际发射——补进单轮累计账（批间门处置；此前每档少计至多一块）。
            watchdog["settle"](tail_s)

    result: dict = {"tx_stop_ts": tx_stop_ts, "joined": joined}
    if watchdog_info is not None:
        result["watchdog"] = watchdog_info
    error = handle["state"]["error"]
    if error is not None:
        result["error"] = repr(error)
    # 幂等缓存存副本：调用方改返回值不污染缓存（嵌套的 watchdog 字典另存一份）。
    cached = dict(result)
    if watchdog_info is not None:
        cached["watchdog"] = dict(watchdog_info)
    handle["stop_result"] = cached
    if error is not None:
        exc = BackendError(f"窗内发射中断: {error!r}: {_TX_ABORTED_IN_WINDOW}")
        exc.reason = _TX_ABORTED_IN_WINDOW  # BackendError 无 reason 字段：实例上补挂
        raise exc from error
    return result
