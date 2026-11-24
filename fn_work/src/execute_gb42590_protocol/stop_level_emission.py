"""停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：与 start_level_emission 的 window 档成对。调用方有三处
（_make_failure_cb 窗凑齐后与异常 finally、execute_gb42590_protocol 协议异常收尾），
同一句柄可能被调到多次——故幂等：首调结果缓存在句柄 handle["stop_result"]，重复调用
只返回其副本。停发射靠停旗：块迭代器置位后不再产出，worker 的 backend.start_tx 随之
返回；不调 backend.stop_tx()（主会话裁定 2026-11-25：B210 的 stop_tx 不可依赖，且会与
阶梯收尾的停发射登记态相互干扰；标定模块先例也是靠停旗）。看门狗撤弦随 B100
（tx_watchdog）接入。
"""
from __future__ import annotations

import time

from src.manage_backend_registry.register_backend import BackendError
from src.shared.record_emission_span import record_emission_span

#: 发射中断原因标记——异常消息字面量与异常实例 reason 属性同出一处。
_TX_ABORTED_IN_WINDOW = "tx_aborted_in_window"

#: 发射线程 join 上限（秒）：置旗后下一次取块即止，正常在毫秒级退出；到顶仍在途
#: 也如实返回（joined=False），不无限等。
_JOIN_TIMEOUT_S = 5.0


def stop_level_emission(handle: dict | None) -> dict:
    """停本档发射并取发射终点：置停旗、join、上抛 worker 异常、登记终点、撤看门狗（幂等，R173）（详见 fn_docs/responsibility.md）。

    输入: handle（start_level_emission 的 window 档句柄 {'thread', 'state',
        'stop_event'}；None＝burst 档，空操作） /
    输出: {tx_stop_ts, joined}——tx_stop_ts 为主机单调毫秒（join 之后取，已登记到
        record_emission_span；burst 档为 None 且不碰区间状态）；joined＝发射线程是否
        已在 join 上限内结束，超时也返回但如实标 False /
    错误: worker 内异常→BackendError（消息含 tx_aborted_in_window 与原异常 repr、
        实例属性 reason 同值；抛出前已登记终点）。幂等：首调结果缓存在
        handle["stop_result"]（worker 异常时另含 "error" 键＝原异常 repr），重复调用
        返回其副本——不再有副作用、也不再抛。
    """
    if handle is None:
        return {"tx_stop_ts": None, "joined": True}

    cached = handle.get("stop_result")
    if cached is not None:
        return dict(cached)

    handle["stop_event"].set()
    thread = handle["thread"]
    thread.join(timeout=_JOIN_TIMEOUT_S)
    joined = not thread.is_alive()
    tx_stop_ts = time.monotonic() * 1000.0
    if joined:
        # 只有线程确实结束才登记发射终点（B97 批间门处置——对抗审查 #4）：join 超时
        # （joined=False）时发射可能仍在途，此时登记终点会让区间失实——区间保持
        # 「发射中」才如实；超时路径的上报归 B100（看门狗）。
        record_emission_span("stop", tx_stop_ts)
    # 看门狗撤弦：B100 接入。

    result: dict = {"tx_stop_ts": tx_stop_ts, "joined": joined}
    error = handle["state"]["error"]
    if error is not None:
        result["error"] = repr(error)
    handle["stop_result"] = dict(result)  # 幂等缓存存副本：调用方改返回值不污染缓存
    if error is not None:
        exc = BackendError(f"窗内发射中断: {error!r}: {_TX_ABORTED_IN_WINDOW}")
        exc.reason = _TX_ABORTED_IN_WINDOW  # BackendError 无 reason 字段：实例上补挂
        raise exc from error
    return result
