"""起循环发射线程：循环块迭代器交后端 start_tx 后台执行，等线程启动，启动超时置停旗并 join 后抛错（R173、R183）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import threading
from typing import Any

import numpy as np


def start_repeating_tx(backend: Any, iq: np.ndarray, stop_event: threading.Event, start_timeout_s: float = 5.0) -> dict:
    """起循环发射线程：循环块迭代器交后端 start_tx 后台执行，等线程启动，启动超时置停旗并 join 后抛错（R173、R183）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:start_repeating_tx")
