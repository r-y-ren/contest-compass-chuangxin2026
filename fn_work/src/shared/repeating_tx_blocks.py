"""块迭代器：stop_event 未置位期间循环产出同一 IQ 块，置位即停止产出（R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import threading
from typing import Iterator

import numpy as np


def repeating_tx_blocks(iq: np.ndarray, stop_event: threading.Event) -> Iterator[np.ndarray]:
    """块迭代器：stop_event 未置位期间循环产出同一 IQ 块，置位即停止产出（R173）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:repeating_tx_blocks")
