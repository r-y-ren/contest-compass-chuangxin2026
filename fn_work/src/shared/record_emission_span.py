"""登记当前发射区间的起点或终点（start 或 stop）——进程内线程安全的单一状态（R173、R176）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：进程内只存"当前这一档"的发射区间，不留历史——起点
登记即覆盖上一档，终点登记只给当前区间补 tx_stop_ts（终点暂空＝发射中）。时间戳
由调用方取（time.monotonic() * 1000.0，主机单调毫秒），本模块不读时钟。
_LOCK 与 _STATE 是本模块与只读入口 current_emission_span（B98 实现）之间的契约名：
两个模块共用同一把锁、同一份状态，读取方在锁内取副本——任一方改名即断。
"""
from __future__ import annotations

import math
import threading

#: 区间状态的互斥锁——与 current_emission_span 共用（两模块之间的契约名，不改）。
_LOCK = threading.Lock()

#: 当前这一档的发射区间：{"tx_start_ts": float, "tx_stop_ts": float | None}；None＝尚无登记。
#: 与 current_emission_span 共用（两模块之间的契约名，不改）。
_STATE: dict = {"span": None}


def record_emission_span(edge: str, ts: float) -> None:
    """登记当前发射区间的起点或终点（start 或 stop）——进程内线程安全的单一状态（R173、R176）（详见 fn_docs/responsibility.md）。

    输入: edge（"start"＝记起点、"stop"＝记终点）、ts（主机单调毫秒：
        time.monotonic() * 1000.0，由调用方取） /
    输出: 无（更新模块级状态 _STATE["span"]）——start：覆盖上一档，记
        {"tx_start_ts": ts, "tx_stop_ts": None}（终点暂空＝发射中）；stop：给当前
        区间补 tx_stop_ts，当前无区间（从未登记或已被清空）则空操作；读取入口＝
        current_emission_span /
    错误: edge 非 "start"/"stop"→ValueError；ts 非有限实数（bool、NaN、inf、str
        等）→ValueError——均先于取锁，状态不变。
    """
    # 域校验先于取锁（口径同波 A 的 start_timeout_s Ruling：bool 拒、须 int/float
    # 且有限）——越界值若写进状态，会经 current_emission_span 的副本流向
    # frame_exposed 的发射区间判定。edge 用元组比对而非集合：不可哈希的入参
    # （如 list）同样落到 ValueError，不会先抛 TypeError。
    if edge not in ("start", "stop"):
        raise ValueError(f"edge 须为 'start' 或 'stop'，收到 {edge!r}")
    if (
        isinstance(ts, bool)
        or not isinstance(ts, (int, float))
        or not math.isfinite(ts)
    ):
        raise ValueError(f"ts 须为有限实数（主机单调毫秒），收到 {ts!r}")

    with _LOCK:
        if edge == "start":
            # 只存当前这一档：下一档的起点覆盖上一档。
            _STATE["span"] = {"tx_start_ts": float(ts), "tx_stop_ts": None}
        elif _STATE["span"] is not None:
            _STATE["span"]["tx_stop_ts"] = float(ts)
