"""起循环发射线程：循环块迭代器交后端 start_tx 后台执行，等线程启动，启动超时置停旗并 join 后抛错（R173、R183）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：与 run_leakage_calibration 的 _start_tx_thread 同构
（state={"error", "started"}；worker 先置 started 再调 backend.start_tx，捕获
BaseException 存 state["error"]；启动等待超时→置停旗+join+抛）——标定模块的
私有实现不动，是否收编另议。本函数只起不停：停由调用方置 stop_event 并 join；
worker 内异常经句柄 state["error"] 留给停发射方上抛。

R173（2026-11-25 B97 波 B 补注，主会话裁定）：增可选参数 max_blocks——sim 后端惰性
拉取，发射样本数取决于窗内拉了多少监测块，须给块迭代器设上限才能钉住"发射样本
数＝窗时长×fs"；B210 真机不设（缺省 None＝不设上限，行为零变）。
"""
from __future__ import annotations

import itertools
import math
import threading
from typing import Any, Iterator

import numpy as np

from src.manage_backend_registry.register_backend import BackendError
from src.shared.repeating_tx_blocks import repeating_tx_blocks

#: worker 线程名（线程转储/排障可辨；与标定模块的 leakage-calibration-tx 并列）。
_TX_THREAD_NAME = "repeating-tx"

#: 启动超时原因标记——异常消息字面量与异常实例 reason 属性同出一处。
_TX_THREAD_START_FAILED = "tx_thread_start_failed"


def start_repeating_tx(
    backend: Any,
    iq: np.ndarray,
    stop_event: threading.Event,
    start_timeout_s: float = 5.0,
    max_blocks: int | None = None,
) -> dict:
    """起循环发射线程：循环块迭代器交后端 start_tx 后台执行，等线程启动，启动超时置停旗并 join 后抛错（R173、R183）（详见 fn_docs/responsibility.md）。

    输入: backend（具备 start_tx(iterable) 的鸭子后端）、iq（一维复 IQ 块——原样
        交出，不加工）、stop_event（停旗，本函数只转交不自建）、start_timeout_s
        （启动等待超时秒，亦为超时路径 join 的上限）、max_blocks（块数上限：缺省
        None＝不设上限；正 int＝块迭代器最多产出该块数后自然结束，start_tx 随之
        正常返回——sim 惰性拉取下"发射样本数＝窗时长×fs"由此钉住；B210 不设） /
    输出: 句柄 {'thread', 'state', 'stop_event'}——state 含 'started'（worker 线程体
        开始运行即置位）与 'error'（worker 内异常，初值 None）；本函数不停发射，
        停由调用方置 stop_event 并 join，停时把 state['error'] 上抛 /
    错误: 启动超时→BackendError（消息含 tx_thread_start_failed、实例属性 reason
        同值；抛出前已置停旗并 join，迟到的 worker 再无块可消费）；
        start_timeout_s 非正有限数→ValueError；max_blocks 非 None 且非正 int
        （bool 拒）→ValueError——均先于起线程。
    """
    # 启动等待上限先于起线程校验（先例：start_serial_line_reader._resolve_params
    # 对 read_timeout_s 的先验）——越界值留到 Event.wait 才暴露就晚了：inf/nan/
    # 非数在那里抛 OverflowError/ValueError/TypeError、None 则无超时等待，而那时
    # worker 已在消费、停旗未置。
    if (
        isinstance(start_timeout_s, bool)
        or not isinstance(start_timeout_s, (int, float))
        or not math.isfinite(start_timeout_s)
        or start_timeout_s <= 0
    ):
        raise ValueError(
            f"start_timeout_s 须为正有限数（秒），收到 {start_timeout_s!r}"
        )
    # 块数上限同处先验（主会话裁定 2026-11-25；正 int 口径同先例
    # tap_tx_window_blocks 的 max_blocks）：None＝不设上限。越界值留到
    # itertools.islice 才暴露就失真了——0／False 静默地一块都不产出（sim 侧成了
    # 零发射的"正常"流）、True 被当 1，负数／float／str 抛的则是 islice 自己的
    # ValueError（消息里没有形参名）。
    if max_blocks is not None and (
        isinstance(max_blocks, bool)
        or not isinstance(max_blocks, int)
        or max_blocks <= 0
    ):
        raise ValueError(
            f"max_blocks 须为正 int 或 None（不设上限），收到 {max_blocks!r}"
        )

    # 交给后端的块迭代器：缺省即叶子原样（不设上限，行为零变）；给了上限则用
    # islice 包住——最多产出该块数后自然结束（start_tx 正常返回、线程自退、
    # state["error"] 留 None；停旗检查与块原样交出的语义不变）。
    blocks: Iterator[np.ndarray] = repeating_tx_blocks(iq, stop_event)
    if max_blocks is not None:
        blocks = itertools.islice(blocks, max_blocks)

    state: dict = {"error": None, "started": threading.Event()}

    def _worker() -> None:
        state["started"].set()
        try:
            backend.start_tx(blocks)
        except BaseException as exc:  # noqa: BLE001 - 原样留档，由停发射方上抛
            state["error"] = exc

    thread = threading.Thread(
        target=_worker, name=_TX_THREAD_NAME, daemon=True
    )
    thread.start()
    if not state["started"].wait(timeout=start_timeout_s):
        # 启动等待超时：先置停旗再 join 后才抛——块迭代器置位后不再产出，迟到的
        # worker 即使跑起来也无块可消费（B210 stop_tx 不可依赖，停发射靠停旗）。
        stop_event.set()
        thread.join(timeout=start_timeout_s)
        exc = BackendError(
            f"循环发射线程未在 {start_timeout_s:g}s 内启动（已置停旗并 join）: "
            f"{_TX_THREAD_START_FAILED}"
        )
        exc.reason = _TX_THREAD_START_FAILED  # BackendError 无 reason 字段：实例上补挂
        raise exc
    return {"thread": thread, "state": state, "stop_event": stop_event}
