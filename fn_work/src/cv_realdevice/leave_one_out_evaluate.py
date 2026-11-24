"""留一交叉验证：按分组键逐折留出，各模型臂共用同一折划分，汇总混淆矩阵与各类召回（R186）——重写规约与签名意图详见 fn_docs/responsibility.md。

本文件为 fn-scaffold 骨架桩：签名已定，实现由 fn-implement 对应批次填充。
"""
from __future__ import annotations

import numpy as np


def leave_one_out_evaluate(features: np.ndarray, truth: list[str], groups: list[str], arms: list[str]) -> dict:
    """留一交叉验证：按分组键逐折留出，各模型臂共用同一折划分，汇总混淆矩阵与各类召回（R186）（详见 fn_docs/responsibility.md）。"""
    raise NotImplementedError("unimplemented:fn:leave_one_out_evaluate")
