"""按模式启动本档发射：burst 沿一次性发送，window 起循环发射并上弦看门狗；返回（句柄或 None, tx_start_ts）（R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：阶梯每档的发射钩子（execute_gb42590_protocol 内，经
run_power_ladder 逐档调用）。burst＝现行为——一次性 backend.start_tx([iq]) 同步送完、
异常原样上抛，只多"该次突发的起止登记到 record_emission_span"；window＝经
start_repeating_tx 起循环发射线程、持续到判据窗凑齐（停由 stop_level_emission 置
停旗并 join、补记终点）。模式取值与场景校验同源（EMISSION_SPAN_WHITELIST）：场景
里的值不归一，归一归本层（strip().lower()）。看门狗上弦随 B100（tx_watchdog）
接入——本批 watchdog_limits 只接收不消费。
"""
from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np

from src.load_scenario.validate_scenario_schema import EMISSION_SPAN_WHITELIST
from src.manage_backend_registry.register_backend import BackendError
from src.shared.record_emission_span import record_emission_span
from src.shared.start_repeating_tx import start_repeating_tx

#: 发射线程启动失败原因标记——异常消息字面量与异常实例 reason 属性同出一处。
_TX_THREAD_START_FAILED = "tx_thread_start_failed"

#: 启动即失败宽限（秒）：起循环发射后至多等这么久——后端 start_tx 一进就抛（如流
#: start() 失败）时 worker 线程会在宽限内退出并把异常留在句柄 state["error"]，本函数
#: 据此当场报启动失败；仍在途（B210 同步发送整段）或已正常返回（sim 惰性登记、
#: 立即返回）都不算失败。
_START_FAILURE_GRACE_S = 0.05


def start_level_emission(
    mode: str,
    backend: Any,
    iq: np.ndarray,
    stop_event: threading.Event,
    watchdog_limits: dict | None = None,
    max_blocks: int | None = None,
) -> tuple[dict | None, float]:
    """按模式启动本档发射：burst 沿一次性发送，window 起循环发射并上弦看门狗；返回（句柄或 None, tx_start_ts）（R173）（详见 fn_docs/responsibility.md）。

    输入: mode（"burst" 或 "window"——strip().lower() 后比对 EMISSION_SPAN_WHITELIST，
        场景里的值不归一）、backend（鸭子后端：burst 调 start_tx(list)、window 调
        start_tx(iterable)；调用方可传带固定 kwargs 的薄代理）、iq（本档 IQ 块，原样
        交出）、stop_event（window 必填：须具备 set()/is_set()；burst 不用）、
        watchdog_limits（看门狗参数——本批只接收不消费，上弦随 B100 接入）、
        max_blocks（透传 start_repeating_tx：None＝不设上限（B210）；正 int＝sim 循环
        发射的块数上限；burst 不用） /
    输出: (句柄或 None, tx_start_ts)——burst 为 (None, tx_start_ts)；window 为
        (start_repeating_tx 的句柄 {'thread', 'state', 'stop_event'}, tx_start_ts)，
        停由 stop_level_emission 负责。tx_start_ts 为主机单调毫秒（发射起点，已登记
        到 record_emission_span，终点待 stop_level_emission 补） /
    错误: 模式不在白名单、window 下 stop_event 不备 set()/is_set() →ValueError（均
        先于起线程、不触碰后端）；启动失败→BackendError（消息含
        tx_thread_start_failed、实例属性 reason 同值）——启动超时（start_repeating_tx
        抛的原样上抛）、线程创建失败（其他异常包一层）与启动即失败（宽限检查：已置
        停旗、不登记起点）；start_repeating_tx 的发射前拒绝（ValueError，如 max_blocks
        非法）原样上抛不包装；burst 的 start_tx 异常原样上抛不包装（行为零变）。
    """
    # 模式归一归本层：场景校验把归一值放在局部变量里比对、不回写场景 dict
    # （" Window " 原样传到本层）。
    span = str(mode).strip().lower()
    if span not in EMISSION_SPAN_WHITELIST:
        raise ValueError(
            f"mode 须为 {sorted(EMISSION_SPAN_WHITELIST)} 之一，收到 {mode!r}"
        )

    if span == "burst":
        t0 = time.monotonic() * 1000.0
        record_emission_span("start", t0)
        try:
            backend.start_tx([iq])  # 异常原样上抛（行为零变）
        finally:
            # 无论成败区间都如实闭合——start_tx 抛错时起点也已登记。
            record_emission_span("stop", time.monotonic() * 1000.0)
        # burst 下 stop_event、watchdog_limits、max_blocks 都不使用。
        return None, t0

    # window：停旗是停发射的唯一凭据（B210 stop_tx 不可依赖），缺了就不起线程。
    if (
        not callable(getattr(stop_event, "set", None))
        or not callable(getattr(stop_event, "is_set", None))
    ):
        raise ValueError(
            f"window 模式的 stop_event 须具备 set()/is_set()，收到 {stop_event!r}"
        )

    try:
        handle = start_repeating_tx(backend, iq, stop_event, max_blocks=max_blocks)
    except BackendError:
        raise  # 启动超时：start_repeating_tx 已置停旗并 join，原样上抛
    except ValueError:
        raise  # 发射前拒绝类的参数错误（如 max_blocks 非法）不包装
    except Exception as exc:  # 如线程创建失败（RuntimeError/OSError）
        wrapped = BackendError(
            f"循环发射线程启动失败: {exc!r}: {_TX_THREAD_START_FAILED}"
        )
        wrapped.reason = _TX_THREAD_START_FAILED  # BackendError 无 reason 字段：实例上补挂
        raise wrapped from exc

    # 成功即取发射起点（此刻 worker 已开始运行——start_repeating_tx 等到 started 才返回）。
    t0 = time.monotonic() * 1000.0

    # 启动即失败宽限检查：start_repeating_tx 对"start_tx 一进就抛"照常返回句柄（错误
    # 只在 state["error"]、线程已退），留到停发射才上抛的话本档已白拉了一个判据窗。
    # 至多等一个宽限：线程已退且留有异常＝启动失败→置停旗、报 tx_thread_start_failed、
    # 不登记起点；仍在途或已正常返回（sim 惰性后端）都算正常。
    thread = handle["thread"]
    thread.join(timeout=_START_FAILURE_GRACE_S)
    error = handle["state"]["error"]
    if not thread.is_alive() and error is not None:
        stop_event.set()
        exc = BackendError(
            f"循环发射线程启动即失败（已置停旗）: {error!r}: {_TX_THREAD_START_FAILED}"
        )
        exc.reason = _TX_THREAD_START_FAILED  # BackendError 无 reason 字段：实例上补挂
        raise exc from error
    record_emission_span("start", t0)

    # 看门狗上弦：B100 接入（本批 watchdog_limits 只接收不消费）。
    return handle, t0
