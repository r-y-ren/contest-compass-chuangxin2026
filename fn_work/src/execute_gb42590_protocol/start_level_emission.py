"""按模式启动本档发射：burst 沿一次性发送，window 起循环发射并上弦看门狗；返回（句柄或 None, tx_start_ts）（R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import threading
from typing import Any

import numpy as np


def start_level_emission(mode: str, backend: Any, iq: np.ndarray, stop_event: threading.Event, watchdog_limits: dict | None = None) -> tuple[dict | None, float]:
    """按模式启动本档发射：burst 沿一次性发送，window 起循环发射并上弦看门狗；返回（句柄或 None, tx_start_ts）（R173）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:start_level_emission")
