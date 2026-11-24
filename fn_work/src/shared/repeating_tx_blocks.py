"""块迭代器：stop_event 未置位期间循环产出同一 IQ 块，置位即停止产出（R173）——重写规约与签名意图详见 fn_docs/responsibility.md。

R173（演进轮⑭ 2026-11-25）：阶梯每档发射须贯穿整个判据窗（window 模式），"同一
IQ 块循环产出"由此立为 shared 叶子——与 run_leakage_calibration 的 _tx_blocks
（扫频激励块逐块重复直到停旗）同构；标定模块的私有实现不动。本叶子只产出、
不加工：块原样交出（同一对象，可 len、可切片——写流契约），停旗检查在每次
取块之前，置位后的下一次取块即停止产出。
"""
from __future__ import annotations

import threading
from typing import Iterator

import numpy as np


def repeating_tx_blocks(iq: np.ndarray, stop_event: threading.Event) -> Iterator[np.ndarray]:
    """块迭代器：stop_event 未置位期间循环产出同一 IQ 块，置位即停止产出（R173）（详见 fn_docs/responsibility.md）。

    输入: iq（一维复 IQ 块——原样交出，不拷贝、不规整）、stop_event /
    输出: 块迭代器（生成器；每次取块前先查停旗，置位即停止产出）/
    错误: 无。
    """
    while not stop_event.is_set():
        yield iq
