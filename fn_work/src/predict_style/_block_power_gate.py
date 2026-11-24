"""块功率门：分块对数功率、分位底噪、滞回开合的通断掩码与动态范围（纯函数，R184）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def _block_power_gate(iq: np.ndarray, block_size: int = 256, thresholds: dict | None = None) -> dict:
    """块功率门：分块对数功率、分位底噪、滞回开合的通断掩码与动态范围（纯函数，R184）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:_block_power_gate")
