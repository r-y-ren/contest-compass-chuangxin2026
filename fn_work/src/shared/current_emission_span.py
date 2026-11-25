"""读取当前发射区间（record_emission_span 的只读入口：返回 dict 副本或 None）——R173、R176——重写规约与签名意图详见 fn_docs/responsibility.md。

R173、R176（演进轮⑭ 2026-11-25）：与 record_emission_span 共用同一把锁（_LOCK）、同一份
状态（_STATE["span"]）——两个名字是两模块之间的契约名，任一方改名即断。以模块方式引入
（不 from-import 那两个名字）：读的恒是 record_emission_span 当前的状态。在锁内取副本：
写方的 stop 是原地给当前区间补 tx_stop_ts，不持锁复制可能撞上正在被改的 dict；返回
副本则调用方改它不污染状态。只读不改、不读时钟。
"""
from __future__ import annotations

from src.shared import record_emission_span as _span_module


def current_emission_span() -> dict | None:
    """读取当前发射区间（返回 {tx_start_ts, tx_stop_ts} 副本或 None；详见 fn_docs/responsibility.md）。

    输入: 无 /
    输出: dict 副本或 None——{"tx_start_ts": float, "tx_stop_ts": float | None}（主机
        单调毫秒；tx_stop_ts 为 None＝发射中）的副本；本进程尚无登记→None /
    错误: 无。
    """
    with _span_module._LOCK:
        span = _span_module._STATE["span"]
        if span is None:
            return None
        # 锁内取副本：调用方拿到手的是快照，与之后的状态变化互不影响。
        return dict(span)
