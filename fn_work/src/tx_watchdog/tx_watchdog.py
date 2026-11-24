"""发射看门狗编排：单档上弦与单轮累计判定，超限置停旗并回调记事件；返回句柄（R178）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import threading
from typing import Callable


def tx_watchdog(stop_event: threading.Event, limits: dict, on_trip: Callable[[str, float], None], run_budget: dict) -> dict:
    """发射看门狗编排：单档上弦与单轮累计判定，超限置停旗并回调记事件；返回句柄（R178）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:tx_watchdog")
