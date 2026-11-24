"""单档计时器：到时置停旗并回调，返回可取消句柄（R178）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import threading
from typing import Callable


def arm_level_watchdog(stop_event: threading.Event, limit_s: float, on_trip: Callable[[str, float], None]) -> dict:
    """单档计时器：到时置停旗并回调，返回可取消句柄（R178）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:arm_level_watchdog")
